import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from automatic_recovery import tick
class Tests(unittest.TestCase):
 def run_case(self,busy=False,draft=False,pending=True):
  app=NS(closing=False,remap_panel=Mock(),studio_window=Mock(),xbox=NS(worker=NS(alive=False)))
  with patch('task_exclusion.device_work_active',return_value=busy),patch('task_exclusion.management_busy',return_value=False),patch('remap_state.has_pending_edits',return_value=draft),patch('xbox_remap_session.pending',return_value=pending),patch('temporary_remap.previous_pending',return_value=False),patch('hidhide.pending',return_value=False):
   tick(app,100);tick(app,101)
  return app
 def test_retry_once_in_interval(self):self.run_case().studio_window.discover.assert_called_once()
 def test_busy_skips(self):self.run_case(busy=True).studio_window.discover.assert_not_called()
 def test_recovery_discards_draft_and_queries(self):
  app=self.run_case(draft=True);app.remap_panel.revert.assert_called_once();app.studio_window.discover.assert_called_once()
 def test_healthy_draft_is_preserved(self):
  app=self.run_case(draft=True,pending=False);app.remap_panel.revert.assert_not_called();app.studio_window.discover.assert_not_called()
 def test_no_journal_no_device_query(self):self.run_case(pending=False).studio_window.discover.assert_not_called()
 def test_closing_no_retry(self):
  app=NS(closing=True);tick(app,100);self.assertFalse(hasattr(app,'recovery_retry_at'))
 def test_manual_recovery_owns_audio_stop_and_retries(self):
  app=NS(closing=False,stop=Mock(),engine=object(),recovery_active=True,
         xbox=NS(worker=NS(alive=False,run_error='lost input')))
  tick(app,100)
  app.stop.assert_not_called();self.assertFalse(hasattr(app,'recovery_retry_at'))

import test_xbox_source_remap as source
import test_temporary_remap as temporary
from dataclasses import replace
class ConflictTests(unittest.TestCase):
 setUp=source.LeaseTests.setUp
 snapshot=source.LeaseTests.snapshot
 def test_conflict_preserves_current_and_archives(self):
  self.session.begin();self.current=replace(self.current,profile={'index':8,'name':'external'})
  before=self.current;writes=len(self.writes)
  self.session.restore(preserve_current=True)
  self.assertEqual(self.current,before);self.assertEqual(len(self.writes),writes)
  self.assertFalse(self.session.file.exists());self.assertEqual(len(list((self.session.root/'archived').glob('*.json'))),1)
 def test_archive_failure_preserves_journal(self):
  self.session.begin();self.current=replace(self.current,profile={'index':8,'name':'external'})
  with patch('recovery_archive.atomic_json',side_effect=OSError('disk full')):
   with self.assertRaises(RuntimeError):self.session.restore(preserve_current=True)
  self.assertTrue(self.session.file.exists())
class TemporaryConflictTests(unittest.TestCase):
 setUp=temporary.TemporaryTests.setUp
 apply=temporary.TemporaryTests.apply
 def test_external_change_no_write_no_prompt(self):
  import temporary_remap as t
  from remapping import make_record
  self.apply(self.client.read(),'×');t.release(self.path)
  self.device.rows[31]=make_record(4,'△');before=self.client.read();writes=len(self.device.writes())
  with patch.object(t,'device_operation',side_effect=lambda path,fn:fn(self.client)):
   self.assertEqual(t.recover_previous([self.path]),[])
  self.assertEqual(self.client.read(),before);self.assertEqual(len(self.device.writes()),writes);self.assertFalse(t.pending())

class AuditTests(unittest.TestCase):
 def test_ui_loop_survives_discovery_exception(self):
  import automatic_recovery as a
  with patch.object(a,'_tick',side_effect=OSError('access denied')),patch('remap_diagnostics.log') as log:
   a.tick(NS());log.assert_called_once()
 def test_archive_retry_does_not_accumulate_files(self):
  import tempfile,json
  from pathlib import Path
  from recovery_archive import archive
  from remapping import Snapshot
  with tempfile.TemporaryDirectory() as folder:
   file=Path(folder)/'j.json';file.write_text('{"a":1}')
   current=Snapshot('1',{'index':1,'name':'test'},0,0,tuple([bytes(35)]*32))
   original=Path.unlink
   def fail(p,*a,**k):
    if p==file:raise OSError('locked')
    return original(p,*a,**k)
   with patch.object(Path,'unlink',fail):
    for _ in range(3):
     with self.assertRaises(OSError):archive(file,{'a':1},current)
   self.assertEqual(len(list((Path(folder)/'archived').glob('*.json'))),1)
   archive(file,{'a':1},current);self.assertFalse(file.exists())
