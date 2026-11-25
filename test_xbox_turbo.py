import unittest
from xbox_turbo import Turbo,TARGETS
from xbox_input import XboxInput,NEUTRAL
from test_xbox import FakeDevice,FakeBackend,packet,until

class TurboTests(unittest.TestCase):
 def test_disabled_passthrough(self):
  t=Turbo();state=(0xffff,47,125,10,20,-30,40);self.assertIs(t.apply(state,0),state)
 def test_hold_repeat_release_and_repress(self):
  t=Turbo();t.configure({0},10);s=(0x1200,0,0,1,2,3,4)
  self.assertEqual(t.apply(s,0),s)
  self.assertEqual(t.apply(s,.075),(0x200,0,0,1,2,3,4))
  self.assertEqual(t.apply(s,.125),s)
  self.assertEqual(t.apply(NEUTRAL,.14),NEUTRAL)
  self.assertEqual(t.apply(s,.175),s)
 def test_independent_press_phase_and_triggers(self):
  t=Turbo();t.configure({0,1,6},10)
  t.apply((0x1000,0,0,0,0,0,0),0)
  self.assertEqual(t.apply((0x3000,73,91,1,2,3,4),.075),(0x2000,73,91,1,2,3,4))
  self.assertEqual(t.apply((0x3000,73,91,1,2,3,4),.13),(0x1000,0,91,1,2,3,4))
 def test_reconfigure_and_reset(self):
  t=Turbo();t.configure({0},10);s=(0x1000,0,0,0,0,0,0);t.apply(s,0)
  self.assertEqual(t.apply(s,.075),NEUTRAL)
  t.reset();self.assertEqual(t.apply(s,.075),s)
  t.configure([],10);self.assertEqual(t.apply(s,.08),s)
 def test_reject_bad_settings(self):
  t=Turbo()
  for targets,rate in (({-1},10),({len(TARGETS)},10),({True},10),({0},0),({0},10.0)):
   with self.assertRaises(ValueError):t.configure(targets,rate)
 def test_worker_repeat_pause_release_stop(self):
  w=XboxInput();w.turbo.configure({0},20);d=FakeDevice(packet(0x20));b=FakeBackend()
  try:
   w.start(b'fake',lambda:d,lambda:b)
   until(lambda:len(b.states)>=3)
   self.assertEqual([s[0] for s in b.states[:3]],[0x1000,0,0x1000])
   w.paused.set();until(lambda:b.states[-1]==NEUTRAL)
   d.raw=packet();w.paused.clear();until(lambda:d.reads>35)
   self.assertEqual(b.states[-1],NEUTRAL)
  finally:w.stop()
  self.assertFalse(w.alive);self.assertEqual(b.states[-1],NEUTRAL)
 def test_disconnect_while_turbo_held(self):
  w=XboxInput();w.turbo.configure({0},10);d=FakeDevice(packet(0x20));b=FakeBackend()
  w.start(b'fake',lambda:d,lambda:b);until(lambda:bool(b.states))
  def disconnected(*args):raise OSError('disconnected')
  d.read=disconnected;until(lambda:not w.alive)
  self.assertTrue(b.closed);self.assertEqual(b.states[-1],NEUTRAL)

if __name__=='__main__':unittest.main()
