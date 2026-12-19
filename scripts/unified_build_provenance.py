"""Bind the three-output GUI to its runtime inputs and frozen assets.

The original XInput build remains supported and keeps its existing checks.
This profile also binds Studio HID/ViGEm assets, UI resources and build scripts.
Receipts detect accidental stale packaging; they are not code signatures.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import build_provenance as base
from scripts.build_process_capture import verify_receipt as verify_helper

APPLICATION = 'Pad5Light'
INPUT_NAME = 'unified-build-inputs.json'
RECEIPT_NAME = 'build-receipt.json'
HELPER_RECEIPT = 'build/unified-helper-build.json'
digest = base.digest


def tree_files(directory):
    return sorted(p for p in directory.rglob('*') if p.is_file()
                  and '__pycache__' not in p.parts and p.suffix != '.pyc')


def extra_inputs():
    paths = []
    for name in ('vendor', 'native/vigem-client'):
        paths.extend(tree_files(ROOT / name))
    paths.extend(ROOT / name for name in (
        'native/build-vigem.ps1', 'native/package-vigem.py', 'native/rumble_probe.c', 'build_unified.ps1',
        'scripts/build_studio_runtime.py', 'scripts/build_provenance.py',
        'scripts/unified_build_provenance.py', 'scripts/package_unified.py',
        'scripts/build_process_capture.py', 'scripts/verify_unified_build.py',
        'scripts/bridge_simulation.py', 'pad5_version_info.txt', 'assets/pad5/pad5light.ico', 'assets/dualsense-ui.png',
        'default_config.json', 'requirements.txt', 'requirements-build.txt'))
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(set(paths))}


def validate_vigem():
    manifest = json.loads((ROOT / 'vendor/vigem/DS5LightClient-manifest.json').read_text(encoding='utf-8'))
    if manifest.get('abi') != 2 or manifest.get('compiler') != 'Zig 0.13.0 x86_64 Windows':
        raise RuntimeError('Unsupported ViGEm client build manifest')
    if manifest['dll_sha256'] != digest(ROOT / 'vendor/vigem/DS5LightViGEmClient.dll'):
        raise RuntimeError('ViGEm binary/source manifest mismatch; rebuild first')
    actual = {p.relative_to(ROOT).as_posix(): digest(p)
              for p in tree_files(ROOT / 'native/vigem-client')}
    if manifest['source_sha256'] != actual:
        raise RuntimeError('ViGEm source inventory changed; rebuild first')
    for name, expected in actual.items():
        copy = ROOT / 'vendor/vigem/DS5LightClient-source' / Path(name).relative_to('native/vigem-client')
        if not copy.is_file() or digest(copy) != expected:
            raise RuntimeError('ViGEm corresponding source differs from build: ' + name)
    return manifest


def create_snapshot(path):
    validate_vigem()
    snapshot = base.create_snapshot(path)
    snapshot.update(application=APPLICATION, unified_profile=3, extra_inputs=extra_inputs(),
                    rumble_probe_sha256=digest(ROOT/'build/native/RumbleProbe.exe'),
                    helper_build=verify_helper(ROOT, receipt_path=HELPER_RECEIPT))
    Path(path).write_text(json.dumps(snapshot, indent=2), encoding='utf-8')
    return snapshot


def validate_inputs(snapshot):
    if snapshot.get('application') != APPLICATION or snapshot.get('unified_profile') != 3:
        raise ValueError('Missing or unsupported unified build profile')
    base.validate_inputs(snapshot)
    if snapshot.get('rumble_probe_sha256') != digest(ROOT/'build/native/RumbleProbe.exe'):
        raise RuntimeError('USB observation helper changed; rebuild Pad5Light')
    validate_vigem()
    if snapshot.get('helper_build') != verify_helper(ROOT, receipt_path=HELPER_RECEIPT):
        raise RuntimeError('Process capture helper build receipt changed; rebuild Pad5Light')
    if snapshot.get('extra_inputs') != extra_inputs():
        raise RuntimeError('Unified asset/build inputs changed; rebuild Pad5Light')


def frozen_files(folder):
    # App loads this template beside sys.executable at startup, not from _internal.
    paths = [folder / (APPLICATION + '.exe'), folder / 'default_config.json']
    # Frozen inventory is exhaustive, including unexpected bytecode/cache files.
    paths.extend(p for p in (folder / '_internal').rglob('*') if p.is_file())
    return {p.relative_to(folder).as_posix(): digest(p) for p in sorted(paths)}


def record_build(folder):
    folder = Path(folder).resolve()
    snapshot = json.loads((folder / '_internal' / INPUT_NAME).read_text(encoding='utf-8'))
    validate_inputs(snapshot)
    checks = {
        'default_config.json': snapshot['extra_inputs']['default_config.json'],
        '_internal/native/studio_runtime.dll': snapshot['binaries']['build/native/studio_runtime.dll'],
        '_internal/ProcessCapture.exe': snapshot['binaries']['ProcessCapture.exe'],
        '_internal/native/RumbleProbe.exe': snapshot['rumble_probe_sha256'],
    }
    checks.update({'_internal/' + name: expected for name, expected in snapshot['extra_inputs'].items()
                   if name.startswith(('vendor/', 'assets/'))})
    for name, expected in checks.items():
        if digest(folder / name) != expected:
            raise RuntimeError('Frozen unified asset differs from its input: ' + name)
    receipt = dict(schema=1, application=APPLICATION, inputs=snapshot, frozen_files=frozen_files(folder))
    (folder / RECEIPT_NAME).write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    return receipt


def validate_build(folder):
    folder = Path(folder).resolve()
    receipt = json.loads((folder / RECEIPT_NAME).read_text(encoding='utf-8'))
    if receipt.get('schema') != 1 or receipt.get('application') != APPLICATION:
        raise ValueError('Unsupported unified build receipt')
    validate_inputs(receipt['inputs'])
    if frozen_files(folder) != receipt['frozen_files']:
        raise RuntimeError('Frozen application changed after build; rebuild Pad5Light')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('snapshot', 'record', 'verify'))
    parser.add_argument('path', type=Path)
    args = parser.parse_args()
    {'snapshot': create_snapshot, 'record': record_build, 'verify': validate_build}[args.action](args.path)
    print('Unified build provenance:', args.action, 'OK')
