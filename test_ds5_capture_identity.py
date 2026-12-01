"""DS5 capture identity and feedback guards with actual Engine, fake OS I/O."""
from copy import deepcopy
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import Mock, patch

import audio
from core import Controls
from runtime_guard import RuntimeGuard


def input_row(**changes):
    row = dict(index=1, name='Selected speakers loopback', hostApi=0,
               endpoint_id='capture-endpoint', container_id='capture-container',
               isLoopbackDevice=True, maxInputChannels=2, maxOutputChannels=0,
               defaultSampleRate=48000, channel_mask=3)
    return dict(row, **changes)


def output_row(**changes):
    row = dict(index=2, name='Renamed Studio speakers', hostApi=0,
               endpoint_id='studio-endpoint', container_id='studio-container',
               isLoopbackDevice=False, maxInputChannels=0, maxOutputChannels=4,
               defaultSampleRate=48000, channel_mask=0x33)
    return dict(row, **changes)


class GuardIdentityTests(unittest.TestCase):
    def test_explicit_snapshot_rejects_reused_index_or_format_but_allows_same_endpoint(self):
        original = input_row()
        for changed in (input_row(endpoint_id='replacement'), input_row(defaultSampleRate=44100),
                        input_row(maxInputChannels=6), input_row(channel_mask=0x3f)):
            with self.subTest(changed=changed):
                guard = RuntimeGuard(threading.Event())
                guard.expect_input(original)
                with self.assertRaisesRegex(RuntimeError, 'Explicit capture'):
                    guard.before_input(changed, changed['maxInputChannels'], changed['defaultSampleRate'])
                self.assertIsNone(guard.input)
        guard = RuntimeGuard(threading.Event())
        guard.expect_input(original)
        original['endpoint_id'] = 'mutated caller'
        guard.before_input(input_row(index=7), 2, 48000)
        self.assertEqual(guard.input[0], 'capture-endpoint')

    def test_input_reopen_cannot_use_the_bound_studio_output(self):
        guard = RuntimeGuard(threading.Event())
        guard.output = output_row()
        with self.assertRaisesRegex(RuntimeError, 'feedback'):
            guard.before_input(input_row(endpoint_id='studio-endpoint'), 2, 48000)
        self.assertIsNone(guard.input)


class EngineIdentityTests(unittest.TestCase):
    def run_engine(self, initial, current, *, auto=False):
        opens, writes, streams = [], [], []
        source_name = None if auto else initial[0]['name']
        engine = audio.Engine(source_name, initial[1]['name'], Controls(bypass=True))
        guard = RuntimeGuard(engine.stop_event)
        guard.identity = {'path': b'synthetic-hid', 'container_id': 'studio-container'}
        # No monitor thread or HID access in this fixture.
        guard.monitor = SimpleNamespace(join=Mock())

        class Stream:
            def __init__(self, channels):
                self.channels, self.reads, self.closed = channels, 0, False
                streams.append(self)
            def get_read_available(self):return 480
            def read(self, frames, **_kwargs):
                self.reads += 1
                if self.reads > 1:raise KeyboardInterrupt()
                return b'\x00\x08' * frames * self.channels
            def write(self, pcm, **_kwargs):writes.append(pcm)
            def get_input_latency(self):return 0
            def get_output_latency(self):return 0
            def stop_stream(self):pass
            def close(self):self.closed = True

        class Host:
            def get_host_api_info_by_type(self, _kind):return {'index': 0}
            def get_device_info_generator(self):return iter(current)
            def get_device_info_by_index(self, index):return next(r for r in current if r['index'] == index)
            def get_default_wasapi_loopback(self):return current[0]
            def open(self, **kwargs):
                opens.append(kwargs)
                return Stream(kwargs['channels'])
            def terminate(self):pass

        def refresh():
            guard.ah = guard.last_ah = 1
            guard.connection = 'confirmed'
        with patch('audio.RuntimeGuard', return_value=guard), \
             patch.object(guard, 'refresh', side_effect=refresh), \
             patch('audio.bridge_conflict'), patch('audio.devices', return_value=initial), \
             patch('audio.attach_endpoint_ids', side_effect=lambda rows: rows), \
             patch('audio.pa.PyAudio', Host):
            engine._run()
        self.assertTrue(all(stream.closed for stream in streams))
        return engine, opens, writes, guard

    def test_explicit_index_reuse_never_opens_a_different_input(self):
        initial = [input_row(), output_row()]
        for changed in (input_row(name='Another speaker', endpoint_id='other'),
                        input_row(endpoint_id='same-name-replacement')):
            with self.subTest(changed=changed):
                engine, opens, writes, _ = self.run_engine(initial, [changed, initial[1]])
                self.assertEqual(opens, [])
                self.assertEqual(writes, [])
                self.assertEqual(engine.errors, 1)
                self.assertIn('Explicit capture', engine.status)

    def test_same_endpoint_still_runs_the_existing_pcm_path(self):
        initial = [input_row(), output_row()]
        for auto in (False, True):
            with self.subTest(auto=auto):
                engine, opens, writes, guard = self.run_engine(initial, deepcopy(initial), auto=auto)
                self.assertEqual(engine.errors, 0, engine.status)
                self.assertEqual(len(opens), 3 if auto else 2)  # AUTO retains its initial probe.
                self.assertEqual(len(writes), 1)
                self.assertEqual(len(writes[0]), 480 * 4 * 2)
                if auto:self.assertIsNone(guard.expected_input)

    def test_renamed_feedback_endpoint_blocks_output_for_explicit_and_auto(self):
        rows = [input_row(endpoint_id='studio-endpoint'), output_row()]
        for auto in (False, True):
            with self.subTest(auto=auto):
                engine, opens, writes, guard = self.run_engine(rows, deepcopy(rows), auto=auto)
                self.assertEqual(engine.errors, 1)
                self.assertIn('feedback', engine.status)
                self.assertFalse(any(opened.get('output') for opened in opens))
                self.assertEqual(writes, [])
                if auto:
                    self.assertIsNone(guard.expected_input)  # Legacy AUTO probe/selection is unchanged.


if __name__ == '__main__':
    unittest.main()
