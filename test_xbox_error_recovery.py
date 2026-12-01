import ctypes as c
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock,patch
import xbox_backend as xb
import watchdog_service as watchdog
import test_xbox_native as native
import test_xbox as fixtures
from xbox_input import XboxInput,CleanupIssue

class NativeIoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        native.NativeLifetimeTests.setUpClass();cls.dll=native.NativeLifetimeTests.dll
        cls.dll.ds5test_checked_io.argtypes=[c.c_uint32,c.c_uint32,c.POINTER(c.c_uint32)]
        cls.dll.ds5test_checked_io.restype=c.c_uint32
        cls.dll.ds5test_connected.argtypes=[c.c_void_p];cls.dll.ds5test_connected.restype=None
    make_backend=native.NativeLifetimeTests.make_backend
    def test_immediate_failure_never_waits(self):
        for error in (6,87,1167,8):
            waited=c.c_uint32()
            self.assertEqual(self.dll.ds5test_checked_io(error,0,c.byref(waited)),error)
            self.assertEqual(waited.value,0)
    def test_synchronous_success_never_waits(self):
        waited=c.c_uint32();self.assertEqual(self.dll.ds5test_checked_io(0,6,c.byref(waited)),0)
        self.assertEqual(waited.value,0)
    def test_pending_success_and_error_are_propagated(self):
        for error in (0,6,995,1167):
            waited=c.c_uint32()
            self.assertEqual(self.dll.ds5test_checked_io(997,error,c.byref(waited)),error)
            self.assertEqual(waited.value,1)
    def test_invalid_bus_input_submission_returns_error_instead_of_hanging(self):
        b=self.make_backend();start=time.monotonic()
        with self.assertRaises(RuntimeError):b.update((1,2,3,4,5,6,7))
        self.assertLess(time.monotonic()-start,.5)
    def test_invalid_bus_add_does_not_scan_every_slot(self):
        b=self.make_backend();start=time.monotonic()
        self.assertNotEqual(self.dll.vigem_target_add(b.client,b.target),xb.SUCCESS)
        self.assertLess(time.monotonic()-start,.5)
    def test_invalid_bus_remove_fails_promptly(self):
        b=self.make_backend();self.dll.ds5test_connected(b.target);start=time.monotonic()
        self.assertNotEqual(self.dll.vigem_target_remove(b.client,b.target),xb.SUCCESS)
        self.assertLess(time.monotonic()-start,.5)
    def test_retained_owner_blocks_restart_then_recovery_releases_it(self):
        b=self.make_backend();b.set_feedback(Mock());dll=b.dll
        proxy=Mock(wraps=dll);proxy.ds5light_x360_stop.return_value=0;b.dll=proxy
        try:
            with self.assertRaises(RuntimeError):b.close()
            with self.assertRaises(RuntimeError):xb.XboxBackend()
            with self.assertRaises(RuntimeError):XboxInput().start(b'fake',fixtures.FakeDevice,fixtures.FakeBackend)
            self.assertTrue(xb.pending_cleanup())
        finally:b.dll=dll
        self.assertEqual(xb.recover_pending(),1);self.assertFalse(xb.pending_cleanup())
        self.assertIsNone(b.client);self.assertIsNone(b.callback)
    def test_unused_ds4_exports_and_old_unregister_are_absent(self):
        dll=xb.library()
        for name in ('vigem_target_ds4_alloc','vigem_target_ds4_update','vigem_target_add_async','vigem_target_x360_unregister_notification'):
            with self.assertRaises(AttributeError):getattr(dll,name)
        self.assertFalse((Path(__file__).parent/'vendor/vigem/ViGEmClient.dll').exists())

class RecoveryTests(unittest.TestCase):
    def test_old_client_without_checked_io_is_rejected(self):
        dll=Mock();dll.ds5light_client_abi.return_value=1
        with patch('xbox_backend.c.CDLL',return_value=dll):
            with self.assertRaises(RuntimeError):xb.library()
    def test_native_retry_precedes_unhide_and_watchdog_stop(self):
        w=XboxInput();events=[];w.watchdog=Mock()
        w.watchdog.close.side_effect=lambda:events.append('stop')
        w.cleanup_errors=[CleanupIssue('backend','failed')];w.cleanup_error='failed'
        with patch('xbox_input.recover_pending',side_effect=lambda:events.append('native') or 1),patch('hidhide.recover_all',side_effect=lambda:events.append('unhide') or 'OK'):
            w.restore_hiding()
        self.assertEqual(events,['native','unhide']);self.assertIsNone(w.cleanup_error)
    def test_native_retry_failure_preserves_hiding_and_service(self):
        w=XboxInput();w.watchdog=Mock()
        with patch('xbox_input.recover_pending',side_effect=RuntimeError('still pending')),patch('hidhide.recover_all') as unhide:
            with self.assertRaises(RuntimeError):w.restore_hiding()
            unhide.assert_not_called();w.watchdog.close.assert_not_called()
    def test_active_worker_cannot_be_recovered_concurrently(self):
        w=XboxInput();w.thread=Mock();w.thread.is_alive.return_value=True
        with patch('xbox_input.recover_pending') as recover:
            with self.assertRaises(RuntimeError):w.restore_hiding()
            recover.assert_not_called()
    def test_worker_keeps_hide_and_watchdog_until_native_recovery(self):
        w=XboxInput();w.use_hidhide=True;d=fixtures.FakeDevice();b=fixtures.FakeBackend()
        hide=Mock();service=Mock()
        def fail():xb._PENDING.add(b);raise RuntimeError('stop failed')
        b.close=fail
        try:
            with patch('watchdog_service.ensure_running'),patch('hid.device',return_value=d),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_remap_session.Session',return_value=Mock(begin=Mock(return_value=None),reason='unsupported test fixture')),patch('xbox_input.confirm_studio'),patch('hidhide.preflight'),patch('hidhide.prepare_access'),patch('hidhide.Session',return_value=hide),patch('watchdog_service.control',return_value=service),patch('hidhide.recover') as access:
                w.start(b'fake',backend_factory=lambda:b);fixtures.until(lambda:w.updates>0)
                w.stop();fixtures.until(lambda:not w.alive)
                hide.close.assert_not_called();access.assert_not_called();service.close.assert_not_called()
            b.close=lambda:xb._PENDING.discard(b)
            with patch('hidhide.recover_all',return_value='OK'):w.restore_hiding()
            service.close.assert_not_called();self.assertFalse(xb.pending_cleanup());self.assertIsNone(w.cleanup_error)
        finally:xb._PENDING.discard(b)

class CleanupPublicationTests(unittest.TestCase):
    def test_released_backend_warning_clears_after_recovery(self):
        w=XboxInput();w.set_cleanup_errors([CleanupIssue('backend','remove uncertain')])
        with patch('xbox_input.recover_pending',return_value=0),patch('hidhide.recover_all',return_value='OK'),patch('watchdog_service.control'):
            w.restore_hiding()
        self.assertIsNone(w.cleanup_error);self.assertEqual(w.phase,'idle');self.assertEqual(w.mode_label,'OFF')
    def test_log_failure_does_not_lose_cleanup_failure(self):
        w=XboxInput();w.report=Mock(side_effect=OSError('logger'))
        d=Mock();d.open_path.side_effect=OSError('open failed');d.close.side_effect=OSError('close failed')
        w.run(b'fake',lambda:d,Mock())
        self.assertIn('close failed',w.cleanup_error);self.assertEqual(w.mode_label,'복구 필요')
        self.assertIn('open failed',w.run_error)
    def test_failed_recovery_retains_unresolved_errors(self):
        w=XboxInput();w.set_cleanup_errors([CleanupIssue('hide','hide failed'),CleanupIssue('rumble','rumble failed')])
        with patch('hidhide.recover_all',side_effect=OSError('restore failed')):
            with self.assertRaises(OSError):w.restore_hiding()
        self.assertIn('restore failed',w.cleanup_error)
        with patch('hidhide.recover_all',return_value='OK'),patch('watchdog_service.control'):
            w.restore_hiding()
        self.assertEqual(w.cleanup_error,'rumble failed')
    def test_logging_failure_allows_repeated_start_stop(self):
        w=XboxInput();w.report=Mock(side_effect=OSError('logger'))
        for _ in range(3):
            w.start(b'fake',fixtures.FakeDevice,fixtures.FakeBackend)
            fixtures.until(lambda:w.updates>0)
            w.stop();fixtures.until(lambda:not w.alive)
            self.assertIsNone(w.run_error);self.assertIsNone(w.cleanup_error);self.assertEqual(w.status,'OFF')


if __name__=='__main__':unittest.main()
