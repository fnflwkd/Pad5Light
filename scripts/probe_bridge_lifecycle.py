"""No-device Bridge lifecycle fixture using pinned source fragments and explicit stubs.

Generated excerpts retain Bridge LICENSE/NOTICE; they stay under work/. This is
not a firmware build and does not execute USB, Bluetooth, or controller APIs.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil

import probe_bridge_audio as base

ROOT = base.ROOT
BRIDGE = base.BRIDGE
WORK = ROOT / "work/bridge-research/lifecycle-probe"
REPORT = ROOT / "reports/bridge-feasibility/lifecycle-probe.json"


def section(source: str, start: str, end: str) -> str:
    first = source.index(start)
    return source[first:source.index(end, first)]


def main() -> None:
    started = datetime.now(timezone.utc).isoformat()
    base.SOURCE_FILES = sorted(set(base.SOURCE_FILES + [
        "src/usb.cpp", "src/bt.cpp", "src/controller_output_policy.cpp",
        "src/controller_output_policy.h", "src/dualsense_output.h",
    ]))
    integrity = base.inspect_sources()
    scripts = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (Path(__file__), Path(base.__file__))}
    audio = (BRIDGE / "src/audio.cpp").read_text(encoding="utf-8")
    usb = (BRIDGE / "src/usb.cpp").read_text(encoding="utf-8")
    bt = (BRIDGE / "src/bt.cpp").read_text(encoding="utf-8")
    config = section(audio, "static bool audio_reactive_haptics_config_enabled", "static volatile bool duplex_requested")
    setters = section(audio, "static bool valid_audio_reactive_haptics_mode", "static void clear_partial_audio_state()")
    packetizer = section(audio, "static bool __not_in_flash_func(try_send_pending_audio_batch)", "static void bridge_audio_reset_reassembly()")
    clear_pending = section(audio, "static void clear_pending_audio_batch() {", "static void drain_audio_queues() {")
    clear_partial = section(audio, "static void clear_partial_audio_state() {", "static void schedule_speaker_silence_preroll() {")
    usb_admission = section(audio, "static bool __not_in_flash_func(process_usb_audio_packet)() {", "    if (last_audio_us == 0)")
    # Original prefix only: it deliberately stops before actual resampling/output.
    usb_admission = usb_admission.replace("process_usb_audio_packet", "probe_usb_admission") + "    return true;\n}\n"
    usb_close = section(usb, 'extern "C" bool tud_audio_set_itf_cb', 'extern "C" void tud_suspend_cb')
    # End exactly after the class, before unrelated hardware state.
    qstart = bt.index("struct audio_output_packet {")
    qend = bt.index("\n};", bt.index("class fixed_audio_output_queue", qstart)) + len("\n};")
    bt_queue = bt[qstart:qend]
    constants = "\n".join(line for line in audio.splitlines() if line.startswith("#define AUDIO_REACTIVE_HAPTICS_") or line.startswith("#define MAX_HAPTICS_GAIN"))
    harness = "// Research-only extraction; functions unchanged except prefix wrapper name.\n" + audio[:audio.index("#include")] + r'''
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <deque>
#include <iostream>
#include <vector>
#include "audio.h"
#include "controller_output_policy.h"
#include "dualsense_output.h"
#include "resample.h"
#define __not_in_flash_func(name) name
#define audio_debug_log(...) ((void)0)
#define SAMPLE_SIZE 64
#define AUDIO_BATCH_FRAMES 2
#define REPORT_SIZE 547
#define REPORT_ID 0x39
#define SPEAKER_OPUS_SIZE 200
#define INPUT_CHANNELS 4
#define AUDIO_SEND_QUEUE_MAX_DEPTH 4
#define AUDIO_INTERRUPT_PACKET_MAX_SIZE 548
using namespace ds5::output;
using std::clamp; using std::max;
static unsigned checks=0;
static void check(bool ok, const char* name) { if(!ok) { std::cerr<<name<<"\n"; std::exit(2); } checks++; }
static unsigned cleared_rumble=0;
void controller_output_state_clear_classic_rumble() { cleared_rumble++; } // Explicit state sink stub.
static bool quiet_mode_enabled=false;
static uint32_t clock_us=1;
static uint32_t time_us_32() { return clock_us; }
static unsigned usb_bytes=0;
static unsigned tud_audio_available() { return usb_bytes; }
static uint32_t tud_audio_read(void* p, unsigned n) { n=std::min(n,usb_bytes); std::memset(p,0,n); usb_bytes-=n; return n; }
static void audio_stats_note_usb_read(uint32_t) {}
static bool usb_speaker_streaming=true,usb_mic_streaming=false,usb_line_streaming=false;
struct tusb_control_request_t { uint16_t wIndex,wValue; };
static unsigned tu_u16_low(uint16_t n) { return n&255; }
static constexpr int UsbAudioDebugSetInterface=1;
static void audio_debug_note_usb_event(int,int,int,int,int) {}
static int8_t pending_audio_haptics[AUDIO_BATCH_FRAMES][SAMPLE_SIZE]{};
static uint8_t pending_audio_haptics_count=0,packetCounter=0,haptics_buffer_length=64,audio_debug_packet_log_budget=0;
static bool pending_audio_include_speaker=false,speaker_route_active=false,speaker_route_headset=false,plug_headset=false,test_haptics_active=false;
static uint32_t audio_stream_generation=1;
static unsigned audio_buf_pos=0;
static int audio_haptic_buf_pos=0;
static bool audio_silence_tail_logged=false;
static float audio_buf[512*2]{};
static int8_t audio_haptic_buf[SAMPLE_SIZE]{};
static WDL_Resampler resampler;
struct speaker_opus_element { uint8_t data[SPEAKER_OPUS_SIZE]{}; uint32_t generation=0; };
static std::deque<speaker_opus_element> speaker_opus_fifo;
static bool queue_try_remove(std::deque<speaker_opus_element>* q,speaker_opus_element* p) { if(q->empty()) return false; *p=q->front();q->pop_front();return true; }
static bool speaker_opus_batch_ready() { return speaker_opus_fifo.size()>=2; }
static bool mic_usb_output_active() { return false; }
static void bt_set_speaker_output_enabled(bool,bool,bool) {} // Route sink stub, no hardware.
static bool merge_test_haptics_overlay(int8_t*,bool) { return false; }
static std::vector<std::vector<uint8_t>> sends;
static bool bt_write_audio_stream(uint8_t* p,uint16_t n) { sends.emplace_back(p,p+n);return true; }
'''+constants+"\n"+config+"\n"+setters+"\n"+clear_pending+"\n"+clear_partial+"\n"+usb_admission+"\n"+usb_close+"\n"+packetizer+"\n"+bt_queue+r'''
static bool configure(bool dsp,bool session,bool suppress) {
  return audio_set_reactive_haptics_config(dsp,session,AudioReactiveHapticsMix,100,AudioReactiveHapticsBassBalanced,AudioReactiveHapticsResponseBalanced,AudioReactiveHapticsAttackBalanced,AudioReactiveHapticsReleaseBalanced,suppress);
}
int main() {
  check(configure(false,true,false),"raw session config accepted");
  check(!audio_reactive_haptics_enabled() && audio_haptics_session_active(),"DSP off/session on distinct");
  check(!controller_output_policy_audio_haptics_replace_active(),"raw session does not suppress");
  std::array<uint8_t,kCommonPayloadSize> p{};
  p[kValidFlag0Offset]=kFlag0HapticsSelect|kFlag0RightTriggerEffect;
  p[kValidFlag1Offset]=kFlag1LightbarControlEnable;
  p[kValidFlag2Offset]=kFlag2EnableImprovedRumbleEmulation|kFlag2UseRumbleNotHaptics2;
  p[kMotorRightOffset]=40;p[kMotorLeftOffset]=80;
  auto active=p;
  check(!controller_output_policy_normalize_classic_rumble_stop_payload(p.data(),p.size(),audio_haptics_session_active()) && p==active,"nonzero game rumble preserved");
  p[kMotorRightOffset]=p[kMotorLeftOffset]=0;
  check(controller_output_policy_normalize_classic_rumble_stop_payload(p.data(),p.size(),audio_haptics_session_active()),"zero returns audio selector");
  check(!(p[kValidFlag0Offset]&kFlag0HapticsSelect) && (p[kValidFlag0Offset]&kFlag0CompatibleVibration),"zero ownership bits");
  check((p[kValidFlag0Offset]&kFlag0RightTriggerEffect) && p[kValidFlag1Offset]==kFlag1LightbarControlEnable,"unrelated trigger/light flags retained");
  configure(false,false,false); p=active;p[kMotorRightOffset]=p[kMotorLeftOffset]=0;auto old=p;
  check(!controller_output_policy_normalize_classic_rumble_stop_payload(p.data(),p.size(),audio_haptics_session_active()) && p==old,"disabled session no normalization");
  configure(true,true,true); clock_us=1'000'000;usb_bytes=0;
  check(!probe_usb_admission() && !controller_output_policy_audio_haptics_replace_active(),"no input no heartbeat");
  usb_bytes=7;
  check(!probe_usb_admission() && !controller_output_policy_audio_haptics_replace_active(),"incomplete frame no heartbeat");
  usb_bytes=8;
  check(probe_usb_admission() && controller_output_policy_audio_haptics_replace_active(),"explicit all-zero frame is live heartbeat");
  check(!controller_output_policy_poll_audio_haptics_producer(clock_us+249'999),"lease alive at249999");
  check(controller_output_policy_poll_audio_haptics_producer(clock_us+250'000),"lease expires at250000");
  check(!controller_output_policy_audio_haptics_replace_active() && audio_haptics_session_active(),"lease expiry does not disable session");
  clock_us+=300'000;usb_bytes=8;probe_usb_admission();
  check(controller_output_policy_audio_haptics_replace_active(),"late zero restarts replacement absent app generation guard");
  configure(false,true,true);usb_bytes=384;probe_usb_admission();
  check(!controller_output_policy_audio_haptics_replace_active(),"DSP off raw UAC does not heartbeat despite session/suppress true");
  configure(true,true,true);clock_us=0xfffffff0u;usb_bytes=8;probe_usb_admission();
  check(!controller_output_policy_poll_audio_haptics_producer(clock_us+249'999),"lease timer wrap still live");
  check(controller_output_policy_poll_audio_haptics_producer(clock_us+250'000),"lease timer wrap expires");
  usb_bytes=8;probe_usb_admission();configure(true,false,true);
  check(!controller_output_policy_audio_haptics_replace_active(),"session disable resets producer immediately");
  usb_bytes=8;probe_usb_admission();
  check(controller_output_policy_audio_haptics_replace_active() && !audio_haptics_session_active(),"session flag alone cannot stop enabled UAC producer");
  configure(false,false,false);usb_bytes=8;probe_usb_admission();
  check(!controller_output_policy_audio_haptics_replace_active(),"all reactive session flags disabled prevents suppression heartbeat");
  // Exact packetizer + exact USB interface callback, with explicit no-device sinks.
  int8_t nonzero[64],zero[64]{};std::memset(nonzero,42,64);
  check(!send_audio_haptics_packet(nonzero,false) && sends.empty(),"first half batch waits");
  audio_haptic_buf_pos=2;audio_haptic_buf[0]=42;
  tusb_control_request_t req{1,0};tud_audio_set_itf_cb(0,&req);
  check(!usb_speaker_streaming && pending_audio_haptics_count==1 && audio_haptic_buf_pos==2,"USB alt0 leaves partials untouched");
  check(send_audio_haptics_packet(zero,false) && sends.size()==1,"next zero completes retained old half");
  check(sends[0][0]==0x39 && sends[0].size()==547 && sends[0][12]==42 && sends[0][76]==0,"observed old plus zero packet");
  sends.clear();clear_partial_audio_state();
  check(audio_haptic_buf_pos==0 && pending_audio_haptics_count==0 && audio_haptic_buf[0]==0,"explicit partial reset clears");
  send_audio_haptics_packet(nonzero,false);send_audio_haptics_packet(zero,true);
  check(pending_audio_haptics_count==1 && pending_audio_include_speaker && pending_audio_haptics[0][0]==0,"speaker route change drops old batch");
  clear_partial_audio_state();sends.clear();
  int8_t b[64],c[64];std::memset(b,43,64);std::memset(c,44,64);
  send_audio_haptics_packet(nonzero,true);send_audio_haptics_packet(b,true);send_audio_haptics_packet(c,true);
  check(sends.empty() && pending_audio_haptics_count==2 && pending_audio_haptics[0][0]==43 && pending_audio_haptics[1][0]==44,"missing Opus holds batch and drops oldest pending frame");
  speaker_opus_element stale{},fresh{};stale.generation=0;fresh.generation=audio_stream_generation;
  speaker_opus_fifo.push_back(stale);speaker_opus_fifo.push_back(fresh);
  check(!try_send_pending_audio_batch() && sends.empty() && pending_audio_haptics_count==0,"stale speaker generation drops pending batch");
  fixed_audio_output_queue q;
  for(int i=0;i<6;i++){audio_output_packet a{};a.report_id=(uint8_t)i;q.push(a);}
  check(q.size()==4 && q.front().report_id==2,"BT fixed queue retains newest four");
  q.clear();check(q.empty(),"BT queue explicit clear");
  std::cout<<"{\"checks\":"<<checks<<",\"raw_dsp_off_session_on_suppress_off_accepted\":true,\"uac_zero_is_heartbeat_only_if_dsp_enabled\":true,\"lease_timeout_us\":250000,\"expiry_does_not_disable_session\":true,\"late_zero_can_reactivate_replacement\":true,\"session_flag_alone_does_not_stop_enabled_uac_producer\":true,\"usb_alt0_preserves_partial_batch\":true,\"resumed_packet_old_half\":42,\"resumed_packet_zero_half\":0,\"stale_opus_generation_rejected\":true,\"fixed_bt_queue_capacity\":4}\n";
}
'''
    WORK.mkdir(parents=True, exist_ok=True)
    cpp=WORK / "probe.cpp"
    cpp.write_text(harness,encoding="utf-8")
    for notice in ("LICENSE","NOTICE"):
        shutil.copyfile(BRIDGE / notice,WORK / notice)
    compiler=ROOT / "work/native_toolchain/zig-windows-x86_64-0.13.0/zig.exe"
    exe=WORK / "probe.exe"
    command=[str(compiler),"c++","-std=c++20","-O0","-DWDL_RESAMPLE_TYPE=float",
             "-I"+str(BRIDGE / "src"),"-I"+str(BRIDGE / "lib/WDL/WDL"),str(cpp),
             str(BRIDGE / "src/controller_output_policy.cpp"),str(BRIDGE / "lib/WDL/WDL/resample.cpp"),"-o",str(exe)]
    env=dict(os.environ,ZIG_GLOBAL_CACHE_DIR=str(base.WORK / "zig-cache"),ZIG_LOCAL_CACHE_DIR=str(WORK / "zig-local-cache"))
    built=base.run(command,cwd=WORK,env=env)
    observations=json.loads(base.run([str(exe)],cwd=WORK).stdout)
    if base.inspect_sources()!=integrity:
        raise RuntimeError("Inputs changed during probe")
    for p in (Path(__file__),Path(base.__file__)):
        if hashlib.sha256(p.read_bytes()).hexdigest()!=scripts[p.name]:
            raise RuntimeError("Probe script changed during run")
    report={"passed":True,"started_utc":started,"completed_utc":datetime.now(timezone.utc).isoformat(),
            "level":"Host-compiled extracted source and complete output-policy translation unit, with explicitly mocked clocks, USB reads, Opus queue and BT sinks; NOT firmware/USB/BT/controller validation",
            "bridge_commit":base.COMMIT,"wdl_commit":base.WDL_COMMIT,"source_integrity_before_and_after":integrity,
            "script_sha256":scripts,"harness_sha256":hashlib.sha256(cpp.read_bytes()).hexdigest(),
            "compiler_sha256":hashlib.sha256(compiler.read_bytes()).hexdigest(),"compiler":"Zig "+base.run([str(compiler),"version"]).stdout.strip(),
            "command":command,"compile_stderr":built.stderr,"observations":observations,
            "extracted": ["audio config setters/reset","USB producer-admission function prefix (renamed wrapper)","USB SET_INTERFACE callback","partial reset","haptic 0x39 batch assembly","BT fixed ring class"],
            "not_tested": ["actual USB enumeration/mixer/I/O","concurrent Pico locks/cores","Bluetooth scheduling/retries/airtime/physical ACK","physical controller stop/tail","cross-client ownership/command races","full audio_loop or firmware build"]}
    REPORT.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"passed":True,"observations":observations,"report":str(REPORT)},indent=2))


if __name__ == "__main__":
    main()
