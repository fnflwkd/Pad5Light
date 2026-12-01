import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import test_remapping as fixture
from remapping import make_record
from remap_state import has_pending_edits
from automatic_recovery import tick

class RecoveryPriorityTests(unittest.TestCase):
    setUp=fixture.RemapUITests.setUp
    def test_invalidated_draft_discarded_without_touching_saved_preset_or_device(self):
        p=self.panel;self.app.remap_panel=p;p.rows[0]=make_record(1,'×');p.disabled=0xfffffffe
        p.save_preset();stored=p.preset_store.path.read_bytes()
        p.invalidate_snapshot();self.assertTrue(has_pending_edits(p))
        from xbox_input import XboxInput
        worker=XboxInput();worker.run_error='disconnected'
        self.app.xbox=NS(worker=worker,busy=False)
        self.app.disconnected_paths={b'a'}
        self.app.studio_window.discover=Mock()
        with patch('task_exclusion.device_work_active',return_value=False),patch('task_exclusion.management_busy',return_value=False),patch('remap_ui.device_operation') as io:
            tick(self.app,100)
        self.assertFalse(has_pending_edits(p));self.assertIsNone(p.snapshot)
        self.app.studio_window.discover.assert_called_once()
        self.assertTrue(self.app.shared_read_pending)
        self.assertEqual(p.preset_store.path.read_bytes(),stored)
        self.assertIn('편집을 취소',p.status.get());io.assert_not_called()

if __name__=='__main__':unittest.main()
