"""UI-only preferences and localization. No dependency from the audio processing thread."""
import ctypes
import json
import locale
import os
from pathlib import Path
import sys
import tempfile
from translations import EN, STATUS_KO

AUTO_KO = '자동 선택 (권장)'
_LEGACY_AUTO = '자동 선택 · 기존 BAT 방식'

def settings_path():
    if '--ui-test-path' in sys.argv:
        return Path(sys.argv[sys.argv.index('--ui-test-path') + 1])
    # Language is loaded on import, before UnifiedApp parses its isolated profile.
    for index, arg in enumerate(sys.argv[1:], 1):
        if arg == '--settings-dir' and index + 1 < len(sys.argv):
            return Path(sys.argv[index + 1]) / 'ui.json'
        if arg.startswith('--settings-dir='):
            return Path(arg.split('=', 1)[1]) / 'ui.json'
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'DS5Light' / 'ui.json'

def system_language():
    try:
        if os.name == 'nt':
            return 'ko' if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff == 0x12 else 'en'
        return 'ko' if (locale.getlocale()[0] or '').startswith('ko') else 'en'
    except Exception:
        return 'en'

def _load_preference(key,path):
    try:
        return json.loads((path or settings_path()).read_text(encoding='utf-8'))[key]
    except (OSError,ValueError,KeyError,TypeError):
        return None

def load_language(path=None):
    value=_load_preference('language',path)
    return value if value in ('ko','en') else system_language()

def load_dark_mode(path=None) -> bool:
    return _load_preference('dark_mode',path) is True

def save_language(value,path=None):
    if value not in ('ko','en'): raise ValueError('Unsupported language')
    _save_preference('language',value,path)

def save_dark_mode(value,path=None):
    if type(value) is not bool: raise ValueError('Dark mode must be a boolean')
    _save_preference('dark_mode',value,path)

def _save_preference(key,value,path):
    path=path or settings_path()
    # Preserve unrelated preferences and never overwrite unreadable user data.
    try:
        data=json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        data={}
    if not isinstance(data,dict): raise ValueError('Invalid UI settings file')
    data[key]=value
    path.parent.mkdir(parents=True,exist_ok=True)
    name=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as f:
            name=f.name; json.dump(data,f,ensure_ascii=False); f.flush(); os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if name and Path(name).exists(): Path(name).unlink()

LANGUAGE = sys.argv[sys.argv.index('--language')+1] if '--language' in sys.argv else load_language()
if LANGUAGE not in ('ko','en'): LANGUAGE=system_language()
ORDERED = sorted(EN,key=len,reverse=True)

def tr(text):
    if LANGUAGE=='ko':
        for key in sorted(STATUS_KO,key=len,reverse=True):
            if key in text:text=text.replace(key,STATUS_KO[key])
        return text.replace('동글','Pico 2 W')
    if text in EN: return EN[text]
    # Dynamic messages contain device names / numbers; translate known fragments only.
    for key in ORDERED:
        if key in text: text=text.replace(key,EN[key])
    return text

def canonical_device(value):
    return AUTO_KO if value in (AUTO_KO, EN[AUTO_KO], _LEGACY_AUTO, EN[_LEGACY_AUTO],
                                '자동 선택', EN['자동 선택']) else value

def display_device(value):
    return tr(AUTO_KO) if canonical_device(value)==AUTO_KO else value
