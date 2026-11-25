import unittest
from unittest.mock import Mock,patch
import test_xbox_live_settings as jobs
import test_xbox_source_remap as sources
from test_xbox import packet,until
from xbox_source_remap import compile_plan
from remapping import make_record
from xbox_input import NEUTRAL

class ClickLifecycleTests(unittest.TestCase):
    start_worker=jobs.JobTests.start_worker
    def start_latched(self):
        snapshot=sources.SourceTests.snapshot(self,[make_record(1<<17,'○')])
        session=Mock(reason='');session.begin.side_effect=lambda:compile_plan(snapshot)
        w,d,b=self.start_worker(session)
        d.raw=packet();w.turbo.configure_modes(set(),{24},10)
        n=d.reads;until(lambda:d.reads>n+3)
        raw=bytearray(packet());raw[10]=2;d.raw=bytes(raw)
        until(lambda:b.states[-1][0]==0x2000)
        d.raw=packet();n=d.reads;until(lambda:d.reads>n+3)
        self.assertEqual(b.states[-1][0],0x2000)
        return w,d,b,session
    def test_off_clears_latch_and_restores(self):
        w,d,b,s=self.start_latched();w.stop();until(lambda:not w.alive)
        self.assertEqual(b.states[-1],NEUTRAL);self.assertFalse(w.turbo.latched)
        s.close.assert_called_once();self.assertTrue(b.closed);self.assertTrue(d.closed)
    def test_lost_input_clears_latch_and_restores(self):
        w,d,b,s=self.start_latched();d.raw=[];until(lambda:not w.alive)
        self.assertEqual(b.states[-1],NEUTRAL);self.assertFalse(w.turbo.latched)
        s.close.assert_called_once();self.assertIsNotNone(w.run_error)
    def test_pause_resume_does_not_reintroduce_latch(self):
        w,d,b,s=self.start_latched();w.paused.set();until(lambda:b.states[-1]==NEUTRAL)
        self.assertFalse(w.turbo.latched);w.paused.clear()
        n=d.reads;until(lambda:d.reads>n+5);self.assertEqual(b.states[-1],NEUTRAL)
    def test_settings_clear_latch_and_restore_failure_is_visible(self):
        w,d,b,s=self.start_latched()
        w.settings_jobs.submit(w,lambda:None)
        self.assertFalse(w.turbo.latched)
        n=d.reads;until(lambda:d.reads>n+3);self.assertEqual(b.states[-1],NEUTRAL)
        s.close.side_effect=RuntimeError('restore unavailable');w.stop();until(lambda:not w.alive)
        self.assertIn('restore unavailable',w.cleanup_error);self.assertEqual(b.states[-1],NEUTRAL)

if __name__=='__main__':unittest.main()
