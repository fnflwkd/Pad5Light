//
// Created by awalol on 2026/3/5.
//
// Audio auto-haptics modifications (c) 2026 artzox — MIT License.
// The audio-derived auto-haptics here were inspired by loteran's earlier
// auto-haptics work on the DS5Dongle; the DSP was rewritten, but loteran's
// state_set-in-RAM insight made stock-clock actuation possible. With thanks.
//

/*
 * This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at https://mozilla.org/MPL/2.0/.
 */

// xinputlight 2026-12-01: isolate original Gate expressions for host tests.
// Original src/audio.cpp lines 516-532; same pinned blob as audio.cpp.upstream.
#pragma once
#include <stdint.h>
struct GateReference {
    float gsm_l=0, gsm_r=0;
    void process(float use_env_l, float use_env_r, uint8_t gate, bool enabled, float* row) {
        float out_l=0,out_r=0;
        if (enabled) {
            const uint8_t gate_cfg = gate;
            const float GATE_THRESH = (gate_cfg > 100 ? 0 : gate_cfg) * 0.001f; // 0-100 -> 0..0.1
            const float GATE_KNEE   = 0.04f; // wider knee = gentler transition
            // Gate slew: ~5 ms open, ~60 ms close, at 48 kHz frame rate.
            constexpr float GATE_OPEN = 0.20f, GATE_CLOSE = 0.02f;
            float genv_l = use_env_l, genv_r = use_env_r;
            if (GATE_THRESH > 0.0f) {
                float tgt_l = (use_env_l - GATE_THRESH) / GATE_KNEE;
                float tgt_r = (use_env_r - GATE_THRESH) / GATE_KNEE;
                tgt_l = tgt_l < 0.0f ? 0.0f : (tgt_l > 1.0f ? 1.0f : tgt_l);
                tgt_r = tgt_r < 0.0f ? 0.0f : (tgt_r > 1.0f ? 1.0f : tgt_r);
                gsm_l += ((tgt_l > gsm_l) ? GATE_OPEN : GATE_CLOSE) * (tgt_l - gsm_l);
                gsm_r += ((tgt_r > gsm_r) ? GATE_OPEN : GATE_CLOSE) * (tgt_r - gsm_r);
                genv_l = use_env_l * gsm_l;
                genv_r = use_env_r * gsm_r;
            }
            out_l=genv_l; out_r=genv_r;
        }
        row[0]=gsm_l; row[1]=gsm_r; row[2]=out_l; row[3]=out_r;
    }
};
