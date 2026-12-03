"""Output-specific settings for the DS5Light-based unified application.

The existing DS5Light session/preset files own common audio controls. Importing
the older XInput launcher never overwrites those controls or starts a device.
"""
from copy import deepcopy
from dataclasses import asdict
import json
import math
import os
from pathlib import Path
from types import SimpleNamespace
import tkinter as tk
from tkinter import ttk

from driver_state import atomic_json
from unified_routes import HID_MODES, ROUTES, SWITCH_MOTORS
from xinput_app import App as LegacyXInputUI
from xinput_pipeline import StudioSettings, MotorSettings, MOTOR_CURVE_REVISION, migrate_motor_curve


MODES = {'Mix': 1, 'Replace': 2, 'Native only': 0}
INTEGER_STUDIO = ('cutoff', 'slope', 'smooth', 'xover', 'low_gain', 'high_gain',
                  'gate', 'intensity', 'native_level', 'aa_mode')


def default_xinput():
    return {'studio': asdict(StudioSettings()), 'motors': asdict(MotorSettings()), 'slot': 0}


def default_bridge():
    # Retained experiment contracts from the capture benchmark, not device tuning.
    return {'studio': asdict(StudioSettings()), 'input_timeout_ms': 250,
            'max_packet_frames': 4800, 'step_interval_ms': 5, 'output_device': None}


def default_hid(mode):
    value = {'studio': asdict(StudioSettings()), 'output_device': None}
    if mode == 'apex6pro':
        from apex_haptics import DEFAULT_GRIP_BOOST
        value['grip_boost'] = DEFAULT_GRIP_BOOST
    return value


def validate_hid(mode, value):
    if mode not in HID_MODES or not isinstance(value, dict) or not isinstance(value.get('studio'), dict):
        raise ValueError('Invalid HID output settings')
    studio = StudioSettings(**value['studio'])
    if mode == 'apex6pro':
        from apex_haptics import DEFAULT_GRIP_BOOST, validate_grip_boost
        validate_grip_boost(value.get('grip_boost', DEFAULT_GRIP_BOOST))
    selected = value.get('output_device')
    if selected is None:
        return studio, None
    if mode in SWITCH_MOTORS:
        from switch_haptics import validate_target
    else:
        from apex_haptics import validate_target
    return studio, validate_target(selected)


def default_document():
    return {'version': 2, 'motor_curve_revision': MOTOR_CURVE_REVISION,
            'selected_output': 'ds5light', 'xinput': default_xinput(),
            'bridge': default_bridge(), **{mode: default_hid(mode) for mode in HID_MODES},
            'legacy_xinput': None, 'legacy_unified': None}


def validate_xinput(value):
    if not isinstance(value, dict):
        raise ValueError('XInput settings must be an object')
    if type(value.get('slot')) is not int or value['slot'] not in range(4):
        raise ValueError('XInput slot must be an integer in 0..3')
    if not isinstance(value.get('studio'), dict) or not isinstance(value.get('motors'), dict):
        raise ValueError('Studio and motor settings must be objects')
    studio = StudioSettings(**value['studio'])
    motors = MotorSettings(**value['motors'])
    return studio, motors, value['slot']


def validate_bridge(value):
    if not isinstance(value, dict) or not isinstance(value.get('studio'), dict):
        raise ValueError('Bridge settings and Studio processing must be objects')
    studio = StudioSettings(**value['studio'])
    for key in ('input_timeout_ms', 'step_interval_ms'):
        number = value.get(key)
        if (isinstance(number, bool) or not isinstance(number, (int, float))
                or not math.isfinite(number) or number <= 0):
            raise ValueError(f'Bridge {key} must be finite and positive')
    if type(value.get('max_packet_frames')) is not int or value['max_packet_frames'] <= 0:
        raise ValueError('Bridge max_packet_frames must be a positive integer')
    if value['step_interval_ms'] >= value['input_timeout_ms']:
        raise ValueError('Bridge step interval must be shorter than the input timeout')
    validate_bridge_output(value.get('output_device'))
    contract = {key: value[key] for key in ('input_timeout_ms', 'max_packet_frames', 'step_interval_ms')}
    return studio, contract


def validate_bridge_output(value):
    """A saved explicit render selection, never an automatic device choice."""
    if value is None:
        return None
    from bridge_audio_transport import validate_render_selection
    checked = validate_render_selection(value)
    # PortAudio indices are transient and must never become saved identities.
    return {key: checked[key] for key in ('endpoint_id', 'container_id', 'name',
            'mix_channels', 'mix_rate', 'channel_mask', 'maxOutputChannels')}


def validate_document(value):
    if (not isinstance(value, dict) or type(value.get('version')) is not int
            or value['version'] not in (1, 2)):
        raise ValueError('Unsupported unified settings version')
    allowed = ('ds5light', 'xinputlight') if value['version'] == 1 else ROUTES
    if value.get('selected_output') not in allowed:
        raise ValueError('Unknown output selection')
    validate_xinput(value.get('xinput'))
    legacy = value.get('legacy_xinput')
    if legacy is not None and not isinstance(legacy, dict):
        raise ValueError('Legacy settings record must be an object')
    # Reject NaN/infinity even inside preserved, currently unused metadata.
    json.dumps(value, allow_nan=False)
    result = deepcopy(value)
    migrate_motor_curve(value, result['xinput']['motors'])
    result.setdefault('motor_curve_revision', MOTOR_CURVE_REVISION)
    if value['version'] == 1:
        # Keep all old fields, including unknown extension fields, in a record.
        # Loading is read-only; the store preserves exact bytes before saving v2.
        result.update(version=2, bridge=default_bridge(), legacy_unified=deepcopy(value))
    else:
        validate_bridge(value.get('bridge'))
        # Schema 2 files from the offline-only build have no output selection.
        # Restore safely in memory; opening settings never discovers/starts I/O.
        result['bridge'].setdefault('output_device', None)
        if value.get('legacy_unified') is not None and not isinstance(value['legacy_unified'], dict):
            raise ValueError('Legacy unified settings record must be an object')
    if value['version'] == 2 and 'switch_haptics' in result and 'switch_rotary' not in result:
        shared = result['switch_haptics']
        validate_hid('switch_haptics', shared)
        motor = shared.pop('motor_mode', 'linear')
        if motor not in SWITCH_MOTORS.values():
            raise ValueError('Unknown Switch motor mode')
        result['switch_rotary'] = deepcopy(shared)
        if result['selected_output'] == 'switch_haptics' and motor == 'rotary':
            result['selected_output'] = 'switch_rotary'
    for mode in HID_MODES:
        if value['version'] == 1 or mode not in result:
            result[mode] = default_hid(mode)
        else:
            _, selected = validate_hid(mode, result[mode])
            result[mode]['output_device'] = selected
            if mode == 'apex6pro' and 'grip_boost' not in result[mode]:
                result[mode]['grip_boost'] = default_hid(mode)['grip_boost']
    return result


def _integer(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError('Expected an integer or integer text')
    return int(value)


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError('Expected a number or numeric text')
    return float(value)


def migrate_legacy_xinput(document):
    """Validate/import only output-specific fields; retain every legacy value."""
    if (not isinstance(document, dict) or type(document.get('version')) is not int
            or document['version'] != 1 or not isinstance(document.get('values'), dict)):
        raise ValueError('Unsupported legacy XInput settings')
    json.dumps(document, allow_nan=False)
    values = document['values']
    studio = asdict(StudioSettings())
    motors = asdict(MotorSettings())
    for key in INTEGER_STUDIO:
        if key in values:
            studio[key] = _integer(values[key])
    if 'mode' in values:
        if values['mode'] not in MODES:
            raise ValueError('Unknown legacy Studio mode')
        studio['mode'] = MODES[values['mode']]
    if 'haptics_gain' in values:
        studio['haptics_gain'] = _number(values['haptics_gain'])
    if 'native_filter' in values:
        if type(values['native_filter']) is not bool:
            raise ValueError('Legacy native_filter must be boolean')
        studio['native_filter'] = values['native_filter']
    for key in motors:
        legacy_key = 'motor_' + key if key in ('low_gain', 'high_gain') else key
        if legacy_key in values:
            motors[key] = _number(values[legacy_key])
    migrate_motor_curve(document, motors)
    result = default_document()
    result['xinput'] = {'studio': studio, 'motors': motors,
                        'slot': _integer(values.get('slot', 0))}
    result['legacy_xinput'] = deepcopy(document)
    return validate_document(result)


class UnifiedSettingsStore:
    """Atomic explicit saves; corrupt current files are never overwritten."""
    def __init__(self, path, legacy_xinput_path=None):
        self.path = Path(path)
        self.error = None
        self.migration_error = None
        self.migrated = False
        self._migration_original = None
        self._curve_revision_pending = False
        self.backup_path = self.path.with_name(self.path.stem + '.v1.backup.json')
        self.value = default_document()
        try:
            if self.path.exists():
                original = self.path.read_bytes()
                document = json.loads(original.decode('utf-8'))
                self.value = validate_document(document)
                self._curve_revision_pending = 'motor_curve_revision' not in document
                if document['version'] == 1:
                    self._migration_original = original
                    self.migrated = True
                return
        except Exception as exc:
            # Metadata lookup can fail before read_text (ACL/unavailable drive).
            # Preserve the current path and report through the same UI boundary.
            self.error = str(exc)
            return
        if legacy_xinput_path is not None:
            try:
                if Path(legacy_xinput_path).exists():
                    self.value = migrate_legacy_xinput(json.loads(Path(legacy_xinput_path).read_text(encoding='utf-8')))
                    self.migrated = True
            except Exception as exc:
                self.migration_error = str(exc)

    def save(self, value):
        if self.error:
            raise ValueError('Unreadable unified settings preserved: ' + self.error)
        validated = validate_document(value)
        if self._migration_original is not None:
            # An old app/user may have restored the file while this GUI was open.
            # Do not replace those bytes with a stale migration snapshot.
            if self.path.read_bytes() != self._migration_original:
                raise ValueError('Unified v1 source changed since load; reopen before saving')
            if self.backup_path.exists():
                if self.backup_path.read_bytes() != self._migration_original:
                    raise ValueError('Existing unified v1 backup differs; original preserved')
            else:
                # Exclusive creation preserves a pre-existing original even if
                # another app makes a backup at the same time.
                with self.backup_path.open('xb') as backup:
                    backup.write(self._migration_original)
                    backup.flush()
                    os.fsync(backup.fileno())
        if (self._migration_original is None and not self._curve_revision_pending
                and self.path.exists() and validated == self.value):
            return
        atomic_json(self.path, validated, allow_nan=False)
        self.value = validated
        self._curve_revision_pending = False
        self._migration_original = None


def _build_studio_controls(panel, area):
    """One widget definition, with independent variables for each output."""
    s = StudioSettings()
    panel.choice(area, 0, 'Studio 처리 모드', 'mode', tuple(MODES), 'Mix')
    for row, (label, key, lo, hi, step) in enumerate((
        ('저역통과 (Hz)', 'cutoff', 20, 400, 1), ('Envelope smoothing', 'smooth', 0, 100, 1),
        ('대역 분리 (0=OFF)', 'xover', 0, 200, 1), ('낮은 대역 기여도 (%)', 'low_gain', 0, 100, 1),
        ('높은 대역 기여도 (%)', 'high_gain', 0, 100, 1), ('Gate', 'gate', 0, 100, 1),
        ('Intensity', 'intensity', 0, 200, 1), ('Haptics gain', 'haptics_gain', 1, 2, .1),
        ('Mix Native 기여도 (%)', 'native_level', 0, 100, 1)), 1):
        panel.number(area, row, label, key, lo, hi, getattr(s, key), step)
    panel.choice(area, 10, '기울기 (dB/oct)', 'slope', ('6', '12', '24'), '24')
    panel.choice(area, 11, 'AA (1=끔 / 2=약 / 3=강)', 'aa_mode', ('1', '2', '3'), '2')
    panel.check(area, 12, 'Mix Native 저역통과', 'native_filter', True)
    importer = ttk.Button(area, text='Studio 프로필의 오디오 설정 가져오기…', command=panel.import_profile)
    importer.grid(row=13, column=0, columnspan=2, sticky='w', pady=5)
    panel.editable.append((importer, 'normal'))
    panel.studio_reset = ttk.Button(area, text='Audio Haptics 기본값 복원',
                                   command=lambda: _reset_studio(panel))
    panel.studio_reset.grid(row=14, column=0, columnspan=2, sticky='w')
    panel.editable.append((panel.studio_reset, 'normal'))


def _studio_settings(panel):
    value = lambda key: panel.variables[key].get()
    if value('mode') not in MODES:
        raise ValueError('Studio 처리 모드를 선택하세요')
    return StudioSettings(**{key: _integer(value(key)) for key in INTEGER_STUDIO},
                          mode=MODES[value('mode')], haptics_gain=_number(value('haptics_gain')),
                          native_filter=value('native_filter'))


def _restore_studio(panel, studio):
    for key, value in asdict(studio).items():
        panel.variables[key].set(next(name for name, mode in MODES.items() if mode == value) if key == 'mode' else value)


def _reset_studio(panel):
    if panel.closing or panel.engine.busy:
        return
    panel._restoring = True
    try:
        _restore_studio(panel, StudioSettings())
    finally:
        panel._restoring = False
    panel._changed()
    panel.status.set('이 출력의 Studio 오디오햅틱 설정을 Audio Haptics 프리셋 기본값으로 복원했습니다.')


class XInputSettingsPanel(ttk.Frame):
    """Embedded output controls using the existing XInput widget/profile helpers."""
    number = LegacyXInputUI.number
    choice = LegacyXInputUI.choice
    check = LegacyXInputUI.check
    import_profile = LegacyXInputUI.import_profile

    def __init__(self, parent, *, on_change=None):
        super().__init__(parent, padding=10)
        self.root = self.winfo_toplevel()
        self.variables = {}
        self.editable = []
        self.engine = SimpleNamespace(busy=False)
        self.closing = False
        self._on_change = on_change
        self._restoring = False
        self.status = tk.StringVar(master=self, value='XInput 출력 설정 · 시작할 때 적용됩니다.')
        ttk.Button(self, text='이상 진동 로그 저장…',
                   command=lambda: LegacyXInputUI.export_incident(self)).pack(anchor='w')
        ttk.Label(self, text='XInputLight 출력', font=('맑은 고딕', 13, 'bold')).pack(anchor='w')
        ttk.Label(self, text='캡처·채널·PC 억제는 오디오햅틱 탭의 공통 설정을 사용합니다.\n'
                  'Studio 동글 없이 PC에서 Studio 유래 DSP와 파형을 처리합니다.',
                  wraplength=730).pack(anchor='w', pady=(5, 8))
        columns = ttk.Frame(self)
        columns.pack(fill='both', expand=True)
        columns.columnconfigure(0, weight=1)
        columns.columnconfigure(1, weight=1)
        studio_area = ttk.Frame(columns, padding=(0, 0, 12, 0))
        studio_area.grid(row=0, column=0, sticky='nsew')
        motor_area = ttk.Frame(columns)
        motor_area.grid(row=0, column=1, sticky='nsew')
        for area in (studio_area, motor_area):
            area.columnconfigure(1, weight=1)
        _build_studio_controls(self, studio_area)
        self.choice(motor_area, 0, 'XInput 슬롯', 'slot', ('0', '1', '2', '3'), '0')
        m = MotorSettings()
        for row, (label, key, lo, hi, step) in enumerate((
            ('전체 출력 (0~1)', 'master', 0, 1, .05), ('저주파 모터 배율', 'motor_low_gain', 0, 2, .1),
            ('고주파 모터 배율', 'motor_high_gain', 0, 2, .1), ('강도 곡선 지수', 'curve', .25, 4, .05),
            ('에너지 평활 (ms)', 'energy_ms', 5, 100, 1), ('출력 갱신 (ms)', 'update_ms', 5, 50, 1),
            ('입력 만료 (ms)', 'stale_ms', 50, 1000, 10)), 1):
            self.number(motor_area, row, label, key, lo, hi, getattr(m, key.replace('motor_', '')), step)
        ttk.Label(motor_area, text='모터 변환은 실험 정책이며 실기·체감은 미검증입니다.\n'
                  '두 모터는 오디오 좌우가 아닙니다.\n\n'
                  '게임 기본 진동 입력·혼합과 Flydigi 트리거 출력은\n'
                  '실제 장치 경로가 미구현이므로 여기서 활성화할 수 없습니다.\n'
                  '선행 오프라인 계약·모의 검증은 보존합니다.\n\n'
                  'Native는 처리 PCM 복제이며 게임 진동 입력이 아닙니다.\n'
                  'Space Station을 자동 종료하거나 제어권을 가져오지 않습니다.',
                  wraplength=390, justify='left').grid(row=8, column=0, columnspan=2, sticky='w', pady=10)
        ttk.Label(self, textvariable=self.status, wraplength=750).pack(anchor='w', pady=6)
        for variable in self.variables.values():
            variable.trace_add('write', self._changed)

    def _changed(self, *_args):
        if not self._restoring and self._on_change is not None:
            self._on_change()

    def settings(self):
        value = lambda key: self.variables[key].get()
        studio = _studio_settings(self)
        motors = MotorSettings(**{key: _number(value('motor_' + key if key in ('low_gain', 'high_gain') else key))
                                  for key in asdict(MotorSettings())})
        slot = _integer(value('slot'))
        if slot not in range(4):
            raise ValueError('XInput 슬롯은 0~3입니다')
        return studio, motors, slot

    def document(self):
        studio, motors, slot = self.settings()
        return {'studio': asdict(studio), 'motors': asdict(motors), 'slot': slot}

    def restore(self, value):
        studio, motors, slot = validate_xinput(value)
        self._restoring = True
        try:
            _restore_studio(self, studio)
            for key, value in asdict(motors).items():
                self.variables['motor_' + key if key in ('low_gain', 'high_gain') else key].set(value)
            self.variables['slot'].set(slot)
        finally:
            self._restoring = False

    def set_locked(self, locked):
        self.engine.busy = bool(locked)
        for widget, state in self.editable:
            widget.configure(state='disabled' if locked else state)


class BridgeSettingsPanel(ttk.Frame):
    """Bridge render selection and PC settings; firmware settings are never written."""
    number = LegacyXInputUI.number
    choice = LegacyXInputUI.choice
    check = LegacyXInputUI.check
    import_profile = LegacyXInputUI.import_profile
    _changed = XInputSettingsPanel._changed

    def __init__(self, parent, *, on_change=None):
        super().__init__(parent, padding=10)
        self.root = self.winfo_toplevel()
        self.variables = {}
        self.editable = []
        self.engine = SimpleNamespace(busy=False)
        self.closing = False
        self._on_change = on_change
        self._restoring = False
        self._output_device = None
        self._output_candidates = {}
        self._locked = False
        self.manual_raw_confirmed = tk.BooleanVar(master=self, value=False)
        self.status = tk.StringVar(master=self, value='출력 장치 선택 전 시작 차단 · 실기 미검증')
        ttk.Label(self, text='DS5BridgeLight 출력', font=('맑은 고딕', 13, 'bold')).pack(anchor='w')
        reason = ttk.Label(self, text='조건부 Bridge 오디오 출력 · 실기 미검증\n'
                           'PC 스트림 종료를 확인하며, 동글/BT에 남은 출력의 소진은 확인하지 못합니다.',
                           wraplength=730, justify='left')
        reason.pack(anchor='w', fill='x', pady=(5, 8))
        output_area = ttk.Frame(self)
        output_area.pack(fill='x', pady=(0, 8))
        ttk.Label(output_area, text='Bridge 출력 장치 (4채널 / 48kHz 후보)').pack(anchor='w')
        self.output_choice = ttk.Combobox(output_area, state='readonly', width=30)
        self.output_choice.pack(anchor='w', pady=(3, 4))
        self.output_choice.bind('<<ComboboxSelected>>', self._select_output_device)
        self.editable.append((self.output_choice, 'readonly'))
        confirmation = ttk.Checkbutton(output_area, text='이번 시작의 raw 출력 확인',
                                       variable=self.manual_raw_confirmed)
        confirmation.pack(anchor='w')
        self.editable.append((confirmation, 'normal'))
        manual_note = ttk.Label(output_area, text='Bridge DSP OFF · haptic 100%를 확인하고 Companion·mirror·test를 종료하세요.\n'
                               '게임 기본 진동과 다른 Bridge 출력도 중지한 뒤 체크하세요. 이 확인은 자동 검증이 아닙니다.\n'
                               'raw 상태 일부는 읽어 확인할 수 없으며 게임 진동 공존·세션 인계는 지원하지 않습니다.\n'
                               '장치 목록은 앱 시작 시 조회합니다. 새 장치를 연결했다면 앱을 다시 여세요.\n'
                               '이 확인은 저장되지 않으며 출력 선택 변경과 시작 요청마다 해제됩니다.',
                               wraplength=730, justify='left')
        manual_note.pack(anchor='w', fill='x', pady=(4, 0))
        columns = ttk.Frame(self)
        columns.pack(fill='both', expand=True)
        columns.columnconfigure(0, weight=1)
        columns.columnconfigure(1, weight=1)
        studio_area = ttk.Frame(columns, padding=(0, 0, 12, 0))
        studio_area.grid(row=0, column=0, sticky='nsew')
        contract_area = ttk.Frame(columns)
        contract_area.grid(row=0, column=1, sticky='nsew')
        for area in (studio_area, contract_area):
            area.columnconfigure(1, weight=1)
        _build_studio_controls(self, studio_area)
        defaults = default_bridge()
        for row, (label, key, lo, hi, step) in enumerate((
                ('입력 만료 (ms)', 'input_timeout_ms', 1, 1000, 10),
                ('패킷 프레임 한도', 'max_packet_frames', 1, 48000, 480),
                ('입력 확인 간격 (ms)', 'step_interval_ms', .1, 100, 1))):
            self.number(contract_area, row, label, key, lo, hi, defaults[key], step)
        info = ttk.Label(contract_area, text='실험용 캡처 계약 · 실기 보정값이 아닙니다.\n'
                         '입력이 없어도 만료·정지 확인을 계속합니다.\n\n'
                         '이 설정은 PC의 Studio 유래 DSP에만 적용됩니다.\n'
                         'Bridge firmware/host mode를 바꾸지 않습니다.\n'
                         'Mix / Replace / Native는 출력 대상 선택과 별개입니다.\n'
                         'Native는 처리 PCM이며 게임 진동 입력이 아닙니다.\n\n'
                         'Studio 동글·XInput의 출력별 설정은 별도로 보존됩니다.\n'
                         '실제 장치 호환성과 체감은 미검증입니다.',
                         wraplength=390, justify='left')
        info.grid(row=3, column=0, columnspan=2, sticky='w', pady=10)
        status = ttk.Label(self, textvariable=self.status, wraplength=730)
        status.pack(anchor='w', fill='x', pady=6)
        self.bind('<Configure>', lambda event: (reason.configure(wraplength=max(1, event.width-24)),
                                               manual_note.configure(wraplength=max(1, event.width-24)),
                                               status.configure(wraplength=max(1, event.width-24))))
        for variable in self.variables.values():
            variable.trace_add('write', self._changed)

    def settings(self):
        value = {'studio': asdict(_studio_settings(self))}
        for key in ('input_timeout_ms', 'step_interval_ms'):
            value[key] = _number(self.variables[key].get())
        value['max_packet_frames'] = _integer(self.variables['max_packet_frames'].get())
        return validate_bridge(value)

    def document(self):
        studio, contract = self.settings()
        return {'studio': asdict(studio), **contract,
                'output_device': validate_bridge_output(getattr(self, '_output_device', None))}

    def restore(self, value):
        studio, contract = validate_bridge(value)
        self._restoring = True
        try:
            _restore_studio(self, studio)
            for key, number in contract.items():
                self.variables[key].set(number)
            self._output_device = validate_bridge_output(value.get('output_device'))
            if hasattr(self, 'output_choice'):
                self._show_output_device()
            self.reset_manual_confirmation()
        finally:
            self._restoring = False

    def set_output_devices(self, rows):
        """Use already enumerated candidates; matching is not Bridge certification."""
        self._output_candidates = {}
        for row in rows:
            if row.get('isLoopbackDevice') or row.get('maxOutputChannels') != 4:
                continue
            try:
                selected = validate_bridge_output(row)
            except (ValueError, TypeError):
                continue
            label = selected['name'] + ' · ' + selected['endpoint_id']
            self._output_candidates[label] = selected
        self._show_output_device()

    def _show_output_device(self):
        labels = list(self._output_candidates)
        selected = getattr(self, '_output_device', None)
        label = next((name for name, row in self._output_candidates.items()
                      if selected is not None and row['endpoint_id'] == selected['endpoint_id']), None)
        if label is None:
            label = ('저장된 장치 · 현재 목록 미확인: ' + selected['name']) if selected else '출력 장치를 직접 선택하세요'
            labels.insert(0, label)
        self.output_choice.configure(values=labels)
        self.output_choice.set(label)
        self.status.set('선택 장치는 시작 시 다시 확인합니다 · 실기 미검증' if selected else
                        '출력 장치 선택 전 시작 차단 · 실기 미검증')

    def _select_output_device(self, _event=None):
        if self._locked:
            return
        selected = self._output_candidates.get(self.output_choice.get())
        if selected is None:
            return
        self._output_device = deepcopy(selected)
        self.reset_manual_confirmation()
        self._show_output_device()
        self._changed()

    def reset_manual_confirmation(self):
        confirmation = getattr(self, 'manual_raw_confirmed', None)
        if confirmation is not None:
            confirmation.set(False)

    def launch_target(self):
        """Copy selection and consume this start's non-persistent manual check."""
        confirmation = getattr(self, 'manual_raw_confirmed', None)
        confirmed = confirmation.get() if confirmation is not None else False
        try:
            selected = validate_bridge_output(getattr(self, '_output_device', None))
        finally:
            self.reset_manual_confirmation()
        return selected, confirmed

    def set_locked(self, locked):
        self._locked = bool(locked)
        XInputSettingsPanel.set_locked(self, locked)
