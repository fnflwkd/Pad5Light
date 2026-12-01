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

// xinputlight 2026-12-01: isolated original settings gain expressions.
// Source blob 6cba951fe0949bf7b75ec274b4b01a5fc1d77b8e, audio.cpp L244-248.
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include "probe_io.h"
int main(int argc,char** argv) {
    if(argc!=3) return 2;
    FILE* in=fopen(argv[1],"rb"); FILE* out=fopen(argv[2],"wb");
    if(!in || !out) return 3;
    uint32_t h[2];
    int header_status;
    while((header_status=read_record(in,h,sizeof(h)))==1) {
        float haptics_gain;
        if(fread(&haptics_gain,sizeof(float),1,in)!=1) return 4;
        const uint32_t intensity=h[0],auto_mode=h[1];
    const float intensity_n = (intensity / 200.0f); // 0..1 (100->0.5)
    const float intensity_curved = intensity_n * sqrtf(intensity_n); // ^1.5: gentle low, strong high
    const float auto_gain = (auto_mode > 0)
        ? intensity_curved * 9.0f * haptics_gain : 0.0f;
        float row[]={intensity_n,sqrtf(intensity_n),intensity_curved,auto_gain};
        if(fwrite(row,sizeof(row),1,out)!=1) return 5;
    }
    int failed=ferror(in) || header_status<0; fclose(in); if(fclose(out)) return 6;
    return failed?7:0;
}
