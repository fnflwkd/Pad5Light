"""Run the full offline unittest suite in a fresh, isolated Windows profile.

Real Tk is used by GUI tests. Devices, capture, driver changes and output are
fakes in these tests; this command is not a hardware compatibility check.
"""
from datetime import datetime, timezone
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/unified-qa'


def hashes():
    from run_qa134 import fingerprint
    return fingerprint()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--report-dir', type=Path, default=OUT)
    parser.add_argument('--label', default='full-suite')
    args = parser.parse_args()
    if sys.flags.optimize:raise SystemExit('QA must run without -O/-OO')
    if not args.label or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_' for c in args.label):
        raise SystemExit('Invalid report label')
    output = args.report_dir
    output.mkdir(parents=True, exist_ok=True)
    (ROOT/'work').mkdir(exist_ok=True)
    report = dict(started_utc=datetime.now(timezone.utc).isoformat(),
                  scope='Full discovery: DS5Light/Bridge/XInput, fake devices, isolated profile, real Tk',
                  actual_capture=False, actual_controller_validation=False,
                  actual_bridge_transport=False,
                  bridge_host_transport_implemented=True,
                  source_sha256=hashes())
    command = [sys.executable, '-m', 'unittest', 'discover', '-v']
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='unified-qa-profile-', dir=ROOT/'work') as profile:
        env = dict(os.environ, LOCALAPPDATA=profile, APPDATA=profile,
                   PYTHONIOENCODING='utf-8', PYTHONUTF8='1', PYTHONNOUSERSITE='1',
                   PYTHONPATH='', PYTHONHOME='', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
        report['isolation'] = {key: env[key] for key in ('LOCALAPPDATA', 'APPDATA')}
        with (output / (args.label+'.log')).open('w', encoding='utf-8') as log:
            result = subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    log_text = (output / (args.label+'.log')).read_text(encoding='utf-8')
    import re
    counts = re.findall(r'^Ran (\d+) tests? in ', log_text, flags=re.MULTILINE)
    report.update(command=command, exit_code=result.returncode,
                  tests_run=int(counts[-1]) if counts else None,
                  profile_removed=True, sources_unchanged=report['source_sha256'] == hashes(),
                  seconds=round(time.perf_counter() - started, 3),
                  completed_utc=datetime.now(timezone.utc).isoformat())
    report['passed'] = result.returncode == 0 and report['sources_unchanged']
    (output / (args.label+'.json')).write_text(json.dumps(report, indent=2), encoding='utf-8')
    print((output / (args.label+'.log')).read_text(encoding='utf-8')[-5000:])
    print('Evidence:', output / (args.label+'.json'))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
