"""Intermediate work opinion is separate from edits, evidence and completion."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch
from lion_studio import problem_work_review as review, problem_generation as gen
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_worker as worker, problem_review
from lion_studio.cognitive_prompt import cognitive_prompt
from lion_studio.store import ConflictError, digest
import test_problem_generation_r16_9_50 as fixtures


class WorkReviewTests(unittest.TestCase):
    def test_unplanned_program_can_start_its_first_real_owner_call_without_a_work_agenda(self):
        import test_problem_loop_r16_9_24 as loop
        h=loop.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        service=h.service([])
        class Waiting:
            def submit(self,run,call):return {'status':'IN_PROGRESS'}
            def read(self,run,call):return {'status':'IN_PROGRESS'}
        service.models=Waiting()
        run=service.prepare({'id':'new-unplanned-generation','description':'Create the requested result',
            'acceptance_policy':agenda.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'coordination_policy':gen.POLICY})['run']
        self.assertNotIn('goal_agenda',run);self.assertIsNone(gen.focus(run));self.assertIsNone(review.pending(run))
        service.start({'id':run['id'],'expected_digest':run['digest']})
        active=service.advance(run['id'])['run']
        self.assertEqual(len(active['calls']),1)
        self.assertEqual(active['calls'][0]['purpose'],'REASON');self.assertEqual(active['calls'][0]['status'],'IN_PROGRESS')
        self.assertEqual(active['source_effect'],'NONE');self.assertNotIn('work_review_binding',active['calls'][0])

    def fixture(self):
        helper=fixtures.GenerationFrontierTests('runTest');self.addCleanup(helper.doCleanups)
        fixture,state,tools=helper.state()
        state['source_workflow'].pop('work_assessments',None)
        work=state['goal_agenda']['obligations'][0]
        attempt=gen.attempt(state,work)
        return state,work,attempt,tools

    def opinion(self,verdict='APPROVE'):
        return {'verdict':verdict,'summary':'Controlled intermediate opinion.',
            'findings':[],'blocking_issues':[] if verdict=='APPROVE' else ['The actual event handler is not supplied.'],
            'unverified':[]}

    def test_one_valid_patch_still_needs_a_separate_work_candidate_assessment(self):
        state,work,attempt,_=self.fixture();before=deepcopy(state)
        row=next(r for r in agenda.view(state)['obligations'] if r['id']==work['id'])
        self.assertEqual(row['status'],'NEEDS_ASSESSMENT')
        self.assertEqual(review.pending(state),(work,attempt))
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state,before)

    def test_rejection_returns_the_exact_gap_to_coordinator_and_worker(self):
        state,work,attempt,tools=self.fixture()
        value=self.opinion('REJECT')
        review.retain(state,review.binding(state,work,attempt),value,call_id='separate-review',provider='SAAS')
        focused=gen.focus(state)
        self.assertEqual(focused['status'],'NEEDS_REPAIR')
        self.assertEqual(focused['work_assessment']['value']['blocking_issues'],value['blocking_issues'])
        self.assertIsNone(review.pending(state),'The same rejected input must not be auto-reviewed again.')
        operation={'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':work['id'],
            'task':'Implement the missing event handler','sources':[{'path':'a.py','selection':'CURRENT_FILE'}]}}
        binding=worker.capture(state,operation,tools.source)
        supplied=worker.task_data(state,operation,binding)
        self.assertEqual(supplied['work_feedback']['value']['blocking_issues'],value['blocking_issues'])
        self.assertNotIn('last_review',state);self.assertFalse(agenda.closure(state)['ready'])

    def test_approval_is_only_for_the_exact_work_attempt_not_a_sibling_or_full_goal(self):
        state,work,attempt,_=self.fixture()
        approved=review.retain(state,review.binding(state,work,attempt),self.opinion(),call_id='review',provider='SAAS')
        self.assertTrue(approved['approved_for_work_candidate'])
        rows={r['id']:r for r in agenda.view(state)['obligations']}
        self.assertEqual(rows['a']['status'],'PROPOSED')
        self.assertEqual(rows['b']['status'],'READY_TO_IMPLEMENT')
        self.assertFalse(agenda.closure(state)['ready']);self.assertNotIn('last_review',state)
        self.assertEqual(approved['epistemic_class'],'INFER');self.assertEqual(approved['authority_effect'],'NONE')

    def test_new_attempt_requires_its_own_assessment(self):
        state,work,attempt,_=self.fixture()
        review.retain(state,review.binding(state,work,attempt),self.opinion(),call_id='old-review',provider='SAAS')
        newer=kernel.observe(state,deepcopy(attempt['operation']),{'status':'PROPOSED','needs':[],
            'changed_paths':['a.py'],'proposal_edits':[{'path':'a.py','offset':0,'old_text':'1','new_text':'2'}]},
            observer='deterministic:worker_patch_binding',ancestry=['another-worker-call'])
        self.assertEqual(review.pending(state),(work,newer))
        self.assertIsNone(review.assessment(state,work,newer))

    def test_late_or_substituted_candidate_work_and_pins_cannot_receive_the_opinion(self):
        for mutation in ('candidate','work','pins','goal'):
            state,work,attempt,_=self.fixture();bound=review.binding(state,work,attempt)
            if mutation=='candidate':state['artifacts']['code']['value']['changes'][0]['content']='ALTERED\n'
            elif mutation=='work':work['description']='Different work'
            elif mutation=='pins':state['source_pins']['a.py']='f'*64
            else:state['goal']='Different operator goal'
            with self.subTest(mutation=mutation),self.assertRaises(ConflictError):
                review.retain(state,bound,self.opinion(),call_id='late',provider='SAAS')

    def test_unavailable_reviewer_is_not_a_fabricated_model_opinion(self):
        state,work,attempt,_=self.fixture()
        row=review.retain_failure(state,review.binding(state,work,attempt),{'status':'INPUT_BUDGET','actual_characters':8001},
            call_id='NO_MODEL_ADMISSION',provider='SAAS')
        self.assertNotIn('value',row);self.assertEqual(row['epistemic_class'],'OBS')
        self.assertFalse(row['approved_for_work_candidate']);self.assertIsNone(review.pending(state))
        self.assertEqual(gen.focus(state)['work_assessment']['failure']['status'],'INPUT_BUDGET')

    def test_packet_preserves_literal_goal_criteria_context_and_edits(self):
        state,work,attempt,_=self.fixture();state['context']['operator_context']={'note':'Exact operator context'}
        attempt['result']['proposal_edits']=[{'path':'a.py','offset':0,'old_text':'before\n','new_text':'after\n'}]
        before=deepcopy(state)
        payload=review.packet(state,work,attempt,{'files':[{'path':'a.py','content':'before\n','start_offset':0,'end_offset':7}]})
        self.assertEqual(payload['proposal_edits'],attempt['result']['proposal_edits'])
        self.assertEqual(payload['goal'],state['goal']);self.assertEqual(payload['frozen_criteria'],state['criteria'])
        self.assertEqual(payload['operator_context'],state['context']['operator_context']);self.assertEqual(state,before)
        self.assertEqual(payload['selected_source'][0]['content'],'before\n')

    def test_owner_prepares_review_from_the_exact_archived_worker_capture(self):
        import test_problem_loop_r16_9_24 as loop
        h=loop.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        service=h.service([])
        state,work,attempt,_=self.fixture()
        attempt['ancestry']=['owned-worker-call']
        state['calls']=[{'id':'owned-worker-call','purpose':'SOURCE_WORKER','provider':'LOCAL',
            'status':'COMPLETED','archive_ref':'owned-worker-archive'}]
        state['review_provider']='SAAS'
        state['coordinator']='LOCAL'
        capture={'files':[{'path':'a.py','content':'literal capture','start_offset':0,'end_offset':15}]}
        recorded=[]
        def create(*args,**kwargs):recorded.append(kwargs);return {'id':'new-review','purpose':'REVIEW'}
        with patch.object(service.o.registry,'get',return_value={'artifact':{'payload':{'worker_binding':capture}}}),\
                patch.object(service,'_new_call',side_effect=create):
            call=service._work_review_call(state)
        self.assertEqual(recorded[0]['provider'],'LOCAL');self.assertFalse(recorded[0]['allow_input_handoff'])
        self.assertEqual(state['review_provider'],'SAAS','The intermediate opinion must not change the selected final reviewer.')
        self.assertEqual(recorded[0]['data']['work'],work)
        self.assertEqual(call['work_review_binding']['worker_observation_ref'],attempt['id'])
        self.assertNotIn('last_review',state);self.assertNotIn('publication_candidate',state)

    def test_local_profile_measurement_and_inference_share_the_same_typed_review_schema(self):
        import test_local_model_invocations_r16_9_2 as inv
        h=inv.LocalModelInvocationTests();h.setUp();self.addCleanup(h.doCleanups);h.context_tokens=8192
        prompt,_=cognitive_prompt(review.INSTRUCTION,{'goal':'Full goal','work':{'description':'One item'}},
            mission_id='mission',call_id='work-review',provider='LOCAL')
        h.response['choices']=[{'message':{'content':json.dumps(self.opinion())},'finish_reason':'stop'}]
        result=h.bridge.invoke_model({**h.arguments('work-review'),'message':prompt,'instruction_profile':'TIGER_WORK_REVIEW_V1'})
        self.assertEqual(result['status'],'COMPLETED')
        sent=h.generations()[0][2];measured=next(data for _,path,data in h.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        self.assertEqual(sent['response_format']['json_schema']['schema'],problem_review.schema())
        self.assertEqual(sent['messages'][0]['content'],review.SYSTEM)


if __name__=='__main__':unittest.main()
