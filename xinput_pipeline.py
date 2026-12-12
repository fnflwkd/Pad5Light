"""Reusable audio processing and an explicitly experimental XInput motor adapter.

PC suppression and Studio DSP retain their respective original licenses.
The motor adapter is not part of Studio and does not claim actuator equivalence.
"""
from dataclasses import dataclass, replace
import math
import numpy as np
from core import Controls, Processor
from studio_pipeline import StudioPipeline, StudioSettings, validate_controls
from studio_runtime import StudioRuntime, StudioWaveform


MOTOR_CURVE_REVISION = 1
MOTOR_CURVE_DEFAULT = 1.3
WAVEFORM_CURVE_DEFAULT = 1.
CURVE_MIN, CURVE_MAX, CURVE_STEP = .25, 4., .05


def validate_curve(value):
    """Validate a stored or live exponent without rounding custom values."""
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not CURVE_MIN <= value <= CURVE_MAX):
        raise ValueError(f'curve must be finite and in {CURVE_MIN}..{CURVE_MAX}')
    return float(value)


def migrate_motor_curve(document, values):
    """Only unmarked pre-1.4.4 settings get the one-time XInput reset."""
    if 'motor_curve_revision' in document:
        revision = document['motor_curve_revision']
        if type(revision) is not int or revision != MOTOR_CURVE_REVISION:
            raise ValueError('Unsupported motor_curve_revision')
    if 'curve' in values:
        # The standalone launcher stores Spinbox values as text.
        old = values['curve']
        validate_curve(float(old) if isinstance(old, str) else old)
    if 'motor_curve_revision' not in document or 'curve' not in values:
        values['curve'] = MOTOR_CURVE_DEFAULT


@dataclass(frozen=True)
class MotorSettings:
    master: float = .75
    low_gain: float = 1.
    high_gain: float = .5
    curve: float = MOTOR_CURVE_DEFAULT
    energy_ms: float = 20.
    update_ms: float = 10.
    stale_ms: float = 150.

    def __post_init__(self):
        validate_curve(self.curve)
        for key, lo, hi in (('master', 0, 1), ('low_gain', 0, 2), ('high_gain', 0, 2),
                            ('energy_ms', 5, 100),
                            ('update_ms', 5, 50), ('stale_ms', 50, 1000)):
            value = getattr(self, key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not lo <= value <= hi:
                raise ValueError(f'{key} must be finite and in {lo}..{hi}')
        if self.stale_ms < 2 * self.update_ms:
            raise ValueError('Input expiry must be at least two output intervals')


class MotorAdapter:
    """Stereo energy -> one temporal strength -> two independently scaled motors.

    Never equates audio L/R with motor L/R. Studio's 90 Hz waveform is measured
    after nonlinear processing; its signed samples never reach XInputSetState.
    Time constant, curve and motor balance are provisional calibration controls.
    """
    def __init__(self, settings=MotorSettings()):
        from scipy.signal import lfilter
        self._filter = lfilter
        self.settings = settings
        self.memory = np.zeros(1, dtype=np.float64)
        self.alpha = -math.expm1(-1 / (48000 * settings.energy_ms / 1000))

    def set_curve(self, value):
        """Replace only the exponent between blocks, retaining the energy history."""
        self.settings = replace(self.settings, curve=value)

    def process(self, waveform):
        if not isinstance(waveform, np.ndarray) or waveform.dtype != np.float32 or waveform.ndim != 2 or waveform.shape[1] != 2 or not len(waveform) or not np.isfinite(waveform).all():
            raise ValueError('Expected finite, nonempty float32 stereo waveform')
        energy = np.mean(np.square(waveform.astype(np.float64)), axis=1)
        smooth, self.memory = self._filter([self.alpha], [1., -(1 - self.alpha)], energy, zi=self.memory)
        strength = min(1., math.sqrt(max(0., float(smooth[-1])))) ** self.settings.curve
        common = strength * self.settings.master
        return min(1., common * self.settings.low_gain), min(1., common * self.settings.high_gain)


class HapticsPipeline:
    """Shared signed waveform processing followed by the existing motor policy."""
    def __init__(self, controls=Controls(), studio=StudioSettings(), motors=MotorSettings()):
        validate_controls(controls)
        if not isinstance(studio, StudioSettings) or not isinstance(motors, MotorSettings):
            raise ValueError('Validated settings snapshots are required')
        # Keep the established module-local construction/patch seams.
        self.processing = StudioPipeline(controls, studio, processor_factory=Processor,
                                         analysis_factory=StudioRuntime, waveform_factory=StudioWaveform)
        self.motors = MotorAdapter(motors)

    @property
    def controls(self):
        return self.processing.controls

    @controls.setter
    def controls(self, value):
        with self.processing._lock:
            self.processing.controls = value

    @property
    def studio(self):
        return self.processing.studio

    @studio.setter
    def studio(self, value):
        with self.processing._lock:
            self.processing.studio = value

    @property
    def processor(self):
        return self.processing.processor

    @property
    def analysis(self):
        return self.processing.analysis

    @property
    def waveform(self):
        return self.processing.waveform

    def process(self, pcm):
        # Hold through motor processing, so concurrent calls cannot reorder the
        # shared Studio state and the session's energy-memory state.
        with self.processing._lock:
            block = self.processing.process(pcm)
            return self.motors.process(block.waveform), block.peak
