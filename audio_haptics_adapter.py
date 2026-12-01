"""Offline bridge from the existing PCM pipeline to one audio request source.

No capture, thread, sink write, DSP formula, or device protocol is introduced.
PCM is already channel-processed/resampled 48 kHz int16 stereo. The caller owns
HapticSession ticks, global stop and all game/trigger sources. This adapter is
not wired into XInputEngine or the GUI.
"""
from dataclasses import dataclass, replace
import math
from numbers import Real
import threading

from core import Controls
from haptic_session import Admission, HapticSession, Motors, Origin, Request, Source
from xinput_pipeline import HapticsPipeline, MotorSettings, StudioSettings, validate_controls


@dataclass(frozen=True)
class AudioSubmission:
    admission: Admission
    # None means DSP was not run; never expose preflight zero as an audio result.
    request: Request | None = None
    peak: float | None = None

    @property
    def processed(self):
        return self.request is not None


class AudioHapticsAdapter:
    """One source generation owns one fresh HapticsPipeline.

    A replacement adapter explicitly creates fresh DSP state and a new handle.
    Rejected packets never reopen an old source. Preflight rejections do not
    advance DSP; expiry while processing keeps the original capture deadline.
    PCM/DSP failures end only this handle and propagate the original exception;
    removing that source from physical/logical output requires the caller's tick.
    """
    def __init__(self, session: HapticSession, *, controls=None, studio=None,
                 motors=None, pipeline_factory=HapticsPipeline):
        if not isinstance(session, HapticSession):
            raise ValueError('Expected a HapticSession')
        controls = Controls() if controls is None else controls
        studio = StudioSettings() if studio is None else studio
        motors = MotorSettings() if motors is None else motors
        validate_controls(controls)
        if not isinstance(studio, StudioSettings) or not isinstance(motors, MotorSettings):
            raise ValueError('Expected validated StudioSettings and MotorSettings')
        self._session = session
        self._owner = threading.get_ident()
        self._processing = False
        self._error = None
        self._timeout = motors.stale_ms / 1000.
        self._handle = session.open_source(Source.AUDIO, Origin.AUDIO_PIPELINE)
        try:
            # Keep an independent settings snapshot for this generation.
            self._pipeline = pipeline_factory(replace(controls), studio, motors)
        except BaseException:
            session.end_source(self._handle)
            raise

    @property
    def handle(self):
        return self._handle

    @property
    def error(self):
        return self._error

    def close(self):
        """End this audio generation; never stop another source or write a sink."""
        return self._session.end_source(self._handle)

    def process(self, pcm, *, sequence: int, captured_at: float, sample_rate: int = 48000):
        """Process one original packet, preserving its boundaries and QPC time.

        sequence must increase within this source; equal captured_at is allowed
        for helper packet splits. The session's clock checks both before and
        after DSP. Use the same clock epoch as the capture owner.
        """
        if threading.get_ident() != self._owner or self._processing:
            raise RuntimeError('Audio processing must be serialized; no recursive DSP')
        self._processing = True
        try:
            try:
                if (isinstance(captured_at, bool) or not isinstance(captured_at, Real)
                        or not math.isfinite(captured_at) or captured_at < 0):
                    raise ValueError('captured_at must be finite nonnegative QPC seconds')
                probe = Request(self._handle, sequence, captured_at, Motors(),
                                captured_at + self._timeout)
            except Exception as exc:
                self._fail(exc)
                raise
            admission = self._session.check_request(probe)
            if admission is not Admission.ACCEPTED:
                return AudioSubmission(admission)
            try:
                if type(sample_rate) is not int or sample_rate != 48000:
                    raise ValueError('Expected already resampled 48000 Hz PCM')
                values, peak = self._pipeline.process(pcm)
                request = replace(probe, value=Motors(*values))
                if (isinstance(peak, bool) or not isinstance(peak, Real)
                        or not math.isfinite(peak) or not 0 <= peak <= 1):
                    raise ValueError('Expected finite normalized PCM peak in 0..1')
            except BaseException as exc:
                # A late error can refer to an ended/replaced source. The fixed
                # handle prevents it from ending a newer source or session.
                self._fail(exc)
                raise
            admission = self._session.submit(request)
            return AudioSubmission(admission, request, peak)
        finally:
            self._processing = False

    def _fail(self, error):
        self._error = f'{type(error).__name__}: {error}'
        self._session.end_source(self._handle)
