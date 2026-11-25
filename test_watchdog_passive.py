import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from xbox_input import XboxInput
from xbox_ui import XboxUI
import watchdog_service as w

class PassiveTests(unittest.TestCase):
    def test_legacy_records_are_untouched_on_recovery(self):
        for content in ('{', '{"version":1,"pending":true}', '{"version":1,"pending":true,"cancelled":true}'):
            with tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp)/'watchdog.json';p.write_text(content)
                with patch.object(w,'journal_path',return_value=p),patch.object(w,'control') as control,patch.object(w,'state') as state,patch('hidhide.recover_all',return_value='OK'):
                    worker=XboxInput();worker.restore_hiding();worker.stop()
                    control.assert_not_called();state.assert_not_called()
                self.assertEqual(p.read_text(),content)
    def test_probe_does_not_require_watchdog_in_any_state(self):
        for value in ('Running','Stopped','StartPending',None):
            with patch('hidhide.probe',return_value={'inverse':False}),patch.object(w,'state',side_effect=AssertionError(value)) as state:
                self.assertEqual(XboxUI.probe_hiding(),{'inverse':False});state.assert_not_called()
    def test_corrupt_watchdog_record_does_not_create_stop_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'watchdog.json';p.write_text('{')
            with patch.object(w,'journal_path',return_value=p),patch('hidhide.archive_corrupt',return_value='OK'),patch.object(w,'write') as write:
                XboxUI.archive_corrupt();write.assert_not_called()
            self.assertEqual(p.read_text(),'{')
