"""Bound second-perspective failures remain explicit, finite and non-authorizing.

Model choices and transport responses are controlled. The controller, owner
journal and source read are real; these tests do not prove live model quality.
"""
from copy import deepcopy
import unittest
from unittest.mock import patch

import test_problem_generation_control_r16_9_50 as control_fixtures
from lion_studio.problem_decision import deferral_review_control


class DeferralFailureTests(unittest.TestCase):
    def helper(self, replies):
        fixture = control_fixtures.DeferralReviewTests('runTest')
        self.addCleanup(fixture.doCleanups)
        args = {'reason': 'Need the exact source before construction.',
                'missing': {'source': 'component.js'}}
        owner, service, models, state = fixture.fixture([
            fixture.decision('problem.defer', args), *replies])
        state = service.advance(state['id'])['run']
        self.assertEqual(state['deferral_review']['status'], 'REQUIRES_REVIEW')
        self.assertEqual(state['step'], 1)
        return fixture, owner, service, models, state

    def assert_preserved(self, before, after):
        for field in ('goal', 'criteria', 'budget', 'program', 'source_effect', 'artifacts'):
            self.assertEqual(after[field], before[field], field)
        for field in ('proposal', 'proposal_digest', 'proposer_call_id', 'proposer_provider'):
            self.assertEqual(after['deferral_review'][field], before['deferral_review'][field], field)
        self.assertEqual(after['deferral_review']['status'], 'REQUIRES_REVIEW')
        self.assertFalse(after['goal_verified'])

    def test_closed_unavailable_peer_results_stop_once_without_local_replacement(self):
        for status in ('REJECTED', 'TRUNCATED', 'INVALID_FINAL', 'NO_FINAL_TEXT'):
            with self.subTest(status=status):
                _, _, service, models, state = self.helper([
                    {'status': status, 'reason': 'Controlled closed reviewer failure.'}])
                before = deepcopy(state)
                result = service.advance(state['id'])['run']
                self.assertEqual(result['state'], 'DEFERRED')
                self.assertEqual(result['defer']['reason'], 'DEFERRAL_REVIEW_UNAVAILABLE')
                self.assertEqual([call['provider'] for call in models.calls], ['LOCAL', 'SAAS'])
                self.assertIsNone(result['active_call'])
                self.assertIsNone(result['pending'])
                self.assert_preserved(before, result)
                self.assertIn('review_failure', result['deferral_review'])
                for _ in range(3):
                    service.advance(state['id'])
                self.assertEqual(len(models.calls), 2)

    def test_exact_preparation_refusal_does_not_reenter_forced_saas_review(self):
        _, _, service, models, state = self.helper([])
        def refused(_):
            call = models.calls[-1]
            return {'status': 'REJECTED', 'reason': 'CANONICAL_CONNECTION_BLOCKED: CANONICAL_COMPONENTS_UNAVAILABLE',
                'inference_count': 0,
                'qualification': 'THIS_REQUEST_PREPARATION_FAILED_BEFORE_EXECUTE;NO_TRANSPORT_REPLAY',
                'receipt': {'request_id': call['id'], 'state': 'FAILED', 'send_count': 0,
                    'canonical_status': 'PREPARATION_BLOCKED', 'canonical_request_id': None,
                    'preparation_refusal': {'schema': 'lion.problem-saas-preparation-refusal/v1',
                        'request_id': call['id'], 'invocation_context_digest': call['context_digest'],
                        'broker_state': 'NOT_FOUND', 'execute_called': False,
                        'external_send_count': 0, 'authority_effect': 'NONE'}}}
        models.proposals = [refused]
        result = service.advance(state['id'])['run']
        self.assertEqual(result['defer']['reason'], 'DEFERRAL_REVIEW_UNAVAILABLE')
        self.assertEqual(result['deferral_review']['status'], 'REQUIRES_REVIEW')
        self.assertFalse(result.get('availability_fallback_used'))
        for _ in range(3):
            service.advance(state['id'])
        self.assertEqual([call['provider'] for call in models.calls], ['LOCAL', 'SAAS'])

    def test_known_peer_refusal_blocks_before_another_review_dispatch(self):
        _, _, service, models, state = self.helper([])
        state['known_provider_refusals'] = {'SAAS': {'state': 'TRANSPORT_UNAVAILABLE',
            'call_id': 'earlier-exact-refusal', 'external_send_count': 0,
            'qualification': 'EXACT_PREPARATION_ABSENCE;NOT_A_MODEL_ANSWER_OR_PERMANENT_AVAILABILITY_CLAIM'}}
        before = deepcopy(state)
        service._save(state)
        result = service.advance(state['id'])['run']
        self.assertEqual(result['defer']['reason'], 'DEFERRAL_REVIEW_UNAVAILABLE')
        self.assertEqual(len(models.calls), 1)
        self.assert_preserved(before, result)

    def test_pure_review_input_refusal_has_specific_reason_and_no_dispatch(self):
        _, _, service, models, state = self.helper([])
        before = deepcopy(state)
        with patch('lion_studio.problem_solving.saas_preflight', return_value={
                'characters': 7001, 'limit': 7000, 'qualification': 'PURE_CAPACITY_TEST;NO_SEND'}):
            result = service.advance(state['id'])['run']
        self.assertEqual(result['defer']['reason'], 'DEFERRAL_REVIEW_INPUT_BUDGET')
        self.assertEqual(len(models.calls), 1)
        self.assertEqual(result['model_calls'], before['model_calls'])
        self.assertFalse(result.get('input_routing'))
        self.assertIn('review_failure', result['deferral_review'])
        self.assert_preserved(before, result)

    def test_uncertain_peer_is_read_by_exact_id_and_never_replaced(self):
        _, _, service, models, state = self.helper([
            {'status': 'OUTCOME_UNKNOWN', 'reason': 'Exact delivery not reconciled.'}])
        before = deepcopy(state)
        result = service.advance(state['id'])['run']
        self.assertEqual(result['state'], 'OUTCOME_UNKNOWN')
        exact = result['active_call']
        self.assertIsNotNone(exact)
        self.assert_preserved(before, result)
        result = service.advance(state['id'], readback_only=True)['run']
        self.assertEqual(result['active_call'], exact)
        self.assertEqual(models.reads, [exact])
        self.assertEqual(len(models.calls), 2)
        self.assertNotIn('review_failure', result['deferral_review'])

    def test_malformed_completed_peer_is_audited_and_closed_without_stale_basis_retry(self):
        _, _, service, models, state = self.helper([
            {'status': 'COMPLETED', 'answer': '{not valid JSON'}])
        before = deepcopy(state)
        result = service.advance(state['id'])['run']
        self.assertEqual(result['defer']['reason'], 'DEFERRAL_REVIEW_INVALID')
        self.assertTrue(any(row['operation']['capability'] == 'decision_contract'
                            and row['result']['status'] == 'REJECTED_PROPOSAL'
                            for row in result['observations']))
        self.assert_preserved(before, result)
        service.advance(state['id'])
        self.assertEqual(len(models.calls), 2)

    def test_peer_redirect_read_executes_and_changed_source_basis_does_not_repeat_review(self):
        fixture, owner, service, models, state = self.helper([])
        models.proposals = [fixture.decision('source.read', {'path': 'component.js', 'limit': 100})]
        before = deepcopy(state)
        result = service.advance(state['id'])['run']
        self.assertEqual(result['deferral_review']['status'], 'REDIRECTED')
        self.assertEqual(result['pending']['capability'], 'source.read')
        result = service.advance(state['id'])['run']
        self.assertIsNone(deferral_review_control(result))
        self.assertEqual(result['observations'][-1]['result']['content'],
                         (owner.root / 'component.js').read_bytes().decode('utf-8'))
        self.assertEqual(result['goal'], before['goal'])
        self.assertEqual(result['budget'], before['budget'])
        self.assertEqual(result['source_effect'], 'NONE')
        self.assertEqual([call['provider'] for call in models.calls], ['LOCAL', 'SAAS'])

    def test_peer_confirmed_stop_executes_only_after_actual_review(self):
        fixture, _, service, models, state = self.helper([])
        args = deepcopy(state['deferral_review']['proposal'])
        models.proposals = [fixture.decision('problem.defer', args)]
        result = service.advance(state['id'])['run']
        self.assertEqual(result['deferral_review']['status'], 'CONFIRMED')
        self.assertEqual(result['pending']['capability'], 'problem.defer')
        result = service.advance(state['id'])['run']
        self.assertEqual(result['state'], 'DEFERRED')
        self.assertEqual(result['defer']['reason'], args['reason'])
        self.assertEqual(result['source_effect'], 'NONE')
        self.assertEqual(len(models.calls), 2)

    def test_original_model_and_step_budgets_still_preempt_review(self):
        for counter, budget, reason in (('model_calls', 'max_model_calls', 'MODEL_CALL_BUDGET_EXHAUSTED'),
                                       ('step', 'max_steps', 'STEP_BUDGET_EXHAUSTED')):
            for known_refusal in (False, True):
                with self.subTest(counter=counter, known_refusal=known_refusal):
                    _, _, service, models, state = self.helper([])
                    state[counter] = state['budget'][budget]
                    if known_refusal:
                        state['known_provider_refusals'] = {'SAAS': {'state': 'TRANSPORT_UNAVAILABLE'}}
                    before = deepcopy(state['budget'])
                    service._save(state)
                    result = service.advance(state['id'])['run']
                    self.assertEqual(result['defer']['reason'], reason)
                    self.assertEqual(result['budget'], before)
                    self.assertEqual(len(models.calls), 1)


if __name__ == '__main__':
    unittest.main()
