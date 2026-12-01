"""QA capture ownership merged with integrated readiness and lease semantics."""
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import patch

import audio
from core import Controls
from unified_backends import DS5Backend


class CaptureIntegrationTests(unittest.TestCase):
    def test_failed_close_is_not_ready_and_shared_retry_keeps_same_owner(self):
        rows = [dict(index=1, name='input', hostApi=0, isLoopbackDevice=True,
                     maxInputChannels=2, maxOutputChannels=0, defaultSampleRate=48000),
                dict(index=2, name='output', hostApi=0, isLoopbackDevice=False,
                     maxInputChannels=0, maxOutputChannels=4, defaultSampleRate=48000)]
        fail = [True]
        hosts, raw_streams, observations = [], [], []

        class Stream:
            def __init__(self):self.closes=0;raw_streams.append(self)
            def get_input_latency(self):return 0
            def get_output_latency(self):return 0
            def stop_stream(self):pass
            def close(self):
                if fail[0]:raise OSError('close still unconfirmed')
                self.closes+=1

        class Host:
            def __init__(self):self.terminations=0;hosts.append(self)
            def get_host_api_info_by_type(self, kind):return {'index':0}
            def get_device_info_generator(self):return iter(rows)
            def get_device_info_by_index(self,index):return rows[index-1]
            def open(self,**kwargs):return Stream()
            def terminate(self):self.terminations+=1

        backend=DS5Backend(dict(input_name='input',output_name='output',controls=Controls(bypass=True)))
        engine=backend.engine
        engine.thread=SimpleNamespace(is_alive=lambda:True)
        guard=SimpleNamespace(connection='confirmed',error=None,monitor=None,
            wait_for_return=lambda waiting:None, expect_input=lambda row:None, before_input=lambda *args:None,
            before_output=lambda *args:rows[1], close=lambda:None)

        def namespace(module):
            def run(args):
                host=module.PyAudio()
                source=host.open(input=True,input_device_index=1,channels=2,rate=48000)
                host.open(output=True,output_device_index=2,channels=4,rate=48000)
                observations.append(backend.snapshot().ready)
                with self.assertRaises(OSError):source.close()
                observations.append(backend.snapshot().ready)
                with self.assertRaises(RuntimeError):host.terminate()
                return 0
            return dict(run=run,map_stereo_to_4ch=lambda data,mode:data,
                        find_default_loopback=lambda host:1)

        with patch('audio._PENDING',set()),patch('audio.RuntimeGuard',return_value=guard), \
             patch('audio.bridge_conflict'),patch('audio.devices',return_value=rows), \
             patch('audio.attach_endpoint_ids',side_effect=lambda data:data), \
             patch('audio.pa.PyAudio',Host),patch('audio.original_namespace',namespace):
            engine._worker()
            self.assertEqual(observations,[True,False])
            self.assertTrue(engine.stop_event.is_set())
            self.assertTrue(engine.cleanup_pending)
            self.assertFalse(engine.transport_ready)
            retained=tuple(audio._PENDING)
            self.assertEqual(len(retained),1)
            self.assertIs(retained[0],engine._owned_pa[0])
            self.assertEqual(hosts[0].terminations,0)
            # A new standalone engine cannot evade the integrated retained owner.
            audio.Engine(controls=Controls(bypass=True))._worker()
            self.assertEqual(len(hosts),1)
            fail[0]=False
            self.assertEqual(audio.recover_pending(),1)
            self.assertTrue(engine.cleanup_resources())
            self.assertFalse(engine.cleanup_pending)
            self.assertFalse(audio.pending_cleanup())
            self.assertEqual(hosts[0].terminations,1)
            self.assertEqual([stream.closes for stream in raw_streams],[1,1])
            self.assertTrue(engine.stop_event.is_set())
            self.assertFalse(engine.transport_ready)

    def test_concurrent_shared_retries_do_not_double_terminate_inventory_owner(self):
        entered=threading.Event();release=threading.Event();results=[];calls=[]
        class Inventory:
            def terminate(self):
                calls.append('terminate');entered.set()
                if not release.wait(2):raise RuntimeError('test did not release owner')
        owner=Inventory()
        def recover():results.append(audio.recover_pending())
        with patch('audio._PENDING',{owner}):
            first=threading.Thread(target=recover);second=threading.Thread(target=recover)
            first.start()
            try:
                self.assertTrue(entered.wait(2))
                second.start()
                # Registry inspection remains responsive while termination waits.
                self.assertTrue(audio.pending_cleanup())
            finally:
                release.set();first.join(2)
                if second.ident is not None:second.join(2)
            self.assertFalse(first.is_alive());self.assertFalse(second.is_alive())
            self.assertEqual(calls,['terminate'])
            self.assertEqual(sorted(results),[0,1])


if __name__=='__main__':unittest.main()
