import unittest
import threading
from dataclasses import replace
from unittest.mock import patch
from audio import Engine

class EngineLifecycleTests(unittest.TestCase):
    def test_unhandled_worker_failure_signals_completion(self):
        engine=Engine()
        with patch.object(engine,'_run',side_effect=RuntimeError('device failed')):
            engine._worker()
        self.assertTrue(engine.finished.is_set())
        self.assertIn('device failed',engine.status)
        self.assertEqual(engine.errors,1)

    def test_normal_worker_completion_signals_ui(self):
        engine=Engine()
        with patch.object(engine,'_run'):
            engine._worker()
        self.assertTrue(engine.finished.is_set())
        self.assertEqual(engine.errors,0)

    def test_empty_latency_stats_are_not_zero_measurements(self):
        stats=Engine().stats()
        self.assertEqual(stats['capture_queue_ms'],{})
        self.assertEqual(stats['output_write_ms'],{})
    def test_latest_control_request_wins_during_prepared_filter_publication(self):
        publishing=threading.Event();resume=threading.Event()
        class DelayedEngine(Engine):
            def __setattr__(self,name,value):
                if name=='controls' and threading.current_thread() is applying:
                    publishing.set()
                    resume.wait(2)
                super().__setattr__(name,value)

        applying=None
        engine=DelayedEngine();engine.filter_ready=object()
        latest=replace(engine.controls,bypass=True,strength=.33)
        applying=threading.Thread(target=engine.apply_prepared_controls,daemon=True)
        requesting=threading.Thread(target=engine.request_controls,args=(latest,),daemon=True)
        applying.start()
        try:
            self.assertTrue(publishing.wait(2));requesting.start()
            requesting.join(.05)
        finally:resume.set()
        applying.join(2);requesting.join(2)
        self.assertFalse(applying.is_alive());self.assertFalse(requesting.is_alive())
        self.assertIs(engine.controls,latest)

if __name__=='__main__':unittest.main()
