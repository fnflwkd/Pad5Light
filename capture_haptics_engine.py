"""Offline, caller-stepped capture lifecycle for the shared haptic contracts.

An injected capture implements the existing open/read/close interface. read()
must be bounded/nonblocking: None means temporarily no packet, never EOF.
No production capture, XInput backend or worker is constructed by this module.
The caller schedules step(); this is not a replacement for a live watchdog.
"""
from dataclasses import dataclass
from enum import Enum
import threading
import time
from typing import Protocol

import numpy as np

from audio_haptics_adapter import AudioHapticsAdapter
from haptic_session import (Admission, HapticSession, InputState, MixPolicy,
                            OutputState, Phase, Request, Source)


class Packet(Protocol):
    pcm: bytes
    captured_at: float
    sample_rate: int
    channels: int


class Capture(Protocol):
    def open(self): ...
    def read(self) -> Packet | None: ...
    def close(self): ...


class AudioState(Enum):
    IDLE = 'idle'
    STARTING = 'starting'
    WAITING = 'waiting'
    ACTIVE = 'active'
    STALLED = 'stalled'
    ENDED = 'ended'
    ERROR = 'error'
    STOPPED = 'stopped'


@dataclass(frozen=True)
class LifecycleStatus:
    phase: Phase
    audio: AudioState
    busy: bool
    capture_cleanup_pending: bool
    adapter_cleanup_pending: bool
    packets: int
    last_admission: Admission | None
    body: OutputState
    triggers: OutputState
    errors: tuple[str, ...]


class CaptureHapticsEngine:
    """One owner for capture, audio adapter and HapticSession.

    Ordinary capture/DSP errors are recorded in snapshot(), end only audio,
    and return a game/trigger-only frame on step(). Sink failure delegates global
    invalidation/cleanup to HapticSession. stop() prioritizes output cleanup over
    capture cleanup. A close failure retains the exact capture for explicit retry.
    """
    def __init__(self, sink, *, policy: MixPolicy, clock=time.perf_counter,
                 adapter_factory=AudioHapticsAdapter):
        self._session = HapticSession(sink, policy=policy, clock=clock)
        self._adapter_factory = adapter_factory
        self._owner = threading.get_ident()
        self._operation = None
        self._stopping = False
        self._capture = None
        self._close_due = False
        self._adapter = None
        self._active = False
        self._generation = 0
        self._sequence = 0
        self._packets = 0
        self._last_admission = None
        self._audio = AudioState.IDLE
        self._errors = []

    def _check(self, *, allow_busy=False):
        if threading.get_ident() != self._owner:
            raise RuntimeError('Lifecycle operations require the owning caller')
        if self._stopping or (self._operation is not None and not allow_busy):
            raise RuntimeError('Lifecycle operation or cleanup still in progress')

    def snapshot(self):
        self._check(allow_busy=True)
        return LifecycleStatus(self._session.phase, self._audio,
                               self._operation is not None,
                               self._capture is not None and not self._active,
                               self._adapter is not None and not self._active,
                               self._packets, self._last_admission,
                               self._session.body_state, self._session.trigger_state,
                               tuple(self._errors) + self._session.errors)

    def start(self, binding, capabilities):
        self._check()
        if self._capture is not None or self._adapter is not None:
            raise RuntimeError('Previous capture cleanup is incomplete')
        self._session.start(binding, capabilities)
        self._audio = AudioState.IDLE
        self._last_admission = None
        self._packets = 0

    def open_source(self, source, origin):
        self._check()
        if source not in (Source.GAME, Source.TRIGGER):
            raise ValueError('Audio source ownership belongs to start_audio()')
        return self._session.open_source(source, origin)

    def submit(self, request):
        self._check()
        if not isinstance(request, Request) or request.handle.source not in (Source.GAME, Source.TRIGGER):
            raise ValueError('Only external game/trigger requests are accepted here')
        return self._session.submit(request)

    def end_source(self, handle, *, disabled=False):
        self._check()
        if handle.source not in (Source.GAME, Source.TRIGGER):
            raise ValueError('Use end_audio() for the owned audio source')
        return self._session.end_source(handle, disabled=disabled)

    def _current(self, generation):
        return (self._active and self._generation == generation
                and self._session.phase is Phase.RUNNING)

    def _error(self, stage, error):
        self._errors.append(f'{stage}: {type(error).__name__}: {error}')

    def _retire_audio(self, state):
        self._generation += 1
        self._active = False
        self._close_due = True
        self._audio = state
        adapter = self._adapter
        if adapter is not None:
            try:
                adapter.close()
            except BaseException as exc:
                self._error('audio adapter cleanup', exc)
                # A broken revocation path cannot safely leave other outputs
                # running with an audio handle whose state is uncertain.
                self._audio = AudioState.STOPPED
                if self._session.phase is Phase.RUNNING:
                    self._session.stop()
                raise
            self._adapter = None

    def _close_capture(self):
        if self._capture is None or self._active:
            return
        self._close_due = False
        # Keep the owner even if close sets its own "closed" flag before failing.
        try:
            self._capture.close()
        except Exception as exc:
            self._error('capture cleanup', exc)
        except BaseException:
            try:
                self._session.stop()
            finally:
                self._retire_audio(AudioState.STOPPED)
            raise
        else:
            self._capture = None

    def _finish_operation(self):
        # All injected open/read/process calls have returned before close begins.
        # Keep the busy guard during close callbacks to prevent reentrant starts.
        self._operation = 'cleanup'
        try:
            if self._close_due:
                self._close_capture()
        finally:
            self._operation = None

    def _render(self):
        if self._session.phase is not Phase.RUNNING:
            return None
        previous_operation = self._operation
        self._operation = 'render'
        try:
            return self._session.tick()
        except Exception as exc:
            self._error('output', exc)
            self._retire_audio(AudioState.STOPPED)
            return None
        except BaseException:
            # Exceptions raised while rendering an audio error/end do not pass
            # through step's normal error handler. Always invalidate globally.
            try:
                self._session.stop()
            finally:
                self._retire_audio(AudioState.STOPPED)
            raise
        finally:
            self._operation = previous_operation

    def start_audio(self, capture_factory, **settings):
        """Explicit new capture and DSP generation; False records a start error.

        capture_factory is required and is never a default hardware constructor.
        A source failure leaves the overall session available to game/trigger.
        """
        self._check()
        if self._session.phase is not Phase.RUNNING:
            raise RuntimeError('Start a session and finish output cleanup first')
        if self._capture is not None or self._adapter is not None:
            raise RuntimeError('Audio is active or previous capture cleanup is incomplete')
        self._operation = 'open'
        self._generation += 1
        generation = self._generation
        self._active = True
        self._close_due = False
        self._audio = AudioState.STARTING
        self._sequence = self._packets = 0
        self._last_admission = None
        try:
            adapter = self._adapter_factory(self._session, **settings)
            if not self._current(generation):
                adapter.close()
                return False
            self._adapter = adapter
            self._capture = capture_factory()  # Retain owner before open may fail.
            if not self._current(generation):
                return False
            self._capture.open()
            if not self._current(generation):
                return False
            self._audio = AudioState.WAITING
            return True
        except Exception as exc:
            self._error('audio start', exc)
            if self._current(generation):
                self._retire_audio(AudioState.ERROR)
                self._render()  # Remove audio before potentially slow close.
            return False
        except BaseException:
            self.stop()
            raise
        finally:
            self._finish_operation()

    def step(self):
        """Read at most one packet and tick even on None (temporary starvation).

        Fake finite captures may raise EOFError for a normal end. The production
        CaptureSession has no EOF sentinel; None is never converted into EOF.
        """
        self._check()
        if self._session.phase is not Phase.RUNNING:
            return None
        self._operation = 'step'
        generation, capture, adapter = self._generation, self._capture, self._adapter
        try:
            if self._active:
                try:
                    try:
                        packet = capture.read()
                    except EOFError:
                        # This sentinel belongs only to a fake capture's read,
                        # not to a DSP failure that happens to use EOFError.
                        if self._current(generation):
                            self._retire_audio(AudioState.ENDED)
                        packet = None
                    # A stop/end during read cannot feed its late packet to DSP.
                    if not self._current(generation):
                        return self._render()
                    if packet is not None:
                        if (type(packet.sample_rate) is not int or packet.sample_rate != 48000
                                or type(packet.channels) is not int or packet.channels != 2
                                or not isinstance(packet.pcm, bytes) or not packet.pcm
                                or len(packet.pcm) % 4):
                            raise ValueError('Expected complete 48 kHz int16 stereo capture bytes')
                        self._sequence += 1
                        pcm = np.frombuffer(packet.pcm, dtype='<i2').reshape(-1, 2)
                        result = adapter.process(pcm, sequence=self._sequence,
                                                 captured_at=packet.captured_at,
                                                 sample_rate=packet.sample_rate)
                        if self._current(generation):
                            self._last_admission = result.admission
                            if result.admission is Admission.ACCEPTED:
                                self._packets += 1
                except Exception as exc:
                    self._error('audio input/processing', exc)
                    if self._current(generation):
                        self._retire_audio(AudioState.ERROR)
            frame = self._render()
            if frame is not None and self._active:
                if frame.audio.state is InputState.EXPIRED:
                    self._audio = AudioState.STALLED
                elif frame.audio.state is InputState.ACTIVE:
                    self._audio = AudioState.ACTIVE
                else:
                    self._audio = AudioState.WAITING
            return frame
        except BaseException:
            self.stop()
            raise
        finally:
            self._finish_operation()

    def end_audio(self):
        """Explicit source end; apply its removal before closing capture."""
        self._check(allow_busy=self._operation in ('step', 'open'))
        nested = self._operation is not None
        if not nested:
            self._operation = 'end audio'
        try:
            self._retire_audio(AudioState.ENDED)
            return self._render()
        finally:
            if not nested:
                self._finish_operation()

    def stop(self):
        """Invalidate all requests and clear output before capture cleanup.

        During injected open/read/process callbacks, output stops immediately;
        capture close waits for that outer operation to return. Starts stay barred.
        """
        self._check(allow_busy=self._operation in ('step', 'open'))
        nested = self._operation is not None
        if not nested:
            self._operation = 'stop'
        self._stopping = True
        try:
            try:
                self._session.stop()
            finally:
                self._retire_audio(AudioState.STOPPED)
        finally:
            self._stopping = False
            if not nested:
                self._finish_operation()
        return (not nested and self._capture is None and self._adapter is None
                and self._session.phase is Phase.STOPPED)

    def retry_cleanup(self):
        self._check()
        self._operation = 'cleanup'
        try:
            try:
                self._session.retry_cleanup()
                if not self._active and self._adapter is not None:
                    self._adapter.close()
                    self._adapter = None
            finally:
                self._close_capture()
            return ((self._active or (self._capture is None and self._adapter is None))
                    and self._session.phase is not Phase.STOPPING)
        finally:
            self._operation = None
