import json, tempfile, unittest, threading
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock,patch
import watchdog_service as w
import hidhide as h
from driver_state import prune_xbox_logs
from xbox_input import XboxInput,CleanupIssue
from xbox_ui import XboxUI
from xbox_install import installation_notice,COMPONENTS,install
import test_xbox as fixtures
from test_xbox import FakeDevice,FakeBackend,until,fake_process
from test_hidhide import MemoryDriver,IMAGE,DEVICE

class DurableTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.path=Path(t.name)/'watchdog.json'
    def test_diagnostics_shows_damage_without_mutation(self):
        self.path.write_text('{')
        with patch.object(w,'journal_path',return_value=self.path):result=w.diagnostics()
        self.assertIn('error',result);self.assertEqual(self.path.read_text(),'{')

class WorkerIntegrationTests(unittest.TestCase):
    def test_production_branch_orders_service_and_recovery(self):
        worker=XboxInput();worker.use_hidhide=True;events=[];device=FakeDevice();backend=FakeBackend();service=Mock();hide=Mock()
        service.start.side_effect=lambda:events.append('service_start');service.close.side_effect=lambda:events.append('service_stop')
        hide.begin.side_effect=lambda path,**kwargs:events.append('hide');hide.close.side_effect=lambda:events.append('unhide')
        device.open_path=lambda path:events.append('open')
        with patch('hidhide.preflight',return_value=[]),patch('watchdog_service.ensure_running'),patch('hid.device',return_value=device),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_remap_session.Session',return_value=Mock(begin=Mock(return_value=None),reason='unsupported test fixture')),patch('xbox_input.confirm_studio'),patch('hidhide.prepare_access',side_effect=lambda:events.append('access')),patch('hidhide.recover',side_effect=lambda path:events.append('access_restore')),patch('hidhide.Session',return_value=hide),patch('watchdog_service.control',return_value=service):
            try:worker.start(b'fake',backend_factory=lambda:backend);until(lambda:worker.updates>0)
            finally:worker.stop();until(lambda:not worker.alive)
        self.assertEqual(events,['access','open','hide','unhide','access_restore']);self.assertIsNone(worker.cleanup_error)
    def test_missing_watchdog_does_not_block_input(self):
        worker=XboxInput();worker.use_hidhide=True;device=FakeDevice();backend=FakeBackend()
        with patch('hidhide.preflight',return_value=[]),patch('hidhide.prepare_access'),patch('hidhide.recover'),patch('hidhide.Session'),patch('watchdog_service.control',side_effect=AssertionError('must not touch service')),patch('watchdog_service.ensure_running'),patch('hid.device',return_value=device),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_remap_session.Session',return_value=Mock(begin=Mock(return_value=None),reason='unsupported test fixture')),patch('xbox_input.confirm_studio'):
            try:worker.start(b'fake',backend_factory=lambda:backend);until(lambda:worker.updates>0)
            finally:worker.stop();until(lambda:not worker.alive)
        self.assertIsNone(worker.run_error)
    def test_failed_unhide_keeps_whitelist_and_watchdog(self):
        worker=XboxInput();worker.use_hidhide=True;d=MemoryDriver();device=FakeDevice();backend=FakeBackend();service=Mock()
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            path=Path(tmp)/'hidhide.json'
            for item in (patch('hidhide.journal_path',return_value=path),patch('hidhide.Driver',return_value=d),patch('hidhide.own_image',return_value=IMAGE),patch('hidhide.hid_instance',return_value=DEVICE),patch('watchdog_service.ensure_running'),patch('hid.device',return_value=device),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_remap_session.Session',return_value=Mock(begin=Mock(return_value=None),reason='unsupported test fixture')),patch('xbox_input.confirm_studio'),patch('watchdog_service.control',return_value=service)):stack.enter_context(item)
            try:worker.start(b'fake',backend_factory=lambda:backend);until(lambda:worker.updates>0);d.fail=2051
            finally:worker.stop();until(lambda:not worker.alive)
            self.assertIn(DEVICE,d.devices);self.assertIn(IMAGE,d.apps);service.close.assert_not_called()
            self.assertTrue(h.pending(h.access_path()));worker.restore_hiding()
            self.assertEqual(d.devices,[]);self.assertEqual(d.apps,[]);service.close.assert_not_called()
    def test_error_kind_survives_wording_change(self):
        worker=XboxInput();worker.cleanup_errors=[CleanupIssue('hide','different language'),CleanupIssue('backend','keep')];worker.clear_restore_errors()
        self.assertEqual(worker.cleanup_errors,['keep'])
    def test_mode_label_for_start_run_stop(self):
        worker=XboxInput();worker.thread=Mock();worker.thread.is_alive.return_value=True
        worker.phase='starting';self.assertEqual(worker.mode_label,'시작 중')
        worker.phase='running';self.assertEqual(worker.mode_label,'ON')
        worker.stop_event.set();self.assertEqual(worker.mode_label,'종료 중')

class UIAndInstallerTests(unittest.TestCase):
    make_ui=fixtures.StandaloneDriverTests.make_ui
    def test_prepare_probe_requires_service_without_starting(self):
        with patch('hidhide.probe',return_value={'inverse':False}),patch('watchdog_service.state',side_effect=w.Missing()),patch('watchdog_service.control') as control:
            self.assertEqual(XboxUI.probe_hiding(),{'inverse':False})
            control.assert_not_called()
    def test_missing_watchdog_does_not_offer_repair(self):
        ui=self.make_ui();ui.jobs.put(('hide_driver_probe',None,w.Missing()))
        with patch('xbox_ui.messagebox.askyesno') as ask:
            ui.tick();ask.assert_not_called();ui.submit.assert_not_called()
    def test_declined_repair_never_runs(self):
        ui=self.make_ui();ui.jobs.put(('hide_driver_probe',None,w.Missing()))
        with patch('xbox_ui.messagebox.askyesno',return_value=False):ui.tick()
        ui.submit.assert_not_called()
    def test_post_repair_failure_does_not_loop(self):
        ui=self.make_ui();ui.jobs.put(('hide_driver_installed_probe',None,w.Missing()))
        with patch('xbox_ui.messagebox.askyesno') as ask:ui.tick();ask.assert_not_called()
        ui.submit.assert_not_called()
    def test_corrupt_watchdog_can_be_archived_and_uninstalled(self):
        ui=self.make_ui()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'session.json';p.write_text('{')
            with patch('watchdog_service.journal_path',return_value=p),patch('hidhide.recover_all',return_value='OK'),patch('hidhide.archive_corrupt',return_value='none'),patch('hidhide.archive_removed'),patch('xbox_ui.messagebox.askyesno',return_value=True),patch.object(ui,'install_component',return_value=0) as install:
                ui.remove_hidhide();ui.submit.call_args.args[1]();install.assert_called_once()
            self.assertFalse(w.pending(p));self.assertTrue(list(p.parent.glob('*.archived-*')))
    def test_absent_hidhide_does_not_block_uninstall_and_archives_after_success(self):
        ui=self.make_ui()
        with patch('xbox_ui.messagebox.askyesno',return_value=True),patch.object(ui.worker,'restore_hiding',side_effect=h.Missing()),patch.object(ui,'install_component',return_value=0),patch('hidhide.archive_removed') as archive,patch('watchdog_service.archive'):
            ui.remove_hidhide();ui.submit.call_args.args[1]();archive.assert_called_once()
        self.assertFalse(ui.worker.use_hidhide)
    def test_uninstall_failure_preserves_valid_records(self):
        ui=self.make_ui()
        with patch('xbox_ui.messagebox.askyesno',return_value=True),patch.object(ui.worker,'restore_hiding',side_effect=h.Missing()),patch.object(ui,'install_component',side_effect=RuntimeError('MSI failure')),patch('hidhide.archive_removed') as archive,patch('watchdog_service.archive') as watchdog:
            ui.remove_hidhide()
            with self.assertRaises(RuntimeError):ui.submit.call_args.args[1]()
            archive.assert_not_called();watchdog.assert_not_called()
    def test_manual_archive_prepares_new_stop_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'session.json';p.write_text('{')
            with patch('watchdog_service.journal_path',return_value=p),patch('hidhide.archive_corrupt',return_value='none'):XboxUI.archive_corrupt()
            self.assertEqual(p.read_text(),'{');self.assertFalse(list(p.parent.glob('*.archived-*')))
    def test_installer_notice_uses_manifest(self):
        with patch.dict(COMPONENTS['hidhide'],version='test-version',sha256='test-hash'):
            text=installation_notice('hidhide');self.assertIn('test-version',text);self.assertIn('test-hash',text)
    def test_repair_requires_consent_and_uses_verified_bundle(self):
        with patch('xbox_install.subprocess.Popen',return_value=fake_process()) as proc:
            with self.assertRaises(PermissionError):install(action='repair',component='hidhide')
            proc.assert_not_called();install(consented=True,action='repair',component='hidhide')
            args=proc.call_args.args[0];self.assertEqual(args[args.index('-Action')+1],'repair')
    def test_log_retention_preserves_unrelated_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);current=folder/('xbox-'+'f'*32+'.log')
            for i in range(40):(folder/f'xbox-{i:032x}.log').write_text('log')
            current.write_text('active');other=folder/'user.log';other.write_text('user')
            prune_xbox_logs(folder,current)
            self.assertEqual(len(list(folder.glob('xbox-*.log'))),30);self.assertTrue(current.exists());self.assertEqual(other.read_text(),'user')

if __name__=='__main__':unittest.main()
