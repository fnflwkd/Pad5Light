"""Firmware/gyro transition regression tests; mock devices only."""
import unittest,tempfile
from contextlib import ExitStack
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
from test_firmware_compat import FirmwareDevice,SUPPORTED
import test_remapping as remap_fixture
import test_minimal_reconnect as recovery_fixture
from remapping import MacroClient,make_record,EMPTY
from xbox_remap_session import Session
from xbox_turbo import Turbo
from xbox_source_remap import INDEX
from xbox_input import NEUTRAL

class GyroDeleteTests(unittest.TestCase):
 setUp=remap_fixture.RemapUITests.setUp
 def test_remove_existing_one_shot_after_downgrade(self):
  p=self.panel;raw=make_record(1<<18,'Gyro toggle')
  p.snapshot=replace(p.snapshot,rows=(raw,)+(EMPTY,)*31,disabled=0xfffffffe)
  p.rows=list(p.snapshot.rows);p.disabled=p.snapshot.disabled;p.choose_button(18)
  p.clear();self.assertEqual(p.rows,[EMPTY]*32)
  with tempfile.TemporaryDirectory() as folder:
   d=FirmwareDevice('1.42.0');d.rows[0]=raw;c=MacroClient(d,sleep=lambda _:None)
   c.apply(c.read(),p.rows,p.disabled,False,folder)
   self.assertEqual(c.read().rows,(EMPTY,)*32)

class UnsupportedCleanupTests(unittest.TestCase):
 def test_confirmed_disconnect_stops_audio_even_when_protocol_retry_blocked(self):
  fixture=recovery_fixture.RecoveryTests();app=fixture.app();app.engine=object()
  app.disconnected_paths={b'a'}
  app.unsupported_remap=(b'a','[STUDIO_UNSUPPORTED] future firmware')
  fixture.tick(app,100);fixture.tick(app,200)
  app.stop.assert_called_once();app.studio_window.discover.assert_not_called()

class GyroLifecycleTests(unittest.TestCase):
 def test_versions_masks_modes_disconnect_restart_and_close(self):
  for version in SUPPORTED[1:]:
   for mode in ('turbo','toggle','both'):
    for lost in (False,True):
     with self.subTest(version=version,mode=mode,lost=lost),tempfile.TemporaryDirectory() as folder,ExitStack() as cleanup:
      d=FirmwareDevice(version);c=MacroClient(d,sleep=lambda _:None)
      d.rows[0]=make_record(1<<4,'Gyro toggle');d.rows[1]=make_record(1<<5,'○')
      d.disabled=0xfffffffc;d.live['fields'][0x6c]=d.disabled.to_bytes(4,'little')+bytes(4)
      baseline=c.read();s=Session(b'fake',c,Path(folder));cleanup.callback(s.release);plan=s.begin()
      self.assertEqual(c.read().disabled,0xfffffffe)
      t=Turbo();keys={INDEX['□'],INDEX['×']}
      t.configure_modes(keys if mode!='toggle' else (),keys if mode!='turbo' else (),10)
      self.assertEqual(plan.process(NEUTRAL,t,-1,(False,False)),NEUTRAL)
      held=(0x5000,0,0,0,0,0,0)
      self.assertEqual(plan.process(held,t,0,(False,False))[0],0x6000)
      after=plan.process(NEUTRAL,t,.01,(False,False))
      self.assertEqual(after[0]&0x4000,0) # gyro source must never latch
      if mode=='turbo':self.assertEqual(after,NEUTRAL)
      else:self.assertEqual(after[0],0x2000)
      plan.reset();t.reset();self.assertEqual(plan.process(NEUTRAL,t,1,(False,False)),NEUTRAL)
      if lost:
       with patch.object(c,'read',side_effect=OSError('disconnected')):
        with self.assertRaises(RuntimeError):s.close()
       self.assertTrue(s.file.exists());s=Session(b'fake',c,Path(folder));cleanup.callback(s.release);s.acquire()
      s.close();actual=c.read()
      self.assertEqual(actual.rows,baseline.rows);self.assertEqual(actual.disabled,baseline.disabled)
      self.assertFalse(s.file.exists())
      s=Session(b'fake',c,Path(folder));cleanup.callback(s.release);s.begin();s.close()
      self.assertEqual(c.read().disabled,baseline.disabled)
