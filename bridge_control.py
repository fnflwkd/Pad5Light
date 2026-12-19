"""Read-only Bridge identity/status observer; no firmware commands or settings writes.

Wire field reference: DS5_Bridge ba839b5104ffb775a4f20a3f5426be98b387c1a8,
src/companion.cpp build_status/build_device_identity and src/host_bridge.cpp.
This independent client reads STATUS, IDENTITY and the last command ACK.
There is no general reactive/session/suppress or queue readback.
"""
from dataclasses import dataclass, replace
import ctypes as C
import hashlib
from ctypes import wintypes as W
import os
import re
import struct

from windows_audio import GUID
from windows_device_identity import hid_container


INTERFACE_GUID = 'e4c8b2a9-87f5-4c4c-9e52-2b4c1b8b4f62'


def interface_paths():
    """Enumerate only the current official Bridge interface, never a fallback."""
    if os.name != 'nt':
        raise OSError('Bridge 출력은 Windows에서만 사용할 수 있습니다')
    cm = C.WinDLL('cfgmgr32')
    size_fn = cm.CM_Get_Device_Interface_List_SizeW
    size_fn.argtypes = [C.POINTER(W.ULONG), C.POINTER(GUID), W.LPCWSTR, W.ULONG]
    size_fn.restype = W.ULONG
    list_fn = cm.CM_Get_Device_Interface_ListW
    list_fn.argtypes = [C.POINTER(GUID), W.LPCWSTR, W.LPWSTR, W.ULONG, W.ULONG]
    list_fn.restype = W.ULONG
    guid = GUID(INTERFACE_GUID)
    for _ in range(3):
        size = W.ULONG()
        result = size_fn(C.byref(size), C.byref(guid), None, 0)  # PRESENT
        if result:
            raise OSError(f'Bridge interface enumeration failed: {result}')
        buffer = C.create_unicode_buffer(max(2, size.value))
        result = list_fn(C.byref(guid), None, buffer, len(buffer), 0)
        if result == 0:
            return [s for s in buffer[:].split('\0') if s]
        if result != 0x1A:  # CR_BUFFER_SMALL: bounded enumeration race retry
            raise OSError(f'Bridge interface enumeration failed: {result}')
    raise OSError('Bridge interface changed during enumeration')


class _Setup(C.Structure):
    _pack_ = 1
    _fields_ = [('request_type', C.c_ubyte), ('request', C.c_ubyte),
                ('value', C.c_ushort), ('index', C.c_ushort), ('length', C.c_ushort)]


def _control_open_error(stage, code):
    # Neither access denied nor a sharing violation identifies the owner.
    if code == 5:
        reason = ('동글 제어 접근이 거부됐습니다. 단독 사용 시 Companion 등 제어 앱을 '
                  '트레이까지 종료하고 다시 찾으세요. 계속되면 연결과 권한을 확인하세요.')
    elif code == 32:
        reason = '동글 제어 연결 공유 위반입니다. 단독 사용 시 다른 앱의 연결을 해제하고 다시 찾으세요.'
    elif code in (2, 3, 1167):
        reason = '동글 제어 장치를 찾을 수 없습니다. 연결을 확인하고 다시 찾으세요.'
    else:
        reason = '동글 제어 연결에 실패했습니다. 장치 연결과 권한을 확인하고 다시 찾으세요.'
    return OSError(code, f'{stage} · {reason}')


class WinUsbReports:
    """Owned WinUSB handle. Partial initialization/failed close remain retryable."""
    def __init__(self, path):
        self.path = path
        marker = re.search(r'mi_([0-9a-f]{2})(?:#|&)', path, re.I)
        if marker is None:
            raise ValueError('Bridge interface number missing')
        self.interface_number = int(marker.group(1), 16)
        self.file = None
        self.usb = C.c_void_p()
        self.kernel = self.winusb = None

    def open(self):
        self.kernel = C.WinDLL('kernel32', use_last_error=True)
        self.winusb = C.WinDLL('winusb', use_last_error=True)
        create = self.kernel.CreateFileW
        create.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, C.c_void_p]
        create.restype = W.HANDLE
        self.kernel.CloseHandle.argtypes = [W.HANDLE]
        self.kernel.CloseHandle.restype = W.BOOL
        self.winusb.WinUsb_Initialize.argtypes = [W.HANDLE, C.POINTER(C.c_void_p)]
        self.winusb.WinUsb_Initialize.restype = W.BOOL
        self.winusb.WinUsb_Free.argtypes = [C.c_void_p]
        self.winusb.WinUsb_Free.restype = W.BOOL
        self.winusb.WinUsb_ControlTransfer.argtypes = [C.c_void_p, _Setup, C.c_void_p,
                                                       W.ULONG, C.POINTER(W.ULONG), C.c_void_p]
        self.winusb.WinUsb_ControlTransfer.restype = W.BOOL
        # Never interrupt a control owner or infer exclusive audio access.
        handle = create(self.path, 0xC0000000, 0, None, 3, 0x40000080, None)
        if handle == C.c_void_p(-1).value:
            raise _control_open_error('CreateFileW (Bridge control busy/unavailable)', C.get_last_error())
        self.file = handle
        if not self.winusb.WinUsb_Initialize(handle, C.byref(self.usb)):
            raise _control_open_error('WinUsb_Initialize (Bridge WinUSB initialization failed)', C.get_last_error())
        return self

    def read(self, report_id):
        if type(report_id) is not int or report_id not in (1, 3, 13) or not self.usb.value:
            raise ValueError('Only STATUS/ACK/DEVICE_IDENTITY reads are allowed')
        data = (C.c_ubyte * 64)()
        transferred = W.ULONG()
        # Official GET_REPORT; default control timeout is 5 seconds. A blocked
        # call keeps the backend owner, even after the coordinator join timeout.
        setup = _Setup(0xC1, 0x31, report_id, self.interface_number, 64)
        if not self.winusb.WinUsb_ControlTransfer(self.usb, setup, data, 64,
                                                  C.byref(transferred), None):
            raise OSError(C.get_last_error(), 'Bridge status read failed')
        if transferred.value != 64:
            raise OSError('Bridge status short read')
        return bytes(data)

    def close(self):
        # Never drop a failed handle or close its parent while it is still owned.
        if self.usb.value:
            if not self.winusb.WinUsb_Free(self.usb):
                raise OSError(C.get_last_error(), 'Bridge WinUSB handle cleanup failed')
            self.usb = C.c_void_p()
        if self.file is not None:
            if not self.kernel.CloseHandle(self.file):
                raise OSError(C.get_last_error(), 'Bridge file handle cleanup failed')
            self.file = None
        return True


@dataclass(frozen=True)
class BridgeDeviceState:
    board_id: str
    controller_id: str
    revision: int
    uptime: int
    host_output_count: int
    firmware: tuple = (2, 0, 1)
    protocol: tuple = (1, 24)
    ack_result: int = 0
    host_report: bytes = bytes(2)

    @property
    def pair_id(self):
        # Store neither the Bluetooth address nor a board serial in profiles.
        return hashlib.sha256((self.board_id + '/' + self.controller_id).encode('ascii')).hexdigest()


@dataclass(frozen=True)
class BridgeInspection:
    """Volatile observation, never a substitute for another read at open."""
    pair_id: str
    revision: int
    host_output_count: int
    uptime: int
    boot_raw: bool
    last_ack: bytes
    host_report: bytes = bytes(2)

    def verify(self, fresh):
        if (replace(self, uptime=fresh.uptime) != fresh or fresh.uptime < self.uptime):
            raise OSError('Bridge 설정·연결 또는 다른 출력이 변경되었습니다. 다시 찾기로 확인하세요.')


def _report(data, report_id):
    if type(data) is not bytes or len(data) != 64 or data[0] != report_id or data[1:5] != b'DS5B':
        raise ValueError('DS5 Bridge 응답 형식이 맞지 않습니다. 펌웨어와 선택한 장치를 확인하세요.')
    if data[5:7] != bytes((1, 24)):
        raise ValueError('현재 Bridge transport는 protocol 1.24만 지원합니다')
    return data


def parse_device_state(status, identity, *, initial=False):
    s, i = _report(status, 1), _report(identity, 13)
    if tuple(s[25:28]) != (2, 0, 1) or not s[28] & 1:
        raise ValueError('현재 Bridge transport는 companion firmware 2.0.1만 지원합니다')
    if s[7] != 1 or s[8] != 1 or s[12] != 1 or s[48] != 0:
        raise ValueError('연결된 DualSense와 DS host mode/오디오 준비 상태가 필요합니다')
    if i[7] != 2 or i[8] & 0x0D != 0x05:
        raise ValueError('Bridge identity schema2/연결 상태 확인 실패 또는 페어링 중')
    if struct.unpack_from('<HH', i, 52) != (0x054C, 0x0CE6):
        raise ValueError('현재 Bridge transport는 DualSense만 지원합니다')
    address = i[10:28].split(b'\0', 1)[0].decode('ascii').upper()
    if not re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}', address) or address == '00:00:00:00:00:00':
        raise ValueError('Bridge controller identity missing')
    board = i[56:64].hex()
    if board == '0' * 16:
        raise ValueError('Bridge board identity missing')
    if struct.unpack_from('<H', s, 13)[0] != 100 or s[63] != 0:
        raise ValueError('Bridge haptics gain 100%와 Quiet OFF를 수동 설정하세요')
    if s[20] & 0x0F or s[47]:
        raise ValueError('Bridge 테스트 또는 게임 HID 출력이 감지되었습니다. 테스트와 게임 진동을 중지하세요.')
    if initial and s[11]:
        raise ValueError('최근 Bridge 오디오가 감지되었습니다. 미러·테스트와 다른 오디오를 멈추고 다시 찾으세요.')
    return BridgeDeviceState(board, address, struct.unpack_from('<H', s, 17)[0],
                             struct.unpack_from('<I', s, 21)[0],
                             struct.unpack_from('<H', s, 41)[0], ack_result=s[19], host_report=s[39:41])


class BridgeControlObserver:
    def __init__(self, container_id, *, paths=interface_paths, container=hid_container,
                 reports_factory=WinUsbReports):
        if not isinstance(container_id, str) or not container_id.strip():
            raise ValueError('Explicit Bridge container identity required')
        self.container_id = container_id
        self._paths, self._container, self._factory = paths, container, reports_factory
        self.reports = None
        self.path = None
        self.expected = None
        self.battery_source = None

    def open(self):
        if self.reports is not None:
            raise RuntimeError('Bridge control owner already exists')
        matches = [p for p in self._paths()
                   if (self._container(p) or '').lower() == self.container_id.lower()]
        if len(matches) != 1:
            raise OSError('선택한 출력에 대응하는 DS5 Bridge 제어 연결이 없거나 중복됩니다. 장치를 다시 선택하세요.')
        self.path = matches[0]
        self.reports = self._factory(self.path)  # debt before partial open
        self.reports.open()
        self.expected, self.battery_source = self._read(initial=True)
        return self.expected

    def _read(self, *, initial=False):
        if (self._container(self.path) or '').lower() != self.container_id.lower():
            raise OSError('Bridge container changed/disconnected')
        # Bracket identity with STATUS so a settings/mode change during the
        # multi-report snapshot cannot be silently accepted as one observation.
        first = self.reports.read(1)
        identity = self.reports.read(13)
        second = self.reports.read(1)
        before = parse_device_state(first, identity, initial=initial)
        after = parse_device_state(second, identity, initial=initial)
        if replace(before, uptime=after.uptime) != after or after.uptime < before.uptime:
            raise OSError('Bridge state changed during observation')
        # Keep mutable charge out of the controller/profile identity comparison.
        return after, second[9:11]

    def inspect_start(self):
        """Confirm only the specific boot invariant of ba839b5, never rev alone.

        companion_init restores defaults and sets command 0 / seq 0 / OK.
        No valid command has ID 0. A reactive write changes both revision and
        ACK, even if the 16-bit revision later wraps. This read has no side effect.
        """
        before = self.expected
        if before is None:
            raise OSError('Bridge control is not open')
        ack = _report(self.reports.read(3), 3)
        after = self.check(initial=True)
        revision, uptime = struct.unpack_from('<HI', ack, 11)
        if (revision != after.revision or ack[9] != after.ack_result
                or not before.uptime <= uptime <= after.uptime):
            raise OSError('Bridge 설정 또는 연결이 조회 중 바뀌었습니다. 다시 찾기를 누르세요.')
        # A past game report can leave the pad in classic rumble mode even
        # after "recent" clears. Only skip the check without such history.
        boot = (revision == 0 and ack[7:11] == bytes(4) and not any(ack[17:])
                and not after.host_output_count and not any(after.host_report))
        return BridgeInspection(after.pair_id, revision, after.host_output_count, after.uptime, boot,
                                ack[7:11], after.host_report)

    def check(self, *, initial=False):
        if self.reports is None or self.expected is None:
            raise OSError('Bridge control is not open')
        actual, battery = self._read(initial=initial)
        if replace(self.expected, uptime=actual.uptime) != actual or actual.uptime < self.expected.uptime:
            raise OSError('Bridge 설정·장치·연결 또는 다른 출력이 변경되었습니다. 다시 찾기로 확인하세요.')
        self.expected = actual
        self.battery_source = battery
        return actual

    def close(self):
        if self.reports is not None:
            if self.reports.close() is not True:
                return False
            self.reports = None
        self.expected = None
        self.battery_source = None
        return True
