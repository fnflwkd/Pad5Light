"""Modeless comparison window. The tester keeps control of Start and Stop."""
from pathlib import Path
import json
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk

from driver_state import atomic_json
import rumble_diagnostics as diag
from unified_routes import ROUTES


class DiagnosticWindow:
    def __init__(self, app, route):
        self.app, self.route = app, route
        self.win = tk.Toplevel(app.root)
        self.win.title(ROUTES[route].label + ' · 진동 비교 기록')
        self.win.protocol('WM_DELETE_WINDOW', self.close)
        box = ttk.Frame(self.win, padding=12)
        box.pack(fill='both', expand=True)
        self.model = tk.StringVar(value='')
        self.game = tk.StringVar(value='')
        self.usb = tk.BooleanVar(value=False)
        self.note = tk.StringVar(value='게임 기본 진동 느껴짐')
        self.status = tk.StringVar(value='출력 정지 상태에서 장치를 선택한 뒤 기록을 시작하세요.')
        self.recording = self.saver = self.save_error = self.last_state = None
        self.start_worker = self.start_error = self.cleanup_error = None
        self.save_snapshot = None
        self.write_completed = threading.Event()
        self.ending = False
        self.saved = False
        self.timer = None
        self.export_thread = self.export_timer = None
        ttk.Label(box, text='같은 게임 장면을 세 번 반복하세요. 기록 시간은 최대 90초입니다.\n'
                  '① 출력 정지 · 게임만  →  ② Pad5Light 시작 · 게임과 오디오  →  ③ 전체 정지 · 게임만\n'
                  '②에서는 서로 다른 소리가 나게 하세요. 각 단계에서 느낀 결과를 아래에 표시하세요.',
                  wraplength=530).pack(anchor='w', pady=5)
        for label, var in (('패드 모델과 연결 방식', self.model), ('게임 이름과 Steam Input 켜짐/꺼짐', self.game)):
            ttk.Label(box, text=label).pack(anchor='w')
            ttk.Entry(box, textvariable=var, width=54).pack(fill='x', pady=(0, 5))
        ttk.Checkbutton(box, text='Windows USB 관찰 포함 (기본 진동 패킷 비교용)', variable=self.usb).pack(anchor='w')
        ttk.Label(box, text='추적 권한이 필요합니다. USB 연결 Bluetooth 어댑터 또는 USB 동글에서 시도하며, '
                  '관찰 실패 시 앱 전송과 체감 기록만 저장됩니다. JSON은 직접 전달하세요.',
                  wraplength=510).pack(anchor='w', pady=(0, 6))
        self.begin_button = ttk.Button(box, text='파일 선택 및 기록 시작', command=self.begin)
        self.begin_button.pack(anchor='w')
        row = ttk.Frame(box)
        row.pack(fill='x', pady=7)
        ttk.Combobox(row, state='readonly', textvariable=self.note, width=28,
                     values=('게임 기본 진동 느껴짐','게임 기본 진동 사라짐','오디오 진동만 느껴짐',
                             '두 효과 모두 느껴짐','아무 진동 없음','구별 어려움')).pack(side='left')
        self.mark_button = ttk.Button(row, text='지금 결과 표시', command=self.mark, state='disabled')
        self.mark_button.pack(side='left', padx=5)
        self.end_button = ttk.Button(box, text='기록 종료 및 저장', command=self.end, state='disabled')
        self.end_button.pack(anchor='w')
        self.export_button = ttk.Button(box, text='최근 장치 검색·출력 로그 내보내기' if route == 'apex6pro' else '최근 연결·출력 오류 로그 내보내기',
                                        command=self.export_fault)
        self.export_button.pack(anchor='w', pady=4)
        ttk.Label(box, textvariable=self.status, wraplength=510).pack(anchor='w', pady=8)

    def export_fault(self):
        if self.export_thread is not None or self.app._close_requested or self.app.closing:
            return
        directory = self.app.output_store.path.parent
        source = directory / f'last-hid-error-{self.route}.json'
        intent = self.app.intent_generation
        missing = object()
        self.export_button.configure(state='disabled')
        self.status.set('최근 오류 기록을 확인하는 중…')

        def read():
            diag.flush_faults(directory)
            try:
                raw = source.read_text(encoding='utf-8')
            except FileNotFoundError:
                return missing
            return json.loads(raw)

        def valid_request():
            return (not self.app.closing and not self.app._close_requested
                    and self.app.intent_generation == intent and self.app.rumble_window is self)

        def choose_path(data):
            if not valid_request():
                self._export_finished('내보내기 취소')
                return
            if data is missing:
                self._export_finished('이 개발판에서 이 출력으로 기록한 오류가 아직 없습니다.')
                return
            path = filedialog.asksaveasfilename(parent=self.win, title='최근 오류 JSON 저장 위치',
                                                initialfile=source.name, defaultextension='.json', filetypes=[('JSON','*.json')])
            if not path or not valid_request():
                self._export_finished('내보내기 취소')
                return
            self.status.set('최근 오류 로그를 저장하는 중…')
            self._run_export_io(lambda: atomic_json(path, data, allow_nan=False),
                                lambda _: self._export_finished('최근 오류 로그를 저장했습니다. ' + str(path)))

        self._run_export_io(read, choose_path)

    def _run_export_io(self, work, completed):
        unconfirmed = object()
        result, error = unconfirmed, None
        def run():
            nonlocal result, error
            try:result = work()
            except Exception as exc:error = exc
        def poll():
            self.export_timer = None
            if worker.is_alive():
                self.export_timer = self.win.after(50, poll)
                return
            try:
                if error is not None:raise error
                if result is unconfirmed:raise RuntimeError('파일 작업 완료를 확인할 수 없습니다.')
                completed(result)
            except Exception as exc:
                self._export_finished('최근 오류 로그 내보내기 실패 · ' + str(exc))
        try:
            worker = threading.Thread(target=run, name='hid-fault-export', daemon=False)
            self.export_thread = worker
            worker.start()
        except Exception as exc:
            self._export_finished('최근 오류 로그 내보내기 실패 · ' + str(exc))
            return
        self.export_timer = self.win.after(50, poll)

    def _export_finished(self, message):
        self.export_thread = None
        if not self.app.closing and self.app.rumble_window is self:
            self.status.set(message)
            self.export_button.configure(state='normal')

    def begin(self):
        if self.app._close_requested or self.app.closing or self.recording is not None:
            return
        intent = self.app.intent_generation
        panel = self.app.hid_panels[self.route]
        try:
            settings = panel.document()
        except (ValueError, tk.TclError) as exc:
            self.status.set(str(exc))
            return
        if not settings['output_device']:
            self.status.set('출력 설정에서 기록할 실제 패드를 먼저 선택하세요.')
            return
        if not self.game.get().strip() or not self.model.get().strip():
            self.status.set('테스트할 패드 모델과 게임 이름을 입력하세요.')
            return
        state = self.app.coordinator.snapshot()
        if state.selected != self.route or state.owner_mode or state.phase not in ('stopped','error'):
            self.status.set('이 출력을 선택하고 전체 정지를 마친 뒤 시작하세요.')
            return
        path = filedialog.asksaveasfilename(parent=self.win, title='진동 비교 JSON 저장 위치',
                                            initialfile=f'Pad5Light-{self.route}-rumble.json',
                                            defaultextension='.json', filetypes=[('JSON', '*.json')])
        if not path or self.app._close_requested or self.app.closing or intent != self.app.intent_generation:
            return
        if not self.win.winfo_exists() or self.recording is not None:
            return
        # The chooser runs a nested Tk loop. A change of target or route
        # during it invalidates the recording intended for the original pad.
        current = self.app.coordinator.snapshot()
        if (current.selected != self.route or current.owner_mode or current.phase not in ('stopped', 'error')
                or panel._selected != settings['output_device']):
            self.status.set('장치 또는 출력 상태가 변경되었습니다. 다시 기록을 시작하세요.')
            return
        self.path = Path(path)
        self.recording = diag.Recording(self.route, settings['output_device'], settings, self.model.get(), self.game.get())
        self.begin_button.configure(state='disabled')
        if self.usb.get():
            self.status.set('USB 관찰을 시작하는 중…')
            self._start_observer()
            return
        self._record()

    def _start_observer(self, cleanup_only=False):
        rec = self.recording
        self.cleanup_error = None

        def run():
            if not cleanup_only:
                try:
                    rec.observe_usb()
                    return
                except Exception as exc:
                    self.start_error = exc
            try:
                rec.finish_observer()
            except Exception as exc:
                self.cleanup_error = exc

        self.end_button.configure(state='disabled')
        try:
            self.start_worker = threading.Thread(target=run, name='rumble-usb-setup', daemon=False)
            self.start_worker.start()
        except Exception as exc:
            self.start_worker = None
            if cleanup_only:
                self.cleanup_error = exc
            else:
                self.start_error = exc
        self._poll_start()

    def _poll_start(self):
        self.timer = None
        if self.start_worker is not None and self.start_worker.is_alive():
            if self.start_error is not None:
                self.status.set('USB 기록 시작 실패 · 관찰 도우미 종료 확인 중…')
            self.timer = self.win.after(50, self._poll_start)
            return
        self.start_worker = None
        if self.start_error is not None:
            if self.recording.process is not None:
                self.status.set('USB 도우미 정리 실패 · ' + str(self.cleanup_error))
                self.end_button.configure(text='도우미 정리 재시도', state='normal',
                                          command=lambda: self._start_observer(cleanup_only=True))
                return
            self.status.set('USB 기록 시작 실패 · ' + str(self.start_error))
            self.recording = self.start_error = self.cleanup_error = None
            self.ending = False
            self.end_button.configure(text='기록 종료 및 저장', state='disabled', command=self.end)
            self.begin_button.configure(state='normal')
        elif self.ending:
            self.save()
        else:
            self._record()

    def _record(self):
        diag.active = self.recording
        self.end_button.configure(state='normal')
        self.mark_button.configure(state='normal')
        self.tick()

    def mark(self):
        if self.recording and not self.ending:
            state = self.app.coordinator.snapshot()
            self.recording.mark('tester', observation=self.note.get(), phase=state.phase, active=state.active)

    def tick(self):
        self.timer = None
        rec = self.recording
        if self.ending:
            if self.saver is not None and self.saver.is_alive():
                self.timer = self.win.after(120, self.tick)
            elif self.write_completed.is_set():
                self.saved = True
                self.status.set('저장 완료 · ' + str(self.path))
            else:
                if self.save_error is None:
                    self.save_error = RuntimeError('파일 쓰기 완료를 확인할 수 없습니다.')
                self.status.set('저장 실패 · 다른 위치로 다시 저장하세요. ' + str(self.save_error))
                self.end_button.configure(text='다른 위치로 저장', state='normal', command=self.retry)
            return
        state = self.app.coordinator.snapshot()
        key = (state.phase, state.active, state.generation, bool(state.error))
        if key != self.last_state:
            rec.mark('output', phase=state.phase, active=state.active, generation=state.generation, error=bool(state.error))
            self.last_state = key
        if state.selected != self.route or self.app.hid_panels[self.route]._selected != rec.target:
            self.end('selection_changed')
            return
        remain = 90 - int(time.monotonic()-rec.started)
        if remain <= 0:
            self.end('time_limit')
            return
        usb = {'off':'미선택','starting':'준비 중','observing':'관찰 중',
               'E_start_5':'권한 부족 · 앱 전송만 기록 중'}.get(rec.observer, rec.observer)
        self.status.set(f'{remain}초 남음 · 앱 전송 {len(rec.own)}회 · 사용자 표시 '
                        f'{sum(e["kind"]=="tester" for e in rec.events)}회 · USB {usb}')
        self.timer = self.win.after(150, self.tick)

    def end(self, reason='user'):
        rec = self.recording
        if rec is None or self.ending:
            return
        self.ending = True
        if diag.active is rec:
            diag.active = None
        with rec.lock:
            rec.closed = True
            rec.mark('end', reason=reason)
        if self.start_worker is not None or self.start_error is not None:
            return  # Setup completion owns pending rollback or dispatches the save.
        self.end_button.configure(state='disabled')
        self.mark_button.configure(state='disabled')
        self.save()

    def save(self):
        self.save_error = None
        self.write_completed.clear()
        def write():
            try:
                # Closing observer stdin can wait for native pipe I/O. The
                # saver owns EOF, reader completion and the subsequent write.
                if self.save_snapshot is None:
                    self.recording.finish_observer()
                    self.save_snapshot = self.recording.report()
                atomic_json(self.path, self.save_snapshot, allow_nan=False)
                self.write_completed.set()
            except Exception as exc:
                self.save_error = exc
        try:
            self.saver = threading.Thread(target=write, name='rumble-log-save', daemon=False)
            self.saver.start()
        except Exception as exc:
            self.save_error = exc
        if self.timer:
            self.win.after_cancel(self.timer)
        self.status.set('관찰 종료 및 저장 중…')
        self.timer = self.win.after(100, self.tick)

    def retry(self):
        if self.app.closing or self.saver is not None and self.saver.is_alive():
            return
        intent = self.app.intent_generation
        path = filedialog.asksaveasfilename(parent=self.win, defaultextension='.json', filetypes=[('JSON','*.json')])
        if path and not self.app.closing and intent == self.app.intent_generation and self.win.winfo_exists():
            self.path = Path(path)
            self.end_button.configure(state='disabled')
            self.save()

    def cleanup_pending(self):
        rec = self.recording
        if self.start_worker is not None:
            return True  # Tk still needs to consume the setup result.
        if self.export_thread is not None and self.export_thread.is_alive():
            return True
        if self.saver is not None and self.saver.is_alive():
            return True
        return rec is not None and rec.process is not None

    def shutdown_detail(self):
        rec = self.recording
        child = rec.process if rec else None
        reader = rec.thread if rec else None
        return (f'diagnostic_helper={child.pid if child else "-"} '
                f'reader={bool(reader and reader.is_alive())} setup={self.start_worker is not None} '
                f'saver={bool(self.saver and self.saver.is_alive())} '
                f'export={bool(self.export_thread and self.export_thread.is_alive())} '
                f'write_completed={self.write_completed.is_set()} '
                f'save_error={type(self.save_error).__name__ if self.save_error else "-"}')

    def cancel_timer(self):
        if self.export_timer is not None:
            self.win.after_cancel(self.export_timer)
            self.export_timer = None
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None

    def close(self):
        if self.recording and not self.ending:
            self.end('window_closed')
        elif not self.cleanup_pending():
            self.cancel_timer()
            self.win.destroy()
            self.app.rumble_window = None
