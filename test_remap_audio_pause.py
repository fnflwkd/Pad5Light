import unittest,time
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from remap_audio_pause import AudioPause
import test_remapping as fixture

class PauseTests(unittest.TestCase):
    def setup_pause(self):
        engine=NS(errors=0,guard=NS(error=None,connection='confirmed'),stop_event=Mock(is_set=lambda:False),thread=Mock(),stats=lambda:{'stopped':True})
        engine.thread.is_alive.return_value=False
        app=NS(engine=engine,stopping=False,closing=False,intent_generation=0,root=Mock(),render=Mock())
        def stop():app.intent_generation+=1;app.stopping=True
        app.stop=stop
        def start():app.engine=object()
        app.start=Mock(side_effect=start)
        panel=NS(app=app,target=lambda:b'a',status=Mock())
        return AudioPause(panel),app,engine
    def test_waits_until_old_thread_has_stopped(self):
        pause,app,engine=self.setup_pause();engine.thread.is_alive.return_value=True
        ready=Mock();failed=Mock();pause.wait(ready,failed)
        ready.assert_not_called();app.root.after.assert_called_once();failed.assert_not_called()
        engine.thread.is_alive.return_value=False;app.root.after.call_args.args[1]()
        ready.assert_called_once();self.assertIsNone(app.engine)
        self.assertTrue(pause.resume());app.start.assert_called_once()
    def test_stop_or_close_revokes_restart(self):
        for action in ('stop','close'):
            pause,app,engine=self.setup_pause();pause.wait(Mock(),Mock())
            if action=='stop':app.stop()
            else:app.closing=True
            self.assertFalse(pause.resume());app.start.assert_not_called()
    def test_target_change_revokes_restart(self):
        pause,app,engine=self.setup_pause();pause.wait(Mock(),Mock());pause.panel.target=lambda:b'b'
        self.assertFalse(pause.resume());app.start.assert_not_called()
    def test_shutdown_timeout_never_writes(self):
        pause,app,engine=self.setup_pause();engine.thread.is_alive.return_value=True;pause.deadline=time.monotonic()-1
        ready=Mock();failed=Mock();pause.wait(ready,failed);ready.assert_not_called();failed.assert_called_once()
    def test_errors_or_disconnection_block_restart(self):
        for mode in ('error','disconnected'):
            pause,app,engine=self.setup_pause();pause.wait(Mock(),Mock())
            if mode=='error':engine.errors+=1
            else:engine.guard.connection='absent'
            self.assertFalse(pause.resume());app.start.assert_not_called()
    def test_pending_stop_control_and_failed_restart(self):
        from remap_audio_pause import restart_pending
        pause,app,engine=self.setup_pause();app.remap_panel=pause.panel;pause.panel.audio_pause=pause
        self.assertTrue(restart_pending(app));pause.wait(Mock(),Mock())
        app.start.side_effect=RuntimeError('start failed');self.assertFalse(pause.resume())
        app.stop();self.assertFalse(restart_pending(app))
    def test_preexisting_stop_is_not_restarted(self):
        pause,app,engine=self.setup_pause();pause.resume_allowed=False;pause.wait(Mock(),Mock())
        self.assertFalse(pause.resume());app.start.assert_not_called()

class UIFlowTests(unittest.TestCase):
    setUp=fixture.RemapUITests.setUp
    def test_local_edit_does_not_stop_audio(self):
        p=self.panel;engine=object();self.app.engine=engine;self.app.stop=Mock()
        p.choose_button(5);p.output.set('○');self.assertTrue(p.edit())
        self.app.stop.assert_not_called();self.assertIs(self.app.engine,engine)
        p.update_availability(True);self.assertEqual(str(p.output.cget('state')),'readonly')
    def test_applied_to_pending_label_and_apply_clears_star(self):
        from dataclasses import replace
        from remapping import make_record
        from remap_connection import Applied
        p=self.panel;p.rows[0]=make_record(1<<15,'□');p.disabled=0xfffffffe
        p.snapshot=replace(p.snapshot,rows=tuple(p.rows),disabled=p.disabled)
        self.assertEqual(p.button_display(15),'□')
        p.choose_button(15);p.output.set('△');self.assertTrue(p.edit())
        self.assertEqual(p.button_display(15),'□ → △*')
        p.draw_pad();self.assertEqual(p.pad.itemcget(p.pad.find_withtag('mapping-15')[0],'text'),'□ → △*')
        self.app.studio_window.sync_remap_profile=Mock()
        result=replace(p.snapshot,rows=tuple(p.rows),disabled=p.disabled)
        p.results.put((Applied(result,'done'),None));p.poll()
        self.assertEqual(p.button_display(15),'△')
        p.clear();self.assertEqual(p.button_display(15),'△ → R3*')
    def test_preview_text_never_increases_requested_width(self):
        p=self.panel;self.root.update_idletasks();before=p.frame.winfo_reqwidth()
        p.preview_button.configure(text='■ 입력 테스트 종료')
        p.preview_hint.configure(text='마지막 출력 변경 0.1초 전 · Xbox 출력 버튼 기준 · 키보드·스틱 위치는 표시하지 않습니다. '*8)
        p.mapping_hint.configure(text='현재 적용 동작 → 변경할 동작* '*30)
        self.root.update_idletasks()
        self.assertEqual(p.frame.winfo_reqwidth(),before)
        self.assertEqual(int(p.preview_button.cget('width')),18)
        p.wrap_messages(NS(width=600));self.assertEqual(int(p.preview_hint.cget('wraplength')),592)
    def test_error_discards_resume_intent(self):
        p=self.panel;pause=Mock();p.audio_pause=pause;self.app.studio_window.invalidate=Mock()
        p.results.put((None,'write failed'));p.poll();pause.resume.assert_not_called();self.assertIsNone(p.audio_pause)
    def test_success_resumes_after_busy_cleared(self):
        p=self.panel;pause=Mock();p.audio_pause=pause;self.app.studio_window.sync_remap_profile=Mock()
        pause.resume.side_effect=lambda:not p.busy
        p.busy=True;p.results.put((p.snapshot,None));p.poll();pause.resume.assert_called_once()
        self.assertFalse(p.busy)

if __name__=='__main__':unittest.main()
