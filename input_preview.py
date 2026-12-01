"""Opt-in USB output preview. Never changes device settings or injects input."""
import threading
import time
from collections import deque
from remapping import BUTTONS
from touch_click import TouchClick
from studio_slots import _DEVICE_LOCK

def button_mask(raw):
    if len(raw)!=64 or raw[0]!=1:raise ValueError('Sony USB 입력 형식이 아닙니다.')
    hat=raw[8]&15
    mask=((raw[8]>>4)<<4)|(raw[9]<<8)|((raw[10]&7)<<16)
    for bit,hats in enumerate(((0,1,7),(3,4,5),(5,6,7),(1,2,3))):
        if hat in hats:mask|=1<<bit
    return mask

class InputPreview:
    def __init__(self):
        self.stop_event=threading.Event();self.thread=None
        self.state=(0,'테스트 꺼짐');self.last_received=None;self.error=None;self.path=None;self.pending_device=None
        self.input_lost=False
        self.events=deque(maxlen=128)
    def start(self,path,factory=None):
        if self.stop() is False:raise RuntimeError(self.error or '이전 입력 테스트가 종료 중입니다.')
        if self.thread and self.thread.is_alive():raise RuntimeError('이전 입력 테스트가 종료 중입니다.')
        self.stop_event=threading.Event();self.state=(0,'입력 대기 중');self.events.clear();self.last_received=None;self.error=None;self.path=path
        self.input_lost=False
        self.thread=threading.Thread(target=self.run,args=(path,factory),daemon=True)
        try:self.thread.start()
        except Exception:
            self.thread=None;self.stop_event.set();raise
    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=.3)
        self.state=(0,'테스트 꺼짐');self.last_received=None
        if self.thread and self.thread.is_alive():return False
        if self.pending_device is not None:
            try:self.pending_device.close()
            except Exception as exc:
                self.error='입력 테스트 연결 종료 실패: '+str(exc);return False
            self.pending_device=None
        return True
    def run(self,path,factory):
        device=None
        try:
            if factory is None:
                import hid
                factory=hid.device
            with _DEVICE_LOCK:
                if self.stop_event.is_set():return
                device=factory()
                try:device.open_path(path)
                except OSError:
                    self.input_lost=not self.stop_event.is_set()
                    raise
                if device.set_nonblocking(1)==-1:raise OSError('입력 테스트 비차단 모드 전환 실패')
            last=time.monotonic();previous=0;click=TouchClick()
            while not self.stop_event.wait(.05):
                # Skip a busy configuration transaction rather than delaying it.
                if not _DEVICE_LOCK.acquire(blocking=False):continue
                try:
                    raw=None
                    for _ in range(256):
                        try:report=device.read(64)
                        except OSError:
                            self.input_lost=not self.stop_event.is_set()
                            raise
                        if not report:break
                        mask=button_mask(report)
                        down,half=click.update(report)
                        if down and half is not None:mask|=1<<(23 if half==32 else 24)
                        for i,name in enumerate(BUTTONS):
                            if mask&~previous&(1<<i):self.events.append((time.monotonic(),'✕' if name=='×' else name))
                        previous=mask;raw=report
                    else:raise RuntimeError('입력 큐가 밀려 테스트를 중지했습니다.')
                finally:_DEVICE_LOCK.release()
                if raw:
                    mask=previous;last=time.monotonic();self.last_received=last
                    self.state=(mask,'PC가 받은 패드 입력')
                elif time.monotonic()-last>1:
                    self.input_lost=not self.stop_event.is_set()
                    raise TimeoutError('새 입력 없음 · 입력 테스트를 종료하고 연결을 다시 확인합니다.')
        except Exception as exc:self.error=str(exc);self.state=(0,self.error)
        finally:
            if device:
                try:device.close()
                except Exception as exc:
                    self.pending_device=device
                    self.error=' · '.join(filter(None,(self.error,'입력 테스트 연결 종료 실패: '+str(exc))))
                    self.state=(0,self.error)
            if self.stop_event.is_set():self.state=(0,'테스트 꺼짐');self.last_received=None
