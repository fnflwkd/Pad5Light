"""Lifecycle boundaries exercised without hardware or real key injection."""
import threading,unittest
from unittest.mock import Mock,patch,call
from mute_shortcut import ShortcutMonitor
from runtime_guard import RuntimeGuard

def packet(pressed):
 r=bytearray(64);r[0]=1;r[10]=4 if pressed else 0;return r

class AutonomousTests(unittest.TestCase):
 def run_monitor(self,sequence,stop_on_read=False):
  m=ShortcutMonitor();d=Mock();api=Mock()
  api.own_window.return_value=False;api.down.return_value=False;api.send.return_value=True
  m.stop_event=Mock();m.stop_event.is_set.return_value=False
  m.stop_event.wait.side_effect=[False]*len(sequence)+[True]
  values=iter([packet(False)]+sequence)
  def read(_):
   value=next(values)
   if isinstance(value,Exception):raise value
   if stop_on_read and value[10]:m.stop_event.is_set.return_value=True
   return value
  with patch('hid.device',return_value=d),patch('mute_shortcut.devices',return_value=[{'path':b'a'}]),patch('mute_shortcut.WindowsKeys',return_value=api),patch('mute_shortcut.read_latest',side_effect=read),patch('mute_shortcut.time.monotonic',return_value=0):m.run(b'a',[0x7c])
  d.close.assert_called_once();return api,m
 def test_initial_held_then_release_repress(self):
  api,m=self.run_monitor([packet(True),packet(True),packet(False),packet(True)])
  self.assertEqual(api.send.call_args_list,[call(0x7c),call(0x7c,True)])
 def test_disconnect_after_press_releases_owned_keys(self):
  api,m=self.run_monitor([packet(False),packet(True),OSError('disconnected')])
  self.assertEqual(api.send.call_args_list,[call(0x7c),call(0x7c,True)])
  self.assertEqual(m.injector.held,[]);self.assertIn('disconnected',m.status)
 def test_stop_between_read_and_fire_injects_nothing(self):
  api,m=self.run_monitor([packet(False),packet(True)],True);api.send.assert_not_called()
 def test_device_capture_format_change_is_rejected(self):
  g=RuntimeGuard(threading.Event());r={'endpoint_id':'A','name':'input','mix_channels':8,'channel_mask':0x63f}
  g.before_input(r,8,48000);g.before_input(dict(r),8,48000)
  for changed,ch in ((dict(r,endpoint_id='B'),8),(r,6)):
   with self.assertRaises(RuntimeError):g.before_input(changed,ch,48000)
 def test_unknown_eight_channel_layout_rejected(self):
  g=RuntimeGuard(threading.Event())
  with self.assertRaises(RuntimeError):g.before_input({'endpoint_id':'A','name':'input','mix_channels':8,'channel_mask':0},8,48000)
 def test_failed_ah_query_does_not_clear_confirmed_off(self):
  g=RuntimeGuard(threading.Event());g.connection='confirmed';g.last_ah=0;g.ah=0
  g.closed=Mock();g.closed.is_set.return_value=False;g.closed.wait.side_effect=[False,True]
  with patch.object(g,'refresh',side_effect=TimeoutError('test timeout')):g.watch()
  self.assertIsNone(g.ah);self.assertEqual(g.last_ah,0);self.assertFalse(g.allow_output());self.assertEqual(g.error,'test timeout')
if __name__=='__main__':unittest.main()

