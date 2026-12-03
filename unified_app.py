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

from app import App, AUTO, CHANNELS, LIMITERS, BG, MUTED, ACCENT, tr
from audio import InstanceLock
from core import Controls
from process_list import process_identity
from unified_desktop import DesktopResources
from unified_session import UnifiedSession
from unified_settings import UnifiedSettingsStore, XInputSettingsPanel, BridgeSettingsPanel
from hid_haptics_settings import HidHapticsSettingsPanel
from unified_routes import (HID_MODES, ROUTES, SWITCH_BT_GUIDE, XINPUT_BT_GUIDE,
                            external_owner, stop_auxiliary_for_transition)

LABELS = {key: route.label for key, route in ROUTES.items()}
PHASES = {'stopped': '정지', 'starting': '준비 중', 'running': '실행 중',
          'stopping': '종료 중', 'cleanup_failed': '정리 미완료', 'error': '오류로 정지'}


class UnifiedApp(App):
    app_icon = 'pad5/pad5light.ico'
    def __init__(self, root, *, settings_dir=None, coordinator=None, enumerate_devices=True, auto_tasks=True):
        self._integrated_ready = False
        self._close_requested = False
        self.rumble_window = None
        self._poll_id = None
        self._status_key = None
        self._auto_tasks = auto_tasks
        directory = Path(settings_dir) if settings_dir is not None else Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'DS5Light'
        legacy = None if settings_dir is not None else directory.parent / 'XInputLight' / 'settings.json'
        self.output_store = UnifiedSettingsStore(directory / 'unified_settings.json', legacy)
        self.coordinator = coordinator or UnifiedSession(selected=self.output_store.value['selected_output'])
        # Startup only restores UI. Studio device discovery remains available
        # through the original explicit button, and during a DS5 engine start.
        super().__init__(root, studio_auto_read=False, enumerate_devices=enumerate_devices,
                         auto_tasks=auto_tasks, settings_dir=directory)
        root.title('Pad5Light 1.4.4 Beta · Studio / Bridge / XInput / SwitchLight / APEX 6 Pro')
        # Spinboxes do not inherit TEntry's dark field on the clam theme.
        # Set both sides of the contrast pair, including locked controls.
        style = ttk.Style(root)
        style.configure('TSpinbox', fieldbackground='#18212e', foreground='#eef2f7',
                        background='#293546', arrowcolor='#c5d0df', insertcolor='#eef2f7', padding=(4, 0))
        style.map('TSpinbox', fieldbackground=[('disabled', '#27303c'), ('readonly', '#18212e')],
                  foreground=[('disabled', '#aebacc'), ('readonly', '#eef2f7')])
        self.start_button.pack_forget()
        self.stop_button.pack_forget()
        self.transport = ttk.Frame(root, padding=(10, 4))
        self.transport.pack(side='top', fill='x', before=self.viewport.frame)
        row = ttk.Frame(self.transport)
        row.pack(fill='x')
        ttk.Button(row, text='출력 선택 도움말', command=self.show_output_guide).pack(side='left', padx=(0, 8))
        self.output_choice = ttk.Combobox(row, values=list(LABELS.values()), state='readonly', width=28)
        self.output_choice.set(LABELS[self.coordinator.snapshot().selected])
        self.output_choice.pack(side='left')
        self.output_choice.bind('<<ComboboxSelected>>', self.select_output)
        # Separate the action row so high-DPI text cannot squeeze Stop to 1px.
        actions = ttk.Frame(self.transport)
        actions.pack(fill='x', pady=(5, 0))
        self.start_button = ttk.Button(actions, text='시작', command=self.start, style='Accent.TButton')
        self.start_button.pack(side='right', padx=(5, 0))
        self.stop_button = ttk.Button(actions, text='전체 정지', command=self.stop)
        self.stop_button.pack(side='right', padx=(5, 0))
        self.actual = tk.StringVar(master=root, value='활성 출력 없음 · 정지')
        self.actual_label = ttk.Label(row, textvariable=self.actual)
        self.actual_label.pack(side='left', fill='x', expand=True, padx=(12, 0))
        self.transport_message = tk.StringVar(master=root)
        self.status.trace_add('write', self._transport_message)
        self.transport_status = ttk.Label(actions, textvariable=self.transport_message, style='Muted.TLabel', wraplength=600)
        self.transport_status.pack(side='left', fill='x', expand=True)
        self.transport.bind('<Configure>', self._size_transport)
        self.xinput_panel = XInputSettingsPanel(self.tabs, on_change=self.schedule_session)
        self.xinput_panel.restore(self.output_store.value['xinput'])
        self.tabs.add(self.xinput_panel, text='XInput 출력 설정')
        self.bridge_panel = BridgeSettingsPanel(self.tabs, on_change=self.schedule_session)
        self.bridge_panel.restore(self.output_store.value['bridge'])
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
        self.quick_card = ttk.Frame(self.studio_card.master, padding=15)
        ttk.Label(self.quick_card, text='03   출력 강도', font=('맑은 고딕', 12, 'bold')).pack(anchor='w')
        self.quick_values, self.quick_scales, self.quick_labels = {}, {}, {}
        for key, title, lo, hi in (('haptics_gain', '햅틱 전체 강도 (Gain)', 1, 2),
                                    ('intensity', '오디오햅틱 감도 (Intensity)', 0, 200)):
            ttk.Label(self.quick_card, text=title).pack(anchor='w', pady=(12, 3))
            line = ttk.Frame(self.quick_card); line.pack(fill='x')
            value = self.quick_values[key] = tk.DoubleVar(master=root, value=lo)
            scale = self.quick_scales[key] = ttk.Scale(line, from_=lo, to=hi, variable=value,
                                                      command=lambda v, k=key: self._quick_changed(k, v))
            scale.pack(side='left', fill='x', expand=True)
            label = self.quick_labels[key] = ttk.Label(line, width=7, anchor='e')
            label.pack(side='right', padx=(8, 0))
        ttk.Label(self.quick_card, text='출력별로 보존 · 실행 중 실시간 반영\nPC 억제 강도와 별개입니다.',
                  style='Muted.TLabel').pack(anchor='w', pady=(10, 0))
        self.xinput_note = ttk.Label(self.quick_card, text=ROUTES['xinputlight'].note,
                                    wraplength=390)
        self.xinput_note.pack(anchor='w', pady=(12, 0))
        self.hid_settings_button = ttk.Button(self.quick_card, text='장치 선택 및 출력 설정',
                                              command=self.show_hid_settings)
        self.resources = DesktopResources(self)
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
        state = self.coordinator.snapshot()
        self._status_key = (state.phase, state.active, state.error, state.message, self.resources.error, self.resources.pending, '')
        root.bind('<Escape>', lambda _e: self.stop())
        # Keep a shorter initial window; the existing viewport scrolls the
        # detailed controls while transport/Stop remain fixed above it.
        from ui_viewport import fit
        fit(root, 1120, 900)
        if auto_tasks:
            self._poll_id = root.after(50, self.poll_output)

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
        self.transport_message.set(text[:110] + ('… 아래 상태에 상세 표시' if len(text) > 110 else ''))

    def _size_transport(self, event):
        self.transport_status.configure(wraplength=max(100, event.width - 260))
        self.actual_label.configure(wraplength=max(100, event.width - 390))

    def _quick_changed(self, key, value):
        if not self._integrated_ready:
            return
        state = self.coordinator.snapshot()
        if (state.selected == 'ds5light' or state.owner_mode not in (None, state.selected)
                or state.phase in ('starting', 'stopping', 'cleanup_failed')
                or self.resources.pending or self.resources.error or self._close_requested):
            return
        panel = self.output_panels[state.selected]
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
        if state.selected == 'ds5light':
            return
        panel = self.output_panels[state.selected]
        locked = (state.owner_mode not in (None, state.selected) or state.phase in ('starting', 'stopping', 'cleanup_failed')
                  or self.resources.pending or bool(self.resources.error) or self._close_requested)
        for key, value in self.quick_values.items():
            try:
                current = float(panel.variables[key].get())
            except (ValueError, tk.TclError):
                self.quick_labels[key].configure(text='—')
            else:
                value.set(current)
                self.quick_labels[key].configure(text=f'{current * 100 if key == "haptics_gain" else current:.0f}%')
            self.quick_scales[key].configure(state='disabled' if locked else 'normal')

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
        if mode != self.coordinator.snapshot().selected:
            self.intent_generation += 1  # invalidate pending remap audio resume
            self.device_read_after_stop = False
            self.studio_window.cancel_pending()
            self.bridge_panel.reset_manual_confirmation()
            self.coordinator.select(mode)
            # The legacy render cache has no output-route key. Refresh its
            # summary and control states when returning to the Studio route.
            self.last_render = None
        self._show_route()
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
        return any(panel.refreshing for panel in self.hid_panels.values())

    def hid_discovery_error(self):
        for mode, panel in self.hid_panels.items():
            if panel.cleanup_error:
                return f'{LABELS[mode]} 장치 조회 핸들 정리 미완료 · {panel.cleanup_error}'
        return ''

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
        route = ROUTES[self.coordinator.snapshot().selected]
        selected = self.coordinator.snapshot().selected
        # Selection makes settings available before Start. Changing tabs never
        # starts output or discards the independent saved values.
        for mode, panel in self.output_panels.items():
            if selected != mode and self.tabs.select() == str(panel):
                self.tabs.select(self.audio_tab)
            inactive = 'hidden' if mode in HID_MODES else 'disabled'
            self.tabs.tab(panel, state='normal' if selected == mode else inactive)
        if selected in HID_MODES:
            self.hid_settings_button.pack(anchor='w', pady=(8, 0))
        else:
            self.hid_settings_button.pack_forget()
        if not route.studio_device:
            self.studio_card.grid_remove()
            self.xinput_note.configure(text=route.note)
            self.quick_card.grid(row=0, column=1, rowspan=2, sticky='nsew', padx=(5, 0))
        else:
            self.quick_card.grid_remove()
            self.studio_card.grid()
        self.tabs.tab(self.remap_tab, state='disabled' if self.output_management_reason() else 'normal')
        if self.tabs.select() == str(self.remap_tab) and self.output_management_reason():
            self.tabs.select(self.audio_tab)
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

    def render(self):
        super().render()
        if self._integrated_ready:
            self._render_transport()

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
        self.start_button.configure(text='선택 방식으로 전환' if state.active and state.active != state.selected else '시작',
                                    command=self.start,
                                    state='disabled' if self._close_requested or transition or self.games_busy or discovery_pending or state.active == state.selected else 'normal')
        if self._close_requested and not self.closing:
            self.start_button.configure(text='종료 취소', command=self.cancel_close, state='normal')
        self.stop_button.configure(state='normal', text='정리 재시도' if state.cleanup_pending or self.resources.error or discovery_error else '전체 정지')
        self.output_choice.configure(state='disabled' if self._close_requested or state.phase in ('starting', 'stopping') else 'readonly')
        active = LABELS.get(state.active, '없음')
        self.actual.set(f'활성 출력: {active} · {PHASES[state.phase]}')
        if state.selected in HID_MODES and state.phase == 'error' and state.error:
            cause = state.error.splitlines()[0]
            if cause in ('HID haptics audio input expired', 'HID haptics input timestamp is invalid or expired',
                         'Switch Bluetooth output cancelled or audio expired', 'APEX grip output cancelled or expired'):
                self.actual.set('출력 정지 · 오디오 입력 기한이 지났습니다. 선택한 게임이나 캡처 장치를 확인한 뒤 다시 시작하세요.')
            else:
                self.actual.set(f'출력 정지 · {cause}')
        if self.resources.pending:
            self.actual.set('DS5 보조 출력·장치 작업 종료 중 · 새 출력 대기')
        elif self.xbox.worker.alive:
            self.actual.set(f'활성 출력: {active} · DS5 Xbox 호환 경로 실행 중')
        if self.resources.error:
            self.actual.set('활성 출력: 없음 · DS5 보조 출력 정리 미완료')
        elif discovery_error:
            self.actual.set('활성 출력: 없음 · 패드 조회 핸들 정리 미완료')
        elif discovery_pending:
            self.actual.set('활성 출력: 없음 · 패드 조회 작업 중')
        if external_owner(state) or not ROUTES[state.selected].studio_device:
            # The inherited summary refers to the saved Studio destination and
            # DS5 engine only. Neither describes a Bridge/XInput output owner.
            self.connection_summary.configure(
                text=f'선택 출력: {LABELS[state.selected]} · 활성 출력: {active}')
        self.badge.configure(text=PHASES[state.phase], fg=ACCENT if state.active else MUTED)
        locked = external_owner(state) or transition
        self.xinput_panel.set_locked(locked)
        self.bridge_panel.set_locked(locked)
        for panel in self.hid_panels.values():
            panel.set_locked(locked or state.owner_mode is not None or self._close_requested or discovery_pending)
        self._sync_quick()
        # Capture/PC values remain live only for the established DS5 engine.
        if locked or state.owner_mode and state.owner_mode != state.selected:
            for widget in self.filter_widgets + self.scope_buttons + [self.channel_choice, self.game, self.refresh_button, self.order_box, self.load_button, self.limiter_box]:
                widget.configure(state='disabled')
            self.filter_switch.set_enabled(False)
            for switch in self.mix_switches:switch.set_enabled(False)
        else:
            self.filter_switch.set_enabled(True)
        blocked = bool(self.output_management_reason())
        self.tabs.tab(self.remap_tab, state='disabled' if blocked else 'normal')
        self.xbox.button.configure(state='disabled' if blocked else 'normal')
        if blocked:
            p = self.studio_window
            for widget in (p.refresh, p.recover, p.apply, p.choice, p.device, p.intensity_scale, p.intensity_read, p.intensity_apply):
                widget.configure(state='disabled')
            for entry in p.extra.values():
                for key in ('scale', 'read', 'apply'):entry[key].configure(state='disabled')
        self.studio_window.recover.configure(state='disabled' if self.output_recovery_reason() else 'normal')
        if self.connection and self.connection.winfo_exists():self.render_connection()
        self.flow.configure(text=ROUTES[state.selected].flow)

    def _launch_settings(self, mode):
        if mode not in ROUTES:
            raise ValueError('Unknown output mode: ' + str(mode))
        if mode == 'ds5bridgelight':
            target = getattr(self.bridge_panel, 'launch_target', None)
            expected_output, manual_raw_confirmed = target() if target is not None else (None, False)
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
        if mode == 'ds5light':
            if self.destination.get() not in self.outputs or self.scope.get() == 'device' and self.source.get() not in self.inputs:
                raise ValueError('연결 설정에서 입출력 장치를 선택하세요.')
            panel = self.studio_window
            i = panel.device.current()
            return dict(input_name=None if self.source.get() == AUTO else self.source.get(),
                        output_name=None if self.destination.get() == AUTO else self.destination.get(),
                        controls=deepcopy(self.controls), process_pid=pid, process_channels=CHANNELS[self.channel.get()],
                        studio_path=panel.paths[i] if 0 <= i < len(panel.paths) else None, expected_process=expected)
        from xinput_capture import CaptureConfig, list_loopback_devices, process_capture_supported
        from xinput_pipeline import validate_controls
        validate_controls(self.controls)
        common = dict(center=self.controls.center, rear=self.controls.rear, lfe=self.controls.lfe, limiter=self.controls.limiter)
        if pid:
            if not process_capture_supported():
                raise ValueError('게임별 캡처는 Windows에서만 사용할 수 있습니다.')
            capture = CaptureConfig(mode='process', process_pid=pid, expected_process=expected,
                                    process_channels=CHANNELS[self.channel.get()], **common)
        elif mode == 'ds5bridgelight' or mode in HID_MODES:
            # These owners resolve the explicit name/default on their workers.
            # Even enumeration creates and closes PortAudio resources and must
            # not run on Tk while a transition or stop is being coordinated.
            capture = CaptureConfig(**common)
        else:
            rows = list_loopback_devices()
            matches = [row for row in rows if row.get('is_default')] if self.source.get() == AUTO else [row for row in rows if row['name'] == self.source.get()]
            if len(matches) != 1:
                raise ValueError('선택한 오디오 장치가 없거나 이름이 중복됩니다. 입력을 다시 선택하세요.')
            capture = CaptureConfig(device_index=int(matches[0]['index']), expected_device=matches[0], **common)
        if mode in HID_MODES:
            panel = self.hid_panels[mode]
            studio, output_device = panel.settings()
            return dict(capture=capture, controls=deepcopy(self.controls), studio=studio,
                        output_device=output_device, diagnostic_route=mode, **panel.transport_settings(),
                        capture_name=None if pid or self.source.get() == AUTO else self.source.get())
        if mode == 'ds5bridgelight':
            studio, contract = self.bridge_panel.settings()
            return dict(capture=capture, controls=deepcopy(self.controls), studio=studio,
                        expected_output=expected_output, manual_raw_confirmed=manual_raw_confirmed,
                        capture_name=None if pid or self.source.get() == AUTO else self.source.get(),
                        input_timeout=contract['input_timeout_ms'] / 1000,
                        max_packet_frames=contract['max_packet_frames'],
                        poll_interval=contract['step_interval_ms'] / 1000,
                        temporary_settings=False)
        studio, motors, slot = self.xinput_panel.settings()
        return dict(capture=capture, controls=deepcopy(self.controls), studio=studio, motors=motors, slot=slot)

    def start(self):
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
        self.device_read_after_stop = False
        try:
            # Snapshot/validate on Tk thread; adapters do all capture/DSP/I/O.
            settings = self._launch_settings(state.selected)
            if self.save_session() is False:
                # An explicit switch has failed, so retire the previous owner
                # through the same barrier as target-validation failures. A
                # passive/manual save still leaves the active session alone.
                raise RuntimeError(self.status.get() or '설정 저장 실패')
            self.coordinator.set_start_barrier(False)
            self.resources.begin(stop_xbox=stop_auxiliary_for_transition(state))
            if self.resources.error:
                raise RuntimeError(self.resources.error)
            accepted = self.coordinator.switch(state.selected, settings)
            if accepted:
                self._status_key = None
                self.engine = self.coordinator.ds5_engine
        except Exception as exc:
            self.coordinator.set_start_barrier(False, str(exc))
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
        self.coordinator.stop()
        for panel in self.hid_panels.values():
            if panel.cleanup_error and not panel.refreshing:
                panel.begin_refresh(cleanup_only=True)
        if self.closing and getattr(self, '_desktop_shutdown_ready', False):
            return False
        self.coordinator.set_start_barrier(False)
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
            for panel in self.hid_panels.values():
                panel.poll_refresh()
            if self.resources.pending:
                ready, error = self.resources.poll()
                self.coordinator.set_start_barrier(ready, error)
            state = self.coordinator.poll()
            from rumble_diagnostics import flush_faults
            try:
                flush_faults(self.output_store.path.parent)
            except OSError:
                self.status.set('최근 진동 오류 기록을 저장할 수 없습니다. 저장 폴더를 확인하세요.')
            self.engine = self.coordinator.ds5_engine
            self.stopping = state.phase == 'stopping'
            discovery_error = self.hid_discovery_error()
            key = (state.phase, state.active, state.error, state.message, self.resources.error, self.resources.pending, discovery_error)
            if key != self._status_key:
                self.status.set(self.resources.error or discovery_error or state.error or ('DS5 보조 출력·장치 작업 종료를 확인하고 있습니다.' if self.resources.pending else state.message))
                self._status_key = key
                self.last_render = None
            self.render()
            if (getattr(self, 'device_read_after_stop', False) and not self._close_requested
                    and not self.output_cleanup_pending() and state.phase in ('stopped', 'error')):
                self.device_read_after_stop = False
                if state.selected == 'ds5light' and self._device_read_intent == self.intent_generation:
                    self.refresh_device()
            if self._close_requested and not self.hid_discovery_pending() and not discovery_error and not self.resources.pending and not self.resources.error and state.phase in ('stopped', 'error') and not state.cleanup_pending:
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
            document['xinput'] = self.xinput_panel.document()
            document['bridge'] = self.bridge_panel.document()
            for mode, panel in self.hid_panels.items():
                document[mode] = panel.document()
            self.output_store.save(document)
        except Exception as exc:
            self.status.set('통합 설정 저장 실패 · 기존 파일 보존: ' + str(exc))
            return False

    def close(self):
        if self.closing:
            return App.close(self)
        if not self._close_requested:
            self._close_requested = True
            if self.rumble_window is not None:
                self.rumble_window.end('app_closed')
            cancel_recovery = getattr(getattr(self, 'recovery_controller', None), 'closing_requested', None)
            if callable(cancel_recovery):cancel_recovery()
            self.stop()
        self.poll_output(schedule=False)

    def cancel_close(self):
        if self.closing:return
        self._close_requested = False
        self._status_key = None
        self.status.set('종료 취소 · 출력은 정지 상태를 유지합니다. 남은 정리를 재시도하거나 DS5 연결 복구하세요.')
        self.render()

    def shutdown_cancelled(self):
        """Return from legacy durable cleanup without reviving a retired lease."""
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
    parser = argparse.ArgumentParser(description='Pad5Light 1.4.4 Beta · Studio / Bridge / XInput')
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
        def done():
            for lock in reversed(locks):lock.close()
            root.destroy()
        app.close_callback = done
        root.protocol('WM_DELETE_WINDOW', app.close)
        root.mainloop()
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
