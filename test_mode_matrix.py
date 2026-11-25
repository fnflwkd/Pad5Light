import unittest,itertools
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from remapping import Snapshot,EMPTY,make_record
from remap_ui import RemapPanel
from remap_state import has_pending_edits
class MatrixTests(unittest.TestCase):
 def test_edit_gate_modes_connections_drafts_and_jobs(self):
  base=Snapshot('1',{'index':0,'name':'a'},0xffffffff,0,tuple([EMPTY]*32))
  for connected,xbox,draft,busy,closing,same_path in itertools.product((False,True),repeat=6):
   with self.subTest(connected=connected,xbox=xbox,draft=draft,busy=busy,closing=closing,same_path=same_path):
    rows=list(base.rows)
    if draft:rows[0]=make_record(1,'×')
    p=NS(snapshot=base,edit_baseline=base,rows=rows,disabled=base.disabled,path=b'a',busy=busy,
     target=lambda:b'a' if same_path else b'b',app=NS(closing=closing,xbox=NS(worker=NS(alive=xbox)),studio_window=NS(connected=connected,busy=False)))
    before=tuple(p.rows)
    self.assertEqual(RemapPanel.edit_available(p),connected and not busy and not closing and same_path)
    self.assertEqual(has_pending_edits(p),draft);self.assertEqual(tuple(p.rows),before)
 def test_preview_cleanup_failure_never_starts_shared_read(self):
  from app import App
  p=NS(busy=False,stop_preview=Mock(return_value=False),status=Mock())
  app=NS(engine=None,studio_window=NS(busy=False),remap_panel=p,shared_read_pending=False)
  with patch('app.has_pending_edits',return_value=False):self.assertFalse(App.prepare_device_read(app))
  self.assertFalse(app.shared_read_pending)
