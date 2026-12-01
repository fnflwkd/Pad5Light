"""Headless GUI/configuration logic tests; widgets and device APIs are mocked."""
from contextlib import ExitStack
from dataclasses import asdict
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from xinput_engine import EngineStatus

from core import Controls
from xinput_app import App, main, self_test
from xinput_pipeline import StudioSettings, MotorSettings


class StringVariable:
    def __init__(self, value=''):
        self.set(value)

    def get(self):
        return self.value

    def set(self, value):
        self.value = str(value)


class BooleanVariable:
    def __init__(self, value=False):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class AppTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.temporary = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.config = Path(self.temporary) / 'settings.json'
        self.stack.enter_context(patch('xinput_app.CONFIG', self.config))
        self.stack.enter_context(patch('xinput_app.tk.StringVar', StringVariable))
        self.stack.enter_context(patch('xinput_app.tk.BooleanVar', BooleanVariable))
        for name in ('Frame', 'Label', 'Notebook', 'Combobox', 'Button', 'Spinbox', 'Checkbutton'):
            self.stack.enter_context(patch('xinput_app.ttk.' + name, side_effect=lambda *a, **kw: MagicMock()))
        self.stack.enter_context(patch('xinput_app.ScrollablePage', side_effect=lambda *a, **kw: MagicMock()))
        self.engine = self.stack.enter_context(patch('xinput_app.XInputEngine')).return_value
        self.engine.busy = False
        self.engine.snapshot.return_value = EngineStatus()
        self.list_devices = self.stack.enter_context(patch('xinput_app.list_loopback_devices'))
        self.backend = self.stack.enter_context(patch('xinput_app.XInputBackend'))
        self.identity = self.stack.enter_context(patch('xinput_app.process_identity', return_value=('game.exe', 123)))
        self.error = self.stack.enter_context(patch('xinput_app.messagebox.showerror'))
        self.dialog = self.stack.enter_context(patch('xinput_app.filedialog.askopenfilename'))
        self.root = MagicMock()
        self.app = App(self.root, load_config=False, enumerate_devices=False)

    def values(self):
        return {key: variable.get() for key, variable in self.app.variables.items()}

    def write_profile(self, settings):
        path = Path(self.temporary) / 'profile.json'
        path.write_text(json.dumps({'settings': settings}), encoding='utf-8')
        self.dialog.return_value = str(path)

    def test_initialization_has_no_capture_or_motor_side_effect(self):
        self.engine.start.assert_not_called()
        self.list_devices.assert_not_called()
        self.backend.assert_not_called()
        self.assertFalse(self.config.exists())
        controls, studio, motors = self.app.settings()
        reference = json.loads((Path(__file__).parent / 'default_config.json').read_text(encoding='utf-8'))
        self.assertEqual(asdict(controls), reference)
        self.assertEqual(studio, StudioSettings())
        self.assertEqual(motors, MotorSettings())

    def test_audio_band_gains_and_motor_gains_are_separate(self):
        self.app.variables['low_gain'].set('63')
        self.app.variables['high_gain'].set('22')
        self.app.variables['motor_low_gain'].set('1.7')
        self.app.variables['motor_high_gain'].set('.3')
        _, studio, motors = self.app.settings()
        self.assertEqual((studio.low_gain, studio.high_gain), (63, 22))
        self.assertEqual((motors.low_gain, motors.high_gain), (1.7, .3))
        for label, mode in (('Mix', 1), ('Replace', 2), ('Native only', 0)):
            self.app.variables['mode'].set(label)
            self.assertEqual(self.app.settings()[1].mode, mode)

    def test_reference_profile_changes_only_studio_fields(self):
        path = Path(__file__).parent / 'studio-presets' / 'Audio-Haptics.profile.json'
        source = json.loads(path.read_text(encoding='utf-8'))['settings']
        self.dialog.return_value = str(path)
        before = self.values()
        self.app.import_profile()
        self.error.assert_not_called()
        after = self.values()
        for key in set(before) - set(asdict(StudioSettings())):
            self.assertEqual(after[key], before[key], key)
        controls, actual, motors = self.app.settings()
        self.assertEqual(actual, StudioSettings(haptics_gain=source['haptics_gain']))
        self.assertEqual(controls.bypass, True)
        self.assertEqual(motors, MotorSettings())
        self.engine.start.assert_not_called()

    def test_invalid_profile_is_atomic(self):
        for settings in ({'mix_native_filter': 1.0}, {'mix_native_filter': '1'},
                         {'mix_native_filter': 2}, {'auto_haptics_lowpass_hz': 19},
                         {'auto_haptics_enable': True}, {'haptics_aa': 4},
                         {'auto_haptics_gain': 201}):
            with self.subTest(settings=settings):
                before = self.values()
                self.error.reset_mock()
                self.write_profile(settings)
                self.app.import_profile()
                self.error.assert_called_once()
                self.assertEqual(self.values(), before)

    def test_profile_native_filter_accepts_only_supported_integer_and_bool(self):
        for value in (0, 1, False, True):
            self.error.reset_mock()
            self.write_profile({'mix_native_filter': value})
            self.app.import_profile()
            self.error.assert_not_called()
            self.assertIs(self.app.settings()[1].native_filter, bool(value))

    def test_profile_cancel_is_noop(self):
        before = self.values()
        self.dialog.return_value = ''
        self.app.import_profile()
        self.assertEqual(self.values(), before)
        self.error.assert_not_called()

    def test_device_start_binds_selected_enumeration_identity(self):
        selected = dict(index=6, name='selected', endpoint_id='endpoint-a',
                        maxInputChannels=2, defaultSampleRate=48000)
        self.app.devices = [selected]
        self.app.device.current.return_value = 0
        self.app.variables['slot'].set('2')
        self.app.start()
        self.error.assert_not_called()
        capture, controls, studio, motors, slot = self.engine.start.call_args.args
        self.assertEqual((capture.mode, capture.device_index, slot), ('device', 6, 2))
        self.assertEqual(capture.expected_device, selected)
        self.assertIsNot(capture.expected_device, selected)
        self.assertEqual((capture.center, capture.rear, capture.lfe, capture.limiter),
                         (controls.center, controls.rear, controls.lfe, controls.limiter))
        self.assertTrue(self.config.exists())

    def test_process_on_unsupported_windows_never_falls_back(self):
        self.app.variables['capture_mode'].set('게임 프로세스')
        with patch('xinput_app.process_capture_supported', return_value=False):
            self.app.start()
        self.engine.start.assert_not_called()
        self.assertFalse(self.config.exists())
        self.error.assert_called_once()
        self.assertIn('Windows', self.error.call_args.args[1])

    def test_supported_process_start_stays_process_only(self):
        self.app.variables['capture_mode'].set('게임 프로세스')
        self.app.variables['pid'].set('12345')
        self.app.variables['process_channels'].set('8')
        with patch('xinput_app.process_capture_supported', return_value=True):
            self.app.start()
        self.error.assert_not_called()
        capture = self.engine.start.call_args.args[0]
        self.assertEqual((capture.mode, capture.process_pid, capture.process_channels), ('process', 12345, 8))
        self.assertEqual(capture.expected_process, ('game.exe', 123))
        self.identity.assert_called_once_with(12345)
        self.assertIsNone(capture.device_index)

    def test_process_identity_failure_does_not_start_or_save(self):
        self.app.variables['capture_mode'].set('게임 프로세스')
        self.identity.return_value = None
        with patch('xinput_app.process_capture_supported', return_value=True):
            self.app.start()
        self.engine.start.assert_not_called()
        self.assertFalse(self.config.exists())
        self.error.assert_called_once()

    def test_missing_device_selection_does_not_start(self):
        self.app.device.current.return_value = -1
        self.app.start()
        self.engine.start.assert_not_called()
        self.error.assert_called_once()
        self.assertFalse(self.config.exists())

    def test_save_load_roundtrip_and_atomic_replace(self):
        self.app.variables['bypass'].set(False)
        self.app.variables['master'].set('.45')
        self.app.variables['capture_mode'].set('게임 프로세스')
        self.app.variables['pid'].set('987')
        self.app.variables['slot'].set('3')
        expected = self.values()
        self.app.save()
        self.assertFalse(self.config.with_suffix('.tmp').exists())
        self.app.variables['master'].set('.75')
        self.app.variables['pid'].set('1')
        self.app.variables['bypass'].set(True)
        self.app.load()
        self.assertEqual(self.values(), expected)
        self.engine.start.assert_not_called()

    def test_invalid_saved_capture_and_processing_values_restore_snapshot(self):
        for values in ({'capture_mode': 'automatic'}, {'slot': '4'}, {'slot': '-1'},
                       {'pid': '0'}, {'pid': '2147483648'}, {'pid': '2.5'},
                       {'process_channels': '4'}, {'bypass': 1}, {'bypass': 'false'},
                       {'strength': 'nan'}, {'mode': 'off'}, {'master': '2'}):
            with self.subTest(values=values):
                saved = self.values()
                self.config.write_text(json.dumps({'version': 1, 'values': {'cutoff': '120', **values}}), encoding='utf-8')
                self.app.load()
                self.assertEqual(self.values(), saved)
                self.assertIn('초기값 사용', self.app.status.get())
                self.engine.start.assert_not_called()

    def test_invalid_config_envelope_is_ignored_and_unknown_fields_are_not_applied(self):
        before = self.values()
        for data in ({'version': True, 'values': {}}, {'version': 2, 'values': {}},
                     {'version': 1, 'values': []}, None, ['unexpected']):
            self.config.write_text(json.dumps(data), encoding='utf-8')
            self.app.load()
            self.assertEqual(self.values(), before)
        self.config.write_text(json.dumps({'version': 1, 'values': {'unknown_future_option': True, 'master': '.3'}}), encoding='utf-8')
        self.app.load()
        self.assertNotIn('unknown_future_option', self.app.variables)
        self.assertEqual(self.app.settings()[2].master, .3)

    def test_refresh_tracks_endpoint_across_index_and_name_changes(self):
        selected = dict(index=6, name='old-name', endpoint_id='chosen')
        self.app.devices = [selected]
        self.app.device.current.return_value = 0
        rows = [dict(index=6, name='default', endpoint_id='other', is_default=True),
                dict(index=19, name='new-name', endpoint_id='chosen')]
        self.list_devices.return_value = rows
        self.app.refresh()
        self.app.device.current.assert_called_with(1)
        self.assertEqual(self.app._saved_device['endpoint_id'], 'chosen')

    def test_removed_or_ambiguous_selection_never_becomes_default(self):
        for key, rows in (({'name': 'old', 'endpoint_id': 'gone'},
                            [dict(index=7, name='other', endpoint_id='default', is_default=True)]),
                          ({'name': 'duplicate', 'endpoint_id': None},
                            [dict(index=7, name='duplicate'), dict(index=8, name='duplicate')])):
            with self.subTest(key=key):
                self.app.devices = []
                self.app.device.current.reset_mock()
                self.app.device.current.return_value = -1
                self.app._saved_device = key
                self.list_devices.return_value = rows
                self.app.refresh()
                self.assertTrue(all(not call.args for call in self.app.device.current.call_args_list))
                self.assertIn('다시 선택', self.app.device.set.call_args.args[0])
                self.app.start()
                self.engine.start.assert_not_called()

    def test_saved_device_identity_restores_without_reusing_index(self):
        self.app.devices = [dict(index=7, name='chosen', endpoint_id='endpoint-a')]
        self.app.device.current.return_value = 0
        self.app.save()
        data = json.loads(self.config.read_text(encoding='utf-8'))
        self.assertEqual(data['device'], {'name': 'chosen', 'endpoint_id': 'endpoint-a'})
        self.app.devices = []
        self.app._saved_device = None
        self.app.device.current.return_value = -1
        self.app.load()
        self.list_devices.return_value = [dict(index=9, name='default', endpoint_id='endpoint-b', is_default=True),
                                         dict(index=22, name='chosen', endpoint_id='endpoint-a')]
        self.app.refresh()
        self.app.device.current.assert_called_with(1)

    def test_failed_audio_refresh_clears_stale_rows_and_still_checks_slots(self):
        self.app.devices = [dict(index=4, name='stale')]
        self.app.device.current.return_value = 0
        self.list_devices.side_effect = OSError('enumeration failed')
        self.backend.return_value.connected_slots.return_value = [2]
        self.app.refresh()
        self.assertEqual(self.app.devices, [])
        self.assertIn('enumeration failed', self.app.connections.get())
        self.assertIn('2', self.app.connections.get())
        self.app.start()
        self.engine.start.assert_not_called()

    def test_invalid_device_config_restores_entire_snapshot(self):
        before = self.values()
        self.app._saved_device = {'name': 'previous', 'endpoint_id': 'previous-id'}
        for device in ([], {}, {'name': ''}, {'name': 'device', 'endpoint_id': 7}):
            self.config.write_text(json.dumps({'version': 1, 'values': {'master': '.2'}, 'device': device}), encoding='utf-8')
            self.app.load()
            self.assertEqual(self.values(), before)
            self.assertEqual(self.app._saved_device['endpoint_id'], 'previous-id')

    def test_stop_before_first_packet_updates_status_and_unlocks(self):
        self.engine.busy = True
        self.engine.snapshot.return_value = EngineStatus(running=True, message='입력 대기 중')
        self.app.poll()
        self.assertIn('입력 대기 중', self.app.status.get())
        self.engine.busy = False
        self.engine.snapshot.return_value = EngineStatus()
        self.app.poll()
        self.assertTrue(self.app.status.get().startswith('정지됨'))
        self.app.start_button.configure.assert_called_with(state='normal')

    def test_busy_or_closing_callbacks_cannot_start_or_change_profile(self):
        for busy, closing in ((True, False), (False, True)):
            self.engine.busy = busy
            self.app.closing = closing
            self.app.start()
            self.app.import_profile()
            self.app.refresh()
        self.engine.start.assert_not_called()
        self.dialog.assert_not_called()
        self.list_devices.assert_not_called()

    def test_close_has_one_waiter_and_retry_message_matches_cleanup(self):
        self.engine.busy = True
        self.app.close()
        self.app.close()
        self.engine.stop.assert_called_once()
        self.assertTrue(self.app.closing)
        self.app.start_button.configure.assert_called_with(state='disabled')
        self.root.after_cancel.assert_called_once()
        self.engine.busy = False
        self.engine.close.return_value = False
        self.engine.snapshot.return_value = EngineStatus(error='zero failed')
        self.app._finish_close()
        self.assertFalse(self.app.closing)
        self.assertIn('창 닫기', self.error.call_args.args[1])
        self.root.destroy.assert_not_called()
        self.engine.close.return_value = True
        self.app.close()
        self.root.destroy.assert_called_once()


class SelfTestReportTests(unittest.TestCase):
    """Actual report files; no real Tk/device APIs. Pipeline behavior is injected."""
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        temporary = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.report = Path(temporary) / 'self-test.json'
        self.report.write_text(json.dumps({'passed': True, 'marker': 'previous-run'}), encoding='utf-8')
        self.pipeline = self.stack.enter_context(patch('xinput_app.HapticsPipeline'))
        self.pipeline.return_value.process.return_value = ((.25, .125), .5)
        self.tk = self.stack.enter_context(patch('xinput_app.tk.Tk'))
        self.app = self.stack.enter_context(patch('xinput_app.App'))
        self.app.return_value.engine.busy = False
        self.stack.enter_context(patch('xinput_app.sys.frozen', False, create=True))

    def read_report(self):
        return json.loads(self.report.read_text(encoding='utf-8'))

    def assert_fresh_failure(self, stage, error):
        report = self.read_report()
        self.assertNotIn('marker', report)
        self.assertFalse(report['passed'])
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(report['stage'], stage)
        self.assertEqual(report['error'], f'{type(error).__name__}: {error}')
        self.assertLessEqual(datetime.fromisoformat(report['started_utc']),
                             datetime.fromisoformat(report['completed_utc']))
        self.assertFalse(report['capture_opened'])
        self.assertFalse(report['xinput_called'])
        self.assertFalse(self.report.with_suffix('.json.tmp').exists())
        return report

    def test_vendor_failure_invalidates_old_success_before_work_and_propagates(self):
        error = RuntimeError('vendor failure')

        def vendor():
            running = self.read_report()
            self.assertEqual(running['status'], 'running')
            self.assertFalse(running['passed'])
            self.assertIsNone(running['completed_utc'])
            self.assertNotIn('marker', running)
            raise error

        with patch('audio.original_namespace', side_effect=vendor), \
                self.assertRaises(RuntimeError) as raised:
            self_test(self.report, gui=True)
        self.assertIs(raised.exception, error)
        self.assert_fresh_failure('vendor', error)
        self.pipeline.assert_not_called()
        self.tk.assert_not_called()

    def test_native_pipeline_failure_replaces_old_success(self):
        error = OSError('native DLL unavailable')
        self.pipeline.side_effect = error
        with self.assertRaises(OSError) as raised:
            self_test(self.report, gui=True)
        self.assertIs(raised.exception, error)
        report = self.assert_fresh_failure('pipeline', error)
        self.assertTrue(report['vendor_resampler_checked'])
        self.tk.assert_not_called()

    def test_tk_startup_failure_replaces_old_success(self):
        error = RuntimeError('Tk initialization failure')
        self.tk.side_effect = error
        with self.assertRaises(RuntimeError) as raised:
            self_test(self.report, gui=True)
        self.assertIs(raised.exception, error)
        self.assert_fresh_failure('gui', error)
        self.app.assert_not_called()

    def test_gui_validation_failure_closes_created_app_without_masking_error(self):
        error = ValueError('GUI settings failure')
        self.app.return_value.settings.side_effect = error
        self.app.return_value.close.side_effect = RuntimeError('cleanup failure')
        with self.assertRaises(ValueError) as raised:
            self_test(self.report, gui=True)
        self.assertIs(raised.exception, error)
        report = self.assert_fresh_failure('gui', error)
        self.assertEqual(report['cleanup_error'], 'RuntimeError: cleanup failure')
        self.app.return_value.close.assert_called_once()
        self.assertIn('Self-test GUI cleanup: RuntimeError: cleanup failure', error.__notes__)

    def test_partial_app_initialization_failure_destroys_hidden_root(self):
        error = RuntimeError('widget construction failure')
        self.app.side_effect = error
        with self.assertRaises(RuntimeError):
            self_test(self.report, gui=True)
        self.assert_fresh_failure('gui', error)
        self.tk.return_value.destroy.assert_called_once()

    def test_interrupt_replaces_old_success_and_remains_an_interrupt(self):
        interrupt = KeyboardInterrupt()
        self.pipeline.side_effect = interrupt
        with self.assertRaises(KeyboardInterrupt) as raised:
            self_test(self.report)
        self.assertIs(raised.exception, interrupt)
        report = self.read_report()
        self.assertEqual(report['status'], 'interrupted')
        self.assertFalse(report['passed'])
        self.assertIsNotNone(report['completed_utc'])
        self.assertNotIn('marker', report)

    def test_final_report_failure_preserves_original_validation_exception(self):
        error = RuntimeError('vendor failure')

        def vendor():
            # The initial atomic running record is already in place. Make only
            # the final replacement fail to exercise both errors together.
            self.stack.enter_context(patch.object(Path, 'replace', side_effect=OSError('report denied')))
            raise error

        with patch('audio.original_namespace', side_effect=vendor), \
                self.assertRaises(RuntimeError) as raised:
            self_test(self.report)
        self.assertIs(raised.exception, error)
        report = self.read_report()
        self.assertEqual(report['status'], 'running')
        self.assertFalse(report['passed'])
        self.assertNotIn('marker', report)
        self.assertIn('Self-test report write failed: OSError: report denied', error.__notes__)

    def test_success_preserves_build_contract_and_cleans_up_gui(self):
        self_test(self.report, gui=True)
        report = self.read_report()
        self.assertEqual(report['status'], 'passed')
        self.assertEqual(report['stage'], 'complete')
        self.assertTrue(report['passed'])
        self.assertFalse(report['frozen'])
        self.assertTrue(report['gui_widgets_created'])
        self.assertTrue(report['vendor_resampler_checked'])
        self.assertIsNone(report['error'])
        self.assertIsNone(report['cleanup_error'])
        self.assertEqual(report['samples'], 100)
        self.assertEqual(report['frames_per_block'], 480)
        self.assertEqual(report['last_motors'], [.25, .125])
        self.assertNotIn('marker', report)
        self.app.assert_called_once_with(self.tk.return_value, load_config=False, enumerate_devices=False)
        self.app.return_value.close.assert_called_once()


class MainCleanupTests(unittest.TestCase):
    def test_unexpected_mainloop_exit_stops_engine_and_releases_mutex(self):
        kernel = MagicMock()
        kernel.CreateMutexW.return_value = 101
        root = MagicMock()
        root.mainloop.side_effect = RuntimeError('mainloop failure')
        with patch('sys.argv', ['xinput_app.py']), patch('xinput_app.ctypes.WinDLL', return_value=kernel), \
                patch('xinput_app.ctypes.get_last_error', return_value=0), \
                patch('xinput_app.tk.Tk', return_value=root), patch('xinput_app.App') as app:
            with self.assertRaisesRegex(RuntimeError, 'mainloop failure'):
                main()
            app.return_value.engine.close.assert_called_once()
        kernel.CloseHandle.assert_called_once_with(101)

    def test_tk_startup_failure_releases_mutex(self):
        kernel = MagicMock()
        kernel.CreateMutexW.return_value = 101
        with patch('sys.argv', ['xinput_app.py']), patch('xinput_app.ctypes.WinDLL', return_value=kernel), \
                patch('xinput_app.ctypes.get_last_error', return_value=0), \
                patch('xinput_app.tk.Tk', side_effect=RuntimeError('Tk failure')):
            with self.assertRaisesRegex(RuntimeError, 'Tk failure'):
                main()
        kernel.CloseHandle.assert_called_once_with(101)

    def test_duplicate_instance_never_constructs_output_app(self):
        kernel = MagicMock()
        kernel.CreateMutexW.return_value = 101
        with patch('sys.argv', ['xinput_app.py']), patch('xinput_app.ctypes.WinDLL', return_value=kernel), \
                patch('xinput_app.ctypes.get_last_error', return_value=183), patch('xinput_app.tk.Tk'), \
                patch('xinput_app.messagebox.showinfo'), patch('xinput_app.App') as app:
            main()
            app.assert_not_called()
        kernel.CloseHandle.assert_called_once_with(101)


if __name__ == '__main__':
    unittest.main()
