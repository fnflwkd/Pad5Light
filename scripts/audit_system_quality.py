"""Focused product-quality comparisons; no capture, device or timing benchmark.

Reuse the completed Studio oracle and archived numeric evidence. Evaluate the
current default/profile mapping, actual PC pipeline wiring and information lost
by the chosen motor policy, separately from controller mechanics.
"""
from __future__ import annotations

import argparse
import ctypes
from dataclasses import asdict, replace
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DSP_FILES = ('core.py', 'pcm_processing.py', 'studio_analysis.py', 'studio_gain.py',
             'studio_runtime.py', 'native/studio_runtime.cpp', 'studio_pipeline.py',
             'bridge_pipeline.py', 'xinput_pipeline.py')
PROFILE_MAP = dict(mode='auto_haptics_enable', cutoff='auto_haptics_lowpass_hz',
                   slope='auto_haptics_slope', smooth='auto_haptics_smooth',
                   xover='ah_xover_hz', low_gain='ah_low_gain', high_gain='ah_high_gain',
                   gate='auto_haptics_gate', intensity='auto_haptics_gain',
                   haptics_gain='haptics_gain', native_level='mix_native_level',
                   native_filter='mix_native_filter', aa_mode='haptics_aa')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run_probes():
    import numpy as np
    from audio import OutputProcessor, original_namespace
    from bridge_pipeline import BridgePipeline
    from core import Controls
    from input_resampler import StreamingStereoResampler
    from studio_pipeline import StudioSettings
    from studio_runtime import _WaveformConfig, runtime_library_path
    from xinput_pipeline import HapticsPipeline, MotorAdapter, MotorSettings
    from scripts.verify_xinput_chain import check_build_manifest, verify_case

    checked = DSP_FILES + ('audio.py', 'input_resampler.py', 'vendor/ds5audio_original.py',
                          'studio-presets/Audio-Haptics.profile.json',
                          'scripts/audit_system_quality.py')
    before = {path:sha(ROOT / path) for path in checked}
    profile = json.loads((ROOT / 'studio-presets/Audio-Haptics.profile.json').read_text(encoding='utf-8'))['settings']
    studio = StudioSettings()
    defaults = asdict(studio)
    for key, source in PROFILE_MAP.items():
        # The supplied profile serializes the native binary32 H value; its
        # decimal JSON spelling need not equal Python's binary64 spelling.
        equal = (np.float32(defaults[key]).tobytes() == np.float32(profile[source]).tobytes()
                 if key == 'haptics_gain' else defaults[key] == profile[source])
        require(equal, 'Product default/profile mismatch: ' + key)

    # Independent Python analysis/Gate and original host waveform expressions;
    # no broad coefficient/DSP survey is repeated for this current-default case.
    reference_path = ROOT / 'build/native/studio_waveform_reference.dll'
    runtime_build = check_build_manifest(runtime_library_path(), ROOT / 'native/studio_runtime.cpp')
    reference_build = check_build_manifest(reference_path, ROOT / 'tests/reference/studio/waveform_reference.cpp')
    library = ctypes.CDLL(str(reference_path))
    reference = library.waveform_reference
    pointer = ctypes.POINTER(ctypes.c_float)
    reference.argtypes = [pointer, ctypes.POINTER(_WaveformConfig), pointer, pointer,
                         ctypes.c_size_t, pointer]
    reference.restype = None
    current_default_oracle = verify_case(100, Controls(), studio, MotorSettings(), reference)
    require(current_default_oracle['status'] == 'passed', 'Current default oracle mismatch')

    t = np.arange(480 * 6, dtype=np.float64) / 48000
    source = np.column_stack((.4 * np.sin(2 * np.pi * 45 * t),
                              .3 * np.sin(2 * np.pi * 120 * t)))
    source[480:960] += .15 * np.random.default_rng(291).normal(size=(480, 2))
    source[960:1440, 1] = 0
    source[1920:] = 0
    pcm = np.clip(np.rint(source * 32768), -32768, 32767).astype('<i2')
    cases = []
    for mode in (0, 1, 2):
        for bypass in (False, True):
            controls, settings = Controls(bypass=bypass), replace(studio, mode=mode)
            legacy, bridge, xinput = OutputProcessor(), BridgePipeline(controls, settings), HapticsPipeline(controls, settings)
            observations = {}
            for name, pipeline in (('bridge', bridge.processing), ('xinput', xinput.processing)):
                process = pipeline.process
                def record(*args, _name=name, _process=process, **kwargs):
                    block = _process(*args, **kwargs)
                    observations[_name] = block
                    return block
                pipeline.process = record
            calls = {name:0 for name in ('bridge_analysis', 'bridge_waveform', 'xinput_analysis', 'xinput_waveform')}
            for output, pipeline in (('bridge', bridge.processing), ('xinput', xinput.processing)):
                for stage in ('analysis', 'waveform'):
                    component = getattr(pipeline, stage)
                    process, key = component.process, output + '_' + stage
                    def count(*args, _process=process, _key=key, **kwargs):
                        calls[_key] += 1
                        return _process(*args, **kwargs)
                    component.process = count
            packed, max_quantization_error = [], 0.
            for offset in range(0, len(pcm), 480):
                packet = pcm[offset:offset + 480]
                expected = np.frombuffer(legacy.process(np.tile(packet, (1, 2)).tobytes(), controls), '<i2').reshape(-1, 4)[:, :2]
                bridge_packet = bridge.process(packet)
                xinput.process(packet)
                left, right = observations['bridge'], observations['xinput']
                require(np.array_equal(left.pcm, expected.astype(np.float32) / np.float32(32768)), 'DS5 PC PCM differs')
                require(np.array_equal(left.pcm.view(np.uint32), right.pcm.view(np.uint32)), 'PC paths differ')
                require(np.array_equal(left.analysis.trace.view(np.uint32), right.analysis.trace.view(np.uint32)), 'Studio analysis paths differ')
                require(np.array_equal(left.waveform.view(np.uint32), right.waveform.view(np.uint32)), 'Studio waveform paths differ')
                wire = np.frombuffer(bridge_packet.data, '<i2').reshape(-1, 4)
                require(not np.any(wire[:, :2]), 'Bridge front speaker channels are not silent')
                max_quantization_error = max(max_quantization_error,
                    float(np.max(np.abs(wire[:, 2:].astype(np.float32) / np.float32(32768) - left.waveform))))
                packed.append(bridge_packet.data)
            require(all(value == 6 for value in calls.values()), 'Studio DSP executed other than once per packet')
            require(max_quantization_error <= 1 / 32768, 'Unexpected Bridge PCM16 packing error')
            cases.append(dict(mode=mode, pc_bypass=bypass, frames=len(pcm), exact_shared_stages=True,
                              calls=calls, packed_sha256=hashlib.sha256(b''.join(packed)).hexdigest(),
                              added_pcm16_max_abs_error=max_quantization_error))

    # Information reduction is observable before any physical motor exists.
    ramp = np.linspace(.1, .8, 960, dtype=np.float32)
    directed = np.column_stack((ramp, np.zeros_like(ramp)))
    def motors(wave):return MotorAdapter().process(np.ascontiguousarray(wave))
    directed_values = motors(directed)
    require(directed_values == motors(directed[:, ::-1]), 'Default policy unexpectedly distinguishes stereo direction')
    require(directed_values == motors(-directed), 'Default policy unexpectedly preserves polarity')
    constant = np.full((960, 2), .5, np.float32)
    alternating = constant.copy();alternating[::2] *= -1
    require(motors(constant) == motors(alternating), 'Equal sample energy must have equal motor result')
    response = MotorAdapter().process(np.ones((960, 2), np.float32))
    expected_low = .75 * math.sqrt(-math.expm1(-1))
    require(abs(response[0] - expected_low) < 1e-12 and response[1] == response[0] * .5,
            '20 ms energy recurrence or motor balance changed')
    whole = MotorAdapter().process(directed)
    split = MotorAdapter();split.process(directed[:480]);split_last = split.process(directed[480:])
    require(whole == split_last, 'Energy state does not preserve sample partitioning')

    resample = original_namespace()['resample_stereo']
    resample_cases = []
    for rate in (32000, 44100, 48000, 96000):
        raw = pcm[:480].tobytes()
        legacy = resample(raw, rate, 48000)
        streaming = StreamingStereoResampler()
        converted = streaming(raw, rate, 48000)
        first_frames = len(converted) // 4
        counts = [first_frames] + [len(streaming(raw, rate, 48000)) // 4 for _ in range(999)]
        ideal = 480 * 48000 / rate
        if rate == 48000:require(converted == pcm[:480].tobytes(), '48 kHz resampler should be byte identity')
        error_ms = (sum(counts) - ideal * 1000) / 48
        require(abs(error_ms) < 1000 / rate, 'Streaming duration error exceeds one retained input frame')
        resample_cases.append(dict(source_rate=rate, input_frames=480, output_frames=first_frames,
                                    ideal_output_frames=ideal,
                                    corrected_output_frames_per_1000_packets=sum(counts),
                                    corrected_packet_lengths=sorted(set(counts)),
                                    retained_boundary_duration_ms=error_ms,
                                    legacy_packet_rounding_error_per_1000_packets_ms=(len(legacy) // 4 - ideal) * 1000 / 48,
                                    packet_rounding_drift_fixed=True))

    evidence = []
    for relative, field in (('reports/bridge-implementation/numeric-latest.json', 'source_sha256'),
                            ('reports/xinput-build/chain-latest.json', 'source_sha256'),
                            ('reports/studio-coefficients/latest.json', 'hashes')):
        path = ROOT / relative
        document = json.loads(path.read_text(encoding='utf-8'))
        hashes = document[field]
        checked_dsp = {p:sha(ROOT / p) == hashes[p] for p in DSP_FILES if p in hashes}
        require(all(checked_dsp.values()), 'Previously verified DSP changed: ' + relative)
        evidence.append(dict(path=relative, sha256=sha(path), checked_dsp=checked_dsp,
                             original_passed=document.get('passed', document.get('status') == 'passed'),
                             summary=document.get('summary'),
                             note='Reused prior evidence; no broad numerical survey repeated'))
    require(before == {path:sha(ROOT / path) for path in checked}, 'DSP sources changed during focused audit')
    return dict(passed=True, completed_utc=datetime.now(timezone.utc).isoformat(),
                scope='Synthetic/offline current product wiring and information reduction; no device or timing benchmark',
                source_sha256=before, sources_unchanged_during_run=True,
                profile_default_exact_after_float32=True, studio_defaults=defaults,
                motor_defaults=asdict(MotorSettings()),
                current_default_oracle=current_default_oracle,
                runtime_build=runtime_build, reference_build=reference_build,
                stage_parity_cases=cases,
                motor_information_loss=dict(stereo_swap_same=True, polarity_flip_same=True,
                    same_energy_different_spectrum_same=True, strength_response_after_20_ms=response,
                    single_strength_two_fixed_gains=True, expected_default_low=expected_low,
                    partition_final_state_exact=True,
                    note='Intended current software policy, independent of ERM physical limitations'),
                shared_input_resampler=resample_cases, reused_evidence=evidence,
                limits=['Actual Studio device RAM settings were not read',
                        'Host oracle coefficients/libm do not certify Pico floating-point equivalence',
                        'No Windows mixer/APO, USB/BT timing/drop/queue or physical-output validation',
                        '48-to-3 kHz/int8/BT remain excluded from XInput motor-energy calculation',
                        'Reported quantization differences are fixture observations, not perceptual tolerances'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, default=ROOT / 'reports/system-quality/dsp-quality.json')
    args = parser.parse_args()
    if not __debug__ or sys.flags.optimize:
        raise RuntimeError('Validation requires unoptimized Python')
    work = ROOT / 'work/system-quality'
    work.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory(prefix='profile-', dir=work) as directory:
        for name in ('APPDATA', 'LOCALAPPDATA'):
            folder = Path(directory) / name;folder.mkdir()
            os.environ[name] = str(folder)
        result = run_probes()
        result['profile_isolation_before_imports'] = True
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps(dict(passed=result['passed'], stage_cases=len(result['stage_parity_cases']),
                          default_oracle=result['current_default_oracle']['status'],
                          report=str(args.report)), ensure_ascii=False))


if __name__ == '__main__':
    main()
