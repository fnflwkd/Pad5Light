"""Research-only host probe; never opens audio, HID, Bluetooth, or firmware devices.

Extracts unmodified small audio.cpp functions from the pinned Bridge checkout into
an ignored work directory and compiles them with its pinned WDL dependency.
Bridge source remains AGPL-3.0; original checkout LICENSE/NOTICE apply. Generated
research files are not product modules or firmware and are not packaged.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BRIDGE = ROOT / "work/bridge-research/DS5_Bridge"
WORK = ROOT / "work/bridge-research/audio-probe"
REPORT = ROOT / "reports/bridge-feasibility/audio-probe.json"
COMMIT = "ba839b5104ffb775a4f20a3f5426be98b387c1a8"
WDL_COMMIT = "afc0f78dca4a1743a948839ac75f4d7059d739c3"
SOURCE_FILES = ["src/audio.cpp", "src/audio.h", "src/usb_audio_render_gain.h", "src/debug_config.h",
                "CMakeLists.txt", "LICENSE", "NOTICE", "lib/WDL/WDL/resample.cpp",
                "lib/WDL/WDL/resample.h", "lib/WDL/WDL/heapbuf.h", "lib/WDL/WDL/wdltypes.h",
                "lib/WDL/WDL/denormal.h"]


def run(args: list[str], **kwargs) -> subprocess.CompletedProcess:
    result = subprocess.run(args, text=True, capture_output=True, **kwargs)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {args}\n{result.stdout}\n{result.stderr}")
    return result


def inspect_sources() -> dict:
    """Bind actual working bytes to commits while honoring Git CRLF conversion."""
    clean = {}
    for name, repo, expected in (("bridge", BRIDGE, COMMIT), ("wdl", BRIDGE / "lib/WDL", WDL_COMMIT)):
        if run(["git", "rev-parse", "HEAD"], cwd=repo).stdout.strip() != expected:
            raise RuntimeError(f"Unexpected {name} source revision")
        status = run(["git", "status", "--porcelain=v1", "--untracked-files=no",
                      "--ignore-submodules=untracked"], cwd=repo).stdout
        if status:
            raise RuntimeError(f"Dirty tracked {name} source; refusing host probe:\n{status}")
        clean[name] = True
    blobs = {}
    for relative in SOURCE_FILES:
        is_wdl = relative.startswith("lib/WDL/")
        repo = BRIDGE / "lib/WDL" if is_wdl else BRIDGE
        path = relative.removeprefix("lib/WDL/") if is_wdl else relative
        expected = run(["git", "rev-parse", "HEAD:" + path], cwd=repo).stdout.strip()
        actual = run(["git", "hash-object", "--path=" + path, path], cwd=repo).stdout.strip()
        if actual != expected:
            raise RuntimeError(f"Working content differs from pinned Git blob: {relative}")
        blobs[relative] = expected
    return {"tracked_clean": clean, "git_blob_sha1": blobs,
            "working_sha256": {p: hashlib.sha256((BRIDGE / p).read_bytes()).hexdigest() for p in SOURCE_FILES},
            "normalization": "git hash-object --path uses repository attributes/core.autocrlf; raw working SHA256 recorded separately"}


def main() -> None:
    started = datetime.now(timezone.utc).isoformat()
    source_integrity = inspect_sources()
    script_sha256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    WORK.mkdir(parents=True, exist_ok=True)
    source = (BRIDGE / "src/audio.cpp").read_text(encoding="utf-8")
    # Exact source slices, not a Python reimplementation of the tested formulas.
    config = source[source.index("static bool audio_reactive_haptics_config_enabled"):
                    source.index("static volatile bool duplex_requested")]
    start = source.index("static float audio_reactive_haptics_filter_coeff()")
    funcs = source[start:source.index("static bool append_resampled_haptic_sample", start)]
    constants = "\n".join(line for line in source.splitlines() if line.startswith("#define AUDIO_REACTIVE_HAPTICS_") or line.startswith("#define MAX_HAPTICS_GAIN"))
    original_notice = source[:source.index("#include")]
    harness = "// Research extraction; original functions unchanged. Original notices follow.\n" + original_notice + r'''
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <vector>
#include "audio.h"
#include "usb_audio_render_gain.h"
#include "resample.h"
using std::clamp; using std::max;
static bool quiet_mode_enabled = false;
'''+constants+"\n"+config+"\n"+funcs+r'''
int main() {
  unsigned exact = 0; int16_t l, r;
  for (int n=-32768; n<=32767; n++) {
    process_audio_reactive_haptic_frame(22000,-11000,(int16_t)n,(int16_t)(-n-1),l,r);
    if (l != n || r != -n-1) return 10;
    exact++;
  }
  audio_reactive_haptics_config_enabled=true;
  audio_reactive_haptics_gain_percent=0;
  process_audio_reactive_haptic_frame(0,0,16384,-16384,l,r);
  const int mix_l=l, mix_r=r;
  if (l==16384 || r==-16384) return 11;
  audio_reactive_haptics_mode=AudioReactiveHapticsReplace;
  process_audio_reactive_haptic_frame(0,0,16384,-16384,l,r);
  if (l || r) return 12;
  ds5::usb_audio::NativeRenderFrame frame{10000,-10000,16384,-16384};
  auto muted=ds5::usb_audio::apply_host_speaker_gain(frame,0);
  if (muted.speaker_left || muted.speaker_right || muted.haptic_left!=16384 || muted.haptic_right!=-16384) return 13;
  WDL_Resampler rs; rs.SetMode(true,0,false); rs.SetRates(48000,3000); rs.SetFeedMode(true); rs.Prealloc(2,24,6);
  int total=0; double max_error=0;
  for (int base=0;base<48000;base+=48) {
    WDL_ResampleSample* in=nullptr; int request=rs.ResamplePrepare(48,2,&in);
    if(request!=48) return 14;
    for(int k=0;k<48;k++) { in[k*2]=(float)((base+k)%997)/997; in[k*2+1]=-in[k*2]; }
    WDL_ResampleSample out[64]{};
    int got=rs.ResampleOut(out,48,32,2);
    for(int k=0;k<got;k++) {
      float expected=(float)(((total+k)*16)%997)/997;
      max_error=std::max(max_error,(double)std::fabs(out[2*k]-expected));
      if(out[2*k+1]!=-out[2*k]) return 15;
    }
    total+=got;
  }
  if(total!=3000 || max_error!=0) return 16;
  if(quantize_haptic_sample(-1,1)!=-127 || quantize_haptic_sample(32767.0f/32768,1)!=126 || quantize_haptic_sample(1,1)!=127 || quantize_haptic_sample(-1,5)!=-128 || quantize_haptic_sample(1,5)!=127) return 17;
  printf("{\"disabled_reactive_exact_s16_pairs\":%u,\"mix_derived_zero_input\":[16384,-16384],\"mix_derived_zero_output\":[%d,%d],\"replace_gain_zero_output\":[0,0],\"host_speaker_mute_preserves_rear\":true,\"quantized_s16_extrema_gain1\":[%d,%d],\"quantized_unit_extrema_gain1\":[%d,%d],\"quantized_unit_extrema_gain5\":[%d,%d],\"wdl_input_frames\":48000,\"wdl_output_frames\":%d,\"wdl_every_16th_sample_max_error\":%.9g}\n",exact,mix_l,mix_r,quantize_haptic_sample(-1,1),quantize_haptic_sample(32767.0f/32768,1),quantize_haptic_sample(-1,1),quantize_haptic_sample(1,1),quantize_haptic_sample(-1,5),quantize_haptic_sample(1,5),total,max_error);
}
'''
    cpp=WORK / "probe.cpp"
    cpp.write_text(harness, encoding="utf-8")
    for notice in ("LICENSE", "NOTICE"):
        shutil.copyfile(BRIDGE / notice, WORK / notice)
    compiler=ROOT / "work/native_toolchain/zig-windows-x86_64-0.13.0/zig.exe"
    exe=WORK / "probe.exe"
    command=[str(compiler),"c++","-std=c++20","-O0","-DWDL_RESAMPLE_TYPE=float",
             "-I"+str(BRIDGE / "src"),"-I"+str(BRIDGE / "lib/WDL/WDL"),
             str(cpp),str(BRIDGE / "lib/WDL/WDL/resample.cpp"),"-o",str(exe)]
    build_env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(WORK / "zig-cache"), ZIG_LOCAL_CACHE_DIR=str(WORK / "zig-local-cache"))
    built=run(command, cwd=WORK, env=build_env)
    result=json.loads(run([str(exe)], cwd=WORK).stdout)
    if inspect_sources() != source_integrity:
        raise RuntimeError("Research inputs changed during compile/run")
    if hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != script_sha256:
        raise RuntimeError("Probe script changed during compile/run")
    report={"passed":True,"level":"host-compiled extracted source + WDL fixture; not firmware, USB, Bluetooth or controller validation",
            "started_utc": started, "completed_utc": datetime.now(timezone.utc).isoformat(),
            "bridge_commit":COMMIT,"wdl_commit":WDL_COMMIT,"compiler":"Zig "+run([str(compiler),"version"]).stdout.strip(),
            "compiler_sha256": hashlib.sha256(compiler.read_bytes()).hexdigest(), "script_sha256": script_sha256,
            "assertions_enabled":True,"command":command,"compile_stderr":built.stderr,"observations":result,
            "source_integrity_before_and_after": source_integrity,
            "source_sha256": source_integrity["working_sha256"],
            "harness_sha256":hashlib.sha256(cpp.read_bytes()).hexdigest(),
            "scope":"Reactive processing bypass/Mix/Replace, gain channel isolation, quantization, WDL integer-ratio sample selection only; no queues, USB descriptors, scheduler, physical timing or output"}
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))


if __name__ == "__main__":
    main()
