"""Build the hardware-independent Studio analysis DLL with the pinned Zig toolchain."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ZIG = ROOT / 'work/native_toolchain/zig-windows-x86_64-0.13.0/zig.exe'
SOURCE = ROOT / 'native/studio_runtime.cpp'
DEFAULT_OUTPUT = ROOT / 'build/native/studio_runtime.dll'


def build(output=DEFAULT_OUTPUT, *, source=SOURCE):
    output = Path(output).resolve()
    if not ZIG.is_file():
        raise FileNotFoundError(f'Pinned Zig 0.13.0 missing: {ZIG}')
    version = subprocess.check_output([str(ZIG), 'version'], text=True).strip()
    if version != '0.13.0':
        raise RuntimeError(f'Expected pinned Zig 0.13.0, found {version}')
    output.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env['ZIG_GLOBAL_CACHE_DIR'] = str(ROOT / 'work/zig-cache-global')
    env['ZIG_LOCAL_CACHE_DIR'] = str(ROOT / 'work/zig-cache-local')
    command = [str(ZIG), 'c++', '-std=c++17', '-O2', '-shared', '-nostdlib++',
               '-fno-fast-math', '-ffp-contract=off', str(source), '-o', str(output)]
    subprocess.run(command, cwd=ROOT, env=env, check=True)
    metadata = {
        'source': str(source.relative_to(ROOT)),
        'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'binary_sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
        'zig': version,
        'command': command,
    }
    output.with_suffix('.json').write_text(json.dumps(metadata, indent=2) + '\n',
                                          encoding='utf-8')
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--with-reference', action='store_true',
                        help='also build the isolated waveform host test reference')
    args = parser.parse_args()
    print(build(args.output))
    if args.with_reference:
        print(build(DEFAULT_OUTPUT.with_name('studio_waveform_reference.dll'),
                    source=ROOT / 'tests/reference/studio/waveform_reference.cpp'))
