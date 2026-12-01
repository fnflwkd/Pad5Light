import queue
import threading
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from xbox_input import XboxInput, CleanupIssue
from xbox_ui import XboxUI
from connection_recovery import Recovery, RecoveryResult, request

class RetainedDeviceTests(unittest.TestCase):
    def failed_owner(self):
        worker = XboxInput()
        device = Mock()
        device.open_path.side_effect = OSError('open failed')
        device.close.side_effect = OSError('close failed')
        worker.run(b'pad', lambda: device, Mock())
        return worker, device

    def test_failed_close_retains_exact_handle(self):
        worker, device = self.failed_owner()
        self.assertIs(getattr(worker, 'pending_device', None), device)

    def test_failed_close_blocks_restart(self):
        worker, device = self.failed_owner()
        with patch('xbox_input.pending_cleanup', return_value=False), patch('xbox_input.threading.Thread') as thread:
            with self.assertRaisesRegex(RuntimeError, '종료|정리'):
                worker.start(b'other', Mock(), Mock())
            thread.assert_not_called()
        self.assertIn('close failed', worker.cleanup_error)

    def test_recovery_retries_exact_retained_handle(self):
        worker, device = self.failed_owner()
        device.close.side_effect = None
        with patch('xbox_input.recover_pending'), patch('xbox_remap_session.recover_all'), patch('hidhide.recover_all'):
            worker.restore_hiding()
        self.assertEqual(device.close.call_count, 2)
        self.assertIsNone(getattr(worker, 'pending_device', None))
        self.assertNotIn('close failed', worker.cleanup_error or '')

    def test_unrelated_recovery_does_not_claim_rumble_or_device_success(self):
        worker = XboxInput()
        worker.set_cleanup_errors([CleanupIssue('rumble', 'zero uncertain'), CleanupIssue('device', 'close uncertain')])
        ui = XboxUI.__new__(XboxUI)
        ui.worker = worker
        ui.app = NS(closing=False, root=None, studio_window=NS(device=NS(current=lambda:-1), paths=[]))
        ui.jobs = queue.Queue(); ui.jobs.put(('trouble_keep_current', 'archived', None))
        ui.busy = True; ui.button = Mock(); ui.dialog = None; ui.submit = Mock()
        ui.tick()
        self.assertEqual([e.kind for e in worker.cleanup_errors], ['rumble', 'device'])

    def test_recovery_refresh_does_not_erase_unconfirmed_close_or_zero(self):
        worker = XboxInput(); worker.path = b'pad'
        worker.set_cleanup_errors([CleanupIssue('rumble', 'zero uncertain'), CleanupIssue('device', 'close uncertain')])
        app = NS(closing=False, root=Mock(), xbox=NS(worker=worker), remap_panel=Mock(), studio_window=Mock(busy=False), status=Mock())
        recovery = Recovery.__new__(Recovery); recovery.app = app; recovery.complete_refresh = Mock()
        recovery.refresh(RecoveryResult(b'pad', False))
        self.assertEqual([e.kind for e in worker.cleanup_errors], ['rumble', 'device'])

class RecoveryOwnerTests(unittest.TestCase):
    def test_one_stop_failure_does_not_skip_remaining_owners(self):
        app = NS(closing=False, engine=None, root=Mock(), status=Mock(), stop=Mock(),
                 shortcut=Mock(), xbox=Mock(), remap_panel=Mock(), studio_window=Mock())
        app.shortcut.stop.side_effect = OSError('shortcut cleanup failed')
        app.recovery_active = False
        with patch('device_read_state.selected_path', return_value=b'pad'):
            request(app)
        app.stop.assert_called_once()
        app.xbox.disable.assert_called_once()
        app.remap_panel.stop_preview.assert_called()

class RetryAndSequenceTests(unittest.TestCase):
    failed_owner = RetainedDeviceTests.failed_owner
    def test_failed_retry_keeps_owner_and_skips_later_restore_writes(self):
        worker, device = self.failed_owner()
        with patch('xbox_input.recover_pending'), patch('xbox_remap_session.recover_all') as remap, patch('hidhide.recover_all') as hide:
            with self.assertRaisesRegex(OSError, 'close failed'):worker.restore_hiding()
        self.assertIs(worker.pending_device, device)
        remap.assert_not_called();hide.assert_not_called()
        self.assertIn('close failed', worker.cleanup_error)
        worker.clear_cleanup_kinds({'device'})
        self.assertIn('close failed', worker.cleanup_error)

    def test_successful_retry_allows_repeated_new_sessions(self):
        from test_xbox import FakeDevice, FakeBackend, until
        worker, device = self.failed_owner();device.close.side_effect = None
        with patch('xbox_input.recover_pending'), patch('xbox_remap_session.recover_all'), patch('hidhide.recover_all'):
            worker.restore_hiding()
        for _ in range(25):
            d=FakeDevice();b=FakeBackend()
            try:
                worker.start(b'pad', lambda:d, lambda:b)
                until(lambda:worker.updates>0)
            finally:worker.stop()
            until(lambda:not worker.alive)
            self.assertTrue(d.closed);self.assertTrue(b.closed)
            self.assertIsNone(worker.cleanup_error)
        self.assertEqual(device.close.call_count, 2)

    def test_live_reopen_close_failure_retains_new_unpublished_handle(self):
        from test_xbox import FakeDevice, FakeBackend, until
        from remap_connection import Applied
        old=FakeDevice();bad=Mock();bad.open_path.side_effect=OSError('reopen failed')
        bad.close.side_effect=OSError('reopen close failed')
        worker=XboxInput();backend=FakeBackend();factory=Mock(side_effect=[old,bad])
        self.addCleanup(worker.stop)
        worker.start(b'pad',factory,lambda:backend);until(lambda:worker.phase=='running')
        with patch('remap_connection.complete_live_connection',return_value=Applied(None,'ready')):
            with self.assertRaisesRegex(Exception,'reopen close failed'):
                worker.settings_jobs.submit(worker,lambda:Applied(None,'pending',True,False))
        until(lambda:not worker.alive)
        self.assertTrue(old.closed);self.assertTrue(backend.closed)
        self.assertIs(worker.pending_device,bad)
        self.assertIn('reopen close failed',worker.cleanup_error)
        bad.close.side_effect=None;worker.recover_device()
        self.assertIsNone(worker.pending_device)
        self.assertIsNone(worker.cleanup_error)

    def test_connection_recovery_failed_close_never_opens_reset_path(self):
        import time
        worker, device = self.failed_owner()
        recovery=Recovery.__new__(Recovery)
        recovery.app=NS(xbox=NS(worker=worker), closing=False, root=Mock(), status=Mock())
        recovery.path=b'pad';recovery.cancel=threading.Event();recovery.results=queue.Queue()
        with patch('audio.recover_pending') as audio, patch('connection_recovery.reset_device') as reset:
            recovery.launch();recovery.thread.join(2)
            self.assertFalse(recovery.thread.is_alive())
            value,error=recovery.results.get_nowait()
        audio.assert_called_once();reset.assert_not_called()
        self.assertIsNone(value);self.assertIn('close failed',str(error))
        self.assertIs(worker.pending_device,device)

    def test_troubleshooting_exposes_retained_device_retry(self):
        worker,device=self.failed_owner()
        ui=XboxUI.__new__(XboxUI);ui.worker=worker
        ui.app=NS(closing=False, root=None,studio_window=NS(device=NS(current=lambda:-1),paths=[]))
        ui.jobs=queue.Queue();ui.jobs.put(('trouble_probe',dict(text='driver healthy',action=None),None))
        ui.busy=True;ui.button=Mock();ui.dialog=None;ui.submit=Mock();ui.trouble_window=Mock()
        ui.tick()
        result=ui.trouble_window.result.call_args.args[0]
        self.assertEqual(result['action'],'restore')
        self.assertIn('보존한 연결',result['text'])

class RecoveryCloseTests(unittest.TestCase):
    def controller(self):
        r=Recovery.__new__(Recovery)
        r.app=NS(closing=True,recovery_active=True,recovery_waiting=False,root=Mock(),status=Mock())
        r.cancel=threading.Event();r.thread=Mock();r.thread.is_alive.return_value=True
        r.phase='restore';r.path=b'pad';r.results=queue.Queue();r.deadline=float('inf')
        return r

    def test_closing_keeps_live_recovery_owned(self):
        r=self.controller();r._tick()
        self.assertTrue(r.cancel.is_set());self.assertTrue(r.app.recovery_active)
        r.app.root.after.assert_called()

    def test_close_cancel_never_refreshes_a_late_success(self):
        r=self.controller();r.cancel_for_close();r.app.closing=False
        r.results.put((RecoveryResult(b'pad',True),None));r.refresh=Mock()
        r._tick();r.refresh.assert_not_called();self.assertTrue(r.app.recovery_active)
        r.thread.is_alive.return_value=False;r._tick()
        self.assertEqual(r.phase,'done');self.assertFalse(r.app.recovery_active)
        r.refresh.assert_not_called()

    def test_live_recovery_cannot_be_replaced_after_close_cancel(self):
        r=self.controller();r.app.closing=False;r.app.recovery_active=False;r.app.recovery_controller=r
        with patch('connection_recovery.Recovery') as constructor:request(r.app)
        constructor.assert_not_called();self.assertIs(r.app.recovery_controller,r)

class OutputCleanupTests(unittest.TestCase):
    def test_both_cleanup_owners_are_attempted_and_errors_preserved(self):
        from shutdown_cleanup import recover_capture_owners
        calls=[]
        def fail(label):
            calls.append(label);raise RuntimeError(label+' failed')
        with patch('process_audio.recover_pending',side_effect=lambda:fail('process')), patch('audio.recover_pending',side_effect=lambda:fail('audio')):
            with self.assertRaises(RuntimeError) as error:recover_capture_owners()
        self.assertEqual(calls,['process','audio'])
        self.assertIn('process failed',str(error.exception));self.assertIn('audio failed',str(error.exception))

    def test_cancel_shutdown_keeps_pending_state_and_retry_reachable(self):
        from shutdown_cleanup import CaptureCleanup
        cleanup=CaptureCleanup();cleanup.busy=True;cleanup.jobs.put(RuntimeError('owner retained'))
        with patch('shutdown_cleanup.record_failure'),patch('shutdown_cleanup.messagebox.askretrycancel',return_value=False):
            self.assertFalse(cleanup.finish(None))
        self.assertTrue(cleanup.cancelled);self.assertFalse(cleanup.done);self.assertFalse(cleanup.busy)
        # A new explicit Close owns a new helper, rather than reactivating output.
        again=CaptureCleanup()
        with patch('process_audio._PENDING',set()),patch('audio.pending_cleanup',return_value=False):
            self.assertTrue(again.finish(None))

    def test_audio_pending_alone_launches_cleanup(self):
        from shutdown_cleanup import CaptureCleanup
        cleanup=CaptureCleanup()
        with patch('process_audio._PENDING',set()),patch('audio.pending_cleanup',return_value=True),patch('shutdown_cleanup.recover_capture_owners') as recover:
            for _ in range(100):
                if cleanup.finish(None):break
                threading.Event().wait(.01)
            self.assertTrue(cleanup.done)
        recover.assert_called_once()

    def test_recovery_attempts_other_owner_after_audio_failure(self):
        from connection_recovery import release_retained_outputs
        worker=NS(recover_device=Mock(side_effect=OSError('device failed')))
        with patch('audio.recover_pending',side_effect=OSError('audio failed')):
            with self.assertRaises(RuntimeError) as error:release_retained_outputs(worker)
        worker.recover_device.assert_called_once()
        self.assertIn('audio failed',str(error.exception));self.assertIn('device failed',str(error.exception))

    def test_management_gate_preserves_explicit_read_recovery_entry(self):
        from task_exclusion import management_reason
        worker=XboxInput();app=NS(xbox=NS(worker=worker,busy=False))
        with patch('audio.pending_cleanup',return_value=True):
            self.assertIn('오디오',management_reason(app))
            self.assertEqual(management_reason(app,readonly=True),'')
        worker.pending_device=object()
        with patch('audio.pending_cleanup',return_value=False):
            self.assertIn('Xbox',management_reason(app))
            self.assertEqual(management_reason(app,readonly=True),'')

if __name__ == '__main__': unittest.main(verbosity=2)
