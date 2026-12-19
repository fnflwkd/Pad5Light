"""APEX 6 Pro game rumble on the signed grip waveform, before wire quantization.

Only the phase clock lives here. The receiver owns both motor levels and their
lifetime. No request can be recreated from the clock after a zero or a stop.
"""
import numpy as np


# DS5Dongle-Studio 76b2e0a, src/audio.cpp: independent 60 / 160 Hz motors.
# Anchor them to the same sample as the FIR-filtered 90 Hz audio. The first
# decimated point uses input 47 and the FIR center is 384. Studio advances
# once before sampling, hence (47 - 384 + 1) / 48 = -7 ms. This rotates the
# oscillators, never delays a motor command. 25 reports span whole cycles.
_MOTOR_HZ = np.array([60., 160.])
_SAMPLE_MS = np.arange(25 * 8)[:, None] - 7
_CARRIERS = np.sin(2 * np.pi / 1000 * _SAMPLE_MS * _MOTOR_HZ).reshape(25, 8, 2)
_CARRIERS.flags.writeable = False
_MIN_PEAK = 1 / 127.5  # Preserve the smallest nonzero APEX request.
_MAX_PEAK = .5  # Studio reference profile's converted rumble strength.


class ApexGameMixer:
    """One clock per output stream, including quiet reports."""

    def __init__(self):
        self.reset()

    def reset(self):
        self._index = 0

    def advance(self):
        """Advance an audio-only or idle report without synthesizing game data."""
        self._index = (self._index + 1) % len(_CARRIERS)

    def mix(self, samples, levels):
        """Return one 8 ms report. A zero affects only its own grip."""
        if (not isinstance(samples, np.ndarray) or samples.shape != (8, 2)
                or samples.dtype.kind != 'f' or not np.isfinite(samples).all()):
            raise ValueError("Expected eight finite stereo grip samples")
        if levels is None:
            levels = (0, 0)
        if (type(levels) is not tuple or len(levels) != 2
                or any(type(value) is not int or not 0 <= value <= 255 for value in levels)):
            raise ValueError("Expected low and high game levels in 0..255")

        out = samples.astype(np.float64, copy=True)
        for grip, level in enumerate(levels):
            if not level:
                continue
            peak = _MIN_PEAK + (_MAX_PEAK - _MIN_PEAK) * ((level - 1) / 254)
            lane = out[:, grip]
            # Add the motor AFTER limiting audio, like Studio Mix. Grip boost
            # can push the audio above Studio's half-scale ceiling. Attenuate
            # only that lane and only enough to fit the requested carrier.
            amplitude = float(np.max(np.abs(lane)))
            if amplitude > 1. - peak:
                lane *= (1. - peak) / amplitude
            lane += _CARRIERS[self._index, :, grip] * peak
        self.advance()
        return out
