"""Exact file transport through the existing Sentinel reader; no model calls."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import resource_transport as transport


class CognitiveInputFileTests(unittest.TestCase):
    def fixture(self, text='Exact selected cognitive input.\r\n'):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        workspace = Path(temp.name) / 'workspace'
        run = {'id': 'problem-example', 'program': {'mission_id': 'mission-example'}}
        call = {'id': 'tiger-example', 'provider': 'SAAS', 'context_digest': 'a' * 64,
            'prompt_contract': {'recipient_id': 'role:exact-recipient'}, 'prompt': text}
        return workspace, run, call

    def test_preparation_and_bootstrap_have_no_filesystem_effects(self):
        workspace, run, call = self.fixture()
        with patch.object(Path, 'stat', side_effect=AssertionError('IO in pure preview')), \
                patch.object(Path, 'lstat', side_effect=AssertionError('IO in pure preview')):
            prepared = transport.prepare(workspace, run, call)
            text = transport.bootstrap(prepared['descriptor'])
        self.assertFalse(workspace.exists())
        self.assertIn('sentinel_read', text)
        self.assertIn(transport.HOST_ID, text)
        self.assertNotIn(call['prompt'], text)

    def test_unicode_crlf_and_no_final_newline_reconstruct_exactly(self):
        literal = ('Zażółć gęślą jaźń. 🦁\r\n"quoted"\\literal\n' * 900) + 'koniec'
        workspace, run, call = self.fixture(literal)
        before = deepcopy(call)
        prepared = transport.prepare(workspace, run, call)
        descriptor = transport.materialize(prepared)
        self.assertGreater(len(descriptor['chunks']), 1)
        self.assertEqual(transport.verify(descriptor)['model_delivery'], 'NOT_OBSERVED')
        pieces = []
        for chunk in descriptor['chunks']:
            raw = (Path(descriptor['directory']) / chunk['name']).read_bytes()
            self.assertLessEqual(len(raw), transport.MAX_FILE_BYTES)
            self.assertEqual(hashlib.sha256(raw).hexdigest(), chunk['sha256'])
            pieces.append(json.loads(raw)['content'])
        self.assertEqual(''.join(pieces), literal)
        self.assertEqual(call, before)

    def test_same_input_materialization_is_idempotent_without_overwrite(self):
        workspace, run, call = self.fixture()
        prepared = transport.prepare(workspace, run, call)
        descriptor = transport.materialize(prepared)
        part = Path(descriptor['directory']) / descriptor['chunks'][0]['name']
        initial = part.stat().st_mtime_ns
        self.assertEqual(transport.materialize(prepared), descriptor)
        self.assertEqual(part.stat().st_mtime_ns, initial)

    def test_parallel_same_identity_writers_publish_one_exact_bundle(self):
        workspace, run, call = self.fixture('A selected input.\n' * 5000)
        prepared = transport.prepare(workspace, run, call)
        with ThreadPoolExecutor(max_workers=8) as pool:
            values = list(pool.map(lambda _: transport.materialize(prepared), range(16)))
        self.assertTrue(all(value == prepared['descriptor'] for value in values))
        self.assertEqual(transport.verify(values[0])['status'], 'VERIFIED')
        files = list(Path(values[0]['directory']).iterdir())
        self.assertEqual(len(files), len(values[0]['chunks']) + 1)

    def test_modified_part_is_never_overwritten_or_accepted(self):
        workspace, run, call = self.fixture()
        prepared = transport.prepare(workspace, run, call)
        descriptor = transport.materialize(prepared)
        part = Path(descriptor['directory']) / descriptor['chunks'][0]['name']
        part.write_bytes(b'foreign bytes')
        with self.assertRaisesRegex(ValueError, 'PART_CHANGED'):
            transport.verify(descriptor)
        with self.assertRaisesRegex(ValueError, 'EXISTING_CONFLICT'):
            transport.materialize(prepared)
        self.assertEqual(part.read_bytes(), b'foreign bytes')

    def test_other_recipient_call_context_or_provider_gets_distinct_resource(self):
        workspace, run, call = self.fixture()
        original = transport.prepare(workspace, run, call)['descriptor']['resource_id']
        for field, value in [('id', 'tiger-other'), ('context_digest', 'b' * 64), ('provider', 'LOCAL')]:
            candidate = deepcopy(call); candidate[field] = value
            self.assertNotEqual(transport.prepare(workspace, run, candidate)['descriptor']['resource_id'], original)
        candidate = deepcopy(call); candidate['prompt_contract']['recipient_id'] = 'role:other'
        self.assertNotEqual(transport.prepare(workspace, run, candidate)['descriptor']['resource_id'], original)

    def test_tampered_directory_or_workspace_cannot_rebind_descriptor(self):
        workspace, run, call = self.fixture()
        descriptor = transport.materialize(transport.prepare(workspace, run, call))
        foreign = deepcopy(descriptor); foreign['directory'] = str(workspace.parent)
        with self.assertRaisesRegex(ValueError, 'DIRECTORY_INVALID'):
            transport.verify(foreign)
        with self.assertRaisesRegex(ValueError, 'WORKSPACE_MISMATCH'):
            transport.verify(descriptor, workspace=workspace.parent)

    def test_binding_requires_full_current_input_and_exact_recipient(self):
        workspace, run, call = self.fixture()
        descriptor = transport.prepare(workspace, run, call)['descriptor']
        with patch.object(Path, 'lstat', side_effect=AssertionError('binding must be pure')):
            self.assertTrue(transport.validate_binding(descriptor, run, call, workspace=workspace))
            for field, value in [('id', 'tiger-other'), ('provider', 'LOCAL'),
                    ('context_digest', 'b' * 64), ('prompt', 'Changed selected content')]:
                changed = deepcopy(call); changed[field] = value
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'BINDING_CHANGED'):
                    transport.validate_binding(descriptor, run, changed)
            changed = deepcopy(call); changed['prompt_contract']['recipient_id'] = 'role:other'
            with self.assertRaisesRegex(ValueError, 'BINDING_CHANGED'):
                transport.validate_binding(descriptor, run, changed)
            changed = deepcopy(run); changed['id'] = 'problem-other'
            with self.assertRaisesRegex(ValueError, 'BINDING_CHANGED'):
                transport.validate_binding(descriptor, changed, call)

    def test_unknown_descriptor_fields_fail_before_any_io(self):
        workspace, run, call = self.fixture()
        descriptor = transport.prepare(workspace, run, call)['descriptor']
        descriptor['operator_note'] = 'Do something else'
        with patch.object(Path, 'lstat', side_effect=AssertionError('invalid descriptor must not touch files')):
            with self.assertRaisesRegex(ValueError, 'DESCRIPTOR_INVALID'):
                transport.verify(descriptor)
            with self.assertRaisesRegex(ValueError, 'DESCRIPTOR_INVALID'):
                transport.bootstrap(descriptor)

    def test_hardlinked_resource_is_rejected(self):
        workspace, run, call = self.fixture()
        descriptor = transport.materialize(transport.prepare(workspace, run, call))
        part = Path(descriptor['directory']) / descriptor['chunks'][0]['name']
        alternate = workspace.parent / 'mutable-alias'
        try:
            alternate.hardlink_to(part)
        except OSError:
            self.skipTest('Hardlinks unavailable on this filesystem')
        with self.assertRaisesRegex(ValueError, 'FILE_INVALID'):
            transport.verify(descriptor)

    def test_linked_workspace_rejected_before_resource_read_or_creation(self):
        workspace, run, call = self.fixture()
        actual = workspace.parent / 'actual'; actual.mkdir()
        try:
            workspace.symlink_to(actual, target_is_directory=True)
        except OSError:
            self.skipTest('Symlink unavailable under this host token')
        prepared = transport.prepare(workspace, run, call)
        with self.assertRaisesRegex(ValueError, 'LINKED_PATH'):
            transport.materialize(prepared)
        self.assertEqual(list(actual.iterdir()), [])

    def test_invalid_or_unbound_input_does_not_materialize(self):
        workspace, run, call = self.fixture()
        for literal in ('', 'x' * (transport.MAX_CONTENT_BYTES + 1)):
            call['prompt'] = literal
            with self.assertRaisesRegex(ValueError, 'INPUT_SIZE'):
                transport.prepare(workspace, run, call)
        self.assertFalse(workspace.exists())


if __name__ == '__main__':
    unittest.main()
