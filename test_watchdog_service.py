import tempfile, unittest
from pathlib import Path
from unittest.mock import patch, Mock
import watchdog_service as w
from xbox_input import XboxInput

class WatchdogTests(unittest.TestCase):
    def test_restore_failure_does_not_stop_watchdog(self):
        worker=XboxInput();worker.watchdog=Mock()
        with patch('hidhide.recover_all',side_effect=RuntimeError('restore')):
            with self.assertRaises(RuntimeError):worker.restore_hiding()
        worker.watchdog.close.assert_not_called()
    def test_restore_precedes_stop(self):
        worker=XboxInput();service=Mock();worker.watchdog=service;events=[]
        service.close.side_effect=lambda:events.append('stop')
        with patch('hidhide.recover_all',side_effect=lambda:events.append('restore') or 'OK'):worker.restore_hiding()
        self.assertEqual(events,['restore']);service.close.assert_not_called()
    def test_uac_script_only_targets_watchdog_and_manual_start(self):
        import base64
        with patch.object(w.subprocess,'run',return_value=Mock(returncode=0)) as run:
            w.control('start')
            outer=run.call_args.args[0][-1]
            encoded=outer.split("'-EncodedCommand','")[1].split("'")[0]
            script=base64.b64decode(encoded).decode('utf-16le')
            self.assertNotIn('Set-Service',script);self.assertIn("HidHideWatchdog.exe",script)
            self.assertNotIn('HidHideUpdater',script)
    def test_manual_rechecks_service_startup_type_under_elevation(self):
        import base64
        with patch.object(w.subprocess,'run',return_value=Mock(returncode=10)) as run:
            self.assertEqual(w.control('manual'),10)
        outer=run.call_args.args[0][-1]
        encoded=outer.split("'-EncodedCommand','")[1].split("'")[0]
        script=base64.b64decode(encoded).decode('utf-16le')
        self.assertLess(script.index("$s.StartType -ne 'Automatic'"),script.index('Set-Service'))
        self.assertNotIn('Start-Service',script)
        self.assertNotIn('Stop-Service',script)

if __name__=='__main__':unittest.main()
