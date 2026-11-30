import codecs
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lion_studio import problem_docstring_verification as header, problem_kernel, problem_verifiers
from lion_studio.problem_tools import ProblemTools, catalog, snapshot_paths
from lion_studio.source_workspace import SourceWorkspace


class ModuleDocstringTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'source'
        self.root.mkdir()
        self.source = SourceWorkspace(Path(temp.name) / 'workspace', self.root)
        self.tools = ProblemTools(self.source)
        self.path = 'launch.py'
        self.body = 'raise RuntimeError("launch must never execute")\r\n'
        self.old = '"""Zażółć."""\r\n' + self.body
        self.doc = '"""\r\nFile: launch.py\r\nPurpose: Opis żółwia.\r\nUsage: python launch.py\r\n"""'
        self.new = self.doc + '\r\n' + self.body
        self.config = {'fields': ['File', 'Purpose', 'Usage'], 'required_text': ['python launch.py']}

    def candidate(self, old, new):
        (self.root / self.path).write_bytes(old.encode())
        state = problem_kernel.create('header-test', 'Document the selected module', {}, catalog(), criteria=[])
        state['source_workflow'] = {'artifact_id': None}
        self.tools.run(state, {'capability': 'source.read', 'arguments': {'path': self.path}})
        self.tools.run(state, {'capability': 'artifact.propose', 'arguments': {
            'id': 'doc', 'kind': 'SOURCE_CHANGES', 'value': {'changes': [{'path': self.path, 'content': new}]}}})
        return state

    def check(self, state, config=None):
        return self.tools.run(state, {'capability': 'source.check', 'arguments': {
            'artifact_id': 'doc', 'behavior_provider': header.POLICY,
            'configuration': self.config if config is None else config}})

    def test_selected_candidate_is_discoverable_and_checked_without_executing_or_publishing(self):
        state = self.candidate(self.old, self.new)
        meta = self.tools.run(state, {'capability': 'verification.discover', 'arguments': {}})
        row = next(item for item in meta['providers'] if item['id'] == header.POLICY)
        self.assertTrue(row['available_for_current_pins'])
        self.assertEqual(row['candidate_artifact_id'], 'doc')
        self.assertNotIn('behavior_receipts', state)
        result = self.check(state)
        self.assertEqual(result['status'], 'PASS')
        self.assertTrue(all(result['behavior']['checks'].values()))
        self.assertEqual(result['behavior']['baseline_sha256'], sha256(self.old.encode()).hexdigest())
        self.assertEqual(result['behavior']['candidate_sha256'], sha256(self.new.encode()).hexdigest())
        self.assertEqual((self.root / self.path).read_bytes(), self.old.encode())
        self.assertEqual(self.check(state), result)
        self.assertEqual(snapshot_paths(state), [])

    def test_non_documentation_deltas_are_rejected_even_when_the_ast_is_identical(self):
        for new, check in [
                (self.new.replace('raise RuntimeError', 'raise ValueError'), 'remaining_ast_identical'),
                (self.new + '# changed\r\n', 'outside_bytes_identical'),
                ('# changed\r\n' + self.new, 'outside_bytes_identical'),
                (self.new.replace('\r\n', '\n', 1), 'line_endings'),
                (self.new.replace('Purpose: Opis żółwia.', 'Purpose:'), 'ordered_fields'),
                (self.new.replace('File: launch.py', 'Name: launch.py'), 'ordered_fields'),
                (self.new.replace('python launch.py', 'other'), 'required_text')]:
            with self.subTest(check=check):
                result = self.check(self.candidate(self.old, new))
                self.assertEqual(result['status'], 'FAIL')
                self.assertIn(check, result['behavior']['findings'])

    def test_addition_preserves_preamble_bom_and_exact_unicode_columns(self):
        prefix = codecs.BOM_UTF8.decode() + '#!/usr/bin/env python\r\n# coding: utf-8\r\n'
        before = prefix + self.body
        state = self.candidate(before, prefix + self.new)
        self.assertEqual(self.check(state)['status'], 'PASS')
        bad = codecs.BOM_UTF8.decode() + self.doc + '\r\n' + before.lstrip('\ufeff')
        self.assertEqual(self.check(self.candidate(before, bad))['status'], 'FAIL')
        original = '"""żółć"""; x = "ą"\n'
        changed = original.replace('żółć', 'gęślą')
        self.assertEqual(self.check(self.candidate(original, changed), {})['status'], 'PASS')

    def test_recheck_refuses_changed_disk_and_unrelated_candidates(self):
        state = self.candidate(self.old, self.new)
        self.assertEqual(self.check(state)['status'], 'PASS')
        (self.root / self.path).write_bytes((self.old + '# edited').encode())
        with self.assertRaisesRegex(ValueError, 'PINNED'):
            self.check(state)
        state = self.candidate(self.old, self.old.replace('RuntimeError', 'ValueError'))
        row = next(item for item in problem_verifiers.discover(state, self.source, 'doc') if item['id'] == header.POLICY)
        self.assertFalse(row['available_for_current_pins'])

    def test_compile_rejects_an_ast_that_would_not_be_a_valid_module(self):
        old = '"""Old"""\nreturn 1\n'
        result = self.check(self.candidate(old, old.replace('Old', 'New')), {})
        self.assertEqual(result['status'], 'FAIL')
        self.assertIn('compilation', result['behavior']['findings'])
