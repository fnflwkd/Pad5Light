"""One Pad5Light GUI, exclusive output routes, explicit starts only."""
import argparse
from copy import deepcopy
from dataclasses import asdict
import ctypes
import json
import os
from pathlib import Path
import sys
import time
import tkinter as tk
from tkinter import ttk, messagebox

from app import App, AUTO, CHANNELS, LIMITERS, tr
from audio_detection import detect_audio
from audio_selection import AudioPreview, DefaultDeviceRequest, GameChannelRequest
from localization import LANGUAGE, load_dark_mode, save_dark_mode
from audio import InstanceLock
from core import Controls
from process_list import process_identity
from rumble_diagnostics import FaultWriter
from xinput_diagnostics import XInputDiagnostics
from unified_desktop import DesktopResources
from shutdown_cleanup import ShutdownTrace, shutdown_phase
from translations import EN
from unified_session import UnifiedSession
from unified_bridge_backend import BRIDGE_WAITING
from bridge_discovery import BridgeAutoScan, BridgeDiscovery
from unified_settings import (UnifiedSettingsStore, XInputSettingsPanel, BridgeSettingsPanel,
                              default_curve, bridge_text)
from xinput_pipeline import CURVE_MIN, CURVE_MAX, CURVE_STEP, validate_curve
from hid_haptics_settings import HidHapticsSettingsPanel
from unified_routes import (HID_MODES, ROUTES, SWITCH_BT_GUIDE, XINPUT_BT_GUIDE,
                            external_owner, stop_auxiliary_for_transition)

LABELS = {key: route.label for key, route in ROUTES.items()}
CURVE_MODES = ('xinputlight', *HID_MODES)
PHASES = {'stopped': '정지', 'starting': '준비 중', 'running': '실행 중',
          'stopping': '종료 중', 'cleanup_failed': '정리 미완료', 'error': '오류로 정지'}


from pad_layout import Dashboard, CurvePlot, show
from pad_theme import configure_theme, palette, themed
from ui_help import help_icon


def _bridge_waiting(state):
    return (state.phase == 'running' and state.active == 'ds5bridgelight'
            and state.message == BRIDGE_WAITING)


def input_summary(process, auto, key, hint, channels, opened):
    """Identify the evidence for a request separately from the opened stream."""
    if process and key is None:
        return bridge_text('실행 중인 게임을 선택하세요.', 'Choose a running game.')
    if not channels:
        if process and hint is not None:
            return bridge_text('게임을 다시 선택하세요.', 'Select the game again.')
        if hint is not None:
            return bridge_text('장치 형식 미확인 · 입력 장치를 확인하세요.', 'Format unavailable · Check the input device.')
        return bridge_text('입력 형식 확인 중…', 'Checking input format…')
    label = {2: bridge_text('2채널', 'Stereo'), 6: '5.1', 8: '7.1'}.get(channels, f'{channels}ch')
    name = opened[0] if opened else (hint.name if hint else '')
    if process:
        source = bridge_text('직접 지정', 'Manual')
        if auto:
            source = {
                'session': bridge_text('게임 오디오 세션', 'Game audio session'),
                'game_device': bridge_text('게임 재생 장치', 'Game playback device'),
                'default': bridge_text('Windows 기본 장치 기준', 'Windows default format'),
                'fallback': bridge_text('정보 미확인', 'Format unknown'),
            }.get(hint.reason if hint else '', bridge_text('자동', 'Automatic'))
        label += bridge_text(' 캡처 중', ' capture') if opened else bridge_text(' 요청', ' requested')
        name = hint.name if auto and hint else ''
    elif opened:
        source = bridge_text('캡처 중', 'Capturing')
    else:
        source = bridge_text('Windows 기본', 'Windows default') if auto else bridge_text('직접 지정', 'Manual')
        if key and not name:
            name = (key[1] or '').removesuffix(' [Loopback]')
        if channels == 8 and hint and hint.mask != 0x63f:
            label = bridge_text('8ch · 지원 배치 미확인', '8ch · Layout unverified')
    return ' · '.join(part for part in (source, label, name) if part)


class UnifiedApp(App):
    dashboard = True
    app_icon = 'pad5/pad5light.ico'
    def __init__(self, root, *, settings_dir=None, coordinator=None, enumerate_devices=True, auto_tasks=True):
        self._integrated_ready = False
        self._close_requested = False
        self._shutdown_output_stopped = False
        self.rumble_window = None
        self._poll_id = None
        self._status_key = None
        self._auto_tasks = auto_tasks
        self._audio_preview = AudioPreview(detect_audio if enumerate_devices and auto_tasks else None)
        self._opened_input = self._request_info = None
        directory = Path(settings_dir) if settings_dir is not None else Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'DS5Light'
        legacy = None if settings_dir is not None else directory.parent / 'XInputLight' / 'settings.json'
        self.ui_path = directory / 'ui.json' if settings_dir is not None else None
        self.dark_mode = tk.BooleanVar(master=root, value=load_dark_mode(self.ui_path))
        self.output_store = UnifiedSettingsStore(directory / 'unified_settings.json', legacy)
        self.fault_writer = FaultWriter(directory)
        self.xinput_log = XInputDiagnostics(directory, app='Pad5Light')
        self.coordinator = coordinator or UnifiedSession(selected=self.output_store.value['selected_output'],
                                                         xinput_diagnostics=self.xinput_log)
        # Startup only restores UI. Studio device discovery remains available
        # through the original explicit button, and during a DS5 engine start.
        super().__init__(root, studio_auto_read=False, enumerate_devices=enumerate_devices,
                         auto_tasks=auto_tasks, settings_dir=directory)
        root.title('Pad5Light 1.4.7 · Studio / Bridge / XInput / SwitchLight / APEX 6 Pro')
        self.start_button.pack_forget()
        self.stop_button.pack_forget()
        self.studio_window.device.configure(width=23)
        self.studio_window.choice.configure(width=15)
        self.studio_window.loaded_label.configure(wraplength=770)
        self.xinput_panel = XInputSettingsPanel(self.tabs, on_change=self.schedule_session,
            diagnostics=self.xinput_log, export_valid=lambda: not self.closing and not self._close_requested)
        self.xinput_panel.restore(self.output_store.value['xinput'])
        self.tabs.add(self.xinput_panel, text='XInput 출력 설정')
        self.bridge_scan = None
        self._bridge_auto = BridgeAutoScan()
        self._bridge_launch = self._bridge_failure = self._bridge_prompt = None
        self._apex_mix_launch = None
        self.bridge_panel = BridgeSettingsPanel(self.tabs, on_change=self.schedule_session,
                                                on_refresh=self.refresh_bridge if enumerate_devices and auto_tasks else None,
                                                companion=self.output_store.value['bridge_companion'],
                                                companion_output=self.output_store.value.get('bridge_companion_output'),
                                                companion_targets=self.output_store.value.get('bridge_companion_targets'),
                                                on_mode_change=self._change_bridge_mode,
                                                gain_boost=self.output_store.value.get('bridge_gain_boost', True))
        self.bridge_panel.restore(self.output_store.value['bridge'])
        self.bridge_panel.bind('<Destroy>', lambda _: self._bridge_auto.reset(), add='+')
        self.bridge_panel.set_output_devices(self.ds)
        self.tabs.add(self.bridge_panel, text='Bridge 출력 설정')
        self.hid_panels = {}
        for mode, title in (('switch_haptics', 'SwitchLight 리니어 출력 설정'), ('switch_rotary', 'SwitchLight 로터리 출력 설정'),
                            ('apex6pro', 'APEX 6 Pro 출력 설정')):
            panel = HidHapticsSettingsPanel(self.tabs, mode, on_change=self.schedule_session,
                                            on_refresh=lambda key=mode: self.refresh_hid_targets(key),
                                            on_diagnose=lambda key=mode: self.show_rumble_diagnostics(key))
            panel.restore(self.output_store.value[mode])
            self.tabs.add(panel, text=title, state='hidden')
            self.hid_panels[mode] = panel
        self.output_panels = {'xinputlight': self.xinput_panel, 'ds5bridgelight': self.bridge_panel,
                              **self.hid_panels}
        self.quick_card = themed(tk.Frame(self.studio_card.master, padx=17, pady=13, highlightthickness=1),
                                 bg='card', highlightbackground='border')
        self.quick_left = left = ttk.Frame(self.quick_card)
        left.pack(side='left', fill='both', expand=True)
        self.plot = CurvePlot(self.quick_card)
        title = ttk.Frame(left)
        title.pack(fill='x')
        ttk.Label(title, text='출력 강도', style='Heading.TLabel').pack(side='left')
        help_icon(title, self._strength_help)
        self.quick_values, self.quick_scales, self.quick_labels = {}, {}, {}
        for key, title, lo, hi in (('haptics_gain', '햅틱 전체 강도 (Gain)', 1, 2),
                                    ('intensity', '오디오햅틱 감도 (Intensity)', 0, 200)):
            caption = ttk.Label(left, text=title, style='Sub.TLabel')
            caption.pack(anchor='w', pady=(12, 3))
            if key == 'haptics_gain':
                self.quick_gain_title = caption
            line = ttk.Frame(left); line.pack(fill='x')
            value = self.quick_values[key] = tk.DoubleVar(master=root, value=lo)
            scale = self.quick_scales[key] = ttk.Scale(line, from_=lo, to=hi, variable=value,
                                                      command=lambda v, k=key: self._quick_changed(k, v))
            scale.pack(side='left', fill='x')
            label = self.quick_labels[key] = ttk.Label(line, width=7, anchor='e')
            label.pack(side='left', padx=(8, 0))
        self.curve_row = ttk.Frame(left)
        heading = ttk.Frame(self.curve_row)
        heading.pack(fill='x')
        ttk.Label(heading, text='강도 곡선 지수',style='Sub.TLabel').pack(side='left')
        help_icon(heading, '입력 강도를 곡선 지수만큼 거듭제곱합니다. 1보다 작으면 약한 진동이 강조되고 1보다 크면 약해집니다. 그래프는 변환 예시이며 실측값이 아닙니다. 방향키로 0.05씩 조절하세요.')
        self.curve_reset = ttk.Button(heading, command=self._reset_curve)
        self.curve_reset.pack(side='right')
        self.curve_reset.bind('<ButtonPress-1>', self._curve_press)
        self.curve_reset.bind('<ButtonRelease-1>', self._curve_release)
        line = ttk.Frame(self.curve_row)
        line.pack(fill='x', pady=(3, 0))
        value = self.quick_values['curve'] = tk.DoubleVar(master=root)
        scale = self.quick_scales['curve'] = ttk.Scale(
            line, from_=CURVE_MIN, to=CURVE_MAX, variable=value,
            command=lambda v: self._quick_changed('curve', v))
        scale.pack(side='left', fill='x')
        self._curve_press_target = None
        scale.bind('<ButtonPress>', self._curve_press)
        scale.bind('<ButtonRelease>', self._curve_release)
        for key, direction in (('Left', -1), ('Down', -1), ('Right', 1), ('Up', 1)):
            scale.bind(f'<{key}>', lambda event, step=direction: self._step_curve(step))
        self.quick_labels['curve'] = ttk.Label(line, width=7, anchor='e')
        self.quick_labels['curve'].pack(side='left', padx=(8, 0))
        ttk.Label(self.curve_row, text='지수를 낮추면 약한 입력이 더 강조됩니다.',
                  style='Muted.TLabel', wraplength=380).pack(anchor='w', pady=(3, 0))
        self._accepted_curves = {}
        for mode in CURVE_MODES:
            panel = self.output_panels[mode]
            var = panel.variables['curve']
            self._accepted_curves[mode] = float(var.get())
            var.trace_add('write', lambda *_, route=mode: self._curve_edited(route))
            panel.curve_spin.bind('<ButtonPress-1>', self._curve_press)
            panel.curve_spin.bind('<ButtonRelease-1>', self._curve_release)
            panel.curve_spin.bind('<FocusOut>', lambda event, route=mode: self._finish_curve_edit(route))
            panel.curve_spin.bind('<Return>', lambda event, route=mode: self._finish_curve_edit(route))
        self.quick_hint = ttk.Label(left, text='출력별로 저장 · 실행 중 조절 가능',
                                    style='Muted.TLabel')
        self.quick_hint.pack(anchor='w', pady=(10, 0))
        self.xinput_note = ttk.Label(self.quick_card, text=ROUTES['xinputlight'].note,
                                    wraplength=390)
        self.output_hint = ttk.Label(self.quick_card,style='Muted.TLabel',wraplength=300,justify='left')
        self.hid_settings_button = ttk.Button(left, text='장치 선택 및 출력 설정',
                                              command=self.show_hid_settings)
        self.resources = DesktopResources(self)
        self.layout = Dashboard(self)
        self._integrated_ready = True
        self.status.set('정지 · 시작을 눌러 실행하세요. 출력 선택과 실제 실행 상태는 별개입니다.')
        if self.session.error:
            self.status.set('기존 DS5Light 설정 오류 · 원본 보존: ' + self.session.error)
        elif self.output_store.error:
            self.status.set('통합 설정 오류 · 원본 보존: ' + self.output_store.error)
        elif self.output_store.migration_error:
            self.status.set('기존 XInput 설정 가져오기 실패 · 원본 보존: ' + self.output_store.migration_error)
        elif self.output_store.migrated:
            self.status.set('이전 출력별 설정 복원 · 공통 오디오 설정은 기존 DS5Light 값을 유지합니다. 원본을 보존합니다.')
        self._show_route()
        if self.bridge_panel.on_refresh:
            self.refresh_bridge()
        state = self.coordinator.snapshot()
        self._poll_audio(state)
        self._status_key = (state.phase, state.active, state.error, state.message, self.resources.error, self.resources.pending, '')
        root.bind('<Escape>', lambda _e: self.stop())
        # Keep a shorter initial window; the existing viewport scrolls the
        # detailed controls while transport/Stop remain fixed above it.
        from ui_viewport import fit
        fit(root, 1120, 840)
        if auto_tasks:
            self._poll_id = root.after(50, self.poll_output)

    def _audio_key(self):
        if self.scope.get() == 'device':
            return ('device', None if self.source.get() == AUTO else self.source.get(), None, None)
        pid = self.game_map.get(self.game.get())
        selected, identity = getattr(self, 'selected_process', (None, None))
        if not pid or pid != selected or not identity:
            return None
        return ('process', None, pid, identity)

    def bind_game(self):
        identity = super().bind_game()
        self._audio_preview.invalidate()
        return identity

    def toggle_channels(self):
        if not self.channel_card.winfo_manager():
            self._audio_preview.invalidate()
        super().toggle_channels()

    def open_connection(self):
        if not self.connection or not self.connection.winfo_exists():
            self._audio_preview.invalidate()
        super().open_connection()

    def _poll_audio(self, state):
        self._opened_input = self._request_info = None
        idle = (not self._close_requested and not self.closing and not state.owner_mode
                and state.phase in ('stopped', 'error') and not state.cleanup_pending)
        if state.phase == 'running':
            self._opened_input, self._request_info = self.coordinator.capture_info(state.active, state.generation)
        manual = self.scope.get() == 'process' and self.channel.get() != AUTO
        self._audio_preview.poll(self._audio_key() if idle and not manual else None)

    def _input_hint(self):
        if self._request_info is not None:
            return self._request_info
        if self._audio_preview.key == self._audio_key():
            return self._audio_preview.result
        return None

    def capture_channels(self):
        if self._opened_input:
            return self._opened_input[1]
        if self.scope.get() == 'process' and self.channel.get() != AUTO:
            return CHANNELS[self.channel.get()]
        hint = self._input_hint()
        if hint is not None:
            return hint.channels
        if self.scope.get() == 'device' and self._audio_preview.detector is None:
            return super().capture_channels()
        return None

    def _render_audio_controls(self):
        super()._render_audio_controls()
        ch = self.capture_channels()
        process = self.scope.get() == 'process'
        auto = self.channel.get() == AUTO if process else self.source.get() == AUTO
        key = self._audio_key()
        hint = self._input_hint()
        current = (process, auto, key, hint, ch, self._opened_input)
        if current == getattr(self, '_summary_key', None):
            return
        self._summary_key = current
        text = input_summary(process, auto, key, hint, ch, self._opened_input)
        if self.input_summary.get() != text:
            self.input_summary.set(text)

    def change_theme(self):
        # Repaint cached views without a route refresh, a rescan or a session save.
        dark = self.dark_mode.get()
        configure_theme(self.root, dark)
        for switch in (self.layout.theme_switch, self.filter_switch, *self.mix_switches):
            switch.draw()
        self.plot.draw()
        self.layout.draw_xbox()
        self.pad_battery.redraw()
        colors = palette(self.root)
        self.battery_icon.configure(bg=colors.card)
        self.battery_icon.colors = (colors.card, colors.muted, colors.accent)
        self.battery_icon.draw(self.battery_icon.previous)
        self.remap_panel.apply_theme()
        try:
            save_dark_mode(dark, self.ui_path)
        except (OSError, ValueError) as exc:
            warning = ('이번 실행에만 테마를 적용했습니다. 화면 설정을 저장할 수 없습니다.'
                       if LANGUAGE == 'ko' else 'Theme applied for this session only. Could not save display settings.')
            messagebox.showwarning(tr('저장 실패'), f'{warning}\n{exc}', parent=self.root)

    def output_management_reason(self, *, readonly=False):
        if not self._integrated_ready:
            return ''
        state = self.coordinator.snapshot()
        if (state.selected != 'ds5light' or external_owner(state)
                or state.phase in ('starting', 'stopping', 'cleanup_failed')
                or self.resources.pending or self.resources.error or self._close_requested):
            return 'Studio 장치 기능은 DS5Light 출력에서 전환·정리 완료 후 사용할 수 있습니다.'
        return ''

    def _transport_message(self, *_args):
        text = self.status.get().replace('\n', ' · ')
        limit = 50 if self.root.winfo_width()<960 else 90
        more = '… 진단 및 로그에서 상세 확인' if LANGUAGE == 'ko' else '… Details in Diagnostics (진단 및 로그)'
        shown = text[:limit] + (more if len(text)>limit else '')
        if self.transport_message.get()!=shown:
            self.transport_message.set(shown)

    def _output_error(self, state):
        # Describe the failed launch, even if another output has since been selected.
        if state.phase == 'cleanup_failed' and state.owner_mode == 'apex6pro':
            action = ('APEX 정리 미완료 · 원래 패드를 확인하고 정리 재시도를 누르세요. 정리가 끝날 때까지 다른 출력을 시작하지 마세요.'
                      if LANGUAGE == 'ko' else
                      'APEX cleanup incomplete. Check the original controller and use Retry cleanup (정리 재시도). '
                      'Keep all outputs stopped until cleanup finishes.')
        elif state.phase == 'error' and state.generation == self._apex_mix_launch:
            action = ('APEX 혼합 출력 정지 · 아래 오류 원인과 다른 햅틱 앱의 점유를 확인하세요. '
                      '전체 정지 후 정리가 끝나면 출력 설정에서 게임 기본 진동 혼합을 끄고 오디오만 시작할 수 있습니다.'
                      if LANGUAGE == 'ko' else
                      'APEX mixed output stopped. Check the error below and any other haptics apps. '
                      'Use Stop All (전체 정지). After cleanup, uncheck Mix game rumble in output settings '
                      'and start again for audio only.')
        else:
            return state.error
        if LANGUAGE == 'en':
            # Translate known receiver replies, retaining the exact failure
            # and any following cleanup errors for diagnostics.
            reason = EN.get(state.error.partition('\n')[0])
            if reason:
                action = reason + ' ' + action
        return action + '\n' + state.error

    def _quick_locked(self, state):
        return (state.owner_mode not in (None, state.selected)
                or state.phase in ('starting', 'stopping', 'cleanup_failed')
                or self.resources.pending or bool(self.resources.error)
                or self.hid_discovery_pending() or bool(self.hid_discovery_error())
                or self._close_requested or self.closing)

    def _step_curve(self, direction):
        value = self.quick_values['curve'].get() + direction * CURVE_STEP
        self._quick_changed('curve', min(CURVE_MAX, max(CURVE_MIN, value)))
        return 'break'

    def _curve_press(self, event):
        state = self.coordinator.snapshot()
        if self._quick_locked(state):
            return 'break'
        widget = event.widget
        if widget is self.quick_scales['curve'] and event.num == 1:
            # The default TScale trough increment is 1.0, twenty curve steps.
            if str(widget.identify(event.x, event.y)).endswith(('track', 'trough')):
                return self._step_curve(1 if widget.get(event.x, event.y) > widget.get() else -1)
        self._curve_press_target = (state.selected, state.generation)

    def _curve_release(self, _event):
        self._curve_press_target = None

    def _retire_curve_press(self, state):
        # A held spin arrow schedules Tcl repeats. A slider drag also survives
        # tab changes. End both via the normal ttk release binding before a
        # different owner can receive them as fresh requests.
        if self._curve_press_target is not None and (
                self._curve_press_target != (state.selected, state.generation) or self._quick_locked(state)):
            self.curve_reset.state(['!pressed'])
            self.quick_scales['curve'].event_generate('<ButtonRelease-1>')
            self._curve_press_target = None
            return True
        return False

    def _reset_curve(self):
        mode = self.coordinator.snapshot().selected
        if mode in CURVE_MODES:
            self._quick_changed('curve', default_curve(mode))

    def _curve_edited(self, mode):
        # This StringVar is shared by both editors and is the only saved/launch
        # value. The slider mirrors it without rounding existing custom values.
        panel = self.output_panels[mode]
        var = panel.variables['curve']
        state = self.coordinator.snapshot()
        previous = self._accepted_curves[mode]
        if panel._restoring:
            self._accepted_curves[mode] = float(var.get())
        elif self._retire_curve_press(state) or state.selected != mode or self._quick_locked(state):
            var.set(previous)
        else:
            try:
                curve = validate_curve(float(var.get()))
            except ValueError:
                # Allow incomplete text while typing in the stopped editor.
                if state.active == mode:
                    var.set(previous)
                    self._sync_quick()
                else:
                    self.quick_labels['curve'].configure(text='—')
                return
            if state.active == mode and curve != previous:
                try:
                    accepted = self.coordinator.request_curve(mode, state.generation, curve)
                except (ValueError, RuntimeError):
                    accepted = False
                if not accepted:
                    var.set(previous)
                    self.status.set('강도 곡선 변경 요청이 거절되어 이전 값을 유지합니다.')
                    self._sync_quick()
                    return
            self._accepted_curves[mode] = curve
        if mode == state.selected:
            self._sync_quick()

    def _finish_curve_edit(self, mode):
        var = self.output_panels[mode].variables['curve']
        try:
            validate_curve(float(var.get()))
        except ValueError:
            var.set(self._accepted_curves[mode])
            self.status.set('강도 곡선 지수는 0.25~4.0입니다. 이전 값을 유지합니다.')

    def _strength_help(self):
        selected = self.coordinator.snapshot().selected
        if selected == 'apex6pro':
            return ('Gain과 Intensity, 강도 곡선과 그립 보정은 오디오 햅틱에만 적용됩니다. '
                    '혼합을 켜면 게임 기본 진동을 그 뒤에 더합니다. '
                    '혼합 출력을 멈추려면 전체 정지를 누르세요.' if LANGUAGE == 'ko' else
                    'Gain, Intensity, the curve and grip boost affect audio haptics only. '
                    'With mixing enabled, game rumble is added afterwards. '
                    'Use Stop All to end mixed output.')
        if selected == 'ds5bridgelight':
            boost = '켜짐' if self.bridge_panel.gain_boost.get() else '꺼짐'
            return ('Gain은 PC 출력 강도, Intensity는 오디오햅틱 감도입니다. 실행 중에도 조절할 수 있습니다.\n\n'
                    f'Gain 130% 초과 보강 · {boost}\nMix에서 Native 기여도가 0%일 때만 적용됩니다. '
                    'Studio 강도 곡선을 그대로 쓰려면 정지 후 Bridge 출력 설정에서 보강을 끄세요. '
                    '동글 자체 강도는 100%로 유지하세요.')
        return 'Gain은 전체 배율이며 Intensity는 오디오햅틱의 감도입니다. 두 값은 PC 억제와 독립적입니다. 각 출력에 저장되며 현재 실행 중인 모드에서 바로 조절할 수 있습니다.'

    def _quick_changed(self, key, value):
        if not self._integrated_ready:
            return
        state = self.coordinator.snapshot()
        if state.selected == 'ds5light' or self._quick_locked(state) or (
                key == 'curve' and self._retire_curve_press(state)):
            self._sync_quick()
            return
        panel = self.output_panels[state.selected]
        if key == 'curve':
            if state.selected in CURVE_MODES:
                try:
                    curve = validate_curve(float(value) if isinstance(value, str) else value)
                except ValueError:
                    self._sync_quick()
                    return
                panel.variables[key].set(round(round(curve / CURVE_STEP) * CURVE_STEP, 2))
            return
        changed = round(float(value), 2) if key == 'haptics_gain' else round(float(value))
        if state.active == state.selected:
            try:
                intensity = changed if key == 'intensity' else int(panel.variables['intensity'].get())
                gain = changed if key == 'haptics_gain' else float(panel.variables['haptics_gain'].get())
                if not self.coordinator.request_gains(state.selected, state.generation, intensity, gain):
                    return
            except ValueError:
                return
        panel.variables[key].set(str(changed))
        self._sync_quick()

    def _sync_quick(self):
        state = self.coordinator.snapshot()
        self._retire_curve_press(state)
        if state.selected == 'ds5light':
            return
        panel = self.output_panels[state.selected]
        locked = self._quick_locked(state)
        for key, value in self.quick_values.items():
            if key == 'curve':
                if state.selected not in CURVE_MODES:
                    continue
                show(self.curve_reset,state='disabled' if locked else 'normal')
            try:
                current = float(panel.variables[key].get())
                if key == 'curve':
                    validate_curve(current)
            except (ValueError, tk.TclError):
                self.quick_labels[key].configure(text='—')
            else:
                if value.get()!=current:value.set(current)
                if key == 'curve':
                    self.plot.update_curve(current)
                    text = f'{current:.2f}' if current == round(current, 2) else f'{current:.6g}'
                else:
                    text = f'{current * 100 if key == "haptics_gain" else current:.0f}%'
                show(self.quick_labels[key],text=text)
            show(self.quick_scales[key],state='disabled' if locked else 'normal')

    def output_recovery_reason(self):
        """Explicit DS5 recovery may repair retained auxiliary cleanup errors."""
        state = self.coordinator.snapshot()
        if (state.selected != 'ds5light' or external_owner(state)
                or state.phase in ('starting', 'stopping', 'cleanup_failed')
                or self.resources.pending or self._close_requested or self.closing):
            return 'DS5Light를 선택하고 출력 정리를 마친 뒤 연결 복구하세요. 종료 중이면 먼저 종료를 취소하세요.'
        return ''

    def select_output(self, _event=None):
        mode = next(key for key, text in LABELS.items() if text == self.output_choice.get())
        state = self.coordinator.snapshot()
        if mode != state.selected:
            if getattr(self.bridge_panel, 'on_refresh', None):
                self._bridge_auto.reset()
            self.intent_generation += 1  # invalidate pending remap audio resume
            self.device_read_after_stop = False
            self.studio_window.cancel_pending()
            self.bridge_panel.reset_manual_confirmation()
            if (mode == 'ds5bridgelight' and state.owner_mode != mode
                    and getattr(self.bridge_panel, 'on_refresh', None)):
                # Cleanup can defer the scan below. Never display the old
                # selection's approval as current once that barrier retires.
                self.bridge_panel.block_start(bridge_text(
                    '정리가 끝난 뒤 Bridge 출력 설정에서 다시 찾기를 누르세요.',
                    'After cleanup, rescan in Bridge output settings.'))
            self.coordinator.select(mode)
            # The legacy render cache has no output-route key. Refresh its
            # summary and control states when returning to the Studio route.
            self.last_render = None
        self._show_route()
        if getattr(self.bridge_panel, 'on_refresh', None):
            if mode == 'ds5bridgelight':
                self.refresh_bridge()
            elif self.bridge_scan:
                self.bridge_scan.cancelled.set()
        self.schedule_session()

    def show_output_guide(self):
        messagebox.showinfo('어떤 출력을 선택할까요?',
                            f"{LABELS['xinputlight']}\n{XINPUT_BT_GUIDE}\n\n"
                            f"{LABELS['switch_haptics']}\n리니어 모터가 있는 패드에서 좌우 대역별 진동을 사용합니다.\n\n"
                            f"{LABELS['switch_rotary']}\n로터리 모터가 있는 패드에서 양쪽에 같은 진동 강도를 보냅니다.\n"
                            f"{SWITCH_BT_GUIDE}\n\n"
                            'APEX 6 Pro의 전용 동글로 연결했다면 「APEX 6 Pro · 전용 수신기」를 선택하세요.\n'
                            'Studio 동글은 DS5Light, Bridge 동글은 DS5BridgeLight를 선택하세요.',
                            parent=self.root)

    def show_hid_settings(self):
        panel = self.hid_panels.get(self.coordinator.snapshot().selected)
        if panel is not None:
            self.tabs.select(panel)
            panel.refresh.focus_set()

    def show_rumble_diagnostics(self, route):
        if self.rumble_window and self.rumble_window.route != route and (
                self.rumble_window.recording is None or self.rumble_window.saved):
            self.rumble_window.close()
        if self.rumble_window is None:
            from rumble_diagnostic_ui import DiagnosticWindow
            self.rumble_window = DiagnosticWindow(self, route)
        self.rumble_window.win.lift()

    def hid_discovery_pending(self):
        return (self.bridge_scan is not None and self.bridge_scan.thread is not None
                or any(panel.refreshing for panel in self.hid_panels.values()))

    def hid_discovery_error(self):
        if self.bridge_scan is not None and self.bridge_scan.thread is None and self.bridge_scan.cleanup_error:
            return 'Bridge 조회 정리 미완료 · ' + self.bridge_scan.cleanup_error
        for mode, panel in self.hid_panels.items():
            if panel.cleanup_error:
                return f'{LABELS[mode]} 장치 조회 핸들 정리 미완료 · {panel.cleanup_error}'
        return ''

    def _change_bridge_mode(self, companion):
        state = self.coordinator.snapshot()
        if (state.selected != 'ds5bridgelight' or state.owner_mode is not None
                or state.phase not in ('stopped', 'error') or state.cleanup_pending
                or self._quick_locked(state) or self.output_store.error):
            return
        self._bridge_auto.reset()
        self.bridge_panel.change_mode(companion)
        if self.bridge_panel.on_refresh:
            self.refresh_bridge()
        self._render_transport()

    def refresh_bridge(self, selected=None, *, automatic=False):
        state = self.coordinator.snapshot()
        if (state.selected != 'ds5bridgelight' or state.owner_mode == 'ds5bridgelight'
                or state.phase in ('starting', 'stopping', 'cleanup_failed')
                or self.closing or self._close_requested or self.resources.pending or self.resources.error
                or self.hid_discovery_pending() or self.hid_discovery_error() or self.output_store.error):
            return
        if automatic:
            self._bridge_auto.pause()
        else:
            self._bridge_auto.reset()
        self._bridge_automatic = automatic
        saved = self.bridge_panel.begin_scan(selected)
        self._bridge_epoch = self.bridge_panel.scan_epoch
        self._bridge_manual = self.bridge_panel.pending_choice is not None
        if self.bridge_panel.companion:
            targets = None if self._bridge_manual else self.bridge_panel.companion_targets
            job = BridgeDiscovery(companion=True, mode_targets=targets)
        else:
            job = BridgeDiscovery()
        self._bridge_capture = self._bridge_input()
        try:
            job.begin(saved, self._bridge_capture)
        except Exception as exc:
            job.error = str(exc)
            self.bridge_panel.show_scan(job)
            self.output_hint.configure(text=self.bridge_panel.status.get())
            self._render_transport()
            return
        self.bridge_scan = job
        self.output_hint.configure(text='Bridge 장치와 출력 상태 확인 중')
        self._render_transport()

    def _bridge_input(self):
        if self.scope.get() == 'process':
            return None
        return '' if self.source.get() == AUTO else self.source.get()

    def _poll_bridge_scan(self):
        job = self.bridge_scan
        if job is None or job.thread is None or job.thread.is_alive():
            return
        job.thread.join()
        job.thread = None
        if job.cleanup_error:
            job.cancelled.set()
            return  # Keep both owners for explicit Stop/Close retry.
        self.bridge_scan = None
        if self._bridge_epoch != self.bridge_panel.scan_epoch:
            return  # A new selection or restored slot superseded this scan.
        if job.cancelled.is_set() or self._close_requested:
            self.bridge_panel.block_start('조회 취소 · Bridge 출력 설정에서 다시 찾기를 누르세요.')
        elif self.coordinator.snapshot().selected == 'ds5bridgelight':
            if self._bridge_capture != self._bridge_input():
                # load_slot restores the output before applying scope/source.
                self.refresh_bridge()
            else:
                self.bridge_panel.show_scan(job, self._bridge_manual)
                if self.bridge_panel.companion:
                    self._bridge_auto.scanned(job, manual=self._bridge_manual, automatic=self._bridge_automatic)
                if (self.bridge_panel.inspection is not None and self._bridge_failure is not None
                        and self.coordinator.acknowledge_error(self._bridge_failure)):
                    self._bridge_failure = None
        if self.bridge_scan is None and self.coordinator.snapshot().selected == 'ds5bridgelight':
            self.output_hint.configure(text=self.bridge_panel.status.get() +
                                       bridge_text('\nBridge 출력 설정에서 확인하세요. 게임 진동·미러·테스트는 꺼 두세요.',
                                                   '\nCheck Bridge output settings. Disable game rumble, mirrors and tests.'))
        self.last_render = None

    def _poll_bridge_presence(self, state):
        panel = self.bridge_panel
        if (state.selected != 'ds5bridgelight' or not panel.on_refresh or not panel.companion
                or self.closing or self._close_requested or self.output_store.error):
            self._bridge_auto.reset()
            return
        if (state.phase not in ('stopped', 'error') or state.owner_mode is not None
                or state.active is not None or state.cleanup_pending or self.resources.pending
                or self.resources.error or self.bridge_scan is not None
                or self.hid_discovery_pending() or self.hid_discovery_error()):
            self._bridge_auto.pause()
            return
        action = self._bridge_auto.poll()
        if action == 'rescan':
            self.refresh_bridge(automatic=True)
        elif action:
            self._bridge_prompt = None
            panel.set_output_devices([])
            panel.block_start(bridge_text(
                'Bridge 연결 변경 · 새 출력 자동 검색 대기 중입니다. 패드 연결을 확인하세요.',
                'Bridge connection changed. Waiting to scan for the new output. Check the controller.'
            ) if action == 'changed' else bridge_text(
                'Bridge 연결 감지 실패 · 연결을 확인하고 다시 찾기를 누르세요.',
                'Bridge detection failed. Check the connection and rescan.'))
            self.output_hint.configure(text=panel.status.get())
            self._render_transport()
            self.last_render = None

    def refresh_hid_targets(self, mode):
        state = self.coordinator.snapshot()
        if (state.selected != mode or state.owner_mode is not None
                or state.phase in ('starting', 'stopping', 'cleanup_failed') or self._close_requested
                or self.resources.pending or self.resources.error
                or self.hid_discovery_pending() or self.hid_discovery_error()):
            return
        self.hid_panels[mode].begin_refresh()
        self._render_transport()

    def _show_route(self):
        if not self._integrated_ready:
            return
        selected = self.coordinator.snapshot().selected
        route = ROUTES[selected]
        gain_title = '오디오 햅틱 강도 (Gain)' if LANGUAGE == 'ko' else 'Audio haptics gain'
        self.quick_gain_title.configure(text=gain_title if selected == 'apex6pro' else '햅틱 전체 강도 (Gain)')
        # Selection makes settings available before Start. Changing tabs never
        # starts output or discards the independent saved values.
        for mode, panel in self.output_panels.items():
            if selected != mode and self.tabs.select() == str(panel):
                self.tabs.select(self.audio_tab)
            inactive = 'hidden' if mode in HID_MODES else 'disabled'
            self.tabs.tab(panel, state='normal' if selected == mode else inactive)
        if selected in CURVE_MODES:
            self.output_hint.pack_forget()
            self.plot.pack(side='right',padx=(20,0),fill='both')
            self.curve_reset.configure(text=f'기본값 {default_curve(selected):.2f} 복원')
            self.curve_row.pack(before=self.quick_hint, fill='x', pady=(12, 0))
        else:
            self.curve_row.pack_forget()
            self.plot.pack_forget()
            self.output_hint.configure(text='Bridge 출력 설정에서 장치를 확인하세요.\n저장된 대상이 없으면 한 대만 자동 선택합니다.\n게임 진동·미러·테스트는 꺼 두세요.')
            self.output_hint.pack(side='right',padx=(18,0))
        if selected in HID_MODES:
            self.hid_settings_button.pack(anchor='w', pady=(8, 0))
        else:
            self.hid_settings_button.pack_forget()
        if not route.studio_device:
            self.studio_card.grid_remove()
            self.xinput_note.configure(text=route.note)
            self.quick_card.grid(row=0, column=0, columnspan=2, sticky='nsew')
        else:
            self.quick_card.grid_remove()
            self.studio_card.grid()
        self.tabs.tab(self.remap_tab, state='disabled' if self.output_management_reason() else 'normal')
        if self.tabs.select() == str(self.remap_tab) and self.output_management_reason():
            self.tabs.select(self.audio_tab)
        self.layout.route(selected)
        self.route_label.configure(text='게임 소리의 복사본 → 선택한 출력 방식')
        self.last_render = None
        self.render()

    def update_controls(self):
        if not self._integrated_ready:
            return super().update_controls()
        self.controls = Controls(mode=self.mode.get(), bypass=not self.filter_on.get(), strength=self.strength.get()/100,
                                 background=self.bg.get(), transient=self.transient.get(), rear=self.rear.get(),
                                 lfe=self.lfe.get(), center=self.center.get(), limiter=LIMITERS[self.limiter.get()])
        state = self.coordinator.snapshot()
        engine = self.coordinator.ds5_engine
        if engine is not None and state.active == state.selected == 'ds5light':
            engine.request_controls(self.controls)
        self.render()

    def update_common_controls(self):
        super().update_common_controls()
        if self._integrated_ready:
            self._render_transport()

    def _start_or_cancel(self):
        # Bind once. Configuring a Python command on every poll accumulates
        # Tcl commands (and bound methods) until the widget is destroyed.
        if self._close_requested:
            self.cancel_close()
        else:
            self.start(bridge_confirmation=self._bridge_prompt)

    def render_connection(self):
        super().render_connection()
        if not self._integrated_ready:
            return
        state = self.coordinator.snapshot()
        locked = (state.owner_mode is not None or state.phase in ('starting', 'stopping', 'cleanup_failed')
                  or self.resources.pending or bool(self.resources.error) or self._close_requested)
        for key, widget in self.conn_widgets.items():
            if locked or key == 'output' and state.selected != 'ds5light':
                widget.configure(state='disabled')
        self.normal_button.configure(state='disabled' if locked and state.active != state.selected
                                     or external_owner(state) or self._close_requested else 'normal')

    def _render_transport(self):
        state = self.coordinator.snapshot()
        discovery_error = self.hid_discovery_error()
        discovery_pending = self.hid_discovery_pending()
        transition = (state.phase in ('starting', 'stopping', 'cleanup_failed')
                      or self.resources.pending or bool(self.resources.error) or bool(discovery_error))
        bridge = state.selected == 'ds5bridgelight'
        prompt = None
        if self._close_requested and not self.closing:
            show(self.start_button, text='종료 취소', state='normal')
        else:
            disabled = self.closing or transition or self.games_busy or discovery_pending or state.active == state.selected
            switching = state.active and state.active != state.selected
            action = '선택 방식으로 전환' if switching else '시작'
            if bridge and self.bridge_panel.on_refresh:
                if self.bridge_panel.inspection is None or self.bridge_panel.scan_error:
                    disabled = True
                elif not disabled and self.bridge_panel.confirmation_text():
                    prompt = self.bridge_panel.inspection
                    action = (bridge_text('확인 후 전환', 'Confirm & switch') if switching else
                              bridge_text('확인 후 시작', 'Confirm & start'))
            show(self.start_button, text=action, state='disabled' if disabled else 'normal')
        if prompt is not None:
            # Bind a fresh action to this display of the exact scan. Never
            # reuse a button action across a rescan, Stop, or another start.
            if self._bridge_prompt is None or self._bridge_prompt[0] is not prompt:
                self._bridge_prompt = (prompt,)
            show(self.bridge_notice, text=self.bridge_panel.confirmation_text())
            if not self.bridge_notice.winfo_manager():
                self.bridge_notice.grid(row=4, column=0, columnspan=2, sticky='ew', pady=(0, 5))
        else:
            self._bridge_prompt = None
            if self.bridge_notice.winfo_manager():
                self.bridge_notice.grid_remove()
        show(self.stop_button, state='normal', text='정리 재시도' if state.cleanup_pending or self.resources.error or discovery_error else '전체 정지')
        show(self.output_choice, state='disabled' if self._close_requested or state.phase in ('starting', 'stopping') else 'readonly')
        active = LABELS.get(state.active, '없음')
        if state.active == 'ds5bridgelight' and self.bridge_panel.companion:
            active += bridge_text(' · Companion 병용', ' · With Companion')
        phase = tr(BRIDGE_WAITING) if _bridge_waiting(state) else PHASES[state.phase]
        actual = f'활성 출력: {active} · {phase}'
        if state.phase == 'cleanup_failed' and state.owner_mode in HID_MODES:
            actual = f'{LABELS[state.owner_mode]} 정리 미완료 · 원래 패드의 연결을 확인한 뒤 정리 재시도를 누르세요.'
        if state.selected in HID_MODES and state.phase == 'error' and state.error:
            cause = state.error.splitlines()[0]
            if cause in ('HID haptics audio input expired', 'HID haptics input timestamp is invalid or expired',
                         'Switch Bluetooth output cancelled or audio expired', 'APEX grip output cancelled or expired'):
                actual = '출력 정지 · 오디오 입력 기한이 지났습니다. 선택한 게임이나 캡처 장치를 확인한 뒤 다시 시작하세요.'
            else:
                actual = '출력 정지 · '+(cause[:36]+'…' if len(cause)>36 else cause)
        if self.resources.pending:
            actual = 'DS5 보조 출력·장치 작업 종료 중 · 새 출력 대기'
        elif self.xbox.worker.alive:
            actual = f'활성 출력: {active} · DS5 Xbox 호환 경로 실행 중'
        if self.resources.error:
            actual = '활성 출력: 없음 · DS5 보조 출력 정리 미완료'
        elif discovery_error:
            actual = f'활성 출력: {active} · 패드 조회 핸들 정리 미완료'
        elif discovery_pending:
            actual = f'활성 출력: {active} · 패드 조회 작업 중'
        if self.actual.get()!=actual:
            self.actual.set(actual)
        if external_owner(state) or not ROUTES[state.selected].studio_device:
            # The inherited summary refers to the saved Studio destination and
            # DS5 engine only. Neither describes a Bridge/XInput output owner.
            show(self.connection_summary,
                text=f'선택 출력: {LABELS[state.selected]} · 활성 출력: {active}')
        colors = palette(self.badge)
        show(self.badge, text=phase, foreground=colors.accent if state.active else colors.muted)
        locked = external_owner(state) or transition
        curve_live = state.active == state.selected and not self._quick_locked(state)
        self.xinput_panel.set_locked(locked or self._close_requested or discovery_pending,
                                     curve_live=curve_live and state.selected == 'xinputlight')
        if state.owner_mode == 'ds5light':
            self.xinput_panel.curve_spin.configure(state='disabled')
        self.bridge_panel.set_locked(locked or discovery_pending or self._close_requested,
                                     mode_locked=state.owner_mode is not None or bool(self.output_store.error))
        if self.bridge_scan is not None:
            show(self.game, state='disabled')
            show(self.load_button, state='disabled')
        for mode, panel in self.hid_panels.items():
            panel.set_locked(locked or state.owner_mode is not None or self._close_requested or discovery_pending,
                             curve_live=curve_live and state.selected == mode)
        self._sync_quick()
        # Capture/PC values remain live only for the established DS5 engine.
        if locked or state.owner_mode and state.owner_mode != state.selected:
            for widget in self.filter_widgets + self.scope_buttons + [self.channel_choice, self.game, self.refresh_button, self.order_box, self.load_button, self.limiter_box]:
                show(widget, state='disabled')
            self.filter_switch.set_enabled(False)
            for switch in self.mix_switches:switch.set_enabled(False)
        else:
            self.filter_switch.set_enabled(True)
        blocked = bool(self.output_management_reason())
        tab_state='disabled' if blocked else 'normal'
        if str(self.tabs.tab(self.remap_tab,'state'))!=tab_state:
            self.tabs.tab(self.remap_tab,state=tab_state)
        show(self.xbox.button, state='disabled' if blocked else 'normal')
        if blocked:
            p = self.studio_window
            for widget in (p.refresh, p.recover, p.apply, p.choice, p.device, p.intensity_scale, p.intensity_read, p.intensity_apply):
                show(widget, state='disabled')
            for entry in p.extra.values():
                for key in ('scale', 'read', 'apply'):entry[key].configure(state='disabled')
        show(self.studio_window.recover, state='disabled' if self.output_recovery_reason() else 'normal')
        if self.connection and self.connection.winfo_exists():self.render_connection()
        show(self.flow, text=ROUTES[state.selected].flow)
        self.layout.sync(state,blocked)

    def _launch_settings(self, mode, *, bridge_confirmation=None):
        if mode not in ROUTES:
            raise ValueError('Unknown output mode: ' + str(mode))
        if mode == 'ds5bridgelight':
            target = getattr(self.bridge_panel, 'launch_target', None)
            expected_output, manual_raw_confirmed = target(bridge_confirmation) if target is not None else (None, False)
        # An unavailable product adapter rejects on the coordinator/worker only
        # after old ownership is cleaned up. Do not enumerate an input for it.
        coordinator = getattr(self, 'coordinator', None)
        if coordinator is not None and coordinator.unavailable_reason(mode):
            return {}
        self.update_controls()
        pid = self.game_map.get(self.game.get()) if self.scope.get() == 'process' else None
        expected = None
        if self.scope.get() == 'process':
            selected, expected = getattr(self, 'selected_process', (None, None))
            if not pid or selected != pid or expected is None or process_identity(pid) != expected:
                raise ValueError('게임을 실행하고 목록을 새로고침한 뒤 실제 게임 exe를 다시 선택하세요.')
        # Auto is a persistent choice. Recheck on the session worker at Start.
        channels = (CHANNELS.get(self.channel.get()) or self.capture_channels() or 2) if pid else 2
        if mode == 'ds5light':
            if self.destination.get() not in self.outputs or self.scope.get() == 'device' and self.source.get() not in self.inputs:
                raise ValueError('연결 설정에서 입출력 장치를 선택하세요.')
            panel = self.studio_window
            i = panel.device.current()
            return dict(input_name=None if self.source.get() == AUTO else self.source.get(),
                        output_name=None if self.destination.get() == AUTO else self.destination.get(),
                        controls=deepcopy(self.controls), process_pid=pid, process_channels=channels,
                        studio_path=panel.paths[i] if 0 <= i < len(panel.paths) else None, expected_process=expected)
        from xinput_capture import CaptureConfig, process_capture_supported
        from xinput_pipeline import validate_controls
        validate_controls(self.controls)
        common = dict(center=self.controls.center, rear=self.controls.rear, lfe=self.controls.lfe, limiter=self.controls.limiter)
        if pid:
            if not process_capture_supported():
                raise ValueError('게임별 캡처는 Windows에서만 사용할 수 있습니다.')
            capture = CaptureConfig(mode='process', process_pid=pid, expected_process=expected,
                                    process_channels=channels, **common)
        elif mode == 'ds5bridgelight' or mode in HID_MODES:
            # These owners resolve the explicit name/default on their workers.
            # Even enumeration creates and closes PortAudio resources and must
            # not run on Tk while a transition or stop is being coordinated.
            capture = CaptureConfig(**common)
        else:
            name = self.source.get()
            name = None if name == AUTO else name
            # Snapshot the endpoint shown in the UI when available. The capture
            # worker resolves the current name/default and checks its identity.
            matches = [row for row in self.ds if row.get('isLoopbackDevice') and row['name'] == name]
            if len(matches) > 1:
                raise ValueError('선택한 오디오 장치의 이름이 중복됩니다. 입력을 다시 선택하세요.')
            capture = CaptureConfig(device_name=name, expected_device=matches[0] if matches else None, **common)
        if mode in HID_MODES:
            panel = self.hid_panels[mode]
            studio, output_device = panel.settings()
            return dict(capture=capture, controls=deepcopy(self.controls), studio=studio,
                        output_device=output_device, diagnostic_route=mode, **panel.transport_settings(),
                        capture_name=None if pid or self.source.get() == AUTO else self.source.get())
        if mode == 'ds5bridgelight':
            studio, contract = self.bridge_panel.settings()
            companion = getattr(self.bridge_panel, 'companion', False)
            return dict(capture=capture, controls=deepcopy(self.controls), studio=studio,
                        expected_output=expected_output, manual_raw_confirmed=manual_raw_confirmed,
                        companion=companion, companion_confirmed=companion and bridge_confirmation is self.bridge_panel.inspection,
                        bridge_inspection=getattr(self.bridge_panel, 'inspection', None),
                        gain_boost=self.bridge_panel.gain_boost.get(),
                        capture_name=None if pid or self.source.get() == AUTO else self.source.get(),
                        input_timeout=contract['input_timeout_ms'] / 1000,
                        max_packet_frames=contract['max_packet_frames'],
                        poll_interval=contract['step_interval_ms'] / 1000,
                        temporary_settings=False)
        studio, motors, slot = self.xinput_panel.settings()
        return dict(capture=capture, controls=deepcopy(self.controls), studio=studio, motors=motors, slot=slot)

    def start(self, *, bridge_confirmation=None):
        if not self._integrated_ready or self._close_requested or self.closing:
            return
        if self.games_busy:
            self.status.set('게임 목록 조회가 완료된 뒤 시작하세요.')
            return False
        if self.hid_discovery_pending():
            self.status.set('패드 조회가 완료된 뒤 시작하세요.')
            return False
        if self.hid_discovery_error():
            self.status.set(self.hid_discovery_error() + ' · 정리 재시도를 누르세요.')
            return False
        state = self.coordinator.snapshot()
        if state.phase in ('starting', 'stopping', 'cleanup_failed') or self.resources.pending or self.resources.error:
            self.status.set('기존 시작·종료가 완료된 뒤 다시 요청하세요. 정리 실패는 전체 정지로 재시도합니다.')
            return
        if state.active == state.selected:
            return
        bridge = state.selected == 'ds5bridgelight' and self.bridge_panel.on_refresh
        if bridge:
            panel = self.bridge_panel
            if panel.scan_error or panel.inspection is None:
                self.status.set(panel.scan_error or 'Bridge 출력 설정에서 다시 찾기를 누르세요.')
                return False
            if panel.confirmation_text():
                if (bridge_confirmation is None or bridge_confirmation is not self._bridge_prompt
                        or bridge_confirmation[0] is not panel.inspection):
                    self.status.set(panel.confirmation_text())
                    return False
                self._bridge_prompt = None
                bridge_confirmation = panel.inspection
        self.device_read_after_stop = False
        try:
            # Snapshot/validate on Tk thread; adapters do all capture/DSP/I/O.
            settings = (self._launch_settings(state.selected, bridge_confirmation=bridge_confirmation)
                        if bridge else self._launch_settings(state.selected))
            if self.save_session() is False:
                # An explicit switch has failed, so retire the previous owner
                # through the same barrier as target-validation failures. A
                # passive/manual save still leaves the active session alone.
                raise RuntimeError(self.status.get() or '설정 저장 실패')
            self.coordinator.set_start_barrier(False)
            self.resources.begin(stop_xbox=stop_auxiliary_for_transition(state))
            if self.resources.error:
                raise RuntimeError(self.resources.error)
            self._bridge_auto.pause()
            request = None
            detector = self._audio_preview.detector
            if detector is not None and settings:
                if self.scope.get() == 'process' and self.channel.get() == AUTO:
                    request = GameChannelRequest(detector, *self.selected_process)
                elif self.scope.get() == 'device' and state.selected != 'ds5bridgelight' and self.source.get() == AUTO:
                    request = DefaultDeviceRequest(detector)
            accepted = self.coordinator.switch(state.selected, settings, channel_request=request)
            if accepted:
                generation = self.coordinator.snapshot().generation
                self._bridge_launch = generation if bridge else None
                self._apex_mix_launch = generation if settings.get('game_rumble_mix') else None
                self._bridge_failure = None
                self._status_key = None
                self.engine = self.coordinator.ds5_engine
        except Exception as exc:
            self._apex_mix_launch = None
            self.coordinator.set_start_barrier(False, str(exc))
            if bridge:
                self._bridge_launch = self.coordinator.snapshot().generation
            self.status.set('시작/전환 실패: ' + str(exc))
        self.poll_output(schedule=False)
        return locals().get('accepted', False)

    def audio_cleanup_pending(self):
        state = self.coordinator.snapshot()
        return state.owner_mode is not None or state.cleanup_pending or state.phase in ('starting', 'stopping')

    def output_cleanup_pending(self):
        return self.audio_cleanup_pending() or self.resources.pending or bool(self.resources.error)

    def pause_audio_for_remap(self):
        """Internal DS5 audio pause keeps the existing Xbox input lease alive."""
        if self.output_management_reason():
            raise RuntimeError(self.output_management_reason())
        self.intent_generation += 1
        self.studio_window.cancel_pending()
        self.coordinator.stop()
        self.stopping = True
        self._status_key = None
        return False

    def stop(self):
        if not self._integrated_ready:
            return super().stop()
        self.intent_generation += 1
        self.device_read_after_stop = False
        self._bridge_prompt = None
        self._bridge_auto.cancel_pending()
        previous = self.coordinator.snapshot().generation
        self.coordinator.stop()
        stopped = self.coordinator.snapshot()
        if getattr(self, '_apex_mix_launch', None) == previous:
            self._apex_mix_launch = stopped.generation
        if getattr(self, '_bridge_launch', None) == previous:
            self._bridge_launch = stopped.generation
        if getattr(self, '_bridge_failure', None) == previous:
            self._bridge_failure = stopped.generation
        self._retire_curve_press(stopped)
        self.bridge_panel.reset_manual_confirmation()
        job = self.bridge_scan
        if job:
            job.cancelled.set()
            if job.cleanup_error and job.thread is None:
                try:
                    job.begin(None, None, cleanup_only=True)
                except Exception as exc:
                    job.cleanup_error = str(exc)
        if self._close_requested and not self.closing:
            shutdown_phase(self, 'output_stop_requested')
        for panel in self.hid_panels.values():
            if panel.cleanup_error and not panel.refreshing:
                panel.begin_refresh(cleanup_only=True)
        if self.closing and getattr(self, '_desktop_shutdown_ready', False):
            return False
        self.coordinator.set_start_barrier(False)
        if self._close_requested:
            shutdown_phase(self, 'resource_barrier')
        self.resources.begin(stop_xbox=True)
        if self.resources.error:self.coordinator.set_start_barrier(False, self.resources.error)
        self._status_key = None
        self.stopping = True
        self.status.set('전체 정지 · 출력과 장치 작업 종료를 확인합니다.')
        return False

    def poll_output(self, *, schedule=True):
        if schedule:
            self._poll_id = None
        try:
            self._poll_bridge_scan()
            for panel in self.hid_panels.values():
                panel.poll_refresh()
            if self.resources.pending:
                ready, error = self.resources.poll()
                self.coordinator.set_start_barrier(ready, error)
            state = self.coordinator.poll()
            if (self._bridge_launch is not None and state.generation == self._bridge_launch
                    and state.error and state.phase in ('error', 'cleanup_failed', 'stopping', 'stopped')):
                self._bridge_failure, self._bridge_launch = state.generation, None
                self.bridge_panel.block_start(state.error.splitlines()[0] + bridge_text(
                    ' · 다시 찾기로 재확인하세요.', ' · Rescan before starting again.'))
                if state.selected == 'ds5bridgelight':
                    self.output_hint.configure(text=self.bridge_panel.status.get())
            self._poll_bridge_presence(state)
            writing_fault = self.fault_writer.poll(self._close_requested)
            if self.fault_writer.error:
                self.status.set('최근 진동 오류 기록을 저장할 수 없습니다. 저장 폴더를 확인하세요.')
            self.engine = self.coordinator.ds5_engine
            self._poll_audio(state)
            self.stopping = state.phase == 'stopping'
            discovery_error = self.hid_discovery_error()
            key = (state.phase, state.active, state.error, state.message, self.resources.error, self.resources.pending, discovery_error)
            if key != self._status_key:
                message = tr('오디오 입력 대기 · 재생 시 자동 처리') if _bridge_waiting(state) else state.message
                self.status.set(self.resources.error or discovery_error or self._output_error(state) or
                                ('DS5 보조 출력·장치 작업 종료를 확인하고 있습니다.' if self.resources.pending else message))
                self._status_key = key
                self.last_render = None
            self.render()
            self.xinput_log.ui_poll()
            notice = self.xinput_log.save_message()
            if self.xinput_panel.log_status.get() != notice:
                self.xinput_panel.log_status.set(notice)
            if (getattr(self, 'device_read_after_stop', False) and not self._close_requested
                    and not self.output_cleanup_pending() and state.phase in ('stopped', 'error')):
                self.device_read_after_stop = False
                if state.selected == 'ds5light' and self._device_read_intent == self.intent_generation:
                    self.refresh_device()
            if self._close_requested:
                wait = []
                if state.phase not in ('stopped', 'error') or state.owner_mode or state.cleanup_pending:
                    wait.append(f'output={state.owner_mode}/{state.phase}/{state.generation}')
                elif not self._shutdown_output_stopped:
                    self._shutdown_output_stopped = True
                    shutdown_phase(self, 'output_stopped')
                if self.resources.pending or self.resources.error:
                    wait.append('desktop')
                    for name, busy in (('battery', self.battery.busy), ('studio', self.studio_window.busy),
                                       ('remap', self.remap_panel.busy), ('management', self.xbox.busy),
                                       ('xbox', self.xbox.worker.alive), ('recovery', getattr(self, 'recovery_active', False))):
                        if busy:wait.append(name)
                if self.hid_discovery_pending() or discovery_error:
                    wait.append('hid_discovery')
                if writing_fault:
                    wait.append('hid_fault_save')
                if self.xinput_log.saving:
                    wait.append('xinput_fault_save')
                exporter = self.xinput_panel.incident_export
                if exporter.thread is not None and exporter.thread.is_alive():
                    wait.append('xinput_log_export')
                if self._audio_preview.worker is not None:
                    wait.append('audio_format')
                if self.games_worker is not None and self.games_worker.is_alive():
                    wait.append('game_list')
                    self.status.set('전체 정지 요청됨 · 게임 목록 조회 작업의 종료를 기다립니다.')
                if self.rumble_window is not None:
                    if self.rumble_window.cleanup_pending():
                        wait.append(self.rumble_window.shutdown_detail())
                        self.status.set('전체 정지 요청됨 · 진동 진단 작업의 종료를 기다립니다.')
                    elif self.rumble_window.save_error is not None and not wait:
                        shutdown_phase(self, 'diagnostic_save_failed', self.rumble_window.shutdown_detail())
                if wait:
                    shutdown_phase(self, 'waiting', ' '.join(wait))
                    return
                if self._poll_id is not None:self.root.after_cancel(self._poll_id)
                self._poll_id = None
                # The original shutdown still owns its durable remap/HidHide
                # restoration and settings error handling.
                self._desktop_shutdown_ready = True
                App.close(self)
                return
        except Exception as exc:
            self.coordinator.stop()
            self.status.set('통합 상태 갱신 실패 · 출력 정지: ' + str(exc))
        finally:
            if schedule and self._poll_id is None and not self.closing and self.root.winfo_exists():
                self._poll_id = self.root.after(50, self.poll_output)

    def tick(self):
        # Keep existing DS5 diagnostics/recovery; ownership release belongs only
        # to UnifiedSession (App._tick formerly released a finished engine).
        timer=getattr(self,'tick_timer',None)
        if timer:self.root.after_cancel(timer)
        self.tick_timer=None
        try:
            self.xbox.tick()
            if not self._integrated_ready or self.closing:return
            if not self.output_management_reason():
                from task_exclusion import management_busy
                engine = self.coordinator.ds5_engine
                if engine and engine.guard and not self.studio_window.busy and not self.remap_panel.busy and not management_busy(self):
                    from guard_ui_sync import sync
                    observation = (id(engine), engine.guard.revision, engine.guard.connection)
                    if observation != getattr(self, 'guard_observation', None):
                        sync(self.studio_window, engine.guard)
                        self.guard_observation = observation
                from automatic_recovery import tick
                tick(self)
                self.sync_shortcut()
                from battery import battery_text
                panel = self.studio_window
                preferred = self.battery.preferred
                if panel.win.winfo_exists():
                    selected = panel.device.current()
                    if 0 <= selected < len(panel.paths):preferred = panel.paths[selected]
                self.battery.tick(paused=management_busy(self) or self.remap_panel.busy
                                  or self.root.state() == 'iconic' or panel.busy, preferred=preferred)
                if self.root.state() != 'iconic':
                    self.battery_label.configure(text=battery_text(self.battery, __import__('app').LANGUAGE))
                    self.battery_icon.show(self.battery)
                    if self.features.value['shortcut']['enabled']:
                        self.notice.set(tr('음소거 단축키') + ' · ' + tr(self.shortcut.status))
            else:
                # The desktop barrier waits for this owner too. Keep retiring
                # completed reads while new Studio I/O is gated.
                self.battery.drain_completed()
            self.work_indicator.update()
            self.update_common_controls()
        except Exception as exc:
            self.status.set('장치 상태 확인 오류: ' + str(exc))
        finally:
            if not self.closing and self._auto_tasks:
                self.tick_timer=self.root.after(1000, self.tick)

    def sync_shortcut(self):
        if self._integrated_ready and self.output_management_reason():
            self.shortcut.stop_event.set()
            return
        return super().sync_shortcut()

    def prepare_device_read(self):
        if self._integrated_ready and self.output_management_reason():
            self.status.set(self.output_management_reason())
            return False
        return super().prepare_device_read()

    def refresh_device(self):
        if not self._integrated_ready:
            return super().refresh_device()
        reason = self.output_management_reason()
        if reason:
            self.status.set(reason)
            return
        if self.coordinator.ds5_engine is not None:
            self.stop()
            self.device_read_after_stop = True
            self._device_read_intent = self.intent_generation
            return
        return super().refresh_device()

    def save_session(self):
        if super().save_session() is False:
            return False
        if not self._integrated_ready:
            return
        try:
            document = deepcopy(self.output_store.value)
            document['selected_output'] = self.coordinator.snapshot().selected
            # Preserve extension fields not represented by the controls.
            document['xinput'].update(self.xinput_panel.document())
            document['bridge'].update(self.bridge_panel.document())
            document['bridge_companion'] = self.bridge_panel.companion
            if self.bridge_panel.companion_output is not None:
                document['bridge_companion_output'] = deepcopy(self.bridge_panel.companion_output)
            if self.bridge_panel.companion_targets:
                document['bridge_companion_targets'] = deepcopy(self.bridge_panel.companion_targets)
            boost = self.bridge_panel.gain_boost.get()
            if boost != document.get('bridge_gain_boost', True):
                document['bridge_gain_boost'] = boost
            for mode, panel in self.hid_panels.items():
                if mode == 'apex6pro':
                    # The panel omits this field when the user switches mixing off.
                    document[mode].pop('game_rumble_mix', None)
                document[mode].update(panel.document())
            self.output_store.save(document)
        except Exception as exc:
            self.status.set('통합 설정 저장 실패 · 공통 설정 저장 완료 · 기존 출력 설정 보존 · ' + str(exc))
            return False

    def close(self):
        if self.closing:
            return App.close(self)
        if not self._close_requested:
            self._close_requested = True
            self._shutdown_output_stopped = False
            shutdown_phase(self, 'close_requested', 'selected=' + self.coordinator.snapshot().selected)
            self.stop()
            self.xinput_panel.incident_export.cancel()
            self.xbox.cancel_management()
            cancel_recovery = getattr(getattr(self, 'recovery_controller', None), 'closing_requested', None)
            if callable(cancel_recovery):cancel_recovery()
            if self.rumble_window is not None:
                try:self.rumble_window.end('app_closed')
                except Exception as exc:
                    shutdown_phase(self, 'diagnostic_end_failed', type(exc).__name__)
                    self.status.set('진단 종료 요청 실패 · ' + str(exc))
        self.poll_output(schedule=False)

    def cancel_close(self):
        if self.closing:return
        shutdown_phase(self, 'close_cancelled')
        self._close_requested = False
        App._resume_game_lookup(self)
        self._status_key = None
        self.status.set('종료 취소 · 출력은 정지 상태를 유지합니다. 남은 정리를 재시도하거나 DS5 연결 복구하세요.')
        self.render()

    def shutdown_cancelled(self):
        """Return from legacy durable cleanup without reviving a retired lease."""
        shutdown_phase(self, 'close_cancelled')
        self._close_requested = False
        self._desktop_shutdown_ready = False
        self._status_key = None
        if self._poll_id is not None:
            self.root.after_cancel(self._poll_id)
            self._poll_id = None
        if self._auto_tasks:
            self._poll_id = self.root.after(50, self.poll_output)
        else:
            timer = getattr(self, 'tick_timer', None)
            if timer:self.root.after_cancel(timer)
            self.tick_timer = None
        self.render()


def main():
    parser = argparse.ArgumentParser(description='Pad5Light 1.4.7 · Studio / Bridge / XInput')
    parser.add_argument('--settings-dir', type=Path, help='Isolated settings directory')
    parser.add_argument('--self-test', type=Path, metavar='REPORT_JSON')
    parser.add_argument('--gui-smoke', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        from unified_self_test import self_test
        self_test(args.self_test, gui=args.gui_smoke)
        return
    from ui_viewport import enable_dpi_scaling
    enable_dpi_scaling()
    root = tk.Tk()
    locks = []
    try:
        locks.append(InstanceLock())
        locks.append(XInputInstanceLock())
        app = UnifiedApp(root, settings_dir=args.settings_dir)
        app.shutdown_trace = ShutdownTrace()
        def done():
            for lock in reversed(locks):lock.close()
            shutdown_phase(app, 'destroy_enter')
            root.destroy()
            shutdown_phase(app, 'destroy_return')
        app.close_callback = done
        root.protocol('WM_DELETE_WINDOW', app.close)
        root.mainloop()
        shutdown_phase(app, 'mainloop_return')
        app.shutdown_trace.flush_after_mainloop()
    except Exception as exc:
        for lock in reversed(locks):lock.close()
        messagebox.showerror('통합 앱 실행 실패', str(exc), parent=root)
        root.destroy()
        raise


class XInputInstanceLock:
    """Share the legacy XInput mutex as well as the DS5Light mutex."""
    def __init__(self):
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        kernel.CreateMutexW.restype = ctypes.c_void_p
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        self.kernel = kernel
        self.handle = kernel.CreateMutexW(None, False, 'Local\\XInputLight-AudioHaptics-v1')
        exists = ctypes.get_last_error() == 183
        if not self.handle:raise ctypes.WinError(ctypes.get_last_error())
        if exists:
            self.close()
            raise RuntimeError('XInputLight가 이미 실행 중입니다. 기존 앱을 종료하세요.')

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


if __name__ == '__main__':
    main()
