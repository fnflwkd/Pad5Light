"""Live Bridge UAC adapter with host-stream ownership, not firmware guarantees.

The existing offline adapter models stronger neutral/restore/firmware-flush
contracts for research. This separate adapter does not manufacture those ACKs.
It sends prepared [0, 0, hL, hR] PCM to an explicitly bound host renderer and
confirms only that renderer/control resources have closed. Firmware/BT queues,
physical zero and firmware DSP neutrality remain outside this host contract.

The supplied product transport owns actual endpoint/control validation. Tests
inject a fake transport explicitly; constructing the adapter selects no device.
Revalidation must be read-only and self-contained: no retained OS handles may
escape check_binding(), because capture preparation has no output owner yet.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import threading
import time

from bridge_output import (BridgeOutputAdapter, BridgeOutputStatus,
                           BridgeRevalidationRequired, UnsupportedBridgeContract,
                           _Cancelled)
from bridge_pipeline import BridgePcmBlock


# Two nominal 64-sample Bridge batches at 3 kHz, in 48 kHz host frames.
# A bounded all-zero tail can follow a partial batch with a neutral one.
# It is neither captured PCM nor a device-side flush acknowledgement.
_IDLE_TAIL = bytes(2 * 64 * (48000 // 3000) * 8)


@dataclass(frozen=True)
class LiveBridgeBinding:
    endpoint_id: str
    container_id: str
    name: str
    rate: int = 48000
    channels: int = 4
    channel_mask: int = 0x33
    sample_format: str = '<i2'


@dataclass(frozen=True)
class LiveBridgeObservation:
    binding: LiveBridgeBinding


@dataclass(frozen=True)
class LiveBridgeValidation:
    generation: int
    binding: LiveBridgeBinding


@dataclass(frozen=True)
class LiveBridgeToken:
    generation: int
    binding: LiveBridgeBinding


@dataclass(frozen=True)
class LiveBridgeStatus(BridgeOutputStatus):
    simulated: bool = False
    host_closed: bool = True
    firmware_queue_flushed: None = None
    physical_zero_confirmed: None = None


@dataclass
class _LiveOwner:
    token: LiveBridgeToken
    expected: LiveBridgeObservation
    cancelled: threading.Event = field(default_factory=threading.Event)
    last_input: float = 0.
    last_clock: float = 0.
    last_captured_at: float | None = None
    last_empty_poll: float | None = None


class BridgeLiveOutputAdapter(BridgeOutputAdapter):
    """Capture-engine-compatible live adapter; all I/O belongs to its worker.

    Subclassing preserves the capture engine's adapter boundary and shares only
    generic cancellation, expiry, error classification and operation locking.
    No offline acquire, settings snapshot/restore or firmware flush is called.
    A fresh product transport is constructed for each UnifiedSession owner.
    """
    def __init__(self, transport=None, *, capture=None, input_timeout,
                 clock=time.perf_counter):
        if capture is not None:
            raise ValueError('Live Bridge capture belongs to BridgeCaptureEngine')
        super().__init__(transport, input_timeout=input_timeout, clock=clock)
        self._status = LiveBridgeStatus()
        self._cleanup_failed_unreported = False

    def _observe(self):
        methods = ('check_binding', 'open', 'write', 'request_stop', 'close', 'snapshot')
        if self.transport is None or any(not callable(getattr(self.transport, name, None)) for name in methods):
            raise UnsupportedBridgeContract('Explicit live Bridge host transport is required')
        row = self.transport.check_binding()
        if (not isinstance(row, dict)
                or any(type(row.get(key)) is not str or not row[key].strip()
                       for key in ('endpoint_id', 'container_id', 'name'))
                or type(row.get('mix_rate')) is not int or row['mix_rate'] != 48000
                or type(row.get('mix_channels')) is not int or row['mix_channels'] != 4
                or type(row.get('channel_mask')) is not int or row['channel_mask'] != 0x33):
            raise UnsupportedBridgeContract('Bridge render binding must be explicit 48 kHz four-channel rear PCM')
        return LiveBridgeObservation(LiveBridgeBinding(row['endpoint_id'], row['container_id'], row['name']))

    @staticmethod
    def _same(expected, observed):
        if expected != observed:
            raise BridgeRevalidationRequired('Bridge render endpoint, container or format changed')

    def _now(self, owner):
        value = self._clock()
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or value < 0 or value < owner.last_clock):
            raise RuntimeError('Capture QPC clock is invalid or moved backwards')
        owner.last_clock = float(value)
        return float(value)

    def revalidate(self):
        """Inspect the selected endpoint without opening capture/render streams."""
        with self._state_lock:
            revision = self._stop_revision
        with self._operation:
            with self._state_lock:
                if self._owner is not None or revision != self._stop_revision:
                    return False
                self._validated = None
            try:
                observation = self._observe()
                with self._state_lock:
                    if revision != self._stop_revision:
                        raise _Cancelled()
                    self._validation_generation += 1
                    token = LiveBridgeValidation(self._validation_generation, observation.binding)
                    self._validated = (token, observation)
                    self._set(phase='validated', reason='validated', error='', cleanup_errors=())
                return token
            except Exception as exc:
                self._failure(exc)
                return False

    def start(self, validation=None, *, temporary_settings=False):
        if type(temporary_settings) is not bool or temporary_settings:
            raise ValueError('Live Bridge does not write or temporarily restore device settings')
        with self._state_lock:
            revision = self._stop_revision
        with self._operation:
            with self._state_lock:
                if (self._owner is not None or self._validated is None
                        or revision != self._stop_revision or validation is not self._validated[0]):
                    return None
                expected, self._validated = self._validated[1], None
                self._generation += 1
                owner = _LiveOwner(LiveBridgeToken(self._generation, expected.binding), expected)
                # Record debt before any potentially partial open.
                self._owner = owner
                self._set(phase='starting', reason='starting', owner_generation=self._generation,
                          ready=False, cleanup_pending=True, host_closed=False, error='', cleanup_errors=())
            try:
                observed = self._observe()
                self._same(expected, observed)
                self._check_cancel(owner)
                opened = self.transport.open()
                if opened is not self.transport:
                    raise RuntimeError('Bridge host renderer open was not confirmed')
                self._check_cancel(owner)
                # Open may have caused re-enumeration or taken long enough for
                # the user's binding to change; do not publish readiness early.
                self._same(expected, self._observe())
                self._check_cancel(owner)
                owner.last_input = self._now(owner)
                with self._state_lock:
                    self._check_cancel(owner)
                    self._set(phase='running', reason='running', ready=True, cleanup_pending=False)
                return owner.token
            except Exception as exc:
                self._failure(exc)
                self._cleanup(owner)
                return None

    @staticmethod
    def _expiry_origin(owner):
        # A healthy empty device poll proves worker progress only. The
        # original PCM timestamps remain independent and never get rebased.
        return owner.last_input if owner.last_empty_poll is None else owner.last_empty_poll

    def poll_loopback(self, token, *, empty, gap):
        """Only called after a successful live device availability/read check."""
        with self._operation:
            owner = self._active(token)
            if owner is None:
                return False
            try:
                now = self._health(owner)
                if empty:
                    owner.last_empty_poll = now
                if gap:
                    # One write on active -> idle. No neutral loop during a
                    # long wait, and no input, DSP or packet accounting here.
                    def before_write():
                        self._health(owner)
                    accepted = self.transport.write(_IDLE_TAIL, before_write=before_write)
                    if type(accepted) is not int or accepted * 8 != len(_IDLE_TAIL):
                        raise RuntimeError('Partial/unknown Bridge idle tail acceptance')
                    self._health(owner)
                return True
            except Exception as exc:
                self._failure(exc)
                self._cleanup(owner)
                return False

    def submit(self, token, block, *, captured_at=None):
        """Accept exactly one prepared PCM block without rebasing capture age."""
        if (captured_at is not None and (isinstance(captured_at, bool)
                or not isinstance(captured_at, (int, float)) or not math.isfinite(captured_at)
                or captured_at < 0)):
            raise ValueError('captured_at must be finite nonnegative QPC seconds')
        if not isinstance(block, BridgePcmBlock):
            raise ValueError('Expected BridgePcmBlock')
        BridgePcmBlock(block.data, block.frames, block.rate, block.channels, block.sample_format, block.peak)
        with self._operation:
            owner = self._active(token)
            if owner is None:
                return False
            try:
                now = self._health(owner)
                source_time = now if captured_at is None else float(captured_at)
                if source_time > now or (owner.last_captured_at is not None and source_time < owner.last_captured_at):
                    self._failure(RuntimeError('Future or out-of-order capture timestamp'), 'invalid_input')
                    raise _Cancelled()
                if now - source_time >= self.input_timeout:
                    self._failure(RuntimeError('Captured audio input expired'), 'stale_input')
                    raise _Cancelled()
                self._check_cancel(owner)
                def before_write():
                    self._check_cancel(owner)
                    if self._now(owner) - source_time >= self.input_timeout:
                        self._failure(RuntimeError('Captured audio expired before host write'), 'stale_input')
                        raise _Cancelled()
                accepted = self.transport.write(block.data, before_write=before_write)
                if type(accepted) is not int or accepted != block.frames:
                    raise RuntimeError('Partial/unknown Bridge host frame acceptance')
                self._check_cancel(owner)
                if self._now(owner) - source_time >= self.input_timeout:
                    self._failure(RuntimeError('Captured audio expired during host write'), 'stale_input')
                    raise _Cancelled()
                owner.last_input = source_time
                owner.last_captured_at = source_time
                owner.last_empty_poll = None
                return True
            except Exception as exc:
                if not isinstance(exc, _Cancelled) or self.snapshot().reason != 'stale_input':
                    self._failure(exc)
                self._cleanup(owner)
                return False

    def request_stop(self):
        """Latch only: accepted I/O and real host cleanup are joined by close."""
        super().request_stop()
        if self.transport is not None:
            self.transport.request_stop()

    def _cleanup(self, owner):
        owner.cancelled.set()
        errors = []
        try:
            self.transport.request_stop()
        except Exception as exc:
            errors.append('host cancel: ' + str(exc))
        confirmed = False
        try:
            complete = self.transport.close()
            state = self.transport.snapshot()
            confirmed = (complete is True and state.host_closed is True
                         and state.cleanup_pending is False)
            if not confirmed:
                errors.append('host close: ' + str(getattr(state, 'cleanup_error', '')
                              or state.error or 'Host cleanup unconfirmed'))
        except Exception as exc:
            errors.append('host close: ' + str(exc))
        pending = not confirmed
        # start/submit/poll already attempted cleanup. The capture engine calls
        # close immediately after they fail; that call must report this failure,
        # not silently consume a second successful retry in the same operation.
        self._cleanup_failed_unreported = pending
        with self._state_lock:
            if not pending and self._owner is owner:
                self._owner = None
            self._set(phase='cleanup_failed' if pending else 'stopped', ready=False,
                      cleanup_pending=pending, cleanup_errors=tuple(errors), host_closed=confirmed,
                      owner_generation=owner.token.generation if pending else None)
        return not pending

    def close(self):
        self.request_stop()
        with self._operation:
            if self._owner is None:
                return True
            if self._cleanup_failed_unreported:
                self._cleanup_failed_unreported = False
                return False
            complete = self._cleanup(self._owner)
            # A direct close has now reported this result to its caller. Another
            # explicit close may retry immediately; no extra failed turn is due.
            self._cleanup_failed_unreported = False
            return complete
