import copy,json,threading,unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from dataclasses import replace
from xbox_preview import XboxPreview
from xbox_source_remap import compile_plan,INDEX,Unsupported
from xbox_turbo import Turbo
from xbox_swipe import Swipe
from remapping import BUTTONS,make_swipe,make_record
from test_xbox_toggle import touch
import test_xbox_source_remap as source_fixtures
import test_remapping as ui_fixtures

class ObserverTests(unittest.TestCase):
    def test_snapshot_transitions_and_end_clear(self):
        p=XboxPreview();p.publish((0x1000,0,0,0,0,0,0),1);self.assertFalse(p.events)
        p.start();self.assertTrue(p.state[0]&(1<<BUTTONS.index('×')))
        p.publish((0,0,0,0,0,0,0),2);self.assertEqual(p.state[0],0)
        p.publish((0x400,10,0,0,0,0,0),3);self.assertTrue(p.state[0]&(1<<BUTTONS.index('PS')));self.assertTrue(p.state[0]&(1<<BUTTONS.index('L2')))
        p.finish();self.assertFalse(p.enabled);self.assertIsNone(p.latest);self.assertEqual(p.state[0],0);self.assertFalse(p.events)
    def test_preview_stop_does_not_discard_output_snapshot(self):
        p=XboxPreview();p.start();p.publish((0x1000,0,0,0,0,0,0),1);p.stop()
        self.assertEqual(p.latest[0][0],0x1000);p.start();self.assertNotEqual(p.state[0],0)
    def test_finish_cannot_be_overwritten_by_an_inflight_input_publication(self):
        p=XboxPreview();p.start()
        publishing=threading.Event();resume=threading.Event();closing=threading.Event()
        original=p._display
        def display(*args):
            publishing.set();resume.wait(2);original(*args)
        def finish():
            closing.set();p.finish()
        with patch.object(p,'_display',side_effect=display):
            publisher=threading.Thread(target=p.publish,args=((0x1000,0,0,0,0,0,0),),daemon=True)
            stopper=threading.Thread(target=finish,daemon=True)
            publisher.start()
            try:
                self.assertTrue(publishing.wait(2));stopper.start();self.assertTrue(closing.wait(2))
                stopper.join(.05)
            finally:resume.set()
            publisher.join(2);stopper.join(2)
        self.assertFalse(publisher.is_alive());self.assertFalse(stopper.is_alive())
        self.assertFalse(p.enabled);self.assertFalse(p.events);self.assertEqual(p.state[0],0)
        self.assertIsNone(p.last_received);self.assertIsNone(p.latest)

class SwipeSensitivityTests(unittest.TestCase):
    def gesture(self,dx,dy):
        s=Swipe();s.update(touch(),0);s.update(touch(True,x=500,y=500),.1);s.update(touch(True,x=500+dx,y=500+dy),.2);return s.update(touch(),.25)
    def test_short_horizontal_swipes_both_directions(self):
        self.assertEqual(self.gesture(220,30),(19,));self.assertEqual(self.gesture(-220,-30),(18,))
    def test_jitter_and_equal_diagonal_rejected(self):
        self.assertEqual(self.gesture(199,20),());self.assertEqual(self.gesture(210,210),())
    def test_vertical_keeps_priority_when_larger(self):self.assertEqual(self.gesture(210,240),(17,))

class PartialLeaseTests(unittest.TestCase):
    setUp=source_fixtures.LeaseTests.setUp
    snapshot=source_fixtures.SourceTests.snapshot
    def prepare(self):
        self.original=self.snapshot([make_swipe(0,False,False,'Keyboard','A'),make_record(1<<4,'×')]);self.current=self.original
    def test_only_supported_rows_disabled_and_original_restored(self):
        self.prepare();plan=self.session.begin();self.assertEqual(self.current.disabled,0xfffffffe);self.assertIn(16,plan.blocked);self.assertEqual(plan.retained,1)
        record=json.loads(self.session.file.read_text());self.assertEqual(record['applied_mask'],0xfffffffe)
        self.session.close();self.assertEqual(self.current,self.original);self.assertFalse(self.session.file.exists())
    def test_external_partial_mask_change_blocks_restore(self):
        self.prepare();self.session.begin();self.current=replace(self.current,disabled=0xfffffffd)
        with self.assertRaises(RuntimeError):self.session.close()
        self.assertTrue(self.session.file.exists())
    def test_blocked_button_modes_are_not_applied(self):
        plan=compile_plan(self.snapshot([make_record(1<<4,'Keyboard','A')]))
        self.assertIn(INDEX['□'],plan.blocked);t=Turbo();t.configure_modes([INDEX['□']],[INDEX['□']],20)
        state=(0x4000,0,0,0,0,0,0);self.assertEqual(plan.process(state,t,0,(False,False)),state)
    def test_duplicate_keyboard_and_gamepad_source_rejected(self):
        with self.assertRaises(Unsupported):compile_plan(self.snapshot([make_record(1<<4,'Keyboard','A'),make_record(1<<4,'×')]))

class PartialPanelTests(unittest.TestCase):
    setUp=source_fixtures.PanelTests.setUp
    def test_only_keyboard_source_is_grey(self):
        self.worker.alive=True;self.worker.updates=1;self.worker.source_active=True
        self.worker.source_plan=compile_plan(source_fixtures.SourceTests.snapshot(self,[make_record(1<<4,'Keyboard','A')]))
        self.panel.render(True);self.assertIn('disabled',self.panel.toggle.state())
        self.assertIn('Pico',self.panel.note.cget('text'))
        for i,v in enumerate(self.remap.inputs):v.set(i==5)
        self.panel.render(True);self.assertNotIn('disabled',self.panel.toggle.state())
        self.panel.enabled.set(True);self.panel.change();self.assertIn(INDEX['×'],self.worker.turbo.config[0])

class PreviewUITests(unittest.TestCase):
    setUp=ui_fixtures.RemapUITests.setUp
    def tearDown(self):
        import gc
        self.panel.stop_preview()
        for timer in self.root.tk.call('after','info'):self.root.after_cancel(timer)
        gc.collect()
    def worker(self):
        w=NS(alive=True,phase='running',source_active=True,source_plan=None,source_reason='',stop_event=threading.Event(),paused=threading.Event(),updates=1,turbo=Turbo(),preview=XboxPreview())
        self.app.xbox=NS(worker=w,busy=False);return w
    def test_xbox_preview_reuses_worker_and_observes_pico_keyboard(self):
        w=self.worker();p=self.panel
        with patch.object(p.frame,'winfo_viewable',return_value=True),patch.object(p.device_preview,'start') as device,patch.object(p.keyboard_preview,'start') as keys:
            p.update_availability(True);self.assertEqual(str(p.preview_button.cget('state')),'normal')
            p.toggle_preview();device.assert_not_called();keys.assert_called_once();self.assertEqual(p.preview_mode,'xbox')
            w.preview.publish((0x1000,0,0,0,0,0,0));p.update_preview();self.assertTrue(p.preview_mask&(1<<5))
            p.stop_preview();self.assertTrue(w.alive);self.assertFalse(w.preview.enabled)
    def test_keyboard_events_in_xbox_history_and_cleanup_on_off(self):
        w=self.worker();p=self.panel
        with patch.object(p.frame,'winfo_viewable',return_value=True),patch.object(p.device_preview,'start') as device,patch.object(p.keyboard_preview,'start') as keys,patch.object(p.keyboard_preview,'stop') as stop:
            p.toggle_preview();keys.call_args.args[2]('CTRL');keys.call_args.args[2]('A');p.update_preview()
            self.assertIn('CTRL',[name for stamp,name in p.recent_inputs]);self.assertIn('A',[name for stamp,name in p.recent_inputs])
            device.assert_not_called();w.alive=False;w.preview.finish();p.update_preview();stop.assert_called()
            self.assertEqual(p.preview_mode,'device');self.assertFalse(p.recent_inputs)
    def test_both_modes_require_audio_off_and_reenable_after_stop(self):
        w=self.worker();p=self.panel
        for alive in (True,False):
            w.alive=alive;self.app.engine=object();p.update_availability(True)
            self.assertEqual(str(p.preview_button.cget('state')),'disabled');self.assertIn('오디오햅틱을 정지',p.preview_hint.cget('text'))
            self.app.engine=None;p.update_availability(True)
            self.assertEqual(str(p.preview_button.cget('state')),'normal')
    def test_audio_start_stops_xbox_preview_and_keyboard_observer(self):
        w=self.worker();p=self.panel
        with patch.object(p.frame,'winfo_viewable',return_value=True),patch.object(p.keyboard_preview,'start'),patch.object(p.keyboard_preview,'stop') as stop:
            p.toggle_preview();self.app.engine=object();p.update_preview()
            self.assertIsNone(p.preview_timer);self.assertFalse(w.preview.enabled);stop.assert_called()
    def test_keyboard_observer_failure_does_not_stop_xbox(self):
        w=self.worker();p=self.panel
        with patch.object(p.frame,'winfo_viewable',return_value=True),patch.object(p.keyboard_preview,'start',side_effect=RuntimeError('missing keyboard')):
            p.toggle_preview();self.assertTrue(w.preview.enabled);self.assertTrue(w.alive);self.assertIn('missing keyboard',p.keyboard_notice)
    def test_stop_xbox_ends_preview_and_returns_to_device_mode(self):
        w=self.worker();p=self.panel
        with patch.object(p.frame,'winfo_viewable',return_value=True):
            p.toggle_preview();w.alive=False;w.phase='idle';w.preview.finish();p.update_preview()
        self.assertEqual(p.preview_mode,'device');self.assertIsNone(p.preview_timer);self.assertEqual(p.preview_mask,0)

if __name__=='__main__':unittest.main()
