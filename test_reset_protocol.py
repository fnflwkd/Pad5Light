import copy,unittest
from contextlib import ExitStack
from unittest.mock import patch
from test_firmware_compat import FirmwareDevice,SUPPORTED
from remapping import MacroClient
from remap_connection import Applied
from connection_recovery import reset_device,DeviceAbsent,RecoveryResult
class ResetProtocolTests(unittest.TestCase):
 def patches(self,c):
  stack=ExitStack()
  for name,kw in [('studio_slots.devices',dict(return_value=[{'path':b'a'}])),('xbox_backend.recover_pending',{}),('hidhide.pending',dict(return_value=False)),('xbox_remap_session.pending',dict(return_value=False)),('temporary_remap.release',{}),('temporary_remap.recover_previous',dict(return_value=[])),('remap_connection.ensure_connected',dict(return_value=Applied(None,'ready'))),('remapping.device_operation',dict(side_effect=lambda path,fn,valid:fn(c)))]:stack.enter_context(patch(name,**kw))
  return stack
 def test_all_versions_reload_only_current_saved_slot_without_flash_write(self):
  for version in SUPPORTED:
   for index in (0,31):
    with self.subTest(version=version,index=index):
     d=FirmwareDevice(version,20 if version in SUPPORTED[2:] else 19);c=MacroClient(d,sleep=lambda _:None)
     d.active=index;d.live=copy.deepcopy(d.profiles[index]);d.live['fields'][6]=bytes([60])+bytes(7)
     before=copy.deepcopy(d.profiles);rows=tuple(d.rows)
     with self.patches(c):self.assertEqual(reset_device(b'a',lambda:True),RecoveryResult(b'a',True))
     self.assertEqual(d.activated,[index]);self.assertEqual(d.live,before[index]);self.assertEqual(d.profiles,before);self.assertEqual(tuple(d.rows),rows)
     self.assertFalse(d.saved);self.assertNotIn(0x19,[p[2] for p in d.sent])
 def test_schema_migration_is_verified_without_false_failure(self):
  for version in SUPPORTED[2:]:
   d=FirmwareDevice(version,20);d.profiles[0]['fields'][0]=bytes([19])+bytes(7);c=MacroClient(d,sleep=lambda _:None)
   with self.patches(c):reset_device(b'a',lambda:True)
   self.assertEqual(d.live['fields'][0][0],20);self.assertEqual(d.live['fields'][13][0],1);self.assertEqual(d.profiles[0]['fields'][0][0],19)
 def test_cancel_before_any_device_or_driver_action(self):
  with patch('xbox_backend.recover_pending') as recover:
   with self.assertRaises(RuntimeError):reset_device(b'a',lambda:False)
   recover.assert_not_called()
 def test_missing_selected_device_never_switches_to_other_device(self):
  d=FirmwareDevice('1.42.0');c=MacroClient(d,sleep=lambda _:None)
  with self.patches(c),patch('studio_slots.devices',return_value=[{'path':b'other'}]):
   with self.assertRaises(DeviceAbsent):reset_device(b'a',lambda:True)
  self.assertFalse(d.activated)
