import unittest,json,queue,threading
from unittest.mock import Mock,patch
from types import SimpleNamespace as NS
from xbox_ui import XboxUI
from xbox_input import XboxInput
import test_xbox as fixtures
from task_progress import current_work,operation_stamp
import updater_state
from shutdown_cleanup import CaptureCleanup

class FlowTests(unittest.TestCase):
    def test_driver_check_is_read_only(self):
        ui=NS(driver_reboot=False,worker=NS(status=''),begin=Mock(),submit=Mock())
        with patch('hidhide.prepare_access') as prepare:XboxUI.finish_ready(ui,True);prepare.assert_not_called()
        ui.submit.assert_not_called();ui.begin.assert_not_called()
    def test_start_goes_directly_to_worker(self):
        ui=NS(driver_reboot=False,worker=NS(status=''),begin=Mock(),submit=Mock())
        XboxUI.finish_ready(ui,False);ui.begin.assert_called_once();ui.submit.assert_not_called()
    def test_cancel_probe_does_not_offer_install(self):
        from xbox_backend import DriverMissing
        ui=fixtures.StandaloneDriverTests().make_ui();ui.start_requested=True
        ui.disable();ui.jobs.put(('probe',None,DriverMissing('missing')))
        with patch('xbox_ui.messagebox.askyesno') as ask:ui.tick();ask.assert_not_called()
        ui.submit.assert_not_called();ui.begin.assert_not_called()
    def test_partial_access_failure_still_retries_cleanup(self):
        worker=XboxInput();worker.use_hidhide=True
        with patch('hidhide.preflight',return_value=[]),patch('hidhide.prepare_access',side_effect=RuntimeError('partial')),patch('hidhide.recover') as recover:
            worker.run(b'fake',None,Mock());recover.assert_called_once()
        self.assertIn('partial',worker.run_error)
    def test_preflight_failure_does_not_write(self):
        worker=XboxInput();worker.use_hidhide=True
        with patch('hidhide.preflight',side_effect=RuntimeError('foreign')),patch('hidhide.prepare_access') as prepare:
            worker.run(b'fake',None,Mock());prepare.assert_not_called()
    def test_shutdown_progress_has_priority(self):
        app=NS(closing=True,shutdown_started=100,shutdown_detail='숨김 복구 중')
        self.assertEqual(current_work(app),('shutdown','프로그램 종료 준비 중','숨김 복구 중',True))
        self.assertEqual(operation_stamp(app,'shutdown'),(100,100))

class UpdaterVerifyTests(unittest.TestCase):
    def test_registration_and_removal_verified(self):
        for enabled,state in [(True,dict(run_count=1,tasks=[dict(State='Ready')])),(False,dict(run_count=0,tasks=[]))]:
            with patch.object(updater_state,'ps_read',return_value=json.dumps(state)):
                self.assertIn('확인 완료',updater_state.verify(enabled))
    def test_partial_or_disabled_registration_not_success(self):
        for state in [dict(run_count=0,tasks=[dict(State='Ready')]),dict(run_count=1,tasks=[]),dict(run_count=1,tasks=[dict(State='Disabled')])]:
            with patch.object(updater_state,'ps_read',return_value=json.dumps(state)):
                with self.assertRaises(RuntimeError):updater_state.verify(True)
    def test_remaining_entry_prevents_false_off(self):
        with patch.object(updater_state,'ps_read',return_value=json.dumps(dict(run_count=1,tasks=[]))):
            with self.assertRaises(RuntimeError):updater_state.verify(False)
    def test_query_error_propagates(self):
        with patch.object(updater_state,'ps_read',side_effect=RuntimeError('denied')):
            with self.assertRaises(RuntimeError):updater_state.verify(False)

class ShutdownTests(unittest.TestCase):
    def test_empty_capture_does_not_start_worker(self):
        c=CaptureCleanup()
        with patch('process_audio._PENDING',set()),patch('shutdown_cleanup.threading.Thread') as thread:
            self.assertTrue(c.finish(None));thread.assert_not_called()
    def test_capture_retry_and_exit_record(self):
        c=CaptureCleanup();c.busy=True;c.jobs.put(RuntimeError('remaining'))
        with patch('shutdown_cleanup.record_failure') as record,patch('shutdown_cleanup.messagebox.askretrycancel',return_value=True):
            self.assertFalse(c.finish(None));record.assert_called_once();self.assertFalse(c.done)
        c.busy=True;c.jobs.put(RuntimeError('remaining'))
        with patch('shutdown_cleanup.record_failure'),patch('shutdown_cleanup.messagebox.askretrycancel',return_value=False):
            self.assertFalse(c.finish(None));self.assertTrue(c.cancelled);self.assertFalse(c.done)
    def test_pending_capture_blocks_exit_until_result(self):
        c=CaptureCleanup();c.busy=True
        self.assertFalse(c.finish(None));c.jobs.put(None);self.assertTrue(c.finish(None))
    def test_app_exit_waits_for_capture_and_save_retry(self):
        from app import App
        app=NS(closing=True,engine=None,studio_window=NS(busy=False),remap_panel=NS(busy=False),root=Mock(),save_session=Mock(return_value=False),close_callback=Mock(),capture_cleanup=Mock())
        app.close=lambda:App.close(app)
        app.capture_cleanup.finish.return_value=False
        app.close();app.save_session.assert_not_called();app.close_callback.assert_not_called()
        app.capture_cleanup.finish.return_value=True
        with patch('app.messagebox.askretrycancel',return_value=True):app.close()
        app.close_callback.assert_not_called()
        app.save_session.return_value=None;app.close();app.close_callback.assert_called_once()
