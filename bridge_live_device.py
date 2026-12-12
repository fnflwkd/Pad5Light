"""Compose read-only Bridge identity/status and Studio-style WASAPI output.

One session owns both resources. Periodic read-only checks run on its joined
monitor; capture/DSP/render use the PCM worker. No firmware setting is written.
Host close is not a firmware flush, physical zero ACK, or DSP-neutrality proof.
"""
from copy import deepcopy
from dataclasses import replace
import math
import threading
import time

from bridge_control import BridgeControlObserver
from bridge_capture_engine import BridgeCaptureEngine


class BridgeDeviceTransport:
    def __init__(self, expected_device, *, manual_raw_confirmed=False,
                 source_endpoint_id=None, renderer_factory=None,
                 observer_factory=BridgeControlObserver, clock=time.perf_counter,
                 observation_timeout=.25, monitor_interval=.1,
                 thread_factory=threading.Thread, monitor_join_timeout=4.):
        from bridge_audio_transport import BridgeAudioTransport, validate_render_selection
        if manual_raw_confirmed is not True:
            raise ValueError('Bridge DSP OFF·100% 및 다른 출력 중지를 이번 시작 전에 확인하세요')
        validate_render_selection(expected_device)
        if source_endpoint_id and source_endpoint_id == expected_device['endpoint_id']:
            raise ValueError('Bridge 출력 장치를 입력으로 다시 캡처할 수 없습니다')
        self.expected_device = deepcopy(expected_device)
        self._cancelled = threading.Event()
        factory = renderer_factory or BridgeAudioTransport
        self.renderer = factory(self.expected_device, source_endpoint_id=source_endpoint_id)
        self.observer = observer_factory(self.expected_device['container_id'])
        self._clock = clock
        for value in (observation_timeout, monitor_interval, monitor_join_timeout):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError('Bridge monitor times must be finite and positive')
        if monitor_interval >= observation_timeout:
            raise ValueError('Bridge monitor interval must be shorter than observation timeout')
        self._observation_timeout = float(observation_timeout)
        self._monitor_interval = float(monitor_interval)
        self._monitor_join_timeout = float(monitor_join_timeout)
        self._thread_factory = thread_factory
        self._monitor = None
        self._health_lock = threading.Lock()
        self._last_check = None
        self._monitor_error = None
        self._opened = False
        self._observer_pending = False
        self._renderer_pending = False

    def _check_cancel(self):
        if self._cancelled.is_set():
            raise RuntimeError('Bridge start/output cancelled')

    def check_binding(self):
        self._check_cancel()
        if not self._opened:
            # prepare owns no handles. Actual validation precedes first PCM in
            # open, after the live adapter has recorded cleanup debt.
            return deepcopy(self.expected_device)
        # Only an immutable health observation crosses into the PCM worker.
        # USB/control and CoreAudio queries never execute on this hot path.
        with self._health_lock:
            error, checked = self._monitor_error, self._last_check
        if error is not None:
            raise OSError('Bridge 상태 감시 실패: ' + str(error))
        now = self._clock()
        if (isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now)
                or checked is None or now < checked or now - checked >= self._observation_timeout):
            raise RuntimeError('Bridge 상태 확인이 오래되어 출력을 정지합니다')
        self._check_cancel()
        return deepcopy(self.expected_device)

    def _refresh_binding(self):
        """Monitor-only read; initial validation runs before the monitor starts."""
        self._check_cancel()
        self.observer.check()
        self._check_cancel()
        self.renderer.check_binding()
        self._check_cancel()
        now = self._clock()
        with self._health_lock:
            if (isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now)
                    or now < 0 or (self._last_check is not None and now < self._last_check)):
                raise RuntimeError('Bridge monitor QPC clock is invalid or regressed')
            # Stamp completion, not the start of a potentially slow USB read.
            self._last_check = float(now)

    def _monitor_once(self):
        try:
            self._refresh_binding()
            return True
        except Exception as exc:
            if not self._cancelled.is_set():
                with self._health_lock:
                    self._monitor_error = exc
                self.renderer.request_stop()
            return False

    def _watch(self):
        while not self._cancelled.wait(self._monitor_interval):
            if not self._monitor_once():
                return

    def open(self):
        self._check_cancel()
        self._observer_pending = True
        self.observer.open()
        self._check_cancel()
        self._renderer_pending = True
        self.renderer.open()
        self._check_cancel()
        self._refresh_binding()
        self._opened = True
        monitor = self._thread_factory(target=self._watch, name='bridge-binding', daemon=True)
        self._monitor = monitor
        try:
            monitor.start()
        except Exception:
            # An unstarted Thread must never become an unjoinable cleanup owner.
            self._monitor = None
            raise
        self._check_cancel()
        return self

    def write(self, pcm, *, before_write=None):
        if not self._opened:
            raise RuntimeError('Bridge output is not open')
        self.check_binding()
        self._check_cancel()
        def check():
            self.check_binding()
            if before_write is not None:
                before_write()
            self._check_cancel()
        return self.renderer.write(pcm, before_write=check)

    def request_stop(self):
        self._cancelled.set()
        self.renderer.request_stop()  # memory only, including lease callbacks

    def snapshot(self):
        pending = self._renderer_pending or self._observer_pending or self._monitor is not None
        return replace(self.renderer.snapshot(), cleanup_pending=pending, host_closed=not pending)

    def close(self):
        self.request_stop()
        errors = []
        if self._renderer_pending:
            try:
                if self.renderer.close() is not True:
                    raise RuntimeError('Bridge audio stream cleanup unconfirmed')
                self._renderer_pending = False
            except Exception as exc:
                errors.append(str(exc))
        monitor = self._monitor
        if monitor is not None:
            if monitor is threading.current_thread():
                errors.append('Bridge 상태 감시 작업 내부에서는 종료를 확인할 수 없습니다')
            else:
                try:
                    monitor.join(self._monitor_join_timeout)
                    if monitor.is_alive():
                        raise RuntimeError('Bridge 상태 감시 종료 대기 · 소유권 유지')
                except Exception as exc:
                    errors.append(str(exc))
                else:
                    self._monitor = None
        # Retain the exclusive control handle while audio cleanup is uncertain.
        if not self._renderer_pending and self._monitor is None and self._observer_pending:
            try:
                if self.observer.close() is not True:
                    raise RuntimeError('Bridge control handle cleanup unconfirmed')
                self._observer_pending = False
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            raise RuntimeError('; '.join(errors))
        self._opened = False
        return not self._renderer_pending and not self._observer_pending


class LiveBridgeCaptureEngine(BridgeCaptureEngine):
    """Resolve a UI input request off Tk, retaining failed enumeration cleanup."""
    def __init__(self, *args, capture_name=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._capture_name = capture_name
        self._input_client = None

    @property
    def battery_source(self):
        return getattr(self._transport.observer, 'battery_source', None)

    def prepare(self, config, *args, **kwargs):
        with self._state_lock:
            epoch = self._epoch
        with self._operation:
            if self._busy is not None or self._owner is not None or epoch != self._epoch:
                return None
            if self._input_client is not None:
                raise RuntimeError('Bridge input enumeration cleanup pending')
            self._busy = 'resolve_input'
            try:
                config = self._resolve_input(config)
            finally:
                self._busy = None
            if epoch != self._epoch:
                return None
            return super().prepare(config, *args, **kwargs)

    def _resolve_input(self, config):
        if config.mode == 'device' and config.expected_device is None:
            import pyaudiowpatch as pa
            from xinput_capture import _loopback_rows
            if self._input_client is not None:
                raise RuntimeError('Bridge input enumeration cleanup pending')
            try:
                self._input_client = pa.PyAudio()
                rows = _loopback_rows(self._input_client)
                matches = ([r for r in rows if r.get('is_default')] if self._capture_name is None else
                           [r for r in rows if r['name'] == self._capture_name])
                if len(matches) != 1:
                    raise ValueError('선택한 입력 장치가 없거나 이름이 중복됩니다; 입력을 다시 선택하세요')
                config = replace(config, device_index=int(matches[0]['index']), expected_device=matches[0])
            finally:
                if self._input_client is not None:
                    try:
                        self._input_client.terminate()
                    except Exception as exc:
                        self._set(phase='cleanup_failed', cleanup_pending=True, capture_cleanup_pending=True,
                                  error='Bridge 입력 목록 정리 실패: ' + str(exc), cleanup_errors=(str(exc),))
                        raise
                    else:
                        self._input_client = None
        return config

    def close(self):
        self.request_stop()
        with self._operation:
            if self._busy is not None:
                return False
            complete = super().close()
            if self._input_client is not None:
                try:
                    self._input_client.terminate()
                except Exception as exc:
                    self._set(phase='cleanup_failed', cleanup_pending=True, capture_cleanup_pending=True,
                              error='Bridge 입력 목록 정리 실패: ' + str(exc), cleanup_errors=(str(exc),))
                    return False
                self._input_client = None
                if complete:
                    self._set(phase='stopped', cleanup_pending=False, capture_cleanup_pending=False, cleanup_errors=())
            return complete


def create_live_engine(settings, *, input_timeout, max_packet_frames, gains=None):
    """Product factory: no fake transport or device-setting changes."""
    from bridge_live_output import BridgeLiveOutputAdapter
    from bridge_pipeline import BridgePipeline
    capture = settings['capture']
    source = (capture.expected_device or {}).get('endpoint_id') if capture.mode == 'device' else None
    transport = BridgeDeviceTransport(settings.get('expected_output'),
                                      manual_raw_confirmed=settings.get('manual_raw_confirmed', False),
                                      source_endpoint_id=source, observation_timeout=input_timeout,
                                      monitor_interval=min(.1, input_timeout / 2))
    return LiveBridgeCaptureEngine(transport, input_timeout=input_timeout,
                                   max_packet_frames=max_packet_frames,
                                   capture_name=settings.get('capture_name'),
                                   pipeline_factory=gains.wrap(BridgePipeline) if gains is not None else BridgePipeline,
                                   output_factory=BridgeLiveOutputAdapter)
