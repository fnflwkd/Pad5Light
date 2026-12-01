"""Three-output settings migration, original preservation and independent edits."""
from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_unified_settings import Variable
from unified_settings import (BridgeSettingsPanel, UnifiedSettingsStore, default_bridge,
                              default_document, default_xinput, validate_bridge,
                              validate_document)
from studio_pipeline import StudioSettings


class ThreeOutputStoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.path = self.directory / 'unified_settings.json'
        self.backup = self.directory / 'unified_settings.v1.backup.json'

    def old_document(self):
        return {'version': 1, 'selected_output': 'xinputlight', 'xinput': default_xinput(),
                'legacy_xinput': {'version': 1, 'values': {'unknown': [1, 2]}},
                'unknown_extension': {'keep': 'original'}}

    def write_old(self, doc=None):
        value = self.old_document() if doc is None else doc
        raw = ('  ' + json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        self.path.write_bytes(raw)
        return raw

    def test_v1_read_is_nonmutating_and_first_save_backs_up_exact_bytes(self):
        old = self.old_document()
        raw = self.write_old(old)
        store = UnifiedSettingsStore(self.path)
        self.assertTrue(store.migrated)
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(store.value['version'], 2)
        self.assertEqual(store.value['xinput'], old['xinput'])
        self.assertEqual(store.value['legacy_xinput'], old['legacy_xinput'])
        self.assertEqual(store.value['legacy_unified'], old)
        self.assertEqual(store.value['unknown_extension'], old['unknown_extension'])
        store.save(store.value)
        self.assertEqual(self.backup.read_bytes(), raw)
        self.assertEqual(json.loads(self.path.read_bytes()), store.value)
        self.assertFalse(UnifiedSettingsStore(self.path).migrated)

    def test_restored_v1_file_reloads_and_reuses_matching_backup(self):
        raw = self.write_old()
        store = UnifiedSettingsStore(self.path)
        store.save(store.value)
        self.path.write_bytes(self.backup.read_bytes())
        restored = UnifiedSettingsStore(self.path)
        restored.save(restored.value)
        self.assertEqual(self.backup.read_bytes(), raw)
        self.assertEqual(restored.value['legacy_unified'], self.old_document())
        self.assertEqual(restored.value['selected_output'], 'xinputlight')

    def test_conflicting_backup_or_changed_source_blocks_migration_write(self):
        raw = self.write_old()
        store = UnifiedSettingsStore(self.path)
        self.backup.write_bytes(b'previous different original')
        with self.assertRaisesRegex(ValueError, 'backup differs'):
            store.save(store.value)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(self.backup.read_bytes(), b'previous different original')
        self.backup.unlink()
        changed = self.old_document()
        changed['xinput']['slot'] = 2
        newer_raw = self.write_old(changed)
        with self.assertRaisesRegex(ValueError, 'source changed'):
            store.save(store.value)
        self.assertEqual(self.path.read_bytes(), newer_raw)
        self.assertFalse(self.backup.exists())

    def test_backup_write_failure_does_not_replace_original(self):
        raw = self.write_old()
        store = UnifiedSettingsStore(self.path)
        original_open = Path.open
        def open_path(path, *args, **kwargs):
            if path == self.backup:
                raise PermissionError('backup denied')
            return original_open(path, *args, **kwargs)
        with patch.object(Path, 'open', open_path), self.assertRaises(PermissionError):
            store.save(store.value)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertFalse(self.backup.exists())

    def test_atomic_v2_write_failure_retains_original_and_valid_backup_for_retry(self):
        raw = self.write_old()
        store = UnifiedSettingsStore(self.path)
        value = deepcopy(store.value)
        value['selected_output'] = 'ds5bridgelight'
        with patch('driver_state.os.replace', side_effect=OSError('replace denied')):
            with self.assertRaises(OSError):
                store.save(value)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(self.backup.read_bytes(), raw)
        self.assertEqual(store.value['selected_output'], 'xinputlight')
        store.save(value)
        self.assertEqual(UnifiedSettingsStore(self.path).value, value)

    def test_all_six_transitions_preserve_independent_output_settings(self):
        value = default_document()
        value['bridge']['studio'].update(mode=2, intensity=137, low_gain=23)
        value['bridge'].update(input_timeout_ms=400, max_packet_frames=4096, step_interval_ms=8)
        value['xinput']['studio'].update(mode=0, intensity=53, low_gain=71)
        value['xinput']['motors'].update(curve=1.7, master=.3)
        value['xinput']['slot'] = 3
        expected_bridge, expected_xinput = deepcopy(value['bridge']), deepcopy(value['xinput'])
        modes = ('ds5light', 'ds5bridgelight', 'xinputlight')
        for source in modes:
            for target in modes:
                if source == target:
                    continue
                with self.subTest(source=source, target=target):
                    for selected in (source, target, source):
                        value['selected_output'] = selected
                        UnifiedSettingsStore(self.path).save(value)
                        restored = UnifiedSettingsStore(self.path).value
                        self.assertEqual(restored, value)
                        self.assertEqual(restored['bridge'], expected_bridge)
                        self.assertEqual(restored['xinput'], expected_xinput)

    def test_corrupt_bridge_future_version_and_nan_metadata_preserve_original(self):
        candidates = []
        future = default_document()
        future['version'] = 3
        candidates.append(future)
        bad_bridge = default_document()
        bad_bridge['bridge']['studio']['mode'] = 'Xbox'
        candidates.append(bad_bridge)
        nan_metadata = default_document()
        nan_metadata['legacy_unified'] = {'unknown': float('nan')}
        candidates.append(nan_metadata)
        for document in candidates:
            raw = self.write_old(document)
            store = UnifiedSettingsStore(self.path)
            self.assertIsNotNone(store.error)
            with self.assertRaises(ValueError):
                store.save(default_document())
            self.assertEqual(self.path.read_bytes(), raw)
            self.assertFalse(self.backup.exists())

    def test_migration_preserves_v1_unknown_bridge_field_in_original_record(self):
        old = self.old_document()
        old['bridge'] = {'previous_unknown_extension': True}
        migrated = validate_document(old)
        self.assertEqual(migrated['bridge'], default_bridge())
        self.assertEqual(migrated['legacy_unified'], old)
        self.assertEqual(old['version'], 1)

    def test_bridge_selection_is_not_accepted_as_firmware_or_studio_mode(self):
        bad = default_document()
        bad['selected_output'] = 'Replace'
        with self.assertRaises(ValueError):
            validate_document(bad)
        old = self.old_document()
        old['selected_output'] = 'ds5bridgelight'
        with self.assertRaises(ValueError):
            validate_document(old)


class BridgePanelTests(unittest.TestCase):
    def setUp(self):
        self.panel = BridgeSettingsPanel.__new__(BridgeSettingsPanel)
        self.panel.variables = {}
        for key, value in asdict(StudioSettings()).items():
            self.panel.variables[key] = Variable('Mix' if key == 'mode' else value,
                                                 boolean=key == 'native_filter')
        for key, value in default_bridge().items():
            if key != 'studio':
                self.panel.variables[key] = Variable(value)
        self.panel._restoring = False

    def test_default_snapshot_and_three_processing_modes(self):
        self.assertEqual(self.panel.document(), default_bridge())
        for mode in (0, 1, 2):
            value = default_bridge()
            value['studio']['mode'] = mode
            self.panel.restore(value)
            self.assertEqual(self.panel.document(), value)
            studio, contract = self.panel.settings()
            self.assertEqual(studio.mode, mode)
            self.assertNotIn('motors', contract)
            self.assertNotIn('firmware_mode', contract)

    def test_restore_validates_before_mutation_and_does_not_trigger_callback(self):
        calls = []
        self.panel._on_change = lambda: calls.append('changed')
        for variable in self.panel.variables.values():
            variable.trace_add('write', self.panel._changed)
        value = default_bridge()
        value['studio']['intensity'] = 170
        self.panel.restore(value)
        self.assertEqual(calls, [])
        bad = deepcopy(value)
        bad['step_interval_ms'] = bad['input_timeout_ms']
        with self.assertRaises(ValueError):
            self.panel.restore(bad)
        self.assertEqual(self.panel.document(), value)
        self.panel.variables['input_timeout_ms'].set('300')
        self.assertEqual(calls, ['changed'])

    def test_bad_experiment_contracts_are_rejected(self):
        for key, number in [('input_timeout_ms', 0), ('input_timeout_ms', float('nan')),
                            ('input_timeout_ms', True), ('max_packet_frames', 1.5),
                            ('max_packet_frames', False), ('step_interval_ms', float('inf')),
                            ('step_interval_ms', -1), ('step_interval_ms', 250)]:
            value = default_bridge()
            value[key] = number
            with self.subTest(key=key, value=number), self.assertRaises(ValueError):
                validate_bridge(value)

    def test_invalid_user_edits_fail_snapshot(self):
        for key, number in [('max_packet_frames', '1.5'), ('input_timeout_ms', 'nan'),
                            ('step_interval_ms', '0'), ('mode', 'ds5bridgelight')]:
            self.panel.restore(default_bridge())
            self.panel.variables[key].set(number)
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.panel.document()


if __name__ == '__main__':
    unittest.main()
