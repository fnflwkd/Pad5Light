"""Read-only historical Bridge source contract probe; never opens a device.

Inspects exact Git objects, parses literal UAC descriptor fragments, and records
raw Git-blob SHA256. This is not a firmware build, USB enumeration, or transport
test. External source is read from the research checkout, not copied here.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import tarfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT / "work/bridge-research/DS5_Bridge"
FILES = [
    "src/audio.cpp", "src/audio.h", "src/usb.cpp", "src/usb_descriptors.c",
    "src/tusb_config.h", "src/main.cpp", "src/bt.cpp", "src/companion.cpp",
    "src/companion.h", "src/usb_audio_render_gain.h", "src/dualsense_output.h",
    "src/controller_output_policy.cpp", "src/controller_output_rumble_state.cpp",
    "src/controller_output_state.cpp", "src/controller_packet_compositor.cpp",
    "src/output_scheduler.cpp", "src/persona/host_persona.cpp",
    "src/usb_descriptor_mode.h", "src/host_audio_runtime.h", "src/host_pcm_iso.cpp",
    "src/host_bridge.cpp", "src/host_bridge.h",
    "companion/src/shared/protocol.ts", "companion/native/AudioHelper/Program.cs",
    "companion/src/main/bridge-service.ts", "companion/src/main/audio-helper.ts",
    "companion/native/AudioHelper/WinUsbBridgeTransport.cs",
    "companion/native/AudioHelper/BridgeDeviceIdentity.cs",
    "companion/native/AudioHelper/EndpointManager.cs",
    "companion/native/HostAudioHelper/Program.cs", "companion/package.json",
    "tests/firmware/usb_descriptor_migration_test.cpp", "CMakeLists.txt",
    ".github/workflows/release.yml", ".gitmodules", "LICENSE", "NOTICE",
    "boards/headers/waveshare_rp2350b_plus_w.h", "pico_sdk_import.cmake",
]
BOUNDARIES = {
    "usb_haptic_bucket_average": "6d55439",
    "reactive_haptics_wdl_restored": "3e9e1cb",
    "host_encoder_removed": "b615bbf34dfbcf35e75a184c90d0ab5b90ad89b6",
    "speaker_haptic_gain_decoupled": "470754d821c9c58de970ee48779145e2c9a22eaa",
    "bluetooth_audio_batched": "64c24d9d96055bb181496264f62a8cca9394835b",
    "companion_rumble_stop_handoff": "67f6606a2b2e25cd18d8ae9d7721038a61d54006",
    "game_rumble_stop_handoff": "4e5739642592c90179053168944d396952dbfdf0",
    "replace_live_producer_lease": "0cc2fd1526a71b5da6f2304f29cf8512fa356570",
    "control_set_report_output": "cef1797f10f8ba3e51a6afb7a0611b018100a32e",
}


def git(*args: str, optional: bool = False) -> bytes:
    result = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, check=False)
    if result.returncode and not optional:
        raise RuntimeError(result.stderr.decode("utf-8", "replace"))
    return b"" if result.returncode else result.stdout


def integer(source: str, name: str):
    match = re.search(r"(?:#define\s+" + name + r"\s+|\b" + name + r"\s*=\s*)(0x[0-9A-Fa-f]+|\d+)", source)
    return int(match[1], 0) if match else None


def fragment(source: str, begin: str, end: str) -> list[int]:
    start = source.index(begin)
    stop = source.index(end, start + len(begin))
    body = re.sub(r"//[^\n]*|/\*.*?\*/", "", source[start:stop], flags=re.S)
    return [int(v, 16) for v in re.findall(r"0x([0-9a-fA-F]+)", body)]


def inspect(ref: str) -> dict:
    commit = git("rev-parse", f"{ref}^{{commit}}").decode().strip()
    # One read-only archive process avoids hundreds of git subprocess launches.
    with tarfile.open(fileobj=io.BytesIO(git("archive", commit)), mode="r:") as archive:
        names = {entry.name for entry in archive.getmembers() if entry.isfile()}
        blobs = {path: archive.extractfile(path).read() if path in names else b"" for path in FILES}
        version_file = archive.extractfile("firmware-version.txt").read().decode().strip() if "firmware-version.txt" in names else ""
    sources = {path: blob.decode("utf-8", "replace") for path, blob in blobs.items()}
    descriptor = sources["src/usb_descriptors.c"]
    fmt = fragment(descriptor, "// Format Type Descriptor (4-channel", "// Endpoint Descriptor (Audio OUT")
    ep = fragment(descriptor, "// Endpoint Descriptor (Audio OUT", "// Class-specific Audio Streaming Endpoint Descriptor (EP1)")
    if len(fmt) != 11 or len(ep) != 9:
        raise RuntimeError(f"Unsupported descriptor literal shape: {ref}: {fmt}, {ep}")
    if fmt[:4] != [11, 0x24, 2, 1]:
        raise RuntimeError(f"Not UAC1 type-I literal: {ref}")
    protocol = sources["src/companion.cpp"]
    audio = sources["src/audio.cpp"]
    config = sources["src/tusb_config.h"]
    embedded = version_file or ".".join(str(integer(protocol, f"kFirmware{x}")) for x in ("Major", "Minor", "Patch"))
    return {
        "ref": ref, "commit": commit,
        "firmware_source_version": embedded,
        "companion_source_version": json.loads(sources["companion/package.json"])["version"],
        "protocol": [integer(protocol, "kProtocolMajor"), integer(protocol, "kProtocolMinor")],
        "usb_bcd_device": integer(descriptor, "bcdDevice"),
        "uac_render_format_literal": {"channels": fmt[4], "bytes_per_sample": fmt[5], "bits": fmt[6], "rate": fmt[8] | fmt[9] << 8 | fmt[10] << 16},
        "uac_out_endpoint_literal": {"address": ep[2], "attributes": ep[3], "max_packet_bytes": ep[4] | ep[5] << 8, "interval": ep[6]},
        "tusb_render_constants": {k: integer(config, k) for k in ["CFG_TUD_AUDIO_FUNC_1_N_CHANNELS_RX", "CFG_TUD_AUDIO_FUNC_1_N_BYTES_PER_SAMPLE_RX", "CFG_TUD_AUDIO_FUNC_1_RESOLUTION_RX", "CFG_TUD_AUDIO_FUNC_1_SAMPLE_RATE_RX"]},
        "audio_report_id": integer(audio, "REPORT_ID"),
        "audio_batch_frames_define": integer(audio, "AUDIO_BATCH_FRAMES"),
        "host_encoder_path_present": bool(blobs["src/host_audio_runtime.h"]),
        "host_speaker_gain_separate_helper": bool(blobs["src/usb_audio_render_gain.h"]),
        "resampler_rate_calls": re.findall(r"\b\w+\.SetRates\([^\n]+", audio),
        "waveshare_build_option_present": "WAVESHARE_RP2350B_PLUS_W_BUILD" in sources["CMakeLists.txt"],
        "gitlinks": git("ls-tree", commit, "lib/").decode().splitlines(),
        "files": {path: {"sha256_git_blob_bytes": hashlib.sha256(blob).hexdigest(), "git_blob": hashlib.sha1(f"blob {len(blob)}\0".encode() + blob).hexdigest(), "bytes": len(blob), "url": f"https://github.com/SundayMoments/DS5_Bridge/blob/{commit}/{path}"} for path, blob in blobs.items() if blob},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "reports/bridge-feasibility/version-contracts.json")
    args = parser.parse_args()
    tags = git("tag", "--list").decode().splitlines()
    rows = [inspect(tag) for tag in tags]
    by_ref = {row["ref"]: row for row in rows}
    boundaries = []
    for reason, sha in BOUNDARIES.items():
        before, after = inspect(sha + "^"), inspect(sha)
        boundaries.append({"reason": reason, "before": before, "after": after, "diff_numstat": git("diff", "--numstat", sha + "^", sha).decode().splitlines()})
    # Explicit fixture expectations, rather than merely serializing observations.
    checks = {
        "all_tag_uac_render_literals_4ch_s16_48khz": all(r["uac_render_format_literal"] == {"channels": 4, "bytes_per_sample": 2, "bits": 16, "rate": 48000} for r in rows),
        "all_tag_uac_out_literals_ep1_adaptive_392B_1ms": all(r["uac_out_endpoint_literal"] == {"address": 1, "attributes": 9, "max_packet_bytes": 392, "interval": 1} for r in rows),
        "v160_tag_aliases_v151": by_ref["v1.6.0"]["commit"] == by_ref["v1.5.1"]["commit"] == by_ref["v.1.6.0b"]["commit"],
        "v160_tag_embeds_151": by_ref["v1.6.0"]["firmware_source_version"] == "1.5.1",
        "v161_removes_host_encoder": not by_ref["v1.6.1"]["host_encoder_path_present"],
        "v163_gain_coupled_v164_separate": not by_ref["v1.6.3"]["host_speaker_gain_separate_helper"] and by_ref["v1.6.4"]["host_speaker_gain_separate_helper"],
        "beta1_single_36_beta2_batched_39": by_ref["v1.7.0-beta.1"]["audio_report_id"] == 0x36 and by_ref["v1.7.0-beta.2"]["audio_report_id"] == 0x39 and by_ref["v1.7.0-beta.2"]["audio_batch_frames_define"] == 2,
        "v170_protocol22_v171_protocol23": by_ref["v1.7.0"]["protocol"] == [1, 22] and by_ref["v1.7.1"]["protocol"] == [1, 23],
        "latest_tag_source_201": by_ref["v2.0.1"]["firmware_source_version"] == "2.0.1",
    }
    dependencies = []
    for directory, origin, paths in [
        ("lib/WDL", "https://github.com/justinfrankel/WDL", ["WDL/resample.cpp", "WDL/resample.h", "WDL/wdltypes.h", "WDL/heapbuf.h", "WDL/denormal.h"]),
        ("lib/opus", "https://github.com/xiph/opus", ["COPYING", "include/opus.h", "src/opus_encoder.c", "celt/celt_encoder.c"]),
    ]:
        subrepo = REPO / directory
        pin = subprocess.check_output(["git", "-C", str(subrepo), "rev-parse", "HEAD"], text=True).strip()
        dependency_files = {}
        for path in paths:
            blob = subprocess.check_output(["git", "-C", str(subrepo), "show", f"{pin}:{path}"])
            dependency_files[path] = {"sha256_git_blob_bytes": hashlib.sha256(blob).hexdigest(), "bytes": len(blob), "url": f"{origin}/blob/{pin}/{path}"}
        dependencies.append({"path": directory, "origin": origin, "pin": pin, "files": dependency_files})
    report = {"created_utc": datetime.now(timezone.utc).isoformat(), "repository": "https://github.com/SundayMoments/DS5_Bridge", "checkout_head": git("rev-parse", "HEAD").decode().strip(), "verification_level": "Git-object/source-literal fixtures only; no compiler/preprocessor, USB enumeration, firmware image execution, Windows audio output, or device test", "checks": checks, "passed": all(checks.values()), "tags": rows, "boundaries": boundaries, "dependencies": dependencies}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "tags": len(rows), "boundary_pairs": len(boundaries), "checks": checks, "output": str(args.output)}, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
