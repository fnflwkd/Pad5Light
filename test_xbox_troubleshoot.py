import unittest
from unittest.mock import patch
import xbox_troubleshoot as t

class TroubleshootTests(unittest.TestCase):
    def diagnose(self,hide=None,service='Stopped',pending=False):
        with patch.object(t,'probe'),patch.object(t.hidhide,'probe',side_effect=hide if isinstance(hide,Exception) else None,return_value=hide or {}),patch.object(t.watchdog,'state',return_value={'State':service}),patch.object(t,'pending_cleanup',return_value=pending),patch.object(t.hidhide,'pending',return_value=False),patch.object(t.watchdog,'control') as control:
            result=t.diagnose()
            control.assert_not_called()
            return result
    def test_stopped_service_is_not_a_fault(self):
        self.assertIsNone(self.diagnose()['action'])
    def test_filter_query_failure_offers_optional_start(self):
        self.assertEqual(self.diagnose(RuntimeError('query failed'))['action'],'watchdog')
    def test_missing_driver_does_not_offer_service_start(self):
        self.assertIsNone(self.diagnose(t.hidhide.Missing('missing'))['action'])
    def test_pending_restore_takes_priority(self):
        self.assertEqual(self.diagnose(pending=True)['action'],'restore')
    def test_running_service_not_started_again(self):
        self.assertIsNone(self.diagnose(RuntimeError('query failed'),'Running')['action'])

class FreshInputTests(unittest.TestCase):
    def test_setup_reports_discarded_before_forwarding(self):
        from xbox_input import fresh_input
        from threading import Event
        from unittest.mock import Mock
        old=[1]+[128]*63;old[8]=8
        new=old.copy();new[5]=0
        device=Mock();device.read.side_effect=[old,old,[],new]
        self.assertEqual(fresh_input(device,Event()),new)
        self.assertEqual(device.read.call_args.args,(64,250))
    def test_cancel_skips_read(self):
        from xbox_input import fresh_input
        from threading import Event
        from unittest.mock import Mock
        cancel=Event();cancel.set();device=Mock()
        self.assertIsNone(fresh_input(device,cancel));device.read.assert_not_called()
