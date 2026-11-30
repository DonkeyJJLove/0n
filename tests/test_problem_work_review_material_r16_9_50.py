"""I66 counterexample: new literal input must reach a stale work critic.

The real I66 UI attempt retained NEEDS_EVIDENCE, then acquired current draft
pages. Its old review binding depended only on code/work/pins, so those pages
could neither reopen nor reach the intermediate assessment. These controlled
fixtures test input delivery and binding, never model quality or goal success.
"""
from copy import deepcopy
import unittest
from lion_studio import problem_work_review as review, problem_kernel as kernel
from lion_studio import problem_agenda as agenda
from lion_studio import problem_worker as worker
from lion_studio.store import digest, ConflictError
import test_problem_work_review_r16_9_50 as fixtures


class WorkReviewMaterialTests(unittest.TestCase):
    def state(self):
        helper = fixtures.WorkReviewTests('runTest')
        self.addCleanup(helper.doCleanups)
        return helper.fixture()

    def opinion(self, verdict='NEEDS_EVIDENCE'):
        return {'verdict': verdict, 'summary': 'Controlled input gap.', 'findings': [],
                'blocking_issues': [], 'unverified': [] if verdict == 'APPROVE' else ['Observe the retained handler.']}

    def retain(self, state, work, attempt, verdict='NEEDS_EVIDENCE'):
        return review.retain(state, review.binding(state, work, attempt), self.opinion(verdict),
                             call_id='controlled-critic', provider='CONTROLLED')

    def read(self, state, tools, *, path='a.py', draft=True, offset=None, limit=None):
        args = {'path': path}
        if draft:
            args['artifact_id'] = 'code'
        if offset is not None:
            args['offset'] = offset
        if limit is not None:
            args['limit'] = limit
        operation = {'capability': 'source.read', 'arguments': args}
        return kernel.observe(state, operation, tools.run(state, operation), observer='deterministic:source.read')

    def check(self, state, *, pin=None, temporary='private-1', observer='deterministic:source.check'):
        operation = {'capability': 'source.check', 'arguments': {'artifact_id': 'code', 'behavior_provider': 'controlled.fixture'}}
        result = {'status': 'PASS', 'artifact_id': 'code',
                  'artifact_digest': pin or digest(state['artifacts']['code']),
                  'behavior': {'status': 'PASS', 'cases': [{'case': 'retained-handler', 'status': 'PASS',
                                'expected': {'value': 2}, 'observed': {'value': 2}}],
                               'request_digest': 'same-controlled-request', 'temporary_profile': temporary}}
        return kernel.observe(state, operation, result, observer=observer)

    def test_new_current_source_reopens_negative_opinion_without_a_code_edit(self):
        state, work, attempt, tools = self.state()
        self.retain(state, work, attempt)
        original = deepcopy(state['artifacts'])
        self.assertIsNone(review.pending(state))
        self.read(state, tools)
        self.assertEqual(review.pending(state), (work, attempt))
        self.assertEqual(state['artifacts'], original)
        self.assertNotIn('last_review', state)
        self.assertFalse(agenda.closure(state)['ready'])

    def test_repeated_read_does_not_refresh_the_same_rejected_material(self):
        state, work, attempt, tools = self.state()
        self.read(state, tools)
        self.retain(state, work, attempt)
        before = review.material(state, work)['basis_digest']
        self.read(state, tools)
        self.assertEqual(review.material(state, work)['basis_digest'], before)
        self.assertIsNone(review.pending(state))

    def test_original_before_patch_source_does_not_claim_current_draft_input(self):
        state, work, attempt, tools = self.state()
        self.retain(state, work, attempt)
        self.read(state, tools, draft=False)
        self.assertEqual(review.material(state, work)['source_acquisitions'], [])
        self.assertIsNone(review.pending(state))

    def test_unrelated_source_and_model_opinions_do_not_refresh_input(self):
        state, work, attempt, tools = self.state()
        self.retain(state, work, attempt)
        self.read(state, tools, path='b.py', draft=False)
        kernel.observe(state, {'capability': 'cognition.delegate', 'arguments': {}},
                       {'status': 'COMPLETED', 'answer': 'It should work'}, observer='model:LOCAL', epistemic_class='INFER')
        self.assertIsNone(review.pending(state))

    def test_overlapping_pages_are_delivered_once_with_exact_current_bytes(self):
        state, work, attempt, tools = self.state()
        self.read(state, tools, offset=0, limit=4)
        self.read(state, tools, offset=3, limit=5)
        rows = review.material(state, work)['source_acquisitions']
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['start_offset'], rows[0]['end_offset'], rows[0]['content']), (0, 8, 'VALUE=3\n'))
        self.assertEqual(len(rows[0]['reads']), 2)

    def test_actual_current_check_facts_reopen_review_but_never_approve_it(self):
        state, work, attempt, _ = self.state()
        self.retain(state, work, attempt)
        observed = self.check(state)
        self.assertEqual(review.pending(state), (work, attempt))
        packet = review.packet(state, work, attempt, {'files': []})
        self.assertEqual(packet['observed_checks'][0]['behavior'], observed['result']['behavior'])
        self.assertEqual(packet['previous_assessment']['value']['verdict'], 'NEEDS_EVIDENCE')
        self.assertNotIn('last_review', state)
        self.assertFalse(agenda.closure(state)['ready'])

    def test_repeated_equal_check_with_new_execution_metadata_does_not_refresh(self):
        state, work, attempt, _ = self.state()
        self.check(state)
        self.retain(state, work, attempt)
        before = review.material(state, work)['basis_digest']
        self.check(state, temporary='different-private-directory')
        self.assertEqual(review.material(state, work)['basis_digest'], before)
        self.assertIsNone(review.pending(state))

    def test_stale_model_authored_or_tampered_checks_cannot_refresh_review(self):
        for failure in ('stale', 'model', 'tampered'):
            with self.subTest(failure=failure):
                state, work, attempt, _ = self.state()
                self.retain(state, work, attempt)
                row = self.check(state, pin='0' * 64 if failure == 'stale' else None,
                                 observer='model:LOCAL' if failure == 'model' else 'deterministic:source.check')
                if failure == 'tampered':
                    row['result']['behavior']['cases'][0]['observed']['value'] = 999
                self.assertIsNone(review.pending(state))

    def test_new_literal_input_during_critic_inference_refuses_the_stale_opinion(self):
        state, work, attempt, tools = self.state()
        bound = review.binding(state, work, attempt)
        self.read(state, tools)
        with self.assertRaises(ConflictError):
            review.retain(state, bound, self.opinion('APPROVE'), call_id='late', provider='CONTROLLED')

    def test_material_delivery_is_pure_and_preserves_literal_code_and_history(self):
        state, work, attempt, tools = self.state()
        self.retain(state, work, attempt)
        self.read(state, tools)
        before = deepcopy(state)
        packet = review.packet(state, work, attempt, {'files': [{'path': 'a.py', 'content': 'captured before'}]})
        self.assertEqual(packet['current_source_acquisitions'][0]['content'], 'VALUE=3\n')
        self.assertEqual(packet['selected_source'][0]['content'], 'captured before')
        self.assertEqual(state, before)

    def test_positive_intermediate_opinion_remains_separate_from_goal_evidence(self):
        state, work, attempt, tools = self.state()
        approved = self.retain(state, work, attempt, 'APPROVE')
        self.read(state, tools)
        self.assertTrue(approved['approved_for_work_candidate'])
        self.assertIsNone(review.pending(state))
        self.assertFalse(agenda.closure(state)['ready'])
        self.assertNotIn('last_review', state)


class WorkerFailureHistoryTests(unittest.TestCase):
    def payload(self):
        return {'goal': 'Keep the exact operator goal.', 'task': 'Repair this selected input.',
                'criteria': [{'id': 'frozen', 'value': 'unaltered'}],
                'files': [{'path': 'component.js', 'content': 'const current=1;\n'}],
                'refs': {'/explicit': {'reason': 'Full selected old diagnostic'}},
                'work_feedback': {'value': {'blocking_issues': ['Full critic gap']}},
                'feedback': [
                    {'capability': 'source.worker', 'status': 'FAILED', 'read': '/observations/older/result',
                     'failure': {'status': 'FAILED', 'reason': 'Unexpected token from the earlier attempt'}},
                    {'capability': 'source.check', 'status': 'FAIL', 'read': '/observations/test/result',
                     'failure': {'status': 'FAIL', 'reason': 'Observed behavior still fails'}},
                    {'capability': 'source.worker', 'status': 'FAILED', 'read': '/observations/latest/result',
                     'failure': {'status': 'FAILED', 'reason': 'Exact latest duplicate declaration diagnostic'}}]}

    def test_history_index_keeps_latest_failure_selected_code_and_critic_facts(self):
        supplied = self.payload(); before = deepcopy(supplied)
        result = worker.literal_saas_failure_history_packet(supplied)
        for key in ('goal', 'task', 'criteria', 'files', 'refs', 'work_feedback'):
            self.assertEqual(result[key], supplied[key])
        self.assertEqual(result['feedback'][-1], supplied['feedback'][-1])
        self.assertEqual(result['feedback'][1], supplied['feedback'][1])
        self.assertEqual(result['feedback'][0]['failure']['read'], '/observations/older/result')
        self.assertIn('UNREAD', result['feedback'][0]['failure']['delivery'])
        self.assertEqual(supplied, before)

    def test_single_failure_is_never_indexed_and_projection_is_idempotent(self):
        supplied = self.payload(); supplied['feedback'] = supplied['feedback'][-1:]
        self.assertEqual(worker.literal_saas_failure_history_packet(supplied), supplied)
        result = worker.literal_saas_failure_history_packet(self.payload())
        self.assertEqual(worker.literal_saas_failure_history_packet(result), result)

    def test_unaddressed_history_cannot_be_hidden_behind_a_guessed_reference(self):
        supplied = self.payload(); supplied['feedback'][0].pop('read')
        self.assertEqual(worker.literal_saas_failure_history_packet(supplied)['feedback'][0], supplied['feedback'][0])


if __name__ == '__main__':
    unittest.main()
