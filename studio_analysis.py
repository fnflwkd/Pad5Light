# This Source Code Form is subject to the Mozilla Public License, v. 2.0.
# See tests/reference/studio/MPL-2.0.txt or https://mozilla.org/MPL/2.0/.
# Audio auto-haptics modifications (c) 2026 artzox — MIT License.
# Original created by awalol; inspired by loteran's earlier auto-haptics work.
# MIT notice: tests/reference/studio/LICENSE-MIT.txt
# xinputlight 2026-12-01: independent LPF, split, envelope and Gate analysis.
# Source: DS5Dongle-Studio 76b2e0a762a6b0d73a9d512a68e2282fb29207cb src/audio.cpp
"""Experimental analysis only. Not connected to capture or motor output."""
import math
import numpy as np

F = np.float32


def validate_analysis_settings(cutoff, slope, smooth, enabled, xover, low_gain, high_gain):
    """Reject invalid snapshots before any state update; no config fallback."""
    if (type(cutoff) is not int or not 20 <= cutoff <= 400
            or type(slope) is not int or slope not in (6,12,24)
            or type(smooth) is not int or not 0 <= smooth <= 100
            or type(enabled) is not bool):
        raise ValueError('valid Studio settings and boolean enabled required')
    if (type(xover) is not int or (xover != 0 and not 30 <= xover <= 200)
            or any(type(g) is not int or not 0 <= g <= 100 for g in (low_gain,high_gain))):
        raise ValueError('valid split settings required')


def validate_gate_settings(gate, enabled):
    if type(gate) is not int or not 0 <= gate <= 100 or type(enabled) is not bool:
        raise ValueError('valid Gate setting 0..100 and boolean enabled required')


def _coefficient(hz):
    # Preserve float32 argument evaluation; round libm exp to float32 before
    # subtracting. NumPy's float32 exp differs from host expf at e.g. 50 Hz.
    argument = F(F(F(-2) * F(np.pi)) * F(hz)) / F(48000)
    return F(1) - F(math.exp(float(argument)))


class StudioGate:
    """Gate-only state, after weighted stereo envelopes and before synthesis.

    Returns columns [smoothed_gain_l/r, gated_envelope_l/r]. Gate=0 bypasses
    without updating gain; analysis OFF freezes gain and emits diagnostic zero.
    A new instance starts a new test session; firmware audio_init is not a reset.
    """
    def __init__(self):
        self.gain = np.zeros(2, dtype=np.float32)

    def process(self, envelopes, gate=0, *, enabled=True):
        validate_gate_settings(gate,enabled)
        if (not isinstance(envelopes, np.ndarray) or envelopes.dtype != np.float32
                or envelopes.ndim != 2 or envelopes.shape[1] != 2
                or not np.isfinite(envelopes).all() or np.any(envelopes < 0)):
            raise ValueError('expected finite nonnegative float32 stereo envelopes')
        threshold = F(gate) * F(.001)
        result = np.empty((len(envelopes), 4), dtype=np.float32)
        for i, env in enumerate(envelopes):
            output = np.zeros(2, dtype=np.float32)
            if enabled:
                output = env
                if gate:
                    target = np.clip((env - threshold) / F(.04), F(0), F(1))
                    rate = np.where(target > self.gain, F(.20), F(.02))
                    self.gain += rate * (target - self.gain)
                    output = env * self.gain
            result[i, :2] = self.gain
            result[i, 2:] = output
        return result


class StudioAnalysis:
    def __init__(self):
        self.poles = np.zeros((4, 2), dtype=np.float32)
        self.envelope = np.zeros(2, dtype=np.float32)
        self.split_poles = np.zeros((2, 2), dtype=np.float32)
        self.band_envelopes = np.zeros((2, 2), dtype=np.float32)
        self.xo_a = F(0)

    def process(self, pcm, cutoff=60, slope=12, smooth=30, enabled=True,
                *, xover=0, low_gain=100, high_gain=100):
        """48kHz normalized float32 stereo -> diagnostic PCM/envelope/state rows.

        OFF rows expose frozen states and zero filtered observations; this is a
        diagnostic convention, not firmware output PCM. New instance resets.
        Valid settings only; config.cpp fallback policy is outside this boundary.
        """
        validate_analysis_settings(cutoff,slope,smooth,enabled,xover,low_gain,high_gain)
        if not (isinstance(pcm, np.ndarray) and pcm.dtype == np.float32
                and pcm.ndim == 2 and pcm.shape[1] == 2):
            raise ValueError("expected float32 stereo PCM")
        if not np.isfinite(pcm).all() or np.any(pcm < -1) or np.any(pcm > 1):
            raise ValueError("expected finite normalized PCM")
        split_on = enabled and xover != 0
        if split_on:
            self.xo_a = _coefficient(xover)
        gains = np.array([low_gain, high_gain], np.float32) / F(100)
        a = _coefficient(cutoff)
        release = F(.030) - F(F(smooth) / F(100)) * F(.028)
        count = {6: 1, 12: 2, 24: 4}[slope]
        result = np.empty((len(pcm), 29), dtype=np.float32)
        for i, frame in enumerate(pcm):
            filtered = np.zeros(2, dtype=np.float32)
            bands = np.zeros((2, 2), dtype=np.float32)
            use_env = np.zeros(2, dtype=np.float32)
            if enabled:
                stage = frame
                for p in range(count):
                    self.poles[p] += a * (stage - self.poles[p])
                    stage = self.poles[p]
                filtered = stage
                magnitude = np.abs(filtered)
                rate = np.where(magnitude > self.envelope, F(.15), release)
                self.envelope += rate * (magnitude - self.envelope)
                use_env = self.envelope
                if split_on:
                    stage = frame  # Split LP starts from raw PCM, not main LP.
                    for p in range(2):
                        self.split_poles[p] += self.xo_a * (stage - self.split_poles[p])
                        stage = self.split_poles[p]
                    bands[0] = stage
                    bands[1] = filtered - stage
                    magnitude = np.abs(bands)
                    rate = np.where(magnitude > self.band_envelopes, F(.15), release)
                    self.band_envelopes += rate * (magnitude - self.band_envelopes)
                    use_env = self.band_envelopes[0] * gains[0] + self.band_envelopes[1] * gains[1]
            result[i, :2] = filtered
            result[i, 2:4] = self.envelope
            result[i, 4:12] = self.poles.ravel()
            result[i, 12:14] = a, release
            result[i, 14:18] = self.split_poles.ravel()
            result[i, 18:22] = self.band_envelopes.ravel()
            result[i, 22:26] = bands.ravel()
            result[i, 26:28] = use_env
            result[i, 28] = self.xo_a
        return result
