import tempfile,threading,time,unittest,sys,tkinter as tk
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from studio_ui import StudioWindow
import app
from test_handoff import preset

class StudioCancellationTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.root.withdraw();self.app=SimpleNamespace(root=self.root,engine=None,closing=False)
        self.p=StudioWindow(self.app,auto_read=False)
    def tearDown(self):
        for timer in self.root.tk.call('after','info'):self.root.after_cancel(timer)
        self.root.destroy()
    def pump(self):
        end=time.monotonic()+.25
        while time.monotonic()<end:self.root.update();time.sleep(.005)
    def test_old_response_after_target_change_cannot_enable(self):
        ready=threading.Event();done=threading.Event()
        def read():ready.set();done.wait(1);return ({'intensity':150,'profile':{'index':0,'name':'A','edited':False}}, {})
        self.p.task('strengths',read);ready.wait(1);self.p.invalidate();done.set();self.pump()
        self.assertFalse(self.p.intensity_known);self.assertIsNone(self.p.profile);self.assertEqual(self.p.confirmed,{})
    def test_pending_edit_cancel_and_display_no_write(self):
        p=self.p;p.connected=True;p.profile={'index':0,'name':'A','edited':False};p.intensity_known=True;p.confirmed['intensity']=100;p.paths=[b'a'];p.device.configure(values=['A']);p.device.current(0)
        with patch('studio_ui.run_device') as io:
            p.intensity_value.set(150);io.assert_not_called()
            p.schedule_strength('intensity',100);p.invalidate();self.pump();io.assert_not_called()
    def test_cancel_then_fresh_read_permitted(self):
        p=self.p;p.cancel_pending()
        with patch('studio_ui.run_device',side_effect=lambda path,index,action,value,**kw:None if action=='read_profile' else []) as io:
            p.paths=[b'a'];p.device.configure(values=['A']);p.device.current(0);p.read();self.pump()
            self.assertEqual([call.args[2] for call in io.call_args_list],['read_profile',None])
            self.assertTrue(all(call.kwargs['valid']() for call in io.call_args_list))
    def test_destroy_cancels_pending_widget_callbacks(self):
        p=self.p
        p.poll_id=p.win.after(100,p.poll)
        p.schedule_strength('intensity',100)
        timers=(p.poll_id,p.edit_id)
        p.win.destroy()
        remaining=self.root.tk.call('after','info')
        self.assertTrue(p.cancelled.is_set())
        self.assertTrue(all(timer not in remaining for timer in timers))
        self.assertIsNone(p.poll_id);self.assertIsNone(p.edit_id)
    def test_target_change_revokes_running_engine_before_read(self):
        from unittest.mock import Mock
        self.app.engine=object();order=[];self.app.stop=Mock(side_effect=lambda:order.append('stop'))
        self.p.profile={'index':0,'name':'old','edited':False}
        with patch.object(self.p,'read',side_effect=lambda:order.append('read')):
            self.p.target_changed()
        self.assertEqual(order,['stop','read']);self.assertIsNone(self.p.profile)

class GameSelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.patches=[patch.object(sys,'argv',['app','--preset-test-path',str(Path(self.tmp.name)/'presets.json')]),patch('app.devices',return_value=[]),patch('app.process_list',return_value=[]),patch('studio_ui.devices',return_value=[]),patch('app.BatteryMonitor.tick')]
        for p in self.patches:p.start();self.addCleanup(p.stop)
        self.root=tk.Tk();self.root.withdraw();self.a=app.App(self.root)
    def tearDown(self):
        for timer in self.root.tk.call('after','info'):self.root.after_cancel(timer)
        self.root.destroy()
    def test_selection_applies_once_preserves_routing(self):
        a=self.a;a.store.save(0,preset());a.features.link('c:/game.exe',0,a.store.slots[0]);a.game_map={'Game':1};a.game_names={'Game':'game.exe'};a.game.set('Game')
        before=(a.scope.get(),a.source.get(),a.destination.get(),a.game.get())
        with patch('app.process_identity',return_value=('c:/game.exe',100)),patch('studio_ui.run_device') as io:
            a.game_selected();self.assertEqual(app.CHANNELS[a.channel.get()],8)
            a.strength.set(22);a.game_selected();self.assertEqual(a.strength.get(),22)
            self.assertEqual(before,(a.scope.get(),a.source.get(),a.destination.get(),a.game.get()));io.assert_not_called()
    def test_stop_cancels_immediately_without_blocking_ui(self):
        a=self.a;done=threading.Event()
        class Engine:
            stop_event=threading.Event()
            def stop(self):done.wait(.5)
        a.engine=Engine();start=time.monotonic();self.assertFalse(a.stop())
        self.assertLess(time.monotonic()-start,.2);self.assertTrue(a.engine.stop_event.is_set());done.set()
    def test_completed_stop_does_not_retain_old_engines(self):
        import weakref,gc
        class Engine:
            def __init__(self):self.stop_event=threading.Event()
            def stop(self):return True
        refs=[]
        with patch.object(threading.Thread,'start',lambda thread:thread.run()):
            for _ in range(5):
                self.a.engine=Engine();refs.append(weakref.ref(self.a.engine))
                self.a.stop()
                self.a.engine=None;self.a.stopping=False
        gc.collect()
        self.assertTrue(all(ref() is None for ref in refs))

if __name__=='__main__':unittest.main()
