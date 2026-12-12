"""Exclusive audio-only HID output. Each start binds one selected device.

Capture and Studio DSP run on one worker. The other worker alone opens, writes
and neutralizes the transport. A stalled read or DSP cannot renew its deadline.
One wire frame retains the oldest original QPC of its constituent PCM blocks.
"""
from collections import deque
from copy import deepcopy
from dataclasses import asdict, replace
import math
from numbers import Real
import queue
import threading
import time

import numpy as np
import rumble_diagnostics as diag

from live_gain import CurveMailbox, GainMailbox
from core import Controls
from studio_pipeline import StudioPipeline, StudioSettings
from unified_session import BackendState
from xinput_capture import CaptureSession, SAMPLE_RATE


class _FrameQueue(queue.Queue):
    def diagnostic_head(self):
        # Capture only the timestamps of the first unsent frame, never its PCM.
        with self.mutex:
            if not self.queue:
                return 0, None, None
            oldest, ready_at, _ = self.queue[0]
            return len(self.queue), oldest, ready_at


class _ApexWaveformTransport:
    frame_samples = 384  # 8 ms of 48 kHz stereo input per receiver report.
    lookback_reports = 2  # The decimator uses 768 samples preceding this frame.

    def __init__(self, selection, boost_percent, during_identity, *, curve):
        from apex_haptics import ApexGripEncoder, ApexGripTransport
        self.encoder = ApexGripEncoder(boost_percent, curve=curve)
        self.boost_percent = boost_percent
        self.receiver = ApexGripTransport(selection)
        self.during_identity = during_identity

    def open(self, cancelled):
        self.receiver.open(cancelled)

    @property
    def battery_source(self):
        return self.receiver.battery_source

    @property
    def curve(self):
        return self.encoder.curve

    def set_curve(self, value):
        self.encoder.set_curve(value)

    def write_waveform(self, waveform):
        reports = self.encoder.encode(waveform)
        if len(reports) != 1:
            raise ValueError('APEX grip encoder produced an incomplete report')
        return self.receiver.write(reports[0], during_identity=self.during_identity)

    def reset_encoder(self):
        self.encoder.reset()

    def prepare_next_write(self, period):
        return self.receiver.prepare_next_write(period, during_identity=self.during_identity)

    def neutral(self):
        return self.receiver.stop()

    def close(self):
        return self.receiver.close()


class HidHapticsBackend:
    """One-shot UnifiedSession owner. Construction and cancellation do no I/O."""

    track_frame_assembly = False

    def __init__(self, settings, *, transport_factory=None, capture_factory=CaptureSession,
                 pipeline_factory=StudioPipeline, stale_timeout=.150, close_timeout=3.,
                 clock=time.perf_counter):
        for value in (stale_timeout, close_timeout):
            if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value) or value <= 0:
                raise ValueError('Timeouts must be finite and positive')
        self.settings = deepcopy(settings)
        self._make_transport = transport_factory or self.make_transport
        self._make_capture = capture_factory
        self._make_pipeline = pipeline_factory
        self._clock = clock
        self._stale = stale_timeout
        self._close_timeout = close_timeout
        self.gains = GainMailbox()
        self.curves = CurveMailbox()
        self._cancel = threading.Event()
        self._ready = threading.Event()
        self._opened = threading.Event()
        self._finished = threading.Event()
        self._wake = threading.Event()
        self._errors_lock = threading.Lock()
        self._errors = []
        self._pending_faults = deque()
        self._incident_started = False
        self._output_cleanup = None
        self._lifecycle = threading.Lock()
        self._thread = None
        self._retry = None
        self._transport = None
        self._capture = None
        self._reported = False
        self._queue = None
        self._frame_samples = 0
        self._first_stamp = None
        self._deadline = None
        self.skipped_reports = 0
        self._capture_stage = 'setup'
        self._wire_stage = 'setup'
        self._capture_stats = (0, None, None)
        # Successful waveform returns only. Keep the gap between two returns
        # separate from the open-ended silence since the last one.
        self._write_stats = (0, None, None, None, None)
        self._wire_due = None
        self._identity_skips = 0
        self._assembling_oldest = None
        self._wire_frame = (None, None)
        self._applied_studio = self.settings.get('studio')
        self._session_started = time.time_ns()
        self._reported_timeouts = set()

    def start(self, lease):
        with self._lifecycle:
            if self._thread is not None or self._cancel.is_set() or lease.cancelled.is_set():
                return False
            self.gains.lease = self.curves.lease = lease
            registration = lease.register_cancel_callback(self.request_stop)
            try:
                self._thread = threading.Thread(target=self._run, args=(lease, registration),
                                                name='hid-audio-capture', daemon=True)
                self._thread.start()
            except Exception:
                self._thread = None
                self.request_stop()
                lease.unregister_cancel_callback(registration)
                raise
        return True

    def request_stop(self):
        self._cancel.set()
        self._wake.set()

    @property
    def battery_source(self):
        return getattr(self._transport, 'battery_source', None)

    def request_gains(self, intensity, haptics_gain):
        return not self._cancel.is_set() and self.gains.offer(intensity, haptics_gain)

    def request_curve(self, curve):
        return not self._cancel.is_set() and self.curves.offer(curve)

    def snapshot(self):
        ready = self._ready.is_set() and not self._cancel.is_set()
        with self._errors_lock:
            error = '\n'.join(self._errors)
        message = '오디오햅틱 실행 중' if ready else '오디오·컨트롤러 세션 준비 또는 정리 중'
        if ready and self.skipped_reports:
            message += f' · 출력 지연으로 건너뛴 패킷 {self.skipped_reports}개'
        return BackendState(ready=ready, finished=self._finished.is_set(), error=error, message=message)

    def _record(self, exc, stage='unknown', prefix='', *, stop_workers=False):
        message = prefix + (str(exc) or type(exc).__name__)
        with self._errors_lock:
            if stop_workers:
                if self._cancel.is_set():
                    return
                # The other worker may be about to send a queued waveform.
                # Latch cancellation before diagnostics can delay this worker.
                self.request_stop()
            if message not in self._errors:
                self._errors.append(message)
            # Neutral/close may now fail concurrently. Let the first reporter
            # publish in order, without blocking cleanup on a diagnostic lock.
            self._pending_faults.append((exc, stage))
            if len(self._pending_faults) > 1:
                return
        while True:
            try:
                self._publish_error(exc, stage)
            except Exception as error:
                self._diagnostic_error(error)
            with self._errors_lock:
                self._pending_faults.popleft()
                if not self._pending_faults:
                    return
                exc, stage = self._pending_faults[0]

    def _diagnostic_error(self, error):
        # The original fault and outstanding cleanup remain authoritative.
        message = 'HID 진단 기록 실패: ' + type(error).__name__
        with self._errors_lock:
            if message not in self._errors:
                self._errors.append(message)

    def _publish_error(self, exc, stage):
        route = self.settings.get('diagnostic_route')
        if route in ('switch_haptics','switch_rotary','apex6pro') and isinstance(exc,Exception):
            now = self._clock()
            packets, read_return, pcm_stamp = self._capture_stats
            writes, written, written_pcm, gap, max_gap = self._write_stats
            assembling = self._assembling_oldest
            depth, queued_pcm, ready_at = (self._queue.diagnostic_head() if self._queue is not None
                                           else (None, None, None))
            wire_stage = self._wire_stage
            if wire_stage == 'audio_deadline':
                deadline, source = self._wait_timing(queued_pcm, assembling)
            else:
                deadline = self._deadline
                source = 'wire' if deadline is not None else None
            wire_oldest, wire_ready = self._wire_frame
            capture = self.settings.get('capture')
            device = getattr(self._capture, 'device', None)

            def age_ms(stamp):
                if isinstance(stamp, bool) or not isinstance(stamp, Real) or not math.isfinite(stamp):
                    return None
                return round((now - stamp) * 1000, 1)

            fault = dict(session=self._session_started, generation=getattr(self.gains.lease, 'generation', None),
                         utc_ms=diag.utc_ms(), monotonic_qpc=now, stage=stage,
                         capture_mode=getattr(capture, 'mode', None), process_pid=getattr(capture, 'process_pid', None),
                         device_index=device.get('index') if isinstance(device, dict) else None,
                         source_rate=getattr(self._capture, 'source_rate', None),
                         source_channels=getattr(self._capture, 'source_channels', None),
                         capture_stage=self._capture_stage, output_stage=wire_stage,
                         deadline_source=source, wire_due_qpc=self._wire_due,
                         deadline_remaining_ms=(None if deadline is None else
                                                round((deadline-now)*1000,1)),
                         exception=diag.describe_error(exc), capture_packets=packets,
                         last_capture_age_ms=age_ms(read_return), last_pcm_age_ms=age_ms(pcm_stamp),
                         assembling_oldest_pcm_qpc=assembling,
                         assembly_deadline_qpc=(assembling + self._stale if self.track_frame_assembly
                                                and assembling is not None else None),
                         wire_deadline_qpc=self._deadline,
                         wire_oldest_pcm_qpc=wire_oldest, wire_frame_ready_qpc=wire_ready,
                         queue_oldest_pcm_qpc=queued_pcm, queue_head_ready_qpc=ready_at,
                         completed_writes=writes, skipped_reports=self.skipped_reports,
                         last_write_qpc=written, last_write_oldest_pcm_qpc=written_pcm,
                         last_write_interval_ms=None if gap is None else round(gap * 1000, 3),
                         max_write_interval_ms=None if max_gap is None else round(max_gap * 1000, 3),
                         last_write_age_ms=age_ms(written), expiry_ms=round(self._stale*1000), queue_depth=depth,
                         report_period_ms=self._frame_samples * 1000 / SAMPLE_RATE if self._frame_samples else None)
            if isinstance(self._applied_studio, StudioSettings):
                fault['studio'] = asdict(self._applied_studio)
            controls = self.settings.get('controls')
            if isinstance(controls, Controls):
                fault['pc_filter'] = asdict(controls)
            transport = self._transport
            curve = getattr(transport, 'curve', None)
            if type(curve) in (float, int) and math.isfinite(curve):
                fault['active_curve'] = curve
            if isinstance(transport, _ApexWaveformTransport):
                fault['apex'] = self._apex_snapshot(transport)
                fault['grip_boost_percent'] = transport.boost_percent
            elif route in ('switch_haptics', 'switch_rotary'):
                fault['neutral_write'] = self._switch_neutral_status(transport)
            if route == 'switch_rotary':
                rotary = getattr(transport, 'rotary', None)
                motor = getattr(rotary, 'motor', None)
                curve = getattr(getattr(motor, 'settings', None), 'curve', None)
                fault['active_rotary_curve'] = curve if isinstance(curve, (float, int)) else None
            diag.publish_fault(route, self.settings.get('output_device'), fault)
            self._publish_cleanup(route, incident_started=True)

    def _switch_neutral_status(self, transport):
        try:
            status = getattr(transport, 'neutral_write', None)
            return status if status in ('not_requested', 'unconfirmed', 'host_write_returned') else None
        except Exception as exc:
            self._diagnostic_error(exc)
            return None

    def _apex_snapshot(self, transport):
        try:
            return dict(transport.receiver.diagnostics(), identity_skipped_reports=self._identity_skips)
        except Exception as exc:
            self._diagnostic_error(exc)
            return dict(snapshot_error=type(exc).__name__, identity_skipped_reports=self._identity_skips)

    def _check_fresh(self, stamp):
        if (isinstance(stamp, bool) or not isinstance(stamp, Real) or
                not 0 <= self._clock() - stamp < self._stale):
            raise ValueError('HID haptics input timestamp is invalid or expired')

    def _wire_cancelled(self):
        # The transport rechecks this immediately before each ordinary write,
        # including after its own encoding and handshake/pacing waits.
        return self._cancel.is_set() or (self._deadline is not None and self._clock() >= self._deadline)

    def _validate_frame(self, oldest, ready_at):
        # The queue may already point at a newer frame if this one expires
        # between the wait check and dequeue. Report the frame actually tested.
        self._wire_stage = 'frame_validation'
        self._wire_frame = (oldest, ready_at)
        self._deadline = oldest + self._stale
        self._check_fresh(oldest)

    @property
    def _assembly_deadline(self):
        partial = self._assembling_oldest
        return partial + self._stale if self.track_frame_assembly and partial is not None else None

    def _wait_timing(self, queued_pcm, assembling_oldest):
        # Switch input stamps never go backwards. A waiting report expires
        # before (or with) any later partial frame, even during wire pacing.
        if self.track_frame_assembly:
            if queued_pcm is not None:
                return queued_pcm + self._stale, 'queue_head'
            if assembling_oldest is not None:
                return assembling_oldest + self._stale, 'assembly'
        if self._deadline is not None:
            return self._deadline, 'wire'
        if self._first_stamp is not None:
            return self._first_stamp + self._stale, 'first_pcm'
        return None, None

    def _wait_deadline(self):
        # The producer publishes the complete frame before clearing its
        # partial stamp. Read in the opposite order to avoid missing both.
        partial = self._assembling_oldest
        head = (self._queue.diagnostic_head()[1]
                if self.track_frame_assembly and self._queue is not None else None)
        return self._wait_timing(head, partial)[0]

    def _discard_if_continuous(self):
        return False

    def _run(self, lease, registration):
        writer = None
        try:
            target = self.settings.get('output_device')
            if not target:
                raise ValueError('출력할 컨트롤러를 목록에서 선택하세요.')
            if self._cancel.is_set():
                return
            capture = self.settings['capture']
            name = self.settings.get('capture_name')
            if name is not None:
                capture = replace(capture, device_name=name)
            pipeline = self._make_pipeline(self.settings['controls'], self.settings['studio'])
            if self._cancel.is_set():
                return
            candidate = threading.Thread(target=self._write, args=(target,), name='hid-audio-output', daemon=True)
            candidate.start()
            writer = candidate
            self._opened.wait()
            if self._cancel.is_set():
                return
            # A receiver handshake can take longer than an entire audio expiry
            # interval. Begin capture only after the selected transport is open.
            self._capture_stage = 'capture_open'
            self._capture = self._make_capture(capture)
            self._capture.open()
            if not self._cancel.is_set():
                self._ready.set()
                self._produce(pipeline)
        except Exception as exc:
            self._record(exc, self._capture_stage, stop_workers=True)
        finally:
            self.request_stop()
            if writer is not None:
                writer.join()
            self._clean_capture()
            lease.unregister_cancel_callback(registration)
            self._finished.set()

    def _produce(self, pipeline):
        frame = np.empty((self._frame_samples, 2), np.float32)
        used = 0
        oldest = previous = None
        while not self._cancel.is_set():
            self._capture_stage = 'capture_read'
            packet = self._capture.read()
            if self._cancel.is_set():
                return
            if packet is None:
                self._cancel.wait(.002)
                continue
            stamp = packet.captured_at
            self._capture_stats = (self._capture_stats[0]+1, self._clock(), stamp)
            self._capture_stage = 'input_validation'
            self._check_fresh(stamp)
            if previous is not None and stamp < previous:
                raise ValueError('HID audio input timestamp moved backwards')
            previous = stamp
            if (packet.sample_rate != SAMPLE_RATE or packet.channels != 2 or
                    not isinstance(packet.pcm, bytes) or not 0 < len(packet.pcm) <= 4800 * 4 or len(packet.pcm) % 4):
                raise ValueError('Expected a bounded block of 48 kHz stereo PCM16')
            if self._first_stamp is None:
                self._first_stamp = stamp
                self._wake.set()
            pcm = np.frombuffer(packet.pcm, '<i2').reshape(-1, 2)
            pending = self.gains.take()
            if pending is not None:
                pipeline.studio = replace(pipeline.studio, intensity=pending[0], haptics_gain=pending[1])
                self._applied_studio = pipeline.studio
            self._capture_stage = 'studio_processing'
            waveform = pipeline.process(pcm).waveform
            if self._cancel.is_set():
                return
            self._check_fresh(stamp)
            if (not isinstance(waveform, np.ndarray) or waveform.dtype != np.float32 or
                    waveform.shape != pcm.shape or not np.isfinite(waveform).all()):
                raise ValueError('Expected finite signed stereo Studio waveform')
            offset = 0
            while offset < len(waveform):
                if used == 0:
                    # Keep continuity against the previous frame's first PCM
                    # even while the writer moves it from queue to transport.
                    if (self.track_frame_assembly and oldest is not None and
                            self._clock() >= oldest + self._stale):
                        raise RuntimeError('HID haptics audio input expired')
                    oldest = stamp
                    self._assembling_oldest = oldest
                    if self.track_frame_assembly:
                        self._wake.set()
                count = min(len(waveform) - offset, len(frame) - used)
                frame[used:used + count] = waveform[offset:offset + count]
                offset += count
                used += count
                if used == len(frame):
                    self._capture_stage = 'enqueue'
                    ready_at = self._clock()
                    if self.track_frame_assembly and ready_at >= oldest + self._stale:
                        raise RuntimeError('HID haptics audio input expired')
                    try:
                        self._queue.put_nowait((oldest, ready_at, frame))
                    except queue.Full:
                        raise RuntimeError('HID audio output queue overrun') from None
                    self._assembling_oldest = None
                    self._wake.set()
                    frame = np.empty_like(frame)
                    used = 0

    def _write(self, target):
        try:
            if self._cancel.is_set():
                return
            self._transport = self._make_transport(target)
            frames = self._transport.frame_samples
            if type(frames) is not int or not 0 < frames < self._stale * SAMPLE_RATE:
                raise ValueError('Invalid HID report duration for the selected expiry interval')
            self._frame_samples = frames
            history = deque(maxlen=getattr(self._transport, 'lookback_reports', 0))
            period = frames / SAMPLE_RATE
            prepare_next = getattr(self._transport, 'prepare_next_write', None)
            self._queue = _FrameQueue(maxsize=math.ceil(self._stale / period))
            # Two complete reports absorb normal capture/OS batching. Once the
            # queue exceeds this or 40 ms, trim whole unsent reports to stay
            # aligned with live audio. A hard overrun or actual expiry stops.
            queue_target = max(2, math.ceil(.040 / period))
            prefer_current = getattr(self._transport, 'prefer_current_frame', False)
            if self._cancel.is_set():
                return
            self._wire_stage = 'device_open'
            self._transport.open(self._wire_cancelled)
            self._opened.set()
            while not self._cancel.is_set():
                self._wire_stage = 'audio_deadline'
                self._wake.clear()
                if self._cancel.is_set():
                    break
                now = self._clock()
                deadline = self._wait_deadline()
                if deadline is not None and now >= deadline:
                    # APEX can outlive the old FIR window while timely new
                    # audio queues. Discard that queue and all encoder history;
                    # only the next complete frame may reach the wire.
                    if self._deadline is not None and self._discard_if_continuous():
                        self._transport.reset_encoder()
                        history.clear()
                        self._wire_due = None
                        continue
                    raise RuntimeError('HID haptics audio input expired')
                if self._queue.empty():
                    self._wake.wait(None if deadline is None else max(0., deadline - now))
                    continue
                due = self._wire_due
                if due is not None and now < due:
                    # Python's Windows sleep uses a high-resolution timer.
                    # Bound cancellation latency while pacing queued reports.
                    time.sleep(min(.003, due - now))
                    continue
                skipped = 0
                stamp, ready_at, waveform = self._queue.get_nowait()
                while self._queue.qsize() >= queue_target or (
                        prefer_current and now - ready_at >= period and not self._queue.empty()):
                    # A newer complete ERM frame can describe silence after a
                    # hit. Do not start an entire 40-ms buzz one period late.
                    self._validate_frame(stamp, ready_at)
                    skipped += 1
                    stamp, ready_at, waveform = self._queue.get_nowait()
                if skipped:
                    self.skipped_reports += skipped
                    history.clear()
                    reset = getattr(self._transport, 'reset_encoder', None)
                    if reset is not None:
                        reset()
                oldest = history[0] if history else stamp
                self._validate_frame(oldest, ready_at)
                if self._cancel.is_set():
                    break
                # Only this writer owns encoder history. Apply to one complete
                # report, keeping the original PCM and FIR deadline.
                curve = self.curves.take()
                if curve is not None:
                    self._wire_stage = 'curve_update'
                    self._transport.set_curve(curve)
                    if self._cancel.is_set():
                        break
                    self._check_fresh(oldest)
                self._wire_stage = 'device_write'
                if self._transport.write_waveform(waveform) is False:
                    # APEX identity check completed in place of this report.
                    self.skipped_reports += 1
                    self._identity_skips += 1
                    self._transport.reset_encoder()
                    history.clear()
                    self._wire_due = None
                    continue
                writes, previous, _, _, longest = self._write_stats
                returned = self._clock()
                gap = None if previous is None else returned - previous
                self._write_stats = (writes + 1, returned, oldest, gap,
                                     gap if longest is None else max(longest, gap))
                history.append(stamp)
                if prepare_next is not None and prepare_next(period):
                    self._transport.reset_encoder()
                    history.clear()
                    self._wire_due = None
                    continue
                # Anchor to the sample clock across sub-ms scheduling jitter.
                # After a long stall rebase; never drain the backlog in a burst.
                nominal = (now if due is None else due) + period
                completed = self._clock()
                self._wire_due = max(nominal, completed + period - min(.001, period * .1))
        except Exception as exc:
            self._record(exc, self._wire_stage, stop_workers=True)
        finally:
            self.request_stop()
            self._opened.set()
            self._clean_output()

    def _clean_output(self):
        if self._transport is not None:
            try:
                stage = 'neutral'
                if self._transport.neutral() is False:
                    raise OSError('neutral command unconfirmed')
                route = self.settings.get('diagnostic_route')
                cleanup = None
                # The first fault may be a timeout *during* close. Snapshot
                # before releasing the receiver, even on a normal Stop.
                if route == 'apex6pro' and isinstance(self._transport, _ApexWaveformTransport):
                    cleanup = dict(apex=self._apex_snapshot(self._transport))
                elif route in ('switch_haptics', 'switch_rotary'):
                    cleanup = dict(neutral_write=self._switch_neutral_status(self._transport))
                stage = 'device_close'
                if self._transport.close() is False:
                    raise OSError('handle close unconfirmed')
            except Exception as exc:
                self._record(exc,stage,'HID 출력 정리 실패: ')
            else:
                self._transport = None
                if cleanup is not None:
                    try:
                        cleanup.update(stage='cleanup_result', session=self._session_started,
                                       generation=getattr(self.gains.lease, 'generation', None),
                                       utc_ms=diag.utc_ms(), monotonic_qpc=self._clock(), handle_closed=True)
                        self._publish_cleanup(route, completed=cleanup)
                    except Exception as exc:
                        self._diagnostic_error(exc)

    def _publish_cleanup(self, route, *, incident_started=False, completed=None):
        # Capture close and close timeout can also race the output worker.
        # Publish at most once, after the first error entered the fault queue.
        with self._errors_lock:
            if incident_started:
                self._incident_started = True
            if completed is not None:
                self._output_cleanup = completed
            if not self._incident_started or self._output_cleanup is None:
                return
            cleanup, self._output_cleanup = self._output_cleanup, None
        diag.publish_fault(route, self.settings.get('output_device'), cleanup)

    def _clean_capture(self):
        if self._capture is not None:
            try:
                if self._capture.close() is False:
                    raise OSError('capture close unconfirmed')
            except Exception as exc:
                self._record(exc,'capture_close','오디오 입력 정리 실패: ')
            else:
                self._capture = None

    def _retry_cleanup(self):
        self._clean_output()
        self._clean_capture()

    def _report_timeout(self, stage):
        if stage not in self._reported_timeouts:
            self._reported_timeouts.add(stage)
            self._record(TimeoutError('HID worker did not finish before the close timeout'), stage)

    def close(self):
        self.request_stop()
        with self._lifecycle:
            if self._thread is not None:
                self._thread.join(self._close_timeout)
                if self._thread.is_alive():
                    self._report_timeout('stop_wait')
                    return False
            if self._retry is None and (self._transport is not None or self._capture is not None):
                if not self._reported:
                    self._reported = True
                    return False
                candidate = threading.Thread(target=self._retry_cleanup, name='hid-audio-cleanup', daemon=True)
                candidate.start()
                self._retry = candidate
            if self._retry is not None:
                self._retry.join(self._close_timeout)
                if self._retry.is_alive():
                    self._report_timeout('cleanup_wait')
                    return False
                self._retry = None
            return self._transport is None and self._capture is None


class SwitchHapticsBackend(HidHapticsBackend):
    track_frame_assembly = True

    def make_transport(self, target):
        from switch_haptics import make_transport
        mode = self.settings.get('motor_mode', 'linear')
        if 'curve' not in self.settings:
            return make_transport(target, mode)
        return make_transport(target, mode, curve=self.settings['curve'])


class Apex6ProBackend(HidHapticsBackend):
    def _discard_if_continuous(self):
        if self._cancel.is_set():
            return False
        for _ in range(self._queue.qsize()):
            stamp, ready_at, _waveform = self._queue.get_nowait()
            # Each link must have been complete and fresh at the old deadline.
            # Already aged-out intermediate samples are discarded, never sent.
            if ready_at >= self._deadline or ready_at >= stamp + self._stale:
                raise RuntimeError('HID haptics audio input expired')
            self._deadline = stamp + self._stale
            self.skipped_reports += 1
            if self._wire_stage == 'device_identity':
                self._identity_skips += 1
        return not self._wire_cancelled()

    def _during_identity(self):
        # No grip writes until the same controller answers.
        self._wire_stage = 'device_identity'
        return not self._discard_if_continuous()

    def make_transport(self, target):
        from apex_haptics import DEFAULT_GRIP_BOOST
        from xinput_pipeline import WAVEFORM_CURVE_DEFAULT
        return _ApexWaveformTransport(target, self.settings.get('grip_boost', DEFAULT_GRIP_BOOST),
                                      self._during_identity, curve=self.settings.get('curve', WAVEFORM_CURVE_DEFAULT))
