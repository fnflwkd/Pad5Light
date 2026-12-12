"""Bind a frozen application to the exact source/binaries used by its build.

This detects accidental stale builds, not malicious tampering or code signing.
Documentation/tests may be repackaged; changing runtime inputs requires a build.
"""
import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ('numpy', 'scipy', 'PyAudioWPatch', 'hidapi', 'pyinstaller', 'pyinstaller-hooks-contrib')
INPUT_NAME = 'xinput-build-inputs.json'
RECEIPT_NAME = 'build-receipt.json'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def local_path(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or path == root.resolve():
        raise ValueError('Build manifest path escapes its root: ' + name)
    return path


def runtime_sources():
    paths = [p for p in ROOT.glob('*.py') if not p.name.startswith('test_')]
    paths += list((ROOT / 'native').glob('*.cs'))
    paths += [ROOT / 'native/studio_runtime.cpp', ROOT / 'native/rumble_probe.c', ROOT / 'vendor/ds5audio_original.py']
    return sorted(paths)


def create_snapshot(path):
    native = json.loads((ROOT / 'build/native/studio_runtime.json').read_text(encoding='utf-8'))
    if (native['source_sha256'] != digest(ROOT / 'native/studio_runtime.cpp')
            or native['binary_sha256'] != digest(ROOT / 'build/native/studio_runtime.dll')
            or native['zig'] != '0.13.0'):
        raise RuntimeError('Native source/build manifest mismatch; rebuild first')
    snapshot = dict(schema=1, captured_utc=datetime.now(timezone.utc).isoformat(), python=sys.version,
                    sources={p.relative_to(ROOT).as_posix(): digest(p) for p in runtime_sources()},
                    binaries={name: digest(ROOT / name) for name in
                              ('build/native/studio_runtime.dll', 'build/native/RumbleProbe.exe', 'ProcessCapture.exe')},
                    dependencies={name: version(name) for name in PACKAGES}, native_build=native)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot, indent=2), encoding='utf-8')
    return snapshot


def validate_inputs(snapshot):
    if snapshot.get('schema') != 1 or not snapshot.get('sources') or not snapshot.get('binaries'):
        raise ValueError('Missing or unsupported build input snapshot')
    for kind in ('sources', 'binaries'):
        for name, expected in snapshot[kind].items():
            if digest(local_path(ROOT, name)) != expected:
                raise RuntimeError('Stale build input; rebuild XInputLight: ' + name)
    current = {p.relative_to(ROOT).as_posix() for p in runtime_sources()}
    if set(snapshot['sources']) != current:
        raise RuntimeError('Runtime source inventory changed; rebuild XInputLight')
    for name, expected in snapshot['dependencies'].items():
        if version(name) != expected:
            raise RuntimeError('Build dependency changed; rebuild XInputLight: ' + name)


def frozen_files(folder):
    paths = [folder / 'XInputLight.exe']
    paths += [p for p in (folder / '_internal').rglob('*') if p.is_file()]
    return {p.relative_to(folder).as_posix(): digest(p) for p in sorted(paths)}


def record_build(folder):
    folder = Path(folder).resolve()
    snapshot = json.loads((folder / '_internal' / INPUT_NAME).read_text(encoding='utf-8'))
    validate_inputs(snapshot)
    checks = {
        '_internal/native/studio_runtime.dll': snapshot['binaries']['build/native/studio_runtime.dll'],
        '_internal/native/RumbleProbe.exe': snapshot['binaries']['build/native/RumbleProbe.exe'],
        '_internal/ProcessCapture.exe': snapshot['binaries']['ProcessCapture.exe'],
        '_internal/vendor/ds5audio_original.py': snapshot['sources']['vendor/ds5audio_original.py'],
    }
    for name, expected in checks.items():
        if digest(folder / name) != expected:
            raise RuntimeError('Frozen asset differs from its input: ' + name)
    receipt = dict(schema=1, inputs=snapshot, frozen_files=frozen_files(folder))
    (folder / RECEIPT_NAME).write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    return receipt


def validate_build(folder):
    folder = Path(folder).resolve()
    receipt = json.loads((folder / RECEIPT_NAME).read_text(encoding='utf-8'))
    if receipt.get('schema') != 1:
        raise ValueError('Unsupported build receipt')
    validate_inputs(receipt['inputs'])
    if frozen_files(folder) != receipt['frozen_files']:
        raise RuntimeError('Frozen application changed after build; rebuild XInputLight')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('snapshot', 'record', 'verify'))
    parser.add_argument('path', type=Path)
    args = parser.parse_args()
    {'snapshot': create_snapshot, 'record': record_build, 'verify': validate_build}[args.action](args.path)
    print('Build provenance:', args.action, 'OK')
