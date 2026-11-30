"""Qualification of the real R16.1 correction installer on isolated managed trees."""
from __future__ import annotations
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

SOURCE = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builder = load('r16_1_builder_fixture', SOURCE / 'tools/package_r16_1_upgrade.py')


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*')
            if p.is_file() and not any(part in {'.lion-upgrade-backups', '__pycache__'} for part in p.parts)}


class UpgradeInstallerR16_1Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source, self.package, self.target = (self.root / n for n in ('candidate', 'package', 'target'))
        original = {'run_studio.py': b'# launcher\n', 'pyproject.toml': b'[project]\nversion="0.16.0rc1"\n',
            'README.md': b'# Original product README\n',
            'src/lion_studio/app.py': b'# original runtime\r\n',
            'src/lion_studio/unmodified.py': b'# unchanged runtime\n', 'docs/BASE.md': b'baseline documentation\n'}
        self.variants = []
        self.bases = []
        labels = ('R13_RC1', 'R13_1', 'R13_2_FROM_R13_RC1', 'R13_2_FROM_R13_1', 'R14_FROM_R13_RC1', 'R14_FROM_R13_1', 'R14_FROM_R13_2_FROM_R13_RC1', 'R14_FROM_R13_2_FROM_R13_1')
        labels = tuple('R16_FROM_' + prefix + label for prefix in ('', 'R15_FROM_', 'R15_1_FROM_', 'R15_1_FROM_R15_FROM_', 'R15_2_FROM_', 'R15_2_FROM_R15_FROM_', 'R15_2_FROM_R15_1_FROM_', 'R15_2_FROM_R15_1_FROM_R15_FROM_') for label in labels)
        for index, label in enumerate(labels):
            content = dict(original)
            content['src/lion_studio/app.py'] = ('# known runtime ' + str(index) + '\r\n').encode()
            if index:
                content['UI_IDENTITY_HISTORY_' + str(index) + '.json'] = b'{"historical":true}\n'
            baseline = self.root / label
            for name, raw in content.items():
                builder.write(baseline / name, raw)
            manifest = {'schema': 'lion.polyhedral.studio.release/v2', 'version': '0.16.0rc1',
                        'files': {n: builder.sha(raw) for n, raw in content.items()}}
            raw = builder.encoded(manifest)
            builder.write(baseline / 'MANIFEST.json', raw)
            self.variants.append((label, raw, manifest['files']))
            self.bases.append(baseline)
        shutil.copytree(self.bases[-1], self.source)
        builder.write(self.source / 'pyproject.toml', b'[project]\nversion="0.16.1rc1"\n')
        builder.write(self.source / 'README.md', b'# R16.1 product README with implemented features\n')
        builder.write(self.source / 'src/lion_studio/app.py', b'# new functional runtime\n')
        builder.write(self.source / 'src/lion_studio/new_scope.py', b'CONTRACT = "scope-v1"\n')
        builder.write(self.source / 'tests/test_new_scope.py', b'# regression fixture\n')
        for name in ('APPLY_R16_1.py', 'tools/r16_1_upgrade/r16_1_install_core.py', 'tools/r16_1_upgrade/r16_1_runtime_guard.py'):
            builder.write(self.source / name, (SOURCE / name).read_bytes())
        shutil.copytree(self.bases[0], self.target)
        for name, raw in {'workspace/private.db': b'private\0\xff', '.venv/local': b'venv', '.git/HEAD': b'branch\n',
                          'results/user-result.txt': b'notes\r\n', 'docs/operator.md': b'operator text\n'}.items():
            builder.write(self.target / name, raw)
        builder.prepare(self.source, self.package, self.variants)
        self.core = load('r16_1_core_fixture', self.package / 'r16_1_install_core.py')
        with mock.patch.dict(sys.modules, {'r16_1_install_core': self.core}):
            self.guard = load('r16_1_guard_fixture', self.package / 'r16_1_runtime_guard.py')
            with mock.patch.dict(sys.modules, {'r16_1_runtime_guard': self.guard}):
                self.entry = load('r16_1_entry_fixture', self.package / 'APPLY_R16_1.py')

    def tearDown(self):
        self.temp.cleanup()

    def call(self, *args, target=None):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return self.entry.main(['-Target', str(target or self.target), *map(str, args)])

    def test_all_sixty_four_variants_plan_apply_exact_bytes_idempotence_and_rollback(self):
        for baseline in self.bases:
            with self.subTest(variant=baseline.name):
                target = self.root / (baseline.name + '-installed')
                shutil.copytree(baseline, target)
                builder.write(target / 'workspace/private.db', b'private\0\xff')
                before = files(target)
                with mock.patch.object(self.entry, 'check_runtime_stopped') as guard:
                    plan = self.call(target=target)
                    self.assertEqual(plan['mode'], 'PLAN')
                    self.assertEqual(files(target), before)
                    self.assertFalse((target / '.lion-upgrade-backups').exists())
                    guard.assert_not_called()
                    result = self.call('-Apply', target=target)
                    guard.assert_called_once_with(target)
                    self.assertGreater(result['files_to_write'], 3)
                    manifest = json.loads((target / 'MANIFEST.json').read_text())
                    self.assertEqual(manifest['version'], '0.16.1rc1')
                    for name, expected in manifest['files'].items():
                        self.assertEqual(builder.sha((target / name).read_bytes()), expected, name)
                    journal = json.loads((Path(result['backup']) / 'restore.json').read_text())
                    self.assertTrue(journal['completed'])
                    self.assertEqual(len(journal['written_paths']), len(journal['files']))
                    self.assertEqual(self.call('-Apply', target=target)['files_to_write'], 0)
                    self.call('-RollbackBackup', result['backup'], target=target)
                    self.call('-RollbackBackup', result['backup'], '-Apply', target=target)
                    self.assertEqual(files(target), before)
                    self.assertEqual(self.call('-RollbackBackup', result['backup'], '-Apply', target=target)['files_to_write'], 0)

    def test_modified_managed_source_doc_manifest_and_missing_files_refuse(self):
        for name in ('src/lion_studio/app.py', 'docs/BASE.md', 'MANIFEST.json', 'src/lion_studio/unmodified.py'):
            with self.subTest(path=name):
                path = self.target / name
                raw = path.read_bytes()
                path.write_bytes(b'operator change\n')
                before = files(self.target)
                self.assertEqual(self.call('-Apply'), 1)
                self.assertEqual(files(self.target), before)
                path.write_bytes(raw)
        missing = self.target / 'src/lion_studio/unmodified.py'
        missing.unlink()
        self.assertEqual(self.call('-Apply'), 1)
        self.assertFalse((self.target / '.lion-upgrade-backups').exists())

    def test_new_path_collisions_and_payload_corruption_refuse(self):
        for name in ('src/lion_studio/new_scope.py', builder.RECEIPT):
            builder.write(self.target / name, b'operator-owned file\n')
            before = files(self.target)
            self.assertEqual(self.call('-Apply'), 1)
            self.assertEqual(files(self.target), before)
            (self.target / name).unlink()
        for name in ('src/lion_studio/app.py', 'manifests/R16_FROM_R13_RC1.json', 'payload/README.md'):
            path = self.package / name
            raw = path.read_bytes()
            path.write_bytes(b'corrupt\n')
            before = files(self.target)
            self.assertEqual(self.call('-Apply'), 1)
            self.assertEqual(files(self.target), before)
            path.write_bytes(raw)

    def test_release_readme_and_project_readme_are_distinct_pinned_inputs(self):
        catalog = json.loads((self.package / 'PATCH_CATALOG.json').read_text())
        self.assertEqual(catalog['payload_sources']['README.md'], 'payload/README.md')
        self.assertEqual((self.package / 'payload/README.md').read_bytes(), (self.source / 'README.md').read_bytes())
        self.assertNotEqual((self.package / 'README.md').read_bytes(), (self.source / 'README.md').read_bytes())
        with mock.patch.object(self.entry, 'check_runtime_stopped'):
            self.call('-Apply')
        self.assertEqual((self.target / 'README.md').read_bytes(), (self.source / 'README.md').read_bytes())

    def test_failure_after_first_write_restores_all_original_bytes(self):
        before = files(self.target)
        real_copy = self.core.atomic_copy
        count = 0
        def interrupted(source, target):
            nonlocal count
            count += 1
            if count == 2:
                raise OSError('injected second-write failure')
            return real_copy(source, target)
        with mock.patch.object(self.entry, 'check_runtime_stopped'), mock.patch.object(self.core, 'atomic_copy', side_effect=interrupted):
            self.assertEqual(self.call('-Apply'), 1)
        self.assertEqual(files(self.target), before)
        journal = next((self.target / '.lion-upgrade-backups').glob('*/restore.json'))
        record = json.loads(journal.read_text())
        self.assertTrue(record['rolled_back'])
        self.assertFalse(record['completed'])
        self.assertFalse((self.target / '.lion-upgrade-backups/.install.lock').exists())

    def test_active_runtime_refuses_apply_and_rollback_but_not_plan(self):
        before = files(self.target)
        with mock.patch.object(self.entry, 'check_runtime_stopped', side_effect=ValueError('owned Studio PID 123')) as guard:
            self.assertIsInstance(self.call(), dict)
            guard.assert_not_called()
            self.assertEqual(self.call('-Apply'), 1)
        self.assertEqual(files(self.target), before)
        with mock.patch.object(self.entry, 'check_runtime_stopped'):
            result = self.call('-Apply')
        upgraded = files(self.target)
        with mock.patch.object(self.entry, 'check_runtime_stopped', side_effect=ValueError('owned broker PID 124')):
            self.assertEqual(self.call('-RollbackBackup', result['backup'], '-Apply'), 1)
        self.assertEqual(files(self.target), upgraded)

    def test_later_user_change_is_preserved_on_rollback(self):
        with mock.patch.object(self.entry, 'check_runtime_stopped'):
            result = self.call('-Apply')
            builder.write(self.target / 'src/lion_studio/app.py', b'user change after upgrade\n')
            before = files(self.target)
            self.assertEqual(self.call('-RollbackBackup', result['backup'], '-Apply'), 1)
        self.assertEqual(files(self.target), before)

    def test_traversal_windows_reserved_names_protected_paths_and_case_collisions_refuse(self):
        for name in ('../outside.txt', '/absolute', 'src/../../outside', 'src\\outside', 'src/file:stream', 'src/NUL.txt', 'src/CON', 'src/file. ', '.git/HEAD', 'workspace/private.db'):
            with self.subTest(path=name), self.assertRaises(ValueError):
                self.core.safe_path(self.target, name)
        with self.assertRaises(ValueError):
            self.core.install(self.target, manifest={'files': {'src/A.py': '0' * 64, 'src/a.py': '0' * 64}})

    @unittest.skipUnless(hasattr(Path, 'symlink_to'), 'symlinks unavailable')
    def test_linked_target_file_parent_and_package_source_refuse(self):
        original = self.target / 'src/lion_studio/app.py'
        raw = original.read_bytes()
        outside = self.root / 'outside.py'
        outside.write_bytes(raw)
        original.unlink()
        original.symlink_to(outside)
        self.assertEqual(self.call('-Apply'), 1)
        self.assertEqual(outside.read_bytes(), raw)
        original.unlink()
        original.write_bytes(raw)
        link = self.root / 'linked-target'
        link.symlink_to(self.target, target_is_directory=True)
        self.assertEqual(self.call('-Apply', target=link), 1)
        parent_link = self.root / 'linked-parent'
        parent_link.symlink_to(self.root, target_is_directory=True)
        self.assertEqual(self.call('-Apply', target=parent_link / 'target'), 1)
        payload = self.package / 'src/lion_studio/app.py'
        data = payload.read_bytes()
        payload.unlink()
        (self.root / 'payload.py').write_bytes(data)
        payload.symlink_to(self.root / 'payload.py')
        self.assertEqual(self.call('-Apply'), 1)

    def test_rollback_other_target_or_tampered_path_refuses(self):
        with mock.patch.object(self.entry, 'check_runtime_stopped'):
            result = self.call('-Apply')
            other = self.root / 'other'
            other.mkdir()
            self.assertEqual(self.call('-RollbackBackup', result['backup'], '-Apply', target=other), 1)
            journal_path = Path(result['backup']) / 'restore.json'
            journal = json.loads(journal_path.read_text())
            journal['files'][0]['path'] = '../outside'
            journal_path.write_bytes(builder.encoded(journal))
            before = files(self.target)
            self.assertEqual(self.call('-RollbackBackup', result['backup'], '-Apply'), 1)
            self.assertEqual(files(self.target), before)

    def test_guard_is_scoped_and_observes_without_terminating(self):
        bound_owner = mock.patch.object(self.guard, 'OWNER_SID', 'fixture-owner')
        bound_owner.start()
        self.addCleanup(bound_owner.stop)
        states = (({'owner_sid': 'S-1-5-18', 'active': []}, 'SYSTEM'),
                  ({'owner_sid': self.guard.OWNER_SID, 'active': [{'pid': 12, 'name': 'python.exe'}]}, '12'))
        for state, expected in states:
            with mock.patch.object(self.guard, 'os', SimpleNamespace(name='nt', environ={})), mock.patch.object(self.guard.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=json.dumps(state))) as run:
                with self.assertRaisesRegex(ValueError, expected):
                    self.guard.check_runtime_stopped(self.target)
                command = ' '.join(run.call_args.args[0])
                self.assertIn('$root +', command)
                self.assertIn('run_(?:studio|broker)', command)
                self.assertNotIn('Stop-Process', command)
                self.assertNotIn('EncodedCommand', command)
                self.assertNotIn('ExecutionPolicy', command)
                self.assertNotIn('chrome.exe', command)
                self.assertNotIn('msedge.exe', command)

    def test_package_is_cumulative_reproducible_source_only_and_keeps_all_new_runtime(self):
        one = builder.build(self.source, self.package, self.variants, self.root / 'one.zip')
        two = builder.build(self.source, self.package, self.variants, self.root / 'two.zip')
        self.assertEqual(one['sha256'], two['sha256'])
        with zipfile.ZipFile(self.root / 'one.zip') as z:
            names = z.namelist()
            self.assertIn(builder.PREFIX + 'src/lion_studio/new_scope.py', names)
            self.assertIn(builder.PREFIX + 'APPLY_R16_1.py', names)
            self.assertFalse(any(name.endswith(('.ps1', '.exe', '.dll', '.pyc')) for name in names))
            self.assertFalse(any(part in builder.PROTECTED for name in names for part in Path(name).parts))
        (self.source / 'src/lion_studio/unmodified.py').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing managed files'):
            builder.prepare(self.source, self.package, self.variants)


class PublishedLineageR16_1Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive = self.root / 'r16.zip'
        payload = {'README.md': b'# Actual R16 product README\n', 'src/lion_studio/app.py': b'# R16 runtime\n'}
        self.catalog = {'schema':'lion.background-missions-upgrade/v1','release':'R16',
            'payload': {name:builder.sha(raw) for name,raw in payload.items()},
            'payload_sources': {'README.md':'payload/README.md'}, 'variants':[]}
        self.manifests = {}
        with zipfile.ZipFile(self.archive,'w') as z:
            for name,raw in payload.items():
                z.writestr('R16/' + self.catalog['payload_sources'].get(name,name),raw)
            for index in range(64):
                label = 'ANCESTRY_' + str(index)
                before = {'run_studio.py': builder.sha(('# launcher '+str(index)).encode())}
                before_raw = builder.encoded({'version':'0.15.2rc1','files':before})
                after = builder.encoded({'version':'0.16.0rc1','files':{**before,**self.catalog['payload']}})
                name = 'manifests/' + label + '.json'
                z.writestr('R16/' + name, after); self.manifests[label] = after
                self.catalog['variants'].append({'id':label,'before_files':before,'before_manifest_sha256':builder.sha(before_raw),
                    'after_manifest_path':name,'after_manifest_sha256':builder.sha(after)})
            z.writestr('R16/PATCH_CATALOG.json',builder.encoded(self.catalog))
        self.patcher = mock.patch.multiple(builder,R16_ARCHIVE='r16.zip',R16_SHA256=builder.sha(self.archive.read_bytes()),R16_PREFIX='R16/')
        self.patcher.start(); self.addCleanup(self.patcher.stop)

    def test_sixty_four_published_r16_after_manifests_and_readme_mapping_are_authoritative(self):
        builder.write(self.root/'MANIFEST.json',b'not the published manifest')
        variants = builder.reviewed_variants(self.root)
        self.assertEqual(64,len(variants))
        for label,raw,files in variants:
            self.assertEqual(raw,self.manifests[label.removeprefix('R16_FROM_')])
            self.assertEqual(files,json.loads(raw)['files'])
            self.assertEqual(builder.sha(b'# Actual R16 product README\n'),files['README.md'])

    def test_outer_archive_and_inner_payload_corruption_are_both_rejected(self):
        raw = self.archive.read_bytes()
        self.archive.write_bytes(raw + b'tamper')
        with self.assertRaisesRegex(ValueError,'archive pin mismatch'):
            builder.reviewed_variants(self.root)
        self.archive.write_bytes(raw)
        with zipfile.ZipFile(self.archive,'a') as z:
            z.writestr('R16/payload/README.md',b'changed product README')
        with mock.patch.object(builder,'R16_SHA256',builder.sha(self.archive.read_bytes())):
            with self.assertRaisesRegex(ValueError,'payload mismatch'):
                builder.reviewed_variants(self.root)

    def test_wrong_after_version_is_rejected(self):
        with zipfile.ZipFile(self.archive) as z:
            members={name:z.read(name) for name in z.namelist()}
        name='R16/manifests/ANCESTRY_0.json'
        document=json.loads(members[name]);document['version']='0.15.2rc1'
        members[name]=builder.encoded(document)
        catalog=json.loads(members['R16/PATCH_CATALOG.json'])
        catalog['variants'][0]['after_manifest_sha256']=builder.sha(members[name])
        members['R16/PATCH_CATALOG.json']=builder.encoded(catalog)
        with zipfile.ZipFile(self.archive,'w') as z:
            for name,raw in members.items(): z.writestr(name,raw)
        with mock.patch.object(builder,'R16_SHA256',builder.sha(self.archive.read_bytes())):
            with self.assertRaisesRegex(ValueError,'after-manifest mismatch'):
                builder.reviewed_variants(self.root)


if __name__ == '__main__':
    unittest.main()
