"""Shared offline-test metadata; contains no DSP implementation."""
import hashlib
import os
from pathlib import Path
import subprocess

if not __debug__:
    raise RuntimeError('Offline validation requires assertions: do not use Python -O/-OO')

ROOT=Path(__file__).resolve().parents[1]
ZIG=ROOT/'work/native_toolchain/zig-windows-x86_64-0.13.0/zig.exe'
FIELDS=['fl','fr','env_l','env_r'] + [f'pole{p}_{c}' for p in range(1,5) for c in 'lr'] + ['a','release']
FIELDS += [f'{field}_{c}' for field in ('xo1','xo2','envlo','envhi','lo','hi','use_env') for c in 'lr'] + ['xo_a']


def compiler_environment():
    """Keep compiler caches in the workspace and enforce the documented toolchain."""
    version = subprocess.check_output([str(ZIG), 'version'], text=True).strip()
    if version != '0.13.0':
        raise RuntimeError('Expected pinned Zig 0.13.0, found ' + version)
    environment = os.environ.copy()
    environment['ZIG_GLOBAL_CACHE_DIR'] = str(ROOT / 'work/zig-cache-global')
    environment['ZIG_LOCAL_CACHE_DIR'] = str(ROOT / 'work/zig-cache-local')
    return environment


def fingerprints(files):
    # Include transitive local harness definitions so old evidence cannot appear
    # current after a protocol/I/O helper change.
    paths=set(files)|{'scripts/validation_support.py','tests/reference/studio/probe_io.h'}
    return {p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in sorted(paths)}
