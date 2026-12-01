"""Artifact/source binding checks using temporary fake binaries, no compiler/UI."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import build_provenance as provenance
from scripts import package_xinput
from scripts import validation_support
import os


class CompilerEnvironmentTests(unittest.TestCase):
    def test_workspace_caches_without_mutating_parent_environment(self):
        before = dict(os.environ)
        with patch.object(validation_support.subprocess, 'check_output', return_value='0.13.0\n'):
            child = validation_support.compiler_environment()
        self.assertEqual(dict(os.environ), before)
        self.assertEqual(child['ZIG_GLOBAL_CACHE_DIR'], str(validation_support.ROOT / 'work/zig-cache-global'))
        self.assertEqual(child['ZIG_LOCAL_CACHE_DIR'], str(validation_support.ROOT / 'work/zig-cache-local'))

    def test_wrong_compiler_version_is_rejected(self):
        with patch.object(validation_support.subprocess, 'check_output', return_value='0.14.0\n'):
            with self.assertRaisesRegex(RuntimeError, 'Expected pinned Zig'):
                validation_support.compiler_environment()


class BuildProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / 'dist/XInputLight'
        self.root_patch = patch.object(provenance, 'ROOT', self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        for name, data in {
            'main.py': b'answer=42\n', 'native/studio_runtime.cpp': b'// native source\n',
            'native/ProcessCapture.cs': b'// capture source\n',
            'vendor/ds5audio_original.py': b'// preserved vendor\n',
            'build/native/studio_runtime.dll': b'new native DLL', 'ProcessCapture.exe': b'capture EXE',
        }.items():
            self.write(self.root / name, data)
        self.write(self.root / 'build/native/studio_runtime.json', json.dumps(dict(
            source_sha256=provenance.digest(self.root / 'native/studio_runtime.cpp'),
            binary_sha256=provenance.digest(self.root / 'build/native/studio_runtime.dll'),
            zig='0.13.0')).encode())
        snapshot = self.folder / '_internal' / provenance.INPUT_NAME
        provenance.create_snapshot(snapshot)
        for frozen, original in (
            ('native/studio_runtime.dll', 'build/native/studio_runtime.dll'),
            ('ProcessCapture.exe', 'ProcessCapture.exe'),
            ('vendor/ds5audio_original.py', 'vendor/ds5audio_original.py'),
        ):
            self.write(self.folder / '_internal' / frozen, (self.root / original).read_bytes())
        self.write(self.folder / 'XInputLight.exe', b'frozen Python executable')
        provenance.record_build(self.folder)

    @staticmethod
    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def test_recorded_build_verifies_and_documentation_may_change(self):
        self.write(self.root / 'status.md', b'new verification evidence')
        self.write(self.root / 'test_example.py', b'# new tests do not change the executable')
        receipt = provenance.validate_build(self.folder)
        self.assertIn('main.py', receipt['inputs']['sources'])
        self.assertIn('_internal/native/studio_runtime.dll', receipt['frozen_files'])

    def test_changed_runtime_source_rejects_stale_repackaging_before_writes(self):
        self.write(self.root / 'main.py', b'answer=43\n')
        with patch.object(package_xinput, 'collect') as notices:
            with self.assertRaisesRegex(RuntimeError, 'Stale build input'):
                package_xinput.package(self.folder)
            notices.assert_not_called()

    def test_added_runtime_module_requires_rebuild(self):
        self.write(self.root / 'new_runtime.py', b'added=True\n')
        with self.assertRaisesRegex(RuntimeError, 'inventory changed'):
            provenance.validate_build(self.folder)

    def test_rebuilt_dll_cannot_be_paired_with_old_frozen_app(self):
        self.write(self.root / 'build/native/studio_runtime.dll', b'changed native DLL')
        with self.assertRaisesRegex(RuntimeError, 'Stale build input'):
            provenance.validate_build(self.folder)

    def test_frozen_executable_or_dependency_changes_are_detected(self):
        for name in ('XInputLight.exe', '_internal/native/studio_runtime.dll'):
            path = self.folder / name
            old = path.read_bytes()
            path.write_bytes(b'changed')
            with self.assertRaisesRegex(RuntimeError, 'changed after build'):
                provenance.validate_build(self.folder)
            path.write_bytes(old)

    def test_wrong_asset_is_rejected_when_recording_build(self):
        self.write(self.folder / '_internal/vendor/ds5audio_original.py', b'wrong vendor')
        with self.assertRaisesRegex(RuntimeError, 'Frozen asset differs'):
            provenance.record_build(self.folder)

    def test_notice_environment_must_match_build(self):
        with patch.object(provenance, 'version', return_value='unexpected-version'):
            with self.assertRaisesRegex(RuntimeError, 'dependency changed'):
                provenance.validate_build(self.folder)

    def test_native_metadata_must_match_source_before_snapshot(self):
        self.write(self.root / 'native/studio_runtime.cpp', b'changed native source')
        with self.assertRaisesRegex(RuntimeError, 'Native source/build manifest mismatch'):
            provenance.create_snapshot(self.root / 'another-snapshot.json')


if __name__ == '__main__':
    unittest.main()
