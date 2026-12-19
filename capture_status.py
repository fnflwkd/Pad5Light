"""Read the opened input of a running UnifiedSession owner for display.

The coordinator guards the lease and generation. Never poll a driver, take a
worker lock, or use a requested device/format in place of the opened stream.
"""
from audio import Engine
from bridge_capture_engine import BridgeCaptureEngine
from hid_haptics_backend import Apex6ProBackend, SwitchHapticsBackend
from unified_backends import DS5Backend, XInputBackend
from unified_bridge_backend import BridgeBackend
from xinput_capture import CaptureSession
from xinput_engine import XInputEngine


def active_capture(backend) -> tuple[str, int] | None:
    """Return (render device name, source channels). Process capture has no device."""
    if type(backend) is DS5Backend:
        engine = backend.engine
        if type(engine) is not Engine or engine.phase != 'running' or engine.stop_event.is_set():
            return None
        channels = engine.capture_channels
        if engine.process_pid:
            name = ''
        else:
            # RuntimeGuard binds only the final input. AUTO probes are temporary.
            key = getattr(engine.guard, 'input', None)
            if not key or key[2] != channels:
                return None
            name = key[1]
    elif type(backend) is XInputBackend:
        if type(backend.engine) is not XInputEngine or backend._cancelled:
            return None
        pair = backend.engine.capture_format
        if pair is None:
            return None
        name, channels = pair
    else:
        if type(backend) is BridgeBackend:
            if (not backend._state.ready or backend._cancelled.is_set()
                    or not isinstance(backend.engine, BridgeCaptureEngine)):
                return None
            owner = getattr(backend.engine, '_owner', None)
            if owner is None or owner.cancelled.is_set():
                return None
            capture = owner.capture
        elif type(backend) in (SwitchHapticsBackend, Apex6ProBackend):
            if not backend._ready.is_set() or backend._cancel.is_set():
                return None
            capture = backend._capture
        else:
            return None
        if type(capture) is not CaptureSession or capture.closed or capture.status != 'capturing':
            return None
        channels = capture.source_channels
        name = '' if capture.config.mode == 'process' else (capture.device or {}).get('name')

    if not isinstance(name, str) or type(channels) is not int or channels <= 0:
        return None
    return name.removesuffix(' [Loopback]'), channels
