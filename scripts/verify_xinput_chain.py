"""Offline wiring proof from PC PCM to motor strengths; never opens a device.

Legacy OutputProcessor checks the int16 boundary. Independent Python analysis
and the original host waveform excerpt check the DSP. A scalar energy recurrence
checks the final motor mapping without calling the production MotorAdapter.
"""
import ctypes
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audio import OutputProcessor
from core import Controls
from studio_analysis import StudioAnalysis, StudioGate, _coefficient
from studio_gain import studio_gain
from studio_runtime import _WaveformConfig, runtime_library_path
from xinput_pipeline import HapticsPipeline, StudioSettings, MotorSettings


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_build_manifest(binary, source):
    manifest = json.loads(binary.with_suffix('.json').read_text(encoding='utf-8'))
    if (manifest['binary_sha256'] != file_hash(binary)
            or manifest['source_sha256'] != file_hash(source)
            or manifest['zig'] != '0.13.0'):
        raise RuntimeError(f'Rebuild stale native artifact: {binary}')
    return manifest


def check_bits(actual, expected, stage):
    if actual.dtype != np.float32 or expected.dtype != np.float32:
        raise AssertionError(f'{stage}: expected float32')
    if actual.shape != expected.shape or not np.array_equal(actual.view(np.uint32), expected.view(np.uint32)):
        raise AssertionError(f'{stage}: float32 bits differ')


def scalar_motors(waveform, settings, memory):
    # Scalar recurrence independently evaluates the selected one-pole energy
    # policy. Keep pending filter state, not a scipy lfilter result or state copy.
    alpha = -math.expm1(-1 / (48 * settings.energy_ms))
    decay = 1 - alpha
    energy = 0.0
    for left, right in waveform:
        left, right = float(left), float(right)
        energy = alpha * ((left * left + right * right) / 2) + memory
        memory = decay * energy
    strength = min(1.0, math.sqrt(max(0.0, energy))) ** settings.curve
    base = strength * settings.master
    return (min(1.0, base * settings.low_gain),
            min(1.0, base * settings.high_gain)), memory


def fixtures():
    for index in range(12):
        controls = Controls(bypass=index % 4 == 0, strength=(index % 5) / 4,
                            background=index % 3 != 0, transient=index % 2 == 0)
        studio = StudioSettings(
            mode=index % 3, cutoff=(20, 60, 167, 197, 281, 400)[index % 6],
            slope=(6, 12, 24)[index % 3], smooth=(index * 13) % 101,
            xover=(0, 30, 50, 167, 197, 200)[index % 6],
            low_gain=(index * 17) % 101, high_gain=100 - (index * 11) % 101,
            gate=(0, 5, 25, 70)[index % 4], intensity=(index * 37) % 201,
            haptics_gain=1 + (index % 5) / 4, native_level=(0, 35, 100)[index % 3],
            native_filter=index % 2 == 0, aa_mode=(index // 3) % 3 + 1)
        motors = MotorSettings(master=(.25, .75, 1.)[index % 3],
                               low_gain=(.5, 1., 2.)[index % 3],
                               high_gain=(1., .5, .25)[index % 3],
                               curve=(.5, 1., 2.)[index % 3],
                               energy_ms=(5., 20., 100.)[index % 3])
        yield index, controls, studio, motors


def verify_case(index, controls, studio, motors, reference):
    pipeline = HapticsPipeline(controls, studio, motors)
    legacy, analysis, gate = OutputProcessor(), StudioAnalysis(), StudioGate()
    observed = {}
    actual_analysis, actual_waveform = pipeline.analysis.process, pipeline.waveform.process

    def observe_analysis(pcm, *args, **kwargs):
        observed['pcm'] = pcm.copy()
        block = actual_analysis(pcm, *args, **kwargs)
        observed['analysis'], observed['gate'] = block.analysis.copy(), block.gate_trace.copy()
        return block

    def observe_waveform(envelopes, *args, **kwargs):
        observed['envelopes'] = envelopes.copy()
        observed['native_pcm'] = kwargs['native_pcm'].copy()
        waveform = actual_waveform(envelopes, *args, **kwargs)
        observed['waveform'] = waveform.copy()
        return waveform

    pipeline.analysis.process, pipeline.waveform.process = observe_analysis, observe_waveform
    wave_state = np.zeros(7, np.float32)
    pointer = ctypes.POINTER(ctypes.c_float)
    memory, max_motor_error = 0.0, 0.0
    rng = np.random.default_rng(16001 + index)
    frames_seen = 0
    for packet, frames in enumerate((1, 239, 240, 241, 480, 777, 960)):
        pcm = rng.integers(-32768, 32768, (frames, 2), dtype=np.int16)
        if packet == 0:
            pcm[:] = (-32768, 32767)
        elif packet == 3:
            pcm[frames // 2:] = 0
        elif packet == 4:
            pcm[:, 1] = -(pcm[:, 0].astype(np.int32)).clip(-32767, 32767).astype(np.int16)
        elif packet == 6:
            pcm[:] = 0
        original = pcm.copy()
        values, peak = pipeline.process(pcm)
        if not np.array_equal(original, pcm):
            raise AssertionError('pipeline modified caller PCM')
        legacy_pcm = np.frombuffer(legacy.process(np.tile(pcm, (1, 2)).tobytes(), controls),
                                   '<i2').reshape(-1, 4)[:, :2]
        expected_pcm = legacy_pcm.astype(np.float32) / np.float32(32768)
        check_bits(observed['pcm'], expected_pcm, 'legacy PC/int16 boundary')
        check_bits(observed['native_pcm'], expected_pcm, 'native duplicate PCM routing')
        if peak != float(np.max(np.abs(expected_pcm))):
            raise AssertionError('PC meter used a different signal')
        expected_analysis = analysis.process(
            expected_pcm, studio.cutoff, studio.slope, studio.smooth, studio.mode > 0,
            xover=studio.xover, low_gain=studio.low_gain, high_gain=studio.high_gain)
        expected_gate = gate.process(expected_analysis[:, 26:28], studio.gate, enabled=studio.mode > 0)
        check_bits(observed['analysis'], expected_analysis, 'analysis trace')
        check_bits(observed['gate'], expected_gate, 'Gate trace')
        envelope = np.ascontiguousarray(expected_gate[:, 2:])
        check_bits(observed['envelopes'], envelope, 'gated envelope routing')
        config = _WaveformConfig(studio_gain(studio.intensity, studio.haptics_gain, studio.mode),
                                 np.float32(studio.haptics_gain),
                                 np.float32(studio.native_level) / np.float32(100),
                                 _coefficient(studio.cutoff), studio.mode,
                                 studio.native_filter, studio.aa_mode)
        waveform = np.empty_like(expected_pcm)
        reference(wave_state.ctypes.data_as(pointer), ctypes.byref(config),
                  envelope.ctypes.data_as(pointer), expected_pcm.ctypes.data_as(pointer),
                  frames, waveform.ctypes.data_as(pointer))
        check_bits(observed['waveform'], waveform, 'host waveform')
        check_bits(pipeline.waveform._state, wave_state, 'host waveform state')
        expected_motors, memory = scalar_motors(waveform, motors, memory)
        error = max(abs(x - y) for x, y in zip(values, expected_motors))
        max_motor_error = max(max_motor_error, error)
        # Float64 independent evaluation may differ in final rounding. This is
        # a narrow arithmetic comparison, not a perceptual/calibration tolerance.
        np.testing.assert_allclose(values, expected_motors, rtol=1e-13, atol=1e-15,
                                   err_msg='independent scalar motor mapping')
        if not all(0 <= value <= 1 for value in values):
            raise AssertionError('unbounded motor strength')
        frames_seen += frames
    return dict(index=index, status='passed', packets=7, frames=frames_seen,
                controls=asdict(controls), studio=asdict(studio), motors=asdict(motors),
                float32_dsp_bits='exact', motor_max_abs_error=max_motor_error)


def main():
    if not __debug__ or sys.flags.optimize:
        raise RuntimeError('Run validation without -O/-OO')
    reference_path = ROOT / 'build/native/studio_waveform_reference.dll'
    if not reference_path.is_file():
        raise RuntimeError('Build reference first: python scripts/build_studio_runtime.py --with-reference')
    runtime_manifest = check_build_manifest(runtime_library_path(), ROOT / 'native/studio_runtime.cpp')
    reference_manifest = check_build_manifest(reference_path, ROOT / 'tests/reference/studio/waveform_reference.cpp')
    library = ctypes.CDLL(str(reference_path))
    reference = library.waveform_reference
    pointer = ctypes.POINTER(ctypes.c_float)
    reference.argtypes = [pointer, ctypes.POINTER(_WaveformConfig), pointer, pointer,
                          ctypes.c_size_t, pointer]
    reference.restype = None
    paths = ['audio.py', 'core.py', 'pcm_processing.py', 'xinput_pipeline.py', 'studio_pipeline.py',
             'studio_runtime.py', 'studio_analysis.py', 'studio_gain.py',
             'native/studio_runtime.cpp', 'tests/reference/studio/waveform_reference.cpp',
             'scripts/verify_xinput_chain.py']
    fingerprints = {name: file_hash(ROOT / name) for name in paths}
    start, cases = time.perf_counter(), []
    for index, controls, studio, motors in fixtures():
        try:
            case = verify_case(index, controls, studio, motors, reference)
        except Exception as exc:
            case = dict(index=index, status='failed', error=f'{type(exc).__name__}: {exc}')
        cases.append(case)
    unchanged = fingerprints == {name: file_hash(ROOT / name) for name in paths}
    passed = unchanged and all(case['status'] == 'passed' for case in cases)
    result = dict(utc=datetime.now(timezone.utc).isoformat(), status='passed' if passed else 'failed',
                  platform=platform.platform(), python=sys.version, numpy=np.__version__,
                  elapsed_seconds=time.perf_counter() - start,
                  scope='offline pipeline only; no capture/device/firmware/perceptual validation',
                  sources_unchanged_during_run=unchanged, source_sha256=fingerprints,
                  runtime_dll_sha256=file_hash(runtime_library_path()),
                  reference_dll_sha256=file_hash(reference_path),
                  runtime_build=runtime_manifest, reference_build=reference_manifest, cases=cases)
    folder = ROOT / 'reports/xinput-build'
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = folder / f'chain-{stamp}.json'
    data = json.dumps(result, indent=2) + '\n'
    path.write_text(data, encoding='utf-8')
    (folder / 'chain-latest.json').write_text(data, encoding='utf-8')
    print(json.dumps(dict(status=result['status'], cases=len(cases),
                         packets=sum(case.get('packets', 0) for case in cases),
                         frames=sum(case.get('frames', 0) for case in cases),
                         max_motor_error=max((case.get('motor_max_abs_error', 0) for case in cases)),
                         elapsed_seconds=result['elapsed_seconds']), indent=2))
    for case in cases:
        if case['status'] != 'passed':
            print(case)
    print(path)
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
