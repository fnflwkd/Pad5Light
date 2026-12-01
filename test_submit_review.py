import unittest
from unittest.mock import Mock,patch
import test_xbox as fixture
from xbox_ui import XboxUI
class SubmitReviewTests(unittest.TestCase):
 def test_rejected_job_does_not_stop_shortcut(self):
  u=fixture.StandaloneDriverTests().make_ui();u.app.studio_window.busy=True;u.app.shortcut=Mock()
  XboxUI.submit(u,'updater_check',Mock());u.app.shortcut.stop.assert_not_called();u.tick();self.assertFalse(u.busy)
 def test_shortcut_stop_failure_unlocks_job(self):
  u=fixture.StandaloneDriverTests().make_ui();u.app.shortcut=Mock();u.app.shortcut.stop.side_effect=RuntimeError('stop failed');fn=Mock()
  XboxUI.submit(u,'updater_check',fn);u.tick();fn.assert_not_called();self.assertFalse(u.busy);self.assertIn('입력 감시 종료 실패',u.worker.status)
 def test_late_management_submission_cannot_overlap_xbox_or_app_shutdown(self):
  for closing,alive in ((True,False),(False,True)):
   u=fixture.StandaloneDriverTests().make_ui();u.app.closing=closing
   if alive:u.worker.thread=Mock();u.worker.thread.is_alive.return_value=True
   with patch('xbox_ui.threading.Thread') as thread:
    XboxUI.submit(u,'trouble_manual',Mock())
   thread.assert_not_called();self.assertFalse(u.busy);self.assertTrue(u.jobs.empty())
