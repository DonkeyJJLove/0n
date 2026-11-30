"""Captured I46 incremental API repair, without model review or proof waiver."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from lion_studio import problem_work_review as review
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import ConflictError


class IncrementalReviewTests(unittest.TestCase):
    def actual(self):
        return json.loads((Path(__file__).with_name('fixtures')/'problem_incremental_review_i46.json').read_text(encoding='utf-8'))

    def case(self,*,no_changes=False):
        x=self.actual();state=deepcopy(x['state'])
        if no_changes:
            attempt=next(r for r in x['worker_observations'] if r['result'].get('status')=='NO_CHANGES_PROPOSED')
        else:attempt=next(r for r in x['worker_observations'] if r['result'].get('changed_paths')==['api.py'])
        call=next(c for c in x['work_review_calls'] if c['work_review_binding']['worker_observation_ref']==attempt['id'])
        work=next(w for w in state['goal_agenda']['obligations'] if w['id']==call['work_review_binding']['work_id'])
        captured=next(c['worker_binding'] for c in x['worker_calls'] if c['id'] in attempt['ancestry'])
        return x,state,work,attempt,call,captured

    def test_actual_partial_repair_has_incremental_paths_and_complete_cumulative_work_candidate(self):
        _,state,work,attempt,call,captured=self.case();before=deepcopy(state)
        old=prompt_data(call['prompt'])
        self.assertEqual(old['worker_delivery']['changed_paths'],['api.py'])
        self.assertEqual(set(old['candidate_state']['retained_changed_paths']),{'api.py','consumer.py'})
        self.assertIn('not reported',call['last_observation']['answer'])
        new=review.packet(state,work,attempt,captured)
        self.assertNotIn('changed_paths',new['worker_delivery'])
        self.assertEqual(new['worker_delivery']['patch_delta_paths'],['api.py'])
        self.assertEqual(new['candidate_state']['retained_work_paths_outside_patch'],['consumer.py'])
        self.assertEqual(new['candidate_state']['retained_changed_paths'],old['candidate_state']['retained_changed_paths'])
        self.assertEqual({r['path']:r['content'] for r in new['current_candidate_sources']},
            {r['path']:r['content'] for r in state['artifacts']['implementation']['value']['changes']})
        self.assertEqual(attempt['result']['changed_paths'],['api.py']);self.assertEqual(state,before)
        for key in ('goal','frozen_criteria','operator_context','work','proposal_edits','selected_inputs','selected_source'):
            self.assertEqual(new[key],old[key])

    def test_actual_no_change_patch_keeps_both_retained_files_without_fabricating_a_manifest(self):
        _,state,work,attempt,_,captured=self.case(no_changes=True);before=deepcopy(state)
        value=review.packet(state,work,attempt,captured)
        self.assertEqual(value['worker_delivery']['status'],'NO_CHANGES_PROPOSED')
        self.assertEqual(value['worker_delivery']['patch_delta_paths'],[])
        self.assertEqual(set(value['candidate_state']['retained_work_paths_outside_patch']),{'api.py','consumer.py'})
        self.assertEqual(len(value['current_candidate_sources']),2)
        self.assertNotIn('changed_paths',attempt['result']);self.assertEqual(state,before)
        self.assertIn('not a delivery mismatch',review.INSTRUCTION)
        self.assertIn('Do not demand fabricated edits',review.INSTRUCTION)

    def test_projection_preserves_every_failed_opinion_and_does_not_grant_approval(self):
        _,state,work,attempt,_,captured=self.case();before=deepcopy(state)
        failed=[r for r in state['source_workflow']['work_assessments'].values() if not r['approved_for_work_candidate']]
        self.assertGreaterEqual(len(failed),2)
        value=review.packet(state,work,attempt,captured)
        self.assertEqual(state,before);self.assertNotIn('approved_for_work_candidate',value)
        self.assertEqual(value['candidate_state']['publication'],'NOT_APPLIED')
        self.assertEqual(value['candidate_state']['behavior_verification'],'SEPARATE_REQUIRED_GATE')

    def test_later_attempt_prevents_reusing_an_old_partial_patch_review_binding(self):
        x,state,work,attempt,call,captured=self.case();state['observations']=deepcopy(x['worker_observations'])
        before=deepcopy(state)
        with self.assertRaisesRegex(ConflictError,'PROBLEM_WORK_REVIEW_INPUT_CHANGED'):
            review.retain(state,call['work_review_binding'],{'verdict':'APPROVE','summary':'Controlled stale proposal',
                'findings':[],'blocking_issues':[],'unverified':[]},call_id='controlled-stale',provider='CONTROLLED')
        self.assertEqual(state,before)

    def test_initial_real_unreachable_return_is_still_visible_to_scoped_review(self):
        x=self.actual();state=deepcopy(x['state'])
        initial=next(r for r in x['worker_observations'] if r['result'].get('changed_paths')==['api.py','consumer.py'])
        call=next(c for c in x['work_review_calls'] if c['work_review_binding']['worker_observation_ref']==initial['id'])
        old=prompt_data(call['prompt']);bound=call['work_review_binding']
        work=next(w for w in state['goal_agenda']['obligations'] if w['id']==bound['work_id'])
        attempt=next(r for r in x['worker_observations'] if r['id']==bound['worker_observation_ref'])
        captured=next(c['worker_binding'] for c in x['worker_calls'] if c['id'] in attempt['ancestry'])
        state['artifacts']['implementation']['value']['changes']=[{'path':r['path'],'content':r['content']} for r in old['current_candidate_sources']]
        new=review.packet(state,work,attempt,captured)
        self.assertIn('return value * 2',next(r['content'] for r in new['current_candidate_sources'] if r['path']=='api.py'))
        self.assertEqual(set(new['worker_delivery']['patch_delta_paths']),{'api.py','consumer.py'})
        self.assertEqual(new['candidate_state']['retained_work_paths_outside_patch'],[])
        self.assertIn('Do reject missing behavior promised by THIS work',review.SYSTEM)


if __name__=='__main__':unittest.main()
