import unittest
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

if __name__=='__main__':unittest.main()
