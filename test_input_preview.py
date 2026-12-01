import threading
import time
import unittest
from input_preview import InputPreview,button_mask

def report(hat=8,b1=0,b2=0):
    data=bytearray(64);data[0]=1;data[8]=hat;data[9]=b1;data[10]=b2
    return data

class PreviewTests(unittest.TestCase):
    def setUp(self):
        import gc
        gc.collect()  # Tk fixtures must be finalized on the main thread before worker tests.
    def test_buttons_and_diagonal_and_format(self):
        self.assertEqual(button_mask(report(1,0,4)),(1<<0)|(1<<3)|(1<<18))
        self.assertEqual(button_mask(report(0xf8,255,7)),((1<<19)-1)^15)
        self.assertEqual(button_mask(report()),0)
        for raw in (bytes(63),bytes(64),bytes(78)):
            with self.assertRaises(ValueError):button_mask(raw)
    def run_monitor(self,read):
        from unittest.mock import Mock
        dev=Mock();dev.read.side_effect=read
        monitor=InputPreview();self.addCleanup(monitor.stop)
        monitor.start(b'fake',lambda:dev)
        return monitor,dev
    def test_latest_report_release_and_no_writes(self):
        seen=threading.Event()
        data=[report(8,0,4),report(),[]]
        def read(n):
            if data:return data.pop(0)
            seen.set();return []
        m,d=self.run_monitor(read);self.assertTrue(seen.wait(1));m.stop()
        self.assertEqual(m.state[0],0);self.assertFalse(m.thread.is_alive())
        d.close.assert_called_once();d.send_feature_report.assert_not_called()
        self.assertEqual([name for _,name in m.events],['Mute'])
    def test_bad_report_and_queue_overflow_close(self):
        for value in (bytes(2),report()):
            def read(n,v=value):return v
            m,d=self.run_monitor(read);m.thread.join(1)
            self.assertFalse(m.thread.is_alive());self.assertEqual(m.state[0],0)
            self.assertFalse(m.input_lost)
            self.assertIn('큐' if len(value)==64 else '형식',m.state[1]);d.close.assert_called_once()
    def test_disconnect_clears_highlight(self):
        def read(n):raise OSError('disconnected')
        m,d=self.run_monitor(read);m.thread.join(1)
        self.assertEqual(m.state,(0,'disconnected'));d.close.assert_called_once()
        self.assertTrue(m.input_lost)


    def test_received_timestamp_survives_no_packet_and_resets_on_stop(self):
        seen=threading.Event();data=[report(),[]]
        def read(n):
            if data:return data.pop(0)
            seen.set();return []
        m,d=self.run_monitor(read)
        self.assertTrue(seen.wait(1))
        self.assertIsNotNone(m.last_received)
        received=m.last_received
        self.assertGreaterEqual(time.monotonic(),received)
        self.assertLess(time.monotonic()-received,1)
        m.stop();self.assertIsNone(m.last_received)
