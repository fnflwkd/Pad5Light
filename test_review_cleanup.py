import copy
import json
import queue
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import test_device_settings as settings_tests


class ProfileTests(unittest.TestCase):
    setUp=settings_tests.SettingsRegressionTests.setUp
    tearDown=settings_tests.SettingsRegressionTests.tearDown
    pump=settings_tests.SettingsRegressionTests.pump
    make_dialog=settings_tests.SettingsRegressionTests.make_dialog
    def test_same_profile_metadata_sync_keeps_option_edits(self):
        d=self.make_dialog();self.p.settings_dialog=d;d.minutes.set('35')
        current=dict(self.p.profile,edited=True);self.p.show_profile(current)
        self.assertEqual(d.data['profile'],current);self.assertEqual(d.minutes.get(),'35')
        with patch.object(d,'launch') as launch,patch.object(d,'run',side_effect=lambda path,fn:fn(None)),patch('device_settings_ui.set_option') as setter:
            d.apply('polling',2);launch.call_args.args[0]()
        self.assertEqual(setter.call_args.args[1],current)
    def test_fresh_mode_survives_profile_change(self):
        self.pump();p=self.p
        p.queue.put((p.generation,'strengths',({'profile':dict(index=1,name='Other',edited=False),'ah':1,'intensity':100,'gain':1.3,'trigger':0},{}),None))
        p.poll();self.assertEqual(p.ah,1)
    def test_profile_loss_clears_options(self):
        d=self.make_dialog();self.p.settings_dialog=d;self.p.show_profile(None)
        self.assertIsNone(d.data);self.assertEqual(d.rate.get(),'')


class MacroTests(unittest.TestCase):
    def test_custom_release_order_is_protected_from_editing(self):
        from remapping import make_record,editable,describe
        row=bytearray(make_record(1,'Keyboard','ALT+TAB',hold=False,replace=False));row[11]=4
        self.assertFalse(editable(row));self.assertIn('Studio',describe(row)[1])
    def test_default_and_legacy_reverse_remain_editable(self):
        from remapping import make_record,editable
        row=bytearray(make_record(1,'Keyboard','ALT+TAB',hold=False,replace=False))
        self.assertTrue(editable(row));row[11]=0;self.assertTrue(editable(row))
    def test_invalid_version_preserves_file(self):
        from remap_presets import RemapPresets
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'remap.json'
            for version in (True,1.0,'1',None):
                p.write_text(json.dumps(dict(version=version,slots=[None]*4)));before=p.read_bytes()
                store=RemapPresets(p);self.assertIsNotNone(store.error)
                with self.assertRaises(ValueError):store.save(0,'test',[bytes(35)]*32,0xffffffff)
                self.assertEqual(p.read_bytes(),before)


class LifecycleTests(unittest.TestCase):
    def test_failed_input_workers_can_stop_and_restart(self):
        from xbox_input import XboxInput
        from input_preview import InputPreview
        from mute_shortcut import ShortcutMonitor
        for cls,args in ((XboxInput,(b'fake',)),(InputPreview,(b'fake',)),(ShortcutMonitor,(b'fake','F13'))):
            with self.subTest(cls=cls):
                worker=cls()
                with patch('threading.Thread.start',side_effect=RuntimeError('start failure')):
                    with self.assertRaises(RuntimeError):worker.start(*args)
                self.assertIsNone(worker.thread);worker.stop()
                with patch.object(worker,'run'):
                    worker.start(*args);worker.thread.join(2);worker.stop()
    def test_capture_cleans_up_first_and_second_reader_start_failure(self):
        from process_audio import ProcessCaptureStream
        for second in (False,True):
            child=Mock();first=Mock(ident=123 if second else None);last=Mock(ident=None)
            first.is_alive.return_value=False;last.is_alive.return_value=False
            (last if second else first).start.side_effect=RuntimeError('start failure')
            with patch('process_audio.subprocess.Popen',return_value=child),patch('process_audio.threading.Thread',side_effect=[first,last]):
                with self.assertRaisesRegex(RuntimeError,'start failure'):ProcessCaptureStream(123)
            child.stdin.close.assert_called_once();child.wait.assert_called_once()
            child.stdout.close.assert_called_once();child.stderr.close.assert_called_once()
            if second:first.join.assert_called_once()
            else:first.join.assert_not_called()
    def test_stop_does_not_need_another_worker(self):
        from app import App
        a=SimpleNamespace(intent_generation=0,studio_window=Mock(),engine=SimpleNamespace(stop_event=threading.Event()),stopping=False,status=Mock())
        with patch('app.threading.Thread',side_effect=AssertionError('extra thread')):self.assertFalse(App.stop(a))
        self.assertTrue(a.engine.stop_event.is_set());self.assertTrue(a.stopping)
    def test_xbox_ui_keeps_tick_alive_on_start_failure(self):
        from xbox_ui import XboxUI
        ui=XboxUI.__new__(XboxUI);ui.worker=Mock();ui.worker.start.side_effect=RuntimeError('start failure');ui.pending_path=b'fake'
        ui.app=SimpleNamespace(closing=False,studio_window=SimpleNamespace(device=Mock(current=lambda:0),busy=False,paths=[b'fake']),remap_panel=Mock(busy=False),shortcut=Mock())
        ui.begin();self.assertIn('start failure',ui.worker.status)


class ProcessIdentityTests(unittest.TestCase):
    def app(self):
        from app import AUTO,CHANNELS
        from core import Controls
        return SimpleNamespace(closing=False,games_busy=False,engine=None,destination=Mock(get=lambda:AUTO),source=Mock(get=lambda:AUTO),outputs=[AUTO],scope=Mock(get=lambda:'process'),game_map={'game':123},game_names={'game':'game.exe'},game=Mock(get=lambda:'game'),controls=Controls(),channel=Mock(get=lambda:next(iter(CHANNELS))),update_controls=Mock(),status=Mock(),render=Mock(),root=Mock(),selected_process=(123,('C:/game.exe',100)))
    def test_reused_pid_does_not_start(self):
        from app import App
        a=self.app()
        with patch('app.process_identity',return_value=('C:/game.exe',200)),patch('app.Engine') as engine:
            App.start(a);engine.assert_not_called()
    def test_valid_selection_passes_identity_to_worker(self):
        from app import App
        a=self.app()
        with patch('app.process_identity',return_value=a.selected_process[1]),patch('app.Engine') as engine:
            App.start(a);self.assertEqual(engine.call_args.kwargs['expected_process'],a.selected_process[1]);engine.return_value.start.assert_called_once()
    def test_wrong_executable_is_not_bound(self):
        from app import App
        a=self.app()
        with patch('app.process_identity',return_value=('C:/other.exe',100)):self.assertIsNone(App.bind_game(a))
    def test_guard_checks_race_after_ui_start(self):
        from runtime_guard import RuntimeGuard
        with patch('runtime_guard.process_identity',return_value=('C:/game.exe',200)):
            with self.assertRaisesRegex(RuntimeError,'changed'):RuntimeGuard(threading.Event(),pid=123,expected_process=('C:/game.exe',100))


class HelpTests(unittest.TestCase):
    def test_help_uses_negative_monitor_coordinates(self):
        import tkinter as tk
        from ui_help import help_icon
        root=tk.Tk();self.addCleanup(root.destroy);label=help_icon(root,'Help');root.update()
        with patch('ui_help.work_area',return_value=(-1200,-800,1200,800)),patch.object(label,'winfo_rootx',return_value=-500),patch.object(label,'winfo_rooty',return_value=-600),patch.object(tk.Toplevel,'geometry') as geometry:
            label.event_generate('<Enter>');root.after(450,root.quit);root.mainloop()
            self.assertTrue(geometry.call_args.args[0].startswith('+-500+-'))

if __name__=='__main__':unittest.main()
