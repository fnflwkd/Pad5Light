"""Worker adapter for the caller-stepped Bridge capture engine.

The product uses a real Studio-style renderer with explicit endpoint selection
and conditional raw-mode preflight. Simulations require explicit test injection.
The worker owns construction, prepare/start/step and cleanup. request_stop only
latches cancellation, while close waits for that owner and retains failed debt.
CapturePacket timestamps pass through unchanged to the existing engine.
"""
from copy import deepcopy
import math
import threading

from unified_session import BackendState


BRIDGE_WAITING = '오디오 입력 대기'
BRIDGE_UNAVAILABLE_REASON = (
    'Bridge 출력 설정에서 장치를 다시 찾으세요. 수동 raw 확인이 표시되면 '
    'Reactive OFF와 다른 진동 중지를 확인하세요. 실기 호환성은 미검증입니다.'
)


class BridgeBackend:
    """One-shot UnifiedSession backend; tests explicitly inject an engine factory.

    engine_factory receives input_timeout/max_packet_frames keyword arguments.
    Its constructor must do no I/O; methods follow BridgeCaptureEngine. The
    factory may inject the offline transport, synthetic capture and QPC clock.
    No simulation is imported or selected by production/default construction.

    close_timeout bounds waiting, not driver I/O. A blocked read/write/close
    leaves this owner retained and no new session may start. A later explicit
    close retries a completed but unconfirmed cleanup on a fresh worker.
    """
    unavailable_reason = ''  # A configured live route validates on its worker.

    def __init__(self, settings, *, engine_factory=None, close_timeout=4.0):
        from live_gain import GainMailbox
        self.gains = GainMailbox()
        self.settings = deepcopy(dict(settings))
        self._engine_factory = engine_factory
        self._close_timeout = self._positive(close_timeout, 'close_timeout')
        self._poll_interval = .005
        if engine_factory is not None or self.settings.get('expected_output'):
            self._poll_interval = self._positive(self.settings.get('poll_interval', .005), 'poll_interval')
            timeout = self._positive(self.settings.get('input_timeout'), 'input_timeout')
            frames = self.settings.get('max_packet_frames')
            if type(frames) is not int or frames <= 0:
                raise ValueError('max_packet_frames must be a positive integer')
            if self._poll_interval > timeout:
                raise ValueError('poll_interval must not exceed input_timeout')
            if type(self.settings.get('temporary_settings', False)) is not bool:
                raise ValueError('temporary_settings must be bool')
        self.engine = None
        self._lock = threading.RLock()
        self._close_lock = threading.Lock()
        self._cancelled = threading.Event()
        self._lease = None
        self._cancel_registration = None
        self._thread = None
        self._started = False
        self._cleanup_complete = True
        self._failure_reported = False
        self._state = BackendState(message='Bridge 준비 대기 · 조건부 출력 / 실기 미검증')

    @property
    def battery_source(self):
        return getattr(self.engine, 'battery_source', None)

    def request_gains(self, intensity, haptics_gain):
        self.gains.lease = self._lease
        return self.gains.offer(intensity, haptics_gain)

    @staticmethod
    def _positive(value, name):
        if (isinstance(value, bool) or not isinstance(value, (float, int))
                or not math.isfinite(value) or value <= 0):
            raise ValueError(name + ' must be finite and positive')
        return float(value)

    def _is_cancelled(self):
        return self._cancelled.is_set() or (self._lease is not None and self._lease.cancelled.is_set())

    def _set(self, *, ready=False, finished=False, message='', error=None):
        with self._lock:
            if ready and self._is_cancelled():
                return  # A step returning after Stop must not restore its status.
            self._state = BackendState(ready=ready, finished=finished, message=message,
                                       error=self._state.error if error is None else error)

    def start(self, lease):
        with self._lock:
            if self._started or self._cancelled.is_set() or lease.cancelled.is_set():
                return False
            self._started = True
            self._lease = lease
            # Synchronously latch the engine's cancellation at lease invalidation,
            # including a blocked read/DSP return before coordinator close runs.
            self._cancel_registration = lease.register_cancel_callback(self.request_stop)
            self._cleanup_complete = False
            self._thread = threading.Thread(target=self._run, name='bridge-capture', daemon=True)
            self._set(message='Bridge 대상·설정·계약 확인 중')
            try:
                self._thread.start()
            except Exception:
                self._thread = None
                self._cleanup_complete = True
                lease.unregister_cancel_callback(self._cancel_registration)
                self._cancel_registration = None
                self._set(finished=True, message='Bridge worker 시작 실패')
                raise
            return True

    def request_stop(self):
        self._cancelled.set()
        with self._lock:
            engine = self.engine
            state = self._state
            self._state = BackendState(finished=state.finished, message='Bridge 종료 대기', error=state.error)
        if engine is not None:
            # BridgeCaptureEngine.request_stop does not wait on read/DSP/write.
            engine.request_stop()

    def snapshot(self):
        # GUI/coordinator polling never calls capture, DSP or transport code.
        with self._lock:
            state = self._state
            if state.ready and self._is_cancelled():
                return BackendState(finished=state.finished, message='Bridge 취소됨', error=state.error)
            return state

    def _remember_engine_state(self):
        state = self.engine.snapshot()
        errors = [state.error] if state.error else []
        errors.extend(str(error) for error in state.cleanup_errors)
        detail = '\n'.join(errors)
        if self.settings.get('companion') and '-9999' in detail:
            # PortAudio's generic host error is not proof of a USB mode change.
            detail = ('Bridge 오디오 오류 · USB 모드 전환 또는 연결을 확인하세요. '
                      '정리 미완료 시 정리 재시도 후 패드가 준비되면 다시 찾으세요.\n' + detail)
        if detail:
            with self._lock:
                previous = self._state.error
            self._set(error=previous if detail in previous else '\n'.join(filter(None, (previous, detail))))
        return state

    def _run(self):
        try:
            if self._is_cancelled():
                return
            if self._engine_factory is None:
                if not self.settings.get('expected_output') or (
                        self.settings.get('manual_raw_confirmed') is not True
                        and self.settings.get('bridge_inspection') is None):
                    self._set(error=BRIDGE_UNAVAILABLE_REASON)
                    return
                from bridge_live_device import create_live_engine
                engine = create_live_engine(self.settings, input_timeout=self.settings['input_timeout'],
                                             max_packet_frames=self.settings['max_packet_frames'], gains=self.gains)
            else:
                engine = self._engine_factory(input_timeout=self.settings['input_timeout'],
                                              max_packet_frames=self.settings['max_packet_frames'])
            with self._lock:
                self.engine = engine
            if self._is_cancelled():
                return
            request = engine.prepare(self.settings['capture'], self.settings['controls'], self.settings['studio'])
            self._remember_engine_state()
            if request is None or self._is_cancelled():
                return
            token = engine.start(request, temporary_settings=self.settings.get('temporary_settings', False))
            state = self._remember_engine_state()
            if token is None or self._is_cancelled() or not state.running:
                return
            while not self._is_cancelled():
                # A tick is required even with no PCM to enforce expiry and
                # revalidate the original binding; never wait for an input event.
                block = engine.step(token)
                state = self._remember_engine_state()
                if not state.running or state.cleanup_pending:
                    break
                # Waiting still owns the active route. A single empty poll or
                # partial packet does not, by itself, establish an input gap.
                if getattr(engine, 'waiting_for_input', False) is True:
                    message = BRIDGE_WAITING
                elif self._engine_factory is not None:
                    message = 'Bridge 테스트 주입 실행 중 · 실기 미검증'
                else:
                    check = ('Companion 병용 · 오디오 전용' if self.settings.get('companion')
                             else '수동 확인' if self.settings.get('manual_raw_confirmed') else '초기 설정 확인')
                    message = f'Bridge PCM 출력 중 · {check} / 실기 미검증'
                self._set(ready=True, message=message)
                # A completed packet is already paced by capture/render I/O.
                # Sleeping again can fall behind high-rate source blocks. Poll
                # only while input is absent; cancellation is checked each step.
                if (block is None and getattr(engine, 'loopback_progress', False) is not True
                        and self._cancelled.wait(self._poll_interval)):
                    break
        except BaseException as exc:
            self._set(error=f'{type(exc).__name__}: {exc}')
        finally:
            self._finish_cleanup(preserve_failed_attempt=True)

    def _finish_cleanup(self, *, preserve_failed_attempt=False):
        complete = self.engine is None
        try:
            if self.engine is not None:
                state = self._remember_engine_state()
                # The engine itself may already have attempted cleanup after a
                # read/contract failure. Do not hide that failed ownership barrier
                # with an automatic retry during this same transition.
                if preserve_failed_attempt and state.phase == 'cleanup_failed':
                    complete = False
                else:
                    complete = self.engine.close() is True
                    state = self._remember_engine_state()
                    complete = complete and not state.cleanup_pending
        except BaseException as exc:
            complete = False
            with self._lock:
                prior = self._state.error
            self._set(error='\n'.join(filter(None, (prior, f'Bridge 정리 실패: {type(exc).__name__}: {exc}'))))
        with self._lock:
            self._cleanup_complete = complete
            error = self._state.error
            if not complete and not error:
                error = 'Bridge 캡처/출력 정리 미확인'
            self._state = BackendState(finished=True, error=error,
                                       message=('Bridge PC 출력 정리 완료 · 동글 잔류 미확인' if complete
                                                else 'Bridge 정리 미완료'))
            registration = self._cancel_registration if complete else None
            if complete:
                self._cancel_registration = None
        if registration is not None:
            self._lease.unregister_cancel_callback(registration)

    def close(self):
        with self._close_lock:
            self.request_stop()
            with self._lock:
                thread = self._thread
                # Retry only after the first failure was reported to the session.
                if (thread is None or not thread.is_alive()) and not self._cleanup_complete and self._failure_reported:
                    self._failure_reported = False
                    try:
                        thread = threading.Thread(target=self._finish_cleanup, name='bridge-cleanup', daemon=True)
                        self._thread = thread
                        thread.start()
                    except Exception as exc:
                        # An unstarted Thread cannot be joined. Retain the same
                        # engine's cleanup debt, but allow another explicit stop
                        # to allocate a fresh worker instead of getting stuck on
                        # "cannot join thread before it is started" forever.
                        self._thread = None
                        self._failure_reported = True
                        detail = f'Bridge 정리 worker 시작 실패: {type(exc).__name__}: {exc}'
                        prior = self._state.error
                        self._set(finished=True, message='Bridge 정리 재시도 필요',
                                  error=prior if detail in prior else '\n'.join(filter(None, (prior, detail))))
                        return False
            if thread is not None and thread is not threading.current_thread():
                thread.join(self._close_timeout)
            with self._lock:
                if thread is not None and thread.is_alive():
                    # No worker is duplicated while a previous operation blocks.
                    self._set(error=self._state.error or 'Bridge worker 종료 대기 · 소유권 유지')
                    return False
                if not self._cleanup_complete:
                    self._failure_reported = True
                return self._cleanup_complete
