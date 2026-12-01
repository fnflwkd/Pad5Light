"""Final GUI review: late profile values, independent save errors and restore.

Use the isolated QA runner before import. Real Tk uses fake output/capture I/O.
"""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import test_unified_qa_ui as fixture
from unified_app import LABELS
from unified_settings import UnifiedSettingsStore, default_xinput


class FinalGUIReview(unittest.TestCase):
    setUp = fixture.GUIQA.setUp
    tearDown = fixture.GUIQA.tearDown
    pump = fixture.GUIQA.pump
    wait = fixture.GUIQA.wait
    select = fixture.GUIQA.select

    def test_bad_inactive_output_preserves_last_good_output_file_and_active_snapshot(self):
        self.app.bridge_panel.variables['intensity'].set('137')
        self.app.xinput_panel.variables['master'].set('0.42')
        self.assertIsNot(self.app.save_session(), False)
        original = self.app.output_store.path.read_bytes()
        self.select('xinputlight')
        self.app.start()
        self.wait('running', 'xinputlight')
        active = self.world[-1]
        accepted = deepcopy(active.settings)
        saved = self.app.output_store.path.read_bytes()
        self.app.bridge_panel.variables['input_timeout_ms'].set('nan')
        self.app.strength.set(63)
        self.assertFalse(self.app.save_session())
        self.assertEqual(self.app.output_store.path.read_bytes(), saved)
        self.assertEqual(active.settings, accepted)
        self.assertEqual(self.session.snapshot().active, 'xinputlight')
        common = json.loads(self.app.session.path.read_text(encoding='utf-8'))
        self.assertEqual(common['settings']['controls']['strength'], .63)
        self.app.bridge_panel.variables['input_timeout_ms'].set('250')
        self.assertIsNot(self.app.save_session(), False)
        restored = UnifiedSettingsStore(self.app.output_store.path).value
        self.assertEqual(restored['bridge']['studio']['intensity'], 137)
        self.assertEqual(restored['xinput']['motors']['master'], .42)
        self.assertNotEqual(original, saved)  # selection is saved independently.

    def test_route_change_does_not_migrate_pc_mode_to_studio_processing_mode(self):
        self.app.mode.set('pure')
        self.app.bridge_panel.variables['mode'].set('Replace')
        self.app.xinput_panel.variables['mode'].set('Native only')
        for mode in LABELS:
            self.select(mode)
            self.assertIsNot(self.app.save_session(), False)
        common = json.loads(self.app.session.path.read_text(encoding='utf-8'))
        restored = UnifiedSettingsStore(self.app.output_store.path).value
        self.assertEqual(common['settings']['controls']['mode'], 'pure')
        self.assertEqual(restored['bridge']['studio']['mode'], 2)
        self.assertEqual(restored['xinput']['studio']['mode'], 0)
        self.assertEqual(self.world, [])

    def test_v1_backup_conflict_preserves_both_originals_and_prevents_start(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.app.output_store.path
        v1 = {'version': 1, 'selected_output': 'ds5light', 'xinput': default_xinput(),
              'legacy_xinput': {'original_unshared': ['keep']}}
        raw = ('  ' + json.dumps(v1) + '\n').encode()
        path.write_bytes(raw)
        store = UnifiedSettingsStore(path)
        store.backup_path.write_bytes(b'older original must survive')
        self.app.output_store = store
        self.app.strength.set(71)
        self.assertFalse(self.app.start())
        self.assertEqual(self.world, [])
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(store.backup_path.read_bytes(), b'older original must survive')
        self.assertEqual(json.loads(self.app.session.path.read_text(encoding='utf-8'))
                         ['settings']['controls']['strength'], .71)
        self.assertIn('backup differs', self.app.status.get())
        self.assertIsNone(self.session.snapshot().active)

    def test_profile_dialog_return_after_stop_only_changes_future_output_values(self):
        self.select('xinputlight')
        self.app.start()
        self.wait('running', 'xinputlight')
        owner = self.world[-1]
        accepted = deepcopy(owner.settings)
        self.app.stop()
        self.wait('stopped')
        self.pump(.02)
        profile = self.directory / 'import-profile.json'
        profile.write_text(json.dumps({'settings': {'auto_haptics_gain': 137}}), encoding='utf-8')
        def dialog(**_kwargs):
            # Native dialogs run nested Tk loops. A stop while one is open must
            # not be revoked when its already requested profile import returns.
            self.app.stop()
            self.pump(.02)
            return str(profile)
        with patch('xinput_app.filedialog.askopenfilename', side_effect=dialog):
            self.app.xinput_panel.import_profile()
        self.assertIsNone(self.session.snapshot().active)
        self.assertEqual(len(self.world), 1)
        self.assertEqual(owner.settings, accepted)
        self.assertEqual(self.app.xinput_panel.document()['studio']['intensity'], 137)

    def test_failed_external_cleanup_keeps_popup_and_studio_blocked_after_selection(self):
        for mode in ('ds5bridgelight', 'xinputlight'):
            with self.subTest(mode=mode):
                self.select(mode)
                self.app.start()
                self.wait('running', mode)
                owner = self.world[-1]
                owner.complete = False
                self.app.stop()
                self.wait('cleanup_failed')
                self.select('ds5light')
                self.app.open_connection()
                self.pump(.02)
                self.assertTrue(self.app.output_management_reason())
                self.assertTrue(self.app.output_recovery_reason())
                self.assertEqual(str(self.app.start_button['state']), 'disabled')
                self.assertTrue(all(str(widget['state']) == 'disabled'
                                    for widget in self.app.conn_widgets.values()))
                self.assertFalse(self.app.start())
                self.assertIs(self.world[-1], owner)
                self.app.connection.destroy()
                owner.complete = True
                self.app.stop()
                self.wait('error')
                self.pump(.02)
                self.assertEqual(self.app.output_management_reason(), '')
                self.assertEqual(self.app.output_recovery_reason(), '')

    def test_selected_route_error_does_not_overwrite_output_settings_on_stop(self):
        self.app.bridge_panel.variables['intensity'].set('137')
        self.app.xinput_panel.variables['slot'].set('3')
        self.select('xinputlight')
        self.app.start()
        self.wait('running', 'xinputlight')
        self.select('ds5bridgelight')
        # A target validation error retires audio, never starts the new target,
        # and leaves output-specific values for the next explicit request.
        with patch.object(self.app, '_launch_settings', side_effect=ValueError('target changed')):
            self.assertFalse(self.app.start())
        self.wait('error')
        self.assertEqual(len(self.world), 1)
        self.assertIsNone(self.session.snapshot().active)
        self.app.stop()
        self.wait('stopped')
        self.assertIsNot(self.app.save_session(), False)
        saved = UnifiedSettingsStore(self.app.output_store.path).value
        self.assertEqual(saved['bridge']['studio']['intensity'], 137)
        self.assertEqual(saved['xinput']['slot'], 3)

    def test_explicit_switch_save_failure_retires_previous_output_and_preserves_file(self):
        for source, target in (('ds5light', 'ds5bridgelight'),
                               ('ds5bridgelight', 'xinputlight'), ('xinputlight', 'ds5light')):
            with self.subTest(source=source, target=target):
                self.select(source)
                self.app.start()
                self.wait('running', source)
                old = self.world[-1]
                saved = self.app.output_store.path.read_bytes()
                count = len(self.world)
                self.select(target)
                variable = (self.app.xinput_panel.variables['master'] if target == 'ds5bridgelight'
                            else self.app.bridge_panel.variables['input_timeout_ms'])
                previous = variable.get()
                variable.set('nan')
                self.assertFalse(self.app.start())
                self.wait('error')
                self.assertTrue(old.lease.cancelled.is_set())
                self.assertEqual(len(self.world), count)
                self.assertIsNone(self.session.snapshot().active)
                self.assertEqual(self.app.output_store.path.read_bytes(), saved)
                self.assertIn('설정 저장 실패', self.app.status.get())
                variable.set(previous)
                self.app.stop()
                self.wait('stopped')

    def test_common_controls_cannot_edit_external_owner_snapshot(self):
        self.app.filter_on.set(True)
        for mode in ('ds5bridgelight', 'xinputlight'):
            with self.subTest(mode=mode):
                self.select(mode)
                self.app.start()
                self.wait('running', mode)
                self.app.poll_output(schedule=False)
                old = self.world[-1]
                settings = deepcopy(old.settings)
                controls = deepcopy(self.app.controls)
                for widget in self.app.filter_widgets + self.app.scope_buttons + [self.app.load_button]:
                    self.assertEqual(str(widget['state']), 'disabled')
                    if callable(getattr(widget, 'invoke', None)):
                        widget.invoke()
                self.app.filter_switch.invoke()
                for switch in self.app.mix_switches:
                    switch.invoke()
                self.assertEqual(self.app.controls, controls)
                self.assertEqual(old.settings, settings)
                self.assertEqual(old.controls_seen, [])
                self.app.stop()
                self.wait('stopped')

    def test_external_summary_never_claims_saved_studio_destination_or_capture_wait(self):
        self.app.destination.set('Saved Studio output only')
        for mode in ('ds5bridgelight', 'xinputlight'):
            with self.subTest(mode=mode):
                self.select(mode)
                self.assertIn(LABELS[mode], self.app.connection_summary['text'])
                self.assertNotIn('Saved Studio', self.app.connection_summary['text'])
                self.app.start()
                self.wait('running', mode)
                self.app.poll_output(schedule=False)
                self.assertIn('활성 출력: ' + LABELS[mode], self.app.connection_summary['text'])
                self.assertNotIn('대기ch', self.app.connection_summary['text'])
                self.select('ds5light')
                self.assertIn('선택 출력: ' + LABELS['ds5light'], self.app.connection_summary['text'])
                self.assertIn('활성 출력: ' + LABELS[mode], self.app.connection_summary['text'])
                self.app.stop()
                self.wait('stopped')
                self.app.poll_output(schedule=False)
                self.assertIn('Saved Studio', self.app.connection_summary['text'])


if __name__ == '__main__':
    unittest.main()
