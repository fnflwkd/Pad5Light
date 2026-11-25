import copy,json,tempfile,unittest
from pathlib import Path
from common_remap import CommonRemap
from common_remap_fields import FIELDS
from remapping import MacroClient,make_record
from test_remapping import FakeDevice

class ProfileDevice(FakeDevice):
    def __init__(self):
        super().__init__();self.active=0;self.saved=[];self.activated=[];self.corrupt_save=None
        self.profiles={}
        for index in (0,2,31):
            fields={fid:bytes([index+1])*8 for fid in FIELDS}
            fields[0]=bytes([19])+bytes(7);fields[0x6c]=b'\xff'*4+bytes(4);fields[0x0e]=b'\x01'+bytes(7)
            self.profiles[index]=dict(fields=fields,effects={f'{t}:{i}':bytes([index,t,i])*4+b'\0' for t in range(2) for i in range(5)},opaque=bytes([index])*27,name=f'Profile{index}'.encode().ljust(16,b'\0'))
        self.live=copy.deepcopy(self.profiles[0])
    def send_feature_report(self,p):
        cmd=p[2];r=bytearray(64);r[:3]=bytes([0x84,0x66,cmd])
        if cmd==0x0a:
            i=p[3];r[4]=i
            if i in self.profiles:r[5]=1;r[6]=19;r[7:23]=self.profiles[i]['name']
        elif cmd==0x0d:
            i,f=p[3:5];r[4:6]=p[3:5];r[6:14]=self.profiles[i]['fields'][f]
        elif cmd in (0x12,0x15):
            if cmd==0x15:
                i,t,n=p[3:6];r[4:7]=p[3:6];r[7:20]=self.profiles[i]['effects'][f'{t}:{n}']
            else:
                t,n=p[3:5];v=self.live['effects'][f'{t}:{n}'];r[4:6]=p[3:5];r[6:17]=v[2:];r[17:19]=v[:2]
        elif cmd==9:
            i=p[3];self.active=i;self.live=copy.deepcopy(self.profiles[i]);self.activated.append(i);r[4]=i
            self.disabled=int.from_bytes(self.live['fields'][0x6c][:4],'little');self.ps=self.live['fields'][0x0e][0]
        elif cmd==8:
            i=p[3];self.saved.append(i);self.profiles[i]=copy.deepcopy(self.live);self.profiles[i]['name']=p[4:20];r[4]=i
            if i==self.corrupt_save:self.profiles[i]['fields'][1]=bytes(8)
        elif cmd==0x67:
            r[0]=0x81;r[4]=self.active;r[5]=self.live!=self.profiles[self.active];r[6:22]=self.profiles[self.active]['name']
        elif cmd==4:
            r[0]=0x81;r[3]=p[3];r[4:12]=self.live['fields'][p[3]]
        elif cmd==1:
            f=p[3];length=4 if f in (1,0x6c) else 1
            self.live['fields'][f]=p[4:4+length]+bytes(8-length)
            return super().send_feature_report(p)
        else:return super().send_feature_report(p)
        self.sent.append(p);self.reply=bytes(r);return 64

class CommonRemapTests(unittest.TestCase):
    def setUp(self):
        self.d=ProfileDevice();self.c=MacroClient(self.d,sleep=lambda _:None)
        self.original=self.c.read();self.rows=list(self.original.rows);self.rows[0]=make_record(1<<5,'Keyboard','Q')
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
    def test_all_32_slots_preserve_other_fields_effects_names_and_return(self):
        before=copy.deepcopy(self.d.profiles)
        result,count=CommonRemap(self.c).apply(self.original,self.rows,0xfffffffe,False,self.tmp.name)
        self.assertEqual(count,3);self.assertEqual(self.d.saved,[0,2,31]);self.assertEqual(self.d.active,0)
        self.assertEqual(result.disabled,0xfffffffe);self.assertFalse(result.profile['edited'])
        for i,p in before.items():
            p['fields'][0x6c]=b'\xfe\xff\xff\xff'+bytes(4);self.assertEqual(self.d.profiles[i],p)
        self.assertFalse(any(p[2] in (2,3,7) for p in self.d.sent))
        journal=json.loads(next(Path(self.tmp.name).glob('common-*.json')).read_text(encoding='utf8'))
        self.assertEqual(journal['phase'],'complete');self.assertEqual(journal['completed'],[0,2,31])
    def test_dirty_current_profile_blocks_before_any_write(self):
        self.d.live['fields'][1]=bytes(8);original=self.c.read()
        with self.assertRaisesRegex(ValueError,'미저장'):CommonRemap(self.c).apply(original,self.rows,0xfffffffe,False,self.tmp.name)
        self.assertFalse(self.d.saved);self.assertFalse(self.d.activated);self.assertFalse(self.d.writes())
    def test_no_change_skips_all_profile_flash_writes(self):
        CommonRemap(self.c).apply(self.original,self.original.rows,0xffffffff,False,self.tmp.name)
        self.assertFalse(self.d.saved);self.assertFalse(self.d.activated)
    def test_save_mismatch_stops_without_retry_or_false_success(self):
        self.d.corrupt_save=2
        with self.assertRaisesRegex(RuntimeError,'저장 후 검증'):CommonRemap(self.c).apply(self.original,self.rows,0xfffffffe,False,self.tmp.name)
        self.assertEqual(self.d.saved,[0,2]);self.assertNotIn(31,self.d.activated)
    def test_ps_consent_is_checked_for_every_profile_before_changes(self):
        self.rows[0]=make_record(1<<16,'Keyboard','Q')
        with self.assertRaisesRegex(ValueError,'PS 단축키'):CommonRemap(self.c).apply(self.original,self.rows,0xfffffffe,False,self.tmp.name)
        self.assertFalse(self.d.writes());self.assertFalse(self.d.saved)
        result,_=CommonRemap(self.c).apply(self.original,self.rows,0xfffffffe,True,self.tmp.name)
        self.assertEqual(result.ps_shortcut,0)
        self.assertTrue(all(p['fields'][0x0e]==bytes(8) for p in self.d.profiles.values()))

    def test_no_writes_when_backup_cannot_be_committed(self):
        from unittest.mock import patch
        with patch('common_remap.os.replace',side_effect=OSError('disk full')):
            with self.assertRaises(OSError):CommonRemap(self.c).apply(self.original,self.rows,0xfffffffe,False,self.tmp.name)
        self.assertFalse(self.d.saved);self.assertFalse(self.d.activated);self.assertFalse(self.d.writes())
    def test_command_timeout_never_resends_save(self):
        from unittest.mock import Mock
        self.d.get_feature_report=Mock(return_value=bytes(64))
        with self.assertRaises(TimeoutError):CommonRemap(self.c).packet(8,b'\0'+bytes(16),b'\0')
        self.assertEqual(self.d.saved,[0])
    def test_cancel_after_save_does_not_continue_or_claim_success(self):
        send=self.d.send_feature_report
        def cancel(packet):
            result=send(packet)
            if packet[2]==8:self.c.valid=lambda:False
            return result
        self.d.send_feature_report=cancel
        with self.assertRaises(RuntimeError):CommonRemap(self.c).apply(self.original,self.rows,0xfffffffe,False,self.tmp.name)
        self.assertEqual(self.d.saved,[0]);self.assertEqual(self.d.activated,[0])
        journal=json.loads(next(Path(self.tmp.name).glob('common-*.json')).read_text(encoding='utf8'))
        self.assertEqual(journal['phase'],'saving_0');self.assertEqual(journal['completed'],[])
