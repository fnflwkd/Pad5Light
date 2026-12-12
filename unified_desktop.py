"""Tk-thread handoff of existing DS5 auxiliary owners, separate from audio DSP.

The session coordinator owns the transition. This object only reports whether
the desktop-owned Studio jobs, input preview, shortcut and Xbox worker are quiet.
Failure is retained; only a new explicit begin() retries cleanup.
"""
import threading


class DesktopResources:
    def __init__(self, app):
        self.app = app
        self.pending = False
        self.error = ''
        self.stop_xbox = False
        self._restore = None
        self._restore_error = ''
        self._retried = False
        self._capture_restore = None
        self._capture_error = ''
        self._capture_retried = False

    def begin(self, *, stop_xbox=True):
        self.pending = True
        self.error = ''
        self.stop_xbox = stop_xbox
        self._retried = False
        self._capture_retried = False
        if not self._capture_restore or not self._capture_restore.is_alive():
            self._capture_error = ''
        app = self.app
        failures = []
        def attempt(label, action):
            try: action()
            except Exception as exc: failures.append(label + ': ' + str(exc))
        attempt('배터리 조회 취소', app.battery.cancel_read)
        attempt('Studio 예약 취소', app.studio_window.cancel_pending)
        # A scheduled Studio initial read must never revive a retired path.
        if app.studio_window.startup_id:
            def cancel_startup():
                app.root.after_cancel(app.studio_window.startup_id)
                app.studio_window.startup_id = None
            attempt('Studio 시작 조회 취소', cancel_startup)
        attempt('단축키 종료', app.shortcut.stop_event.set)
        attempt('입력 테스트 종료', app.remap_panel.stop_preview)
        if stop_xbox:
            attempt('Xbox 종료', app.xbox.disable)
        if failures:
            self.error = ' · '.join(failures)
            self.pending = False

    def poll(self):
        """Return (ready, error). Does not start engines or change selection."""
        try:
            return self._poll()
        except Exception as exc:
            self.error = 'DS5 보조 출력 정리 실패: ' + str(exc)
            self.pending = False
            return False, self.error

    def _poll(self):
        if not self.pending:
            return not self.error, self.error
        app = self.app
        if app.studio_window.busy or app.remap_panel.busy or app.xbox.busy:
            return False, ''
        recovery = getattr(app, 'recovery_thread', None)
        if recovery and recovery.is_alive():
            return False, ''
        if getattr(app, 'recovery_active', False) or app.battery.busy:
            return False, ''
        if app.remap_panel.stop_preview() is False:
            return False, ''
        if not app.shortcut.finish_stop():
            thread = getattr(app.shortcut, 'thread', None)
            retained = (getattr(app.shortcut, 'device_cleanup_pending', False)
                        or getattr(getattr(app.shortcut, 'injector', None), 'held', False))
            if retained and not (thread and thread.is_alive()):
                self.error = 'DS5 단축키 정리 미확인: ' + str(app.shortcut.status)
                self.pending = False
                return False, self.error
            return False, ''
        worker = app.xbox.worker
        if not self.stop_xbox and worker.cleanup_error:
            self.error = 'DS5 Xbox 출력/복구 미확인: ' + str(worker.cleanup_error)
            self.pending = False
            return False, self.error
        if self.stop_xbox:
            if worker.alive:
                return False, ''
            if self._restore and self._restore.is_alive():
                return False, ''
            issues = list(getattr(worker, 'cleanup_errors', ()))
            if worker.cleanup_error:
                # Existing restoration can retry hiding/remap cleanup. There is
                # no generic verified retry for an unacknowledged Studio rumble
                # stop: never turn it into successful zero delivery.
                rumble = any(getattr(issue, 'kind', None) == 'rumble' for issue in issues)
                if not rumble and not self._retried:
                    self._retried = True
                    self._restore_error = ''
                    def restore():
                        try: worker.restore_hiding(connected_only=True)
                        except Exception as exc: self._restore_error = str(exc)
                    self._restore = threading.Thread(target=restore, name='DS5Light-handoff-cleanup', daemon=True)
                    self._restore.start()
                    return False, ''
                self.error = 'DS5 Xbox 출력/복구 미확인: ' + str(self._restore_error or worker.cleanup_error)
                self.pending = False
                return False, self.error
        # Enumeration can retain a failed PortAudio context outside an Engine.
        # Recover it off Tk before either output can acquire a new owner.
        from audio import pending_cleanup, recover_pending
        if self._capture_restore and self._capture_restore.is_alive():
            return False, ''
        if self._capture_error:
            self.error = 'DS5 캡처 정리 미확인: ' + self._capture_error
            self.pending = False
            return False, self.error
        if pending_cleanup():
            if not self._capture_retried:
                self._capture_retried = True
                self._capture_error = ''
                def restore_capture():
                    try:recover_pending()
                    except Exception as exc:self._capture_error = str(exc)
                self._capture_restore = threading.Thread(target=restore_capture, name='DS5Light-capture-cleanup', daemon=True)
                self._capture_restore.start()
                return False, ''
            self.error = 'DS5 캡처 정리 미확인: ' + (self._capture_error or 'PortAudio owner retained')
            self.pending = False
            return False, self.error
        self.pending = False
        return True, ''
