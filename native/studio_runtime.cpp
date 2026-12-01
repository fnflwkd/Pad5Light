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
// xinputlight 2026-12-01: stateful C ABI analysis/waveform runtime; no device.
// Source: DS5Dongle-Studio 76b2e0a762a6b0d73a9d512a68e2282fb29207cb
// src/audio.cpp, blob 6cba951fe0949bf7b75ec274b4b01a5fc1d77b8e.
// Notices: tests/reference/studio/{MPL-2.0.txt,LICENSE-MIT.txt}.
// Coefficients are injected under docs/studio-coefficient-policy.md, rather
// than silently selecting this host's expf approximation. Compile without FMA
// contraction or fast-math; every recurrence operation is binary32.
#include <stdint.h>
#include <stddef.h>
#include <math.h>
#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

#ifdef _WIN32
#define STUDIO_EXPORT extern "C" __declspec(dllexport)
#else
#define STUDIO_EXPORT extern "C" __attribute__((visibility("default")))
#endif

struct StudioState {
    float poles[4][2];
    float envelope[2];
    float split_poles[2][2];
    float band_envelopes[2][2];
    float xo_a;
    float gate_gain[2];
};

struct StudioConfig {
    float a, release, xo_a, low_gain, high_gain, threshold;
    uint32_t pole_count, enabled, split_on, gate_on;
};
static_assert(sizeof(StudioState) == 21 * sizeof(float), "state ABI");
static_assert(sizeof(StudioConfig) == 40, "config ABI");

STUDIO_EXPORT uint32_t studio_runtime_abi() { return 1; }

// Caller owns state and buffers, validates finite normalized input and settings,
// and serializes access to each state. Output rows follow the existing 29-field
// analysis trace followed by [gate_gain L/R, gated_envelope L/R]. No allocation.
STUDIO_EXPORT void studio_runtime_process(
    StudioState* s, const StudioConfig* c, const float* pcm,
    size_t frames, float* output) {
    if (c->split_on) s->xo_a = c->xo_a;
    for (size_t i = 0; i < frames; ++i) {
        float filtered[2] = {}, bands[2][2] = {}, used[2] = {}, gated[2] = {};
        if (c->enabled) {
            for (int ch = 0; ch < 2; ++ch) {
                float stage = pcm[i * 2 + ch];
                for (uint32_t p = 0; p < c->pole_count; ++p) {
                    s->poles[p][ch] += c->a * (stage - s->poles[p][ch]);
                    stage = s->poles[p][ch];
                }
                filtered[ch] = stage;
                float magnitude = stage < 0.0f ? -stage : stage;
                float rate = magnitude > s->envelope[ch] ? 0.15f : c->release;
                s->envelope[ch] += rate * (magnitude - s->envelope[ch]);
                used[ch] = s->envelope[ch];
                if (c->split_on) {
                    stage = pcm[i * 2 + ch];
                    for (int p = 0; p < 2; ++p) {
                        s->split_poles[p][ch] += s->xo_a * (stage - s->split_poles[p][ch]);
                        stage = s->split_poles[p][ch];
                    }
                    bands[0][ch] = stage;
                    bands[1][ch] = filtered[ch] - stage;
                    for (int b = 0; b < 2; ++b) {
                        magnitude = bands[b][ch] < 0.0f ? -bands[b][ch] : bands[b][ch];
                        rate = magnitude > s->band_envelopes[b][ch] ? 0.15f : c->release;
                        s->band_envelopes[b][ch] += rate * (magnitude - s->band_envelopes[b][ch]);
                    }
                    used[ch] = s->band_envelopes[0][ch] * c->low_gain
                             + s->band_envelopes[1][ch] * c->high_gain;
                }
                gated[ch] = used[ch];
                if (c->gate_on) {
                    float target = (used[ch] - c->threshold) / 0.04f;
                    target = target < 0.0f ? 0.0f : (target > 1.0f ? 1.0f : target);
                    rate = target > s->gate_gain[ch] ? 0.20f : 0.02f;
                    s->gate_gain[ch] += rate * (target - s->gate_gain[ch]);
                    gated[ch] = used[ch] * s->gate_gain[ch];
                }
            }
        }
        float* row = output + i * 33;
        for (int ch = 0; ch < 2; ++ch) {
            row[ch] = filtered[ch];
            row[2 + ch] = s->envelope[ch];
            for (int p = 0; p < 4; ++p) row[4 + p * 2 + ch] = s->poles[p][ch];
            for (int p = 0; p < 2; ++p) row[14 + p * 2 + ch] = s->split_poles[p][ch];
            for (int b = 0; b < 2; ++b) {
                row[18 + b * 2 + ch] = s->band_envelopes[b][ch];
                row[22 + b * 2 + ch] = bands[b][ch];
            }
            row[26 + ch] = used[ch];
            row[29 + ch] = s->gate_gain[ch];
            row[31 + ch] = gated[ch];
        }
        row[12] = c->a;
        row[13] = c->release;
        row[28] = s->xo_a;
    }
}

struct WaveformState {
    float phase;
    float native_lp[2], aa1[2], aa2[2];
};
struct WaveformConfig {
    float gain, haptics_gain, native_level, a;
    uint32_t mode, native_filter, aa_mode;
};
static_assert(sizeof(WaveformState) == 7 * sizeof(float), "waveform state ABI");
static_assert(sizeof(WaveformConfig) == 28, "waveform config ABI");

// Audio-derived waveform before Studio's device-only resampling/int8/BT path.
// Native PCM is the explicitly supplied audio haptic channels; no game rumble.
// Caller may analyze this PCM's energy, but must never use samples as motor WORDs.
STUDIO_EXPORT void studio_waveform_process(
    WaveformState* s, const WaveformConfig* c, const float* envelopes,
    const float* native_pcm, size_t frames, float* output) {
    for (size_t i = 0; i < frames; ++i) {
        float carrier = 0.0f;
        if (c->mode > 0) {
            s->phase += 2.0f * (float)M_PI * 90.0f / 48000.0f;
            if (s->phase > 2.0f * (float)M_PI) s->phase -= 2.0f * (float)M_PI;
            carrier = sinf(s->phase);
        }
        for (int ch = 0; ch < 2; ++ch) {
            float h = native_pcm ? native_pcm[i * 2 + ch] * c->haptics_gain : 0.0f;
            if (c->mode > 0) {
                float derived = envelopes[i * 2 + ch] * carrier * c->gain;
                derived = tanhf(derived);
                if (c->mode == 2) {
                    h = derived;
                } else {
                    s->native_lp[ch] += c->a * (h - s->native_lp[ch]);
                    const float native = c->native_filter ? s->native_lp[ch] : h;
                    const float mixed = native * c->native_level + derived;
                    const float limited = mixed / (1.0f + (mixed < 0.0f ? -mixed : mixed));
                    h = limited < -1.0f ? -1.0f : (limited > 1.0f ? 1.0f : limited);
                }
            }
            if (c->aa_mode >= 2) {
                if (c->aa_mode == 2) {
                    s->aa1[ch] += 0.27f * (h - s->aa1[ch]);
                    h = s->aa1[ch];
                } else {
                    s->aa1[ch] += 0.157f * (h - s->aa1[ch]);
                    s->aa2[ch] += 0.157f * (s->aa1[ch] - s->aa2[ch]);
                    h = s->aa2[ch];
                }
            }
            output[i * 2 + ch] = h < -1.0f ? -1.0f : (h > 1.0f ? 1.0f : h);
        }
    }
}
