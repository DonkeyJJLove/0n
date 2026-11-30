"""Plan addresses survive real registry ordering; scripted choices are not AI proof."""
from copy import deepcopy
import json
import unittest

import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_plan_revision as revision
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_prompt_view import plan_material_basis
from lion_studio.problem_solving import ProblemSolving
from lion_studio.store import canonical, digest


class PlanControlRoundtripTests(unittest.TestCase):
    def fixture(self, count=12):
        owner = fixtures.ProblemLoopTests('runTest')
        owner.setUp()
        self.addCleanup(owner.doCleanups)
        models = fixtures.Models([])
        service = ProblemSolving(owner.owner, models=models, background=False)
        state = service.prepare({'id': 'plan-control-roundtrip',
            'description': 'Retain all outcomes and their observed acceptance.',
            'criteria': [], 'context': {'operator_literal': 'Keep this exact input.'},
            'coordinator': 'LOCAL', 'review_provider': 'LOCAL',
            'planning_review_policy': 'MODEL_PLAN_REVIEW_V1',
            'budget': {'max_steps': 24, 'max_model_calls': 64}})['run']
        state = service.start({'id': state['id'], 'expected_digest': state['digest']})['run']
        rows = [{'id': 'work:' + str(i), 'kind': 'IMPLEMENTATION',
                 'description': 'Required behavior ' + str(i),
                 'artifact_id': 'implementation', 'paths': ['a.js']} for i in range(count - 1)]
        rows.append({'id': 'evidence', 'kind': 'EVIDENCE', 'description': 'Observe the complete candidate',
                     'artifact_id': 'implementation', 'depends_on': ['work:0']})
        agenda.plan(state, {'obligations': rows})
        service.tools.run(state, {'capability': 'goal.inspect', 'arguments': {
            'plan_digest': state['goal_agenda']['plan_digest'], 'verdict': 'REVISE',
            'assessment': 'Clarify the concrete work, retaining every outcome and acceptance.'}})
        state['model_plan_reviews'][state['goal_agenda']['plan_digest']]['material_input_digest'] = plan_material_basis(state)
        return owner, models, service, state

    def persisted_call(self, service, state):
        call = service._prepare_call(state)
        self.assertEqual(call['purpose'], 'PLAN_REPAIR')
        service._save(state)
        saved = service._load(state['id'])['payload']
        stored = next(row for row in saved['calls'] if row['id'] == call['id'])
        self.assertEqual(stored['plan_revision_contract'], call['plan_revision_contract'])
        self.assertEqual(list(stored['plan_revision_contract']['rows']),
                         sorted(call['plan_revision_contract']['rows']))
        return saved, stored

    def test_numeric_inventory_survives_canonical_json_at_every_digit_boundary(self):
        for count in (1, 9, 10, 11, 12, 31, 32):
            with self.subTest(count=count):
                binding = {'policy': revision.POLICY,
                    'rows': {'r' + str(i): 'work:' + str(i) for i in range(count)},
                    'new_rows': {'n' + str(i): 'new:' + str(i) for i in range(8)}}
                stored = json.loads(canonical(binding))
                before = deepcopy(stored)
                control = revision.controls(stored)
                self.assertEqual(control['row_handles'], ['r' + str(i) for i in range(count)])
                self.assertEqual(revision.schema(control), revision.schema(revision.controls(binding)))
                self.assertEqual(revision.generation_schema(control),
                                 revision.generation_schema(revision.controls(binding)))
                self.assertEqual(stored, before)

    def test_real_persisted_read_response_reserves_and_executes_without_rejection(self):
        _, models, service, state = self.fixture()
        saved, call = self.persisted_call(service, state)
        expected = deepcopy(saved['goal_agenda'])
        models.proposals = [{'read': {'pointer': '/input_context/source_index', 'offset': 0}}]
        pending = service.advance(state['id'])['run']
        self.assertEqual(pending['pending']['capability'], 'context.read')
        self.assertEqual(pending['pending']['arguments']['pointer'], '/input_context/source_index')
        self.assertNotIn('plan_repair_feedback', pending)
        observed = service.advance(state['id'])['run']
        self.assertEqual(observed['observations'][-1]['operation']['capability'], 'context.read')
        self.assertEqual(observed['goal_agenda'], expected)
        self.assertEqual(observed['source_effect'], 'NONE')
        self.assertFalse(observed['goal_verified'])

    def test_persisted_double_digit_handles_keep_exact_identity_on_revision(self):
        for count, handle, identity in ((12, 'r10', 'work:10'), (32, 'r31', 'evidence')):
            with self.subTest(count=count):
                _, _, service, state = self.fixture(count)
                saved, call = self.persisted_call(service, state)
                before = deepcopy(saved)
                answer = {'reason': 'Clarify this exact duty', 'changes': [
                    {'row': handle, 'set': {'description': 'More precise retained meaning'}}]}
                operation, receipt = revision.compile_response(saved, call, json.dumps(answer))
                self.assertEqual(operation['arguments']['obligations'][0]['id'], identity)
                self.assertEqual(receipt['binding_digest'], call['plan_revision_contract']['binding_digest'])
                self.assertEqual(saved, before)
                reserved = kernel.reserve_plan_revision(saved, operation, call['id'])
                self.assertEqual(reserved['origin'], 'BOUND_PLAN_REVISION_PROTOCOL')
                agenda.revise(saved, operation['arguments'])
                original = {row['id']: row for row in before['goal_agenda']['obligations']}
                for row in saved['goal_agenda']['obligations']:
                    self.assertEqual(row, {**original[row['id']], **(
                        {'description': 'More precise retained meaning'} if row['id'] == identity else {})})
                self.assertEqual(saved['criteria'], before['criteria'])
                self.assertEqual(saved['goal'], before['goal'])
                self.assertEqual(saved['source_effect'], 'NONE')
                self.assertFalse(saved['goal_verified'])

    def test_new_handle_and_dependency_refer_to_exact_persisted_owner_addresses(self):
        _, _, service, state = self.fixture()
        saved, call = self.persisted_call(service, state)
        answer = {'reason': 'Acquire an explicitly needed input', 'changes': [
            {'row': 'r10', 'set': {'description': 'Clarified behavior'}}], 'additions': [
            {'row': 'n7', 'kind': 'SOURCE', 'target': 'a.js', 'description': 'Read the concrete source',
             'depends_on': ['r10']}]}
        operation, _ = revision.compile_response(saved, call, json.dumps(answer))
        addition = operation['arguments']['additions'][0]
        self.assertEqual(addition['id'], call['plan_revision_contract']['new_rows']['n7'])
        self.assertEqual(addition['depends_on'], ['work:10'])
        self.assertEqual(saved['source_effect'], 'NONE')

    def test_prompt_and_persisted_compiler_share_the_same_control(self):
        _, _, service, state = self.fixture()
        _, call = self.persisted_call(service, state)
        self.assertEqual(prompt_data(call['prompt'])['repair_control'],
                         revision.controls(call['plan_revision_contract']))

    def test_gaps_foreign_handles_and_invalid_inventory_are_still_refused(self):
        _, _, service, state = self.fixture()
        _, call = self.persisted_call(service, state)
        valid = call['plan_revision_contract']
        for field, key, value in (('rows', 'r2', None), ('rows', 'r2', 'r02'),
                                 ('rows', 'r10', 'wrong'), ('new_rows', 'n7', 'n8')):
            invalid = deepcopy(valid)
            identity = invalid[field].pop(key)
            if value is not None:
                invalid[field][value] = identity
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, 'REPAIR_CONTROL'):
                revision.controls(invalid)
        for invalid in ({**valid, 'rows': {}}, {**valid, 'rows': []},
                        {**valid, 'policy': 'another-policy'}, {**valid, 'new_rows': None},
                        {**valid, 'rows': {'r' + str(i): str(i) for i in range(33)}}):
            with self.assertRaisesRegex(ValueError, 'REPAIR_CONTROL'):
                revision.controls(invalid)

    def test_public_control_stays_strict_and_mutated_binding_still_fails_closed(self):
        _, _, service, state = self.fixture()
        saved, call = self.persisted_call(service, state)
        control = revision.controls(call['plan_revision_contract'])
        control['row_handles'] = sorted(control['row_handles'])
        with self.assertRaisesRegex(ValueError, 'REPAIR_CONTROL'):
            revision.schema(control)
        swapped = deepcopy(call)
        mapping = swapped['plan_revision_contract']['rows']
        mapping['r0'], mapping['r10'] = mapping['r10'], mapping['r0']
        with self.assertRaisesRegex(ValueError, 'BASIS_CHANGED'):
            revision.compile_response(saved, swapped, '{"read":{"pointer":"/input_context/source_index"}}')
        wrong = {'reason': 'Wrong address', 'changes': [{'row': 'r32', 'set': {'description': 'x'}}]}
        before = digest(saved)
        with self.assertRaises(ValueError):
            revision.compile_response(saved, call, json.dumps(wrong))
        self.assertEqual(digest(saved), before)


if __name__ == '__main__':
    unittest.main()
