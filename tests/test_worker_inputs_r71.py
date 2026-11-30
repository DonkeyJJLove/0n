"""No-candidate worker feedback reopens interpretation, never proves a goal."""
from copy import deepcopy
import json
import unittest

import test_problem_loop_r16_9_24 as loops
from lion_studio import problem_agenda as agenda, problem_generation as gen
from lion_studio import problem_kernel as kernel, problem_plan_review as review, problem_worker as worker
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_solving import ProblemSolving, model_plan_review_required
from lion_studio.problem_semantics import build
from lion_studio.store import digest


class WorkerInputReassessmentTests(unittest.TestCase):
    def fixture(self, needs=()):
        fixture = loops.ProblemLoopTests('runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        (fixture.root / 'widgets.css').write_text('.widget { color: cyan; }\n', encoding='utf-8')
        models = loops.Models([])
        service = ProblemSolving(fixture.owner, models=models, background=False)
        state = service.prepare({'id': 'worker-input-reassessment',
            'description': 'Unify the controls with the actual observed reference.',
            'coordination_policy': gen.POLICY, 'planning_review_policy': 'MODEL_PLAN_REVIEW_V1',
            'coordinator': 'LOCAL', 'review_provider': 'LOCAL', 'criteria': [],
            'budget': {'max_steps': 24, 'max_model_calls': 64}})['run']
        state = service.start({'id': state['id'], 'expected_digest': state['digest']})['run']
        work = {'id': 'work', 'kind': 'IMPLEMENTATION', 'artifact_id': 'implementation',
                'paths': ['widgets.css'], 'description': 'Read the current controls to understand their styles.'}
        agenda.plan(state, {'obligations': [work,
            {'id': 'proof', 'kind': 'EVIDENCE', 'artifact_id': 'implementation',
             'description': 'Observe the requested changed behavior', 'depends_on': ['work']}]})
        service.tools.run(state, {'capability': 'goal.inspect', 'arguments': {
            'plan_digest': state['goal_agenda']['plan_digest'], 'verdict': 'ACCEPT',
            'assessment': 'Controlled initial future-plan opinion, not execution proof.'}})
        record = state['model_plan_reviews'][state['goal_agenda']['plan_digest']]
        record['execution_obstacles_digest'] = digest(review.execution_obstacles(state))
        self.assertFalse(model_plan_review_required(state))
        read = {'capability': 'source.read', 'arguments': {'path': 'widgets.css', 'limit': 1000}}
        kernel.observe(state, read, service.tools.run(state, read), observer='deterministic:source.read')
        operation = {'capability': 'source.worker', 'work_obligation_digest': digest(work),
            'arguments': {'artifact_id': 'implementation', 'obligation_id': 'work',
                'provider': 'LOCAL', 'completion': 'CONTINUE', 'task': work['description'],
                'sources': [{'path': 'widgets.css', 'selection': 'CURRENT_FILE'}]}}
        capture = worker.capture(state, operation, service.tools.source)
        result = worker.accept(state, operation, capture, json.dumps({'edits': [], 'needs': list(needs)}), service.tools)
        state['calls'].append({'id': 'worker-call', 'purpose': 'SOURCE_WORKER', 'provider': 'LOCAL',
                               'worker_binding': capture})
        observed = kernel.observe(state, operation, result, observer='deterministic:worker_patch_binding',
                                  epistemic_class='INFER', ancestry=['worker-call'])
        worker.retain_input_need(state, operation, result, 'worker-call')
        state['semantic_cloud'] = build(state)
        return fixture, service, models, state, observed

    def acknowledge(self, state):
        record = state['model_plan_reviews'][state['goal_agenda']['plan_digest']]
        record['execution_obstacles_digest'] = digest(review.execution_obstacles(state))

    def test_exact_no_candidate_attempt_reopens_prior_accept_without_changing_state_or_evidence(self):
        fixture, _, models, state, observed = self.fixture()
        before = deepcopy(state)
        evidence = kernel.evidence_digest(state)
        obstacles = review.execution_obstacles(state)
        self.assertEqual(len(obstacles), 1)
        self.assertEqual(obstacles[0]['work_id'], 'work')
        self.assertEqual(obstacles[0]['worker_attempt'], {'status': 'NO_CHANGES_PROPOSED', 'needs': []})
        self.assertEqual(obstacles[0]['candidate_digest'], digest(None))
        self.assertTrue(model_plan_review_required(state))
        self.assertEqual(state, before)
        self.assertEqual(kernel.evidence_digest(state), evidence)
        self.assertEqual(state['source_effect'], 'NONE')
        self.assertFalse(state['goal_verified'])
        self.assertEqual(models.calls, [])
        self.assertEqual((fixture.root / 'widgets.css').read_text(), '.widget { color: cyan; }\n')

    def test_plan_role_receives_literal_worker_need_and_full_original_goal(self):
        _, service, models, state, _ = self.fixture(['Reference style definitions or CSS file for the controls'])
        call = service._plan_review_call(state)
        self.assertEqual(call['purpose'], 'PLAN_REVIEW')
        packet = prompt_data(call['prompt'])
        self.assertEqual(packet['goal'], state['goal'])
        self.assertEqual(packet['frozen_criteria'], state['criteria'])
        self.assertEqual(packet['execution_obstacles'][0]['worker_attempt']['needs'],
                         ['Reference style definitions or CSS file for the controls'])
        self.assertEqual(state['goal_agenda']['obligations'][0]['kind'], 'IMPLEMENTATION')
        self.assertEqual(state['artifacts'], {})
        self.assertEqual(models.calls, [])

    def test_acknowledged_obstacle_and_equivalent_repeated_attempt_do_not_buy_another_review(self):
        _, _, _, state, original = self.fixture()
        obstacles = review.execution_obstacles(state)
        self.acknowledge(state)
        self.assertFalse(model_plan_review_required(state))
        kernel.observe(state, original['operation'], deepcopy(original['result']),
            observer='deterministic:worker_patch_binding', epistemic_class='INFER', ancestry=['other-controlled-call'])
        self.assertEqual(review.execution_obstacles(state), obstacles)
        self.assertFalse(model_plan_review_required(state))

    def test_additional_source_read_after_acknowledgement_can_progress_without_another_plan_review(self):
        _, service, _, state, _ = self.fixture(['reference.css'])
        self.acknowledge(state)
        before = deepcopy(review.execution_obstacles(state))
        operation = {'capability': 'source.read', 'arguments': {'path': 'widgets.css', 'offset': 3, 'limit': 10}}
        kernel.observe(state, operation, service.tools.run(state, operation), observer='deterministic:source.read')
        self.assertEqual(review.execution_obstacles(state), before)
        self.assertFalse(model_plan_review_required(state))
        self.assertEqual(state['source_effect'], 'NONE')

    def test_revised_work_cannot_inherit_an_old_obstacle(self):
        _, _, _, state, _ = self.fixture()
        state['goal_agenda']['obligations'][0]['description'] = 'Construct a concrete behavior in the actual source.'
        self.assertEqual(review.execution_obstacles(state), [])

    def test_new_candidate_cannot_inherit_a_no_candidate_obstacle(self):
        _, service, _, state, _ = self.fixture()
        service.tools.run(state, {'capability': 'artifact.propose', 'arguments': {
            'id': 'implementation', 'kind': 'SOURCE_CHANGES', 'value': {'changes': [
                {'path': 'widgets.css', 'content': '.widget { color: white; }\n'}]}}})
        self.assertEqual(review.execution_obstacles(state), [])
        self.assertEqual(state['source_effect'], 'NONE')

    def test_only_current_owner_bound_inference_can_trigger_the_new_obstacle(self):
        _, _, _, state, observed = self.fixture()
        changes = ('forged-result', 'wrong-observer', 'wrong-work', 'wrong-candidate',
                   'wrong-artifact', 'wrong-class', 'wrong-status')
        for mutation in changes:
            changed = deepcopy(state)
            row = next(row for row in changed['observations'] if row['id'] == observed['id'])
            if mutation == 'forged-result': row['result']['needs'] = ['forged missing dependency']
            elif mutation == 'wrong-observer': row['observer'] = 'model:worker'
            elif mutation == 'wrong-work': row['operation']['work_obligation_digest'] = 'other-work'
            elif mutation == 'wrong-candidate': row['result']['artifact_digest'] = 'other-candidate'
            elif mutation == 'wrong-artifact': row['operation']['arguments']['artifact_id'] = 'other-output'
            elif mutation == 'wrong-class': row['epistemic_class'] = 'OBS'
            else: row['result']['status'] = 'PROPOSED'
            with self.subTest(mutation=mutation):
                self.assertEqual(review.execution_obstacles(changed), [])

    def test_a_later_failed_attempt_replaces_the_old_no_change_obstacle(self):
        _, _, _, state, original = self.fixture()
        kernel.observe(state, original['operation'], {'status': 'FAILED', 'reason': 'Exact new proposal failed binding'},
            observer='deterministic:worker_patch_binding', epistemic_class='OBS', ancestry=['new-worker-call'])
        self.assertEqual(review.execution_obstacles(state), [])

    def test_legacy_coordination_keeps_its_original_interpretation(self):
        _, _, _, state, _ = self.fixture()
        state.pop('coordination_policy')
        self.assertEqual(review.execution_obstacles(state), [])

    def test_concrete_missing_peer_keeps_its_bound_input_navigation_and_delivery(self):
        import test_problem_input_navigation_r16_9_50 as navigation
        from lion_studio import problem_input_view as inputs
        fixture = navigation.InputNavigationTests('runTest')
        self.addCleanup(fixture.doCleanups)
        _, service, models, state, _ = fixture.fixture()
        work = state['observations'][-1]['operation']['arguments']['obligation_id']
        need = worker.recipient_input_need(state, work)
        self.assertEqual(need['requested_paths'], ['consumer.py'])
        self.assertEqual(review.execution_obstacles(state), [])
        self.assertFalse(model_plan_review_required(state))
        self.assertEqual(inputs.focus(state)['obligation']['target'], 'consumer.py')
        operation = {'capability': 'source.read', 'arguments': {'path': 'consumer.py', 'limit': 4000}}
        kernel.observe(state, operation, service.tools.run(state, operation), observer='deterministic:source.read')
        self.assertEqual(review.execution_obstacles(state), [])
        self.assertFalse(model_plan_review_required(state))
        self.assertEqual([row['path'] for row in worker.delivery_context_options(state, work)], ['consumer.py'])
        self.assertEqual(state['artifacts'], {})
        self.assertEqual(state['source_effect'], 'NONE')
        self.assertEqual(models.calls, [])


if __name__ == '__main__':
    unittest.main()
