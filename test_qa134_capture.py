"""Reproduction of standalone audio ownership failures using the real legacy loop."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
import audio
from core import Controls

ROWS = [dict(index=1, name='Input', hostApi=0, isLoopbackDevice=True,
             maxInputChannels=2, maxOutputChannels=0, defaultSampleRate=48000,
             endpoint_id='input'),
        dict(index=2, name='Output', hostApi=0, maxInputChannels=0,
             maxOutputChannels=4, defaultSampleRate=48000,
             endpoint_id='output', container_id='studio')]

class Guard:
    connection='confirmed'; error=None; ah=1; last_ah=1
    def __init__(self, *args, **kwargs): pass
    def expect_input(self, row): pass
    def before_input(self, *args): pass
    def before_output(self, *args): return ROWS[1]
    def wait_for_return(self, callback): pass
    def allow_output(self): return True
    def close(self): pass

class AudioOwnershipTests(unittest.TestCase):
    def setUp(self):
        pending=patch('audio._PENDING',set());pending.start();self.addCleanup(pending.stop)
    def run_engine(self, backend):
        engine = audio.Engine('Input', 'Output', Controls(bypass=True))
        with patch('audio.bridge_conflict'), patch('audio.devices', return_value=ROWS), \
             patch('audio.attach_endpoint_ids', side_effect=lambda rows: rows), \
             patch('audio.RuntimeGuard', Guard), patch('audio.pa.PyAudio', backend):
            engine._worker()
        return engine

    def test_enumeration_failure_terminates_allocated_portaudio(self):
        contexts=[]
        class Backend:
            def __init__(self): contexts.append(self); self.closed=False
            def get_host_api_info_by_type(self, kind): raise RuntimeError('enumeration failed')
            def terminate(self): self.closed=True
        engine=self.run_engine(Backend)
        self.assertIn('enumeration failed', engine.status)
        self.assertTrue(contexts[0].closed, 'allocated PyAudio owner was abandoned')

    def test_cleanup_failure_blocks_legacy_reopen(self):
        contexts=[]
        class Stream:
            def get_input_latency(self): return 0
            def get_output_latency(self): return 0
            def get_read_available(self): return 480
            def read(self,n,**kw): return bytes(n*4)
            def write(self,data,**kw):
                if len(contexts)>1: raise KeyboardInterrupt()
                raise OSError('lost endpoint')
            def stop_stream(self): pass
            def close(self): raise OSError('close failed')
        class Backend:
            def __init__(self): contexts.append(self)
            def get_host_api_info_by_type(self,kind): return {'index':0}
            def get_device_info_generator(self): return iter(ROWS)
            def get_device_info_by_index(self,index): return ROWS[index-1]
            def open(self,**kwargs): return Stream()
            def terminate(self): raise OSError('terminate failed')
        engine=self.run_engine(Backend)
        self.assertEqual(len(contexts),1,'new audio context opened while old cleanup failed')
        self.assertGreater(engine.errors,0)




class CaptureFailureMatrix(unittest.TestCase):
    def setUp(self):
        self.contexts=[];self.streams=[];self.engine=None
        self.fail_close=False;self.fail_stop=False;self.fail_terminate=False
        self.fail_latency=False;self.stop_during_open=False
        self.observations=[]
        case=self
        class Stream:
            def __init__(self, kwargs):self.kwargs=kwargs;self.closed=False;self.closes=0;case.streams.append(self)
            def get_input_latency(self):
                if case.fail_latency:raise RuntimeError('latency unavailable')
                return 0
            def get_output_latency(self):return 0
            def get_read_available(self):return 480
            def read(self,n,**kwargs):return bytes(n*4)
            def write(self,data,**kwargs):
                case.observations.append((case.engine.phase,case.engine.active_streams()))
                raise KeyboardInterrupt()
            def stop_stream(self):
                if case.fail_stop:raise OSError('stop failed')
            def close(self):
                self.closes+=1
                if case.fail_close:raise OSError('close failed')
                self.closed=True
        class Backend:
            def __init__(self):self.closed=False;case.contexts.append(self)
            def get_host_api_info_by_type(self,kind):return {'index':0}
            def get_device_info_generator(self):return iter(ROWS)
            def get_device_info_by_index(self,index):return ROWS[index-1]
            def open(self,**kwargs):
                case.observations.append((case.engine.phase,case.engine.active_streams()))
                stream=Stream(kwargs)
                if case.stop_during_open:case.engine.stop_event.set()
                return stream
            def terminate(self):
                if case.fail_terminate:raise OSError('terminate failed')
                self.closed=True
        self.Backend=Backend
        for target,value in [('audio._PENDING',set()),('audio.bridge_conflict',lambda:None),
                ('audio.devices',lambda:ROWS),('audio.attach_endpoint_ids',lambda rows:rows),
                ('audio.RuntimeGuard',Guard),('audio.pa.PyAudio',Backend)]:
            context=patch(target,value);context.start();self.addCleanup(context.stop)
    def run_engine(self):
        self.engine=audio.Engine('Input','Output',Controls(bypass=True))
        self.engine.phase='starting';self.engine._worker();return self.engine
    def test_stop_error_still_closes_streams_and_context(self):
        self.fail_stop=True;self.run_engine()
        self.assertTrue(all(s.closed for s in self.streams))
        self.assertTrue(all(c.closed for c in self.contexts))
        self.assertFalse(audio.pending_cleanup())
    def test_latency_failure_closes_the_unpublished_stream(self):
        self.fail_latency=True;engine=self.run_engine()
        self.assertEqual(len(self.streams),1)
        self.assertTrue(self.streams[0].closed)
        self.assertTrue(self.contexts[0].closed)
        self.assertIn('latency unavailable',engine.status)
    def test_stop_during_open_never_creates_output(self):
        self.stop_during_open=True;engine=self.run_engine()
        self.assertEqual(len(self.streams),1)
        self.assertTrue(self.streams[0].kwargs.get('input'))
        self.assertTrue(self.streams[0].closed)
        self.assertEqual(engine.blocks,0)
        self.assertFalse(audio.pending_cleanup())
    def test_running_requires_live_input_output_pair(self):
        engine=self.run_engine()
        self.assertEqual(self.observations,[('starting',{'input':0,'output':0}),
            ('starting',{'input':1,'output':0}),('running',{'input':1,'output':1})])
        self.assertEqual(engine.active_streams(),{'input':0,'output':0})
    def test_close_failure_is_retained_across_engine_instances_and_retry(self):
        self.fail_close=True;original=self.run_engine()
        self.assertTrue(audio.pending_cleanup())
        self.assertTrue(original.stats()['cleanup_pending'])
        self.assertIn('close failed',original.status)
        self.run_engine()
        self.assertEqual(len(self.contexts),1,'new engine bypassed retained audio owner')
        self.assertFalse(self.contexts[0].closed)
        self.fail_close=False
        self.assertEqual(audio.recover_pending(),1)
        self.assertEqual(audio.recover_pending(),0)
        self.assertTrue(self.contexts[0].closed)
        self.assertEqual(original.active_streams(),{'input':0,'output':0})
        self.run_engine();self.assertEqual(len(self.contexts),2)
    def test_terminate_failure_retains_context_after_streams_close(self):
        self.fail_terminate=True;engine=self.run_engine()
        self.assertTrue(all(s.closed for s in self.streams))
        self.assertTrue(audio.pending_cleanup())
        self.assertEqual(engine.active_streams(),{'input':0,'output':0})
        closes=[s.closes for s in self.streams]
        self.fail_terminate=False;audio.recover_pending()
        self.assertEqual([s.closes for s in self.streams],closes)
        self.assertTrue(self.contexts[0].closed)
    def test_device_enumeration_cleanup_failure_is_retained(self):
        # Call the real inventory function without touching a physical endpoint.
        self.fail_terminate=True
        with patch('audio.devices',self._real_devices):
            with self.assertRaisesRegex(OSError,'terminate failed'):audio.devices()
        self.assertTrue(audio.pending_cleanup())
        self.fail_terminate=False;audio.recover_pending()
        self.assertFalse(audio.pending_cleanup())
        self.assertTrue(self.contexts[0].closed)

# Capture this callable before per-test patches replace it.
CaptureFailureMatrix._real_devices=staticmethod(audio.devices)



class ProcessStartupIdentityTests(unittest.TestCase):
    def test_pid_reuse_during_helper_start_is_blocked_and_reported(self):
        identity=[('original.exe',100)];opened=[];closed=[]
        class Capture:
            def __init__(self,pid,channels):identity[0]=('different.exe',200)
            def close(self):closed.append(True)
            def stop_stream(self):self.close()
        class Backend:
            def get_host_api_info_by_type(self,kind):return {'index':0}
            def get_device_info_generator(self):return iter(ROWS)
            def get_device_info_by_index(self,index):return ROWS[index-1]
            def open(self,**kwargs):opened.append(kwargs);raise AssertionError('must not open output for changed PID')
            def terminate(self):pass
        with patch('audio._PENDING',set()),patch('audio.bridge_conflict'), \
             patch('audio.devices',return_value=ROWS),patch('audio.pa.PyAudio',Backend), \
             patch('audio.attach_endpoint_ids',side_effect=lambda rows:rows), \
             patch('audio.ProcessCaptureStream',Capture),patch('process_audio.recover_pending'), \
             patch('runtime_guard.process_identity',side_effect=lambda pid:identity[0]), \
             patch('runtime_guard.devices',return_value=[dict(path=b'fake',container_id='studio')]), \
             patch('runtime_guard.run_device') as query:
            engine=audio.Engine(output_name='Output',controls=Controls(bypass=True),
                process_pid=123,expected_process=identity[0]);engine._worker()
        self.assertEqual(opened,[])
        self.assertTrue(closed)
        query.assert_not_called()
        self.assertIn('identity changed',engine.status)



class CaptureFinalizerTests(unittest.TestCase):
    def test_process_close_failure_does_not_skip_other_owner_or_hide_audio_error(self):
        from unittest.mock import Mock
        engine=audio.Engine(process_pid=123)
        engine.process_stream=Mock(cleanup_complete=False)
        engine.process_stream.close.side_effect=RuntimeError('primary process close failed')
        def stopped_audio():
            engine.status='오디오 정리 미확인: output close failed';engine.errors=1
        with patch.object(engine,'_run',side_effect=stopped_audio), \
             patch('process_audio.recover_pending',side_effect=RuntimeError('other process close failed')) as retry:
            engine._worker()
        retry.assert_called_once()
        self.assertIn('output close failed',engine.status)
        self.assertIn('primary process close failed',engine.status)
        self.assertIn('other process close failed',engine.status)
        self.assertEqual(engine.errors,2)
    def test_final_process_retry_success_confirms_cleanup(self):
        from unittest.mock import Mock
        engine=audio.Engine(process_pid=123)
        stream=engine.process_stream=Mock(cleanup_complete=False)
        stream.close.side_effect=RuntimeError('transient close failed')
        def retry():stream.cleanup_complete=True
        with patch.object(engine,'_run'),patch('process_audio.recover_pending',side_effect=retry) as recover:
            engine._worker()
        recover.assert_called_once()
        self.assertEqual(engine.errors,0)
        self.assertNotIn('transient close failed',engine.status)

if __name__=='__main__':unittest.main(verbosity=2)
