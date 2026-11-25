"""Protocol-level mocks for each audited firmware; no real device/service I/O."""
import copy,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from types import SimpleNamespace as NS
from dataclasses import replace
from firmware_compat import SUPPORTED,UnsupportedFirmware
from test_common_remap import ProfileDevice
from remapping import MacroClient,make_record,EMPTY,editable,describe
from common_remap import CommonRemap
from device_settings import read_options,set_option,save_current
import temporary_remap as temp
from xbox_remap_session import Session

class FirmwareDevice(ProfileDevice):
 def __init__(self,version,schema=19):
  super().__init__();self.version=version;self.schema=schema
  for p in self.profiles.values():
   p['fields'][0]=bytes([schema])+bytes(7);p['fields'][13]=bytes(8)
   p['fields'][6]=bytes([15])+bytes(7);p['fields'][7]=bytes(8);p['fields'][9]=bytes(8)
  self.live=copy.deepcopy(self.profiles[0])
 def send_feature_report(self,p):
  n=super().send_feature_report(p);r=bytearray(self.reply)
  if p[2]==5:r[3:]=self.version.encode().ljust(61,b'\0')
  if p[2]==0x0a and p[3] in self.profiles:r[6]=self.profiles[p[3]]['fields'][0][0]
  if p[2]==9:
   old=self.live['fields'][0][0];self.live['fields'][0]=bytes([self.schema])+bytes(7)
   if old<20 and self.schema==20:self.live['fields'][13]=bytes([1])+bytes(7)
  self.reply=bytes(r);return n

class FirmwareFlowTests(unittest.TestCase):
 def cases(self):
  return [(v,s) for v in SUPPORTED for s in ((19,20) if v in SUPPORTED[2:] else (19,))]
 def client(self,version,schema):
  d=FirmwareDevice(version,schema);return d,MacroClient(d,sleep=lambda _:None)
 def test_versions_read_apply_verify_preserve_unknown_gyro(self):
  for v,schema in self.cases():
   with self.subTest(v=v,schema=schema),tempfile.TemporaryDirectory() as folder:
    d,c=self.client(v,schema);raw=bytearray(make_record(1<<5,'×'));raw[17]=23;d.rows[8]=bytes(raw)
    original=c.read();before=copy.deepcopy(d.profiles);rows=list(original.rows);rows[0]=make_record(1<<4,'□')
    result=c.apply(original,rows,0xfffffffe,False,folder)
    self.assertEqual(result.rows[8],bytes(raw));self.assertFalse(editable(raw));self.assertIn('자이로',describe(raw)[0])
    self.assertEqual(d.profiles,before);self.assertEqual(result.firmware,v)
 def test_options_and_current_slot_save_preserve_every_other_field(self):
  for v,schema in self.cases():
   with self.subTest(v=v,schema=schema),tempfile.TemporaryDirectory() as folder:
    d,c=self.client(v,schema);before=copy.deepcopy(d.profiles);profile=c.studio.profile()
    self.assertEqual(read_options(c)['firmware'],v)
    set_option(c,profile,'polling',2);current=c.studio.profile()
    result=save_current(c,current,folder,changes={'idle_minutes':30})
    expected=copy.deepcopy(before[0]);expected['fields'][9]=bytes([2])+bytes(7);expected['fields'][6]=bytes([30])+bytes(7)
    self.assertEqual(d.profiles[0],expected)
    for i in (2,31):self.assertEqual(d.profiles[i],before[i])
    self.assertFalse(d.activated);self.assertEqual(d.saved,[0]);self.assertFalse(result['profile']['edited'])
 def test_common_save_all_slots_preserves_fields_effects_opaque(self):
  for v,schema in self.cases():
   with self.subTest(v=v,schema=schema),tempfile.TemporaryDirectory() as folder:
    d,c=self.client(v,schema);before=copy.deepcopy(d.profiles);original=c.read();rows=list(original.rows);rows[0]=make_record(1<<5,'Keyboard','Q')
    result,count=CommonRemap(c).apply(original,rows,0xfffffffe,False,folder)
    for i,p in before.items():p['fields'][0x6c]=b'\xfe\xff\xff\xff'+bytes(4);self.assertEqual(d.profiles[i],p)
    self.assertEqual(result.profile['index'],0);self.assertEqual(count,3)
 def test_old_saved_slot_migration_does_not_false_fail_current_save(self):
  for v in SUPPORTED[2:]:
   with self.subTest(v=v),tempfile.TemporaryDirectory() as folder:
    d,c=self.client(v,20);d.profiles[0]['fields'][0]=bytes([19])+bytes(7)
    live=copy.deepcopy(d.live);save_current(c,c.studio.profile(),folder)
    self.assertEqual(d.profiles[0],live);self.assertEqual(d.saved,[0])
 def test_common_migration_preserves_serial_setting_and_trigger_arrays(self):
  for v in SUPPORTED[2:]:
   with self.subTest(v=v),tempfile.TemporaryDirectory() as folder:
    d,c=self.client(v,20)
    for i in (2,31):d.profiles[i]['fields'][0]=bytes([19])+bytes(7)
    before=copy.deepcopy(d.profiles);original=c.read();rows=list(original.rows);rows[0]=make_record(1<<5,'Keyboard','Q')
    CommonRemap(c).apply(original,rows,0xfffffffe,False,folder)
    for i,p in before.items():
     p['fields'][0]=bytes([20])+bytes(7);p['fields'][0x6c]=b'\xfe\xff\xff\xff'+bytes(4)
     self.assertEqual(d.profiles[i],p)
    self.assertFalse(any(p[2]==3 for p in d.sent))
 def test_unknown_version_and_unknown_format_never_write(self):
  for version,schema in [('1.45.0',20),('custom',19),('1.44.1',21),('1.42.0',20)]:
   with self.subTest(v=version,schema=schema),tempfile.TemporaryDirectory() as folder:
    d,c=self.client(version,schema)
    with self.assertRaises(UnsupportedFirmware):save_current(c,c.studio.profile(),folder)
    self.assertFalse(d.writes());self.assertFalse(d.saved)
 def test_xbox_mask_restores_after_restart_each_version(self):
  for v,schema in self.cases():
   with self.subTest(v=v,schema=schema),tempfile.TemporaryDirectory() as folder:
    d,c=self.client(v,schema);d.rows[0]=make_record(1<<4,'□');d.disabled=0xfffffffe;d.live['fields'][0x6c]=d.disabled.to_bytes(4,'little')+bytes(4)
    original=c.read();session=Session(b'fake',c,Path(folder));session.begin();session.release()
    self.assertEqual(c.read().disabled,0xffffffff)
    reopened=Session(b'fake',c,Path(folder));reopened.acquire()
    try:reopened.restore()
    finally:reopened.release()
    self.assertEqual(c.read().disabled,original.disabled);self.assertEqual(c.read().rows,original.rows)
 def test_temporary_disconnect_retry_and_save_each_version(self):
  for v,schema in self.cases():
   with self.subTest(v=v,schema=schema),tempfile.TemporaryDirectory() as folder,patch('temporary_remap.folder',return_value=Path(folder)/'journals'),patch('xbox_remap_session.pending',return_value=False):
    d,c=self.client(v,schema);original=c.read();rows=list(original.rows);rows[0]=make_record(1<<4,'□');path=b'fake'
    current=temp.temporary(c,path,original,rows,0xfffffffe,Path(folder))
    temp.release(path)
    with patch.object(c,'read',side_effect=OSError('disconnected')):
     with self.assertRaises(OSError):temp.restore(c,path)
    self.assertTrue(temp.pending(path));temp.release(path)
    restored=temp.restore(c,path);self.assertEqual(restored.rows,original.rows);self.assertFalse(temp.pending(path))
    current=temp.temporary(c,path,c.read(),rows,0xfffffffe,Path(folder))
    temp.saved(c,path,current,current.rows,current.disabled,False,Path(folder));self.assertFalse(temp.pending(path))

import test_remapping as ui_fixture
class UnsupportedUITests(unittest.TestCase):
 setUp=ui_fixture.RemapUITests.setUp
 def test_terminal_remap_error_preserves_studio_and_stops_auto_retry(self):
  from device_read_state import blocked
  from automatic_recovery import tick
  from firmware_compat import require
  app=self.app;p=self.panel;app.remap_panel=p
  app.studio_window.invalidate=Mock();app.studio_window.profile={'index':3,'name':'Web slot'}
  try:require('1.45.0')
  except UnsupportedFirmware as e:error=str(e)
  p.results.put((None,error));p.poll()
  self.assertTrue(blocked(app));self.assertFalse(app.device_read_retry_pending)
  app.studio_window.invalidate.assert_not_called();self.assertEqual(app.studio_window.profile['name'],'Web slot')
  with patch('task_exclusion.device_work_active') as gate:
   for t in (100,200,5000):tick(app,t)
   gate.assert_not_called()
  from device_read_state import observe_firmware
  observe_firmware(app,'1.44.1');self.assertFalse(blocked(app))
 def test_other_device_is_not_blocked(self):
  from device_read_state import unsupported,blocked
  unsupported(self.app,'[STUDIO_UNSUPPORTED] unknown');self.app.studio_window.paths=[b'b']
  self.assertFalse(blocked(self.app))

class AdditionalFirmwareTests(FirmwareFlowTests):
 # Reuse only fixture helpers; inherited flow tests intentionally excluded below.
 def test_save_failure_retry_all_versions(self):
  for v,schema in self.cases():
   with self.subTest(v=v,schema=schema),tempfile.TemporaryDirectory() as folder,patch('temporary_remap.folder',return_value=Path(folder)/'journals'),patch('xbox_remap_session.pending',return_value=False):
    d,c=self.client(v,schema);original=c.read();rows=list(original.rows);rows[0]=make_record(1<<4,'□');path=b'fake'
    current=temp.temporary(c,path,original,rows,0xfffffffe,Path(folder));packet=c.packet
    def fail(command,*args):
     if command==0x19:raise OSError('save disconnected')
     return packet(command,*args)
    with patch.object(c,'packet',side_effect=fail):
     with self.assertRaises(OSError):temp.saved(c,path,current,rows,current.disabled,False,Path(folder))
    self.assertTrue(temp.pending(path));temp.release(path)
    result=temp.retry_saved(c,path,Path(folder));self.assertFalse(temp.pending(path));self.assertEqual(result.rows,tuple(rows))
 def test_upgrade_restores_owned_mask_without_changing_rows(self):
  with tempfile.TemporaryDirectory() as folder:
   d,c=self.client('1.42.0',19);d.rows[0]=make_record(1<<4,'□');d.disabled=0xfffffffe;d.live['fields'][0x6c]=d.disabled.to_bytes(4,'little')+bytes(4)
   session=Session(b'fake',c,Path(folder));session.begin();session.release();d.version='1.44.1'
   recovered=Session(b'fake',c,Path(folder));recovered.acquire()
   try:recovered.restore()
   finally:recovered.release()
   self.assertEqual(c.read().disabled,0xfffffffe);self.assertEqual(c.read().rows[0],make_record(1<<4,'□'))
 def test_gyro_rows_stay_enabled_in_xbox_lease(self):
  from xbox_source_remap import INDEX
  for v in SUPPORTED[1:]:
   with self.subTest(v=v),tempfile.TemporaryDirectory() as folder:
    d,c=self.client(v,19);raw=bytearray(make_record(1<<4,'□'));raw[17]=23
    d.rows[0]=bytes(raw);d.rows[1]=make_record(1<<5,'○');d.disabled=0xfffffffc;d.live['fields'][0x6c]=d.disabled.to_bytes(4,'little')+bytes(4)
    session=Session(b'fake',c,Path(folder))
    try:
     plan=session.begin();self.assertIsNotNone(plan);self.assertEqual(plan.retained,1)
     self.assertIn(INDEX['□'],plan.blocked);self.assertEqual(c.read().disabled,0xfffffffe)
    finally:session.close()
    self.assertEqual(c.read().disabled,0xfffffffc);self.assertEqual(c.read().rows[0],bytes(raw))
 def test_no_serial_device_binding_and_reenumerated_audio(self):
  from device_binding import resolve_hid,select_output
  selected={'path':b'old','container_id':'one','serial_number':''}
  new={'path':b'new','container_id':'one','serial_number':''}
  self.assertEqual(resolve_hid([new],selected),new)
  endpoint={'index':8,'maxOutputChannels':4,'container_id':'one'}
  self.assertEqual(select_output([endpoint],new,previous={'container_id':'one'}),endpoint)
  self.assertIsNone(resolve_hid([dict(new,container_id='other')],selected))
# Avoid running the same inherited tests twice.
for _name in list(FirmwareFlowTests.__dict__):
 if _name.startswith('test_'):setattr(AdditionalFirmwareTests,_name,None)

import test_studio_ui as studio_fixture
class StudioFirmwareErrorTests(unittest.TestCase):
 setUp=studio_fixture.StudioUITests.setUp
 tearDown=studio_fixture.StudioUITests.tearDown
 pump=studio_fixture.StudioUITests.pump
 def test_terminal_extension_failure_preserves_audio_profile_and_strengths(self):
  self.pump();p=self.p;before=copy.deepcopy(p.profile);confirmed=dict(p.confirmed)
  p.extension_done=Mock();p.queue.put((p.generation,'extension',None,'[STUDIO_UNSUPPORTED] Studio 2.0'))
  p.poll();self.assertEqual(p.profile,before);self.assertEqual(p.confirmed,confirmed)
  self.assertFalse(self.app.device_read_retry_pending);p.extension_done.assert_called_once()
 def test_supported_profile_read_chain_all_versions(self):
  self.pump();p=self.p
  for version in SUPPORTED:
   with self.subTest(version=version):
    # Studio's standard reads remain available; no activation or setting writes.
    self.values['profile']=dict(index=0,name=version,edited=False)
    p.read();self.pump(.6);self.assertEqual(p.profile['name'],version);self.assertTrue(p.intensity_known)
  self.assertFalse([c for c in self.calls if c[0] is not None or (c[1] or '').startswith('set_')])

class GyroEditingTests(unittest.TestCase):
 def test_outputs_are_one_shot_and_version_gated_before_writes(self):
  from remapping import GYRO_OUTPUTS,make_swipe
  for version in SUPPORTED:
   for output in GYRO_OUTPUTS:
    with self.subTest(version=version,output=output),tempfile.TemporaryDirectory() as folder:
     d=FirmwareDevice(version);c=MacroClient(d,sleep=lambda _:None);old=c.read();rows=list(old.rows)
     rows[0]=make_record(1<<18,output);self.assertEqual(rows[0][5],0);self.assertTrue(editable(rows[0]))
     if version=='1.42.0':
      with self.assertRaises(UnsupportedFirmware):c.apply(old,rows,0xfffffffe,False,folder)
      self.assertFalse(d.writes())
     else:
      result=c.apply(old,rows,0xfffffffe,False,folder);self.assertEqual(result.rows[0],rows[0])
      self.assertEqual(describe(result.rows[0])[1],output)
     swipe=make_swipe(2,False,False,output);self.assertTrue(editable(swipe));self.assertEqual(swipe[5],0)
 def test_gyro_and_pc_mapping_same_source_falls_back_without_mutation(self):
  from xbox_source_remap import compile_plan,Unsupported
  from remapping import Snapshot
  gyro=make_record(1<<4,'Gyro toggle');pad=make_record(1<<4,'×')
  snapshot=Snapshot('1.44.1',{},0xfffffffc,0,(gyro,pad)+(EMPTY,)*30)
  with self.assertRaises(Unsupported):compile_plan(snapshot)
 def test_existing_held_gyro_is_not_silently_converted(self):
  raw=bytearray(make_record(1<<4,'□'));raw[17]=24
  self.assertFalse(editable(raw));self.assertIn('보존',describe(raw)[0])

class GyroUITests(unittest.TestCase):
 setUp=ui_fixture.RemapUITests.setUp
 def test_dropdown_and_edit_all_versions(self):
  from remap_ui import OUTPUT_LABELS
  p=self.panel
  for version in SUPPORTED:
   with self.subTest(version=version):
    p.snapshot=replace(p.snapshot,firmware=version);p.rows=[EMPTY]*32;p.disabled=0xffffffff
    p.choose_button(18);p.update_availability(force=True)
    choices=tuple(p.output['values']);self.assertEqual('자이로 토글' in choices,version!='1.42.0')
    p.output.set('Gyro toggle');before=tuple(p.rows);p.output_selected()
    if version=='1.42.0':self.assertEqual(tuple(p.rows),before)
    else:
     rows=[r for r in p.rows if r!=EMPTY];self.assertEqual(len(rows),1)
     self.assertEqual(rows[0][17],23);self.assertEqual(rows[0][5],0)
     self.assertEqual(str(p.keep_original['state']),'disabled');self.assertIn('Pico',p.key_hint['text'])
