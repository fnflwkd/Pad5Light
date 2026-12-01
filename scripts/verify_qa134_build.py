"""Verify the frozen QA build against its actual source and generated inputs."""
import argparse
import hashlib
import json
import marshal
import os
from pathlib import Path
from types import CodeType
import pefile
from PyInstaller.archive.readers import CArchiveReader
try:
    from .build_qa134_helper import verify_receipt
except ImportError:  # Direct script execution.
    from build_qa134_helper import verify_receipt

ROOT = Path(__file__).resolve().parents[1]
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def normalized(code):
    return code.replace(co_filename='<source>', co_consts=tuple(normalized(c) if isinstance(c, CodeType) else c for c in code.co_consts))
def check(value, message):
    if not value:
        raise RuntimeError(message)
def source_inventory(root):
    root=Path(root).resolve()
    if not root.is_dir():raise RuntimeError('Source directory is missing')
    excluded={'.git','.venv','work','reports','build','__pycache__'}
    files={}
    def failed(error):raise error
    for current,directories,names in os.walk(root,topdown=True,onerror=failed,followlinks=False):
        directories[:]=sorted(name for name in directories
                              if name.casefold() not in excluded and not name.casefold().startswith('dist'))
        for name in directories:
            path=Path(current)/name
            if path.is_symlink() or path.is_junction():raise RuntimeError('Linked source directory: '+str(path))
        for name in sorted(names):
            path=Path(current)/name
            if name.casefold() in excluded or path.suffix.casefold() in {'.pyc','.spec'}:continue
            if path.is_symlink():raise RuntimeError('Linked source file: '+str(path))
            files[path.relative_to(root).as_posix()]=sha(path)
    return files

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('built', type=Path)
    parser.add_argument('--report-dir', type=Path, default=Path('reports/qa-134'))
    args=parser.parse_args()
    built=args.built.resolve(); exe=built/'DS5Light.exe'; internal=built/'_internal'
    archive=CArchiveReader(str(exe)); pyz=archive.open_embedded_archive('PYZ.pyz')
    required=json.loads((ROOT/'scripts/qa134-runtime-modules.json').read_text(encoding='utf-8-sig'))
    present={p.stem for p in ROOT.glob('*.py') if p.stem in pyz.toc}|{'app'}
    check(set(required)<=present, 'A baseline runtime module is missing')
    for module in sorted(present):
        code=marshal.loads(archive.extract('app')) if module=='app' else pyz.extract(module)
        expected=compile((ROOT/(module+'.py')).read_bytes(), module+'.py', 'exec', optimize=0)
        check(normalized(code)==normalized(expected), 'Frozen source mismatch: '+module)
    pe=pefile.PE(str(exe))
    check(pe.FILE_HEADER.Machine==0x8664 and pe.OPTIONAL_HEADER.Subsystem==2, 'Expected Windows x64 GUI EXE')
    fixed=pe.VS_FIXEDFILEINFO[0]
    check(fixed.FileVersionMS==fixed.ProductVersionMS==0x10003 and fixed.FileVersionLS==fixed.ProductVersionLS==0x40000, 'Version must remain 1.3.4')
    for relative in ('ProcessCapture.exe', 'vendor/vigem/DS5LightViGEmClient.dll'):
        check((ROOT/relative).read_bytes()==(internal/relative).read_bytes(), 'Frozen binary differs: '+relative)
        check(pefile.PE(str(internal/relative), fast_load=True).FILE_HEADER.Machine==0x8664, 'Non-x64 binary: '+relative)
    helper_receipt=verify_receipt(ROOT, internal/'ProcessCapture.exe', receipt_path=args.report_dir/'helper-build.json')
    manifest=json.loads((internal/'vendor/vigem/DS5LightClient-manifest.json').read_text(encoding='utf8'))
    check(manifest['abi']==2 and manifest['dll_sha256']==sha(internal/'vendor/vigem/DS5LightViGEmClient.dll'), 'Native ABI/hash mismatch')
    for relative,digest in manifest['source_sha256'].items():
        check(sha(ROOT/relative)==digest, 'Native source changed after build: '+relative)
        suffix=Path(relative).relative_to('native/vigem-client')
        check(sha(internal/'vendor/vigem/DS5LightClient-source'/suffix)==digest, 'Missing corresponding source: '+relative)
    for folder in ('assets', 'vendor'):
        for p in (ROOT/folder).rglob('*'):
            if p.is_file():
                check(sha(p)==sha(internal/p.relative_to(ROOT)), 'Frozen resource differs: '+str(p))
    for name in ('default_config.json', 'CHANGELOG_134.txt', 'LICENSE.txt', 'LICENSE_EN.txt', 'SOURCES.md'):
        check(sha(ROOT/name)==sha(built/name), 'Packaged document/config differs: '+name)
    check(not any(built.rglob('*-test.dll')), 'Test DLL must not ship')
    check((built/'THIRD_PARTY/Python-LICENSE.txt').is_file(), 'Python license missing')
    check((built/'THIRD_PARTY/manifest.json').is_file(), 'Dependency notices missing')
    sources=source_inventory(ROOT)
    tree=hashlib.sha256(json.dumps(sources,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    artifacts={p.relative_to(built).as_posix():{'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(built.rglob('*')) if p.is_file()}
    result={'ok':True,'version':'1.3.4','flavor':'local QA correction; not a published release','runtime_modules':sorted(present),'native_inputs':manifest,'source_tree_sha256':tree,'source_sha256':sources,'artifacts':artifacts,'helper_build':helper_receipt,'helper_source_sha256':sha(ROOT/'native/ProcessCapture.cs'),'helper_sha256':sha(ROOT/'ProcessCapture.exe'),'exe_sha256':sha(exe),'exe_bytes':exe.stat().st_size}
    report=ROOT/args.report_dir/'build-verification.json'
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(f'PASS: {len(present)} frozen modules, {len(manifest["source_sha256"])} native inputs, {len(artifacts)} package files; source tree {tree}')
    print('EXE SHA-256:',sha(exe))
if __name__=='__main__':
    main()

