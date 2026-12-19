"""Read-only conflict detection for the selected Bridge render endpoint.

Call on the open worker and binding monitor, never in the PCM write path.
GetSessionEnumerator can miss newly created sessions. A clean snapshot is
neither exclusive access nor evidence about firmware DSP, WinUSB or HID.
"""
import ctypes as C
from ctypes import wintypes as W
import os

from windows_audio import (ENUMERATOR_CLASS, ENUMERATOR_IID, GUID, MANAGER_IID,
                           SESSION_IID, _call, _query, _release)


def _session_owner(sessions, index):
    control = C.c_void_p()
    control2 = None
    try:
        _call(sessions, 4, (C.c_int, C.POINTER(C.c_void_p)), index, C.byref(control))
        state = C.c_int(-1)
        _call(control, 3, (C.POINTER(C.c_int),), C.byref(state))
        if state.value in (0, 2):  # inactive or expired
            return None
        if state.value != 1:
            raise OSError('Unexpected audio session state')
        control2 = _query(control, SESSION_IID)
        # IsSystemSoundsSession returns S_FALSE only for non-system sessions.
        if _call(control2, 15, ()) != 1:
            return 0
        pid = W.DWORD()
        # AUDCLNT_S_NO_SINGLE_PROCESS can supply our PID while other processes
        # also use the same session. Allow only S_OK and a nonzero PID.
        result = _call(control2, 14, (C.POINTER(W.DWORD),), C.byref(pid))
        return pid.value if result == 0 else 0
    finally:
        _release(control2)
        _release(control)


def _active_owners(endpoint_id):
    # windows_audio.snapshot merges PIDs across endpoints and skips PID zero.
    # Keep each active session on this one endpoint, including unknown owners.
    ole = C.WinDLL('ole32')
    ole.CoInitializeEx.argtypes = [C.c_void_p, W.DWORD]
    ole.CoInitializeEx.restype = C.c_long
    ole.CoCreateInstance.argtypes = [C.POINTER(GUID), C.c_void_p, W.DWORD,
                                     C.POINTER(GUID), C.POINTER(C.c_void_p)]
    ole.CoCreateInstance.restype = C.c_long
    ole.CoUninitialize.restype = None
    devices, endpoint, manager, sessions = (C.c_void_p() for _ in range(4))
    initialized = ole.CoInitializeEx(None, 0)
    if initialized < 0 and initialized & 0xffffffff != 0x80010106:  # RPC_E_CHANGED_MODE
        raise OSError('Core Audio COM initialization failed')
    try:
        result = ole.CoCreateInstance(C.byref(ENUMERATOR_CLASS), None, 1,
                                      C.byref(ENUMERATOR_IID), C.byref(devices))
        if result != 0:
            raise OSError('Core Audio device enumeration failed')
        _call(devices, 5, (W.LPCWSTR, C.POINTER(C.c_void_p)), endpoint_id, C.byref(endpoint))
        _call(endpoint, 3, (C.POINTER(GUID), W.DWORD, C.c_void_p, C.POINTER(C.c_void_p)),
              C.byref(MANAGER_IID), 23, None, C.byref(manager))
        _call(manager, 5, (C.POINTER(C.c_void_p),), C.byref(sessions))
        count = C.c_int(-1)
        _call(sessions, 3, (C.POINTER(C.c_int),), C.byref(count))
        if count.value < 0:
            raise OSError('Invalid audio session count')
        return [pid for i in range(count.value) if (pid := _session_owner(sessions, i)) is not None]
    finally:
        _release(sessions)
        _release(manager)
        _release(endpoint)
        _release(devices)
        if initialized >= 0:
            ole.CoUninitialize()


def check_audio_sessions(endpoint_id: str, *, rendering: bool) -> None:
    """Reject other active sessions, even if muted or sending silence."""
    if (os.name != 'nt' or type(endpoint_id) is not str or not endpoint_id.strip()
            or '\0' in endpoint_id or type(rendering) is not bool):
        raise OSError('Windows에서 Bridge 출력 장치를 다시 선택하세요.')
    try:
        owners = _active_owners(endpoint_id)
    except OSError as exc:
        raise OSError('Bridge 오디오 사용 상태를 확인할 수 없습니다. 장치 연결을 확인하고 다시 시작하세요.') from exc
    # An opened stream can still be inactive. Recheck while waiting for PCM.
    if owners and not (rendering and owners == [os.getpid()]):
        raise OSError('Bridge에 다른 오디오 출력이 있습니다. 미러링·테스트를 끄고 게임과 시스템 소리를 다른 장치로 보내세요.')
