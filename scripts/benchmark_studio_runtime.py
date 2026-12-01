"""Offline Studio analysis/synthesis timing, excluding capture, PC filter and motors."""
import hashlib
import json
import platform
from pathlib import Path
import sys
import time
from datetime import datetime, timezone

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studio_analysis import StudioAnalysis, StudioGate
from studio_runtime import StudioRuntime, StudioWaveform, runtime_library_path


def main():
    pcm = np.random.default_rng(13031).uniform(-1, 1, (480, 2)).astype(np.float32)
    settings = dict(cutoff=80, slope=24, smooth=30, xover=50, low_gain=100, high_gain=40)
    runtime, waveform = StudioRuntime(), StudioWaveform()
    for _ in range(20):
        block = runtime.process(pcm, gate=30, **settings)
        waveform.process(block.gated_envelope, native_pcm=pcm, native_level=0, aa_mode=2)
    native, synthesis, combined = [], [], []
    for _ in range(400):
        start = time.perf_counter_ns()
        block = runtime.process(pcm, gate=30, **settings)
        middle = time.perf_counter_ns()
        waveform.process(block.gated_envelope, native_pcm=pcm, native_level=0, aa_mode=2)
        end = time.perf_counter_ns()
        native.append((middle - start) / 1e6)
        synthesis.append((end - middle) / 1e6)
        combined.append((end - start) / 1e6)
    analysis, gate = StudioAnalysis(), StudioGate()
    python = []
    for _ in range(12):
        start = time.perf_counter_ns()
        data = analysis.process(pcm, **settings)
        gate.process(data[:, 26:28], 30)
        python.append((time.perf_counter_ns() - start) / 1e6)

    def summarize(values):
        return dict(samples=len(values), median_ms=float(np.median(values)),
                    p95_ms=float(np.percentile(values, 95)), max_ms=max(values),
                    over_10ms=sum(x > 10 for x in values))

    paths = ['native/studio_runtime.cpp', 'studio_runtime.py', 'studio_analysis.py',
             'studio_gain.py', 'tests/reference/studio/waveform_reference.cpp',
             'scripts/benchmark_studio_runtime.py', 'test_studio_runtime.py']
    result = dict(
        utc=datetime.now(timezone.utc).isoformat(), platform=platform.platform(),
        python=sys.version, numpy=np.__version__, frames=480, audio_budget_ms=10,
        scope='offline only; excludes capture, PC filter and device output; includes incidental scheduler delays',
        native_analysis_gate=summarize(native), native_synthesis=summarize(synthesis),
        native_combined=summarize(combined), python_analysis_gate=summarize(python),
        source_sha256={p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in paths},
        dll_sha256=hashlib.sha256(runtime_library_path().read_bytes()).hexdigest())
    out = ROOT / 'reports/studio-runtime'
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    report = out / f'{stamp}.json'
    text = json.dumps(result, indent=2) + '\n'
    report.write_text(text, encoding='utf-8')
    (out / 'latest.json').write_text(text, encoding='utf-8')
    print(json.dumps({key: result[key] for key in
                      ('native_analysis_gate', 'native_synthesis', 'native_combined',
                       'python_analysis_gate')}, indent=2))
    print(report)


if __name__ == '__main__':
    main()
