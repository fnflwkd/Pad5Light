"""Rolling Windows UCX observations for XInput incident reports."""
from bisect import bisect_left
from collections import deque
from itertools import chain, islice
from pathlib import Path
import subprocess
import sys
import threading
import time


latest = None
PRE_READY_LIMIT = 256
LATE_LIMIT = 1024
COUNTERS = ('usb_out_transfers', 'candidate_drops', 'etw_lost')


class ReceiverTrace:
    def __init__(self, slot):
        self.slot = slot
        self.started = time.perf_counter()
        self.lock = threading.Lock()
        self.events = deque(maxlen=32768)
        self.evicted_at = None
        self.ring_evicted = 0
        self._pin_marker = None
        self._before = ()
        self._late = None
        self._late_dropped = 0
        self.state = 'starting'
        self.frequency = None
        self.protocol_version = None
        self.pre_ready_drops = 0
        self.cleanup_error = None
        self.exit_code = None
        self.counters = None
        self.process = None
        self.thread = None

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
            self.state = f'helper_unavailable_{getattr(exc, "winerror", None) or exc.errno}'
            return
        try:
            thread = threading.Thread(target=self._read, name='xinput-usb-observer', daemon=True)
            thread.start()
        except Exception:
            self.state = 'reader_start_failed'
            self.stop()
        else:
            self.thread = thread

    def _append(self, tick, target, low, high):
        row = (tick / self.frequency, target, low, high)
        if len(self._before) + len(self.events) >= self.events.maxlen:
            self.ring_evicted += 1
        if len(self.events) == self.events.maxlen:
            self.evicted_at = self.events[0][0]
        self.events.append(row)
        if self._pin_marker is not None and self._pin_marker - 60 <= row[0] <= self._pin_marker:
            self._late_dropped += len(self._late) == self._late.maxlen
            self._late.append(row)

    def pin(self, marker):
        """Detach the first fault's existing ring without scanning it on the output thread."""
        with self.lock:
            if self._pin_marker is not None:
                return
            self._pin_marker = marker
            self._before = self.events
            self.events = deque(maxlen=self._before.maxlen)
            self._late = deque(maxlen=min(LATE_LIMIT, self._before.maxlen))
            self._pin_evicted_at = self.evicted_at
            self._pin_state = self.state
            self._pin_evicted = self.ring_evicted
            self._pin_pre_ready_drops = self.pre_ready_drops

    def _read(self):
        early = deque(maxlen=PRE_READY_LIMIT)
        try:
            with self.process.stdout as stream:
                for line in stream:
                    fields = line.split()
                    with self.lock:
                        if fields[:1] == ['READY']:
                            if (self.state != 'starting' or len(fields) not in (2, 3)
                                    or not fields[1].isdigit() or not 0 < int(fields[1]) < 2**63
                                    or len(fields) == 3 and fields[2] != '2'):
                                self.state = 'invalid_ready'
                                raise ValueError('invalid READY')
                            self.frequency = int(fields[1])
                            self.protocol_version = 2 if len(fields) == 3 else 1
                            self.state = 'observing'
                            while early:
                                self._append(*early.popleft())
                        elif fields[:1] == ['X']:
                            tick, target, low, high = map(int, fields[1:])
                            if (self.state not in ('starting', 'observing') or not 0 <= tick < 2**63
                                    or not 1 <= target <= 64 or not 0 <= low <= 255 or not 0 <= high <= 255):
                                raise ValueError('invalid X')
                            if self.frequency is None:
                                if len(early) == early.maxlen:
                                    self.pre_ready_drops += 1
                                early.append((tick, target, low, high))
                            else:
                                self._append(tick, target, low, high)
                        elif fields[:1] == ['E']:
                            if len(fields) != 3 or fields[1] not in ('start', 'trace') or not fields[2].isdigit():
                                raise ValueError('invalid E')
                            self.state = '_'.join(fields)
                        elif fields[:1] == ['END']:
                            if len(fields) != 4 or not all(n.isdigit() for n in fields[1:]):
                                raise ValueError('invalid END')
                            self.counters = dict(zip(COUNTERS, map(int, fields[1:])))
                            if self.state == 'observing':
                                self.state = 'finished_with_loss' if self.pre_ready_drops else 'finished'
                        else:
                            raise ValueError('unknown helper record')
        except (OSError, ValueError):
            with self.lock:
                if self.state != 'invalid_ready':
                    self.state = 'helper_read_failed'
            # A live helper must receive EOF even if the reader cannot continue.
            self._request_eof()
        finally:
            with self.lock:
                self.pre_ready_drops += len(early)
                if self.state == 'starting':
                    self.state = 'missing_ready'
                elif self.state == 'observing':
                    self.state = 'incomplete'
            try:
                self.exit_code = self.process.wait()
            except OSError as exc:
                self.cleanup_error = type(exc).__name__
            else:
                with self.lock:
                    if self.exit_code and self.state in ('finished', 'finished_with_loss'):
                        self.state = 'helper_exit_failed'

    def _request_eof(self):
        try:
            if not self.process.stdin.closed:
                self.process.stdin.close()
        except OSError as exc:
            self.cleanup_error = type(exc).__name__

    def stop(self, timeout=0.):
        """Request EOF; confirm child and reader exit before releasing the owner."""
        if self.process is None:
            return True
        self._request_eof()
        try:
            if self.thread is None:
                # Reader construction/start failed. Release our unused read end,
                # so even a helper blocked in a full stdout pipe can finish.
                self.process.stdout.close()
            else:
                self.thread.join(timeout)
                if self.thread.is_alive():
                    return False
            self.exit_code = self.process.poll()
            if self.exit_code is None or not self.process.stdin.closed:
                return False
        except OSError as exc:
            self.cleanup_error = type(exc).__name__
            return False
        self.cleanup_error = None
        return True

    def report(self, marker, app_events):
        with self.lock:
            before = self._before
            pinned = self._pin_marker is not None and marker == self._pin_marker
            # Only copy mutable references here. Filter and correlate off the reader lock.
            if pinned:
                current = tuple(self._late)
                evicted_at, ring_evicted = self._pin_evicted_at, self._pin_evicted
                late_dropped = self._late_dropped
                pin_info = dict(state_at_fault=self._pin_state, pre_ready_drops_at_fault=self._pin_pre_ready_drops,
                                delayed_in_window=len(current), delayed_dropped=late_dropped)
            else:
                current = tuple(self.events)
                evicted_at, ring_evicted = self.evicted_at, self.ring_evicted
                late_dropped = 0
                pin_info = {}
            limit = self.events.maxlen
            state, counters = self.state, self.counters
            protocol, frequency, early_drops = self.protocol_version, self.frequency, self.pre_ready_drops
        # After detaching, the ordinary rolling window spans both rings until
        # the new ring fills. Its own evictions never consume the frozen rows.
        skip = 0 if pinned else max(0, len(before) + len(current) - limit)
        truncated = (bool(early_drops or late_dropped) or evicted_at is not None and evicted_at >= marker-60
                     or any(marker-60 <= row[0] <= marker for row in islice(before, skip)))
        rows = chain(islice(before, skip, None), current)
        writes = [e for e in app_events if e['kind']=='XInputSetState' and e['slot']==self.slot
                  and e['result']==0 and e['ms_before_marker'] <= (marker-self.started)*1000]
        times = [-e['ms_before_marker'] for e in writes]
        observations = []
        for stamp, target, low, high in rows:
            if not marker-60 <= stamp <= marker:
                continue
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
                    helper_protocol_version=protocol, qpc_frequency_hz=frequency, pre_ready_drops=early_drops,
                    helper_exit_code=self.exit_code, cleanup_error=self.cleanup_error,
                    ring_evicted=ring_evicted, buffer_truncated=truncated, observations=observations, **pin_info)
