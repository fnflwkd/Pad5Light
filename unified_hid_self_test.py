"""Packaged HID audio smoke. The loopback stream and HID handles are in memory."""
from collections import deque
import threading
import time
from unittest.mock import patch

import hid as hidapi
import numpy as np

from core import Controls
from hid_haptics_backend import Apex6ProBackend, SwitchHapticsBackend
from studio_pipeline import StudioSettings
from unified_session import SessionLease
from xinput_capture import CAPTURE_FRAMES, SAMPLE_RATE, CaptureConfig, CaptureSession


def _require(condition, message):
    if not condition:
        raise AssertionError(message)


class _PcmStream:
    """40 ms of silence and 40 ms of asymmetric tone, read as ordinary capture blocks."""
    def __init__(self, hid, gate_late_read):
        tone = 24500 * np.sin(2 * np.pi * 80 * np.arange(1920) / 48000)
        self.tone = np.column_stack((tone, -.18 * tone)).astype('<i2').tobytes()
        self.data = bytes(len(self.tone)) + self.tone
        self.hid = hid
        self.frames_read = 0
        self.next_block = 0.
        self.gate_late_read = gate_late_read
        self.at_end = threading.Event()
        self.release = threading.Event()
        self.late_packet_read = False
        self.closed = False

    def is_active(self):
        return not self.closed

    def get_read_available(self):
        if not self.data:
            self.at_end.set()
            if self.gate_late_read:
                self.gate_late_read = False
                if not self.release.wait(10):
                    raise TimeoutError('Synthetic HID capture was not released')
                self.data = self.tone[:CAPTURE_FRAMES * 4]
                return CAPTURE_FRAMES
        # A live 48 kHz endpoint supplies 480 new frames every 10 ms. Also wait
        # for completed reports from the previous block so scheduler delays in
        # this byte-for-byte check cannot turn its fixture into a backlog test.
        if (time.perf_counter() < self.next_block or
                self.hid.audio_report_count() < self.frames_read // self.hid.frame_samples):
            return 0
        return min(CAPTURE_FRAMES, len(self.data) // 4)

    def read(self, frames, *, exception_on_overflow):
        count = frames * 4
        packet, self.data = self.data[:count], self.data[count:]
        self.frames_read += frames
        self.next_block = time.perf_counter() + frames / SAMPLE_RATE
        if self.at_end.is_set():
            self.late_packet_read = True
        return packet

    def close(self):
        self.closed = True


class _HidFixture:
    """One enumerated row, exact selected path, and replies to the worker's writes."""
    def __init__(self):
        self.responses = deque()
        self.reports = []
        self.opened = self.closed = False

    def enumerate(self, vendor, product):
        _require((vendor, product) == (self.row['vendor_id'], self.row['product_id']),
                 'Unexpected HID device family')
        return [self.row.copy()]

    def device(self):
        _require(not self.opened, 'Synthetic HID handle was rebound')
        return self

    def open_path(self, path):
        _require(path == self.row['path'] and not self.opened, 'Wrong synthetic HID path')
        self.opened = True

    def get_report_descriptor(self):
        return bytes.fromhex(self.descriptor)

    def read(self, size, timeout_ms):
        return self.responses.popleft() if self.responses else b''

    def write(self, data):
        _require(self.opened and not self.closed, 'Write outside synthetic HID session')
        report = bytes(data)
        self.reply(report)
        self.reports.append(report)
        return len(report)

    def close(self):
        _require(self.opened and not self.closed, 'Unexpected synthetic HID close')
        self.closed = True


class _Switch(_HidFixture):
    motor_mode = 'linear'
    row = dict(path=b'synthetic-pro-bt', vendor_id=0x057e, product_id=0x2009,
               usage_page=1, usage=5, bus_type=2, serial_number='AABBCCDDEEFF',
               product_string='Pro Controller')
    target = dict(path=row['path'].hex(), serial=row['serial_number'], name=row['product_string'])
    descriptor = ('05 01 09 05 A1 01 06 00 FF 75 08 95 30 85 21 09 01 81 02 '
                  '85 01 09 02 91 02 85 10 09 03 91 02 C0')
    neutral = bytes.fromhex('00 01 40 40') * 2
    frame_samples = 1920

    def audio_report_count(self):
        return sum(p[0] == 0x10 for p in self.reports)

    def get_serial_number_string(self):
        return self.row['serial_number']

    def reply(self, report):
        _require(len(report) == 49 and report[0] in (1, 0x10), 'Wrong Switch BT output report')
        if report[0] == 1:
            cmd = report[10]
            _require(cmd in (2, 0x48) and report[2:10] == self.neutral, 'Unexpected Switch control')
            reply = bytearray(49)
            reply[0] = 0x21
            reply[1] = (len(self.reports) * 6) & 0xff
            reply[13:15] = bytes((0x82 if cmd == 2 else 0x80, cmd))
            if cmd == 2:
                reply[15:27] = bytes.fromhex('04 01 03 02 AA BB CC DD EE FF 01 01')
            self.responses.append(bytes(reply))

    def verify(self):
        commands = [p[10:12] for p in self.reports if p[0] == 1]
        packets = [p[2:10] for p in self.reports if p[0] == 0x10]
        _require(commands == [b'\x02\0', b'\x48\x01', b'\x48\x01'], 'Unexpected Switch startup sequence')
        _require(len(packets) == 3 and packets[0] == packets[-1] == self.neutral,
                 'Switch silent frame or expiry neutral missing')
        left, right = packets[1][:4], packets[1][4:]
        def low_amplitude(side):
            return 2 * (side[3] - 0x40) + (side[2] >> 7)
        if self.motor_mode == 'rotary':
            _require(left == right and low_amplitude(left) > 0 and left[1] >> 1 == low_amplitude(left),
                     'Switch rotary common strength missing from one grip or band')
        else:
            _require(low_amplitude(left) > low_amplitude(right) > 0, 'Switch stereo amplitude mismatch')
        return dict(audio_reports=2, expiry_neutral=True)


class _Apex(_HidFixture):
    row = dict(path=b'synthetic-apex-receiver', vendor_id=0x37d7, product_id=0x2502,
               usage_page=0xffa0, usage=1, bus_type=1)
    target = dict(path=row['path'].decode(), uuid='00112233445566778899aabbccddeeff',
                  name='Flydigi APEX 6 Pro')
    descriptor = '06a0ff0901a1010903150026ff007508952081020905150026ff00750895209102c0'
    info = bytes.fromhex('5aa50101009601000000000a45010090680509010900000142000010639f004e')
    frame_samples = 384

    def audio_report_count(self):
        return sum(p[3] == 0x57 for p in self.reports)

    def reply(self, report):
        p = report[1:]
        _require(len(report) == 33 and report[0] == 0 and p[:2] == b'\x5a\xa5'
                 and p[-1] == sum(p[2:-1]) & 255, 'Wrong APEX HID framing/checksum')
        cmd = p[2]
        if cmd == 0x57:
            _require(p[3:5] == b'\x1b\x98' and p[5:29:3] == b'\x80' * 8,
                     'Wrong APEX grip-only lane selection')
        elif cmd == 1:
            self.responses.append(self.info)
        elif cmd in (4, 0x53):
            reply = bytearray(32)
            reply[:5] = bytes((0x5a, 0xa5, cmd, 1, 0))
            if cmd == 4:
                reply[5:21] = bytes.fromhex(self.target['uuid'])
            reply[31] = sum(reply[2:31]) & 255
            self.responses.append(bytes(reply))
        else:
            raise AssertionError('Unexpected APEX receiver command')

    def verify(self):
        modes = [p[5:5 + p[4] - 2] for p in self.reports if p[3] == 0x53]
        packets = [p[6:30] for p in self.reports if p[3] == 0x57]
        neutral = b'\x80' * 24
        _require(modes == [b'\x01\x12\x02\x40\0', b'\x01\x12\0'], 'APEX stream enable/disable missing')
        _require(len(packets) == 11 and packets[:5] == [neutral] * 5 and packets[-1] == neutral,
                 'APEX silent frame, cancelled late audio or cleanup neutral mismatch')
        lanes = np.frombuffer(b''.join(packets[5:-1]), np.uint8).reshape(-1, 3)
        left, right = lanes[:, 1], lanes[:, 2]
        _require(left.min() < right.min() < 128 < right.max() < left.max(),
                 'APEX signed left/right waveform mismatch')
        return dict(audio_reports=10, lease_cancelled_during_capture=True, disable_acked=True)


def _exercise(backend_type, hid, cancel):
    stream = _PcmStream(hid, gate_late_read=cancel)
    row = dict(index=4, name='Synthetic loopback', endpoint_id='synthetic', channel_mask=3,
               defaultSampleRate=48000, maxInputChannels=2)

    class MemoryCapture(CaptureSession):
        def _open_device(self):
            self.device = self.config.expected_device
            self.source_rate, self.source_channels = 48000, 2
            self._stream = stream

    settings = dict(output_device=hid.target, capture=CaptureConfig(device_index=4, expected_device=row),
                    controls=Controls(bypass=True), studio=StudioSettings(gate=0, native_level=100, native_filter=False))
    if isinstance(hid, _Switch):
        settings['motor_mode'] = hid.motor_mode
    lease = SessionLease(1)
    backend = backend_type(settings, capture_factory=MemoryCapture, stale_timeout=1.5)
    # Import the packaged HID extension and replace its two device entry points.
    # Both production route constructors, encoders and control handshakes run.
    with (patch.object(hidapi, 'enumerate', hid.enumerate),
          patch.object(hidapi, 'device', hid.device)):
        try:
            _require(backend.start(lease), 'Synthetic HID session failed to start')
            deadline = time.perf_counter() + 8
            while not backend.snapshot().finished and time.perf_counter() < deadline:
                if cancel and not lease.cancelled.is_set() and stream.at_end.is_set():
                    if hid.audio_report_count() == 10:
                        lease.invalidate()
                        stream.release.set()
                time.sleep(.003)
            state = backend.snapshot()
            _require(state.finished, f'Synthetic HID worker timed out: {state}')
            _require(not state.error if cancel else 'expired' in state.error, str(state))
            _require(backend.skipped_reports == 0, 'Synthetic paced capture lost a report')
            _require(stream.late_packet_read == cancel, 'Expected in-flight capture did not return')
            _require(backend.close() and stream.closed and hid.closed, 'Synthetic HID close incomplete')
            return hid.verify()
        finally:
            stream.release.set()
            backend.close()


def synthetic_hid_self_test():
    rotary = _Switch()
    rotary.motor_mode = 'rotary'
    return dict(switch_haptics=_exercise(SwitchHapticsBackend, _Switch(), cancel=False),
                switch_rotary=_exercise(SwitchHapticsBackend, rotary, cancel=False),
                apex6pro=_exercise(Apex6ProBackend, _Apex(), cancel=True),
                actual_capture=False, physical_controller_validation=False, passed=True)
