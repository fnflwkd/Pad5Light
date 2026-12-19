"""Caller-stepped capture -> shared Bridge pipeline -> explicit output adapter.

CaptureSession owns channel mixing/resampling and process/device guards. This
engine consumes its unchanged CapturePacket boundary; it adds no DSP, queue,
GUI, live renderer, watchdog thread or fallback capture. Every step reads at most
one bounded packet. The caller must schedule steps while input is absent.

BridgeOutputAdapter remains simulation-only; the product explicitly constructs
BridgeLiveOutputAdapter through bridge_live_device.create_live_engine. A bare
engine still fails closed. Only checked live device loopback can wait through
an input gap. Unverified missing input retains the original expiry policy.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, replace
import math
import os
import threading
import time

import numpy as np

from bridge_output import BridgeOutputAdapter
from bridge_pipeline import BridgePipeline, BridgePcmBlock
from core import Controls
from studio_pipeline import StudioSettings, validate_controls
from xinput_capture import CaptureConfig, CapturePacket, CaptureSession, _device_key


class _Cancelled(RuntimeError):
    pass


class _InputError(ValueError):
    def __init__(self, message, reason='invalid_capture'):
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class BridgeCaptureRequest:
    generation: int


@dataclass(frozen=True)
class _Prepared:
    request: BridgeCaptureRequest
    validation: object
    epoch: int
    config: CaptureConfig
    controls: Controls
    studio: StudioSettings


@dataclass(frozen=True)
class BridgeCaptureToken:
    generation: int


@dataclass(frozen=True)
class BridgeCaptureStatus:
    phase: str = 'stopped'
    audio: str = 'idle'
    running: bool = False
    reason: str = 'stopped'
    error: str = ''
    cleanup_errors: tuple = ()
    cleanup_pending: bool = False
    capture_cleanup_pending: bool = False
    adapter_cleanup_pending: bool = False
    generation: int = 0
    owner_generation: int | None = None
    packets: int = 0
    frames: int = 0
    processing_ms: float = 0.
    peak: float = 0.
    # No packets are queued across calls, including slow or failing output.
    queued_packets: int = 0


class _Owner:
    def __init__(self, token, request):
        self.token, self.request = token, request
        self.cancelled = threading.Event()
        self.pipeline = None
        self.capture = None
        self.loopback = None
        self.output_token = None
        self.adapter_pending = True
        self.source_format = None
        self.last_capture = None
        self.last_clock = None


class BridgeCaptureEngine:
    """Explicit prepare/start/step/close lifecycle, reusable after confirmed close.

    Factories must construct without opening resources; capture implements the
    existing open/read/close API. None from read is temporary absence; injected
    EOFError or end_source(token) is explicit end. Generic read errors are errors.
    Equal captured_at values are accepted for fragments, never made fresh again.
    Capture timestamps and the injected clock must share the QPC/perf_counter
    epoch. max_packet_frames and input_timeout are explicit experiment policies.
    """
    def __init__(self, transport=None, *, input_timeout, max_packet_frames,
                 capture_factory=CaptureSession, pipeline_factory=BridgePipeline,
                 output_factory=BridgeOutputAdapter, clock=time.perf_counter):
        if (isinstance(input_timeout, bool) or not isinstance(input_timeout, (int, float))
                or not math.isfinite(input_timeout) or input_timeout <= 0):
            raise ValueError('input_timeout must be finite and positive')
        if type(max_packet_frames) is not int or max_packet_frames <= 0:
            raise ValueError('max_packet_frames must be a positive integer')
        self.input_timeout = float(input_timeout)
        self.max_packet_frames = max_packet_frames
        self._transport = transport
        self._capture_factory = capture_factory
        self._pipeline_factory = pipeline_factory
        self._output_factory = output_factory
        self._clock = clock
        self._state_lock = threading.RLock()
        self._operation = threading.RLock()
        self._busy = None
        self._epoch = 0
        self._generation = 0
        self._prepared = None
        self._output = None
        self._owner = None
        self._status = BridgeCaptureStatus()

    @property
    def output(self):
        """Owned adapter for diagnostics; not a second lifecycle owner."""
        return self._output

    def snapshot(self):
        with self._state_lock:
            return self._status

    @property
    def waiting_for_input(self):
        with self._state_lock:
            return (self._status.running and self._status.audio == 'waiting'
                    and self._owner is not None and self._owner.loopback is not None)

    @property
    def loopback_progress(self):
        """The worker can immediately drain another small WASAPI packet."""
        with self._state_lock:
            return (self._owner is not None and self._owner.loopback is not None
                    and self._owner.loopback.progress)

    def _set(self, **values):
        with self._state_lock:
            self._status = replace(self._status, **values)

    @staticmethod
    def _settings(config, controls, studio):
        if not isinstance(config, CaptureConfig) or not isinstance(studio, StudioSettings):
            raise ValueError('CaptureConfig and StudioSettings snapshots required')
        validate_controls(controls)
        config = replace(config, expected_device=copy.deepcopy(config.expected_device),
                         expected_process=copy.deepcopy(config.expected_process))
        controls, studio = replace(controls), replace(studio)
        if any(getattr(config, name) != getattr(controls, name) for name in ('rear', 'lfe', 'center', 'limiter')):
            raise ValueError('Capture and PC routing settings must share one snapshot')
        if config.mode == 'device':
            row = config.expected_device
            if not row or type(row.get('endpoint_id')) is not str or not row['endpoint_id'].strip():
                raise ValueError('Explicit capture endpoint identity is required')
        elif config.process_pid == os.getpid() or not config.expected_process:
            raise ValueError('Explicit external process identity is required; self-capture is forbidden')
        return config, controls, studio

    @staticmethod
    def _source_binding(config, binding, capture=None):
        if config.mode == 'device':
            expected = config.expected_device
            if expected['endpoint_id'] == binding.endpoint_id:
                raise ValueError('Bridge render endpoint cannot be its own capture source')
            if capture is not None:
                row = capture.device
                if not isinstance(row, dict) or _device_key(row) != _device_key(expected):
                    raise ValueError('Capture endpoint or format changed during initialization')
                if row.get('endpoint_id') == binding.endpoint_id:
                    raise ValueError('Bridge feedback capture is forbidden')

    def prepare(self, config, controls=Controls(), studio=StudioSettings()):
        """Snapshot settings and revalidate output; no capture or output opens."""
        with self._state_lock:
            epoch = self._epoch
        config, controls, studio = self._settings(config, controls, studio)
        with self._operation:
            if self._busy is not None or self._owner is not None:
                return None
            self._busy = 'prepare'
            self._prepared = None
            try:
                if self._output is None:
                    output = self._output_factory(self._transport, input_timeout=self.input_timeout, clock=self._clock)
                    if not isinstance(output, BridgeOutputAdapter) or output.capture is not None:
                        raise ValueError('The engine requires its own BridgeOutputAdapter without capture ownership')
                    self._output = output
                if epoch != self._epoch:
                    raise _Cancelled()
                validation = self._output.revalidate()
                if epoch != self._epoch:
                    raise _Cancelled()
                if not validation:
                    state = self._output.snapshot()
                    self._set(phase='stopped', audio='error', reason=state.reason, error=state.error)
                    return None
                self._source_binding(config, validation.binding)
                with self._state_lock:
                    if epoch != self._epoch:
                        raise _Cancelled()
                    self._generation += 1
                    request = BridgeCaptureRequest(self._generation)
                    self._prepared = _Prepared(request, validation, epoch, config, controls, studio)
                    self._set(phase='prepared', audio='idle', reason='prepared', error='', cleanup_errors=(),
                              generation=self._generation, packets=0, frames=0, peak=0., processing_ms=0.)
                return request
            except _Cancelled:
                if self._output is not None:
                    self._output.request_stop()
                return None
            except Exception as exc:
                if self._output is not None:
                    self._output.request_stop()
                self._set(phase='stopped', audio='error', reason='invalid_configuration', error=str(exc))
                return None
            finally:
                self._busy = None

    @staticmethod
    def _check(owner):
        if owner.cancelled.is_set():
            raise _Cancelled()

    def _now(self, owner):
        value = self._clock()
        if (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
                or value < 0 or (owner.last_clock is not None and value < owner.last_clock)):
            raise _InputError('Invalid or regressing QPC clock')
        owner.last_clock = float(value)
        return float(value)

    def _configure_capture(self, owner):
        """Unqualified and offline captures keep strict no-input expiry."""

    def start(self, request, *, temporary_settings=False):
        if type(temporary_settings) is not bool:
            raise ValueError('temporary_settings must be bool')
        with self._operation:
            with self._state_lock:
                if (self._busy is not None or self._owner is not None or self._prepared is None
                        or request is not self._prepared.request or self._prepared.epoch != self._epoch):
                    return None
                prepared = self._prepared
                validation = prepared.validation
                self._prepared = None
                owner = _Owner(BridgeCaptureToken(request.generation), prepared)
                self._owner = owner
                self._busy = 'start'
                self._set(phase='starting', audio='starting', reason='starting', owner_generation=request.generation,
                          cleanup_pending=True, adapter_cleanup_pending=True)
            try:
                self._now(owner)
                self._check(owner)
                owner.pipeline = self._pipeline_factory(prepared.controls, prepared.studio)
                self._check(owner)
                owner.capture = self._capture_factory(prepared.config)
                self._set(capture_cleanup_pending=True)
                self._check(owner)
                if any(not callable(getattr(owner.capture, name, None)) for name in ('open', 'read', 'close')):
                    raise ValueError('Capture open/read/close ownership contract required')
                owner.capture.open()
                self._check(owner)
                self._source_binding(prepared.config, validation.binding, owner.capture)
                source_format = (owner.capture.source_rate, owner.capture.source_channels)
                if any(type(value) is not int or value <= 0 for value in source_format):
                    raise ValueError('Capture source format was not confirmed')
                owner.source_format = source_format
                self._configure_capture(owner)
                self._check(owner)
                owner.output_token = self._output.start(validation, temporary_settings=temporary_settings)
                self._check(owner)
                if owner.output_token is None:
                    state = self._output.snapshot()
                    self._abort(owner, state.reason, state.error or state.reason)
                    return None
                self._now(owner)
                with self._state_lock:
                    self._check(owner)
                    self._set(phase='running', audio='waiting', running=True, reason='waiting',
                              cleanup_pending=False, capture_cleanup_pending=False, adapter_cleanup_pending=False)
                return owner.token
            except BaseException as exc:
                self._handle(owner, exc, 'startup_error')
                if not isinstance(exc, Exception):
                    raise
                return None
            finally:
                self._busy = None

    def _current(self, token):
        owner = self._owner
        return owner if owner is not None and token is owner.token else None

    def _packet(self, owner, packet):
        if (not isinstance(packet, CapturePacket) or type(packet.pcm) is not bytes
                or not packet.pcm or len(packet.pcm) % 4 or len(packet.pcm) > self.max_packet_frames * 4
                or type(packet.sample_rate) is not int or packet.sample_rate != 48000
                or type(packet.channels) is not int or packet.channels != 2
                or type(packet.source_rate) is not int or packet.source_rate <= 0
                or type(packet.source_channels) is not int or packet.source_channels <= 0
                or (packet.source_rate, packet.source_channels) != owner.source_format):
            raise _InputError('Unsupported, changed, empty, misaligned or oversized capture PCM')
        timestamp = packet.captured_at
        if (isinstance(timestamp, bool) or not isinstance(timestamp, (int, float))
                or not math.isfinite(timestamp) or timestamp < 0
                or (owner.last_capture is not None and timestamp < owner.last_capture)):
            raise _InputError('Invalid or out-of-order capture timestamp')
        self._fresh(owner, timestamp)
        return np.frombuffer(packet.pcm, '<i2').reshape(-1, 2)

    def _fresh(self, owner, captured_at):
        now = self._now(owner)
        if captured_at > now:
            raise _InputError('Capture timestamp is in the future')
        if now - captured_at >= self.input_timeout:
            raise _InputError('Captured audio input expired', 'stale_input')
        return now

    def step(self, token):
        """Process at most one packet; no-input ticks still check output expiry."""
        with self._operation:
            owner = self._current(token)
            if self._busy is not None or owner is None:
                return None
            self._busy = 'step'
            stage = 'output_error'
            try:
                self._check(owner)
                self._now(owner)
                if not self._output.poll(owner.output_token):
                    self._check(owner)
                    state = self._output.snapshot()
                    self._abort(owner, state.reason, state.error or state.reason)
                    return None
                stage = 'capture_error'
                try:
                    packet = owner.capture.read()
                except EOFError:
                    self._check(owner)
                    self._abort(owner, 'source_ended', '', audio='ended')
                    return None
                self._check(owner)
                gap = owner.loopback is not None and owner.loopback.gap
                pcm = self._packet(owner, packet) if packet is not None else None
                if packet is None or gap:
                    stage = 'output_error'
                    healthy = (self._output.poll(owner.output_token) if owner.loopback is None else
                               self._output.poll_loopback(owner.output_token, empty=packet is None, gap=gap))
                    if not healthy:
                        self._check(owner)
                        state = self._output.snapshot()
                        self._abort(owner, state.reason, state.error or state.reason)
                        return None
                    self._check(owner)
                    if gap:
                        stage = 'processing_error'
                        settings = getattr(owner.pipeline, 'studio_settings', owner.request.studio)
                        owner.pipeline = self._pipeline_factory(owner.request.controls, settings)
                        with self._state_lock:
                            self._check(owner)
                            self._set(audio='waiting', reason='waiting', peak=0., processing_ms=0.)
                    elif owner.loopback is None:
                        with self._state_lock:
                            self._check(owner)
                            self._set(audio='waiting', reason='waiting')
                    if packet is None:
                        return None
                    self._fresh(owner, packet.captured_at)
                self._check(owner)
                before = self._now(owner)
                stage = 'processing_error'
                block = owner.pipeline.process(pcm, sample_rate=packet.sample_rate)
                self._check(owner)
                after = self._fresh(owner, packet.captured_at)
                if not isinstance(block, BridgePcmBlock) or block.frames != len(pcm):
                    raise _InputError('Bridge pipeline returned a mismatched packet')
                stage = 'output_error'
                if not self._output.submit(owner.output_token, block, captured_at=packet.captured_at):
                    self._check(owner)
                    state = self._output.snapshot()
                    self._abort(owner, state.reason, state.error or state.reason)
                    return None
                self._check(owner)
                owner.last_capture = float(packet.captured_at)
                with self._state_lock:
                    self._check(owner)
                    self._set(audio='active', reason='active', packets=self._status.packets + 1,
                              frames=self._status.frames + block.frames, peak=block.peak,
                              processing_ms=(after - before) * 1000)
                return block
            except BaseException as exc:
                self._handle(owner, exc, stage)
                if not isinstance(exc, Exception):
                    raise
                return None
            finally:
                self._busy = None

    def _handle(self, owner, exc, default_reason):
        if isinstance(exc, _Cancelled):
            self._cleanup(owner)
        else:
            self._abort(owner, exc.reason if isinstance(exc, _InputError) else default_reason,
                        f'{type(exc).__name__}: {exc}')

    def _abort(self, owner, reason, error, *, audio='error'):
        owner.cancelled.set()
        self._set(phase='stopping', running=False, audio=audio, reason=reason, error=error,
                  cleanup_pending=True, capture_cleanup_pending=owner.capture is not None,
                  adapter_cleanup_pending=owner.adapter_pending)
        self._output.request_stop()
        self._cleanup(owner)

    def request_stop(self):
        """Cancel without waiting for blocked read/DSP/write; close confirms exit."""
        with self._state_lock:
            self._epoch += 1
            self._prepared = None
            owner = self._owner
            if owner is not None:
                owner.cancelled.set()
            self._set(phase='stopping' if owner else 'stopped', running=False, audio='stopped', reason='stopped',
                      cleanup_pending=owner is not None, capture_cleanup_pending=owner is not None and owner.capture is not None,
                      adapter_cleanup_pending=owner is not None and owner.adapter_pending)
        if self._output is not None:
            self._output.request_stop()

    def end_source(self, token):
        with self._operation:
            owner = self._current(token)
            if self._busy is not None or owner is None or owner.cancelled.is_set():
                return False
            self._busy = 'end'
            try:
                self._abort(owner, 'source_ended', '', audio='ended')
                return True
            finally:
                self._busy = None

    def _cleanup(self, owner):
        errors = []
        owner.cancelled.set()
        # Output before potentially slow capture teardown; both debts are kept.
        if owner.adapter_pending:
            try:
                if self._output.close() is not True or self._output.snapshot().cleanup_pending:
                    raise RuntimeError('; '.join(self._output.snapshot().cleanup_errors) or 'Output cleanup unconfirmed')
            except Exception as exc:
                errors.append('output: ' + str(exc))
            else:
                owner.adapter_pending = False
        if owner.capture is not None:
            try:
                result = owner.capture.close()
                if result is not None and result is not True:
                    raise RuntimeError('Capture cleanup unconfirmed')
            except Exception as exc:
                errors.append('capture: ' + str(exc))
            else:
                owner.capture = None
        owner.pipeline = None
        pending = owner.adapter_pending or owner.capture is not None
        with self._state_lock:
            if not pending and self._owner is owner:
                self._owner = None
            self._set(phase='cleanup_failed' if pending else 'stopped', running=False,
                      cleanup_pending=pending, cleanup_errors=tuple(errors),
                      capture_cleanup_pending=owner.capture is not None,
                      adapter_cleanup_pending=owner.adapter_pending,
                      owner_generation=owner.token.generation if pending else None)
        return not pending

    def close(self):
        self.request_stop()
        with self._operation:
            if self._busy is not None:
                return False
            self._busy = 'close'
            try:
                return True if self._owner is None else self._cleanup(self._owner)
            finally:
                self._busy = None
