"""An unread selected source is acquired before a model may propose stopping.

Cognitive choices and HTTP outputs are controlled. Source reads, role
validation, owner observations and candidate binding use the real owners.
"""
from copy import deepcopy
import json
import unittest

import test_problem_generation_control_r16_9_50 as fixtures
from lion_studio import problem_generation as generation, problem_intake
from lion_studio import problem_kernel as kernel
from lion_studio.communication_contracts import validate
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_reconnaissance import constrain_read_grammar
from lion_studio.problem_tools import action_response_schema


class InitialAcquisitionTests(unittest.TestCase):
    def fixture(self, proposals=()):
        helper = fixtures.DeferralReviewTests('runTest')
        self.addCleanup(helper.doCleanups)
        return helper, *helper.fixture(list(proposals), acquired=False)

    def packet(self, state, provider='LOCAL', level=0):
        return problem_intake.packet(state, {'goal': state['goal'], 'input_context': deepcopy(state['context']),
            'budget_remaining': {}}, provider, level)

    def test_unattempted_role_packet_grammar_and_exact_subject_agree_on_scope(self):
        _, _, _, _, state = self.fixture()
        state['context']['operator_context']['literal'] = 'Keep selected component A at revision 7.'
        before = deepcopy(state)
        for provider in ('LOCAL', 'SAAS'):
            for level in range(9):
                with self.subTest(provider=provider, level=level):
                    data = self.packet(state, provider, level)
                    scope = data['capability_registration']['current_role_allowed_ids']
                    self.assertEqual(scope, ['source.read', 'source.search', 'context.read'])
                    self.assertEqual(set(data['interfaces']), set(scope))
                    grammar = constrain_read_grammar(action_response_schema(
                        allowed_ids=scope, strict_carrier=True), data)
                    options = {row['properties']['capability']['enum'][0]: row['properties']['arguments']
                        for row in grammar['properties']['operation']['oneOf']}
                    self.assertEqual(set(options), set(scope))
                    validate({'path': 'component.js', 'limit': 1500}, options['source.read'], 'read')
                    self.assertEqual(data['goal'], state['goal'])
                    self.assertEqual(data['reference_frame']['criteria'], state['criteria'])
                    self.assertEqual(data['input_context']['operator_context'], state['context']['operator_context'])
                    self.assertEqual(data['selected_sources'], [{'path': 'component.js'}])
                    self.assertEqual(data['intake_prerequisite']['stop_admission'],
                                     'OWNER_ACQUISITION_OUTCOME_REQUIRED')
        self.assertEqual(state, before)

    def test_forged_model_stop_is_rejected_by_owner_role_not_sent_to_peer(self):
        helper = fixtures.DeferralReviewTests('runTest')
        stop = helper.decision('problem.defer', {'reason': 'The files are unavailable.',
                                                'missing': {'reason': 'No source could be found.'}})
        read = helper.decision('source.read', {'path': 'component.js', 'limit': 100})
        _, owner, service, models, state = self.fixture([stop, read])
        before = deepcopy(state)
        state = service.advance(state['id'])['run']
        self.assertEqual(state['state'], 'REASONING')
        self.assertIsNone(state['pending'])
        self.assertNotIn('deferral_review', state)
        self.assertEqual(state['observations'][-1]['result']['reason'],
                         'PROBLEM_ROLE_OPERATION_BLOCKED: problem.defer')
        self.assertNotIn('problem.defer', models.calls[0]['role_contract']['allowed_capabilities'])
        state = service.advance(state['id'])['run']
        self.assertEqual(state['pending']['capability'], 'source.read')
        state = service.advance(state['id'])['run']
        self.assertEqual(state['observations'][-1]['result']['content'],
                         (owner.root / 'component.js').read_bytes().decode('utf-8'))
        self.assertIn('goal.plan', self.packet(state)['interfaces'])
        self.assertEqual([call['provider'] for call in models.calls], ['LOCAL', 'LOCAL'])
        self.assertEqual(state['goal'], before['goal'])
        self.assertEqual(state['criteria'], before['criteria'])
        self.assertEqual(state['budget'], before['budget'])
        self.assertEqual(state['context'], before['context'])
        self.assertEqual(state['source_effect'], 'NONE')
        self.assertFalse(state['goal_verified'])

    def test_runtime_measures_and_sends_the_same_bounded_acquisition_grammar(self):
        import test_local_model_invocations_r16_9_2 as invocations
        _, _, service, models, state = self.fixture()
        call = service._prepare_call(state)
        data = prompt_data(call['prompt'])
        runtime = invocations.LocalModelInvocationTests('runTest')
        runtime.setUp()
        self.addCleanup(runtime.doCleanups)
        runtime.context_tokens = 16384
        response = {'focus': 'root', 'reason': 'Acquire current selected source from its owner.',
                    'operation': {'capability': 'source.read', 'arguments': {'path': 'component.js', 'limit': 100},
                                  'role': 'Input acquisition'}}
        runtime.response['choices'] = [{'message': {'content': json.dumps(response)}, 'finish_reason': 'stop'}]
        result = runtime.bridge.invoke_model({**runtime.arguments(call['id']), 'message': call['prompt'],
            'instruction_profile': 'TIGER_NEXT_ACTION_V5'})
        self.assertEqual(result['status'], 'COMPLETED')
        sent = runtime.generations()[0][2]
        measured = next(body for _, path, body in runtime.requests if path == '/apply-template')
        self.assertEqual(sent['response_format'], measured['response_format'])
        grammar = sent['response_format']['json_schema']['schema']
        options = {row['properties']['capability']['enum'][0]
                   for row in grammar['properties']['operation']['oneOf']}
        self.assertEqual(options, set(call['role_contract']['allowed_capabilities']))
        self.assertEqual(options, {'source.read', 'source.search', 'context.read'})
        self.assertEqual(prompt_data(sent['messages'][-1]['content'])['goal'], data['goal'])
        self.assertIn('This role acquires selected input before design', call['prompt'])
        self.assertEqual(models.calls, [])
        self.assertEqual(state['source_effect'], 'NONE')
        self.assertFalse(state['goal_verified'])

    def test_real_stale_read_restores_stop_and_refresh_without_admitting_a_plan(self):
        helper = fixtures.DeferralReviewTests('runTest')
        read = helper.decision('source.read', {'path': 'component.js', 'limit': 100})
        refresh = helper.decision('source.read', {'path': 'component.js', 'limit': 100, 'refresh': True})
        _, owner, service, _, state = self.fixture([read, refresh])
        original = (owner.root / 'component.js').read_bytes()
        state['source_pins']['component.js'] = '0' * 64
        service._save(state)
        state = service.advance(state['id'])['run']
        state = service.advance(state['id'])['run']
        self.assertEqual(state['observations'][-1]['result']['status'], 'STALE_INPUT')
        self.assertTrue(generation.source_inspection_required(state))
        self.assertFalse(generation.source_acquisition_unattempted(state))
        data = self.packet(state)
        self.assertIn('problem.defer', data['interfaces'])
        self.assertNotIn('goal.plan', data['interfaces'])
        self.assertIn('refresh', data['interfaces']['source.read'])
        self.assertEqual(state['source_pins']['component.js'], '0' * 64)
        self.assertEqual(state['source_effect'], 'NONE')
        self.assertFalse(state['goal_verified'])
        self.assertEqual((owner.root / 'component.js').read_bytes(), original)
        state = service.advance(state['id'])['run']
        state = service.advance(state['id'])['run']
        self.assertEqual(state['observations'][-1]['result']['status'], 'OBSERVED')
        self.assertNotEqual(state['source_pins']['component.js'], '0' * 64)
        self.assertIn('goal.plan', self.packet(state)['interfaces'])
        self.assertFalse(state['goal_verified'])
        self.assertEqual((owner.root / 'component.js').read_bytes(), original)

    def test_real_missing_read_preserves_explicit_stop_and_existing_missing_file_planning(self):
        helper = fixtures.DeferralReviewTests('runTest')
        read = helper.decision('source.read', {'path': 'component.js', 'limit': 100})
        _, owner, service, _, state = self.fixture([read])
        (owner.root / 'component.js').unlink()
        state = service.advance(state['id'])['run']
        state = service.advance(state['id'])['run']
        self.assertEqual(state['observations'][-1]['result']['status'], 'MISSING_INPUT')
        data = self.packet(state)
        self.assertIn('problem.defer', data['interfaces'])
        # A future creation plan remains legal when ALL selected files are
        # observed absent; absence is never completed implementation.
        self.assertIn('goal.plan', data['interfaces'])
        self.assertFalse(state['goal_verified'])
        self.assertEqual(state['artifacts'], {})
        self.assertEqual(state['source_effect'], 'NONE')

    def test_actual_failed_owner_read_does_not_permanently_hide_deferral(self):
        from unittest.mock import patch
        helper = fixtures.DeferralReviewTests('runTest')
        read = helper.decision('source.read', {'path': 'component.js', 'limit': 100})
        _, _, service, _, state = self.fixture([read])
        state = service.advance(state['id'])['run']
        with patch.object(service.tools.source, 'read', side_effect=PermissionError('Controlled owner read refusal')):
            state = service.advance(state['id'])['run']
        result = state['observations'][-1]['result']
        self.assertEqual(result['status'], 'FAILED')
        self.assertEqual(result['error_type'], 'PermissionError')
        data = self.packet(state)
        self.assertIn('problem.defer', data['interfaces'])
        self.assertNotIn('goal.plan', data['interfaces'])
        self.assertFalse(state['goal_verified'])
        self.assertEqual(state['source_effect'], 'NONE')

    def test_observed_read_failure_can_still_reach_independently_confirmed_stop(self):
        from unittest.mock import patch
        helper = fixtures.DeferralReviewTests('runTest')
        args = {'reason': 'The selected owner read returned a permission refusal.',
                'missing': {'input': 'Current selected source bytes'}}
        read = helper.decision('source.read', {'path': 'component.js', 'limit': 100})
        stop = helper.decision('problem.defer', args)
        _, _, service, models, state = self.fixture([read, stop, stop])
        state = service.advance(state['id'])['run']
        with patch.object(service.tools.source, 'read', side_effect=PermissionError('Controlled owner read refusal')):
            state = service.advance(state['id'])['run']
        budget = deepcopy(state['budget'])
        state = service.advance(state['id'])['run']
        self.assertEqual(state['deferral_review']['status'], 'REQUIRES_REVIEW')
        state = service.advance(state['id'])['run']
        self.assertEqual(state['deferral_review']['status'], 'CONFIRMED')
        state = service.advance(state['id'])['run']
        self.assertEqual(state['state'], 'DEFERRED')
        self.assertEqual(state['defer']['reason'], args['reason'])
        self.assertEqual([call['provider'] for call in models.calls], ['LOCAL', 'LOCAL', 'SAAS'])
        self.assertEqual(state['budget'], budget)
        self.assertEqual(state['source_effect'], 'NONE')
        self.assertFalse(state['goal_verified'])

    def test_model_claim_metadata_listing_and_unrelated_read_cannot_unlock_stop(self):
        _, _, _, _, original = self.fixture()
        for mode in ('model', 'listing', 'unrelated', 'metadata'):
            state = deepcopy(original)
            capability = 'source.discover' if mode == 'listing' else 'source.read'
            path = 'other.js' if mode == 'unrelated' else 'component.js'
            result = {'status': 'OBSERVED', 'path': path, 'content': 'const existing = 1;'}
            if mode == 'metadata': result.pop('content')
            kernel.observe(state, {'capability': capability, 'arguments': {'path': path}}, result,
                           observer='model:LOCAL' if mode == 'model' else 'deterministic:test',
                           epistemic_class='INFER' if mode == 'model' else 'OBS')
            self.assertTrue(generation.source_acquisition_unattempted(state), mode)
            self.assertNotIn('problem.defer', self.packet(state)['interfaces'], mode)

    def test_empty_selection_and_legacy_program_keep_their_existing_stop_choice(self):
        _, _, _, _, state = self.fixture()
        for mode in ('empty', 'legacy'):
            changed = deepcopy(state)
            if mode == 'empty': changed['context']['source_index'] = []
            else: changed.pop('coordination_policy')
            self.assertIn('problem.defer', self.packet(changed)['interfaces'])
            self.assertFalse(generation.source_acquisition_unattempted(changed))

    def test_original_model_and_action_budgets_preempt_first_acquisition(self):
        for field, budget, reason in (('model_calls', 'max_model_calls', 'MODEL_CALL_BUDGET_EXHAUSTED'),
                                     ('step', 'max_steps', 'STEP_BUDGET_EXHAUSTED')):
            _, _, service, models, state = self.fixture()
            state[field] = state['budget'][budget]
            before = deepcopy(state['budget'])
            service._save(state)
            state = service.advance(state['id'])['run']
            self.assertEqual(state['defer']['reason'], reason)
            self.assertEqual(state['budget'], before)
            self.assertEqual(models.calls, [])
            self.assertEqual(state['source_effect'], 'NONE')

    def test_successful_acquisition_can_reach_real_bound_worker_candidate(self):
        helper = fixtures.DeferralReviewTests('runTest')
        read = helper.decision('source.read', {'path': 'component.js', 'limit': 100})
        plan = helper.decision('goal.plan', {'source': {
            'work': [{'description': 'Set the existing width declaration to 2; preserve all other source.',
                      'paths': ['component.js']}],
            'evidence': [{'description': 'Observe the current candidate width value is 2.'}]}, 'data': []})
        _, owner, service, models, state = self.fixture([read, plan,
            {'verdict': 'ACCEPT', 'assessment': 'Controlled future-plan assessment, not implementation proof.'},
            {'edits': [{'file': 0, 'match': 'const width = 1;', 'replacement': 'const width = 2;'}], 'needs': []}])
        original = (owner.root / 'component.js').read_bytes()
        for _ in range(14):
            state = service.advance(state['id'])['run']
            if state['artifacts']: break
        artifact = next(iter(state['artifacts'].values()))
        self.assertEqual(artifact['kind'], 'SOURCE_CHANGES')
        self.assertIn('const width = 2;', artifact['value']['changes'][0]['content'])
        self.assertEqual((owner.root / 'component.js').read_bytes(), original)
        self.assertEqual(state['source_effect'], 'NONE')
        self.assertFalse(state['goal_verified'])
        self.assertNotIn('deferral_review', state)
        self.assertIn('SOURCE_WORKER', [call['purpose'] for call in models.calls])


if __name__ == '__main__':
    unittest.main()
