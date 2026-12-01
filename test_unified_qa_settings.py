"""Settings and packaged startup-template QA using temporary files only."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_unified_build as build_fixture
from unified_settings import UnifiedSettingsStore, default_document, migrate_legacy_xinput
from scripts import unified_build_provenance as provenance
from session_settings import SessionStore
from presets import PresetStore


class SettingsBoundaryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.current = self.root / 'unified_settings.json'
        self.legacy = self.root / 'old-settings.json'

    def test_current_metadata_access_failure_is_reported_without_migration(self):
        with patch.object(Path, 'exists', side_effect=PermissionError('metadata denied')):
            store = UnifiedSettingsStore(self.current, self.legacy)
        self.assertIn('metadata denied', store.error)
        self.assertEqual(store.value, default_document())
        self.assertFalse(store.migrated)
        with self.assertRaisesRegex(ValueError, 'Unreadable unified settings preserved'):
            store.save(default_document())
        self.assertFalse(self.current.exists())

    def test_legacy_metadata_access_failure_is_reported_without_writing(self):
        with patch.object(Path, 'exists', side_effect=[False, PermissionError('legacy denied')]):
            store = UnifiedSettingsStore(self.current, self.legacy)
        self.assertIsNone(store.error)
        self.assertIn('legacy denied', store.migration_error)
        self.assertEqual(store.value, default_document())
        self.assertFalse(self.current.exists())

    def test_future_version_preserves_bytes_and_never_imports_old_file(self):
        original = b'{"version": 3, "future": {"output": "new-model"}}'
        self.current.write_bytes(original)
        self.legacy.write_text('{"version":1,"values":{"slot":"2"}}', encoding='utf-8')
        store = UnifiedSettingsStore(self.current, self.legacy)
        self.assertIsNotNone(store.error)
        self.assertFalse(store.migrated)
        with self.assertRaises(ValueError):
            store.save(default_document())
        self.assertEqual(self.current.read_bytes(), original)

    def test_every_output_field_migrates_without_sharing_common_fields(self):
        legacy = {'version': 1, 'device': {'name': 'legacy endpoint', 'endpoint_id': 'old'},
                  'values': {'mode': 'Native only', 'cutoff': '120', 'slope': '12', 'smooth': '70',
                             'xover': '90', 'low_gain': '30', 'high_gain': '60', 'gate': '10',
                             'intensity': '150', 'haptics_gain': '1.7', 'native_level': '40',
                             'native_filter': False, 'aa_mode': '3', 'slot': '3',
                             'master': '.25', 'motor_low_gain': '1.5', 'motor_high_gain': '.8',
                             'curve': '2', 'energy_ms': '33', 'update_ms': '15', 'stale_ms': '250',
                             'capture_mode': '게임 프로세스', 'pid': '99', 'strength': '.9',
                             'bypass': True, 'process_channels': '8', 'future_option': {'keep': [1]}}}
        original = deepcopy(legacy)
        doc = migrate_legacy_xinput(legacy)
        self.assertEqual(doc['selected_output'], 'ds5light')
        self.assertEqual(doc['xinput']['studio'], dict(mode=0, cutoff=120, slope=12, smooth=70,
                          xover=90, low_gain=30, high_gain=60, gate=10, intensity=150,
                          haptics_gain=1.7, native_level=40, native_filter=False, aa_mode=3))
        self.assertEqual(doc['xinput']['motors'], dict(master=.25, low_gain=1.5, high_gain=.8,
                          curve=2., energy_ms=33., update_ms=15., stale_ms=250.))
        self.assertEqual(doc['xinput']['slot'], 3)
        self.assertEqual(doc['legacy_xinput'], original)
        self.assertNotIn('controls', doc)
        legacy['values']['future_option']['keep'].append(2)
        self.assertEqual(doc['legacy_xinput'], original)

    def test_ds5_v1_backup_and_pc_presets_are_independent_of_three_output_selection(self):
        settings = dict(name='old PC preset', game_exe='', scope='device', channels=6,
                        input='old source', output='Studio output',
                        controls=dict(mode='pure', bypass=False, strength=.3, background=True, transient=False))
        last = self.root / 'last_settings.json'
        presets = self.root / 'presets.json'
        last.write_text(json.dumps(dict(version=1, settings=settings, sort='name', slot=0, details=False)), encoding='utf-8')
        presets.write_text(json.dumps(dict(version=1, slots=[settings] + [None] * 11)), encoding='utf-8')
        old_last, old_presets = last.read_bytes(), presets.read_bytes()
        session = SessionStore(last)
        preset_store = PresetStore(presets)
        document = default_document()
        document['xinput']['studio']['mode'] = 2
        document['xinput']['motors']['low_gain'] = 1.8
        document['bridge']['studio']['mode'] = 0
        document['bridge']['studio']['intensity'] = 67
        output_store = UnifiedSettingsStore(self.current)
        for selected in ('xinputlight', 'ds5bridgelight', 'ds5light', 'ds5bridgelight', 'xinputlight'):
            document['selected_output'] = selected
            output_store.save(document)
        self.assertEqual(last.read_bytes(), old_last)
        self.assertEqual(presets.read_bytes(), old_presets)
        updated = deepcopy(session.value)
        updated['version'] = 2
        updated['settings']['controls']['strength'] = .4
        session.save(updated)
        preset_store.save(1, settings)
        self.assertEqual(last.with_name('last_settings.v1.backup.json').read_bytes(), old_last)
        self.assertEqual(presets.with_name('presets.v1.backup.json').read_bytes(), old_presets)
        self.assertEqual(UnifiedSettingsStore(self.current).value, document)


class PackagedTemplateTests(unittest.TestCase):
    setUp = build_fixture.UnifiedBuildTests.setUp
    write = staticmethod(build_fixture.UnifiedBuildTests.write)
    write_json = build_fixture.UnifiedBuildTests.write_json

    def test_frozen_startup_template_mutation_is_detected(self):
        self.write(self.folder / 'default_config.json', b'{"mode":"pure"}')
        with self.assertRaisesRegex(RuntimeError, 'changed after build'):
            provenance.validate_build(self.folder)

    def test_wrong_startup_template_cannot_receive_build_receipt(self):
        self.write(self.folder / 'default_config.json', b'{"strength":1}')
        with self.assertRaisesRegex(RuntimeError, 'Frozen unified asset differs'):
            provenance.record_build(self.folder)


if __name__ == '__main__':
    unittest.main()
