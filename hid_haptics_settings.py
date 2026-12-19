"""Explicit device discovery and independent PC processing settings for HID outputs."""
from collections import Counter
from dataclasses import asdict
from queue import Empty, SimpleQueue
from threading import Thread
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace

import rumble_diagnostics as diagnostics
from localization import LANGUAGE
from ui_help import help_icon
from unified_routes import ROUTES, SWITCH_MOTORS
from apex_haptics import DEFAULT_GRIP_BOOST, MAX_GRIP_BOOST, validate_grip_boost
from unified_settings import (XInputSettingsPanel, _build_studio_controls, _restore_studio,
                              _studio_settings, default_curve, validate_hid)
from xinput_pipeline import CURVE_MIN, CURVE_MAX, CURVE_STEP, validate_curve


def discover_targets(mode):
    """Run on a worker. Receiver identification may open a temporary HID handle."""
    if mode in SWITCH_MOTORS:
        from switch_haptics import list_targets
        return [(target.label, target.to_document()) for target in list_targets()]
    if mode == 'apex6pro':
        from apex_haptics import list_apex_receivers
        scan = dict(stage='discovery', utc_ms=diagnostics.utc_ms())
        try:
            targets = list_apex_receivers(diagnostics=scan)
        except Exception:
            scan['interrupted'] = True
            raise
        finally:
            diagnostics.publish_fault(mode, None, scan)
        if not targets:
            raise OSError(_apex_discovery_hint(scan))
        rows = [(row['name'] + ' · ' + row['uuid'][-8:], row) for row in targets]
        counts = Counter(label for label, _ in rows)
        if len(counts) != len(rows):
            # Each verified path is unique. Number colliding labels in stable
            # path order, without displaying paths or using labels as identity.
            order = {path: n for n, path in enumerate(sorted(row['path'] for row in targets), 1)}
            rows = [(f'{label} · #{order[row["path"]]}' if counts[label] > 1 else label, row)
                    for label, row in rows]
        return rows
    raise ValueError('Unknown HID output mode')


def _apex_discovery_hint(scan):
    if not scan['enumerated']:
        if scan.get('other_flydigi_pids'):
            return '다른 Flydigi 장치만 보입니다. APEX 6 Pro 전용 USB 리시버와 2.4 GHz 연결 모드를 확인하세요.'
        return 'Windows에서 전용 USB 리시버(37D7:2502)를 찾지 못했습니다. USB 연결과 리시버 인식을 확인하세요.'
    if not scan['candidates']:
        return '리시버는 보이지만 그립 제어용 HID 인터페이스가 없습니다. 리시버 연결과 패드 모드를 확인하세요.'
    stages = {'ambiguous': '같은 경로가 중복됨', 'open': '핸들 열기 실패',
              'descriptor': '그립 HID 형식 확인 실패', 'info': '장치 정보 응답 실패',
              'model': '지원 Pro 모델·리시버 연결·햅틱 기능 조건 불일치', 'uuid': '패드 식별 응답 실패'}
    details = ', '.join(stages[stage] for stage in scan['rejected'])
    return f'리시버 확인 중 {details}. 패드의 전원과 2.4 GHz 페어링을 확인한 뒤 다시 조회하세요.'


def release_discovery(mode):
    if mode in SWITCH_MOTORS:
        from switch_haptics import release_switch_discovery
        release_switch_discovery()
    elif mode == 'apex6pro':
        from apex_haptics import release_apex_discovery
        release_apex_discovery()
    else:
        raise ValueError('Unknown HID output mode')


class HidHapticsSettingsPanel(ttk.Frame):
    number = XInputSettingsPanel.number
    choice = XInputSettingsPanel.choice
    check = XInputSettingsPanel.check
    import_profile = XInputSettingsPanel.import_profile
    _changed = XInputSettingsPanel._changed

    def __init__(self, parent, mode, *, on_change, on_refresh, on_diagnose):
        super().__init__(parent, padding=10)
        self.mode = mode
        self.root = self.winfo_toplevel()
        self.variables = {}
        self.editable = []
        self.engine = SimpleNamespace(busy=False)
        self.closing = False
        self._on_change = on_change
        self._restoring = False
        self._curve_live = False
        self._selected = None
        self._rows = []
        self._results = SimpleQueue()
        self.refreshing = False
        self.cleanup_error = ''
        self.status = tk.StringVar(master=self)
        header = ttk.Frame(self)
        header.pack(anchor='w')
        ttk.Label(header, text=ROUTES[mode].label, font=('맑은 고딕', 13, 'bold')).pack(side='left')
        if mode == 'apex6pro':
            self._pending_mix = True
            mix = self.variables['game_rumble_mix'] = tk.BooleanVar(master=self, value=False)
            self.mix_check = ttk.Checkbutton(
                header, variable=mix, state='disabled',
                text='게임 기본 진동 혼합 (실험)' if LANGUAGE == 'ko' else 'Mix game rumble (experimental)')
            self.mix_check.pack(side='left', padx=(12, 0))
            self.editable.append((self.mix_check, 'normal'))
            help_icon(header, (
                '오디오 캡처 중 패드가 보고한 모터 진동 요청을 오디오 햅틱과 섞습니다. '
                '게임별 캡처를 선택해도 다른 앱의 진동이 포함될 수 있습니다. Studio Mix와 별개입니다.\n'
                '표준판·PBZ·ZZZ·EVA Rei 전용 수신기에서 새 설정은 혼합이 켜집니다. '
                'Windows 실기 미검증이며 게임 진동이 빠질 수 있습니다. 혼합이 실패하면 전체 정지를 누르세요. '
                '정리가 끝난 뒤 혼합을 끄고 시작하면 오디오만 사용합니다.' if LANGUAGE == 'ko' else
                'During audio capture, mixes motor requests reported by the controller with audio haptics. '
                'Requests from other apps can be included even with per-game capture. Independent of Studio Mix.\n'
                'New profiles enable mixing on a dedicated receiver for standard Pro, PBZ, ZZZ and EVA Rei. '
                'Untested on Windows hardware. Some rumble may be lost. If mixing fails, use Stop All (전체 정지). After cleanup, '
                'uncheck Mix game rumble and start again for audio only.'))
        area = ttk.Frame(self)
        area.pack(anchor='w', fill='x', pady=(8, 0))
        self.device = ttk.Combobox(area, state='readonly', width=38)
        self.device.pack(side='left', fill='x', expand=True)
        self.device.bind('<<ComboboxSelected>>', self._select_target)
        self.refresh = ttk.Button(area, text='장치 새로고침', command=on_refresh)
        self.refresh.pack(side='left', padx=(8, 0))
        response = ttk.Frame(self)
        response.pack(anchor='w', pady=4)
        self.curve_spin = self.number(response, 0, '강도 곡선 지수', 'curve',
                                      CURVE_MIN, CURVE_MAX, default_curve(mode), CURVE_STEP)
        ttk.Button(response, text='진동 비교 기록·오류 로그…', command=on_diagnose).grid(row=0, column=2, padx=8)
        self.editable.extend(((self.device, 'readonly'), (self.refresh, 'normal')))
        status = ttk.Label(self, textvariable=self.status)
        status.pack(anchor='w', fill='x', pady=(4, 8))
        studio_area = ttk.Frame(self)
        studio_area.pack(anchor='w')
        if mode == 'apex6pro':
            self.number(studio_area, 16, f'그립 진동 보정 (100~{MAX_GRIP_BOOST}%)', 'grip_boost',
                        100, MAX_GRIP_BOOST, DEFAULT_GRIP_BOOST, 5)
        _build_studio_controls(self, studio_area)
        if mode == 'apex6pro':
            self.studio_reset.configure(text='Audio Haptics 및 혼합 기본값 복원' if LANGUAGE == 'ko' else
                                        'Reset Audio Haptics and mixing')
        self.bind('<Configure>', lambda event: status.configure(wraplength=max(1, event.width - 24)))
        for variable in self.variables.values():
            variable.trace_add('write', self._changed)

    def settings(self):
        return _studio_settings(self), dict(self._selected) if self._selected is not None else None

    def document(self):
        studio, selected = self.settings()
        value = {'studio': asdict(studio), 'output_device': selected, **self.transport_settings()}
        # Remember the preference without enabling a launch until selection.
        if self.mode == 'apex6pro' and self._pending_mix:
            value['game_rumble_mix'] = True
        return value

    def transport_settings(self):
        settings = {'curve': validate_curve(float(self.variables['curve'].get()))}
        if self.mode == 'apex6pro':
            settings['grip_boost'] = validate_grip_boost(int(self.variables['grip_boost'].get()))
            if self._can_mix() and self.variables['game_rumble_mix'].get():
                settings['game_rumble_mix'] = True
        return settings

    def _can_mix(self):
        # Both discovery and restore validate the supported Pro model first.
        return self.mode == 'apex6pro' and self._selected is not None

    def reset_game_rumble_mix(self):
        self._set_target(self._selected, mix=True)

    def _set_target(self, selected, *, mix=False):
        self._selected = selected
        if self.mode == 'apex6pro':
            self._pending_mix = selected is None and mix
            self.mix_check.configure(state='normal' if self._can_mix() and not self.engine.busy else 'disabled')
            self.variables['game_rumble_mix'].set(self._can_mix() and mix)

    def _mix_status(self):
        if self.mode != 'apex6pro' or self._selected is not None:
            return ''
        if self._pending_mix:
            return ('장치 새로고침 후 패드를 선택하면 게임 기본 진동 혼합이 켜집니다.' if LANGUAGE == 'ko' else
                    'Refresh and select a controller to enable game rumble mixing.')
        return ('장치 새로고침 후 패드를 선택하세요. 게임 기본 진동 혼합은 현재 꺼져 있습니다.'
                if LANGUAGE == 'ko' else 'Refresh and select a controller. Game rumble mixing is off.')

    def set_locked(self, locked, *, curve_live=False):
        if self.engine.busy != bool(locked) or self._curve_live != curve_live:
            block_mix = self.mode == 'apex6pro' and not self._can_mix()
            XInputSettingsPanel.set_locked(self, locked, curve_live=curve_live,
                                           extra_locked=(self.mix_check,) if block_mix else ())
            self._curve_live = curve_live

    def restore(self, value):
        studio, selected = validate_hid(self.mode, value)
        self._restoring = True
        try:
            _restore_studio(self, studio)
            self.variables['curve'].set(value.get('curve', default_curve(self.mode)))
            if self.mode == 'apex6pro':
                self.variables['grip_boost'].set(value.get('grip_boost', DEFAULT_GRIP_BOOST))
            self._set_target(selected, mix=value.get('game_rumble_mix', False))
            self._show_targets()
            self.status.set(self._mix_status() or (
                '출력 정지 상태에서 새로고침 후 장치를 선택하세요.' if selected is None else
                '저장된 장치입니다. 시작할 때 연결을 다시 확인합니다.'))
        finally:
            self._restoring = False

    def begin_refresh(self, *, cleanup_only=False):
        if self.refreshing or (self.engine.busy and not cleanup_only):
            return
        self.refreshing = True
        self.status.set('장치 조회 핸들 정리 중…' if cleanup_only else '연결된 패드 확인 중…')
        self.set_locked(True)
        def discover():
            rows, error, cleanup_error = [], '', ''
            if not cleanup_only:
                try:
                    rows = discover_targets(self.mode)
                except Exception as exc:
                    error = str(exc) or type(exc).__name__
            if error or cleanup_only:
                try:
                    release_discovery(self.mode)
                except Exception as exc:
                    cleanup_error = str(exc) or type(exc).__name__
            self._results.put((rows, error, cleanup_error, cleanup_only))
        try:
            Thread(target=discover, name='hid-target-discovery', daemon=True).start()
        except RuntimeError as exc:
            self._results.put(([], str(exc), self.cleanup_error, cleanup_only))

    def poll_refresh(self):
        if not self.refreshing:
            return
        try:
            self._rows, error, self.cleanup_error, cleanup_only = self._results.get_nowait()
        except Empty:
            return
        self.refreshing = False
        self._show_targets()
        if self.cleanup_error:
            self.status.set('장치 조회 핸들 정리 미완료 · 정리 재시도를 누르세요. ' + self.cleanup_error)
        elif error:
            self.status.set('장치 조회 실패 · ' + error)
        elif cleanup_only:
            self.status.set('조회 핸들 정리 완료. 새로고침 후 장치를 선택하세요.')
        elif self._rows and self._selected is not None:
            self.status.set('선택한 장치가 목록에 있습니다. 시작할 때 연결을 다시 확인합니다.'
                            if self.device.current() > 0 else
                            '선택한 장치가 목록에 없습니다. 다른 장치를 쓰려면 직접 선택하세요.')
        elif self._rows:
            self.status.set(f'연결된 후보 {len(self._rows)}개. 출력할 장치를 직접 선택하세요.')
        else:
            self.status.set('호환 후보가 없습니다. 연결 방식과 패드 모드를 확인하세요.')

    def _show_targets(self):
        names = ['출력 장치 선택 안 함'] + [label for label, _ in self._rows]
        self.device.configure(values=names)
        if self._selected is None:
            self.device.current(0)
            return
        for index, (_label, row) in enumerate(self._rows, 1):
            if row == self._selected:
                self.device.current(index)
                return
        self.device.set('저장된 장치 · 현재 목록 미확인 · ' + self._selected['name'])

    def _select_target(self, _event=None):
        if self.engine.busy or self.refreshing:
            # A late Tk selection event has already changed the visible index.
            self._show_targets()
            return
        index = self.device.current()
        if 0 <= index <= len(self._rows):
            mix = self.mode == 'apex6pro' and (self._pending_mix or self.variables['game_rumble_mix'].get())
            self._set_target(dict(self._rows[index - 1][1]) if index else None, mix=mix)
            self.status.set(self._mix_status() or (
                '시작할 때 선택한 장치를 다시 확인합니다.' if index else '출력할 장치를 선택하세요.'))
            if self.mode != 'apex6pro':  # APEX already schedules a save via the variable trace.
                self._changed()
