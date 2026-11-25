import unittest
from unittest.mock import Mock,patch
from xbox_rumble import Rumble,packet,confirm_studio
from xbox_backend import XboxBackend,SUCCESS
from xbox_input import XboxInput
from test_xbox import FakeDevice,FakeBackend,until

class RumbleTests(unittest.TestCase):
    def test_only_motor_fields_are_enabled(self):
        p=packet(123,45)
        self.assertEqual(len(p),48);self.assertEqual(p[:5],bytes([2,3,0,45,123]))
        self.assertEqual(p[5:],bytes(43))
        self.assertEqual(packet(0,0),bytes([2])+bytes(47))
    def test_invalid_motor_range_rejected(self):
        for pair in ((-1,0),(0,256),(True,0),(0,1.5)):
            with self.assertRaises(ValueError):packet(*pair)
    def test_callback_does_no_io_and_keeps_pulse_edges(self):
        r=Rumble();d=FakeDevice();r.receive(200,0);r.receive(0,0)
        self.assertEqual(d.writes,[])
        r.pump(d,1)
        self.assertEqual(d.writes,[packet(200,0),packet(0,0)])
    def test_active_heartbeat_but_silence_is_idle(self):
        r=Rumble();d=FakeDevice();r.pump(d,0);self.assertFalse(d.writes)
        r.receive(100,200);r.pump(d,1);r.pump(d,1.05);self.assertEqual(len(d.writes),1)
        r.pump(d,1.101);self.assertEqual(len(d.writes),2)
        r.receive(0,0);r.pump(d,1.15);r.pump(d,20);self.assertEqual(len(d.writes),3)
    def test_pause_stops_and_resumes_only_latest_feedback(self):
        r=Rumble();d=FakeDevice();r.receive(1,2);r.pump(d,1)
        r.receive(3,4);r.pump(d,2,paused=True);r.receive(5,6)
        r.pump(d,3);self.assertEqual(d.writes,[packet(1,2),packet(0,0),packet(5,6)])
        r.receive(7,8);r.pump(d,4);self.assertEqual(d.writes[-1],packet(7,8))
    def test_overflow_is_bounded_and_fails_closed(self):
        r=Rumble();d=FakeDevice()
        for n in range(10000):r.receive(n%256,1)
        self.assertLessEqual(len(r.pending),128)
        with self.assertRaises(RuntimeError):r.pump(d,1)
        self.assertFalse(d.writes)
    def test_stop_zero_and_callback_after_stop_ignored(self):
        r=Rumble();d=FakeDevice();r.receive(255,255);r.pump(d,1);r.close(d)
        r.receive(255,255);self.assertFalse(r.pending);self.assertEqual(d.writes[-1],packet(0,0))
    def test_short_write_is_error_and_shutdown_attempts_zero(self):
        r=Rumble();d=Mock();d.write.return_value=1;r.receive(30,40)
        with self.assertRaises(OSError):r.pump(d,1)
        d.write.return_value=48;r.close(d);d.write.assert_called_with(packet(0,0))
    def test_version_guard_rejects_non_studio_and_old_protocol(self):
        for version in ('DualSense','1.41.0','2.0.0',''):
            with patch('studio_slots.StudioClient') as client:
                client.return_value.firmware.return_value=version
                with self.assertRaises(RuntimeError):confirm_studio(object())
        with patch('studio_slots.StudioClient') as client:
            client.return_value.firmware.return_value='1.42.0'
            self.assertEqual(confirm_studio(object()),'1.42.0')

class LifetimeTests(unittest.TestCase):
    def test_native_callback_kept_alive_and_unregistered_before_removal(self):
        dll=Mock();dll.vigem_alloc.return_value=1;dll.vigem_target_x360_alloc.return_value=2
        for name in ('vigem_connect','vigem_target_add','vigem_target_remove','vigem_target_x360_update','vigem_target_x360_register_notification'):
            getattr(dll,name).return_value=SUCCESS
        with patch('xbox_backend.library',return_value=dll):b=XboxBackend()
        receive=Mock();b.set_feedback(receive)
        b.callback(None,None,123,45,0,None);receive.assert_called_once_with(123,45)
        b.close();self.assertIsNone(b.callback)
        calls=[call[0] for call in dll.mock_calls]
        self.assertLess(calls.index('ds5light_x360_stop'),calls.index('vigem_target_remove'))
        dll.vigem_target_free.assert_called_once_with(2);dll.vigem_free.assert_called_once_with(1)
    def test_worker_forwards_and_releases_without_touching_audio(self):
        w=XboxInput();d=FakeDevice();b=FakeBackend()
        try:
            w.start(b'fake',lambda:d,lambda:b);until(lambda:hasattr(b,'receive'))
            b.receive(150,70);until(lambda:bool(d.writes))
            self.assertEqual(d.writes[0],packet(150,70))
        finally:w.stop()
        self.assertEqual(d.writes[-1],packet(0,0));self.assertTrue(d.closed);self.assertTrue(b.closed)
    def test_worker_preserves_uncertain_stop_warning(self):
        w=XboxInput();d=FakeDevice();b=FakeBackend()
        w.start(b'fake',lambda:d,lambda:b);until(lambda:hasattr(b,'receive'))
        d.write=Mock(side_effect=OSError('lost'));b.receive(30,40)
        until(lambda:not w.alive);w.stop()
        self.assertIn('진동 정지 전송 미확인',w.status);self.assertTrue(d.closed);self.assertTrue(b.closed)

if __name__=='__main__':unittest.main()
