"""Package the single-GUI application and its exact corresponding sources."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from package_notices import collect
from unified_routes import HID_MODES
from scripts.unified_build_provenance import APPLICATION, digest, tree_files, validate_build


def source_files():
    # Public source: executable/build inputs, user guides and required notices.
    paths = {p for p in ROOT.glob('*.py') if not p.name.startswith('test_')}
    paths.add(ROOT / 'build_unified.ps1')
    for pattern in ('README*', 'SETUP*', 'CHANGELOG*.md', 'LICENSE*.txt'):
        paths.update(ROOT.glob(pattern))
    paths.update(ROOT / name for name in (
        '.gitattributes', '.gitignore', 'SOURCES.md', 'default_config.json',
        'requirements.txt', 'requirements-build.txt', 'pad5_version_info.txt',
        'DEVICE_SETTINGS_KO.txt', 'REMAPPING_KO.md', 'XBOX_KO.txt',
        'DISTRIBUTION_POLICY_KO.md'))
    for name in ('scripts', 'docs', 'studio-presets', 'licenses', 'native', 'vendor', 'assets'):
        paths.update(tree_files(ROOT / name))
    return sorted(p for p in paths if p.is_file())


def package(folder):
    if sys.flags.optimize:raise RuntimeError('Packaging must run without -O/-OO')
    folder = Path(folder).resolve()
    # Validate before writing notices or describing current source as a prior build.
    receipt = validate_build(folder)
    collect(folder / (APPLICATION + '.exe'), folder / 'THIRD_PARTY')
    for name in ('LICENSE.txt', 'LICENSE_EN.txt', 'SOURCES.md'):
        shutil.copy2(ROOT / name, folder / name)
    shutil.copy2(ROOT / 'docs/QUICK_START.txt', folder / 'START_HERE.txt')
    # The portable default is a template, never a user's runtime config.json.
    shutil.copy2(ROOT / 'default_config.json', folder / 'default_config.json')
    shutil.copytree(ROOT / 'studio-presets', folder / 'studio-presets', dirs_exist_ok=True)
    studio = folder / 'THIRD_PARTY/Studio-derived'
    studio.mkdir(parents=True, exist_ok=True)
    for name in ('MPL-2.0.txt', 'LICENSE-MIT.txt', 'README.md'):
        shutil.copy2(ROOT / 'licenses/Studio-derived' / name, studio / name)
    hid_notices = folder / 'THIRD_PARTY/HID-haptics'
    hid_notices.mkdir(parents=True, exist_ok=True)
    for name in ('openflydigi-MIT.txt', 'switch-haptics-references.txt'):
        shutil.copy2(ROOT / 'licenses' / name, hid_notices / name)
    vigem = folder / 'THIRD_PARTY/DS5Light-ViGEm'
    shutil.copytree(ROOT / 'vendor/vigem/DS5LightClient-notices', vigem, dirs_exist_ok=True)
    for name in ('NOTICE.txt', 'LICENSE-ViGEmClient.txt', 'ViGEmBus-LICENSE.txt', 'DS5LightClient-manifest.json'):
        shutil.copy2(ROOT / 'vendor/vigem' / name, vigem / name)
    bridge = folder / 'THIRD_PARTY/Bridge-reference'
    bridge.mkdir(parents=True, exist_ok=True)
    (bridge / 'README.txt').write_text(
        'DS5BridgeLight reference and implementation boundary\n\n'
        'DS5_Bridge source reference: ba839b5104ffb775a4f20a3f5426be98b387c1a8\n'
        'https://github.com/SundayMoments/DS5_Bridge/tree/ba839b5104ffb775a4f20a3f5426be98b387c1a8\n'
        'Upstream combined firmware/companion: AGPL-3.0-only; original DS5Dongle attribution: MIT.\n'
        'See the pinned upstream LICENSE, NOTICE and per-file notices; no license substitution is made.\n'
        'WDL research reference: afc0f78dca4a1743a948839ac75f4d7059d739c3\n'
        'https://github.com/justinfrankel/WDL/tree/afc0f78dca4a1743a948839ac75f4d7059d739c3\n'
        'WDL resample.cpp retains the Cockos permissive notice (or LGPL v2+ alternative).\n\n'
        'No upstream Bridge firmware, companion, WDL resampler or related UI assets\n'
        'are included in this executable. Local PCM packing, read-only WinUSB STATUS/IDENTITY\n'
        'client and Studio-style PortAudio/WASAPI lifecycle adapters are separate\n'
        'Python code. The Studio-derived pipeline keeps its own MPL/MIT notices.\n'
        'Companion handles control in shared use. Standalone mode uses read-only preflight.\n'
        'Firmware 2.0.1/protocol 1.24, standard DualSense. See the guide for supported modes.\n'
        'No firmware setting writes, complete neutral readback, firmware flush or physical-zero ACK.\n'
        'Self-tests use simulated devices. Compatibility varies with hardware.\n'
        'See docs/USER_GUIDE_EN.md in Pad5Light-source.zip.\n',
        encoding='utf-8')
    (folder / 'MODIFICATIONS.txt').write_text(
        'Pad5Light 1.4.7 (formerly DS5Light), 2026-12-20.\n'
        'Added Companion support, USB mode discovery, Bridge gain boost and input waiting.\n'
        'Added dark mode, a bilingual language menu and automatic capture channel selection.\n'
        'Updated the Tk dashboard, remap and input-test views, contextual help, and battery display.\n'
        'Game presets include independent output settings. New profiles enable PC suppression.\n'
        'Built at the DS5Light author request with Codex assistance.\n'
        'DS5Light public content reference: da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd.\n'
        'Studio-derived DSP base: 76b2e0a762a6b0d73a9d512a68e2282fb29207cb.\n'
        'One GUI selects one active output; switching stops and cleans the old session.\n'
        'Existing Studio PCM path and separate PC Studio-derived XInput path are preserved.\n'
        'Bridge reuses caller-stepped capture/pipeline on its own worker and adds a live host renderer.\n'
        'Companion controls remapping and device configuration. Confirm the audio target before starting.\n'
        'Host cleanup failures retain ownership; firmware/BT tail remains unverified. No fake default.\n'
        'APEX 6 Pro, PBZ, ZZZ and EVA Rei use the dedicated receiver. Experimental game\n'
        'rumble mixing defaults to on for new settings and APEX reset. Older profiles keep\n'
        'their previous choice. Grip boost now reaches 300%. Game reports and waveform\n'
        'output use the openflydigi references credited in SOURCES.md. Windows hardware\n'
        'validation is pending. XInput audio mode does not mix game rumble. Flydigi trigger\n'
        'control is not included.\n'
        'Hardware checks of the Bridge update do not cover every device or this final package.\n'
        'Development addition 2026-12-03: Switch Bluetooth frequency/amplitude output and\n'
        'APEX 6 Pro dedicated-receiver grip waveform output reuse the PC capture and DSP.\n'
        'Explicit selection, protocol preflight, bounded audio queue and retained failed cleanup.\n'
        'No new controller driver or runtime dependency. Hardware compatibility is unverified.\n'
        'Updates from 2026-12-12: shutdown, diagnostics, capture timing, HID cleanup,\n'
        'per-output curves, remap retry selection and ViGEm enumeration checks.\n'
        'Additional changes: capture failure handling, output cancellation, Tk polling,\n'
        'settings conflict detection, multichannel mixing and packaging checks.\n'
        'See docs/USER_GUIDE_EN.md and THIRD_PARTY/HID-haptics for scope and source notices.\n'
        'See START_HERE.txt and Pad5Light-source.zip for scope and build instructions.\n'
        'Original notices and per-file licenses remain in force.\n', encoding='utf-8')
    manifest = []
    with zipfile.ZipFile(folder / 'Pad5Light-source.zip', 'w', zipfile.ZIP_DEFLATED) as archive:
        for source in source_files():
            relative = source.relative_to(ROOT).as_posix()
            archive.write(source, relative)
            manifest.append(dict(file=relative, sha256=digest(source)))
        archive.writestr('SOURCE_MANIFEST.json', json.dumps(manifest, indent=2))
    (folder / 'build-manifest.json').write_text(json.dumps(dict(
        application=APPLICATION, source_files=manifest,
        ds5light_commit='da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd',
        studio_commit='76b2e0a762a6b0d73a9d512a68e2282fb29207cb',
        bridge_reference_commit='ba839b5104ffb775a4f20a3f5426be98b387c1a8',
        wdl_reference_commit='afc0f78dca4a1743a948839ac75f4d7059d739c3',
        bridge_actual_transport_implemented=True, bridge_actual_device_validation=False,
        bridge_contract='companion_audio_only_or_standalone_with_readonly_preflight',
        hid_routes=list(HID_MODES),
        hid_actual_device_validation=False,
        executable_sha256=digest(folder / (APPLICATION + '.exe')),
        native_build=receipt['inputs']['native_build'],
        runtime_input_sources=receipt['inputs']['sources'],
        unified_input_assets=receipt['inputs']['extra_inputs'],
        notices=notice_files(folder)), indent=2), encoding='utf-8')
    verify_package(folder)
    print('Packaged unified notices, corresponding source and manifest:', folder)


def notice_files(folder):
    paths = tree_files(folder / 'THIRD_PARTY') + [folder / 'MODIFICATIONS.txt',
                                                 folder / 'LICENSE.txt', folder / 'LICENSE_EN.txt']
    return {p.relative_to(folder).as_posix(): digest(p) for p in paths}


def verify_package(folder):
    """Verify archived source bytes against both manifest and runtime build inputs."""
    folder = Path(folder).resolve()
    receipt = validate_build(folder)
    manifest = json.loads((folder / 'build-manifest.json').read_text(encoding='utf-8'))
    if manifest['executable_sha256'] != digest(folder / (APPLICATION + '.exe')):
        raise RuntimeError('Packaged executable differs from its manifest')
    if manifest['notices'] != notice_files(folder):
        raise RuntimeError('Packaged third-party notices changed')
    with zipfile.ZipFile(folder / 'Pad5Light-source.zip') as archive:
        entries = manifest['source_files']
        names = [entry['file'] for entry in entries]
        members = archive.namelist()
        if (len(names) != len(set(names)) or len(members) != len(names) + 1
                or set(members) != set(names) | {'SOURCE_MANIFEST.json'}):
            raise RuntimeError('Corresponding source archive inventory mismatch')
        if json.loads(archive.read('SOURCE_MANIFEST.json')) != entries:
            raise RuntimeError('Corresponding source manifests differ')
        actual = {name: hashlib.sha256(archive.read(name)).hexdigest() for name in names}
        if actual != {entry['file']: entry['sha256'] for entry in entries}:
            raise RuntimeError('Corresponding source archive bytes changed')
        for name, expected in receipt['inputs']['sources'].items():
            if actual.get(name) != expected:
                raise RuntimeError('Archived runtime source differs from build: ' + name)
        for name, expected in receipt['inputs']['extra_inputs'].items():
            if actual.get(name) != expected:
                raise RuntimeError('Archived build asset differs from build: ' + name)
    return dict(passed=True, source_files=len(names), notices=len(manifest['notices']),
                executable_sha256=manifest['executable_sha256'])


def portable(folder):
    folder = Path(folder).resolve()
    verify_package(folder)
    # Never sweep a previously launched user's settings or diagnostics into a ZIP.
    allowed = set(validate_build(folder)['frozen_files']) | set(notice_files(folder))
    allowed.update(('Pad5Light-source.zip', 'build-manifest.json', 'build-receipt.json',
                    'SOURCES.md', 'START_HERE.txt'))
    allowed.update(p.relative_to(ROOT).as_posix() for p in tree_files(ROOT / 'studio-presets'))
    if {p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()} != allowed:
        raise RuntimeError('Unexpected portable inventory; use a fresh build folder')
    target = folder.parent / 'Pad5Light-1.4.7-Windows-x64.zip'
    # Keep the previous verified ZIP intact through compression and CRC checks.
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='pad5-zip-') as staging:
        pending = Path(staging) / target.name
        with zipfile.ZipFile(pending, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(folder / name for name in allowed):
                archive.write(path, path.relative_to(folder.parent))
        with zipfile.ZipFile(pending) as archive:
            damaged = archive.testzip()
            if damaged:
                raise RuntimeError('Damaged package member: ' + damaged)
        pending.replace(target)
    print('Portable archive:', target)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--portable', action='store_true')
    args = parser.parse_args()
    package(args.folder)
    if args.portable:
        portable(args.folder)
