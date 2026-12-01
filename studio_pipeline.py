"""Session-owned PC suppression and Studio waveform processing at 48 kHz.

Extracted from xinput_pipeline on 2026-12-01, preserving the PC packet/240-frame
statistics and PCM16 boundary. DSP implementation and coefficients stay in the
existing modules; see LICENSE.txt, SOURCES.md, and the Studio notices there.
No device discovery, capture, resampling, output transport, or motor policy.
"""
from dataclasses import dataclass
import math
import threading

import numpy as np
from core import Controls, Processor
from pcm_processing import suppress_stereo_pcm
from studio_analysis import validate_analysis_settings, validate_gate_settings
from studio_gain import studio_gain
from studio_runtime import StudioBlock, StudioRuntime, StudioWaveform


@dataclass(frozen=True)
class StudioSettings:
    # Audio-Haptics.profile.json is a reference starting point, not user settings.
    mode: int = 1
    cutoff: int = 80
    slope: int = 24
    smooth: int = 30
    xover: int = 50
    low_gain: int = 100
    high_gain: int = 40
    gate: int = 25
    intensity: int = 100
    haptics_gain: float = 1.3
    native_level: int = 0
    native_filter: bool = True
    aa_mode: int = 2

    def __post_init__(self):
        studio_gain(self.intensity, self.haptics_gain, self.mode)
        validate_analysis_settings(self.cutoff, self.slope, self.smooth, self.mode > 0,
                                   self.xover, self.low_gain, self.high_gain)
        validate_gate_settings(self.gate, self.mode > 0)
        if type(self.native_level) is not int or not 0 <= self.native_level <= 100:
            raise ValueError('Native contribution must be an integer in 0..100')
        if type(self.native_filter) is not bool:
            raise ValueError('Native filter must be a boolean')
        if type(self.aa_mode) is not int or self.aa_mode not in (1, 2, 3):
            raise ValueError('AA mode must be 1, 2 or 3')


def validate_controls(controls):
    if not isinstance(controls, Controls) or controls.mode != 'normal':
        raise ValueError('Only the existing normal PC path and its bypass are supported')
    for name in ('bypass', 'background', 'transient', 'rear', 'center', 'lfe'):
        if type(getattr(controls, name)) is not bool:
            raise ValueError(f'{name} must be boolean')
    if isinstance(controls.strength, bool) or not isinstance(controls.strength, (int, float)) or not math.isfinite(controls.strength) or not 0 <= controls.strength <= 1:
        raise ValueError('PC suppression strength must be in 0..1')
    if controls.limiter not in ('hard', 'soft'):
        raise ValueError('Channel limiter must be hard or soft')


@dataclass(frozen=True)
class WaveformBlock:
    """Owned observations before conversion to an output device's format.

    pcm is post-PC-suppression, normalized from the existing PCM16 boundary.
    waveform retains signed audio L/R; neither field represents motor strengths.
    """
    pcm: np.ndarray
    analysis: StudioBlock
    waveform: np.ndarray
    peak: float


class StudioPipeline:
    """One serialized processing stream; construct anew for every session.

    Caller packet boundaries are retained for the PC suppression statistics.
    Sample partition invariance applies only downstream of that PC boundary.
    """
    def __init__(self, controls=Controls(), studio=StudioSettings(), *,
                 processor_factory=None, analysis_factory=None, waveform_factory=None):
        validate_controls(controls)
        if not isinstance(studio, StudioSettings):
            raise ValueError('Validated settings snapshots are required')
        studio.__post_init__()
        self.controls, self.studio = controls, studio
        self.processor = None if controls.bypass else (processor_factory or Processor)()
        self.analysis = (analysis_factory or StudioRuntime)()
        self.waveform = (waveform_factory or StudioWaveform)()
        self._lock = threading.RLock()

    def process(self, pcm, *, sample_rate=48000):
        with self._lock:
            # Keep a single immutable settings snapshot across all stages even
            # if a caller replaces a public setting while this block is running.
            controls, s = self.controls, self.studio
            # Reject invalid inputs/settings before changing any DSP state.
            if type(sample_rate) is not int or sample_rate != 48000:
                raise ValueError('Expected sample rate 48000')
            if (not isinstance(pcm, np.ndarray) or pcm.dtype != np.int16
                    or pcm.ndim != 2 or pcm.shape[1] != 2 or not len(pcm)):
                raise ValueError('Expected nonempty int16 stereo PCM at 48 kHz')
            validate_controls(controls)
            if not isinstance(s, StudioSettings):
                raise ValueError('Validated settings snapshots are required')
            s.__post_init__()
            if not controls.bypass and self.processor is None:
                raise ValueError('Create a new pipeline when enabling PC suppression')
            x = pcm.astype(np.float32) / np.float32(32768)
            if not controls.bypass:
                x = suppress_stereo_pcm(x, controls, self.processor)
                # Existing DS5Light output crosses this PCM16 boundary.
                x = np.clip(np.rint(x * 32768), -32768, 32767).astype('<i2').astype(np.float32) / np.float32(32768)
            block = self.analysis.process(x, s.cutoff, s.slope, s.smooth, s.mode > 0,
                                          xover=s.xover, low_gain=s.low_gain, high_gain=s.high_gain, gate=s.gate)
            waveform = self.waveform.process(block.gated_envelope, s.intensity, s.haptics_gain, s.mode,
                                             native_pcm=x, native_level=s.native_level, native_filter=s.native_filter,
                                             cutoff=s.cutoff, aa_mode=s.aa_mode)
            return WaveformBlock(x, block, waveform, float(np.max(np.abs(x))))
