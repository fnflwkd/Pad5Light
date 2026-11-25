import threading,unittest
from unittest.mock import Mock,patch
from studio_slots import StudioClient,SnapshotChanged
from runtime_guard import RuntimeGuard

class UpstreamReviewTests(unittest.TestCase):
 def test_profile_race_retains_validated_ah_evidence(self):
  c=StudioClient(Mock())
  with patch.object(c,'profile',side_effect=[{'index':0},{'index':1}]),patch.object(c,'ah',return_value=0):
   with self.assertRaises(SnapshotChanged) as ctx:c.snapshot()
  self.assertEqual(ctx.exception.ah,0)
 def guard(self):
  g=RuntimeGuard(threading.Event());g.connection='confirmed';g.last_ah=1;g.ah=1
  return g
 def test_off_during_profile_race_blocks_previous_on(self):
  g=self.guard()
  with patch.object(g,'resolve',return_value={'path':b'a'}),patch('runtime_guard.run_device',side_effect=SnapshotChanged(0)):
   with self.assertRaises(SnapshotChanged):g.refresh()
  self.assertFalse(g.allow_output());self.assertEqual(g.last_ah,0)
 def test_raced_on_cannot_clear_previous_off(self):
  g=self.guard();g.last_ah=0
  with patch.object(g,'resolve',return_value={'path':b'a'}),patch('runtime_guard.run_device',side_effect=SnapshotChanged(1)):
   with self.assertRaises(SnapshotChanged):g.refresh()
  self.assertFalse(g.allow_output())
 def test_consistent_refresh_can_resume_after_off(self):
  g=self.guard();g.last_ah=0
  with patch.object(g,'resolve',return_value={'path':b'a'}),patch('runtime_guard.run_device',return_value={'profile':{'index':1},'ah':1}):g.refresh()
  self.assertTrue(g.allow_output())
if __name__=='__main__':unittest.main()
