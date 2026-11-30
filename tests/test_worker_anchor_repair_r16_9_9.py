"""Versioned, bounded model correction; exact anchors remain mandatory."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_worker import intent_digest
from lion_studio.development_worker_frames import (WorkerOutputError, contract, generate, restore)
from lion_studio.store import canonical, digest
import test_worker_frames_r16_9_8 as frames_fixture

result = frames_fixture.result


class AnchorProposalRepairTests(unittest.TestCase):
    generate = frames_fixture.WorkerFramesTests.generate
    checkpoint = frames_fixture.WorkerFramesTests.checkpoint
    calls = frames_fixture.WorkerFramesTests.calls
    change = frames_fixture.WorkerFramesTests.change

    def setUp(self):
        frames_fixture.WorkerFramesTests.setUp(self)
        self.child['worker_output_contract'] = contract(proposal_repair=True)
        self.run['worker_output_contract'] = contract(proposal_repair=True)
        self.owner.run = deepcopy(self.run)

    def source(self, text, path='module.py'):
        self.files = {path: text}
        self.child['source_pins'] = [{'path': path, 'sha256': sha256(text.encode()).hexdigest(),
                                     'readonly': False}]
        self.order.update(source_refs=[path], intent_digest=intent_digest(self.child))
        self.run['tasks']['t1']['spec']['order'] = deepcopy(self.order)
        self.owner.run = deepcopy(self.run)

    def test_missing_anchor_receives_one_exact_feedback_attempt_without_changing_source_or_program(self):
        original_program = deepcopy(self.run['program'])
        self.owner.replies = [self.change('invented = 1\n', 'invented = 2\n'),
                              self.change('a = 1\n', 'a = 2\n')]
        proposed = self.generate()
        checkpoint = self.checkpoint()
        self.assertEqual(len(self.calls()), 2)
        self.assertEqual(len(checkpoint['frames']), 1)
        first, second = checkpoint['attempts']
        self.assertEqual(first['state'], 'KNOWN_REJECTED')
        self.assertEqual(first['failure']['anchor']['status'], 'NOT_FOUND')
        self.assertEqual(first['failure']['rejected_proposal']['model_output']['changes'][0]['old_text'],
                         'invented = 1\n')
        self.assertNotEqual(first['identity']['invocation_id'], second['identity']['invocation_id'])
        self.assertEqual(first['draft_digest'], second['draft_digest'])
        second_data = prompt_data(self.calls()[1]['message'])
        self.assertIn('proposal_feedback', second_data['worker_frame'])
        self.assertEqual(second_data['files'][0]['content'], 'a = 1\n')
        self.assertEqual(proposed['changes'][0]['content'], 'a = 2\n')
        self.assertEqual(self.files, {'module.py': 'a = 1\n'})
        self.assertEqual(self.run['program'], original_program)
        self.assertEqual(checkpoint['seed']['contract_digest'], digest(contract(proposal_repair=True)))

    def test_actual_parsed_native_proposal_is_rejected_before_exact_model_correction(self):
        fixture = json.loads((Path(__file__).parent / 'fixtures' /
            'worker_anchor_rejected_r16_9_9.json').read_text(encoding='utf-8'))
        source = fixture['source']['content']
        self.assertEqual(len(source.encode()), 692)
        self.assertEqual(sha256(source.encode()).hexdigest(), fixture['source']['sha256'])
        self.source(source, fixture['source']['path'])
        captured = deepcopy(fixture['model_output'])
        exact_old = '    except SystemExit as e:\n        outcome = "FAILED"\n        raise\n'
        exact_new = '    except SystemExit as e:\n        outcome = "SUCCESS" if e.code in (None, 0) else "FAILED"\n        raise\n'
        self.assertNotIn(captured['changes'][0]['old_text'], source)
        self.assertEqual(source.count(exact_old), 1)
        self.owner.replies = [lambda args: result(args, captured), self.change(exact_old, exact_new)]
        proposed = self.generate()
        first = self.checkpoint()['attempts'][0]
        self.assertEqual(first['failure']['anchor']['status'], fixture['expected_anchor_status'])
        self.assertEqual(first['failure']['rejected_proposal']['model_output'], captured)
        data = prompt_data(self.calls()[1]['message'])
        feedback_data = data['worker_frame']['proposal_feedback']
        feedback = json.dumps(feedback_data, ensure_ascii=False)
        self.assertIn('NOT_FOUND', feedback)
        self.assertIn('Copy a unique literal old_text from current DATA.files content', feedback_data['instruction'])
        self.assertIn('preserving indentation, quotes and line endings', feedback_data['instruction'])
        self.assertEqual(data['files'][0]['content'], source)
        self.assertEqual(proposed['changes'][0]['content'], source.replace(exact_old, exact_new))
        self.assertEqual(len(self.calls()), 2)

    def test_ambiguous_anchor_requires_new_exact_model_proposal_not_app_substitution(self):
        self.source('a = 1\nb = 2\na = 1\n')
        self.owner.replies = [self.change('a = 1\n', 'a = 9\n'), self.change('b = 2\n', 'b = 3\n')]
        proposed = self.generate()
        self.assertEqual(self.checkpoint()['attempts'][0]['failure']['anchor']['status'], 'AMBIGUOUS')
        self.assertEqual(proposed['changes'][0]['content'], 'a = 1\nb = 3\na = 1\n')
        self.assertEqual(proposed['changes'][0]['content'].count('a = 1\n'), 2)
        self.assertEqual(prompt_data(self.calls()[1]['message'])['files'][0]['content'], self.files['module.py'])

    def test_two_known_anchor_failures_exhaust_exact_budget_and_do_not_replay_on_reentry(self):
        self.owner.replies = [self.change('absent-one', 'replacement-one'),
                              self.change('absent-two', 'replacement-two')]
        with self.assertRaises(WorkerOutputError) as caught:
            self.generate()
        self.assertEqual(caught.exception.detail['classification'], 'KNOWN_REJECTED')
        before = self.checkpoint()
        self.assertEqual(before['state'], 'REJECTED')
        self.assertEqual(len(before['attempts']), 2)
        self.assertFalse(before['frames'])
        with self.assertRaises(WorkerOutputError) as reentry:
            self.generate()
        self.assertEqual(reentry.exception.detail['classification'], 'KNOWN_REJECTED')
        self.assertEqual(self.checkpoint(), before)
        self.assertEqual(len(self.calls()), 2)

    def test_unknown_first_attempt_permits_only_exact_readback(self):
        self.owner.replies = [None]
        with self.assertRaises(WorkerOutputError) as caught:
            self.generate()
        self.assertEqual(caught.exception.detail['classification'], 'OUTCOME_UNKNOWN')
        with self.assertRaises(WorkerOutputError):
            self.generate()
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual(len(self.calls('runtime.model.readback')), 1)
        identity = self.checkpoint()['active_attempt']['identity']
        self.assertEqual(self.calls('runtime.model.readback')[0], identity)

    def test_unknown_second_attempt_never_spends_a_third_inference(self):
        self.owner.replies = [self.change('absent', 'replacement'), None]
        with self.assertRaises(WorkerOutputError) as caught:
            self.generate()
        self.assertEqual(caught.exception.detail['classification'], 'OUTCOME_UNKNOWN')
        with self.assertRaises(WorkerOutputError):
            self.generate()
        self.assertEqual(len(self.calls()), 2)
        self.assertEqual(len(self.calls('runtime.model.readback')), 1)
        self.assertEqual(self.calls('runtime.model.readback')[0], self.checkpoint()['active_attempt']['identity'])

    def test_known_anchor_failure_cannot_extend_shared_task_deadline(self):
        clock = [100.2]
        self.child['worker_seconds'] = 10
        self.run['deadline_unix'] = 1000
        self.run['tasks']['t1']['admitted_unix'] = 100
        self.owner.run = deepcopy(self.run)

        def late(args):
            clock[0] = 110.1
            return result(args, {'changes': [{'source_index': 0, 'old_text': 'absent',
                                              'new_text': 'replacement'}]})

        self.owner.replies = [late]
        with patch('lion_studio.development_worker_frames.time.time', side_effect=lambda: clock[0]):
            with self.assertRaisesRegex(WorkerOutputError, 'TIME_BUDGET'):
                self.generate()
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual(self.checkpoint()['seed']['task_deadline_unix'], 110)

    def test_rejected_proposal_feedback_is_immutable_when_completed_frames_are_restored(self):
        self.owner.replies = [self.change('absent', 'replacement'), self.change('a = 1\n', 'a = 2\n')]
        proposed = self.generate()
        self.assertEqual(restore(self.fleet, self.run, 't1', self.files, self.child, self.order), proposed)
        cp = self.owner.run['tasks']['t1']['worker_output']
        cp['attempts'][0]['failure']['rejected_proposal']['model_output']['changes'][0]['old_text'] = 'different-guess'
        with self.assertRaises(WorkerOutputError):
            restore(self.fleet, self.run, 't1', self.files, self.child, self.order)
        self.assertEqual(len(self.calls()), 2)

    def test_missing_feedback_before_second_admission_cannot_become_blind_retry(self):
        self.owner.replies = [self.change('absent', 'replacement')]
        current = self.owner._current

        def hold_after_known_rejection(run):
            checkpoint = run['tasks']['t1'].get('worker_output') or {}
            if checkpoint.get('state') == 'REPAIR_READY':
                raise ValueError('CONTROLLED_HOLD_BEFORE_SECOND_ADMISSION')
            return current(run)

        with patch.object(self.owner, '_current', side_effect=hold_after_known_rejection):
            with self.assertRaisesRegex(ValueError, 'CONTROLLED_HOLD'):
                self.generate()
        checkpoint = self.owner.run['tasks']['t1']['worker_output']
        self.assertEqual(len(checkpoint['attempts']), 1)
        checkpoint['attempts'][0]['failure'].pop('proposal_feedback')
        checkpoint['active_attempt'] = deepcopy(checkpoint['attempts'][0])
        with self.assertRaisesRegex(WorkerOutputError, 'REJECTED_PROPOSAL_CHANGED'):
            self.generate()
        self.assertEqual(len(self.calls()), 1)

    def test_rejected_final_text_hash_is_rechecked_before_readonly_restore(self):
        self.owner.replies = [self.change('absent', 'replacement'), self.change('a = 1\n', 'a = 2\n')]
        self.generate()
        failure = self.owner.run['tasks']['t1']['worker_output']['attempts'][0]['failure']
        failure['rejected_final_text'] += ' '
        with self.assertRaisesRegex(WorkerOutputError, 'REJECTED_PROPOSAL_CHANGED'):
            restore(self.fleet, self.run, 't1', self.files, self.child, self.order)
        self.assertEqual(len(self.calls()), 2)

    def test_first_rejected_output_can_exhaust_byte_budget_before_second_dispatch(self):
        wrong = {'changes': [{'source_index': 0, 'old_text': 'absent', 'new_text': 'replacement'}],
                 'more': False}
        exact_bytes = len(json.dumps(wrong, ensure_ascii=False).encode())
        self.run['budget']['max_output_bytes'] = exact_bytes
        self.owner.run = deepcopy(self.run)
        self.owner.replies = [lambda args: result(args, wrong)]
        with self.assertRaises(WorkerOutputError) as caught:
            self.generate()
        self.assertEqual(caught.exception.detail['classification'], 'CAPACITY')
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual(self.checkpoint()['total_final_bytes'], exact_bytes)
        self.assertFalse(self.checkpoint()['frames'])
        self.assertEqual(self.files, {'module.py': 'a = 1\n'})

    def test_unbounded_wrong_anchor_is_omitted_from_feedback_without_truncating_source(self):
        wrong = 'invented-' * 200
        self.owner.replies = [self.change(wrong, 'replacement'), self.change('a = 1\n', 'a = 2\n')]
        proposed = self.generate()
        data = prompt_data(self.calls()[1]['message'])
        feedback = json.dumps(data['worker_frame']['proposal_feedback'], ensure_ascii=False)
        self.assertNotIn(wrong, feedback)
        self.assertNotIn(wrong[:900], feedback)
        self.assertEqual(data['files'][0]['content'], 'a = 1\n')
        self.assertEqual(self.checkpoint()['attempts'][0]['failure']['rejected_proposal']['model_output']['changes'][0]['old_text'], wrong)
        self.assertEqual(proposed['changes'][0]['content'], 'a = 2\n')

    def test_escaped_anchor_feedback_uses_encoded_cost_and_retains_full_rejected_evidence(self):
        wrong = '\\' * 80
        self.assertLess(len(wrong), 100)
        self.assertGreater(len(canonical(wrong)), 100)
        self.owner.replies = [self.change(wrong, 'replacement'), self.change('a = 1\n', 'a = 2\n')]
        proposed = self.generate()
        data = prompt_data(self.calls()[1]['message'])
        feedback = data['worker_frame']['proposal_feedback']
        self.assertNotIn('old_text', feedback)
        self.assertTrue(feedback['old_text_omitted'])
        self.assertEqual(feedback['old_text_characters'], len(wrong))
        self.assertEqual(feedback['old_text_sha256'], sha256(wrong.encode()).hexdigest())
        self.assertEqual(data['files'][0]['content'], 'a = 1\n')
        rejected = self.checkpoint()['attempts'][0]['failure']
        self.assertEqual(rejected['rejected_proposal']['model_output']['changes'][0]['old_text'], wrong)
        self.assertEqual(json.loads(rejected['rejected_final_text'])['changes'][0]['old_text'], wrong)
        self.assertEqual(proposed['changes'][0]['content'], 'a = 2\n')
        self.assertEqual(len(self.calls()), 2)

    def test_semantic_syntax_failure_and_legacy_anchor_failure_remain_terminal(self):
        self.owner.replies = [self.change('a = 1\n', 'a =\n')]
        with self.assertRaises(WorkerOutputError) as syntax:
            self.generate()
        self.assertFalse(syntax.exception.detail['repairable'])
        self.assertEqual(len(self.calls()), 1)
        frames_fixture.WorkerFramesTests.setUp(self)
        self.owner.replies = [self.change('absent', 'replacement')]
        with self.assertRaises(WorkerOutputError) as legacy:
            self.generate()
        self.assertFalse(legacy.exception.detail['repairable'])
        self.assertEqual(len(self.calls()), 1)

    def test_accepted_anchor_correction_survives_archived_revision_checks_review_and_apply(self):
        import test_revision_handoff_execution_r16_9_9 as chain
        fixture = chain.CapturedRevisionHandoffTests(
            methodName='test_captured_absolute_range_survives_review_repair_and_nine_case_acceptance')
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        prepared, captured, bad, expected_plan = fixture.configure_captured_revision(
            'anchor-feedback-archive-1699')
        original_hook = fixture.model_response_hook
        initial_rejections = []
        rejected_patch = {'changes': [{'source_index': 0, 'old_text': 'invented_initial_anchor = 1\n',
                                      'new_text': 'invented_initial_anchor = 2\n'}], 'more': False}

        def reject_first_anchor(response, body):
            data = prompt_data(body['messages'][-1]['content'])
            if 'files' in data and not initial_rejections:
                initial_rejections.append(deepcopy(data))
                response['choices'][0]['message']['content'] = json.dumps(rejected_patch)
            else:
                original_hook(response, body)

        fixture.model_response_hook = reject_first_anchor
        ready = fixture.accept_captured_outline(prepared)
        completed = fixture.continue_to_stop(ready)
        self.assertEqual(completed['state'], 'CHANGES_APPLIED', completed.get('reason'))
        self.assertEqual(completed['result'], expected_plan)
        self.assertEqual(completed['task_source_requirements'], captured['task_source_requirements'])
        self.assertEqual(len(initial_rejections), 1)
        self.assertEqual(len(fixture.http_model_calls), 4)  # outline + two first-round attempts + revision
        self.assertEqual(len(fixture.saas_plan_inputs), 1)
        self.assertEqual(len(fixture.review_inputs), 2)
        archived = completed['candidate_history'][0]
        checkpoint = archived['tasks']['t1']['worker_output']
        self.assertEqual(len(checkpoint['attempts']), 2)
        self.assertEqual([attempt['state'] for attempt in checkpoint['attempts']],
                         ['KNOWN_REJECTED', 'COMPLETED'])
        self.assertEqual(checkpoint['attempts'][0]['failure']['rejected_proposal']['model_output'],
                         rejected_patch)
        self.assertEqual(len(checkpoint['frames']), 1)
        self.assertEqual(checkpoint['frames'][0]['attempt']['ordinal'], 2)
        self.assertEqual(archived['candidate_changes'][0]['content'], bad)
        self.assertEqual(archived['behavior_verification']['status'], 'FAIL')
        self.assertEqual(sum(case['status'] == 'FAIL' for case in archived['behavior_verification']['cases']), 2)
        self.assertEqual(archived['saas_review']['verdict'], 'REJECT')
        self.assertEqual(completed['revision_source_context']['task_proofs']['t1']['checkpoint_digest'],
                         digest(checkpoint))
        self.assertEqual(completed['behavior_verification']['status'], 'PASS')
        self.assertEqual(len(completed['behavior_verification']['cases']), 9)
        self.assertTrue(all(case['status'] == 'PASS' for case in completed['behavior_verification']['cases']))
        self.assertEqual(completed['completion_evidence']['source_change'], 'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual((fixture.root / 'run_studio.py').read_bytes(), fixture.after.encode())


if __name__ == '__main__':
    unittest.main()
