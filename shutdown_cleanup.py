"""Shutdown-only retry of residual game-capture cleanup; no active polling thread."""
import threading
import queue
from tkinter import messagebox
from pathlib import Path
import os
from driver_state import atomic_json

def record_failure(error):
    path=Path(os.environ['LOCALAPPDATA'])/'DS5Light'/'logs'/'shutdown-error.json'
    try:atomic_json(path,{'error':str(error)})
    except OSError:return False
    return True

def recover_capture_owners():
    from process_audio import recover_pending as recover_process
    from audio import recover_pending as recover_audio
    errors=[]
    for label,action in (('게임 캡처',recover_process),('오디오 출력',recover_audio)):
        try:action()
        except Exception as exc:errors.append(label+': '+str(exc))
    if errors:raise RuntimeError(' · '.join(errors))

class CaptureCleanup:
    def __init__(self,temporary=False):self.jobs=queue.Queue();self.busy=False;self.done=False;self.temporary=temporary;self.cancelled=False
    def finish(self,root):
        if self.done:return True
        if not self.busy:
            if self.temporary:
                from temporary_remap import owned_pending,restore_owned
                pending=owned_pending();recover_pending=lambda:restore_owned(connected_only=True)
            else:
                from process_audio import _PENDING
                from audio import pending_cleanup
                pending=bool(_PENDING) or pending_cleanup()
                recover_pending=recover_capture_owners
            if not pending:self.done=True;return True
            self.busy=True
            def work():
                try:recover_pending();self.jobs.put(None)
                except Exception as exc:self.jobs.put(exc)
            try:threading.Thread(target=work,daemon=True).start()
            except Exception as exc:self.jobs.put(exc)
        try:error=self.jobs.get_nowait()
        except queue.Empty:return False
        self.busy=False
        if error and self.temporary:
            record_failure(error)
            self.done=True
            return True  # Durable journal is retried on the next connection.
        if error:
            saved=record_failure(error)
            note='오류 기록 저장 완료.' if saved else '오류 기록 저장 실패 · 화면 내용을 별도로 보관하세요.'
            detail='재시도: 남은 캡처·오디오 출력 정리\n취소: 종료 취소 (출력은 재시작하지 않으며, 미정리 상태를 보존합니다.)'
            if not messagebox.askretrycancel('오디오 종료 실패',str(error)+'\n'+note+'\n\n'+detail,parent=root):self.cancelled=True
            return False
        self.done=True;return True
