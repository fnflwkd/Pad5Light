"""Verify the candidate Bridge product against immutable independent oracles.

No capture, endpoint, controller, firmware or GUI is opened. Project imports
occur after profile isolation. Historical research evidence is read-only; its
source-excerpt builder writes only into this candidate's separate work folder.
"""
from __future__ import annotations

import argparse
import ctypes
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import traceback
import types
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'work/bridge-implementation/numeric'
OUT = ROOT / 'reports/bridge-implementation'
PRODUCT_FILES = ['studio_pipeline.py', 'bridge_pipeline.py', 'xinput_pipeline.py',
                 'pcm_processing.py', 'core.py', 'audio.py', 'studio_analysis.py',
                 'studio_gain.py', 'studio_runtime.py', 'native/studio_runtime.cpp',
                 'scripts/verify_bridge_pipeline.py', 'scripts/verify_xinput_chain.py']
PACKETS = (1, 239, 240, 241, 480, 777, 960)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check(value, message):
    if not value:
        raise AssertionError(message)


def immutable_research():
    ready = json.loads((ROOT / 'reports/bridge-feasibility/implementation-readiness.json').read_text(encoding='utf-8'))
    files = {k: v for k, v in ready['reviewed_file_sha256'].items() if k.startswith('scripts/')}
    files.update({'reports/bridge-feasibility/' + k: v for k, v in ready['evidence_sha256'].items()})
    actual = {p: sha(ROOT / p) for p in files}
    check(actual == files, 'Immutable research script/report fingerprint changed')
    return actual


def coefficient_diagnostic(path):
    """Link a separately executed audit; never treat raw-host error as tolerance."""
    if not path.is_file():
        return {'available': False, 'reason': 'Run the separate coefficient audit; candidate exact comparisons use canonical coefficients.'}
    report = json.loads(path.read_text(encoding='utf-8'))
    check(all(sha(ROOT / p) == expected for p, expected in report['hashes'].items()),
          'Separate coefficient audit source fingerprints stale')
    mismatches = report['coefficient_mismatches']
    check(report['passed'] and report['matched_coefficients_exact']
          and report['canonical_coefficients_checked'] == 381
          and report['raw_host_exact'] is False
          and [row['hz'] for row in mismatches] == [167, 197, 281, 298, 318, 371]
          and all(row['abs_error'] == 2 ** -24 for row in mismatches),
          'Known raw-host coefficient signature changed; investigate rather than widen tolerance')
    return {'available': True, 'path': str(path), 'sha256': sha(path),
            'completed_utc': report['completed_utc'], 'separate_execution': True,
            'raw_host_exact': report['raw_host_exact'], 'matched_coefficients_exact': True,
            'canonical_coefficients_checked': report['canonical_coefficients_checked'],
            'cases': report['cases'], 'frames': report['frames'], 'coefficient_mismatches': mismatches,
            'weighted_envelope_maxima': {k: report['maxima'][k] for k in ('use_env_l', 'use_env_r')},
            'observation_is_not_acceptance_tolerance': True}


def load_archived_xinput():
    """Execute the exact pre-extraction product module from the delivered ZIP."""
    baseline = json.loads((ROOT / 'reports/bridge-feasibility/baseline.json').read_text(encoding='utf-8'))
    record = baseline['artifacts']['corresponding_source']
    path = Path(record['path'])
    check(sha(path) == record['sha256'], 'Original source archive changed')
    with zipfile.ZipFile(path) as archive:
        names = [p for p in archive.namelist() if p == 'xinput_pipeline.py' or p.endswith('/xinput_pipeline.py')]
        check(len(names) == 1, 'Ambiguous archived XInput module')
        source = archive.read(names[0])
    expected = next(row['archive_sha256'] for row in baseline['files'] if row['path'] == 'xinput_pipeline.py')
    check(hashlib.sha256(source).hexdigest() == expected, 'Original XInput source fingerprint')
    module = types.ModuleType('_bridge_archived_xinput_pipeline')
    module.__file__ = str(path) + '!' + names[0]
    sys.modules[module.__name__] = module
    exec(compile(source, module.__file__, 'exec'), module.__dict__)
    return module, {'archive': str(path), 'archive_sha256': record['sha256'],
                    'member': names[0], 'module_sha256': expected}


def processor_state(actual, expected):
    for name in ('bg', 'mean', 'dev', 'previous', 'gain'):
        probe.exact(getattr(actual, name), getattr(expected, name), 'PC state ' + name)
    for a, b in zip(actual.zi, expected.zi):
        probe.exact(a, b, 'PC filter state')
    for name in ('pure_gain', 'until', 'age', 'last_mode', '_size'):
        check(getattr(actual, name) == getattr(expected, name), 'PC scalar state ' + name)


def multiband_pcm(index, length=7680):
    t = np.arange(length, dtype=np.float64) / 48000
    left = .35 * np.sin(2 * np.pi * 35 * t) + .3 * np.sin(2 * np.pi * 180 * t) + .2 * np.sin(2 * np.pi * 2000 * t)
    right = .25 * np.sin(2 * np.pi * 75 * t) - .4 * np.sin(2 * np.pi * 360 * t)
    x = np.column_stack((left, right))
    x[:480] = 0
    x[480:960, 1] = 0
    x[960:1440, 0] = 0
    x[1440:1920, 1] = -x[1440:1920, 0]
    x[1920:2400] *= 8  # Explicit clipped multiband saturation.
    x[-960:] = 0
    return np.clip(np.rint(x * 32768), -32768, 32767).astype('<i2')


def observe_processing(pipeline):
    observed = []
    original = pipeline.processing.process

    def record(*args, **kwargs):
        block = original(*args, **kwargs)
        observed.append(block)
        return block

    pipeline.processing.process = record
    return observed


def verify_case(index, mode, aa, variant, reference, oracle, archived, historical):
    controls = Controls(bypass=index % 4 == 0, strength=(index % 5) / 4,
                        background=index % 3 != 0, transient=index % 2 == 0)
    s = probe.settings(index, mode, aa)
    if variant == 'multiband_boundaries':
        s.update(cutoff=400 if index % 2 else 20, xover=200 if index % 2 else 30,
                 smooth=100 if index % 2 else 0, gate=100 if index % 2 else 0,
                 low_gain=0 if index % 2 else 100, high_gain=100 if index % 2 else 0,
                 intensity=200 if index % 2 else 0)
    studio = StudioSettings(**s)
    pcm = probe.synthetic_pcm(index) if variant == 'research_fixture' else multiband_pcm(index)
    bridge = BridgePipeline(controls, studio)
    observed = observe_processing(bridge)
    current_xinput = HapticsPipeline(controls, studio)
    old_xinput = archived.HapticsPipeline(controls, archived.StudioSettings(**s))
    legacy, py_analysis, py_gate = OutputProcessor(), StudioAnalysis(), StudioGate()
    state = np.zeros(7, np.float32)
    config = _WaveformConfig(studio_gain(s['intensity'], s['haptics_gain'], s['mode']),
                             np.float32(s['haptics_gain']), np.float32(s['native_level']) / np.float32(100),
                             _coefficient(s['cutoff']), s['mode'], s['native_filter'], s['aa_mode'])
    p1, traces, waves, packets = [], [], [], []
    for lo, hi in probe.partitions(len(pcm), PACKETS):
        source = pcm[lo:hi]
        before = source.tobytes()
        packet = bridge.process(source)
        block = observed[-1]
        old_values, old_peak = old_xinput.process(source)
        values, peak = current_xinput.process(source)
        check(values == old_values and peak == old_peak, 'Exact archived XInput output regression')
        probe.exact(current_xinput.motors.memory, old_xinput.motors.memory, 'XInput motor memory')
        expected = np.frombuffer(legacy.process(np.tile(source, (1, 2)).tobytes(), controls), '<i2').reshape(-1, 4)[:, :2]
        expected = np.ascontiguousarray(expected.astype(np.float32) / np.float32(32768))
        probe.exact(block.pcm, expected, 'P1 legacy suppression/PCM16 boundary')
        check(block.peak == packet.peak == peak == float(np.max(np.abs(expected))), 'Peak contract')
        if not controls.bypass:
            processor_state(bridge.processing.processor, legacy.processor)
            processor_state(current_xinput.processor, old_xinput.processor)
        expected_trace = py_analysis.process(expected, s['cutoff'], s['slope'], s['smooth'], s['mode'] > 0,
                                            xover=s['xover'], low_gain=s['low_gain'], high_gain=s['high_gain'])
        expected_gate = py_gate.process(expected_trace[:, 26:28], s['gate'], enabled=s['mode'] > 0)
        probe.exact(block.analysis.trace, np.column_stack((expected_trace, expected_gate)), 'P2 independent 33-column trace')
        expected_state = np.concatenate((py_analysis.poles.ravel(), py_analysis.envelope,
                                         py_analysis.split_poles.ravel(), py_analysis.band_envelopes.ravel(),
                                         np.array([py_analysis.xo_a], np.float32), py_gate.gain))
        probe.exact(bridge.processing.analysis._state, expected_state, 'P2 independent complete state')
        expected_wave = np.empty_like(expected)
        envelope = np.ascontiguousarray(expected_gate[:, 2:])
        reference(state.ctypes.data, ctypes.byref(config), envelope.ctypes.data,
                  expected.ctypes.data, len(source), expected_wave.ctypes.data)
        probe.exact(block.waveform, expected_wave, 'P3 independent Studio host waveform')
        probe.exact(bridge.processing.waveform._state, state, 'P3 independent complete state')
        probe.exact(current_xinput.analysis._state, bridge.processing.analysis._state, 'Shared XInput analysis state')
        probe.exact(current_xinput.waveform._state, state, 'Shared XInput waveform state')
        check(packet.data == probe.scalar_pack(expected_wave), 'P4 scalar pack/endian/front0/rearLR')
        check((packet.frames, packet.rate, packet.channels, packet.sample_format) == (len(source), 48000, 4, '<i2'), 'Bridge packet metadata')
        check(len(packet.data) == 8 * len(source) and source.tobytes() == before, 'Packet length/caller PCM ownership')
        p1.append(block.pcm); traces.append(block.analysis.trace); waves.append(block.waveform); packets.append(packet.data)
    p1, trace, waveform = np.concatenate(p1), np.concatenate(traces), np.concatenate(waves)
    packed_bytes = b''.join(packets)
    packed = np.frombuffer(packed_bytes, '<i2').reshape(-1, 4)
    # Arbitrary repartition only AFTER the existing packet-dependent PC stage.
    fixed_pcm = np.rint(p1 * np.float32(32768)).astype('<i2')
    downstream = StudioPipeline(Controls(bypass=True), studio)
    split_trace, split_wave = [], []
    for lo, hi in probe.partitions(len(fixed_pcm), (1, 17, 48, 239, 240, 480, 777)):
        block = downstream.process(fixed_pcm[lo:hi])
        split_trace.append(block.analysis.trace); split_wave.append(block.waveform)
    probe.exact(np.concatenate(split_trace), trace, 'P2 post-PC split trace')
    probe.exact(np.concatenate(split_wave), waveform, 'P3 post-PC split waveform')
    probe.exact(downstream.analysis._state, bridge.processing.analysis._state, 'P2 split complete state')
    probe.exact(downstream.waveform._state, state, 'P3 split complete state')
    fresh = BridgePipeline(controls, studio)
    replay = b''.join(fresh.process(pcm[lo:hi]).data for lo, hi in probe.partitions(len(pcm), PACKETS))
    check(replay == packed_bytes, 'New-session replay resets PC/analysis/waveform states')
    requantized = np.ascontiguousarray(packed[:, 2:].astype(np.float32) / np.float32(32768))
    streams = [probe.Downstream(oracle) for _ in range(4)]
    try:
        raw_f, raw_i8 = streams[0].process(waveform, False)
        bridge_f, bridge_i8 = streams[1].process(packed, True)
        same_f, same_i8 = streams[2].process(requantized, False)
        split_f, split_i8 = streams[3].process(packed, True, (1, 17, 48, 239, 240, 480))
        probe.exact(bridge_f, same_f, 'P5 same-PCM16 actual Bridge/WDL float')
        probe.exact(bridge_i8, same_i8, 'P5 same-PCM16 actual Bridge/WDL int8')
        probe.exact(bridge_f, split_f, 'P5 WDL partition float')
        probe.exact(bridge_i8, split_i8, 'P5 WDL partition int8')
        probe.exact(bridge_f, np.ascontiguousarray(requantized[::16]), 'P5 independent sample selection')
        probe.exact(bridge_i8, probe.scalar_quantize(bridge_f), 'P5 independent scalar quantizer')
        streams[1].reset()
        reset_f, reset_i8 = streams[1].process(packed, True)
        probe.exact(reset_f, bridge_f, 'P5 reset replay float')
        probe.exact(reset_i8, bridge_i8, 'P5 reset replay int8')
    finally:
        for stream in streams:
            stream.close()
    hashes = {'input_sha256': probe.digest(pcm.tobytes()), 'p1_sha256': probe.digest(p1.tobytes()),
              'waveform_sha256': probe.digest(waveform.tobytes()), 'packed_sha256': probe.digest(packed_bytes),
              'studio_float_int8_sha256': probe.digest(raw_i8.tobytes()), 'bridge_int8_sha256': probe.digest(bridge_i8.tobytes())}
    matches_historical = variant == 'research_fixture' and index % 3 == 1
    if matches_historical:
        old = historical['cases'][index]
        check(old['native'] == 'duplicate_pc' and all(old[k] == v for k, v in hashes.items()), 'Original comparable research fixture exact hashes')
    return {'index': index, 'variant': variant, 'passed': True, 'controls': asdict(controls), 'studio': s,
            'input_frames': len(pcm), 'output_3khz_frames': len(bridge_i8), **hashes,
            'exact_archived_xinput_outputs_and_motor_state': True, 'exact_independent_dsp_and_state': True,
            'post_pc_split_and_new_session_exact': True, 'same_pcm16_downstream_exact': True,
            'comparable_historical_fixture_exact': True if matches_historical else None,
            'added_pcm16_error': probe.delta(requantized, waveform),
            'post_resample_float_error': probe.delta(bridge_f, raw_f),
            'final_int8_difference': probe.delta(bridge_i8, raw_i8)}


def packing_boundaries(oracle):
    values = np.array([-2, -1, -32767 / 32768, -1.5 / 32768, -.5 / 32768, -0., 0.,
                       .5 / 32768, 1.5 / 32768, 32766.5 / 32768, 32767 / 32768, 1, 2], np.float32)
    wave = np.repeat(np.column_stack((values, values[::-1])), 16, axis=0)
    data = pack_bridge_pcm(wave)
    check(data == probe.scalar_pack(wave), 'Pure product pack: ties-even, signed extremes, saturation')
    packed = np.frombuffer(data, '<i2').reshape(-1, 4)
    check(np.count_nonzero(packed[:, :2]) == 0, 'Pure pack front zero')
    # Bridge gain is solely the firmware oracle's downstream parameter.
    rows = []
    for gain in (0., 1., 1.3, 5.):
        stream = probe.Downstream(oracle)
        try:
            floats, integers = stream.process(packed, True, gain=gain)
            probe.exact(integers, probe.scalar_quantize(floats, gain), 'Firmware gain/int8 boundary')
            rows.append({'firmware_gain': gain, 'int8': integers.tolist()})
        finally:
            stream.close()
    return {'passed': True, 'values': values.tolist(), 'packed_every_16': packed[::16].tolist(),
            'firmware_gain_only_cases': rows, 'product_resampling': False}


def settings_transitions(reference, archived):
    """Serialized settings changes retain frozen/re-enabled analysis state."""
    controls = Controls()
    bridge = BridgePipeline(controls)
    observed = observe_processing(bridge)
    current, original = HapticsPipeline(controls), archived.HapticsPipeline(controls)
    legacy, analysis, gate = OutputProcessor(), StudioAnalysis(), StudioGate()
    wave_state = np.zeros(7, np.float32)
    pcm = multiband_pcm(0)
    snapshots = [
        dict(mode=1, cutoff=167, xover=197, gate=25, native_level=100),
        dict(mode=1, cutoff=197, xover=0, gate=0, native_level=0, aa_mode=1),
        dict(mode=0, cutoff=281, xover=167, gate=100, haptics_gain=2., aa_mode=3),
        dict(mode=2, cutoff=298, xover=197, gate=70, intensity=200, smooth=100),
        dict(mode=1, cutoff=318, xover=0, gate=0, native_filter=False, native_level=100),
        dict(mode=2, cutoff=371, xover=167, gate=100, intensity=0),
        dict(mode=1, cutoff=20, xover=30, gate=0, low_gain=0, high_gain=100, aa_mode=3),
        dict(mode=1, cutoff=400, xover=200, gate=100, low_gain=100, high_gain=0, smooth=0),
    ]
    rows = []
    for i, settings in enumerate(snapshots):
        studio = StudioSettings(**settings)
        bridge.processing.studio = current.studio = studio
        original.studio = archived.StudioSettings(**asdict(studio))
        source = pcm[i * 960:(i + 1) * 960]
        packet = bridge.process(source)
        block = observed[-1]
        check(current.process(source) == original.process(source), 'Changed-settings exact archived XInput result')
        expected = np.frombuffer(legacy.process(np.tile(source, (1, 2)).tobytes(), controls), '<i2').reshape(-1, 4)[:, :2]
        expected = np.ascontiguousarray(expected.astype(np.float32) / np.float32(32768))
        probe.exact(block.pcm, expected, 'Changed-settings PC PCM')
        a, _ = probe.dsp_args(asdict(studio))
        threshold = a.pop('gate')
        expected_trace = analysis.process(expected, **a)
        expected_gate = gate.process(expected_trace[:, 26:28], threshold, enabled=studio.mode > 0)
        probe.exact(block.analysis.trace, np.column_stack((expected_trace, expected_gate)), 'Changed-settings 33-column trace')
        expected_state = np.concatenate((analysis.poles.ravel(), analysis.envelope,
                                         analysis.split_poles.ravel(), analysis.band_envelopes.ravel(),
                                         np.array([analysis.xo_a], np.float32), gate.gain))
        probe.exact(bridge.processing.analysis._state, expected_state, 'Changed-settings complete analysis state')
        config = _WaveformConfig(studio_gain(studio.intensity, studio.haptics_gain, studio.mode),
                                 np.float32(studio.haptics_gain), np.float32(studio.native_level) / np.float32(100),
                                 _coefficient(studio.cutoff), studio.mode, studio.native_filter, studio.aa_mode)
        envelope = np.ascontiguousarray(expected_gate[:, 2:])
        expected_wave = np.empty_like(expected)
        reference(wave_state.ctypes.data, ctypes.byref(config), envelope.ctypes.data, expected.ctypes.data,
                  len(source), expected_wave.ctypes.data)
        probe.exact(block.waveform, expected_wave, 'Changed-settings independent waveform')
        probe.exact(bridge.processing.waveform._state, wave_state, 'Changed-settings waveform state')
        check(packet.data == probe.scalar_pack(expected_wave), 'Changed-settings packing')
        rows.append({'settings': asdict(studio), 'pcm_sha256': probe.digest(source.tobytes()),
                     'packed_sha256': probe.digest(packet.data), 'passed': True})
    return {'passed': True, 'frames': len(pcm), 'snapshots': rows,
            'scope': 'Serialized settings snapshots; no GUI/live configuration writer is introduced'}


def run(isolation, coefficient_report):
    global np, probe, Controls, StudioSettings, BridgePipeline, StudioPipeline, HapticsPipeline
    global pack_bridge_pcm, OutputProcessor, StudioAnalysis, StudioGate, _WaveformConfig, studio_gain, _coefficient
    import numpy as np
    sys.path.insert(0, str(ROOT))
    from scripts import probe_bridge_chain as probe
    from bridge_pipeline import BridgePipeline, pack_bridge_pcm
    from studio_pipeline import StudioPipeline, StudioSettings
    from xinput_pipeline import HapticsPipeline
    from core import Controls
    from audio import OutputProcessor
    from studio_analysis import StudioAnalysis, StudioGate, _coefficient
    from studio_gain import studio_gain
    from studio_runtime import _WaveformConfig
    # Reuse the unchanged research oracle definitions, not its baseline gate or
    # main(). All build products go into the candidate folder.
    probe.np, probe._WaveformConfig, probe.WORK = np, _WaveformConfig, WORK / 'oracle'
    start = time.perf_counter()
    research = immutable_research()
    coefficients = coefficient_diagnostic(coefficient_report)
    inputs = probe.inspect_inputs()
    fingerprints = {p: sha(ROOT / p) for p in PRODUCT_FILES}
    archived, archive_record = load_archived_xinput()
    reference, manifests = probe.load_studio_reference()
    compiler_before = sha(probe.ZIG)
    oracle_path, build = probe.build_oracle()
    check(sha(probe.ZIG) == compiler_before, 'Compiler changed during build')
    oracle = ctypes.CDLL(str(oracle_path))
    oracle.probe_new.restype = ctypes.c_void_p
    oracle.probe_new.argtypes = []
    for name in ('probe_reset', 'probe_delete'):
        getattr(oracle, name).argtypes = [ctypes.c_void_p]
        getattr(oracle, name).restype = None
    oracle.probe_process.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_float, ctypes.c_void_p, ctypes.c_void_p]
    oracle.probe_process.restype = ctypes.c_int
    historical = json.loads((ROOT / 'reports/bridge-feasibility/chain-probe.json').read_text(encoding='utf-8'))
    cases = []
    for mode in (0, 1, 2):
        for aa in (1, 2, 3):
            for variant in ('research_fixture',) * 3:
                cases.append(verify_case(len(cases), mode, aa, variant, reference, oracle, archived, historical))
        print(f'Completed product mode {mode}: {len(cases)} exact cases', flush=True)
    for mode in (0, 1, 2):
        for aa in (1, 2, 3):
            cases.append(verify_case(len(cases), mode, aa, 'multiband_boundaries', reference, oracle, archived, historical))
    boundaries = packing_boundaries(oracle)
    transitions = settings_transitions(reference, archived)
    capacities = probe.caller_capacity_cases(oracle)
    check(probe.inspect_inputs() == inputs, 'Pinned source/oracle inputs changed during run')
    check({p: sha(ROOT / p) for p in PRODUCT_FILES} == fingerprints, 'Product changed during run')
    check(immutable_research() == research, 'Historical research changed during run')
    deltas = [c['final_int8_difference'] for c in cases]
    summary = {'cases': len(cases), 'input_frames': sum(c['input_frames'] for c in cases),
               'output_3khz_frames': sum(c['output_3khz_frames'] for c in cases),
               'all_exact_dsp_state_packing_and_archived_motors': True,
               'comparable_historical_cases_exact': sum(c['comparable_historical_fixture_exact'] is True for c in cases),
               'same_pcm16_downstream_exact': True,
               'original_float_vs_added_pcm16_exact': all(d['different_sample_values'] == 0 for d in deltas),
               'different_final_sample_values': sum(d['different_sample_values'] for d in deltas),
               'max_final_code_abs_difference': max(d['max_abs'] for d in deltas),
               'max_added_pcm16_abs_error': max(c['added_pcm16_error']['max_abs'] for c in cases),
               'transition_snapshots': len(transitions['snapshots']), 'transition_frames': transitions['frames'],
               'total_input_frames_including_transitions': sum(c['input_frames'] for c in cases) + transitions['frames'],
               'historical_delta_comparability': 'Historical 389 uses 27 cases with none/duplicate/independent native sources. Product cases always use filtered-PC native PCM and add 9 multiband cases; their aggregate delta is not the same dataset. All 9 genuinely comparable duplicate-PC cases match exact input/output hashes.'}
    return {'passed': True, 'completed_utc': datetime.now(timezone.utc).isoformat(),
            'elapsed_seconds': time.perf_counter() - start, 'scope': 'candidate product/offline host oracles only',
            'bridge_commit': probe.BRIDGE_COMMIT, 'studio_commit': probe.STUDIO_COMMIT,
            'wdl_commit': probe.WDL_COMMIT, 'python': sys.version, 'numpy': np.__version__,
            'profile_isolation_before_imports': isolation, 'source_sha256': fingerprints,
            'historical_evidence_unchanged': research, 'candidate_is_original_product': False,
            'original_xinput_module': archive_record, 'oracle_inputs_before_and_after': inputs,
            'existing_studio_manifests': manifests, 'bridge_oracle_build': build,
            'cases': cases, 'packing_boundaries': boundaries, 'settings_transitions': transitions,
            'caller_capacity_cases': capacities,
            'summary': summary, 'new_error_tolerance_added': False,
            'separate_coefficient_diagnostic': coefficients,
            'raw_host_coefficient_policy': 'Canonical coefficient exactness is separate from known raw host expf differences; see fresh coefficient audit. No raw-host numerical tolerance is applied here.',
            'limits': ['No physical capture, USB/BT, queue timing, firmware build or controller validation',
                       'Native PCM is filtered source PCM, not acquired game rumble',
                       'PC packet/240-frame boundaries unchanged; arbitrary split proof begins after that stage',
                       'Bridge reactive disabled and neutral gain are injected oracle conditions, not device observations',
                       'Same host sinf/tanhf and canonical coefficients do not prove Pico libm equivalence',
                       'Original-float extra PCM16 differences are fixture observations, never acceptance tolerances',
                       'WDL reset in an oracle does not prove firmware flush or physical stop']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--coefficient-report', type=Path, default=OUT / 'coefficients/latest.json',
                        help='Separately executed coefficient audit to fingerprint; full QA supplies its same-run report')
    args = parser.parse_args()
    if not __debug__ or sys.flags.optimize:
        raise RuntimeError('Validation must run without -O/-OO')
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    old = {key: os.environ.get(key) for key in ('APPDATA', 'LOCALAPPDATA')}
    with tempfile.TemporaryDirectory(prefix='profile-', dir=WORK) as temporary:
        isolation = {}
        for key in old:
            path = Path(temporary) / key
            path.mkdir()
            os.environ[key] = str(path)
            isolation[key] = str(path)
        try:
            result = run(isolation, args.coefficient_report)
        except Exception as exc:
            result = {'passed': False, 'completed_utc': datetime.now(timezone.utc).isoformat(),
                      'error': f'{type(exc).__name__}: {exc}', 'traceback': traceback.format_exc(),
                      'source_sha256': {p: sha(ROOT / p) for p in PRODUCT_FILES if (ROOT / p).is_file()},
                      'profile_isolation_before_imports': isolation}
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = OUT / f'numeric-{stamp}.json'
    data = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    path.write_text(data, encoding='utf-8')
    (OUT / 'numeric-latest.json').write_text(data, encoding='utf-8')
    print(json.dumps(result.get('summary', result), ensure_ascii=False, indent=2), flush=True)
    print(path, flush=True)
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
