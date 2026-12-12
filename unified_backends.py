"""Thin adapters: preserve each engine's capture/DSP/transport boundary.

Imports are route-local: XInput does not create or inspect a Studio device.
The offline HapticSession/CaptureHapticsEngine contracts remain independent;
no real game-rumble input or Flydigi trigger transport exists to attach here.
"""
import threading
from unified_session import BackendState


class DS5Backend:
    def __init__(self, settings, *, engine_factory=None):
        if engine_factory is None:
            from audio import Engine
            engine_factory = Engine
        self.engine = engine_factory(**settings)
        self._cleanup_error = ''
        self._cleanup_failure_reported = False

    def start(self, lease):
        self._lease = lease
        self.engine.stop_event = lease.cancelled
        if not lease.cancelled.is_set():
            self.engine.start()

    def request_stop(self):
        self.engine.stop_event.set()

    def snapshot(self):
        engine = self.engine
        alive = engine.thread is not None and engine.thread.is_alive()
        return BackendState(ready=alive and engine.phase == 'running' and engine.transport_ready,
                            finished=engine.finished.is_set() or (engine.thread is not None and not alive),
                            message=engine.status,
                            error=self._cleanup_error or (engine.status if engine.errors and not alive else ''))

    def close(self):
        self.request_stop()
        if self.engine.thread is not None:
            self.engine.thread.join(4.)
            if self.engine.thread.is_alive():
                self._cleanup_error = 'DS5Light 오디오 스레드 종료 대기'
                return False
        failures = []
        if self.engine.cleanup_error and not self._cleanup_failure_reported:
            # The worker already attempted cleanup. Report that failed barrier
            # before a later explicit close is allowed to retry the same owner.
            failures.append(self.engine.cleanup_error)
        else:
            complete = self.engine.cleanup_resources()
            if not complete or self.engine.cleanup_error:
                failures.append(self.engine.cleanup_error or 'DS5Light 오디오 자원 종료 미확인')
        if self.engine.process_pid:
            from process_audio import recover_pending
            process_errors = []
            stream_error = ''
            try:
                if self.engine.process_stream is not None:
                    self.engine.process_stream.close()
            except Exception as exc:
                stream_error = str(exc)
            try:
                recover_pending()
            except Exception as exc:
                process_errors.append(str(exc))
            if stream_error:
                # Registry recovery may release the handle in this same call.
                # Preserve the failed close result before any explicit retry.
                process_errors.append(stream_error)
            stream = self.engine.process_stream
            if stream is not None and getattr(stream, 'cleanup_complete', False) is not True and not stream_error:
                process_errors.append('게임 캡처 소유자 종료 미확인')
            if process_errors:
                failures.append('게임 캡처 종료: ' + '; '.join(process_errors))
        guard = self.engine.guard
        if guard is not None:
            try:
                guard.close()
                if guard.monitor is not None and guard.monitor.is_alive():
                    failures.append('Studio 상태 감시 종료 대기')
            except Exception as exc:
                failures.append('Studio 상태 감시 종료: ' + str(exc))
        self._cleanup_error = '\n'.join(failures)
        if failures:
            self._cleanup_failure_reported = True
        return not failures


class XInputBackend:
    def __init__(self, settings, *, engine_factory=None, diagnostics=None):
        from live_gain import CurveMailbox, GainMailbox
        self.gains = GainMailbox()
        self.curves = CurveMailbox()
        if engine_factory is None:
            from xinput_engine import XInputEngine
            from xinput_pipeline import HapticsPipeline
            from xinput_diagnostics import default_log
            engine_factory = lambda: XInputEngine(pipeline_factory=self.gains.wrap(HapticsPipeline, curves=self.curves),
                                                  diagnostics=diagnostics or default_log)
        self.engine = engine_factory()
        self.settings = dict(settings)
        self.battery_source = self.settings.get('slot')
        self._start_lock = threading.Lock()
        self._cancelled = False
        self._cleanup_failure_reported = False

    def start(self, lease):
        with self._start_lock:
            if not self._cancelled and not lease.cancelled.is_set():
                self.gains.lease = self.curves.lease = lease
                self.engine.start(**self.settings, cancellation=lease.cancelled, generation=lease.generation)

    def request_gains(self, intensity, haptics_gain):
        return self.gains.offer(intensity, haptics_gain)

    def request_curve(self, curve):
        return not self._cancelled and self.curves.offer(curve)

    def request_stop(self):
        with self._start_lock:
            self._cancelled = True
            # Cancellation cannot be cleared by a later start on this adapter.
            self.engine._cancel.set()

    def snapshot(self):
        state = self.engine.snapshot()
        with self.engine._lock:
            output = self.engine._output
        ready = state.running and output is not None and output.snapshot().armed
        return BackendState(ready=ready, finished=not self.engine.busy,
                            message=state.message, error=state.error)

    def close(self):
        self.request_stop()
        # Join the worker without automatically consuming the cleanup failure
        # it has just retained. Standalone XInputEngine.close keeps its own API;
        # the unified owner reports one failed handoff before explicit retry.
        self.engine.stop()
        thread = self.engine._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(3.)
        if self.engine.busy:
            return False
        with self.engine._lock:
            pending = self.engine._pending_output is not None or self.engine._pending_capture is not None
        if pending and not self._cleanup_failure_reported:
            self._cleanup_failure_reported = True
            return False
        return self.engine.close()
