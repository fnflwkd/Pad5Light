import ast
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
import test_remapping as fixture
from remapping import Snapshot,EMPTY,make_record
from remap_state import has_pending_edits

class EditTests(unittest.TestCase):
    setUp=fixture.RemapUITests.setUp
    def prepare(self):
        p=self.panel;studio=self.app.studio_window;studio.sync_remap_profile=Mock()
        a=dict(index=0,name='A',edited=False);b=dict(index=1,name='B',edited=False)
        p.snapshot=Snapshot('1.42.0',a,0xffffffff,1,(EMPTY,)*32);p.studio_profile_at_read=a
        return p,studio,b
    def test_dirty_reread_cancel_keeps_edits_after_profile_change(self):
        p,studio,b=self.prepare();p.rows[0]=make_record(1,'Keyboard','A');p.disabled=0xfffffffe
        studio.profile=b;p.update_availability()
        self.assertIsNone(p.snapshot);self.assertTrue(has_pending_edits(p))
        with patch('remap_ui.messagebox.askyesno',return_value=False) as ask,patch.object(p,'task') as task:
            p.read();ask.assert_called_once();task.assert_not_called()
        self.assertNotEqual(p.rows[0],EMPTY)
    def test_ps_only_change_prompts_and_new_read_clears_it(self):
        p,studio,b=self.prepare();p.ps_enabled.set(False)
        with patch('remap_ui.messagebox.askyesno',return_value=True) as ask,patch.object(p,'task'):
            p.read();ask.assert_called_once()
        p.results.put((Snapshot('1.42.0',b,0xffffffff,1,(EMPTY,)*32),None));p.poll()
        self.assertTrue(p.ps_enabled.get());self.assertFalse(has_pending_edits(p))
    def test_read_failure_keeps_pending_intent(self):
        p,studio,b=self.prepare();studio.invalidate=Mock();p.ps_enabled.set(False)
        p.results.put((None,'failed'));p.poll()
        self.assertIsNone(p.snapshot);self.assertTrue(has_pending_edits(p))
    def test_discard_after_invalidation_never_reauthorizes_write(self):
        p,studio,b=self.prepare();p.rows[0]=make_record(1,'Keyboard','A');p.ps_enabled.set(False)
        p.invalidate_snapshot();p.revert()
        self.assertIsNone(p.snapshot);self.assertFalse(has_pending_edits(p));self.assertEqual(p.rows[0],EMPTY)
    def test_pc_preview_without_snapshot_is_pending(self):
        p,studio,b=self.prepare();p.snapshot=None;p.rows[0]=make_record(1,'Keyboard','A')
        self.assertTrue(has_pending_edits(p))
    def test_common_read_cancel_respects_ps_only_edit(self):
        from app import App
        p,studio,b=self.prepare();p.ps_enabled.set(False);self.app.remap_panel=p
        with patch('app.messagebox.askyesno',return_value=False) as ask:
            self.assertFalse(App.prepare_device_read(self.app));ask.assert_called_once()
        self.assertFalse(p.ps_enabled.get())

class AudioStatusTests(unittest.TestCase):
    def test_dsp_failure_stays_visible_and_success_recovers(self):
        import audio
        engine=audio.Engine();engine.guard=Mock(connection='confirmed',error=None);engine.guard.allow_output.return_value=True
        engine.output_processor=Mock();engine.output_processor.process.side_effect=[RuntimeError('DSP failure'),bytes(1920)]
        tree=ast.parse(Path(audio.__file__).read_text(encoding='utf8'))
        node=next(n for n in ast.walk(tree) if isinstance(n,ast.ClassDef) and n.name=='Stream')
        ns=dict(vars(audio),engine=engine);exec(compile(ast.Module(body=[node],type_ignores=[]),'audio.py','exec'),ns)
        transport=Mock();owner=Mock(streams=[])
        stream=ns['Stream'](transport,dict(output=True),owner)
        self.addCleanup(stream.close)
        stream.write(b'\1\0'*960)
        self.assertIn('DSP failure',engine.status);self.assertEqual(engine.errors,1)
        self.assertEqual(transport.write.call_args.args[0],bytes(1920))
        stream.write(bytes(1920));self.assertEqual(engine.status,'Running · RAM AH ON')

class PlacementTests(unittest.TestCase):
    def test_parent_monitor_used_for_negative_and_positive_coordinates(self):
        from ui_viewport import place_popup
        for area in ((-1200,-800,1200,800),(1920,0,1600,900)):
            left,top,w,h=area
            parent=Mock(winfo_rootx=lambda:left+100,winfo_rooty=lambda:top+100,winfo_width=lambda:800,winfo_height=lambda:600)
            win=Mock(winfo_width=lambda:400,winfo_height=lambda:300,winfo_reqwidth=lambda:400,winfo_reqheight=lambda:300)
            with patch('ui_viewport.work_area',return_value=area) as get:
                place_popup(win,parent);get.assert_called_once_with(parent)
            win.geometry.assert_called_once_with(f'+{left+300}+{top+250}')

if __name__=='__main__':unittest.main()
