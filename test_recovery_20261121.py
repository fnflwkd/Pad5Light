import unittest,json
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from dataclasses import replace
import test_disconnect_recovery as disconnect
import test_xbox_source_remap as source
import test_temporary_remap as temporary

class DiscoveryTests(unittest.TestCase):
    setUp=disconnect.ReconnectUITests.setUp
    tearDown=disconnect.ReconnectUITests.tearDown
    pump=disconnect.ReconnectUITests.pump
    def test_mismatched_journal_does_not_block_profile_read(self):
        self.pump()
        with patch('xbox_remap_session.pending',return_value=True),patch('xbox_remap_session.recover_all',side_effect=RuntimeError('external change')),patch('hidhide.pending',return_value=False):
            self.p.discover();self.pump(1.2)
        self.assertTrue(self.p.connected);self.assertIsNotNone(self.p.profile)
        self.assertTrue(self.p.intensity_known);self.assertFalse(self.p.busy)
        self.assertIn('external change',self.p.status.get())
    def test_hiding_recovery_error_does_not_block_read(self):
        self.pump()
        with patch('hidhide.pending',return_value=True),patch('hidhide.recover_all',side_effect=RuntimeError('hide conflict')):
            self.p.discover();self.pump(1.2)
        self.assertTrue(self.p.connected);self.assertIn('hide conflict',self.p.status.get())

class KeepTests(unittest.TestCase):
    setUp=source.LeaseTests.setUp
    snapshot=source.LeaseTests.snapshot
    def test_keep_current_archives_without_device_write(self):
        import xbox_remap_session as x
        self.session.begin();self.session.release()
        self.current=replace(self.current,profile={'index':2,'name':'changed'})
        count=len(self.writes)
        with patch.object(x,'folder',return_value=self.session.root),patch('hid.device',return_value=Mock()),patch.object(x,'MacroClient',return_value=self.client):
            x.keep_current(b'test')
        self.assertEqual(count,len(self.writes));self.assertFalse(self.session.file.exists())
        records=list((self.session.root/'archived').glob('*.json'));self.assertEqual(len(records),1)
        saved=json.loads(records[0].read_text());self.assertEqual(saved['original_journal']['mask'],self.original.disabled)
    def test_keep_failed_read_preserves_journal(self):
        import xbox_remap_session as x
        self.session.begin();self.session.release();before=self.session.file.read_bytes()
        with patch.object(x,'folder',return_value=self.session.root),patch('hid.device',return_value=Mock()),patch.object(x,'MacroClient',return_value=self.client):
            self.client.read.side_effect=OSError('missing')
            with self.assertRaises(OSError):x.keep_current(b'test')
        self.assertEqual(before,self.session.file.read_bytes())

class PriorTemporaryTests(unittest.TestCase):
    setUp=temporary.TemporaryTests.setUp
    apply=temporary.TemporaryTests.apply
    def test_previous_run_restores_but_current_session_is_preserved(self):
        import temporary_remap as t
        original=self.client.read();applied=self.apply(original,'×')
        with patch.object(t,'device_operation',side_effect=lambda path,fn:fn(self.client)) as restore:
            self.assertEqual(t.recover_previous([self.path]),[]);restore.assert_not_called()
            t.release(self.path)
            self.assertEqual(t.recover_previous([self.path]),[])
        self.assertEqual(self.client.read(),original);self.assertFalse(t.pending())
    def test_previous_run_failure_releases_owner_and_keeps_record(self):
        import temporary_remap as t
        self.apply(self.client.read(),'×');t.release(self.path)
        with patch.object(t,'device_operation',side_effect=OSError('missing')):
            self.assertIn('missing',t.recover_previous([self.path])[0])
        self.assertTrue(t.pending());self.assertNotIn(self.path,t._owners)

class ReadGuardTests(unittest.TestCase):
    def test_pending_allows_read_but_blocks_writes(self):
        from xbox_settings_job import run
        app=NS(closing=False);fn=Mock(return_value=42)
        with patch('xbox_remap_session.pending',return_value=True):
            self.assertEqual(run(app,fn,readonly=True),42)
            with self.assertRaises(RuntimeError):run(app,fn)
        fn.assert_called_once()

class RollbackTests(unittest.TestCase):
    setUp=temporary.TemporaryTests.setUp
    apply=temporary.TemporaryTests.apply
    def test_partial_temporary_failure_rolls_back_without_flash(self):
        import temporary_remap as t
        original=self.client.read();real=self.client.apply;calls=[]
        def fail_once(*args,**kwargs):
            calls.append(1)
            result=real(*args,**kwargs)
            if len(calls)==1:raise OSError('lost final reply')
            return result
        with patch.object(self.client,'apply',side_effect=fail_once):
            with self.assertRaisesRegex(RuntimeError,'적용 직전'):self.apply(original,'×')
        self.assertEqual(self.client.read(),original);self.assertFalse(t.pending())
        self.assertFalse(any(p[2]==0x19 for p in self.device.sent))
    def test_repeated_edit_failure_preserves_previous_temporary_session(self):
        import temporary_remap as t
        original=self.client.read();previous=self.apply(original,'×');evidence=t.path_for(self.path).read_bytes()
        real=self.client.apply;calls=[]
        def fail_once(*args,**kwargs):
            result=real(*args,**kwargs);calls.append(1)
            if len(calls)==1:raise OSError('lost reply')
            return result
        with patch.object(self.client,'apply',side_effect=fail_once):
            with self.assertRaisesRegex(RuntimeError,'적용 직전'):self.apply(previous,'○')
        self.assertEqual(self.client.read(),previous)
        self.assertEqual(json.loads(t.path_for(self.path).read_bytes()),json.loads(evidence))
        self.assertEqual(t.restore(self.client,self.path),original)
