"""Delta qualification, exact recovery and transparent distribution."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import package_test_release as packaging


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DeltaReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.baseline, self.source, self.target = [self.folder / p for p in ('baseline', 'source', 'target')]
        initial = {
            'pyproject.toml': b'[project]\nversion="0.11.0"\n',
            'run_studio.py': b'# existing launcher\n',
            'src/lion_studio/server.py': b'VALUE = 11\r\n',
            'src/lion_studio/communication_devices.py': b'R11 = True\n',
            'src/lion_studio/web/source-explorer.js': b'// before\r\n',
            'APPLY_R11.ps1': b'# old wrapper remains installed\n',
            'reports/r9_2/history.ps1': b'# old report remains installed\n',
            'README.md': b'Before\n',
            'docs/R11_REFERENCE.md': b'Published canonical reference\n',
            'install_upgrade.py': (ROOT / 'install_upgrade.py').read_bytes(),
        }
        for name, raw in initial.items():
            self.write(self.baseline / name, raw)
        self.write(self.baseline / 'MANIFEST.json', packaging.encoded({
            'schema': 'lion.polyhedral.studio.release/v2', 'version': '0.11.0',
            'files': {name: packaging.sha(raw) for name, raw in initial.items()}}))
        shutil.copytree(self.baseline, self.source)
        shutil.copytree(self.baseline, self.target)
        self.write(self.source / 'pyproject.toml', b'[project]\nversion="0.12.0rc1"\n')
        self.write(self.source / 'src/lion_studio/server.py', b'VALUE = 12\n')
        self.write(self.source / 'src/lion_studio/web/source-explorer.js', b'// fixed\n')
        self.write(self.source / 'src/lion_studio/new_module.py', b'NEW = True\n')
        self.write(self.source / 'README.md', b'Candidate\n')
        launcher = Path('archive/releases/installers/APPLY_R12_RC1.py')
        self.write(self.source / launcher, (ROOT / launcher).read_bytes())
        self.write(self.source / 'reports/r12/validation.json', b'{"offline":true}\n')
        self.private = {'workspace/operator.sqlite3': b'private db', '.venv/private': b'venv',
                        '.git/HEAD': b'user git', 'docs/operator-notes.md': b'user notes'}
        for name, raw in self.private.items():
            self.write(self.target / name, raw)
            self.write(self.source / name, raw)
        self.output = self.folder / 'R12.zip'
        packaging.build_delta(self.source, self.baseline, [], self.output, baseline_archive_sha256='a' * 64)
        self.package = self.folder / 'unpacked'
        with zipfile.ZipFile(self.output) as archive:
            archive.extractall(self.package)
        self.package /= packaging.PREFIX.rstrip('/')
        self.installer = load('delta_installer_test', self.package / 'install_upgrade.py')
        with mock.patch.dict(sys.modules, {'install_upgrade': self.installer}):
            self.entry = load('delta_entry_test', self.package / 'APPLY_R12_RC1.py')

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def write(path, raw):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    @staticmethod
    def snapshot(root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file() and '__pycache__' not in p.parts}

    def call(self, apply=False):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.installer.install(self.target, apply=apply)

    def test_plan_readonly_and_current_delta_only(self):
        before = self.snapshot(self.target)
        self.assertEqual(self.call()['mode'], 'PLAN')
        self.assertEqual(before, self.snapshot(self.target))
        self.assertFalse((self.target / '.lion-upgrade-backups').exists())
        shipped = self.snapshot(self.package)
        self.assertNotIn('APPLY_R11.ps1', shipped)
        self.assertNotIn('reports/r9_2/history.ps1', shipped)
        self.assertFalse(any(p.startswith(('workspace/', '.git/', '.venv/')) for p in shipped))
        manifest = json.loads(shipped['MANIFEST.json'])
        self.assertEqual(manifest['distribution_profile'], 'DELTA_FOR_EXISTING_R11')
        self.assertEqual(set(manifest['payload_files']), set(shipped) - {'UPGRADE_MANIFEST.json'})
        self.assertIn('APPLY_R11.ps1', manifest['files'])

    def test_full_deployment_manifest_exact_rollback_and_idempotence(self):
        before = self.snapshot(self.target)
        result = self.call(apply=True)
        manifest = json.loads((self.target / 'MANIFEST.json').read_text())
        for name, fingerprint in manifest['files'].items():
            self.assertEqual(packaging.sha((self.target / name).read_bytes()), fingerprint, name)
        for name, raw in self.private.items():
            self.assertEqual((self.target / name).read_bytes(), raw)
        self.assertEqual(self.call(apply=True)['files_to_write'], 0)
        backup = Path(result['backup'])
        journal = json.loads((backup / 'restore.json').read_text())
        self.assertTrue(journal['completed'])
        for item in journal['files']:
            if item['before'] is not None:
                self.assertEqual((backup / 'files' / item['path']).read_bytes(), before[item['path']])
        with contextlib.redirect_stdout(io.StringIO()):
            self.installer.rollback(backup, apply=True)
            self.assertEqual(self.installer.rollback(backup, apply=True)['files_to_write'], 0)
        restored = {name: raw for name, raw in self.snapshot(self.target).items()
                    if not name.startswith('.lion-upgrade-backups/')}
        self.assertEqual(restored, before)

    def test_unknown_source_edit_refuses_without_writes(self):
        self.write(self.target / 'src/lion_studio/server.py', b'operator edit\n')
        before = self.snapshot(self.target)
        with self.assertRaisesRegex(ValueError, 'Niezgodności'):
            self.call(apply=True)
        self.assertEqual(self.snapshot(self.target), before)

    def test_r10_and_empty_target_refused(self):
        (self.target / 'src/lion_studio/communication_devices.py').unlink()
        before = self.snapshot(self.target)
        with self.assertRaisesRegex(ValueError, 'kompletna instalacja R11'):
            self.call(apply=True)
        self.assertEqual(self.snapshot(self.target), before)
        empty = self.folder / 'empty'
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, 'istniejąca'):
            self.installer.install(empty, apply=True)
        self.assertFalse(empty.exists())

    def test_payload_and_requirement_tamper_refused(self):
        before = self.snapshot(self.target)
        self.write(self.package / 'src/lion_studio/new_module.py', b'tampered\n')
        with self.assertRaisesRegex(ValueError, 'integralność pakietu'):
            self.call(apply=True)
        self.assertEqual(self.snapshot(self.target), before)
        self.write(self.package / 'REQUIRES_R11.json', b'{}')
        with self.assertRaisesRegex(ValueError, 'integralność wymagań'):
            self.call(apply=True)
        self.assertEqual(self.snapshot(self.target), before)

    def test_wrapper_guards_apply_and_rollback_only(self):
        with mock.patch.object(self.entry, 'check_runtime_stopped') as guard, contextlib.redirect_stdout(io.StringIO()):
            self.assertIsInstance(self.entry.main(['-Target', str(self.target)]), dict)
            guard.assert_not_called()
            result = self.entry.main(['-Target', str(self.target), '-Apply'])
            guard.assert_called_once_with(self.target)
            guard.reset_mock()
            self.entry.main(['-Target', str(self.target), '-RollbackBackup', result['backup'], '-Apply'])
            guard.assert_called_once_with(self.target)

    def test_blocking_process_refuses_before_writes(self):
        before = self.snapshot(self.target)
        with mock.patch.object(self.entry, 'check_runtime_stopped', side_effect=ValueError('123 (python.exe); Stop PyCharm')), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(self.entry.main(['-Target', str(self.target), '-Apply']), 1)
        self.assertIn('123 (python.exe)', errors.getvalue())
        self.assertEqual(self.snapshot(self.target), before)

    def test_changed_unshipped_managed_document_refuses_without_writes(self):
        name = 'docs/R11_REFERENCE.md'
        self.assertFalse((self.package / name).exists())
        self.write(self.target / name, b'local operator changes\n')
        before = self.snapshot(self.target)
        with self.assertRaisesRegex(ValueError, 'Niezgodności'):
            self.call(apply=True)
        self.assertEqual(self.snapshot(self.target), before)

    def test_crlf_variants_allowed_only_when_delta_replaces_the_file(self):
        # This reviewed preimage is shipped and will be normalized to R12 LF.
        self.write(self.target / 'src/lion_studio/server.py', b'VALUE = 11\n')
        self.call(apply=True)
        self.assertEqual((self.target / 'src/lion_studio/server.py').read_bytes(), b'VALUE = 12\n')
        # An omitted path must remain exactly what the deployment manifest says.
        self.write(self.target / 'docs/R11_REFERENCE.md', b'Published canonical reference\r\n')
        before = self.snapshot(self.target)
        with self.assertRaisesRegex(ValueError, 'Niezgodności'):
            self.call(apply=True)
        self.assertEqual(self.snapshot(self.target), before)

    def test_other_supported_r11_variant_normalizes_full_manifest(self):
        variant = self.folder / 'reviewed_r11_1'
        shutil.copytree(self.baseline, variant)
        name = 'src/lion_studio/communication_devices.py'
        self.write(variant / name, b'R11 = True\n# reviewed variant\n')
        manifest = json.loads((variant / 'MANIFEST.json').read_text())
        manifest['version'] = '0.11.1'
        for relative in manifest['files']:
            manifest['files'][relative] = packaging.sha((variant / relative).read_bytes())
        self.write(variant / 'MANIFEST.json', packaging.encoded(manifest))
        output = self.folder / 'variant.zip'
        packaging.build_delta(self.source, self.baseline, [variant], output)
        package = self.folder / 'variant_package'
        with zipfile.ZipFile(output) as archive:
            archive.extractall(package)
        package /= packaging.PREFIX.rstrip('/')
        installer = load('variant_installer_test', package / 'install_upgrade.py')
        with contextlib.redirect_stdout(io.StringIO()):
            installer.install(variant, apply=True)
        deployed = json.loads((variant / 'MANIFEST.json').read_text())
        for relative, fingerprint in deployed['files'].items():
            self.assertEqual(packaging.sha((variant / relative).read_bytes()), fingerprint, relative)
        self.assertEqual((variant / name).read_bytes(), (self.source / name).read_bytes())


if __name__ == '__main__':
    unittest.main()
