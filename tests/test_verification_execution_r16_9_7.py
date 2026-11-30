"""Captured typed requirement through HTTP LOCAL, broker, review and source owner."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import test_outline_execution_r16_9_6 as chain
from lion_studio.development_behavior import CONTRACT
from lion_studio.development_verification import POLICY
from lion_studio.development_worker import intent_digest
from lion_studio.store import digest


class TypedVerificationExecutionTests(unittest.TestCase):
    setUp = chain.CapturedOutlineExecutionTests.setUp
    base_setup = chain.CapturedOutlineExecutionTests.base_setup
    invoke = chain.CapturedOutlineExecutionTests.invoke
    local = chain.CapturedOutlineExecutionTests.local
    provider = chain.CapturedOutlineExecutionTests.provider
    start = chain.CapturedOutlineExecutionTests.start
    read_until = chain.CapturedOutlineExecutionTests.read_until
    worker_plan = chain.CapturedOutlineExecutionTests.worker_plan
    route_invocations = chain.CapturedOutlineExecutionTests.route_invocations
    outline_until_stopped = chain.CapturedOutlineExecutionTests.outline_until_stopped
    wait_for = chain.CapturedOutlineExecutionTests.wait_for
    finish_jobs = chain.CapturedOutlineExecutionTests.finish_jobs
    configure_summary = chain.CapturedOutlineExecutionTests.configure_summary
    accept_captured_outline = chain.CapturedOutlineExecutionTests.accept_captured_outline
    continue_to_stop = chain.CapturedOutlineExecutionTests.continue_to_stop

    def configure_actual(self, identifier, worker_mode='GOOD'):
        prepared = self.configure_summary(identifier, worker_mode=worker_mode)
        captured = json.loads((Path(__file__).parent / 'fixtures/verification_wait_r16_9_7.json').read_text(encoding='utf-8'))
        self.independent_plan = deepcopy(captured['result'])
        self.independent_plan['worker_tasks'][0]['order'].update(
            request_id=prepared['id'], intent_digest=intent_digest(prepared))
        self.after = captured['candidate_changes'][0]['content']
        self.assertNotIn('verification_profile', self.independent_plan)
        self.assertEqual(prepared['verification_binding_policy'], POLICY)
        return prepared

    def test_actual_plan_without_profile_selects_nine_checks_and_applies_exact_candidate(self):
        prepared = self.configure_actual('typed-verification-chain-1697')
        result = self.continue_to_stop(self.accept_captured_outline(prepared))
        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        self.assertEqual(result['result'], self.independent_plan)
        self.assertEqual(result['selected_behavior_contract'], CONTRACT)
        self.assertEqual(result['behavior_verification']['status'], 'PASS')
        self.assertEqual(len(result['behavior_verification']['cases']), 9)
        proof = result['review_package']['data']['plan_verification']
        self.assertEqual(proof['unresolved'], [])
        self.assertEqual(proof['candidate_digest'], digest(result['candidate_changes']))
        self.assertEqual(proof['bundle_digest'], result['reviewed_bundle_digest'])
        self.assertEqual(proof['obligations'][0]['proof']['observed']['cases_count'], 9)
        self.assertEqual(len(self.http_model_calls), 2)  # outline and one worker
        self.assertEqual(len(self.worker_inputs), 1)
        self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.after.encode())
        self.assertEqual(result['completion_evidence']['source_change'], 'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(result['completion_evidence']['goal_verified'])
        # Applied owner receipts change the bundle's lifecycle digest, while
        # review evidence stays bound to the immutable planned candidate.
        calls = len(self.http_model_calls)
        reconciled = self.service.reconcile_worker({'id':result['id'],
            'expected_revision':result['revision']})['run']
        self.assertEqual(reconciled['state'], 'CHANGES_APPLIED')
        self.assertEqual(reconciled['review_package']['data']['plan_verification'], proof)
        self.assertEqual(len(self.http_model_calls), calls)
        self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.after.encode())

    def test_unavailable_extra_requirement_preserves_candidate_without_replaying_sources(self):
        prepared = self.configure_actual('typed-verification-unknown-1697')
        self.independent_plan['needs'].append({'kind': 'VERIFICATION', 'capability': 'UNREGISTERED_FULL_PROGRAM_TEST',
            'reason': 'Need a separately registered integration witness.', 'predicate': 'Full application integration.'})
        result = self.continue_to_stop(self.accept_captured_outline(prepared))
        self.assertEqual(result['state'], 'NEEDS_VERIFICATION', result.get('reason'))
        self.assertEqual(result['behavior_verification']['status'], 'PASS')
        self.assertEqual(len(self.worker_inputs), 1)
        self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.before.encode())
        self.assertFalse(result['verification_control']['can_prepare'])
        calls = len(self.http_model_calls)
        for _ in range(3): self.service.observe(result['id'])
        self.assertEqual(len(self.http_model_calls), calls)

    def test_typed_behavior_failure_cannot_be_relabelled_missing_evidence_or_approved(self):
        prepared = self.configure_actual('typed-verification-failure-1697', worker_mode='COMMENT_ONLY')
        result = self.continue_to_stop(self.accept_captured_outline(prepared))
        self.assertEqual(result['state'], 'REJECTED', result.get('reason'))
        self.assertEqual(result['terminal_detail']['code'], 'FLEET_BEHAVIOR_CHECK_FAILED')
        self.assertEqual(result['candidate_round'], 2)
        self.assertEqual(len(self.worker_inputs), 2)
        self.assertEqual(result['behavior_verification']['status'], 'FAIL')
        self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.before.encode())


if __name__ == '__main__': unittest.main()
