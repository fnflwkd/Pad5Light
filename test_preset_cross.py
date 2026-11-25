"""PC preset persistence must not commit, discard, or reauthorize device edits."""
import itertools
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch, Mock
from dataclasses import replace
import test_remapping as fixture
from remapping import make_record
from remap_state import has_pending_edits

class PresetCrossTests(unittest.TestCase):
    setUp=fixture.RemapUITests.setUp

    def test_modes_connection_applied_and_local_persistence(self):
        p=self.panel;base=p.snapshot
        for connected,xbox,applied,saved in itertools.product((False,True),repeat=4):
            with self.subTest(connected=connected,xbox=xbox,applied=applied,saved=saved):
                self.app.studio_window.connected=connected
                self.app.xbox=NS(worker=NS(alive=xbox))
                rows=list(base.rows);rows[0]=make_record(1,'×')
                p.rows=rows;p.disabled=0xfffffffe
                p.snapshot=replace(base,rows=tuple(rows),disabled=p.disabled) if applied else base
                p.edit_baseline=p.snapshot
                before=p.snapshot
                with patch('remap_ui.device_operation') as io:
                    if saved:
                        p.save_preset()
                        self.assertEqual(p.preset_store.load(0),(rows,p.disabled))
                    self.assertEqual(has_pending_edits(p),not applied)
                    self.assertIs(p.snapshot,before)
                    self.assertEqual(p.edit_available(),connected)
                    self.assertEqual(self.app.xbox.worker.alive,xbox)
                    io.assert_not_called()

    def test_studio_busy_blocks_preset_load_and_preserves_draft(self):
        p=self.panel;p.save_preset()
        p.rows[0]=make_record(1,'×');before=list(p.rows)
        self.app.studio_window.busy=True
        with patch('remap_ui.messagebox.askyesno') as ask:
            self.assertFalse(p.load_preset());ask.assert_not_called()
        self.assertEqual(p.rows,before)
        p.update_availability(force=True)
        self.assertTrue(all(str(b['state'])=='disabled' for b in p.preset_buttons))

    def test_disconnected_apply_handler_never_starts_task(self):
        p=self.panel;self.app.studio_window.connected=False
        p.rows[0]=make_record(1,'×');before=list(p.rows)
        with patch.object(p,'task') as task,patch('remap_ui.messagebox.askyesno') as ask:
            for temporary in (False,True):p.apply(temporary=temporary)
            task.assert_not_called();ask.assert_not_called()
        self.assertEqual(p.rows,before)
        self.assertIn('연결',p.status.get())

    def test_failed_pc_save_preserves_previous_file_and_draft(self):
        p=self.panel;p.save_preset();file=p.preset_store.path;before=file.read_bytes()
        p.rows[0]=make_record(1,'×');rows=list(p.rows)
        with patch('remap_presets.os.replace',side_effect=OSError('disk unavailable')):
            p.save_preset()
        self.assertEqual(file.read_bytes(),before)
        self.assertEqual(p.rows,rows);self.assertTrue(has_pending_edits(p))
        p.save_preset();self.assertEqual(p.preset_store.load(0)[0],rows)

if __name__=='__main__':unittest.main()
