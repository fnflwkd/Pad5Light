"""Offline Studio waveform -> Bridge PCM16/WDL/int8 boundary investigation.

No backend, capture, audio/HID handle, firmware build, or motor adapter is used.
Project imports occur only after APPDATA/LOCALAPPDATA isolation in main().
Generated Bridge excerpts retain AGPL-3.0 LICENSE/NOTICE; Studio retains its
MPL-2.0/auto-haptics MIT notices and WDL retains its own source notices. This
research adapter is never imported by the product or added to a package.
"""
from __future__ import annotations

import ctypes
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BRIDGE = ROOT / 'work/bridge-research/DS5_Bridge'
WORK = ROOT / 'work/bridge-research/chain-probe'
REPORT = ROOT / 'reports/bridge-feasibility/chain-probe.json'
BRIDGE_COMMIT = 'ba839b5104ffb775a4f20a3f5426be98b387c1a8'
WDL_COMMIT = 'afc0f78dca4a1743a948839ac75f4d7059d739c3'
STUDIO_COMMIT = '76b2e0a762a6b0d73a9d512a68e2282fb29207cb'
ZIG = ROOT / 'work/native_toolchain/zig-windows-x86_64-0.13.0/zig.exe'
LOCAL_FILES = ['audio.py', 'core.py', 'pcm_processing.py', 'studio_runtime.py',
               'studio_analysis.py', 'studio_gain.py', 'native/studio_runtime.cpp',
               'tests/reference/studio/waveform_reference.cpp',
               'tests/reference/studio/audio.cpp.upstream',
               'tests/reference/studio/MPL-2.0.txt', 'tests/reference/studio/LICENSE-MIT.txt',
               'build/native/studio_runtime.dll', 'build/native/studio_runtime.json',
               'build/native/studio_waveform_reference.dll',
               'build/native/studio_waveform_reference.json',
               'scripts/probe_bridge_chain.py',
               'reports/bridge-feasibility/studio-resampler-provenance.json']
EXTERNAL_FILES = ['src/audio.cpp', 'src/audio.h', 'src/debug_config.h',
                  'src/usb_audio_render_gain.h', 'CMakeLists.txt', 'LICENSE', 'NOTICE',
                  'lib/WDL/WDL/resample.cpp', 'lib/WDL/WDL/resample.h',
                  'lib/WDL/WDL/heapbuf.h', 'lib/WDL/WDL/wdltypes.h',
                  'lib/WDL/WDL/denormal.h']


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    return digest(Path(path).read_bytes())


def command(args, **kwargs):
    result = subprocess.run(args, capture_output=True, text=True, **kwargs)
    if result.returncode:
        raise RuntimeError(f'Command failed {result.returncode}: {args}\n{result.stdout}\n{result.stderr}')
    return result


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def exact(actual, expected, label):
    check(actual.dtype == expected.dtype and actual.shape == expected.shape
          and actual.tobytes() == expected.tobytes(), f'{label}: bytes differ')


def inspect_inputs():
    blobs = {}
    for repo, commit in ((BRIDGE, BRIDGE_COMMIT), (BRIDGE / 'lib/WDL', WDL_COMMIT)):
        check(command(['git', 'rev-parse', 'HEAD'], cwd=repo).stdout.strip() == commit,
              'Pinned external revision changed')
        check(not command(['git', 'status', '--porcelain=v1', '--untracked-files=no',
                           '--ignore-submodules=untracked'], cwd=repo).stdout,
              'External tracked source is dirty')
    for relative in EXTERNAL_FILES:
        wdl = relative.startswith('lib/WDL/')
        repo = BRIDGE / 'lib/WDL' if wdl else BRIDGE
        path = relative.removeprefix('lib/WDL/') if wdl else relative
        expected = command(['git', 'rev-parse', 'HEAD:' + path], cwd=repo).stdout.strip()
        actual = command(['git', 'hash-object', '--path=' + path, path], cwd=repo).stdout.strip()
        check(actual == expected, f'External source mismatch: {relative}')
        blobs[relative] = expected
    provenance = json.loads((ROOT / LOCAL_FILES[-1]).read_text(encoding='utf-8'))
    check(provenance['studio_commit'] == STUDIO_COMMIT, 'Studio provenance commit')
    check(next(x['sha'] for x in provenance['lib'] if x['path'] == 'lib/WDL') == WDL_COMMIT,
          'Studio and Bridge WDL gitlinks differ')
    cmake = provenance['cmake_content'].encode()
    blob = hashlib.sha1(b'blob ' + str(len(cmake)).encode() + b'\0' + cmake).hexdigest()
    check(blob == provenance['cmake_git_blob_sha1'], 'Studio CMake Git blob mismatch')
    check('WDL_RESAMPLE_TYPE=float' in provenance['cmake_content'], 'Studio WDL float build missing')
    return {'local_sha256': {p: sha(ROOT / p) for p in LOCAL_FILES},
            'external_checkout_sha256': {p: sha(BRIDGE / p) for p in EXTERNAL_FILES},
            'external_git_blob_sha1': blobs,
            'studio_wdl_gitlink_verified': True, 'studio_cmake_blob_verified': True}


def baseline_check():
    baseline = json.loads((ROOT / 'reports/bridge-feasibility/baseline.json').read_text(encoding='utf-8'))
    differences = []
    for row in baseline['files']:
        path = ROOT / row['path']
        if not path.is_file() or sha(path) != row['archive_sha256']:
            differences.append(row['path'])
    # Only this research session's status/index prose may differ from delivery.
    allowed = {'status.md', 'docs/README.md'}
    unexpected = [p for p in differences if p not in allowed]
    check(not unexpected, f'Unexpected delivered input changes: {unexpected}')
    return {'source_files_checked': len(baseline['files']), 'differences': differences,
            'unexpected_differences': unexpected, 'product_inputs_unchanged': True}


def build_oracle():
    source = (BRIDGE / 'src/audio.cpp').read_text(encoding='utf-8')
    def excerpt(first, after):
        start = source.index(first)
        end = source.index(after, start)
        return source[start:end], {'start_line': source[:start].count('\n') + 1,
                                   'end_line_exclusive': source[:end].count('\n') + 1,
                                   'sha256_normalized_utf8': digest(source[start:end].encode())}
    config, config_info = excerpt('static bool audio_reactive_haptics_config_enabled',
                                  'static volatile bool duplex_requested')
    funcs, funcs_info = excerpt('static float audio_reactive_haptics_filter_coeff()',
                                'static bool append_resampled_haptic_sample')
    feed, feed_info = excerpt('static void process_audio_reactive_haptic_frame_for_resampler(',
                              'static void mix_haptics_overlay')
    constants = '\n'.join(line for line in source.splitlines()
                          if line.startswith('#define AUDIO_REACTIVE_HAPTICS_')
                          or line.startswith('#define MAX_HAPTICS_GAIN'))
    cpp = '''// Research-only extraction, not firmware or product code.
// Original source slices are unchanged; host C ABI stream wrapper is new.
// Bridge ba839b5104ffb775a4f20a3f5426be98b387c1a8, AGPL-3.0 LICENSE/NOTICE nearby.
''' + source[:source.index('#include')] + '''
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include "audio.h"
#include "usb_audio_render_gain.h"
#include "resample.h"
using std::clamp; using std::max;
static bool quiet_mode_enabled = false;
''' + constants + '\n' + config + funcs + feed + r'''
#define API extern "C" __declspec(dllexport)
struct ProbeStream { WDL_Resampler rs; };
static void setup(ProbeStream* p) {
  p->rs.Reset(); p->rs.SetMode(true,0,false); p->rs.SetRates(48000,3000);
  p->rs.SetFeedMode(true); p->rs.Prealloc(2,24,6);
}
API void* probe_new() { auto* p=new ProbeStream; setup(p); return p; }
API void probe_reset(void* p) { setup(static_cast<ProbeStream*>(p)); }
API void probe_delete(void* p) { delete static_cast<ProbeStream*>(p); }
// packed=1 uses the real Bridge rear transform with reactive disabled.
// packed=0 supplies the pre-resample float boundary, as Studio does.
// Caller chooses chunking; latest Bridge uses cap32, Studio uses frames/4.
// These limits are deliberately distinct for tiny-fragment diagnostics.
API int probe_process(void* opaque, const void* input, int frames, int packed,
                      float gain, float* output_float, int8_t* output_i8) {
  if(!opaque || !input || frames<1 || frames>480) return -1;
  auto* p=static_cast<ProbeStream*>(opaque);
  float* in=nullptr; int want=p->rs.ResamplePrepare(frames,2,&in);
  if(want!=frames) return -2;
  if(packed) {
    const int16_t* raw=static_cast<const int16_t*>(input);
    for(int i=0;i<frames;i++) {
      const auto rendered=ds5::usb_audio::apply_host_speaker_gain(
        {raw[i*4],raw[i*4+1],raw[i*4+2],raw[i*4+3]},1.0f);
      process_audio_reactive_haptic_frame_for_resampler(
        rendered.speaker_left,rendered.speaker_right,rendered.haptic_left,
        rendered.haptic_right,in[i*2],in[i*2+1]);
    }
  } else std::memcpy(in,input,frames*2*sizeof(float));
  const int capacity=packed ? 32 : std::min(32,frames/4);
  int got=p->rs.ResampleOut(output_float,frames,capacity,2);
  if(got<0 || got>32) return -3;
  for(int i=0;i<got*2;i++) output_i8[i]=quantize_haptic_sample(output_float[i],gain);
  return got;
}
'''
    WORK.mkdir(parents=True, exist_ok=True)
    cpp_path = WORK / 'chain_oracle.cpp'
    cpp_path.write_text(cpp, encoding='utf-8')
    for name in ('LICENSE', 'NOTICE'):
        shutil.copyfile(BRIDGE / name, WORK / name)
    for name in ('MPL-2.0.txt', 'LICENSE-MIT.txt'):
        shutil.copyfile(ROOT / 'tests/reference/studio' / name, WORK / ('Studio-' + name))
    wdl_notice = (BRIDGE / 'lib/WDL/WDL/resample.cpp').read_text(encoding='utf-8').split('*/', 1)[0] + '*/\n'
    (WORK / 'WDL-NOTICE.txt').write_text(wdl_notice, encoding='utf-8')
    check(command([str(ZIG), 'version']).stdout.strip() == '0.13.0', 'Pinned compiler version')
    dll_path = WORK / 'chain_oracle.dll'
    args = [str(ZIG), 'c++', '-std=c++20', '-O2', '-shared', '-fno-fast-math',
            '-ffp-contract=off', '-DWDL_RESAMPLE_TYPE=float', '-I' + str(BRIDGE / 'src'),
            '-I' + str(BRIDGE / 'lib/WDL/WDL'), str(cpp_path),
            str(BRIDGE / 'lib/WDL/WDL/resample.cpp'), '-o', str(dll_path)]
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(WORK / 'zig-cache'),
               ZIG_LOCAL_CACHE_DIR=str(WORK / 'zig-local-cache'))
    result = command(args, cwd=WORK, env=env)
    return dll_path, {'command': args, 'compiler_sha256': sha(ZIG), 'compile_stderr': result.stderr,
                      'harness_sha256': sha(cpp_path), 'binary_sha256': sha(dll_path),
                      'source_slices': {'config': config_info, 'reactive_and_quantizer': funcs_info,
                                        'reactive_to_resampler': feed_info},
                      'notices': {p.name: sha(p) for p in WORK.iterdir()
                                  if p.name in ('LICENSE', 'NOTICE', 'Studio-MPL-2.0.txt',
                                                'Studio-LICENSE-MIT.txt', 'WDL-NOTICE.txt')}}


class Downstream:
    def __init__(self, dll):
        self.dll = dll
        self.handle = dll.probe_new()
        check(bool(self.handle), 'oracle allocation')

    def reset(self):
        self.dll.probe_reset(self.handle)

    def close(self):
        if self.handle:
            self.dll.probe_delete(self.handle)
            self.handle = None

    def process(self, values, packed, pattern=(48,), gain=1.):
        floats, integers = [], []
        for lo, hi in partitions(len(values), pattern):
            chunk = np.ascontiguousarray(values[lo:hi])
            out_float = np.zeros((32, 2), np.float32)
            out_i8 = np.zeros((32, 2), np.int8)
            n = self.dll.probe_process(self.handle, chunk.ctypes.data, hi-lo, packed, gain,
                                      out_float.ctypes.data, out_i8.ctypes.data)
            check(0 <= n <= 32, f'Bridge oracle processing failed: {n}')
            floats.append(out_float[:n].copy())
            integers.append(out_i8[:n].copy())
        return np.concatenate(floats), np.concatenate(integers)


def partitions(length, pattern):
    offset = 0
    i = 0
    while offset < length:
        n = min(pattern[i % len(pattern)], length-offset)
        yield offset, offset+n
        offset += n
        i += 1


def pack_waveform(waveform):
    if not (isinstance(waveform, np.ndarray) and waveform.dtype == np.float32
            and waveform.ndim == 2 and waveform.shape[1] == 2
            and np.isfinite(waveform).all() and np.all(np.abs(waveform) <= 1)):
        raise ValueError('normalized finite float32 stereo required')
    result = np.zeros((len(waveform), 4), dtype='<i2')
    result[:, 2:] = np.clip(np.rint(waveform * np.float32(32768)), -32768, 32767).astype('<i2')
    return result


def scalar_pack(waveform):
    return b''.join(struct.pack('<hhhh', 0, 0,
                               max(-32768, min(32767, round(float(l)*32768))),
                               max(-32768, min(32767, round(float(r)*32768))))
                    for l, r in waveform)


def scalar_quantize(pcm, gain=1.):
    result = np.empty(pcm.shape, np.int8)
    f = np.float32
    for i, row in enumerate(pcm):
        for ch, sample in enumerate(row):
            scaled = f(f(sample * f(127)) * f(gain))
            result[i, ch] = max(-128, min(127, math.trunc(float(scaled))))
    return result


def delta(actual, expected):
    check(actual.shape == expected.shape, 'metric shape')
    a, e = actual.astype(np.float64), expected.astype(np.float64)
    error = a-e
    mismatch = np.any(actual != expected, axis=1)
    maximum_index = np.unravel_index(int(np.argmax(np.abs(error))), error.shape)
    best_lag, best_mse = 0, float(np.mean(error*error))
    for lag in (1, -1, 2, -2, 3, -3, 4, -4, 8, -8):
        if len(a) <= abs(lag):
            continue
        d = a[lag:]-e[:-lag] if lag > 0 else a[:lag]-e[-lag:]
        mse = float(np.mean(d*d))
        if mse < best_mse:
            best_lag, best_mse = lag, mse
    return {'samples_per_channel': len(a), 'different_sample_values': int(np.count_nonzero(actual != expected)),
            'different_float32_bit_patterns': int(np.count_nonzero(actual.view(np.uint32) != expected.view(np.uint32)))
            if actual.dtype == expected.dtype == np.float32 else None,
            'different_stereo_frames': int(np.count_nonzero(mismatch)),
            'max_abs': float(np.max(np.abs(error))), 'rms': float(np.sqrt(np.mean(error*error))),
            'bias_per_channel': np.mean(error, axis=0).tolist(),
            'max_location_frame_channel': [int(x) for x in maximum_index],
            'actual_at_max': float(a[maximum_index]), 'reference_at_max': float(e[maximum_index]),
            'best_integer_lag_among_0_plus_minus_1_2_3_4_8': best_lag,
            'max_fft_error_magnitude_divided_by_frames': float(np.max(np.abs(np.fft.rfft(error, axis=0)))/len(a))}


def synthetic_pcm(index, length=7680):
    t = np.arange(length, dtype=np.float64)/48000
    x = np.empty((length, 2), np.float64)
    x[:, 0] = .6*np.sin(2*np.pi*(20*t + 3500*t*t))
    x[:, 1] = .4*np.sin(2*np.pi*113*t + .3)
    x[:480] = 0
    x[480] = (1, -1)
    x[481:960, 0] = .8
    x[481:960, 1] = -.8
    x[960:1440, 0] = np.where(np.arange(480) % 2, 1, -1)
    x[960:1440, 1] = 0
    x[1440:1920] = np.random.default_rng(4440+index).uniform(-1, 1, (480, 2))
    x[-960:] = 0
    return np.clip(np.rint(x*32768), -32768, 32767).astype('<i2')


def settings(index, mode, aa):
    return {'cutoff': (20, 80, 167, 197, 400)[index % 5], 'slope': (6, 12, 24)[index % 3],
            'smooth': (0, 30, 100)[index % 3], 'xover': (0, 50, 167, 197)[index % 4],
            'low_gain': 100, 'high_gain': (0, 40, 100)[index % 3],
            'gate': (0, 5, 25, 70)[index % 4], 'intensity': (0, 50, 100, 200)[index % 4],
            'haptics_gain': (1., 1.3, 2.)[index % 3], 'mode': mode,
            'native_level': (0, 35, 100)[index % 3], 'native_filter': bool(index % 2), 'aa_mode': aa}


def dsp_args(s):
    a = {k: s[k] for k in ('cutoff', 'slope', 'smooth', 'xover', 'low_gain', 'high_gain', 'gate')}
    a['enabled'] = s['mode'] > 0
    w = {k: s[k] for k in ('intensity', 'haptics_gain', 'mode', 'native_level',
                          'native_filter', 'cutoff', 'aa_mode')}
    return a, w


def verify_dsp(pcm, native, s, reference):
    a, w = dsp_args(s)
    runtime, synth = StudioRuntime(), StudioWaveform()
    block = runtime.process(pcm, **a)
    waveform = synth.process(block.gated_envelope, native_pcm=native, **w)
    py_analysis, py_gate = StudioAnalysis(), StudioGate()
    aa = dict(a)
    gate = aa.pop('gate')
    expected = py_analysis.process(pcm, **aa)
    gated = py_gate.process(expected[:, 26:28], gate, enabled=a['enabled'])
    exact(block.analysis, expected, 'P2 Python analysis')
    exact(block.gate_trace, gated, 'P2 Python Gate')
    env = np.ascontiguousarray(gated[:, 2:])
    state = np.zeros(7, np.float32)
    output = np.empty_like(pcm)
    config = _WaveformConfig(studio_gain(s['intensity'], s['haptics_gain'], s['mode']),
                             np.float32(s['haptics_gain']), np.float32(s['native_level'])/np.float32(100),
                             _coefficient(s['cutoff']), s['mode'], s['native_filter'], s['aa_mode'])
    reference(state.ctypes.data, ctypes.byref(config), env.ctypes.data,
              native.ctypes.data if native is not None else None, len(pcm), output.ctypes.data)
    exact(waveform, output, 'P3 independent host waveform')
    exact(synth._state, state, 'P3 complete waveform state')
    final_analysis, final_wave = runtime._state.copy(), synth._state.copy()
    runtime.reset(); synth.reset()
    traces, waves = [], []
    for lo, hi in partitions(len(pcm), (1, 17, 48, 239, 240, 480, 777)):
        b = runtime.process(pcm[lo:hi], **a)
        traces.append(b.trace)
        waves.append(synth.process(b.gated_envelope, native_pcm=None if native is None else native[lo:hi], **w))
    exact(np.concatenate(traces), block.trace, 'P2 split stream')
    exact(np.concatenate(waves), waveform, 'P3 split stream')
    exact(runtime._state, final_analysis, 'P2 split final state')
    exact(synth._state, final_wave, 'P3 split final state')
    runtime.reset(); synth.reset()
    b = runtime.process(pcm, **a)
    exact(b.trace, block.trace, 'P2 reset replay')
    exact(synth.process(b.gated_envelope, native_pcm=native, **w), waveform, 'P3 reset replay')
    return waveform


def verify_case(index, mode, aa, native_kind, reference, oracle):
    controls = Controls(bypass=index % 4 == 0, strength=(index % 5)/4,
                        background=index % 3 != 0, transient=index % 2 == 0)
    pcm = synthetic_pcm(index)
    legacy = OutputProcessor()
    processor = None if controls.bypass else Processor()
    chunks = []
    for lo, hi in partitions(len(pcm), (1, 239, 240, 241, 480, 777, 960)):
        source = pcm[lo:hi]
        candidate = source.astype(np.float32)/np.float32(32768)
        if not controls.bypass:
            candidate = suppress_stereo_pcm(candidate, controls, processor)
            candidate = np.clip(np.rint(candidate*32768), -32768, 32767).astype('<i2').astype(np.float32)/np.float32(32768)
        original = np.frombuffer(legacy.process(np.tile(source, (1, 2)).tobytes(), controls), '<i2').reshape(-1, 4)
        expected = original[:, :2].astype(np.float32)/np.float32(32768)
        exact(candidate, expected, 'P1 existing PC suppression/int16')
        chunks.append(candidate)
    p1 = np.concatenate(chunks)
    native = None if native_kind == 'none' else p1.copy()
    if native_kind == 'independent':
        native = np.ascontiguousarray(pcm[::-1].astype(np.float32)/np.float32(32768))
    s = settings(index, mode, aa)
    waveform = verify_dsp(p1, native, s, reference)
    packed = pack_waveform(waveform)
    check(packed.tobytes() == scalar_pack(waveform), 'P4 scalar PCM16/zero front/endian oracle')
    requantized = np.ascontiguousarray(packed[:, 2:].astype(np.float32)/np.float32(32768))
    streams = [Downstream(oracle) for _ in range(4)]
    try:
        raw_f, raw_i8 = streams[0].process(waveform, False)
        bridge_f, bridge_i8 = streams[1].process(packed, True)
        same_f, same_i8 = streams[2].process(requantized, False)
        split_f, split_i8 = streams[3].process(packed, True, (1, 17, 48, 239, 240, 480))
        exact(bridge_f, same_f, 'P5 identical quantized input WDL float')
        exact(bridge_i8, same_i8, 'P5 identical quantized input int8')
        exact(bridge_f, split_f, 'P5 WDL feed partitions')
        exact(bridge_i8, split_i8, 'P5 int8 feed partitions')
        exact(raw_f, np.ascontiguousarray(waveform[::16]), 'P5 independent sample selection float')
        exact(bridge_f, np.ascontiguousarray(requantized[::16]), 'P5 independent sample selection packed')
        exact(raw_i8, scalar_quantize(raw_f), 'P5 independent scalar quantizer float')
        exact(bridge_i8, scalar_quantize(bridge_f), 'P5 independent scalar quantizer packed')
        streams[1].reset()
        reset_f, reset_i8 = streams[1].process(packed, True)
        exact(reset_f, bridge_f, 'P5 WDL reset replay')
        exact(reset_i8, bridge_i8, 'P5 int8 reset replay')
    finally:
        for stream in streams:
            stream.close()
    return {'index': index, 'status': 'passed', 'controls': asdict(controls), 'studio': s,
            'native': native_kind, 'input_frames': len(pcm), 'output_3khz_frames': len(bridge_i8),
            'stage_exact': ['P1 legacy bytes', 'P2 Python trace', 'P3 host reference/state',
                            'P2/P3 split/reset', 'P4 scalar pack', 'P5 same-quantized-input',
                            'P5 independent sample/quantizer', 'P5 split/reset'],
            'input_sha256': digest(pcm.tobytes()), 'p1_sha256': digest(p1.tobytes()),
            'waveform_sha256': digest(waveform.tobytes()), 'packed_sha256': digest(packed.tobytes()),
            'studio_float_int8_sha256': digest(raw_i8.tobytes()), 'bridge_int8_sha256': digest(bridge_i8.tobytes()),
            'added_pcm16_error': delta(requantized, waveform),
            'post_resample_float_error': delta(bridge_f, raw_f),
            'final_int8_difference': delta(bridge_i8, raw_i8),
            'positive_waveform_ones': int(np.count_nonzero(waveform == np.float32(1))),
            'negative_waveform_ones': int(np.count_nonzero(waveform == np.float32(-1))),
            'pcm16_saturation_samples': int(np.count_nonzero(np.rint(waveform*32768) > 32767))}


def edge_cases(oracle):
    values = np.array([-1, -32767/32768, -.5/32768, 0, .5/32768, 1.5/32768,
                       32766.5/32768, 32767/32768, 1], np.float32)
    # Repeat each boundary for 16 frames so every value appears in downstream.
    pcm = np.repeat(np.column_stack((values, values[::-1])), 16, axis=0)
    packed = pack_waveform(pcm)
    check(packed.tobytes() == scalar_pack(pcm), 'tie/extrema scalar pack')
    rows = []
    for gain in (0., 1., 1.3, 5.):
        s1, s2 = Downstream(oracle), Downstream(oracle)
        try:
            a, ai = s1.process(pcm, False, gain=gain)
            b, bi = s2.process(packed, True, gain=gain)
        finally:
            s1.close(); s2.close()
        exact(ai, scalar_quantize(a, gain), 'extreme scalar quantizer')
        exact(bi, scalar_quantize(b, gain), 'packed extreme scalar quantizer')
        rows.append({'bridge_gain': gain, 'raw_float_int8': ai.tolist(), 'pcm16_int8': bi.tolist(),
                     'difference': delta(bi, ai)})
    invalid = [np.array([[np.nan, 0]], np.float32), np.array([[np.inf, 0]], np.float32),
               np.array([[-np.inf, 0]], np.float32), np.array([[1.001, 0]], np.float32),
               np.array([[-1.001, 0]], np.float32), np.zeros((1, 2), np.float64),
               np.zeros((1, 4), np.float32), np.zeros(2, np.float32)]
    rejected = 0
    for value in invalid:
        try:
            pack_waveform(value)
        except ValueError:
            rejected += 1
    check(rejected == len(invalid), 'invalid input accepted by test packing policy')
    bad = packed.copy()
    bad[:, 2:] = bad[:, 2:][:, ::-1]
    check(bad.tobytes() != scalar_pack(pcm), 'channel-swap error injection not detected')
    bad = packed.copy(); bad[0, 0] = 1
    check(bad.tobytes() != scalar_pack(pcm), 'speaker-spill error injection not detected')
    bad = packed.copy(); bad[0, 2] += 1
    check(bad.tobytes() != scalar_pack(pcm), 'one-LSB error injection not detected')
    return {'normalized_values': values.tolist(), 'packed_frame_every_16': packed[::16].tolist(),
            'gain_cases': rows, 'invalid_inputs_rejected': rejected,
            'negative_controls_detected': ['swapped haptic channels', 'nonzero speaker channel', 'one PCM16 LSB']}


def caller_capacity_cases(oracle):
    """Different caller output caps; this is not a TinyUSB packet simulator."""
    samples = np.arange(96, dtype=np.float32)/np.float32(128)
    waveform = np.ascontiguousarray(np.column_stack((samples, -samples)))
    # Keep this PCM16-grid capacity fixture bit-identical before/after packing.
    # The main waveform delta separately records signed-zero bit differences.
    waveform[waveform == 0] = np.float32(0)
    packed = pack_waveform(waveform)
    rows = []
    for pattern in ((48,), (1,), (2,), (3,), (1, 2, 3), (3, 1, 4)):
        studio, bridge = Downstream(oracle), Downstream(oracle)
        try:
            sf, si = studio.process(waveform, False, pattern)
            bf, bi = bridge.process(packed, True, pattern)
            tail = np.zeros((48, 2), np.float32)
            stf, sti = studio.process(tail, False)
            btf, bti = bridge.process(pack_waveform(tail), True)
            exact(np.concatenate((sf, stf)), np.concatenate((bf, btf)),
                  'Tiny-fragment buffered sequence after capacity recovery')
            exact(np.concatenate((si, sti)), np.concatenate((bi, bti)),
                  'Tiny-fragment int8 after capacity recovery')
            if max(pattern) <= 3:
                check(len(sf) == 0 and len(bf) == 6, 'Small-fragment caller capacity distinction')
            rows.append({'feed_partition': list(pattern), 'input_frames': len(waveform),
                         'studio_float_frames_before_tail': len(sf),
                         'latest_bridge_frames_before_tail': len(bf),
                         'studio_frames_after_48_zero_input': len(stf),
                         'bridge_frames_after_48_zero_input': len(btf),
                         'sequence_exact_after_capacity_recovery': True})
        finally:
            studio.close(); bridge.close()
    return {'studio_caller': 'audio.cpp.upstream:646 output cap=nframes/4; native int division',
            'latest_bridge_caller': 'src/audio.cpp:1962 cap=SAMPLE_SIZE/OUTPUT_CHANNELS=32',
            'rows': rows,
            'meaning': 'Host WDL/caller-cap observation; does not establish arbitrary USB fragmentation or delivery timing.'}


def load_studio_reference():
    manifests = {}
    for name, source in (('studio_runtime', 'native/studio_runtime.cpp'),
                         ('studio_waveform_reference', 'tests/reference/studio/waveform_reference.cpp')):
        dll = ROOT / f'build/native/{name}.dll'
        record = json.loads(dll.with_suffix('.json').read_text(encoding='utf-8'))
        check(record['source_sha256'] == sha(ROOT / source) and record['binary_sha256'] == sha(dll)
              and record['zig'] == '0.13.0', f'Stale existing Studio build: {name}')
        manifests[name] = record
    reference_dll = ctypes.CDLL(str(ROOT / 'build/native/studio_waveform_reference.dll'))
    ref = reference_dll.waveform_reference
    ref.argtypes = [ctypes.c_void_p, ctypes.POINTER(_WaveformConfig), ctypes.c_void_p,
                    ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    ref.restype = None
    return ref, manifests


def run_probe(isolation):
    # These are deliberately after temporary per-process profile isolation.
    global np, Controls, Processor, OutputProcessor, suppress_stereo_pcm
    global StudioAnalysis, StudioGate, _coefficient, studio_gain
    global StudioRuntime, StudioWaveform, _WaveformConfig
    import numpy as np
    sys.path.insert(0, str(ROOT))
    from audio import OutputProcessor
    from core import Controls, Processor
    from pcm_processing import suppress_stereo_pcm
    from studio_analysis import StudioAnalysis, StudioGate, _coefficient
    from studio_gain import studio_gain
    from studio_runtime import StudioRuntime, StudioWaveform, _WaveformConfig
    start = time.perf_counter()
    inputs = inspect_inputs()
    baseline = baseline_check()
    reference, manifests = load_studio_reference()
    oracle_path, oracle_build = build_oracle()
    oracle = ctypes.CDLL(str(oracle_path))
    oracle.probe_new.restype = ctypes.c_void_p
    oracle.probe_new.argtypes = []
    for name in ('probe_reset', 'probe_delete'):
        getattr(oracle, name).argtypes = [ctypes.c_void_p]
        getattr(oracle, name).restype = None
    oracle.probe_process.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_float, ctypes.c_void_p, ctypes.c_void_p]
    oracle.probe_process.restype = ctypes.c_int
    cases = []
    for mode in (0, 1, 2):
        for aa in (1, 2, 3):
            for native in ('none', 'duplicate_pc', 'independent'):
                index = len(cases)
                cases.append(verify_case(index, mode, aa, native, reference, oracle))
        print(f'Completed Studio mode {mode}: {len(cases)} cases', flush=True)
    boundaries = edge_cases(oracle)
    capacities = caller_capacity_cases(oracle)
    check(inspect_inputs() == inputs, 'Inputs changed during probe')
    check('xinput_pipeline' not in sys.modules, 'XInput motor pipeline imported')
    baseline_after = baseline_check()
    final_deltas = [c['final_int8_difference'] for c in cases]
    result = {'passed': True, 'completed_utc': datetime.now(timezone.utc).isoformat(),
              'elapsed_seconds': time.perf_counter()-start,
              'level': 'synthetic PC chain + host compiled source excerpts/WDL; no device or firmware execution',
              'bridge_commit': BRIDGE_COMMIT, 'studio_commit': STUDIO_COMMIT, 'wdl_commit': WDL_COMMIT,
              'python': sys.version, 'numpy': np.__version__, 'assertions_enabled': True,
              'profile_isolation_before_project_imports': isolation,
              'source_integrity_before_and_after': inputs, 'baseline_before': baseline,
              'baseline_after': baseline_after, 'existing_studio_builds': manifests, 'oracle_build': oracle_build,
              'cases': cases, 'edge_cases': boundaries, 'caller_capacity_cases': capacities,
              'summary': {'cases': len(cases), 'input_frames': sum(c['input_frames'] for c in cases),
                          'output_3khz_frames': sum(c['output_3khz_frames'] for c in cases),
                          'same_quantized_input_exact': True, 'split_and_reset_exact': True,
                          'original_float_vs_added_pcm16_exact': all(d['different_sample_values'] == 0 for d in final_deltas),
                          'different_final_sample_values': sum(d['different_sample_values'] for d in final_deltas),
                          'max_final_code_abs_difference': max(d['max_abs'] for d in final_deltas),
                          'max_added_pcm16_abs_error': max(c['added_pcm16_error']['max_abs'] for c in cases)},
              'interpretation': {'numerical_transport_implementation_blocker': False,
                                 'claim_of_original_float_bit_exactness': 'Do not make this claim; explicit delta metrics apply only to these fixtures.',
                                 'remaining_product_gate': 'Neutral state readback, writer/rumble ownership, stop contract and hardware validation are separate.',
                                 'no_tolerance_used': True},
              'limits': ['P0 starts from supplied mixed/resampled stereo PCM, not actual capture',
                         'PC packet boundaries are held equal; no PC suppression partition-invariance claim',
                         'Same host sinf/tanhf, canonical coefficients; not Pico libm/FP equivalence',
                         'Reactive disabled is injected fixture state, not observed device configuration',
                         'WDL feed partitions tested here are not USB callback/queue scheduling',
                         'No USB endpoint, BT queue/scheduler, speaker codec, rumble/trigger or physical stop',
                         'No game-rumble input or XInput motor conversion',
                         'Nearest ties-even PCM16 packing is a proposed adapter policy, not an implemented backend']}
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(result['summary'], indent=2), flush=True)
    print(REPORT)


def main():
    if not __debug__ or sys.flags.optimize:
        raise RuntimeError('Validation requires normal Python execution; -O/-OO forbidden')
    WORK.mkdir(parents=True, exist_ok=True)
    old = {key: os.environ.get(key) for key in ('APPDATA', 'LOCALAPPDATA')}
    with tempfile.TemporaryDirectory(prefix='profile-', dir=WORK) as temporary:
        isolation = {}
        for key in ('APPDATA', 'LOCALAPPDATA'):
            path = Path(temporary) / key
            path.mkdir()
            os.environ[key] = str(path)
            isolation[key] = str(path)
        try:
            run_probe(isolation)
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


if __name__ == '__main__':
    main()
