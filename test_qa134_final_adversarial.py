"""Independent adversarial QA for the standalone 1.3.4 candidate.

Run in a fresh Python process with APPDATA and LOCALAPPDATA under source/work,
before any product import. All hardware operations below are replaced by fakes.
"""
import copy
from contextlib import ExitStack
import json
import os
from pathlib import Path
import queue
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch
import tkinter as tk

ROOT = Path(__file__).resolve().parent


def setUpModule():
    for key in ('LOCALAPPDATA', 'APPDATA'):
        path = Path(os.environ.get(key, '')).resolve()
        if not path.is_relative_to(ROOT / 'work'):
            raise RuntimeError('Run this QA in a fresh process with isolated ' + key)
    global app, audio, battery, Recovery, RecoveryResult, CaptureCleanup
    import app
    import audio
    import battery
    from connection_recovery import Recovery, RecoveryResult
    from shutdown_cleanup import CaptureCleanup


def legacy():
    return dict(name='Previous PC', game_exe='old_game.exe', scope='process',
                channels=6, input='old speakers', output='old DualSense',
                controls=dict(mode='pure', bypass=False, strength=.41,
                              background=False, transient=True))


class AsyncFailureBoundaries(unittest.TestCase):
    def test_capture_worker_start_failure_can_retry_without_releasing_owner(self):
        cleanup = CaptureCleanup()
        recover = Mock()
        with patch('process_audio._PENDING', set()), patch('audio.pending_cleanup', return_value=True), \
             patch('shutdown_cleanup.recover_capture_owners', recover), \
             patch('shutdown_cleanup.record_failure', return_value=False), \
             patch('shutdown_cleanup.messagebox.askretrycancel', return_value=True) as dialog, \
             patch('shutdown_cleanup.threading.Thread') as thread:
            thread.return_value.start.side_effect = RuntimeError('thread budget exhausted')
            self.assertFalse(cleanup.finish(None))
            self.assertFalse(cleanup.busy)
            self.assertFalse(cleanup.done)
            self.assertFalse(cleanup.cancelled)
            self.assertIn('저장 실패', dialog.call_args.args[1])
            recover.assert_not_called()
        with patch('process_audio._PENDING', set()), patch('audio.pending_cleanup', return_value=True), \
             patch('shutdown_cleanup.recover_capture_owners', recover):
            deadline = time.monotonic() + 2
            while not cleanup.finish(None) and time.monotonic() < deadline:
                time.sleep(.005)
        self.assertTrue(cleanup.done)
        recover.assert_called_once()

    def test_audio_parallel_retry_closes_shared_owner_once(self):
        entered = threading.Event()
        release = threading.Event()
        second_entered = threading.Event()
        calls = []
        errors = []
        results = []
        class Owner:
            def terminate(self):
                calls.append('terminate')
                entered.set()
                if not release.wait(2):
                    raise AssertionError('cleanup test release timed out')
        owner = Owner()
        def run(second=False):
            if second:
                second_entered.set()
            try:
                results.append(audio.recover_pending())
            except BaseException as exc:
                errors.append(exc)
        with patch.object(audio, '_PENDING', {owner}):
            first = threading.Thread(target=run)
            second = threading.Thread(target=lambda:run(True))
            first.start()
            try:
                self.assertTrue(entered.wait(2))
                second.start()
                self.assertTrue(second_entered.wait(2))
                self.assertTrue(audio.pending_cleanup())
            finally:
                release.set()
                first.join(2)
                if second.ident is not None:
                    second.join(2)
            self.assertFalse(first.is_alive())
            self.assertFalse(second.is_alive())
            self.assertEqual(errors, [])
            self.assertEqual(calls, ['terminate'])
            self.assertEqual(sorted(results), [0, 1])
            self.assertFalse(audio.pending_cleanup())

    def test_audio_partial_retry_keeps_only_unconfirmed_context(self):
        good = Mock()
        bad = Mock()
        bad.terminate.side_effect = OSError('still retained')
        with patch.object(audio, '_PENDING', {good, bad}):
            with self.assertRaisesRegex(RuntimeError, 'still retained'):
                audio.recover_pending()
            self.assertEqual(audio._PENDING, {bad})
            bad.terminate.side_effect = None
            self.assertEqual(audio.recover_pending(), 1)
            self.assertEqual(audio.recover_pending(), 0)
            good.terminate.assert_called_once()
            self.assertEqual(bad.terminate.call_count, 2)

    def controller(self):
        r = Recovery.__new__(Recovery)
        r.app = NS(closing=False, recovery_active=True, recovery_waiting=False,
                   root=Mock(), status=Mock(), xbox=NS(worker=Mock()),
                   studio_window=Mock(), remap_panel=Mock())
        r.path = b'original-pad'
        r.cancel = threading.Event()
        r.close_requested = False
        r.results = queue.Queue()
        r.thread = None
        return r

    def test_recovery_thread_start_failure_never_reaches_device_and_unlocks_retry(self):
        r = self.controller()
        with patch('connection_recovery.threading.Thread') as thread, \
             patch('connection_recovery.reset_device') as reset, \
             patch('connection_recovery.release_retained_outputs') as release:
            thread.return_value.start.side_effect = RuntimeError('cannot start worker')
            thread.return_value.is_alive.return_value = False
            r.launch()
        self.assertEqual(r.phase, 'done')
        self.assertFalse(r.app.recovery_active)
        reset.assert_not_called()
        release.assert_not_called()
        self.assertIn('cannot start worker', r.app.status.set.call_args.args[0])

    def test_expired_recovery_rejects_queued_success_and_new_device(self):
        r = self.controller()
        r.phase = 'restore'
        r.deadline = 1
        r.results.put((RecoveryResult(b'new-pad', True), None))
        r.refresh = Mock()
        with patch('connection_recovery.time.monotonic', return_value=2):
            r._tick()
        r.refresh.assert_not_called()
        self.assertEqual(r.path, b'original-pad')
        self.assertFalse(r.app.recovery_active)
        r.app.remap_panel.invalidate_snapshot.assert_called_once()

    def test_late_filter_preparation_after_stop_never_changes_controls(self):
        from core import Controls
        original = Controls(bypass=True)
        engine = audio.Engine(controls=original)
        tasks = []
        def thread_factory(*, target, **kw):
            tasks.append(target)
            return NS(start=lambda:None)
        with patch('audio.threading.Thread', side_effect=thread_factory), \
             patch('audio.Processor') as processor:
            engine.request_controls(Controls(bypass=False, strength=.11))
            self.assertTrue(engine.filter_preparing)
            engine.stop_event.set()
            tasks.pop()()
            engine.apply_prepared_controls()
        processor.assert_called_once()
        self.assertIs(engine.controls, original)
        self.assertIsNone(engine.filter_ready)
        self.assertFalse(engine.filter_preparing)

    def test_battery_start_failure_recovers_only_on_next_allowed_request(self):
        enum = Mock(return_value=[{'path':b'pad'}])
        read = Mock(return_value={'percent':30, 'state':0})
        monitor = battery.BatteryMonitor(enum, read, clock=lambda:10, wall=lambda:20)
        with patch('battery.threading.Thread') as thread:
            thread.return_value.start.side_effect = RuntimeError('cannot start worker')
            monitor.tick()
            self.assertFalse(monitor.busy)
            self.assertEqual(monitor.state, 'unavailable')
            monitor.tick()
            self.assertEqual(thread.call_count, 1)
        enum.assert_not_called()
        monitor.refresh()
        monitor.tick()
        result = monitor.queue.get(timeout=2)
        monitor.queue.put(result)
        monitor.tick(paused=True)
        self.assertEqual(monitor.value['percent'], 30)
        self.assertFalse(monitor.busy)
        read.assert_called_once()

    def test_repeated_battery_close_resume_keeps_old_worker_cancelled(self):
        tasks = []
        enum = Mock(return_value=[{'path':b'pad'}])
        read = Mock(return_value={'percent':10, 'state':0})
        monitor = battery.BatteryMonitor(enum, read, clock=lambda:10, wall=lambda:20)
        def thread_factory(*, target, **kw):
            tasks.append(target)
            return NS(start=lambda:None)
        with patch('battery.threading.Thread', side_effect=thread_factory):
            monitor.tick(preferred=b'pad')
            for _ in range(4):
                monitor.close()
                monitor.resume()
                monitor.tick(preferred=b'pad')
            self.assertEqual(len(tasks), 1)
            tasks.pop(0)()
            enum.assert_not_called()
            read.assert_not_called()
            monitor.tick(preferred=b'pad')
            self.assertEqual(len(tasks), 1)
            self.assertTrue(monitor.busy)
            tasks.pop(0)()
            monitor.tick(paused=True, preferred=b'pad')
        self.assertEqual(monitor.value['percent'], 10)
        self.assertFalse(monitor.busy)
        enum.assert_called_once()
        read.assert_called_once()


class ConfigurationFailureBoundaries(unittest.TestCase):
    def test_failed_legacy_backup_leaves_original_and_memory_then_retry_migrates(self):
        from presets import PresetStore
        from session_settings import SessionStore
        with tempfile.TemporaryDirectory(dir=ROOT/'work') as folder:
            for kind in ('presets', 'session'):
                with self.subTest(kind=kind):
                    path = Path(folder)/(kind+'.json')
                    old = {'version':1, 'slots':[legacy()]+[None]*11} if kind=='presets' else dict(version=1, settings=legacy(), sort='name', slot=0, details=False)
                    path.write_text(json.dumps(old), encoding='utf-8')
                    original = path.read_bytes()
                    store = PresetStore(path) if kind=='presets' else SessionStore(path)
                    new = legacy()
                    new['channels'] = 8
                    value = dict(version=2, settings=new, sort='audio', slot=0, details=True)
                    save = lambda:store.save(0,new) if kind=='presets' else store.save(value)
                    previous = copy.deepcopy(store.slots if kind=='presets' else store.value)
                    native_open = Path.open
                    def guarded_open(self, mode='r', *args, **kw):
                        if mode=='xb':
                            raise PermissionError('backup permission denied')
                        return native_open(self, mode, *args, **kw)
                    with patch.object(Path, 'open', guarded_open):
                        with self.assertRaisesRegex(PermissionError, 'backup permission denied'):
                            save()
                    self.assertEqual(path.read_bytes(), original)
                    self.assertEqual(store.slots if kind=='presets' else store.value, previous)
                    save()
                    self.assertEqual(path.with_name(kind+'.v1.backup.json').read_bytes(), original)
                    reopened = PresetStore(path) if kind=='presets' else SessionStore(path)
                    self.assertEqual(reopened.slots[0] if kind=='presets' else reopened.value['settings'], new)

    def test_nonfinite_and_boolean_numeric_settings_are_preserved_as_unreadable(self):
        from session_settings import SessionStore
        with tempfile.TemporaryDirectory(dir=ROOT/'work') as folder:
            path = Path(folder)/'last.json'
            for bad in (float('nan'), float('inf'), True, -0.01, 1.01):
                with self.subTest(strength=bad):
                    value = legacy()
                    value['controls']['strength'] = bad
                    document = dict(version=1, settings=value, sort='name', slot=0, details=False)
                    path.write_text(json.dumps(document), encoding='utf-8')
                    original = path.read_bytes()
                    store = SessionStore(path)
                    self.assertIsNotNone(store.error)
                    with self.assertRaises(ValueError):
                        store.save(dict(version=1, settings=legacy(), sort='name', slot=0, details=False))
                    self.assertEqual(path.read_bytes(), original)


class TkAdversarialSequences(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.folder = Path(self.stack.enter_context(tempfile.TemporaryDirectory(dir=ROOT/'work', prefix='final-adversarial-')))
        self.stack.enter_context(patch.dict(os.environ, {'LOCALAPPDATA':str(self.folder/'local'), 'APPDATA':str(self.folder/'roaming')}))
        self.stack.enter_context(patch.object(sys, 'argv', ['app', '--preset-test-path', str(self.folder/'presets.json')]))
        self.stack.enter_context(patch('app.devices', return_value=[]))
        self.stack.enter_context(patch('studio_ui.devices', return_value=[]))
        self.stack.enter_context(patch('app.App.refresh_games'))
        self.stack.enter_context(patch('app.BatteryMonitor.tick'))
        self.stack.enter_context(patch('automatic_recovery.tick'))
        self.io = self.stack.enter_context(patch('studio_ui.run_device', side_effect=AssertionError('unexpected physical I/O')))
        self.root = None
        self.errors = []

    def create_app(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.report_callback_exception = lambda cls,value,tb:self.errors.append(str(value))
        self.a = app.App(self.root)
        self.a.close_callback = Mock()
        self.root.update_idletasks()
        self.cancel_timers()
        return self.a

    def cancel_timers(self):
        for timer in self.root.tk.call('after','info'):
            # Includes Tcl-owned ttk timers whose scripts may be Tcl tuples.
            self.root.tk.call('after', 'cancel', timer)
        self.a.session_timer = None
        self.a.tick_timer = None

    def tearDown(self):
        if self.root is not None:
            self.a.session_ready = False
            self.cancel_timers()
            self.root.destroy()
        self.io.assert_not_called()
        self.assertEqual(self.errors, [])

    def poll_timer_count(self):
        return sum('tick' in str(self.root.tk.call('after','info',timer)[0]) for timer in self.root.tk.call('after','info'))

    def test_fresh_start_worker_failure_then_repeated_stop_keeps_idle_and_saves(self):
        a = self.create_app()
        self.assertIsNone(a.engine)
        with patch('audio.threading.Thread') as thread, patch('app.messagebox.showerror') as dialog:
            thread.return_value.start.side_effect = RuntimeError('thread creation denied')
            a.start()
        self.assertIsNone(a.engine)
        dialog.assert_called_once()
        for _ in range(3):
            a.stop()
            a.strength.set(17)
            a.update_controls()
        self.assertIsNone(a.engine)
        self.assertIsNot(a.save_session(), False)
        self.assertEqual(a.session.value['settings']['controls']['strength'], .17)
        self.assertFalse(a.stopping)

    def test_legacy_pure_restore_missing_endpoint_never_creates_output_or_autostarts(self):
        document = dict(version=1, settings=legacy(), sort='name', slot=0, details=True)
        session = self.folder/'presets.session.json'
        session.write_text(json.dumps(document), encoding='utf-8')
        original = session.read_bytes()
        with patch('app.Engine') as engine, patch('app.messagebox.showerror') as dialog:
            a = self.create_app()
            self.assertEqual(a.controls.mode, 'pure')
            self.assertAlmostEqual(a.controls.strength, .41)
            self.assertEqual(a.desired_game, 'old_game.exe')
            self.assertIsNone(a.engine)
            self.assertEqual(session.read_bytes(), original)
            a.start()
            dialog.assert_called_once()
            engine.assert_not_called()
        self.assertIsNone(a.engine)
        self.assertEqual(session.read_bytes(), original)

    def test_transient_poll_error_and_close_cancel_retain_exactly_one_poll_timer(self):
        a = self.create_app()
        with patch.object(a, 'update_common_controls', side_effect=RuntimeError('transient widget failure')):
            a.tick()
        self.assertEqual(self.poll_timer_count(), 1)
        for _ in range(4):
            a.closing = True
            a._cancel_close()
            self.assertEqual(self.poll_timer_count(), 1)
        a.tick()
        self.assertEqual(self.poll_timer_count(), 1)
        self.assertIsNone(a.engine)

    def test_nested_close_request_and_save_failure_retry_only_complete_once(self):
        a = self.create_app()
        self.assertIsNot(a.save_session(), False)
        original = a.session.path.read_bytes()
        a.strength.set(62)
        with patch.object(a.xbox, 'close'), patch.object(a.xbox, 'finish_close', return_value=True), \
             patch('driver_state.os.replace', side_effect=PermissionError('disk replace denied')), \
             patch('app.messagebox.askretrycancel') as dialog:
            def nested(*args, **kw):
                a.close()
                return True
            dialog.side_effect = nested
            a.close()
            dialog.assert_called_once()
        self.assertEqual(a.session.path.read_bytes(), original)
        a.close_callback.assert_not_called()
        self.assertTrue(a.closing)
        self.assertIsNotNone(a.close_timer)
        with patch.object(a.xbox, 'finish_close', return_value=True):
            a.close()
        a.close_callback.assert_called_once()
        self.assertEqual(a.session.value['settings']['controls']['strength'], .62)



    def test_shortcut_owner_failure_cancels_close_blocks_start_then_explicit_retry(self):
        a = self.create_app()
        monitor, device, injector = ShortcutCleanupVariations.stopped_monitor()
        a.shortcut = monitor
        with patch.object(a.xbox, 'close'), patch.object(a.xbox, 'finish_close', return_value=True), \
             patch('app.messagebox.askretrycancel', return_value=False), \
             patch('app.Engine') as engine:
            a.close()
            self.assertFalse(a.closing)
            self.assertIn('shortcut', a.shutdown_stop_errors)
            self.assertIs(monitor.pending_device, device)
            a.close_callback.assert_not_called()
            a.start()
            engine.assert_not_called()
            device.close.side_effect = None
            a.close()
        self.assertIsNone(monitor.pending_device)
        a.close_callback.assert_called_once()
        self.assertEqual(a.shutdown_stop_errors, {})
        self.assertIsNone(a.engine)


    def test_retained_shortcut_handle_blocks_new_input_preview(self):
        a = self.create_app()
        a.shortcut, device, injector = ShortcutCleanupVariations.stopped_monitor()
        panel = a.remap_panel
        with patch.object(panel, 'target', return_value=b'pad'), \
             patch.object(panel, 'xbox_test_worker', return_value=None), \
             patch.object(panel, 'start_keyboard_preview') as keyboard, \
             patch.object(panel.preview, 'start') as start, \
             patch.object(panel, 'update_preview'), \
             patch('task_exclusion.source_settings_blocked', return_value=False):
            panel.toggle_preview()
        start.assert_not_called()
        keyboard.assert_not_called()

    def test_failed_shortcut_cleanup_blocks_discovery_and_same_owner_retry_reopens_it(self):
        a = self.create_app()
        a.shortcut, device, injector = ShortcutCleanupVariations.stopped_monitor()
        with patch.object(a.studio_window, 'task') as task:
            a.studio_window.discover()
            task.assert_not_called()
            self.assertIs(a.shortcut.pending_device, device)
            device.close.side_effect = None
            a.studio_window.discover()
            task.assert_called_once()
        self.assertIsNone(a.shortcut.pending_device)

    def test_manual_recovery_remains_reachable_with_retained_shortcut_owner(self):
        from connection_recovery import request
        a = self.create_app()
        a.shortcut, device, injector = ShortcutCleanupVariations.stopped_monitor()
        with patch('connection_recovery.reset_device', return_value=RecoveryResult(b'pad', False)) as reset:
            request(a)
            recovery = a.recovery_controller
            self.assertTrue(a.recovery_active)
            self.assertEqual(recovery.phase, 'stop')
            self.assertIs(a.shortcut.pending_device, device)
            reset.assert_not_called()
            request(a)
            self.assertIs(a.recovery_controller, recovery)
            device.close.side_effect = None
            recovery.refresh = Mock()
            recovery.tick()
            recovery.thread.join(2)
            self.assertFalse(recovery.thread.is_alive())
            recovery.tick()
            reset.assert_called_once()
            recovery.refresh.assert_called_once()
        self.assertIsNone(a.shortcut.pending_device)


class ShortcutCleanupVariations(unittest.TestCase):
    @staticmethod
    def stopped_monitor(*, key_failure=False, close_failure=True):
        import mute_shortcut
        monitor = mute_shortcut.ShortcutMonitor()
        device = Mock()
        if close_failure:
            device.close.side_effect = OSError('shortcut handle still owned')
        def read(*args):
            monitor.stop_event.set()
            return []
        device.read.side_effect = read
        injector = NS(held=[124] if key_failure else [], cleanup=Mock())
        injector.cleanup.side_effect = OSError('key release API failure') if key_failure else None
        injector.cleanup.return_value = True
        with patch('mute_shortcut.WindowsKeys'), patch('mute_shortcut.KeyInjector', return_value=injector), \
             patch('mute_shortcut.devices', return_value=[{'path':b'pad'}]), \
             patch('mute_shortcut.resolve_hid', return_value={'path':b'pad'}), \
             patch('hid.device', return_value=device):
            try:
                monitor.run(b'pad', [124])
            except OSError:
                pass  # Capture the original finally failure, then inspect ownership.
        return monitor, device, injector

    def test_failed_shortcut_handle_close_blocks_shutdown_success(self):
        monitor, device, injector = self.stopped_monitor()
        self.assertFalse(monitor.stop(), 'failed HID close must not become clean OFF')
        self.assertIn('shortcut handle still owned', monitor.status)

    def test_failed_shortcut_handle_close_blocks_new_worker(self):
        monitor, device, injector = self.stopped_monitor()
        with patch('mute_shortcut.threading.Thread') as thread:
            monitor.start(b'another-pad', 'F13')
            thread.assert_not_called()

    def test_key_release_exception_does_not_skip_hid_close(self):
        monitor, device, injector = self.stopped_monitor(key_failure=True, close_failure=False)
        device.close.assert_called_once()
        self.assertFalse(monitor.finish_stop())
        self.assertIn('key release API failure', monitor.status)



    def test_recovery_blocker_identifies_retained_shortcut_owner(self):
        from task_exclusion import recovery_blockers
        monitor, device, injector = self.stopped_monitor()
        self.assertIn('음소거 단축키 정리', recovery_blockers(NS(shortcut=monitor)))

    def test_successful_retry_releases_same_handle_before_new_worker(self):
        monitor, device, injector = self.stopped_monitor()
        device.close.assert_called_once()
        device.close.side_effect = None
        self.assertTrue(monitor.stop())
        self.assertEqual(device.close.call_count, 2)
        self.assertEqual(monitor.status, 'OFF')
        with patch('mute_shortcut.threading.Thread') as thread:
            monitor.start(b'new-pad', 'F13')
            thread.assert_called_once()

    def test_key_and_handle_failures_are_both_retained_and_independently_retried(self):
        monitor, device, injector = self.stopped_monitor(key_failure=True)
        device.close.assert_called_once()
        self.assertFalse(monitor.stop())
        self.assertEqual(device.close.call_count, 2)
        self.assertIn('key release API failure', monitor.status)
        self.assertIn('shortcut handle still owned', monitor.status)
        def release_keys():
            injector.held.clear()
            return True
        injector.cleanup.side_effect = release_keys
        device.close.side_effect = None
        self.assertTrue(monitor.stop())
        self.assertEqual(device.close.call_count, 3)
        self.assertEqual(injector.held, [])
        self.assertEqual(monitor.status, 'OFF')


if __name__ == '__main__':
    unittest.main(verbosity=2)
