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
// xinputlight 2026-12-01: host excerpt from audio.cpp lines 452-638,
// DS5Dongle-Studio 76b2e0a762a6b0d73a9d512a68e2282fb29207cb;
// source blob 6cba951fe0949bf7b75ec274b4b01a5fc1d77b8e.
// Harness changes: envelope/settings injected; static state caller-owned;
// meters, game-rumble and device resampling excluded. Native PCM remains an
// explicit input. Same-host math comparison, not a Pico implementation claim.
#include <math.h>
#include <stdint.h>
#include <stddef.h>
#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif
struct Config {
    float auto_gain, haptics_gain, native_lvl, lp_a;
    uint32_t auto_mode, nat_filt, aa_mode;
};
extern "C" __declspec(dllexport) void waveform_reference(
    float* state, const Config* c, const float* env, const float* raw,
    size_t nframes, float* output) {
    float &carrier_ph=state[0], &lp_h_l=state[1], &lp_h_r=state[2];
    float &aa1_l=state[3], &aa1_r=state[4], &aa2_l=state[5], &aa2_r=state[6];
    const float auto_gain=c->auto_gain, haptics_gain=c->haptics_gain;
    const float native_lvl=c->native_lvl, lp_a=c->lp_a;
    const uint32_t auto_mode=c->auto_mode, aa_mode=c->aa_mode;
    const bool nat_filt=c->nat_filt != 0;
    for (size_t i=0; i<nframes; ++i) {
        float h_l=raw ? raw[i*2] * haptics_gain : 0.0f;
        float h_r=raw ? raw[i*2+1] * haptics_gain : 0.0f;
        if (auto_mode > 0) {
            const float genv_l=env[i*2], genv_r=env[i*2+1];
            carrier_ph += 2.0f * (float)M_PI * 90.0f / 48000.0f;
            if (carrier_ph > 2.0f*(float)M_PI) carrier_ph -= 2.0f*(float)M_PI;
            const float carrier = sinf(carrier_ph);
            float al = genv_l * carrier * auto_gain;
            float ar = genv_r * carrier * auto_gain;
            al = tanhf(al);
            ar = tanhf(ar);
            if (auto_mode == 2) {
                h_l = al; h_r = ar;
            } else {
                lp_h_l += lp_a * (h_l - lp_h_l);
                lp_h_r += lp_a * (h_r - lp_h_r);
                const float nat_l = nat_filt ? lp_h_l : h_l;
                const float nat_r = nat_filt ? lp_h_r : h_r;
                float m_l = nat_l * native_lvl + al, m_r = nat_r * native_lvl + ar;
                float s_l = m_l / (1.0f + (m_l < 0.0f ? -m_l : m_l));
                float s_r = m_r / (1.0f + (m_r < 0.0f ? -m_r : m_r));
                h_l = s_l < -1.0f ? -1.0f : (s_l > 1.0f ? 1.0f : s_l);
                h_r = s_r < -1.0f ? -1.0f : (s_r > 1.0f ? 1.0f : s_r);
            }
        }
        if (aa_mode >= 2) {
            if (aa_mode == 2) {
                constexpr float A = 0.27f;
                aa1_l += A * (h_l - aa1_l);
                aa1_r += A * (h_r - aa1_r);
                h_l = aa1_l;
                h_r = aa1_r;
            } else {
                constexpr float A = 0.157f;
                aa1_l += A * (h_l - aa1_l);
                aa1_r += A * (h_r - aa1_r);
                aa2_l += A * (aa1_l - aa2_l);
                aa2_r += A * (aa1_r - aa2_r);
                h_l = aa2_l;
                h_r = aa2_r;
            }
        }
        output[i*2] = h_l < -1.0f ? -1.0f : (h_l > 1.0f ? 1.0f : h_l);
        output[i*2+1] = h_r < -1.0f ? -1.0f : (h_r > 1.0f ? 1.0f : h_r);
    }
}
