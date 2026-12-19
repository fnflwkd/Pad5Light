"""Thin capture -> shared processing -> XInput coordinator; no Studio device."""
from dataclasses import dataclass, replace
import threading
import time
import numpy as np
from xinput_capture import CaptureSession
from xinput_output import RumbleOutput, XInputBackend
from xinput_diagnostics import default_log, exception_fields, finite_or_none, settings_values
from xinput_receiver import ReceiverTrace
from xinput_pipeline import HapticsPipeline


@dataclass(frozen=True)
class EngineStatus:
    running: bool = False
    message: str = '정지됨'
    error: str = ''
    packets: int = 0
    peak: float = 0.
    processing_ms: float = 0.
    low: float = 0.
    high: float = 0.


class XInputEngine:
    def __init__(self, *, capture_factory=CaptureSession, pipeline_factory=HapticsPipeline,
                 output_factory=RumbleOutput, diagnostics=default_log):
        self._capture_factory = capture_factory
        self._pipeline_factory = pipeline_factory
        self._output_factory = output_factory
        self._lock = threading.Lock()
        self._cleanup_lock = threading.Lock()
        self._close_lock = threading.Lock()
        self._closing = False
        self._cancel = threading.Event()
        self._thread = None
        self._output = None
        self.capture_format = None
        self._pending_capture = None
        self._pending_output = None
        self._status = EngineStatus()
        self._external_cancel = None
        self._receiver = None
        self.diagnostics = diagnostics
        self._trace = None

    def _is_cancelled(self):
        return self._cancel.is_set() or (self._external_cancel is not None and self._external_cancel.is_set())

    def snapshot(self):
        with self._lock:
            if self._status.running and self._receiver:
                state = self._receiver.state
                label = {'starting':'준비 중', 'observing':'관찰 중',
                         'E_start_5':'권한 부족 · 관리자 권한으로 다시 실행'}.get(state, state)
                return replace(self._status, message=f'{self._status.message} · 리시버 USB {label}')
            return self._status

    def _set(self, **values):
        with self._lock:
            self._status = EngineStatus(**values)

    @property
    def busy(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, capture, controls, studio, motors, slot, *, cancellation=None, generation=None):
        with self._lock:
            if self._closing:
                raise RuntimeError('출력 종료 처리가 완료될 때까지 기다려 주세요')
            if self.busy:
                raise RuntimeError('이전 캡처가 종료될 때까지 기다려 주세요')
            self._cancel.clear()
            self._external_cancel = cancellation
            self._status = EngineStatus(running=True, message='오디오와 분석 준비 중')
            try:
                self._thread = threading.Thread(target=self._run, args=(capture, controls, studio, motors, slot, generation),
                                                name='XInputLight-capture', daemon=True)
                self._thread.start()
            except Exception as exc:
                # A Thread whose start failed cannot be joined. No worker has
                # acquired output/capture ownership, so preserve any older
                # pending cleanup and restore a closable stopped state.
                self._thread = None
                self._cancel.set()
                self._status = EngineStatus(message='작업 시작 실패', error=f'{type(exc).__name__}: {exc}')
                trace = self.diagnostics.begin(slot, dict(capture_mode=getattr(capture, 'mode', None),
                                               update_ms=getattr(motors, 'update_ms', None),
                                               stale_ms=getattr(motors, 'stale_ms', None)), generation)
                trace.fault('capture_worker_start', **exception_fields(exc))
                trace.finish()
                raise

    def stop(self):
        self._cancel.set()
        with self._lock:
            output = self._output
        if output is not None:
            output.stop('사용자 정지')

    def close(self, timeout=3.):
        # Reject start throughout cancellation, join and pending-owner cleanup.
        # Otherwise a concurrent start can clear the cancellation event between
        # stop() and join(), allowing new motor output during a close request.
        with self._close_lock:
            with self._lock:
                self._closing = True
            try:
                self.stop()
                if self._thread:
                    self._thread.join(timeout)
                if self.busy:
                    return False
                errors = self._retry_pending_cleanup()
                if errors:
                    with self._lock:
                        error = self._status.error
                        for message in errors:
                            if message not in error:
                                error = (error + '\n' + message).strip()
                        self._status = replace(self._status, message='오류로 정지됨', error=error)
                with self._lock:
                    return (not self.busy and self._pending_output is None and self._pending_capture is None
                            and self._receiver is None)
            finally:
                with self._lock:
                    self._closing = False

    @staticmethod
    def _output_cleanup_confirmed(state):
        # Prior disconnect/error text can remain after a successful zero retry.
        # A confirmed absent endpoint cannot accept zero: allow closing without
        # pretending its last successful motor values were zero. Generic errors
        # still retain the owner for retry and block starting a new output.
        stopped = state.low_frequency == state.high_frequency == 0 and not getattr(state, 'zero_pending', False)
        absent = getattr(state, 'endpoint_absent', False)
        return not state.armed and state.closed and (stopped or absent)

    def _stop_receiver(self, receiver, timeout=0.):
        try:
            if receiver.stop(timeout=timeout) is True:
                self._receiver = None
                return True
        except Exception as exc:
            if self._trace:
                self._trace.fault('receiver_cleanup', **exception_fields(exc))
        return False

    def _retry_pending_cleanup(self):
        errors = []
        with self._cleanup_lock:
            with self._lock:
                output, capture, receiver = self._pending_output, self._pending_capture, self._receiver
            if output is not None:
                try:
                    # RumbleOutput.close is idempotent; stop deliberately retries
                    # a failed zero even when its worker is already closed.
                    output.stop('출력 종료 재시도')
                    output.close()
                    state = output.snapshot()
                    if not self._output_cleanup_confirmed(state):
                        raise RuntimeError(state.error or '모터 0 출력/종료가 확인되지 않았습니다')
                except Exception as exc:
                    if self._trace:
                        self._trace.fault('output_cleanup_retry', **exception_fields(exc))
                    errors.append('이전 출력 정리 미완료: ' + str(exc))
                else:
                    with self._lock:
                        self._pending_output = None
            if capture is not None:
                try:
                    capture.close()
                except Exception as exc:
                    if self._trace:
                        self._trace.fault('capture_cleanup_retry', **exception_fields(exc))
                    errors.append('이전 캡처 정리 미완료: ' + str(exc))
                else:
                    with self._lock:
                        self._pending_capture = None
            if receiver is not None:
                if not self._stop_receiver(receiver):
                    errors.append('이전 USB 관찰 도구 종료 미확인')
            if (output or capture or receiver) and self._trace:
                self._trace.record('cleanup_retry', output_pending=self._pending_output is not None,
                                   capture_pending=self._pending_capture is not None,
                                   helper_pending=self._receiver is not None)
                self._trace.checkpoint()
        return errors

    def _run(self, config, controls, studio, motors, slot, generation):
        mode = getattr(config, 'mode', None)
        trace = None
        capture = output = receiver = None
        error = ''
        packets = 0
        phase = 'startup'
        try:
            # Keep failed output/capture owners until cleanup is confirmed.
            # Never create a new capture or arm a new slot before this succeeds.
            cleanup_errors = self._retry_pending_cleanup()
            if cleanup_errors:
                raise RuntimeError('\n'.join(cleanup_errors))
            if self._is_cancelled():
                return
            trace = self._trace = self.diagnostics.begin(slot, dict(
                capture_mode=mode, device_index=getattr(config, 'device_index', None),
                process_pid=getattr(config, 'process_pid', None), controls=settings_values(controls),
                studio=settings_values(studio), motors=settings_values(motors),
                update_ms=getattr(motors, 'update_ms', None), stale_ms=getattr(motors, 'stale_ms', None)), generation)
            trace.record('start', capture_mode=mode)
            phase = 'pipeline_open'
            pipeline = self._pipeline_factory(controls, studio, motors)
            applied_motors = motors
            if self._is_cancelled():
                return
            phase = 'capture_open'
            capture = self._capture_factory(config)
            if isinstance(capture, CaptureSession):
                capture.trace = trace
            trace.stage('capture', phase)
            capture.open()
            device = getattr(capture, 'device', None) or {}
            requested = getattr(config, 'process_channels', None) if mode == 'process' else None
            source = dict(capture_mode=mode, source_rate=getattr(capture, 'source_rate', None),
                          source_channels=getattr(capture, 'source_channels', None),
                          channel_mask=device.get('channel_mask'),
                          process_requested_mask={2: 3, 6: 0x3f, 8: 0x63f}.get(requested),
                          timestamp_source={'process': 'wasapi_first_frame', 'device': 'device_queue_estimate'}.get(mode),
                          channel_mix={k: getattr(config, k, None) for k in ('rear', 'center', 'lfe', 'limiter')})
            trace.metadata.update(source, device_index=device.get('index', trace.metadata['device_index']))
            trace.record('capture_opened', **source)
            if self._is_cancelled():
                return
            phase = 'output_open'
            output = self._output_factory(update_interval=motors.update_ms / 1000,
                                          stale_timeout=motors.stale_ms / 1000)
            if isinstance(output, RumbleOutput):
                output.bind_cancellation(self._cancel, self._external_cancel, trace.faulted)
                output.attach_trace(trace)
            if isinstance(getattr(output, 'backend', None), XInputBackend):
                receiver = ReceiverTrace(slot)
                self._receiver = receiver
                trace.observer = receiver
                receiver.start()
            # Stop and arm serialize here so Stop during startup cannot re-arm.
            with self._lock:
                if self._is_cancelled():
                    return
                phase = 'output_arm'
                output.arm(slot)
                if self._is_cancelled():
                    return
                self._output = output
                if isinstance(capture, CaptureSession):
                    # Give the UI a single immutable snapshot, never the stream or a device handle.
                    self.capture_format = ('' if mode == 'process' else device.get('name'), source['source_channels'])
            self._set(running=True, message='입력 대기 중 · 무음에서는 진동하지 않습니다')
            while not self._is_cancelled():
                trace.stage('engine', 'output_snapshot')
                state = output.snapshot()
                if not state.armed:
                    phase = 'stale input' if state.reason == 'stale input' else 'output_disarmed'
                    raise RuntimeError(state.error or state.reason)
                phase = 'capture_read'
                trace.stage('engine', phase)
                packet = capture.read()
                # A blocked read may return after Stop or lease cancellation.
                # Do not spend another DSP block processing a retired session.
                if self._is_cancelled():
                    break
                if packet is None:
                    trace.stage('engine', 'waiting_for_input')
                    self._cancel.wait(.002)
                    continue
                if packet.sample_rate != 48000 or packet.channels != 2 or not packet.pcm or len(packet.pcm) % 4:
                    phase = 'pcm_format'
                    raise ValueError('지원하지 않는 캡처 PCM 형식')
                start = time.perf_counter()
                age = start - packet.captured_at
                timing = getattr(capture, 'read_timing', {})
                stamp = finite_or_none(packet.captured_at)
                trace.stage('engine', 'packet_received', captured_qpc=stamp, received_qpc=start, **timing)
                # A blocked availability poll can return a *fresh* packet
                # after the independent watchdog has already sent zero.
                state = output.snapshot()
                if not state.armed:
                    phase = 'output_disarmed'
                    trace.record('packet_rejected', reason=state.reason, captured_qpc=stamp, received_qpc=start, **timing)
                    raise RuntimeError(state.error or state.reason)
                if not 0 <= age < motors.stale_ms / 1000:
                    phase = 'capture_stale' if stamp is not None and age >= 0 else 'capture_invalid_timestamp'
                    trace.record('packet_rejected', reason=phase, captured_qpc=stamp, received_qpc=start, **timing)
                    raise RuntimeError('캡처 입력이 오래되어 출력을 정지했습니다')
                pcm = np.frombuffer(packet.pcm, dtype='<i2').reshape(-1, 2)
                phase = 'dsp'
                trace.stage('engine', phase, captured_qpc=stamp)
                dsp_start = time.perf_counter()
                values, peak = pipeline.process(pcm)
                dsp_end = time.perf_counter()
                processing = getattr(pipeline, 'inner', pipeline)
                current_studio = getattr(processing, 'studio', studio)
                if current_studio is not studio:
                    studio = current_studio
                    trace.metadata['studio'] = settings_values(studio)
                    trace.record('studio_settings', settings=trace.metadata['studio'])
                current_motors = getattr(getattr(processing, 'motors', None), 'settings', motors)
                if current_motors is not applied_motors:
                    applied_motors = current_motors
                    trace.metadata['motors'] = settings_values(applied_motors)
                    trace.record('motor_settings', settings=trace.metadata['motors'])
                trace.record('audio', capture_mode=mode, captured_qpc=stamp, received_qpc=start,
                                    dsp_start_qpc=dsp_start, dsp_end_qpc=dsp_end, dsp_ms=(dsp_end-dsp_start)*1000, **timing,
                                    input_peak_pcm16=max(abs(int(pcm.min())), abs(int(pcm.max()))),
                                    capture_age_ms=round(age*1000, 2), processed_peak=finite_or_none(float(peak)),
                                    requested_low=finite_or_none(float(values[0])),
                                    requested_high=finite_or_none(float(values[1])))
                if self._is_cancelled():
                    break
                phase = 'submit'
                trace.stage('engine', phase, captured_qpc=stamp)
                accepted = output.submit(*values, captured_at=packet.captured_at)
                if not accepted:
                    state = output.snapshot()
                    reason = state.reason if not state.armed else 'out_of_order'
                    trace.record('submit_result', accepted=False, reason=reason, captured_qpc=stamp)
                    if self._is_cancelled():
                        break
                    phase = reason if reason == 'stale input' else 'submit_rejected'
                    raise RuntimeError(state.error or state.reason)
                trace.record('submit_result', accepted=True, reason='accepted', captured_qpc=stamp)
                packets += 1
                self._set(running=True, message='오디오햅틱 실행 중', packets=packets, peak=peak,
                          processing_ms=(time.perf_counter() - start) * 1000, low=values[0], high=values[1])
        except Exception as exc:
            if not self._is_cancelled():
                if trace:
                    trace.fault(phase, **exception_fields(exc))
                error = f'{type(exc).__name__}: {exc}'
        finally:
            self.capture_format = None
            # Stop motors before potentially slow capture/helper cleanup.
            if output is not None:
                output_pending = False
                try:
                    output.close()
                except Exception as exc:
                    output_pending = True
                    trace.fault('output_close', **exception_fields(exc))
                    error = (error + '\n출력 종료: ' + str(exc)).strip()
                try:
                    state = output.snapshot()
                    output_pending |= not self._output_cleanup_confirmed(state)
                    shutdown_error = state.error
                    if shutdown_error and shutdown_error not in error:
                        error = (error + '\n출력 종료: ' + shutdown_error).strip()
                    if output_pending and not shutdown_error:
                        error = (error + '\n출력 종료가 확인되지 않았습니다').strip()
                    if output_pending or shutdown_error:
                        trace.fault('output_cleanup', zero_pending=getattr(state, 'zero_pending', None),
                                    endpoint_absent=getattr(state, 'endpoint_absent', None))
                except Exception as exc:
                    output_pending = True
                    trace.fault('output_status', **exception_fields(exc))
                    error = (error + '\n출력 종료: ' + str(exc)).strip()
                if output_pending:
                    with self._lock:
                        self._pending_output = output
            with self._lock:
                self._output = None
            if capture is not None:
                try:
                    capture.close()
                except Exception as exc:
                    trace.fault('capture_close', **exception_fields(exc))
                    error = (error + '\n캡처 종료: ' + str(exc)).strip()
                    with self._lock:
                        self._pending_capture = capture
            if receiver is not None:
                if not self._stop_receiver(receiver, timeout=.2):
                    trace.record('helper_cleanup_pending', status=receiver.state)
            if trace:
                trace.record('end', error=bool(error), packets=packets, stop_requested=self._is_cancelled(),
                             output_pending=self._pending_output is not None, capture_pending=self._pending_capture is not None,
                             helper_pending=self._receiver is not None)
                trace.finish()
            self._set(message='오류로 정지됨' if error else '정지됨', error=error, packets=packets)
