"""Source identity/delivery regressions without models, network or fixture reads."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.source_resources import MissionSourceResources
from lion_studio.source_workspace import SourceWorkspace, SourceError, SourceConflict
from lion_studio import resource_transport


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def resource_context():
    return {'cognitive_resource_input': {'policy': resource_transport.POLICY,
            'host_id': resource_transport.HOST_ID}}


class StubOwner:
    def __init__(self, files):
        self.files = files
        self.reads = []

    def read(self, path):
        self.reads.append(path)
        if path not in self.files:
            raise FileNotFoundError(path)
        text = self.files[path]
        return {'path': path, 'kind': 'file', 'text': text, 'sha256': sha(text), 'readonly': False}


class ResourceTests(unittest.TestCase):
    def setUp(self):
        self.owner = StubOwner({'one.py': 'def alpha():\r\n    return "żółć"\r\n',
                                'README.md': '# Project\nRole without final newline'})
        self.state = {}
        self.resources = MissionSourceResources(self.owner, self.state)
        self.receiver = {'recipient_id': 'worker:one', 'call_id': 'call:one', 'provider': 'LOCAL'}

    def capture(self):
        return self.resources.capture('mission:one', ['one.py', 'README.md'],
            expected_sha256={path: sha(text) for path, text in self.owner.files.items()})

    def read(self, snapshot, path='one.py', **kwargs):
        return self.resources.read('mission:one', snapshot['id'], path, **self.receiver, **kwargs)

    def test_two_sources_and_exact_crlf_bytes_survive_owner_changes(self):
        snapshot = self.capture()
        original = self.owner.files['one.py']
        self.owner.files['one.py'] = 'changed after capture\n'
        first = self.read(snapshot)
        self.assertEqual(first['content'], original)
        self.assertEqual(first['sha256'], sha(original))
        self.assertEqual(first['content_sha256'], sha(original))
        self.assertEqual(len(snapshot['resources']), 2)
        self.assertIn('HOST_MATERIALIZED', first['receipt']['qualification'])
        self.assertNotIn('model_read', first['receipt'])
        self.assertEqual(self.owner.reads, ['one.py', 'README.md'])

    def test_pin_mismatch_does_not_publish_partial_snapshot(self):
        with self.assertRaisesRegex(SourceConflict, 'PIN_MISMATCH'):
            self.resources.capture('mission:one', ['one.py', 'README.md'],
                expected_sha256={'README.md': '0' * 64})
        self.assertNotIn('mission_source_resources', self.state)

    def test_candidate_is_distinct_and_never_mutates_base_or_owner(self):
        snapshot = self.capture()
        candidate = self.resources.candidate('mission:one', snapshot['id'],
            [{'path': 'one.py', 'content': 'def alpha():\n    return 2\n'}], artifact_id='implementation')
        self.assertNotEqual(snapshot['id'], candidate['id'])
        self.assertEqual(candidate['kind'], 'CANDIDATE')
        self.assertEqual(self.read(snapshot)['content'], self.owner.files['one.py'])
        self.assertEqual(self.read(candidate)['content'], 'def alpha():\n    return 2\n')
        self.assertEqual(self.read(candidate, 'README.md')['content'], self.owner.files['README.md'])
        with self.assertRaisesRegex(SourceError, 'OUTSIDE_BASE_SCOPE'):
            self.resources.candidate('mission:one', snapshot['id'],
                [{'path': 'other.py', 'content': ''}], artifact_id='implementation')

    def test_new_file_must_be_explicitly_scoped_and_base_stays_absent(self):
        snapshot = self.resources.capture('mission:one', ['new.py'], allow_missing=['new.py'])
        with self.assertRaisesRegex(SourceError, 'ABSENT_AT_BASE'):
            self.read(snapshot, 'new.py')
        candidate = self.resources.candidate('mission:one', snapshot['id'],
            [{'path': 'new.py', 'content': ''}], artifact_id='implementation')
        self.assertEqual(self.read(candidate, 'new.py')['content'], '')
        self.assertNotIn('new.py', self.owner.files)

    def test_scope_does_not_cross_missions_or_paths(self):
        snapshot = self.capture()
        with self.assertRaisesRegex(SourceError, 'SNAPSHOT_SCOPE'):
            self.resources.read('mission:two', snapshot['id'], 'one.py', **self.receiver)
        with self.assertRaisesRegex(SourceError, 'OUTSIDE_SNAPSHOT'):
            self.read(snapshot, 'other.py')

    def test_small_pages_reassemble_exact_unicode_source(self):
        snapshot = self.capture()
        text = self.owner.files['one.py']
        pages = []; offset = 0
        while offset < len(text):
            row = self.read(snapshot, start_line=1, end_line=2, offset=offset, limit=5)
            pages.append(row['content']); offset = row['end_offset']
        self.assertEqual(''.join(pages), text)
        self.assertEqual(sha(''.join(pages)), sha(text))
        self.assertEqual(row['coordinate_units'], 'PYTHON_TEXT_CHARACTERS;LINES_1_BASED')

    def test_search_and_structure_use_frozen_version(self):
        snapshot = self.capture()
        self.owner.files['one.py'] = 'def beta(): pass\n'
        search = self.resources.search('mission:one', snapshot['id'], 'one.py', 'alpha', **self.receiver)
        self.assertEqual(len(search['matches']), 1)
        self.assertEqual(search['matches'][0]['read']['snapshot_id'], snapshot['id'])
        structure = self.resources.structure('mission:one', snapshot['id'], 'one.py', **self.receiver)
        self.assertEqual(structure['symbols'][0]['name'], 'alpha')
        self.assertIn('NOT_RUNTIME', structure['qualification'])

    def test_receipt_is_recipient_specific_and_delivery_requires_exact_payload(self):
        snapshot = self.capture()
        first = self.read(snapshot)
        second = self.resources.read('mission:one', snapshot['id'], 'one.py',
            recipient_id='reviewer:two', call_id='call:two', provider='SAAS')
        self.assertNotEqual(first['receipt']['id'], second['receipt']['id'])
        with self.assertRaisesRegex(SourceError, 'NOT_IN_COMPILED'):
            self.resources.record_delivery('mission:one', first['receipt']['id'],
                **self.receiver, compiled_payload='only a reference')
        payload = 'DATA=' + json.dumps({'resource': first}, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        delivered = self.resources.record_delivery('mission:one', first['receipt']['id'],
            **self.receiver, compiled_payload=payload)
        self.assertEqual(delivered['compiled_payload_sha256'], sha(payload))
        self.assertIn('NOT_SUBMISSION_MODEL_READ_OR_COMPLETION', delivered['qualification'])
        with self.assertRaisesRegex(SourceError, 'RECIPIENT_SCOPE'):
            self.resources.record_delivery('mission:one', first['receipt']['id'],
                recipient_id='other', call_id='call:one', provider='LOCAL', compiled_payload=payload)

    def test_input_packet_is_byte_backed_and_bound_to_one_call(self):
        content = 'RUN=cognitive-x\nDATA={"goal":"żółć"}\n'
        snapshot = self.resources.capture_input('mission:one', content, **self.receiver)
        self.assertEqual(self.read(snapshot, 'input.lpcl')['content'], content)
        self.assertEqual(self.owner.reads, [])
        with self.assertRaisesRegex(SourceError, 'INPUT_RECIPIENT_SCOPE'):
            self.resources.read('mission:one', snapshot['id'], 'input.lpcl',
                recipient_id='worker:two', call_id='call:one', provider='LOCAL')

    def test_materialized_windows_preserve_partial_identity_and_need_resource_ids(self):
        text = self.owner.files['one.py']; whole = sha(text)
        windows = [{'path': 'one.py', 'content': text[lo:hi], 'sha256': whole,
                    'original_sha256': whole, 'start_offset': lo, 'end_offset': hi,
                    'start_line': 1, 'end_line': 2, 'file_characters': len(text)}
                   for lo, hi in [(0, 5), (5, 12)]]
        snapshot = self.resources.capture_materialized('mission:one', windows,
            artifact_id='implementation', candidate_digest='c' * 64, binding_digest='b' * 64)
        self.assertEqual(self.owner.reads, [])
        self.assertFalse(snapshot['resources'][0]['whole_source_file'])
        self.assertEqual(snapshot['resources'][0]['source_sha256'], whole)
        self.assertEqual(snapshot['resources'][0]['sha256'], sha(text[:5]))
        with self.assertRaisesRegex(SourceError, 'AMBIGUOUS_WINDOWS'):
            self.read(snapshot)
        row = self.read(snapshot, snapshot['resources'][1]['resource_id'])
        self.assertEqual(row['content'], text[5:12])
        self.assertEqual(row['source_window']['source_start_offset'], 5)
        self.assertIn('WINDOW_TEXT', row['coordinate_units'])

    def test_changed_materialization_receipt_cannot_attest_new_payload(self):
        snapshot = self.capture(); materialized = self.read(snapshot)
        identifier = materialized['receipt']['id']
        stored = self.state['mission_source_resources']['receipts'][identifier]
        stored['projection']['content'] = 'corrupted'
        payload = json.dumps(stored['projection'], ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        with self.assertRaisesRegex(SourceConflict, 'RECEIPT_CHANGED'):
            self.resources.record_delivery('mission:one', identifier, **self.receiver, compiled_payload=payload)

    def test_quarantine_variants_and_traversal_reject_before_any_owner_or_store_io(self):
        blocked = 'tests/fixtures/automatic_context_r16_7_5.html'
        for value in [blocked, blocked.upper(), blocked.replace('/', '\\'), '../one.py', '/one.py', 'C:/one.py']:
            with self.subTest(value=value):
                with self.assertRaises(SourceError):
                    self.resources.capture('mission:one', ['one.py', value])
                self.assertEqual(self.owner.reads, [])
                self.assertEqual(self.state, {})
                with self.assertRaises(SourceError):
                    self.resources.read('mission:one', 'not-a-snapshot', value, **self.receiver)
                self.assertEqual(self.state, {})

    def test_json_state_roundtrip_preserves_snapshot_bytes(self):
        snapshot = self.capture()
        restored = json.loads(json.dumps(self.state))
        reader = MissionSourceResources(StubOwner({}), restored)
        self.assertEqual(reader.read('mission:one', snapshot['id'], 'README.md', **self.receiver)['content'],
                         self.owner.files['README.md'])


class RealOwnerTests(unittest.TestCase):
    def test_common_database_reopen_crlf_and_symlink_isolation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'repo'; root.mkdir()
            workspace = Path(temporary) / 'workspace'
            raw = b'first\r\nsecond\r\n'
            (root / 'one.txt').write_bytes(raw)
            owner = SourceWorkspace(workspace, root)
            resources = MissionSourceResources(owner)
            snapshot = resources.capture('mission:one', ['one.txt'],
                expected_sha256={'one.txt': hashlib.sha256(raw).hexdigest()})
            (root / 'one.txt').write_bytes(b'changed\n')
            reopened = MissionSourceResources(SourceWorkspace(workspace, root))
            row = reopened.read('mission:one', snapshot['id'], 'one.txt',
                recipient_id='worker', call_id='call', provider='LOCAL')
            self.assertEqual(row['content'].encode('utf-8'), raw)
            self.assertTrue((workspace / 'studio.sqlite3').is_file())
            missing = resources.capture('mission:new', ['new.txt'], allow_missing=['new.txt'])
            self.assertFalse(missing['resources'][0]['exists'])
            self.assertFalse((root / 'new.txt').exists())
            target = Path(temporary) / 'outside.txt'; target.write_text('never read')
            try:
                (root / 'linked.txt').symlink_to(target)
            except (OSError, NotImplementedError):
                return
            with self.assertRaisesRegex(SourceError, 'LINK_OR_REPARSE'):
                resources.capture('mission:one', ['linked.txt'])

    def test_worker_capture_stores_exact_selected_bytes_without_extra_source_read(self):
        from lion_studio.problem_worker import capture, task_data
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'repo'; root.mkdir()
            text = 'first\nsecond\nthird\n'; (root / 'one.txt').write_bytes(text.encode('utf-8'))
            owner = SourceWorkspace(Path(temporary) / 'workspace', root)
            state = {'id': 'mission:worker', 'goal': 'change the second line', 'criteria': [],
                'context': resource_context(), 'observations': [], 'artifacts': {},
                'source_pins': {'one.txt': sha(text)}}
            operation = {'capability': 'source.worker', 'arguments': {'artifact_id': 'implementation',
                'task': 'change second line', 'provider': 'LOCAL',
                'sources': [{'path': 'one.txt', 'start_line': 2, 'end_line': 2}]}}
            with patch.object(owner, 'read', wraps=owner.read) as reads:
                binding = capture(state, operation, owner)
                self.assertEqual(reads.call_count, 1)
            snapshot = binding['source_resource_snapshot']
            self.assertEqual(snapshot['resources'][0]['source_start_offset'], len('first\n'))
            self.assertFalse(snapshot['resources'][0]['whole_source_file'])
            frozen = MissionSourceResources(owner).read(state['id'], snapshot['id'], 'one.txt',
                recipient_id='worker', call_id='call', provider='LOCAL')
            self.assertEqual(frozen['content'], 'second\n')
            self.assertEqual(frozen['source_window']['source_sha256'], sha(text))
            # roots is unrelated here: this work order deliberately selected no refs.
            with patch('lion_studio.problem_context.roots', return_value={}):
                packet = task_data(state, operation, binding)
            self.assertEqual(packet['files'][0]['content'], 'second\n')
            self.assertEqual(packet['source_resources']['literal_window_indices'], [0])
            self.assertIn('MODEL_READ_UNCONFIRMED', packet['source_resources']['qualification'])
            state['artifacts']['implementation'] = {'kind': 'SOURCE_CHANGES', 'value': {'changes': [
                {'path': 'one.txt', 'content': 'first\ncandidate\nthird\n'}]}}
            state['candidate_source_bases'] = {'implementation': {'one.txt': sha(text)}}
            with patch.object(owner, 'read', wraps=owner.read) as reads:
                candidate_binding = capture(state, operation, owner)
                self.assertEqual(reads.call_count, 1)
            candidate = candidate_binding['source_resource_snapshot']
            self.assertNotEqual(candidate['id'], snapshot['id'])
            self.assertEqual(candidate['resources'][0]['basis'], 'CANDIDATE')
            self.assertEqual(candidate['resources'][0]['original_sha256'], sha(text))
            self.assertEqual(candidate_binding['files'][0]['content'], 'candidate\n')

    def test_worker_reference_window_is_separate_from_editable_source(self):
        from lion_studio.problem_worker import capture, task_data
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'repo'; root.mkdir()
            (root / 'one.txt').write_bytes(b'editable\n')
            (root / 'reference.txt').write_bytes(b'reference\n')
            owner = SourceWorkspace(Path(temporary) / 'workspace', root)
            state = {'id': 'mission:worker', 'goal': 'use the reference', 'criteria': [],
                'context': resource_context(), 'observations': [], 'artifacts': {},
                'source_pins': {'one.txt': sha('editable\n')}}
            operation = {'capability': 'source.worker', 'arguments': {'artifact_id': 'implementation',
                'task': 'use reference', 'provider': 'LOCAL', 'context_refs': ['/reference'],
                'sources': [{'path': 'one.txt', 'start_line': 1, 'end_line': 1}]}}
            window = {'path': 'reference.txt', 'sha256': sha('reference\n'), 'original_sha256': sha('reference\n'),
                'start_offset': 0, 'end_offset': len('reference\n'), 'whole_file': True,
                'selection': {'path': 'reference.txt', 'start_line': 1, 'end_line': 1},
                'context_ref': '/reference', 'source_observation_id': 'owner-read', 'source_fact_digest': 'f' * 64}
            with patch('lion_studio.problem_worker.source_context_windows', return_value=[window]), \
                    patch('lion_studio.problem_context.roots', return_value={'reference': 'reference\n'}), \
                    patch.object(owner, 'read', wraps=owner.read) as reads:
                binding = capture(state, operation, owner)
                self.assertEqual(reads.call_count, 2)
                packet = task_data(state, operation, binding)
            self.assertEqual(len(binding['files']), 1)
            self.assertEqual(packet['refs']['/reference'], 'reference\n')
            self.assertEqual(packet['source_resources']['literal_window_indices'], [0, 1])
            self.assertEqual(binding['source_resource_snapshot']['resources'][1]['source_observation_id'], 'owner-read')

    def test_legacy_worker_does_not_inherit_resource_policy_from_new_code(self):
        from lion_studio.problem_worker import capture, task_data
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'repo'; root.mkdir()
            (root / 'one.txt').write_bytes(b'legacy\n')
            owner = SourceWorkspace(Path(temporary) / 'workspace', root)
            state = {'id': 'mission:legacy', 'goal': 'legacy order', 'criteria': [],
                'context': {}, 'observations': [], 'artifacts': {},
                'source_pins': {'one.txt': sha('legacy\n')}}
            operation = {'capability': 'source.worker', 'arguments': {'artifact_id': 'implementation',
                'task': 'legacy', 'provider': 'LOCAL',
                'sources': [{'path': 'one.txt', 'start_line': 1, 'end_line': 1}]}}
            with patch('lion_studio.source_resources.MissionSourceResources.capture_materialized',
                       side_effect=AssertionError('legacy snapshot creation')):
                binding = capture(state, operation, owner)
            self.assertNotIn('source_resource_snapshot', binding)
            with patch('lion_studio.problem_context.roots', return_value={}):
                packet = task_data(state, operation, binding)
            self.assertNotIn('source_resources', packet)


if __name__ == '__main__':
    unittest.main()
