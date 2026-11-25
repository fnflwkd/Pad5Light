import unittest,tkinter as tk
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from task_progress import WorkIndicator,current_work

class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.root.geometry('640x400');self.addCleanup(self.root.destroy)
        self.panel=NS(busy=False,status=tk.StringVar(value='조회 중'))
        self.app=NS(root=self.root,studio_window=self.panel,remap_panel=NS(busy=False),engine=None,games_busy=False)
        self.ui=WorkIndicator(self.app);self.addCleanup(self.ui.close)
    def test_save_stages_visible_and_completion_removes_animation(self):
        self.panel.busy=True;self.panel.settings_dialog=NS(active=True,kind='save',progress_text='원본 백업 중')
        self.ui.update();self.root.update()
        self.assertIn('저장',self.ui.heading.cget('text'));self.assertIn('백업',self.ui.detail.cget('text'))
        win=self.ui.window
        self.panel.settings_dialog.progress_text='저장 후 재조회 중';self.ui.update()
        self.assertIs(self.ui.window,win);self.assertIn('재조회',self.ui.detail.cget('text'))
        self.panel.busy=False;self.ui.update();self.assertIsNone(self.ui.window)
    def test_long_wait_warns_without_claiming_device_response(self):
        self.panel.busy=True;self.ui.update();self.ui.started-=40;self.ui.update()
        self.assertIn('장치 응답을 보장하지',self.ui.note.cget('text'))
    def test_idle_and_running_audio_do_not_animate(self):
        self.app.engine=NS(phase='running',status='ON');self.ui.update();self.assertIsNone(self.ui.window)
        self.app.xbox=NS(busy=False,worker=NS(alive=True,phase='running',status='ON'))
        self.assertIsNone(current_work(self.app))
    def test_remap_xbox_and_audio_wait_selection(self):
        self.app.remap_panel=NS(busy=True,status=tk.StringVar(value='공통 프로필 저장'))
        self.assertEqual(current_work(self.app)[0],'remap');self.app.remap_panel.busy=False
        self.app.xbox=NS(busy=True,worker=NS(status='설치 확인'))
        self.assertEqual(current_work(self.app)[0],'xbox');self.app.xbox=None
        self.app.engine=NS(phase='starting',status='오디오 준비')
        self.assertEqual(current_work(self.app)[0],'audio')
    def test_failure_end_closes_window_without_mutating_status(self):
        self.panel.busy=True;self.ui.update();self.panel.busy=False;self.panel.status.set('저장 실패')
        self.ui.update();self.assertIsNone(self.ui.window);self.assertEqual(self.panel.status.get(),'저장 실패')

    def test_consecutive_jobs_reset_elapsed_without_idle_tick(self):
        self.panel.busy=True;self.panel.operation_started=100
        with patch('task_progress.time.monotonic',return_value=160):
            self.ui.update();self.assertIn('01:00',self.ui.elapsed.cget('text'))
            self.panel.operation_started=160;self.ui.update()
            self.assertIn('00:00',self.ui.elapsed.cget('text'))
    def test_xbox_detailed_progress_reaches_popup(self):
        self.app.xbox=NS(busy=True,latest_progress='관리자 승인 대기',operation_started=100,worker=NS(status='연결 중'))
        self.ui.update();self.assertEqual(self.ui.detail.cget('text'),'관리자 승인 대기')
