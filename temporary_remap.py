"""Explicit temporary native remaps: RAM only, durable backup, verified restore."""
import os,json,hashlib
from pathlib import Path
from dataclasses import replace
from driver_state import atomic_json
from remapping import Snapshot,device_operation,PreflightChanged
from remap_diagnostics import timed
_owners={}
_interrupted=set()
def folder():return Path(os.environ['LOCALAPPDATA'])/'DS5Light'/'temporary-remap'
def path_for(path):return folder()/(hashlib.sha256(bytes(path)).hexdigest()+'.json')
def pending(path=None):
    if path is not None:return path_for(path).exists()
    return folder().exists() and any(folder().glob('*.json'))
def pack(s):return dict(firmware=s.firmware,profile=s.profile,disabled=s.disabled,ps_shortcut=s.ps_shortcut,rows=[r.hex() for r in s.rows])
def unpack(d):
    s=Snapshot(d['firmware'],d['profile'],d['disabled'],d['ps_shortcut'],tuple(bytes.fromhex(r) for r in d['rows']))
    if len(s.rows)!=32 or any(len(r)!=35 for r in s.rows) or type(s.disabled) is not int or not 0<=s.disabled<=0xffffffff or s.ps_shortcut not in (0,1):raise ValueError('임시 리맵 복구 기록 손상')
    return s

def same(a,b):
    from xbox_remap_session import layout
    return layout(a)==layout(b) and a.disabled==b.disabled

def acquire(path):
    path=bytes(path)
    if path not in _owners:
        from xbox_remap_session import Session
        lease=Session(path,None,folder());lease.acquire();_owners[path]=lease

def release(path):
    path=bytes(path)
    _interrupted.discard(path)
    lease=_owners.pop(path,None)
    if lease:lease.release()

def load(path):
    data=json.loads(path_for(path).read_text(encoding='utf8'))
    if data['path']!=bytes(path).hex():raise ValueError('임시 복구 장치 경로 불일치')
    if data.get('phase','temporary') not in ('temporary','saving','committed','restoring'):raise ValueError('임시 복구 단계 오류')
    for key in ('original','previous','expected'):unpack(data[key])
    return data

def apply_recorded(path,record,operation):
    """Persist intent before writes; undo intent only for a proven no-write abort."""
    file=path_for(path)
    previous=load(path) if file.exists() else None
    try:atomic_json(file,record)
    except Exception:
        if previous is None and not file.exists():release(path)
        raise
    try:return operation()
    except PreflightChanged:
        if previous is not None:atomic_json(file,previous)
        else:file.unlink();release(path)
        raise

@timed("임시 적용")
def temporary(c,path,original,rows,mask,backup,ps_enabled=None,*,allow_edited=False):
    acquire(path);file=path_for(path)
    old=load(path) if file.exists() else None
    if old and old.get('phase')=='restoring':raise RuntimeError('이전 복원이 남아 있습니다. 임시 설정 되돌리기를 먼저 완료하세요.')
    if old and old.get('phase') in ('saving','committed'):raise RuntimeError('Pico 저장 결과 확인이 남아 있습니다. 임시 적용 대신 Pico에 저장을 다시 시도하세요.')
    if old and not any(same(original,unpack(old[k])) for k in ('original','previous','expected')):raise RuntimeError('임시 적용 후 장치 설정이 바뀌었습니다. 복구 기록을 보존합니다.')
    expected=replace(original,rows=tuple(rows),disabled=mask,ps_shortcut=original.ps_shortcut if ps_enabled is None else int(ps_enabled))
    if ps_enabled:
        from ps_policy import ps_rows
        expected=replace(expected,disabled=expected.disabled|ps_rows(rows))
    record=dict(path=bytes(path).hex(),original=old['original'] if old else pack(original),previous=pack(original),expected=pack(expected))
    def operation():
        try:
            return c.apply(original,rows,mask,False,backup,ps_enabled=ps_enabled,persist=False,allow_edited=allow_edited,backup=False)
        except PreflightChanged:raise
        except Exception as error:
            # One verified RAM rollback, never an unbounded retry or flash write.
            # A lost device/foreign edit leaves durable evidence for later recovery.
            try:
                current=c.read()
                if not known_partial(current,original,expected):raise RuntimeError('현재 설정이 이번 변경 범위와 다릅니다.')
                if not same(current,original):
                    restored=c.apply(current,original.rows,original.disabled,False,backup,
                        ps_enabled=bool(original.ps_shortcut),persist=False,backup=False,allow_edited=True)
                    if not same(restored,original):raise RuntimeError('되돌리기 확인 실패')
                if old is not None:atomic_json(file,old)
                else:file.unlink();release(path)
            except Exception as recovery:
                # Keep the lock for shutdown; mark this session eligible for
                # verified restoration on a subsequent in-process read as well.
                _interrupted.add(bytes(path))
                raise RuntimeError(str(error)+' · 자동 되돌리기 미완료, 복구 기록 보존: '+str(recovery)) from error
            raise RuntimeError(str(error)+' · 이번 임시 변경을 적용 직전 상태로 되돌렸습니다.') from error
    return apply_recorded(path,record,operation)


def known_partial(current,previous,expected):
    from xbox_remap_session import identity
    from ps_policy import ps_rows
    from firmware_compat import macro_compatible
    return (macro_compatible(current.firmware,previous.firmware) and macro_compatible(previous.firmware,expected.firmware)
        and identity(current.profile)==identity(previous.profile)==identity(expected.profile)
        and current.ps_shortcut in (previous.ps_shortcut,expected.ps_shortcut)
        and current.disabled in (previous.disabled,expected.disabled,previous.disabled|ps_rows(expected.rows))
        and all(row in (old,new) for row,old,new in zip(current.rows,previous.rows,expected.rows)))

@timed("Pico에 저장")
def saved(c,path,original,rows,mask,disable_ps,backup,ps_enabled=None,*,allow_edited=False):
    file=path_for(path)
    acquire(path)
    record=load(path) if file.exists() else dict(path=bytes(path).hex(),original=pack(original),previous=pack(original),expected=pack(original))
    if record.get('phase')=='restoring':raise RuntimeError('이전 복원이 남아 있습니다. 임시 설정 되돌리기를 먼저 완료하세요.')
    from ps_policy import resolve,ps_rows
    target_ps=resolve(original.ps_shortcut,disable_ps,ps_enabled)
    expected=replace(original,rows=tuple(rows),disabled=mask|(ps_rows(rows) if ps_enabled is True else 0),ps_shortcut=target_ps)
    known=any(same(original,unpack(record[k])) for k in ('original','previous','expected'))
    retry=(record.get('phase')=='saving' and same(expected,unpack(record['expected'])) and known_partial(original,unpack(record['previous']),unpack(record['expected'])))
    if not known and not retry:raise RuntimeError('기록한 저장 범위 밖의 변경입니다. 자동 덮어쓰기를 중단했습니다. 기존 복구 기록을 확인하세요.')
    if record.get('phase')=='committed' and same(original,expected) and same(expected,unpack(record['expected'])):
        current=c.read()
        if not same(current,original):raise RuntimeError('저장 결과 확인 중 장치 설정이 바뀌었습니다.')
        file.unlink();release(path);return current
    record.update(phase='saving',previous=pack(original),expected=pack(expected))
    result=apply_recorded(path,record,lambda:c.apply(original,rows,mask,disable_ps,backup,ps_enabled=ps_enabled,force_save=True,allow_edited=allow_edited))
    # Commit success must survive a subsequent failure to delete the journal.
    record.update(phase='committed',original=pack(result),previous=pack(result),expected=pack(result))
    atomic_json(file,record)
    file.unlink();release(path);return result

def ensure_xbox_restored(path):
    from xbox_remap_session import pending as xbox_pending
    if xbox_pending(path):
        raise RuntimeError('같은 장치의 Xbox 리맵 복원이 남아 있어 임시 리맵 복구를 보류합니다.')

@timed("임시 설정 복원")
def restore(c,path):
    file=path_for(path)
    if not file.exists():return c.read()
    ensure_xbox_restored(path)
    acquire(path);data=load(path)
    if data.get('phase')=='saving':raise RuntimeError('Pico 저장 완료 여부가 미확정입니다. 자동 복원을 중단했습니다. 설정을 다시 읽고 Pico에 저장을 재시도하세요.')
    current=c.read();original=unpack(data['original'])
    resuming=(data.get('phase','temporary') in ('temporary','restoring') and known_partial(current,unpack(data['previous']),unpack(data['expected'])))
    if not resuming and not any(same(current,unpack(data[k])) for k in ('original','previous','expected')):
        raise RuntimeError('장치 프로필/리맵이 바뀌었거나 적용이 일부만 끝났습니다. 자동 덮어쓰기 없이 임시 복구 기록을 보존했습니다.')
    if not same(current,original):
        data.update(phase='restoring',previous=pack(current),expected=pack(original))
        atomic_json(file,data)
        current=c.apply(current,original.rows,original.disabled,False,folder()/'backups',ps_enabled=bool(original.ps_shortcut),persist=False,backup=False)
        if not same(current,original):raise RuntimeError('임시 리맵 복원 검증 실패')
    file.unlink();release(path);return current

def restore_connected(path):return device_operation(path,lambda c:restore(c,path))
def owned_pending():return any(path_for(p).exists() for p in _owners)
def restore_owned(*,connected_only=False):
    failures=[]
    if connected_only:
        from studio_slots import devices
        available={d['path'] for d in devices()}

    for path in tuple(_owners):
        if not path_for(path).exists():release(path);continue
        if connected_only and path not in available:
            release(path);continue  # Keep the journal for the next explicit read.
        try:restore_connected(path)
        except Exception as exc:failures.append(str(exc))
    if failures:raise RuntimeError(' · '.join(failures))


def retry_saved(c,path,backup):
    acquire(path);record=load(path)
    if record.get('phase') not in ('saving','committed'):raise RuntimeError('재시도할 Pico 저장 기록이 없습니다.')
    expected=unpack(record['expected']);current=c.read()
    return saved(c,path,current,expected.rows,expected.disabled,False,backup,ps_enabled=bool(expected.ps_shortcut))


def recover_previous(paths,valid=None):
    """Bounded startup/explicit-read recovery; absent and owned devices skipped."""
    errors=[]
    for path in dict.fromkeys(paths):
        if not previous_pending(path):continue
        try:
            ensure_xbox_restored(path)
            def recover_current(c):
                acquire(path)
                record=load(path);current=c.read()
                phase=record.get('phase','temporary')
                known=any(same(current,unpack(record[k])) for k in ('original','previous','expected')) or known_partial(current,unpack(record['previous']),unpack(record['expected']))
                if phase in ('temporary','restoring') and known:return restore(c,path)
                # Uncertain flash results are not re-saved automatically.
                # Preserve the currently observed state and all old evidence.
                if c.read()!=current:raise RuntimeError('조회 중 장치 설정 변경')
                from recovery_archive import archive
                archive(path_for(path),record,current)
            if valid is None:device_operation(path,recover_current)
            else:device_operation(path,recover_current,valid)
        except Exception as exc:errors.append(str(exc))
        finally:
            # Failed prior-run recovery must not become an owned edit that
            # repeatedly prompts again during shutdown.
            release(path)
    return errors


def previous_pending(path=None):
    if path is not None:
        path=bytes(path)
        return (path not in _owners or path in _interrupted) and path_for(path).exists()
    if not folder().exists():return False
    owned={path_for(p) for p in _owners if p not in _interrupted}
    return any(p not in owned for p in folder().glob('*.json'))

def owned_temporary_base(path,client):
    """Read the pre-remap snapshot only for this session's verified RAM edit."""
    path=bytes(path)
    if path not in _owners or path in _interrupted or not path_for(path).exists():
        return None
    record=load(path)
    if record.get('phase','temporary')!='temporary':
        return None
    original,expected=unpack(record['original']),unpack(record['expected'])
    current=client.read()
    from xbox_remap_session import identity
    if same(current,expected) and identity(original.profile)==identity(current.profile):
        return original
    return None
