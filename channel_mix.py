"""Optional standard 5.1 routing before legacy first-two-channel extraction."""
import math

import numpy as np


class ChannelMixer:
    def __init__(self):
        self.rear = 0.
        self.lfe = 0.
        self.center = 0.
        self.gain = 1.
        self.soft_mix = None
        self._position_count = 0

    def process(self, data, channels, rate, rear=False, lfe=False, limiter='hard', center=False):
        # Validate before either fast path can reset the limiter or mix state.
        if not math.isfinite(rate) or rate <= 0:
            raise ValueError('Invalid PCM sample rate')
        if channels <= 0 or len(data) % (2 * channels):
            raise ValueError('Incomplete PCM16 frame')
        if limiter not in ('hard', 'soft'):
            raise ValueError('알 수 없는 합산 제한 방식')
        # Never infer 7.1/custom layouts. Stereo path is byte-for-byte unchanged.
        if channels not in (6, 8):
            self.rear = self.lfe = self.center = 0.
            self.gain = 1.
            self.soft_mix = None
            return data
        if not rear and not lfe and not center and self.rear == 0 and self.lfe == 0 and self.center == 0 and self.gain == 1:
            self.soft_mix = float(limiter == 'soft')
            return data
        x = np.frombuffer(data, '<i2').reshape(-1, channels)
        n = len(x)
        if not n:
            return data
        if self._position_count != n:
            self._positions = np.arange(1,n+1)
            self._position_count = n
        # 30 ms linear coefficient slew, independent of capture block length.
        def ramp(current, target, maximum):
            if current == target:
                # A single coefficient broadcasts across all frames.
                return np.array([target])
            length = max(1, round(rate * .03))
            start = round(current / maximum * length)
            end = round(target / maximum * length)
            positions = start + np.sign(end-start)*self._positions
            return np.clip(positions, min(start,end), max(start,end)) / length * maximum
        r = ramp(self.rear, .5 if rear else 0., .5)
        f = ramp(self.lfe, .25 if lfe else 0., .25)
        c = ramp(self.center, 2**-.5 if center else 0., 2**-.5)
        self.center = float(c[-1])
        self.rear, self.lfe = float(r[-1]), float(f[-1])
        # FL FR FC LFE surround-L surround-R. FC is optional, linked to both sides.
        # Front remains unity; only actual over-range sums trigger limiting.
        surround = x[:, 4:6] if channels == 6 else (x[:, 4:6].astype(np.float64) + x[:, 6:8]) * .5
        mixed = x[:, :2].astype(np.float64) + r[:, None]*surround + f[:, None]*x[:, 3:4] + c[:, None]*x[:, 2:3]
        # Track the soft limiter even in hard mode for a later crossfade.
        # Only a whole in-range block starting at unity can skip recovery.
        gains = None
        if self.gain != 1. or mixed.max() > 32767 or mixed.min() < -32768:
            left, right = mixed.T
            overload = np.maximum(np.maximum(left, right)/32767, -np.minimum(left, right)/32768)
            required = 1 / np.maximum(1., overload)
            gains = np.empty(n)
            release_step = 1 / max(1, round(rate * .05))
            gain = self.gain
            for i in range(n):
                gain = min(float(required[i]), gain + release_step)
                gains[i] = gain
            self.gain = gain
        target = float(limiter == 'soft')
        if self.soft_mix is None:
            self.soft_mix = target
        # Crossfade limiting policies over 20 ms without reopening devices.
        start = self.soft_mix
        if start != target:
            step = 1 / max(1, round(rate * .02))
            blend = start + np.clip(target-start, -step*self._positions, step*self._positions)
            self.soft_mix = float(blend[-1])
            hard = np.clip(mixed, -32768, 32767)
            soft = mixed if gains is None else mixed * gains[:, None]
            mixed = hard*(1-blend[:,None]) + soft*blend[:,None]
        elif target and gains is not None:
            mixed = mixed * gains[:, None]
        # For steady hard limiting, clipping after rounding gives identical
        # PCM16 codes because both saturation thresholds are integers.
        result = x.copy()
        result[:, :2] = np.clip(np.rint(mixed), -32768, 32767).astype('<i2')
        return result.tobytes()
