"""Different task families through the same actual reducer and local owners.

Cognitive choices are controlled fixtures, not measurements of live models.
The mission compiler, journal, artifact registry, adapters, source plans and
readback are real. Negative cases exercise false proof and duplicate effects.
"""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest

from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.source_workspace import SourceWorkspace, SourceConflict
from lion_studio.development_observations import DevelopmentObservations
from lion_studio.problem_solving import ProblemSolving
from lion_studio.problem_tools import ProblemTools, catalog
from lion_studio import problem_kernel as k
from lion_studio.store import digest, ConflictError


def brief(capability, arguments, *, role='Badacz', focus='root', **extra):
    # Controlled positive inspections explicitly choose the current typed
    # admission verdict. Raw-provider contract negatives bypass this factory.
    if capability=='goal.inspect' and 'verdict' not in arguments:
        arguments={**arguments,'verdict':'ACCEPT'}
    return {'focus': focus, 'core': {'actor': role, 'relation': 'enables', 'object': 'goal',
            'order': 'current observation then experiment', 'threshold_or_void': 'missing result',
            'unknown': 'Which candidate satisfies the goal?'},
            'hypothesis': 'This operation reduces the stated gap.',
            'counter_hypothesis': 'The candidate may fail the acceptance condition.',
            'falsifier': 'Compare the observed result with the exact acceptance predicate.',
            'operation': {'capability': capability, 'arguments': arguments, 'role': role}, **extra}


class Models:
    def __init__(self, proposals, reviews=None):
        self.proposals = list(proposals); self.reviews = list(reviews or [])
        self.calls = []; self.results = {}; self.reads = []
    def submit(self, run, call):
        self.calls.append(deepcopy(call))
        if call['purpose'] == 'REVIEW':
            result = self.reviews.pop(0) if self.reviews else {
                'verdict': 'APPROVE', 'summary': 'Controlled semantic review', 'findings': [], 'unverified': []}
        elif call['purpose'] == 'DELEGATE':
            result = {'answer': 'A separately requested cognitive proposal', 'unknowns': []}
        else:
            if not self.proposals: raise AssertionError('Fixture has no next cognitive decision')
            result = self.proposals.pop(0)
            if callable(result): result = result(run)
        value = result if type(result) is dict and 'status' in result else {
            'status': 'COMPLETED', 'answer': json.dumps(result),
            'receipt': {'qualification': 'CONTROLLED_MODEL_FIXTURE;NOT_LIVE_INFERENCE', 'id': call['id']}}
        self.results[call['id']] = deepcopy(value)
        return deepcopy(value)
    def read(self, run, call):
        self.reads.append(call['id'])
        return deepcopy(self.results.get(call['id'], {'status': 'NOT_FOUND'}))


class Broker:
    def conversation(self, name, binding=None):
        return {'id': 'hm-conv-controlled', 'name': name, 'binding_epoch': 1, 'binding': binding,
                'transport': 'CHATGPT_SENTINELX_MCP',
                'qualification': 'CONTROLLED_SESSION_CONTAINER;NOT_SAAS_ACCOUNT_THREAD'}


class ProblemLoopTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix='lion-tiger-test-'); self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name); self.root = base/'project'; self.root.mkdir()
        self.workspace = base/'workspace'; self.workspace.mkdir()
        self.binding = {'binding_digest': 'a'*64, 'local_model_url': 'http://127.0.0.1:8772', 'enabled': True}
        owner = SimpleNamespace(workspace=self.workspace, root=self.root, lock=RLock(),
            registry=ArtifactRegistry(self.workspace), source=SourceWorkspace(self.workspace, self.root),
            devices=SimpleNamespace(broker=Broker()), invoke=lambda operation, args: deepcopy(self.binding),
            ensure_provider=None, observations=DevelopmentObservations(self.workspace))
        owner._passed = lambda value, **evidence: {'state': 'PASS', 'result': deepcopy(value),
                                                  'evidence': {'complete': True, **evidence}}
        self.owner = owner

    def service(self, proposals, reviews=None):
        self.models = Models(proposals, reviews)
        # Historical scripted decisions exercise the legacy proposal protocol;
        # R29 autonomous acceptance tests use the default obligations policy.
        return ProblemSolving(self.owner, models=self.models, background=False,
                              acceptance_policy='LEGACY_PROPOSAL_V1')

    def execute(self, service, *, goal='Solve the supplied problem', context=None, criteria=None, steps=24):
        run = service.prepare({'id': 'problem-controlled', 'description': goal, 'context': context or {},
            'criteria': criteria or [], 'budget': {'max_steps': steps}})['run']
        self.assertEqual(run['state'], 'PREPARED'); self.assertEqual(self.models.calls, [])
        service.start({'id': run['id'], 'expected_digest': run['digest']})
        for _ in range(100):
            run = service.advance(run['id'])['run']
            if run['state'] in k.TERMINAL | {'OUTCOME_UNKNOWN'}: return run
        self.fail('Controlled finite workflow did not settle')

    def test_data_task_and_counterexample_use_one_adaptive_loop(self):
        proposals = [brief('context.read', {'pointer': '/operator_context/numbers'}),
            brief('data.aggregate', {'values': [2, 4, 12], 'operation': 'mean'}),
            brief('artifact.propose', {'id': 'answer', 'kind': 'DATA_RESULT', 'value': {'mean': 5}}),
            brief('evidence.check', {'checks': [{'path': '/answer/value/mean', 'predicate': {'op': 'equals', 'value': 6.0}, 'criterion_id': 'mean'}]}),
            brief('artifact.propose', {'id': 'answer', 'kind': 'DATA_RESULT', 'value': {'mean': 6.0}}),
            brief('evidence.check', {'checks': [{'path': '/answer/value/mean', 'predicate': {'op': 'equals', 'value': 6.0}, 'criterion_id': 'mean'}]}),
            brief('problem.finish', {'artifact_id': 'answer', 'summary': 'Computed and checked mean'})]
        service = self.service(proposals)
        criterion = {'id': 'mean', 'description': 'Mean of 2,4,12 is 6',
                     'check': {'path': '/answer/value/mean', 'predicate': {'op': 'equals', 'value': 6.0}}}
        run = self.execute(service, context={'numbers': [2, 4, 12]}, criteria=[criterion])
        self.assertEqual(run['state'], 'RESULT_READY'); self.assertTrue(run['goal_verified'])
        self.assertEqual(run['source_effect'], 'NONE'); self.assertEqual(len(run['artifact_versions']), 1)
        self.assertTrue(any(o['result'].get('status') == 'FAIL' for o in run['observations']))
        self.assertEqual(run['progress']['driver']['state'], 'COMPLETE')

    def test_code_task_reuses_source_owner_and_distinct_model_review(self):
        (self.root/'a.py').write_text('value = 1\n', encoding='utf-8')
        service = self.service([
            brief('source.read', {'path': 'a.py'}),
            brief('source.edit', {'artifact_id': 'code', 'path': 'a.py', 'old_text': 'value = 1', 'new_text': 'value = 2'}),
            brief('problem.finish', {'artifact_id': 'code', 'summary': 'Updated value'})])
        run = self.execute(service, goal='Set value to 2')
        self.assertEqual(run['state'], 'RESULT_READY')
        self.assertEqual((self.root/'a.py').read_text(), 'value = 2\n')
        self.assertEqual(run['source_effect'], 'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(run['goal_verified'], 'Semantic review must not invent deterministic goal proof')
        self.assertEqual(self.models.calls[-1]['purpose'], 'REVIEW')
        self.assertEqual(self.models.calls[-1]['provider'], 'SAAS')
        self.assertEqual(len(run['publication']['receipts']), 1)
        self.assertEqual(run['progress']['driver']['state'], 'COMPLETE')

    def test_new_output_is_created_with_parent_directories_and_can_be_rolled_back(self):
        service = self.service([
            brief('source.read', {'path': 'new/tool.py'}),
            brief('source.edit', {'artifact_id': 'new-code', 'path': 'new/tool.py', 'old_text': '', 'new_text': 'def double(x):\n    return x * 2\n'}),
            brief('problem.finish', {'artifact_id': 'new-code', 'summary': 'New helper candidate'})])
        run = self.execute(service, goal='Create a reusable double helper')
        self.assertEqual(run['state'], 'RESULT_READY')
        self.assertEqual((self.root/'new/tool.py').read_text(), 'def double(x):\n    return x * 2\n')
        receipt = run['publication']['receipts'][0]
        self.owner.source.restore(receipt['receipt_id'], receipt['receipt_digest'])
        self.assertFalse((self.root/'new').exists())
        self.assertTrue(any(o['result'].get('status') == 'MISSING_INPUT' for o in run['observations']))

    def test_missing_capability_is_resolved_by_composition_without_task_specific_branch(self):
        recipe = {'id': 'mean-adapter', 'input_schema': {'type': 'object', 'properties': {
                'values': {'type': 'array', 'maxItems': 10, 'items': {'type': 'number'}}},
                'required': ['values'], 'additionalProperties': False},
            'steps': [{'id': 'mean', 'capability': 'data.aggregate', 'arguments': {'operation': 'mean'},
                       'bindings': {'values': '/input/values'}}], 'output_pointer': '/steps/mean/value'}
        def composed(run):
            key = next(c['id'] for c in run['catalog'] if c['id'].startswith('composed:'))
            return brief(key, {'values': [2, 4, 12]})
        service = self.service([brief('unregistered.mean', {'values': [2, 4, 12]}),
            brief('capability.discover', {'id': 'unregistered.mean'}),
            brief('capability.compose', recipe), composed,
            brief('artifact.propose', {'id': 'result', 'kind': 'REPORT', 'value': {'mean': 6}}),
            brief('problem.finish', {'artifact_id': 'result', 'summary': 'Composed existing capabilities'})])
        run = self.execute(service)
        self.assertEqual(run['state'], 'RESULT_READY')
        self.assertTrue(run['compositions'])
        self.assertTrue(any(n['kind'] == 'CAPABILITY' for n in run['nodes'].values()))
        observed = [o['result'] for o in run['observations'] if o['operation']['capability'].startswith('composed:')]
        self.assertEqual(observed[0]['value'], 6)

    def test_semantic_extras_are_retained_but_operation_extras_are_rejected(self):
        proposal = brief('data.aggregate', {'values': [1, 3], 'operation': 'sum'},
                         source_refs=['hypothesis-not-authority'], unknowns=[{'meaning': 'open'}])
        state = k.create('p', 'Calculate', {}, catalog())
        operation = k.reserve(state, proposal)
        self.assertIsNotNone(operation)
        self.assertEqual(state['briefs'][0]['value']['unknowns'], [{'meaning': 'open'}])
        self.assertNotIn('source_refs', operation)
        proposal['operation']['execute'] = True
        self.assertIsNone(k.reserve(k.create('p2', 'Calculate', {}, catalog()), proposal))

    def test_model_claims_and_self_selected_predicates_cannot_satisfy_operator_criterion(self):
        state = k.create('p', 'Calculate', {}, catalog(), criteria=[{'id': 'c', 'description': 'Operator condition',
            'check': {'path': '/a/value/n', 'predicate': {'op': 'equals', 'value': 7}}}])
        tools = ProblemTools()
        tools.run(state, {'capability': 'artifact.propose', 'arguments': {'id': 'a', 'kind': 'DATA', 'value': {'n': 1}}})
        args = {'checks': [{'path': '/a/value/n', 'predicate': {'op': 'equals', 'value': 1}, 'criterion_id': 'c'}]}
        result = tools.run(state, {'capability': 'evidence.check', 'arguments': args})
        self.assertEqual(result['status'], 'PASS'); self.assertEqual(result['criterion_ids'], [])
        k.observe(state, {'capability': 'evidence.check', 'arguments': args},
                  {**result, 'criterion_ids': ['c']}, observer='model:SAAS', epistemic_class='INFER')
        self.assertEqual(k.criteria_status(state)[0]['status'], 'UNKNOWN')

    def test_duplicate_action_and_dependency_cycle_do_not_dispatch(self):
        state = k.create('p', 'Calculate', {}, catalog())
        value = brief('data.aggregate', {'values': [1], 'operation': 'sum'})
        operation = k.reserve(state, value)
        k.settle(state, operation['id'], {'answer': 'proposal'}, observer='model:LOCAL', epistemic_class='INFER')
        self.assertIsNone(k.reserve(state, value))
        cyclic = brief('data.aggregate', {'values': [2], 'operation': 'sum'}, subproblems=[
            {'id': 'a', 'parent': 'b', 'kind': 'TASK', 'goal': 'a'},
            {'id': 'b', 'parent': 'a', 'kind': 'TASK', 'goal': 'b'}])
        self.assertIsNone(k.reserve(state, cyclic))
        self.assertNotIn('a', state['nodes'])

    def test_unknown_model_outcome_reads_exact_attempt_without_new_inference(self):
        service = self.service([{'status': 'OUTCOME_UNKNOWN', 'reason': 'lost acknowledgement'}])
        run = self.execute(service)
        self.assertEqual(run['state'], 'OUTCOME_UNKNOWN'); self.assertEqual(len(self.models.calls), 1)
        for _ in range(3): service.readback({'id': run['id']})
        self.assertEqual(len(self.models.calls), 1); self.assertEqual(len(set(self.models.reads)), 1)

    def test_prepare_get_and_duplicate_start_are_inert_or_idempotent(self):
        service = self.service([])
        body = {'id': 'one', 'description': 'Inspect'}
        prepared = service.prepare(body)['run']
        self.assertEqual(service.prepare(body)['run']['digest'], prepared['digest'])
        service.get('one'); self.assertEqual(self.models.calls, [])
        start = {'id': 'one', 'expected_digest': prepared['digest']}
        service.start(start); service.start(start)
        self.assertEqual(self.models.calls, [])
        with self.assertRaisesRegex(ConflictError, 'ID_REUSED'):
            service.prepare({**body, 'description': 'Different'})

    def test_exclusive_creation_preserves_foreign_file(self):
        plan = self.owner.source.plan_create_text('new.txt', 'ours\n')
        (self.root/'new.txt').write_text('foreign\n')
        with self.assertRaises(SourceConflict): self.owner.source.execute(plan['plan_id'], plan['plan_digest'])
        self.assertEqual((self.root/'new.txt').read_text(), 'foreign\n')

    def test_composition_cannot_execute_model_source_or_recursive_effects(self):
        state = k.create('p', 'Compose', {}, catalog())
        for operation in ('source.edit', 'cognition.delegate', 'artifact.propose', 'composed:recursive'):
            with self.assertRaisesRegex(ValueError, 'NONPURE'):
                ProblemTools().run(state, {'capability': 'capability.compose', 'arguments': {
                    'id': 'bad', 'input_schema': {'type': 'object', 'additionalProperties': True},
                    'steps': [{'id': 's', 'capability': operation, 'arguments': {}}], 'output_pointer': '/steps/s'}})

    def test_duplicate_json_and_truncated_json_are_not_repaired_into_actions(self):
        for raw in ('{"focus":"a","focus":"b"}', '{"operation":'):
            state = k.create('p', 'Inspect', {}, catalog())
            self.assertIsNone(k.reserve(state, raw)); self.assertIsNone(state['pending'])
            self.assertEqual(state['step'], 1)



    def test_actual_model_carriers_preserve_semantics_without_granting_commands(self):
        value = brief('text.transform', {'text': 'żółw-Lion2026', 'operation': 'upper'})
        value.pop('focus'); value['operation'].pop('role')
        value['core']['threshold_or_void'] = None
        value['core']['unknown'] = [{'source_refs': ['pinned-input'], 'sha256': 'annotation'}]
        value['experiment'] = {'supports': [], 'refutes': []}
        decoded = k.decode({'decision_brief': value}, default_focus='root')
        self.assertEqual(decoded['focus'], 'root')
        self.assertEqual(decoded['operation']['arguments']['text'], 'żółw-Lion2026')
        self.assertIn('semantic_projection', decoded)
        self.assertNotIn('experiment', decoded)
        value['operation']['arguments']['unbound_execution_flag'] = True
        state = k.create('p', 'Transform text', {}, catalog())
        self.assertIsNone(k.reserve(state, {'decision_brief': value}))

    def test_multi_file_new_subtree_is_one_source_owner_publication(self):
        service = self.service([
            brief('source.worker', {'artifact_id': 'module', 'provider': 'LOCAL', 'completion': 'REVIEW',
                'task': 'Create two related modules with the requested values.',
                'sources': [{'path': 'new/pkg/a.py', 'start_line': 1, 'end_line': 1},
                            {'path': 'new/pkg/b.py', 'start_line': 1, 'end_line': 1}]}),
            {'changes': [{'source_index': 0, 'old_text': '', 'new_text': 'a = 1\n'},
                         {'source_index': 1, 'old_text': '', 'new_text': 'b = 2\n'}]},
            brief('problem.finish', {'artifact_id': 'module', 'summary': 'Two related outputs'})])
        run = self.execute(service, goal='Create two related modules')
        self.assertEqual(run['state'], 'RESULT_READY')
        self.assertEqual(len(run['publication']['receipts']), 1)
        self.assertEqual((self.root/'new/pkg/a.py').read_text(), 'a = 1\n')
        self.assertEqual((self.root/'new/pkg/b.py').read_text(), 'b = 2\n')
        receipt = run['publication']['receipts'][0]
        self.owner.source.restore(receipt['receipt_id'], receipt['receipt_digest'])
        self.assertFalse((self.root/'new').exists())

    def test_known_cognitive_stall_changes_perspective_within_same_program(self):
        service = self.service([{'incomplete': True}] * 3 + [
            brief('artifact.propose', {'id': 'answer', 'kind': 'REPORT', 'value': {'result': 'retained'}}),
            brief('problem.finish', {'artifact_id': 'answer', 'summary': 'Second perspective'})])
        run = self.execute(service)
        self.assertEqual(run['state'], 'RESULT_READY')
        self.assertEqual([c['provider'] for c in self.models.calls], ['LOCAL', 'LOCAL', 'LOCAL', 'SAAS', 'SAAS'])
        self.assertEqual(run['coordinator'], 'LOCAL')
        self.assertEqual(run['reasoning_provider'], 'SAAS')
        self.assertEqual(len(run['cognitive_handoffs']), 1)
        self.assertEqual(run['program']['binding']['budget']['max_seconds'], run['budget']['max_seconds'])
        self.assertEqual(len(run['progress']['attempts']), 4)

    def test_step_budget_stops_before_an_unneeded_model_call(self):
        service = self.service([
            brief('data.aggregate', {'values': [1, 2], 'operation': 'sum'}),
            brief('artifact.propose', {'id': 'a', 'kind': 'DATA', 'value': {'n': 3}})])
        run = self.execute(service, steps=2)
        self.assertEqual(run['state'], 'DEFERRED')
        self.assertEqual(run['defer']['reason'], 'STEP_BUDGET_EXHAUSTED')
        self.assertEqual(len(self.models.calls), 2)

    def test_expired_program_retains_late_model_answer_without_executing_it(self):
        service = self.service([{'status': 'OUTCOME_UNKNOWN'}])
        run = self.execute(service)
        identifier = run['id']; call_id = run['active_call']
        record = self.owner.registry.get(identifier)['artifact']; payload = deepcopy(record['payload'])
        payload['deadline_unix'] = 1
        self.owner.registry.put({'id': identifier, 'payload': payload}, record['revision'])
        self.assertEqual(service.advance(identifier)['run']['state'], 'TIMED_OUT')
        self.models.results[call_id] = {'status': 'COMPLETED', 'answer': json.dumps(
            brief('artifact.propose', {'id': 'late', 'kind': 'DATA', 'value': {'n': 1}}))}
        run = service.readback({'id': identifier})['run']
        self.assertEqual(run['state'], 'TIMED_OUT'); self.assertIsNone(run['active_call'])
        self.assertEqual(run['artifacts'], {}); self.assertEqual(run['source_effect'], 'NONE')
        self.assertEqual(len(self.models.calls), 1)
        archived = self.owner.registry.get(run['calls'][0]['archive_ref'])['artifact']['payload']
        self.assertEqual(archived['result']['status'], 'COMPLETED')
        self.assertIn('HISTORICAL_ONLY', archived['late_result_disposition'])

    def test_saas_preparation_failure_is_known_and_does_not_enter_an_unknown_send(self):
        from unittest.mock import patch
        from lion_studio.problem_solving import ProblemModels
        service = self.service([])
        run = service.prepare({'id': 'prep-refusal', 'description': 'Inspect', 'coordinator': 'SAAS'})['run']
        run = service.start({'id': run['id'], 'expected_digest': run['digest']})['run']
        call = service._prepare_call(run); service._save(run)
        with patch.object(self.owner.devices.broker, 'plan', create=True, side_effect=ValueError('PROFILE_UNAVAILABLE')), \
                patch.object(self.owner.devices.broker, 'execute', create=True, side_effect=AssertionError('must not execute')):
            result = ProblemModels(self.owner).submit(run, call)
        self.assertEqual(result['status'], 'REJECTED')
        self.assertEqual(result['inference_count'], 0)
        self.assertIn('BEFORE_EXECUTE', result['qualification'])

    def test_criterion_coverage_uses_exact_predicate_without_model_label(self):
        state = k.create('p', 'Calculate', {}, catalog(), criteria=[{'id': 'exact', 'description': 'Expected numeric value',
            'check': {'path': '/answer/value/n', 'predicate': {'op': 'equals', 'value': 6}}}])
        tools = ProblemTools()
        tools.run(state, {'capability': 'artifact.propose', 'arguments': {'id': 'answer', 'kind': 'DATA', 'value': {'n': 6.0}}})
        operation = {'capability': 'evidence.check', 'arguments': {'checks': [
            {'path': '/answer/value/n', 'predicate': {'op': 'equals', 'value': 6.0}}]}}
        result = tools.run(state, operation)
        k.observe(state, operation, result, observer='deterministic:evidence.check')
        self.assertEqual(k.criteria_status(state)[0]['status'], 'PASS')
        state['artifacts']['answer']['value']['n'] = True
        self.assertEqual(k.criteria_status(state)[0]['status'], 'UNKNOWN')
        self.assertEqual(tools.run(state, operation)['status'], 'FAIL')

    def test_finish_returns_missing_proof_to_the_same_agenda(self):
        service = self.service([
            brief('artifact.propose', {'id': 'a', 'kind': 'DATA', 'value': {'n': 6}}),
            brief('problem.finish', {'artifact_id': 'a', 'summary': 'premature'}),
            brief('artifact.propose', {'id': 'a', 'kind': 'DATA', 'value': {'n': 7}}),
            brief('evidence.check', {'checks': [{'path': '/a/value/n', 'predicate': {'op': 'equals', 'value': 7}}]}),
            brief('problem.finish', {'artifact_id': 'a', 'summary': 'checked'})])
        run = self.execute(service, criteria=[{'id': 'c', 'description': 'Seven',
            'check': {'path': '/a/value/n', 'predicate': {'op': 'equals', 'value': 7}}}])
        self.assertEqual(run['state'], 'RESULT_READY'); self.assertTrue(run['goal_verified'])
        self.assertTrue(any(o['result']['status'] == 'NEEDS_EVIDENCE' for o in run['observations']))
        self.assertTrue(any(o['result']['status'] == 'FAIL' for o in run['observations']))
        self.assertEqual(run['progress']['driver']['state'], 'COMPLETE')

    def test_stale_source_during_review_returns_to_reasoning_before_publication(self):
        source = self.root/'a.py'; source.write_text('value = 1\n')
        service = self.service([brief('source.read', {'path': 'a.py'}),
            brief('source.edit', {'artifact_id': 'code', 'path': 'a.py', 'old_text': 'value = 1', 'new_text': 'value = 2'}),
            brief('problem.finish', {'artifact_id': 'code', 'summary': 'Update'})])
        prepared = service.prepare({'id': 'stale', 'description': 'Update value'})['run']
        service.start({'id': 'stale', 'expected_digest': prepared['digest']})
        for _ in range(6): service.advance('stale')
        self.assertEqual(service.get('stale')['run']['calls'][-1]['purpose'], 'REVIEW')
        source.write_text('value = 10\n')
        run = service.advance('stale')['run']
        self.assertEqual(run['state'], 'REASONING')
        self.assertEqual(run['observations'][-1]['result']['status'], 'STALE_CANDIDATE')
        self.assertFalse(run.get('source_publication_plans'))
        self.assertEqual(source.read_text(), 'value = 10\n')
        self.assertEqual(run['progress']['phases'][1]['result']['state'], 'WAITING')

    def test_refresh_does_not_rebase_an_old_candidate_implicitly(self):
        source = self.root/'a.py'; source.write_text('value = 1\n')
        state = k.create('p', 'Update', {}, catalog()); tools = ProblemTools(self.owner.source)
        tools.run(state, {'capability': 'source.read', 'arguments': {'path': 'a.py'}})
        edit = {'capability': 'source.edit', 'arguments': {'artifact_id': 'old', 'path': 'a.py', 'old_text': 'value = 1', 'new_text': 'value = 2'}}
        tools.run(state, edit); source.write_text('value = 10\n')
        self.assertEqual(tools.run(state, {'capability': 'source.read', 'arguments': {'path': 'a.py'}})['status'], 'STALE_INPUT')
        tools.run(state, {'capability': 'source.read', 'arguments': {'path': 'a.py', 'refresh': True}})
        with self.assertRaisesRegex(ValueError, 'BASIS_STALE'):
            tools.run(state, {'capability': 'source.check', 'arguments': {'artifact_id': 'old'}})
        with self.assertRaisesRegex(ValueError, 'REBASE_REQUIRED'): tools.run(state, edit)

    def test_publication_lost_ack_reads_existing_plan_without_a_second_write(self):
        from unittest.mock import patch
        source = self.root/'a.py'; source.write_text('value = 1\n')
        service = self.service([brief('source.read', {'path': 'a.py'}),
            brief('source.edit', {'artifact_id': 'code', 'path': 'a.py', 'old_text': 'value = 1', 'new_text': 'value = 2'}),
            brief('problem.finish', {'artifact_id': 'code', 'summary': 'Update'})])
        prepared = service.prepare({'id': 'lost-publish', 'description': 'Update value'})['run']
        service.start({'id': 'lost-publish', 'expected_digest': prepared['digest']})
        for _ in range(6): service.advance('lost-publish')
        execute = self.owner.source.execute
        def lost(plan_id, pin):
            execute(plan_id, pin)
            raise RuntimeError('lost source ACK after durable receipt')
        with patch.object(self.owner.source, 'execute', side_effect=lost):
            with self.assertRaisesRegex(RuntimeError, 'lost source ACK'): service.advance('lost-publish')
        with patch.object(self.owner.source, 'execute', side_effect=AssertionError('readback must not write')):
            run = service.readback({'id': 'lost-publish'})['run']
        self.assertEqual(run['state'], 'RESULT_READY')
        self.assertEqual(source.read_text(), 'value = 2\n')
        self.assertEqual(run['source_effect'], 'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(len(self.owner.source.receipts()['items']), 1)

    def test_semantic_types_are_live_context_and_tampering_blocks_dispatch(self):
        service = self.service([])
        run = service.prepare({'id': 'semantic', 'description': 'Investigate'})['run']
        self.assertIn('scaffold', run['semantic_cloud'])
        service.start({'id': 'semantic', 'expected_digest': run['digest']})
        record = self.owner.registry.get('semantic')['artifact']
        payload = deepcopy(record['payload']); payload['semantic_cloud']['query_plan']['plan_digest'] = 'f'*64
        self.owner.registry.put({'id': 'semantic', 'payload': payload}, record['revision'])
        with self.assertRaisesRegex(ConflictError, 'SEMANTIC_CONTEXT_CHANGED'): service.advance('semantic')
        self.assertEqual(self.models.calls, [])

if __name__ == '__main__': unittest.main()
