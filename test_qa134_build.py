"""Independent mutations of helper receipts and native QA input fingerprints."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scripts import build_qa134_helper as helper
from scripts import run_qa134 as runner
from scripts.verify_qa134_build import source_inventory


class HelperBuildReceiptTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        (self.root/'native').mkdir()
        self.source=self.root/helper.SOURCE;self.source.write_bytes(b'// test capture source\n')
        self.output=self.root/helper.OUTPUT;self.output.write_bytes(b'previous helper')
        self.compiler=self.root/'csc.exe';self.compiler.write_bytes(b'test compiler identity')
        self.frozen=self.root/'frozen.exe'

    def compile_ok(self,command,**kwargs):
        self.assertEqual(kwargs['cwd'],self.root.resolve())
        self.assertTrue(kwargs['check'])
        Path(command[4].removeprefix('/out:')).write_bytes(b'compiled helper from test source')
        return SimpleNamespace(returncode=0)

    def build(self):
        record=helper.build(self.root,self.compiler,run=self.compile_ok)
        self.frozen.write_bytes(self.output.read_bytes())
        return record

    def test_receipt_binds_command_source_output_and_compiler(self):
        record=self.build();checked=helper.verify_receipt(self.root,self.frozen)
        self.assertEqual(checked,record)
        self.assertEqual(record['source']['sha256'],hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(record['compiler']['sha256'],hashlib.sha256(self.compiler.read_bytes()).hexdigest())
        self.assertEqual(record['output']['sha256'],hashlib.sha256(self.frozen.read_bytes()).hexdigest())
        self.assertEqual(record['command'][1:4],['/nologo','/platform:x64','/target:exe'])
        self.compiler.unlink()
        self.assertEqual(helper.verify_receipt(self.root,self.frozen),record)

    def test_separate_receipt_keeps_previous_phase_evidence(self):
        self.build();previous=(self.root/helper.RECEIPT).read_bytes()
        selected=Path('reports/qa-134-final/helper-build.json')
        record=helper.build(self.root,self.compiler,run=self.compile_ok,receipt_path=selected)
        self.assertEqual(helper.verify_receipt(self.root,self.frozen,receipt_path=selected),record)
        self.assertEqual((self.root/helper.RECEIPT).read_bytes(),previous)

    def test_source_change_after_build_is_rejected(self):
        self.build();self.source.write_bytes(b'// changed capture source\n')
        with self.assertRaisesRegex(RuntimeError,'source changed'):helper.verify_receipt(self.root,self.frozen)

    def test_source_and_frozen_binary_changes_are_rejected_independently(self):
        self.build();original=self.output.read_bytes()
        self.output.write_bytes(b'other local helper')
        with self.assertRaisesRegex(RuntimeError,'output changed'):helper.verify_receipt(self.root,self.frozen)
        self.output.write_bytes(original);self.frozen.write_bytes(b'other frozen helper')
        with self.assertRaisesRegex(RuntimeError,'Frozen helper differs'):helper.verify_receipt(self.root,self.frozen)

    def test_failed_compile_invalidates_prior_success_without_replacing_helper(self):
        self.build();previous=self.output.read_bytes()
        def failure(command,**kwargs):raise subprocess.CalledProcessError(1,command)
        with self.assertRaises(subprocess.CalledProcessError):helper.build(self.root,self.compiler,run=failure)
        self.assertEqual(self.output.read_bytes(),previous)
        record=json.loads((self.root/helper.RECEIPT).read_text(encoding='utf-8'))
        self.assertFalse(record['ok']);self.assertEqual(record['status'],'failed')
        with self.assertRaisesRegex(RuntimeError,'No successful'):helper.verify_receipt(self.root,self.frozen)

    def test_source_change_during_compilation_preserves_old_helper_and_blocks_receipt(self):
        self.build();previous=self.output.read_bytes()
        def changed(command,**kwargs):
            result=self.compile_ok(command,**kwargs);self.source.write_bytes(b'new source while compiling');return result
        with self.assertRaisesRegex(RuntimeError,'source changed during'):helper.build(self.root,self.compiler,run=changed)
        self.assertEqual(self.output.read_bytes(),previous)
        with self.assertRaisesRegex(RuntimeError,'No successful'):helper.verify_receipt(self.root,self.frozen)

    def test_success_without_generated_file_cannot_reuse_previous_helper(self):
        self.build();previous=self.output.read_bytes()
        with self.assertRaisesRegex(RuntimeError,'did not produce'):
            helper.build(self.root,self.compiler,run=lambda *a,**kw:SimpleNamespace(returncode=0))
        self.assertEqual(self.output.read_bytes(),previous)
        with self.assertRaisesRegex(RuntimeError,'No successful'):helper.verify_receipt(self.root,self.frozen)

    def test_missing_compiler_invalidates_previous_receipt(self):
        self.build();self.compiler.unlink()
        with self.assertRaises(FileNotFoundError):helper.build(self.root,self.compiler,run=self.compile_ok)
        with self.assertRaisesRegex(RuntimeError,'No successful'):helper.verify_receipt(self.root,self.frozen)

    def test_incomplete_compiler_provenance_is_rejected(self):
        record=self.build();record['compiler']['sha256']='missing'
        (self.root/helper.RECEIPT).write_text(json.dumps(record),encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError,'provenance'):helper.verify_receipt(self.root,self.frozen)


class NativeInputFingerprintTests(unittest.TestCase):
    def test_runtime_helper_and_ignored_native_test_library_are_fingerprinted(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            paths=['vendor/vigem/DS5LightViGEmClient.dll','ProcessCapture.exe',
                   'work/native_toolchain/DS5LightViGEmClient-test.dll']
            for name in paths:
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'original')
            ignored=root/'work/unrelated-cache.dll';ignored.write_bytes(b'cache')
            with patch.object(runner,'ROOT',root):
                before=runner.fingerprint()
                self.assertEqual(set(before),set(paths))
                for name in paths:
                    path=root/name;path.write_bytes(b'changed')
                    after=runner.fingerprint();self.assertNotEqual(after[name],before[name])
                    path.write_bytes(b'original')
                self.assertEqual(runner.fingerprint(),before)


class GitlessSourceInventoryTests(unittest.TestCase):
    def test_source_zip_inventory_keeps_sources_assets_and_generated_runtime_only(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            retained=['app.py','native/ProcessCapture.cs','ProcessCapture.exe',
                      'vendor/vigem/client.dll','assets/dslight.ico','.gitignore','docs/qa.md']
            excluded=['.venv/Lib/old.py','work/native_toolchain/test.dll','reports/result.json',
                      'build/app.py','dist-qa/DS5Light.exe','__pycache__/app.pyc','loose.pyc','DS5Light.spec']
            for name in retained+excluded:
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(name.encode())
            # There is no Git repository or requirement for a Git executable.
            expected={name:hashlib.sha256(name.encode()).hexdigest() for name in retained}
            self.assertEqual(source_inventory(root),expected)
            (root/'.git').mkdir();(root/'.git/HEAD').write_text('unrelated metadata')
            self.assertEqual(source_inventory(root),expected)


if __name__=='__main__':unittest.main()
