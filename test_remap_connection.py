import unittest
from unittest.mock import Mock,patch
from remapping import Snapshot,EMPTY,make_record
from remap_connection import apply_connected,needed_interfaces
from test_remapping import FakeDevice
from remapping import MacroClient

class ConnectionTests(unittest.TestCase):
    def setUp(self):
        self.s=Snapshot('1.42.0',{},0xfffffffe,0,(make_record(1<<18,'Keyboard','Q'),)+(EMPTY,)*31)
        self.client=Mock();self.client.apply.return_value=self.s
    def run_apply(self):
        return apply_connected(b'a',self.s,self.s.rows,self.s.disabled,False,'unused')
    def test_missing_keyboard_reconnects_once(self):
        with patch('remap_connection.device_operation',side_effect=lambda p,fn,v:fn(self.client)),patch('remap_connection.hid_container',return_value='one'),patch('remap_connection.interfaces',side_effect=[set(),{'keyboard'}]):
            result=self.run_apply()
        self.client.reconnect_usb.assert_called_once_with(self.s)
        self.assertIn('복구',result.message)
    def test_live_apply_keeps_usb_owner_and_reports_missing_interface(self):
        with patch('remap_connection.device_operation',side_effect=lambda p,fn,v:fn(self.client)),patch('remap_connection.hid_container',return_value='one'),patch('remap_connection.interfaces',return_value=set()):
            result=apply_connected(b'a',self.s,self.s.rows,self.s.disabled,False,'unused',live=True)
        self.client.reconnect_usb.assert_not_called()
        self.assertEqual(result.snapshot,self.s)
        self.assertTrue(result.reconnect_required)
        self.assertFalse(result.ready)
    def test_existing_keyboard_never_disconnects(self):
        with patch('remap_connection.device_operation',side_effect=lambda p,fn,v:fn(self.client)),patch('remap_connection.hid_container',return_value='one'),patch('remap_connection.interfaces',return_value={'keyboard'}):
            self.run_apply()
        self.client.reconnect_usb.assert_not_called()
    def test_missing_keyboard_timeout_is_not_success(self):
        with patch('remap_connection.device_operation',side_effect=lambda p,fn,v:fn(self.client)),patch('remap_connection.hid_container',return_value='one'),patch('remap_connection.interfaces',return_value=set()),patch('remap_connection.time.monotonic',side_effect=[0,11]):
            result=self.run_apply()
        self.assertIn('확인하지 못했습니다',result.message)
    def test_gamepad_mapping_does_not_enumerate_or_reconnect(self):
        self.client.apply.return_value=Snapshot('1.42.0',{},0xfffffffe,0,(make_record(1<<18,'×'),)+(EMPTY,)*31)
        with patch('remap_connection.device_operation',side_effect=lambda p,fn,v:fn(self.client)),patch('remap_connection.interfaces') as inventory:
            self.run_apply();inventory.assert_not_called()
        self.client.reconnect_usb.assert_not_called()
    def test_reconnect_only_command_three_no_flash_save(self):
        device=FakeDevice();client=MacroClient(device,sleep=lambda _:None);s=client.read();device.sent.clear()
        client.reconnect_usb(s)
        commands=[p[2] for p in device.sent]
        self.assertEqual(commands.count(3),1);self.assertNotIn(2,commands);self.assertNotIn(7,commands)
    def test_changed_snapshot_prevents_reconnect(self):
        device=FakeDevice();client=MacroClient(device,sleep=lambda _:None);s=client.read();device.disabled=0
        with self.assertRaises(RuntimeError):client.reconnect_usb(s)
        self.assertNotIn(3,[p[2] for p in device.sent])
