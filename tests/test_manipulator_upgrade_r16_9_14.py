"""Replay the observed input failure and test the actual consumer boundaries."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from lion_studio.branch_development import BranchDevelopment, REQUEST_KIND
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_coordination import precursor, prepare_coordination
from lion_studio.development_input_limits import outline_input_contract
from lion_studio.development_outline import prepare_outline, prepare_attempt, RECOVERY_POLICY
from lion_studio.development_sources import projected_file
from lion_studio.development_worker import worker_input_contract
from lion_studio.local_model_capacity import capacity_budget
from lion_studio.self_model import load_component_catalog
from lion_studio.store import ConflictError, digest
import test_runtime_bridge as runtime_fixture
import test_development_r16_8_coordination as coordination_fixture


FIXTURE = Path(__file__).parent / 'fixtures/manipulator_input_incident_r16_9_14.json'


class ManipulatorInputTests(unittest.TestCase):
    def incident(self):
        return json.loads(FIXTURE.read_text(encoding='utf-8'))

    def test_saved_12000_program_keeps_exact_observed_failure_and_prompt(self):
        record = self.incident(); run = record['run']; before = deepcopy(run)
        prepared = prepare_outline(run)
        self.assertEqual(prepared['status'], 'BLOCKED')
        self.assertEqual(prepared['reason'], 'LOCAL_OUTLINE_INPUT_BUDGET')
        self.assertEqual(prepared['metrics']['characters'], 15519)
        self.assertEqual(prepared['metrics']['limit_characters'], 12000)
        self.assertEqual(prepared['prompt_sha256'], record['prompt_sha256'])
        self.assertEqual(run, before)

    def test_same_incident_under_new_bound_contract_preserves_all_source_and_goal(self):
        run = self.incident()['run']; run['outline_input_contract'] = outline_input_contract()
        before = deepcopy(run); result = prepare_outline(run)
        self.assertEqual(result['status'], 'READY')
        self.assertGreater(result['metrics']['characters'], 12000)
        self.assertEqual(result['metrics']['limit_characters'], 30000)
        wire = prompt_data(result['prompt'])
        self.assertEqual(wire['description'], run['description'])
        self.assertEqual(wire['outline_input_contract'], outline_input_contract())
        for row, original in zip(wire['source_package'], run['planning_data']['source_package']):
            self.assertEqual(row['content'], original['content'])
            self.assertEqual(row['context_windows'], original['context_windows'])
            self.assertEqual(row['sha256'], original['sha256'])
        self.assertEqual(run, before)
        self.assertEqual(result['external_send_count'], 0)
        self.assertNotEqual(result['prompt_sha256'], self.incident()['prompt_sha256'])

    def test_first_and_correction_attempt_share_new_limit_and_are_bound_separately(self):
        run = self.incident()['run']; run['outline_input_contract'] = outline_input_contract()
        run['outline_recovery_policy'] = RECOVERY_POLICY
        outputs = []
        for ordinal, tokens in [(1, 2048), (2, 4096)]:
            attempt = {'id': run['id'] + '-local-outline-' + str(ordinal),
                       'ordinal': ordinal, 'max_tokens': tokens, 'parent_digest': 'b' * 64,
                       'failure_reason': 'LOCAL_OUTLINE_TRUNCATED'}
            result = prepare_attempt(run, attempt)
            self.assertEqual(result['status'], 'READY')
            self.assertEqual(result['metrics']['limit_characters'], 30000)
            self.assertEqual(result['input']['description'], run['description'])
            self.assertEqual(result['metrics']['output_tokens'], tokens)
            outputs.append(result['attempt']['invocation_context_digest'])
        self.assertNotEqual(*outputs)

    def test_30000_boundary_checks_whole_lpcl_without_truncation(self):
        from test_development_outline_r16_9 import OutlineContractTests
        def rendered(size):
            run = OutlineContractTests().run_fixture('Sprawdź wskazany kod.')
            text = '#' + 'x' * size + '\n'
            pin = run['source_pins'][0]
            pin.update(sha256=sha256(text.encode()).hexdigest(), bytes=len(text.encode()))
            run['source_baseline'] = {pin['path']: text}
            row = {'text': text, 'sha256': pin['sha256'], 'bytes': pin['bytes']}
            run['planning_data']['source_package'] = [projected_file(pin['path'], row, run['description'], len(text))]
            run['outline_input_contract'] = outline_input_contract()
            return run, prepare_outline(run)
        size = 22000
        for _ in range(8):
            run, result = rendered(size)
            if result['metrics']['characters'] == 30000: break
            size += 30000 - result['metrics']['characters']
        self.assertEqual(result['metrics']['characters'], 30000)
        self.assertEqual(result['status'], 'READY')
        self.assertEqual(prompt_data(result['prompt'])['source_package'][0]['content'], run['source_baseline']['run_studio.py'])
        run, over = rendered(size + 1)
        self.assertEqual(over['metrics']['characters'], 30001)
        self.assertEqual(over['status'], 'BLOCKED')
        self.assertIn('przy limitach 30000', over['needs'][0]['reason'])

    def test_input_limit_cannot_silently_change_contract_or_worker_contracts(self):
        run = self.incident()['run']; run['outline_input_contract'] = outline_input_contract()
        run['outline_input_contract']['prompt_characters'] = 40000
        with self.assertRaisesRegex(ValueError, 'INPUT_CONTRACT_CHANGED'): prepare_outline(run)
        worker = worker_input_contract()
        self.assertEqual(worker['transport_characters'], 12000)
        self.assertEqual(worker['revision_prompt_characters'], 12000)

    def test_css_is_part_of_each_manipulator_definition_with_new_revision(self):
        catalog = load_component_catalog()
        old = json.loads((Path(__file__).parent / 'fixtures/manipulator_catalog_r16_9_13.json').read_text())
        for item in catalog['items']:
            if item['component_id'] not in old: continue
            self.assertEqual(item['definition_revision'], old[item['component_id']] + 1)
            sources = {row['path']: row['role'] for row in item['source_refs']}
            self.assertEqual(sources['src/lion_studio/web/scene-controls.css'], 'configuration')
            self.assertIn('src/lion_studio/web/scene-controls.js', sources)


class ReferenceContinuationTests(unittest.TestCase):
    def owner(self):
        run = json.loads(FIXTURE.read_text(encoding='utf-8'))['run']
        def resolve(ref):
            return {'kind': 'UI_COMPONENT' if ref == 'ui:scene.controls' else 'REGISTRY', 'id': ref}
        return SimpleNamespace(model=SimpleNamespace(_resolve_ref=resolve),
                               _load=lambda _: {'payload': deepcopy(run)}), run

    def test_observed_string_predecessor_accepts_same_string_or_typed_subject(self):
        owner, run = self.owner(); before = deepcopy(run)
        for ref in ['ui:scene.controls', {'kind': 'UI_COMPONENT', 'id': 'ui:scene.controls'}]:
            result = precursor(owner, {'id': 'new-preview', 'predecessor_id': run['id'],
                                      'description': run['description'], 'ref': ref})
            self.assertEqual(result['id'], run['id'])
        self.assertEqual(run, before)

    def test_changed_goal_subject_kind_project_or_snapshot_still_rejected(self):
        owner, run = self.owner()
        body = {'id': 'new-preview', 'predecessor_id': run['id'], 'description': run['description'], 'ref': run['reference']}
        with self.assertRaisesRegex(ConflictError, 'GOAL_CHANGED'): precursor(owner, {**body, 'description': 'Inne zadanie'})
        for ref in ['ui:other', {'kind': 'REGISTRY', 'id': 'ui:scene.controls'},
                    {'kind': 'UI_COMPONENT', 'id': 'ui:scene.controls', 'project_id': 'other'},
                    {'kind': 'UI_COMPONENT', 'id': 'ui:scene.controls', 'snapshot_id': 'other'}]:
            with self.subTest(ref=ref), self.assertRaisesRegex(ConflictError, 'SUBJECT_CHANGED'):
                precursor(owner, {**body, 'ref': ref})

    def test_list_normalizes_ui_string_without_registering_or_matching_other_subjects(self):
        owner, run = self.owner(); service = BranchDevelopment.__new__(BranchDevelopment)
        service.root = Path('/isolated-source'); service.model = owner.model
        run['source_root_binding'] = digest(str(service.root)); run['created_at'] = '2026-10-22'
        other = deepcopy(run); other['id'] = 'other'; other['subject_ref'] = {'kind': 'UI_COMPONENT', 'id': 'ui:other'}
        records = {run['id']: {'id': run['id'], 'payload': run}, 'other': {'id': 'other', 'payload': other}}
        service.registry = SimpleNamespace(query=lambda **kw: {'items': [{'id': k} for k in records], 'has_more': False},
                                           get=lambda key: {'artifact': deepcopy(records[key])})
        service._result = lambda record: {'run': deepcopy(record['payload'])}
        result = service.list(reference='ui:scene.controls')
        self.assertEqual(result['reference'], {'kind': 'UI_COMPONENT', 'id': 'ui:scene.controls'})
        self.assertEqual([row['id'] for row in result['items']], [run['id']])
        self.assertEqual(service.list(reference='ui:unregistered')['items'], [])
        for invalid in [17, [], {}, {'id': 'missing-kind'}]:
            with self.assertRaisesRegex(ValueError, 'LIST_REFERENCE'): service.list(reference=invalid)

    def test_larger_owner_ceiling_is_new_evidence_once_without_old_activation(self):
        fixture = coordination_fixture.CoordinationTests(); owner = fixture.owner()
        old = fixture.save_waiting(owner, [{'kind': 'CAPABILITY', 'capability': 'LOCAL_OUTLINE_INPUT_BUDGET_OR_CONTEXT_SELECTION', 'reason': 'Limit 12000.'}])
        old.update(state='OUTLINE_BLOCKED', outline_preflight={'status': 'BLOCKED', 'reason': 'LOCAL_OUTLINE_INPUT_BUDGET', 'metrics': {'limit_characters': 12000}}, operator_activation={'event': 'OLD'})
        owner.registry.records['root'] = deepcopy(old); before = deepcopy(owner.registry.records)
        body = fixture.body('next', predecessor_id='root')
        result = prepare_coordination(owner, body, old['source_pins'], [fixture.projected(owner)], outline_input_contract=outline_input_contract())
        self.assertEqual(result['state'], 'READY')
        proof = next(row for row in result['capability_evidence'] if row['capability'] == 'LOCAL_OUTLINE_INPUT_BUDGET_OR_CONTEXT_SELECTION')
        self.assertEqual(proof['value'], 30000)
        self.assertEqual(proof['successor_contract']['prompt_characters'], 30000)
        self.assertNotIn('operator_activation', result)
        self.assertEqual(owner.registry.records, before)
        # A new ceiling is not new evidence after it has already been used.
        old['outline_preflight']['metrics']['limit_characters'] = 30000
        old['coordination']['fingerprint'] = result['fingerprint']
        owner.registry.records['root'] = old
        unchanged = prepare_coordination(owner, body, old['source_pins'], [fixture.projected(owner)], outline_input_contract=outline_input_contract())
        self.assertEqual(unchanged['state'], 'DEFERRED')


class LargerLocalRuntimeTests(unittest.TestCase):
    setUp = runtime_fixture.RuntimeBridgeTests.setUp
    tearDown = runtime_fixture.RuntimeBridgeTests.tearDown

    def test_runtime_transports_exact_30000_local_characters(self):
        text = 'Ż' * 30000
        result = self.bridge.invoke_model({'provider': 'local_model', 'message': text})
        posts = [row for row in self.requests if row[0] == 'POST' and row[1] == '/v1/chat/completions']
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0][2]['messages'][-1]['content'], text)
        self.assertEqual(result['status'], 'COMPLETED')

    def test_runtime_rejects_overflow_and_keeps_gateway_limit(self):
        for provider, length in [('local_model', 30001), ('gateway', 8001)]:
            with self.assertRaisesRegex(ValueError, 'RUNTIME_MODEL_MESSAGE'):
                self.bridge.invoke_model({'provider': provider, 'message': 'x' * length})
        self.assertEqual(self.requests, [])


class ProviderTokenBudgetTests(unittest.TestCase):
    def test_character_admission_does_not_override_measured_context(self):
        calls = []
        def request(provider, path, body):
            calls.append(path)
            return {'prompt': 'Exact rendered template'} if path == '/apply-template' else {'tokens': [1] * 7800}
        listing = {'data': [{'id': 'local', 'owned_by': 'llamacpp', 'meta': {'n_ctx': 8192}}]}
        with self.assertRaisesRegex(ValueError, 'RUNTIME_LOCAL_CONTEXT_EXHAUSTED'):
            capacity_budget(listing, 'local', [{'role': 'user', 'content': 'x' * 30000}], 2048, request)
        self.assertEqual(calls, ['/apply-template', '/tokenize'])


if __name__ == '__main__': unittest.main()
