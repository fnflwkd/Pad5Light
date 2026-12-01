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


// xinputlight 2026-12-01: isolated host reference, LPF and split band envelopes (before Gate).
// Original blob: 6cba951fe0949bf7b75ec274b4b01a5fc1d77b8e
// Harness reset is a new session, NOT firmware audio_init behavior.
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include "probe_io.h"
#ifdef STUDIO_GATE_REFERENCE
#include "gate_reference.h"
#endif
#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif
int main(int argc, char** argv) {
    if (argc != 3) return 2;
    FILE* in = fopen(argv[1], "rb"); FILE* out = fopen(argv[2], "wb");
    if (!in || !out) return 3;
    float lp_l=0,lp_r=0,lp2_l=0,lp2_r=0,lp3_l=0,lp3_r=0,lp4_l=0,lp4_r=0;
    float env_l=0,env_r=0;
    float xo1_l=0,xo1_r=0,xo2_l=0,xo2_r=0;
    float envlo_l=0,envlo_r=0,envhi_l=0,envhi_r=0,xo_a=0;
#ifdef STUDIO_GATE_REFERENCE
    GateReference gate_state;
    uint32_t h[10];
#else
    uint32_t h[9];
#endif
    int header_status;
    while ((header_status=read_record(in,h,sizeof(h)))==1) {
#ifdef STUDIO_GATE_REFERENCE
        const auto [n,fc,slope,smooth,enabled,reset,xover,low_gain,high_gain,gate] = h;
        if(reset) gate_state=GateReference{};
#else
        const auto [n,fc,slope,smooth,enabled,reset,xover,low_gain,high_gain] = h;
#endif
        if (reset) lp_l=lp_r=lp2_l=lp2_r=lp3_l=lp3_r=lp4_l=lp4_r=env_l=env_r=0;
        if (reset) xo1_l=xo1_r=xo2_l=xo2_r=envlo_l=envlo_r=envhi_l=envhi_r=xo_a=0;
        const bool split_on = enabled && xover >= 30 && xover <= 200;
        if (split_on) xo_a = 1.0f - expf(-2.0f * (float)M_PI * (float)xover / 48000.0f);
        const float split_lo_g = low_gain / 100.0f, split_hi_g = high_gain / 100.0f;
        const float lp_a = 1.0f - expf(-2.0f * (float)M_PI * (float)fc / 48000.0f);
        constexpr float ENV_ATK = 0.15f;
        const float ENV_REL = 0.030f - (smooth / 100.0f) * 0.028f;
        const int n_poles = slope >=24 ? 4 : slope >=12 ? 2 : 1;
        for (uint32_t i=0;i<n;++i) {
            int16_t pcm[2]; if(fread(pcm,sizeof(pcm),1,in)!=1) return 4;
            float observed_l=0, observed_r=0;
            float bands[4]={0}, used[2]={0};
            if(enabled) {
                const float src_l=pcm[0]/32768.0f, src_r=pcm[1]/32768.0f;
            lp_l += lp_a * (src_l - lp_l);
            lp_r += lp_a * (src_r - lp_r);
            // Cascade additional poles for steeper slopes. Each stage adds
            // 6 dB/oct. A single pole leaks male voice fundamentals (85-180 Hz)
            // when the cutoff is near there; more poles reject voice harder.
            float fl = lp_l, fr = lp_r;
            if (n_poles >= 2) {
                lp2_l += lp_a * (lp_l - lp2_l);
                lp2_r += lp_a * (lp_r - lp2_r);
                fl = lp2_l; fr = lp2_r;
                if (n_poles >= 4) {
                    lp3_l += lp_a * (lp2_l - lp3_l);
                    lp3_r += lp_a * (lp2_r - lp3_r);
                    lp4_l += lp_a * (lp3_l - lp4_l);
                    lp4_r += lp_a * (lp3_r - lp4_r);
                    fl = lp4_l; fr = lp4_r;
                }
            }
            const float abs_l = fl < 0.0f ? -fl : fl;
            const float abs_r = fr < 0.0f ? -fr : fr;
            env_l = (abs_l > env_l) ? env_l + ENV_ATK*(abs_l-env_l) : env_l + ENV_REL*(abs_l-env_l);
            env_r = (abs_r > env_r) ? env_r + ENV_ATK*(abs_r-env_r) : env_r + ENV_REL*(abs_r-env_r);

            float use_env_l = env_l, use_env_r = env_r;
            if (split_on) {
                // Low band: 12 dB/oct LP at the crossover on the raw input.
                xo1_l += xo_a * (src_l - xo1_l); xo2_l += xo_a * (xo1_l - xo2_l);
                xo1_r += xo_a * (src_r - xo1_r); xo2_r += xo_a * (xo1_r - xo2_r);
                const float lo_l = xo2_l,      lo_r = xo2_r;
                // High band: everything the main LP kept, minus the low band
                // (phase ripple from the subtraction is irrelevant - only the
                // band's ENVELOPE is used, never its waveform).
                const float hi_l = fl - lo_l,  hi_r = fr - lo_r;
                const float alo_l = lo_l < 0 ? -lo_l : lo_l, alo_r = lo_r < 0 ? -lo_r : lo_r;
                const float ahi_l = hi_l < 0 ? -hi_l : hi_l, ahi_r = hi_r < 0 ? -hi_r : hi_r;
                envlo_l = (alo_l > envlo_l) ? envlo_l + ENV_ATK*(alo_l-envlo_l) : envlo_l + ENV_REL*(alo_l-envlo_l);
                envlo_r = (alo_r > envlo_r) ? envlo_r + ENV_ATK*(alo_r-envlo_r) : envlo_r + ENV_REL*(alo_r-envlo_r);
                envhi_l = (ahi_l > envhi_l) ? envhi_l + ENV_ATK*(ahi_l-envhi_l) : envhi_l + ENV_REL*(ahi_l-envhi_l);
                envhi_r = (ahi_r > envhi_r) ? envhi_r + ENV_ATK*(ahi_r-envhi_r) : envhi_r + ENV_REL*(ahi_r-envhi_r);
                use_env_l = envlo_l * split_lo_g + envhi_l * split_hi_g;
                use_env_r = envlo_r * split_lo_g + envhi_r * split_hi_g;
            }
                if (split_on) { bands[0]=xo2_l; bands[1]=xo2_r; bands[2]=fl-xo2_l; bands[3]=fr-xo2_r; }
                used[0]=use_env_l; used[1]=use_env_r;
                observed_l=fl; observed_r=fr;
            }
            float row[]={observed_l,observed_r,env_l,env_r,lp_l,lp_r,lp2_l,lp2_r,lp3_l,lp3_r,lp4_l,lp4_r,lp_a,ENV_REL,xo1_l,xo1_r,xo2_l,xo2_r,envlo_l,envlo_r,envhi_l,envhi_r,bands[0],bands[1],bands[2],bands[3],used[0],used[1],xo_a};
            if(fwrite(row,sizeof(row),1,out)!=1) return 5;
#ifdef STUDIO_GATE_REFERENCE
            float gate_row[4];
            gate_state.process(used[0],used[1],gate,enabled,gate_row);
            if(fwrite(gate_row,sizeof(gate_row),1,out)!=1) return 5;
#endif
        }
    }
    int failed=ferror(in) || header_status<0; fclose(in); if(fclose(out)) return 6;
    return failed ? 7 : 0;
}
