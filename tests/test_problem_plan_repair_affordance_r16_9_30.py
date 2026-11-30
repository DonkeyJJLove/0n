"""Plan repair stays visible without dropping obligations or creating proof.

The candidate is an explicitly seeded owner fixture. These are representation
and controller tests, not autonomous model or native application claims.
"""
from copy import deepcopy
import unittest

import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel, problem_solving as solving
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_semantics import build
from lion_studio.store import canonical, digest


class PlanRepairAffordanceTests(unittest.TestCase):
    def fixture(self):
        fixture = fixtures.ProblemLoopTests('runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        service = fixture.service([])
        state = service.prepare({'id': 'repair-affordance',
            'description': 'Create utils/numbers.py with double(value) returning twice its argument. Retain README.md.',
            'context': {'instance_ref': 'ui-current', 'project_id': 'project-current'},
            'criteria': [], 'acceptance_policy': agenda.POLICY})['run']
        state = service.start({'id': state['id'], 'expected_digest': state['digest']})['run']
        return fixture, service, state

    def mirrored_plan(self, state):
        agenda.plan(state, {'obligations': [
            {'id': 'source-work', 'kind': 'IMPLEMENTATION', 'artifact_id': 'implementation',
             'description': 'Create utils/numbers.py', 'paths': ['utils/numbers.py']},
            {'id': 'source-proof', 'kind': 'EVIDENCE', 'artifact_id': 'implementation',
             'description': 'Observe the public double function', 'depends_on': ['source-work']},
            {'id': 'data-work', 'kind': 'IMPLEMENTATION', 'artifact_id': 'utils_numbers_py',
             'description': 'Create utils/numbers.py with double function'},
            {'id': 'data-proof', 'kind': 'EVIDENCE', 'artifact_id': 'utils_numbers_py',
             'description': 'File created with correct content', 'depends_on': ['data-work']}]})

    def candidate(self, service, state):
        operation = {'capability': 'artifact.propose', 'arguments': {'id': 'implementation',
            'kind': 'SOURCE_CHANGES', 'value': {'changes': [
                {'path': 'utils/numbers.py', 'content': 'def double(value):\n    return 2 * value\n'}]}}}
        result = service.tools.run(state, operation)
        kernel.observe(state, operation, result, observer='deterministic:seeded-owner-candidate')
        return deepcopy(state['artifacts'])

    def test_unready_source_with_data_mirror_exposes_repair_and_every_unresolved_meaning(self):
        fixture, service, state = self.fixture()
        self.mirrored_plan(state)
        artifacts = self.candidate(service, state)
        self.assertFalse(agenda.view(state)['ready_for_review'])
        state['semantic_cloud'] = build(state)
        service._save(state)
        call_state = deepcopy(state)
        call = service._new_call(call_state, purpose='REASON', provider='LOCAL', role='Coordinator',
            instruction='Choose one next operation for the complete goal.', data=solving.model_projection(state))
        self.assertNotIn('admission_failure', call)
        data = prompt_data(call['prompt'])
        self.assertIn('goal.revise', data['allowed_action_ids'])
        self.assertIn('goal.revise', data['interfaces'])
        self.assertIn('reason*', data['interfaces']['goal.revise'])
        self.assertIn('goal.revise', solving.transport_interfaces(state), 'SaaS must retain the same repair affordance')
        index = {row['id']: row for row in data['goal_agenda']['obligation_index']}
        self.assertEqual(index['data-work']['artifact_id'], 'utils_numbers_py')
        self.assertEqual(index['data-work']['description_preview'], 'Create utils/numbers.py with double function')
        self.assertTrue(index['data-work']['description_complete'])
        self.assertEqual(index['data-proof']['artifact_id'], 'utils_numbers_py')
        self.assertIn('description_preview', index['source-proof'])
        self.assertEqual(data['goal_agenda']['next_obligation']['id'], 'source-proof',
                         'The first missing proof must not hide another unresolved meaning')
        self.assertEqual(state['artifacts'], artifacts)
        self.assertEqual(state['source_effect'], 'NONE')
        self.assertFalse((fixture.root / 'utils/numbers.py').exists())

    def test_explicit_revision_can_unify_model_mirror_without_retirement_or_acceptance(self):
        fixture, service, state = self.fixture()
        self.mirrored_plan(state)
        artifacts = self.candidate(service, state)
        original_goal, original_criteria = state['goal'], deepcopy(state['criteria'])
        original_ids = {row['id'] for row in state['goal_agenda']['obligations']}
        previous = deepcopy(state['goal_agenda'])
        state['semantic_cloud'] = build(state)
        service._save(state)
        proposal = fixtures.brief('goal.revise', {'reason': 'The derived DATA rows duplicate the requested source file; bind them to its actual shared candidate',
            'obligations': [
                {'id': 'data-work', 'kind': 'IMPLEMENTATION', 'artifact_id': 'implementation',
                 'description': 'Create utils/numbers.py with double function', 'paths': ['utils/numbers.py']},
                {'id': 'data-proof', 'kind': 'EVIDENCE', 'artifact_id': 'implementation',
                 'description': 'Observe the actual public function behavior', 'depends_on': ['data-work']}]})
        kernel.reserve(state, proposal)
        result = service._operate(state)['run']
        self.assertEqual(result['observations'][-1]['result']['status'], 'PLAN_REVISED')
        self.assertEqual({row['id'] for row in result['goal_agenda']['obligations']}, original_ids)
        self.assertEqual(result['goal_agenda']['revision_history'][0]['prior_plan_digest'], previous['plan_digest'])
        self.assertEqual(result['goal'], original_goal)
        self.assertEqual(result['criteria'], original_criteria)
        self.assertEqual(result['artifacts'], artifacts)
        self.assertTrue(result['goal_agenda_view']['ready_for_review'])
        self.assertFalse(result['goal_agenda_view']['evidence_complete'])
        self.assertFalse(result['goal_agenda_view']['declared_outcome_verified'])
        self.assertEqual({row['status'] for row in result['goal_agenda_view']['obligations'] if row['kind'] == 'EVIDENCE'}, {'UNKNOWN'})
        self.assertEqual(result['source_effect'], 'NONE')
        self.assertFalse((fixture.root / 'utils/numbers.py').exists())

    def test_full_32_row_unresolved_inventory_has_bounded_previews_and_exact_record_refs(self):
        _, service, state = self.fixture()
        rows = []
        description = 'Full model-derived meaning ' + 'ż' * 1100
        for index in range(16):
            artifact = 'result-' + str(index) + '-' + 'a' * 85
            work, proof = 'work-' + str(index) + '-' + 'b' * 65, 'proof-' + str(index) + '-' + 'c' * 65
            rows.extend([
                {'id': work, 'kind': 'IMPLEMENTATION', 'artifact_id': artifact, 'description': description},
                {'id': proof, 'kind': 'EVIDENCE', 'artifact_id': artifact, 'description': description, 'depends_on': [work]}])
        agenda.plan(state, {'obligations': rows})
        before = deepcopy(state['goal_agenda'])
        compact = solving.compact_agenda(state, transport_minimum=True)
        self.assertEqual(len(compact['obligation_index']), 32)
        for index, row in enumerate(compact['obligation_index']):
            self.assertEqual(row['artifact_id'], rows[index]['artifact_id'])
            self.assertEqual(row['description_preview'], description[:96])
            self.assertFalse(row['description_complete'])
            self.assertEqual(row['read'], '/problem/goal_agenda/obligations/' + str(index))
        self.assertLess(len(canonical(compact)), 20000)
        self.assertEqual(state['goal_agenda'], before)
        state['semantic_cloud'] = build(state)
        service._save(state)
        call = service._new_call(deepcopy(state), purpose='REASON', provider='LOCAL', role='Coordinator',
            instruction='Choose one next operation.', data=solving.model_projection(state))
        self.assertNotIn('admission_failure', call)
        self.assertLessEqual(len(call['prompt']), 30000)


if __name__ == '__main__':
    unittest.main()
