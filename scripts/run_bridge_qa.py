"""Run Bridge product checks with fresh profiles, synthetic PCM and fake I/O.

No GUI, enumeration, capture, render device or firmware operation is performed.
Historical bridge-feasibility evidence is read-only; candidate results are kept
under bridge-implementation. Run without -O/-OO.
"""
from datetime import datetime, timezone
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/bridge-implementation'
TESTS = (
    'test_bridge_pipeline', 'test_bridge_output', 'test_bridge_capture_engine',
    'test_bridge_capture_integration', 'test_xinput_pipeline',
    'test_xinput_engine', 'test_xinput_output', 'test_xinput_capture',
    'test_unified_session', 'test_unified_settings', 'test_studio_runtime',
    'test_pcm_processing', 'test_engine_pcm_matrix', 'test_audio_haptics_adapter',
    'test_capture_haptics_engine', 'test_ds5_qa_capture_integration',
    'test_ds5_qa_lifecycle_integration', 'test_xinput_build', 'test_unified_build',
)


def fingerprints():
    paths = [*ROOT.glob('*.py'), *(ROOT / 'scripts').glob('*.py'),
             ROOT / 'native/studio_runtime.cpp',
             ROOT / 'build/native/studio_runtime.dll',
             ROOT / 'build/native/studio_waveform_reference.dll']
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(paths)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--only', choices=('unit', 'xinput', 'candidate', 'coefficients'))
    parser.add_argument('--report-dir', type=Path, default=OUT)
    args = parser.parse_args()
    if sys.flags.optimize:
        raise SystemExit('Run validation without -O/-OO')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    output = args.report_dir.resolve()
    out = output / stamp
    out.mkdir(parents=True)
    (ROOT / 'work').mkdir(exist_ok=True)
    # Existing coefficient runner, separate output location; no reference edits.
    coefficient_code = (
        'from pathlib import Path; from scripts import audit_studio_coefficients as a; '
        f'a.OUT=Path({str(out / "coefficients")!r}); raise SystemExit(a.main())')
    jobs = (
        ('unit', ['-m', 'unittest', *TESTS, '-v']),
        ('xinput', ['scripts/verify_xinput_chain.py']),
        ('coefficients', ['-c', coefficient_code]),
        ('candidate', ['scripts/verify_bridge_pipeline.py', '--coefficient-report',
                       str((OUT / 'coefficients/latest.json') if args.only else
                           (out / 'coefficients/latest.json'))]),
    )
    report = dict(started_utc=datetime.now(timezone.utc).isoformat(),
                  scope='Offline product DSP and simulated lifecycle; no hardware or GUI',
                  evidence_dir=str(out), source_sha256=fingerprints(), jobs=[])
    for name, arguments in jobs:
        if args.only and name != args.only:
            continue
        print('Running', name, flush=True)
        started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix='bridge-qa-', dir=ROOT / 'work') as profile:
            env = dict(os.environ, APPDATA=profile, LOCALAPPDATA=profile,
                       PYTHONUTF8='1', PYTHONIOENCODING='utf-8', PYTHONNOUSERSITE='1',
                       PYTHONPATH='', PYTHONHOME='', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
            command = [sys.executable, *arguments]
            with (out / f'{name}.log').open('w', encoding='utf-8') as log:
                result = subprocess.run(command, cwd=ROOT, env=env, stdout=log,
                                        stderr=subprocess.STDOUT)
        row = dict(name=name, command=command, exit_code=result.returncode,
                   passed=result.returncode == 0, profile_removed=True,
                   seconds=round(time.perf_counter() - started, 3))
        if name == 'coefficients' and (out / 'coefficients/latest.json').is_file():
            diagnostic = json.loads((out / 'coefficients/latest.json').read_text(encoding='utf-8'))
            row.update(raw_host_exact=diagnostic['raw_host_exact'],
                       matched_coefficients_exact=diagnostic['matched_coefficients_exact'])
            row['passed'] &= diagnostic['passed']
        report['jobs'].append(row)
        print(name, 'passed' if row['passed'] else 'failed', flush=True)
        if not row['passed']:
            print((out / f'{name}.log').read_text(encoding='utf-8')[-6000:])
    report.update(completed_utc=datetime.now(timezone.utc).isoformat(),
                  sources_unchanged=report['source_sha256'] == fingerprints())
    report['passed'] = report['sources_unchanged'] and all(row['passed'] for row in report['jobs'])
    data = json.dumps(report, indent=2) + '\n'
    (out / 'review.json').write_text(data, encoding='utf-8')
    (output / 'latest.json').write_text(data, encoding='utf-8')
    print('Evidence:', out / 'review.json')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
