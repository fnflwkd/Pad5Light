"""Recovery/refresh boundary regressions; isolated device and Windows APIs."""
import threading
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from connection_recovery import RecoveryResult,wait_for_device
import test_keyboard_recovery as recovery_fixture
import test_studio_ui as studio_fixture
import test_reset_protocol as protocol_fixture
from test_firmware_compat import FirmwareDevice,SUPPORTED
from remapping import MacroClient


class RecoveryTests(unittest.TestCase):
    make=recovery_fixture.RecoveryTests.make
    inline=recovery_fixture.RecoveryTests.inline
    def test_shortcut_owner_must_finish_before_restore(self):
        import connection_recovery as recovery
        a=self.make();a.shortcut=NS(stop=Mock(),finish_stop=Mock(return_value=False))
        with patch('task_exclusion.device_work_active',return_value=False),patch.object(recovery,'reset_device',return_value=RecoveryResult(b'a',True)) as reset,patch.object(recovery.threading,'Thread',side_effect=self.inline):
            recovery.request(a);reset.assert_not_called();a.shortcut.stop.assert_called_once()
            a.shortcut.finish_stop.return_value=True;self.callbacks.pop(0)();self.callbacks.pop(0)()
            reset.assert_called_once()
            a.studio_window.discover.assert_called_once_with(restore=False,preferred_path=b'a')
    def test_final_refresh_clears_only_verified_target_errors(self):
        import connection_recovery as recovery
        a=self.make();a.xbox.worker.path=b'a';a.xbox.worker.run_error='old read error';a.xbox.worker.clear_cleanup_kinds=Mock()
        with patch('task_exclusion.device_work_active',return_value=False),patch.object(recovery,'reset_device',return_value=RecoveryResult(b'a',True)),patch.object(recovery.threading,'Thread',side_effect=self.inline):
            recovery.request(a);self.callbacks.pop(0)()
        self.assertIsNone(a.xbox.worker.run_error);a.xbox.worker.clear_cleanup_kinds.assert_called_once()
        a.studio_window.discover.assert_called_once_with(restore=False,preferred_path=b'a')
    def test_same_path_retry_and_cancellation_never_writes(self):
        value=object()
        with patch('remapping.device_operation',side_effect=[OSError('absent'),value]) as io,patch('connection_recovery.time.sleep'):
            self.assertIs(wait_for_device(b'a',lambda:True),value)
        self.assertTrue(all(c.args[0]==b'a' for c in io.call_args_list))
        with patch('remapping.device_operation') as io:
            with self.assertRaisesRegex(RuntimeError,'취소'):wait_for_device(b'a',lambda:False)
            io.assert_not_called()
    def test_reconnect_timeout_is_bounded_and_not_success(self):
        with patch('remapping.device_operation',side_effect=OSError('absent')),patch('connection_recovery.time.monotonic',side_effect=[0,0,11]):
            with self.assertRaisesRegex(RuntimeError,'시간 초과'):wait_for_device(b'a',lambda:True)
    def test_usb_confirmation_returned_after_deadline_is_not_success(self):
        with patch('remapping.device_operation',return_value=object()),patch('connection_recovery.time.monotonic',side_effect=[0,0,11]):
            with self.assertRaisesRegex(RuntimeError,'시간 초과'):wait_for_device(b'a',lambda:True)
    def test_callback_failure_does_not_unlock_live_restore_or_start_another(self):
        import connection_recovery as recovery
        a=self.make();thread=Mock();thread.is_alive.return_value=True
        with patch('task_exclusion.device_work_active',return_value=False),patch.object(recovery.threading,'Thread',return_value=thread):
            recovery.request(a)
            controller=a.recovery_controller
            with patch.object(controller,'_tick',side_effect=ValueError('UI failed')):controller.tick()
            self.assertEqual(controller.phase,'error_wait');self.assertTrue(controller.cancel.is_set())
            controller.tick();self.assertTrue(a.recovery_active)
            recovery.request(a);thread.start.assert_called_once()
            thread.is_alive.return_value=False;controller.tick()
            self.assertFalse(a.recovery_active);self.assertEqual(controller.phase,'done')
            a.studio_window.discover.assert_not_called()


class USBProtocolTests(unittest.TestCase):
    patches=protocol_fixture.ResetProtocolTests.patches
    def test_reconnect_delivery_error_is_not_resent_and_return_is_verified(self):
        from connection_recovery import reset_device
        for version in SUPPORTED:
            for schema in ((19,20) if version in SUPPORTED[2:] else (19,)):
                with self.subTest(version=version,schema=schema):
                    self.check_reconnect(version,schema)
    def check_reconnect(self,version,schema):
        from connection_recovery import reset_device
        d=FirmwareDevice(version,schema);c=MacroClient(d,sleep=lambda _:None)
        original=d.send_feature_report
        def send(packet):
            result=original(packet)
            if packet[2]==9:
                raw=bytearray(d.reply);raw[5]=1;d.reply=bytes(raw)
            return result
        d.send_feature_report=send
        with self.patches(c),patch.object(c,'reconnect_usb',side_effect=OSError('delivered')) as reconnect,patch('connection_recovery.wait_for_device',side_effect=lambda path,valid:c.read()) as returned:
            self.assertEqual(reset_device(b'a',lambda:True),RecoveryResult(b'a',True))
        reconnect.assert_called_once();returned.assert_called_once();self.assertFalse(d.saved)


class DiscoveryTests(unittest.TestCase):
    setUp=studio_fixture.StudioUITests.setUp
    tearDown=studio_fixture.StudioUITests.tearDown
    pump=studio_fixture.StudioUITests.pump
    def test_recovered_refresh_never_repeats_journal_restoration(self):
        self.pump()
        with patch('xbox_backend.recover_pending') as backend,patch('hidhide.recover_all') as hide,patch('xbox_remap_session.recover_all') as xbox,patch('temporary_remap.recover_previous') as temporary:
            self.p.discover(restore=False,preferred_path=b'mock');self.pump(1)
        for operation in (backend,hide,xbox,temporary):operation.assert_not_called()
        self.assertTrue(self.p.connected)
    def test_recovered_refresh_does_not_adopt_another_pico(self):
        self.pump()
        with patch('studio_ui.devices',return_value=[{'path':b'other'}]),patch.object(self.p,'read') as read:
            self.p.discover(restore=False,preferred_path=b'mock');self.pump(.3)
        read.assert_not_called();self.assertFalse(self.p.connected);self.assertEqual(self.p.device.current(),-1)
    def test_strengths_disabled_for_restore_then_reenabled(self):
        self.pump();self.app.recovery_active=True;self.p.strength_state()
        self.assertEqual(str(self.p.intensity_scale['state']),'disabled')
        self.app.recovery_active=False;self.p.strength_state()
        self.assertEqual(str(self.p.intensity_scale['state']),'normal')


class ShortcutTests(unittest.TestCase):
    def test_cleanup_waits_for_worker_and_retries_held_key_release(self):
        from mute_shortcut import ShortcutMonitor
        monitor=ShortcutMonitor();monitor.thread=Mock(is_alive=Mock(return_value=True))
        monitor.injector=NS(held=[1],cleanup=Mock())
        self.assertFalse(monitor.finish_stop());monitor.injector.cleanup.assert_not_called()
        monitor.thread.is_alive.return_value=False
        self.assertFalse(monitor.finish_stop());self.assertEqual(monitor.injector.held,[1])
        monitor.injector.cleanup.side_effect=lambda:monitor.injector.held.clear()
        self.assertTrue(monitor.finish_stop());self.assertEqual(monitor.status,'OFF')


class TimerTests(unittest.TestCase):
    def test_ui_exception_does_not_lose_lifecycle_timer(self):
        from app import App
        a=NS(closing=False,root=Mock(),tick=Mock())
        with patch.object(App,'_tick',side_effect=OSError('transient')),patch('remap_diagnostics.log') as log:
            App.tick(a)
        a.root.after.assert_called_once_with(1000,a.tick);log.assert_called_once()
    def test_closing_does_not_rearm_timer(self):
        from app import App
        a=NS(closing=True,root=Mock(),tick=Mock())
        with patch.object(App,'_tick'):App.tick(a)
        a.root.after.assert_not_called()


if __name__=='__main__':unittest.main()
