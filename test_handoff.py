import copy, io, json, struct, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import patch, Mock
import numpy as np
from channel_mix import ChannelMixer
from core import Controls
from dataclasses import asdict
from device_binding import resolve_hid,select_output
from feature_settings import FeatureStore
from mute_shortcut import MuteEdge,KeyInjector,parse_keys,ShortcutMonitor
from runtime_guard import RuntimeGuard
from studio_slots import StudioClient,run_device
from windows_audio import attach_endpoint_ids
from process_list import rank_audio
from presets import PresetStore
from session_settings import SessionStore

def preset(ch=8):return dict(name='Game',game_exe='game.exe',scope='process',channels=ch,input='auto',output='auto',controls=asdict(Controls()))

class RoutingTests(unittest.TestCase):
    def test_each_71_channel_settled(self):
        for ch in range(8):
            x=np.zeros((2000,8),dtype='<i2');x[:,ch]=4000
            m=ChannelMixer();out=np.frombuffer(m.process(x.tobytes(),8,48000,True,True,center=True),'<i2').reshape(-1,8)
            expected=[(4000,0),(0,4000),(2828,2828),(1000,1000),(1000,0),(0,1000),(1000,0),(0,1000)][ch]
            self.assertEqual(tuple(out[-1,:2]),expected)
            np.testing.assert_array_equal(out[:,2:],x[:,2:])
    def test_71_rear_side_cancellation_and_transition(self):
        x=np.zeros((2000,8),dtype='<i2');x[:,4]=8000;x[:,6]=-8000
        m=ChannelMixer();out=np.frombuffer(m.process(x.tobytes(),8,48000,True),'<i2').reshape(-1,8)
        self.assertFalse(out[:,:2].any())
        x[:,6]=8000;m=ChannelMixer();out=np.frombuffer(m.process(x.tobytes(),8,48000,True),'<i2').reshape(-1,8)
        self.assertEqual(out[-1,0],4000);self.assertGreater(out[-1,0],out[0,0])
    def test_loopback_metadata_unique_only(self):
        endpoint=dict(name='Speaker',id='E',channel_mask=0x63f,mix_channels=8)
        rows=attach_endpoint_ids([dict(name='Speaker [Loopback]',isLoopbackDevice=True)], [endpoint])
        self.assertEqual(rows[0]['endpoint_id'],'E');self.assertEqual(rows[0]['name'],'Speaker [Loopback]')
        rows=attach_endpoint_ids([dict(name='Speaker [Loopback]',isLoopbackDevice=True)], [endpoint,dict(endpoint,id='F')])
        self.assertNotIn('endpoint_id',rows[0])
    def test_activity_all_processes_and_unknown(self):
        rows=[('게임.exe',1),('quiet.exe',2),('none.exe',3),('unknown.exe',4)]
        result=rank_audio(rows,dict(complete=True,sessions={1:{'peak':.1},2:{'peak':0},4:{'peak':None}}))
        self.assertEqual([r[1] for r in result],[1,2,3,4]);self.assertEqual(result[-1][2],'unknown')

class IdentityTests(unittest.TestCase):
    def test_serial_conflict_duplicate_and_reenumeration(self):
        selected=dict(path=b'a',serial_number='S',container_id='C')
        self.assertIsNone(resolve_hid([dict(selected,container_id='D')],selected))
        self.assertIsNone(resolve_hid([selected,dict(selected,path=b'b')],selected))
        self.assertEqual(resolve_hid([dict(selected,path=b'b')],selected)['path'],b'b')
        self.assertIsNone(select_output([dict(name='DualSense',maxOutputChannels=4)],selected))
    def test_71_unknown_and_input_fallback_blocked(self):
        g=RuntimeGuard(threading.Event());row=dict(name='A',endpoint_id='A',mix_channels=8,channel_mask=None)
        with self.assertRaises(RuntimeError):g.before_input(row,8,48000)
        row['channel_mask']=0x63f;g.before_input(row,8,48000)
        with self.assertRaises(RuntimeError):g.before_input(dict(row,endpoint_id='B'),8,48000)
    def test_ah_off_unknown_and_cancel(self):
        g=RuntimeGuard(threading.Event());row=dict(path=b'a',container_id='C')
        with patch('runtime_guard.devices',return_value=[row]),patch('runtime_guard.run_device',return_value={'profile':None,'ah':1}):
            g.refresh();self.assertTrue(g.allow_output())
        with patch('runtime_guard.devices',return_value=[row]),patch('runtime_guard.run_device',return_value={'profile':None,'ah':0}):
            g.refresh();self.assertFalse(g.allow_output())
        g.ah=None;self.assertFalse(g.allow_output())
        g.stop.set()
        with self.assertRaises(KeyboardInterrupt):g.refresh()
    def test_cancel_after_query_does_not_publish(self):
        stop=threading.Event();g=RuntimeGuard(stop)
        def query(*args,**kwargs):stop.set();return {'profile':None,'ah':1}
        with patch('runtime_guard.devices',return_value=[dict(path=b'a')]),patch('runtime_guard.run_device',side_effect=query):
            with self.assertRaises(KeyboardInterrupt):g.refresh()
        self.assertIsNone(g.last_ah)
    def test_cancel_waiting_for_hid_lock_sends_nothing(self):
        from studio_slots import _DEVICE_LOCK
        valid=threading.Event();valid.set();result=[]
        def work():
            try:run_device(b'a',action='set_gain',value=1.5,valid=valid.is_set)
            except Exception as exc:result.append(str(exc))
        with patch('hid.device') as device:
            with _DEVICE_LOCK:
                t=threading.Thread(target=work);t.start();valid.clear()
            t.join();device.assert_not_called()
        self.assertIn('cancelled',result[0])

class PersistenceTests(unittest.TestCase):
    def test_71_session_and_old_presets_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'presets.json';p=PresetStore(path);p.save(0,preset(6));original=path.read_bytes();p.save(1,preset())
            self.assertEqual(PresetStore(path).slots[1]['channels'],8)
            self.assertEqual(path.with_name('presets.v4.backup.json').read_bytes(),original)
            s=SessionStore(Path(folder)/'last.json');doc=dict(version=2,settings=preset(),sort='audio',slot=0,details=False);s.save(doc)
            self.assertEqual(SessionStore(s.path).value,doc)
    def test_link_same_name_paths_reuse_delete_and_failed_save(self):
        with tempfile.TemporaryDirectory() as folder:
            f=FeatureStore(Path(folder)/'features.json');p=PresetStore(Path(folder)/'presets.json');p.save(0,preset())
            f.link('c:/one/game.exe',0,p.slots[0]);self.assertIsNone(f.resolve('c:/two/game.exe',p.slots))
            self.assertIsNotNone(f.resolve('c:/one/game.exe',p.slots))
            old=f.path.read_bytes();memory=copy.deepcopy(f.value)
            with patch('driver_state.os.replace',side_effect=OSError('disk full')):
                with self.assertRaises(OSError):f.unlink('c:/one/game.exe')
            self.assertEqual(f.path.read_bytes(),old);self.assertEqual(f.value,memory)
            p.save(0,dict(preset(),name='Different'));self.assertIsNone(f.resolve('c:/one/game.exe',p.slots))
            p.delete(0);f.prune(p.slots);self.assertEqual(f.value['games'],{})
    def test_corrupt_feature_file_never_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'bad.json';p.write_bytes(b'bad');f=FeatureStore(p)
            with self.assertRaises(ValueError):f.save(f.value)
            self.assertEqual(p.read_bytes(),b'bad')

class ShortcutTests(unittest.TestCase):
    def test_edges_no_initial_held_or_bt(self):
        e=MuteEdge();raw=bytearray(64);raw[0]=1;raw[10]=4
        self.assertFalse(e.read(raw));self.assertFalse(e.read(raw));raw[10]=0;self.assertFalse(e.read(raw));raw[10]=4;self.assertTrue(e.read(raw))
        raw[0]=0x31
        with self.assertRaises(ValueError):e.read(raw)
    def test_observed_usb_mute_byte_and_other_buttons(self):
        # Physical Pico capture: idle, mute held, release, cross, release.
        edge=MuteEdge()
        for buttons,expected in [((8,0,0),False),((8,0,4),True),
                                 ((8,0,4),False),((8,0,0),False),
                                 ((40,0,0),False),((8,0,0),False),
                                 ((8,4,0),False),((8,0,0),False)]:
            raw=bytearray(64);raw[0]=1;raw[8:11]=bytes(buttons)
            self.assertEqual(edge.read(raw),expected,buttons)
    def test_own_window_physical_keys_and_partial_failure(self):
        api=Mock();api.own_window.return_value=False;api.down.return_value=False;api.send.side_effect=[True,False,True]
        i=KeyInjector(api);self.assertFalse(i.fire(parse_keys('CTRL+F13')));self.assertEqual(i.held,[])
        self.assertEqual(api.send.call_args_list[-1].args,(0x11,True))
        api.reset_mock();api.down.return_value=True;self.assertFalse(i.fire([0x11]));api.send.assert_not_called()
        api.down.return_value=False;api.own_window.return_value=True;self.assertFalse(i.fire([0x11]));api.send.assert_not_called()
    def test_off_does_not_enumerate(self):
        with patch('mute_shortcut.devices') as enum:
            m=ShortcutMonitor();m.stop();enum.assert_not_called()
    def test_release_failure_retains_ownership(self):
        api=Mock();api.own_window.return_value=False;api.down.return_value=False;api.send.side_effect=[True,False]
        i=KeyInjector(api);self.assertFalse(i.fire([0x7c]));self.assertEqual(i.held,[0x7c])
        api.send.side_effect=None;api.send.return_value=True;self.assertTrue(i.cleanup())

class ProtocolTests(unittest.TestCase):
    def test_ah_ignores_wrong_report_field_and_value(self):
        d=Mock();d.send_feature_report.return_value=64
        d.get_feature_report.side_effect=[bytes([0x81,0x66,4,0x13,1,0,0,0]),bytes([0x81,0x66,4,0x12,2,0,0,0])]
        self.assertEqual(StudioClient(d,sleep=lambda _:None).ah(),2)
        d.get_feature_report.side_effect=None;d.get_feature_report.return_value=bytes([0x81,0x66,4,0x12,3,0,0,0])
        with self.assertRaises(RuntimeError):StudioClient(d,sleep=lambda _:None).ah()
    def test_process_header_and_packet_rejection(self):
        from process_audio import ProcessCaptureStream
        from collections import deque
        for ch in (2,6,8):
            s=ProcessCaptureStream.__new__(ProcessCaptureStream);s.channels=ch;s.closed=False;s.ready=threading.Event();s.lock=threading.Lock();s.queue=deque(maxlen=8);s.error=None;s.drops=0
            raw=io.BytesIO(struct.pack('<4sii',b'DS5P',ch,48000)+struct.pack('<id',3,0))
            s._exact=lambda n:raw.read(n);s._read();self.assertIn('패킷',s.error);self.assertEqual(len(s.queue),0)

class EngineIntegrationTests(unittest.TestCase):
    def test_legacy_reopen_rechecks_actual_guard_and_same_input(self):
        from audio import Engine
        rows=[dict(index=1,name='Input',hostApi=0,isLoopbackDevice=True,maxInputChannels=6,maxOutputChannels=0,defaultSampleRate=48000,endpoint_id='I'),
              dict(index=2,name='Output',hostApi=0,maxInputChannels=0,maxOutputChannels=4,defaultSampleRate=48000,endpoint_id='O',container_id='C')]
        opened=[];writes=[]
        class Stream:
            def get_read_available(self):return 480
            def read(self,n,**kw):return bytes(n*12)
            def write(self,data,**kw):
                writes.append(data)
                if len(writes)==1:raise OSError('Simulated transport loss')
                raise KeyboardInterrupt()
            def get_input_latency(self):return 0
            def get_output_latency(self):return 0
            def stop_stream(self):pass
            def close(self):pass
        class PA:
            def get_host_api_info_by_type(self,t):return {'index':0}
            def get_device_info_generator(self):return iter(rows)
            def get_device_info_by_index(self,i):return next(r for r in rows if r['index']==i)
            def open(self,**kw):opened.append(kw);return Stream()
            def terminate(self):pass
        with patch('audio.pa.PyAudio',PA),patch('audio.bridge_conflict'),patch('audio.devices',return_value=rows),patch('audio.attach_endpoint_ids',side_effect=lambda r:r),patch('runtime_guard.devices',return_value=[dict(path=b'H',container_id='C',serial_number='S')]),patch('runtime_guard.run_device',return_value=dict(profile=None,ah=1)) as query:
            e=Engine(input_name='Input',output_name='Output',controls=Controls(bypass=True));e._run()
        self.assertEqual(e.errors,0,e.status);self.assertGreaterEqual(query.call_count,2)
        self.assertEqual([o['input_device_index'] for o in opened if o.get('input')],[1,1])
        self.assertEqual([o['output_device_index'] for o in opened if o.get('output')],[2,2])
        self.assertEqual(e.phase,'finished');self.assertFalse(e.guard.monitor.is_alive())

if __name__=='__main__':unittest.main()
