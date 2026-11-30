"""I72 real SaaS-to-LOCAL review routing must retain the larger allowance."""
from copy import deepcopy
import unittest
from unittest.mock import Mock

from lion_studio import problem_generation as gen,problem_work_review as review
from lion_studio import problem_kernel as kernel,problem_agenda as agenda
from lion_studio.problem_solving import ProblemSolving
from lion_studio.cognitive_prompt import prompt_data
import test_problem_work_review_r16_9_50 as reviews
import test_problem_worker_context_scope_r16_9_50 as workers
import test_problem_generation_r16_9_50 as frontiers


class ReviewRoutingBudgetTests(unittest.TestCase):
    def review_fixture(self):
        h=reviews.WorkReviewTests('runTest');self.addCleanup(h.doCleanups)
        return h,h.fixture()

    def test_saas_request_reserves_the_same_allowance_for_admitted_local_review(self):
        _,(state,work,attempt,_)=self.review_fixture()
        state['coordinator']='LOCAL';state['reasoning_provider']='SAAS'
        attempt['ancestry']=['owned-worker']
        state['calls']=[{'id':'owned-worker','purpose':'SOURCE_WORKER','provider':'LOCAL',
            'status':'COMPLETED','worker_binding':{'files':[]}}]
        service=object.__new__(ProblemSolving)
        service._new_call=Mock(return_value={'id':'admitted-local-review','provider':'LOCAL'})
        before=deepcopy(state);call=service._work_review_call(state)
        args=service._new_call.call_args.kwargs
        self.assertEqual(args['provider'],'SAAS');self.assertTrue(args['allow_input_handoff'])
        self.assertEqual(args['max_tokens'],3072)
        self.assertEqual(call['provider'],'LOCAL');self.assertIn('work_review_binding',call)
        self.assertEqual(state,before)

    def test_real_zero_send_size_handoff_retains_literal_input_and_finite_output_budget(self):
        h=workers.WorkerContextScopeTests('runTest');self.addCleanup(h.doCleanups)
        _,service,models,state=h.service()
        literal='/* complete current source */\n'+'const value = 1;\n'*600
        before=deepcopy(state);service._event=Mock()
        call=service._new_call(state,purpose='REVIEW',provider='SAAS',role='Recenzent zakresu pracy',
            instruction=review.INSTRUCTION,data={'goal':state['goal'],'selected_current_source':literal},
            max_tokens=3072,allow_input_handoff=True)
        self.assertEqual(call['provider'],'LOCAL');self.assertEqual(call['max_tokens'],3072)
        self.assertNotIn('admission_failure',call)
        self.assertEqual(prompt_data(call['prompt'])['selected_current_source'],literal)
        self.assertEqual(state['input_routing'][-1]['external_send_count'],0)
        self.assertEqual(state['input_routing'][-1]['from'],'SAAS')
        self.assertEqual(state['source_effect'],before['source_effect'])
        self.assertEqual(state['budget'],before['budget']);self.assertEqual(models.calls,[])

    def test_negative_work_has_reviewed_plan_correction_port_without_clearing_criticism(self):
        h,(state,work,attempt,_)=self.review_fixture()
        review.retain(state,review.binding(state,work,attempt),h.opinion('REJECT'),
            call_id='separate-negative-review',provider='LOCAL')
        selected=gen.focus(state);self.assertEqual(selected['status'],'NEEDS_REPAIR')
        self.assertFalse(state['source_workflow'].get('input_needs'))
        before=deepcopy(state)
        for provider,level in (('LOCAL',0),('SAAS',0),('SAAS',8)):
            packet=gen.packet(state,{},provider,selected,level)
            self.assertIn('goal.revise',packet['allowed_action_ids'])
            self.assertIn('fresh plan review',packet['interfaces']['goal.revise']['obligations*'])
            self.assertEqual(packet['goal'],state['goal'])
        self.assertEqual(state,before);self.assertFalse(agenda.closure(state)['ready'])

    def test_missing_behavior_evidence_exposes_correction_contract_without_claiming_proof(self):
        h=frontiers.GenerationFrontierTests('runTest');self.addCleanup(h.doCleanups)
        _,state,_=h.state();op=h.operation(state,'b')
        kernel.observe(state,op,{'status':'PROPOSED','needs':[]},observer='deterministic:worker_patch_binding')
        frontiers.approved_work_opinions(state)
        selected=gen.focus(state);self.assertEqual(selected['mode'],'EVIDENCE_REPAIR')
        before=deepcopy(state);packet=gen.packet(state,{},'SAAS',selected)
        self.assertIn('goal.revise',packet['interfaces'])
        self.assertIn('same IDs/goal',packet['interfaces']['goal.revise']['obligations*'])
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state,before)


if __name__=='__main__':unittest.main()
