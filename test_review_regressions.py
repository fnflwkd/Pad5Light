"""Second-review regressions: real monitor loop with explicit synthetic HID only."""
import os, threading, unittest
from unittest.mock import Mock, patch
from mute_shortcut import ShortcutMonitor
from runtime_guard import RuntimeGuard
from battery import BatteryMonitor
from process_list import process_identity

def report(pressed):
    raw=bytearray(64);raw[0]=1;raw[10]=4 if pressed else 0
    return raw

class ReviewTests(unittest.TestCase):
    def monitor(self, times):
        m=ShortcutMonitor();d=Mock();api=Mock()
        api.own_window.return_value=False;api.down.return_value=False;api.send.return_value=True
        # Initial drain, fresh release batch, fresh press batch, repeated hold batch.
        d.read.side_effect=[[],report(False),report(False),[],report(True),report(True),[],report(True),report(True),[]]
        m.stop_event=Mock();m.stop_event.is_set.return_value=False
        m.stop_event.wait.side_effect=[False,False,False,True]
        with patch('hid.device',return_value=d),patch('mute_shortcut.devices',return_value=[{'path':b'a'}]),patch('mute_shortcut.WindowsKeys',return_value=api),patch('mute_shortcut.time.monotonic',side_effect=times):
            m.run(b'a',[0x7c])
        d.close.assert_called_once()
        return api,m

    def test_batched_reports_fire_once(self):
        api,m=self.monitor([0,.01,.01,.02,.02,.03,.03])
        self.assertEqual(api.send.call_args_list,[unittest.mock.call(0x7c),unittest.mock.call(0x7c,True)],m.status)

    def test_feature_lock_delay_discards_stale_press(self):
        api,m=self.monitor([0,.01,.01,.02,.5,.51,.51])
        api.send.assert_not_called()

    def test_cancel_before_input_open(self):
        m=ShortcutMonitor();m.stop_event.set()
        with patch('hid.device') as device,patch('mute_shortcut.devices') as enum:
            m.run(b'a',[0x7c]);device.assert_not_called();enum.assert_not_called()

    def test_same_selection_does_not_restart_live_reader(self):
        m=ShortcutMonitor();m.thread=Mock();m.thread.is_alive.return_value=True;m.selection=(b'a',(0x7c,))
        with patch.object(m,'stop') as stop:m.start(b'a','F13');stop.assert_not_called()

    def test_stopping_reader_does_not_raise_in_ui(self):
        m=ShortcutMonitor();m.thread=Mock();m.thread.is_alive.return_value=True
        m.start(b'b','F13');self.assertEqual(m.status,'Stopping');self.assertTrue(m.stop_event.is_set())

    def test_unreleased_key_ownership_blocks_restart(self):
        m=ShortcutMonitor();m.injector=Mock();m.injector.held=[0x7c]
        m.start(b'a','F13');self.assertIsNone(m.thread);self.assertIn('release failed',m.status)

    def test_identity_evidence_survives_missing_properties(self):
        g=RuntimeGuard(threading.Event())
        with patch('runtime_guard.devices',side_effect=[[dict(path=b'a',container_id='C',serial_number='S')],[dict(path=b'a')],[dict(path=b'a',container_id='D')]]):
            g.resolve();g.resolve();self.assertEqual(g.identity['container_id'],'C')
            with self.assertRaises(RuntimeError):g.resolve()

    def test_unknown_identity_is_not_ah_off(self):
        g=RuntimeGuard(threading.Event());g.last_ah=0
        self.assertNotIn('AH OFF',g.paused_status())
        g.connection='confirmed';self.assertIn('AH OFF',g.paused_status())

    def test_refresh_serializes_whole_snapshot(self):
        g=RuntimeGuard(threading.Event());entered=threading.Event();release=threading.Event();second=threading.Event()
        def first():
            entered.set();self.assertTrue(release.wait(2))
        with patch.object(g,'_refresh',side_effect=first):
            t=threading.Thread(target=g.refresh);t.start();self.assertTrue(entered.wait(2))
            def next_query():g.refresh();second.set()
            u=threading.Thread(target=next_query);u.start()
            self.assertFalse(second.wait(.05));release.set();t.join(2);u.join(2)
        self.assertTrue(second.is_set())

    def test_battery_old_target_result_discarded_while_paused(self):
        m=BatteryMonitor();m.preferred=b'a';m.busy=True
        m.queue.put((0,(b'a','ready',{'percent':80},100,10)))
        m.tick(paused=True,preferred=b'b')
        self.assertIsNone(m.value);self.assertIsNone(m.path);self.assertEqual(m.state,'waiting');self.assertFalse(m.busy)

    def test_battery_return_to_same_target_rejects_old_generation(self):
        m=BatteryMonitor();m.preferred=b'a';m.busy=True
        m.tick(paused=True,preferred=b'b');m.tick(paused=True,preferred=b'a')
        m.queue.put((0,(b'a','ready',{'percent':80},100,10)))
        m.tick(paused=True,preferred=b'a');self.assertIsNone(m.value)

    def test_process_identity_single_handle(self):
        # Exercise Windows API, and ensure it no longer reopens PID through cpu_times.
        with patch('process_list.cpu_times',side_effect=AssertionError('second handle')):
            identity=process_identity(os.getpid())
        self.assertIsNotNone(identity);self.assertGreater(identity[1],0)

if __name__=='__main__':unittest.main()
