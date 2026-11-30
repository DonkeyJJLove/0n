"""Source coordination may fit SaaS without fabricating source delivery."""
from copy import deepcopy
import unittest

from lion_studio import problem_kernel as kernel,problem_agenda as agenda,problem_execution_view as view
from lion_studio import problem_solving as solving,problem_context
from lion_studio.problem_tools import catalog
from lion_studio.store import digest
from lion_studio.cognitive_prompt import cognitive_prompt,prompt_data


class ExecutionViewTests(unittest.TestCase):
    def state(self):
        state=kernel.create('generic-repair','Implement two collaborating units and preserve their public contract.',
            {'operator_context':{'instance_ref':'ui-current','notes':'Literal operator requirement'},'selection':'a'},catalog())
        state.update(acceptance_policy=agenda.POLICY,planning_review_policy='MODEL_PLAN_REVIEW_V1',
            source_workflow={'artifact_id':'code','original_delta':[]},source_pins={'a.py':'a'*64,'b.py':'b'*64},
            source_root_binding='isolated-owned-root',candidate_source_bases={'code':{'a.py':'a'*64}})
        state['artifacts']['code']={'kind':'SOURCE_CHANGES','value':{'changes':[{'path':'a.py','content':'VALUE=2\n'}]}}
        agenda.plan(state,{'obligations':[
            {'id':'a','kind':'IMPLEMENTATION','artifact_id':'code','description':'Change first unit','paths':['a.py']},
            {'id':'b','kind':'IMPLEMENTATION','artifact_id':'code','description':'Integrate second unit','paths':['b.py']},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'code','description':'Observe both units'}]})
        state['model_plan_reviews']={state['goal_agenda']['plan_digest']:{'verdict':'ACCEPT','plan_digest':state['goal_agenda']['plan_digest']}}
        return state

    def test_preserves_literal_operator_goal_criteria_and_exact_scope_reference(self):
        state=self.state();before=deepcopy(state);allowed=['source.worker','context.read','problem.finish']
        packet=view.packet(state,{'source_workspace':{'current_files':['automatic duplicate'*2000]}},allowed)
        self.assertEqual(state,before)
        self.assertEqual(packet['goal'],state['goal'])
        self.assertEqual(packet['reference_frame']['criteria'],state['criteria'])
        self.assertEqual(packet['input_context']['operator_context'],state['context']['operator_context'])
        self.assertEqual(packet['capability_registration']['role_scope_read'],'/problem/role_scopes/'+digest(allowed))
        self.assertEqual(set(packet['interfaces']),{'source.worker','context.read'})
        self.assertNotIn('current_files',packet['source_workspace'])
        self.assertEqual(packet['goal_agenda']['indexed_other_obligations'],1)

    def test_fresh_selected_page_is_not_replaced_with_a_preview_or_owner_claim(self):
        state=self.state();content='literal source tail matters\n'*130
        row=kernel.observe(state,{'capability':'source.read','arguments':{'path':'b.py','limit':4000}},
            {'status':'OBSERVED','path':'b.py','content':content},observer='deterministic:test')
        packet=view.packet(state,{},['source.worker','source.read','context.read'])
        self.assertEqual(packet['latest_tool_result']['result'],row['result'])
        self.assertEqual(packet['latest_tool_result']['result']['content'],content)

    def test_bound_failed_work_remains_readable_without_turning_status_into_proof(self):
        state=self.state();work=state['goal_agenda']['obligations'][1]
        op={'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':'b'},'work_obligation_digest':digest(work)}
        row=kernel.observe(state,op,{'status':'REJECTED','reason':'RUNTIME_LOCAL_CONTEXT_EXHAUSTED'},observer='deterministic:test')
        packet=view.packet(state,{},['source.worker','context.read'])
        failure=packet['unresolved_work'][0]
        self.assertEqual(failure['obligation_id'],'b');self.assertEqual(failure['status'],'REJECTED')
        self.assertEqual(failure['attempt_read'],problem_context.child('/observations',row['id'])+'/result')
        self.assertFalse(agenda.view(state)['declared_outcome_verified'])

    def test_actual_final_saas_projection_and_admission_keep_same_representation(self):
        state=self.state();service=object.__new__(solving.ProblemSolving)
        supplied={'allowed_action_ids':['source.worker','source.read','context.read'],'budget_remaining':{'steps':12}}
        instruction,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',
            instruction=solving.REASONING_INSTRUCTION,data=supplied,representation_level=8)
        self.assertEqual(data['decision_protocol'],'BOUNDED_OPERATION_DECISION_V1')
        self.assertEqual(data['capability_registration']['role_scope_read'],
            '/problem/role_scopes/'+digest(supplied['allowed_action_ids']))
        prompt,_=cognitive_prompt(instruction,data,mission_id='mission',call_id='pure',provider='SAAS',operator_goal=state['goal'])
        self.assertEqual(prompt_data(prompt)['goal'],state['goal'])
        self.assertEqual(state['artifacts']['code']['value']['changes'][0]['content'],'VALUE=2\n')

    def test_missing_captured_role_scope_fails_instead_of_guessing_a_wider_role(self):
        with self.assertRaisesRegex(ValueError,'ROLE_SCOPE_REQUIRED'):view.packet(self.state(),{},None)


if __name__=='__main__':unittest.main()
