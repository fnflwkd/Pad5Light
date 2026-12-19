"""Offline Bridge output ownership adapter; no Windows/USB transport exists here.

The pinned DS5_Bridge 2.0.1 source has no complete neutral-state readback,
conditional restoration lease or owned firmware-buffer flush acknowledgement.
Those operations below are *simulation contracts*, not inferred Bridge commands.
Only OfflineBridgeTransport subclasses are accepted; production/default startup
fails closed. This module is deliberately not registered with UnifiedSession.

A caller explicitly revalidates, starts, then submits BridgePcmBlock objects.
It must call poll while input is absent (there is no watchdog thread here).
request_stop invalidates new work immediately; already accepted I/O may finish.
close joins serialized operations and
confirms cleanup. A close/write/restore failure retains the same owner for retry.
No zero block is substituted for stop, and no speaker/trigger reset is issued.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import math
import threading
import time

from bridge_pipeline import BridgePcmBlock


BRIDGE_COMMIT = 'ba839b5104ffb775a4f20a3f5426be98b387c1a8'
REQUIRED_SIMULATED_CAPABILITIES = frozenset({
    'exclusive_rear_lease', 'full_neutral_readback',
    'conditional_restore', 'owned_firmware_flush',
})


class BridgeDeviceAbsent(OSError):
    """The exact bound device/controller is absent, not an unknown I/O error."""


class UnsupportedBridgeContract(RuntimeError):
    """Required format, profile or ownership guarantees are unavailable."""


class BridgeRevalidationRequired(RuntimeError):
    """Binding, settings or connection changed; explicit revalidation is needed."""


class _Cancelled(RuntimeError):
    pass


@dataclass(frozen=True)
class BridgeBinding:
    board_id: str
    controller_id: str
    endpoint_id: str
    container_id: str
    generation: int
    source_commit: str = BRIDGE_COMMIT
    protocol: tuple = (1, 24)
    schema: int = 2
    board_profile: str = 'Pico2 W'
    physical_controller: str = 'DualSense'
    persona: str = 'DS'
    rate: int = 48000
    channels: int = 4
    sample_format: str = '<i2'


@dataclass(frozen=True)
class BridgeObservation:
    binding: BridgeBinding
    settings_revision: int
    uptime: int
    neutral: bool = False
    capabilities: frozenset = frozenset()


@dataclass(frozen=True)
class TemporarySettingsSnapshot:
    """Opaque complete *simulated* state, bound to one connection and revision."""
    binding: BridgeBinding
    settings_revision: int
    payload: bytes


@dataclass(frozen=True)
class BridgeSessionToken:
    generation: int
    binding: BridgeBinding


@dataclass(frozen=True)
class BridgeValidationToken:
    """Opaque identity checked by start; copying its fields cannot authorize work."""
    generation: int
    binding: BridgeBinding


@dataclass(frozen=True)
class BridgeOutputStatus:
    phase: str = 'stopped'
    reason: str = 'stopped'
    error: str = ''
    cleanup_errors: tuple = ()
    owner_generation: int | None = None
    cleanup_pending: bool = False
    ready: bool = False
    simulated: bool = True


class OfflineBridgeTransport:
    """Base for explicit simulations, never a live-transport capability flag.

    Implement observe, acquire, snapshot_settings, apply_temporary, open_output,
    write, stop_output, discard_buffers, close_output, restore_settings, release.
    Acquire must atomically compare the expected observation and take its lease.
    apply_temporary returns the new observation including settings revision.
    restore_settings(token, snapshot, expected) must refuse a changed binding or
    lost settings lease. Cleanup methods return literal True only on confirmed
    completion; discard_buffers includes simulated owned firmware/BT tails.
    write returns the exact number of accepted frames. Constructors do no I/O.

    The adapter records debt before every potentially partial side effect.
    Implementations must permit idempotent cleanup after partial initialization.
    """


@dataclass
class _Owner:
    token: BridgeSessionToken
    expected: BridgeObservation
    cancelled: threading.Event = field(default_factory=threading.Event)
    control: bool = False
    settings: TemporarySettingsSnapshot | None = None
    restore_pending: bool = False
    output: bool = False
    stop_pending: bool = False
    buffers: bool = False
    capture: bool = False
    last_input: float = 0.
    last_clock: float = 0.
    last_captured_at: float | None = None


class BridgeOutputAdapter:
    """Serialized simulation adapter, requiring explicit input-expiry policy.

    Capture, if supplied, implements open(token), close(token)->True. It must
    reject callbacks using an old token, as submit does. Neither capture nor
    transport starts in construction/revalidate. Successful stop consumes the
    validation: restarting always requires revalidate and creates a new token.
    """
    def __init__(self, transport=None, *, capture=None, input_timeout,
                 clock=time.monotonic):
        if (isinstance(input_timeout, bool) or not isinstance(input_timeout, (int, float))
                or not math.isfinite(input_timeout) or input_timeout <= 0):
            raise ValueError('A finite positive experimental input_timeout is required')
        self.transport = transport
        self.capture = capture
        self.input_timeout = float(input_timeout)
        self._clock = clock
        self._state_lock = threading.RLock()
        self._operation = threading.RLock()
        self._owner = None
        self._validated = None
        self._generation = 0
        self._validation_generation = 0
        self._stop_revision = 0
        self._status = BridgeOutputStatus()

    def snapshot(self):
        with self._state_lock:
            return self._status

    def _set(self, **values):
        with self._state_lock:
            self._status = replace(self._status, **values)

    def _observe(self):
        if not isinstance(self.transport, OfflineBridgeTransport):
            raise UnsupportedBridgeContract(
                'No live Bridge transport: full neutral, restore and firmware flush contracts are unresolved')
        methods = ('observe', 'acquire', 'snapshot_settings', 'apply_temporary', 'open_output',
                   'write', 'stop_output', 'discard_buffers', 'close_output', 'restore_settings', 'release')
        if any(not callable(getattr(self.transport, name, None)) for name in methods):
            raise UnsupportedBridgeContract('Incomplete offline transport implementation')
        if self.capture is not None and any(not callable(getattr(self.capture, name, None)) for name in ('open', 'close')):
            raise UnsupportedBridgeContract('Incomplete capture ownership implementation')
        result = self.transport.observe()
        return self._validate_observation(result)

    @staticmethod
    def _validate_observation(result):
        if not isinstance(result, BridgeObservation) or not isinstance(result.binding, BridgeBinding):
            raise UnsupportedBridgeContract('A complete bound observation is required')
        b = result.binding
        ids = (b.board_id, b.controller_id, b.endpoint_id, b.container_id)
        if (any(type(value) is not str or not value.strip() or set(value) == {'0'} for value in ids)
                or type(b.generation) is not int or b.generation < 1
                or b.source_commit != BRIDGE_COMMIT or type(b.protocol) is not tuple
                or len(b.protocol) != 2 or any(type(value) is not int for value in b.protocol)
                or b.protocol != (1, 24) or type(b.schema) is not int or b.schema != 2
                or (b.board_profile, b.physical_controller, b.persona) != ('Pico2 W', 'DualSense', 'DS')
                or type(b.rate) is not int or b.rate != 48000
                or type(b.channels) is not int or b.channels != 4 or b.sample_format != '<i2'
                or type(result.settings_revision) is not int or result.settings_revision < 0
                or type(result.uptime) is not int or result.uptime < 0
                or type(result.neutral) is not bool
                or type(result.capabilities) is not frozenset
                or not REQUIRED_SIMULATED_CAPABILITIES <= result.capabilities):
            raise UnsupportedBridgeContract('Unsupported or incomplete simulated Bridge contract')
        return result

    @staticmethod
    def _same(expected, observed):
        if (replace(expected, uptime=observed.uptime) != observed
                or observed.uptime < expected.uptime):
            raise BridgeRevalidationRequired('Bridge connection, endpoint, settings or uptime changed')

    def _failure(self, exc, reason=None):
        with self._state_lock:
            if isinstance(exc, _Cancelled) and self._status.reason not in ('running', 'starting', 'validated', 'stopped'):
                self._validated = None
                if self._owner is not None:
                    self._owner.cancelled.set()
                self._set(ready=False, cleanup_pending=self._owner is not None)
                return
        if reason is None:
            reason = ('device_absent' if isinstance(exc, BridgeDeviceAbsent) else
                      'unsupported' if isinstance(exc, UnsupportedBridgeContract) else
                      'revalidation_required' if isinstance(exc, BridgeRevalidationRequired) else
                      'stopped' if isinstance(exc, _Cancelled) else 'error')
        with self._state_lock:
            self._validated = None
            if self._owner is not None:
                self._owner.cancelled.set()
            self._set(ready=False, phase='stopping' if self._owner else 'stopped',
                      reason=reason, error='' if isinstance(exc, _Cancelled) else str(exc),
                      cleanup_pending=self._owner is not None)

    def revalidate(self):
        """Read-only simulation inspection, never automatic output authorization."""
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
                    validation = BridgeValidationToken(self._validation_generation, observation.binding)
                    self._validated = (validation, observation)
                    self._set(phase='validated', reason='validated', error='', cleanup_errors=())
                return validation
            except Exception as exc:
                self._failure(exc)
                return False

    def _check_cancel(self, owner):
        if owner.cancelled.is_set():
            raise _Cancelled()

    def _now(self, owner):
        value = float(self._clock())
        if not math.isfinite(value) or value < owner.last_clock:
            raise RuntimeError('Clock is nonfinite or moved backwards')
        owner.last_clock = value
        return value

    def start(self, validation=None, *, temporary_settings=False):
        if type(temporary_settings) is not bool:
            raise ValueError('temporary_settings must be bool')
        with self._state_lock:
            revision = self._stop_revision
        with self._operation:
            with self._state_lock:
                if (self._owner is not None or self._validated is None or revision != self._stop_revision
                        or validation is not self._validated[0]):
                    return None
                expected, self._validated = self._validated[1], None
                self._generation += 1
                owner = _Owner(BridgeSessionToken(self._generation, expected.binding), expected)
                self._owner = owner
                self._set(phase='starting', reason='starting', owner_generation=self._generation,
                          cleanup_pending=True, error='', cleanup_errors=())
            try:
                observed = self._observe()
                self._same(expected, observed)
                owner.expected = observed
                self._check_cancel(owner)
                owner.control = True
                self.transport.acquire(owner.token, observed)
                self._check_cancel(owner)
                if temporary_settings:
                    saved = self.transport.snapshot_settings(owner.token)
                    if (not isinstance(saved, TemporarySettingsSnapshot) or saved.binding != observed.binding
                            or saved.settings_revision != observed.settings_revision or type(saved.payload) is not bytes):
                        raise UnsupportedBridgeContract('Complete bound settings snapshot unavailable')
                    owner.settings = saved
                    self._check_cancel(owner)
                    owner.restore_pending = True
                    changed = self.transport.apply_temporary(owner.token, saved)
                    # Re-read/validate the returned state through the same strict path.
                    actual = self._observe()
                    self._validate_observation(changed)
                    self._same(changed, actual)
                    if (actual.binding != observed.binding
                            or actual.uptime < observed.uptime or not actual.neutral):
                        raise BridgeRevalidationRequired('Temporary neutral settings were not confirmed')
                    owner.expected = actual
                    self._check_cancel(owner)
                if not owner.expected.neutral:
                    raise UnsupportedBridgeContract('Neutral state is not confirmed')
                owner.output = owner.stop_pending = owner.buffers = True
                self.transport.open_output(owner.token, owner.expected)
                self._check_cancel(owner)
                if self.capture is not None:
                    owner.capture = True
                    self.capture.open(owner.token)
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

    def _active(self, token):
        with self._state_lock:
            owner = self._owner
            return owner if (owner is not None and token is owner.token
                             and not owner.cancelled.is_set() and self._status.ready) else None

    @staticmethod
    def _expiry_origin(owner):
        return owner.last_input

    def _health(self, owner):
        self._check_cancel(owner)
        observed = self._observe()
        self._same(owner.expected, observed)
        owner.expected = observed
        now = self._now(owner)
        if now - self._expiry_origin(owner) >= self.input_timeout:
            self._failure(RuntimeError('Audio input expired'), 'stale_input')
            raise _Cancelled()
        self._check_cancel(owner)
        return now

    def submit(self, token, block, *, captured_at=None):
        """Submit PCM; optional capture QPC time preserves original input expiry.

        The caller must inject the same perf_counter clock when supplying capture
        timestamps. Equal timestamps are valid fragments of a helper packet.
        """
        if captured_at is not None and (isinstance(captured_at, bool)
                or not isinstance(captured_at, (int, float)) or not math.isfinite(captured_at)
                or captured_at < 0):
            raise ValueError('captured_at must be finite nonnegative QPC seconds')
        if not isinstance(block, BridgePcmBlock):
            raise ValueError('Expected validated BridgePcmBlock')
        # Revalidate at the I/O boundary, including maliciously mutated frozen values.
        BridgePcmBlock(block.data, block.frames, block.rate, block.channels,
                       block.sample_format, block.peak)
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
                accepted = self.transport.write(owner.token, block)
                if type(accepted) is not int or accepted != block.frames:
                    raise RuntimeError('Partial/unknown Bridge frame acceptance')
                self._check_cancel(owner)
                if captured_at is not None and self._now(owner) - source_time >= self.input_timeout:
                    self._failure(RuntimeError('Captured audio expired during accepted write'), 'stale_input')
                    raise _Cancelled()
                owner.last_input = source_time
                owner.last_captured_at = source_time
                return True
            except Exception as exc:
                if not isinstance(exc, _Cancelled) or self.snapshot().reason != 'stale_input':
                    self._failure(exc)
                self._cleanup(owner)
                return False

    def poll(self, token):
        """Caller-driven expiry/connection check, including periods without PCM."""
        with self._operation:
            owner = self._active(token)
            if owner is None:
                return False
            try:
                self._health(owner)
                return True
            except Exception as exc:
                if not isinstance(exc, _Cancelled) or self.snapshot().reason != 'stale_input':
                    self._failure(exc)
                self._cleanup(owner)
                return False

    def capture_failed(self, token, error):
        with self._state_lock:
            owner = self._owner
            if owner is None or token is not owner.token or owner.cancelled.is_set():
                return False
            was_ready = self._status.ready
            self._failure(RuntimeError(str(error)), 'capture_error')
        # start owns partial initialization and will clean after open returns.
        if was_ready:
            with self._operation:
                if self._owner is owner:
                    self._cleanup(owner)
        return True

    def request_stop(self):
        """Nonblocking cancellation; close confirms the serialized cleanup."""
        with self._state_lock:
            self._stop_revision += 1
            self._validated = None
            if self._owner is not None:
                self._owner.cancelled.set()
            self._set(ready=False, phase='stopping' if self._owner else 'stopped', reason='stopped',
                      cleanup_pending=self._owner is not None)

    def _cleanup(self, owner):
        errors = []
        def finish(flag, target, method, *args):
            if not getattr(owner, flag):
                return
            try:
                callback = getattr(target, method)
                if callback(owner.token, *args) is not True:
                    raise RuntimeError('completion not confirmed')
                setattr(owner, flag, False)
            except Exception as exc:
                errors.append(f'{flag}: {exc}')
        if owner.capture:
            finish('capture', self.capture, 'close')
        if owner.stop_pending:
            finish('stop_pending', self.transport, 'stop_output')
        if not owner.stop_pending and owner.buffers:
            finish('buffers', self.transport, 'discard_buffers')
        if not owner.stop_pending and not owner.buffers and owner.output:
            finish('output', self.transport, 'close_output')
        if not owner.output and not owner.buffers and not owner.stop_pending and owner.restore_pending:
            finish('restore_pending', self.transport, 'restore_settings', owner.settings, owner.expected)
        if not any((owner.capture, owner.output, owner.stop_pending, owner.buffers, owner.restore_pending)) and owner.control:
            finish('control', self.transport, 'release')
        pending = any((owner.capture, owner.output, owner.stop_pending, owner.buffers, owner.restore_pending, owner.control))
        with self._state_lock:
            if not pending and self._owner is owner:
                self._owner = None
            self._set(phase='cleanup_failed' if pending else 'stopped', ready=False,
                      cleanup_pending=pending, cleanup_errors=tuple(errors),
                      owner_generation=owner.token.generation if pending else None)
        return not pending

    def close(self):
        """Wait for accepted operations; retry each unconfirmed cleanup debt."""
        self.request_stop()
        with self._operation:
            return True if self._owner is None else self._cleanup(self._owner)
