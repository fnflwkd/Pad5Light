"""Engine-scoped intent, physical binding and RAM AH checks outside the DSP loop."""
import threading
import time
from studio_slots import devices, run_device, SnapshotChanged
from device_binding import resolve_hid, select_output
from process_list import process_identity

class DeviceTemporarilyAbsent(OSError):
    """Let the existing bounded legacy reconnect loop wait for re-enumeration."""

class RuntimeGuard:
    RECONNECT_INTERVAL = 30
    def __init__(self, stop, preferred=None, pid=None,expected_process=None):
        self.stop=stop;self.preferred=preferred;self.pid=pid
        self.process=process_identity(pid) if pid else None
        if pid and self.process is None:raise RuntimeError('Process identity unavailable')
        if expected_process is not None and self.process!=expected_process:raise RuntimeError('Selected process changed before capture startup')
        self.identity=None;self.output=None;self.input=None;self.expected_input=None
        self._probe_inputs={}
        self.ah=None;self.last_ah=None;self.profile=None;self.connection='unknown'
        self.error=None;self.revision=0;self.monitor=None;self.closed=threading.Event()
        self.reconnect_waiting=threading.Event()
        self.lock=threading.RLock();self.query_lock=threading.RLock()
    def check(self):
        if self.stop.is_set() or self.closed.is_set():raise KeyboardInterrupt()
    def resolve(self):
        with self.query_lock:return self._resolve()
    def _resolve(self):
        self.check();rows=devices()
        selected=self.identity
        if selected is None and self.preferred is not None:
            matches=[r for r in rows if r['path']==self.preferred]
            selected=matches[0] if len(matches)==1 else {'path':self.preferred}
        row=resolve_hid(rows,selected)
        if row is None:
            # A different connected Pico does not make the selected one present.
            # Keep identity conflicts and ambiguous matches unconfirmed.
            absent=not rows or (self.identity is not None and not any(
                r.get('path')==selected.get('path') or resolve_hid([r],selected) is not None for r in rows))
            with self.lock:
                self.connection='absent' if absent else 'unknown';self.observed_at=time.monotonic()
            if not rows and self.output is not None:
                raise DeviceTemporarilyAbsent('Selected Studio device temporarily absent')
            raise RuntimeError('Selected Studio device absent or ambiguous; refresh selection')
        # Missing properties must not erase previously established identity.
        self.identity=dict(row)
        for key in ('serial_number','container_id'):
            if selected and selected.get(key) and not row.get(key):self.identity[key]=selected[key]
        return row
    def refresh(self):
        with self.query_lock:return self._refresh()
    def wait_for_return(self, waiting):
        """Wait only for a previously bound dongle; no new polling thread."""
        if self.output is None:return
        self.reconnect_waiting.set()
        try:
            while True:
                self.check()
                if self.pid and process_identity(self.pid)!=self.process:
                    raise RuntimeError('Selected process exited or identity changed')
                try:
                    self.resolve()
                    return
                except DeviceTemporarilyAbsent:
                    waiting()
                    self.stop.wait(self.RECONNECT_INTERVAL)
        finally:self.reconnect_waiting.clear()
    def _refresh(self):
        observed_at=time.monotonic()
        row=self.resolve()
        if self.pid and process_identity(self.pid)!=self.process:
            self.error='Selected process exited or identity changed'
            self.stop.set();raise RuntimeError(self.error)
        try:
            result=run_device(row['path'],action='read_snapshot',valid=lambda:not self.stop.is_set() and not self.closed.is_set())
        except SnapshotChanged as exc:
            # A metadata race cannot discard a confirmed OFF or authorize ON.
            if exc.ah == 0:
                with self.lock:
                    self.ah=0;self.last_ah=0;self.profile=None;self.revision+=1;self.observed_at=observed_at
            raise
        self.check()
        with self.lock:
            if self.profile!=result['profile']:self.revision+=1
            self.profile=result['profile'];self.ah=result['ah'];self.last_ah=self.ah
            self.connection='confirmed';self.error=None;self.observed_at=observed_at
        return result
    def before_output(self,rows,name=None):
        with self.query_lock:return self._before_output(rows,name)
    def _before_output(self,rows,name=None):
        # Every legacy reopen must obtain new AH/identity evidence.
        self.ah=None;self.revision+=1;self.connection='unknown';self.observed_at=time.monotonic()
        for attempt in range(3):
            try:self.refresh();break
            except Exception:
                if attempt==2:raise
                self.stop.wait(.25);self.check()
        row=select_output(rows,self.identity,name,self.output)
        if row is None:
            if self.output is not None and self.identity.get('container_id') and not any(
                    r.get('maxOutputChannels',0)>=4 and r.get('container_id')==self.identity['container_id'] for r in rows):
                raise DeviceTemporarilyAbsent('Selected audio endpoint temporarily absent')
            raise RuntimeError('HID/audio physical identity unconfirmed or ambiguous')
        self._check_feedback(self.input,row)
        if self.ah==0:raise RuntimeError('RAM AH OFF; enable on device and start again')
        self.output=row;self.check()
        if self.monitor is None:
            self.monitor=threading.Thread(target=self.watch,daemon=True)
            try:self.monitor.start()
            except Exception:
                self.monitor=None;raise
        return row
    @staticmethod
    def _input_key(row,channels,rate):
        return (row.get('endpoint_id'),row.get('name'),channels,rate,row.get('channel_mask'))
    @staticmethod
    def _check_feedback(input_key,output):
        if input_key and output and input_key[0] and input_key[0]==output.get('endpoint_id'):
            raise RuntimeError('Capture endpoint is also the Studio output; feedback capture forbidden')
    def expect_input(self,row):
        """Pin the explicitly named source before the worker re-enumerates indices."""
        self.check()
        key=self._input_key(row,int(row['maxInputChannels']),int(row['defaultSampleRate']))
        if self.expected_input is not None and key!=self.expected_input:
            raise RuntimeError('Explicit capture selection changed; select and start again')
        self.expected_input=key
    def before_input(self,row,channels,rate,*,probe=False,prospective_output=None):
        """Validate each temporary AUTO stream. Bind only the selected stream."""
        self.check()
        if self.pid:
            if probe:raise RuntimeError('Cannot probe device inputs in process capture mode')
            if process_identity(self.pid)!=self.process:raise RuntimeError('Process identity changed')
            return
        key=self._input_key(row,channels,rate)
        if self.expected_input is not None and key!=self.expected_input:
            raise RuntimeError('Explicit capture endpoint or format changed before open; select and start again')
        if self.input is not None and key!=self.input:raise RuntimeError('Capture endpoint or format changed; select and start again')
        # The bridge may recreate PortAudio while waiting for the dongle, even
        # between a successful scan and the first full stream open.
        if probe:
            self._probe_inputs[row['index']]=key
        elif self._probe_inputs and key!=self._probe_inputs.get(row['index']):
            raise RuntimeError('AUTO capture endpoint or format changed after probe; select and start again')
        self._check_feedback(key,self.output or prospective_output)
        if channels==8 and (not row.get('endpoint_id') or row.get('mix_channels')!=8 or row.get('channel_mask')!=0x63f):
            raise RuntimeError('7.1 layout unconfirmed/unsupported; select a verified 0x63f endpoint')
        if not probe:
            self.input=key
            self._probe_inputs.clear()
    def watch(self):
        while not self.closed.wait(2) and not self.stop.is_set():
            if self.reconnect_waiting.is_set():continue
            try:self.refresh()
            except (Exception,KeyboardInterrupt) as exc:
                with self.lock:self.ah=None;self.error=str(exc)
    def allow_output(self):
        self.check()
        # A confirmed OFF remains blocked during a subsequent failed read.
        # Transient read failure otherwise keeps the last confirmed running policy.
        return self.connection=='confirmed' and self.last_ah in (1,2)
    def close(self):
        self.closed.set()
        if self.monitor and self.monitor is not threading.current_thread():self.monitor.join(timeout=3)
    def paused_status(self):
        if self.connection=='confirmed' and self.last_ah==0:return 'RAM AH OFF · transmission paused'
        return 'Device identity unconfirmed · transmission paused'
