"""Studio-style real renderer boundary with fake Core Audio and PortAudio only."""
from copy import deepcopy
import threading
import unittest

import pyaudiowpatch as pa

from bridge_audio_transport import (BridgeAudioTransport, BridgeRenderCancelled,
                                    BridgeRenderChanged, list_bridge_render_devices,
                                    validate_render_selection)


def selection():
    return dict(name='Selected Bridge Audio', endpoint_id='render-one', container_id='board-container',
                mix_channels=4, mix_rate=48000, channel_mask=0x33, maxOutputChannels=4,
                index=77, hostApi=9, defaultSampleRate=48000)


class World:
    def __init__(self):
        self.expected = selection()
        self.endpoints = [dict(id='render-one', name=self.expected['name'], container_id='board-container',
                               mix_channels=4, mix_rate=48000, channel_mask=0x33)]
        self.rows = [dict(name=self.expected['name'], index=2, hostApi=9, maxOutputChannels=4,
                         maxInputChannels=0, defaultSampleRate=48000)]
        self.complete = True
        self.events = []
        self.fail_stop = self.fail_close = self.fail_terminate = False
        self.fail_open = self.fail_write = self.supported = None
        self.open_hook = self.write_hook = None
        self.clients = []

    def snapshot(self, include_sessions):
        assert include_sessions is False
        self.events.append('snapshot')
        return dict(complete=self.complete, endpoints=deepcopy(self.endpoints))

    def factory(self):
        outer = self
        self.events.append('create')
        class Stream:
            def write(self, data, **kwargs):
                outer.events.append(('write', data, kwargs))
                if outer.write_hook:outer.write_hook()
                if outer.fail_write:raise OSError(outer.fail_write)
            def stop_stream(self):
                outer.events.append('stop')
                if outer.fail_stop:raise OSError('stop-failed')
            def close(self):
                outer.events.append('close')
                if outer.fail_close:raise OSError('close-failed')
        class Client:
            def get_host_api_info_by_type(self, api):
                assert api == pa.paWASAPI
                return dict(index=9)
            def get_device_info_generator(self):return iter(deepcopy(outer.rows))
            def is_format_supported(self, rate, **kwargs):
                outer.events.append(('format', rate, kwargs))
                return True if outer.supported is None else outer.supported
            def open(self, **kwargs):
                outer.events.append(('open', kwargs))
                if outer.open_hook:outer.open_hook()
                if outer.fail_open:raise OSError(outer.fail_open)
                return Stream()
            def terminate(self):
                outer.events.append('terminate')
                if outer.fail_terminate:raise OSError('terminate-failed')
        client = Client()
        self.clients.append(client)
        return client

    def transport(self, **kwargs):
        return BridgeAudioTransport(self.expected, client_factory=self.factory,
                                    endpoint_reader=self.snapshot, **kwargs)


class RenderTransportTests(unittest.TestCase):
    def test_construct_restore_and_listing_never_open_a_stream(self):
        w = World()
        transport = w.transport()
        self.assertEqual(w.events, [])
        self.assertTrue(transport.snapshot().host_closed)
        rows = list_bridge_render_devices(client_factory=w.factory, endpoint_reader=w.snapshot)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['endpoint_id'], 'render-one')
        self.assertEqual(rows[0]['index'], 2)
        self.assertFalse(any(isinstance(event, tuple) and event[0] in ('open', 'write') for event in w.events))
        self.assertEqual(w.events[-1], 'terminate')

    def test_open_uses_current_exact_selection_and_original_studio_audio_format(self):
        w = World(); t = w.transport()
        self.addCleanup(t.close)
        t.open()
        call = next(event[1] for event in w.events if isinstance(event, tuple) and event[0] == 'open')
        self.assertEqual(call, dict(format=pa.paInt16, channels=4, rate=48000,
                                    frames_per_buffer=480, output=True, output_device_index=2))
        data = b'\0\0\0\0\x01\0\xff\xff' * 480
        self.assertEqual(t.write(data), 480)
        self.assertEqual(t.snapshot().frames_written, 480)
        self.assertTrue(t.close())
        self.assertTrue(t.snapshot().host_closed)
        self.assertIsNone(t.snapshot().firmware_queue_flushed)
        self.assertIsNone(t.snapshot().physical_zero_confirmed)
        self.assertEqual(w.events[-3:], ['stop', 'close', 'terminate'])

    def test_missing_default_wrong_format_and_loopback_selection_rejected(self):
        for change in ({'endpoint_id': ''}, {'container_id': ''}, {'container_id': '{0000-0000}'},
                       {'mix_channels': 2}, {'mix_rate': 44100}, {'channel_mask': None},
                       {'maxOutputChannels': 8}, {'isLoopbackDevice': True}, {'mix_channels': True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_render_selection(dict(selection(), **change))
        with self.assertRaises(ValueError):BridgeAudioTransport(None)

    def test_source_endpoint_feedback_rejected_without_io(self):
        w = World()
        with self.assertRaisesRegex(ValueError, '자기 캡처'):
            w.transport(source_endpoint_id='render-one')
        self.assertEqual(w.events, [])

    def test_duplicate_core_audio_name_or_portaudio_peer_is_not_guessed(self):
        for target in ('core', 'portaudio'):
            w = World()
            if target == 'core':w.endpoints.append(dict(w.endpoints[0], id='other-render'))
            else:w.rows.append(dict(w.rows[0], index=3))
            t = w.transport()
            with self.subTest(target=target), self.assertRaises(BridgeRenderChanged):t.open()
            self.assertTrue(t.close())
            self.assertTrue(t.snapshot().host_closed)
            self.assertFalse(any(isinstance(e, tuple) and e[0] == 'open' for e in w.events))

    def test_partial_enumeration_and_absent_identity_do_not_fall_back(self):
        for field in ('incomplete', 'absent', 'container', 'format', 'name'):
            w = World(); t = w.transport()
            if field == 'incomplete':w.complete = False
            elif field == 'absent':w.endpoints[0]['id'] = 'reconnected-different-id'
            elif field == 'container':w.endpoints[0]['container_id'] = 'another-device'
            elif field == 'format':w.endpoints[0]['mix_rate'] = 96000
            else:w.endpoints[0]['name'] = 'renamed'
            with self.subTest(field=field), self.assertRaises(BridgeRenderChanged):t.open()
            self.assertNotIn('create', w.events)

    def test_format_rejection_never_opens_and_keeps_explicit_error(self):
        w = World();w.supported = False;t = w.transport()
        with self.assertRaises(BridgeRenderChanged):t.open()
        self.assertIn('PCM16', t.snapshot().error)
        self.assertTrue(t.snapshot().cleanup_pending)
        self.assertNotIn('terminate', w.events)
        self.assertTrue(t.close())
        self.assertTrue(t.snapshot().host_closed)
        self.assertEqual(w.events[-1], 'terminate')

    def test_open_failure_cleanup_failure_retains_host_for_retry(self):
        w = World();w.fail_open = 'open-failed';w.fail_terminate = True;t = w.transport()
        with self.assertRaisesRegex(OSError, 'open-failed'):t.open()
        self.assertTrue(t.snapshot().cleanup_pending)
        self.assertIn('open-failed', t.snapshot().error)
        self.assertNotIn('terminate', w.events)
        self.assertFalse(t.close())
        self.assertIn('terminate-failed', t.snapshot().cleanup_error)
        w.fail_terminate = False
        self.assertTrue(t.close())
        self.assertTrue(t.snapshot().host_closed)
        with self.assertRaises(BridgeRenderCancelled):t.open()

    def test_stream_close_failure_retains_stream_and_does_not_terminate_underneath(self):
        w = World();t = w.transport();t.open();w.fail_close = True
        self.assertFalse(t.close())
        self.assertTrue(t.snapshot().cleanup_pending)
        self.assertFalse(t.snapshot().host_closed)
        self.assertNotIn('terminate', w.events)
        with self.assertRaises(BridgeRenderCancelled):t.write(bytes(8))
        w.fail_close = False
        self.assertTrue(t.close())
        self.assertEqual(w.events[-3:], ['stop', 'close', 'terminate'])

    def test_stop_error_retains_logical_debt_despite_successful_resource_close(self):
        w = World();t = w.transport();t.open();w.fail_stop = True
        self.assertFalse(t.close())
        self.assertTrue(t.snapshot().cleanup_pending)
        self.assertEqual(t.snapshot().phase, 'cleanup_failed')
        self.assertIn('stop-failed', t.snapshot().cleanup_error)
        self.assertIn('stop-failed', t.snapshot().stop_warning)
        self.assertTrue(t.snapshot().host_closed)
        events = list(w.events)
        self.assertTrue(t.close())
        self.assertEqual(w.events, events)
        self.assertFalse(t.snapshot().cleanup_pending)
        self.assertIn('stop-failed', t.snapshot().stop_warning)

    def test_terminate_failure_retries_only_retained_client(self):
        w = World();t = w.transport();t.open();w.fail_terminate = True
        self.assertFalse(t.close())
        before = list(w.events)
        w.fail_terminate = False
        self.assertTrue(t.close())
        self.assertEqual(w.events[len(before):], ['terminate'])

    def test_cancel_during_open_preserves_returned_stream_for_owner_cleanup_without_write(self):
        w = World();t = w.transport()
        w.open_hook = t.request_stop
        with self.assertRaises(BridgeRenderCancelled):t.open()
        self.assertTrue(t.snapshot().cleanup_pending)
        self.assertFalse(t.snapshot().host_closed)
        self.assertNotIn('stop', w.events)
        self.assertTrue(t.close())
        self.assertTrue(t.snapshot().host_closed)
        self.assertEqual(w.events[-3:], ['stop', 'close', 'terminate'])
        self.assertFalse(any(isinstance(e, tuple) and e[0] == 'write' for e in w.events))

    def test_partial_open_stop_failure_is_not_hidden_by_an_internal_cleanup_attempt(self):
        w = World();t = w.transport();w.fail_stop = True
        w.open_hook = t.request_stop
        with self.assertRaises(BridgeRenderCancelled):t.open()
        self.assertNotIn('stop', w.events)
        self.assertFalse(t.close())
        self.assertEqual(w.events.count('stop'), 1)
        self.assertTrue(t.snapshot().host_closed)
        self.assertTrue(t.snapshot().cleanup_pending)
        self.assertIn('stop-failed', t.snapshot().cleanup_error)
        self.assertTrue(t.close())

    def test_external_cancel_after_open_prevents_next_write(self):
        w = World();cancel = threading.Event();t = w.transport(cancellation=cancel);t.open()
        cancel.set()
        with self.assertRaises(BridgeRenderCancelled):t.write(bytes(8))
        self.assertTrue(t.close())

    def test_close_waits_for_accepted_write_and_cancellation_blocks_late_write(self):
        w = World();t = w.transport();t.open()
        entered, release, close_done = threading.Event(), threading.Event(), threading.Event()
        w.write_hook = lambda: (entered.set(), release.wait(2))
        writer = threading.Thread(target=lambda:t.write(bytes(8)))
        writer.start();self.assertTrue(entered.wait(1))
        t.request_stop()
        closer = threading.Thread(target=lambda:(t.close(), close_done.set()))
        closer.start()
        self.assertFalse(close_done.wait(.03))
        release.set();writer.join(2);closer.join(2)
        self.assertTrue(close_done.is_set())
        self.assertTrue(t.snapshot().host_closed)
        with self.assertRaises(BridgeRenderCancelled):t.write(bytes(8))
        self.assertEqual(sum(isinstance(e, tuple) and e[0] == 'write' for e in w.events), 1)

    def test_write_error_latches_stop_and_retains_owner_until_close(self):
        w = World();t = w.transport();t.open();w.fail_write = 'write-failed'
        with self.assertRaisesRegex(OSError, 'write-failed'):t.write(bytes(8))
        self.assertTrue(t.snapshot().cleanup_pending)
        with self.assertRaises(BridgeRenderCancelled):t.write(bytes(8))
        self.assertTrue(t.close())

    def test_binding_change_during_open_retains_new_resource_and_reconnect_stays_explicit(self):
        w = World();t = w.transport()
        w.open_hook = lambda:w.endpoints[0].update(id='new-generation-endpoint')
        with self.assertRaises(BridgeRenderChanged):t.open()
        self.assertTrue(t.snapshot().cleanup_pending)
        self.assertTrue(t.close())
        self.assertTrue(t.snapshot().host_closed)
        w.endpoints[0]['id'] = 'render-one'
        with self.assertRaises(BridgeRenderCancelled):t.open()

    def test_enumeration_terminate_failure_enters_existing_shared_cleanup_registry(self):
        import audio
        w = World();w.fail_terminate = True
        try:
            with self.assertRaisesRegex(OSError, 'terminate-failed'):
                list_bridge_render_devices(client_factory=w.factory, endpoint_reader=w.snapshot)
            self.assertIn(w.clients[0], audio._PENDING)
            self.assertTrue(audio.pending_cleanup())
        finally:
            w.fail_terminate = False
            audio.recover_pending()
        self.assertNotIn(w.clients[0], audio._PENDING)


if __name__ == '__main__':
    unittest.main()
