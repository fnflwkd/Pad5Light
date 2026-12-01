"""Host-only live-adapter contracts with fake renderer/control and real PCM API."""
from dataclasses import replace
import threading
import time
from types import SimpleNamespace
import unittest

from bridge_capture_engine import BridgeCaptureEngine
from bridge_live_output import BridgeLiveOutputAdapter
from bridge_output import BridgeDeviceAbsent
from bridge_pipeline import BridgePcmBlock
from core import Controls
from scripts.bridge_simulation import ManualClock, SyntheticCapture, capture_device
from studio_pipeline import StudioSettings
from xinput_capture import CaptureConfig, CapturePacket


class HostTransport:
    def __init__(self):
        self.row = dict(endpoint_id='bridge-render', container_id='container', name='DS5 Bridge',
                        mix_rate=48000, mix_channels=4, channel_mask=0x33)
        self.calls = []
        self.cancel = threading.Event()
        self.opened = False
        self.pending = False
        self.fail_close = False
        self.fail_open = False
        self.observe_error = None
        self.open_hook = lambda:None
        self.write_hook = lambda:None
        self.observe_hook = lambda:None
        self.accepted = None
        self.writes = []

    def check_binding(self):
        self.calls.append('observe')
        self.observe_hook()
        if self.observe_error:raise self.observe_error
        return dict(self.row)
    def open(self):
        self.calls.append('open')
        self.open_hook()
        if self.cancel.is_set():raise RuntimeError('Host open cancelled')
        self.opened = self.pending = True
        if self.fail_open:raise OSError('Partial host open failed')
        return self
    def write(self, pcm, *, before_write=None):
        self.calls.append('write')
        if before_write is not None:before_write()
        self.write_hook()
        if self.cancel.is_set():raise RuntimeError('Host write cancelled')
        self.writes.append(pcm)
        return len(pcm)//8 if self.accepted is None else self.accepted
    def request_stop(self):self.cancel.set()
    def close(self):
        self.calls.append('close')
        if self.fail_close:return False
        self.opened = self.pending = False
        return True
    def snapshot(self):
        return SimpleNamespace(host_closed=not self.opened and not self.pending,
                               cleanup_pending=self.pending, error='missing host close' if self.pending else '',
                               cleanup_error='')


class LiveAdapterTests(unittest.TestCase):
    def setUp(self):
        self.clock = ManualClock()
        self.transport = HostTransport()
        self.adapter = BridgeLiveOutputAdapter(self.transport, input_timeout=.25, clock=self.clock)
        self.block = BridgePcmBlock(b'\0\0\0\0\x10\0\x20\0'*48, 48)
        self.releases = []

    def tearDown(self):
        for release in self.releases:release.set()
        self.transport.fail_close = False
        self.adapter.close()

    def start(self):
        validation = self.adapter.revalidate()
        self.assertTrue(validation)
        token = self.adapter.start(validation)
        self.assertIsNotNone(token, self.adapter.snapshot())
        return token

    def gate(self):
        entered, release = threading.Event(), threading.Event()
        self.releases.append(release)
        def block():
            entered.set()
            if not release.wait(3):raise TimeoutError('Test gate')
        return entered, release, block

    def test_construction_and_revalidate_do_not_open_or_claim_firmware_guarantees(self):
        self.assertEqual(self.transport.calls, [])
        self.assertTrue(self.adapter.revalidate())
        self.assertEqual(self.transport.calls, ['observe'])
        state = self.adapter.snapshot()
        self.assertFalse(state.simulated)
        self.assertIsNone(state.firmware_queue_flushed)
        self.assertIsNone(state.physical_zero_confirmed)

    def test_missing_or_changed_format_fails_without_default_output(self):
        for key, value in [('endpoint_id',''), ('container_id',''), ('name',''),
                           ('mix_rate',44100), ('mix_channels',2), ('channel_mask',3)]:
            original = self.transport.row[key]
            self.transport.row[key] = value
            self.assertFalse(self.adapter.revalidate())
            self.assertNotIn('open', self.transport.calls)
            self.transport.row[key] = original

    def test_temporary_settings_are_rejected_before_open(self):
        validation = self.adapter.revalidate()
        with self.assertRaises(ValueError):self.adapter.start(validation, temporary_settings=True)
        self.assertNotIn('open', self.transport.calls)

    def test_copied_validation_and_old_tokens_never_authorize_output(self):
        validation = self.adapter.revalidate()
        self.assertIsNone(self.adapter.start(replace(validation)))
        token = self.adapter.start(validation)
        self.assertFalse(self.adapter.submit(replace(token), self.block))
        self.assertTrue(self.adapter.close())
        self.assertFalse(self.adapter.submit(token, self.block))
        self.assertEqual(self.transport.writes, [])

    def test_same_timestamp_fragments_keep_original_expiry(self):
        token = self.start()
        source_time = self.clock()-.1
        self.assertTrue(self.adapter.submit(token, self.block, captured_at=source_time))
        self.clock.advance(.05)
        self.assertTrue(self.adapter.submit(token, self.block, captured_at=source_time))
        self.clock.advance(.101)
        self.assertFalse(self.adapter.poll(token))
        self.assertEqual(self.adapter.snapshot().reason, 'stale_input')
        self.assertTrue(self.adapter.snapshot().host_closed)
        self.assertEqual(len(self.transport.writes), 2)

    def test_no_input_polls_expire_and_close_owned_host_stream(self):
        token = self.start()
        self.clock.advance(.251)
        self.assertFalse(self.adapter.poll(token))
        self.assertTrue(self.adapter.snapshot().host_closed)
        self.assertEqual(self.transport.writes, [])

    def test_future_and_out_of_order_capture_are_rejected(self):
        token = self.start()
        self.assertTrue(self.adapter.submit(token, self.block, captured_at=self.clock()-.05))
        self.assertFalse(self.adapter.submit(token, self.block, captured_at=self.clock()-.1))
        self.assertEqual(len(self.transport.writes),1)
        self.assertEqual(self.adapter.snapshot().reason,'invalid_input')

    def test_captured_audio_expired_during_host_write_is_stopped(self):
        token = self.start()
        self.transport.write_hook = lambda:self.clock.advance(.251)
        self.assertFalse(self.adapter.submit(token,self.block,captured_at=self.clock()))
        self.assertEqual(len(self.transport.writes),1)  # Already accepted I/O is not undone.
        self.assertTrue(self.adapter.snapshot().host_closed)
        self.assertIsNone(self.adapter.snapshot().firmware_queue_flushed)

    def test_partial_frame_acceptance_stops_without_resubmission(self):
        token=self.start()
        self.transport.accepted=47
        self.assertFalse(self.adapter.submit(token,self.block,captured_at=self.clock()))
        self.assertEqual(len(self.transport.writes),1)
        self.assertIn('Partial',self.adapter.snapshot().error)

    def test_device_absence_and_binding_change_stop_without_fallback(self):
        for absent in (False, True):
            transport=HostTransport()
            adapter=BridgeLiveOutputAdapter(transport,input_timeout=.25,clock=self.clock)
            token=adapter.start(adapter.revalidate())
            if absent:transport.observe_error=BridgeDeviceAbsent('Selected device absent')
            else:transport.row['endpoint_id']='replacement-endpoint'
            self.assertFalse(adapter.poll(token))
            self.assertTrue(adapter.snapshot().host_closed)
            self.assertEqual(transport.calls.count('open'),1)
            self.assertIsNone(adapter.snapshot().owner_generation)

    def test_partial_open_and_failed_close_keep_same_owner_until_retry(self):
        self.transport.fail_open=self.transport.fail_close=True
        self.assertIsNone(self.adapter.start(self.adapter.revalidate()))
        owner=self.adapter.snapshot().owner_generation
        self.assertIsNotNone(owner)
        self.assertTrue(self.adapter.snapshot().cleanup_pending)
        self.assertFalse(self.adapter.revalidate())
        self.assertFalse(self.adapter.close())
        self.assertEqual(self.adapter.snapshot().owner_generation,owner)
        self.transport.fail_close=False
        self.assertTrue(self.adapter.close())
        self.assertTrue(self.adapter.snapshot().host_closed)

    def test_stop_during_observation_cannot_publish_late_validation(self):
        entered,release,hook=self.gate()
        self.transport.observe_hook=hook
        result=[]
        worker=threading.Thread(target=lambda:result.append(self.adapter.revalidate()))
        worker.start()
        self.assertTrue(entered.wait(1))
        self.adapter.request_stop()
        release.set();worker.join(1)
        self.assertEqual(result,[False])
        self.assertNotIn('open',self.transport.calls)

    def test_stop_during_open_reclaims_partial_host_before_new_session(self):
        validation=self.adapter.revalidate()
        entered,release,hook=self.gate()
        self.transport.open_hook=hook
        result=[]
        worker=threading.Thread(target=lambda:result.append(self.adapter.start(validation)))
        worker.start();self.assertTrue(entered.wait(1))
        self.adapter.request_stop()
        self.assertFalse(self.adapter.snapshot().ready)
        release.set();worker.join(1)
        self.assertEqual(result,[None])
        self.assertTrue(self.adapter.snapshot().host_closed)

    def test_stop_during_write_blocks_late_submission_and_closes(self):
        token=self.start()
        entered,release,hook=self.gate()
        self.transport.write_hook=hook
        result=[]
        worker=threading.Thread(target=lambda:result.append(self.adapter.submit(token,self.block,captured_at=self.clock())))
        worker.start();self.assertTrue(entered.wait(1))
        self.adapter.request_stop()
        release.set();worker.join(1)
        self.assertEqual(result,[False])
        self.assertTrue(self.adapter.close())
        self.assertEqual(self.transport.writes,[])

    def test_real_capture_engine_calls_one_pipeline_and_rejects_feedback(self):
        source=capture_device()
        calls=[]
        class Pipeline:
            def __init__(self,*_args):pass
            def process(inner,pcm,*,sample_rate):
                calls.append(len(pcm))
                return self.block
        capture=SyntheticCapture(CaptureConfig(expected_device=source),packet_factory=lambda _i:
                                 CapturePacket(b'\x10\0\x20\0'*48,self.clock()-.05,48000,2))
        engine=BridgeCaptureEngine(self.transport,input_timeout=.25,max_packet_frames=4800,
            output_factory=BridgeLiveOutputAdapter,capture_factory=lambda _config:capture,
            pipeline_factory=Pipeline,clock=self.clock)
        request=engine.prepare(CaptureConfig(expected_device=source),Controls(),StudioSettings())
        token=engine.start(request)
        self.assertIsNotNone(token,engine.snapshot())
        self.assertEqual(engine.step(token),self.block)
        self.assertEqual(calls,[48])
        self.assertEqual(self.transport.writes,[self.block.data])
        self.assertTrue(engine.close())
        feedback=HostTransport()
        feedback.row['endpoint_id']=source['endpoint_id']
        rejected=BridgeCaptureEngine(feedback,input_timeout=.25,max_packet_frames=4800,
            output_factory=BridgeLiveOutputAdapter,clock=self.clock)
        self.assertIsNone(rejected.prepare(CaptureConfig(expected_device=source)))
        self.assertNotIn('open',feedback.calls)


if __name__=='__main__':unittest.main()
