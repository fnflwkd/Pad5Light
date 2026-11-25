import unittest
from unittest.mock import Mock
import test_xbox as fixture
from xbox_ui import XboxUI
class SubmitReviewTests(unittest.TestCase):
 def test_rejected_job_does_not_stop_shortcut(self):
  u=fixture.StandaloneDriverTests().make_ui();u.app.studio_window.busy=True;u.app.shortcut=Mock()
  XboxUI.submit(u,'updater_check',Mock());u.app.shortcut.stop.assert_not_called();u.tick();self.assertFalse(u.busy)
 def test_shortcut_stop_failure_unlocks_job(self):
  u=fixture.StandaloneDriverTests().make_ui();u.app.shortcut=Mock();u.app.shortcut.stop.side_effect=RuntimeError('stop failed');fn=Mock()
  XboxUI.submit(u,'updater_check',fn);u.tick();fn.assert_not_called();self.assertFalse(u.busy);self.assertIn('입력 감시 종료 실패',u.worker.status)
