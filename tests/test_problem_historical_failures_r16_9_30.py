"""Explicit test correction preserves historical FAIL and all current blockers."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import test_problem_verification_repair_r16_9_30 as repair
import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio.communication_contracts import pointer
from lion_studio.problem_context import roots
from lion_studio.problem_solving import ProblemSolving
from lion_studio.store import digest


class HistoricalFailureScopeTests(unittest.TestCase):
    def fixture(self, criteria=None):
        selected = repair.VerificationRepairTests('runTest'); selected.setUp(); self.addCleanup(selected.doCleanups)
        provider = patch('lion_studio.problem_ui_verification.provider', return_value={'qualification': 'CONTROLLED_METADATA_ONLY'})
        provider.start(); self.addCleanup(provider.stop)
        original = ProblemSolving.prepare
        def prepare(service, body):
            return original(service, {**body, 'criteria': criteria} if criteria is not None else body)
        with patch.object(ProblemSolving, 'prepare', new=prepare):
            service, state = selected.candidate()
        return selected, service, state

    def revise(self, service, state, identifiers=('click',)):
        rows = [deepcopy(row) for row in state['goal_agenda']['obligations'] if row['id'] in identifiers]
        for row in rows:row['description'] += '; corrected observed condition, replacing the prior model test'
        kernel.reserve(state, fixtures.brief('goal.revise', {'reason': 'The prior model test queried a nonexistent CSS property rather than visible text',
            'obligations': rows}))
        return service._operate(state)['run']

    def corrected(self, criteria=None):
        selected, service, state = self.fixture(criteria)
        state, failed = selected.check(service, state, selected.configuration(), 'FAIL')
        state = self.revise(service, state)
        state, passed = selected.check(service, state, selected.configuration(corrected=True), 'PASS')
        return selected, service, state, failed, passed

    def test_all_explicitly_revised_and_new_behavior_pass_is_historical_without_erasing_failure(self):
        _, _, state, failed, passed = self.corrected(); before = deepcopy(state)
        summary = agenda.historical_failure_resolutions(state, 'code')
        self.assertEqual(len(summary), 1); self.assertEqual(summary[0]['observation_ref'], failed['id'])
        self.assertEqual(summary[0]['replacement_evidence'][0]['observation_refs'], [passed['id']])
        self.assertEqual(pointer(roots(state), summary[0]['old_result_read'])['status'], 'FAIL')
        revision = summary[0]['revision_records'][0]
        self.assertEqual(pointer(roots(state), revision['history_read'])['reason'], revision['reason'])
        self.assertEqual(kernel.blocking_evidence(state, 'code'), [])
        self.assertEqual(state, before)
        self.assertEqual(state['source_effect'], 'NONE'); self.assertFalse(state['goal_verified'])
        self.assertTrue(agenda.closure(state)['ready'])

    def test_changed_pass_without_explicit_revision_never_retires_current_failure(self):
        selected, service, state = self.fixture()
        state, failed = selected.check(service, state, selected.configuration(), 'FAIL')
        state, _ = selected.check(service, state, selected.configuration(corrected=True), 'PASS')
        self.assertEqual(agenda.historical_failure_resolutions(state, 'code'), [])
        self.assertIn(failed['id'], [row['observation_ref'] for row in kernel.blocking_evidence(state, 'code')])

    def test_explicit_revision_alone_requires_new_active_behavioral_evidence(self):
        selected, service, state = self.fixture()
        state, failed = selected.check(service, state, selected.configuration(), 'FAIL')
        state = self.revise(service, state)
        self.assertEqual(agenda.historical_failure_resolutions(state, 'code'), [])
        self.assertTrue(kernel.blocking_evidence(state, 'code'))

    def test_rewording_then_pass_of_unchanged_test_does_not_retire_a_real_counterexample(self):
        selected, service, state = self.fixture()
        state, failed = selected.check(service, state, selected.configuration(), 'FAIL')
        state = self.revise(service, state)
        attempt = kernel.reserve(state, fixtures.brief('source.check', {
            'artifact_id': 'code', 'behavior_provider': repair.ui.POLICY,
            'configuration': selected.configuration(), 'obligation_ids': ['click']}))
        self.assertIsNone(attempt, 'The exact unchanged owner call is not replayed')
        self.assertEqual(agenda.historical_failure_resolutions(state, 'code'), [])
        self.assertTrue(kernel.blocking_evidence(state, 'code'))

    def test_only_descendant_invalidation_is_not_explicit_evidence_revision(self):
        selected, service, state = self.fixture()
        state, failed = selected.check(service, state, selected.configuration(), 'FAIL')
        state = self.revise(service, state, ['build'])
        state, _ = selected.check(service, state, selected.configuration(corrected=True), 'PASS')
        self.assertEqual(agenda.historical_failure_resolutions(state, 'code'), [])
        self.assertTrue(kernel.blocking_evidence(state, 'code'))

    def test_unbound_old_failure_is_never_hidden(self):
        _, _, state, failed, _ = self.corrected()
        selected = next(row for row in state['observations'] if row['id'] == failed['id'])
        selected['operation'].pop('goal_evidence_binding')
        self.assertEqual(agenda.historical_failure_resolutions(state, 'code'), [])
        self.assertTrue(kernel.blocking_evidence(state, 'code'))

    def test_frozen_or_unbound_declarative_failure_stays_blocking_after_model_test_correction(self):
        check = {'path': '/code/value/changes', 'predicate': {'op': 'length_equals', 'value': 99}}
        _, service, state, old, _ = self.corrected([
            {'id': 'frozen-check', 'description': 'An independent frozen operator condition', 'check': check}])
        operation = {'capability': 'evidence.check', 'arguments': {'checks': [{**check, 'criterion_id': 'frozen-check'}]}}
        value = service.tools.run(state, operation)
        observed = kernel.observe(state, operation, value, observer='deterministic:evidence.check')
        self.assertIn(observed['id'], [row['observation_ref'] for row in kernel.blocking_evidence(state, 'code')])

    def test_every_prebound_id_must_be_explicitly_revised_and_rechecked(self):
        selected, service, state = self.fixture()
        agenda.plan(state, {'obligations': [{'id': 'title', 'kind': 'EVIDENCE', 'artifact_id': 'code',
            'description': 'Observe the other required visible condition', 'depends_on': ['build']}]})
        def checked(state, corrected, status):
            configuration = selected.configuration(corrected=corrected)
            extra = deepcopy(configuration['cases'][0]); extra['id'] = 'title'; configuration['cases'].append(extra)
            behavior = selected.behavior(state, configuration, status)
            extra_result = deepcopy(behavior['cases'][0]); extra_result['case'] = 'title'; behavior['cases'].append(extra_result)
            kernel.reserve(state, fixtures.brief('source.check', {'artifact_id': 'code',
                'behavior_provider': repair.ui.POLICY, 'configuration': configuration, 'obligation_ids': ['click', 'title']}))
            with patch('lion_studio.problem_verifiers.verify', return_value=behavior):
                return service._operate(state)['run']
        state = checked(state, False, 'FAIL')
        state = self.revise(service, state, ['click'])
        state = checked(state, True, 'PASS')
        self.assertEqual(agenda.historical_failure_resolutions(state, 'code'), [])
        self.assertTrue(kernel.blocking_evidence(state, 'code'))

    def test_corrupted_reason_or_replacement_fact_cannot_retire_historical_failure(self):
        for variant in ('reason', 'new-fact', 'old-config', 'return-meaning'):
            with self.subTest(variant=variant):
                _, _, state, failed, passed = self.corrected()
                if variant == 'reason':state['goal_agenda']['revision_history'][0]['reason'] = ''
                elif variant == 'new-fact':
                    next(row for row in state['observations'] if row['id'] == passed['id'])['fact_digest'] = 'forged'
                elif variant == 'old-config':
                    next(row for row in state['observations'] if row['id'] == failed['id'])['operation']['arguments']['configuration']['surface']['ready_selector'] = '#different'
                else:
                    prior = state['goal_agenda']['revision_history'][0]['prior_rows'][0]
                    state['goal_agenda']['obligations'] = [deepcopy(prior) if row['id'] == 'click' else row
                        for row in state['goal_agenda']['obligations']]
                self.assertEqual(agenda.historical_failure_resolutions(state, 'code'), [])
                self.assertTrue(kernel.blocking_evidence(state, 'code'))


if __name__ == '__main__':
    unittest.main()
