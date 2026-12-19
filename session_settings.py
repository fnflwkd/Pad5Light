"""Last PC settings, stored independently from named presets and device settings."""
import json
from driver_state import atomic_json, check_settings_source
from pathlib import Path
from presets import backup_settings_version, game_channel_preference, validate

def validate_session(doc):
    if not isinstance(doc,dict) or type(doc.get('version')) is not int or doc.get('version') not in (1,2,3):raise ValueError('Invalid last settings version')
    validate(doc['settings'], allow_outputs=False, allow_game_channels=doc['version'] >= 3)
    if doc.get('sort') not in ('name','cpu','audio'):raise ValueError('Invalid sort order')
    if type(doc.get('slot')) is not int or not 0<=doc['slot']<12:raise ValueError('Invalid slot')
    if type(doc.get('details')) is not bool:raise ValueError('Invalid details state')
    return doc

class SessionStore:
    def __init__(self,path):
        self.path=Path(path);self.error=None;self.value=None
        self._source = None
        try:
            if self.path.exists():
                self._source = self.path.read_bytes()
                self.value = validate_session(json.loads(self._source.decode('utf-8')))
        except Exception as exc:self.error=str(exc) or type(exc).__name__
    def save(self,value):
        if self.error:raise ValueError('Unreadable last settings preserved: '+self.error)
        validate_session(value)
        if self.value is not None and self.value['version'] == 3 and value['version'] < 3:
            # Standalone DS5Light shares this file. Retain the independent
            # preference unless it changed its requested process format.
            previous, current = self.value['settings'], value['settings']
            preference = game_channel_preference(previous)
            if current['scope'] == 'process' and (previous['scope'] != 'process'
                                                   or previous['channels'] != current['channels']):
                preference = current['channels']
            value = dict(value, version=3, settings=dict(current, game_channels=preference))
        if self.value == value:
            check_settings_source(self.path, self._source)
            return
        if self.value is not None and self.value['version'] < value['version']:
            backup_settings_version(self.path, self._source, self.value['version'],
                                    preserve_conflicts=value['version'] == 3)
        self._source = atomic_json(self.path, value, allow_nan=False, expected_source=self._source)
        self.value = json.loads(self._source)
