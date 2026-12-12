"""Compile the process-capture helper with a receipt bound to its actual input."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = Path('reports/qa-134/helper-build.json')
SOURCE = Path('native/ProcessCapture.cs')
OUTPUT = Path('ProcessCapture.exe')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_receipt(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def build(root, compiler, *, run=subprocess.run, receipt_path=RECEIPT):
    root = Path(root).resolve()
    compiler = Path(compiler).resolve()
    source, output, receipt = root/SOURCE, root/OUTPUT, root/receipt_path
    # Invalidate a prior success before checking tools or invoking the compiler.
    receipt.unlink(missing_ok=True)
    record = {'schema': 1, 'ok': False, 'status': 'preparing',
              'started_utc': datetime.now(timezone.utc).isoformat()}
    write_receipt(receipt, record)
    try:
        record.update(source={'path': SOURCE.as_posix(), 'bytes': source.stat().st_size, 'sha256': sha(source)},
                      compiler={'path': str(compiler), 'bytes': compiler.stat().st_size, 'sha256': sha(compiler)},
                      working_directory='.')
        (root/'work').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='qa134-helper-', dir=root/'work') as folder:
            staged = Path(folder)/OUTPUT
            command = [str(compiler), '/nologo', '/platform:x64', '/target:exe',
                       '/out:'+str(staged.relative_to(root)), str(SOURCE)]
            record.update(status='compiling', command=command)
            write_receipt(receipt, record)
            completed = run(command, cwd=root, check=True)
            if completed.returncode:
                raise RuntimeError('Process capture compiler returned a failure')
            if sha(source) != record['source']['sha256']:
                raise RuntimeError('Process capture source changed during compilation')
            if not staged.is_file() or staged.stat().st_size == 0:
                raise RuntimeError('Compiler did not produce a process capture helper')
            digest, size = sha(staged), staged.stat().st_size
            os.replace(staged, output)
            if sha(source) != record['source']['sha256'] or sha(output) != digest:
                raise RuntimeError('Process capture input/output changed before receipt')
            record.update(ok=True, status='complete',
                          output={'path': OUTPUT.as_posix(), 'bytes': size, 'sha256': digest},
                          completed_utc=datetime.now(timezone.utc).isoformat())
            write_receipt(receipt, record)
        return record
    except BaseException as exc:
        record.update(ok=False, status='failed', error=str(exc))
        write_receipt(receipt, record)
        raise


def verify_receipt(root, frozen_helper=None, *, receipt_path=RECEIPT):
    root = Path(root)
    try:
        record = json.loads((root/receipt_path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise RuntimeError('Helper build receipt is missing or unreadable') from exc
    if record.get('schema') != 1 or record.get('ok') is not True or record.get('status') != 'complete':
        raise RuntimeError('No successful helper build receipt')
    for key, relative in (('source', SOURCE), ('output', OUTPUT)):
        entry = record.get(key, {})
        path = root/relative
        if (entry.get('path') != relative.as_posix() or not path.is_file()
                or entry.get('bytes') != path.stat().st_size or entry.get('sha256') != sha(path)):
            raise RuntimeError('Helper '+key+' changed after compilation')
    compiler = record.get('compiler', {})
    digest = compiler.get('sha256', '')
    command = record.get('command', [])
    if (not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest)
            or not isinstance(compiler.get('path'), str) or not compiler['path']
            or type(compiler.get('bytes')) is not int or compiler['bytes'] <= 0
            or not isinstance(command, list) or len(command) != 6
            or command[:4] != [compiler['path'], '/nologo', '/platform:x64', '/target:exe']
            or not isinstance(command[4], str) or not command[4].startswith('/out:')
            or command[5] != str(Path(record.get('working_directory', ''))/SOURCE)):
        raise RuntimeError('Helper compiler provenance is incomplete')
    # The compiler need not be installed on a verification-only PC. Its bytes at
    # build time remain recorded; the source and output must still match now.
    if frozen_helper is not None and sha(Path(frozen_helper)) != record['output']['sha256']:
        raise RuntimeError('Frozen helper differs from the recorded compilation')
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--compiler', type=Path, default=Path(os.environ.get('WINDIR', r'C:\Windows'))/'Microsoft.NET/Framework64/v4.0.30319/csc.exe')
    parser.add_argument('--receipt', type=Path, default=RECEIPT)
    args = parser.parse_args()
    result = build(ROOT, args.compiler, receipt_path=args.receipt)
    print('ProcessCapture build receipt:', ROOT/args.receipt)
    print('ProcessCapture SHA-256:', result['output']['sha256'])


if __name__ == '__main__':
    main()
