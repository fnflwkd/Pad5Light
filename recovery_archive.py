"""Preserve conflict evidence before retiring an obsolete recovery intent."""
import json,hashlib
from driver_state import atomic_json

def archive(file,record,current):
    from temporary_remap import pack
    evidence=file.read_bytes()
    if json.loads(evidence.decode('utf8'))!=record:raise RuntimeError('복구 기록 변경 감지')
    target=file.parent/'archived'/('conflict-'+hashlib.sha256(evidence).hexdigest()+'.json')
    if not target.exists():atomic_json(target,dict(reason='current device settings preserved; no device writes',journal=record,current=pack(current)))
    if json.loads(target.read_text(encoding='utf8')).get('journal')!=record:raise RuntimeError('보관 기록 검증 실패')
    if file.read_bytes()!=evidence:raise RuntimeError('복구 기록 변경 감지')
    file.unlink()
    return target
