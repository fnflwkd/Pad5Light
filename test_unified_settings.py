"""Temporary-file migration and output-specific UI snapshot contracts."""
from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from unified_settings import (UnifiedSettingsStore, XInputSettingsPanel,
                              default_document, default_xinput, migrate_legacy_xinput,
                              validate_document)
from xinput_pipeline import StudioSettings, MotorSettings


class StoreTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory / 'unified_settings.json'
        self.legacy = self.directory / 'old' / 'settings.json'

    def write_legacy(self, values=None):
        doc = {'version': 1, 'device': {'name': 'Old endpoint', 'endpoint_id': 'abc'},
               'values': {'mode': 'Replace', 'slot': '2', 'motor_low_gain': '1.4',
                          'low_gain': '73', 'bypass': False, 'strength': '0.3',
                          'capture_mode': '게임 프로세스', 'pid': '123', 'process_channels': '8'}}
        doc['values'].update(values or {})
        self.legacy.parent.mkdir(parents=True, exist_ok=True)
        self.legacy.write_text(json.dumps(doc), encoding='utf-8')
        return doc

    def test_new_store_defaults_without_writing_or_starting_output(self):
        with patch('xinput_app.XInputEngine') as engine:
            store = UnifiedSettingsStore(self.path)
        self.assertEqual(store.value, default_document())
        self.assertFalse(self.path.exists())
        engine.assert_not_called()

    def test_migration_preserves_original_file_and_unshared_fields(self):
        old = self.write_legacy()
        before = self.legacy.read_bytes()
        store = UnifiedSettingsStore(self.path, self.legacy)
        self.assertTrue(store.migrated)
        self.assertEqual(store.value['selected_output'], 'ds5light')
        self.assertEqual(store.value['xinput']['studio']['mode'], 2)
        self.assertEqual(store.value['xinput']['studio']['low_gain'], 73)
        self.assertEqual(store.value['xinput']['motors']['low_gain'], 1.4)
        self.assertEqual(store.value['legacy_xinput'], old)
        self.assertNotIn('controls', store.value)
        self.assertEqual(self.legacy.read_bytes(), before)
        self.assertFalse(self.path.exists())
        store.save(store.value)
        self.assertEqual(UnifiedSettingsStore(self.path).value['legacy_xinput'], old)

    def test_current_document_wins_over_legacy(self):
        self.write_legacy()
        doc = default_document()
        doc['selected_output'] = 'xinputlight'
        doc['xinput']['slot'] = 1
        UnifiedSettingsStore(self.path).save(doc)
        store = UnifiedSettingsStore(self.path, self.legacy)
        self.assertFalse(store.migrated)
        self.assertEqual(store.value, doc)

    def test_malformed_current_is_preserved_and_blocks_save(self):
        self.path.write_text('{bad', encoding='utf-8')
        self.write_legacy()
        store = UnifiedSettingsStore(self.path, self.legacy)
        self.assertIsNotNone(store.error)
        self.assertFalse(store.migrated)
        with self.assertRaises(ValueError):
            store.save(default_document())
        self.assertEqual(self.path.read_text(encoding='utf-8'), '{bad')

    def test_malformed_legacy_is_preserved_without_blocking_new_file(self):
        self.write_legacy({'slot': '9'})
        before = self.legacy.read_bytes()
        store = UnifiedSettingsStore(self.path, self.legacy)
        self.assertIsNotNone(store.migration_error)
        self.assertIsNone(store.error)
        store.save(store.value)
        self.assertEqual(self.legacy.read_bytes(), before)
        self.assertEqual(store.value, default_document())

    def test_settings_survive_bidirectional_output_selection(self):
        doc = default_document()
        doc['xinput']['slot'] = 3
        doc['xinput']['studio']['intensity'] = 170
        doc['xinput']['motors']['curve'] = 2.5
        for selected in ('xinputlight', 'ds5light', 'xinputlight'):
            doc['selected_output'] = selected
            store = UnifiedSettingsStore(self.path)
            store.save(doc)
            self.assertEqual(UnifiedSettingsStore(self.path).value, doc)

    def test_bad_settings_never_replace_valid_file(self):
        store = UnifiedSettingsStore(self.path)
        store.save(store.value)
        before = self.path.read_bytes()
        changes = [('version', True), ('selected_output', 'Replace')]
        for key, value in changes:
            bad = default_document()
            bad[key] = value
            with self.assertRaises(ValueError):
                store.save(bad)
            self.assertEqual(self.path.read_bytes(), before)
        for key, value in [('slot', True), ('slot', '1'), ('studio', {'mode': 3}),
                           ('motors', {'master': float('nan')}),
                           ('motors', {'stale_ms': 50, 'update_ms': 50})]:
            bad = default_document()
            bad['xinput'][key] = value
            with self.assertRaises((ValueError, TypeError)):
                store.save(bad)
            self.assertEqual(self.path.read_bytes(), before)

    def test_saved_snapshot_is_not_aliased(self):
        value = default_document()
        store = UnifiedSettingsStore(self.path)
        store.save(value)
        value['xinput']['slot'] = 3
        self.assertEqual(store.value['xinput']['slot'], 0)

    def test_atomic_write_failure_keeps_last_good_snapshot(self):
        store = UnifiedSettingsStore(self.path)
        store.save(store.value)
        before = self.path.read_bytes()
        newer = default_document()
        newer['selected_output'] = 'xinputlight'
        with patch('driver_state.os.replace', side_effect=OSError('write denied')):
            with self.assertRaises(OSError):
                store.save(newer)
        self.assertEqual(store.value, default_document())
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.directory.iterdir()), [self.path])

    def test_migration_rejects_nonintegral_and_boolean_numbers(self):
        for key, value in [('slot', 1.0), ('slot', True), ('cutoff', '80.5'),
                           ('native_filter', 1), ('master', False), ('mode', 'normal')]:
            with self.subTest(key=key, value=value), self.assertRaises((ValueError, TypeError)):
                migrate_legacy_xinput({'version': 1, 'values': {key: value}})

    def test_preserved_metadata_cannot_contain_nan(self):
        doc = default_document()
        doc['legacy_xinput'] = {'unused': float('nan')}
        with self.assertRaises(ValueError):
            validate_document(doc)


class Variable:
    def __init__(self, value, boolean=False):
        self.boolean = boolean
        self.callbacks = []
        self.set(value)

    def get(self):
        return self.value

    def set(self, value):
        self.value = value if self.boolean else str(value)
        for callback in self.callbacks:
            callback()

    def trace_add(self, kind, callback):
        self.callbacks.append(callback)


class PanelTests(unittest.TestCase):
    """Settings logic with fake variables; real Tk layout is a separate smoke."""
    def setUp(self):
        self.panel = XInputSettingsPanel.__new__(XInputSettingsPanel)
        self.panel.variables = {}
        for key, value in asdict(StudioSettings()).items():
            value = 'Mix' if key == 'mode' else value
            self.panel.variables[key] = Variable(value, boolean=key == 'native_filter')
        for key, value in asdict(MotorSettings()).items():
            name = 'motor_' + key if key in ('low_gain', 'high_gain') else key
            self.panel.variables[name] = Variable(value)
        self.panel.variables['slot'] = Variable('0')
        self.panel._restoring = False

    def test_default_snapshot(self):
        self.assertEqual(self.panel.document(), default_xinput())

    def test_restore_is_validated_before_any_ui_mutation(self):
        before = self.panel.document()
        bad = deepcopy(before)
        bad['slot'] = 9
        bad['studio']['mode'] = 2
        with self.assertRaises(ValueError):
            self.panel.restore(bad)
        self.assertEqual(self.panel.document(), before)

    def test_band_and_motor_gains_remain_separate(self):
        values = default_xinput()
        values['studio']['low_gain'] = 52
        values['motors']['low_gain'] = 1.8
        values['slot'] = 2
        self.panel.restore(values)
        self.assertEqual(self.panel.document(), values)

    def test_mode_is_distinct_from_selected_output(self):
        for mode in (0, 1, 2):
            values = default_xinput()
            values['studio']['mode'] = mode
            self.panel.restore(values)
            studio, motors, slot = self.panel.settings()
            self.assertEqual(studio.mode, mode)
            self.assertEqual(motors, MotorSettings())
            self.assertEqual(slot, 0)

    def test_invalid_edits_fail_snapshot(self):
        for key, value in [('slot', '4'), ('cutoff', '80.5'), ('master', 'nan'), ('mode', 'normal')]:
            self.panel.restore(default_xinput())
            self.panel.variables[key].set(value)
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.panel.document()

    def test_restore_does_not_schedule_automatic_output_or_save(self):
        calls = []
        self.panel._on_change = lambda: calls.append('changed')
        for variable in self.panel.variables.values():
            variable.trace_add('write', self.panel._changed)
        self.panel.restore(default_xinput())
        self.assertEqual(calls, [])
        self.panel.variables['slot'].set('1')
        self.assertEqual(calls, ['changed'])


if __name__ == '__main__':
    unittest.main()
