"""Device-independent PC suppression of 48 kHz stereo float PCM.

xinputlight extraction from DS5Light audio.OutputProcessor at da5a9d8.
Original terms and attribution: LICENSE.txt and SOURCES.md.
This is the PC suppression stage, not Studio audio-haptics DSP.
"""
import time
import numpy as np
from core import BLOCK


def suppress_stereo_pcm(x, controls, processor, *, clock=time.perf_counter):
    """Return owned float32 PCM with the same (frames, 2) shape.

    Input must be normalized float32 stereo at 48 kHz, after channel mixing
    and resampling. No quantization, channel duplication, or device access.
    The caller owns the stateful core.Processor and its reset/prepare lifecycle.
    Only active normal filtering is accepted; bypass/pure policy belongs to
    the caller. Keep packet boundaries to preserve existing 240-frame slicing.
    """
    if x.dtype != np.float32 or x.ndim != 2 or x.shape[1] != 2:
        raise ValueError('Expected float32 PCM with shape (frames, 2) at 48 kHz')
    if controls.mode != 'normal' or controls.bypass:
        raise ValueError('PC suppression requires normal mode with bypass disabled')
    out = np.empty_like(x)
    for i in range(0, len(x), BLOCK):
        out[i:i+BLOCK] = processor.process(x[i:i+BLOCK], controls, now=clock())
    return out
