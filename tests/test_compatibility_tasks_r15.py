"""Real source/registry events, durable rules, task idempotence and stale evidence."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.compatibility_tasks import CompatibilityTasks, SCHEMA
from lion_studio.operational_spaces import OperationalSpaces
from lion_studio.source_workspace import SourceError
from lion_studio.store import ConflictError


class CompatibilityTasksR15Tests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'source'; self.root.mkdir()
        self.workspace = Path(self.temp.name) / 'workspace'
        (self.root / 'src').mkdir(); (self.root / 'docs').mkdir(); (self.root / 'tests').mkdir()
        (self.root / 'src/main.py').write_text('def hello():\n    return 1\n', encoding='utf-8')
        (self.root / 'docs/API.md').write_text('# API\n', encoding='utf-8')
        (self.root / 'tests/test_main.py').write_text('# Existing file is not a passed test.\n', encoding='utf-8')
        self.spaces = OperationalSpaces(self.workspace, self.root)
        self.registry = self.spaces.registry
        indexed = self.spaces.index_sources(['src/main.py', 'docs/API.md', 'tests/test_main.py'])['items']
        self.files = {item['metadata']['source_workspace']['path']: item for item in indexed}
        self.file = self.files['src/main.py']
        self.doc = self.files['docs/API.md']
        self.function = self.spaces.save({'name': 'Greeting', 'kind': 'FUNCTIONALITY'})['definition']
        self.scope = self.spaces.save({'name': 'Implementation', 'kind': 'SCOPE', 'functionality_id': self.function['id'],
                    'seeds': [item['id'] for item in indexed], 'profile': {'max_depth': 0}})['definition']
        self.baseline = self.spaces.capture(self.scope['id'])['snapshot']
        self.tasks = CompatibilityTasks(self.workspace, self.root)

    def rule(self, **fields):
        return self.tasks.save_rule({'name': 'Keep greeting compatible', 'artifact_ids': [self.file['id']],
            'events': ['SOURCE_CHANGED'], 'tasks': [{'key': 'test', 'title': 'Test greeting contract', 'kind': 'TEST',
                'target_path': 'tests/test_main.py'}, {'key': 'docs', 'title': 'Update API documentation', 'kind': 'DOCUMENTATION',
                'target_artifact_id': self.doc['id']}], **fields})['rule']

    def change(self, text='def hello():\n    return 2\n'):
        (self.root / 'src/main.py').write_text(text, encoding='utf-8')

    def evaluate(self, **fields):
        return self.tasks.evaluate(self.baseline['id'], **fields)

    def test_unchanged_source_does_not_schedule_or_claim_existing_test_passed(self):
        self.rule()
        result = self.evaluate()
        self.assertEqual([], result['events']); self.assertEqual([], result['items'])
        self.assertEqual('NONE', result['runtime_effect'])
        self.assertEqual('NOT_VERIFIED_BY_RULE_EVALUATION', result['summary']['runtime_compatibility'])
        self.assertEqual('def hello():\n    return 1\n', (self.root / 'src/main.py').read_text())

    def test_actual_byte_change_without_registry_refresh_creates_two_tasks_and_survives_restart(self):
        rule = self.rule(); self.change()
        current = self.registry.get(self.file['id'])['artifact']
        self.assertEqual(self.file['revision'], current['revision'])
        evaluated = self.evaluate()
        self.assertEqual(1, len(evaluated['events'])); self.assertEqual(2, len(evaluated['items']))
        self.assertEqual('OBSERVED_SOURCE_BYTES', evaluated['events'][0]['basis'])
        reopened = CompatibilityTasks(self.workspace, self.root)
        self.assertEqual(rule['id'], reopened.rules(self.file['id'])['items'][0]['id'])
        self.assertEqual({t['id'] for t in evaluated['items']}, {t['id'] for t in reopened.tasks(self.file['id'])['items']})
        for task in evaluated['items']:
            self.assertEqual('OPEN', task['status']); self.assertEqual([], task['evidence'])
            self.assertEqual('NOT_RUN_NO_RESULT', task['evidence_qualification'])
            self.assertEqual('CURRENT_OBSERVATION', task['currentness'])

    def test_repeat_and_concurrent_evaluation_are_idempotent_and_keep_disposition(self):
        self.rule(); self.change()
        first = self.evaluate()
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda _: CompatibilityTasks(self.workspace, self.root).evaluate(self.baseline['id']), range(3)))
        ids = {t['id'] for t in first['items']}
        self.assertTrue(all(ids == {t['id'] for t in result['items']} for result in results))
        self.assertEqual(2, self.tasks.tasks()['total'])
        test = next(t for t in first['items'] if t['kind'] == 'TEST')
        done = self.tasks.update_task(test['id'], test['revision'], 'DONE', [
            {'kind': 'TEST_RESULT', 'ref': 'report:run-1', 'description': 'Operator supplied run log for these exact bytes.', 'result': 'PASS'}])['task']
        repeated = self.evaluate()
        repeated_test = next(t for t in repeated['items'] if t['id'] == test['id'])
        self.assertEqual(done['revision'], repeated_test['revision']); self.assertEqual('DONE', repeated_test['status'])
        self.assertEqual('OPERATOR_REPORTED_NOT_INDEPENDENTLY_VERIFIED', repeated_test['evidence_qualification'])

    def test_preview_does_not_write_tasks(self):
        self.rule(); self.change()
        before = self.registry.summary()['total']
        evaluated = self.evaluate(persist=False)
        self.assertEqual(2, len(evaluated['items'])); self.assertTrue(all(t['revision'] == 0 for t in evaluated['items']))
        self.assertEqual(before, self.registry.summary()['total']); self.assertEqual(0, self.tasks.tasks()['total'])

    def test_exact_path_selectors_and_context_filter_do_not_match_basename(self):
        self.rule(artifact_ids=[], paths=['src/main.py'])
        self.change(); evaluated = self.evaluate(artifact_id=self.file['id'])
        self.assertEqual(2, len(evaluated['items']))
        self.assertEqual(1, self.tasks.rules(self.file['id'])['total'])
        self.assertEqual(0, self.tasks.rules(self.doc['id'])['total'])
        self.assertEqual(1, self.tasks.tasks(self.doc['id'])['total'])  # explicit documentation target
        self.assertEqual(0, self.evaluate(artifact_id=self.doc['id'])['summary']['events'])
        self.assertEqual([], self.tasks.observe(paths=['docs/API.md'])['items'])

    def test_uncovered_changes_and_disabled_rules_are_explicit(self):
        self.rule(enabled=False); self.change()
        result = self.evaluate()
        self.assertEqual(1, len(result['events'])); self.assertEqual(1, len(result['uncovered_events']))
        self.assertEqual([], result['items'])

    def test_rule_and_task_cas_and_changed_source_reject_stale_completion(self):
        rule = self.rule(); self.change()
        task = self.evaluate()['items'][0]
        in_progress = self.tasks.update_task(task['id'], task['revision'], 'IN_PROGRESS')['task']
        with self.assertRaises(ConflictError):
            self.tasks.update_task(task['id'], task['revision'], 'IN_PROGRESS')
        self.change('def hello():\n    return 3\n')
        with self.assertRaisesRegex(ConflictError, 'SOURCE_CHANGED_AGAIN'):
            self.tasks.update_task(task['id'], in_progress['revision'], 'DONE', [{'kind': 'TEST_RESULT', 'ref': 'log', 'description': 'old', 'result': 'PASS'}])
        replacement = self.evaluate()
        self.assertFalse({task['id']}.intersection(t['id'] for t in replacement['items']))
        with self.assertRaises(ConflictError):
            self.tasks.save_rule({'id': rule['id'], 'name': 'wrong revision', 'paths': ['src/main.py'], 'tasks': [{'key': 'r', 'title': 'Review', 'kind': 'REVIEW'}]}, 0)

    def test_changed_rule_invalidates_tasks_without_rewriting_history(self):
        rule = self.rule(); self.change(); task = self.evaluate()['items'][0]
        self.tasks.save_rule({'id': rule['id'], 'name': rule['name'], 'artifact_ids': rule['artifact_ids'],
            'events': rule['events'], 'tasks': rule['tasks'], 'enabled': False}, rule['revision'])
        current = self.tasks.tasks()['items'][0]
        self.assertEqual('RULE_CHANGED', current['currentness'])
        with self.assertRaisesRegex(ConflictError, 'RULE_CHANGED'):
            self.tasks.update_task(task['id'], task['revision'], 'IN_PROGRESS')
        waived = self.tasks.update_task(task['id'], task['revision'], 'WAIVED', [
            {'kind': 'MANUAL_REVIEW', 'ref': 'decision:changed-rule', 'description': 'Superseded requirement.'}])['task']
        self.assertEqual('WAIVED', waived['status']); self.assertEqual('RULE_CHANGED', waived['evidence_context'])

    def test_done_requires_evidence_and_test_pass_report_not_a_test_file(self):
        self.rule(); self.change(); task = next(t for t in self.evaluate()['items'] if t['kind'] == 'TEST')
        for evidence in (None, [], [{'kind': 'MANUAL_REVIEW', 'ref': 'tests/test_main.py', 'description': 'File exists.'}],
                         [{'kind': 'TEST_RESULT', 'ref': 'log', 'description': 'Failed.', 'result': 'FAIL'}]):
            with self.assertRaises(ValueError):
                self.tasks.update_task(task['id'], task['revision'], 'DONE', evidence)
        self.assertEqual('OPEN', self.tasks.tasks()['items'][0]['status'])

    def test_artifact_metadata_change_is_observed_separately_from_file_bytes(self):
        self.rule(events=['ARTIFACT_CHANGED'])
        self.registry.put({'id': self.file['id'], 'description': 'Changed contract meaning'}, self.file['revision'])
        result = self.evaluate()
        self.assertEqual(['ARTIFACT_CHANGED'], [e['change_kind'] for e in result['events']])
        self.assertEqual(2, len(result['items']))

    def test_relation_changes_are_typed_and_candidates_never_become_runtime_evidence(self):
        self.rule(artifact_ids=[], relation_kinds=['DESCRIBES'], events=['RELATION_CHANGED'])
        relation = self.registry.link({'id': 'edge:documentation', 'source': self.doc['id'], 'target': self.file['id'],
            'kind': 'DESCRIBES', 'scope': 'AS_IS'})['relation']
        self.registry.link({'id': 'edge:candidate', 'source': self.doc['id'], 'target': self.file['id'],
            'kind': 'MAY_CALL_CANDIDATE', 'scope': 'CANDIDATE'})
        result = self.evaluate()
        self.assertEqual(1, len(result['events'])); self.assertEqual(relation['id'], result['events'][0]['relation_id'])
        self.assertEqual('DECLARED_RELATION_REVISION', result['events'][0]['basis'])
        self.assertTrue(all(t['currentness'] == 'CURRENT_OBSERVATION' for t in result['items']))
        newer = self.spaces.capture(self.scope['id'])['snapshot']
        self.registry.link({'id': relation['id'], 'scope': 'TARGET'}, relation['revision'])
        removal = self.tasks.evaluate(newer['id'])
        self.assertIsNone(removal['events'][0]['after'])
        self.assertTrue(all(t['currentness'] == 'CURRENT_OBSERVATION' for t in removal['items']))

    def test_target_and_generation_tasks_are_distinct_proposals_not_observed_changes(self):
        self.rule()
        proposed = [{'artifact_id': self.file['id'], 'change_kind': 'SOURCE_CHANGED', 'description': 'New greeting protocol'}]
        target = self.evaluate(intent='TARGET', proposed_changes=proposed)
        generated = self.evaluate(intent='GENERATION', generation=2, proposed_changes=proposed)
        self.assertEqual('PROPOSED_CHANGE_NOT_OBSERVED', target['events'][0]['basis'])
        self.assertTrue(all(t['currentness'] == 'PLANNED_NOT_OBSERVED' for t in generated['items']))
        self.assertFalse({t['id'] for t in target['items']}.intersection(t['id'] for t in generated['items']))
        task = next(t for t in generated['items'] if t['kind'] == 'DOCUMENTATION')
        with self.assertRaisesRegex(ConflictError, 'PLANNED_TASK'):
            self.tasks.update_task(task['id'], task['revision'], 'DONE', [{'kind': 'DOCUMENT_REVISION', 'ref': 'future', 'description': 'not observed'}])
        with self.assertRaises(ValueError):
            self.evaluate(proposed_changes=proposed)

    def test_foreign_root_namespace_and_unsafe_paths_never_read_foreign_bytes(self):
        self.rule()
        foreign = Path(self.temp.name) / 'foreign'; foreign.mkdir(); (foreign / 'src').mkdir(); (foreign / 'src/main.py').write_text('foreign secret')
        other = CompatibilityTasks(self.workspace, foreign)
        self.assertEqual(0, other.rules()['total'])
        with patch.object(other.source, '_file', side_effect=AssertionError('must not read')):
            result = other.evaluate(self.baseline['id'])
        self.assertEqual([], result['events']); self.assertFalse(result['summary']['complete_within_baseline'])
        self.assertTrue(all(g['status'] == 'FOREIGN_OR_UNRESOLVED_ROOT' for g in result['observations']))
        for path in ('../outside.py', '/tmp/outside.py', 'src\\main.py', '.git/config', 'src/main.py/../../oops'):
            with self.assertRaises(SourceError):
                self.rule(paths=[path])
        (self.root / 'link.py').symlink_to(foreign / 'src/main.py')
        with self.assertRaises(SourceError):
            self.rule(paths=['link.py'])

    def test_source_deletion_is_a_change_but_unreadable_source_is_an_explicit_gap(self):
        self.rule(); (self.root / 'src/main.py').unlink()
        result = self.evaluate(); self.assertEqual('MISSING', result['events'][0]['after']['status'])
        self.change()
        with patch.object(self.tasks.source, '_file', side_effect=SourceError('access denied')):
            unavailable = self.evaluate()
        self.assertEqual([], unavailable['events']); self.assertTrue(unavailable['observations'])
        self.assertFalse(unavailable['summary']['complete_within_baseline'])

    def test_observe_latest_scope_after_owner_receipt_is_advisory_idempotent_and_bounded_to_paths(self):
        self.rule(); self.change()
        result = self.tasks.observe(['src/main.py'], {'receipt_id': 'source:receipt-1', 'kind': 'EXECUTE', 'opaque': 'not copied'})
        self.assertEqual(2, len(result['items'])); self.assertEqual(1, result['summary']['evaluated_scopes'])
        self.assertEqual({'receipt_id': 'source:receipt-1', 'kind': 'EXECUTE'}, result['source_receipt_ref'])
        self.assertEqual(2, self.tasks.observe(['src/main.py'])['summary']['required_tasks'])
        newer = self.spaces.capture(self.scope['id'])['snapshot']
        self.assertNotEqual(self.baseline['id'], newer['id'])
        observed = self.tasks.observe(['src/main.py'])
        self.assertEqual([], observed['items'])  # latest baseline, not old history replay
        self.assertEqual(newer['id'], observed['evaluations'][0]['snapshot_id'])

    def test_strict_dispatch_and_no_unbounded_global_rule(self):
        with self.assertRaises(ValueError):
            self.tasks.dispatch('compatibility.rules', {'source_root': '/tmp'})
        with self.assertRaises(ValueError):
            self.tasks.save_rule({'name': 'global', 'tasks': [{'key': 'x', 'title': 'Do everything', 'kind': 'REVIEW'}]})
        with self.assertRaises(ValueError):
            self.rule(tasks=[{'key': 'exec', 'title': 'Shell', 'kind': 'COMMAND', 'command': 'anything'}])
        self.assertEqual(SCHEMA, self.tasks.dispatch('compatibility.rules')['schema'])


if __name__ == '__main__':
    unittest.main()
