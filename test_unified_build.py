"""Unified asset/source binding with fake binaries and temporary paths only."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from scripts import build_provenance as base
from scripts import unified_build_provenance as provenance
from scripts import package_unified


class UnifiedBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / 'dist/DS5Light'
        for module in (base, provenance, package_unified):
            patcher = patch.object(module, 'ROOT', self.root)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, content in {
            'unified_app.py': b'# fake application\n',
            'unified_bridge_backend.py': b'# injected Bridge worker; production blocked\n',
            'bridge_capture_engine.py': b'# caller stepped capture\n',
            'native/studio_runtime.cpp': b'// preserved DSP source\n',
            'native/ProcessCapture.cs': b'// capture source\n',
            'vendor/ds5audio_original.py': b'# vendor PCM source\n',
            'build/native/studio_runtime.dll': b'Studio runtime DLL',
            'ProcessCapture.exe': b'capture helper',
            'native/vigem-client/source.cpp': b'// preserved native client\n',
            'vendor/vigem/DS5LightClient-source/source.cpp': b'// preserved native client\n',
            'vendor/vigem/DS5LightViGEmClient.dll': b'ViGEm client DLL',
            'vendor/hidhide/driver.exe': b'unchanged signed installer fixture',
            'assets/dslight.ico': b'legacy excluded icon',
            'assets/pad5/pad5light.ico': b'new icon fixture',
            'assets/dualsense-ui.png': b'required remap illustration',
            'native/build-vigem.ps1': b'# native build\n',
            'native/package-vigem.py': b'# package\n',
            'build_unified.ps1': b'# build\n',
            'scripts/build_studio_runtime.py': b'# native build\n',
            'scripts/build_provenance.py': b'# base provenance\n',
            'scripts/unified_build_provenance.py': b'# unified provenance\n',
            'scripts/package_unified.py': b'# unified package\n',
            'scripts/build_qa134_helper.py': b'# compile receipt\n',
            'scripts/verify_unified_qa134.py': b'# verify frozen module bytes\n',
            'scripts/bridge_simulation.py': b'# explicit synthetic test fixture\n',
            'pad5_version_info.txt': b'# PE version\n',
            'default_config.json': b'{}',
            'requirements.txt': b'# requirements',
            'requirements-build.txt': b'# build requirements',
        }.items():
            self.write(self.root / name, content)
        native = dict(source_sha256=provenance.digest(self.root / 'native/studio_runtime.cpp'),
                      binary_sha256=provenance.digest(self.root / 'build/native/studio_runtime.dll'),
                      zig='0.13.0')
        self.write_json(self.root / 'build/native/studio_runtime.json', native)
        vigem = dict(abi=2, compiler='Zig 0.13.0 x86_64 Windows',
                     dll_sha256=provenance.digest(self.root / 'vendor/vigem/DS5LightViGEmClient.dll'),
                     source_sha256={'native/vigem-client/source.cpp': provenance.digest(self.root / 'native/vigem-client/source.cpp')})
        self.write_json(self.root / 'vendor/vigem/DS5LightClient-manifest.json', vigem)
        helper = dict(schema=1, ok=True, status='complete', working_directory=str(self.root),
                      source=dict(path='native/ProcessCapture.cs', bytes=(self.root/'native/ProcessCapture.cs').stat().st_size,
                                  sha256=provenance.digest(self.root/'native/ProcessCapture.cs')),
                      output=dict(path='ProcessCapture.exe', bytes=(self.root/'ProcessCapture.exe').stat().st_size,
                                  sha256=provenance.digest(self.root/'ProcessCapture.exe')),
                      compiler=dict(path='fake-csc.exe', bytes=1, sha256='a'*64),
                      command=['fake-csc.exe', '/nologo', '/platform:x64', '/target:exe', '/out:staged.exe',
                               str(self.root/'native/ProcessCapture.cs')])
        self.write_json(self.root / provenance.HELPER_RECEIPT, helper)
        snapshot = provenance.create_snapshot(self.folder / '_internal' / provenance.INPUT_NAME)
        for name in snapshot['extra_inputs']:
            if name.startswith(('vendor/', 'assets/')):
                self.write(self.folder / '_internal' / name, (self.root / name).read_bytes())
        for frozen, source in (('native/studio_runtime.dll', 'build/native/studio_runtime.dll'),
                               ('ProcessCapture.exe', 'ProcessCapture.exe')):
            self.write(self.folder / '_internal' / frozen, (self.root / source).read_bytes())
        self.write(self.folder / 'Pad5Light.exe', b'frozen unified app')
        self.write(self.folder / 'default_config.json', (self.root / 'default_config.json').read_bytes())
        provenance.record_build(self.folder)

    @staticmethod
    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def write_json(self, path, data):
        self.write(path, json.dumps(data).encode())

    def test_records_three_output_sources_assets_and_ui(self):
        receipt = provenance.validate_build(self.folder)
        self.assertEqual(receipt['application'], 'Pad5Light')
        self.assertEqual(receipt['inputs']['unified_profile'], 3)
        self.assertIn('unified_bridge_backend.py', receipt['inputs']['sources'])
        for name in ('_internal/native/studio_runtime.dll', '_internal/ProcessCapture.exe',
                     '_internal/vendor/vigem/DS5LightViGEmClient.dll'):
            self.assertIn(name, receipt['frozen_files'])

    def test_documentation_tests_may_be_updated_without_claiming_code_rebuild(self):
        self.write(self.root / 'status.md', b'new evidence')
        self.write(self.root / 'test_new.py', b'# new test')
        provenance.validate_build(self.folder)

    def test_runtime_change_rejects_packaging_before_notice_writes(self):
        self.write(self.root / 'unified_app.py', b'# changed runtime')
        with patch.object(package_unified, 'collect') as collect:
            with self.assertRaisesRegex(RuntimeError, 'Stale build input'):
                package_unified.package(self.folder)
            collect.assert_not_called()

    def test_added_runtime_module_requires_rebuild(self):
        self.write(self.root / 'new_backend.py', b'# another input')
        with self.assertRaisesRegex(RuntimeError, 'inventory changed'):
            provenance.validate_build(self.folder)

    def test_changed_or_added_assets_require_rebuild(self):
        for name in ('vendor/new-license.txt',
                     'build_unified.ps1', 'default_config.json'):
            path = self.root / name
            old = path.read_bytes() if path.exists() else None
            self.write(path, b'changed')
            with self.subTest(name=name), self.assertRaisesRegex(RuntimeError, 'asset/build inputs changed'):
                provenance.validate_build(self.folder)
            if old is None:
                path.unlink()
            else:
                path.write_bytes(old)

    def test_changed_vigem_dll_requires_native_rebuild(self):
        self.write(self.root / 'vendor/vigem/DS5LightViGEmClient.dll', b'changed')
        with self.assertRaisesRegex(RuntimeError, 'binary/source manifest mismatch'):
            provenance.validate_build(self.folder)

    def test_old_helper_receipt_cannot_validate_new_source_even_with_snapshot_hash(self):
        self.write(self.root/'native/ProcessCapture.cs', b'// changed capture source')
        with self.assertRaisesRegex(RuntimeError, 'Helper source changed'):
            provenance.create_snapshot(self.root/'new.json')

    def test_changed_native_client_source_requires_native_rebuild(self):
        self.write(self.root / 'native/vigem-client/source.cpp', b'changed source')
        with self.assertRaisesRegex(RuntimeError, 'source inventory changed'):
            provenance.create_snapshot(self.root / 'new.json')

    def test_wrong_corresponding_native_source_is_rejected(self):
        self.write(self.root / 'vendor/vigem/DS5LightClient-source/source.cpp', b'wrong copy')
        with self.assertRaisesRegex(RuntimeError, 'corresponding source differs'):
            provenance.validate_build(self.folder)

    def test_changed_frozen_exe_or_assets_require_rebuild(self):
        for name in ('Pad5Light.exe', '_internal/vendor/vigem/DS5LightViGEmClient.dll',
                     '_internal/ProcessCapture.exe'):
            path = self.folder / name
            old = path.read_bytes()
            path.write_bytes(b'changed')
            with self.subTest(name=name), self.assertRaisesRegex(RuntimeError, 'changed after build'):
                provenance.validate_build(self.folder)
            path.write_bytes(old)

    def test_wrong_frozen_vendor_cannot_receive_receipt(self):
        self.write(self.folder / '_internal/vendor/vigem/DS5LightViGEmClient.dll', b'wrong DLL')
        with self.assertRaisesRegex(RuntimeError, 'Frozen unified asset differs'):
            provenance.record_build(self.folder)

    def test_extra_frozen_bytecode_is_not_ignored(self):
        self.write(self.folder / '_internal/__pycache__/unexpected.pyc', b'new bytecode')
        with self.assertRaisesRegex(RuntimeError, 'changed after build'):
            provenance.validate_build(self.folder)

    def test_xinput_receipt_cannot_validate_as_unified(self):
        path = self.folder / provenance.RECEIPT_NAME
        receipt = json.loads(path.read_text())
        receipt.pop('application')
        self.write_json(path, receipt)
        with self.assertRaisesRegex(ValueError, 'Unsupported unified build receipt'):
            provenance.validate_build(self.folder)

    def test_old_two_output_profile_requires_rebuild(self):
        path = self.folder / provenance.RECEIPT_NAME
        receipt = json.loads(path.read_text())
        receipt['inputs']['unified_profile'] = 2
        self.write_json(path, receipt)
        with self.assertRaisesRegex(ValueError, 'unsupported unified build profile'):
            provenance.validate_build(self.folder)

    def packaged_fixture(self):
        receipt = provenance.validate_build(self.folder)
        for name in ('THIRD_PARTY/Bridge-reference/README.txt', 'MODIFICATIONS.txt', 'LICENSE.txt', 'LICENSE_EN.txt'):
            self.write(self.folder / name, ('fixture ' + name).encode())
        inputs = dict(receipt['inputs']['sources'], **receipt['inputs']['extra_inputs'])
        entries = [dict(file=name, sha256=expected) for name, expected in inputs.items()]
        with zipfile.ZipFile(self.folder / 'Pad5Light-source.zip', 'w') as archive:
            for name in inputs:
                archive.write(self.root / name, name)
            archive.writestr('SOURCE_MANIFEST.json', json.dumps(entries))
        self.write_json(self.folder / 'build-manifest.json', dict(
            executable_sha256=provenance.digest(self.folder / 'Pad5Light.exe'),
            source_files=entries, notices=package_unified.notice_files(self.folder)))
        return entries

    def test_archived_runtime_and_notices_are_verified(self):
        entries = self.packaged_fixture()
        result = package_unified.verify_package(self.folder)
        self.assertTrue(result['passed'])
        self.assertEqual(result['source_files'], len(entries))
        self.write(self.folder / 'THIRD_PARTY/Bridge-reference/README.txt', b'wrong notice')
        with self.assertRaisesRegex(RuntimeError, 'notices changed'):
            package_unified.verify_package(self.folder)

    def test_source_archive_with_consistent_but_stale_manifest_is_rejected(self):
        entries = self.packaged_fixture()
        name = 'unified_bridge_backend.py'
        changed = b'# stale Bridge backend'
        import hashlib
        for entry in entries:
            if entry['file'] == name:
                entry['sha256'] = hashlib.sha256(changed).hexdigest()
        with zipfile.ZipFile(self.folder / 'Pad5Light-source.zip', 'w') as archive:
            for entry in entries:
                archive.writestr(entry['file'], changed if entry['file'] == name
                                 else (self.root / entry['file']).read_bytes())
            archive.writestr('SOURCE_MANIFEST.json', json.dumps(entries))
        manifest_path = self.folder / 'build-manifest.json'
        manifest = json.loads(manifest_path.read_text())
        manifest['source_files'] = entries
        self.write_json(manifest_path, manifest)
        with self.assertRaisesRegex(RuntimeError, 'Archived runtime source differs from build'):
            package_unified.verify_package(self.folder)

    def test_source_collection_includes_assets_native_and_vendor_not_user_config(self):
        self.write(self.root / 'config.json', b'private settings')
        names = {p.relative_to(self.root).as_posix() for p in package_unified.source_files()}
        self.assertIn('native/vigem-client/source.cpp', names)
        self.assertIn('assets/pad5/pad5light.ico', names)
        self.assertNotIn('assets/dslight.ico', names)
        self.assertIn('vendor/hidhide/driver.exe', names)
        self.assertNotIn('config.json', names)


if __name__ == '__main__':
    unittest.main()
