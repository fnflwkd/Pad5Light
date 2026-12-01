import unittest,time
from unittest.mock import Mock,patch
from xbox_swipe import Swipe
from xbox_source_remap import Plan
from xbox_turbo import Turbo
from xbox_input import XboxInput,NEUTRAL
from test_xbox_toggle import touch,ZERO
from test_xbox import FakeDevice,FakeBackend,packet,until

class TouchReleaseTests(unittest.TestCase):
    def test_invalid_lift_coordinates_use_last_down_point(self):
        s=Swipe();s.update(touch(),0);s.update(touch(True),.1);s.update(touch(True,y=200),.2)
        self.assertEqual(s.update(touch(False,x=4095,y=4095),.25),(16,))
    def test_second_contact_on_release_cannot_be_single_swipe(self):
        s=Swipe();s.update(touch(),0);s.update(touch(True),.1);s.update(touch(True,y=200),.2)
        self.assertEqual(s.update(touch(False,second=True),.25),(24,))
    def test_swipe_toggle_can_stop_with_invalid_lift_coordinates(self):
        p=Plan({}, {16:0});t=Turbo();t.configure_modes([],[16],10)
        p.process(ZERO,t,0,(False,False),touch())
        for begin in (.1,.4):
            p.process(ZERO,t,begin,(False,False),touch(True))
            p.process(ZERO,t,begin+.1,(False,False),touch(True,y=200))
            result=p.process(ZERO,t,begin+.15,(False,False),touch(False,x=4095,y=4095))
        self.assertEqual(result,ZERO);self.assertFalse(t.latched)
    def test_unmapped_trigger_toggle_ignores_analog_noise(self):
        p=Plan({});t=Turbo();t.configure_modes([],[6],10)
        p.process(ZERO,t,0,(False,False))
        noise=(0,2,0,0,0,0,0)
        self.assertEqual(p.process(noise,t,.1,(False,False)),ZERO)
        pressed=(0,93,0,0,0,0,0)
        self.assertEqual(p.process(pressed,t,.2,(True,False)),pressed)
        self.assertEqual(p.process(noise,t,.3,(False,False)),pressed)
        self.assertEqual(p.process(pressed,t,.4,(True,False)),ZERO)

class WorkerGapTests(unittest.TestCase):
    def test_resume_waits_for_fresh_input_and_reset_is_not_repeated(self):
        d=FakeDevice(packet(0x20));b=FakeBackend();w=XboxInput();plan=Plan({})
        session=Mock(reason='');session.begin.return_value=plan
        with patch('hid.device',return_value=d),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_input.confirm_studio'),patch('xbox_remap_session.Session',return_value=session),patch.object(plan,'reset',wraps=plan.reset) as reset:
            try:
                w.start(b'fake',backend_factory=lambda:b);until(lambda:w.updates>0)
                w.paused.set();until(lambda:b.states[-1]==NEUTRAL);time.sleep(.025)
                self.assertEqual(reset.call_count,1)
                def silence(*args):time.sleep(.003);return []
                d.read=silence;time.sleep(.02);mark=len(b.states);w.paused.clear();time.sleep(.06)
                self.assertTrue(all(state==NEUTRAL for state in b.states[mark:]))
                self.assertEqual(b.states[-1],NEUTRAL)
            finally:
                w.stop()
                if w.thread:w.thread.join(2)
        session.close.assert_called_once();self.assertFalse(w.alive)
    def test_silent_disconnect_releases_latch_and_restores(self):
        d=FakeDevice(touch());b=FakeBackend();w=XboxInput();session=Mock(reason='');session.begin.return_value=Plan({})
        w.turbo.configure_modes([],[0],10)
        with patch('hid.device',return_value=d),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_input.confirm_studio'),patch('xbox_remap_session.Session',return_value=session):
            try:
                w.start(b'fake',backend_factory=lambda:b);until(lambda:w.updates>0)
                d.raw=packet(0x20);until(lambda:bool(w.turbo.latched));d.raw=touch();time.sleep(.02)
                def silence(*args):time.sleep(.003);return []
                d.read=silence;until(lambda:not w.alive)
            finally:
                w.stop()
                if w.thread:w.thread.join(2)
        self.assertFalse(w.turbo.latched);self.assertEqual(b.states[-1],NEUTRAL)
        self.assertIn('입력이 끊겨',w.run_error);session.close.assert_called_once()
        self.assertTrue(w.input_lost)

class StartupRollbackTests(unittest.TestCase):
    def test_cancel_during_remap_setup_restores_without_creating_target(self):
        d=FakeDevice(touch());w=XboxInput();session=Mock(reason='');backend=Mock()
        def begin():w.stop_event.set();return Plan({})
        session.begin.side_effect=begin
        with patch('hid.device',return_value=d),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_input.confirm_studio'),patch('xbox_remap_session.Session',return_value=session):
            w.start(b'fake',backend_factory=backend);until(lambda:not w.alive)
        backend.assert_not_called();session.close.assert_called_once();self.assertFalse(w.source_active);self.assertFalse(w.turbo.latched)
    def test_target_creation_and_remap_restore_failure_still_unhides(self):
        d=FakeDevice(touch());w=XboxInput();w.use_hidhide=True
        session=Mock(reason='');session.begin.return_value=Plan({});session.close.side_effect=OSError('restore disconnected');hide=Mock()
        with patch('hid.device',return_value=d),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_input.confirm_studio'),patch('xbox_remap_session.Session',return_value=session),patch('hidhide.preflight',return_value=[]),patch('hidhide.prepare_access'),patch('hidhide.Session',return_value=hide),patch('hidhide.recover') as access:
            w.start(b'fake',backend_factory=Mock(side_effect=RuntimeError('target failed')));until(lambda:not w.alive)
            hide.close.assert_called_once();access.assert_called_once()
        self.assertEqual(w.run_error,'target failed');self.assertIn('restore disconnected',w.cleanup_error)
        self.assertEqual(w.mode_label,'복구 필요');self.assertFalse(w.source_active)
