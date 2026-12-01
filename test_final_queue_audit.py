import unittest,threading
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from xbox_settings_job import DeviceJobs,run
from xbox_input import XboxInput,NEUTRAL
from test_xbox import FakeDevice,FakeBackend,packet,until

class QueueAuditTests(unittest.TestCase):
    def test_wrong_target_rejected_before_queue_or_lease_work(self):
        jobs=DeviceJobs();w=NS(alive=True,phase='running',path=b'active',stop_event=threading.Event(),settings_jobs=jobs)
        app=NS(closing=False,xbox=NS(worker=w));fn=Mock()
        with patch.object(jobs,'submit') as submit:
            with self.assertRaisesRegex(RuntimeError,'대상 장치'):run(app,fn,path=b'other')
            submit.assert_not_called();fn.assert_not_called()
        self.assertFalse(w.stop_event.is_set())
    def test_target_changed_while_queued_still_rejected(self):
        jobs=DeviceJobs();w=NS(alive=True,phase='running',path=b'active',stop_event=threading.Event(),settings_jobs=jobs)
        app=NS(closing=False,xbox=NS(worker=w));fn=Mock()
        def dispatch(worker,checked,**kwargs):
            worker.path=b'other';return checked()
        with patch.object(jobs,'submit',side_effect=dispatch):
            with self.assertRaisesRegex(RuntimeError,'대상 장치'):run(app,fn,path=b'active')
        fn.assert_not_called()
    def test_repeated_worker_start_query_stop_has_no_pending_jobs_or_input(self):
        w=XboxInput();app=NS(closing=False,xbox=NS(worker=w))
        for cycle in range(10):
            with self.subTest(cycle=cycle):
                d=FakeDevice(packet(0x20));b=FakeBackend()
                try:
                    w.start(b'fake',lambda:d,lambda:b);until(lambda:w.updates>0)
                    self.assertEqual(run(app,lambda:cycle,path=b'fake',readonly=True),cycle)
                    self.assertEqual(run(app,lambda:cycle+1,path=b'fake'),cycle+1)
                finally:
                    w.stop()
                    if w.thread:w.thread.join(3)
                self.assertFalse(w.alive);self.assertTrue(w.settings_jobs.queue.empty())
                self.assertTrue(b.closed);self.assertEqual(b.states[-1],NEUTRAL)

if __name__=='__main__':unittest.main()
