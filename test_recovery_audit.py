import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock
from task_exclusion import management_busy,recovery_busy
from xbox_ui import XboxUI
from test_firmware_compat import FirmwareDevice,SUPPORTED
from remapping import MacroClient
from connection_recovery import reset_device
from common_remap import CommonRemap
import test_reset_protocol as protocol_fixture
import test_xbox_source_remap as lease_fixture

class RecoveryGateTests(unittest.TestCase):
 def test_refresh_allows_reads_only_and_active_restore_allows_neither(self):
  app=NS(recovery_active=False,recovery_controller=NS(phase='refresh'))
  self.assertTrue(recovery_busy(app));self.assertTrue(management_busy(app));self.assertFalse(management_busy(app,readonly=True))
  app.recovery_active=True;self.assertTrue(management_busy(app,readonly=True))
  app.recovery_active=False;app.recovery_controller.phase='done';self.assertFalse(management_busy(app))
 def test_xbox_start_and_new_driver_jobs_rejected_during_recovery(self):
  for phase in ('restore','refresh'):
   app=NS(closing=False,recovery_active=phase=='restore',recovery_controller=NS(phase=phase))
   x=XboxUI.__new__(XboxUI);x.app=app;x.busy=False;x.worker=NS(alive=False,status='');x.start_requested=True
   XboxUI.enable(x);self.assertIn('복구',x.worker.status)
   fn=Mock();XboxUI.submit(x,'install',fn);fn.assert_not_called();self.assertFalse(x.busy);self.assertFalse(x.start_requested)
   XboxUI.begin(x);self.assertFalse(x.start_requested)

class DeferredDevice(FirmwareDevice):
 def send_feature_report(self,p):
  result=super().send_feature_report(p)
  if p[2]==9:
   raw=bytearray(self.reply);raw[3]=2;self.reply=bytes(raw)
  return result

class DeferredTests(unittest.TestCase):
 patches=protocol_fixture.ResetProtocolTests.patches
 def test_deferred_activation_verified_all_versions_without_retry(self):
  for version in SUPPORTED:
   with self.subTest(version=version):
    d=DeferredDevice(version);c=MacroClient(d,sleep=lambda _:None)
    with self.patches(c):reset_device(b'a',lambda:True)
    self.assertEqual(d.activated,[0]);self.assertFalse(d.saved)
 def test_common_save_remains_strict_by_default(self):
  d=DeferredDevice('1.42.0');c=MacroClient(d,sleep=lambda _:None)
  with self.assertRaises(RuntimeError):CommonRemap(c).packet(9,b'\0',b'\0')

class LeaseCancellationTests(unittest.TestCase):
 setUp=lease_fixture.LeaseTests.setUp
 snapshot=lease_fixture.SourceTests.snapshot
 def test_cancel_after_read_prevents_mask_write_and_keeps_journal(self):
  self.session.begin();before=len(self.writes)
  self.client.check.side_effect=RuntimeError('cancelled')
  with self.assertRaisesRegex(RuntimeError,'cancelled'):self.session.close()
  self.assertEqual(len(self.writes),before);self.assertTrue(self.session.file.exists())
