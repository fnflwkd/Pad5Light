"""One serialized, bounded recovery request; never force a concurrent write."""
import time,threading,queue
from dataclasses import dataclass,replace

class DeviceAbsent(RuntimeError):pass

NO_SAVED_SLOT='Studio가 현재 슬롯 번호를 보고하지 않아 저장본을 불러오지 않았습니다.'

@dataclass(frozen=True)
class RecoveryResult:
    path: bytes
    restored_saved_profile: bool

def wait_for_device(path,valid,timeout=10):
    """Bounded post-reconnect wait; never resend the USB command or adopt a peer."""
    from remapping import device_operation
    deadline=time.monotonic()+timeout
    timeout_message='선택한 Pico의 USB 재연결 확인 시간 초과 · 다시 연결 복구하세요.'
    while True:
        if not valid():raise RuntimeError('USB 재연결 확인 취소')
        if time.monotonic()>=deadline:raise RuntimeError(timeout_message)
        try:
            snapshot=device_operation(path,lambda c:c.read(),valid)
        except (OSError,TimeoutError) as exc:
            remaining=deadline-time.monotonic()
            if remaining<=0:raise RuntimeError(timeout_message) from exc
            time.sleep(min(.25,remaining))
            continue
        if not valid():raise RuntimeError('USB 재연결 확인 취소')
        if time.monotonic()>=deadline:raise RuntimeError(timeout_message)
        return snapshot

def release_retained_outputs(worker):
    from audio import recover_pending
    errors=[]
    actions=[('오디오',recover_pending)]
    recover=getattr(worker,'recover_device',None)
    if callable(recover):actions.append(('Xbox 연결',recover))
    for label,action in actions:
        try:action()
        except Exception as exc:errors.append(label+': '+str(exc))
    if errors:raise RuntimeError('출력 정리 미확인 · '+' · '.join(errors))


def reset_device(path,valid):
    from studio_slots import devices
    from remapping import device_operation
    from firmware_compat import require
    def check():
        if not valid():raise RuntimeError('복구 취소 · 추가 쓰기를 중단했습니다.')
    check()
    from xbox_backend import recover_pending
    import hidhide
    recover_pending();check()
    if hidhide.pending(hidhide.journal_path()) or hidhide.pending(hidhide.access_path()):hidhide.recover_all()
    check();rows=devices();paths=[d['path'] for d in rows]
    if path is None:
        if len(paths)>1:raise RuntimeError('장치가 여러 개입니다. 복구할 Pico를 선택하세요.')
        if paths:path=paths[0]
    if path not in paths:raise DeviceAbsent('선택한 Pico 연결 대기 · 연결되면 자동으로 복구합니다.')
    from xbox_remap_session import pending,recover
    if pending(path):recover(path,preserve_current=True,valid=valid)
    check()
    from temporary_remap import release,recover_previous
    release(path)  # All device jobs have stopped; make the durable journal recoverable.
    errors=recover_previous([path],valid=valid)
    if errors:raise RuntimeError(' · '.join(errors))
    check()
    snapshot=device_operation(path,lambda c:c.read(),valid)
    check()
    require(snapshot.firmware)
    profile=snapshot.profile;index=profile.get('index')
    if 'index' in profile and index is None:
        return RecoveryResult(path,restored_saved_profile=False)
    if type(index) is not int or not 0<=index<32:
        raise RuntimeError('현재 저장 슬롯을 확인할 수 없어 임의의 프로필을 불러오지 않았습니다.')
    def reload(c):
        from common_remap import CommonRemap
        from firmware_compat import require_schema
        common=CommonRemap(c);info=common.info(index)
        if not info['valid']:raise RuntimeError('현재 슬롯의 저장본이 없습니다.')
        require_schema(snapshot.firmware,info['version'])
        saved=common.body(index)
        if c.read()!=snapshot:raise RuntimeError('복구 중 프로필/리맵 변경 · 불러오기를 중단했습니다.')
        raw=common.packet(9,bytes([index]),bytes([index]),allow_deferred=True)
        if raw[5] not in (0,1):raise RuntimeError('USB 연결 준비 응답을 확인할 수 없습니다.')
        loaded=common.body(None)
        schema=bytes.fromhex(loaded['fields']['0'])[0];require_schema(snapshot.firmware,schema)
        expected=dict(fields=dict(saved['fields']),effects=saved['effects'])
        if info['version']==19 and schema==20:
            expected['fields']['0']=loaded['fields']['0']
            expected['fields']['13']=(bytes([1])+bytes(7)).hex()
        if loaded!=expected:raise RuntimeError('저장 프로필과 불러온 설정이 다릅니다. 추가 쓰기를 중단했습니다.')
        return bool(raw[5])
    reconnect=device_operation(path,reload,valid)
    check()
    current=device_operation(path,lambda c:c.read(),valid)
    if current.profile.get('index')!=index or current.profile.get('name')!=profile.get('name'):
        raise RuntimeError('저장된 프로필 불러오기 검증 실패 · 다시 복구하세요.')
    if reconnect:
        try:device_operation(path,lambda c:c.reconnect_usb(current),valid)
        except OSError:pass  # Delivery may itself close HID; do not resend.
        returned=wait_for_device(path,valid)
        profile=dict(current.profile)
        if 'edited' in returned.profile:profile['edited']=returned.profile['edited']
        if returned!=replace(current,profile=profile):raise RuntimeError('USB 재연결 후 장치 설정이 달라졌습니다. 다시 조회하세요.')
    else:
        from remap_connection import ensure_connected
        connected=ensure_connected(path,current,valid)
        if not connected.ready:raise RuntimeError(connected.message)
    check()
    return RecoveryResult(path,restored_saved_profile=True)

class Recovery:
    def __init__(self,app):
        from device_read_state import selected_path
        self.app=app;self.path=selected_path(app);self.phase='stop';self.cancel=threading.Event();self.close_requested=False;self._close_cancelled=False
        self.results=queue.Queue();self.thread=None;self.deadline=time.monotonic()+30
        app.recovery_active=True;app.recovery_waiting=False;app.recovery_started=time.monotonic()
        app.device_read_after_stop=False;app.shared_read_pending=False
        app.recovery_detail='복구 요청 접수 · 기존 작업과 오디오·Xbox·입력 테스트 정리 중'
        shortcut=getattr(app,'shortcut',None)
        errors=[]
        actions=[('오디오',app.stop),('Xbox',app.xbox.disable),('입력 테스트',app.remap_panel.stop_preview)]
        if shortcut is not None:actions.insert(0,('단축키',shortcut.stop))
        for label,action in actions:
            try:action()
            except Exception as exc:errors.append(label+': '+str(exc))
        if errors:
            self.cancel.set();self.failure=' · '.join(errors);self.phase='error_wait'
            self.notice('복구 정리 요청 실패 · '+self.failure+' · 기존 작업 종료를 기다립니다.',True)
        self.tick()
    def cancel_for_close(self):
        # Latch synchronously, before nested shutdown dialogs can cancel Close.
        self.close_requested=True;self._close_cancelled=True;self.cancel.set()
    def notice(self,text,waiting=False):
        self.app.recovery_detail=text;self.app.recovery_waiting=waiting;self.app.status.set(text)
    def again(self,ms=100):self.app.root.after(ms,self.tick)
    def closing_requested(self):
        # Unified shutdown first sets intent, then waits for native owners
        # before setting App.closing. Latch cancellation so cancelling the UI
        # close request cannot revive writes from this old recovery.
        if self.app.closing or getattr(self.app,'_close_requested',False) or getattr(self,'close_requested',False):
            self.cancel.set();self._close_cancelled=True
        return getattr(self,'_close_cancelled',False)
    def drain_cancelled_close(self):
        self.cancel.set()
        thread=getattr(self,'thread',None)
        if thread is not None and thread.is_alive():
            self.app.recovery_active=True;self.app.recovery_waiting=True
            self.phase='close_wait';self.again(100);return
        self.app.recovery_active=False;self.app.recovery_waiting=False;self.phase='done'
        if not self.app.closing and not getattr(self.app,'_close_requested',False):
            self.notice('이전 연결 복구는 종료 요청으로 취소되었습니다. 필요한 경우 연결 복구를 다시 요청하세요.')
    def finish(self,error):
        if self.closing_requested():self.drain_cancelled_close();return
        app=self.app;app.recovery_active=False;app.recovery_waiting=False;self.phase='done'
        if app.closing:return
        app.device_read_retry_pending=False;app.shared_read_pending=False
        app.studio_window.invalidate();app.remap_panel.invalidate_snapshot()
        self.notice('복구 중단 · '+str(error)+' · 기록 보존. 연결 확인 후 연결 복구를 다시 누르세요.')
    def refresh(self,result):
        if self.closing_requested():self.drain_cancelled_close();return
        app=self.app
        self.path=result.path
        self.restored_saved_profile=result.restored_saved_profile
        self.phase='refresh';self.refresh_started=False
        self.deadline=time.monotonic()+60
        app.recovery_active=False
        app.remap_panel.revert();app.remap_panel.invalidate_snapshot();app.unsupported_remap=None
        worker=app.xbox.worker
        if getattr(worker,'path',None) in (None,self.path):
            worker.run_error=None
            clear=getattr(worker,'clear_cleanup_kinds',None)
            if callable(clear):clear({'remap','hide','access','backend'})
        app.shared_read_pending=True;app.device_read_retry_pending=False
        message='저장된 프로필 복원 완료' if self.restored_saved_profile else NO_SAVED_SLOT
        self.notice(message+' · 현재 설정을 다시 읽습니다.')
        # Reset already performed recovery. This stage must only read the same
        # device, not run all journals again or select another connected Pico.
        self.begin_refresh()
    def begin_refresh(self):
        if self.closing_requested():self.drain_cancelled_close();return
        # A unified stop also drains desktop/audio owners. The successful
        # reset callback can arrive before that next poll; wait rather than
        # bypass its gate or losing this one-shot discovery request.
        pending=getattr(self.app,'output_cleanup_pending',None)
        if callable(pending) and pending():
            if time.monotonic()>=self.deadline:
                self.finish('출력 정리가 확인되지 않아 화면 재조회를 시작하지 못했습니다.');return
            self.again();return
        self.refresh_started=True
        self.app.studio_window.discover(restore=False,preferred_path=self.path)
        if self.app.studio_window.busy:self.again()
        else:self.complete_refresh()
    def complete_refresh(self):
        if self.closing_requested():self.drain_cancelled_close();return
        from device_read_state import selected_path
        app=self.app
        app.shared_read_pending=False
        self.phase='done'
        panel=app.remap_panel
        profile=app.studio_window.profile
        ready=(app.studio_window.connected and selected_path(app)==self.path
               and profile is not None and panel.snapshot is not None and panel.path==self.path
               and all(profile.get(key)==panel.snapshot.profile.get(key) for key in ('index','name')))
        if not ready:panel.invalidate_snapshot()
        if self.restored_saved_profile:
            message='연결 복구 완료' if ready else '프로필 복원 후 화면 조회 미완료'
        else:
            message=NO_SAVED_SLOT+(' · 현재 설정 조회 완료 · 리맵 편집 가능.' if ready else ' · 현재 설정 조회 미완료')
        self.notice(message+(' · 오디오와 Xbox는 직접 시작하세요.' if ready else ' · 연결 상태와 표시된 오류를 확인하세요.'))
    def launch(self):
        if self.closing_requested():self.drain_cancelled_close();return
        self.phase='restore';self.deadline=time.monotonic()+60;self.cancel.clear()
        self.notice('임시 설정 정리 · Studio에 저장된 현재 프로필을 다시 불러옵니다.')
        deadline=self.deadline
        def valid():
            return not self.closing_requested() and not self.cancel.is_set() and time.monotonic()<deadline
        def work():
            try:
                # Retained physical handles must close before recovery opens the device.
                release_retained_outputs(getattr(getattr(self.app,'xbox',None),'worker',None))
                if not valid():raise RuntimeError('복구 취소 · 추가 쓰기를 중단했습니다.')
                self.results.put((reset_device(self.path,valid),None))
            except Exception as exc:self.results.put((None,exc))
        self.thread=threading.Thread(target=work,daemon=True);self.app.recovery_thread=self.thread
        try:self.thread.start()
        except Exception as exc:self.finish(exc);return
        self.again()
    def tick(self):
        try:self._tick()
        except Exception as exc:
            # Do not unlock or launch another restore while an old worker may
            # still be writing. Convert callback failures into a drain-only phase.
            self.cancel.set();self.failure=str(exc);self.phase='error_wait'
            self.app.recovery_active=True
            from remap_diagnostics import log
            log('연결 복구 진행 오류 · 기존 작업 종료 대기: '+self.failure)
            self.notice('복구 진행 오류 · '+self.failure+' · 기존 작업 종료를 확인한 뒤 중단합니다.',True)
            self.again(500)
    def _tick(self):
        app=self.app
        if self.closing_requested():self.drain_cancelled_close();return
        if self.phase=='error_wait':
            from task_exclusion import device_work_active
            thread=getattr(getattr(app,'shortcut',None),'thread',None)
            if (self.thread is not None and self.thread.is_alive()) or device_work_active(app) or app.xbox.worker.alive or app.xbox.busy or (thread is not None and thread.is_alive()):
                self.again(500);return
            self.finish(self.failure);return
        if self.phase in ('refresh','refresh_wait'):
            if self.phase=='refresh' and not getattr(self,'refresh_started',True):
                self.begin_refresh();return
            busy=app.studio_window.busy or app.remap_panel.busy
            if self.phase=='refresh_wait':
                if busy:self.again(500);return
                self.finish('화면 재조회 시간 초과');return
            if time.monotonic()>=self.deadline:
                app.studio_window.cancel_pending();app.shared_read_pending=False
                app.recovery_active=True;self.phase='refresh_wait'
                self.notice('복구 후 조회 응답 없음 · 추가 작업 차단, 기존 조회 종료 대기',True)
                self.again(500);return
            if not busy and not getattr(app,'shared_read_pending',False):
                self.complete_refresh()
                return
            self.again();return
        if self.phase=='stop':
            from task_exclusion import device_work_active
            shortcut=getattr(app,'shortcut',None)
            shortcut_ready=shortcut is None or shortcut.finish_stop() is not False
            # The unified coordinator may retain an ended audio owner. Its
            # audio-only gate avoids the circular desktop/recovery barrier.
            audio_pending=getattr(app,'audio_cleanup_pending',None)
            audio_pending=audio_pending() if callable(audio_pending) else app.engine is not None
            if audio_pending or not shortcut_ready or app.remap_panel.stop_preview() is False or device_work_active(app) or app.xbox.worker.alive or app.xbox.busy:
                if time.monotonic()>=self.deadline:
                    from task_exclusion import recovery_blockers
                    self.notice('복구 대기 · '+recovery_blockers(app)+' 응답 없음. 기존 작업 종료 전에는 새 쓰기를 시작할 수 없습니다. 응답이 돌아오면 자동 진행하며, 계속 멈춰 있으면 USB 재연결 또는 프로그램 재실행이 필요합니다.',True)
                self.again(500);return
            self.launch();return
        if self.phase=='absent':self.launch();return
        if self.phase!='restore':return
        expired=self.cancel.is_set() or time.monotonic()>=self.deadline
        try:result,error=self.results.get_nowait()
        except queue.Empty:
            if expired and not self.cancel.is_set():
                self.cancel.set();self.notice('복구 시간 초과 · 추가 쓰기 중단 요청. 드라이버 응답을 기다립니다. USB 재연결 또는 프로그램 재실행이 필요할 수 있습니다.',True)
            self.again(500);return
        if expired:
            self.finish('복구 시간 초과 · 현재 설정을 다시 확인해야 합니다.')
        elif isinstance(error,DeviceAbsent):
            self.phase='absent';self.notice(str(error),True);self.again(3000);return
        elif error is not None:
            self.finish(error)
        else:
            self.refresh(result)

def request(app):
    if app.closing or getattr(app,'_close_requested',False):return
    # Explicit recovery has a narrower entry gate than normal device controls:
    # retained failure records must not block the operation that repairs them.
    output_gate=getattr(app,'output_recovery_reason',None)
    if not callable(output_gate):output_gate=getattr(app,'output_management_reason',None)
    if callable(output_gate):
        reason=output_gate()
        if reason:app.status.set(reason);return
    controller=getattr(app,'recovery_controller',None)
    thread=getattr(controller,'thread',None)
    if getattr(app,'recovery_active',False) or getattr(controller,'phase',None) in ('refresh','refresh_wait') or thread is not None and thread.is_alive():
        app.status.set(getattr(app,'recovery_detail','복구 진행 중'));return
    try:app.recovery_controller=Recovery(app)
    except Exception as exc:
        app.recovery_active=False;app.recovery_waiting=False;app.status.set('연결 복구 시작 실패 · '+str(exc))
