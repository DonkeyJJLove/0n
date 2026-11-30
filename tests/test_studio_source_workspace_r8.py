import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from lion_studio.source_workspace import SourceWorkspace, SourceError, SourceConflict
from lion_studio.workspace_db import connect_workspace


def sha(data):
    return hashlib.sha256(data).hexdigest()


class SourceWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / 'source'
        self.root.mkdir()
        self.workspace = Path(self.temp.name) / 'workspace'
        self.source = SourceWorkspace(self.workspace, self.root)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, relative, data):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode('utf-8'))
        return path

    def file_plan(self, relative, kind='delete_file', **kwargs):
        return self.source.plan(kind, relative, sha((self.root / relative).read_bytes()), **kwargs)

    def execute(self, plan):
        return self.source.execute(plan['plan_id'], plan['plan_digest'])

    def restore(self, receipt):
        return self.source.restore(receipt['receipt_id'], receipt['receipt_digest'])

    def test_read_static_unicode_decorators_and_async_nested_symbols(self):
        raw = '@dekorator("żółć")\r\nasync def żółć(wartość):\r\n    return inny(wartość)\r\n\r\nclass Obiekt:\r\n    @property\r\n    def nazwa(self):\r\n        return "Łobuz"\r\n'
        self.write('moduł.py', raw)
        result = self.source.read('moduł.py')
        self.assertEqual(result['text'], raw)
        self.assertEqual(result['sha256'], sha(raw.encode()))
        symbols = {item['qualified_name']: item for item in result['symbols']}
        self.assertEqual((symbols['żółć']['start_line'], symbols['żółć']['line'], symbols['żółć']['end_line']), (1, 2, 3))
        self.assertTrue(symbols['żółć']['async'])
        self.assertEqual(symbols['Obiekt.nazwa']['kind'], 'method')
        self.assertIn('inny', [call['target'] for call in result['calls']])

    def test_delete_symbol_preserves_callers_and_is_reversible(self):
        raw = '@dekorator("żółć")\ndef funkcja(x):\n    return x + 1\n\ndef zachowaj():\n    return 2\n'
        self.write('model.py', raw)
        caller = self.write('caller.py', 'from model import funkcja\nwynik = funkcja(4)\n')
        plan = self.file_plan('model.py', 'delete_symbol', symbol={'qualified_name': 'funkcja', 'line': 2})
        self.assertEqual(plan['impact']['caller_rewrite'], 'NONE')
        self.assertTrue(any(item['kind'] == 'CALL_CANDIDATE' for item in plan['impact']['items']))
        self.assertNotIn('dekorator', '\n'.join(item for item in plan['preview']['diff'].splitlines() if item.startswith('+')))
        before_caller = caller.read_bytes()
        receipt = self.execute(plan)
        self.assertNotIn('@dekorator', (self.root / 'model.py').read_text())
        self.assertIn('def zachowaj', (self.root / 'model.py').read_text())
        self.assertEqual(caller.read_bytes(), before_caller)
        self.assertEqual(receipt['status'], 'APPLIED')
        self.assertTrue(receipt['readback']['verified'])
        self.assertEqual(self.restore(receipt)['status'], 'RESTORED')
        self.assertEqual((self.root / 'model.py').read_bytes(), raw.encode())

    def test_empty_suite_gets_explicit_pass_preview(self):
        self.write('model.py', 'class Model:\n    @property\n    def x(self):\n        return 1\n')
        plan = self.file_plan('model.py', 'delete_symbol', symbol={'qualified_name': 'Model.x', 'line': 3})
        self.assertEqual(plan['preview']['diagnostic'], 'EMPTY_SUITE_REPLACED_WITH_PASS')
        self.execute(plan)
        self.assertEqual((self.root / 'model.py').read_text(), 'class Model:\n    pass\n')

    def test_markdown_section_span_excludes_fenced_headings(self):
        self.write('model.md', '# Cel\nWstęp\n## Analiza\nTreść\n```python\n# Nie nagłówek\n```\n## Wynik\nDalej\n')
        result = self.source.read('model.md')
        self.assertEqual([item['qualified_name'] for item in result['sections']], ['Cel', 'Cel / Analiza', 'Cel / Wynik'])
        plan = self.file_plan('model.md', 'delete_symbol', symbol={'qualified_name': 'Cel / Analiza', 'line': 3})
        self.execute(plan)
        self.assertEqual((self.root / 'model.md').read_text(), '# Cel\nWstęp\n## Wynik\nDalej\n')

    def test_delete_tree_exact_manifest_and_trash_restore_empty_directory(self):
        self.write('pakiet/a.py', 'x = 1\n')
        self.write('pakiet/sub/b.md', '# Hipoteza\n')
        (self.root / 'pakiet/empty').mkdir()
        before = {str(path.relative_to(self.root)): path.read_bytes() for path in self.root.rglob('*') if path.is_file()}
        reading = self.source.read('pakiet')
        plan = self.source.plan('delete_tree', 'pakiet', reading['tree_digest'])
        self.assertEqual(len(plan['preview']['files']), 2)
        receipt = self.execute(plan)
        self.assertFalse((self.root / 'pakiet').exists())
        self.assertIn('sqlite:source_workspace_plans/', receipt['trash_reference'])
        self.restore(receipt)
        self.assertTrue((self.root / 'pakiet/empty').is_dir())
        self.assertEqual({str(path.relative_to(self.root)): path.read_bytes() for path in self.root.rglob('*') if path.is_file()}, before)

    def test_stale_one_file_aborts_whole_tree_before_effect(self):
        self.write('pakiet/a.py', 'a = 1\n')
        b = self.write('pakiet/b.py', 'b = 2\n')
        plan = self.source.plan('delete_tree', 'pakiet', self.source.read('pakiet')['tree_digest'])
        b.write_text('foreign = 3\n')
        with self.assertRaises(SourceConflict):
            self.execute(plan)
        self.assertEqual((self.root / 'pakiet/a.py').read_text(), 'a = 1\n')
        self.assertEqual(b.read_text(), 'foreign = 3\n')
        self.assertEqual(self.source.receipts()['items'], [])

    def test_new_unpinned_tree_member_aborts(self):
        self.write('pakiet/a.py', 'a = 1\n')
        plan = self.source.plan('delete_tree', 'pakiet', self.source.read('pakiet')['tree_digest'])
        self.write('pakiet/new.py', 'new = 1\n')
        with self.assertRaises(SourceConflict):
            self.execute(plan)
        self.assertTrue((self.root / 'pakiet/a.py').exists())

    def test_restore_refuses_foreign_postimage_before_any_write(self):
        self.write('pakiet/a.py', 'a = 1\n')
        plan = self.source.plan('delete_tree', 'pakiet', self.source.read('pakiet')['tree_digest'])
        receipt = self.execute(plan)
        self.write('pakiet/foreign.py', 'foreign = 1\n')
        with self.assertRaises(SourceConflict):
            self.restore(receipt)
        self.assertFalse((self.root / 'pakiet/a.py').exists())
        self.assertEqual((self.root / 'pakiet/foreign.py').read_text(), 'foreign = 1\n')

    def test_partial_failure_compensates_files_and_empty_dirs(self):
        self.write('pakiet/a.py', 'a = 1\n')
        self.write('pakiet/b.py', 'b = 2\n')
        plan = self.source.plan('delete_tree', 'pakiet', self.source.read('pakiet')['tree_digest'])
        original = self.source._apply_entry
        def fail(relative, before, after):
            if relative.endswith('b.py'):
                raise OSError('fixture failure')
            return original(relative, before, after)
        with mock.patch.object(self.source, '_apply_entry', side_effect=fail), self.assertRaisesRegex(SourceConflict, 'COMPENSATED'):
            self.execute(plan)
        self.assertEqual((self.root / 'pakiet/a.py').read_text(), 'a = 1\n')
        self.assertEqual((self.root / 'pakiet/b.py').read_text(), 'b = 2\n')
        self.assertEqual(self.source.receipts()['recovery'][0]['status'], 'COMPENSATED')

    def test_compensation_preserves_concurrent_foreign_edit(self):
        self.write('pakiet/a.py', 'a = 1\n')
        self.write('pakiet/b.py', 'b = 2\n')
        plan = self.source.plan('delete_tree', 'pakiet', self.source.read('pakiet')['tree_digest'])
        original = self.source._apply_entry
        def fail(relative, before, after):
            if relative.endswith('b.py'):
                (self.root / 'pakiet/a.py').write_text('foreign = 9\n')
                raise OSError('fixture failure')
            return original(relative, before, after)
        with mock.patch.object(self.source, '_apply_entry', side_effect=fail), self.assertRaisesRegex(SourceConflict, 'NEEDS_REVIEW'):
            self.execute(plan)
        self.assertEqual((self.root / 'pakiet/a.py').read_text(), 'foreign = 9\n')
        self.assertEqual((self.root / 'pakiet/b.py').read_text(), 'b = 2\n')

    def test_replace_exact_utf8_and_pin_tampering_refused(self):
        self.write('model.py', 'x = "żółć"\n')
        plan = self.file_plan('model.py', 'replace_text', content='x = "Łobuz"\n')
        with self.assertRaises(SourceConflict):
            self.source.execute(plan['plan_id'], '0' * 64)
        self.assertEqual((self.root / 'model.py').read_text(), 'x = "żółć"\n')
        receipt = self.execute(plan)
        self.assertEqual((self.root / 'model.py').read_text(), 'x = "Łobuz"\n')
        with self.assertRaises(SourceConflict):
            self.source.restore(receipt['receipt_id'], '0' * 64)
        self.restore(receipt)
        self.assertEqual((self.root / 'model.py').read_text(), 'x = "żółć"\n')

    def test_idempotent_execution_and_restore_do_not_repeat_effect(self):
        self.write('model.py', 'x = 1\n')
        plan = self.file_plan('model.py')
        receipt = self.execute(plan)
        self.assertTrue(self.execute(plan)['idempotent'])
        restored = self.restore(receipt)
        self.assertTrue(self.restore(receipt)['idempotent'])
        self.assertEqual((self.root / 'model.py').read_text(), 'x = 1\n')
        self.assertTrue(self.execute(plan)['idempotent'])
        self.assertEqual(len(self.source.receipts()['items']), 2)

    def test_protected_paths_visible_readonly_but_never_read_or_deleted(self):
        for path in ['.git/config', 'workspace/project.json', '.venv/main.py', '.env', 'credentials.json', 'private.pem']:
            self.write(path, 'secret')
            with self.subTest(path=path), self.assertRaises(SourceError):
                self.source.read(path)
            with self.subTest(path=path), self.assertRaises(SourceError):
                self.source.plan('delete_file', path, sha(b'secret'))
        rows = self.source.list()['items']
        self.assertTrue(all(item['readonly'] for item in rows))
        for path in ['', '../outside.py', '/tmp/file', 'C:/file', 'sub\\file.py', 'a/../b.py', 'CON.py', 'file.']:
            with self.subTest(path=path), self.assertRaises(SourceError):
                self.source.plan('delete_file', path, '0' * 64)

    def test_links_hardlinks_unknown_binary_and_case_aliases_are_readonly(self):
        file = self.write('good.py', 'x = 1\n')
        self.write('unknown.bin', b'abc')
        self.write('binary.txt', b'abc\0secret')
        (self.root / 'link.py').symlink_to(file)
        import os
        os.link(file, self.root / 'hard.py')
        for path in ['good.py', 'unknown.bin', 'binary.txt', 'link.py', 'hard.py']:
            with self.subTest(path=path), self.assertRaises(SourceError):
                self.source.read(path)
        self.write('Case.py', 'a = 1\n')
        self.write('case.py', 'b = 2\n')
        with self.assertRaisesRegex(SourceError, 'CASE_ALIAS'):
            self.source.read('Case.py')

    def test_bounded_tree_fails_closed_never_partial(self):
        for index in range(129):
            self.write(f'large/{index}.py', 'x = 1\n')
        with self.assertRaisesRegex(SourceError, 'BUDGET'):
            self.source.read('large')
        listing = self.source.list('large', q='12', offset=0, limit=2)
        self.assertEqual(len(listing['items']), 2)
        self.assertGreater(listing['total'], 2)
        self.assertIsNone(listing['tree_digest'])
        self.assertIn('BUDGET', listing['tree_diagnostic'])
        self.assertEqual(len(list((self.root / 'large').iterdir())), 129)

    def test_corrupted_immutable_plan_is_rejected(self):
        self.write('model.py', 'x = 1\n')
        plan = self.file_plan('model.py')
        with connect_workspace(self.workspace) as db:
            row = db.execute('SELECT document FROM source_workspace_plans WHERE id=?', (plan['plan_id'],)).fetchone()
            document = json.loads(row[0]); document['path'] = 'other.py'
            db.execute('UPDATE source_workspace_plans SET document=? WHERE id=?', (json.dumps(document), plan['plan_id']))
        with self.assertRaises(SourceConflict):
            self.execute(plan)
        self.assertTrue((self.root / 'model.py').exists())

    def test_interrupted_journal_recovers_preimage_without_source_execution(self):
        self.write('model.py', 'x = 1\n')
        preview = self.file_plan('model.py', 'replace_text', content='x = 2\n')
        plan, digest = self.source._load_plan(preview['plan_id'], preview['plan_digest'])
        (self.root / 'model.py').write_text('x = 2\n')
        with connect_workspace(self.workspace) as db:
            document = {'plan_id': plan['plan_id'], 'plan_digest': digest, 'source_root': str(self.root), 'kind': 'EXECUTE', 'restored_receipt': None}
            db.execute('INSERT INTO source_workspace_runs VALUES(?,?,?,?,?,?)', ('crashed', plan['plan_id'], 'EXECUTE', 'RUNNING', json.dumps(document), '2026-01-01'))
        recovered = SourceWorkspace(self.workspace, self.root)
        self.assertEqual((self.root / 'model.py').read_text(), 'x = 1\n')
        self.assertEqual(recovered.receipts()['recovery'][0]['status'], 'COMPENSATED')

    def test_rejects_arbitrary_client_root_and_invalid_python(self):
        self.write('model.py', 'x = 1\n')
        with self.assertRaises(SourceError):
            self.source.dispatch('read', {'path': 'model.py', 'root': '/tmp'})
        with self.assertRaisesRegex(SourceError, 'INVALID_PYTHON'):
            self.file_plan('model.py', 'replace_text', content='def nope(:\n')
        with self.assertRaises(SourceConflict):
            self.file_plan('model.py', 'delete_symbol', symbol={'qualified_name': 'nope', 'line': 1})
        self.assertEqual((self.root / 'model.py').read_text(), 'x = 1\n')

    def test_doc_source_dependency_pin_rejects_stale_preview_before_effect(self):
        self.write('model.py', 'x = 1\n')
        document = self.write('docs/model.md', '# Cel\n')
        plan = self.file_plan('model.py', 'replace_text', content='x = 2\n', dependencies=[{'path': 'docs/model.md', 'sha256': sha(document.read_bytes())}])
        self.assertEqual(plan['dependencies'][0]['path'], 'docs/model.md')
        document.write_text('# Zmieniony cel\n')
        with self.assertRaisesRegex(SourceConflict, 'DEPENDENCY_CHANGED'):
            self.execute(plan)
        self.assertEqual((self.root / 'model.py').read_text(), 'x = 1\n')

    def test_dependency_change_during_effect_compensates_target_but_keeps_doc(self):
        self.write('model.py', 'x = 1\n')
        document = self.write('docs/model.md', '# Cel\n')
        plan = self.file_plan('model.py', 'replace_text', content='x = 2\n', dependencies=[{'path': 'docs/model.md', 'sha256': sha(document.read_bytes())}])
        transition = self.source._transition
        def change_document(*args):
            transition(*args)
            document.write_text('# Inna wersja\n')
        with mock.patch.object(self.source, '_transition', side_effect=change_document), self.assertRaisesRegex(SourceConflict, 'COMPENSATED'):
            self.execute(plan)
        self.assertEqual((self.root / 'model.py').read_text(), 'x = 1\n')
        self.assertEqual(document.read_text(), '# Inna wersja\n')

    def test_restore_does_not_require_historical_dependency_still_current(self):
        self.write('model.py', 'x = 1\n')
        document = self.write('docs/model.md', '# Cel\n')
        plan = self.file_plan('model.py', 'replace_text', content='x = 2\n', dependencies=[{'path': 'docs/model.md', 'sha256': sha(document.read_bytes())}])
        receipt = self.execute(plan)
        document.write_text('# Inna wersja\n')
        self.restore(receipt)
        self.assertEqual((self.root / 'model.py').read_text(), 'x = 1\n')
        self.assertEqual(document.read_text(), '# Inna wersja\n')

    def test_overlapping_and_duplicate_dependencies_rejected(self):
        file = self.write('model.py', 'x = 1\n')
        document = self.write('docs/model.md', '# Cel\n')
        with self.assertRaisesRegex(SourceError, 'OVERLAPS'):
            self.file_plan('model.py', 'replace_text', content='x = 2\n', dependencies=[{'path': 'model.py', 'sha256': sha(file.read_bytes())}])
        dependency = {'path': 'docs/model.md', 'sha256': sha(document.read_bytes())}
        with self.assertRaisesRegex(SourceError, 'DUPLICATE'):
            self.file_plan('model.py', 'replace_text', content='x = 2\n', dependencies=[dependency, dependency])

    def test_delete_restore_preserves_executable_file_and_directory_modes(self):
        import os
        file = self.write('package/run.sh', '#!/bin/sh\ntrue\n')
        os.chmod(file, 0o750)
        os.chmod(self.root / 'package', 0o750)
        before_file_mode = file.stat().st_mode & 0o777
        before_dir_mode = (self.root / 'package').stat().st_mode & 0o777
        plan = self.source.plan('delete_tree', 'package', self.source.read('package')['tree_digest'])
        self.restore(self.execute(plan))
        self.assertEqual(file.stat().st_mode & 0o777, before_file_mode)
        self.assertEqual((self.root / 'package').stat().st_mode & 0o777, before_dir_mode)

    def test_posix_parent_link_swap_cannot_redirect_atomic_write(self):
        import os
        if os.name != 'posix':
            self.skipTest('POSIX dir_fd defense')
        self.write('package/model.py', 'x = 1\n')
        outside = Path(self.temp.name) / 'outside'
        outside.mkdir()
        foreign = outside / 'model.py'
        foreign.write_text('foreign = 9\n')
        plan = self.file_plan('package/model.py', 'replace_text', content='x = 2\n')
        replace = os.replace
        swapped = False
        def swap_parent(source, target, **kwargs):
            nonlocal swapped
            if not swapped:
                swapped = True
                (self.root / 'package').rename(self.root / 'parked')
                (self.root / 'package').symlink_to(outside, target_is_directory=True)
            return replace(source, target, **kwargs)
        with mock.patch('lion_studio.source_workspace.os.replace', side_effect=swap_parent), self.assertRaisesRegex(SourceConflict, 'NEEDS_REVIEW'):
            self.execute(plan)
        self.assertEqual(foreign.read_text(), 'foreign = 9\n')
        self.assertEqual((self.root / 'parked/model.py').read_text(), 'x = 1\n')

    def test_editor_leaf_save_just_before_capture_is_preserved(self):
        import os
        file = self.write('model.py', 'x = 1\n')
        plan = self.file_plan('model.py', 'replace_text', content='x = 2\n')
        replace = os.replace
        injected = False
        def save_before_capture(source, target, **kwargs):
            nonlocal injected
            if not injected and str(target).split('/')[-1].startswith('.lion-source-quarantine-'):
                injected = True
                file.write_text('foreign = 7\n')
            return replace(source, target, **kwargs)
        with mock.patch('lion_studio.source_workspace.os.replace', side_effect=save_before_capture), self.assertRaisesRegex(SourceConflict, 'NEEDS_REVIEW'):
            self.execute(plan)
        self.assertEqual(file.read_text(), 'foreign = 7\n')
        self.assertEqual(list(self.root.glob('.lion-source-quarantine-*')), [])
        self.assertEqual(self.source.receipts()['recovery'][0]['status'], 'NEEDS_REVIEW')

    def test_editor_leaf_save_between_capture_and_publication_is_never_overwritten(self):
        file = self.write('model.py', 'x = 1\n')
        plan = self.file_plan('model.py', 'replace_text', content='x = 2\n')
        publish = self.source._publish_link
        injected = False
        def publish_after_save(parent, source, target):
            nonlocal injected
            if not injected and str(source).split('/')[-1].startswith('.lion-source-tmp-'):
                injected = True
                file.write_text('foreign = 8\n')
            return publish(parent, source, target)
        with mock.patch.object(self.source, '_publish_link', side_effect=publish_after_save), self.assertRaisesRegex(SourceConflict, 'NEEDS_REVIEW'):
            self.execute(plan)
        self.assertEqual(file.read_text(), 'foreign = 8\n')
        self.assertEqual(list(self.root.glob('.lion-source-quarantine-*')), [])
        self.assertEqual(list(self.root.glob('.lion-source-tmp-*')), [])

    def test_two_foreign_leaf_saves_keep_both_leaf_and_quarantine(self):
        import os
        file = self.write('model.py', 'x = 1\n')
        plan = self.file_plan('model.py', 'replace_text', content='x = 2\n')
        replace = os.replace
        injected = False
        def capture_foreign(source, target, **kwargs):
            nonlocal injected
            if not injected and str(target).split('/')[-1].startswith('.lion-source-quarantine-'):
                injected = True
                file.write_text('foreign_first = 7\n')
                result = replace(source, target, **kwargs)
                file.write_text('foreign_second = 8\n')
                return result
            return replace(source, target, **kwargs)
        with mock.patch('lion_studio.source_workspace.os.replace', side_effect=capture_foreign), self.assertRaisesRegex(SourceConflict, 'NEEDS_REVIEW'):
            self.execute(plan)
        self.assertEqual(file.read_text(), 'foreign_second = 8\n')
        quarantines = list(self.root.glob('.lion-source-quarantine-*'))
        self.assertEqual(len(quarantines), 1)
        self.assertEqual(quarantines[0].read_text(), 'foreign_first = 7\n')
        recovery = self.source.receipts()['recovery'][0]
        self.assertEqual(recovery['captures'][0]['quarantine'], quarantines[0].name)
        listing = next(item for item in self.source.list()['items'] if item['path'] == quarantines[0].name)
        self.assertTrue(listing['readonly'])

    def test_interrupted_capture_restores_foreign_saved_leaf_before_compensation(self):
        import os
        file = self.write('model.py', 'x = 1\n')
        preview = self.file_plan('model.py', 'replace_text', content='x = 2\n')
        plan, digest = self.source._load_plan(preview['plan_id'], preview['plan_digest'])
        quarantine = self.root / '.lion-source-quarantine-fixture'
        file.write_text('foreign = 7\n')
        os.replace(file, quarantine)
        with connect_workspace(self.workspace) as db:
            document = {'plan_id': plan['plan_id'], 'plan_digest': digest, 'source_root': str(self.root), 'kind': 'EXECUTE',
                        'captures': [{'path': 'model.py', 'quarantine': quarantine.name, 'expected_sha256': sha(b'x = 1\n'), 'reservation_identity': [-1, -1]}]}
            db.execute('INSERT INTO source_workspace_runs VALUES(?,?,?,?,?,?)', ('crashed-capture', plan['plan_id'], 'EXECUTE', 'RUNNING', json.dumps(document), '2026-01-01'))
        recovered = SourceWorkspace(self.workspace, self.root)
        self.assertEqual(file.read_text(), 'foreign = 7\n')
        self.assertFalse(quarantine.exists())
        self.assertEqual(recovered.receipts()['recovery'][0]['status'], 'NEEDS_REVIEW')

    def test_root_replacement_blocks_empty_path_listing_and_descendant_reads(self):
        self.write('model.py', 'x = 1\n')
        self.root.rename(self.root.parent / 'old-source')
        self.root.mkdir()
        (self.root / 'model.py').write_text('foreign = 1\n')
        for operation, arguments in [('list', {}), ('read', {'path': 'model.py'})]:
            with self.subTest(operation=operation), self.assertRaisesRegex(SourceConflict, 'ROOT_IDENTITY_CHANGED'):
                self.source.dispatch(operation, arguments)

    def test_invalid_symbol_shapes_are_400_style_errors(self):
        self.write('model.py', 'x = 1\n')
        for symbol in ['f', [], {'qualified_name': 'f'}, {'qualified_name': 'f', 'line': True}, {'qualified_name': '', 'line': 1}]:
            with self.subTest(symbol=symbol), self.assertRaises(SourceError):
                self.source.analyze('model.py', symbol)
            with self.subTest(symbol=symbol), self.assertRaises(SourceError):
                self.file_plan('model.py', symbol=symbol)

    def test_symbol_impact_includes_same_file_caller_but_not_removed_recursive_call(self):
        self.write('model.py', 'def f(x):\n    return f(x - 1)\n\ndef g():\n    return f(2)\n')
        plan = self.file_plan('model.py', 'delete_symbol', symbol={'qualified_name': 'f', 'line': 1})
        calls = [item for item in plan['impact']['items'] if item['kind'] == 'CALL_CANDIDATE']
        self.assertEqual(calls, [{'path': 'model.py', 'line': 5, 'kind': 'CALL_CANDIDATE', 'reference': 'f'}])

    def test_fence_with_nonwhitespace_suffix_cannot_end_code_block_in_either_reader(self):
        from lion_studio.source_model import project_source_reading
        self.write('model.md', '# Cel\n## Sekcja\n```python\n```python\n# To nadal kod\n```   \n## Wynik\nDalej\n')
        reading = self.source.read('model.md')
        self.assertEqual([item['qualified_name'] for item in reading['sections']], ['Cel', 'Cel / Sekcja', 'Cel / Wynik'])
        self.assertEqual(reading['sections'][1]['end_line'], 6)
        projected = project_source_reading(reading, self.root)
        sections = [item['metadata']['qualified_name'] for item in projected['project']['artifacts'] if item['kind'] == 'section']
        self.assertEqual(sections, ['Cel', 'Cel / Sekcja', 'Cel / Wynik'])
        plan = self.file_plan('model.md', 'delete_symbol', symbol={'qualified_name': 'Cel / Sekcja', 'line': 2})
        self.execute(plan)
        self.assertEqual((self.root / 'model.md').read_text(), '# Cel\n## Wynik\nDalej\n')
