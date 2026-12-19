"""Bridge UAC PCM preparation, without a device or firmware control path.

Contract pinned by docs/bridge-feasibility.md to DS5_Bridge ba839b5104ff:
48 kHz, four interleaved signed little-endian PCM16 channels [0, 0, hL, hR].
This extra PCM16 quantization is a Bridge transport boundary, not Studio DSP.
Firmware gain/reactive processing, WDL resampling and int8 limiting are not
repeated here. A prepared packet neither authorizes output nor proves neutral
firmware settings, a drained queue, or physical controller compatibility.
"""
from dataclasses import dataclass
import math

import numpy as np

from core import Controls
from studio_gain import studio_gain
from studio_pipeline import StudioPipeline, StudioSettings


def _bridge_waveform(block, studio):
    """Use spare rear-channel range only for synthesized-only Studio Mix.

    tanh followed by Mix bounds this signal to +/-0.5, also after AA. Keep
    the original mapping through the 130% profile default. Above it, add
    up to 70% of the limited waveform (peak <= 0.85). Other modes and
    nonzero Native mixes have different bounds and retain their old mapping.
    """
    wave = block.waveform
    if studio.mode != 1 or studio.native_level or studio.haptics_gain <= 1.3:
        return wave

    # Fade in over 4..8 nominal 8-bit steps of *drive*, before carrier
    # modulation. Never chase a zero crossing or normalize a whole packet.
    # A shared factor preserves L/R balance, with no lookahead or new tail.
    env = block.analysis.gated_envelope
    gain = studio_gain(studio.intensity, studio.haptics_gain, studio.mode)
    drive = np.maximum(env[:, 0], env[:, 1]) * gain * 127
    t = np.clip((drive - 4) / 4, 0, 1)
    fade = t * t * (3 - 2 * t)
    extra = np.float32(studio.haptics_gain - 1.3)
    return wave * (1 + extra * fade[:, None])


def pack_bridge_pcm(waveform):
    """Pack signed float32 stereo into immutable [0, 0, hL, hR] PCM16 bytes.

    Round to nearest, ties to even, then saturate. No resampling, gain, or
    state. In particular, this is not a conversion from XInput motor values.
    """
    if (not isinstance(waveform, np.ndarray) or waveform.dtype != np.float32
            or waveform.ndim != 2 or waveform.shape[1] != 2 or not len(waveform)
            or not np.isfinite(waveform).all()):
        raise ValueError('Expected finite, nonempty float32 stereo waveform')
    output = np.zeros((len(waveform), 4), dtype='<i2')
    # Finite float32 extremes may overflow the scale; they saturate normally.
    with np.errstate(over='ignore'):
        rear = np.clip(np.rint(waveform * np.float32(32768)), -32768, 32767)
    output[:, 2:] = rear.astype('<i2')
    return output.tobytes(order='C')


@dataclass(frozen=True)
class BridgePcmBlock:
    data: bytes
    frames: int
    rate: int = 48000
    channels: int = 4
    sample_format: str = '<i2'
    peak: float = 0.

    def __post_init__(self):
        if (type(self.frames) is not int or self.frames <= 0
                or type(self.rate) is not int or self.rate != 48000
                or type(self.channels) is not int or self.channels != 4
                or self.sample_format != '<i2'
                or type(self.data) is not bytes or len(self.data) != 8 * self.frames
                or isinstance(self.peak, bool) or not isinstance(self.peak, (int, float))
                or not math.isfinite(self.peak) or not 0 <= self.peak <= 1):
            raise ValueError('Expected nonempty 48 kHz four-channel PCM16 block')
        if np.any(np.frombuffer(self.data, '<i2').reshape(-1, 4)[:, :2]):
            raise ValueError('Bridge haptics-only PCM requires silent front channels')


class BridgePipeline:
    """Shared PC/Studio processing and Bridge packing; one instance per session.

    Input is already mixed/resampled int16 stereo at 48 kHz. Construction and
    processing do not enumerate devices, open capture/render, or write settings.
    A silence packet remains PCM; missing input and stopping belong to output.
    """
    def __init__(self, controls=Controls(), studio=StudioSettings(), *, gain_boost=True):
        if type(gain_boost) is not bool:
            raise ValueError('Bridge gain boost must be a boolean')
        self._gain_boost = gain_boost
        self.processing = StudioPipeline(controls, studio)

    def process(self, pcm, *, sample_rate=48000):
        with self.processing._lock:
            studio = self.processing.studio
            block = self.processing.process(pcm, sample_rate=sample_rate)
            wave = _bridge_waveform(block, studio) if self._gain_boost else block.waveform
            return BridgePcmBlock(pack_bridge_pcm(wave), len(pcm), peak=block.peak)
