"""Versioned PC slots. Store output configuration, never live I/O permission."""
import json
import hashlib
import math
import os
import tempfile
from pathlib import Path
from driver_state import check_settings_source

SLOT_COUNT = 12


def validate(value, *, allow_outputs=True):
    if not isinstance(value, dict):
        raise ValueError('프리셋 형식 오류')
    keys = {'name', 'game_exe', 'scope', 'channels', 'input', 'output', 'controls'}
    if allow_outputs and 'outputs' in value:
        from output_presets import validate_outputs
        validate_outputs(value['outputs'])
        keys.add('outputs')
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
        try:
            if self.path.exists():
                self._source = self.path.read_bytes()
                doc = json.loads(self._source.decode('utf-8'))
                if not isinstance(doc,dict) or type(doc.get('version')) is not int or doc.get('version') not in (1,2,3,4,5,6) or not isinstance(doc.get('slots'), list) or len(doc['slots']) != SLOT_COUNT:
                    raise ValueError('지원하지 않는 프리셋 파일 형식')
                for item in doc['slots']:
                    if item is not None:
                        validate(item, allow_outputs=doc['version'] == 6)
                self.slots = doc['slots']
                self._version = doc['version']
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
        if self._version == 6 or any(s and 'outputs' in s for s in slots):
            version = 6
        payload = json.dumps({'version': version, 'slots': slots}, ensure_ascii=False, indent=2)
        raw = payload.replace('\n', os.linesep).encode('utf-8')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self._version is not None and self._version < version:
            check_settings_source(self.path, self._source)
            backup = self.path.with_name(self.path.stem + f'.v{self._version}.backup.json')
            if version == 6 and backup.exists() and backup.read_bytes() != self._source:
                # An earlier 4 -> 5 -> 4 cycle may already own the named backup.
                fingerprint = hashlib.sha256(self._source).hexdigest()[:16]
                backup = self.path.with_name(self.path.stem + f'.v{self._version}.{fingerprint}.backup.json')
                if backup.exists() and backup.read_bytes() != self._source:
                    raise ValueError('기존 백업과 프리셋 내용이 다릅니다. 백업 파일을 확인하세요.')
            if not backup.exists():
                with backup.open('xb') as f:
                    f.write(self._source)
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode='wb', dir=self.path.parent, delete=False) as f:
                name = f.name
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            check_settings_source(self.path, self._source)
            os.replace(name, self.path)
            self._source = raw
            self._version = version
            self.slots = slots
        finally:
            if name and Path(name).exists():
                Path(name).unlink()

    def delete(self,index):
        self.save(index,None)
