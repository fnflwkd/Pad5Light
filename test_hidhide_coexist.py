import unittest,json
from unittest.mock import patch
import hidhide as h
import test_hidhide as fixtures
from test_hidhide import DEVICE,OTHER,IMAGE

class CoexistTests(unittest.TestCase):
    setUp=fixtures.SessionTests.setUp
    def test_dormant_foreign_list_restored(self):
        original=[OTHER,DEVICE];self.d.devices=list(original);self.d.apps=['DSX.exe']
        self.session.begin(b'path',expected=original)
        self.assertEqual(self.d.devices,[DEVICE]);self.assertTrue(self.d.on)
        self.d.apps.append('DS4Windows.exe')
        h.Session(self.path).close() # no ownership on new instance: explicit recovery below
        h.recover(self.path)
        self.assertEqual(self.d.devices,original);self.assertFalse(self.d.on)
        self.assertEqual(self.d.apps,['DSX.exe','DS4Windows.exe'])
    def test_foreign_change_keeps_backup_and_does_not_write(self):
        self.d.devices=[OTHER];self.session.begin(b'path');self.d.devices.append('external')
        before=list(self.d.writes)
        with self.assertRaisesRegex(RuntimeError,'다른 프로그램'):self.session.close()
        self.assertEqual(self.d.writes,before);self.assertTrue(self.path.exists())
    def test_failure_before_list_change_restores_original(self):
        self.d.devices=[OTHER];self.d.fail=2051
        with self.assertRaises(OSError):self.session.begin(b'path')
        self.session.close();self.assertEqual(self.d.devices,[OTHER]);self.assertFalse(self.d.on)
    def test_restore_retry_after_write_failure(self):
        self.d.devices=[OTHER];self.session.begin(b'path');self.d.fail=2051
        with self.assertRaises(OSError):self.session.close()
        self.assertTrue(self.path.exists());self.assertFalse(self.d.on)
        self.session.close();self.assertEqual(self.d.devices,[OTHER]);self.assertFalse(self.path.exists())
    def test_preflight_does_not_mutate(self):
        self.d.devices=[OTHER];self.assertEqual(h.preflight(),[OTHER]);self.assertEqual(self.d.writes,[])
        self.d.on=True
        with self.assertRaises(RuntimeError):h.preflight()
        self.assertEqual(self.d.writes,[])
    def test_change_after_preflight_blocks(self):
        self.d.devices=[OTHER]
        with self.assertRaises(RuntimeError):self.session.begin(b'path',expected=[])
        self.assertEqual(self.d.writes,[])
    def test_external_change_before_first_write_is_not_rolled_back(self):
        original=h.write_journal
        def interleave(path,data):
            original(path,data)
            if data.get('untouched'):self.d.devices=[OTHER];self.d.on=True
        with patch.object(h,'write_journal',side_effect=interleave):
            with self.assertRaises(RuntimeError):self.session.begin(b'path')
        self.session.close()
        self.assertEqual(self.d.devices,[OTHER]);self.assertTrue(self.d.on)
        self.assertEqual(self.d.writes,[]);self.assertFalse(self.path.exists())
    def test_external_allowlist_update_during_journal_write_is_preserved(self):
        original=h.write_journal
        def interleave(path,data):
            original(path,data)
            if not data['untouched']:self.d.apps=['another.exe',IMAGE]
        with patch.object(h,'write_journal',side_effect=interleave):
            with self.assertRaisesRegex(RuntimeError,'외부 설정 변경'):self.session.begin(b'path')
        self.session.close()
        self.assertEqual(self.d.apps,['another.exe',IMAGE])
        self.assertFalse(self.d.writes);self.assertFalse(self.path.exists())
    def test_inverse_enabled_during_session_defers_restore_without_writes(self):
        self.session.begin(b'path');self.d.writes.clear();self.d.inverse=True
        with self.assertRaisesRegex(RuntimeError,'반전'):self.session.close()
        self.assertFalse(self.d.writes);self.assertTrue(self.path.exists())
        self.d.inverse=False;self.session.close()
        self.assertFalse(self.d.on);self.assertFalse(self.path.exists())
    def test_invalid_saved_list_keeps_journal(self):
        self.d.devices=[OTHER];self.session.begin(b'path')
        data=json.loads(self.path.read_text(encoding='utf8'));data['saved_devices']='invalid'
        h.write_journal(self.path,data)
        with self.assertRaises(h.CorruptJournal):self.session.close()
        self.assertTrue(self.path.exists())

class StartupOrderTests(unittest.TestCase):
    def test_conflict_stops_before_access_and_uac(self):
        from xbox_input import XboxInput
        worker=XboxInput();worker.use_hidhide=True
        with patch('hidhide.preflight',side_effect=RuntimeError('foreign active')),patch('hidhide.prepare_access') as access,patch('watchdog_service.control') as service:
            worker.run(b'path',None,lambda:None)
            access.assert_not_called();service.assert_not_called()
        self.assertIn('foreign active',worker.run_error)

if __name__=='__main__':unittest.main()
