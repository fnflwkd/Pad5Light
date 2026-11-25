import copy,threading,unittest
from unittest.mock import Mock,patch
from xbox_input import fresh_input,XboxInput
import test_device_settings as fixtures
from device_settings import save_current
from common_remap import CommonRemap

class ModeTests(unittest.TestCase):
    def test_failed_nonblocking_entry_never_reads(self):
        d=Mock();d.set_nonblocking.return_value=-1
        with self.assertRaisesRegex(OSError,'입력 모드'):fresh_input(d,threading.Event())
        d.read.assert_not_called()
    def test_read_and_restore_failures_both_preserved(self):
        d=Mock();d.set_nonblocking.side_effect=[0,-1];d.read.side_effect=OSError('read disconnected')
        with self.assertRaisesRegex(RuntimeError,'read disconnected.*복원 실패'):fresh_input(d,threading.Event())
    def test_restore_failure_prevents_forwarding(self):
        d=Mock();d.set_nonblocking.side_effect=[0,-1];d.read.return_value=[]
        with self.assertRaises(OSError):fresh_input(d,threading.Event())
        self.assertEqual(d.read.call_count,1)
    def test_cancel_still_reports_failed_restore(self):
        cancel=threading.Event();d=Mock();d.set_nonblocking.side_effect=[0,-1]
        def read(*args):cancel.set();return []
        d.read.side_effect=read
        with self.assertRaises(OSError):fresh_input(d,cancel)
    def test_worker_initial_mode_failure_closes_device(self):
        from test_xbox import FakeDevice,until
        d=FakeDevice();d.set_nonblocking=lambda value:-1;backend=Mock();w=XboxInput()
        w.start(b'fake',device_factory=lambda:d,backend_factory=backend);until(lambda:not w.alive)
        self.assertTrue(d.closed);backend.assert_not_called();self.assertIn('입력 모드',w.run_error)

class SaveGuardTests(unittest.TestCase):
    setUp=fixtures.DeviceSettingsTests.setUp
    def test_profile_switch_after_field_check_blocks_ram_write(self):
        def progress(text):
            if '화면 설정 적용 중:' in text:
                self.d.active=2;self.d.live=copy.deepcopy(self.d.profiles[2])
        with self.assertRaises(RuntimeError):save_current(self.c,self.expected,self.temp.name,progress=progress,changes={'idle_minutes':30})
        self.assertFalse(self.d.writes());self.assertFalse(self.d.saved)
    def test_profile_switch_during_current_snapshot_stops_before_backup(self):
        body=CommonRemap.body
        def read(reader,index,**kwargs):
            result=body(reader,index,**kwargs)
            if index is None:self.d.active=2;self.d.live=copy.deepcopy(self.d.profiles[2])
            return result
        with patch.object(CommonRemap,'body',read):
            with self.assertRaises(RuntimeError):save_current(self.c,self.expected,self.temp.name)
        self.assertFalse(self.d.writes());self.assertFalse(self.d.saved)
    def test_no_consecutive_duplicate_progress(self):
        logs=[];save_current(self.c,self.expected,self.temp.name,progress=logs.append,changes={'idle_minutes':30})
        self.assertTrue(all(a!=b for a,b in zip(logs,logs[1:])))
        self.assertTrue(logs[-1].startswith('전체 100%'))

if __name__=='__main__':unittest.main()
