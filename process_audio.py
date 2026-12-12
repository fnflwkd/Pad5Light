"""Windows per-process loopback helper transport. Fail closed, never full-system fallback."""
import math
import struct
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from cleanup_utils import recover_owners,cleanup_failed_start

HELPER=Path(__file__).with_name('ProcessCapture.exe')

# DS5P used dequeue time. Refuse mixed installations rather than treating that
# clock as the first frame. Only the first double is used for expiry.
PACKET_HEADER = struct.Struct('<idIdd')
DISCONTINUITY, SILENT, TIMESTAMP_ERROR = 1, 2, 4
MAX_AGE = .060

_PENDING=set()  # Keep failed startup/teardown owners available for retry.

def recover_pending():
    return recover_owners(_PENDING)

class ProcessBufferExpired(RuntimeError):
    """The availability poll succeeded, but its oldest packet has expired."""

class ProcessStartupCleanupError(RuntimeError):
    """Carry the retained helper when construction fails before assignment."""

    def __init__(self, stream, failure):
        super().__init__(str(failure))
        self.stream = stream

class ProcessCaptureStream:
    def _init_buffers(self):
        self.lock=threading.Lock(); self.queue=deque(maxlen=8); self.pending=bytearray()
        self.pending_time=0.0
        self.last_read_timing = None
        self.discards = []
        self._parts = deque()
        self.drops=0; self.stale=0; self.messages=deque(maxlen=12)

    def __init__(self,pid,channels=6):
        if channels not in (2,6,8): raise ValueError('게임 캡처 채널은 2, 6 또는 8')
        recover_pending()
        self.cleanup_complete=False
        self.pid,self.channels=pid,channels
        self.closed=False; self.error=None; self.ready=threading.Event()
        self._init_buffers()
        self.child=subprocess.Popen([str(HELPER),str(pid),str(channels)],stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0,creationflags=0x08000000)
        self.reader=None;self.err_reader=None
        try:
            self.reader=threading.Thread(target=self._read,daemon=True); self.reader.start()
            self.err_reader=threading.Thread(target=self._errors,daemon=True); self.err_reader.start()
            if not self.ready.wait(7) or self.error:
                raise RuntimeError('게임 캡처 시작 실패: '+(self.error or '시간 초과')+' / '+' '.join(self.messages))
        except Exception as exc:
            try:
                cleanup_failed_start(self, exc)
            except RuntimeError as failure:
                raise ProcessStartupCleanupError(self, failure) from exc
            raise
    def _errors(self):
        import locale
        try:
            for line in iter(self.child.stderr.readline,b''):
                message = line.decode(locale.getpreferredencoding(False),errors='replace').strip()
                self.messages.append(message)
                if not self.closed and (message == 'TARGET_EXITED' or message.startswith('ERROR ')):
                    self.error = message.split()[0]
        except (OSError,ValueError): pass
    def _exact(self,n):
        parts=bytearray()
        while len(parts)<n:
            data=self.child.stdout.read(n-len(parts))
            if not data: raise EOFError('게임 종료 또는 캡처 프로세스 중단')
            parts.extend(data)
        return bytes(parts)
    def _read(self):
        try:
            magic,ch,rate=struct.unpack('<4sii',self._exact(12))
            if (magic,ch,rate)!=(b'DS5Q',self.channels,48000): raise ValueError('잘못된 게임 캡처 형식 · ProcessCapture.exe 버전 확인')
            self.ready.set()
            previous = 0.
            # Drain through EOF on Stop. A final multichannel write can exceed
            # pipe capacity and the helper joins its writer before exiting.
            while True:
                size,stamp,flags,entered,returned = PACKET_HEADER.unpack(self._exact(PACKET_HEADER.size))
                if size<0 or size>48000*self.channels*2 or size%(self.channels*2): raise ValueError('잘못된 캡처 패킷')
                if not size:
                    continue  # Empty buffers carry no valid QPC or samples.
                if (flags & TIMESTAMP_ERROR or not all(map(math.isfinite, (stamp, entered, returned)))
                        or not previous < stamp <= returned or not 0 < entered <= returned <= time.perf_counter()):
                    raise ValueError('잘못된 게임 캡처 시각')
                previous = stamp
                data=self._exact(size)
                if self.closed:
                    continue
                if flags & SILENT:
                    data = bytes(size)
                timing = dict(helper_flags=flags, getbuffer_enter_qpc=entered,
                              getbuffer_return_qpc=returned, pipe_received_qpc=time.perf_counter())
                with self.lock:
                    if len(self.queue)==self.queue.maxlen:
                        self.drops+=1
                        # Consumer owns pending. Mark the new head across a gap.
                        self.queue.popleft()
                        if self.queue:
                            self.queue[0][2]['queue_gap'] = True
                        else:
                            timing['queue_gap'] = True
                    self.queue.append((stamp,data,timing))
        except Exception as exc:
            if not self.closed and not self.error: self.error=str(exc)
        finally: self.ready.set()
    def _discard(self, stamp, timing, now):
        self.stale += 1
        self.discards.append(dict(timing, original_pcm_qpc=stamp, discarded_qpc=now,
                                  stale_packets=self.stale))

    def get_read_available(self):
        self.discards.clear()  # At most one pending block and the bounded queue per poll.
        if self.error or self.child.poll() is not None:
            self.pending.clear()
            self._parts.clear()
            with self.lock:
                self.queue.clear()
            raise RuntimeError('게임 전용 캡처 중단: '+(self.error or '종료')+' / '+' '.join(self.messages))
        now = time.perf_counter()
        # Only the capture consumer accesses pending. Track packet boundaries
        # even if several small packets supply one read, or a read splits one.
        while self.pending and now-self.pending_time > MAX_AGE:
            count,stamp,timing = self._parts.popleft()
            del self.pending[:count]
            self._discard(stamp, timing, now)
            if self.pending:
                self.pending_time = self._parts[0][1]
        # Max one capture packet in pending plus one 480-frame read fragment.
        with self.lock:
            while len(self.pending)<480*self.channels*2 and self.queue:
                stamp,data,timing=self.queue.popleft()
                if timing.get('helper_flags', 0) & DISCONTINUITY or timing.get('queue_gap'):
                    self.pending.clear()
                    self._parts.clear()
                now = time.perf_counter()
                if now-stamp > MAX_AGE:
                    self._discard(stamp, timing, now)
                    continue
                if not self.pending: self.pending_time=stamp
                self._parts.append((len(data),stamp,timing))
                self.pending.extend(data)
        return len(self.pending)//(2*self.channels)
    def read(self,n,**kwargs):
        if n < 0:
            raise ValueError('게임 캡처 프레임 수 오류')
        count=n*self.channels*2
        stale = self.stale
        if self.get_read_available()<n:
            if self.stale != stale:
                raise ProcessBufferExpired('게임 캡처 패킷 만료')
            raise RuntimeError('게임 캡처 버퍼 부족')
        data=bytes(self.pending[:count]); del self.pending[:count]
        if count:
            # The age check above may have dropped a packet since the caller's
            # availability poll. Pair PCM and its actual oldest contributor.
            self.last_read_timing = dict(self._parts[0][2], original_pcm_qpc=self.pending_time)
            while count:
                size,stamp,timing = self._parts.popleft()
                if count < size:
                    self._parts.appendleft((size-count,stamp,timing))
                count = max(0, count-size)
            if self._parts:
                self.pending_time = self._parts[0][1]
        return data
    def get_input_latency(self): return 0.0 # Not measured; process-mode status marks unknown.
    def stop_stream(self): self.close()
    def close(self):
        if getattr(self,'cleanup_complete',False):return
        self.closed=True  # Stop producing data; this does not mean cleanup finished.
        _PENDING.add(self)
        try:
            try:self.child.stdin.close()
            except (OSError,ValueError):pass
            try:self.child.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                self.child.terminate();self.child.wait(timeout=2)
            for reader in (self.reader,self.err_reader):
                if reader is not None and reader.ident is not None:
                    reader.join(timeout=1)
                    if reader.is_alive():raise RuntimeError('게임 캡처 읽기 스레드 종료 미확인')
            self.child.stdout.close();self.child.stderr.close()
            self.pending.clear()
            self._parts.clear()
            with self.lock:self.queue.clear()
        except Exception as exc:
            raise RuntimeError('게임 캡처 종료 미확인 · 다시 시작하면 정리를 재시도합니다: '+str(exc)) from exc
        self.cleanup_complete=True
        _PENDING.discard(self)
