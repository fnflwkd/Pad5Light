"""Opt-in, bounded field evidence. Nothing here drives a pad or a game."""
from bisect import bisect_left
from collections import Counter, defaultdict, deque
from pathlib import Path
import platform
import re
import subprocess
import sys
import threading
import time


active = None
LIMIT = 24000
MATCH_MS = 150
_faults = deque(maxlen=64)
_fault_lock = threading.Lock()
_fault_file_lock = threading.Lock()


def describe_error(exc):
    # Device paths, serials and process/file names can occur in library errors.
    text = str(exc)
    safe = re.fullmatch(r'(?:APEX|HID|Switch) [A-Za-z0-9_ (),.:-]{1,150}', text)
    if not safe:
        safe = re.fullmatch(r'(?:read error|write error|open failed|neutral command unconfirmed|'
                            r'handle close unconfirmed|capture close unconfirmed)', text, re.I)
    stack = []
    tb = exc.__traceback__
    while tb:
        code = tb.tb_frame.f_code
        module = tb.tb_frame.f_globals.get('__name__','')
        if module in ('switch_haptics','apex_haptics','apex_rumble','apex_rumble_protocol',
                      'apex_game_mix','hid_haptics_backend','xinput_capture',
                      'studio_pipeline','studio_runtime','process_capture'):
            stack.append(f'{module}.{code.co_name}:{tb.tb_lineno}')
            if safe is None and text in code.co_consts and len(text) <= 160:
                # A complete literal from this function contains no user/device identifiers.
                safe = True
        tb = tb.tb_next
    return dict(type=type(exc).__name__, detail=text if safe else None,
                errno=getattr(exc,'errno',None), winerror=getattr(exc,'winerror',None), stack=stack)


def publish_fault(route, target, fault):
    with _fault_lock:
        _faults.append((route, fault))
    rec = active
    if rec and route == rec.route and target == rec.target:
        with rec.lock:
            if not rec.closed:
                if fault.get('stage') == 'cleanup_result':
                    rec.mark('backend_cleanup', cleanup=fault)
                else:
                    rec.mark('backend_fault', fault=fault)


def flush_faults(directory):
    # Manual export and the desktop's periodic writer must see the same order.
    with _fault_file_lock:
        _flush_faults(directory)


def _flush_faults(directory):
    from driver_state import atomic_json
    import json
    with _fault_lock:
        if not _faults:
            return
        pending = list(_faults)
        _faults.clear()
    for index, (route, fault) in enumerate(pending):
        try:
            path = directory / f'last-hid-error-{route}.json'
            try:
                previous = json.loads(path.read_text(encoding='utf-8'))
            except (FileNotFoundError, ValueError, UnicodeError):
                previous = {}
            if not isinstance(previous, dict):
                previous = {}
            report = dict(schema=1, route=route, windows=platform.version())
            if fault.get('stage') == 'discovery':
                previous.update(report, discovery=fault)
                previous.setdefault('errors', [])
                atomic_json(path, previous)
                continue
            if 'discovery' in previous:
                report['discovery'] = previous['discovery']
            same_session = previous.get('session') == fault['session']
            if fault.get('stage') == 'cleanup_result':
                if same_session:
                    atomic_json(path, dict(previous, cleanup=fault))
                continue
            if same_session and 'cleanup' in previous:
                report['cleanup'] = previous['cleanup']
            errors = previous.get('errors', []) if same_session else []
            # Preserve the first failure as well as recent cleanup retries.
            if not isinstance(errors,list):
                errors = []
            if len(errors)>7:
                errors = errors[:1]+errors[-6:]
            atomic_json(path,dict(report, session=fault['session'], errors=[*errors, fault]))
        except OSError:
            with _fault_lock:
                _faults.extendleft(reversed(pending[index:]))
            raise


class FaultWriter:
    """One automatic write at a time, including errors arriving during Stop."""
    def __init__(self, directory):
        self.directory = directory
        self.thread = None
        self.error = None

    def poll(self, closing):
        if self.thread is not None and self.thread.is_alive():
            return True
        with _fault_lock:
            pending = bool(_faults)
        if not pending or closing and self.error:
            return False

        def write():
            try:flush_faults(self.directory)
            except Exception as exc:self.error = exc

        self.error = None
        try:
            self.thread = threading.Thread(target=write, name='hid-fault-save', daemon=False)
            self.thread.start()
        except Exception as exc:
            self.error = exc
            return False
        return True


def utc_ms():
    return time.time_ns() // 1_000_000


def record_sent(route, target, signature):
    """A diagnostic failure after HID write must never block neutral or disable."""
    rec = active
    if rec is not None and rec.route == route and rec.target == target:
        try:
            rec.sent(signature)
        except Exception:
            if isinstance(rec, Recording):
                rec.signature_errors += 1


class Recording:
    def __init__(self, route, target, settings, model, game):
        self.route = route
        self.target = target.copy()
        self.settings = {k: v for k, v in settings.items() if k != 'output_device'}
        self.model, self.game = model[:100], game[:100]
        self.start = utc_ms()
        self.started = time.monotonic()
        self.own = []
        self.observed = []
        self.events = []
        self.overflow = 0
        self.signature_errors = 0
        self.lock = threading.Lock()
        self.closed = False
        self.observer = 'off'
        self.counters = {}
        self.process = self.thread = None

    def sent(self, signature):
        with self.lock:
            if not self.closed:
                if len(self.own) < LIMIT:
                    self.own.append((utc_ms(), signature))
                else:
                    self.overflow += 1

    def mark(self, kind, **details):
        if len(self.events) < 1024:
            self.events.append(dict(ms=utc_ms()-self.start, kind=kind, **details))

    def observe_usb(self):
        root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent / 'build'))
        helper = root / 'native' / 'RumbleProbe.exe'
        try:
            self.process = subprocess.Popen(
                [str(helper), 'apex' if self.route == 'apex6pro' else 'switch'],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding='ascii', creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError as exc:
            self.observer = f'helper_unavailable:{getattr(exc, "winerror", None) or exc.errno}'
            return
        self.observer = 'starting'
        try:
            reader = threading.Thread(target=self._read, name='rumble-usb-reader', daemon=False)
            reader.start()
        except Exception:
            self.observer = 'reader_start_failed'
            raise
        self.thread = reader  # Only a successfully started reader is joinable.

    def _read(self):
        try:
            with self.process.stdout as output:
                for line in output:
                    fields = line.split()
                    if fields == ['READY']:
                        self.observer = 'observing'
                    elif fields[:1] == ['E']:
                        self.observer = '_'.join(fields)
                    elif fields[:1] == ['END'] and len(fields) == 4:
                        self.counters = dict(zip(('usb_out_transfers', 'candidate_drops', 'etw_lost'),
                                                 map(int, fields[1:])))
                        if self.observer == 'observing':
                            self.observer = 'finished'
                    elif fields[:1] == ['P'] and len(fields) == 5 and len(self.observed) < LIMIT:
                        _, stamp, target_id, kind, sig = fields
                        if len(sig) == {'A': 64, 'S': 20, 'X': 4}.get(kind):
                            self.observed.append((int(stamp), int(target_id), kind, bytes.fromhex(sig)))
        except (OSError, ValueError):
            self.observer = 'helper_read_failed'
        finally:
            try:
                result = self.process.wait()
            except OSError:
                self.observer = 'helper_exit_unconfirmed'
            else:
                if self.observer in ('starting', 'observing') or (result and self.observer == 'finished'):
                    self.observer = 'helper_incomplete'

    def finish(self):
        with self.lock:
            self.closed = True
        if self.process and not self.process.stdin.closed:
            self.process.stdin.close()  # EOF asks the helper to flush and stop its own ETW session.

    def finish_observer(self):
        """Off Tk. Retain the child until its output drains and exit is confirmed."""
        self.finish()
        if self.thread is not None:
            self.thread.join()
        child = self.process
        if child is not None:
            if not child.stdout.closed:
                # If reader creation failed, EOF still triggers a final flush.
                # Drain it to avoid a full stdout pipe blocking the child's exit.
                with child.stdout as stream:
                    for _ in stream:
                        pass
            if child.wait() is None:
                raise RuntimeError('USB 관찰 도우미 종료 미확인')
            self.process = None

    def report(self):
        # Call after finish() and observer thread completion, without holding the audio writer.
        by_sig = defaultdict(list)
        bins = {}
        for stamp, sig in self.own:
            by_sig[sig].append(stamp)
            second = (stamp-self.start)//1000
            entry = bins.setdefault(second, dict(writes=0, nonneutral=0))
            entry['writes'] += 1
            if not neutral(sig):
                entry['nonneutral'] += 1
                if len(sig) == 10:
                    entry['switch_rumble_example'] = sig[2:].hex()
                else:
                    peak = max(abs(i-128) for i in sig[5:29])
                    entry['apex_peak'] = max(peak, entry.get('apex_peak', 0))
        for stamps in by_sig.values():
            stamps.sort()
        matches = defaultdict(set)
        def nearby(stamp, sig):
            stamps = by_sig.get(sig, ())
            i = bisect_left(stamps, stamp-MATCH_MS)
            return i < len(stamps) and stamps[i] <= stamp+MATCH_MS
        for stamp, target, kind, sig in self.observed:
            if kind != 'X' and nearby(stamp, sig) and not neutral(sig):
                # Sequence numbers alone do not establish a distinct calibration point.
                matches[target].add(sig[2:] if kind == 'S' else sig)
        candidates = [target for target, signatures in matches.items() if len(signatures) >= 3]
        bus = []
        if len(candidates) == 1:
            for stamp, target, kind, sig in self.observed:
                if target != candidates[0]:
                    continue
                matched = kind != 'X' and nearby(stamp, sig)
                row = dict(ms=stamp-self.start, protocol={'A':'apex_grip','S':'switch_hid',
                           'X':'xusb_rumble_candidate'}[kind], matches_app_write=matched)
                if kind == 'X':
                    row.update(low=sig[0], high=sig[1])
                elif kind == 'S':
                    row.update(report_id=sig[0], sequence=sig[1], rumble=sig[2:].hex())
                else:
                    row.update(left_peak=max(abs(i-128) for i in sig[6:29:3]),
                               right_peak=max(abs(i-128) for i in sig[7:29:3]))
                bus.append(row)
        phases = sorted((e['ms'], index, e) for index, e in enumerate(self.events) if e['kind']=='output')
        counts = defaultdict(Counter)
        seen_active = False
        index = 0
        phase = 'unknown'
        for row in sorted(bus, key=lambda r: r['ms']):
            while index < len(phases) and phases[index][0] <= row['ms']:
                state = phases[index][2]
                if state['phase']=='running' and state['active']==self.route:
                    phase, seen_active = 'audio_running', True
                elif state['phase']=='stopped' and state['active'] is None:
                    phase = 'after_stop' if seen_active else 'before_start'
                else:
                    phase = 'transition_or_error'
                index += 1
            counts[phase]['app_match' if row['matches_app_write'] else 'unmatched'] += 1
        return dict(schema=1, route=self.route, device_name=self.target.get('name','')[:100],
                    model=self.model, game=self.game, windows=platform.version(),
                    vid=self.target.get('vid', 0x37d7 if self.route=='apex6pro' else 0x057e),
                    pid=self.target.get('pid', 0x2502 if self.route=='apex6pro' else 0x2009),
                    settings=self.settings, started_utc_ms=self.start, events=self.events,
                    app_writes_per_second=bins, app_writes_dropped=self.overflow,
                    app_write_record_errors=self.signature_errors,
                    observer=self.observer, counters=self.counters,
                    candidate_counts=dict(Counter(row[2] for row in self.observed)),
                    binding=('unique_waveform_match' if len(candidates)==1 else
                             'ambiguous' if candidates else 'not_established'),
                    observed_output=bus, observed_by_phase=dict(counts), game_process_attribution='unavailable')


def neutral(sig):
    if len(sig) == 10:
        return sig[2:] == bytes.fromhex('0001404000014040')
    return sig[5:29] == bytes([128])*24
