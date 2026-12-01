import copy,json,sys,tempfile,threading,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from test_common_remap import ProfileDevice
from remapping import MacroClient
from device_settings import read_options,set_option,save_current
from studio_slots import device_lock,run_device
import test_studio_ui as studio_tests

class DeviceSettingsTests(unittest.TestCase):
    def setUp(self):
        self.d=ProfileDevice();self.c=MacroClient(self.d,sleep=lambda _:None)
        self.d.live['fields'][6]=bytes([15])+bytes(7)
        self.d.live['fields'][7]=bytes(8);self.d.live['fields'][9]=bytes(8)
        self.expected=self.c.studio.profile()
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
    def test_options_read_only(self):
        result=read_options(self.c)
        self.assertEqual(result['values'],dict(polling=0,idle_minutes=15,never_disconnect=0))
        self.assertFalse(self.d.writes())
    def test_set_only_requested_field_and_read_back(self):
        before=copy.deepcopy(self.d.live)
        result=set_option(self.c,self.expected,'polling',2)
        self.assertEqual(result['values']['polling'],2)
        before['fields'][9]=bytes([2])+bytes(7);self.assertEqual(before,self.d.live)
        self.assertEqual([p[2:5] for p in self.d.writes()],[bytes([1,9,2])])
    def test_option_range_blocks_writes(self):
        for key,value in [('polling',3),('idle_minutes',4),('idle_minutes',61),('never_disconnect',2)]:
            with self.assertRaises(ValueError):set_option(self.c,self.expected,key,value)
        self.assertFalse(self.d.writes())
    def test_changed_profile_blocks_options(self):
        with self.assertRaises(RuntimeError):set_option(self.c,dict(self.expected,name='Other'),'polling',1)
        self.assertFalse(self.d.writes())
    def test_save_one_slot_preserves_name_other_slots_and_backup(self):
        before=copy.deepcopy(self.d.profiles);live=copy.deepcopy(self.d.live)
        result=save_current(self.c,self.expected,self.temp.name)
        self.assertEqual(self.d.saved,[0]);self.assertEqual(self.d.profiles[0],live)
        for index in (2,31):self.assertEqual(self.d.profiles[index],before[index])
        backup=json.loads(Path(result['backup']).read_text(encoding='utf-8'))
        self.assertEqual(backup['slot']['name'],before[0]['name'].hex())
        self.assertFalse(result['profile']['edited']);self.assertFalse(self.d.activated)
    def test_backup_failure_prevents_save(self):
        with patch('device_settings.os.fsync',side_effect=OSError('disk full')):
            with self.assertRaises(OSError):save_current(self.c,self.expected,self.temp.name)
        self.assertFalse(self.d.saved)
    def test_corrupt_save_is_not_success_and_not_retried(self):
        self.d.corrupt_save=0
        with self.assertRaisesRegex(RuntimeError,'미확인'):save_current(self.c,self.expected,self.temp.name)
        self.assertEqual(self.d.saved,[0]);self.assertEqual(len(list(Path(self.temp.name).glob('*.json'))),1)
    def test_unknown_slot_no_save(self):
        with self.assertRaises(ValueError):save_current(self.c,dict(self.expected,index=None),self.temp.name)
        self.assertFalse(self.d.saved)
    def test_lock_timeout_never_opens_device(self):
        lock=Mock();lock.acquire.return_value=False
        hid=SimpleNamespace(device=Mock())
        with patch('studio_slots._DEVICE_LOCK',lock),patch.dict(sys.modules,{'hid':hid}):
            with self.assertRaises(TimeoutError):run_device(b'fake',action='read_profile')
            hid.device.assert_not_called();lock.release.assert_not_called()
    def test_lock_released_after_error(self):
        lock=Mock();lock.acquire.return_value=True
        with patch('studio_slots._DEVICE_LOCK',lock):
            with self.assertRaises(ValueError):
                with device_lock():raise ValueError('failure')
        lock.release.assert_called_once()

class SaveEditsTests(unittest.TestCase):
    setUp=DeviceSettingsTests.setUp
    def test_batch_save_applies_all_fields_and_backs_up_before_changes(self):
        import struct
        changes=dict(polling=2,idle_minutes=30,never_disconnect=1,intensity=130,gain=1.5,trigger=4)
        old=copy.deepcopy(self.d.live)
        result=save_current(self.c,self.expected,self.temp.name,changes=changes)
        self.assertEqual(self.d.saved,[0]);self.assertEqual(result['settings'],changes)
        self.assertEqual(self.d.profiles[0]['fields'][1][:4],struct.pack('<f',1.5))
        self.assertEqual(self.d.profiles[0]['fields'][0x13][0],130)
        backup=json.loads(Path(result['backup']).read_text(encoding='utf-8'))
        self.assertEqual(backup['current']['fields']['9'],old['fields'][9].hex())
    def test_unchanged_screen_values_skip_ram_writes(self):
        save_current(self.c,self.expected,self.temp.name,changes=dict(polling=0,idle_minutes=15,never_disconnect=0))
        self.assertFalse(self.d.writes());self.assertEqual(self.d.saved,[0])

    def test_invalid_batch_never_writes(self):
        with self.assertRaises(ValueError):save_current(self.c,self.expected,self.temp.name,changes=dict(polling=2,idle_minutes=99))
        self.assertFalse(self.d.writes())
    def test_batch_backup_failure_never_applies(self):
        with patch('device_settings.os.fsync',side_effect=OSError('full')):
            with self.assertRaises(OSError):save_current(self.c,self.expected,self.temp.name,changes=dict(polling=2))
        self.assertFalse(self.d.writes())
    def test_batch_apply_failure_does_not_save_or_retry(self):
        original=self.c.studio.control_packet
        def fail(command,field,*args):
            if command==1 and field==6:raise OSError('lost')
            return original(command,field,*args)
        with patch.object(self.c.studio,'control_packet',side_effect=fail):
            with self.assertRaisesRegex(RuntimeError,'미확인'):save_current(self.c,self.expected,self.temp.name,changes=dict(polling=2,idle_minutes=30))
        self.assertFalse(self.d.saved)
        self.assertEqual(len([p for p in self.d.writes() if p[2]==1 and p[3]==9]),1)

class DeviceSettingsUITests(unittest.TestCase):
    setUp=studio_tests.StudioUITests.setUp
    tearDown=studio_tests.StudioUITests.tearDown
    pump=studio_tests.StudioUITests.pump
    writes=studio_tests.StudioUITests.writes
    def test_current_profile_is_queried_before_slots(self):
        self.pump()
        self.assertEqual(self.calls[0][1],'read_profile');self.assertIsNone(self.calls[1][1])
    def test_profile_visible_while_slot_scan_is_pending(self):
        self.pump();release=threading.Event();original=self.p.io
        def query(path,index=None,action=None,value=None):
            if action=='read_profile':return dict(index=0,name='First-visible',edited=False)
            if action is None:release.wait(1)
            return original(path,index,action,value)
        with patch.object(self.p,'io',side_effect=query):
            self.p.read();self.pump(.2)
            self.assertTrue(self.p.busy);self.assertIn('First-visible',self.p.loaded_label.cget('text'))
            release.set();self.pump(.3)
    def test_studio_start_failure_recovers_controls(self):
        self.pump()
        with patch('studio_ui.threading.Thread.start',side_effect=RuntimeError('cannot start')):
            self.p.read_strengths();self.pump(.2)
        self.assertFalse(self.p.busy);self.assertEqual(str(self.p.refresh['state']),'normal')
        self.assertIn('작업 시작 실패',self.p.status.get())
    def test_diagnostics_without_pico_no_device_writes(self):
        from device_settings_ui import DeviceSettingsWindow
        self.pump();self.p.paths=[];self.app.closing=False
        dialog=DeviceSettingsWindow(self.p)
        with patch('device_settings_ui.device_operation') as operation,patch('xbox_backend.probe',side_effect=RuntimeError('driver absent')),patch('hidhide.diagnostics',return_value={'driver_error':'absent'}):
            dialog.diagnose();self.pump(.25);operation.assert_not_called()
        text=dialog.text.get('1.0','end');self.assertIn('선택한 Pico 없음',text);self.assertIn('driver absent',text)
        self.assertFalse(dialog.active)

class SettingsRegressionTests(unittest.TestCase):
    setUp=DeviceSettingsUITests.setUp
    tearDown=DeviceSettingsUITests.tearDown
    pump=DeviceSettingsUITests.pump
    # Reuse the isolated Studio fixture, without inheriting its test cases.
    def make_dialog(self):
        from device_settings_ui import DeviceSettingsWindow
        self.pump();self.app.closing=False
        d=DeviceSettingsWindow(self.p);d.kind='read'
        d.done(dict(profile=dict(self.p.profile),values=dict(polling=0,idle_minutes=15,never_disconnect=0),errors={},firmware='1.42.0'),None)
        return d
    def test_save_includes_unapplied_options_and_strength(self):
        d=self.make_dialog();d.rate.current(2);d.minutes.set('25');d.never.set(True)
        self.p.intensity_value.set(151);self.p.schedule_strength('intensity',1000)
        with patch('device_settings_ui.messagebox.askyesno',return_value=True),patch.object(d,'launch') as launch,patch.object(d,'run',side_effect=lambda path,fn:fn('client')),patch('device_settings_ui.save_current') as save:
            d.save();self.assertIsNone(self.p.edit_id)
            fn,kind=launch.call_args.args;self.assertEqual(kind,'save');fn()
            self.assertEqual(save.call_args.kwargs['changes'],dict(polling=2,idle_minutes=25,never_disconnect=1,intensity=151,gain=1.3,trigger=0))

    def test_save_blocks_unapplied_ps_shortcut(self):
        from types import SimpleNamespace
        d=self.make_dialog();rows=tuple([bytes(35)]*32)
        self.app.remap_panel=SimpleNamespace(busy=False,snapshot=SimpleNamespace(rows=rows,disabled=0,ps_shortcut=1),rows=list(rows),disabled=0,disable_ps=Mock(get=Mock(return_value=True)))
        with patch('device_settings_ui.messagebox.askyesno',return_value=False) as ask:
            d.save();ask.assert_not_called()

    def test_cancelled_profile_hint_waits_for_terminal_result(self):
        self.pump();p=self.p;old=p.generation;p.busy=True;p.cancel_pending()
        p.queue.put((old,'profile_hint',dict(index=0,name='old',edited=False),None))
        p.poll()
        waiting=p.busy
        p.queue.put((old,'slots',[],None));p.poll()
        self.assertTrue(waiting);self.assertFalse(p.busy)

    def test_cancelled_extension_unlocks_panel(self):
        d=self.make_dialog();gate=threading.Event()
        d.launch(lambda:gate.wait(1),'read');self.p.cancel_pending();gate.set();self.pump(.25)
        self.assertFalse(self.p.busy);self.assertFalse(d.active);self.assertIsNone(d.timer)
    def test_applying_one_option_keeps_other_edits(self):
        d=self.make_dialog();d.minutes.set('25');d.never.set(True)
        result=dict(profile=dict(d.data['profile']),values=dict(polling=2,idle_minutes=15,never_disconnect=0),errors={},firmware='1.42.0')
        with patch.object(d,'run',return_value=result):d.apply('polling',2);self.pump(.25)
        self.assertEqual(d.minutes.get(),'25');self.assertTrue(d.never.get())
        self.assertEqual(d.data['values']['idle_minutes'],15)

if __name__=='__main__':unittest.main()
