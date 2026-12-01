"""Session-owned PCM16 stereo linear resampling with continuous sample time.

The legacy per-packet helper remains in vendor/ds5audio_original.py as source
history. Live capture uses this small streaming boundary. It preserves exact
48 kHz bytes and the existing linear interpolation/PCM16 meaning, while carrying
fractional phase and one boundary frame across reads. It does not add an
anti-alias filter, retime capture timestamps, or repartition downstream DSP.
"""
import numpy as np


class StreamingStereoResampler:
    """One input stream; reset explicitly before a new stream or format.

    Only output positions whose interpolation endpoints have arrived are
    emitted. At most one input sample interval is retained, never extrapolated
    or flushed into the next session. ``used_previous_frame`` tells the capture
    owner to retain the earlier original packet timestamp for expiry purposes.
    """
    def __init__(self):
        self.reset()

    def reset(self):
        self.source_rate = self.target_rate = None
        self.input_frames = self.output_frames = 0
        self._previous = None
        self.used_previous_frame = False

    def __call__(self, data, source_rate, target_rate=48000):
        if (type(source_rate) is not int or type(target_rate) is not int
                or not 0 < source_rate <= 0x7fffffff or not 0 < target_rate <= 0x7fffffff):
            raise ValueError('Resampler rates must be positive 32-bit integers')
        if not isinstance(data, (bytes, bytearray)) or len(data) % 4:
            raise ValueError('Expected complete little-endian PCM16 stereo frames')
        if self.source_rate is not None and (source_rate, target_rate) != (self.source_rate, self.target_rate):
            raise ValueError('Capture format changed; reset the resampler for a new stream')
        if not data:
            self.used_previous_frame = False
            return b''
        frames = len(data) // 4
        if source_rate == target_rate:
            result = data if type(data) is bytes else bytes(data)
            self.source_rate, self.target_rate = source_rate, target_rate
            self.input_frames += frames
            self.output_frames += frames
            self.used_previous_frame = False
            return result

        pcm = np.frombuffer(data, '<i2').reshape(-1, 2)
        total = self.input_frames + frames
        # Output k samples input at k*source_rate/target_rate. Integer phase
        # avoids cumulative floating-point drift and independent packet rounding.
        last_output = ((total - 1) * target_rate) // source_rate
        count = max(0, last_output + 1 - self.output_frames)
        base = self.input_frames - (self._previous is not None)
        available = (np.concatenate((self._previous, pcm), axis=0)
                     if self._previous is not None else pcm)
        used_previous = False
        if count:
            # Relative positions keep the NumPy integers bounded by the current
            # packet, even after a long-running session. Python ints own phase.
            first = self.output_frames * source_rate - base * target_rate
            positions = first + np.arange(count, dtype=np.int64) * source_rate
            index, remainder = np.divmod(positions, target_rate)
            used_previous = self._previous is not None and index[0] == 0
            left = available[index].astype(np.int64)
            right = available[np.minimum(index + 1, len(available) - 1)].astype(np.int64)
            numerator = left * (target_rate - remainder[:, None]) + right * remainder[:, None]
            result = np.clip(np.rint(numerator / target_rate), -32768, 32767).astype('<i2').tobytes()
        else:
            result = b''
        previous = pcm[-1:].copy()
        # Commit after successful validation/conversion, preserving state on an
        # invalid input or allocation failure. The caller owns/reset this stream.
        self.source_rate, self.target_rate = source_rate, target_rate
        self.input_frames, self.output_frames = total, self.output_frames + count
        self._previous = previous
        self.used_previous_frame = bool(used_previous)
        return result
