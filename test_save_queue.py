import re,threading,unittest
from unittest.mock import Mock,patch
from xbox_input import InputLost,fresh_input
from test_xbox import packet
import test_device_settings as fixtures
import test_task_progress as ui_fixtures
from device_settings import save_current
from common_remap import CommonRemap

class QueueTests(unittest.TestCase):
    def test_timeout_zero_only_used_in_nonblocking_mode(self):
        device=Mock();mode=[0];calls=[0]
        device.set_nonblocking.side_effect=lambda v:mode.__setitem__(0,v)
        def read(length,timeout):
            calls[0]+=1
            if timeout==0:
                self.assertEqual(mode[0],1)
                return packet(0x10) if calls[0]==1 else []
            self.assertEqual(mode[0],0);return packet(0x20)
        device.read.side_effect=read
        self.assertEqual(fresh_input(device,threading.Event()),packet(0x20));self.assertEqual(mode[0],0)
    def test_continuous_input_hits_count_bound_without_failure(self):
        device=Mock();device.read.side_effect=lambda *a:packet(0x20)
        with patch('xbox_input.time.monotonic',return_value=0):result=fresh_input(device,threading.Event())
        self.assertEqual(result,packet(0x20));self.assertEqual(device.read.call_count,512)
        device.set_nonblocking.assert_any_call(1);self.assertEqual(device.set_nonblocking.call_args.args,(0,))
    def test_time_bound_returns_latest_received_report(self):
        device=Mock();device.read.return_value=packet(0x10)
        with patch('xbox_input.time.monotonic',side_effect=[0,.01,.11]):result=fresh_input(device,threading.Event())
        self.assertEqual(result,packet(0x10));self.assertEqual(device.read.call_count,1)
    def test_read_error_restores_blocking(self):
        device=Mock();device.read.side_effect=OSError('disconnect')
        with self.assertRaises(OSError):fresh_input(device,threading.Event())
        self.assertEqual(device.set_nonblocking.call_args.args,(0,))
    def test_cancel_during_drain_restores_mode(self):
        cancel=threading.Event();device=Mock()
        def read(*args):cancel.set();return packet()
        device.read.side_effect=read
        self.assertIsNone(fresh_input(device,cancel));self.assertEqual(device.set_nonblocking.call_args.args,(0,))
    def test_empty_input_reports_disconnect_and_malformed_report_is_rejected(self):
        device=Mock();device.read.return_value=[]
        with self.assertRaises(InputLost):fresh_input(device,threading.Event())
        device.read.return_value=[1]
        with self.assertRaises(ValueError):fresh_input(device,threading.Event())

class SaveTests(unittest.TestCase):
    setUp=fixtures.DeviceSettingsTests.setUp
    def test_progress_monotonic_and_five_body_reads(self):
        calls=[];logs=[];body=CommonRemap.body
        def tracked(reader,index,**kwargs):calls.append(index);return body(reader,index,**kwargs)
        with patch.object(CommonRemap,'body',tracked):save_current(self.c,self.expected,self.temp.name,progress=logs.append,changes={'idle_minutes':30})
        self.assertEqual(calls,[0,None,0,None,0]);self.assertEqual(self.d.saved,[0])
        values=[int(re.match(r'전체 (\d+)%',line).group(1)) for line in logs]
        self.assertEqual(values,sorted(values));self.assertEqual(values[-1],100)
    def altered(self,field):
        body=CommonRemap.body;count=[0]
        def mutation(reader,index,**kwargs):
            result=body(reader,index,**kwargs);count[0]+=1
            if count[0]==3:self.d.live['fields'][field]=bytes([31])+bytes(7)
            return result
        with patch.object(CommonRemap,'body',mutation):
            with self.assertRaises(RuntimeError):save_current(self.c,self.expected,self.temp.name,changes={'idle_minutes':30})
        self.assertFalse(self.d.saved)
    def test_selected_external_change_not_overwritten(self):
        self.altered(6);self.assertFalse(self.d.writes())
    def test_unrelated_external_change_blocks_flash_save(self):self.altered(9)
    def test_corruption_never_reports_100_percent(self):
        self.d.corrupt_save=0;logs=[]
        with self.assertRaises(RuntimeError):save_current(self.c,self.expected,self.temp.name,progress=logs.append)
        self.assertFalse(any(line.startswith('전체 100%') for line in logs))

class ProgressTests(unittest.TestCase):
    setUp=ui_fixtures.ProgressTests.setUp
    def tearDown(self):
        import gc
        self.ui.close();self.ui.app=None;self.app=None;self.panel=None;gc.collect()
    def test_save_uses_determinate_progress_and_switches_back(self):
        from types import SimpleNamespace as NS
        self.panel.busy=True;self.panel.settings_dialog=NS(active=True,kind='save',progress_text='전체 54% · 4/7 화면 설정 적용')
        self.ui.update();self.assertEqual(str(self.ui.bar.cget('mode')),'determinate');self.assertEqual(float(self.ui.bar.cget('value')),54)
        self.panel.settings_dialog.progress_text='전체 80% · 7/7 저장 확인';self.ui.update();self.assertEqual(float(self.ui.bar.cget('value')),80)
        self.panel.settings_dialog.kind='read';self.panel.settings_dialog.progress_text='설정 읽기';self.ui.update();self.assertEqual(str(self.ui.bar.cget('mode')),'indeterminate')

class ContinuousWorkerTests(unittest.TestCase):
    def test_unsupported_swipe_and_busy_queue_still_start_and_stop(self):
        from xbox_input import XboxInput,NEUTRAL
        from test_xbox import FakeDevice,FakeBackend,until
        class Continuous(FakeDevice):
            def read(self,length,timeout):
                if timeout==0:
                    if self.nonblocking!=1:raise AssertionError('blocking drain')
                    return self.raw
                return super().read(length,timeout)
        d=Continuous(packet(0x20));b=FakeBackend();w=XboxInput();session=Mock(reason='keyboard swipe');session.begin.return_value=None
        with patch('hid.device',return_value=d),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_input.confirm_studio'),patch('xbox_remap_session.Session',return_value=session):
            try:
                w.start(b'fake',backend_factory=lambda:b);until(lambda:w.updates>0)
                self.assertEqual(w.phase,'running');self.assertFalse(w.source_active);self.assertIsNone(w.run_error)
            finally:w.stop();w.thread.join(2)
        self.assertFalse(w.alive);self.assertTrue(b.closed);self.assertTrue(d.closed);self.assertEqual(b.states[-1],NEUTRAL);session.close.assert_called_once()

if __name__=='__main__':unittest.main()
