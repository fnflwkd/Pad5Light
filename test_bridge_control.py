"""Official 1.24 read-only reports and host ownership; no controller I/O.

Offsets are the 64-byte report (report ID + companion payload), matching
DS5_Bridge ba839b5 companion/src/shared/protocol.ts and src/companion.cpp.
"""
import ctypes as C
from ctypes import wintypes as W
from dataclasses import replace
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from bridge_control import (BridgeControlObserver, WinUsbReports, _Setup,
                            interface_paths, parse_device_state)
from bridge_audio_transport import BridgeRenderStatus
from bridge_live_device import BridgeDeviceTransport


def official_reports(*, uptime=0x12345678, revision=0x4321, count=0x2468,
                     address='12:34:56:78:9A:BC', board=b'12345678'):
    status, identity = bytearray(64), bytearray(64)
    for data, report_id in ((status, 1), (identity, 13)):
        data[0] = report_id
        data[1:5] = b'DS5B'
        data[5:7] = bytes((1, 24))
    status[7] = status[8] = status[12] = 1
    struct.pack_into('<H', status, 13, 100)
    struct.pack_into('<H', status, 17, revision)
    struct.pack_into('<I', status, 21, uptime)
    status[25:28] = bytes((2, 0, 1))
    status[28] = 1
    struct.pack_into('<H', status, 41, count)
    identity[7] = 2
    identity[8] = 7  # known address/link key, connected, pairing inactive
    identity[10:28] = address.encode('ascii') + b'\0'
    struct.pack_into('<HH', identity, 52, 0x054C, 0x0CE6)
    identity[56:64] = board
    return bytes(status), bytes(identity)


class ReportParserTests(unittest.TestCase):
    def test_official_prefixed_report_offsets_and_little_endian_fields(self):
        status, identity = official_reports()
        result = parse_device_state(status, identity, initial=True)
        self.assertEqual(result.board_id, b'12345678'.hex())
        self.assertEqual(result.controller_id, '12:34:56:78:9A:BC')
        self.assertEqual((result.revision, result.uptime, result.host_output_count),
                         (0x4321, 0x12345678, 0x2468))
        self.assertEqual((result.firmware, result.protocol), ((2, 0, 1), (1, 24)))

    def test_initial_audio_must_be_idle_but_running_audio_is_expected(self):
        status, identity = official_reports()
        status = bytearray(status); status[11] = 1
        with self.assertRaisesRegex(ValueError, '오디오'):
            parse_device_state(bytes(status), identity, initial=True)
        self.assertEqual(parse_device_state(bytes(status), identity),
                         parse_device_state(*official_reports()))

    def test_unknown_report_protocol_firmware_device_and_active_output_rejected(self):
        # These are documented fields, not a fictional capability/flush ACK.
        mutations = [('status', 0, 13), ('status', 1, 0), ('status', 5, 2),
                     ('status', 6, 25), ('status', 25, 3), ('status', 28, 0),
                     ('status', 7, 0), ('status', 8, 2), ('status', 12, 0),
                     ('status', 48, 1), ('status', 13, 99), ('status', 63, 1),
                     ('status', 20, 1), ('status', 20, 2), ('status', 20, 4),
                     ('status', 20, 8), ('status', 47, 1),
                     ('identity', 0, 1), ('identity', 6, 23), ('identity', 7, 1),
                     ('identity', 8, 3), ('identity', 8, 4), ('identity', 8, 15),
                     ('identity', 52, 0), ('identity', 54, 0)]
        for target, offset, value in mutations:
            status, identity = map(bytearray, official_reports())
            (status if target == 'status' else identity)[offset] = value
            with self.subTest(target=target, offset=offset, value=value), self.assertRaises(ValueError):
                parse_device_state(bytes(status), bytes(identity))

    def test_truncated_unprefixed_mutable_and_unknown_controller_identity_rejected(self):
        status, identity = official_reports()
        for bad in (status[1:], status + b'\0', bytearray(status)):
            with self.subTest(kind=type(bad), size=len(bad)), self.assertRaises(ValueError):
                parse_device_state(bad, identity)
        for bad_status, bad_identity in (official_reports(board=b'\0' * 8),
                                         official_reports(address='00:00:00:00:00:00'),
                                         official_reports(address='12-34-56-78-9A-BC')):
            with self.assertRaises(ValueError):parse_device_state(bad_status, bad_identity)


class FakeReports:
    def __init__(self, path):
        self.path = path
        self.events = []
        self.status, self.identity = official_reports(uptime=100)
        self.status_queue = []
        self.open_error = None
        self.close_result = True
    def open(self):
        self.events.append('open')
        if self.open_error:raise self.open_error
        return self
    def read(self, report_id):
        self.events.append(report_id)
        if report_id == 1:
            return self.status_queue.pop(0) if self.status_queue else self.status
        if report_id == 13:return self.identity
        raise AssertionError('Observer attempted undocumented report')
    def close(self):
        self.events.append('close')
        if isinstance(self.close_result, Exception):raise self.close_result
        return self.close_result


class ObserverTests(unittest.TestCase):
    def observer(self, **kwargs):
        self.report = FakeReports('matched')
        defaults = dict(paths=lambda:['unrelated', 'matched'],
                        container=lambda path:'chosen' if path == 'matched' else 'other',
                        reports_factory=lambda path:self.report)
        defaults.update(kwargs)
        return BridgeControlObserver('CHOSEN', **defaults)

    def test_exact_container_and_status_identity_status_reads_only(self):
        observer = self.observer(); self.addCleanup(observer.close)
        initial = observer.open()
        self.assertEqual(observer.path, 'matched')
        self.assertEqual(self.report.events, ['open', 1, 13, 1])
        self.report.status, self.report.identity = official_reports(uptime=101)
        self.assertEqual(observer.check(), replace(initial, uptime=101))
        self.assertEqual(self.report.events[-3:], [1, 13, 1])
        with self.assertRaises(RuntimeError):observer.open()

    def test_missing_or_ambiguous_container_never_opens_fallback(self):
        for paths in ([], ['unrelated'], ['matched', 'duplicate']):
            observer = self.observer(paths=lambda:paths,
                                     container=lambda p:'other' if p == 'unrelated' else 'chosen')
            with self.subTest(paths=paths), self.assertRaises(OSError):observer.open()
            self.assertEqual(self.report.events, [])
            self.assertIsNone(observer.reports)

    def test_partial_open_failure_keeps_exact_handle_for_explicit_cleanup(self):
        observer = self.observer(); self.report.open_error = OSError('open incomplete')
        with self.assertRaisesRegex(OSError, 'open incomplete'):observer.open()
        self.assertIs(observer.reports, self.report)
        self.assertEqual(self.report.events, ['open'])
        self.assertTrue(observer.close())
        self.assertEqual(self.report.events, ['open', 'close'])

    def test_cleanup_failure_retains_control_owner_and_can_retry(self):
        for failure in (False, OSError('free failed')):
            observer = self.observer(); observer.open();self.report.close_result = failure
            if failure is False:self.assertFalse(observer.close())
            else:
                with self.assertRaisesRegex(OSError, 'free failed'):observer.close()
            self.assertIs(observer.reports, self.report)
            self.assertIsNotNone(observer.expected)
            self.report.close_result = True
            self.assertTrue(observer.close())
            self.assertIsNone(observer.reports)
            self.assertIsNone(observer.expected)

    def test_settings_hid_output_counter_reboot_and_identity_change_fail(self):
        for changes in ({'revision':0x4322}, {'count':0x2469}, {'uptime':99},
                        {'address':'12:34:56:78:9A:BD'}, {'board':b'87654321'}):
            observer = self.observer();self.addCleanup(observer.close);observer.open()
            options = {'uptime':101};options.update(changes)
            self.report.status, self.report.identity = official_reports(**options)
            with self.subTest(changes=changes), self.assertRaises(OSError):observer.check()

    def test_torn_snapshot_is_rejected_before_publishing_ready(self):
        observer = self.observer();self.addCleanup(observer.close)
        self.report.status_queue = [official_reports(uptime=100)[0],
                                    official_reports(uptime=101, revision=0x4322)[0]]
        with self.assertRaisesRegex(OSError, 'observation'):observer.open()
        self.assertIsNone(observer.expected)
        self.assertIs(observer.reports, self.report)

    def test_container_replacement_stops_before_more_control_reads(self):
        current = ['chosen']
        observer = self.observer(paths=lambda:['matched'], container=lambda path:current[0])
        self.addCleanup(observer.close);observer.open()
        before = list(self.report.events);current[0] = 'different'
        with self.assertRaisesRegex(OSError, 'container'):observer.check()
        self.assertEqual(self.report.events, before)


class NativeReadOnlyTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.kernel = SimpleNamespace(CreateFileW=Mock(return_value=0x123456789),
                                      CloseHandle=Mock(return_value=True))
        self.winusb = SimpleNamespace(WinUsb_Initialize=Mock(side_effect=self.initialize),
                                      WinUsb_Free=Mock(return_value=True),
                                      WinUsb_ControlTransfer=Mock(side_effect=self.transfer))
        self.patch = patch('bridge_control.C.WinDLL', side_effect=lambda name, **kw:
                           self.kernel if name == 'kernel32' else self.winusb)
        self.patch.start();self.addCleanup(self.patch.stop)
        self.report = official_reports()[0]
        self.transferred = 64
        self.native = WinUsbReports(r'\\?\usb#vid_054c&pid_0ce6&mi_05#one')

    def initialize(self, file, usb):
        C.cast(usb, C.POINTER(C.c_void_p)).contents.value = 0x23456789A
        return True

    def transfer(self, usb, setup, buffer, length, transferred, overlapped):
        self.events.append((usb.value, setup.request_type, setup.request, setup.value,
                            setup.index, setup.length, length, overlapped))
        C.memmove(buffer, self.report, len(self.report))
        C.cast(transferred, C.POINTER(W.ULONG)).contents.value = self.transferred
        return True

    def test_native_pointer_width_setup_layout_and_official_read_request(self):
        self.assertEqual(C.sizeof(_Setup), 8)
        self.native.open();self.addCleanup(self.native.close)
        self.assertEqual(self.native.read(1), self.report)
        self.assertEqual(self.events, [(0x23456789A, 0xC1, 0x31, 1, 5, 64, 64, None)])
        self.assertIs(self.kernel.CreateFileW.restype, W.HANDLE)
        args = self.kernel.CreateFileW.call_args.args
        self.assertEqual(args[1:6], (0xC0000000, 0, None, 3, 0x40000080))
        with self.assertRaises(ValueError):self.native.read(7)
        self.assertEqual(len(self.events), 1)

    def test_short_read_is_rejected(self):
        self.native.open();self.addCleanup(self.native.close);self.transferred = 63
        with self.assertRaisesRegex(OSError, 'short read'):self.native.read(1)

    def test_partial_initialize_failure_keeps_parent_for_cleanup(self):
        self.winusb.WinUsb_Initialize.side_effect = lambda file, usb:False
        with self.assertRaisesRegex(OSError, 'initialization'):self.native.open()
        self.assertEqual(self.native.file, 0x123456789)
        self.assertTrue(self.native.close())
        self.winusb.WinUsb_Free.assert_not_called()
        self.kernel.CloseHandle.assert_called_once_with(0x123456789)

    def test_failed_usb_free_keeps_both_handles_without_closing_parent(self):
        self.native.open();self.winusb.WinUsb_Free.return_value = False
        with self.assertRaisesRegex(OSError, 'WinUSB handle cleanup'):self.native.close()
        self.kernel.CloseHandle.assert_not_called()
        self.assertEqual(self.native.usb.value, 0x23456789A)
        self.winusb.WinUsb_Free.return_value = True
        self.assertTrue(self.native.close())
        self.assertIsNone(self.native.file)
        self.assertIsNone(self.native.usb.value)

    def test_failed_parent_close_retains_only_parent_for_retry(self):
        self.native.open();self.kernel.CloseHandle.return_value = False
        with self.assertRaisesRegex(OSError, 'file handle cleanup'):self.native.close()
        self.assertIsNone(self.native.usb.value)
        self.assertEqual(self.native.file, 0x123456789)
        self.kernel.CloseHandle.return_value = True
        self.assertTrue(self.native.close())
        self.winusb.WinUsb_Free.assert_called_once()
        self.assertEqual(self.kernel.CloseHandle.call_count, 2)

    def test_busy_device_never_acquires_or_steals_owner(self):
        self.kernel.CreateFileW.return_value = C.c_void_p(-1).value
        with self.assertRaisesRegex(OSError, 'busy/unavailable'):self.native.open()
        self.assertIsNone(self.native.file)
        self.winusb.WinUsb_Initialize.assert_not_called()
        self.assertTrue(self.native.close())
        self.kernel.CloseHandle.assert_not_called()


class CompositeOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.time = 10.
        self.renderer_close = True
        self.observer_close = True
        self.observer_open_hook = None
        self.observer_check_error = None
        self.row = dict(endpoint_id='chosen-endpoint', container_id='chosen-container',
                        name='chosen-name', mix_channels=4, mix_rate=48000,
                        channel_mask=0x33, maxOutputChannels=4)
        world = self
        class Renderer:
            def __init__(self, row, **kwargs):self.row = row
            def open(self):world.events.append('render open');return self
            def check_binding(self):world.events.append('render check');return self.row
            def write(self, data, *, before_write=None):
                if before_write is not None:before_write()
                world.events.append('write');return len(data) // 8
            def request_stop(self):world.events.append('render cancel')
            def close(self):world.events.append('render close');return world.renderer_close
            def snapshot(self):return BridgeRenderStatus()
        class Observer:
            def __init__(self, container):pass
            def open(self):
                world.events.append('control open')
                if world.observer_open_hook:world.observer_open_hook()
            def check(self):
                world.events.append('control check')
                if world.observer_check_error:raise world.observer_check_error
            def close(self):world.events.append('control close');return world.observer_close
        self.factories = dict(renderer_factory=Renderer, observer_factory=Observer,
                              clock=lambda:self.time)

    def transport(self, **kwargs):
        return BridgeDeviceTransport(self.row, **dict(self.factories, **kwargs))

    def test_manual_confirmation_is_strict_per_instance_and_prepare_has_no_io(self):
        for value in (False, None, 1, 'confirmed'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.transport(manual_raw_confirmed=value)
        transport = self.transport(manual_raw_confirmed=True)
        self.assertEqual(transport.check_binding(), self.row)
        self.assertEqual(self.events, [])
        self.assertTrue(transport.snapshot().host_closed)
        with self.assertRaises(ValueError):self.transport()

    def test_output_endpoint_cannot_be_loopback_source(self):
        with self.assertRaises(ValueError):
            self.transport(manual_raw_confirmed=True, source_endpoint_id='chosen-endpoint')
        self.assertEqual(self.events, [])

    def test_cancel_during_control_open_never_opens_renderer_and_retains_control_debt(self):
        transport = self.transport(manual_raw_confirmed=True)
        self.observer_open_hook = transport.request_stop
        with self.assertRaisesRegex(RuntimeError, 'cancelled'):transport.open()
        self.assertNotIn('render open', self.events)
        self.assertTrue(transport.snapshot().cleanup_pending)
        self.assertTrue(transport.close())
        self.assertNotIn('render close', self.events)
        self.assertEqual(self.events[-1], 'control close')
        with self.assertRaisesRegex(RuntimeError, 'cancelled'):transport.open()

    def test_failed_audio_close_holds_control_owner_until_explicit_retry(self):
        transport = self.transport(manual_raw_confirmed=True);transport.open()
        self.renderer_close = False
        with self.assertRaisesRegex(RuntimeError, 'audio stream cleanup'):transport.close()
        self.assertNotIn('control close', self.events)
        self.assertTrue(transport.snapshot().cleanup_pending)
        self.assertFalse(transport.snapshot().host_closed)
        with self.assertRaisesRegex(RuntimeError, 'cancelled'):transport.write(bytes(8))
        self.renderer_close = True
        self.assertTrue(transport.close())
        self.assertEqual(self.events[-2:], ['render close', 'control close'])

    def test_failed_control_close_retries_control_without_reclosing_audio(self):
        transport = self.transport(manual_raw_confirmed=True);transport.open()
        self.observer_close = False
        with self.assertRaisesRegex(RuntimeError, 'control handle cleanup'):transport.close()
        self.assertTrue(transport.snapshot().cleanup_pending)
        self.observer_close = True
        self.assertTrue(transport.close())
        self.assertEqual(self.events.count('render close'), 1)
        self.assertEqual(self.events.count('control close'), 2)

    def test_observer_change_before_write_prevents_pcm_and_keeps_cleanup_debt(self):
        transport = self.transport(manual_raw_confirmed=True);transport.open()
        self.time += .11
        self.observer_check_error = OSError('device/settings changed')
        self.assertFalse(transport._monitor_once())
        with self.assertRaisesRegex(OSError, 'device/settings changed'):transport.write(bytes(8))
        self.assertNotIn('write', self.events)
        self.assertTrue(transport.snapshot().cleanup_pending)
        self.assertTrue(transport.close())


if __name__ == '__main__':
    unittest.main()
