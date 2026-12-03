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
        self.saved = False
        self.timer = None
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
        ttk.Button(box, text='최근 장치 검색·출력 로그 내보내기' if route == 'apex6pro' else '최근 연결·출력 오류 로그 내보내기',
                   command=self.export_fault).pack(anchor='w', pady=4)
        ttk.Label(box, textvariable=self.status, wraplength=510).pack(anchor='w', pady=8)

    def export_fault(self):
        directory = self.app.output_store.path.parent
        try:
            diag.flush_faults(directory)
            name = f'last-hid-error-{self.route}.json'
            data = json.loads((directory/name).read_text(encoding='utf-8'))
            path = filedialog.asksaveasfilename(parent=self.win, title='최근 오류 JSON 저장 위치',
                                                initialfile=name, defaultextension='.json', filetypes=[('JSON','*.json')])
            if path:
                atomic_json(path, data, allow_nan=False)
                self.status.set('최근 오류 로그를 저장했습니다. ' + str(path))
        except FileNotFoundError:
            self.status.set('이 개발판에서 이 출력으로 기록한 오류가 아직 없습니다.')
        except (OSError, ValueError) as exc:
            self.status.set('최근 오류 로그 내보내기 실패 · ' + str(exc))

    def begin(self):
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
        if not path:
            return
        self.path = Path(path)
        self.recording = diag.Recording(self.route, settings['output_device'], settings, self.model.get(), self.game.get())
        diag.active = self.recording
        if self.usb.get():
            self.recording.observe_usb()
        self.begin_button.configure(state='disabled')
        self.end_button.configure(state='normal')
        self.mark_button.configure(state='normal')
        self.tick()

    def mark(self):
        if self.recording and not self.recording.closed:
            state = self.app.coordinator.snapshot()
            self.recording.mark('tester', observation=self.note.get(), phase=state.phase, active=state.active)

    def tick(self):
        self.timer = None
        rec = self.recording
        if rec.closed:
            if self.saver.is_alive():
                self.timer = self.win.after(120, self.tick)
            elif self.save_error:
                self.status.set('저장 실패 · 다른 위치로 다시 저장하세요. ' + str(self.save_error))
                self.end_button.configure(text='다른 위치로 저장', state='normal', command=self.retry)
            else:
                self.saved = True
                self.status.set('저장 완료 · ' + str(self.path))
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
        if rec is None or rec.closed:
            return
        diag.active = None
        rec.mark('end', reason=reason)
        rec.finish()
        self.end_button.configure(state='disabled')
        self.mark_button.configure(state='disabled')
        self.save()

    def save(self):
        self.save_error = None
        def write():
            try:
                if self.recording.thread:
                    self.recording.thread.join()
                atomic_json(self.path, self.recording.report(), allow_nan=False)
            except Exception as exc:
                self.save_error = exc
        self.saver = threading.Thread(target=write, name='rumble-log-save', daemon=False)
        self.saver.start()
        if self.timer:
            self.win.after_cancel(self.timer)
        self.status.set('관찰 종료 및 저장 중…')
        self.timer = self.win.after(100, self.tick)

    def retry(self):
        path = filedialog.asksaveasfilename(parent=self.win, defaultextension='.json', filetypes=[('JSON','*.json')])
        if path:
            self.path = Path(path)
            self.end_button.configure(state='disabled')
            self.save()

    def close(self):
        if self.recording and not self.recording.closed:
            self.end('window_closed')
        elif self.saver is None or not self.saver.is_alive():
            if self.timer:
                self.win.after_cancel(self.timer)
            self.win.destroy()
            self.app.rumble_window = None
