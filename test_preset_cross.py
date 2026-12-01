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

    def test_full_preset_replaces_unfinished_capture_even_without_selected_button(self):
        p=self.panel
        rows=[make_record(1,'×')]*32
        p.preset_store.save(0,'Full',rows,0xffffffff)
        p.selected_button=5;p.pending_keyboard=True;p.capture.press('A')
        with patch('remap_ui.messagebox.askyesno',return_value=True),patch('remap_ui.device_operation') as io:
            self.assertTrue(p.load_preset())
            io.assert_not_called()
        self.assertEqual(p.rows,rows)
        self.assertFalse(p.pending_keyboard);self.assertFalse(p.capture.down)
        self.assertEqual(str(p.temporary_button['state']),'normal')

    def test_recovery_during_preset_confirmation_keeps_original_draft(self):
        p=self.panel;p.save_preset()
        p.rows[0]=make_record(1,'×');before=list(p.rows)
        def recover(*args,**kwargs):
            self.app.recovery_active=True
            p.invalidate_snapshot()
            return True
        with patch('remap_ui.messagebox.askyesno',side_effect=recover):
            self.assertFalse(p.load_preset())
        self.assertEqual(p.rows,before)

    def test_temporary_apply_is_cancelled_if_reconnect_replaces_snapshot_during_confirm(self):
        p=self.panel
        def reconnect(*args,**kwargs):
            p.snapshot=replace(p.snapshot)
            return True
        with patch('remap_ui.messagebox.askyesno',side_effect=reconnect),patch.object(p,'task') as task:
            p.apply(temporary=True)
        task.assert_not_called()
        self.assertIn('상태가 바뀌었습니다',p.status.get())

    def test_common_apply_observes_xbox_mode_after_confirmation(self):
        p=self.panel
        p.snapshot=replace(p.snapshot,profile=dict(index=0,edited=False))
        p.common_apply.set(True)
        self.app.features=NS(value={'shortcut':{'enabled':False}})
        def turn_on_xbox(*args,**kwargs):
            self.app.xbox=NS(worker=NS(alive=True))
            return True
        with patch('remap_ui.messagebox.askyesno',side_effect=turn_on_xbox),patch.object(p,'task',side_effect=lambda fn,**kw:fn()),patch('remap_ui.apply_common_connected') as apply:
            p.apply()
        apply.assert_called_once()
        self.assertTrue(apply.call_args.kwargs['live'])

if __name__=='__main__':unittest.main()
