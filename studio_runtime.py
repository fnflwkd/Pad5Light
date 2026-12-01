# This Source Code Form is subject to the Mozilla Public License, v. 2.0.
# See tests/reference/studio/MPL-2.0.txt or https://mozilla.org/MPL/2.0/.
# Audio auto-haptics modifications (c) 2026 artzox — MIT License.
# Original created by awalol; inspired by loteran's earlier auto-haptics work.
# MIT notice: tests/reference/studio/LICENSE-MIT.txt
# xinputlight 2026-12-01: native runtime wrapper; no controller or output policy.
# Source: DS5Dongle-Studio 76b2e0a762a6b0d73a9d512a68e2282fb29207cb src/audio.cpp
"""48 kHz normalized stereo PCM -> Studio-derived envelopes (not motor values).

The independent Python diagnostic implementation remains the numerical oracle.
This runtime uses the same canonical coefficients and binary32 state updates.
Each instance belongs to one serialized processing stream; no shared DSP state.
"""
import ctypes
from dataclasses import dataclass
from pathlib import Path
import sys
import threading

import numpy as np

from studio_analysis import (_coefficient, validate_analysis_settings,
                             validate_gate_settings)
from studio_gain import studio_gain


class _Config(ctypes.Structure):
    _fields_ = [(name, ctypes.c_float) for name in
                ('a', 'release', 'xo_a', 'low_gain', 'high_gain', 'threshold')]
    _fields_ += [(name, ctypes.c_uint32) for name in
                 ('pole_count', 'enabled', 'split_on', 'gate_on')]


@dataclass(frozen=True)
class StudioBlock:
    """Full sample trace; envelope channels remain audio L/R, never motor L/R.

    Low/high states freeze when split is disabled. The weighted and gated
    envelopes are the active observations; both emit zero when disabled.
    Settings gain must be applied by the downstream conversion policy.
    """
    trace: np.ndarray

    @property
    def analysis(self):
        return self.trace[:, :29]

    @property
    def gate_trace(self):
        return self.trace[:, 29:]

    @property
    def main_envelope(self):
        return self.trace[:, 2:4]

    @property
    def low_envelope(self):
        return self.trace[:, 18:20]

    @property
    def high_envelope(self):
        return self.trace[:, 20:22]

    @property
    def weighted_envelope(self):
        return self.trace[:, 26:28]

    @property
    def gated_envelope(self):
        return self.trace[:, 31:33]


def runtime_library_path():
    root = Path(__file__).resolve().parent
    # Source verification must exercise the DLL just produced by the build.
    # A manually copied older native/ DLL must not shadow build/native/.
    # Frozen applications use only their bundled DLL, never a development copy.
    frozen = getattr(sys, 'frozen', False)
    candidates = ((root / 'native' / 'studio_runtime.dll',)
                  if frozen else
                  (root / 'build' / 'native' / 'studio_runtime.dll',
                   root / 'native' / 'studio_runtime.dll'))
    for path in candidates:
        if path.is_file():
            return path
    if frozen:
        raise FileNotFoundError('Bundled Studio runtime DLL missing; restore the complete application folder, including _internal')
    raise FileNotFoundError(
        'Studio runtime DLL missing. Build with: '
        'python scripts/build_studio_runtime.py')


def _load_runtime(library_path):
    """Shared ABI check for analysis and synthesis entry points."""
    path = Path(library_path) if library_path else runtime_library_path()
    library = ctypes.CDLL(str(path.resolve()))
    library.studio_runtime_abi.argtypes = []
    library.studio_runtime_abi.restype = ctypes.c_uint32
    if library.studio_runtime_abi() != 1:
        raise RuntimeError('Unsupported Studio runtime ABI')
    return path, library


class StudioRuntime:
    def __init__(self, library_path=None):
        self.library_path, self._dll = _load_runtime(library_path)
        float_pointer = ctypes.POINTER(ctypes.c_float)
        self._process = self._dll.studio_runtime_process
        self._process.argtypes = [float_pointer, ctypes.POINTER(_Config),
                                 float_pointer, ctypes.c_size_t, float_pointer]
        self._process.restype = None
        self._state = np.zeros(21, dtype=np.float32)
        self._lock = threading.Lock()

    def reset(self):
        """Start a fresh processing session, including Gate and frozen states."""
        with self._lock:
            self._state.fill(0)

    def process(self, pcm, cutoff=60, slope=12, smooth=30, enabled=True,
                *, xover=0, low_gain=100, high_gain=100, gate=0):
        validate_analysis_settings(cutoff, slope, smooth, enabled, xover,
                                   low_gain, high_gain)
        validate_gate_settings(gate, enabled)
        if (not isinstance(pcm, np.ndarray) or pcm.dtype != np.float32
                or pcm.ndim != 2 or pcm.shape[1] != 2):
            raise ValueError('expected float32 stereo PCM')
        if not np.isfinite(pcm).all() or np.any(pcm < -1) or np.any(pcm > 1):
            raise ValueError('expected finite normalized PCM')
        pcm = np.ascontiguousarray(pcm)
        f = np.float32
        split_on = enabled and xover != 0
        config = _Config(
            _coefficient(cutoff), f(.030) - f(f(smooth) / f(100)) * f(.028),
            _coefficient(xover) if split_on else f(0),
            f(low_gain) / f(100), f(high_gain) / f(100), f(gate) * f(.001),
            {6: 1, 12: 2, 24: 4}[slope], enabled, split_on, gate != 0)
        trace = np.empty((len(pcm), 33), dtype=np.float32)
        pointer = ctypes.POINTER(ctypes.c_float)
        with self._lock:
            self._process(self._state.ctypes.data_as(pointer), ctypes.byref(config),
                          pcm.ctypes.data_as(pointer), len(pcm),
                          trace.ctypes.data_as(pointer))
        return StudioBlock(trace)


class _WaveformConfig(ctypes.Structure):
    _fields_ = [(name, ctypes.c_float) for name in
                ('gain', 'haptics_gain', 'native_level', 'a')]
    _fields_ += [(name, ctypes.c_uint32) for name in
                 ('mode', 'native_filter', 'aa_mode')]


class StudioWaveform:
    """Studio signed waveform synthesis before device-specific conversion.

    This preserves the setting curve, 90 Hz carrier, tanh and distinct Mix
    limiting. XInput measures energy; Bridge packs the signed waveform as PCM.
    Audio L/R stay audio channels. No game-rumble input is synthesized.
    Mode 0 preserves native PCM (through H and AA) and freezes carrier/native LP;
    it is not an overall output mute. The output layer must own its own stop.
    """
    def __init__(self, library_path=None):
        self.library_path, self._dll = _load_runtime(library_path)
        pointer = ctypes.POINTER(ctypes.c_float)
        self._process = self._dll.studio_waveform_process
        self._process.argtypes = [pointer, ctypes.POINTER(_WaveformConfig),
                                 pointer, pointer, ctypes.c_size_t, pointer]
        self._process.restype = None
        self._state = np.zeros(7, dtype=np.float32)
        self._lock = threading.Lock()

    def reset(self):
        with self._lock:
            self._state.fill(0)

    def process(self, gated_envelope, intensity=100, haptics_gain=1.3, mode=1,
                *, native_pcm=None, native_level=0, native_filter=True,
                cutoff=60, aa_mode=1):
        gain = studio_gain(intensity, haptics_gain, mode)
        if (type(native_level) is not int or not 0 <= native_level <= 100
                or type(native_filter) is not bool
                or type(cutoff) is not int or not 20 <= cutoff <= 400
                or type(aa_mode) is not int or aa_mode not in (1, 2, 3)):
            raise ValueError('valid native mix, cutoff and AA settings required')
        if (not isinstance(gated_envelope, np.ndarray)
                or gated_envelope.dtype != np.float32
                or gated_envelope.ndim != 2 or gated_envelope.shape[1] != 2
                or not np.isfinite(gated_envelope).all()
                or np.any(gated_envelope < 0)):
            raise ValueError('expected finite nonnegative float32 stereo envelopes')
        if native_pcm is not None:
            if (not isinstance(native_pcm, np.ndarray) or native_pcm.dtype != np.float32
                    or native_pcm.shape != gated_envelope.shape
                    or not np.isfinite(native_pcm).all()
                    or np.any(native_pcm < -1) or np.any(native_pcm > 1)):
                raise ValueError('expected matching finite normalized float32 native PCM')
            native_pcm = np.ascontiguousarray(native_pcm)
        gated_envelope = np.ascontiguousarray(gated_envelope)
        config = _WaveformConfig(gain, np.float32(haptics_gain),
                                 np.float32(native_level) / np.float32(100),
                                 _coefficient(cutoff), mode, native_filter, aa_mode)
        output = np.empty_like(gated_envelope)
        pointer = ctypes.POINTER(ctypes.c_float)
        with self._lock:
            self._process(self._state.ctypes.data_as(pointer), ctypes.byref(config),
                          gated_envelope.ctypes.data_as(pointer),
                          native_pcm.ctypes.data_as(pointer) if native_pcm is not None else None,
                          len(gated_envelope), output.ctypes.data_as(pointer))
        return output
