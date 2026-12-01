import unittest,queue
from unittest.mock import Mock,patch
from types import SimpleNamespace as NS
import test_xbox as fixture
from xbox_ui import XboxUI
from updater_state import CleanupError,is_off
from shutdown_cleanup import record_failure,CaptureCleanup
import hidhide

class ReviewRegressionTests(unittest.TestCase):
    def ui(self):return fixture.StandaloneDriverTests().make_ui()
    def test_shutdown_preserves_update_cleanup_error_and_waits_for_retry(self):
        u=self.ui();u.app.closing=True;u.busy=True;u.jobs.put(('updater_check',None,CleanupError('off failed')))
        with patch('shutdown_cleanup.record_failure',return_value=True):u.tick()
        self.assertEqual(u.shutdown_update_error,'off failed')
        with patch('shutdown_cleanup.record_failure',return_value=True),patch('xbox_ui.messagebox.askretrycancel',return_value=True):self.assertFalse(u.finish_close())
        kind,fn=u.submit.call_args.args;self.assertEqual(kind,'close_updater_cleanup')
        u.install_component=Mock(return_value=0);fn();self.assertEqual(u.install_component.call_args.kwargs['action'],'disable_updater')
        u.jobs.put(('close_updater_cleanup',0,None));u.tick();self.assertTrue(u.finish_close())
    def test_shutdown_decline_and_record_failure_are_explicit(self):
        u=self.ui();u.shutdown_update_error='off failed'
        with patch('shutdown_cleanup.record_failure',return_value=False),patch('xbox_ui.messagebox.askretrycancel',return_value=False) as ask:
            self.assertTrue(u.finish_close())
            self.assertIn('저장도 실패',ask.call_args.args[1]);self.assertIn('차단이 미확인',ask.call_args.args[1]);self.assertEqual(ask.call_args.kwargs['default'],'cancel')
    def test_other_management_failure_acknowledged(self):
        u=self.ui();u.app.closing=True;u.jobs.put(('uninstall',None,RuntimeError('uninstall failed')))
        with patch('shutdown_cleanup.record_failure',return_value=False):u.tick()
        with patch('xbox_ui.messagebox.showwarning') as warn:self.assertTrue(u.finish_close())
        self.assertIn('uninstall failed',warn.call_args.args[1]);self.assertIn('저장 실패',warn.call_args.args[1])
    def test_update_rejected_during_device_work_before_confirmation(self):
        u=self.ui();u.app.studio_window.busy=True
        with patch('xbox_ui.messagebox.askyesno') as ask,patch('xbox_ui.messagebox.showinfo'):u.check_updates()
        ask.assert_not_called();u.submit.assert_not_called()
    def test_dispatch_rechecks_device_work(self):
        u=self.ui();u.app.engine=NS(thread=NS(is_alive=lambda:True));fn=Mock()
        with patch('xbox_ui.threading.Thread') as thread:XboxUI.submit(u,'updater_check',fn)
        thread.assert_not_called();fn.assert_not_called();self.assertIsInstance(u.jobs.get_nowait()[2],RuntimeError)
    def test_device_tasks_blocked_during_management(self):
        from app import App
        from studio_ui import StudioWindow
        from remap_ui import RemapPanel
        app=NS(xbox=NS(busy=True),status=Mock())
        App.start(app);self.assertTrue(app.status.set.called)
        owner=NS(app=app,status=Mock());StudioWindow.task(owner,'read',Mock());self.assertTrue(owner.status.set.called)
        owner.status.reset_mock();RemapPanel.task(owner,Mock());self.assertTrue(owner.status.set.called)
    def test_corrupt_record_preservation_route_is_connected(self):
        u=self.ui();u.trouble_window=Mock();u.jobs.put(('trouble_fix',None,hidhide.CorruptJournal('broken')))
        with patch('xbox_ui.messagebox.askyesno',return_value=True):u.tick()
        self.assertEqual(u.submit.call_args.args[0],'trouble_archive')
        u.jobs.put(('trouble_archive','보존 완료',None))
        with patch('xbox_ui.messagebox.showinfo') as info:u.tick()
        self.assertIn('실제 숨김 복구가 아닙니다',info.call_args.args[1])
    def test_declining_corrupt_archive_does_not_modify(self):
        u=self.ui();u.jobs.put(('trouble_fix',None,hidhide.CorruptJournal('broken')))
        with patch('xbox_ui.messagebox.askyesno',return_value=False):u.tick()
        u.submit.assert_not_called()
    def test_cancel_status_remains_pending(self):
        u=self.ui();u.busy=True;u.start_requested=True;u.disable()
        self.assertIn('취소 요청',u.worker.status);self.assertEqual(u.latest_progress,u.worker.status)
    def test_off_validation_shared_and_malformed_rejected(self):
        self.assertTrue(is_off(dict(run_count=0,tasks=[])))
        self.assertFalse(is_off(dict(run_count=1,tasks=[])))
        for value in (None,dict(run_count=-1,tasks=[]),dict(run_count=0,tasks=[None])):
            with self.assertRaises(RuntimeError):is_off(value)
    def test_log_write_failure_returns_false(self):
        with patch('shutdown_cleanup.atomic_json',side_effect=OSError('full')):self.assertFalse(record_failure('error'))
    def test_capture_dialog_reports_log_failure(self):
        c=CaptureCleanup();c.busy=True;c.jobs.put(RuntimeError('capture'))
        with patch('shutdown_cleanup.record_failure',return_value=False),patch('shutdown_cleanup.messagebox.askretrycancel',return_value=False) as ask:self.assertFalse(c.finish(None))
        self.assertTrue(c.cancelled)
        self.assertIn('기록 저장 실패',ask.call_args.args[1])

    def test_update_network_failure_not_mislabelled_as_off_failure(self):
        u=self.ui();u.app.closing=True;u.jobs.put(('updater_check',None,RuntimeError('network failed, cleanup passed')))
        with patch('shutdown_cleanup.record_failure',return_value=True):u.tick()
        self.assertFalse(getattr(u,'shutdown_update_error',None));self.assertIn('network failed',u.shutdown_other_error)
