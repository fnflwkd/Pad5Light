"""Gated live Bridge timing/monitor ownership tests; fake OS APIs only."""
import threading
import unittest

from bridge_live_output import BridgeLiveOutputAdapter
from bridge_live_self_test import SyntheticBridgeDevice
from bridge_pipeline import BridgePcmBlock


class BridgeRuntimeQualityTests(unittest.TestCase):
    def setUp(self):
        self.fixture=SyntheticBridgeDevice()
        self.transport=self.fixture.transport(monitor_interval=.002,monitor_join_timeout=.02)
        self.adapter=BridgeLiveOutputAdapter(self.transport,input_timeout=.25,clock=self.fixture.clock)
        self.releases=[]
        self.workers=[]
        self.block=BridgePcmBlock(bytes(8*48),48)

    def tearDown(self):
        for event in self.releases:event.set()
        for worker in self.workers:worker.join(3)
        self.fixture.fail_render_close=self.fixture.fail_control_close=False
        self.adapter.close();self.adapter.close()
        self.transport.close()

    def start(self):
        token=self.adapter.start(self.adapter.revalidate())
        self.assertIsNotNone(token,self.adapter.snapshot())
        return token

    def gate(self):
        entered,release=threading.Event(),threading.Event()
        self.releases.append(release)
        def block():
            entered.set()
            if not release.wait(4):raise TimeoutError('Synthetic OS observation gate')
        return entered,release,block

    def worker(self,fn):
        thread=threading.Thread(target=fn)
        self.workers.append(thread);thread.start()
        return thread

    def test_slow_monitor_never_blocks_pcm_and_stale_cache_blocks_further_output(self):
        token=self.start()
        entered,release,block=self.gate()
        self.fixture.control_read_hook=block
        self.assertTrue(entered.wait(2))
        sent=threading.Event();results=[]
        self.worker(lambda:(results.append(self.adapter.submit(token,self.block,captured_at=self.fixture.clock())),sent.set()))
        self.assertTrue(sent.wait(1),'PCM worker blocked on a periodic USB read')
        self.assertEqual(results,[True])
        self.assertEqual(len(self.fixture.writes),1)
        self.fixture.clock.advance(.251)
        self.assertFalse(self.adapter.submit(token,self.block,captured_at=self.fixture.clock()))
        self.assertEqual(len(self.fixture.writes),1)
        self.assertTrue(self.transport.snapshot().cleanup_pending)
        self.assertTrue(self.fixture.reports[0].opened)
        self.assertIn('stream_close',self.fixture.events)
        self.assertNotIn('control_close',self.fixture.events)
        # First close reports the failed internal cleanup; it does not retry.
        self.assertFalse(self.adapter.close())
        release.set()
        self.transport._monitor.join(2)
        self.assertTrue(self.adapter.close())
        self.assertFalse(self.fixture.reports[0].opened)

    def test_pcm_expired_while_waiting_for_render_lock_is_not_written(self):
        token=self.start()
        entered=threading.Event();results=[]
        original=self.transport.write
        def write(pcm,**kwargs):
            entered.set()
            return original(pcm,**kwargs)
        self.transport.write=write
        with self.transport.renderer._operation:
            self.worker(lambda:results.append(self.adapter.submit(token,self.block,captured_at=self.fixture.clock())))
            self.assertTrue(entered.wait(1))
            self.fixture.clock.advance(.251)
            # CoreAudio refresh owns no stream lock and keeps only binding
            # freshness current; original PCM capture age must still expire.
            self.assertTrue(self.transport._monitor_once())
        self.workers[-1].join(2)
        self.assertEqual(results,[False])
        self.assertEqual(self.fixture.writes,[])
        self.assertEqual(self.adapter.snapshot().reason,'stale_input')

    def test_cancel_while_waiting_for_render_lock_prevents_late_io(self):
        token=self.start()
        entered=threading.Event();results=[]
        original=self.transport.write
        def write(pcm,**kwargs):
            entered.set()
            return original(pcm,**kwargs)
        self.transport.write=write
        with self.transport.renderer._operation:
            self.worker(lambda:results.append(self.adapter.submit(token,self.block,captured_at=self.fixture.clock())))
            self.assertTrue(entered.wait(1))
            self.adapter.request_stop()
        self.workers[-1].join(2)
        self.assertEqual(results,[False])
        self.assertEqual(self.fixture.writes,[])
        self.assertTrue(self.adapter.close())

    def test_monitor_start_failure_has_no_unjoinable_owner_and_cleans_partial_open(self):
        class FailedThread:
            def __init__(self,**kwargs):pass
            def start(self):raise RuntimeError('Synthetic monitor launch failed')
        transport=self.fixture.transport(thread_factory=FailedThread)
        engine=self.fixture.engine(transport)
        settings=self.fixture.settings()
        try:
            request=engine.prepare(settings['capture'],settings['controls'],settings['studio'])
            self.assertIsNone(engine.start(request))
            self.assertIsNone(transport._monitor)
            self.assertTrue(engine.close())
            self.assertTrue(transport.snapshot().host_closed)
            self.assertEqual(self.fixture.writes,[])
            self.assertFalse(self.fixture.reports[0].opened)
        finally:engine.close()


if __name__=='__main__':unittest.main()
