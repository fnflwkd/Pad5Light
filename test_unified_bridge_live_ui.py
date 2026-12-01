"""Explicit Bridge render selection and per-start raw confirmation, fake I/O.

Use the isolated profile QA runner before importing this real-Tk module.
No render endpoint, WinUSB control, capture or physical controller is opened.
"""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_unified_qa_ui as fixture
from unified_app import AUTO, LABELS
from unified_settings import UnifiedSettingsStore, default_document, validate_bridge_output


def candidate(number=1):
    return dict(index=number, name=f'Synthetic Bridge {number}',
                endpoint_id=f'render-{number}', container_id=f'container-{number}',
                mix_channels=4, mix_rate=48000, channel_mask=0x33,
                maxOutputChannels=4, isLoopbackDevice=False)


class BridgeSelectionSettings(unittest.TestCase):
    def test_old_schema2_restores_without_selecting_output_or_rewriting(self):
        with tempfile.TemporaryDirectory(prefix='bridge-old-settings-') as folder:
            path = Path(folder) / 'unified.json'
            document = default_document()
            document['selected_output'] = 'ds5bridgelight'
            document['bridge'].pop('output_device')
            original = ('  ' + json.dumps(document) + '\n').encode()
            path.write_bytes(original)
            store = UnifiedSettingsStore(path)
            self.assertIsNone(store.error)
            self.assertIsNone(store.value['bridge']['output_device'])
            self.assertEqual(path.read_bytes(), original)
            store.save(store.value)
            self.assertIsNone(UnifiedSettingsStore(path).value['bridge']['output_device'])

    def test_invalid_saved_target_is_error_and_preserved(self):
        with tempfile.TemporaryDirectory(prefix='bridge-invalid-settings-') as folder:
            path = Path(folder) / 'unified.json'
            document = default_document()
            document['bridge']['output_device'] = candidate()
            document['bridge']['output_device']['mix_channels'] = 2
            original = json.dumps(document).encode()
            path.write_bytes(original)
            store = UnifiedSettingsStore(path)
            self.assertIn('mix_channels', store.error)
            with self.assertRaises(ValueError):
                store.save(default_document())
            self.assertEqual(path.read_bytes(), original)


class BridgeLiveGUI(unittest.TestCase):
    setUp = fixture.GUIQA.setUp
    tearDown = fixture.GUIQA.tearDown
    pump = fixture.GUIQA.pump
    wait = fixture.GUIQA.wait
    select = fixture.GUIQA.select

    def choose(self, row):
        panel = self.app.bridge_panel
        panel.set_output_devices([row])
        panel.output_choice.set(next(iter(panel._output_candidates)))
        panel._select_output_device()

    def test_listing_never_selects_first_device_and_rejects_wrong_format(self):
        panel = self.app.bridge_panel
        wrong = candidate(2)
        wrong['mix_rate'] = 44100
        panel.set_output_devices([candidate(), wrong])
        self.assertEqual(len(panel._output_candidates), 1)
        self.assertIsNone(panel.document()['output_device'])
        self.assertIn('직접 선택', panel.output_choice.get())
        self.assertFalse(panel.manual_raw_confirmed.get())
        self.assertEqual(self.world, [])

    def test_three_route_roundtrip_preserves_target_without_transient_index_or_confirmation(self):
        self.choose(candidate())
        panel = self.app.bridge_panel
        panel.variables['intensity'].set(137)
        self.app.xinput_panel.variables['master'].set(.42)
        for mode in LABELS:
            self.select(mode)
            panel.manual_raw_confirmed.set(True)
            self.assertIsNot(self.app.save_session(), False)
            saved = json.loads(self.app.output_store.path.read_text(encoding='utf-8'))
            self.assertEqual(saved['bridge']['output_device'], validate_bridge_output(candidate()))
            self.assertNotIn('index', saved['bridge']['output_device'])
            self.assertNotIn('manual_raw_confirmed', saved['bridge'])
        restored = UnifiedSettingsStore(self.app.output_store.path).value
        self.assertEqual(restored['bridge']['studio']['intensity'], 137)
        self.assertEqual(restored['xinput']['motors']['master'], .42)
        panel.restore(restored['bridge'])
        self.assertFalse(panel.manual_raw_confirmed.get())
        self.assertEqual(self.world, [])

    def test_absent_saved_device_is_not_replaced_by_another_candidate(self):
        self.choose(candidate())
        expected = deepcopy(self.app.bridge_panel.document())
        self.app.bridge_panel.set_output_devices([candidate(2)])
        self.assertEqual(self.app.bridge_panel.document(), expected)
        self.assertIn('현재 목록 미확인', self.app.bridge_panel.output_choice.get())
        self.assertEqual(self.world, [])

    def test_launch_consumes_confirmation_and_copies_explicit_identity(self):
        self.select('ds5bridgelight')
        self.choose(candidate())
        panel = self.app.bridge_panel
        panel.manual_raw_confirmed.set(True)
        settings = self.app._launch_settings('ds5bridgelight')
        self.assertTrue(settings['manual_raw_confirmed'])
        self.assertFalse(panel.manual_raw_confirmed.get())
        self.assertEqual(settings['expected_output'], validate_bridge_output(candidate()))
        settings['expected_output']['name'] = 'changed copy'
        self.assertEqual(panel.document()['output_device']['name'], candidate()['name'])
        self.assertFalse(self.app._launch_settings('ds5bridgelight')['manual_raw_confirmed'])
        self.assertEqual(self.world, [])

    def test_failed_panel_validation_still_consumes_this_start_confirmation(self):
        self.select('ds5bridgelight')
        self.choose(candidate())
        self.app.bridge_panel.manual_raw_confirmed.set(True)
        self.app.bridge_panel.variables['input_timeout_ms'].set('nan')
        with self.assertRaises(ValueError):
            self.app._launch_settings('ds5bridgelight')
        self.assertFalse(self.app.bridge_panel.manual_raw_confirmed.get())
        self.assertEqual(self.world, [])

    def test_bridge_capture_selection_is_snapshotted_without_portaudio_on_tk(self):
        for name, expected in ((AUTO, None), ('Explicit synthetic speakers', 'Explicit synthetic speakers')):
            with self.subTest(name=name):
                self.app.source.set(name)
                with patch('xinput_capture.list_loopback_devices', side_effect=AssertionError('Tk enumeration')):
                    settings = self.app._launch_settings('ds5bridgelight')
                self.assertEqual(settings['capture_name'], expected)
                self.assertIsNone(settings['capture'].expected_device)
                self.assertIsNone(settings['capture'].device_index)
                self.app.source.set('Changed after request')
                self.assertEqual(settings['capture_name'], expected)
        self.assertEqual(self.world, [])

    def test_route_and_render_selection_changes_clear_confirmation(self):
        panel = self.app.bridge_panel
        panel.manual_raw_confirmed.set(True)
        self.select('ds5bridgelight')
        self.assertFalse(panel.manual_raw_confirmed.get())
        panel.manual_raw_confirmed.set(True)
        self.choose(candidate())
        self.assertFalse(panel.manual_raw_confirmed.get())

    def test_retained_cleanup_owner_locks_target_and_raw_confirmation(self):
        self.select('ds5bridgelight')
        self.choose(candidate())
        self.app.bridge_panel.manual_raw_confirmed.set(True)
        self.app.start()
        self.wait('running', 'ds5bridgelight')
        backend = self.world[-1]
        self.assertTrue(backend.settings['manual_raw_confirmed'])
        backend.complete = False
        self.app.stop()
        self.wait('cleanup_failed')
        panel = self.app.bridge_panel
        self.assertTrue(all(str(widget['state']) == 'disabled' for widget, _ in panel.editable))
        self.assertEqual(panel.document()['output_device'], validate_bridge_output(candidate()))


if __name__ == '__main__':
    unittest.main()
