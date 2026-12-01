"""Capture smoke evidence handling, with fake devices and a deterministic clock."""
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from scripts import smoke_xinput_capture as smoke


class Clock:
    def __init__(self):
        self.now = 100.

    def __call__(self):
        return self.now

    def pause(self, seconds):
        self.now += .01


class CaptureSmokeTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        temporary = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.path = Path(temporary) / 'smoke.json'
        self.path.write_text('{"status":"passed","old":true}', encoding='utf-8')
        self.clock = Clock()
        self.session = MagicMock(closed=False)
        self.session.close.side_effect = lambda: setattr(self.session, 'closed', True)
        self.session.read.side_effect = self.packet
        self.rows = self.stack.enter_context(patch.object(smoke, 'list_loopback_devices',
            return_value=[dict(index=4, is_default=True)]))
        self.stack.enter_context(patch.object(smoke, 'process_capture_supported', return_value=False))
        self.backend = self.stack.enter_context(patch.object(smoke, 'XInputBackend')).return_value
        self.backend.connected_slots.return_value = []
        self.factory = self.stack.enter_context(patch.object(smoke, 'CaptureSession', return_value=self.session))

    def packet(self):
        self.clock.now += .01
        return SimpleNamespace(pcm=bytes(480 * 4), channels=2, sample_rate=48000,
                               captured_at=self.clock.now - .005)

    def run_smoke(self):
        result = smoke.run_capture_smoke(self.path, duration=.025,
                                        clock=self.clock, pause=self.clock.pause)
        self.assertEqual(json.loads(self.path.read_text(encoding='utf-8')), result)
        self.assertNotIn('old', result)
        self.assertIsNotNone(result['started_utc'])
        self.assertIsNotNone(result['completed_utc'])
        self.assertGreaterEqual(result['completed_utc'], result['started_utc'])
        self.backend.set_state.assert_not_called()
        return result

    def test_enumeration_failure_replaces_old_pass_before_device_calls(self):
        def fail():
            current = json.loads(self.path.read_text(encoding='utf-8'))
            self.assertEqual(current['status'], 'running')
            self.assertFalse(current['passed'])
            self.assertIsNone(current['completed_utc'])
            raise OSError('enumeration unavailable')

        self.rows.side_effect = fail
        result = self.run_smoke()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['capture_error_stage'], 'enumeration')
        self.assertIn('enumeration unavailable', result['capture_error'])
        self.assertFalse(result['opened'])
        self.factory.assert_not_called()

    def test_capture_and_cleanup_failures_are_both_preserved(self):
        self.session.read.side_effect = OSError('read lost')

        def close():
            # CaptureSession marks closed before cleanup; this alone is not
            # proof that the stream/client teardown succeeded.
            self.session.closed = True
            raise RuntimeError('close incomplete')

        self.session.close.side_effect = close
        result = self.run_smoke()
        self.assertEqual(result['status'], 'failed')
        self.assertIn('read lost', result['capture_error'])
        self.assertIn('close incomplete', result['cleanup_error'])
        self.assertTrue(result['opened'])
        self.assertFalse(result['closed'])

    def test_open_failure_still_attempts_cleanup_and_writes_completion(self):
        self.session.open.side_effect = RuntimeError('open failed')
        result = self.run_smoke()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['capture_error_stage'], 'open')
        self.assertFalse(result['opened'])
        self.assertTrue(result['closed'])
        self.session.close.assert_called_once()

    def test_no_packets_is_inconclusive(self):
        self.session.read.side_effect = None
        self.session.read.return_value = None
        result = self.run_smoke()
        self.assertEqual(result['status'], 'inconclusive')
        self.assertFalse(result['passed'])
        self.assertEqual(result['frames'], 0)
        self.assertTrue(result['opened'] and result['closed'])

    def test_valid_pcm_and_confirmed_cleanup_are_required_for_pass(self):
        result = self.run_smoke()
        self.assertEqual(result['status'], 'passed')
        self.assertTrue(result['passed'])
        self.assertEqual((result['packets'], result['frames']), (3, 1440))
        self.assertAlmostEqual(result['max_packet_age_ms'], 5.)
        self.assertFalse(result['pcm_recorded'] or result['xinput_setstate_called'])

    def test_invalid_empty_pcm_is_failure_instead_of_a_packet(self):
        self.session.read.side_effect = None
        self.session.read.return_value = SimpleNamespace(pcm=b'', sample_rate=48000,
                                                         channels=2, captured_at=100.)
        result = self.run_smoke()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['packets'], 0)
        self.assertIn('Invalid capture packet', result['capture_error'])

    def test_interrupt_closes_and_records_interrupted_status(self):
        self.session.read.side_effect = KeyboardInterrupt()
        result = self.run_smoke()
        self.assertEqual(result['status'], 'interrupted')
        self.assertFalse(result['passed'])
        self.assertTrue(result['closed'])

    def test_command_exit_codes_distinguish_pass_failure_and_inconclusive(self):
        for status, expected in (('passed', 0), ('failed', 1), ('inconclusive', 2), ('interrupted', 130)):
            with self.subTest(status=status), patch.object(smoke, 'run_capture_smoke', return_value={'status': status}), patch('builtins.print'):
                self.assertEqual(smoke.main(), expected)


if __name__ == '__main__':
    unittest.main()
