import threading,unittest
from unittest.mock import patch
from runtime_guard import RuntimeGuard,DeviceTemporarilyAbsent

class ReconnectTests(unittest.TestCase):
    def guard(self):
        g=RuntimeGuard(threading.Event())
        g.identity={'path':b'a','container_id':'C'}
        g.output={'index':1,'name':'dongle','container_id':'C','maxOutputChannels':4}
        return g
    def test_established_absence_is_legacy_retryable(self):
        g=self.guard()
        with patch('runtime_guard.devices',return_value=[]):
            with self.assertRaises(DeviceTemporarilyAbsent):g.resolve()
        self.assertFalse(g.allow_output())
    def test_initial_or_ambiguous_identity_is_not_retryable_io(self):
        for g,rows in ((RuntimeGuard(threading.Event()),[]),(self.guard(),[{'path':b'a','container_id':'other'}])):
            with patch('runtime_guard.devices',return_value=rows):
                with self.assertRaises(RuntimeError):g.resolve()
    def test_audio_reenumeration_missing_but_not_ambiguous_retries(self):
        g=self.guard();g.ah=1
        with patch.object(g,'refresh'):
            with self.assertRaises(DeviceTemporarilyAbsent):g.before_output([])
            with self.assertRaises(RuntimeError):g.before_output([g.output,dict(g.output,index=2)])
    def test_stop_cancels_reconnect(self):
        g=self.guard();g.stop.set()
        with self.assertRaises(KeyboardInterrupt):g.before_output([])
    def test_long_absence_waits_without_retry_limit(self):
        g=self.guard();waiting=[]
        with patch('runtime_guard.devices',side_effect=[[]]*40+[[g.identity]]),patch.object(g.stop,'wait',return_value=False) as wait:
            g.wait_for_return(lambda:waiting.append(True))
        self.assertEqual(len(waiting),40)
        self.assertEqual(wait.call_count,40)
        self.assertTrue(all(call.args==(30,) for call in wait.call_args_list))
        self.assertFalse(g.reconnect_waiting.is_set())
        self.assertEqual(g.output['container_id'],'C')
    def test_manual_stop_cancels_automatic_resume(self):
        g=self.guard()
        with patch('runtime_guard.devices',return_value=[]),patch.object(g.stop,'wait',side_effect=lambda _:g.stop.set()):
            with self.assertRaises(KeyboardInterrupt):g.wait_for_return(lambda:None)
    def test_wait_does_not_adopt_other_device(self):
        g=self.guard()
        with patch('runtime_guard.devices',return_value=[{'path':b'b','container_id':'OTHER'}]):
            with self.assertRaises(RuntimeError):g.wait_for_return(lambda:None)
        self.assertEqual(g.connection,'absent')
        self.assertFalse(g.allow_output())
    def test_wait_stops_when_selected_process_exits(self):
        g=self.guard();g.pid=42;g.process=('original',1)
        with patch('runtime_guard.process_identity',return_value=None):
            with self.assertRaises(RuntimeError):g.wait_for_return(lambda:None)
    def test_initial_start_does_not_arm_auto_resume(self):
        g=RuntimeGuard(threading.Event())
        with patch.object(g,'resolve') as resolve:
            g.wait_for_return(lambda:self.fail('Not previously connected'))
        resolve.assert_not_called()
    def test_same_container_returns_and_off_still_blocks(self):
        g=self.guard()
        def refresh():g.ah=1;g.connection='confirmed';g.last_ah=1
        with patch.object(g,'refresh',side_effect=refresh),patch.object(threading.Thread,'start'):
            row=dict(g.output,index=7)
            self.assertEqual(g.before_output([row])['index'],7)
        def off():g.ah=0;g.last_ah=0
        with patch.object(g,'refresh',side_effect=off):
            with self.assertRaises(RuntimeError):g.before_output([row])
        self.assertFalse(g.allow_output())

if __name__=='__main__':unittest.main()
