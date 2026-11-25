import unittest
from unittest.mock import patch,Mock
import test_temporary_remap as temp_fixture
import test_remapping as ui_fixture
from remapping import make_record,PreflightChanged
from remap_connection import apply_connected
import temporary_remap as t

class NativeTests(unittest.TestCase):
    setUp=temp_fixture.TemporaryTests.setUp
    def test_native_mute_square_accepts_only_edited_metadata(self):
        original=self.client.read();rows=list(original.rows);rows[0]=make_record(1<<18,'□')
        with patch.object(self.client.studio,'profile',return_value=dict(original.profile,edited=True)),patch('remap_connection.device_operation',side_effect=lambda p,fn,v:fn(self.client)):
            result=apply_connected(self.path,original,rows,0xfffffffe,False,self.tmp.name,live=False,temporary=True)
        self.assertEqual(result.snapshot.rows,tuple(rows));self.assertFalse(any(p[2]==0x19 for p in self.device.sent))
        self.assertTrue(t.pending(self.path));self.assertEqual(t.restore(self.client,self.path),original)
    def test_actual_change_still_blocks_and_reports_row(self):
        original=self.client.read();rows=list(original.rows);rows[0]=make_record(1<<18,'□');self.device.rows[31]=make_record(1,'×')
        with patch('remap_connection.device_operation',side_effect=lambda p,fn,v:fn(self.client)):
            with self.assertRaisesRegex(PreflightChanged,'리맵 행 32'):apply_connected(self.path,original,rows,0xfffffffe,False,self.tmp.name,live=False,temporary=True)
        self.assertFalse(self.device.writes());self.assertFalse(t.pending(self.path))

class ErrorUITests(unittest.TestCase):
    setUp=ui_fixture.RemapUITests.setUp
    def test_error_unlocks_and_keeps_draft_with_visible_read_action(self):
        p=self.panel;rows=list(p.rows);rows[0]=make_record(1<<18,'□');p.rows=rows
        self.app.studio_window.invalidate=Mock();self.app.update_common_controls=Mock()
        p.busy=True;p.results.put((None,'장치 설정이 변경되었습니다.'));p.poll()
        self.assertFalse(p.busy);self.assertIsNone(p.snapshot);self.assertEqual(p.rows,rows)
        self.assertEqual(p.read_button.winfo_manager(),'pack');self.assertEqual(str(p.read_button.cget('state')),'normal')
        self.assertIn('리맵 다시 읽기',p.status.get());self.app.update_common_controls.assert_called_once()
    def test_read_action_is_not_hidden_by_common_header(self):
        self.app.common_bar=object()
        from remap_ui import RemapPanel
        another=RemapPanel(self.app,self.root)
        self.assertEqual(another.read_button.winfo_manager(),'pack');another.frame.destroy()

if __name__=='__main__':unittest.main()
