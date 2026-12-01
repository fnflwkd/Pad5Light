import ctypes
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock,patch,MagicMock
from xbox_input import XboxInput,decode,axis,NEUTRAL
from xbox_backend import Report,DriverMissing,check
import xbox_install
from xbox_ui import XboxUI

def fake_process(code=0, lines=('Windows install process started.\n',)):
    p=MagicMock();p.__enter__.return_value=p;p.stdout=iter(lines);p.wait.return_value=code
    return p

def packet(buttons=0,hat=8):
    raw=bytearray(64);raw[0]=1;raw[1:5]=bytes([128]*4);raw[8]=buttons|hat
    return bytes(raw)

class InputTests(unittest.TestCase):
    def test_neutral_and_report_abi(self):
        self.assertEqual(decode(packet()),NEUTRAL);self.assertEqual(ctypes.sizeof(Report),12)
    def test_axis_endpoints_and_monotonic(self):
        self.assertEqual([axis(n) for n in (0,128,255)],[-32768,0,32767])
        self.assertEqual([axis(n,True) for n in (0,128,255)],[32767,0,-32768])
        self.assertEqual(sorted(axis(n) for n in range(256)),[axis(n) for n in range(256)])
    def test_buttons_and_triggers_independent(self):
        raw=bytearray(packet(0xf0));raw[9]=0xf3;raw[10]=1;raw[5]=17;raw[6]=231
        self.assertEqual(decode(raw)[:3],(0xf7f0,17,231))
    def test_hat_diagonals(self):
        self.assertEqual([decode(packet(hat=n))[0] for n in range(9)],[1,9,8,10,2,6,4,5,0])
    def test_touch_mute_do_not_create_xbox_buttons(self):
        raw=bytearray(packet());raw[10]=6;self.assertEqual(decode(raw),NEUTRAL)
    def test_invalid_reports(self):
        for raw in (b'',bytes(64),packet()[:-1],packet(hat=15)):
            with self.assertRaises(ValueError):decode(raw)
    def test_driver_missing_is_distinct(self):
        with self.assertRaises(DriverMissing):check(0xe0000001)
        with self.assertRaises(RuntimeError):check(0xe0000002)
        check(0x20000000)

class FakeDevice:
    def __init__(self,raw=None):self.raw=raw or packet();self.closed=False;self.reads=0;self.writes=[]
    def write(self,data):self.writes.append(bytes(data));return len(data)
    def open_path(self,path):self.path=path
    def set_nonblocking(self,value):self.nonblocking=value
    def read(self,length,timeout):
        if timeout==0:return []
        self.reads+=1;time.sleep(.002);return self.raw
    def close(self):self.closed=True

class FakeBackend:
    def __init__(self):self.states=[];self.closed=False
    def update(self,state):self.states.append(state)
    def set_feedback(self,receive):self.receive=receive
    def close(self):self.states.append(NEUTRAL);self.closed=True

def until(predicate):
    deadline=time.monotonic()+2
    while not predicate() and time.monotonic()<deadline:time.sleep(.005)
    if not predicate():raise AssertionError('Worker did not reach expected state')

class WorkerTests(unittest.TestCase):
    def test_off_has_no_thread(self):
        w=XboxInput();self.assertIsNone(w.thread);self.assertFalse(w.alive)
    def test_repeated_state_deduplicated_and_stop_releases(self):
        w=XboxInput();d=FakeDevice(packet(0x20));b=FakeBackend()
        try:
            w.start(b'fake',lambda:d,lambda:b);until(lambda:d.reads>15)
            self.assertEqual(len(b.states),1);self.assertEqual(b.states[0][0],0x1000)
        finally:w.stop()
        self.assertFalse(w.alive);self.assertTrue(d.closed);self.assertTrue(b.closed)
        self.assertEqual(b.states[-1],NEUTRAL)
    def test_pause_neutral_and_resume_current_input(self):
        w=XboxInput();d=FakeDevice(packet(0x20));b=FakeBackend()
        try:
            w.start(b'fake',lambda:d,lambda:b);until(lambda:bool(b.states))
            w.paused.set();until(lambda:b.states[-1]==NEUTRAL)
            d.raw=packet(0x40);w.paused.clear();until(lambda:b.states[-1][0]==0x2000)
        finally:w.stop()
    def test_disconnect_closes_and_neutralizes(self):
        w=XboxInput();d=FakeDevice();b=FakeBackend()
        w.start(b'fake',lambda:d,lambda:b);until(lambda:bool(b.states))
        d.read=Mock(side_effect=OSError('disconnected'));until(lambda:not w.alive)
        self.assertTrue(d.closed);self.assertTrue(b.closed);self.assertIn('disconnected',w.status)
    def test_cleanup_errors_are_reported_and_other_handles_closed(self):
        w=XboxInput();d=FakeDevice();b=FakeBackend()
        b.close=Mock(side_effect=OSError('backend close failed'))
        w.start(b'fake',lambda:d,lambda:b);until(lambda:bool(b.states));w.stop()
        self.assertFalse(w.alive);self.assertTrue(d.closed)
        self.assertIn('backend close failed',w.status);self.assertIsNotNone(w.cleanup_error)

    def test_malformed_input_does_not_create_virtual_device(self):
        w=XboxInput();d=FakeDevice(bytes(64));factory=Mock()
        w.start(b'fake',lambda:d,factory);until(lambda:not w.alive)
        factory.assert_not_called();self.assertTrue(d.closed)
    def test_backend_failure_closes_physical_handle(self):
        w=XboxInput();d=FakeDevice();w.start(b'fake',lambda:d,Mock(side_effect=DriverMissing('missing')))
        until(lambda:not w.alive);self.assertTrue(d.closed)
    def test_input_silence_stops(self):
        w=XboxInput();d=FakeDevice();b=FakeBackend();w.start(b'fake',lambda:d,lambda:b)
        until(lambda:bool(b.states));d.raw=[];until(lambda:not w.alive)
        self.assertTrue(b.closed);self.assertIn('끊겨',w.status)

class InstallerTests(unittest.TestCase):
    def test_declined_never_downloads_or_runs(self):
        with patch('urllib.request.urlopen') as net,patch('xbox_install.subprocess.Popen') as run:
            with self.assertRaises(PermissionError):xbox_install.install(False)
            net.assert_not_called();run.assert_not_called()
    def test_tampered_file_rejected(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'setup.exe';p.write_bytes(b'bad')
            with self.assertRaises(RuntimeError):xbox_install.verify(p)
    def test_cancelled_before_execution(self):
        cancel=threading.Event();cancel.set()
        with patch('urllib.request.urlopen') as net,patch('xbox_install.subprocess.Popen') as run:
            with self.assertRaises(RuntimeError):xbox_install.install(True,cancel)
            net.assert_not_called();run.assert_not_called()
    def test_bad_bundle_never_executes(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/xbox_install.INSTALLER).write_bytes(b'bad')
            (folder/'install-driver.ps1').write_text('')
            with patch('xbox_install.BUNDLE',folder),patch('xbox_install.subprocess.Popen') as run:
                with self.assertRaises(RuntimeError):xbox_install.install(True)
                run.assert_not_called()
    def test_missing_bundle_explained(self):
        with TemporaryDirectory() as tmp,patch('xbox_install.BUNDLE',Path(tmp)),patch('xbox_install.subprocess.Popen') as run:
            with self.assertRaisesRegex(RuntimeError,'ViGEmBus'):xbox_install.install(True)
            run.assert_not_called()
    def test_successful_verified_install_preserves_reboot_result(self):
        with patch('urllib.request.urlopen') as net,patch('xbox_install.subprocess.Popen',return_value=fake_process(3010)) as run:
            self.assertEqual(xbox_install.install(True),3010)
            run.assert_called_once();net.assert_not_called()
            args=run.call_args.args[0]
            self.assertTrue(Path(args[0]).is_file())
            self.assertTrue(Path(args[args.index('-File')+1]).is_file())
    def test_installer_rejection_is_reported(self):
        with patch('xbox_install.subprocess.Popen',return_value=fake_process(1)):
            with self.assertRaises(RuntimeError):xbox_install.install(True)

class UITests(unittest.TestCase):
    def test_declined_install_keeps_audio_engine(self):
        import queue
        engine=object();u=object.__new__(XboxUI)
        u.app=SimpleNamespace(closing=False,root=None,engine=engine,
            studio_window=SimpleNamespace(device=SimpleNamespace(current=lambda:-1),paths=[]))
        u.worker=XboxInput();u.jobs=queue.Queue();u.jobs.put(('probe',None,DriverMissing()))
        u.busy=True;u.dialog=None;u.button=Mock();u.submit=Mock()
        with patch('xbox_ui.messagebox.askyesno',return_value=False):u.tick()
        u.submit.assert_not_called();self.assertIs(u.app.engine,engine)
    def test_selection_changed_during_probe_cannot_start(self):
        u=object.__new__(XboxUI);u.worker=Mock();u.pending_path=b'old'
        u.app=SimpleNamespace(closing=False,studio_window=SimpleNamespace(busy=False,
            device=SimpleNamespace(current=lambda:0),paths=[b'new']),remap_panel=SimpleNamespace(busy=False))
        u.begin();u.worker.start.assert_not_called()
    def test_unreleased_shortcut_blocks_xbox_start(self):
        u=object.__new__(XboxUI);u.worker=Mock();u.pending_path=b'pad';u.start_requested=True
        u.app=SimpleNamespace(closing=False,studio_window=SimpleNamespace(busy=False,
            device=SimpleNamespace(current=lambda:0),paths=[b'pad']),remap_panel=Mock(busy=False),
            shortcut=Mock())
        u.app.shortcut.stop.return_value=False
        u.begin()
        u.worker.start.assert_not_called();self.assertFalse(u.start_requested)
        self.assertIn('음소거 단축키',u.worker.status)

class StandaloneDriverTests(unittest.TestCase):
    def make_ui(self):
        import queue
        u=object.__new__(XboxUI);u.worker=XboxInput();u.busy=False;u.dialog=None
        u.app=SimpleNamespace(closing=False,root=None,studio_window=SimpleNamespace(device=SimpleNamespace(current=lambda:-1),paths=[]))
        u.jobs=queue.Queue();u.button=Mock();u.submit=Mock();u.begin=Mock();u.cancel=threading.Event()
        u.close_retry=False;u.close_error=None;u.close_ack=False
        return u
    def test_shortcut_recovers_once_only_after_normal_xbox_stop(self):
        for lost in (False,True):
            with self.subTest(lost=lost):
                u=self.make_ui()
                panel=u.app.studio_window;panel.device.current=lambda:0;panel.paths=[b'pad']
                panel.connected=True;panel.invalidate=Mock()
                u.app.sync_shortcut=Mock();u.shortcut_restore_path=b'pad'
                u.worker.path=b'pad';u.worker.input_lost=lost
                u.tick();u.tick()
                self.assertEqual(u.app.sync_shortcut.call_count,0 if lost else 1)
                self.assertIsNone(u.shortcut_restore_path)
    def test_worker_start_failure_recovers_busy(self):
        u=self.make_ui();u.operation_started=None
        with patch('xbox_ui.threading.Thread.start',side_effect=RuntimeError('cannot start')):
            XboxUI.submit(u,'driver_probe',lambda:None)
        u.tick();self.assertFalse(u.busy);self.assertIn('작업 시작 실패',u.worker.status)

    def test_probe_without_device(self):
        u=self.make_ui();u.prepare_driver()
        self.assertIsNone(u.pending_path)
        self.assertEqual(u.submit.call_args.args[0],'driver_probe')
    def test_missing_driver_requires_consent_without_device(self):
        u=self.make_ui();u.jobs.put(('driver_probe',None,DriverMissing()))
        with patch('xbox_ui.messagebox.askyesno',return_value=True),patch('xbox_ui.install',return_value=0) as install:
            u.tick()
            kind,fn=u.submit.call_args.args
            self.assertEqual(kind,'driver_install');fn()
            self.assertTrue(install.call_args.kwargs['consented'])
        u.begin.assert_not_called()
    def test_installed_driver_does_not_start_virtual_pad(self):
        u=self.make_ui();u.jobs.put(('driver_probe',True,None));u.tick()
        u.begin.assert_not_called()
        self.assertEqual(u.submit.call_args.args[0],'hide_driver_probe')
        u.jobs.put(('hide_driver_probe',{'inverse':False},None));u.tick()
        self.assertIn('준비 완료',u.worker.status)
    def test_install_completion_checks_driver_without_start(self):
        u=self.make_ui();u.jobs.put(('driver_install',0,None));u.tick()
        self.assertEqual(u.submit.call_args.args[0],'driver_installed_probe')
        u.jobs.put(('driver_installed_probe',True,None));u.tick();u.begin.assert_not_called()
    def test_reboot_does_not_probe_or_start(self):
        u=self.make_ui();u.jobs.put(('driver_install',3010,None));u.tick()
        self.assertEqual(u.submit.call_args.args[0],'hide_driver_probe')
        u.jobs.put(('hide_driver_probe',{'inverse':False},None));u.tick()
        u.begin.assert_not_called();self.assertIn('재부팅',u.worker.status)

class DriverProgressTests(unittest.TestCase):
    make_ui=StandaloneDriverTests.make_ui
    def test_stream_is_delivered_before_process_wait(self):
        events=[];p=fake_process(0,('Publisher signature verified.\n','MSI: InstallFiles\n'))
        def wait():
            self.assertIn('MSI: InstallFiles',events);return 0
        p.wait.side_effect=wait
        with patch('xbox_install.subprocess.Popen',return_value=p):xbox_install.install(True,progress=events.append)
        self.assertIn('게시자 서명 검증 완료',events)
    def test_uninstall_requires_explicit_consent(self):
        with patch('xbox_install.subprocess.Popen') as popen:
            with self.assertRaises(PermissionError):xbox_install.install(action='uninstall')
            popen.assert_not_called()
    def test_uninstall_passes_fixed_action_and_logs(self):
        events=[]
        with patch('xbox_install.subprocess.Popen',return_value=fake_process(3010)) as popen:
            self.assertEqual(xbox_install.install(True,action='uninstall',progress=events.append),3010)
            args=popen.call_args.args[0]
            self.assertEqual(args[args.index('-Action')+1],'uninstall')
            self.assertIn('-LogPath',args)
        self.assertTrue(any('3010' in e for e in events))
    def test_uac_cancel_is_distinguished(self):
        with patch('xbox_install.subprocess.Popen',return_value=fake_process(1223)):
            with self.assertRaises(xbox_install.DriverCancelled):xbox_install.install(True)
    def test_progress_does_not_unlock_busy_controls(self):
        u=self.make_ui();u.busy=True;u.jobs.put(('progress','in progress',None));u.tick()
        self.assertTrue(u.busy);self.assertIn('in progress',u.logs[-1])
    def test_remove_decline_never_submits(self):
        u=self.make_ui()
        with patch('xbox_ui.messagebox.askyesno',return_value=False):u.remove_driver()
        u.submit.assert_not_called()
    def test_remove_consent_runs_uninstall(self):
        u=self.make_ui()
        with patch('xbox_ui.messagebox.askyesno',return_value=True),patch('xbox_ui.install') as installer:
            u.remove_driver();kind,fn=u.submit.call_args.args;fn()
        self.assertEqual(kind,'uninstall');self.assertEqual(installer.call_args.kwargs['action'],'uninstall')
    def test_removal_success_requires_missing_bus(self):
        u=self.make_ui();u.jobs.put(('uninstall',0,None));u.tick()
        self.assertEqual(u.submit.call_args.args[0],'removed_probe')
        u.jobs.put(('removed_probe',None,DriverMissing()));u.tick()
        self.assertIn('제거 완료',u.worker.status)
    def test_remaining_bus_not_reported_removed(self):
        u=self.make_ui();u.jobs.put(('removed_probe',None,None));u.tick()
        self.assertNotIn('제거 완료',u.worker.status);self.assertIn('아직 연결',u.worker.status)
    def test_log_memory_is_bounded(self):
        u=self.make_ui()
        for i in range(1000):u.record(str(i))
        self.assertEqual(len(u.logs),300)

if __name__=='__main__':unittest.main()
