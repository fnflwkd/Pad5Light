"""Run DS5Light regression tests in a fresh process with isolated user data."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
IGNORED = {'.git', '.venv', '__pycache__', 'work', 'reports', 'build'}
def fingerprint():
    files = {}
    for directory, folders, names in os.walk(ROOT):
        folders[:] = [name for name in folders if name not in IGNORED and not name.startswith('dist')]
        for name in names:
            p = Path(directory)/name
            if (p.suffix.lower() in {'.py', '.cs', '.cpp', '.h', '.hpp', '.ps1', '.json', '.ico', '.png', '.txt', '.md', '.dll', '.exe'}
                    and p.name != 'qa-134-report.md'):
                files[p.relative_to(ROOT).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    # Native regression tests load this generated DLL from ignored work/.
    test_client = ROOT/'work/native_toolchain/DS5LightViGEmClient-test.dll'
    if test_client.is_file():
        files[test_client.relative_to(ROOT).as_posix()] = hashlib.sha256(test_client.read_bytes()).hexdigest()
    return files

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--label', default='full-suite')
    parser.add_argument('--report-dir', type=Path, default=Path('reports/qa-134'))
    parser.add_argument('modules', nargs='*')
    args = parser.parse_args()
    if sys.flags.optimize:
        raise SystemExit('QA must run without -O/-OO')
    if not args.label or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_' for c in args.label):
        raise SystemExit('Invalid report label')
    reports = ROOT / args.report_dir
    reports.mkdir(parents=True, exist_ok=True)
    (ROOT / 'work').mkdir(exist_ok=True)
    before = fingerprint()
    log = reports / (args.label + '.log')
    result = {'python': sys.version, 'executable': sys.executable, 'platform': platform.platform(),
              'source_before': before, 'device_io': 'Existing tests use fake I/O; Tk tests create real Windows widgets'}
    with tempfile.TemporaryDirectory(prefix='qa-134-', dir=ROOT / 'work') as temp:
        env = os.environ.copy()
        env.update(LOCALAPPDATA=str(Path(temp)/'local'), APPDATA=str(Path(temp)/'roaming'),
                   PYTHONUTF8='1', PYTHONNOUSERSITE='1', PYTHONPATH='', PYTHONHOME='',
                   OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
        for name in ('LOCALAPPDATA', 'APPDATA'):
            Path(env[name]).mkdir(parents=True)
        command = [sys.executable, '-m', 'unittest']
        command += args.modules + ['-v'] if args.modules else ['discover', '-v']
        result['command'] = command
        result['isolation'] = {key: env[key] for key in ('LOCALAPPDATA', 'APPDATA')}
        result['started_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        start = time.perf_counter()
        with log.open('w', encoding='utf-8') as out:
            completed = subprocess.run(command, cwd=ROOT, env=env, stdout=out, stderr=subprocess.STDOUT)
        result.update(returncode=completed.returncode, seconds=time.perf_counter()-start)
    result['source_after'] = fingerprint()
    result['source_unchanged'] = before == result['source_after']
    result['ok'] = result['returncode'] == 0 and result['source_unchanged']
    (reports/(args.label+'.json')).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print('\n'.join(log.read_text(encoding='utf-8').splitlines()[-10:]))
    print('Source unchanged:', result['source_unchanged'])
    return 0 if result['ok'] else 1

if __name__ == '__main__':
    raise SystemExit(main())

