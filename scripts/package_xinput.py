"""Bundle notices and corresponding source alongside the local experimental build."""
import hashlib
import argparse
import json
from pathlib import Path
import shutil
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from package_notices import collect
from scripts.build_provenance import validate_build


def package(folder):
    folder = Path(folder).resolve()
    # Never describe an older executable using the current checkout's sources.
    # The receipt and embedded input snapshot are created only by the build.
    receipt = validate_build(folder)
    collect(folder / 'XInputLight.exe', folder / 'THIRD_PARTY')
    for name in ('LICENSE.txt', 'LICENSE_EN.txt', 'SOURCES.md', 'XINPUTLIGHT_README.md'):
        shutil.copy2(ROOT / name, folder / name)
    studio = folder / 'THIRD_PARTY' / 'Studio-derived'
    studio.mkdir(parents=True, exist_ok=True)
    for name in ('MPL-2.0.txt', 'LICENSE-MIT.txt', 'README.md'):
        shutil.copy2(ROOT / 'tests/reference/studio' / name, studio / name)
    (folder / 'MODIFICATIONS.txt').write_text(
        'XInputLight experimental modification, 2026-12-01.\n'
        'Developed in this workspace with Codex assistance at the project owner request.\n'
        'Based on DS5Light da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd and\n'
        'Studio audio DSP 76b2e0a762a6b0d73a9d512a68e2282fb29207cb.\n'
        'This is not an official or endorsed release of either upstream project.\n'
        'Modifications: reusable PC adapter, native Studio DSP, XInput capture/output\n'
        'coordinator, experimental motor conversion, GUI, tests and build scripts.\n'
        'Corresponding source and build instructions are in XInputLight-source.zip.\n'
        'Existing source notices and per-file licenses continue to apply.\n', encoding='utf-8')
    sources = set(ROOT.glob('*.py'))
    sources.update(ROOT.glob('*.ps1'))
    sources.update(ROOT.glob('requirements*.txt'))
    sources.update(ROOT / name for name in ('AGENTS.md', 'status.md', 'LICENSE.txt', 'LICENSE_EN.txt',
                                          'SOURCES.md', 'XINPUTLIGHT_README.md', 'default_config.json'))
    for directory in ('scripts', 'docs', 'tests', 'studio-presets', 'licenses'):
        sources.update(p for p in (ROOT / directory).rglob('*') if p.is_file()
                       and '__pycache__' not in p.parts and p.suffix not in ('.pyc', '.dll', '.exe'))
    sources.update((ROOT / 'vendor').glob('*.py'))
    sources.update((ROOT / 'vendor').glob('*.txt'))
    sources.update((ROOT / 'native').glob('*.cs'))
    sources.add(ROOT / 'native/studio_runtime.cpp')
    manifest = []
    with zipfile.ZipFile(folder / 'XInputLight-source.zip', 'w', zipfile.ZIP_DEFLATED) as archive:
        for source in sorted(sources):
            relative = source.relative_to(ROOT).as_posix()
            archive.write(source, relative)
            manifest.append(dict(file=relative, sha256=hashlib.sha256(source.read_bytes()).hexdigest()))
        archive.writestr('SOURCE_MANIFEST.json', json.dumps(manifest, indent=2))
    (folder / 'build-manifest.json').write_text(json.dumps(dict(
        ds5light_commit='da5a9d8ebcc2eb517c09a3a6ce0f7eaf1b0273dd',
        studio_commit='76b2e0a762a6b0d73a9d512a68e2282fb29207cb',
        source_files=manifest,
        executable_sha256=hashlib.sha256((folder / 'XInputLight.exe').read_bytes()).hexdigest(),
        native_build=receipt['inputs']['native_build'],
        runtime_input_sources=receipt['inputs']['sources']), indent=2), encoding='utf-8')
    print('Packaged notices, corresponding source and build manifest:', folder)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--portable', action='store_true')
    args = parser.parse_args()
    package(args.folder)
    if args.portable:
        folder = args.folder.resolve()
        target = folder.parent / 'XInputLight-Windows-x64.zip'
        with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(folder.rglob('*')):
                if path.is_file():
                    archive.write(path, path.relative_to(folder.parent))
        with zipfile.ZipFile(target) as archive:
            damaged = archive.testzip()
            if damaged:
                raise RuntimeError('Damaged package member: ' + damaged)
        print('Portable archive:', target)
