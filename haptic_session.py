"""Offline request/state boundary; deliberately not wired to XInputLight.

No DSP, device discovery, protocol bytes, driver, worker or hardware backend.
One caller serializes events and ticks using one perf_counter/QPC clock epoch.
The injected sink must be bound to the exact connection, not just a slot number.
Capabilities describe that sink's verified contract, not a manufacturer's claim.
"""
from dataclasses import dataclass
from enum import Enum
import math
from numbers import Real
import threading
import time
import uuid
from typing import Callable, Protocol


class Source(Enum):
    AUDIO = 'audio'
    GAME = 'game'
    TRIGGER = 'trigger'


class Origin(Enum):
    MOCK = 'mock'
    AUDIO_PIPELINE = 'audio_pipeline'
    GAME_CAPTURE = 'game_capture'
    USER_PRESET = 'user_preset'
    AUDIO_LINKED = 'audio_linked'
    GAME_EFFECT = 'game_effect'
    COORDINATOR_OUTPUT = 'coordinator_output'


class InputState(Enum):
    NO_INPUT = 'no_input'
    ACTIVE = 'active'
    EXPIRED = 'expired'
    ENDED = 'ended'
    DISABLED = 'disabled'


class Support(Enum):
    UNKNOWN = 'unknown'
    UNSUPPORTED = 'unsupported'
    SUPPORTED = 'supported'


class EffectKind(Enum):
    RELEASE = 'release'
    RESISTANCE = 'resistance'
    RECOIL = 'recoil'


class MixPolicy(Enum):
    SUM_CLAMP = 'sum_clamp'
    MAX = 'max'


class Admission(Enum):
    ACCEPTED = 'accepted'
    INACTIVE = 'inactive'
    WRONG_SESSION = 'wrong_session'
    OLD_SOURCE = 'old_source'
    REVERSED = 'reversed'
    FUTURE = 'future'
    EXPIRED = 'expired'
    UNKNOWN_CAPABILITY = 'unknown_capability'
    UNSUPPORTED = 'unsupported'


class Phase(Enum):
    STOPPED = 'stopped'
    RUNNING = 'running'
    STOPPING = 'stopping'
    DISCONNECTED = 'disconnected'


class OutputState(Enum):
    UNOWNED = 'unowned'
    LIVE = 'live'
    CLEARED = 'cleared'
    UNKNOWN = 'unknown'
    ABSENT = 'absent'


def _finite(value, name):
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
        raise ValueError(f'{name} must be finite')
    return float(value)


def _unit(value, name):
    if not 0 <= _finite(value, name) <= 1:
        raise ValueError(f'{name} must be in 0..1')


def _positive_int(value, name):
    if type(value) is not int or value < 1:
        raise ValueError(f'{name} must be a positive integer')


@dataclass(frozen=True)
class Binding:
    # IDs are supplied by a future acquisition/binding layer. No PID/slot lookup
    # is inferred here; mock IDs are never evidence of a real device identity.
    target_game: str
    logical_controller: str
    physical_device: str
    connection_generation: int
    slot: int

    def __post_init__(self):
        for name in ('target_game', 'logical_controller', 'physical_device'):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise ValueError(f'{name} must be a nonempty identity')
        _positive_int(self.connection_generation, 'connection_generation')
        if type(self.slot) is not int or not 0 <= self.slot <= 3:
            raise ValueError('slot must be in 0..3; it is not a physical identity')


@dataclass(frozen=True)
class Motors:
    low: float = 0.
    high: float = 0.

    def __post_init__(self):
        _unit(self.low, 'low motor strength')
        _unit(self.high, 'high motor strength')


@dataclass(frozen=True)
class Effect:
    """Logical preset intent, not a device waveform or adaptive game command.

    strength is normalized requested effort; RECOIL names a backend preset.
    Timing/shape are intentionally unspecified until a verified adapter exists.
    """
    kind: EffectKind = EffectKind.RELEASE
    strength: float = 0.

    def __post_init__(self):
        if not isinstance(self.kind, EffectKind):
            raise ValueError('Expected EffectKind')
        _unit(self.strength, 'trigger strength')
        if self.kind is EffectKind.RELEASE and self.strength != 0:
            raise ValueError('Release has zero strength')


@dataclass(frozen=True)
class Triggers:
    left: Effect = Effect()
    right: Effect = Effect()

    def __post_init__(self):
        if not isinstance(self.left, Effect) or not isinstance(self.right, Effect):
            raise ValueError('Expected logical trigger effects')


@dataclass(frozen=True)
class Capabilities:
    label: str
    body: Support = Support.UNKNOWN
    resistance: Support = Support.UNKNOWN
    recoil: Support = Support.UNKNOWN
    release: Support = Support.UNKNOWN

    def __post_init__(self):
        if not self.label or any(not isinstance(getattr(self, k), Support)
                                 for k in ('body', 'resistance', 'recoil', 'release')):
            raise ValueError('Expected explicit capability evidence label and Support values')

    def effect_support(self, kind):
        return getattr(self, kind.value)


@dataclass(frozen=True)
class SourceHandle:
    session: str
    binding: Binding
    source: Source
    generation: int
    origin: Origin


@dataclass(frozen=True)
class Request:
    handle: SourceHandle
    sequence: int
    at: float
    value: Motors | Triggers
    expires_at: float | None = None

    def __post_init__(self):
        if not isinstance(self.handle, SourceHandle) or not isinstance(self.handle.source, Source):
            raise ValueError('Expected a source handle')
        _positive_int(self.sequence, 'sequence')
        if _finite(self.at, 'at') < 0:
            raise ValueError('at must use nonnegative QPC seconds')
        expected = Triggers if self.handle.source is Source.TRIGGER else Motors
        if type(self.value) is not expected:
            raise ValueError('Request payload does not match source; outputs are not inputs')
        if self.handle.source is Source.AUDIO and self.expires_at is None:
            raise ValueError('Audio requires an explicit capture-based expiry')
        if self.expires_at is not None and _finite(self.expires_at, 'expires_at') <= self.at:
            raise ValueError('Expiry must follow the original event time')


@dataclass(frozen=True)
class SourceView:
    state: InputState
    handle: SourceHandle | None
    request: Request | None


@dataclass(frozen=True)
class MixFrame:
    session: str
    binding: Binding
    at: float
    body: Motors
    triggers: Triggers
    unclipped: tuple[float, float]
    saturated: tuple[bool, bool]
    # Snapshot keeps zero, no input, expiry, end and disable observably distinct.
    audio: SourceView
    game: SourceView
    trigger: SourceView
    origin: Origin = Origin.COORDINATOR_OUTPUT


class Sink(Protocol):
    def body(self, binding: Binding, value: Motors) -> None: ...
    def triggers(self, binding: Binding, value: Triggers) -> None: ...
    def release_triggers(self, binding: Binding) -> None: ...


class HapticSession:
    """Small synchronous offline coordinator; tick scheduling is caller-owned.

    Explicit policy, no default final mixer/physical gain. Source gains are
    attenuation (0..1) in this experiment. Source loss removes only that source;
    output failure or user stop invalidates all sources before cleanup. There
    is no cross-process output ownership enforcement in this offline class.
    """
    def __init__(self, sink: Sink, *, policy: MixPolicy,
                 audio_gain: float = 1., game_gain: float = 1.,
                 clock: Callable[[], float] = time.perf_counter):
        if not isinstance(policy, MixPolicy):
            raise ValueError('Choose a mixing policy explicitly')
        _unit(audio_gain, 'audio gain')
        _unit(game_gain, 'game gain')
        self._sink, self._clock = sink, clock
        self._policy = policy
        self._gains = {Source.AUDIO: audio_gain, Source.GAME: game_gain}
        self._thread = threading.get_ident()
        self._dispatching = False
        self._time = None
        self._session = ''
        self._generation = {s: 0 for s in Source}
        self._sources = {s: SourceView(InputState.NO_INPUT, None, None) for s in Source}
        self._connections = {}
        self._binding = None
        self._capabilities = None
        self._phase = Phase.STOPPED
        self._body_state = OutputState.UNOWNED
        self._trigger_state = OutputState.UNOWNED
        self._errors = []
        self._last_body = None
        self._last_triggers = None

    # Public snapshots cannot retarget failed cleanup or replace its obligations.
    @property
    def binding(self):
        return self._binding

    @property
    def capabilities(self):
        return self._capabilities

    @property
    def phase(self):
        return self._phase

    @property
    def body_state(self):
        return self._body_state

    @property
    def trigger_state(self):
        return self._trigger_state

    @property
    def policy(self):
        return self._policy

    @property
    def errors(self):
        return tuple(self._errors)

    def _check_caller(self):
        if threading.get_ident() != self._thread or self._dispatching:
            raise RuntimeError('Events must be serialized by the owning caller; no sink reentry')

    def _now(self):
        try:
            now = _finite(self._clock(), 'clock')
            if now < 0 or (self._time is not None and now < self._time):
                raise ValueError('Monotonic clock moved backwards')
        except Exception:
            self._halt()
            raise
        self._time = now
        return now

    def start(self, binding: Binding, capabilities: Capabilities):
        self._check_caller()
        if self.phase not in (Phase.STOPPED, Phase.DISCONNECTED):
            raise RuntimeError('Stop and complete owned output cleanup before restarting')
        if not isinstance(binding, Binding) or not isinstance(capabilities, Capabilities):
            raise ValueError('Expected binding and capabilities')
        if capabilities.body is not Support.SUPPORTED:
            raise ValueError('This sink has not verified body output support')
        previous = self._connections.get(binding.physical_device)
        if previous is not None and (binding.connection_generation < previous[0]
                                    or (binding.connection_generation == previous[0]
                                        and (previous[1] != binding.slot or previous[2]))):
            raise ValueError('Reconnect, slot change or mode change requires a new connection generation')
        self._now()
        self._connections[binding.physical_device] = (binding.connection_generation, binding.slot, False)
        self._binding, self._capabilities = binding, capabilities
        self._session = uuid.uuid4().hex
        self._sources = {s: SourceView(InputState.NO_INPUT, None, None) for s in Source}
        self._body_state = OutputState.UNOWNED
        self._trigger_state = OutputState.UNOWNED
        self._last_body = self._last_triggers = None
        self._phase = Phase.RUNNING

    def open_source(self, source: Source, origin: Origin):
        self._check_caller()
        if self.phase is not Phase.RUNNING:
            raise RuntimeError('No running session')
        allowed = {Source.AUDIO: (Origin.MOCK, Origin.AUDIO_PIPELINE),
                   Source.GAME: (Origin.MOCK, Origin.GAME_CAPTURE),
                   Source.TRIGGER: (Origin.MOCK, Origin.USER_PRESET, Origin.AUDIO_LINKED, Origin.GAME_EFFECT)}
        if source not in allowed or origin not in allowed[source]:
            raise ValueError('Origin cannot feed this source (output feedback is forbidden)')
        self._generation[source] += 1
        handle = SourceHandle(self._session, self.binding, source, self._generation[source], origin)
        self._sources[source] = SourceView(InputState.NO_INPUT, handle, None)
        return handle

    def _admit_handle(self, handle):
        if not isinstance(handle, SourceHandle):
            raise ValueError('Expected a source handle')
        if self.phase is not Phase.RUNNING:
            return Admission.INACTIVE
        if handle.session != self._session or handle.binding != self.binding:
            return Admission.WRONG_SESSION
        if handle.source not in self._sources or self._sources[handle.source].handle != handle:
            return Admission.OLD_SOURCE
        return Admission.ACCEPTED

    def check_request(self, request: Request):
        """Check admission without replacing an input or advancing its order.

        Stateful producers can reject old PCM before processing it, then call
        submit() to recheck after processing. This is not a reservation. Clock
        failure retains the existing global stop/cleanup behavior.
        """
        self._check_caller()
        if type(request) is not Request:
            raise ValueError('Expected an input Request, never a mixed output frame')
        result = self._admit_handle(request.handle)
        if result is not Admission.ACCEPTED:
            return result
        now = self._now()
        source = request.handle.source
        previous = self._sources[source].request
        if previous and (request.sequence <= previous.sequence or request.at < previous.at):
            return Admission.REVERSED
        if request.at > now:
            return Admission.FUTURE
        if source is Source.TRIGGER:
            # Release capability is required before accepting any effect: cleanup
            # must be a separately supported operation, never body-zero.
            support = [self.capabilities.release] + [self.capabilities.effect_support(e.kind)
                                                     for e in (request.value.left, request.value.right)]
            if Support.UNSUPPORTED in support:
                return Admission.UNSUPPORTED
            if Support.UNKNOWN in support:
                return Admission.UNKNOWN_CAPABILITY
        return (Admission.EXPIRED if request.expires_at is not None and now >= request.expires_at
                else Admission.ACCEPTED)

    def submit(self, request: Request):
        result = self.check_request(request)
        if result not in (Admission.ACCEPTED, Admission.EXPIRED):
            return result
        source = request.handle.source
        expired = result is Admission.EXPIRED
        self._sources[source] = SourceView(InputState.EXPIRED if expired else InputState.ACTIVE,
                                          request.handle, request)
        return result

    def end_source(self, handle: SourceHandle, *, disabled=False):
        self._check_caller()
        if type(disabled) is not bool:
            raise ValueError('disabled must be boolean')
        result = self._admit_handle(handle)
        if result is Admission.ACCEPTED:
            self._sources[handle.source] = SourceView(InputState.DISABLED if disabled else InputState.ENDED,
                                                      None, self._sources[handle.source].request)
        return result

    def set_gain(self, source: Source, gain: float):
        self._check_caller()
        if source not in self._gains:
            raise ValueError('Only audio/game motor gains are defined')
        _unit(gain, 'source gain')
        self._gains[source] = gain

    def _expire(self, now):
        for source, view in self._sources.items():
            request = view.request
            if (view.state is InputState.ACTIVE and request.expires_at is not None
                    and now >= request.expires_at):
                self._sources[source] = SourceView(InputState.EXPIRED, view.handle, request)

    def source_view(self, source: Source):
        self._check_caller()
        self._expire(self._now())
        return self._sources[source]

    def _call(self, method, *args):
        self._dispatching = True
        try:
            method(self.binding, *args)
        finally:
            self._dispatching = False

    def tick(self):
        self._check_caller()
        if self.phase is not Phase.RUNNING:
            raise RuntimeError('No running session')
        now = self._now()
        self._expire(now)
        values = []
        for source in (Source.AUDIO, Source.GAME):
            view = self._sources[source]
            value = view.request.value if view.state is InputState.ACTIVE else Motors()
            values.append((value.low * self._gains[source], value.high * self._gains[source]))
        raw = tuple((a + b if self.policy is MixPolicy.SUM_CLAMP else max(a, b))
                    for a, b in zip(*values))
        body = Motors(*(min(1., v) for v in raw))
        view = self._sources[Source.TRIGGER]
        triggers = view.request.value if view.state is InputState.ACTIVE else Triggers()
        frame = MixFrame(self._session, self.binding, now, body, triggers, raw,
                         tuple(v > 1 for v in raw), *(self._sources[s] for s in Source))
        try:
            if body != self._last_body:
                self._body_state = OutputState.UNKNOWN  # even a failed write may take effect
                self._call(self._sink.body, body)
                self._body_state = OutputState.CLEARED if body == Motors() else OutputState.LIVE
                self._last_body = body
            if triggers != self._last_triggers:
                if triggers != Triggers():
                    self._trigger_state = OutputState.UNKNOWN
                    self._call(self._sink.triggers, triggers)
                    self._trigger_state = OutputState.LIVE
                elif self.trigger_state in (OutputState.LIVE, OutputState.UNKNOWN):
                    self._trigger_state = OutputState.UNKNOWN
                    self._call(self._sink.release_triggers)
                    self._trigger_state = OutputState.CLEARED
                self._last_triggers = triggers
        except Exception as exc:
            self._errors.append(f'output: {type(exc).__name__}: {exc}')
            self._halt()
            raise
        return frame

    def _invalidate(self):
        self._sources = {s: SourceView(InputState.ENDED, None, v.request)
                         for s, v in self._sources.items()}

    def _cleanup(self):
        # Do not retry a cleared resource just because the other resource failed.
        for attr, method, args in (('_body_state', self._sink.body, (Motors(),)),
                                   ('_trigger_state', self._sink.release_triggers, ())):
            if getattr(self, attr) not in (OutputState.LIVE, OutputState.UNKNOWN):
                continue
            setattr(self, attr, OutputState.UNKNOWN)
            try:
                self._call(method, *args)
            except Exception as exc:
                self._errors.append(f'{attr[1:]} cleanup: {type(exc).__name__}: {exc}')
            else:
                setattr(self, attr, OutputState.CLEARED)
        pending = OutputState.UNKNOWN in (self.body_state, self.trigger_state)
        self._phase = Phase.STOPPING if pending else Phase.STOPPED
        return not pending

    def _halt(self):
        if self.phase in (Phase.RUNNING, Phase.STOPPING):
            self._phase = Phase.STOPPING
            self._invalidate()  # before any synchronous sink can attempt reentry
            return self._cleanup()
        return True

    def stop(self):
        self._check_caller()
        return self._halt()

    def retry_cleanup(self):
        self._check_caller()
        return self._cleanup() if self.phase is Phase.STOPPING else True

    def disconnect(self, binding: Binding):
        """Caller reports confirmed absence/mode loss of the bound endpoint.

        No zero/release is claimed delivered. Never write cleanup to a reused
        XInput slot. A real adapter must establish this evidence independently.
        """
        self._check_caller()
        if binding != self.binding or self.phase not in (Phase.RUNNING, Phase.STOPPING):
            return False
        self._connections[binding.physical_device] = (binding.connection_generation, binding.slot, True)
        self._invalidate()
        for attr in ('_body_state', '_trigger_state'):
            if getattr(self, attr) in (OutputState.LIVE, OutputState.UNKNOWN):
                setattr(self, attr, OutputState.ABSENT)
        self._phase = Phase.DISCONNECTED
        return True
