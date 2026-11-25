import json,os,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import hidhide as h
import test_hidhide as fixtures
import test_xbox as xbox_tests
from xbox_input import XboxInput
from xbox_ui import XboxUI
from driver_state import RebootGate,atomic_json

class DurableTests(unittest.TestCase):
    def test_failed_atomic_publish_keeps_previous_record(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'record.json';atomic_json(p,{'old':1})
            with patch('driver_state.os.replace',side_effect=OSError('disk')):
                with self.assertRaises(OSError):atomic_json(p,{'new':2})
            self.assertEqual(json.loads(p.read_text()),{'old':1});self.assertEqual(len(list(p.parent.iterdir())),1)
    def test_reboot_requirement_survives_new_app_and_clears_only_new_boot(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'reboot.json'
            with patch('driver_state.boot_id',return_value='123'):
                RebootGate(p).mark()
                with self.assertRaisesRegex(RuntimeError,'재부팅'):RebootGate(p).ensure()
            with patch('driver_state.boot_id',return_value='456'):RebootGate(p).ensure()
            self.assertFalse(p.exists())
    def test_reboot_status_query_error_preserves_record(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'reboot.json';atomic_json(p,{'boot':'123'})
            with patch('driver_state.boot_id',side_effect=RuntimeError('WMI error')):
                with self.assertRaises(RuntimeError):RebootGate(p).ensure()
            self.assertTrue(p.exists())

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.path=Path(t.name)/'session.json';self.d=fixtures.MemoryDriver()
        for item in (patch('hidhide.journal_path',return_value=self.path),patch('hidhide.Driver',return_value=self.d),patch('hidhide.own_image',return_value=fixtures.IMAGE),patch('hidhide.hid_instance',return_value=fixtures.DEVICE)):
            item.start();self.addCleanup(item.stop)
    def test_truncated_primary_recovers_using_backup(self):
        s=h.Session();s.begin(b'path');self.path.write_text('{');h.recover_all()
        self.assertEqual(self.d.devices,[]);self.assertFalse(self.path.exists());self.assertFalse(h.backup_path(self.path).exists())
    def test_failed_backup_publication_changes_no_driver_and_can_recover(self):
        original=h.atomic_json
        def write(path,data):
            if path.name.endswith('.backup'):raise OSError('disk')
            original(path,data)
        s=h.Session()
        with patch('hidhide.atomic_json',side_effect=write):
            with self.assertRaises(OSError):s.begin(b'path')
        self.assertEqual(self.d.writes,[]);s.close();self.assertFalse(h.pending(self.path))
    def test_corrupt_records_are_archived_only_by_explicit_action(self):
        self.path.write_text('{');h.backup_path(self.path).write_text('broken')
        with self.assertRaises(h.CorruptJournal):h.recover_all()
        self.assertTrue(self.path.exists());self.assertFalse(self.d.writes)
        h.archive_corrupt();self.assertFalse(h.pending(self.path));self.assertEqual(len(list(self.path.parent.glob('*.damaged-*'))),2);self.assertFalse(self.d.writes)
    def test_access_is_prepared_before_blocked_device_is_opened(self):
        self.d.devices=[fixtures.DEVICE];self.d.on=True
        device=xbox_tests.FakeDevice();backend=xbox_tests.FakeBackend()
        def opened(path):self.assertIn(fixtures.IMAGE,self.d.apps)
        device.open_path=opened;worker=XboxInput();worker.use_hidhide=True
        worker.start(b'path',lambda:device,lambda:backend);xbox_tests.until(lambda:bool(backend.states));worker.stop();xbox_tests.until(lambda:not worker.alive)
        self.assertIsNone(worker.cleanup_error);self.assertEqual(self.d.devices,[fixtures.DEVICE]);self.assertTrue(self.d.on);self.assertEqual(self.d.apps,[])
    def test_access_can_be_prepared_without_selected_controller(self):
        h.prepare_access();self.assertEqual(self.d.apps,[fixtures.IMAGE]);self.assertEqual(self.d.devices,[])
        h.prepare_access();h.recover_all();self.assertEqual(self.d.apps,[])
    def test_access_preparation_failure_rolls_back_new_intent(self):
        self.d.fail=2049
        with self.assertRaises(OSError):h.prepare_access()
        self.assertFalse(h.pending(h.access_path()));self.assertEqual(self.d.apps,[])
    def test_recovery_rechecks_allowed_apps(self):
        h.prepare_access();old=self.d.put_entries
        self.d.put_entries=lambda n,v:None if n==2049 else old(n,v)
        with self.assertRaises(RuntimeError):h.recover_all()
        self.assertTrue(h.pending(h.access_path()))

class UIRegressionTests(unittest.TestCase):
    make_ui=xbox_tests.StandaloneDriverTests.make_ui
    def test_recheck_does_not_reset_reboot_state(self):
        ui=self.make_ui();ui.driver_reboot=True;ui.prepare_driver()
        self.assertTrue(ui.driver_reboot)
        with self.assertRaisesRegex(RuntimeError,'재부팅'):ui.submit.call_args.args[1]()
    def test_close_recovery_failure_is_recorded_without_prompt(self):
        ui=self.make_ui();ui.worker.cleanup_error='숨김 복구 실패';ui.close_retry=True;ui.close_error='driver busy'
        with patch('shutdown_cleanup.record_failure') as record,patch('xbox_ui.messagebox.askretrycancel') as ask:
            self.assertTrue(ui.finish_close());record.assert_called_once_with('driver busy');ask.assert_not_called()
        self.assertTrue(ui.close_ack)
    def test_close_result_processed_while_app_is_closing(self):
        from xbox_input import CleanupIssue
        ui=self.make_ui();ui.app.closing=True
        ui.worker.set_cleanup_errors([CleanupIssue('hide','숨김 복구 실패'),CleanupIssue('rumble','진동 정지 미확인')])
        with patch('hidhide.recover_all',return_value='restored'),patch('watchdog_service.control'):
            result=ui.worker.restore_hiding()
        ui.jobs.put(('close_restore',result,None));ui.tick()
        self.assertIsNone(ui.close_error);self.assertIn('진동',ui.worker.cleanup_error);self.assertNotIn('숨김',ui.worker.cleanup_error)
    def test_app_cannot_exit_before_close_check(self):
        from app import App
        ui=self.make_ui();ui.finish_close=Mock(return_value=False);ui.close=Mock()
        a=SimpleNamespace(closing=False,stop=Mock(),shortcut=Mock(),battery=Mock(),xbox=ui,studio_window=Mock(busy=False),remap_panel=Mock(busy=False),engine=None,root=Mock(),save_session=Mock(),close_callback=Mock())
        a.close=lambda:App.close(a);a.close();a.close_callback.assert_not_called();ui.finish_close.return_value=True;a.close();a.close_callback.assert_called_once()
    def test_terminal_worker_events_are_saved_to_file(self):
        ui=self.make_ui()
        with tempfile.TemporaryDirectory() as folder:
            ui.log_path=Path(folder)/'xbox.log';ui.report_progress('숨김 복구 실패');ui.tick()
            self.assertIn('숨김 복구 실패',ui.log_path.read_text(encoding='utf8'))
    def test_updater_changes_require_consent(self):
        ui=self.make_ui()
        with patch('xbox_ui.messagebox.askyesno',return_value=False):ui.set_updater(False)
        ui.submit.assert_not_called()
        with patch('xbox_ui.messagebox.askyesno',return_value=True),patch('xbox_ui.install') as install,patch('updater_state.verify',return_value='verified'),patch('updater_state.read_state',return_value={'run_count':1,'tasks':[]}):
            ui.set_updater(False);ui.submit.call_args.args[1]()
            self.assertEqual(install.call_args.kwargs['action'],'disable_updater');self.assertTrue(install.call_args.kwargs['consented'])
    def test_diagnostics_failure_keeps_read_only_results(self):
        with patch('hidhide.Driver',side_effect=h.Missing('missing')),patch('hidhide.pending',return_value=False),patch('hidhide.ps_read',side_effect=RuntimeError('CIM failed')):
            result=h.diagnostics()
        self.assertEqual(result['driver_error'],'missing');self.assertIn('background_error',result)

if __name__=='__main__':unittest.main()
