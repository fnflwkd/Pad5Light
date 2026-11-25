import unittest
from unittest.mock import Mock,patch
import xbox_backend as xb
import process_audio as pa
from cleanup_utils import recover_owners,cleanup_failed_start
import test_xbox_source_remap as panel_fixtures

class CleanupTests(unittest.TestCase):
    def test_all_owners_attempted_even_after_first_failure(self):
        bad=Mock();good=Mock();bad.close.side_effect=RuntimeError('first failed')
        for module in (xb,pa):
            with self.subTest(module=module.__name__),patch.object(module,'_PENDING',[bad,good]):
                good.reset_mock()
                with self.assertRaisesRegex(RuntimeError,'first failed'):module.recover_pending()
                good.close.assert_called_once()
    def test_multiple_errors_preserved_and_success_count(self):
        a=Mock();b=Mock();a.close.side_effect=RuntimeError('alpha');b.close.side_effect=RuntimeError('beta')
        with self.assertRaisesRegex(RuntimeError,'alpha.*beta'):recover_owners([a,b])
        a.close.side_effect=None;b.close.side_effect=None;self.assertEqual(recover_owners([a,b]),2)
    def test_start_and_cleanup_errors_both_visible(self):
        dll=Mock();dll.vigem_alloc.return_value=1;dll.vigem_connect.return_value=xb.SUCCESS;dll.vigem_target_x360_alloc.return_value=2;dll.vigem_target_add.return_value=0xE0000017
        with patch.object(xb,'library',return_value=dll),patch.object(xb.XboxBackend,'close',side_effect=RuntimeError('cleanup failed')):
            with self.assertRaisesRegex(RuntimeError,'E0000017.*cleanup failed'):xb.XboxBackend()
    def test_capture_start_and_cleanup_errors_both_visible(self):
        with patch.object(pa,'recover_pending'),patch.object(pa.subprocess,'Popen'),patch.object(pa.threading.Thread,'start',side_effect=RuntimeError('reader start failed')),patch.object(pa.ProcessCaptureStream,'close',side_effect=RuntimeError('capture cleanup failed')):
            with self.assertRaisesRegex(RuntimeError,'reader start failed.*capture cleanup failed'):pa.ProcessCaptureStream(123)
    def test_successful_cleanup_preserves_original_exception(self):
        owner=Mock();original=ValueError('original')
        try:
            try:raise original
            except Exception as exc:cleanup_failed_start(owner,exc);raise
        except ValueError as caught:self.assertIs(caught,original)
        owner.close.assert_called_once()

class PanelRaceTests(unittest.TestCase):
    setUp=panel_fixtures.PanelTests.setUp
    def activate(self):self.worker.alive=True;self.worker.updates=1;self.worker.source_active=True
    def test_render_during_plan_release_is_disabled(self):
        self.activate()
        def teardown():self.worker.source_plan=None;return True
        with patch.object(self.panel,'available',side_effect=teardown):self.panel.render(True)
        self.assertIn('disabled',self.panel.toggle.state())
    def test_swipe_callbacks_with_released_plan_do_not_crash(self):
        self.activate();self.remap.gesture=128;self.worker.source_plan=None
        with patch.object(self.panel,'available',return_value=True):
            self.panel.change();self.panel.change_latch();self.panel.change_rate()
        self.assertFalse(self.worker.turbo.config[0]);self.assertFalse(self.worker.turbo.toggles)
    def test_toggle_status_distinguishes_waiting_and_latched(self):
        self.activate();source=self.panel.source();self.worker.turbo.configure_modes([], [source],10)
        self.panel.render(True);self.assertIn('토글 대기',self.panel.note.cget('text'))
        self.worker.turbo.latched[source]=255;self.panel.render();self.assertIn('입력 유지 중',self.panel.note.cget('text'))

if __name__=='__main__':unittest.main()
