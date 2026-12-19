"""Verify actual frozen modules, Pad5Light PE identity/version and unified build inputs."""
import argparse
import json
import marshal
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pefile
from PyInstaller.archive.readers import CArchiveReader
from scripts.unified_build_provenance import validate_build, digest
from types import CodeType


def normalized(code):
    return code.replace(co_filename='<source>', co_consts=tuple(normalized(c) if isinstance(c, CodeType) else c for c in code.co_consts))
def check(value, message):
    if not value:
        raise RuntimeError(message)


def verify(folder):
    folder = Path(folder).resolve()
    receipt = validate_build(folder)
    exe = folder/'Pad5Light.exe'
    archive = CArchiveReader(str(exe))
    pyz = archive.open_embedded_archive('PYZ.pyz')
    # Every top-level Python module ships in the app except the notice generator.
    required = {p.stem for p in ROOT.glob('*.py') if p.name != 'package_notices.py'}
    present = {p.stem for p in ROOT.glob('*.py') if p.stem in pyz.toc} | {'unified_app'}
    check(required <= present, 'Required runtime modules absent: '+str(sorted(required-present)))
    for module in sorted(present):
        code = marshal.loads(archive.extract(module)) if module == 'unified_app' else pyz.extract(module)
        expected = compile((ROOT/(module+'.py')).read_bytes(), module+'.py', 'exec', optimize=0)
        check(normalized(code) == normalized(expected), 'Frozen code differs: '+module)
    check('scripts.bridge_simulation' in pyz.toc, 'Missing explicit Bridge self-test fixture')
    expected_fixture = compile((ROOT/'scripts/bridge_simulation.py').read_bytes(),
                               'scripts/bridge_simulation.py', 'exec', optimize=0)
    check(normalized(pyz.extract('scripts.bridge_simulation')) == normalized(expected_fixture),
          'Frozen Bridge self-test fixture differs from source')
    pe = pefile.PE(str(exe))
    check(pe.FILE_HEADER.Machine == 0x8664 and pe.OPTIONAL_HEADER.Subsystem == 2, 'Expected x64 Windows GUI')
    fixed = pe.VS_FIXEDFILEINFO[0]
    check(fixed.FileVersionMS == fixed.ProductVersionMS == 0x10004
          and fixed.FileVersionLS == fixed.ProductVersionLS == 0x70000, 'Expected Pad5Light 1.4')
    strings = {}
    for group in pe.FileInfo:
        for info in group:
            for table in getattr(info, 'StringTable', []):
                strings.update(table.entries)
    check(strings.get(b'ProductName') == b'Pad5Light'
          and strings.get(b'OriginalFilename') == b'Pad5Light.exe'
          and strings.get(b'ProductVersion') == b'1.4.7', 'Incorrect product identity')
    check(not (fixed.FileFlags & 2), 'Unexpected prerelease flag')
    resource_ids = {entry.id for entry in pe.DIRECTORY_ENTRY_RESOURCE.entries}
    check({3, 14} <= resource_ids, 'Missing executable icon resources')
    check(not any(folder.rglob('*-test.dll')), 'Do not distribute test DLLs')
    return dict(passed=True, version='1.4.7', flavor='Studio/Bridge/XInput/Switch BT/APEX6 Pro unified GUI',
                hid_routes_actual_device_validation=False,
                bridge_actual_transport_implemented=True, bridge_actual_device_validation=False,
                bridge_production_start='companion_audio_only_or_standalone_with_readonly_preflight',
                executable_sha256=digest(exe), executable_bytes=exe.stat().st_size,
                frozen_modules=sorted(present), frozen_files_checked=len(receipt['frozen_files']),
                runtime_sources=receipt['inputs']['sources'], helper_build=receipt['inputs']['helper_build'],
                actual_controller_validation=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    parser.add_argument('--report', type=Path, default=ROOT/'reports/unified-build/final-build-verification.json')
    args = parser.parse_args()
    if sys.flags.optimize:raise SystemExit('Verification must run without -O/-OO')
    result = verify(args.folder)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print('PASS:', len(result['frozen_modules']), 'frozen modules;', result['frozen_files_checked'], 'frozen files')
    print('EXE SHA256:', result['executable_sha256'])


if __name__ == '__main__':
    main()
