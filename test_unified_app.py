"""Route building and UI intent tests without a Tk/display or physical device."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from core import Controls
from unified_app import UnifiedApp, AUTO, CHANNELS
from xinput_pipeline import StudioSettings, MotorSettings


def var(value):
    return SimpleNamespace(get=lambda: value)


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.app = UnifiedApp.__new__(UnifiedApp)
        a = self.app
        a.update_controls = Mock()
        a.controls = Controls(bypass=True, center=False, rear=True, lfe=False)
        a.scope = var('device')
        a.source = var(AUTO)
        a.destination = var('Saved Studio')
        a.inputs = [AUTO, 'Speakers']
        a.outputs = [AUTO, 'Saved Studio']
        a.channel = var(next(k for k, v in CHANNELS.items() if v == 8))
        a.game = var('game.exe')
        a.game_map = {'game.exe': 123}
        a.selected_process = (123, ('game.exe', 42))
        a.studio_window = SimpleNamespace(device=SimpleNamespace(current=lambda: 0), paths=[b'Studio path'])
        a.xinput_panel = SimpleNamespace(settings=lambda: (StudioSettings(), MotorSettings(master=.42), 2))
        a.bridge_panel = SimpleNamespace(settings=lambda: (StudioSettings(intensity=137),
                                        dict(input_timeout_ms=250, max_packet_frames=4800, step_interval_ms=5)))
        self.row = {'index': 4, 'name': 'Speakers', 'endpoint_id': 'endpoint', 'is_default': True}

    def test_xinput_builder_never_reads_studio_destination_or_hid(self):
        self.app.destination = SimpleNamespace(get=Mock(side_effect=AssertionError('Studio output inspected')))
        self.app.studio_window = None
        with patch('xinput_capture.list_loopback_devices', return_value=[self.row]), \
             patch('runtime_guard.RuntimeGuard', side_effect=AssertionError('Studio guard created')):
            settings = self.app._launch_settings('xinputlight')
        self.assertEqual(settings['slot'], 2)
        self.assertEqual(settings['motors'].master, .42)
        self.assertEqual(settings['capture'].expected_device, self.row)
        self.assertFalse(settings['capture'].center)
        self.assertTrue(settings['capture'].rear)
        self.assertIsNot(settings['controls'], self.app.controls)

    def test_ds5_builder_never_builds_pc_studio_dsp(self):
        self.app.xinput_panel = None
        with patch('studio_runtime.StudioRuntime', side_effect=AssertionError('Double DSP')), \
             patch('xinput_capture.list_loopback_devices', side_effect=AssertionError('Wrong capture route')):
            settings = self.app._launch_settings('ds5light')
        self.assertEqual(settings['output_name'], 'Saved Studio')
        self.assertEqual(settings['studio_path'], b'Studio path')
        self.assertIsNone(settings['input_name'])
        self.assertNotIn('studio', settings)

    def test_bridge_snapshot_defers_capture_io_and_does_not_inspect_studio_or_motors(self):
        self.app.destination = SimpleNamespace(get=Mock(side_effect=AssertionError('Studio destination inspected')))
        self.app.xinput_panel = None
        self.app.studio_window = None
        with patch('xinput_capture.list_loopback_devices', side_effect=AssertionError('Enumeration on UI thread')), \
             patch('studio_runtime.StudioRuntime', side_effect=AssertionError('DSP on UI thread')):
            settings = self.app._launch_settings('ds5bridgelight')
        self.assertEqual(settings['studio'].intensity, 137)
        self.assertIsNone(settings['capture'].expected_device)
        self.assertIsNone(settings['capture'].device_index)
        self.assertIsNone(settings['capture_name'])
        self.assertTrue(settings['capture'].rear)
        self.assertEqual(settings['input_timeout'], .25)
        self.assertEqual(settings['poll_interval'], .005)
        self.assertFalse(settings['temporary_settings'])
        self.assertNotIn('motors', settings)

    def test_unconfigured_default_bridge_does_not_enumerate_input_or_construct_dsp(self):
        from unified_session import UnifiedSession
        self.app.coordinator = UnifiedSession()
        with patch('xinput_capture.list_loopback_devices', side_effect=AssertionError('Enumeration')), \
             patch('bridge_capture_engine.BridgeCaptureEngine', side_effect=AssertionError('Engine')):
            settings = self.app._launch_settings('ds5bridgelight')
        self.assertIsNone(settings['expected_output'])
        self.assertFalse(settings['manual_raw_confirmed'])
        self.assertIsNone(settings['capture'].expected_device)
        self.app.update_controls.assert_called_once()

    def test_missing_or_ambiguous_input_never_falls_back(self):
        self.app.source = var('Speakers')
        for rows in ([], [self.row, dict(self.row, index=5)]):
            with self.subTest(rows=rows), patch('xinput_capture.list_loopback_devices', return_value=rows):
                with self.assertRaises(ValueError):self.app._launch_settings('xinputlight')

    def test_process_requires_current_identity(self):
        self.app.scope = var('process')
        for mode in ('ds5light', 'ds5bridgelight', 'xinputlight'):
            with self.subTest(mode=mode), patch('unified_app.process_identity', return_value=('other.exe', 99)):
                with self.assertRaises(ValueError):self.app._launch_settings(mode)

    def test_process_support_failure_never_becomes_device_capture(self):
        self.app.scope = var('process')
        with patch('unified_app.process_identity', return_value=self.app.selected_process[1]), \
             patch('xinput_capture.process_capture_supported', return_value=False), \
             patch('xinput_capture.list_loopback_devices', side_effect=AssertionError('Fallback')):
            for mode in ('ds5bridgelight', 'xinputlight'):
                with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, 'Windows'):
                    self.app._launch_settings(mode)

    def test_process_passes_identity_and_channels(self):
        self.app.scope = var('process')
        with patch('unified_app.process_identity', return_value=self.app.selected_process[1]), \
             patch('xinput_capture.process_capture_supported', return_value=True):
            for mode in ('ds5bridgelight', 'xinputlight'):
                with self.subTest(mode=mode):
                    capture = self.app._launch_settings(mode)['capture']
                    self.assertEqual(capture.expected_process, ('game.exe', 42))
                    self.assertEqual(capture.process_channels, 8)
                    self.assertEqual(capture.mode, 'process')

    def test_internal_audio_pause_does_not_stop_xbox_owner(self):
        a = self.app
        a.output_management_reason = Mock(return_value='')
        a.intent_generation = 3
        a.studio_window = Mock()
        a.coordinator = Mock()
        a.resources = Mock()
        a.xbox = Mock()
        a.pause_audio_for_remap()
        a.coordinator.stop.assert_called_once()
        a.xbox.disable.assert_not_called()
        a.resources.begin.assert_not_called()
        self.assertEqual(a.intent_generation, 4)


if __name__ == '__main__':unittest.main()
