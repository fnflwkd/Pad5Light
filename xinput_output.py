"""XInput motor output, with an independent input-expiry watchdog.

Motor values are normalized *motor strengths*, never audio samples. The left
XInput motor is the low-frequency motor; the right is the high-frequency motor.
No original-game rumble input, mixing, device takeover, or trigger API is used.

API sources (accessed 2026-12-01):
https://learn.microsoft.com/en-us/windows/win32/api/xinput/ns-xinput-xinput_vibration
https://learn.microsoft.com/en-us/windows/win32/api/xinput/nf-xinput-xinputsetstate
https://learn.microsoft.com/en-us/windows/win32/api/xinput/nf-xinput-xinputgetstate
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
import math
from numbers import Real
import os
import threading
import time
from typing import Callable, Protocol

from xinput_diagnostics import default_log, exception_fields


def record_xinput_event(kind, slot, **fields):
    default_log.record(kind, slot, **fields)


def xinput_incident(marker=None):
    return default_log.recent(marker)


ERROR_DEVICE_NOT_CONNECTED = 1167


def _slot(value: int) -> int:
    if type(value) is not int or not 0 <= value <= 3:
        raise ValueError("XInput slot must be an integer from 0 to 3")
    return value


def _number(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a finite number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


class XInputError(OSError):
    """An XInput return code, not a Win32 GetLastError value."""

    def __init__(self, code: int, operation: str, slot: int):
        self.code = int(code)
        self.operation = operation
        self.slot = slot
        detail = "controller disconnected" if code == ERROR_DEVICE_NOT_CONNECTED else "XInput error"
        super().__init__(code, f"{operation}, slot {slot}: {detail} ({code})")


class _Gamepad(ctypes.Structure):
    _fields_ = [
        ("buttons", ctypes.c_uint16),
        ("left_trigger", ctypes.c_uint8),
        ("right_trigger", ctypes.c_uint8),
        ("thumb_lx", ctypes.c_int16),
        ("thumb_ly", ctypes.c_int16),
        ("thumb_rx", ctypes.c_int16),
        ("thumb_ry", ctypes.c_int16),
    ]


class _State(ctypes.Structure):
    _fields_ = [("packet", ctypes.c_uint32), ("gamepad", _Gamepad)]


class _Vibration(ctypes.Structure):
    _fields_ = [("low_frequency", ctypes.c_uint16), ("high_frequency", ctypes.c_uint16)]


class OutputBackend(Protocol):
    def is_connected(self, slot: int) -> bool: ...
    def set_state(self, slot: int, low_frequency: int, high_frequency: int) -> None: ...


class XInputBackend:
    """Thin Windows system-DLL adapter. Construction never starts vibration."""

    def __init__(self):
        self.trace = None
        if os.name != "nt":
            raise OSError("XInput output requires Windows")
        self.dll_name = ""
        failures = []
        for name in ("xinput1_4.dll", "xinput9_1_0.dll"):
            try:
                # LOAD_LIBRARY_SEARCH_SYSTEM32 avoids loading a same-named DLL
                # from the application's current working directory.
                library = ctypes.WinDLL(name, winmode=0x00000800)
                get_state = library.XInputGetState
                set_state = library.XInputSetState
            except (OSError, AttributeError) as exc:
                failures.append(str(exc))
                continue
            self._library = library
            self._get_state = get_state
            self._set_state = set_state
            self.dll_name = name
            break
        else:
            raise OSError("No usable system XInput DLL: " + "; ".join(failures))
        self._get_state.argtypes = [ctypes.c_uint32, ctypes.POINTER(_State)]
        self._get_state.restype = ctypes.c_uint32
        self._set_state.argtypes = [ctypes.c_uint32, ctypes.POINTER(_Vibration)]
        self._set_state.restype = ctypes.c_uint32

    def is_connected(self, slot: int) -> bool:
        slot = _slot(slot)
        state = _State()
        code = int(self._get_state(slot, ctypes.byref(state)))
        if code == ERROR_DEVICE_NOT_CONNECTED:
            return False
        if code:
            raise XInputError(code, "XInputGetState", slot)
        return True

    def connected_slots(self) -> list[int]:
        """Read-only discovery. XInput cannot identify the physical pad model."""
        return [slot for slot in range(4) if self.is_connected(slot)]

    def set_state(self, slot: int, low_frequency: int, high_frequency: int) -> None:
        slot = _slot(slot)
        for value in (low_frequency, high_frequency):
            if type(value) is not int or not 0 <= value <= 65535:
                raise ValueError("XInput motor values must be integers from 0 to 65535")
        vibration = _Vibration(low_frequency, high_frequency)
        if self.trace:
            self.trace.stage('output', 'setstate_enter', low=low_frequency, high=high_frequency)
        entered = time.perf_counter()
        code = int(self._set_state(slot, ctypes.byref(vibration)))
        returned = time.perf_counter()
        values = dict(low=low_frequency, high=high_frequency, result=code,
                      enter_qpc=entered, return_qpc=returned, duration_ms=(returned-entered)*1000)
        if self.trace:
            self.trace.record('XInputSetState', **values)
            self.trace.stage('output', 'setstate_return', result=code)
        else:
            record_xinput_event('XInputSetState', slot, **values)
        if code:
            raise XInputError(code, "XInputSetState", slot)


@dataclass(frozen=True)
class OutputStatus:
    armed: bool
    slot: int | None
    reason: str
    low_frequency: int
    high_frequency: int
    last_input_age: float | None
    error: str | None
    closed: bool
    endpoint_absent: bool = False
    zero_pending: bool = False


class RumbleOutput:
    """Rate-limited motor output independent of the audio callback.

    Defaults (10 ms update, 150 ms input expiry) are initial experiment values,
    not measured Flydigi tuning or a hard real-time guarantee. Every update
    checks freshness; disconnect/error/expiry disarms and requires explicit
    arm(). Stop serializes with all writes, so an older queued write cannot
    arrive after its zero command. OS/driver failure can prevent zero delivery;
    status.error records this instead of claiming the pad stopped.
    """

    def __init__(self, backend: OutputBackend | None = None, *,
                 update_interval: float = 0.010, stale_timeout: float = 0.150,
                 clock: Callable[[], float] = time.perf_counter):
        self.update_interval = _number(update_interval, "update_interval")
        self.stale_timeout = _number(stale_timeout, "stale_timeout")
        if self.update_interval <= 0 or self.stale_timeout <= self.update_interval:
            raise ValueError("stale_timeout must exceed a positive update_interval")
        self.backend = backend if backend is not None else XInputBackend()
        self._clock = clock
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._closed = False
        self._armed = False
        self._slot: int | None = None
        self._reason = "stopped"
        self._error: str | None = None
        self._endpoint_absent = False
        # Last confirmed values alone cannot describe an unsuccessful first
        # nonzero write followed by a failed zero. Retain that cleanup debt.
        self._zero_pending = False
        self._desired = (0, 0)
        self._sent = (0, 0)
        self._input_time: float | None = None
        self._cancel_events: tuple[threading.Event, ...] = ()
        self.trace = None
        self._thread = threading.Thread(target=self._run, name="xinput-output", daemon=True)
        self._thread.start()

    def attach_trace(self, trace):
        self.trace = trace
        if isinstance(self.backend, XInputBackend):
            self.backend.trace = trace

    def bind_cancellation(self, stop: threading.Event, lease: threading.Event | None,
                          fault: threading.Event | None = None) -> None:
        # Lease invalidation and capture/DSP faults can both precede close()
        # on another thread. The periodic writer must see them directly.
        with self._lock:
            self._cancel_events = tuple(event for event in (stop, lease, fault) if event is not None)

    def _cancelled_locked(self) -> bool:
        if not any(event.is_set() for event in self._cancel_events):
            return False
        self._stop_locked("cancelled")
        return True

    def _watchdog_locked(self) -> bool:
        if self._cancelled_locked():
            return True
        if self._input_time is not None and self._clock() - self._input_time >= self.stale_timeout:
            self._stop_locked("stale input", check="watchdog", expired_at=self._input_time)
            return True
        return False

    def arm(self, slot: int) -> None:
        slot = _slot(slot)
        with self._lock:
            if self._closed:
                raise RuntimeError("XInput output is closed")
            if self._armed or self._sent != (0, 0) or self._zero_pending:
                if not self._stop_locked("rearming"):
                    raise OSError(self._error)
            if self._cancelled_locked():
                return
            try:
                connected = self.backend.is_connected(slot)
                if self._cancelled_locked():
                    return
                if not connected:
                    raise XInputError(ERROR_DEVICE_NOT_CONNECTED, "XInputGetState", slot)
                self._zero_pending = True
                self.backend.set_state(slot, 0, 0)
            except Exception as exc:
                if self.trace:
                    self.trace.fault(getattr(exc, 'operation', 'arm_error'), **exception_fields(exc))
                self._armed = False
                self._slot = slot
                self._reason = "arm failed"
                self._error = str(exc)
                self._endpoint_absent = self._is_disconnected(exc)
                raise
            self._slot = slot
            self._error = None
            self._endpoint_absent = False
            self._zero_pending = False
            self._input_time = None
            self._desired = self._sent = (0, 0)
            if self._cancelled_locked():
                return
            self._armed = True
            self._reason = "waiting for input"
        self._wake.set()

    def submit(self, low_frequency: float, high_frequency: float, *,
               captured_at: float | None = None) -> bool:
        """Queue strengths with capture time in the output clock's epoch.

        The default clock is time.perf_counter (QPC seconds on Windows), matching
        CapturePacket and the process helper. An injected clock must use the same
        epoch as any explicitly submitted captured_at values.

        Returns False while disarmed or for already-expired/out-of-order input.
        Malformed input stops output and raises ValueError. Samples timestamped
        in the future are invalid rather than extending the safety deadline.
        """
        try:
            values = (_number(low_frequency, "low_frequency"), _number(high_frequency, "high_frequency"))
            if any(value < 0 or value > 1 for value in values):
                raise ValueError("normalized motor strengths must be from 0 to 1")
            source_time = None if captured_at is None else _number(captured_at, "captured_at")
        except ValueError:
            self.stop("invalid motor input")
            raise
        with self._lock:
            if not self._armed or self._closed or self._cancelled_locked():
                return False
            now = self._clock()
            source_time = now if source_time is None else source_time
            if source_time > now:
                self._stop_locked("invalid input timestamp")
                raise ValueError("captured_at must not be in the future")
            # A delayed watchdog may lose the lock race to a fresh packet.
            # Never let it overwrite a deadline that has already elapsed.
            expired = self._input_time is not None and now - self._input_time >= self.stale_timeout
            if expired or now - source_time >= self.stale_timeout:
                if self.trace:
                    self.trace.record('submit', accepted=False, reason='stale input', captured_qpc=source_time)
                self._stop_locked("stale input", check="submit_previous" if expired else "submit",
                                  expired_at=self._input_time if expired else source_time)
                return False
            if self._input_time is not None and source_time < self._input_time:
                return False
            self._desired = tuple(int(round(value * 65535)) for value in values)
            self._input_time = source_time
            self._reason = "running"
            return True

    def _stop_locked(self, reason: str, *, check=None, expired_at=None) -> bool:
        was_armed = self._armed
        if self.trace:
            self.trace.record('disarm', reason=reason, was_armed=was_armed, captured_qpc=self._input_time)
            if was_armed and reason in ('stale input', 'invalid input timestamp', 'invalid motor input'):
                self.trace.fault(reason, captured_qpc=self._input_time, expiry_check=check,
                                 expired_pcm_qpc=expired_at)
        self._armed = False
        self._reason = reason
        self._desired = (0, 0)
        self._input_time = None
        if self._slot is not None and (was_armed or self._sent != (0, 0) or self._zero_pending):
            try:
                self._zero_pending = True
                if self.trace:
                    self.trace.record('zero_requested', reason=reason)
                self.backend.set_state(self._slot, 0, 0)
                if self.trace:
                    self.trace.record('zero_returned', reason=reason)
                self._sent = (0, 0)
                self._endpoint_absent = False
                self._zero_pending = False
            except Exception as exc:
                if self.trace:
                    self.trace.fault('zero_failed', **exception_fields(exc))
                self._error = str(exc)
                self._endpoint_absent = self._is_disconnected(exc)
                return False
        return True

    @staticmethod
    def _is_disconnected(error: Exception) -> bool:
        return isinstance(error, XInputError) and error.code == ERROR_DEVICE_NOT_CONNECTED

    def stop(self, reason: str = "stopped") -> None:
        with self._lock:
            self._stop_locked(reason)
        self._wake.set()

    def snapshot(self) -> OutputStatus:
        with self._lock:
            age = None if self._input_time is None else max(0.0, self._clock() - self._input_time)
            return OutputStatus(self._armed, self._slot, self._reason, *self._sent,
                                age, self._error, self._closed, self._endpoint_absent, self._zero_pending)

    def _run(self) -> None:
        while True:
            scheduled = time.perf_counter() + self.update_interval
            signalled = self._wake.wait(self.update_interval)
            woke = time.perf_counter()
            self._wake.clear()
            with self._lock:
                if self._closed:
                    return
                if not self._armed:
                    continue
                if self.trace:
                    self.trace.stage('output', 'wake', scheduled_qpc=scheduled, wake_qpc=woke)
                    self.trace.record('output_wake', scheduled_qpc=scheduled, wake_qpc=woke, signalled=signalled)
                if self._watchdog_locked():
                    continue
                try:
                    # A periodic write also detects disconnects at constant
                    # strengths. No connection silently resumes after a fault.
                    self._zero_pending = True
                    self.backend.set_state(self._slot, *self._desired)
                    self._sent = self._desired
                    self._endpoint_absent = False
                    self._zero_pending = self._sent != (0, 0)
                    # A blocked call can outlive Stop or the PCM deadline.
                    # Attempt zero on return before releasing the write lock.
                    self._watchdog_locked()
                except Exception as exc:
                    if self.trace:
                        self.trace.fault(getattr(exc, 'operation', 'output_error'), **exception_fields(exc))
                    self._error = str(exc)
                    self._endpoint_absent = self._is_disconnected(exc)
                    self._stop_locked("output error")

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._stop_locked("closed")
            self._closed = True
        self._wake.set()
        if threading.current_thread() is not self._thread:
            self._thread.join(timeout=2.0)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
