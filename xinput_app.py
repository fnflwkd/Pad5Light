"""XInputLight Windows launcher. Starting the UI never starts motor output."""
import argparse
import ctypes
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from core import Controls
from xinput_capture import CaptureConfig, list_loopback_devices, process_capture_supported
from xinput_engine import XInputEngine
from xinput_output import XInputBackend
from xinput_diagnostics import XInputDiagnostics, receiver_window
from driver_state import atomic_json
from xinput_pipeline import (StudioSettings, MotorSettings, HapticsPipeline, validate_controls,
                             CURVE_MIN, CURVE_MAX, CURVE_STEP, MOTOR_CURVE_REVISION,
                             migrate_motor_curve)
from process_list import process_identity

TITLE = 'XInputLight · 오디오햅틱 실험 빌드'
CONFIG = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'XInputLight' / 'settings.json'
NATIVE_AUDIO_HELP = (
    'Native only는 PC에서 처리한 오디오를 사용합니다.\n'
    'Replace는 합성 파형만 사용합니다.\n'
    'Mix는 합성 파형에 이 오디오를 설정한 비율로 더합니다.\n'
    '이 세 모드는 오디오만 처리하며 게임 기본 진동과 별개입니다.'
)


def curve_backup_path(path, original):
    """Keep distinct restored, unmarked settings without replacing a prior backup."""
    digest = hashlib.sha256(original).hexdigest()[:16]
    return path.with_name(f'{path.stem}.curve-{digest}.backup.json')


def preserve_migration_source(path, original, backup_path):
    """Before an explicit migration save, protect the bytes read at load time."""
    if path.read_bytes() != original:
        raise ValueError('Settings source changed since load. Reopen before saving.')
    if backup_path.exists():
        if backup_path.read_bytes() != original:
            raise ValueError('Existing settings backup differs. Original preserved.')
        return
    with backup_path.open('xb') as backup:
        backup.write(original)
        backup.flush()
        os.fsync(backup.fileno())


class ScrollablePage(ttk.Frame):
    """Keep the transport controls visible when tab contents exceed the window."""
    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        scrollbar = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right', fill='y')
        self.canvas.pack(side='left', fill='both', expand=True)
        self.content = ttk.Frame(self.canvas, padding=14)
        item = self.canvas.create_window((0, 0), window=self.content, anchor='nw')
        self.content.bind('<Configure>', lambda event: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>', lambda event: self.canvas.itemconfigure(item, width=event.width))


def device_selection(row):
    """Persist endpoint identity, never an ephemeral PortAudio index."""
    return {'endpoint_id': row.get('endpoint_id'), 'name': row['name']}


def same_device(selection, row):
    if selection.get('endpoint_id'):
        return selection['endpoint_id'] == row.get('endpoint_id')
    return selection['name'] == row.get('name')


class IncidentExport:
    """Tk owns the chooser. A worker owns both JSON construction and file I/O."""
    def __init__(self, root, log, valid):
        self.root, self.log, self.valid = root, log, valid
        self.thread = self.timer = None
        self.token = 0
        self.busy = False

    def cancel(self):
        self.token += 1
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.busy = False

    def start(self, last=False):
        if self.busy or not self.valid() or self.thread and self.thread.is_alive():
            return
        self.busy = True
        self.token += 1
        token = self.token

        def current():
            return self.token == token and self.valid()

        def run(work, done):
            incomplete = object()
            result = incomplete
            error = None
            def worker():
                nonlocal error, result
                try:
                    result = work()
                except Exception as exc:
                    error = exc

            def poll():
                self.timer = None
                if not current():
                    self.busy = False
                elif self.thread.is_alive():
                    self.timer = self.root.after(30, poll)
                elif error is not None or result is incomplete:
                    self.busy = False
                    messagebox.showerror('로그 저장 실패', str(error or '작업 완료 미확인'), parent=self.root)
                else:
                    done(result)

            try:
                self.thread = threading.Thread(target=worker, name='xinput-log-export', daemon=False)
                self.thread.start()
            except Exception as exc:
                error_message = str(exc)
                self.busy = False
                messagebox.showerror('로그 저장 실패', error_message, parent=self.root)
                return
            self.timer = self.root.after(0, poll)

        def choose(report):
            if report is None:
                self.busy = False
                messagebox.showinfo('마지막 XInput 오류', '이 앱에서 기록한 XInput 오류가 없습니다.', parent=self.root)
                return
            path = filedialog.asksaveasfilename(parent=self.root,
                title='마지막 XInput 오류 기록' if last else '최근 60초 XInput 이상 진동 로그',
                initialfile='last-xinput-error.json' if last else 'xinput-rumble-incident.json',
                defaultextension='.json', filetypes=[('JSON', '*.json')])
            if not path or not current():
                self.busy = False
                return
            def saved(_):
                self.busy = False
                note = '로그를 저장했습니다.'
                if report['receiver']['status'] == 'E_start_5':
                    note += ' USB 추적 권한이 없어 앱 기록만 포함합니다.'
                messagebox.showinfo('로그 저장 완료', note, parent=self.root)
            run(lambda: atomic_json(path, report, allow_nan=False), saved)

        if last:
            run(self.log.last_report, choose)
            return
        snapshot, observer = self.log.manual_window()
        def read():
            report = self.log.recent(snapshot=snapshot)
            report['receiver'] = receiver_window(observer, snapshot[0], report['events'])
            return report
        if observer and observer.state in ('starting', 'observing'):
            # UCX can deliver its final buffer after the button was pressed.
            self.timer = self.root.after(1500, lambda: run(read, choose))
        else:
            run(read, choose)


class App:
    def __init__(self, root, *, load_config=True, enumerate_devices=True):
        self.root = root
        root.title(TITLE)
        root.geometry('850x720')
        root.minsize(780, 650)
        self.xinput_log = XInputDiagnostics(CONFIG.parent)
        self.engine = XInputEngine(diagnostics=self.xinput_log)
        self.incident_export = IncidentExport(root, self.xinput_log, lambda: not self.closing)
        self.devices = []
        self._saved_device = None
        self._loaded_config = {}
        self._config_error = None
        self._curve_original = None
        self.editable = []
        self.variables = {}
        self.closing = False
        self._locked = False
        self._poll_after = None
        self.status = tk.StringVar(value='정지됨 · 출력 장치와 오디오 입력을 선택하세요')
        self.meter = tk.StringVar(value='입력 0%   저주파 모터 0%   고주파 모터 0%')
        outer = ttk.Frame(root, padding=16)
        outer.pack(fill='both', expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(3, weight=1)
        ttk.Label(outer, text='XInputLight', font=('Segoe UI', 22, 'bold')).grid(row=0, column=0, sticky='w')
        ttk.Label(outer, text='DS5Light + Studio 오디오 처리 → XInput 진동', font=('맑은 고딕', 10)).grid(row=1, column=0, sticky='w', pady=(0, 8))
        ttk.Label(outer, text='APEX 5 / VADER 5 Pro · 2.4GHz 동글의 XInput 모드\n'
                  'Studio 동글은 필요 없습니다. 시작 버튼을 누를 때만 출력합니다.', justify='left').grid(row=2, column=0, sticky='w')
        tabs = ttk.Notebook(outer)
        tabs.grid(row=3, column=0, sticky='nsew', pady=12)
        self.tabs = tabs
        self.scroll_pages = [ScrollablePage(tabs) for _ in range(3)]
        self.pages = [page.content for page in self.scroll_pages]
        for container, page, title in zip(self.scroll_pages, self.pages, ('입력과 PC 필터', 'Studio 오디오햅틱', '모터 조정')):
            tabs.add(container, text=title)
            page.columnconfigure(1, weight=1)
        p = self.pages[0]
        self.choice(p, 0, '캡처 방식', 'capture_mode', ('장치 전체', '게임 프로세스'), '장치 전체')
        ttk.Label(p, text='오디오 재생 장치').grid(row=1, column=0, sticky='w', pady=6)
        self.device = ttk.Combobox(p, state='readonly', width=50)
        self.device.grid(row=1, column=1, sticky='ew', padx=10, pady=6)
        self.device.bind('<<ComboboxSelected>>', self._remember_device)
        self.editable.append((self.device, 'readonly'))
        self.choice(p, 2, 'XInput 슬롯', 'slot', ('0', '1', '2', '3'), '0')
        self.connections = tk.StringVar(value='장치 목록 대기 중')
        ttk.Label(p, textvariable=self.connections, wraplength=580).grid(row=3, column=0, columnspan=2, sticky='w')
        self.refresh_button = ttk.Button(p, text='장치 다시 찾기', command=self.refresh)
        self.refresh_button.grid(row=4, column=1, sticky='e', padx=10, pady=6)
        self.editable.append((self.refresh_button, 'normal'))
        self.number(p, 5, '게임 PID', 'pid', 1, 2147483647, 1)
        self.choice(p, 6, '게임 프로세스 요청 채널', 'process_channels', ('2', '6', '8'), '6')
        ttk.Label(p, text='장치 전체는 재생 장치의 캡처 형식을 따릅니다. 게임별 캡처 실패 시 자동 전환하지 않습니다.\n'
                  '2채널은 좌우만 사용합니다. 센터·후방·LFE 합산과 제한은 5.1·7.1에서만 적용됩니다.\n'
                  '7.1은 0x63f 배치에서 후방과 측면을 좌우별로 평균해 더합니다.',
                  wraplength=720).grid(row=7, column=0, columnspan=2, sticky='w', pady=6)
        self.check(p, 8, 'PC 필터 끄기 (Studio 처리는 계속 실행)', 'bypass', False)
        self.number(p, 9, 'PC 억제 강도 (0~1)', 'strength', 0, 1, .55, .05)
        checks = ttk.Frame(p)
        checks.grid(row=10, column=0, columnspan=2, sticky='w', pady=6)
        for i, (label, key) in enumerate((('배경 억제', 'background'), ('순간음 보호', 'transient'),
                                         ('센터 합산', 'center'), ('후방 합산', 'rear'), ('LFE 합산', 'lfe'))):
            self.check(checks, i, label, key, True, horizontal=True)
        self.choice(p, 11, '채널 합산 제한', 'limiter', ('hard', 'soft'), 'hard')
        p = self.pages[1]
        s = StudioSettings()
        self.choice(p, 0, '처리 모드', 'mode', ('Mix', 'Replace', 'Native only'), 'Mix')
        for row, (label, key, lo, hi, step) in enumerate((
            ('저역통과 (Hz)', 'cutoff', 20, 400, 1), ('Envelope smoothing', 'smooth', 0, 100, 1),
            ('대역 분리 (0=OFF, 30~200Hz)', 'xover', 0, 200, 1), ('낮은 대역 기여도 (%)', 'low_gain', 0, 100, 1),
            ('높은 대역 기여도 (%)', 'high_gain', 0, 100, 1), ('Gate', 'gate', 0, 100, 1),
            ('Intensity', 'intensity', 0, 200, 1), ('Haptics gain', 'haptics_gain', 1, 2, .1),
            ('Mix Native 기여도 (%)', 'native_level', 0, 100, 1)), 1):
            self.number(p, row, label, key, lo, hi, getattr(s, key), step)
        self.choice(p, 10, '필터 기울기 (dB/oct)', 'slope', ('6', '12', '24'), '24')
        self.choice(p, 11, 'AA (1=끔 / 2=약 / 3=강)', 'aa_mode', ('1', '2', '3'), '2')
        self.check(p, 12, 'Mix Native 저역통과', 'native_filter', True)
        self.import_button = ttk.Button(p, text='Studio 프로필의 오디오 설정 가져오기…', command=self.import_profile)
        self.import_button.grid(row=13, column=0, columnspan=2, sticky='w', pady=5)
        self.editable.append((self.import_button, 'normal'))
        ttk.Label(p, text='초기값은 저장소의 참고 프로필입니다.\n' + NATIVE_AUDIO_HELP,
                  wraplength=720).grid(row=14, column=0, columnspan=2, sticky='w')
        p = self.pages[2]
        m = MotorSettings()
        for row, (label, key, lo, hi, step) in enumerate((
            ('전체 출력 (0~1)', 'master', 0, 1, .05), ('저주파 모터 배율', 'motor_low_gain', 0, 2, .1),
            ('고주파 모터 배율', 'motor_high_gain', 0, 2, .1),
            ('강도 곡선 지수', 'curve', CURVE_MIN, CURVE_MAX, CURVE_STEP),
            ('에너지 평활 시간 (ms)', 'energy_ms', 5, 100, 1), ('출력 갱신 간격 (ms)', 'update_ms', 5, 50, 1),
            ('입력 만료 시간 (ms)', 'stale_ms', 50, 1000, 10))):
            source = key.replace('motor_', '')
            self.number(p, row, label, key, lo, hi, getattr(m, source), step)
        ttk.Label(p, text='두 모터는 오디오 좌우가 아닙니다. Studio 파형의 합산 에너지를 각각 배율로 조정합니다.\n\n'
                  '모터 설정은 실험값입니다. DSP 수치 일치가 패드의 동일한 체감을 보장하지 않습니다.\n'
                  '오류·오래된 입력·연결 해제 시 정지하며 자동으로 다시 시작하지 않습니다.\n\n'
                  'Space Station 종료는 요구하지 않습니다. 게임이나 다른 프로그램이 같은 XInput 슬롯에\n'
                  '진동을 보내는 경우 충돌할 수 있으며, 기존 게임 진동과의 혼합은 아직 지원하지 않습니다.',
                  wraplength=720, justify='left').grid(row=8, column=0, columnspan=2, sticky='w', pady=18)
        ttk.Label(outer, textvariable=self.meter).grid(row=4, column=0, sticky='w')
        status_label = ttk.Label(outer, textvariable=self.status, wraplength=800)
        status_label.grid(row=5, column=0, sticky='w', pady=8)
        outer.bind('<Configure>', lambda event: status_label.configure(wraplength=max(1, event.width - 32)))
        buttons = ttk.Frame(outer)
        buttons.grid(row=6, column=0, sticky='ew')
        self.start_button = ttk.Button(buttons, text='시작', command=self.start)
        self.start_button.pack(side='left', ipadx=25, ipady=5)
        ttk.Button(buttons, text='정지', command=self.engine.stop).pack(side='left', padx=10, ipadx=25, ipady=5)
        ttk.Button(buttons, text='최근 60초 로그 저장…', command=self.export_incident).pack(side='left')
        ttk.Button(buttons, text='마지막 오류 내보내기…',
                   command=lambda: self.incident_export.start(last=True)).pack(side='left')
        ttk.Label(buttons, text='설정은 다음 시작부터 적용 · Esc = 정지').pack(side='right')
        root.bind('<Escape>', lambda _: self.engine.stop())
        root.protocol('WM_DELETE_WINDOW', self.close)
        if load_config:
            self.load()
        if enumerate_devices:
            root.after(100, self.refresh)
        self._poll_after = root.after(100, self.poll)

    def number(self, parent, row, label, key, lo, hi, default, step=1):
        var = self.variables[key] = tk.StringVar(value=str(default))
        from ui_help import field_label
        field_label(parent,row,label,key)
        widget = ttk.Spinbox(parent, textvariable=var, from_=lo, to=hi, increment=step, width=16)
        widget.grid(row=row, column=1, sticky='e', padx=10, pady=3)
        self.editable.append((widget, 'normal'))
        return widget

    def choice(self, parent, row, label, key, values, default):
        var = self.variables[key] = tk.StringVar(value=default)
        from ui_help import field_label
        field_label(parent,row,label,key)
        widget = ttk.Combobox(parent, textvariable=var, values=values, state='readonly', width=20)
        widget.grid(row=row, column=1, sticky='e', padx=10, pady=3)
        self.editable.append((widget, 'readonly'))

    def check(self, parent, row, label, key, default, horizontal=False):
        var = self.variables[key] = tk.BooleanVar(value=default)
        widget = ttk.Checkbutton(parent, text=label, variable=var)
        widget.grid(row=0 if horizontal else row, column=row if horizontal else 0,
                    columnspan=1 if horizontal else 2, sticky='w', padx=(0, 12), pady=3)
        self.editable.append((widget, 'normal'))

    def settings(self):
        v = lambda key: self.variables[key].get()
        # Validate the complete saved snapshot, including currently inactive
        # capture fields, before accepting it or starting any background work.
        if v('capture_mode') not in ('장치 전체', '게임 프로세스'):
            raise ValueError('캡처 방식을 선택하세요')
        if int(v('slot')) not in range(4):
            raise ValueError('XInput 슬롯은 0~3입니다')
        if not 1 <= int(v('pid')) <= 2147483647:
            raise ValueError('게임 PID는 1~2147483647의 정수여야 합니다')
        if int(v('process_channels')) not in (2, 6, 8):
            raise ValueError('게임 캡처 채널은 2, 6 또는 8입니다')
        controls = Controls(bypass=v('bypass'), strength=float(v('strength')), background=v('background'),
                            transient=v('transient'), rear=v('rear'), center=v('center'), lfe=v('lfe'), limiter=v('limiter'))
        validate_controls(controls)
        kwargs = {key: int(v(key)) for key in ('cutoff', 'slope', 'smooth', 'xover', 'low_gain', 'high_gain',
                                               'gate', 'intensity', 'native_level', 'aa_mode')}
        if v('mode') not in ('Mix', 'Replace', 'Native only'):
            raise ValueError('처리 모드를 선택하세요')
        studio = StudioSettings(**kwargs, mode={'Mix': 1, 'Replace': 2, 'Native only': 0}[v('mode')],
                                haptics_gain=float(v('haptics_gain')), native_filter=v('native_filter'))
        motors = MotorSettings(**{key: float(v('motor_' + key if key in ('low_gain', 'high_gain') else key))
                                  for key in asdict(MotorSettings())})
        return controls, studio, motors

    def _remember_device(self, event=None):
        index = self.device.current()
        if isinstance(index, int) and 0 <= index < len(self.devices):
            self._saved_device = device_selection(self.devices[index])

    def refresh(self):
        if self.closing or self.engine.busy:
            return
        self._remember_device()
        errors = []
        try:
            self.devices = list_loopback_devices()
            names = [f"{d['index']}: {d.get('maxInputChannels', '?')}ch · {d['name']}" for d in self.devices]
            self.device['values'] = names
            if names:
                if self._saved_device is None:
                    index = next((i for i, d in enumerate(self.devices) if d.get('is_default')), 0)
                    self.device.current(index)
                    self._saved_device = device_selection(self.devices[index])
                else:
                    matches = [i for i, row in enumerate(self.devices) if same_device(self._saved_device, row)]
                    if len(matches) == 1:
                        self.device.current(matches[0])
                    else:
                        self.device.set('이전 오디오 장치를 찾을 수 없습니다 · 다시 선택하세요')
            else:
                self.device.set('사용 가능한 루프백 장치 없음')
        except Exception as exc:
            self.devices = []
            self.device['values'] = []
            self.device.set('오디오 장치 조회 실패 · 다시 찾기를 누르세요')
            errors.append('오디오 장치 조회 오류: ' + str(exc))
        try:
            slots = XInputBackend().connected_slots()
            summary = '연결된 XInput 슬롯: ' + (', '.join(map(str, slots)) if slots else '없음')
        except Exception as exc:
            summary = 'XInput 슬롯 조회 오류: ' + str(exc)
        self.connections.set(' / '.join([*errors, summary]) + ' · 같은 이름의 패드도 슬롯을 직접 확인하세요')

    def start(self):
        if self.closing or self.engine.busy:
            return
        try:
            controls, studio, motors = self.settings()
            kind = self.variables['capture_mode'].get()
            if kind == '장치 전체':
                index = self.device.current()
                if not 0 <= index < len(self.devices):
                    raise ValueError('오디오 입력 장치를 선택하세요')
                selected = self.devices[index]
                capture = CaptureConfig(device_index=int(selected['index']), expected_device=selected,
                                        center=controls.center, rear=controls.rear, lfe=controls.lfe, limiter=controls.limiter)
            elif kind == '게임 프로세스':
                if not process_capture_supported():
                    raise ValueError('게임별 캡처는 Windows에서만 사용할 수 있습니다.')
                pid = int(self.variables['pid'].get())
                identity = process_identity(pid)
                if identity is None:
                    raise ValueError('선택한 게임 프로세스를 확인할 수 없습니다. PID와 실행 권한을 확인하세요.')
                capture = CaptureConfig(mode='process', process_pid=pid, expected_process=identity,
                                        process_channels=int(self.variables['process_channels'].get()),
                                        center=controls.center, rear=controls.rear, lfe=controls.lfe, limiter=controls.limiter)
            else:
                raise ValueError('캡처 방식을 선택하세요')
            slot = int(self.variables['slot'].get())
            if slot not in range(4):
                raise ValueError('XInput 슬롯은 0~3입니다')
            self.save()
            self.engine.start(capture, controls, studio, motors, slot)
            self._set_locked(True)
        except Exception as exc:
            messagebox.showerror('시작할 수 없습니다', str(exc), parent=self.root)

    def export_incident(self):
        self.incident_export.start()

    def import_profile(self):
        if self.closing or self.engine.busy:
            return
        path = filedialog.askopenfilename(title='Studio 프로필 선택', filetypes=[('Studio JSON', '*.json')])
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding='utf-8-sig'))['settings']
            aliases = dict(mode='auto_haptics_enable', cutoff='auto_haptics_lowpass_hz', slope='auto_haptics_slope',
                           smooth='auto_haptics_smooth', xover='ah_xover_hz', low_gain='ah_low_gain', high_gain='ah_high_gain',
                           gate='auto_haptics_gate', intensity='auto_haptics_gain', haptics_gain='haptics_gain',
                           native_level='mix_native_level', native_filter='mix_native_filter', aa_mode='haptics_aa')
            values = {key: data.get(source, getattr(StudioSettings(), key)) for key, source in aliases.items()}
            raw_filter = values['native_filter']
            if type(raw_filter) not in (bool, int) or raw_filter not in (0, 1):
                raise ValueError('프로필의 mix_native_filter 값 오류')
            values['native_filter'] = bool(raw_filter)
            settings = StudioSettings(**values)
            for key, value in asdict(settings).items():
                self.variables[key].set({0: 'Native only', 1: 'Mix', 2: 'Replace'}[value] if key == 'mode' else value)
            self.status.set('Studio 오디오 설정을 가져왔습니다. 장치·스피커·게임 진동 설정은 적용하지 않습니다.')
        except Exception as exc:
            messagebox.showerror('프로필 오류', str(exc), parent=self.root)

    def save(self):
        if self._config_error is not None:
            raise ValueError('저장된 설정 오류 · 원본 보존 · ' + self._config_error)
        self.settings()
        self._remember_device()
        values = dict(self._loaded_config.get('values', {}))
        values.update({k: v.get() for k, v in self.variables.items()})
        data = dict(self._loaded_config, version=1, motor_curve_revision=MOTOR_CURVE_REVISION,
                    device=self._saved_device, values=values)
        if self._curve_original is not None:
            preserve_migration_source(CONFIG, self._curve_original, curve_backup_path(CONFIG, self._curve_original))
        atomic_json(CONFIG, data, allow_nan=False)
        self._loaded_config = data
        self._curve_original = None

    def load(self):
        saved = {k: v.get() for k, v in self.variables.items()}
        saved_device = self._saved_device
        try:
            if not CONFIG.exists():
                return
            original = CONFIG.read_bytes()
            data = json.loads(original.decode('utf-8'))
            if (not isinstance(data, dict) or type(data.get('version')) is not int
                    or data.get('version') != 1 or not isinstance(data.get('values'), dict)):
                raise ValueError('지원하지 않는 설정 파일')
            json.dumps(data, allow_nan=False)
            selected = data.get('device')
            if selected is not None:
                if (not isinstance(selected, dict) or not isinstance(selected.get('name'), str)
                        or not selected['name'] or (selected.get('endpoint_id') is not None
                        and (not isinstance(selected['endpoint_id'], str) or not selected['endpoint_id']))):
                    raise ValueError('잘못된 오디오 장치 설정')
                selected = {key: selected.get(key) for key in ('endpoint_id', 'name')}
            migrate_motor_curve(data, data['values'])
            for key, value in data['values'].items():
                if key in self.variables:
                    if isinstance(self.variables[key], tk.BooleanVar) and type(value) is not bool:
                        raise ValueError('잘못된 boolean 설정')
                    self.variables[key].set(value)
            self.settings()
            self._saved_device = selected
            self._loaded_config = data
            self._curve_original = original if 'motor_curve_revision' not in data else None
            self._config_error = None
        except Exception as exc:
            self._saved_device = saved_device
            for key, value in saved.items():
                self.variables[key].set(value)
            self._config_error = str(exc) or type(exc).__name__
            self.status.set('저장된 설정을 읽지 못해 초기값 사용 · 원본 보존 · ' + self._config_error)

    def _set_locked(self, locked):
        if locked == self._locked:
            return
        self._locked = locked
        for widget, state in self.editable:
            widget.configure(state='disabled' if locked else state)
        self.start_button.configure(state='disabled' if locked else 'normal')

    def poll(self):
        self._poll_after = None
        if self.closing:
            return
        busy = self.engine.busy
        was_locked = self._locked
        self._set_locked(busy)
        state = self.engine.snapshot()
        if busy or was_locked or state.error or state.packets:
            self.status.set(state.error or f'{state.message} · {state.packets} 패킷 · 처리 {state.processing_ms:.2f}ms')
        self.xinput_log.ui_poll()
        notice = self.xinput_log.save_message()
        if notice:
            self.status.set((state.error or state.message) + ' · ' + notice)
        self.meter.set(f'입력 {state.peak:.0%}   저주파 모터 {state.low:.0%}   고주파 모터 {state.high:.0%}')
        self._poll_after = self.root.after(100, self.poll)

    def close(self):
        if self.closing:
            return
        self.closing = True
        self._set_locked(True)
        if self._poll_after is not None:
            self.root.after_cancel(self._poll_after)
            self._poll_after = None
        self.engine.stop()
        self.incident_export.cancel()
        self.status.set('출력 정지 · 캡처 정리 중')
        self._finish_close()

    def _finish_close(self):
        if (self.engine.busy or self.xinput_log.saving
                or self.incident_export.thread and self.incident_export.thread.is_alive()):
            self.root.after(100, self._finish_close)
        elif not self.engine.close(timeout=0):
            self.closing = False
            self._set_locked(False)
            messagebox.showerror('정리 실패', (self.engine.snapshot().error or '장치 정리를 확인할 수 없습니다.')
                                 + '\n창 닫기를 다시 시도하면 장치 정리를 재시도합니다.', parent=self.root)
            self._poll_after = self.root.after(100, self.poll)
        elif self.xinput_log.saving:
            # A successful owner cleanup can enqueue its final zero/close revision.
            self.root.after(100, self._finish_close)
        else:
            self.root.destroy()


def self_test(report_path, gui=False):
    """Synthetic validation with a fresh report even when an inspected stage fails."""
    report_path = Path(report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    result = dict(status='running', passed=False, started_utc=datetime.now(timezone.utc).isoformat(),
                  completed_utc=None, stage='vendor', error=None, cleanup_error=None,
                  frozen=bool(getattr(sys, 'frozen', False)), platform=platform.platform(), python=sys.version,
                  gui_widgets_created=False, vendor_resampler_checked=False,
                  capture_opened=False, xinput_called=False)

    def write_report():
        temporary = report_path.with_suffix(report_path.suffix + '.tmp')
        temporary.write_text(json.dumps(result, indent=2, allow_nan=False), encoding='utf-8')
        temporary.replace(report_path)

    # Invalidate any previous success before loading vendor/native/GUI assets.
    # Failure to write this record aborts before validation work starts.
    write_report()
    root = app = failure = None
    try:
        import numpy as np
        from audio import original_namespace
        from process_audio import HELPER
        # Exercise the AST-loaded asset in a frozen build without opening WASAPI.
        resample = original_namespace()['resample_stereo']
        constant = np.tile(np.array([[1234, -5678]], dtype='<i2'), (480, 1))
        if resample(constant.tobytes(), 48000, 48000) != constant.tobytes():
            raise RuntimeError('Vendor equal-rate passthrough failed')
        if resample(constant.tobytes(), 24000, 48000) != np.tile(constant[:1], (960, 1)).tobytes():
            raise RuntimeError('Vendor resampler asset failed')
        result['vendor_resampler_checked'] = True
        result['stage'] = 'helper'
        if result['frozen'] and not HELPER.is_file():
            raise RuntimeError('Packaged process capture helper missing')
        result['stage'] = 'pipeline'
        t = np.arange(480) / 48000
        pcm = np.rint(np.column_stack((.6 * np.sin(2 * np.pi * 60 * t), .4 * np.sin(2 * np.pi * 90 * t))) * 32768).astype(np.int16)
        pipeline = HapticsPipeline(Controls(bypass=False))
        for _ in range(10):
            pipeline.process(pcm)
        timings = []
        for _ in range(100):
            start = time.perf_counter()
            values, peak = pipeline.process(pcm)
            timings.append((time.perf_counter() - start) * 1000)
            if not all(np.isfinite(x) and 0 <= x <= 1 for x in values):
                raise RuntimeError('Nonfinite or out-of-range motor values')
        result.update(frames_per_block=480, samples=100, median_ms=float(np.median(timings)),
                      p95_ms=float(np.percentile(timings, 95)), max_ms=max(timings), last_motors=values)
        if gui:
            result['stage'] = 'gui'
            root = tk.Tk()
            root.withdraw()
            app = App(root, load_config=False, enumerate_devices=False)
            root.update()
            app.settings()
            if app.engine.busy:
                raise RuntimeError('UI unexpectedly started output')
            result['gui_widgets_created'] = True
    except (Exception, KeyboardInterrupt) as exc:
        failure = exc
    finally:
        if root is not None:
            try:
                if app is not None:
                    app.close()
                else:
                    root.destroy()
            except (Exception, KeyboardInterrupt) as exc:
                result['cleanup_error'] = f'{type(exc).__name__}: {exc}'
                if failure is None:
                    failure = exc
                    result['stage'] = 'gui_cleanup'
                else:
                    failure.add_note('Self-test GUI cleanup: ' + result['cleanup_error'])
        result.update(status=('interrupted' if isinstance(failure, KeyboardInterrupt) else 'failed') if failure else 'passed',
                      passed=failure is None, completed_utc=datetime.now(timezone.utc).isoformat())
        if failure is not None:
            result['error'] = f'{type(failure).__name__}: {failure}'
        else:
            result['stage'] = 'complete'
        try:
            write_report()
        except Exception as exc:
            if failure is None:
                raise
            failure.add_note(f'Self-test report write failed: {type(exc).__name__}: {exc}')
    if failure is not None:
        raise failure


def main():
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument('--self-test', metavar='REPORT_JSON', help='Synthetic PCM only; no capture or controller output')
    parser.add_argument('--gui-smoke', action='store_true', help='Also construct hidden Tk widgets during self-test')
    args = parser.parse_args()
    if args.self_test:
        self_test(args.self_test, args.gui_smoke)
        return
    # Separate from DS5Light's mutex: both programs may coexist, but two copies
    # of this output application must not fight each other's watchdog writes.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateMutexW(None, False, 'Local\\XInputLight-AudioHaptics-v1')
    exists = ctypes.get_last_error() == 183
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    app = None
    try:
        root = tk.Tk()
        if exists:
            root.withdraw()
            messagebox.showinfo('XInputLight', 'XInputLight가 이미 실행 중입니다.', parent=root)
            root.destroy()
        else:
            app = App(root)
            root.mainloop()
    finally:
        try:
            if app is not None:
                # Also stop on an unexpected mainloop exit, not only WM_CLOSE.
                app.engine.close()
        finally:
            kernel.CloseHandle(handle)


if __name__ == '__main__':
    main()
