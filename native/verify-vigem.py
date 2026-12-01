"""Verify a reusable Xbox client and its bundled source before packaging."""
import hashlib
import json
from pathlib import Path


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    root = Path(__file__).resolve().parents[1]
    source = root / 'native/vigem-client'
    vendor = root / 'vendor/vigem'
    manifest = json.loads((vendor / 'DS5LightClient-manifest.json').read_text(encoding='utf-8'))
    if manifest['abi'] != 2 or sha256(vendor / 'DS5LightViGEmClient.dll') != manifest['dll_sha256']:
        raise ValueError('Xbox client ABI or DLL hash does not match the manifest')
    sources = {p.relative_to(root).as_posix(): sha256(p) for p in source.rglob('*') if p.is_file()}
    if not sources or sources != manifest['source_sha256']:
        raise ValueError('Xbox client source has changed and requires a native rebuild')
    for path, expected in sources.items():
        published = vendor / 'DS5LightClient-source' / Path(path).relative_to('native/vigem-client')
        if sha256(published) != expected:
            raise ValueError(f'Bundled Xbox client source mismatch: {path}')
    print(f'Verified reusable Xbox client ({len(sources)} source files): {manifest["dll_sha256"]}')


if __name__ == '__main__':
    main()
