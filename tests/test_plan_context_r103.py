"""Repair input, retained model inference and unchanged independent plan gates."""
from copy import deepcopy
import json,unittest
from unittest.mock import patch
from lion_studio import problem_plan_revision as revision,problem_plan_context as workspace
from lion_studio import problem_context as context,problem_kernel as kernel,problem_agenda as agenda
from lion_studio import problem_generation as generation,problem_reconnaissance as reconnaissance
from lion_studio import problem_cognitive_workspace as cognitive
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest
import test_problem_bound_plan_revision_r16_9_47 as fixture
import test_provider_cooperation_r79 as cooperation

class PlanContextTests(unittest.TestCase):
    def fixture(self):
        h=fixture.BoundPlanRevisionTests('runTest');self.addCleanup(h.doCleanups)
        _,s,_,state=h.state();state['coordination_policy']=generation.POLICY
        state['delivery_mode']='SOURCE_CHANGE';state['coordinator']='SAAS'
        state['context']['plan_repair_context_policy']=workspace.POLICY
        text='A complete literal owner result: źródło 🦁 '+('boundary and preserved behavior. '*25)
        state['context']['owner_text']=text
        op={'capability':'context.read','arguments':{'pointer':'/input_context/owner_text','limit':1000}}
        kernel.observe(state,op,context.read(state,op['arguments']),observer='deterministic:context.read')
        binding=revision.bind(state);review=state['model_plan_reviews'][binding['plan_digest']]
        supplied={'plan_review_focus':{'source_artifact_id':'implementation'},'previous_assessment':review}
        return s,state,binding,supplied,text
    def packet(self,state,binding,supplied):
        return workspace.packet(state,revision.packet(state,supplied,binding,'SAAS',8),binding)
    def test_literal_result_and_current_assessment_precede_automatic_plan_copy(self):
        _,state,binding,supplied,text=self.fixture();before=deepcopy(state)
        data=self.packet(state,binding,supplied)
        result=data['latest_tool_result']['result']['value']
        self.assertEqual(result,text);self.assertIn('read',data['plan']);self.assertNotIn('rows',data['plan'])
        self.assertEqual(data['previous_assessment']['assessment'],supplied['previous_assessment']['assessment'])
        self.assertEqual(data['goal'],state['goal']);self.assertEqual(data['frozen_criteria'],state['criteria'])
        self.assertEqual(data['input_context']['operator_context'],state['context']['operator_context'])
        self.assertEqual(state,before)
    def test_common_projection_cannot_index_away_current_repair_assessment(self):
        _,state,binding,supplied,_=self.fixture()
        review=state['model_plan_reviews'][binding['plan_digest']];review['assessment']='Current negative finding. '*40
        binding=revision.bind(state);supplied['previous_assessment']=review
        data=self.packet(state,binding,supplied)
        self.assertEqual(cognitive.prioritize_delivery(state,data,'PLAN_REPAIR')['previous_assessment'],data['previous_assessment'])
    def test_read_note_is_retained_as_inference_not_an_operation_argument(self):
        _,state,binding,_,_=self.fixture();before=deepcopy(state)
        op,receipt=revision.compile_response(state,{'plan_revision_contract':binding},json.dumps({
            'read':{'pointer':'/input_context/owner_text','limit':100},'reason':'Observed owner boundary; next inspect the consumer.'}))
        self.assertEqual(op['capability'],'context.read');self.assertNotIn('reason',op['arguments'])
        self.assertEqual(receipt['read_inference'],'Observed owner boundary; next inspect the consumer.')
        self.assertEqual(receipt['authority_effect'],'NONE');self.assertEqual(state,before)
    def test_next_repair_receives_only_bound_same_plan_inference(self):
        _,state,binding,supplied,_=self.fixture()
        _,receipt=revision.compile_response(state,{'plan_revision_contract':binding},json.dumps({
            'source_search':{'path':'a.js','needle':'handler'},'reason':'Need the actual handler owner.'}))
        state['calls'].append({'id':'read-inference-call','purpose':'PLAN_REPAIR','status':'COMPLETED',
            'plan_revision_contract':binding,'plan_revision_compilation':receipt})
        data=self.packet(state,revision.bind(state),supplied)
        self.assertEqual(data['prior_read_inference']['text'],'Need the actual handler owner.')
        self.assertIn('NOT_PROOF',data['prior_read_inference']['qualification'])
        state['calls'][-1]['plan_revision_compilation']['binding_digest']='f'*64
        self.assertNotIn('prior_read_inference',self.packet(state,revision.bind(state),supplied))
    def test_blank_oversized_and_wrong_type_read_notes_are_rejected(self):
        _,state,binding,_,_=self.fixture()
        for note in [' ', 'x'*401,{},True]:
            with self.assertRaises(ValueError):revision.compile_response(state,{'plan_revision_contract':binding},
                json.dumps({'read':{'pointer':'/input_context'},'reason':note}))
    def test_legacy_port_does_not_gain_new_fields_or_new_projection(self):
        _,state,_,supplied,_=self.fixture();state['context'].pop('plan_repair_context_policy');binding=revision.bind(state)
        data=revision.packet(state,supplied,binding,'SAAS',8)
        self.assertEqual(workspace.packet(state,data,binding),data)
        with self.assertRaises(ValueError):revision.compile_response(state,{'plan_revision_contract':binding},
            json.dumps({'read':{'pointer':'/input_context'},'reason':'Not admitted by this old port.'}))
    def test_changed_assessment_or_context_contract_cannot_adopt_old_note(self):
        for field in ['assessment','policy']:
            _,state,binding,_,_=self.fixture()
            if field=='assessment':state['model_plan_reviews'][binding['plan_digest']]['assessment']+=' changed'
            else:state['context'].pop('plan_repair_context_policy')
            with self.assertRaises(ValueError):revision.compile_response(state,{'plan_revision_contract':binding},
                json.dumps({'read':{'pointer':'/input_context'},'reason':'Old input.'}))
    def test_generation_schema_advertises_the_same_read_note_and_source_search(self):
        _,_,binding,_,_=self.fixture();port=revision.generation_schema(revision.controls(binding))
        branches=port['oneOf'];read=next(b for b in branches if'read'in b['properties'])
        search=next(b for b in branches if'source_search'in b['properties'])
        self.assertEqual(read['properties']['reason']['maxLength'],400);self.assertIn('reason',search['properties'])
    def test_actual_new_source_product_freezes_policy_before_activation(self):
        h=cooperation.CooperationTests('runTest');self.addCleanup(h.doCleanups);_,s=h.service()
        run=s.prepare({'id':'new-repair-view','description':'Change an actual source owner.',
            'delivery_mode':'SOURCE_CHANGE','coordination_policy':generation.POLICY,
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1','acceptance_policy':agenda.POLICY,'coordinator':'SAAS'})['run']
        self.assertEqual(run['context']['plan_repair_context_policy'],workspace.POLICY)
        self.assertEqual(run['context_digest'],digest(run['context']))
    def test_positive_note_does_not_approve_rejected_plan_or_construct_code(self):
        s,state,binding,_,_=self.fixture()
        operation,receipt=revision.compile_response(state,{'plan_revision_contract':binding},json.dumps({
            'read':{'pointer':'/input_context/owner_text'},'reason':'Looks promising; this is still an inference.'}))
        self.assertEqual(state['model_plan_reviews'][binding['plan_digest']]['verdict'],'REVISE')
        self.assertEqual(state['artifacts'],{});self.assertFalse(state['goal_verified'])
        self.assertEqual(state['source_effect'],'NONE');self.assertEqual(operation['capability'],'context.read')

if __name__=='__main__':unittest.main()
