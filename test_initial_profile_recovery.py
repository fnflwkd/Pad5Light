import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import test_studio_ui as studio_fixture
import test_remapping as remap_fixture
from automatic_recovery import tick

class ProfileTests(unittest.TestCase):
    setUp=studio_fixture.StudioUITests.setUp
    tearDown=studio_fixture.StudioUITests.tearDown
    pump=studio_fixture.StudioUITests.pump
    def test_initial_profile_failure_retries_without_xbox_or_journal(self):
        self.failed_field='profile';self.pump()
        self.assertTrue(self.app.device_read_retry_pending)
        self.assertIsNone(self.p.profile)
        self.failed_field=None
        self.app.studio_window=self.p;self.app.remap_panel=NS(busy=False,stop_preview=Mock(return_value=True))
        with patch('task_exclusion.device_work_active',return_value=False),patch('task_exclusion.management_busy',return_value=False),patch('remap_state.has_pending_edits',return_value=False),patch('xbox_remap_session.pending',return_value=False),patch('temporary_remap.previous_pending',return_value=False),patch('hidhide.pending',return_value=False):
            tick(self.app,100);self.pump(.8)
        self.assertTrue(self.p.connected);self.assertEqual(self.p.profile['name'],'Audio')
        self.assertIn('Audio',self.p.loaded_label.cget('text'))

    def test_later_query_error_after_profile_success_marks_retry(self):
        self.pump();self.assertIsNotNone(self.p.profile)
        with patch.object(self.p,'io',side_effect=OSError('temporary USB read failure')):
            self.p.read_strengths();self.pump()
        self.assertTrue(self.app.device_read_retry_pending);self.assertFalse(self.p.busy)

    def test_absent_device_marks_retry_without_enabling_writes(self):
        self.pump()
        with patch('studio_ui.devices',return_value=[]):self.p.discover();self.pump()
        self.assertTrue(self.app.device_read_retry_pending);self.assertFalse(self.p.connected)
        self.assertEqual(str(self.p.apply['state']),'disabled')

class RemapCompletionTests(unittest.TestCase):
    setUp=remap_fixture.RemapUITests.setUp
    def test_failure_sets_retry_and_verified_remap_clears_it(self):
        p=self.panel;result=p.snapshot
        self.app.studio_window.invalidate=Mock()
        self.app.studio_window.sync_remap_profile=Mock()
        p.results.put((None,'read failed'));p.poll()
        self.assertTrue(self.app.device_read_retry_pending);self.assertFalse(p.busy)
        p.results.put((result,None));p.poll()
        self.assertFalse(self.app.device_read_retry_pending)
        self.assertIs(p.snapshot,result)

if __name__=='__main__':unittest.main()
