"""Offline timing and bounded-stream stability of the Bridge capture engine.

Only synthetic CapturePacket producers and OfflineBridgeTransport are used.
Audio duration and elapsed wall time are reported separately. Timing excludes
Windows capture/render, USB/BT and actuators; it is not a real-time guarantee.
Project imports happen only after APPDATA/LOCALAPPDATA isolation.
"""
from __future__ import annotations

import argparse
from collections import Counter
import ctypes
from ctypes import wintypes
from dataclasses import asdict
from datetime import datetime, timezone
import gc
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import sys
import tempfile
import time
import traceback
import tracemalloc
import weakref

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/bridge-capture'
RATE = 48000
SEED = 20261201
SOURCES = ('bridge_capture_engine.py', 'bridge_output.py', 'bridge_pipeline.py',
           'studio_pipeline.py', 'studio_runtime.py', 'native/studio_runtime.cpp',
           'pcm_processing.py', 'core.py', 'xinput_capture.py', 'channel_mix.py',
           'audio.py', 'vendor/ds5audio_original.py', 'process_audio.py',
           'scripts/bridge_simulation.py', 'scripts/benchmark_bridge_capture.py',
           'build/native/studio_runtime.dll', 'build/native/studio_runtime.json')


def check(value, label):
    if not value:
        raise AssertionError(label)


def fingerprints():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def runtime_build():
    manifest = json.loads((ROOT / 'build/native/studio_runtime.json').read_text(encoding='utf-8'))
    check(manifest['source_sha256'] == hashlib.sha256((ROOT / 'native/studio_runtime.cpp').read_bytes()).hexdigest(),
          'Native runtime source/manifest mismatch')
    path = ROOT / 'build/native/studio_runtime.dll'
    check(manifest['binary_sha256'] == hashlib.sha256(path.read_bytes()).hexdigest(),
          'Native runtime DLL/manifest mismatch')
    check(manifest['zig'] == '0.13.0'
          and '-fno-fast-math' in manifest['command'] and '-ffp-contract=off' in manifest['command'],
          'Unexpected Studio runtime build contract')
    library = ctypes.CDLL(str(path))
    library.studio_runtime_abi.argtypes = []
    library.studio_runtime_abi.restype = ctypes.c_uint32
    check(library.studio_runtime_abi() == 1, 'Unexpected Studio runtime ABI')
    compiler = Path(manifest['command'][0])
    return {'manifest': manifest, 'abi': 1, 'compiler_sha256': hashlib.sha256(compiler.read_bytes()).hexdigest(),
            'compile_environment': 'Compile flags are recorded in the existing verified manifest; no new native build performed.'}


def memory_usage():
    """Current process RSS/private bytes from Windows PSAPI, with no dependency."""
    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ('PeakWorkingSetSize', 'WorkingSetSize',
                'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
                'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage', 'PrivateUsage')]
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    psapi = ctypes.WinDLL('psapi', use_last_error=True)
    kernel.GetCurrentProcess.argtypes = []
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return {'rss_bytes': counters.WorkingSetSize, 'private_bytes': counters.PrivateUsage,
            'peak_rss_bytes': counters.PeakWorkingSetSize, 'page_faults': counters.PageFaultCount}


class Timings:
    """Fixed-capacity deterministic reservoir plus exact count/max/budget count."""
    def __init__(self, capacity=512):
        self.capacity = capacity
        self.samples = []
        self.count = self.total = self.maximum = self.over_budget = 0
        self._random = SEED

    def add(self, ns, budget_ns):
        self.count += 1
        self.total += ns
        self.maximum = max(self.maximum, ns)
        self.over_budget += ns > budget_ns
        if len(self.samples) < self.capacity:
            self.samples.append(ns)
        else:
            # Reservoir replacement with deterministic LCG, no growing history.
            self._random = (6364136223846793005 * self._random + 1442695040888963407) & ((1 << 64) - 1)
            index = self._random % self.count
            if index < self.capacity:
                self.samples[index] = ns

    def summary(self):
        values = np.array(self.samples, dtype=np.float64) / 1e6
        return {'count': self.count, 'retained_samples': len(self.samples), 'capacity': self.capacity,
                'quantiles_exact': self.count <= self.capacity,
                'median_ms': float(np.median(values)) if len(values) else None,
                'p95_ms': float(np.percentile(values, 95)) if len(values) else None,
                'p99_ms': float(np.percentile(values, 99)) if len(values) else None,
                'max_ms': self.maximum / 1e6, 'mean_ms': self.total / self.count / 1e6 if self.count else None,
                'over_audio_duration': self.over_budget}


class SyntheticStream:
    """One bounded one-second source table, monotonic input sequence and hash."""
    def __init__(self, clock, pattern=(480,), frame_limit=None):
        t = np.arange(RATE, dtype=np.float64) / RATE
        left = .32 * np.sin(2 * np.pi * 37 * t) + .2 * np.sin(2 * np.pi * 193 * t) + .12 * np.sin(2 * np.pi * 2100 * t)
        right = .28 * np.sin(2 * np.pi * 79 * t) - .19 * np.sin(2 * np.pi * 431 * t)
        source = np.column_stack((left, right))
        source[:240] = 0
        source[240] = (1, -1)
        source[12000:12240, 1] = -source[12000:12240, 0]
        source[24000:24480] *= 8
        source[-480:] = 0
        self.table = np.clip(np.rint(source * 32768), -32768, 32767).astype('<i2')
        self.clock, self.pattern, self.frame_limit = clock, tuple(pattern), frame_limit
        self.frames = self.packets = 0
        self.hash = hashlib.sha256()
        self.last_pcm = b''

    def next(self):
        if self.frame_limit is not None and self.frames >= self.frame_limit:
            raise EOFError('synthetic stream complete')
        count = self.pattern[self.packets % len(self.pattern)]
        if self.frame_limit is not None:
            count = min(count, self.frame_limit - self.frames)
        offset = self.frames % RATE
        if offset + count <= RATE:
            pcm = self.table[offset:offset + count].tobytes()
        else:
            pcm = np.concatenate((self.table[offset:], self.table[:count - (RATE - offset)])).tobytes()
        self.last_pcm = pcm
        self.hash.update(pcm)
        self.frames += count
        self.packets += 1
        return CapturePacket(pcm, self.clock(), RATE, 2)


def capture_config():
    return CaptureConfig(device_index=0, expected_device={
        'endpoint_id': 'offline-source-endpoint', 'name': 'Synthetic capture only',
        'index': 0, 'maxInputChannels': 2, 'defaultSampleRate': RATE})


def make_engine(stream, clock, *, controls, studio, transport=None, measurements=None,
                capture_refs=None, pipeline_refs=None):
    transport = transport or SimulatedBridgeTransport(diagnostic_limit=0)
    latest = {}

    def capture_factory(config):
        capture = SyntheticCapture(config=config, packet_factory=lambda index: stream.next(), diagnostic_limit=0)
        if capture_refs is not None:
            capture_refs.add(capture)
        latest['capture'] = capture
        if measurements is not None:
            read = capture.read

            def timed_read():
                start = time.perf_counter_ns()
                packet = read()
                elapsed = time.perf_counter_ns() - start
                if packet is not None:
                    measurements['read'].add(elapsed, len(packet.pcm) // 4 / RATE * 1e9)
                return packet

            capture.read = timed_read
        return capture

    def pipeline_factory(*args, **kwargs):
        pipeline = BridgePipeline(*args, **kwargs)
        if pipeline_refs is not None:
            pipeline_refs.add(pipeline)
        latest['pipeline'] = pipeline
        if measurements is not None:
            process = pipeline.process

            def timed_process(pcm, **keywords):
                start = time.perf_counter_ns()
                block = process(pcm, **keywords)
                measurements['process'].add(time.perf_counter_ns() - start, len(pcm) / RATE * 1e9)
                return block

            pipeline.process = timed_process
        return pipeline

    def output_factory(*args, **kwargs):
        output = BridgeOutputAdapter(*args, **kwargs)
        if measurements is not None:
            submit = output.submit

            def timed_submit(token, block, **keywords):
                start = time.perf_counter_ns()
                result = submit(token, block, **keywords)
                measurements['submit'].add(time.perf_counter_ns() - start, block.frames / RATE * 1e9)
                return result

            output.submit = timed_submit
        return output

    engine = BridgeCaptureEngine(transport, input_timeout=.25, max_packet_frames=4800,
                                capture_factory=capture_factory, pipeline_factory=pipeline_factory,
                                output_factory=output_factory, clock=clock)
    return engine, transport, latest


def start_engine(engine, controls, studio, *, temporary_settings=False):
    request = engine.prepare(capture_config(), controls, studio)
    check(request is not None, 'synthetic preflight failed: ' + str(engine.snapshot()))
    token = engine.start(request, temporary_settings=temporary_settings)
    check(token is not None, 'synthetic start failed: ' + str(engine.snapshot()))
    return token


def finite_state(pipeline):
    processing = pipeline.processing
    check(np.isfinite(processing.analysis._state).all(), 'nonfinite analysis state')
    check(np.isfinite(processing.waveform._state).all(), 'nonfinite waveform state')
    if processing.processor is not None:
        for name in ('bg', 'mean', 'dev', 'previous', 'gain'):
            check(np.isfinite(getattr(processing.processor, name)).all(), 'nonfinite PC ' + name)
        check(all(np.isfinite(value).all() for value in processing.processor.zi), 'nonfinite PC filters')


def state_storage(pipeline):
    processing = pipeline.processing
    values = {'analysis': processing.analysis._state, 'waveform': processing.waveform._state}
    if processing.processor is not None:
        for name in ('bg', 'mean', 'dev', 'previous', 'gain', '_bands', '_squared', '_weighted', '_positions'):
            values['pc.' + name] = getattr(processing.processor, name)
        values.update({'pc.zi' + str(i): value for i, value in enumerate(processing.processor.zi)})
    return {name: {'shape': list(value.shape), 'dtype': str(value.dtype), 'bytes': value.nbytes}
            for name, value in values.items()}


def verify_engine_exact():
    cases = []
    for bypass in (False, True):
        for mode in (0, 1, 2):
            clock = ManualClock()
            controls, studio = Controls(bypass=bypass), StudioSettings(mode=mode, native_level=35)
            stream = SyntheticStream(clock, (1, 239, 240, 241, 480, 777, 960, 1920))
            starting = time.perf_counter_ns()
            engine, transport, latest = make_engine(stream, clock, controls=controls, studio=studio)
            token = start_engine(engine, controls, studio)
            startup_ms = (time.perf_counter_ns() - starting) / 1e6
            direct = BridgePipeline(controls, studio)
            expected_hash = hashlib.sha256()
            for _ in range(48):
                block = engine.step(token)
                check(block is not None, 'engine exact fixture failed: ' + str(engine.snapshot()))
                pcm = np.frombuffer(stream.last_pcm, '<i2').reshape(-1, 2)
                expected = direct.process(pcm)
                check(block == expected, 'Engine/direct pipeline PCM metadata/bytes differ')
                check(latest['pipeline'].processing.analysis._state.tobytes() == direct.processing.analysis._state.tobytes(), 'Engine analysis state continuity')
                check(latest['pipeline'].processing.waveform._state.tobytes() == direct.processing.waveform._state.tobytes(), 'Engine waveform state continuity')
                expected_hash.update(expected.data)
                clock.advance(block.frames / RATE)
            check(transport.total_frames == stream.frames and transport.payload_sha256 == expected_hash.hexdigest(), 'Transport frame ordering/content hash')
            check(engine.close(), 'Exact-fixture cleanup')
            cases.append({'pc_bypass': bypass, 'studio_mode': mode, 'packets': stream.packets,
                          'frames': stream.frames, 'input_sha256': stream.hash.hexdigest(),
                          'output_sha256': expected_hash.hexdigest(), 'exact': True,
                          'construct_prepare_start_ms': startup_ms})
    return {'passed': True, 'cases': cases, 'independence': 'Engine versus direct product pipeline. Separate verify_bridge_pipeline.py establishes independent Studio/Bridge numerics.'}


def warm_benchmark(iterations):
    results, cold = [], []
    for bypass in (False, True):
        for mode in (0, 1, 2):
            for frames in (1, 239, 240, 241, 480, 777, 960, 1920):
                clock = ManualClock()
                controls, studio = Controls(bypass=bypass), StudioSettings(mode=mode)
                stream = SyntheticStream(clock, (frames,))
                capacity = min(iterations, 512)
                stats = {name: Timings(capacity) for name in ('read', 'process', 'submit', 'step')}
                began = time.perf_counter_ns()
                engine, transport, _ = make_engine(stream, clock, controls=controls, studio=studio, measurements=stats)
                constructed = time.perf_counter_ns()
                request = engine.prepare(capture_config(), controls, studio)
                prepared = time.perf_counter_ns()
                token = engine.start(request)
                started = time.perf_counter_ns()
                check(token is not None, 'Warm-benchmark initialization')
                cold.append({'pc_bypass': bypass, 'studio_mode': mode, 'packet_frames': frames,
                             'construct_ms': (constructed - began) / 1e6,
                             'prepare_ms': (prepared - constructed) / 1e6,
                             'start_ms': (started - prepared) / 1e6,
                             'total_ms': (started - began) / 1e6})
                first_tick = time.perf_counter_ns()
                check(engine.step(token) is not None, 'First processed packet')
                cold[-1]['first_packet_ms'] = (time.perf_counter_ns() - first_tick) / 1e6
                clock.advance(frames / RATE)
                for _ in range(15):
                    check(engine.step(token) is not None, 'Warm-up step')
                    clock.advance(frames / RATE)
                for value in stats.values():
                    value.__init__(capacity)
                for _ in range(iterations):
                    tick = time.perf_counter_ns()
                    block = engine.step(token)
                    stats['step'].add(time.perf_counter_ns() - tick, frames / RATE * 1e9)
                    check(block is not None, 'Timed engine step')
                    clock.advance(frames / RATE)
                check(engine.close(), 'Warm-benchmark cleanup')
                results.append({'pc_bypass': bypass, 'studio_mode': mode, 'packet_frames': frames,
                                'audio_duration_ms': frames / RATE * 1000,
                                'warm': {name: value.summary() for name, value in stats.items()}})
            print(f'Warm timing complete: PC bypass={bypass}, mode={mode}', flush=True)
    return {'cases': results, 'cold_session_startups': cold,
            'cold_definition': 'Fresh engine/Processor/DSP instances; interpreter and loaded DLL/cache already warm. Initial import measured separately.',
            'warmup_packets_per_case': 16, 'measured_packets_per_case': iterations,
            'read_includes': 'synthetic PCM table copy/hash and CapturePacket construction, not WASAPI',
            'submit_includes': 'offline observe/lease validation/hash sink, not Windows/USB/BT',
            'instrumentation': 'nested perf_counter_ns wrappers, no tracemalloc; scheduler outliers retained'}


def memory_trend(samples, seconds_key):
    if len(samples) < 2:
        return {}
    x = np.array([row[seconds_key] for row in samples], np.float64)
    centered = x - x.mean()
    result = {}
    for key in ('rss_bytes', 'private_bytes'):
        y = np.array([row[key] for row in samples], np.float64)
        slope = float(np.dot(centered, y - y.mean()) / np.dot(centered, centered)) if np.any(centered) else 0.
        result[key] = {'first': int(y[0]), 'last': int(y[-1]), 'min': int(y.min()), 'max': int(y.max()),
                       'last_minus_first': int(y[-1] - y[0]), 'linear_bytes_per_unit': slope,
                       'unit': seconds_key, 'acceptance_threshold': None}
    return result


def long_stream(audio_seconds, wall_seconds):
    # Remove the short timing wrappers' Python cycles before process-memory
    # observations; their bounded sample summaries are the only retained data.
    gc.collect()
    clock = ManualClock()
    controls, studio = Controls(), StudioSettings(mode=1, native_level=35)
    target_frames = int(audio_seconds * RATE)
    stream = SyntheticStream(clock, (480,), target_frames)
    engine, transport, latest = make_engine(stream, clock, controls=controls, studio=studio)
    token = start_engine(engine, controls, studio)
    timing, output_hash = Timings(2048), hashlib.sha256()
    started = time.perf_counter()
    next_sample = 0
    interval = max(RATE, target_frames // 30)
    samples = []
    storage = None
    while stream.frames < target_frames:
        tick = time.perf_counter_ns()
        block = engine.step(token)
        timing.add(time.perf_counter_ns() - tick, 480 / RATE * 1e9)
        check(block is not None, 'Long engine step: ' + str(engine.snapshot()))
        output_hash.update(block.data)
        clock.advance(block.frames / RATE)
        if stream.frames >= next_sample:
            finite_state(latest['pipeline'])
            observed_storage = state_storage(latest['pipeline'])
            if storage is None:
                storage = observed_storage
            check(observed_storage == storage, 'Long fixed-packet state storage grew')
            check(transport.total_frames == stream.frames, 'Long frame count/order')
            check(engine.snapshot().queued_packets == 0, 'Engine grew a PCM queue')
            check(transport.payload_sha256 == output_hash.hexdigest(), 'Long content/order hash')
            check(len(transport.recent_writes) == 0 and len(transport.events) == 0, 'Fake retained output data')
            samples.append(dict(audio_seconds=stream.frames / RATE,
                                wall_seconds=time.perf_counter() - started, **memory_usage()))
            next_sample = stream.frames + interval
            print(f'Long stream: {stream.frames / RATE:.0f}s audio, {time.perf_counter() - started:.1f}s wall', flush=True)
    final_wall = time.perf_counter() - started
    check(engine.step(token) is None and engine.snapshot().audio == 'ended', 'Explicit EOF state')
    check(engine.close(), 'Long stream cleanup')
    check(transport.payload_sha256 == output_hash.hexdigest(), 'Final long transport hash')
    samples.append(dict(audio_seconds=stream.frames / RATE, wall_seconds=final_wall, **memory_usage()))
    result = {'passed': True, 'audio_seconds': stream.frames / RATE, 'wall_seconds': final_wall,
              'input_frames': stream.frames, 'packets': stream.packets, 'packet_frames': 480,
              'pc_bypass': False, 'studio': asdict(studio), 'input_sha256': stream.hash.hexdigest(),
              'output_sha256': output_hash.hexdigest(), 'transport_sha256': transport.payload_sha256,
              'ordered_counts_and_hash_exact': True, 'sampled_states_finite': True,
              'state_storage_unchanged': storage, 'synthetic_source_table_bytes': stream.table.nbytes,
              'diagnostic_history_capacity': 0, 'retained_timing_capacity': timing.capacity,
              'timing': timing.summary(), 'memory_samples': samples,
              'memory_trend': memory_trend(samples, 'audio_seconds'),
              'memory_policy': 'Observed process allocator/RSS trend, not a universal leak tolerance. Structural queue/history/capture ownership bounds are asserted.'}
    if wall_seconds:
        result['paced_wall_run'] = paced_stream(wall_seconds)
    return result


def paced_stream(seconds):
    """A separate real perf_counter-clock run, with synthetic packets every 10ms."""
    controls, studio = Controls(), StudioSettings()
    stream = SyntheticStream(time.perf_counter)
    engine, transport, latest = make_engine(stream, time.perf_counter, controls=controls, studio=studio)
    token = start_engine(engine, controls, studio)
    started = time.perf_counter()
    deadline = started
    samples, timings = [], Timings(2048)
    output_hash = hashlib.sha256()
    next_sample = started
    sample_interval = max(10., seconds / 30)
    while time.perf_counter() - started < seconds:
        now = time.perf_counter()
        if now < deadline:
            time.sleep(min(.01, deadline - now))
        tick = time.perf_counter_ns()
        block = engine.step(token)
        timings.add(time.perf_counter_ns() - tick, 10e6)
        check(block is not None, 'Paced step failed: ' + str(engine.snapshot()))
        output_hash.update(block.data)
        deadline += .01
        now = time.perf_counter()
        if now >= next_sample:
            finite_state(latest['pipeline'])
            samples.append(dict(wall_seconds=now - started, audio_seconds=stream.frames / RATE, **memory_usage()))
            next_sample = now + sample_interval
            print(f'Paced wall run: {now - started:.1f}/{seconds}s', flush=True)
    elapsed = time.perf_counter() - started
    check(engine.close(), 'Paced cleanup')
    check(transport.payload_sha256 == output_hash.hexdigest() and transport.total_frames == stream.frames, 'Paced transport contents')
    return {'passed': True, 'wall_seconds': elapsed, 'audio_seconds': stream.frames / RATE,
            'frames': stream.frames, 'packets': stream.packets, 'input_sha256': stream.hash.hexdigest(),
            'output_sha256': output_hash.hexdigest(), 'timing': timings.summary(), 'memory_samples': samples,
            'memory_trend': memory_trend(samples, 'wall_seconds'),
            'scope': 'Synthetic 10ms pacing and real QPC clock only; no Windows capture/render scheduling claim'}


def lifecycle_allocations(cycles):
    """Separate traced-allocation run, excluded from performance distributions."""
    clock = ManualClock()
    controls, studio = Controls(), StudioSettings()
    stream = SyntheticStream(clock)
    transport = SimulatedBridgeTransport(diagnostic_limit=0, neutral=False)
    captures, pipelines = weakref.WeakSet(), weakref.WeakSet()
    engine, _, latest = make_engine(stream, clock, controls=controls, studio=studio,
                                    transport=transport, capture_refs=captures, pipeline_refs=pipelines)
    for _ in range(20):
        token = start_engine(engine, controls, studio, temporary_settings=True)
        check(engine.step(token) is not None, 'Lifecycle warmup process')
        clock.advance(.01)
        check(engine.close(), 'Lifecycle warmup close')
    gc.collect()
    tracemalloc.start(10)
    baseline = tracemalloc.take_snapshot()
    before_current, _ = tracemalloc.get_traced_memory()
    samples = [dict(cycle=0, python_current_bytes=before_current, **memory_usage())]
    failures = Counter()
    previous_token = token
    started = time.perf_counter()
    sample_interval = max(20, math.ceil(cycles / 30))
    for index in range(cycles):
        token = start_engine(engine, controls, studio, temporary_settings=True)
        before_writes = transport.write_count
        check(engine.step(previous_token) is None and transport.write_count == before_writes,
              'Previous session reactivated output during restart loop')
        for _ in range(3):
            check(engine.step(token) is not None, 'Lifecycle repeated process')
            clock.advance(.01)
        kind = ('capture', 'close', 'discard', 'restore', 'release')[index % 5] if index % 4 == 0 else None
        if kind is not None:
            target = latest['capture'] if kind == 'capture' else transport
            method = 'close' if kind == 'capture' else kind
            target.failures[method] = RuntimeError('injected benchmark cleanup failure')
            generation = engine.snapshot().generation
            check(not engine.close(), 'Injected cleanup failure incorrectly confirmed')
            failed = engine.snapshot()
            check(failed.cleanup_pending and failed.generation == generation
                  and failed.owner_generation == generation,
                  'Cleanup debt/session owner lost in repeated cycles')
            check(engine.step(token) is None, 'Failed owner accepted more output')
            target.failures.pop(method)
            check(engine.close(), 'Cleanup retry failed after injected cause removed')
            failures[kind] += 1
        else:
            check(engine.close(), 'Lifecycle close')
        check(not engine.snapshot().cleanup_pending, 'Successful close retained unconfirmed cleanup')
        check(transport.owner is None and not transport.open and not transport.pending, 'Transport ownership/tail not cleared')
        check(len(transport.recent_writes) == 0 and transport.retained_bytes == 0,
              'Restart loop retained packet history')
        previous_token = token
        if (index + 1) % sample_interval == 0 or index + 1 == cycles:
            gc.collect()
            check(len(captures) <= 1 and len(pipelines) <= 1, 'Old session processing/capture objects retained')
            current, peak = tracemalloc.get_traced_memory()
            samples.append(dict(cycle=index + 1, live_capture_instances=len(captures),
                                live_pipeline_instances=len(pipelines), python_current_bytes=current,
                                python_peak_bytes=peak, **memory_usage()))
    elapsed = time.perf_counter() - started
    latest.clear()
    del target  # Last injected capture, if any, must not become a benchmark owner.
    gc.collect()
    check(len(captures) == 0 and len(pipelines) == 0, 'Final closed session objects still owned')
    final = tracemalloc.take_snapshot()
    current, peak = tracemalloc.get_traced_memory()
    differences = final.compare_to(baseline, 'lineno')
    top = [{'location': str(item.traceback), 'size_diff_bytes': item.size_diff,
            'count_diff': item.count_diff} for item in differences[:10]]
    tracemalloc.stop()
    check(sum(failures.values()) == (cycles + 3) // 4, 'Failure-retry coverage count')
    return {'passed': True, 'cycles': cycles, 'warmup_cycles': 20,
            'injected_failure_retries': dict(failures), 'old_session_requests_blocked': cycles,
            'wall_seconds_with_tracemalloc': elapsed, 'python_current_bytes': current,
            'python_peak_bytes': peak, 'python_current_minus_baseline_bytes': current - before_current,
            'python_top_allocation_differences': top, 'samples': samples,
            'process_memory_trend': memory_trend(samples, 'cycle'),
            'live_session_object_bound': 1, 'transport_retained_pcm_bytes': transport.retained_bytes,
            'final_live_capture_instances': len(captures), 'final_live_pipeline_instances': len(pipelines),
            'engine_queued_packets': engine.snapshot().queued_packets,
            'instrumentation': 'tracemalloc 10 frames plus before/after snapshots, gc at checkpoints; excluded from warm/long performance statistics',
            'memory_policy': 'No arbitrary leak threshold. Weak live-object counts, zero retained PCM and ownership cleanup are structural assertions; byte growth is reported.'}


def run(args, isolation):
    global np, BridgeCaptureEngine, BridgePipeline, BridgeOutputAdapter, Controls, StudioSettings
    global CaptureConfig, CapturePacket, ManualClock, SyntheticCapture, SimulatedBridgeTransport
    import_start = time.perf_counter()
    import numpy as np
    sys.path.insert(0, str(ROOT))
    from bridge_capture_engine import BridgeCaptureEngine
    from bridge_output import BridgeOutputAdapter
    from bridge_pipeline import BridgePipeline
    from studio_pipeline import StudioSettings
    from core import Controls
    from xinput_capture import CaptureConfig, CapturePacket
    from scripts.bridge_simulation import ManualClock, SyntheticCapture, SimulatedBridgeTransport
    import_elapsed = time.perf_counter() - import_start
    before = fingerprints()
    native_build = runtime_build()
    started = time.perf_counter()
    exact = verify_engine_exact()
    warm = warm_benchmark(args.iterations)
    sustained = long_stream(args.audio_seconds, args.wall_seconds)
    lifecycle = lifecycle_allocations(args.lifecycle_cycles)
    after = fingerprints()
    check(before == after, 'Benchmark inputs changed during execution')
    check(native_build == runtime_build(), 'Native build/compiler changed during benchmark')
    environment = {'platform': platform.platform(), 'python': sys.version, 'numpy': np.__version__,
                   'cpu_count': os.cpu_count(),
                   **{k: os.environ.get(k) for k in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'PYTHONHASHSEED')}}
    command = [sys.executable, *sys.argv]
    return {'passed': True, 'completed_utc': datetime.now(timezone.utc).isoformat(),
            'elapsed_wall_seconds': time.perf_counter() - started, 'initial_import_wall_seconds': import_elapsed,
            'command': command, 'command_sha256': hashlib.sha256(json.dumps(command).encode()).hexdigest(),
            'parameters': vars(args), 'seed': SEED,
            'experimental_engine_policy': {'input_timeout_seconds': .25, 'max_packet_frames': 4800,
                                           'is_final_hardware_policy': False},
            'profile': 'full' if args.audio_seconds >= 1800 and args.lifecycle_cycles >= 200 else 'short_smoke',
            'profile_isolation_before_imports': isolation, 'environment': environment,
            'environment_sha256': hashlib.sha256(json.dumps(environment, sort_keys=True).encode()).hexdigest(),
            'source_sha256_before_and_after': before, 'numerical_wiring': exact,
            'native_build_before_and_after': native_build,
            'performance': warm, 'long_stream': sustained, 'lifecycle_allocations': lifecycle,
            'limits': ['No real capture, device/GUI, USB/BT or physical output',
                       'No new firmware/trigger/native game-input protocol',
                       'Accelerated audio duration differs from real continuous wall time',
                       'Timing has no portable real-time pass threshold and includes host scheduler noise',
                       'RSS/private-byte changes are observations; native allocator retention is not proven leak or proven leak-free']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--iterations', type=int, default=128)
    parser.add_argument('--audio-seconds', type=int, default=1800)
    parser.add_argument('--wall-seconds', type=int, default=120)
    parser.add_argument('--lifecycle-cycles', type=int, default=240)
    args = parser.parse_args()
    if not __debug__ or sys.flags.optimize:
        raise SystemExit('Run without -O/-OO')
    if args.iterations < 1 or args.audio_seconds < 1 or args.wall_seconds < 0 or args.lifecycle_cycles < 1:
        raise SystemExit('Positive iteration/audio/cycle limits and nonnegative wall duration required')
    OUT.mkdir(parents=True, exist_ok=True)
    work = ROOT / 'work/bridge-capture-benchmark'
    work.mkdir(parents=True, exist_ok=True)
    old = {k: os.environ.get(k) for k in ('APPDATA', 'LOCALAPPDATA')}
    with tempfile.TemporaryDirectory(prefix='profile-', dir=work) as temporary:
        isolation = {}
        for key in old:
            location = Path(temporary) / key
            location.mkdir()
            os.environ[key] = str(location)
            isolation[key] = str(location)
        try:
            result = run(args, isolation)
        except Exception as exc:
            result = {'passed': False, 'completed_utc': datetime.now(timezone.utc).isoformat(),
                      'error': f'{type(exc).__name__}: {exc}', 'traceback': traceback.format_exc(),
                      'parameters': vars(args), 'profile_isolation_before_imports': isolation}
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = OUT / f'benchmark-{stamp}.json'
    data = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    path.write_text(data, encoding='utf-8')
    (OUT / 'benchmark-latest.json').write_text(data, encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('passed', 'elapsed_wall_seconds', 'error') if k in result}, ensure_ascii=False), flush=True)
    if not result['passed']:
        print(result['traceback'], flush=True)
    print(path, flush=True)
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
