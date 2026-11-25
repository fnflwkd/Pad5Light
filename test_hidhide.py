import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch,Mock
import hidhide as h
import xbox_install
import test_xbox as base
from test_xbox import fake_process,FakeDevice,FakeBackend,until
from xbox_input import XboxInput

DEVICE=r'HID\VID_054C&PID_0CE6&MI_03\7&123&0&0000'
OTHER=r'HID\VID_1234&PID_5678\another'
IMAGE=r'\Device\HarddiskVolume3\사용자\DS5Light.exe'

class MemoryDriver:
    def __init__(self):self.apps=[];self.devices=[];self.on=False;self.inverse=False;self.writes=[];self.fail=None
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def flag(self,n):return self.on if n==2052 else self.inverse
    def entries(self,n):return list(self.apps if n==2048 else self.devices)
    def put_entries(self,n,values):
        self.writes.append((n,list(values)))
        if self.fail==n:self.fail=None;raise OSError('simulated partial failure')
        if n==2049:self.apps=list(values)
        elif n==2051:self.devices=list(values)
        else:raise AssertionError(n)
    def active(self,value):self.writes.append((2053,value));self.on=value

class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'session.json';self.d=MemoryDriver()
        for patcher in (patch('hidhide.Driver',return_value=self.d),patch('hidhide.hid_instance',return_value=DEVICE),patch('hidhide.own_image',return_value=IMAGE)):
            patcher.start();self.addCleanup(patcher.stop)
        self.session=h.Session(self.path)
    def test_hide_one_hid_and_restore_unicode_allowlist(self):
        self.session.begin(b'path')
        self.assertEqual(self.d.devices,[DEVICE]);self.assertEqual(self.d.apps,[IMAGE]);self.assertTrue(self.d.on)
        self.assertEqual(json.loads(self.path.read_text(encoding='utf8'))['image'],IMAGE)
        self.session.close();self.assertEqual(self.d.devices,[]);self.assertEqual(self.d.apps,[])
        self.assertFalse(self.d.on);self.assertFalse(self.path.exists())
    def test_preserve_existing_and_concurrent_entries(self):
        self.d.on=True;self.d.devices=[OTHER];self.d.apps=['other.exe']
        self.session.begin(b'path');self.d.devices.append('another');self.d.apps.append('new.exe')
        self.session.close();self.assertEqual(self.d.devices,[OTHER,'another']);self.assertEqual(self.d.apps,['other.exe','new.exe']);self.assertTrue(self.d.on)
    def test_preexisting_target_and_app_are_not_removed(self):
        self.d.on=True;self.d.devices=[DEVICE];self.d.apps=[IMAGE]
        self.session.begin(b'path');self.session.close()
        self.assertEqual(self.d.devices,[DEVICE]);self.assertEqual(self.d.apps,[IMAGE]);self.assertTrue(self.d.on)
    def test_external_new_device_prevents_global_disable(self):
        self.session.begin(b'path');self.d.devices.append(OTHER);self.session.close()
        self.assertTrue(self.d.on);self.assertEqual(self.d.devices,[OTHER])
    def test_inverse_and_disabled_foreign_lists_rejected_without_writes(self):
        for inverse,devices in ((True,[]),):
            self.d.inverse=inverse;self.d.devices=devices
            with self.assertRaises(RuntimeError):self.session.begin(b'path')
            self.assertFalse(self.path.exists());self.assertEqual(self.d.writes,[])
    def test_usb_parent_audio_virtual_and_unidentified_rejected(self):
        for value in (None,r'USB\VID_054C&PID_0CE6\123',r'HID\VID_045E&PID_028E\123','audio'):
            with patch('hidhide.hid_instance',return_value=value):
                with self.assertRaises(RuntimeError):self.session.begin(b'path')
            self.assertEqual(self.d.writes,[])
    def test_partial_write_failure_can_restore(self):
        self.d.fail=2051
        with self.assertRaises(OSError):self.session.begin(b'path')
        self.assertTrue(self.path.exists());self.assertEqual(self.d.apps,[IMAGE])
        self.session.close();self.assertEqual(self.d.apps,[]);self.assertFalse(self.path.exists())
    def test_existing_crash_journal_not_consumed_by_failed_new_session(self):
        self.session.begin(b'path');second=h.Session(self.path)
        with self.assertRaises(RuntimeError):second.begin(b'path')
        second.close();self.assertTrue(self.path.exists());self.assertEqual(self.d.devices,[DEVICE])
        h.recover(self.path);self.assertEqual(self.d.devices,[])
    def test_recovery_failure_keeps_journal_for_retry(self):
        self.session.begin(b'path');self.d.fail=2051
        with self.assertRaises(OSError):self.session.close()
        self.assertTrue(self.path.exists());self.session.close();self.assertFalse(self.path.exists())
    def test_invalid_journal_never_changes_driver(self):
        self.path.write_text('{"version":99}',encoding='utf8')
        with self.assertRaises(RuntimeError):h.recover(self.path)
        self.assertEqual(self.d.writes,[]);self.assertTrue(self.path.exists())
    def test_intent_written_before_first_mutation(self):
        original=self.d.put_entries
        def write(n,values):
            self.assertTrue(self.path.is_file());json.loads(self.path.read_text(encoding='utf8'));original(n,values)
        self.d.put_entries=write;self.session.begin(b'path');self.session.close()

class ProtocolTests(unittest.TestCase):
    def test_utf16_list_roundtrip_and_empty_double_terminator(self):
        driver=h.Driver();driver.io=Mock();driver.put_entries(2049,[IMAGE])
        raw=driver.io.call_args.args[1];self.assertEqual(raw.decode('utf-16-le'),IMAGE+'\0\0')
        driver.io.side_effect=[(b'',len(raw)),(raw,len(raw))]
        self.assertEqual(driver.entries(2048),[IMAGE])
        driver.io.side_effect=None;driver.put_entries(2051,[])
        self.assertEqual(driver.io.call_args.args[1],b'\0\0\0\0')
    def test_malformed_boolean_rejected(self):
        driver=h.Driver();driver.io=Mock(return_value=(b'',0))
        with self.assertRaises(RuntimeError):driver.flag(2052)
    def test_driver_probe_only_reads(self):
        driver=MemoryDriver()
        with patch('hidhide.Driver',return_value=driver):self.assertEqual(h.probe(),dict(active=False,inverse=False))
        self.assertFalse(driver.writes)
    def test_oversized_list_rejected(self):
        driver=h.Driver();driver.io=Mock(return_value=(b'',2**32))
        with self.assertRaises(RuntimeError):driver.entries(2050)

class WorkerHideTests(unittest.TestCase):
    def setUp(self):
        for item in (patch('hidhide.prepare_access'),patch('hidhide.recover')):
            item.start();self.addCleanup(item.stop)
    def test_stop_and_backend_failure_restore_session(self):
        for fail in (False,True):
            worker=XboxInput();worker.use_hidhide=True;session=Mock();device=FakeDevice();backend=FakeBackend()
            with patch('hidhide.Session',return_value=session):
                worker.start(b'fake',lambda:device,Mock(side_effect=OSError('backend failed')) if fail else lambda:backend)
                if fail:until(lambda:not worker.alive)
                else:until(lambda:bool(backend.states));worker.stop();until(lambda:not worker.alive)
            session.begin.assert_called_once_with(b'fake');session.close.assert_called_once();self.assertTrue(device.closed)
    def test_hide_failure_does_not_start_virtual_controller(self):
        worker=XboxInput();worker.use_hidhide=True;session=Mock();session.begin.side_effect=OSError('hide failed');backend=Mock()
        with patch('hidhide.Session',return_value=session):
            worker.start(b'fake',lambda:FakeDevice(),backend);until(lambda:not worker.alive)
        backend.assert_not_called();session.close.assert_called_once()
    def test_restore_error_reported_after_other_handles_closed(self):
        worker=XboxInput();worker.use_hidhide=True;session=Mock();session.close.side_effect=OSError('restore failed');device=FakeDevice();backend=FakeBackend()
        with patch('hidhide.Session',return_value=session):
            worker.start(b'fake',lambda:device,lambda:backend);until(lambda:bool(backend.states));worker.stop();until(lambda:not worker.alive)
        self.assertTrue(device.closed);self.assertTrue(backend.closed);self.assertIn('숨김 복구',worker.cleanup_error)

class InstallerTests(unittest.TestCase):
    def test_hidhide_consent_required_and_offline_verified_install(self):
        with patch('xbox_install.subprocess.Popen',return_value=fake_process(3010)) as run:
            with self.assertRaises(PermissionError):xbox_install.install(component='hidhide')
            run.assert_not_called()
            self.assertEqual(xbox_install.install(True,component='hidhide'),3010)
            args=run.call_args.args[0];self.assertIn('hidhide',args[args.index('-File')+1])
    def test_tampered_hidhide_never_runs(self):
        with patch('xbox_install.verify',side_effect=RuntimeError('tampered')),patch('xbox_install.subprocess.Popen') as run:
            with self.assertRaises(RuntimeError):xbox_install.install(True,component='hidhide')
            run.assert_not_called()
    def test_invalid_component_never_runs(self):
        with self.assertRaises(ValueError):xbox_install.install(True,component='other')

class UITests(unittest.TestCase):
    def setUp(self):
        for item in (patch('hidhide.prepare_access'),patch('hidhide.recover')):
            item.start();self.addCleanup(item.stop)
    make_ui=base.StandaloneDriverTests.make_ui
    def test_hidhide_install_decline_blocks_xbox(self):
        ui=self.make_ui();ui.jobs.put(('hide_probe',None,h.Missing()))
        with patch('xbox_ui.messagebox.askyesno',return_value=False):ui.tick()
        ui.begin.assert_not_called();ui.submit.assert_not_called()
    def test_hidhide_installer_consent_and_component(self):
        ui=self.make_ui();ui.jobs.put(('hide_driver_probe',None,h.Missing()))
        with patch('xbox_ui.messagebox.askyesno',return_value=True),patch('xbox_ui.install') as installer,patch('updater_state.verify',return_value='verified'):
            ui.tick();kind,fn=ui.submit.call_args.args;fn()
        self.assertEqual(kind,'hide_driver_install');self.assertTrue(installer.call_args.kwargs['consented']);self.assertEqual(installer.call_args.kwargs['component'],'hidhide')
    def test_hidhide_postinstall_missing_does_not_loop(self):
        ui=self.make_ui();ui.jobs.put(('hide_installed_probe',None,h.Missing('reboot required')));ui.tick()
        ui.submit.assert_not_called();ui.begin.assert_not_called();self.assertIn('실패',ui.worker.status)
    def test_hidhide_reboot_prevents_start(self):
        ui=self.make_ui();ui.jobs.put(('hide_install',3010,None));ui.tick()
        ui.begin.assert_not_called();self.assertIn('재부팅',ui.worker.status)
    def test_hidhide_inverse_prevents_start(self):
        ui=self.make_ui();ui.jobs.put(('hide_probe',{'inverse':True},None));ui.tick();ui.begin.assert_not_called()
    def test_xbox_always_checks_hidhide(self):
        ui=self.make_ui();ui.check_hidhide()
        ui.begin.assert_not_called();self.assertEqual(ui.submit.call_args.args[0],'hide_probe')
    def test_begin_enables_hiding_without_additional_dialog(self):
        from types import SimpleNamespace
        from xbox_ui import XboxUI
        ui=self.make_ui();ui.worker=Mock();ui.pending_path=b'fake'
        ui.app.studio_window=SimpleNamespace(device=Mock(current=lambda:0),busy=False,paths=[b'fake'])
        ui.app.remap_panel=Mock(busy=False);ui.app.shortcut=Mock()
        with patch('xbox_ui.messagebox.askyesno') as prompt:XboxUI.begin(ui)
        prompt.assert_not_called();self.assertTrue(ui.worker.use_hidhide);ui.worker.start.assert_called_once_with(b'fake')
    def test_app_close_waits_for_xbox_restore_worker(self):
        from types import SimpleNamespace
        from app import App
        ui=self.make_ui();ui.worker=Mock(alive=True);ui.close=Mock();ui.tick=Mock();ui.finish_close=Mock(return_value=True)
        app=SimpleNamespace(closing=False,stop=Mock(),shortcut=Mock(),battery=Mock(),xbox=ui,
            studio_window=Mock(busy=False),remap_panel=Mock(busy=False),engine=None,
            root=Mock(),save_session=Mock(),close_callback=Mock())
        app.close=lambda:App.close(app)
        app.close();ui.close.assert_called_once();app.close_callback.assert_not_called()
        ui.worker.alive=False;app.close();app.close_callback.assert_called_once()
    def test_xbox_ui_close_restores_hidden_session(self):
        from xbox_ui import XboxUI
        ui=self.make_ui();session=Mock();device=FakeDevice();backend=FakeBackend()
        ui.worker.use_hidhide=True
        with patch('hidhide.Session',return_value=session):
            ui.worker.start(b'fake',lambda:device,lambda:backend);until(lambda:bool(backend.states))
            XboxUI.close(ui);until(lambda:not ui.worker.alive)
        session.close.assert_called_once();self.assertTrue(ui.cancel.is_set())

if __name__=='__main__':unittest.main()
