"""Regression cases from the UI8 review; device calls remain mocked."""
import unittest
from unittest.mock import Mock, patch
from tkinter import ttk

import test_remapping as remap_tests
import test_studio_ui as studio_tests
from remap_connection import Applied
from remapping import EMPTY, Snapshot, make_record


class RemapReviewTests(unittest.TestCase):
    setUp = remap_tests.RemapUITests.setUp

    def tearDown(self):
        self.root.update_idletasks()
        for timer in self.root.tk.call('after', 'info'):self.root.after_cancel(timer)

    def test_remap_thread_start_failure_releases_busy(self):
        self.app.studio_window.invalidate=Mock()
        with patch('remap_ui.threading.Thread.start',side_effect=RuntimeError('cannot start')):
            self.panel.task(lambda:None)
        self.panel.poll()
        self.assertFalse(self.panel.busy)
        self.assertIn('작업 시작 실패',self.panel.status.get())

    def keyboard_mapping(self, keys='CTRL+Q', pulse=False):
        p = self.panel
        p.choose_button(5); p.output.set('Keyboard'); p.keys.set(keys)
        p.action_mode.set('키를 순서대로 한 번 입력' if pulse else '키보드 조합')
        p.edit()
        return p

    def test_combo_selection_changes_existing_once_record_to_hold(self):
        p = self.keyboard_mapping(pulse=True)
        p.action_mode.set('키보드 조합'); p.action_changed()
        self.assertEqual(p.action_mode.get(), '키보드 조합')
        self.assertTrue(p.rows[p.index()][5] & 2)
        self.assertEqual(p.keys.get(), 'CTRL+Q')

    def test_empty_combo_selection_immediately_blocks_apply_and_save(self):
        p = self.panel
        p.choose_button(5); p.output.set('○'); p.edit()
        before = list(p.rows)
        p.action_mode.set('키보드 조합'); p.action_changed()
        self.assertTrue(p.pending_keyboard)
        self.assertEqual(str(p.apply_button['state']), 'disabled')
        self.assertEqual(str(p.save_preset_button['state']), 'disabled')
        self.assertEqual(p.rows, before)

    def test_special_key_failure_keeps_dialog_and_blocks_stale_apply(self):
        p = self.keyboard_mapping('Q')
        before = list(p.rows)
        p.key_picker(); win = p.dialogs['keys']; box = win.winfo_children()[0]
        modifiers = next(w for w in box.winfo_children() if isinstance(w, ttk.Frame))
        for w in modifiers.winfo_children(): w.invoke()
        enter = next(w for w in box.winfo_children() if isinstance(w, ttk.Button) and w.cget('text') == 'ENTER')
        enter.invoke()
        self.assertTrue(win.winfo_exists())
        self.assertEqual(p.rows, before)
        self.assertTrue(p.pending_keyboard)
        self.assertEqual(str(p.apply_button['state']), 'disabled')
        self.assertEqual(str(p.save_preset_button['state']), 'disabled')
        modifiers.winfo_children()[-1].invoke(); enter.invoke()
        self.assertFalse(win.winfo_exists())
        self.assertFalse(p.pending_keyboard)
        self.assertEqual(p.keys.get(), 'CTRL+SHIFT+ALT+ENTER')
        self.assertEqual(str(p.apply_button['state']), 'normal')

    def test_completed_remap_synchronizes_profile_without_device_reads(self):
        p = self.panel; studio = self.app.studio_window
        old = dict(index=0, name='Audio', edited=False)
        current = dict(old, edited=True)
        studio.profile = old
        studio.sync_remap_profile = Mock(side_effect=lambda profile: setattr(studio, 'profile', profile))
        result = Snapshot('1.42.0', current, 0xfffffffe, 0,
                          (make_record(1 << 5, 'Keyboard', 'Q'),) + (EMPTY,) * 31)
        p.results.put((Applied(result, 'done'), None))
        with patch('remap_ui.device_operation') as io:
            p.poll(); io.assert_not_called()
        studio.sync_remap_profile.assert_called_once_with(current)
        self.assertEqual(p.studio_profile_at_read, current)
        self.assertEqual(studio.profile, current)
        self.assertIs(p.snapshot, result)

    def test_failed_common_apply_invalidates_studio_and_preserves_edits(self):
        p = self.keyboard_mapping(); before = list(p.rows)
        self.app.studio_window.invalidate = Mock()
        p.results.put((None, 'partial save'))
        p.poll()
        self.app.studio_window.invalidate.assert_called_once()
        self.assertIsNone(p.snapshot)
        self.assertEqual(p.rows, before)

    def test_preview_start_failure_cleans_up_both_observers(self):
        p = self.panel
        p.keyboard_preview = Mock()
        p.preview = Mock(); p.preview.start.side_effect = RuntimeError('previous worker still exiting')
        with patch.object(p, 'draw_pad'):
            p.toggle_preview()
        p.keyboard_preview.stop.assert_called_once()
        p.preview.stop.assert_called_once()
        self.assertIsNone(p.preview_timer)
        self.assertIn('previous worker', p.status.get())


class StudioReviewTests(unittest.TestCase):
    setUp = studio_tests.StudioUITests.setUp
    tearDown = studio_tests.StudioUITests.tearDown
    pump = studio_tests.StudioUITests.pump
    writes = studio_tests.StudioUITests.writes

    def test_remap_profile_edit_flag_is_used_by_next_strength_write(self):
        self.pump(); p = self.p
        current = dict(p.profile, edited=True)
        p.ah = 1
        count = len(self.calls)
        p.sync_remap_profile(current)
        self.assertEqual(len(self.calls), count)
        self.assertEqual(p.profile, current)
        self.assertTrue(p.intensity_known)
        self.assertNotIn('Mix', p.loaded_label.cget('text'))
        with patch('studio_ui.run_device') as io:
            p.io(b'mock', action='set_gain', value=1.5)
        self.assertEqual(io.call_args.kwargs['expected_profile'], current)

    def test_remap_observed_other_profile_does_not_reuse_old_strengths(self):
        self.pump(); p = self.p
        p.sync_remap_profile(dict(index=2, name='Other', edited=False))
        self.assertEqual(p.profile['index'], 2)
        self.assertFalse(p.intensity_known)
        self.assertTrue(all(not e['known'] for e in p.extra.values()))
        self.assertEqual(str(p.intensity_scale['state']), 'disabled')

    def test_later_partial_strength_read_revokes_old_value(self):
        self.pump(); p = self.p
        self.assertTrue(p.extra['trigger']['known'])
        self.failed_field = 'trigger'; p.read_strengths(); self.pump()
        self.assertFalse(p.extra['trigger']['known'])
        self.assertNotIn('trigger', p.confirmed)
        self.assertEqual(str(p.extra['trigger']['scale']['state']), 'disabled')
        self.assertTrue(p.intensity_known)


if __name__ == '__main__':
    unittest.main()
