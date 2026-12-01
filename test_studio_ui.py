import time,unittest,tkinter as tk
from types import SimpleNamespace
from unittest.mock import patch
from studio_ui import StudioWindow
from studio_slots import Slot
from studio_slot_match import SlotMatch
class StudioUITests(unittest.TestCase):
 def setUp(self):
  self.values={'intensity':100,'gain':1.3,'trigger':0,'profile':dict(index=0,name='Audio',edited=False)};self.calls=[];self.failed_field=None;self.reconnect=False
  self.slots=[Slot(0,'saved','Audio'),Slot(1,'empty')]
  self.matched_slot=None
  def run(path,index=None,action=None,value=None,**kwargs):
   if kwargs.get('valid') and not kwargs['valid']():raise RuntimeError('cancelled')
   self.calls.append((index,action,value))
   if action=='match_slot':return self.matched_slot
   if action=='read_strengths':
    return ({k:v for k,v in self.values.items() if k!=self.failed_field},{self.failed_field:'unavailable'} if self.failed_field else {})
   if action:
    key=action.split('_',1)[1]
    if key==self.failed_field:raise OSError('disconnected')
    if action.startswith('set_'):self.values[key]=value
    return self.values[key]
   if index is not None:return dict(slot=Slot(index,'saved','Audio'),reconnect=self.reconnect,deferred=False)
   return self.slots
  self.dp=patch('studio_ui.devices',return_value=[{'path':b'mock'}]);self.dp.start();self.addCleanup(self.dp.stop)
  self.rp=patch('studio_ui.run_device',side_effect=run);self.rp.start();self.addCleanup(self.rp.stop)
  self.root=tk.Tk();self.root.withdraw();self.app=SimpleNamespace(root=self.root,engine=None);self.p=StudioWindow(self.app)
 def tearDown(self):
  self.pump(.4)
  self.p.close();self.root.destroy()
 def pump(self,seconds=.55):
  until=time.monotonic()+seconds
  while time.monotonic()<until:self.root.update();time.sleep(.01)
 def writes(self):return [c for c in self.calls if c[1] and c[1].startswith('set_')]
 def test_discover_while_remap_busy_preserves_state(self):
  self.pump();self.app.remap_panel=SimpleNamespace(busy=True)
  before=(self.p.generation,self.p.profile,list(self.p.slots))
  self.p.discover()
  self.assertEqual((self.p.generation,self.p.profile,list(self.p.slots)),before)

 def test_auto_read_without_writes_or_idle_poll(self):
  self.pump();p=self.p
  self.assertTrue(p.intensity_known);self.assertTrue(all(e['known'] for e in p.extra.values()));self.assertFalse(self.writes())
  count=len(self.calls);self.pump();self.assertEqual(len(self.calls),count);self.assertIsNone(p.poll_id)
  self.assertFalse(p.intensity_read.winfo_manager());self.assertFalse(p.intensity_apply.winfo_manager())
 def test_drag_release_one_write(self):
  self.pump();p=self.p
  for value in range(101,151):p.intensity_value.set(value)
  self.assertFalse(self.writes());p.schedule_strength('intensity');self.pump()
  self.assertEqual(self.writes(),[(None,'set_intensity',150)])
  p.schedule_strength('intensity');self.pump();self.assertEqual(len(self.writes()),1)
 def test_keyboard_coalesces(self):
  self.pump();p=self.p
  for value in (1.4,1.5,1.6):p.extra['gain']['value'].set(value);p.schedule_strength('gain',100)
  self.pump();self.assertEqual(self.writes(),[(None,'set_gain',1.6)])
 def test_trigger_release(self):
  self.pump();p=self.p;p.extra['trigger']['value'].set(4.2);p.schedule_strength('trigger');self.pump()
  self.assertEqual(self.writes(),[(None,'set_trigger',4)])
 def test_gain_percent_and_maximum(self):
  self.pump();p=self.p
  self.assertEqual(p.strength_order,['gain','intensity','trigger'])
  self.assertEqual(p.extra['gain']['number'].cget('text'),'130%')
  self.assertEqual(float(p.extra['gain']['scale']['to']),2)
  p.extra['gain']['value'].set(2);p.schedule_strength('gain');self.pump()
  self.assertEqual(self.writes(),[(None,'set_gain',2)])
  self.assertEqual(p.extra['gain']['number'].cget('text'),'200%')
 def test_partial_read_failure(self):
  self.failed_field='trigger';self.pump();p=self.p
  self.assertTrue(p.intensity_known);self.assertTrue(p.extra['gain']['known']);self.assertFalse(p.extra['trigger']['known'])
  self.assertEqual(str(p.extra['trigger']['scale']['state']),'disabled');self.assertFalse(self.writes())
 def test_write_failure_disables(self):
  self.pump();p=self.p;self.failed_field='intensity';p.intensity_value.set(120);p.schedule_strength('intensity');self.pump()
  self.assertFalse(p.connected);self.assertEqual(str(p.intensity_scale['state']),'disabled')
 def test_slot_apply_restores_strength_controls(self):
  self.pump();p=self.p;p.choice.current(0);p.activate();self.pump()
  self.assertTrue(p.intensity_known);self.assertTrue(p.connected);self.assertFalse(self.writes())
  self.assertEqual(sum(index==0 and action is None for index,action,_ in self.calls),1)
 def test_slot_usb_options_pending_still_reads_strengths(self):
  self.pump();self.reconnect=True;self.p.activate();self.pump()
  self.assertTrue(self.p.connected);self.assertTrue(self.p.intensity_known);self.assertIsNotNone(self.p.profile);self.assertFalse(self.writes())
 def test_verified_remap_profile_restores_unknown_studio_state(self):
  self.pump();p=self.p;p.invalidate()
  p.sync_remap_profile(dict(self.values['profile']));self.pump()
  self.assertTrue(p.connected);self.assertTrue(p.intensity_known)
  self.assertEqual(str(p.intensity_scale['state']),'normal')
  p.intensity_value.set(125);p.schedule_strength('intensity');self.pump()
  self.assertEqual(self.writes(),[(None,'set_intensity',125)])
 def test_remap_profile_change_refreshes_strengths_once(self):
  self.pump();p=self.p
  self.values.update(profile=dict(index=1,name='Other',edited=False),intensity=145)
  p.sync_remap_profile(dict(self.values['profile']));self.pump()
  self.assertTrue(p.connected);self.assertEqual(p.confirmed['intensity'],145)
  count=len(self.calls);self.pump();self.assertEqual(len(self.calls),count)
 def test_empty_and_running_guards(self):
  self.pump();p=self.p;p.choice.current(1);p.selection();self.assertEqual(str(p.apply['state']),'disabled')
  p.choice.current(0);self.app.engine=object();count=len(self.calls);p.activate();self.assertEqual(len(self.calls),count)
 def test_dialog_fits(self):
  self.root.update();self.assertLessEqual(self.p.win.winfo_reqheight(),self.p.win.winfo_height())
 def test_current_fourth_slot_selected(self):
  self.slots=[Slot(i,'saved',f'Slot {i+1}') for i in range(10)]
  self.values['profile']=dict(index=3,name='Audio Haptics',edited=True);self.pump()
  self.assertEqual(self.p.choice.current(),3);self.assertIn('Audio Haptics',self.p.loaded_label.cget('text'));self.assertFalse(self.writes())
 def test_unknown_profile_no_first_slot(self):
  self.values['profile']=dict(index=None,name='',edited=False);self.pump()
  self.assertEqual(self.p.choice.current(),-1);self.assertTrue(self.p.intensity_known)
 def test_unsupported_profile_preserves_strengths(self):
  self.failed_field='profile';self.pump();self.assertEqual(self.p.choice.current(),-1);self.assertTrue(self.p.intensity_known)
 def test_outside_list_not_first_slot(self):
  self.values['profile']=dict(index=15,name='Other',edited=False);self.pump()
  self.assertEqual(self.p.choice.current(),-1);self.assertIn('16',self.p.loaded_label.cget('text'))
if __name__=='__main__':unittest.main()

class CurrentSettingsTests(unittest.TestCase):
 setUp=StudioUITests.setUp
 tearDown=StudioUITests.tearDown
 pump=StudioUITests.pump
 writes=StudioUITests.writes
 def test_profile_summary_omits_settings(self):
  self.values.update(profile=dict(index=None,name='',edited=False),ah=1,intensity=135,gain=1.5,trigger=3)
  self.pump()
  text=self.p.loaded_label.cget('text')
  self.assertIn('현재 장치 설정 사용 중 · 슬롯 번호 미확인',text)
  for unwanted in ('Mix','135%','150%','트리거','Gain'):self.assertNotIn(unwanted,text)
  self.assertFalse(self.writes())
 def test_no_slot_reconnect_distinguished_from_failed_query(self):
  self.values['profile']=dict(index=None,name='',edited=False);self.pump()
  self.p.invalidate()
  self.assertIn('재조회 필요',self.p.loaded_label.cget('text'))
  self.assertFalse(self.p.connected)
  self.p.read();self.pump(.8)
  self.assertTrue(self.p.connected);self.assertTrue(self.p.intensity_known)
  self.assertIn('슬롯 번호 미확인',self.p.loaded_label.cget('text'))
  self.assertEqual(self.p.choice.current(),-1)
  with patch('studio_ui.LANGUAGE','en'):
   self.p.show_profile(self.values['profile'])
   self.assertIn('slot number unavailable',self.p.loaded_label.cget('text'))
   self.p.show_profile(None)
   self.assertIn('unavailable',self.p.loaded_label.cget('text'))
  self.assertFalse(self.writes())
 def test_startup_and_reconnect_show_match_without_assigning_active_slot(self):
  profile=dict(index=None,name='',edited=False)
  self.values['profile']=profile
  self.matched_slot=SlotMatch(31,'Audio')
  self.pump(.75)
  self.assertIn('현재 설정과 일치하는 슬롯: 32 · Audio',self.p.loaded_label.cget('text'))
  self.assertEqual(self.p.profile,profile);self.assertEqual(self.p.choice.current(),-1)
  self.assertEqual(sum(c[1]=='match_slot' for c in self.calls),1)
  self.p.invalidate()
  self.assertIsNone(self.p.slot_match)
  self.matched_slot=SlotMatch(2,'Other')
  self.p.read();self.pump(.75)
  self.assertIn('03 · Other',self.p.loaded_label.cget('text'))
  self.assertEqual(sum(c[1]=='match_slot' for c in self.calls),2)
  self.p.clear_slot_match()
  self.assertIn('슬롯 번호 미확인',self.p.loaded_label.cget('text'))
  self.assertFalse(self.writes())
 def test_read_after_xbox_keeps_same_device_match_and_refreshes_temporary_base(self):
  profile=dict(index=None,name='',edited=False)
  self.values['profile']=profile
  self.matched_slot=SlotMatch(3,'Audio')
  self.pump(.75)
  worker=SimpleNamespace(alive=True,path=b'mock',phase='running')
  from unittest.mock import Mock
  self.app.xbox=SimpleNamespace(worker=worker,pause=Mock(),busy=False)
  self.app.studio_window=self.p
  self.p.mark_previous_slot_match()
  self.assertIn('최근 확인한 일치 슬롯: 04 · Audio',self.p.loaded_label.cget('text'))
  # Run the already-serialized read synchronously for the mock Xbox owner.
  from xbox_settings_job import DeviceJobs
  import threading
  worker.stop_event=threading.Event()
  worker.settings_jobs=DeviceJobs()
  with patch.object(worker.settings_jobs,'submit',side_effect=lambda w,fn,**kw:fn()):
   self.p.discover();self.pump(.75)
  self.assertIn('최근 확인한 일치 슬롯: 04 · Audio',self.p.loaded_label.cget('text'))
  self.assertEqual(sum(c[1]=='match_slot' for c in self.calls),1)
  worker.alive=False
  self.matched_slot=SlotMatch(3,'Audio',True)
  self.assertTrue(self.p.refresh_slot_match_after_xbox(b'mock'));self.pump(.4)
  self.assertIn('임시 리맵 적용 전 일치 슬롯: 04 · Audio',self.p.loaded_label.cget('text'))
  self.assertEqual(self.p.profile,profile);self.assertEqual(self.p.choice.current(),-1)
  self.assertEqual(sum(c[1]=='match_slot' for c in self.calls),2)
  self.assertFalse(self.writes())
 def test_failed_field_does_not_keep_old_value_in_summary(self):
  self.pump();self.failed_field='gain';self.p.read_strengths();self.pump()
  self.assertNotIn('전체 Gain',self.p.loaded_label.cget('text'))
  self.assertNotIn('130%',self.p.loaded_label.cget('text'))
