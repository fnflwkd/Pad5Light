"""Recovery UI integration with mocked device I/O; no hardware or audio."""
import time
import queue
import threading
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from app import App
from connection_recovery import Recovery, RecoveryResult, reset_device
from remapping import Snapshot, EMPTY
from studio_slots import Slot
from studio_ui import StudioWindow
import test_remapping as fixture
from xbox_input import XboxInput


class RecoveryRemapTests(unittest.TestCase):
    setUp = fixture.RemapUITests.setUp

    def test_recovery_refresh_unlocks_verified_remap(self):
        self.check_refresh(0)

    def test_no_saved_slot_refresh_unlocks_without_claiming_restore(self):
        self.check_refresh(None, initially_selected=False)

    def check_refresh(self, index, initially_selected=True):
        a = self.app
        a.remap_panel = self.panel
        a.status = Mock()
        a.xbox = NS(busy=False, worker=XboxInput(), pause=Mock())
        a.xbox.worker.path = b'other'
        a.xbox.worker.run_error = 'other Pico error'
        a.finish_device_read = lambda: App.finish_device_read(a)
        studio = a.studio_window = StudioWindow(a, parent=self.root, auto_read=False)
        profile = dict(index=index, name='Audio' if index is not None else '', edited=False)
        snapshot = Snapshot('1.42.0', profile, 0xffffffff, 0, (EMPTY,)*32)
        self.panel.snapshot = snapshot
        studio.paths = [b'a']
        studio.device.configure(values=['Pico'])
        if initially_selected:
            studio.device.current(0)
        studio.profile = profile
        studio.connected = True
        r = Recovery.__new__(Recovery)
        r.app = a
        r.path = b'a' if initially_selected else None
        a.recovery_controller = r
        a.recovery_active = True
        r.phase = 'restore'
        r.deadline = time.monotonic()+60
        r.cancel = threading.Event()
        r.results = queue.Queue()
        r.results.put((RecoveryResult(b'a', index is not None), None))
        def io(path, index=None, action=None, value=None, **kwargs):
            if action == 'read_profile': return profile
            if action == 'match_slot': return None
            if action == 'read_strengths':
                return dict(profile=profile, intensity=100, gain=1.0, trigger=0, ah=1), {}
            return [Slot(0, 'saved', 'Audio')]
        options = dict(firmware='1.42.0', profile=profile, values=dict(polling=0, idle_minutes=5, never_disconnect=0), errors={})
        with patch('studio_ui.devices', return_value=[dict(path=b'a')]), patch('studio_ui.run_device', side_effect=io), patch('device_settings_ui.device_operation', return_value=options), patch('remap_ui.device_operation', return_value=snapshot), patch('temporary_remap.path_for') as journal:
            journal.return_value.exists.return_value = False
            r._tick()
            self.assertFalse(self.panel.edit_available())
            deadline = time.monotonic()+4
            while r.phase != 'done' and time.monotonic() < deadline:
                self.root.update()
                time.sleep(.01)
            self.panel.update_availability()
            self.assertEqual(r.phase, 'done', a.status.set.call_args)
            self.assertIsNotNone(self.panel.snapshot, (self.panel.status.get(), studio.status.get(), a.status.set.call_args, studio.profile, studio.connected, a.shared_read_pending))
            self.assertTrue(self.panel.edit_available())
            self.assertEqual(str(self.panel.apply_button['state']), 'normal')
            self.assertEqual(a.xbox.worker.run_error, 'other Pico error')
            if index is None:
                self.assertIn('슬롯 번호 미확인', studio.loaded_label.cget('text'))
                self.assertIn('현재 설정 조회 완료', a.status.set.call_args.args[0])
                self.assertNotIn('연결 복구 완료', a.status.set.call_args.args[0])

    def test_no_saved_slot_does_not_activate_or_reconnect(self):
        import test_reset_protocol as protocol
        from test_firmware_compat import FirmwareDevice
        from remapping import MacroClient
        d = FirmwareDevice('1.42.0')
        c = MacroClient(d, sleep=lambda _: None)
        profile = dict(index=None, name='', edited=False)
        with protocol.ResetProtocolTests().patches(c), patch.object(c.studio, 'profile', return_value=profile), patch.object(c, 'reconnect_usb') as reconnect:
            self.assertEqual(reset_device(None, lambda: True), RecoveryResult(b'a', False))
            reconnect.assert_not_called()
        self.assertFalse(d.activated)
        self.assertFalse(d.saved)

    def test_other_errors_keep_snapshot_invalid_and_skip_refresh(self):
        a = self.app
        a.status = Mock()
        a.remap_panel = self.panel
        a.studio_window.invalidate = Mock()
        a.studio_window.discover = Mock()
        r = Recovery.__new__(Recovery)
        r.app = a
        r.finish(RuntimeError('device changed'))
        self.assertIsNone(self.panel.snapshot)
        a.studio_window.discover.assert_not_called()
        self.assertIn('복구 중단', a.status.set.call_args.args[0])

    def test_queued_no_slot_result_after_deadline_does_not_start_refresh(self):
        r = Recovery.__new__(Recovery)
        r.app = self.app
        r.phase = 'restore'
        r.cancel = threading.Event()
        r.deadline = 0
        r.results = queue.Queue()
        r.results.put((RecoveryResult(b'a', False), None))
        r.finish = Mock()
        r.refresh = Mock()
        r._tick()
        r.refresh.assert_not_called()
        self.assertIn('시간 초과', r.finish.call_args.args[0])

    def test_recovery_refresh_does_not_prompt_for_new_journal(self):
        with patch('temporary_remap.path_for') as journal, patch('remap_ui.messagebox.askyesno') as confirm, patch.object(self.panel, 'task') as task:
            journal.return_value.exists.return_value = True
            self.panel.read(recovery_path=b'a')
        confirm.assert_not_called()
        task.assert_not_called()
        self.assertIn('복구 기록', self.panel.status.get())

    def test_recovery_refresh_that_cannot_start_releases_lock(self):
        a = self.app
        a.remap_panel = self.panel
        a.status = Mock()
        a.xbox = NS(worker=XboxInput())
        a.studio_window.connected = False
        a.studio_window.profile = None
        a.studio_window.discover = Mock()
        r = Recovery.__new__(Recovery)
        r.app = a
        r.refresh(RecoveryResult(b'a', False))
        self.assertEqual(r.phase, 'done')
        self.assertFalse(a.shared_read_pending)
        self.assertIsNone(self.panel.snapshot)
        self.assertIn('조회 미완료', a.status.set.call_args.args[0])


if __name__ == '__main__': unittest.main()
