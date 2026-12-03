"""Exclusive audio-only HID output. Each start binds one selected device.

Capture and Studio DSP run on one worker. The other worker alone opens, writes
and neutralizes the transport. A stalled read or DSP cannot renew its deadline.
One wire frame retains the oldest original QPC of its constituent PCM blocks.
"""
from collections import deque
from copy import deepcopy
from dataclasses import replace
import math
from numbers import Real
import queue
import threading
import time

import numpy as np
import rumble_diagnostics as diag

from live_gain import GainMailbox
from studio_pipeline import StudioPipeline
from unified_session import BackendState
from xinput_capture import CaptureSession, SAMPLE_RATE


class _ApexWaveformTransport:
    frame_samples = 384  # 8 ms of 48 kHz stereo input per receiver report.
    lookback_reports = 2  # The decimator uses 768 samples preceding this frame.

    def __init__(self, selection, boost_percent, during_identity):
        from apex_haptics import ApexGripEncoder, ApexGripTransport
        self.encoder = ApexGripEncoder(boost_percent)
        self.receiver = ApexGripTransport(selection)
        self.during_identity = during_identity

    def open(self, cancelled):
        self.receiver.open(cancelled)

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
        self._cancel = threading.Event()
        self._ready = threading.Event()
        self._opened = threading.Event()
        self._finished = threading.Event()
        self._wake = threading.Event()
        self._errors_lock = threading.Lock()
        self._errors = []
        self._lifecycle = threading.Lock()
        self._thread = None
        self._retry = None
        self._transport = None
        self._capture = None
        self._reported = False
        self._queue = None
        self._frame_samples = 0
        self._first_stamp = None
        self._assembly_deadline = None
        self._deadline = None
        self.skipped_reports = 0
        self._capture_stage = 'setup'
        self._wire_stage = 'setup'
        self._capture_stats = self._write_stats = (0, None)
        self._session_started = time.time_ns()
        self._reported_timeouts = set()

    def start(self, lease):
        with self._lifecycle:
            if self._thread is not None or self._cancel.is_set() or lease.cancelled.is_set():
                return False
            self.gains.lease = lease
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

    def request_gains(self, intensity, haptics_gain):
        return not self._cancel.is_set() and self.gains.offer(intensity, haptics_gain)

    def snapshot(self):
        ready = self._ready.is_set() and not self._cancel.is_set()
        with self._errors_lock:
            error = '\n'.join(self._errors)
        message = '오디오햅틱 실행 중' if ready else '오디오·컨트롤러 세션 준비 또는 정리 중'
        if ready and self.skipped_reports:
            message += f' · 출력 지연으로 건너뛴 패킷 {self.skipped_reports}개'
        return BackendState(ready=ready, finished=self._finished.is_set(), error=error, message=message)

    def _record(self, exc, stage='unknown', prefix=''):
        message = prefix + (str(exc) or type(exc).__name__)
        with self._errors_lock:
            if message not in self._errors:
                self._errors.append(message)
        route = self.settings.get('diagnostic_route')
        if route in ('switch_haptics','switch_rotary','apex6pro') and isinstance(exc,Exception):
            now = time.perf_counter()
            packets, captured = self._capture_stats
            writes, written = self._write_stats
            deadline = self._wait_deadline() if self._wire_stage == 'audio_deadline' else self._deadline
            fault = dict(session=self._session_started, utc_ms=diag.utc_ms(), stage=stage,
                         capture_mode=getattr(self.settings.get('capture'), 'mode', None),
                         capture_stage=self._capture_stage, output_stage=self._wire_stage,
                         deadline_remaining_ms=(None if deadline is None else
                                                round((deadline-self._clock())*1000,1)),
                         exception=diag.describe_error(exc), capture_packets=packets,
                         last_capture_age_ms=None if captured is None else round((now-captured)*1000,1),
                         completed_writes=writes, skipped_reports=self.skipped_reports,
                         last_write_age_ms=None if written is None else round((now-written)*1000,1),
                         expiry_ms=round(self._stale*1000), queue_depth=self._queue.qsize() if self._queue is not None else None)
            diag.publish_fault(route, self.settings.get('output_device'), fault)

    def _check_fresh(self, stamp):
        if (isinstance(stamp, bool) or not isinstance(stamp, Real) or
                not 0 <= self._clock() - stamp < self._stale):
            raise ValueError('HID haptics input timestamp is invalid or expired')

    def _wire_cancelled(self):
        # The transport rechecks this immediately before each ordinary write,
        # including after its own encoding and handshake/pacing waits.
        return self._cancel.is_set() or (self._deadline is not None and self._clock() >= self._deadline)

    def _wait_deadline(self):
        if self._assembly_deadline is not None:
            return self._assembly_deadline
        if self._deadline is not None:
            return self._deadline
        if self._first_stamp is not None:
            return self._first_stamp + self._stale
        return None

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
            if not self._cancel.is_set():
                self._record(exc, self._capture_stage)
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
            self._capture_stats = (self._capture_stats[0]+1, time.perf_counter())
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
                    oldest = stamp
                    if self.track_frame_assembly:
                        # Switch needs four typical PCM packets per report. A
                        # new frame started in time may finish after the last
                        # transmitted frame expires. More fragments of the
                        # same frame never extend its oldest PCM deadline.
                        if self._clock() >= self._wait_deadline():
                            raise RuntimeError('HID haptics audio input expired')
                        self._assembly_deadline = oldest + self._stale
                        self._wake.set()
                count = min(len(waveform) - offset, len(frame) - used)
                frame[used:used + count] = waveform[offset:offset + count]
                offset += count
                used += count
                if used == len(frame):
                    self._capture_stage = 'enqueue'
                    try:
                        self._queue.put_nowait((oldest, self._clock(), frame))
                    except queue.Full:
                        raise RuntimeError('HID audio output queue overrun') from None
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
            self._queue = queue.Queue(maxsize=math.ceil(self._stale / period))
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
            due = None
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
                        due = None
                        continue
                    raise RuntimeError('HID haptics audio input expired')
                if self._queue.empty():
                    self._wake.wait(None if deadline is None else max(0., deadline - now))
                    continue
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
                    self._check_fresh(stamp)
                    skipped += 1
                    stamp, ready_at, waveform = self._queue.get_nowait()
                if skipped:
                    self.skipped_reports += skipped
                    history.clear()
                    reset = getattr(self._transport, 'reset_encoder', None)
                    if reset is not None:
                        reset()
                oldest = history[0] if history else stamp
                self._check_fresh(oldest)
                self._deadline = oldest + self._stale
                if self._cancel.is_set():
                    break
                self._wire_stage = 'device_write'
                if self._transport.write_waveform(waveform) is False:
                    # APEX identity check completed in place of this report.
                    self.skipped_reports += 1
                    self._transport.reset_encoder()
                    history.clear()
                    due = None
                    continue
                self._write_stats = (self._write_stats[0]+1, time.perf_counter())
                history.append(stamp)
                if prepare_next is not None and prepare_next(period):
                    self._transport.reset_encoder()
                    history.clear()
                    due = None
                    continue
                # Anchor to the sample clock across sub-ms scheduling jitter.
                # After a long stall rebase; never drain the backlog in a burst.
                nominal = (now if due is None else due) + period
                completed = self._clock()
                due = max(nominal, completed + period - min(.001, period * .1))
        except Exception as exc:
            if not self._cancel.is_set():
                self._record(exc, self._wire_stage)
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
                stage = 'device_close'
                if self._transport.close() is False:
                    raise OSError('handle close unconfirmed')
            except Exception as exc:
                self._record(exc,stage,'HID 출력 정리 실패: ')
            else:
                self._transport = None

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
        return make_transport(target, self.settings.get('motor_mode', 'linear'))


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
        return not self._wire_cancelled()

    def _during_identity(self):
        # No grip writes until the same controller answers.
        self._wire_stage = 'device_identity'
        return not self._discard_if_continuous()

    def make_transport(self, target):
        from apex_haptics import DEFAULT_GRIP_BOOST
        return _ApexWaveformTransport(target, self.settings.get('grip_boost', DEFAULT_GRIP_BOOST),
                                      self._during_identity)
