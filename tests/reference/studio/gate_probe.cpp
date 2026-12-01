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

// xinputlight 2026-12-01: direct envelope test harness, no device I/O.
#include "gate_reference.h"
#include <stdio.h>
#include "probe_io.h"
int main(int argc,char** argv) {
    if(argc!=3) return 2;
    FILE* in=fopen(argv[1],"rb"); FILE* out=fopen(argv[2],"wb");
    if(!in || !out) return 3;
    GateReference state;
    uint32_t h[4];
    int header_status;
    while((header_status=read_record(in,h,sizeof(h)))==1) {
        const auto [n,gate,on,reset]=h;
        if(reset) state=GateReference{};
        for(uint32_t i=0;i<n;i++) {
            float env[2],row[4];
            if(fread(env,sizeof(env),1,in)!=1) return 4;
            state.process(env[0],env[1],gate,on,row);
            if(fwrite(row,sizeof(row),1,out)!=1) return 5;
        }
    }
    int failed=ferror(in) || header_status<0; fclose(in); if(fclose(out)) return 6;
    return failed?7:0;
}
