"""Output-specific settings for the DS5Light-based unified application.

The existing DS5Light session/preset files own common audio controls. Importing
the older XInput launcher never overwrites those controls or starts a device.
"""
from copy import deepcopy
from dataclasses import asdict
import json
import math
from pathlib import Path
from types import SimpleNamespace
import tkinter as tk
from tkinter import ttk

from driver_state import atomic_json, check_settings_source
from localization import LANGUAGE
from presets import apex_requires_new_reader, backup_settings_version
from unified_routes import HID_MODES, ROUTES, SWITCH_MOTORS
from xinput_app import (App as LegacyXInputUI, IncidentExport, NATIVE_AUDIO_HELP,
                        curve_backup_path, preserve_migration_source)
from xinput_diagnostics import default_log
from xinput_pipeline import (StudioSettings, MotorSettings, MOTOR_CURVE_REVISION, migrate_motor_curve,
                             CURVE_MIN, CURVE_MAX, CURVE_STEP, MOTOR_CURVE_DEFAULT,
                             WAVEFORM_CURVE_DEFAULT, validate_curve)


MODES = {'Mix': 1, 'Replace': 2, 'Native only': 0}
DEFAULT_BRIDGE_COMPANION = True
INTEGER_STUDIO = ('cutoff', 'slope', 'smooth', 'xover', 'low_gain', 'high_gain',
                  'gate', 'intensity', 'native_level', 'aa_mode')


def default_curve(mode):
    if mode in ('xinputlight', 'switch_rotary'):
        return MOTOR_CURVE_DEFAULT
    if mode in ('switch_haptics', 'apex6pro'):
        return WAVEFORM_CURVE_DEFAULT
    raise ValueError('This output has no strength curve')


def default_xinput():
    return {'studio': asdict(StudioSettings()), 'motors': asdict(MotorSettings()), 'slot': 0}


def default_bridge():
    # Retained experiment contracts from the capture benchmark, not device tuning.
    return {'studio': asdict(StudioSettings()), 'input_timeout_ms': 250,
            'max_packet_frames': 4800, 'step_interval_ms': 5, 'output_device': None}


def default_hid(mode, *, new_profile=True):
    value = {'studio': asdict(StudioSettings()), 'output_device': None, 'curve': default_curve(mode)}
    if mode == 'apex6pro':
        from apex_haptics import DEFAULT_GRIP_BOOST
        value['grip_boost'] = DEFAULT_GRIP_BOOST
        # A missing key has always meant off in saved profiles and slots.
        if new_profile:
            value['game_rumble_mix'] = True
    return value


def validate_hid(mode, value):
    if mode not in HID_MODES or not isinstance(value, dict) or not isinstance(value.get('studio'), dict):
        raise ValueError('Invalid HID output settings')
    validate_curve(value.get('curve', default_curve(mode)))
    studio = StudioSettings(**value['studio'])
    if mode == 'apex6pro':
        from apex_haptics import DEFAULT_GRIP_BOOST, validate_grip_boost
        validate_grip_boost(value.get('grip_boost', DEFAULT_GRIP_BOOST))
        if type(value.get('game_rumble_mix', False)) is not bool:
            raise ValueError('APEX 게임 진동 혼합 설정은 켜기 또는 끄기여야 합니다.')
    elif 'game_rumble_mix' in value:
        raise ValueError('게임 진동 혼합은 APEX 6 Pro 전용입니다.')
    selected = value.get('output_device')
    if selected is None:
        return studio, None
    if mode in SWITCH_MOTORS:
        from switch_haptics import validate_target
        return studio, validate_target(selected)
    from apex_haptics import validate_target
    return studio, validate_target(selected)


def default_document(*, new_profile=True):
    return {'version': 2, 'motor_curve_revision': MOTOR_CURVE_REVISION,
            'selected_output': 'ds5light', 'xinput': default_xinput(),
            'bridge_companion': DEFAULT_BRIDGE_COMPANION,
            'bridge': default_bridge(), **{mode: default_hid(mode, new_profile=new_profile) for mode in HID_MODES},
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
    """Retain a selected endpoint and optional board/controller fingerprint."""
    if value is None:
        return None
    from bridge_audio_transport import validate_render_selection
    checked = validate_render_selection(value)
    # PortAudio indices are transient and must never become saved identities.
    result = {key: checked[key] for key in ('endpoint_id', 'container_id', 'name',
            'mix_channels', 'mix_rate', 'channel_mask', 'maxOutputChannels')}
    if 'bridge_id' in checked:
        key = checked['bridge_id']
        if type(key) is not str or len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
            raise ValueError('저장된 Bridge 장치 식별값을 확인하세요.')
        result['bridge_id'] = key
    return result


def validate_companion_targets(targets):
    from bridge_discovery import HOST_MODES
    if not isinstance(targets, dict) or set(targets).difference(HOST_MODES.values()):
        raise ValueError('Bridge 병용 USB 모드별 장치 목록을 확인하세요.')
    for target in targets.values():
        if (not isinstance(target, dict) or 'bridge_id' in target
                or validate_bridge_output(target) != target):
            raise ValueError('Bridge 병용 모드에는 오디오 장치만 저장할 수 있습니다.')
    return deepcopy(targets)


def validate_document(value):
    if (not isinstance(value, dict) or type(value.get('version')) is not int
            or value['version'] not in (1, 2)):
        raise ValueError('Unsupported unified settings version')
    allowed = ('ds5light', 'xinputlight') if value['version'] == 1 else ROUTES
    if value.get('selected_output') not in allowed:
        raise ValueError('Unknown output selection')
    if type(value.get('bridge_gain_boost', True)) is not bool:
        raise ValueError('Bridge gain boost must be a boolean')
    companion = value.get('bridge_companion', DEFAULT_BRIDGE_COMPANION)
    if type(companion) is not bool:
        raise ValueError('Bridge Companion mode must be a boolean')
    audio_target = value.get('bridge_companion_output')
    validate_companion_targets(value.get('bridge_companion_targets', {}))
    if audio_target is not None and (validate_bridge_output(audio_target) != audio_target
                                     or 'bridge_id' in audio_target):
        raise ValueError('Companion 병용에는 오디오 장치만 저장할 수 있습니다.')
    validate_xinput(value.get('xinput'))
    legacy = value.get('legacy_xinput')
    if legacy is not None and not isinstance(legacy, dict):
        raise ValueError('Legacy settings record must be an object')
    # Reject NaN/infinity even inside preserved, currently unused metadata.
    json.dumps(value, allow_nan=False)
    result = deepcopy(value)
    # A missing preference selects audio-only on the next user start. Keep
    # both the original file and any explicitly saved standalone choice.
    result['bridge_companion'] = companion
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
            result[mode] = default_hid(mode, new_profile=False)
        else:
            _, selected = validate_hid(mode, result[mode])
            result[mode]['output_device'] = selected
            # Inject defaults after splitting a legacy shared Switch profile.
            result[mode].setdefault('curve', default_curve(mode))
            if mode == 'apex6pro' and 'grip_boost' not in result[mode]:
                result[mode]['grip_boost'] = default_hid(mode)['grip_boost']
            if mode == 'apex6pro' and result[mode].get('game_rumble_mix') is False:
                del result[mode]['game_rumble_mix']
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
    result = default_document(new_profile=False)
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
        self._source = None
        self._backup_pending = False
        self._hid_defaults_pending = False
        self._extended_apex = False
        self.backup_path = self.path.with_name(self.path.stem + '.v1.backup.json')
        self.value = default_document()
        try:
            if self.path.exists():
                original = self.path.read_bytes()
                document = json.loads(original.decode('utf-8'))
                self.value = validate_document(document)
                self._extended_apex = apex_requires_new_reader(self.value['apex6pro'])
                self._source = original
                if document['version'] == 1:
                    self._backup_pending = True
                    self.migrated = True
                elif 'motor_curve_revision' not in document:
                    self._backup_pending = True
                    self.backup_path = curve_backup_path(self.path, original)
                else:
                    self._hid_defaults_pending = any('curve' not in document.get(mode, {}) for mode in HID_MODES)
                return
        except Exception as exc:
            # Metadata lookup can fail before read_text (ACL/unavailable drive).
            # Preserve the current path and report through the same UI boundary.
            self.error = str(exc) or type(exc).__name__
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
        extended = apex_requires_new_reader(validated['apex6pro'])
        if self._backup_pending:
            preserve_migration_source(self.path, self._source, self.backup_path)
        elif self._source is not None and extended and not self._extended_apex:
            # The older v2 reader can ignore the live mix flag, but cannot
            # retain edition targets or accept the expanded boost range.
            backup_settings_version(self.path, self._source, 2, preserve_conflicts=True)
        elif not self._hid_defaults_pending and self._source is not None and validated == self.value:
            check_settings_source(self.path, self._source)
            return
        self._source = atomic_json(self.path, validated, allow_nan=False, expected_source=self._source)
        self.value = validated
        self._extended_apex = extended
        self._hid_defaults_pending = False
        self._backup_pending = False


def _build_studio_controls(panel, area):
    """One widget definition, with independent variables for each output."""
    s = StudioSettings()
    panel.choice(area, 0, 'Studio 처리 모드', 'mode', tuple(MODES), 'Mix')
    ttk.Label(area, text=NATIVE_AUDIO_HELP, wraplength=360).grid(
        row=1, column=0, columnspan=2, sticky='w', pady=(0, 5))
    for row, (label, key, lo, hi, step) in enumerate((
        ('저역통과 (Hz)', 'cutoff', 20, 400, 1), ('Envelope smoothing', 'smooth', 0, 100, 1),
        ('대역 분리 (0=OFF)', 'xover', 0, 200, 1), ('낮은 대역 기여도 (%)', 'low_gain', 0, 100, 1),
        ('높은 대역 기여도 (%)', 'high_gain', 0, 100, 1), ('Gate', 'gate', 0, 100, 1),
        ('Intensity', 'intensity', 0, 200, 1), ('Haptics gain', 'haptics_gain', 1, 2, .1),
        ('Mix Native 기여도 (%)', 'native_level', 0, 100, 1)), 2):
        panel.number(area, row, label, key, lo, hi, getattr(s, key), step)
    panel.choice(area, 11, '기울기 (dB/oct)', 'slope', ('6', '12', '24'), '24')
    panel.choice(area, 12, 'AA (1=끔 / 2=약 / 3=강)', 'aa_mode', ('1', '2', '3'), '2')
    panel.check(area, 13, 'Mix Native 저역통과', 'native_filter', True)
    importer = ttk.Button(area, text='Studio 프로필의 오디오 설정 가져오기…', command=panel.import_profile)
    importer.grid(row=14, column=0, columnspan=2, sticky='w', pady=5)
    panel.editable.append((importer, 'normal'))
    panel.studio_reset = ttk.Button(area, text='Audio Haptics 기본값 복원',
                                   command=lambda: _reset_studio(panel))
    panel.studio_reset.grid(row=15, column=0, columnspan=2, sticky='w')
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
    apex = getattr(panel, 'mode', None) == 'apex6pro'
    panel._restoring = True
    try:
        _restore_studio(panel, StudioSettings())
        if apex:
            panel.reset_game_rumble_mix()
    finally:
        panel._restoring = False
    panel._changed()
    if apex:
        panel.status.set('Audio Haptics 및 게임 진동 혼합 기본값을 복원했습니다. ' +
                         (panel._mix_status() or '게임 기본 진동 혼합이 켜졌습니다.') if LANGUAGE == 'ko' else
                         'Audio Haptics defaults restored. ' +
                         (panel._mix_status() or 'Game rumble mixing is on.'))
    else:
        panel.status.set('이 출력의 Studio 오디오햅틱 설정을 Audio Haptics 프리셋 기본값으로 복원했습니다.')


class XInputSettingsPanel(ttk.Frame):
    """Embedded output controls using the existing XInput widget/profile helpers."""
    number = LegacyXInputUI.number
    choice = LegacyXInputUI.choice
    check = LegacyXInputUI.check
    import_profile = LegacyXInputUI.import_profile

    def __init__(self, parent, *, on_change=None, diagnostics=default_log, export_valid=None):
        super().__init__(parent, padding=10)
        self.root = self.winfo_toplevel()
        self.variables = {}
        self.editable = []
        self.engine = SimpleNamespace(busy=False)
        self.closing = False
        self._on_change = on_change
        self._restoring = False
        self.status = tk.StringVar(master=self, value='강도 곡선 지수는 실행 중에도 조절할 수 있습니다. 다른 설정은 시작할 때 적용됩니다.')
        self.incident_export = IncidentExport(self.root, diagnostics, export_valid or (lambda: not self.closing))
        logs = ttk.Frame(self)
        logs.pack(anchor='w')
        ttk.Button(logs, text='최근 60초 로그 저장…', command=self.incident_export.start).pack(side='left')
        ttk.Button(logs, text='마지막 오류 내보내기…',
                   command=lambda: self.incident_export.start(last=True)).pack(side='left', padx=4)
        self.log_status = tk.StringVar(master=self, value='')
        ttk.Label(logs, textvariable=self.log_status).pack(side='left', padx=4)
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
            ('고주파 모터 배율', 'motor_high_gain', 0, 2, .1),
            ('강도 곡선 지수', 'curve', CURVE_MIN, CURVE_MAX, CURVE_STEP),
            ('에너지 평활 (ms)', 'energy_ms', 5, 100, 1), ('출력 갱신 (ms)', 'update_ms', 5, 50, 1),
            ('입력 만료 (ms)', 'stale_ms', 50, 1000, 10)), 1):
            widget = self.number(motor_area, row, label, key, lo, hi, getattr(m, key.replace('motor_', '')), step)
            if key == 'curve':
                self.curve_spin = widget
        ttk.Label(motor_area, text='모터 변환은 실험 정책이며 실기·체감은 미검증입니다.\n'
                  '두 모터는 오디오 좌우가 아닙니다.\n\n'
                  '게임 기본 진동 입력·혼합과 Flydigi 트리거 출력은\n'
                  '실제 장치 경로가 미구현이므로 여기서 활성화할 수 없습니다.\n'
                  '선행 오프라인 계약·모의 검증은 보존합니다.\n\n'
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

    def set_locked(self, locked, *, curve_live=False, extra_locked=()):
        self.engine.busy = bool(locked)
        for widget, state in self.editable:
            if locked or widget in extra_locked:
                # Arrows still work while live. Do not submit partial typed numbers.
                state = 'readonly' if curve_live and widget is self.curve_spin else 'disabled'
            if str(widget.cget('state'))!=state:
                widget.configure(state=state)


def bridge_text(ko, en):
    return ko if LANGUAGE == 'ko' else en


class BridgeSettingsPanel(ttk.Frame):
    """Bridge render selection and PC settings; firmware settings are never written."""
    number = LegacyXInputUI.number
    choice = LegacyXInputUI.choice
    check = LegacyXInputUI.check
    import_profile = LegacyXInputUI.import_profile
    _changed = XInputSettingsPanel._changed

    def __init__(self, parent, *, on_change=None, gain_boost=True, on_refresh=None,
                 companion=DEFAULT_BRIDGE_COMPANION, companion_output=None, companion_targets=None, on_mode_change=None):
        super().__init__(parent, padding=10)
        self.root = self.winfo_toplevel()
        self.variables = {}
        self.editable = []
        self.engine = SimpleNamespace(busy=False)
        self.closing = False
        self._on_change = on_change
        self._restoring = False
        self._output_device = None
        # Only the standalone selection belongs to the existing v6 game slots.
        self.companion = companion
        self.companion_output = validate_bridge_output(companion_output)
        self.companion_targets = validate_companion_targets({} if companion_targets is None else companion_targets)
        self.proposed_output = None
        self._on_mode_change = on_mode_change
        self.scan_epoch = 0
        self.pending_choice = None
        self._output_candidates = {}
        self.on_refresh = on_refresh
        self.inspection = None
        self.scan_error = ''
        self._locked = False
        self.manual_raw_confirmed = tk.BooleanVar(master=self, value=False)
        self.status = tk.StringVar(master=self, value='출력 장치 선택 전 시작 차단 · 실기 미검증')
        header = ttk.Frame(self)
        header.pack(anchor='w')
        ttk.Label(header, text=bridge_text('DS5BridgeLight 출력', 'DS5BridgeLight output'),
                  font=('맑은 고딕', 13, 'bold')).pack(side='left')
        self.mode_choice = tk.BooleanVar(self, value=self.companion)
        self.mode_buttons = []
        for active, label in ((False, bridge_text('단독', 'Standalone')),
                              (True, bridge_text('Companion 병용', 'With Companion'))):
            button = ttk.Radiobutton(header, text=label, variable=self.mode_choice, value=active,
                                     command=self._choose_mode)
            button.pack(side='left', padx=(14, 0))
            self.mode_buttons.append(button)
            self.editable.append((button, 'normal'))
        self.reason = reason = ttk.Label(self, wraplength=730, justify='left')
        reason.pack(anchor='w', fill='x', pady=(5, 8))
        output_area = ttk.Frame(self)
        output_area.pack(fill='x', pady=(0, 8))
        ttk.Label(output_area, text=bridge_text('Bridge 출력 장치 (4채널 / 48kHz 후보)',
                                               'Bridge output (4 channels / 48 kHz)')).pack(anchor='w')
        choice_row = ttk.Frame(output_area)
        choice_row.pack(anchor='w', pady=(3, 4))
        self.output_choice = ttk.Combobox(choice_row, state='readonly', width=30)
        self.output_choice.pack(side='left')
        self.refresh = ttk.Button(choice_row, text=bridge_text('다시 찾기', 'Rescan'), command=on_refresh)
        self.refresh.pack(side='right', padx=(6, 0))
        self.editable.append((self.refresh, 'normal'))
        self.output_choice.bind('<<ComboboxSelected>>', self._select_output_device)
        self.editable.append((self.output_choice, 'readonly'))
        from ui_help import help_icon
        status = ttk.Label(output_area, textvariable=self.status, wraplength=730)
        status.pack(anchor='w', fill='x', pady=(0, 4))
        self.manual_note = manual_note = ttk.Label(output_area, wraplength=730, justify='left')
        manual_note.pack(anchor='w', fill='x', pady=(4, 0))
        self._mode_notes()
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
        # Bridge output calibration is common to all games. Keep v6 slot
        # contents and game-link fingerprints independent of this preference.
        self.gain_boost = tk.BooleanVar(master=self, value=gain_boost)
        boost_row = ttk.Frame(contract_area)
        boost_row.grid(row=3, column=0, columnspan=2, sticky='w', pady=(8, 0))
        self.boost_check = ttk.Checkbutton(boost_row, text='Gain 130% 초과 보강',
                                           variable=self.gain_boost, command=self._changed)
        self.boost_check.pack(side='left')
        help_icon(boost_row, 'Mix에서 Native 기여도가 0%일 때만 적용합니다. '
                  '끄면 200%까지 기존 Studio 강도 곡선을 사용합니다. '
                  '이 선택은 모든 게임에 공통으로 저장됩니다. 동글 강도는 100%로 유지하세요.')
        self.editable.append((self.boost_check, 'normal'))
        info = ttk.Label(contract_area, text='실험용 캡처 계약 · 실기 보정값이 아닙니다.\n'
                         '입력이 없어도 만료·정지 확인을 계속합니다.\n\n'
                         '이 설정은 PC의 Studio 유래 DSP에만 적용됩니다.\n'
                         'Bridge firmware/host mode를 바꾸지 않습니다.\n'
                         'Mix / Replace / Native는 출력 대상 선택과 별개입니다.\n'
                         'Native는 처리 PCM이며 게임 진동 입력이 아닙니다.\n\n'
                         'Studio 동글·XInput의 출력별 설정은 별도로 보존됩니다.\n'
                         '실제 장치 호환성과 체감은 미검증입니다.',
                         wraplength=390, justify='left')
        info.grid(row=4, column=0, columnspan=2, sticky='w', pady=10)
        self.bind('<Configure>', lambda event: (reason.configure(wraplength=max(1, event.width-24)),
                                               manual_note.configure(wraplength=max(1, event.width-24)),
                                               status.configure(wraplength=max(1, event.width-24))))
        for variable in self.variables.values():
            variable.trace_add('write', self._changed)

    def _mode_notes(self):
        if self.companion:
            self.reason.configure(text=bridge_text(
                'Pad5Light는 USB 오디오만 보냅니다. 배터리·리맵·트리거는 Companion에서 확인하세요.\n'
                '전체 정지 후 Companion에서 모드를 바꾸세요. 새 출력이 표시되면 ‘확인 후 시작’을 누르세요.',
                'USB audio only. Use Companion for battery, remapping and triggers.\n'
                'Stop before switching USB modes. Wait for automatic detection, then confirm and start. Rescan if needed.'))
            self.manual_note.configure(text=bridge_text(
                '패드 교체와 설정 변경은 감지할 수 없습니다. 게임 진동·트리거·미러·테스트·미리보기는 끄세요.\n'
                '전체 정지는 Pad5Light 출력만 멈춥니다. Companion 트리거 해제와 잔류 여부는 직접 확인하세요.',
                'Pad and setting changes are invisible. Disable game rumble/triggers, mirroring, tests and previews.\n'
                'Stop affects Pad5Light only. Check for residual vibration and release Companion effects yourself.'))
        else:
            self.reason.configure(text=bridge_text(
                '단독 모드는 동글 제어 연결을 직접 확인합니다. 같은 동글을 Companion으로 제어하려면 병용을 선택하세요.',
                'Standalone checks the Bridge control interface. To use Companion, select With Companion.'))
            self.manual_note.configure(text=bridge_text(
                '게임 진동·미러·테스트를 끄고 동글 강도 100%와 Quiet OFF를 유지하세요. 물리 정지는 직접 확인하세요.',
                'Disable game rumble, mirrors and tests. Keep gain at 100% and Quiet off. Verify physical stop.'))

    def _choose_mode(self):
        requested = self.mode_choice.get()
        if requested != self.companion and not self._locked and self._on_mode_change:
            self._on_mode_change(requested)
        self.mode_choice.set(self.companion)

    def change_mode(self, companion):
        self.companion = companion
        self.mode_choice.set(companion)
        self.pending_choice = None
        self.scan_error = ''
        self._mode_notes()
        self.set_output_devices([])
        self._changed()

    def selected_device(self):
        if not self.companion:
            return self._output_device
        if self.companion_output is not None:
            return self.companion_output
        # First scan may reuse the known Windows target, never the pad proof.
        if self._output_device:
            return {k: v for k, v in self._output_device.items() if k != 'bridge_id'}
        return None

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
            restored = validate_bridge_output(value.get('output_device'))
            prior = getattr(self, '_output_device', None)
            # A legacy game slot has no pair hash. Never erase a stronger
            # session binding for the very same endpoint by loading that slot.
            if (restored and prior and 'bridge_id' not in restored and 'bridge_id' in prior
                    and all(prior.get(k) == v for k, v in restored.items())):
                restored['bridge_id'] = prior['bridge_id']
            self._output_device = restored
            self.scan_epoch += 1
            self.proposed_output = None
            self.pending_choice = None
            self.inspection = None
            self.scan_error = ''
            if hasattr(self, 'output_choice'):
                self._show_output_device()
            self.reset_manual_confirmation()
        finally:
            self._restoring = False

    def set_output_devices(self, rows):
        """Use already enumerated candidates; matching is not Bridge certification."""
        self.scan_epoch += 1
        self.proposed_output = None
        self.inspection = None
        self.reset_manual_confirmation()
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
        selected = self.pending_choice or self.proposed_output or self.selected_device()
        label = next((name for name, row in self._output_candidates.items()
                      if selected is not None and all(selected.get(k) == v for k, v in row.items())), None)
        if label is None:
            label = ('선택한 장치 · 현재 목록 미확인: ' + selected['name']) if selected else '출력 장치를 직접 선택하세요'
            labels.insert(0, label)
        self.output_choice.configure(values=labels)
        self.output_choice.set(label)
        self.status.set('선택 장치는 시작 시 다시 확인합니다 · 실기 미검증' if selected else
                        '출력 장치 선택 전 시작 차단 · 실기 미검증')

    def begin_scan(self, selected=None):
        self.scan_epoch += 1
        self.proposed_output = None
        if selected:
            self.pending_choice = deepcopy(selected)
        self.reset_manual_confirmation()
        self.inspection = None
        self.scan_error = 'Bridge 장치와 출력 상태 확인 중'
        self.status.set(self.scan_error)
        return deepcopy(self.pending_choice or self.selected_device())

    def block_start(self, reason):
        self.inspection = None
        self.proposed_output = None
        self.reset_manual_confirmation()
        self.scan_error = reason
        self.status.set(reason)

    def show_scan(self, job, manual=False):
        from bridge_control import BridgeInspection
        from bridge_discovery import BridgeAudioInspection
        self.set_output_devices(job.rows)
        expected = BridgeAudioInspection if self.companion else BridgeInspection
        if job.error or job.target is None or type(job.inspection) is not expected:
            self.block_start(job.error or '조회가 취소되었습니다. 다시 찾기를 누르세요.')
            return
        target = validate_bridge_output(job.target)
        if self.companion and 'bridge_id' in target:
            self.block_start('병용 오디오 대상을 다시 찾으세요.')
            return
        self.scan_error = ''
        label = (bridge_text('자동 선택', 'Auto-selected') if self.selected_device() is None and not manual
                 else bridge_text('선택 장치 확인', 'Selection checked'))
        self.pending_choice = None
        if self.companion:
            if job.proposed:
                # Keep the previous saved target until the one-use action.
                self.proposed_output = target
                label = bridge_text('새 출력 후보 · 직접 확인 필요', 'New output · check before starting')
            else:
                self.companion_output = target
                self.companion_targets[job.inspection.host_mode] = deepcopy(target)
        else:
            self._output_device = target
        self._show_output_device()
        self.inspection = job.inspection
        if self.companion:
            detail = self.inspection.host_mode + ' · ' + target['name'] + bridge_text(
                ' · 오디오 형식 확인. 패드와 설정은 Companion에서 확인하세요.',
                ' · Audio format checked. Verify the pad and settings in Companion.')
        elif self.inspection.boot_raw:
            detail = bridge_text('동글 초기 설정 확인 · 시작할 때 다시 검사합니다.',
                                 'Initial state verified. It will be checked again at start.')
        else:
            history = []
            if self.inspection.revision or any(self.inspection.last_ack):
                history.append(bridge_text('설정·명령 이력', 'settings/command history'))
            if self.inspection.host_output_count or any(self.inspection.host_report):
                history.append(bridge_text('HID 출력 이력', 'HID output history'))
            detail = (' / '.join(history) or bridge_text('초기 상태 불명', 'Unknown initial state'))
            detail += bridge_text(' · Reactive 상태를 모르면 시작하지 마세요.',
                                  ' · Do not start if Reactive status is unknown.')
        self.status.set(label + ' · ' + detail)
        self._changed()

    def _select_output_device(self, _event=None):
        if self._locked:
            return
        selected = self._output_candidates.get(self.output_choice.get())
        if selected is None:
            return
        self.inspection = None
        self.reset_manual_confirmation()
        if self.on_refresh:
            self.on_refresh(selected)
        else:
            if self.companion:
                self.companion_output = deepcopy(selected)
            else:
                self._output_device = deepcopy(selected)
            self._show_output_device()
            self._changed()

    def reset_manual_confirmation(self):
        confirmation = getattr(self, 'manual_raw_confirmed', None)
        if confirmation is not None:
            confirmation.set(False)

    def confirmation_text(self):
        if self.inspection is None:
            return ''
        if self.companion:
            mode = self.inspection.host_mode
            candidate = (bridge_text('새 출력', 'New output') + ' · ' + self.proposed_output['name'][:48] + ' · '
                         if self.proposed_output else '')
            return candidate + bridge_text(
                f'Companion에서 같은 Bridge 2.0.1 · 일반 DualSense · {mode} 모드 확인. Haptics ON 100% · Audio Haptics/Reactive·Quiet OFF · 게임 진동/트리거·미러·테스트 중지. 모르면 시작하지 마세요.',
                f'Confirm the same Bridge 2.0.1, standard DualSense and {mode} in Companion. Haptics on at 100%, Audio Haptics/Reactive and Quiet off. Stop game rumble/triggers, mirrors and tests. If unsure, do not start.')
        if not self.inspection.boot_raw:
            return bridge_text('이번 시작에만 Reactive OFF와 다른 진동 중지를 확인하세요. 모르면 시작하지 마세요.',
                               'For this start, confirm Reactive is off and all other vibration has stopped. If unsure, do not start.')
        return ''

    def launch_target(self, confirmation=None):
        """Only the explicit toolbar action can acknowledge a live scan."""
        try:
            if self.on_refresh or self.companion:
                if self.scan_error or self.inspection is None:
                    raise ValueError(self.scan_error or 'Bridge 출력 설정에서 다시 찾기를 누르세요.')
                if self.confirmation_text() and confirmation is not self.inspection:
                    raise ValueError(self.confirmation_text())
                confirmed = not self.companion and not self.inspection.boot_raw
            else:
                # Non-enumerating, caller-provided standalone selections only.
                confirmed = self.manual_raw_confirmed.get()
            if self.companion and self.proposed_output is not None:
                self.companion_output = validate_bridge_output(self.proposed_output)
                self.companion_targets[self.inspection.host_mode] = deepcopy(self.companion_output)
                self.proposed_output = None
                self._changed()
            selected = validate_bridge_output(self.selected_device())
        finally:
            self.reset_manual_confirmation()
        return selected, confirmed

    def set_locked(self, locked, *, mode_locked=False):
        self._locked = bool(locked)
        XInputSettingsPanel.set_locked(self, locked, extra_locked=self.mode_buttons if mode_locked else ())
