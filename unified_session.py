"""Exclusive output-session ownership. No capture, DSP or device I/O here.

Requests during starting/stopping are rejected rather than queued. Stop cancels
the accepted switch, invalidates its lease, and retains failed cleanup owners.
Factories and adapters must not start output in their constructors.
"""
from dataclasses import dataclass
import threading

from unified_routes import HID_MODES, ROUTES, SWITCH_MOTORS


MODES = tuple(ROUTES)


class SessionLease:
    """One-way cancellation and a gate for callbacks belonging to this session."""
    def __init__(self, generation):
        self.generation = generation
        self.input_format = None
        self.cancelled = threading.Event()
        self._lock = threading.RLock()
        self._cancel_lock = threading.Lock()
        self._cancel_callbacks = {}
        self._cancel_errors = []

    def invalidate(self):
        self.cancelled.set()
        with self._cancel_lock:
            callbacks = tuple(self._cancel_callbacks.values())
            self._cancel_callbacks.clear()
        for callback in callbacks:
            self._notify_cancel(callback)
        # Already accepted work belongs to this owner and is joined by close().
        # Cancellation callbacks only latch in-memory state. They must never
        # perform I/O, join workers, acquire a coordinator lock or run user work.
        # Dispatch callbacks use a separate lock and are never awaited here.

    def register_cancel_callback(self, callback):
        """Register a nonblocking memory-only latch; late registration runs now.

        Callbacks run outside both lease locks. A concurrent unregister cannot
        retract a callback already claimed by invalidate; latches are idempotent.
        """
        token = object()
        with self._cancel_lock:
            cancelled = self.cancelled.is_set()
            if not cancelled:
                self._cancel_callbacks[token] = callback
        if cancelled:
            self._notify_cancel(callback)
        return token

    def unregister_cancel_callback(self, token):
        with self._cancel_lock:
            self._cancel_callbacks.pop(token, None)

    def _notify_cancel(self, callback):
        try:
            callback()
        except Exception as exc:
            # One faulty latch must not suppress cancellation of other owners.
            with self._cancel_lock:
                self._cancel_errors.append(f'{type(exc).__name__}: {exc}')

    @property
    def cancellation_errors(self):
        with self._cancel_lock:
            return tuple(self._cancel_errors)

    def dispatch(self, callback, *args, **kwargs):
        with self._lock:
            if self.cancelled.is_set():
                return False
            callback(*args, **kwargs)
            return True


@dataclass(frozen=True)
class BackendState:
    ready: bool = False
    finished: bool = False
    message: str = ''
    error: str = ''


@dataclass(frozen=True)
class SessionStatus:
    selected: str
    active: str | None = None
    phase: str = 'stopped'
    message: str = '정지됨'
    error: str = ''
    cleanup_pending: bool = False
    owner_mode: str | None = None
    generation: int = 0


class UnifiedSession:
    def __init__(self, factories=None, *, selected='ds5light', xinput_diagnostics=None):
        self._check_mode(selected)
        if factories is None:
            from unified_backends import DS5Backend, XInputBackend
            from unified_bridge_backend import BridgeBackend
            from hid_haptics_backend import Apex6ProBackend, SwitchHapticsBackend
            factories = {'ds5light': DS5Backend, 'ds5bridgelight': BridgeBackend,
                         'xinputlight': XInputBackend, 'apex6pro': Apex6ProBackend}
            if xinput_diagnostics is not None:
                factories['xinputlight'] = lambda settings: XInputBackend(settings, diagnostics=xinput_diagnostics)
            for route, motor in SWITCH_MOTORS.items():
                factories[route] = lambda settings, motor=motor: SwitchHapticsBackend(dict(settings, motor_mode=motor))
        self._factories = dict(factories)
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._status = SessionStatus(selected)
        self._owner = None
        self._lease = None
        self._pending = None
        self._thread = None
        self._start_barrier = True

    def set_start_barrier(self, ready, error=''):
        """Main-thread owners report cleanup; this never authorizes a new start.

        Tk-affine Studio/preview/Xbox jobs must finish before the next factory.
        Their UI driver sets False before requesting a transition, then True
        only after cleanup. A late True after Stop cannot restore the request.
        """
        with self._lock:
            self._start_barrier = bool(ready)
            if error:
                self._fail(error)
                if self._thread is None and self._owner is None:
                    self._set(phase='error', message='시작 조건 확인 실패')
            self._wake.set()

    @staticmethod
    def _check_mode(mode):
        if mode not in MODES:
            raise ValueError('Unknown output mode: ' + str(mode))

    def _set(self, **values):
        from dataclasses import replace
        self._status = replace(self._status, **values)

    @property
    def ds5_engine(self):
        with self._lock:
            return getattr(self._owner, 'engine', None) if self._status.owner_mode == 'ds5light' else None

    def snapshot(self):
        with self._lock:
            return self._status

    def battery_source(self, mode, generation):
        """An immutable field (or XInput slot) from the live owner only. No I/O."""
        with self._lock:
            state = self._status
            if (state.phase != 'running' or state.active != mode or state.owner_mode != mode
                    or state.generation != generation or self._lease is None
                    or self._lease.generation != generation or self._lease.cancelled.is_set()):
                return None
            return getattr(self._owner, 'battery_source', None)

    def capture_info(self, mode, generation):
        """Only publish the current running owner's format. Never reopen input."""
        from capture_status import active_capture
        with self._lock:
            state = self._status
            if (state.phase != 'running' or state.active != mode or state.owner_mode != mode
                    or state.generation != generation or self._lease is None
                    or self._lease.generation != generation or self._lease.cancelled.is_set()):
                return None, None
            return active_capture(self._owner), self._lease.input_format

    def unavailable_reason(self, mode):
        """Declared product capability only; selecting/restoring performs no I/O."""
        self._check_mode(mode)
        return getattr(self._factories.get(mode), 'unavailable_reason', '')

    def poll(self):
        return self.snapshot()

    def acknowledge_error(self, generation):
        """A fresh probe may retire only the error from a fully released run."""
        with self._lock:
            if (self._status.generation != generation or self._status.phase not in ('error', 'stopped')
                    or not self._status.error
                    or self._status.cleanup_pending or self._thread is not None
                    or self._owner is not None or self._pending is not None):
                return False
            self._set(phase='stopped', error='', message='정지됨')
            return True

    def select(self, mode):
        self._check_mode(mode)
        with self._lock:
            self._set(selected=mode)

    def start(self, settings):
        with self._lock:
            return self._request(self._status.selected, settings)

    def request_gains(self, mode, generation, intensity, haptics_gain):
        return self._request_live(mode, generation, 'request_gains', intensity, haptics_gain)

    def request_curve(self, mode, generation, curve):
        if mode != 'xinputlight' and mode not in HID_MODES:
            return False
        return self._request_live(mode, generation, 'request_curve', curve)

    def _request_live(self, mode, generation, method, *values):
        """Acknowledge mailbox acceptance only. Never start or reopen an output."""
        with self._lock:
            if (mode not in ROUTES or ROUTES[mode].studio_device or self._status.phase != 'running'
                    or self._status.active != mode or self._status.selected != mode
                    or self._status.owner_mode != mode or type(generation) is not int
                    or self._status.generation != generation or self._lease is None
                    or self._lease.generation != generation or self._lease.cancelled.is_set()):
                return False
            request = getattr(self._owner, method, None)
            return request is not None and request(*values)

    def switch(self, mode, settings, *, channel_request=None):
        self._check_mode(mode)
        with self._lock:
            self._set(selected=mode)
            return self._request(mode, settings, channel_request)

    def _request(self, mode, settings, channel_request=None):
        if self._status.cleanup_pending or self._status.phase in ('starting', 'stopping', 'cleanup_failed'):
            return False
        if self._owner is not None and self._status.active == mode:
            return False
        if mode not in self._factories:
            raise ValueError('No backend for ' + mode)
        generation = self._status.generation + 1
        lease = SessionLease(generation)
        # Snapshot dictionaries at acceptance; GUI edits do not mutate a launch.
        self._pending = (mode, dict(settings), lease, channel_request)
        if self._lease is not None:
            self._lease.invalidate()
        self._set(generation=generation, active=None, error='',
                  phase='stopping' if self._owner is not None else 'starting',
                  message='이전 출력 정리 중' if self._owner is not None else '출력 준비 중')
        self._ensure_worker()
        self._wake.set()
        return True

    def stop(self):
        with self._lock:
            if self._pending is not None:
                self._pending[2].invalidate()
                self._pending = None
            if self._lease is not None:
                self._lease.invalidate()
            if self._owner is None and self._thread is None:
                self._set(active=None, phase='stopped', message='정지됨')
                return True
            self._set(active=None, phase='stopping', message='출력과 캡처 종료 중',
                      generation=self._status.generation + 1)
            self._ensure_worker()
            self._wake.set()
            return False

    def close(self, timeout=4.0):
        self.stop()
        with self._lock:
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        with self._lock:
            return self._owner is None and self._thread is None and self._pending is None

    def _ensure_worker(self):
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._work, name='output-session', daemon=True)
        try:
            self._thread.start()
        except Exception as exc:
            self._thread = None
            if self._pending is not None:
                self._pending[2].invalidate()
                self._pending = None
            self._set(phase='error', error=str(exc), message='작업 시작 실패')
            raise

    def _fail(self, error):
        with self._lock:
            self._set(active=None, error=str(error), message='오류로 정리 중', phase='stopping')
            if self._lease is not None:
                self._lease.invalidate()
            if self._pending is not None:
                self._pending[2].invalidate()
                self._pending = None

    def _work(self):
        try:
            while True:
                with self._lock:
                    owner, lease = self._owner, self._lease
                    if owner is None:
                        if self._pending is None:
                            self._lease = None
                            self._set(active=None, owner_mode=None, cleanup_pending=False,
                                      phase='error' if self._status.error else 'stopped',
                                      message='오류로 정지됨' if self._status.error else '정지됨')
                            self._thread = None
                            return
                        if not self._start_barrier:
                            self._set(phase='stopping', message='기존 장치 작업 종료 대기')
                            wait_for_barrier = True
                        else:
                            wait_for_barrier = False
                        if wait_for_barrier:
                            mode = settings = lease = None
                        else:
                            mode, settings, lease, channel_request = self._pending
                            self._pending = None
                            self._lease = lease
                            self._set(phase='starting', owner_mode=mode, message='출력 준비 중')
                    else:
                        wait_for_barrier = False
                        mode = self._status.owner_mode
                if wait_for_barrier:
                    self._wake.wait(.01)
                    self._wake.clear()
                    continue
                if owner is None:
                    try:
                        if channel_request is not None:
                            # A slow session lookup must not block Stop or publish
                            # an old format to a subsequent generation.
                            try:
                                lease.input_format = channel_request.prepare(settings)
                            except Exception as exc:
                                with self._lock:
                                    if not lease.cancelled.is_set():
                                        self._fail(exc)
                                continue
                            if lease.cancelled.is_set():
                                continue
                        owner = self._factories[mode](settings)
                        with self._lock:
                            self._owner = owner
                        if not lease.cancelled.is_set():
                            owner.start(lease)
                    except Exception as exc:
                        self._fail(exc)
                    continue
                if lease.cancelled.is_set():
                    try:
                        owner.request_stop()
                        complete = owner.close()
                        if not complete:
                            state = owner.snapshot()
                            raise RuntimeError(state.error or '이전 출력/캡처 종료 미확인')
                    except Exception as exc:
                        with self._lock:
                            if self._pending is not None:
                                self._pending[2].invalidate()
                                self._pending = None
                            prior = self._status.error
                            detail = '정리 실패: ' + str(exc)
                            # An incomplete close can return the exact backend error already shown.
                            repeated = (prior and prior == str(exc)) or detail in prior
                            error = prior if repeated else (prior + '\n' + detail).strip()
                            self._set(active=None, phase='cleanup_failed', cleanup_pending=True,
                                      error=error, message='정리 미완료 · 정지 버튼으로 재시도')
                            self._thread = None
                        return
                    with self._lock:
                        self._owner = self._lease = None
                        self._set(active=None, owner_mode=None, cleanup_pending=False)
                    continue
                try:
                    state = owner.snapshot()
                except Exception as exc:
                    self._fail(exc)
                    continue
                with self._lock:
                    if lease.cancelled.is_set():
                        continue
                    if state.finished:
                        if state.error:
                            self._set(error=state.error)
                        lease.invalidate()
                        self._set(active=None, phase='stopping', message='종료된 출력 정리 중')
                    elif state.error:
                        self._fail(state.error)
                    elif state.ready:
                        self._set(active=mode, phase='running', message=state.message or '실행 중')
                    else:
                        self._set(active=None, phase='starting', message=state.message or '출력 준비 중')
                self._wake.wait(.01)
                self._wake.clear()
        except BaseException as exc:
            # An unexpected adapter failure must not permit a second owner.
            with self._lock:
                if self._lease is not None:
                    self._lease.invalidate()
                if self._pending is not None:
                    self._pending[2].invalidate()
                    self._pending = None
                self._set(active=None, phase='cleanup_failed' if self._owner else 'error',
                          cleanup_pending=self._owner is not None, error=str(exc),
                          message='세션 조정 실패 · 정지 버튼으로 정리 재시도')
                self._thread = None
