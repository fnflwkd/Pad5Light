import unittest
from xbox_turbo import Turbo
from xbox_source_remap import Plan,INDEX,compile_plan
from xbox_swipe import Swipe
from remapping import Snapshot,EMPTY,make_swipe

def touch(down=False,x=500,y=500,second=False,ident=1,click=False):
    raw=bytearray(64);raw[0]=1;raw[1:5]=bytes([128]*4);raw[8]=8
    raw[10]=2 if click else 0
    for offset,active in ((33,down),(37,second)):
        raw[offset:offset+4]=bytes([ident if active else 128|ident,x&255,((x>>8)&15)|((y&15)<<4),y>>4])
    return bytes(raw)
ZERO=(0,)*7
A=(0x1000,0,0,0,0,0,0)

class ToggleTests(unittest.TestCase):
    def test_press_release_repeat_press(self):
        t=Turbo();t.configure_modes([],[0],10);t.apply(ZERO,0)
        self.assertEqual(t.apply(A,.01),A)
        self.assertEqual(t.apply(A,.02),A)
        self.assertEqual(t.apply(ZERO,.03),A)
        self.assertEqual(t.apply(A,.04),ZERO)
        self.assertEqual(t.apply(A,.05),ZERO)
        self.assertEqual(t.apply(ZERO,.06),ZERO)
    def test_toggle_turbo_and_other_source_merge(self):
        t=Turbo();t.configure_modes([2],[2],10);p=Plan({2:(0,False)})
        p.process(ZERO,t,0,(False,False))
        self.assertEqual(p.process((0x4000,0,0,0,0,0,0),t,.01,(False,False)),A)
        self.assertEqual(p.process(ZERO,t,.085,(False,False)),ZERO)
        self.assertEqual(p.process(A,t,.085,(False,False)),A)
        self.assertEqual(p.process(ZERO,t,.135,(False,False)),A)
    def test_held_on_config_change_does_not_latch(self):
        t=Turbo();t.configure_modes([],[0],10)
        self.assertEqual(t.apply(A,0),ZERO)
        self.assertEqual(t.apply(ZERO,.1),ZERO)
        self.assertEqual(t.apply(A,.2),A)
        t.configure_modes([0],[0],20)
        self.assertEqual(t.apply(A,.3),ZERO)
        t.reset();self.assertEqual(t.apply(ZERO,.4),ZERO)
    def test_trigger_latch_keeps_initial_travel(self):
        t=Turbo();t.configure_modes([],[6],10);p=Plan({6:(7,False)})
        p.process(ZERO,t,0,(False,False))
        self.assertEqual(p.process((0,81,0,0,0,0,0),t,.1,(True,False))[2],81)
        self.assertEqual(p.process(ZERO,t,.2,(False,False))[2],81)
        self.assertEqual(p.process((0,81,0,0,0,0,0),t,.3,(True,False)),ZERO)

class SwipeTests(unittest.TestCase):
    def test_eight_directions(self):
        for right in (False,True):
            for direction,(dx,dy) in enumerate(((0,-250),(0,250),(-350,0),(350,0))):
                s=Swipe();x=1200 if right else 500
                s.update(touch(),0);s.update(touch(True,x,500),.1);s.update(touch(True,x+dx,500+dy),.2)
                self.assertEqual(s.update(touch(False,x,500),.25),(16+direction+(4 if right else 0),))
                self.assertEqual(s.update(touch(),.26),())
    def test_two_fingers_not_single_finger_event(self):
        s=Swipe();s.update(touch(),0);s.update(touch(True),.1);s.update(touch(True,y=200,second=True),.2)
        self.assertEqual(s.update(touch(),.25),(24,))
    def test_bad_gestures_click_and_contact_change(self):
        for end,release in ((touch(True,y=490),.2),(touch(True,y=200),1.0),(touch(True,y=200,ident=2),.2),(touch(True,y=200,click=True),.2)):
            s=Swipe();s.update(touch(),0);s.update(touch(True),.1);s.update(end,.15)
            self.assertEqual(s.update(touch(),release),())
    def test_initial_contact_and_truncated_input_do_not_toggle(self):
        s=Swipe();s.update(touch(True),0);s.update(touch(True,y=200),.1);self.assertEqual(s.update(touch(),.2),())
        s.update(touch(True),.3);s.update(touch(True,y=200),.4);s.update(b'bad',.45);self.assertEqual(s.update(touch(),.5),())
    def test_toggle_swipe_independent_from_original_button(self):
        p=Plan({}, {16:0});t=Turbo();t.configure_modes([16],[16],10)
        def step(raw,now,state=ZERO):return p.process(state,t,now,(False,False),raw)
        step(touch(),0);step(touch(True),.1);step(touch(True,y=200),.2)
        self.assertEqual(step(touch(),.25),A)
        self.assertEqual(step(None,.325),ZERO)
        self.assertEqual(step(None,.325,A),A)
        step(touch(True),.4);step(touch(True,y=200),.5)
        self.assertEqual(step(touch(),.55),ZERO)
        self.assertEqual(step(None,.7),ZERO)
    def test_regular_swipe_pulse_and_reset(self):
        p=Plan({}, {16:0});t=Turbo()
        p.process(ZERO,t,0,(False,False),touch());p.process(ZERO,t,.1,(False,False),touch(True));p.process(ZERO,t,.2,(False,False),touch(True,y=200))
        self.assertEqual(p.process(ZERO,t,.25,(False,False),touch()),A)
        self.assertEqual(p.process(ZERO,t,.34,(False,False)),ZERO)
        p.reset();t.reset();self.assertEqual(p.process(ZERO,t,.4,(False,False),touch()),ZERO)
    def test_compile_swipe_without_changing_record(self):
        record=make_swipe(0,False,False,'×')
        snapshot=Snapshot('1.42.0',{},0xfffffffe,0,(record,)+(EMPTY,)*31)
        plan=compile_plan(snapshot);self.assertEqual(plan.swipes,{16:0});self.assertEqual(snapshot.rows[0],record)

class TogglePanelTests(unittest.TestCase):
    from test_xbox_source_remap import PanelTests as Fixture
    setUp=Fixture.setUp
    def test_off_grey_for_both_modes(self):
        self.assertIn('disabled',self.panel.latch_toggle.state())
        self.panel.latched.set(True);self.panel.change_latch();self.assertFalse(self.worker.turbo.toggles)
    def test_swipe_turbo_enables_toggle_and_toggle_off_stops_both(self):
        self.worker.alive=True;self.worker.updates=1;self.worker.source_active=True
        self.worker.source_plan.swipes[16]=0;self.remap.gesture=128;self.panel.render()
        self.panel.enabled.set(True);self.panel.change()
        self.assertEqual(self.worker.turbo.config[0],frozenset({16}));self.assertEqual(self.worker.turbo.toggles,frozenset({16}))
        self.panel.latched.set(False);self.panel.change_latch()
        self.assertFalse(self.worker.turbo.config[0]);self.assertFalse(self.worker.turbo.toggles)
    def test_two_finger_has_no_toggle_control(self):
        self.worker.alive=True;self.worker.updates=1;self.worker.source_active=True
        self.worker.source_plan.swipes[24]=0;self.remap.gesture=136;self.panel.render()
        self.assertIn('disabled',self.panel.latch_toggle.state())

class ToggleWorkerTests(unittest.TestCase):
    def exercise(self,disconnect):
        import time
        from unittest.mock import Mock,patch
        from xbox_input import XboxInput,NEUTRAL
        from test_xbox import FakeDevice,FakeBackend,until
        device=FakeDevice(touch());backend=FakeBackend();worker=XboxInput()
        worker.turbo.configure_modes([16],[16],10)
        session=Mock(reason='');session.begin.return_value=Plan({}, {16:0})
        with patch('hid.device',return_value=device),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_input.confirm_studio'),patch('xbox_remap_session.Session',return_value=session):
            try:
                worker.start(b'fake',backend_factory=lambda:backend);until(lambda:worker.updates>0)
                device.raw=touch(True);time.sleep(.06);device.raw=touch(True,y=200);time.sleep(.02);device.raw=touch()
                until(lambda:any(s[0]==0x1000 for s in backend.states));self.assertIn(16,worker.turbo.latched)
                if disconnect:
                    device.read=Mock(side_effect=OSError('disconnected'));until(lambda:not worker.alive)
                else:
                    worker.paused.set();until(lambda:not worker.turbo.latched)
                    self.assertEqual(backend.states[-1],NEUTRAL)
                    worker.paused.clear();time.sleep(.02);self.assertFalse(worker.turbo.latched)
            finally:
                worker.stop()
                if worker.thread:worker.thread.join(2)
        self.assertFalse(worker.alive);self.assertFalse(worker.turbo.latched)
        self.assertEqual(backend.states[-1],NEUTRAL);session.close.assert_called_once()
    def test_swipe_toggle_pause_resume_stop(self):self.exercise(False)
    def test_swipe_toggle_disconnect(self):self.exercise(True)
