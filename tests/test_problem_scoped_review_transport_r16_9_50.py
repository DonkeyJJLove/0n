"""Actual I50 scope packets: fit, direct opinions and fresh negative reviews."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from lion_studio import problem_work_review as review,problem_generation as gen,problem_agenda as agenda
from lion_studio import problem_semantics
from lion_studio.problem_solving import ProblemSolving,saas_preflight
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.communication_contracts import pointer
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as loop


class ScopedReviewTransportTests(unittest.TestCase):
    def private(self):
        x=json.loads((Path(__file__).with_name('fixtures')/'problem_scoped_review_i50.json').read_text(encoding='utf-8'))
        actual=deepcopy(x['state']);h=loop.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        old=json.loads((Path(__file__).with_name('fixtures')/'problem_baseline_prerequisite_i47.json').read_text(encoding='utf-8'))
        for path,text in old['original_sources'].items():(h.root/path).write_bytes(text.encode())
        subject=deepcopy(actual['context']['subject']);subject['sources']=deepcopy(actual['context']['source_index'])
        h.owner.model=SimpleNamespace(fresh_subject=lambda ref,context:deepcopy(subject))
        service=ProblemSolving(h.owner,models=loop.Models([]),background=False)
        state=service.prepare({'id':actual['id'],'description':actual['goal'],'ref':actual['context']['selection'],
            'context':actual['context']['operator_context'],'criteria':actual['criteria'],'acceptance_policy':agenda.POLICY,
            'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'coordinator':'LOCAL','review_provider':'SAAS','publish_sources':True,
            'budget':{'max_steps':24,'max_model_calls':64}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        for key in ('source_pins','goal_agenda','artifacts','source_workflow','observations','model_plan_reviews','candidate_source_bases'):
            state[key]=deepcopy(actual[key])
        state['semantic_cloud']=problem_semantics.build(state)
        return h,service,state,x

    def test_actual_oversized_work_review_stays_on_saas_with_every_literal_input(self):
        h,service,state,x=self.private();data=deepcopy(x['review_packets'][0]['data']);data['goal']=state['goal']
        before=deepcopy(data);call=service._new_call(state,purpose='REVIEW',provider='SAAS',role='Recenzent pracy',
            instruction=review.INSTRUCTION,data=data,max_tokens=2048)
        self.assertNotIn('admission_failure',call);self.assertEqual(call['provider'],'SAAS')
        self.assertLessEqual(saas_preflight(state,call)['characters'],7000)
        self.assertEqual(prompt_data(call['prompt']),before);self.assertEqual(data,before)
        self.assertEqual(service.models.calls,[]);self.assertEqual(state['source_effect'],'NONE')
        self.assertFalse(state.get('input_routing'));self.assertNotIn('last_review',state)
        self.assertEqual(state['budget']['max_steps'],24);self.assertEqual(state['budget']['max_model_calls'],64)

    def test_actual_direction_read_targets_the_opinion_without_paging_through_bindings(self):
        _,_,state,x=self.private();data=gen.packet(state,{},'SAAS',gen.focus(state));data['goal']=state['goal']
        data['latest_tool_result']={'capability':'source.read','result':{'content':'Exact selected source input'}}
        before=deepcopy(state);value=gen.direction_packet(state,data)
        reference=value['work_focus']['work_assessment']['read'];self.assertTrue(reference.endswith('/value'))
        actual=pointer({'problem':{'source_workspace':state['source_workflow']}},reference)
        self.assertEqual(actual['verdict'],'REJECT');self.assertTrue(actual['blocking_issues'])
        self.assertIn('consumer.py',actual['blocking_issues'][0])
        self.assertEqual(value['latest_tool_result'],data['latest_tool_result']);self.assertEqual(state,before)
        self.assertEqual(value['work_focus']['work_assessment']['delivery'],'UNREAD_PREVIOUS_WORK_OPINION')
        data['latest_tool_result']={'capability':'context.read','result':{'status':'OBSERVED',
            'root_ref':reference,'value':deepcopy(actual)}}
        delivered=gen.direction_packet(state,data)
        self.assertEqual(delivered['latest_tool_result'],data['latest_tool_result'])
        self.assertIn('OPINION_LITERAL_IN_SELECTED_INPUT',delivered['work_focus']['work_assessment']['delivery'])
        self.assertIn('NOT_EVIDENCE',delivered['work_focus']['work_assessment']['delivery'])
        self.assertNotIn('value',delivered['work_focus']['work_assessment'])
        self.assertEqual(state,before)

    def test_peer_code_and_all_edits_remain_literal_in_smaller_owner_bound_packet(self):
        _,service,state,x=self.private();work=state['goal_agenda']['obligations'][0];attempt=gen.attempt(state,work)
        state['artifacts']['implementation']['value']['changes'].append({'path':'consumer.py','content':'Read-only peer.\n'*12})
        state['semantic_cloud']=problem_semantics.build(state)
        data=review.packet(state,work,attempt,{'files':x['review_packets'][1]['data']['selected_source']})
        before=deepcopy(data);value=review.compact_packet(state,data)
        self.assertEqual(value['proposal_edits'],data['proposal_edits']);self.assertEqual(value['selected_source'],data['selected_source'])
        for field in ('current_candidate_sources','related_candidate_sources'):
            self.assertEqual([row['content'] for row in value[field]],[row['content'] for row in data[field]])
        self.assertEqual([r['edits'] for r in value['current_candidate_edits']],[r['edits'] for r in data['current_candidate_edits']])
        self.assertEqual(value['goal'],state['goal']);self.assertEqual(value['operator_context'],data['operator_context'])
        self.assertIn('metadata_reads',value);self.assertEqual(data,before)
        call=service._new_call(state,purpose='REVIEW',provider='SAAS',role='Recenzent zakresu pracy',
            instruction=review.INSTRUCTION,data=value,max_tokens=1536)
        self.assertNotIn('admission_failure',call);self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertEqual(service.models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_same_candidate_negative_remains_blocking_without_automatic_retry(self):
        _,_,state,_=self.private();work=state['goal_agenda']['obligations'][0];attempt=gen.attempt(state,work)
        opinion=review.assessment(state,work,attempt);self.assertEqual(opinion['value']['verdict'],'REJECT')
        self.assertIsNone(review.pending(state));self.assertFalse(agenda.closure(state)['ready'])

    def test_intermediate_review_uses_the_current_admitted_reasoning_location(self):
        _,service,state,x=self.private();work=state['goal_agenda']['obligations'][0];attempt=deepcopy(gen.attempt(state,work))
        state['reasoning_provider']='SAAS';self.assertEqual(state['coordinator'],'LOCAL')
        attempt['ancestry']=['controlled-worker'];state['calls'].append({'id':'controlled-worker','purpose':'SOURCE_WORKER',
            'worker_binding':{'files':deepcopy(x['review_packets'][0]['data']['selected_source'])}})
        with patch.object(review,'pending',return_value=(work,attempt)),patch.object(service,'_new_call',return_value={'id':'prepared-review'}) as captured:
            call=service._work_review_call(state)
        self.assertEqual(captured.call_args.kwargs['provider'],'SAAS')
        self.assertTrue(captured.call_args.kwargs['allow_input_handoff'])
        self.assertIn('work_review_binding',call);self.assertEqual(service.models.calls,[])
        self.assertEqual(state['source_effect'],'NONE');self.assertNotIn('last_review',state)
        failure={'status':'INPUT_BUDGET','provider':'LOCAL','actual_characters':30001,'limit':30000}
        with patch.object(review,'pending',return_value=(work,attempt)),patch.object(service,'_new_call',return_value={'admission_failure':failure}):
            self.assertIsNone(service._work_review_call(state))
        retained=state['source_workflow']['work_assessments'][attempt['id']]
        self.assertEqual(retained['provider'],'LOCAL');self.assertEqual(retained['failure'],failure)
        self.assertNotIn('value',retained);self.assertEqual(service.models.calls,[])

    def test_sibling_change_requires_fresh_bound_review_and_does_not_approve_or_erase_history(self):
        _,_,state,_=self.private();work=state['goal_agenda']['obligations'][0];attempt=gen.attempt(state,work)
        old=deepcopy(state['source_workflow']['work_assessments']);observations=deepcopy(state['observations'])
        state['artifacts']['implementation']['value']['changes'].append({'path':'consumer.py','content':'VALUE = 1\n'})
        self.assertIsNone(review.assessment(state,work,attempt));self.assertEqual(review.pending(state),(work,attempt))
        self.assertEqual(state['source_workflow']['work_assessments'],old);self.assertEqual(state['observations'],observations)
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')
        bound=review.binding(state,work,attempt);value={'verdict':'REJECT','summary':'Controlled new critique',
            'findings':[],'blocking_issues':['A real defect still blocks this work.'],'unverified':[]}
        review.retain(state,bound,value,call_id='controlled-new-candidate-review',provider='SAAS')
        self.assertEqual(review.assessment(state,work,attempt)['value'],value)
        self.assertIsNone(review.pending(state));self.assertFalse(agenda.closure(state)['ready'])

    def test_scope_approval_remains_a_scoped_opinion_after_unrelated_sibling_change(self):
        _,_,state,_=self.private();work=state['goal_agenda']['obligations'][0];attempt=gen.attempt(state,work)
        value={'verdict':'APPROVE','summary':'Controlled work-only opinion','findings':[],'blocking_issues':[],'unverified':[]}
        old=review.retain(state,review.binding(state,work,attempt),value,call_id='controlled-scope-opinion',provider='SAAS')
        state['artifacts']['implementation']['value']['changes'].append({'path':'consumer.py','content':'VALUE = 1\n'})
        self.assertEqual(review.assessment(state,work,attempt),old)
        self.assertFalse(agenda.closure(state)['ready']);self.assertNotIn('last_review',state)
        self.assertEqual(state['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
