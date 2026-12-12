"""Bounded host telemetry and the locally retained XInput fault snapshot."""
from collections import deque
from dataclasses import fields, is_dataclass
from functools import lru_cache
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from uuid import uuid4

from driver_state import atomic_json


BLOCK = 128
EVENT_LIMIT = 32768
TAIL_LIMIT = 128
FILE_LIMIT = 12 * 1024 * 1024


def finite_or_none(value):
    # Keep strict JSON usable even when the fault itself is a malformed number.
    return value if value is not None and math.isfinite(value) else None


def settings_values(settings):
    if not is_dataclass(settings):
        return {}
    values = {}
    for field in fields(settings):
        value = getattr(settings, field.name)
        if type(value) in (int, bool) or type(value) is float and math.isfinite(value):
            values[field.name] = value
        elif type(value) is str and value in ('normal', 'hard', 'soft'):
            values[field.name] = value
    return values


def exception_fields(exc):
    # Exception messages can contain usernames, full paths and device identifiers.
    stack = []
    tb = exc.__traceback__
    while tb:
        module = tb.tb_frame.f_globals.get('__name__', '')
        if module in ('xinput_engine', 'xinput_output', 'xinput_capture', 'process_audio',
                      'xinput_pipeline', 'studio_pipeline', 'studio_runtime'):
            stack.append(f'{module}.{tb.tb_frame.f_code.co_name}:{tb.tb_lineno}')
        tb = tb.tb_next
    return dict(exception=type(exc).__name__, errno=getattr(exc, 'errno', None),
                winerror=getattr(exc, 'winerror', None), api_code=getattr(exc, 'code', None), stack=stack[-8:])


@lru_cache(maxsize=2)
def build_identity(app):
    frozen = bool(getattr(sys, 'frozen', False))
    info = dict(app=app, build='frozen' if frozen else 'source', python=sys.version.split()[0])
    if sys.platform == 'win32':
        info['windows_build'] = sys.getwindowsversion().build
    if frozen:
        name = 'unified-build-inputs.json' if app == 'Pad5Light' else 'xinput-build-inputs.json'
        try:
            info['build_inputs_sha256'] = sha256((Path(sys._MEIPASS) / name).read_bytes()).hexdigest()
        except OSError:
            pass
    else:
        root = Path(__file__).resolve().parent
        for name in ('xinput_engine.py', 'xinput_diagnostics.py', 'xinput_capture.py', 'xinput_output.py',
                     'xinput_receiver.py', 'process_audio.py', 'native/ProcessCapture.cs',
                     'build/native/RumbleProbe.exe', 'ProcessCapture.exe'):
            try:
                info.setdefault('source_tree_sha256', {})[name] = sha256((root / name).read_bytes()).hexdigest()
            except OSError:
                continue
        try:
            info['checkout_head'] = subprocess.check_output(
                ['git', 'rev-parse', 'HEAD'], cwd=root, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=2, text=True).strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return info


def event_window(blocks, marker, session=None):
    return [dict(ms_before_marker=round((marker-row['qpc'])*1000, 2), **row)
            for block in blocks for row in block if marker-60 <= row['qpc'] <= marker
            and (session is None or row.get('session') == session)]


def _save_fault(path, report):
    """Keep one owned staging file, including across an interrupted process."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(path.suffix + '.pending')
    guard = path.with_suffix(path.suffix + '.lock')
    # Keep the guard's directory entry stable. Closing the handle releases its
    # OS lock on success, an exception, or process exit. Readers only open path.
    with guard.open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        pending.unlink(missing_ok=True)
        atomic_json(path, report, allow_nan=False, staging_path=pending)


class XInputDiagnostics:
    """One rolling ring, one replaceable pending save, and one durable file per app."""
    def __init__(self, directory, app='XInputLight', *, clock=time.perf_counter):
        self.path = Path(directory) / 'last-xinput-error.json'
        self.app = app
        self.clock = clock
        self.changed = threading.Condition()
        self.blocks = deque()
        self.tail = []
        self.evicted = 0
        self.latest = self.pending = self.worker = None
        self.last_session = None
        self.sessions = self.sequence = self.unsaved_replaced = self.write_failures = 0
        self.writing = False
        self.saved = self.saved_report = self.in_flight = None
        self.queue_dropped = 0
        self.error = None

    def _blocks(self):
        return (*self.blocks, tuple(self.tail))

    def _append(self, row):
        if not self.tail and len(self.blocks) == EVENT_LIMIT // BLOCK:
            self.blocks.popleft()
            self.evicted += BLOCK
        self.tail.append(row)
        if len(self.tail) == BLOCK:
            self.blocks.append(tuple(self.tail))
            self.tail = []

    def record(self, kind, slot, **values):
        with self.changed:
            self._append(dict(qpc=self.clock(), kind=kind, slot=slot, **values))

    def recent_snapshot(self, marker=None):
        with self.changed:
            marker = self.clock() if marker is None else marker
            return marker, self._blocks(), self.evicted

    def manual_window(self):
        with self.changed:
            return self.recent_snapshot(), self.last_session.observer if self.last_session else None

    def recent(self, marker=None, *, snapshot=None):
        marker, blocks, evicted = snapshot if snapshot is not None else self.recent_snapshot(marker)
        return dict(schema=2, route='xinput', marked_unix=time.time()-(self.clock()-marker),
                    window_seconds=60, ring_evicted=evicted, events=event_window(blocks, marker))

    def begin(self, slot, metadata, generation=None):
        with self.changed:
            self.sequence += 1
            trace = SessionTrace(self, slot, metadata, self.sequence if generation is None else generation)
            self.last_session = trace
            self.sessions += 1
            self._start_writer()
            return trace

    def _start_writer(self):
        if self.worker is None:
            try:
                worker = threading.Thread(target=self._write, name='xinput-fault-save', daemon=True)
                worker.start()
                self.worker = worker
            except Exception as exc:
                self.error = type(exc).__name__
                self.write_failures += 1

    def _schedule(self, trace):
        if self.latest is trace:
            trace.revision += 1
            self.pending = trace
            self.changed.notify_all()

    def _write(self):
        while True:
            with self.changed:
                while self.pending is None and self.sessions:
                    self.changed.wait()
                if self.pending is None:
                    self.worker = None
                    self.changed.notify_all()
                    return
                trace, self.pending = self.pending, None
                snapshot = trace.snapshot_locked()
                key = (trace.session, trace.revision)
                self.writing = True
                self.in_flight = key
            try:
                report = self._report(snapshot, 'saved')
                _save_fault(self.path, report)
            except Exception as exc:
                with self.changed:
                    self.error = type(exc).__name__
                    self.write_failures += 1
            else:
                with self.changed:
                    previous_report = self.saved_report
                    self.saved = key
                    self.saved_report = report
                    self.error = None
                del previous_report  # Releasing a full JSON tree can run many decrefs.
            finally:
                with self.changed:
                    self.writing = False
                    self.in_flight = None
                    self.changed.notify_all()

    @property
    def saving(self):
        with self.changed:
            return self.writing or (self.worker is not None and self.pending is not None)

    def shutdown_detail(self):
        with self.changed:
            if self.last_session is None:
                return ''
            observer = self.last_session.observer
            child = getattr(observer, 'process', None)
            reader = getattr(observer, 'thread', None)
            return (f'xinput_session={self.last_session.session} generation={self.last_session.generation} '
                    f'helper_pid={getattr(child, "pid", None)} reader_alive={bool(reader and reader.is_alive())} '
                    f'fault_queue={int(self.pending is not None)} writing={self.writing} '
                    f'save_error={self.error} unsaved_replaced={self.unsaved_replaced}')

    def ui_poll(self):
        """Record Tk progress without adding a timer or doing any I/O."""
        with self.changed:
            trace = self.last_session
            if trace and not trace.ended and trace.first is None:
                cpu = time.thread_time()
                trace.stage('ui', 'poll', thread_cpu_s=cpu)
                trace.record('ui_poll', thread_cpu_s=cpu)

    def save_message(self):
        with self.changed:
            trace = self.latest
            if trace is None:
                return ''
            if self.saved == (trace.session, trace.revision):
                return '마지막 오류 자동 저장 완료'
            if self.error:
                return '마지막 오류 자동 저장 실패 · 내보내기로 다시 저장하세요.'
            return '마지막 오류 자동 저장 중…'

    def last_report(self):
        """Worker-only. An unsaved in-memory fault remains available for manual export."""
        with self.changed:
            trace = self.latest
            if trace:
                if self.saved == (trace.session, trace.revision):
                    return self.saved_report
                snapshot = trace.snapshot_locked()
                state = 'failed' if self.error else 'pending'
                if state == 'failed':
                    self.pending = trace
                    self._start_writer()
                    self.changed.notify_all()
        if trace:
            return self._report(snapshot, state)
        try:
            with self.path.open('rb') as stream:
                raw = stream.read(FILE_LIMIT + 1)
        except FileNotFoundError:
            return None
        if len(raw) > FILE_LIMIT:
            raise ValueError('마지막 오류 기록의 파일 크기 제한 초과')
        result = json.loads(raw)
        if result.get('record_kind') != 'last_fault' or result.get('route') != 'xinput':
            raise ValueError('XInput 오류 기록 형식 확인 실패')
        return result

    def _report(self, snapshot, state):
        data, blocks, tail, observer = snapshot
        marker = data['marker_qpc']
        events = event_window(blocks, marker, data['session'])
        receiver = receiver_window(observer, marker, events)
        report = dict(data, schema=3, route='xinput', record_kind='last_fault', window_seconds=60,
                      build=build_identity(self.app), events=events, receiver=receiver, auto_save=state,
                      after_fault=[dict(ms_after_fault=round((row['qpc']-marker)*1000, 2), **row) for row in tail],
                      file_events_dropped=0, file_observations_dropped=0)
        # The worker enforces a byte limit independently of event counts/encoding.
        while len(json.dumps(report, ensure_ascii=False).encode('utf-8')) > FILE_LIMIT:
            rows, count = ((events, 'file_events_dropped') if len(events) >= len(receiver['observations'])
                           else (receiver['observations'], 'file_observations_dropped'))
            if not rows:
                raise ValueError('진단 메타데이터 크기 제한 초과')
            drop = (len(rows)+1)//2
            del rows[:drop]
            report[count] += drop
        return report


class SessionTrace:
    def __init__(self, log, slot, metadata, generation):
        self.log, self.slot = log, slot
        self.session = uuid4().hex
        self.generation = generation
        self.metadata = metadata
        self.progress = {}
        self.observer = self.first = self.before = None
        self.faulted = threading.Event()
        self.after = deque(maxlen=TAIL_LIMIT)
        self.after_dropped = self.revision = 0
        self.ended = False

    def record(self, kind, **values):
        with self.log.changed:
            row = dict(qpc=self.log.clock(), kind=kind, slot=self.slot, session=self.session, **values)
            self.log._append(row)
            if self.first is not None:
                self.after_dropped += len(self.after) == TAIL_LIMIT
                self.after.append(row)
                self.log._schedule(self)

    def stage(self, worker, stage, **values):
        with self.log.changed:
            self.progress[worker] = dict(stage=stage, qpc=self.log.clock(),
                                         tid=threading.get_native_id(), **values)

    def fault(self, reason, **values):
        with self.log.changed:
            if self.first is None:
                self.marker = self.log.clock()
                self.wall = time.time()
                self.first = dict(reason=reason, **values)
                # Publish the stop signal with the first cause. The writer's
                # zero events take this same log lock and therefore follow it.
                self.faulted.set()
                self.at_fault_metadata = self.metadata.copy()
                self.at_fault = self.progress.copy()
                self.ring_evicted = self.log.evicted
                self.before = self.log._blocks()
                old = self.log.latest
                if old and self.log.saved != (old.session, old.revision):
                    self.log.unsaved_replaced += 1
                    if self.log.pending is old and self.log.in_flight != (old.session, old.revision):
                        self.log.queue_dropped += 1
                self.log.latest = self
                if self.observer is not None:
                    try:
                        self.observer.pin(self.marker)
                    except Exception as exc:
                        self.at_fault_metadata['usb_pin_error'] = type(exc).__name__
                self.log._schedule(self)
            else:
                self.record('additional_fault', reason=reason, **values)

    def checkpoint(self):
        with self.log.changed:
            if self.first is not None:
                self.log._schedule(self)
                if self.ended:
                    self.log._start_writer()

    def finish(self):
        with self.log.changed:
            self.ended = True
            self.log.sessions -= 1
            self.checkpoint()
            self.log.changed.notify_all()

    def snapshot_locked(self):
        return (dict(session=self.session, generation=self.generation, incident=self.session,
                     marker_qpc=self.marker, marked_unix=self.wall, pid=os.getpid(), slot=self.slot,
                     metadata=self.at_fault_metadata, first_fault=self.first, progress_at_fault=self.at_fault,
                     ring_evicted=self.ring_evicted, after_fault_dropped=self.after_dropped,
                     unsaved_incidents_replaced=self.log.unsaved_replaced, queued_revisions_replaced=self.log.queue_dropped,
                     revision=self.revision,
                     previous_save_error=self.log.error, write_failures=self.log.write_failures),
                self.before, tuple(self.after), self.observer)


def receiver_window(observer, marker, events):
    if observer is not None:
        try:
            return observer.report(marker, events)
        except Exception as exc:
            return dict(status='receiver_report_failed', error=type(exc).__name__,
                        target_binding='unverified', observations=[])
    return dict(status='not_started', target_binding='unverified', observations=[])


default_log = XInputDiagnostics(Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'XInputLight')
