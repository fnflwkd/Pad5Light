"""Versioned PC slots. Store output configuration, never live I/O permission."""
import json
import hashlib
import math
import os
import tempfile
from pathlib import Path
from driver_state import check_settings_source, replace_settings_file

SLOT_COUNT = 12


def validate(value, *, allow_outputs=True, allow_game_channels=True):
    if not isinstance(value, dict):
        raise ValueError('프리셋 형식 오류')
    keys = {'name', 'game_exe', 'scope', 'channels', 'input', 'output', 'controls'}
    if allow_outputs and 'outputs' in value:
        from output_presets import validate_outputs
        validate_outputs(value['outputs'])
        keys.add('outputs')
    if allow_game_channels and 'game_channels' in value:
        if type(value['game_channels']) is not int or value['game_channels'] not in (0, 2, 6, 8):
            raise ValueError('캡처 범위/채널 오류')
        keys.add('game_channels')
    if set(value) != keys:
        raise ValueError('프리셋 항목 오류')
    for key in ('name', 'game_exe', 'input', 'output'):
        if not isinstance(value[key], str) or len(value[key]) > 512:
            raise ValueError('프리셋 문자열 오류: '+key)
    if not value['name'].strip() or len(value['name']) > 60:
        raise ValueError('슬롯 이름은 1~60자로 입력하세요')
    if value['scope'] not in ('device', 'process') or type(value['channels']) is not int or value['channels'] not in (2, 6, 8):
        raise ValueError('캡처 범위/채널 오류')
    c = value['controls']
    required = {'mode', 'bypass', 'strength', 'background', 'transient'}
    if not isinstance(c, dict) or not required <= set(c) or set(c) - required - {'rear','lfe','limiter','center'}:
        raise ValueError('필터 설정 형식 오류')
    if c.get('limiter','hard') not in ('hard','soft'):
        raise ValueError('합산 제한 방식 오류')
    if c['mode'] not in ('normal', 'pure'):
        raise ValueError('모드 오류')
    if any(type(c[k]) is not bool for k in ('bypass', 'background', 'transient')):
        raise ValueError('필터 스위치 오류')
    if any(type(c.get(k,False)) is not bool for k in ('rear','lfe','center')):
        raise ValueError('채널 스위치 오류')
    if type(c['strength']) not in (float, int) or not math.isfinite(c['strength']) or not 0 <= c['strength'] <= 1:
        raise ValueError('억제 강도 범위 오류')
    return value


def game_channel_preference(item):
    """Read a validated slot/session without changing any linked slot's fingerprint."""
    if 'game_channels' in item:
        return item['game_channels']
    # A legacy device channel count described the device, not a game preference.
    return item['channels'] if item['scope'] == 'process' else 0


def apex_requires_new_reader(profile):
    """1.4.6 rejects boosts over 200% and drops edition IDs on live restore."""
    # Validated standard targets (including 0x96) have no model field.
    return profile['grip_boost'] > 200 or 'model' in (profile['output_device'] or {})


def _has_extended_apex_slot(slots):
    # Unlike live settings, 1.4.6 rejects the entire slot file for an
    # unknown field in one output snapshot, even an explicit false.
    for item in slots:
        if item and 'outputs' in item:
            profile = item['outputs']['apex6pro']
            if 'game_rumble_mix' in profile or apex_requires_new_reader(profile):
                return True
    return False


def backup_settings_version(path, source, version, *, preserve_conflicts):
    """Keep the original bytes before upgrading a session or a set of slots."""
    check_settings_source(path, source)
    backup = path.with_name(f'{path.stem}.v{version}.backup.json')
    if preserve_conflicts and backup.exists() and backup.read_bytes() != source:
        # A previous upgrade from this version may already own the named backup.
        fingerprint = hashlib.sha256(source).hexdigest()[:16]
        backup = path.with_name(f'{path.stem}.v{version}.{fingerprint}.backup.json')
        if backup.exists() and backup.read_bytes() != source:
            raise ValueError('기존 백업과 설정 내용이 다릅니다. 백업 파일을 확인하세요.')
    if not backup.exists():
        with backup.open('xb') as f:
            f.write(source)


def match_game(exe, candidates):
    """No arbitrary PID when multiple instances share a name."""
    matches = [pid for name, pid in candidates if exe and name.casefold() == exe.casefold()]
    return matches[0] if len(matches) == 1 else None


class PresetStore:
    def __init__(self, path):
        self.path = Path(path)
        self.slots = [None] * SLOT_COUNT
        self.error = None
        self._source = None
        self._version = None
        self._extended_apex = False
        try:
            if self.path.exists():
                self._source = self.path.read_bytes()
                doc = json.loads(self._source.decode('utf-8'))
                if not isinstance(doc,dict) or type(doc.get('version')) is not int or doc.get('version') not in (1,2,3,4,5,6,7) or not isinstance(doc.get('slots'), list) or len(doc['slots']) != SLOT_COUNT:
                    raise ValueError('지원하지 않는 프리셋 파일 형식')
                for item in doc['slots']:
                    if item is not None:
                        validate(item, allow_outputs=doc['version'] >= 6, allow_game_channels=doc['version'] >= 7)
                self.slots = doc['slots']
                self._version = doc['version']
                self._extended_apex = _has_extended_apex_slot(self.slots)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__

    def save(self, index, value):
        if self.error:
            raise ValueError('기존 파일을 읽지 못해 덮어쓰기를 막았습니다: '+self.error)
        if type(index) is not int or not 0 <= index < SLOT_COUNT:
            raise ValueError('슬롯 번호 오류')
        if value is not None:validate(value)
        slots = list(self.slots)
        slots[index] = json.loads(json.dumps(value, allow_nan=False))
        version = 5 if any(s and s['channels'] == 8 for s in slots) else 4
        if self._version == 7 or any(s and 'game_channels' in s for s in slots):
            version = 7
        elif self._version == 6 or any(s and 'outputs' in s for s in slots):
            version = 6
        payload = json.dumps({'version': version, 'slots': slots}, ensure_ascii=False, indent=2)
        raw = payload.replace('\n', os.linesep).encode('utf-8')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        extended = _has_extended_apex_slot(slots)
        if self._version is not None and (self._version < version or (extended and not self._extended_apex)):
            backup_settings_version(self.path, self._source, self._version, preserve_conflicts=version >= 6)
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode='wb', dir=self.path.parent, delete=False) as f:
                name = f.name
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            replace_settings_file(name, self.path, self._source)
            self._source = raw
            self._version = version
            self.slots = slots
            self._extended_apex = extended
        finally:
            if name and Path(name).exists():
                Path(name).unlink()

    def delete(self,index):
        self.save(index,None)
