# This Source Code Form is subject to the Mozilla Public License, v. 2.0.
# See tests/reference/studio/MPL-2.0.txt or https://mozilla.org/MPL/2.0/.
# Audio auto-haptics modifications (c) 2026 artzox — MIT License.
# Original created by awalol; inspired by loteran's earlier auto-haptics work.
# MIT notice: tests/reference/studio/LICENSE-MIT.txt
# xinputlight 2026-12-01: independent LPF, split, envelope and Gate analysis.
# Source: DS5Dongle-Studio 76b2e0a762a6b0d73a9d512a68e2282fb29207cb src/audio.cpp
# xinputlight 2026-12-01: standalone settings-only gain, no waveform or output.
import numbers
import numpy as np


def studio_gain(intensity, haptics_gain, mode):
    """Return float32 Studio derived gain for valid I=0..200, H=1..2, mode=0/1/2.

    Invalid input is rejected, not repaired using firmware config fallbacks.
    Mode 0 returns zero derived gain; this does not silence native/rumble paths.
    Result is an unbounded-by-1 multiplier, not an XInput value or envelope.
    """
    if type(intensity) is not int or not 0 <= intensity <= 200:
        raise ValueError('intensity must be an integer in 0..200')
    if type(mode) is not int or mode not in (0,1,2):
        raise ValueError('mode must be 0, 1 or 2')
    if (isinstance(haptics_gain, (bool, np.bool_))
            or not isinstance(haptics_gain, numbers.Real)
            or not 1 <= haptics_gain <= 2 or not np.isfinite(float(haptics_gain))):
        raise ValueError('haptics_gain must be finite and in 1..2')
    f=np.float32
    n=f(intensity)/f(200)
    curved=n*np.sqrt(n)
    return f(curved*f(9)*f(haptics_gain)) if mode else f(0)
