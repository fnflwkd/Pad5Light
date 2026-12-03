"""Rolling Windows UCX observations for XInput incident reports."""
from bisect import bisect_left
from collections import deque
from pathlib import Path
import subprocess
import sys
import threading
import time


latest = None


class ReceiverTrace:
    def __init__(self, slot):
        self.slot = slot
        self.started = time.perf_counter()
        self.lock = threading.Lock()
        self.events = deque(maxlen=32768)
        self.evicted_at = None
        self.state = 'starting'
        self.counters = None
        self.process = None

    def start(self):
        global latest
        latest = self
        root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent / 'build'))
        try:
            self.process = subprocess.Popen(
                [str(root / 'native/RumbleProbe.exe'), 'xinput'],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding='ascii', creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError as exc:
            self.state = f'helper_unavailable_{exc.winerror}'
            return
        threading.Thread(target=self._read, name='xinput-usb-observer', daemon=True).start()

    def _read(self):
        frequency = 0
        try:
            with self.process.stdout as stream:
                for line in stream:
                    fields = line.split()
                    with self.lock:
                        if fields[:1] == ['READY']:
                            frequency = int(fields[1])
                            self.state = 'observing'
                        elif fields[:1] == ['X']:
                            tick, target, low, high = map(int, fields[1:])
                            if len(self.events) == self.events.maxlen:
                                self.evicted_at = self.events[0][0]
                            self.events.append((tick/frequency, target, low, high))
                        elif fields[:1] == ['E']:
                            self.state = '_'.join(fields)
                        elif fields[:1] == ['END']:
                            self.counters = dict(zip(('usb_out_transfers','candidate_drops','etw_lost'),
                                                     map(int, fields[1:])))
                            if self.state == 'observing':
                                self.state = 'finished'
        except (OSError, ValueError, IndexError, ZeroDivisionError):
            with self.lock:
                self.state = 'helper_read_failed'
        finally:
            self.process.wait()
            with self.lock:
                if self.state in ('starting','observing'):
                    self.state = 'incomplete'

    def stop(self):
        if self.process:
            self.process.stdin.close()  # EOF flushes and releases only our ETW session.

    def report(self, marker, app_events):
        with self.lock:
            rows = [r for r in self.events if marker-60 <= r[0] <= marker]
            state, counters = self.state, self.counters
            truncated = self.evicted_at is not None and self.evicted_at >= marker-60
        writes = [e for e in app_events if e['kind']=='XInputSetState' and e['slot']==self.slot
                  and e['result']==0 and e['ms_before_marker'] <= (marker-self.started)*1000]
        times = [-e['ms_before_marker'] for e in writes]
        observations = []
        for stamp, target, low, high in rows:
            offset = (stamp-marker)*1000
            row = dict(ms_before_marker=round(-offset, 2), usb_target=target, low_u8=low, high_u8=high)
            i = bisect_left(times, offset)
            near = min(range(max(0,i-1), min(len(times),i+1)), key=lambda n: abs(times[n]-offset), default=None)
            if near is not None and abs(times[near]-offset) <= 40:
                row['nearest_app_write'] = dict(low_u16=writes[near]['low'], high_u16=writes[near]['high'],
                                               usb_minus_app_ms=round(offset-times[near],2))
            observations.append(row)
        return dict(status=state, app_slot=self.slot, session_start_ms_before_marker=round((marker-self.started)*1000,2),
                    source='Windows UCX USB OUT / 8-byte XUSB rumble candidates', clock='QPC',
                    target_binding='unverified', process_attribution='unavailable', final_counters=counters,
                    buffer_truncated=truncated, observations=observations)
