"""Production Bridge composition with fake OS APIs, never physical device I/O."""
import struct
import threading
import unittest
from unittest.mock import patch

from bridge_control import parse_device_state
from bridge_live_device import BridgeDeviceTransport, LiveBridgeCaptureEngine
from bridge_live_output import BridgeLiveOutputAdapter
from bridge_live_self_test import SyntheticBridgeDevice, synthetic_live_bridge_self_test
from scripts.bridge_simulation import capture_device
from xinput_capture import CaptureConfig


class LiveDeviceTests(unittest.TestCase):
    def setUp(self):
        self.fixture=SyntheticBridgeDevice()
        self.engines=[]
        self.releases=[]

    def tearDown(self):
        for release in self.releases:release.set()
        self.fixture.fail_control_close=self.fixture.fail_render_close=False
        self.fixture.fail_write=self.fixture.fail_stop_once=False
        for engine in self.engines:
            # A failed internal cleanup must first be reported to its owner.
            engine.close()
            engine.close()

    def engine(self, *, live_capture=False, capture_name=None):
        if live_capture:
            engine=LiveBridgeCaptureEngine(self.fixture.transport(),input_timeout=.25,
                max_packet_frames=4800,capture_name=capture_name,output_factory=BridgeLiveOutputAdapter,
                capture_factory=self.fixture.capture_factory,pipeline_factory=self.fixture.pipeline_factory,
                clock=self.fixture.clock)
        else:engine=self.fixture.engine()
        self.engines.append(engine)
        return engine

    def prepare(self,engine,config=None):
        settings=self.fixture.settings()
        request=engine.prepare(config or settings['capture'],settings['controls'],settings['studio'])
        self.assertIsNotNone(request,engine.snapshot())
        return request

    def gate(self):
        entered,release=threading.Event(),threading.Event()
        self.releases.append(release)
        def wait():
            entered.set()
            if not release.wait(4):raise TimeoutError('Synthetic OS gate')
        return entered,release,wait

    def test_frozen_helper_covers_default_factory_and_actual_owners(self):
        result=synthetic_live_bridge_self_test()
        self.assertTrue(result['passed'])
        self.assertTrue(result['production_backend_factory'])
        self.assertTrue(result['start_and_write_stop_failure_reported_before_retry'])
        self.assertFalse(result['actual_device_io'])
        self.assertIsNone(result['firmware_queue_flushed'])
        self.assertIsNone(result['physical_zero_confirmed'])

    def test_manual_raw_attestation_and_exact_target_are_required_without_io(self):
        with self.assertRaises(ValueError):BridgeDeviceTransport(self.fixture.expected)
        with self.assertRaises(ValueError):self.fixture.transport(source_endpoint_id=self.fixture.expected['endpoint_id'])
        self.assertEqual(self.fixture.events,[])
        live=self.fixture.transport()
        self.assertEqual(live.check_binding(),self.fixture.expected)
        self.assertEqual(self.fixture.events,[])
        self.assertTrue(live.close())

    def test_control_profile_refusal_prevents_audio_open_and_preserves_failed_control_close(self):
        engine=self.engine()
        request=self.prepare(engine)
        self.fixture.status[48]=1  # Xbox host mode is not this DS audio route.
        self.fixture.fail_control_close=True
        self.assertIsNone(engine.start(request))
        self.assertEqual(engine.snapshot().phase,'cleanup_failed')
        self.assertNotIn('stream_open',self.fixture.events)
        self.assertTrue(self.fixture.reports[0].opened)
        self.fixture.fail_control_close=False
        self.assertTrue(engine.close())
        self.assertFalse(self.fixture.reports[0].opened)

    def test_partial_renderer_initialization_releases_client_then_control(self):
        engine=self.engine()
        request=self.prepare(engine)
        self.fixture.fail_render_open=True
        self.assertIsNone(engine.start(request))
        self.assertEqual(engine.snapshot().phase,'stopped')
        self.assertTrue(engine.output.snapshot().host_closed)
        self.assertLess(self.fixture.events.index('audio_terminate'),self.fixture.events.index('control_close'))
        self.assertEqual(self.fixture.writes,[])

    def test_cancellation_during_control_or_renderer_open_cannot_emit_late_pcm(self):
        for gate_name in ('control_open_hook','render_open_hook'):
            with self.subTest(gate=gate_name):
                self.fixture=SyntheticBridgeDevice()
                engine=self.engine()
                request=self.prepare(engine)
                entered,release,wait=self.gate()
                setattr(self.fixture,gate_name,wait)
                result=[]
                worker=threading.Thread(target=lambda:result.append(engine.start(request)))
                worker.start()
                try:
                    self.assertTrue(entered.wait(2))
                    engine.request_stop()
                    self.assertFalse(engine.snapshot().running)
                finally:
                    release.set();worker.join(3)
                self.assertFalse(worker.is_alive())
                self.assertEqual(result,[None])
                self.assertTrue(engine.close())
                self.assertEqual(self.fixture.writes,[])
                self.assertTrue(all(not reports.opened for reports in self.fixture.reports))

    def test_live_poll_rechecks_mode_and_device_generation_without_new_input(self):
        for change in ('mode','revision','uptime','controller','endpoint'):
            with self.subTest(change=change):
                self.fixture=SyntheticBridgeDevice()
                engine=self.engine()
                token=engine.start(self.prepare(engine))
                self.assertIsNotNone(token)
                self.fixture.packet_factory=lambda _index:None
                if change=='mode':self.fixture.status[48]=1
                elif change=='revision':struct.pack_into('<H',self.fixture.status,17,6)
                elif change=='uptime':struct.pack_into('<I',self.fixture.status,21,100)
                elif change=='controller':self.fixture.identity[10:27]=b'AB:23:45:67:89:AB'
                else:self.fixture.expected['endpoint_id']='replacement-endpoint'
                self.fixture.clock.advance(.101)
                self.assertFalse(engine._transport._monitor_once())
                self.assertIsNone(engine.step(token))
                self.assertFalse(engine.snapshot().running)
                self.assertTrue(engine.output.snapshot().host_closed)
                self.assertEqual(self.fixture.writes,[])
                self.assertEqual(self.fixture.events.count('stream_open'),1)

    def test_no_input_expires_even_when_control_binding_stays_valid(self):
        engine=self.engine()
        token=engine.start(self.prepare(engine))
        self.fixture.packet_factory=lambda _index:None
        self.fixture.clock.advance(.251)
        self.assertTrue(engine._transport._monitor_once())
        self.assertIsNone(engine.step(token))
        self.assertEqual(engine.snapshot().reason,'stale_input')
        self.assertTrue(engine.output.snapshot().host_closed)

    def test_failed_stop_during_start_is_reported_before_explicit_retry(self):
        engine=self.engine()
        request=self.prepare(engine)
        self.fixture.render_open_hook=lambda:struct.pack_into('<H',self.fixture.status,17,6)
        self.fixture.fail_stop_once=True
        self.assertIsNone(engine.start(request))
        self.assertEqual(engine.snapshot().phase,'cleanup_failed')
        self.assertIsNotNone(engine.snapshot().owner_generation)
        self.assertTrue(self.fixture.reports[0].opened)
        self.assertNotIn('control_close',self.fixture.events)
        self.assertEqual(self.fixture.events.count('stream_stop'),1)
        self.assertTrue(engine.close())
        self.assertTrue(engine.output.snapshot().host_closed)

    def test_failed_stop_during_write_is_reported_before_explicit_retry(self):
        engine=self.engine()
        token=engine.start(self.prepare(engine))
        self.fixture.fail_write=self.fixture.fail_stop_once=True
        self.assertIsNone(engine.step(token))
        self.assertEqual(engine.snapshot().phase,'cleanup_failed')
        self.assertEqual(engine.snapshot().packets,0)
        self.assertTrue(self.fixture.reports[0].opened)
        self.assertNotIn('control_close',self.fixture.events)
        self.assertTrue(engine.close())

    def test_direct_close_failure_is_already_reported_so_next_close_retries(self):
        engine=self.engine()
        self.assertIsNotNone(engine.start(self.prepare(engine)))
        self.fixture.fail_stop_once=True
        self.assertFalse(engine.close())
        self.assertEqual(engine.snapshot().phase,'cleanup_failed')
        self.assertTrue(self.fixture.reports[0].opened)
        self.assertTrue(engine.close())
        self.assertFalse(self.fixture.reports[0].opened)

    def test_input_resolution_uses_explicit_name_and_terminates_enumerator_before_capture(self):
        engine=self.engine(live_capture=True,capture_name='Selected input')
        chosen=dict(capture_device(),name='Selected input',index=7)
        client=unittest.mock.Mock()
        with patch('pyaudiowpatch.PyAudio',return_value=client), \
             patch('xinput_capture._loopback_rows',return_value=[dict(chosen,name='Other'),chosen]):
            request=self.prepare(engine,CaptureConfig())
        client.terminate.assert_called_once_with()
        self.assertEqual(engine._prepared.config.expected_device,chosen)
        self.assertEqual(engine._prepared.config.device_index,7)
        self.assertEqual(self.fixture.events,[])
        self.assertIsNotNone(engine.start(request))

    def test_input_enumerator_close_failure_keeps_owner_until_explicit_retry(self):
        engine=self.engine(live_capture=True,capture_name='Selected input')
        chosen=dict(capture_device(),name='Selected input',index=7)
        client=unittest.mock.Mock()
        client.terminate.side_effect=OSError('Synthetic enumeration close failed')
        with patch('pyaudiowpatch.PyAudio',return_value=client), \
             patch('xinput_capture._loopback_rows',return_value=[chosen]):
            with self.assertRaises(OSError):engine.prepare(CaptureConfig())
        self.assertEqual(engine.snapshot().phase,'cleanup_failed')
        self.assertIs(engine._input_client,client)
        self.assertEqual(self.fixture.events,[])
        with self.assertRaisesRegex(RuntimeError,'enumeration cleanup pending'):
            engine.prepare(CaptureConfig(expected_device=capture_device()))
        self.assertIs(engine._input_client,client)
        self.assertFalse(engine.close())
        client.terminate.side_effect=None
        self.assertTrue(engine.close())
        self.assertIsNone(engine._input_client)
        self.assertFalse(engine.snapshot().cleanup_pending)

    def test_ambiguous_or_missing_capture_selection_never_opens_output(self):
        for rows in ([],[dict(capture_device(),name='Chosen')]*2):
            engine=self.engine(live_capture=True,capture_name='Chosen')
            client=unittest.mock.Mock()
            with patch('pyaudiowpatch.PyAudio',return_value=client), \
                 patch('xinput_capture._loopback_rows',return_value=rows):
                with self.assertRaises(ValueError):engine.prepare(CaptureConfig())
            client.terminate.assert_called_once_with()
        self.assertEqual(self.fixture.events,[])

    def test_stop_while_resolving_input_discards_late_preparation(self):
        engine=self.engine(live_capture=True,capture_name='Chosen')
        entered,release,wait=self.gate()
        client=unittest.mock.Mock()
        def rows(_client):
            wait()
            return [dict(capture_device(),name='Chosen')]
        results=[]
        with patch('pyaudiowpatch.PyAudio',return_value=client),patch('xinput_capture._loopback_rows',side_effect=rows):
            worker=threading.Thread(target=lambda:results.append(engine.prepare(CaptureConfig())))
            worker.start()
            try:
                self.assertTrue(entered.wait(2))
                engine.request_stop()
                self.assertFalse(client.terminate.called)
            finally:
                release.set();worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(results,[None])
        client.terminate.assert_called_once_with()
        self.assertEqual(self.fixture.events,[])

    def test_reentrant_close_cannot_terminate_an_inflight_input_enumerator(self):
        engine=self.engine(live_capture=True,capture_name='Chosen')
        client=unittest.mock.Mock()
        def rows(_client):
            self.assertFalse(engine.close())
            self.assertFalse(client.terminate.called)
            return [dict(capture_device(),name='Chosen')]
        with patch('pyaudiowpatch.PyAudio',return_value=client),patch('xinput_capture._loopback_rows',side_effect=rows):
            self.assertIsNone(engine.prepare(CaptureConfig()))
        client.terminate.assert_called_once_with()
        self.assertEqual(self.fixture.events,[])

    def test_read_only_parser_rejects_unsupported_or_competing_runtime_state(self):
        state=parse_device_state(bytes(self.fixture.status),bytes(self.fixture.identity),initial=True)
        self.assertEqual(state.firmware,(2,0,1))
        for index,value in ((5,2),(25,3),(7,0),(8,2),(12,0),(48,1),(13,99),(63,1),(20,1),(47,1),(11,1)):
            with self.subTest(index=index):
                status=bytearray(self.fixture.status);status[index]=value
                with self.assertRaises(ValueError):parse_device_state(bytes(status),bytes(self.fixture.identity),initial=True)


if __name__=='__main__':unittest.main()
