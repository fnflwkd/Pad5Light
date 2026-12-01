// xinputlight host-test I/O helper, 2026-12-01.
// This Source Code Form is subject to the Mozilla Public License, v. 2.0.
// See MPL-2.0.txt or https://mozilla.org/MPL/2.0/.
#pragma once
#include <stdio.h>

// Distinguish clean EOF from a truncated final header (fread(size,1) cannot).
static int read_record(FILE* input, void* buffer, size_t size) {
    const size_t count=fread(buffer,1,size,input);
    if(count==size) return 1;
    if(count==0 && feof(input) && !ferror(input)) return 0;
    return -1;
}
