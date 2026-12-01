"""Offline-only Bridge descriptor, byte-FIFO and observer contract investigation.

Compiles unchanged source slices with explicitly listed platform/test stubs.
No USB/HID/audio/BT device calls or firmware build/flash. Research copies remain
under work/bridge-research; original notices are retained there.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRIDGE = ROOT / "work/bridge-research/DS5_Bridge"
TINY = ROOT / "work/bridge-research/tinyusb-probe-src"
WORK = ROOT / "work/bridge-research/descriptor-probe"
REPORT = ROOT / "reports/bridge-feasibility/descriptor-probe.json"
COMMIT = "ba839b5104ffb775a4f20a3f5426be98b387c1a8"
TINY_COMMIT = "2d56dc533e45e4e91b15e93fdab5e22e964f328d"
ZIG = ROOT / "work/native_toolchain/zig-windows-x86_64-0.13.0/zig.exe"


def run(args: list[str], **kwargs):
    try:
        p = subprocess.run(args, capture_output=True, text=True, **kwargs)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f"timeout {args}\nstderr={error.stderr!r}\nstdout tail={(error.stdout or b'')[-200:]!r}") from error
    if p.returncode:
        raise RuntimeError(f"{args}\nexit={p.returncode}\n{p.stdout}\n{p.stderr}")
    return p


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def slice_between(source: str, start: str, end: str) -> str:
    a = source.index(start)
    return source[a:source.index(end, a)]


def compile_run(name: str, sources: list[Path], flags: list[str]):
    binary = WORK / (name + ".exe")
    cmd = [str(ZIG), "c++", "-std=c++20", "-O0", *flags, *map(str, sources), "-o", str(binary)]
    env=os.environ.copy()
    env["ZIG_GLOBAL_CACHE_DIR"]=str(ROOT/"work/bridge-research/audio-probe/zig-cache")
    env["ZIG_LOCAL_CACHE_DIR"]=str(WORK/"zig-local-cache")
    result = run(cmd, timeout=120, env=env)
    executed = run([str(binary)], timeout=30)
    return {"command": cmd, "compile_stdout": result.stdout, "compile_stderr": result.stderr,
            "stdout": executed.stdout, "binary_sha256": sha(binary)}


def parse_configuration(hexbytes: str) -> dict:
    data = bytes.fromhex(hexbytes)
    size = int.from_bytes(data[2:4], "little")
    if size != len(data):
        raise AssertionError("configuration wTotalLength mismatch")
    entries = []
    cursor = 0
    interface = None
    alt = None
    while cursor < len(data):
        n = data[cursor]
        if n < 2 or cursor + n > len(data):
            raise AssertionError("bad descriptor boundary")
        part = data[cursor:cursor+n]
        if part[1] == 4:
            interface, alt = part[2], part[3]
        entries.append({"offset": cursor, "interface": interface, "alt": alt, "bytes": list(part)})
        cursor += n
    iface_nums = {e["bytes"][2] for e in entries if e["bytes"][1] == 4}
    if len(iface_nums) != data[4]:
        raise AssertionError("bNumInterfaces mismatch")
    formats = []
    endpoints = []
    for e in entries:
        b = e["bytes"]
        if len(b) == 11 and b[1:4] == [0x24, 2, 1]:
            formats.append({"interface": e["interface"], "alt": e["alt"], "channels": b[4], "bytes_per_sample": b[5], "bits": b[6], "rate": b[8] | b[9] << 8 | b[10] << 16})
        if b[1] == 5:
            endpoints.append({"interface": e["interface"], "alt": e["alt"], "address": b[2], "attributes": b[3], "max_packet": b[4] | b[5] << 8, "interval": b[6]})
    return {"length": size, "interfaces": sorted(iface_nums), "attributes": data[7],
            "formats": formats, "endpoints": endpoints, "entries": entries}


DESCRIPTOR_STUB = r'''
// Test-only standard USB ABI/constants and Pico section annotation stubs.
// No TinyUSB device stack or board SDK is linked. Original builders follow.
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cstddef>
#define CFG_TUSB_MCU 0
#define CFG_TUD_MEM_ALIGN __attribute__((aligned(4)))
#include "tusb_config.h"
#include "host_bridge.h"
#include "persona/host_persona.h"
#define TUSB_DESC_DEVICE 1
#define TUSB_DESC_CONFIGURATION 2
#define TUSB_DESC_INTERFACE 4
#define TUSB_DESC_ENDPOINT 5
#define TU_VERIFY_STATIC(a,b) static_assert(a,b)
#pragma pack(push,1)
typedef struct {uint8_t bLength,bDescriptorType; uint16_t bcdUSB;
uint8_t bDeviceClass,bDeviceSubClass,bDeviceProtocol,bMaxPacketSize0;
uint16_t idVendor,idProduct,bcdDevice; uint8_t iManufacturer,iProduct,iSerialNumber,bNumConfigurations;} tusb_desc_device_t;
#pragma pack(pop)
static_assert(sizeof(tusb_desc_device_t)==18);
static HostPersonaMode injected_persona=HostPersonaModeDualSense;
extern "C" HostPersonaMode host_persona_active() {return injected_persona;}
uint8_t usb_hid_polling_interval_ms_value=1;
'''

DESCRIPTOR_MAIN = r'''
static void print_hex(const uint8_t *p,size_t len){for(size_t i=0;i<len;i++)std::printf("%02x",p[i]);}
int main(){
  const size_t logical_xusb_capacity=sizeof(descriptor_configuration)+XUSB360_CONFIG_EXTRA_LEN;
  descriptor_configuration_xusb[logical_xusb_capacity]=0xa5;
  std::printf("{\"audio_out_allocation\":%u,\"audio_in_allocation\":%u,\"fifo_capacity\":%u,\"cases\":[",CFG_TUD_AUDIO_FUNC_1_FORMAT_1_EP_SZ_OUT,CFG_TUD_AUDIO_FUNC_1_FORMAT_1_EP_SZ_IN,CFG_TUD_AUDIO_FUNC_1_EP_OUT_SW_BUF_SZ);
  const int modes[]={0,7,2,1,0,1,7,2}; bool comma=false;
  for(int interval: {1,2,4}) for(int mode:modes){
    injected_persona=(HostPersonaMode)mode; usb_hid_polling_interval_ms_value=(uint8_t)interval;
    usb_descriptor_set_bridge_only_active(false);
    if(!host_persona_descriptors_verified(injected_persona))return 2;
    const uint8_t *config=tud_descriptor_configuration_cb(0); const size_t n=config[2]|config[3]<<8;
    if(comma)std::printf(",");comma=true;
    std::printf("{\"persona\":%d,\"interval\":%d,\"bridge_only\":false,\"device\":\"",mode,interval);print_hex(tud_descriptor_device_cb(),18);
    std::printf("\",\"configuration\":\"");print_hex(config,n);std::printf("\"}");
  }
#ifdef ENABLE_COMPANION
  for(int mode:{0,7,2,1}){
    injected_persona=(HostPersonaMode)mode; usb_descriptor_set_bridge_only_active(true);
    const uint8_t *config=tud_descriptor_configuration_cb(0);const size_t n=config[2]|config[3]<<8;
    std::printf(",{\"persona\":%d,\"interval\":1,\"bridge_only\":true,\"device\":\"",mode);print_hex(tud_descriptor_device_cb(),18);
    std::printf("\",\"configuration\":\"");print_hex(config,n);std::printf("\"}");
  }
#endif
  uint8_t altered[sizeof(desc_hid_report_ds)];std::memcpy(altered,desc_hid_report_ds,sizeof(altered));altered[10]^=1;
  if(host_persona_descriptors_verified((HostPersonaMode)3))return 3;
  if(descriptor_matches_manifest(altered,sizeof(altered),DUALSENSE_HID_REPORT_DESC_LEN,DUALSENSE_HID_REPORT_DESC_FNV1A32))return 4;
  std::printf("],\"unknown_persona_rejected\":true,\"altered_hid_manifest_rejected\":true,\"xusb_logical_declared_capacity\":%zu,\"xusb_padded_test_storage\":%zu,\"xusb_returned_length\":%u,\"xusb_canary_after\":%u}\n",logical_xusb_capacity,sizeof(descriptor_configuration_xusb),descriptor_configuration_xusb_len,descriptor_configuration_xusb[logical_xusb_capacity]);
}
'''


def descriptor_probe() -> dict:
    source = (BRIDGE / "src/usb_descriptors.c").read_text(encoding="utf-8")
    first = source[:source.index("#ifdef ENABLE_COMPANION\n//--------------------------------------------------------------------+\n// BOS")]
    first = re.sub(r'^#include "[^"\n]+"\n', "", first, flags=re.M)
    # Research-only guard byte: original allocation is one byte too short for
    # the builder's result. Preserve builder functions, make the host memory
    # access defined, and report the overwritten logical-capacity canary.
    declaration="descriptor_configuration_xusb[sizeof(descriptor_configuration) + XUSB360_CONFIG_EXTRA_LEN]"
    if first.count(declaration)!=1:raise AssertionError("XUSB declaration drift")
    first=first.replace(declaration,declaration[:-1]+" + 1]")
    arrays = slice_between(source, "uint8_t const desc_hid_report_ds[]", "// Invoked when received GET HID REPORT DESCRIPTOR")
    usbd = (TINY / "src/device/usbd.h").read_text(encoding="utf-8")
    macro = re.search(r"#define TUD_AUDIO_EP_SIZE[^\n]*\\\n[^\n]+", usbd).group()
    harness = WORK / "runtime_descriptors.cpp"
    write(harness, DESCRIPTOR_STUB + "\n#include <initializer_list>\n" + macro + "\n" + first + arrays + DESCRIPTOR_MAIN)
    results = {}
    for profile, flags in [("official_companion", ["-DENABLE_COMPANION"])]:
        result = compile_run("descriptor_"+profile,[harness],["-I"+str(WORK/"stubs"),"-I"+str(BRIDGE/"src"),*flags])
        data=json.loads(result["stdout"])
        for case in data["cases"]:
            parsed=parse_configuration(case["configuration"])
            dev=bytes.fromhex(case["device"])
            case["parsed"] = parsed
            case["identity"]={"vid":int.from_bytes(dev[8:10],"little"),"pid":int.from_bytes(dev[10:12],"little"),"bcdDevice":int.from_bytes(dev[12:14],"little"),"serial_index":dev[16]}
            endpoints=parsed["endpoints"]
            if case["bridge_only"]:
                if parsed["formats"] or any(ep["address"]==1 for ep in endpoints): raise AssertionError("bridge-only audio exposed")
                if case["identity"] != {"vid":0x1209,"pid":0xdb08,"bcdDevice":0x106,"serial_index":3}: raise AssertionError("bridge-only identity")
                continue
            render=[f for f in parsed["formats"] if f["interface"]==1]
            if render != [{"interface":1,"alt":1,"channels":4,"bytes_per_sample":2,"bits":16,"rate":48000}]: raise AssertionError("runtime render contract")
            mic=[f for f in parsed["formats"] if f["interface"]==2][0]
            if mic["channels"] != (2 if case["persona"]==7 else 1): raise AssertionError("persona mic channel count")
            ep1=next(ep for ep in endpoints if ep["address"]==1)
            if ep1 != {"interface":1,"alt":1,"address":1,"attributes":9,"max_packet":392,"interval":1}: raise AssertionError("runtime OUT endpoint")
            ep2=next(ep for ep in endpoints if ep["address"]==0x82)
            if ep2["max_packet"] != (196 if case["persona"]==7 else 96): raise AssertionError("mic packet contract")
            hidin=next(ep for ep in endpoints if ep["address"]==0x84)
            hidout=next(ep for ep in endpoints if ep["address"]==3)
            if hidin["interval"]!=case["interval"] or hidout["interval"]!=(8 if case["persona"]==1 else case["interval"]): raise AssertionError("poll interval mutation")
            expected={0:(0x54c,0xce6,0x155),7:(0x54c,0xdf2,0x101),2:(0x54c,0x9cc,0x104),1:(0x1209,0xdb05,0x157)}[case["persona"]]
            if tuple(case["identity"][k] for k in ("vid","pid","bcdDevice"))!=expected or case["identity"]["serial_index"]!=0: raise AssertionError("persona identity")
        results[profile]={"execution":result,"observations":data,
                          "test_only_modifications":["removed SDK/TinyUSB includes and supplied platform constants/USB device struct", "one extra byte of XUSB test storage initialized as a canary; original builder functions unchanged"],
                          "xusb_original_allocation_safe":data["xusb_returned_length"]<=data["xusb_logical_declared_capacity"],
                          "xusb_canary_overwritten":data["xusb_canary_after"]!=0xa5}
    return results


FIFO_STUB_COMMON = r'''
#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>
#define TU_ATTR_ALWAYS_INLINE
#define TU_LOG(...)
#define CFG_TUD_EDPT_DEDICATED_HWFIFO 0
#define CFG_TUH_EDPT_DEDICATED_HWFIFO 0
static inline uint16_t tu_min16(uint16_t a,uint16_t b){return a<b?a:b;}
'''

PACKET_STUB = r'''
// Boundary stubs: device FIFO is real TinyUSB byte-FIFO; DSP/resampler/speaker
// queue/clock/BT outputs are mocks. This tests read/PCM framing only.
#include <algorithm>
#include <array>
#include <vector>
#include <cstring>
#include <cstdio>
#include <cstdint>
#include "tusb_fifo.h"
#include "usb_audio_render_gain.h"
using std::clamp; using WDL_ResampleSample=float;
#define __not_in_flash_func(x) x
#define INPUT_CHANNELS 4
#define OUTPUT_CHANNELS 2
#define SAMPLE_SIZE 64
#define MAX_HAPTICS_GAIN 5.0f
static std::array<uint8_t,1176> fifo_storage;
static tu_fifo_t usb_fifo{};
static std::vector<std::array<int16_t,4>> observed;
static std::vector<unsigned> reads;
static unsigned producer_notes=0, refill_remaining=0, refill_index=0;
static std::vector<uint8_t> make_frames(int first,int count){std::vector<uint8_t> out;for(int n=first;n<first+count;n++)for(int ch=0;ch<4;ch++){int16_t v=(int16_t)(n+ch*1000);out.push_back((uint16_t)v&255);out.push_back((uint16_t)v>>8);}return out;}
static uint32_t time_us_32(){return 1;}
static uint16_t tud_audio_available(){return tu_fifo_count(&usb_fifo);}
static uint16_t tud_audio_read(void *dst,uint16_t n){auto got=tu_fifo_read_n(&usb_fifo,dst,n);reads.push_back(got);if(refill_remaining){auto chunk=make_frames(refill_index,48);tu_fifo_write_n(&usb_fifo,chunk.data(),(uint16_t)chunk.size());refill_index+=48;refill_remaining--;}return got;}
static void audio_stats_note_usb_read(uint32_t){}
static bool audio_reactive_haptics_config_enabled=false;
static void note_audio_haptics_producer_frame(uint32_t){producer_notes++;}
static uint32_t last_audio_us=1,audio_stream_generation=0;
static int audio_debug_packet_log_budget=0,speaker_silence_preroll_packets_remaining=0;
static bool audio_silence_tail_logged=false;
static uint8_t packetCounter=0,pending_audio_haptics_count=0;
struct FakeQueue {void try_remove(void*){}};static FakeQueue audio_fifo;
static int queue_get_level(FakeQueue*){return 0;}static int opus_debug_level(){return 0;}
static uint8_t clamp_debug_u8(uint32_t n){return n>255?255:(uint8_t)n;}
enum {AudioDebugAudioStart,AudioDebugAudioFifoDrop,AudioDebugAudioFifoAddFail};
template<typename... A>static void audio_debug_log(A...){}
static bool queue_is_full(FakeQueue*){return false;}
template<typename T>static bool queue_try_add(FakeQueue*,T*){return true;}
struct audio_raw_element{float data[1024];uint32_t generation;};
struct FrameSinkResampler{std::vector<float> input;int ResamplePrepare(int n,int channels,float** out){input.resize(n*channels);*out=input.data();return n;}int ResampleOut(float*,int,int,int){return 0;}};
static FrameSinkResampler resampler;
static bool usb_host_mute[2]={false,false};static float volume[2]={0,1};static float usb_host_speaker_gain=1;
static bool should_keep_speaker_route_open(){return false;}
static int audio_buf_pos=0;static float audio_buf[1024];static int8_t audio_haptic_buf[64];
static void process_audio_reactive_haptic_frame_for_resampler(int16_t sl,int16_t sr,int16_t hl,int16_t hr,float& l,float& r){observed.push_back({sl,sr,hl,hr});l=hl/32768.f;r=hr/32768.f;}
static bool append_resampled_haptic_sample(float,float,float){return false;}
static void send_audio_haptics_packet(int8_t*,bool){}
'''

PACKET_MAIN = r'''
static void reset(){tu_fifo_config(&usb_fifo,fifo_storage.data(),(uint16_t)fifo_storage.size(),true);observed.clear();reads.clear();producer_notes=0;refill_remaining=0;refill_index=0;}
static void push(const std::vector<uint8_t>& bytes){tu_fifo_write_n(&usb_fifo,bytes.data(),(uint16_t)bytes.size());}
static void emit(const char *name,bool comma){if(comma)std::printf(",");std::printf("{\"name\":\"%s\",\"reads\":[",name);for(size_t i=0;i<reads.size();i++)std::printf("%s%u",i?",":"",reads[i]);std::printf("],\"remaining_bytes\":%u,\"frames\":[",tu_fifo_count(&usb_fifo));for(size_t i=0;i<observed.size();i++){auto f=observed[i];std::printf("%s[%d,%d,%d,%d]",i?",":"",f[0],f[1],f[2],f[3]);}std::printf("]}");}
int main(){std::printf("{\"cases\":[");
 reset();push(make_frames(0,48));drive_original_loop();emit("384_bytes",false);
 reset();push(make_frames(0,49));drive_original_loop();emit("392_bytes",true);
 reset();for(int n=0;n<3;n++)push(make_frames(n*49,49));drive_original_loop();emit("1176_bytes",true);
 reset();for(int n=0;n<4;n++)push(make_frames(n*49,49));drive_original_loop();emit("four_392_overflow",true);
 reset();push(make_frames(0,48));refill_remaining=4;refill_index=48;drive_original_loop();emit("continuous_refill_max4",true);
 auto single=make_frames(0,1);
 reset();push(std::vector<uint8_t>(single.begin(),single.begin()+7));drive_original_loop();push(std::vector<uint8_t>(single.begin()+7,single.end()));drive_original_loop();emit("partial_7_then_1_reads",true);
 auto two=make_frames(0,2);
 reset();push(std::vector<uint8_t>(two.begin(),two.begin()+9));drive_original_loop();push(std::vector<uint8_t>(two.begin()+9,two.end()));drive_original_loop();emit("partial_9_then_7_reads",true);
 reset();push(std::vector<uint8_t>(single.begin(),single.begin()+3));push(std::vector<uint8_t>(single.begin()+3,single.end()));drive_original_loop();emit("partial_combined_before_read",true);
 reset();for(int n=0;n<10;n++)push(make_frames(n*49,49));drive_original_loop();emit("sustained_overflow_observation",true);
 std::printf("]}\n");}
'''


def packet_probe() -> dict:
    write(WORK/"stubs/common/tusb_common.h",FIFO_STUB_COMMON)
    write(WORK/"stubs/osal/osal.h","#pragma once\n#define OSAL_MUTEX_REQUIRED 0\n")
    source=(BRIDGE/"src/audio.cpp").read_text(encoding="utf-8")
    original=slice_between(source,"static bool __not_in_flash_func(process_usb_audio_packet)()", "static void discard_usb_audio_packets")
    loop_start=source.index("    for (uint8_t i = 0; i < AUDIO_LOOP_MAX_USB_READS; i++)",source.index("void __not_in_flash_func(audio_loop)()"))
    original_loop=source[loop_start:source.index("    (void)try_send_pending_audio_batch();",loop_start)]
    constant=re.search(r"#define AUDIO_LOOP_MAX_USB_READS[^\n]+",source).group()
    harness=WORK/"packet_reader.cpp"
    write(harness,PACKET_STUB+"\n"+constant+"\n"+original+"\nstatic void drive_original_loop(){\n"+original_loop+"}\n"+PACKET_MAIN+'\n#include "'+(TINY/"src/common/tusb_fifo.c").as_posix()+'"\n')
    execution=compile_run("packet_reader",[harness],["-I"+str(WORK/"stubs"),"-I"+str(BRIDGE/"src"),"-I"+str(TINY/"src/common")])
    result=json.loads(execution["stdout"])
    rows={r["name"]:r for r in result["cases"]}
    expected=lambda start,n:[[i,i+1000,i+2000,i+3000] for i in range(start,start+n)]
    checks={
        "normal384_exact": rows["384_bytes"]["frames"]==expected(0,48) and rows["384_bytes"]["reads"]==[384],
        "max392_preserves_last_frame": rows["392_bytes"]["frames"]==expected(0,49) and rows["392_bytes"]["reads"]==[384,8],
        "fifo1176_drains_in4_reads": rows["1176_bytes"]["frames"]==expected(0,147) and rows["1176_bytes"]["reads"]==[384,384,384,24],
        "single_overflow_drops_oldest49_frames": rows["four_392_overflow"]["frames"]==expected(49,147),
        "max4_read_budget_preserves_pending": rows["continuous_refill_max4"]["reads"]==[384]*4 and rows["continuous_refill_max4"]["remaining_bytes"]==384 and rows["continuous_refill_max4"]["frames"]==expected(0,192),
        "partial7plus1_consumed_without_frame": rows["partial_7_then_1_reads"]["frames"]==[] and rows["partial_7_then_1_reads"]["reads"]==[7,1],
        "partial9plus7_loses_second_frame": rows["partial_9_then_7_reads"]["frames"]==expected(0,1) and rows["partial_9_then_7_reads"]["reads"]==[9,7],
        "fragmented_push_combined_before_read_ok": rows["partial_combined_before_read"]["frames"]==expected(0,1),
    }
    if not all(checks.values()):raise AssertionError(checks)
    severe=rows["sustained_overflow_observation"]["frames"]
    result["sustained_overflow_matches_latest_contiguous147"]=severe==expected(490-147,147)
    return {"execution":execution,"checks":checks,"observations":result,
            "limitation":"Original process_usb_audio_packet and max4read loop slice; actual pinned TinyUSB FIFO. DSP/resampler/BT/queue/clock mocked; not USB ISR/DCD/firmware. Partial-byte inputs are adversarial fixtures, not observed Windows traffic."}


def observer_probe() -> dict:
    """Proposed fail-closed observer fixture, deliberately stricter than upstream.

    This is not the real companion parser, a driver, or a claim of atomic device
    snapshots. It never authorizes output because neutral/ownership are unknown.
    """
    def parse(status: bytes, identity: bytes) -> dict:
        for report, rid in ((status,1),(identity,13)):
            if len(report)!=64: raise ValueError("short_or_oversize_report")
            if report[0]!=rid: raise ValueError("wrong_report_id")
            if report[1:5]!=b"DS5B": raise ValueError("bad_magic")
            if report[5:7]!=bytes([1,24]): raise ValueError("unknown_protocol")
        if identity[7]!=2: raise ValueError("unknown_identity_schema")
        if status[7] not in (0,1) or status[12] not in (0,1) or status[63] not in (0,1): raise ValueError("invalid_boolean")
        if status[7]!=1 or not (identity[8]&4): raise ValueError("controller_unavailable_or_snapshot_mismatch")
        if status[8] not in (1,2): raise ValueError("unknown_physical_controller_type")
        if status[48] not in (0,1,2,7): raise ValueError("unknown_persona")
        if status[49]==0 or status[49]&~0x87: raise ValueError("unknown_or_empty_support_mask")
        if not status[49]&(1<<status[48]): raise ValueError("persona_missing_from_support_mask")
        if identity[8]&~0x0f: raise ValueError("unknown_identity_flags")
        if identity[8]&8: raise ValueError("pairing_transition")
        bridge_id=identity[56:64].hex()
        if int(bridge_id,16)==0: raise ValueError("zero_bridge_id")
        address=identity[10:28].split(b"\0",1)[0].decode("ascii")
        if not identity[8]&1 or not re.fullmatch(r"[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}",address) or address=="00:00:00:00:00:00": raise ValueError("unknown_physical_address")
        return {"bridge_id":bridge_id,"address":address.upper(),"persona":status[48],"controller_type":status[8],
                "settings_revision":int.from_bytes(status[17:19],"little"),"uptime_seconds":int.from_bytes(status[21:25],"little"),
                "gain_percent":int.from_bytes(status[13:15],"little"),"haptics_initialized":bool(status[12]),"quiet":bool(status[63]),
                "neutral_state":"unknown","output_authorized":False}

    def bind(first,second,endpoints):
        a=parse(*first);b=parse(*second)
        if any(a[k]!=b[k] for k in ("bridge_id","address","persona","controller_type","settings_revision","gain_percent","quiet")) or b["uptime_seconds"]<a["uptime_seconds"]: raise ValueError("snapshot_changed_invalidate_generation")
        if len(endpoints)!=1 or endpoints[0].get("container") in (None,"", "00000000-0000-0000-0000-000000000000","00000000-0000-0000-ffff-ffffffffffff"): raise ValueError("ambiguous_or_unbound_endpoint")
        if endpoints[0]["bridge_container"]!=endpoints[0]["container"]: raise ValueError("container_mismatch")
        return {**b,"classification":"recognized_diagnostic_only","output_authorized":False}

    s=bytearray(64);d=bytearray(64)
    for p,rid in ((s,1),(d,13)):p[0]=rid;p[1:5]=b"DS5B";p[5:7]=bytes([1,24])
    s[7]=1;s[8]=1;s[12]=1;s[13:15]=(100).to_bytes(2,"little");s[17:19]=(8).to_bytes(2,"little");s[21:25]=(50).to_bytes(4,"little");s[25:28]=bytes([2,0,1]);s[28]=1;s[48]=0;s[49]=0x87
    d[7]=2;d[8]=5;d[10:28]=b"01:23:45:67:89:AB\0";d[56:64]=bytes.fromhex("0102030405060708")
    good=(bytes(s),bytes(d));ep=[{"container":"fixture-container","bridge_container":"fixture-container"}]
    recognized=bind(good,good,ep)
    cases={}
    def bad(name,first=good,second=good,endpoints=ep):
        try:bind(first,second,endpoints)
        except (ValueError,UnicodeDecodeError) as error:cases[name]={"rejected":True,"reason":str(error)}
        else:raise AssertionError("invalid observer fixture accepted: "+name)
    def mutated(which,index,value):
        changed=[bytearray(good[0]),bytearray(good[1])];changed[which][index]=value
        return tuple(bytes(p) for p in changed)
    bad("short_status",first=(good[0][:-1],good[1]))
    bad("short_identity",first=(good[0],good[1][:-1]))
    for name,which,offset,value in [("wrong_id",0,0,2),("bad_magic",1,1,0),("future_major",0,5,2),("future_minor",0,6,25),("legacy_minor",0,6,23),("future_identity_schema",1,7,3),("unknown_persona",0,48,3),("zero_support_mask",0,49,0),("future_support_bit",0,49,0x8f),("unsupported_selected_persona",0,49,0x86),("unknown_physical_type",0,8,3),("disconnected",0,7,0),("identity_disconnected",1,8,1),("pairing",1,8,13),("invalid_boolean",0,12,2)]:bad(name,first=mutated(which,offset,value))
    empty_id=bytearray(d);empty_id[56:64]=bytes(8);bad("zero_board_id",first=(bytes(s),bytes(empty_id)))
    for name,which,offset,value in [("changed_persona",0,48,7),("changed_settings",0,17,9),("changed_board",1,56,2),("changed_physical_address",1,10,ord("2")),("reboot_uptime",0,21,1)]:bad(name,second=mutated(which,offset,value))
    bad("no_endpoint",endpoints=[]);bad("multiple_endpoints",endpoints=ep*2)
    bad("zero_container",endpoints=[{"container":"","bridge_container":""}])
    bad("wrong_container",endpoints=[{"container":"A","bridge_container":"B"}])
    # Bind source field offsets to the pinned functions; no live report fixture.
    protocol=(BRIDGE/"companion/src/shared/protocol.ts").read_text(encoding="utf-8")
    firmware=(BRIDGE/"src/companion.cpp").read_text(encoding="utf-8")
    for token in ("settingsRevision: readU16(report, 17)","uptimeSeconds: readU32(report, 21)","hostPersonaMode(report[48])","const flags = report[8]","report[56 + index]","const address = readAscii(report, 10, 18)"):
        if token not in protocol:raise AssertionError("schema offset drift: "+token)
    if "buffer[6] = 2; // Device identity schema version." not in firmware:raise AssertionError("identity schema drift")
    return {"level":"proposed pure fixture observer, not upstream parser or device reads","valid_result":recognized,"rejected_cases":cases,"rejected_count":len(cases),
            "race_limit":"Repeated matching read snapshots are not atomic and provide no lease; post-read changes remain possible. Always diagnostic-only; product writer requires independently reviewed neutral/owner conditions."}


def integrity() -> dict:
    source_files=["src/usb_descriptors.c","src/tusb_config.h","src/audio.cpp","src/usb_audio_render_gain.h","src/host_bridge.h","src/persona/host_persona.h","src/controller_state.h","src/companion.cpp","companion/src/shared/protocol.ts","tests/firmware/usb_descriptor_migration_test.cpp","LICENSE","NOTICE"]
    result={"bridge":{},"tinyusb":{}}
    for path in source_files:
        expected=run(["git","rev-parse",f"HEAD:{path}"],cwd=BRIDGE).stdout.strip()
        actual=run(["git","hash-object","--path="+path,path],cwd=BRIDGE).stdout.strip()
        if expected!=actual:raise AssertionError("modified Bridge compiler input: "+path)
        result["bridge"][path]={"git_blob":expected,"checkout_sha256":sha(BRIDGE/path)}
    for row in json.loads((TINY/"source-manifest.json").read_text(encoding="utf-8")):
        path=TINY/row["path"]
        original=path.read_bytes().replace(b"\r\n",b"\n")
        blob=hashlib.sha1(f"blob {len(original)}\0".encode()+original).hexdigest()
        if blob!=row["git_blob"]:raise AssertionError("fetched TinyUSB Git blob mismatch: "+row["path"])
        result["tinyusb"][row["path"]]={**row,"checkout_sha256":sha(path),"git_blob_verified_after_lf_normalization":True}
    return result


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    if run(["git","rev-parse","HEAD"],cwd=BRIDGE).stdout.strip()!=COMMIT: raise RuntimeError("wrong Bridge source pin")
    if run(["git","status","--porcelain","--untracked-files=no","--ignore-submodules=untracked"],cwd=BRIDGE).stdout.strip(): raise RuntimeError("dirty Bridge source")
    write(WORK/"stubs/pico/platform/sections.h", "// Host-only section annotation.\n#define __not_in_flash_func(x) x\n")
    for name in ("LICENSE","NOTICE"):
        shutil.copyfile(BRIDGE/name,WORK/("BRIDGE-"+name))
    shutil.copyfile(TINY/"LICENSE",WORK/"TINYUSB-LICENSE")
    before=integrity()
    result={"started_utc":datetime.now(timezone.utc).isoformat(),"bridge_commit":COMMIT,"tinyusb_commit":TINY_COMMIT,
            "level":"host-compiled descriptor builders with explicit XUSB guard-storage instrumentation/platform ABI stubs; original packet reader and TinyUSB FIFO with mocks; proposed observer fixtures; not firmware/USB enumeration",
            "runtime_descriptors":descriptor_probe(),"packet_reader":packet_probe(),"observer_fixture":observer_probe()}
    upstream=BRIDGE/"tests/firmware/usb_descriptor_migration_test.cpp"
    result["upstream_source_migration_test"]=compile_run("upstream_descriptor_migration",[upstream],[f'-DDS5_SOURCE_ROOT="{BRIDGE.as_posix()}"'])
    result["source_integrity_before"]=before
    result["source_integrity_after"]=integrity()
    if before!=result["source_integrity_after"]:raise AssertionError("source changed during execution")
    result["sources_unchanged"]=True
    result["known_unsafe_source_contracts"]=["XUSB configuration builder emits276 bytes into declared275-byte array; host fixture pads+1 and detects logical canary overwrite. This is not a safe production pass."]
    result["non_companion_variant"]={"support":"out of initial scope; no guaranteed management observer", "attempt":"earlier exploratory host execution timed out; not counted as passed; not repeated after official-build guard finding"}
    result["passed"]=True
    result["completed_utc"]=datetime.now(timezone.utc).isoformat()
    result["script_sha256"]=sha(Path(__file__))
    result["compiler_sha256"]=sha(ZIG)
    result["source_sha256"]={str(p.relative_to(ROOT)):sha(p) for p in [BRIDGE/"src/usb_descriptors.c",BRIDGE/"src/tusb_config.h",BRIDGE/"src/audio.cpp",BRIDGE/"src/companion.cpp",BRIDGE/"companion/src/shared/protocol.ts",upstream,TINY/"src/device/usbd.h",TINY/"src/common/tusb_fifo.c",TINY/"src/common/tusb_fifo.h",TINY/"src/class/audio/audio_device.c",TINY/"src/class/audio/audio_device.h"]}
    REPORT.parent.mkdir(parents=True,exist_ok=True)
    REPORT.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"passed":True,"report":str(REPORT),"runtime_cases":{k:len(v["observations"]["cases"]) for k,v in result["runtime_descriptors"].items()}}))


if __name__=="__main__":
    main()
