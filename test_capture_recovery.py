import unittest,threading,subprocess,tempfile,json
from pathlib import Path
from collections import deque
from unittest.mock import Mock,patch
import process_audio as pa
from xbox_input import XboxInput,CleanupIssue
from driver_state import atomic_json

class RecoveryTests(unittest.TestCase):
    def capture(self):
        s=object.__new__(pa.ProcessCaptureStream);s.closed=False;s.cleanup_complete=False
        s.child=Mock();s.reader=None;s.err_reader=None;s.pending=bytearray(b'x');s.lock=threading.Lock();s.queue=deque()
        self.addCleanup(pa._PENDING.discard,s)
        return s
    def test_capture_timeout_then_retry_and_idempotent_close(self):
        s=self.capture();s.child.wait.side_effect=[subprocess.TimeoutExpired('capture',2),subprocess.TimeoutExpired('capture',2),0]
        with self.assertRaises(RuntimeError):s.close()
        self.assertFalse(s.cleanup_complete);self.assertIn(s,pa._PENDING);s.child.stdout.close.assert_not_called()
        pa.recover_pending();self.assertTrue(s.cleanup_complete);self.assertNotIn(s,pa._PENDING)
        s.close();self.assertEqual(s.child.wait.call_count,3)
    def test_pending_failure_blocks_new_capture(self):
        s=self.capture();pa._PENDING.add(s);s.child.wait.side_effect=OSError('wait failed')
        with patch('process_audio.subprocess.Popen') as launch:
            with self.assertRaises(RuntimeError):pa.ProcessCaptureStream(123)
            launch.assert_not_called()
    def test_engine_reports_final_capture_cleanup_failure(self):
        from audio import Engine
        e=Engine();e.process_pid=123;e.process_stream=Mock();e.process_stream.close.side_effect=OSError('capture cleanup failed')
        with patch.object(e,'_run'):e._worker()
        self.assertIn('capture cleanup failed',e.status);self.assertTrue(e.finished.is_set());self.assertEqual(e.errors,1)
    def test_new_hide_failure_replaces_off_and_retry_clears(self):
        w=XboxInput();w.set_cleanup_errors([CleanupIssue('backend','old')])
        with patch('hidhide.recover_all',side_effect=OSError('hide failed')):
            with self.assertRaises(OSError):w.restore_hiding()
        self.assertEqual(w.mode_label,'복구 필요');self.assertIn('hide failed',w.cleanup_error)
        with patch('hidhide.recover_all',return_value='OK'),patch('watchdog_service.control'):w.restore_hiding()
        self.assertIsNone(w.cleanup_error)
    def test_recovery_does_not_construct_watchdog_session(self):
        w=XboxInput()
        with patch('hidhide.recover_all',return_value='OK'),patch('watchdog_service.control') as session:
            w.restore_hiding();session.assert_not_called()
        self.assertIsNone(w.cleanup_error)
    def test_atomic_write_failure_preserves_original_and_removes_temp(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'state.json';atomic_json(p,{'old':1})
            with self.assertRaises(ValueError):atomic_json(p,{'bad':float('nan')},allow_nan=False)
            self.assertEqual(json.loads(p.read_text()),{'old':1});self.assertEqual(list(Path(tmp).iterdir()),[p])
            with patch('driver_state.os.replace',side_effect=OSError('replace failed')):
                with self.assertRaises(OSError):atomic_json(p,{'new':2})
            self.assertEqual(json.loads(p.read_text()),{'old':1});self.assertEqual(list(Path(tmp).iterdir()),[p])

    def test_live_reader_preserved_until_retry_joins(self):
        s=self.capture();s.reader=Mock(ident=123);s.reader.is_alive.side_effect=[True,False]
        with self.assertRaises(RuntimeError):s.close()
        s.child.stdout.close.assert_not_called();self.assertIn(s,pa._PENDING)
        s.close();self.assertTrue(s.cleanup_complete);self.assertNotIn(s,pa._PENDING)
