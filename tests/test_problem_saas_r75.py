"""SaaS packet admission and routing; controlled cognition, no external send."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from lion_studio import problem_kernel as kernel, problem_plan, problem_solving as solving
from lion_studio import problem_saas_context as delivery
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest
import test_problem_generation_control_r16_9_50 as fixtures


class SaaSDeliveryTests(unittest.TestCase):
    def state(self):
        f=fixtures.GenerationControlTests('runTest');self.addCleanup(f.doCleanups)
        helper,state=f.intake_state()
        state.update(coordinator='SAAS',model_calls=0,calls=[],events=[],active_call=None,
            program={'mission_id':'mission-controlled-r75'},conversation={
                'id':'conv-controlled','binding_epoch':1,'transport':'CHATGPT_SENTINELX_MCP'},
            source_root_binding='a'*64,request_digest='b'*64,deadline_unix=9999999999,
            delivery_mode='SOURCE_CHANGE')
        state['context']['operator_context']['literal']='Keep exact\nEND\nsource_navigation=operator text'
        service=object.__new__(solving.ProblemSolving)
        service.o=SimpleNamespace(observations=SimpleNamespace(event=lambda *a,**kw:None))
        service._current=lambda _:None  # pure projection tests, not currentness qualification
        return helper,service,state

    def source(self,state):
        text='const compass = "literal tail";\n'*70
        return kernel.observe(state,{'capability':'source.read','arguments':{'path':'component.js'}},
            {'status':'OBSERVED','path':'component.js','content':text,'sha256':digest(text),
             'start_offset':0,'end_offset':len(text),'file_complete':False,
             'source_navigation':{'kind':'LEXICAL_CANDIDATES_NOT_AST',
                'items':[{'name':'generated navigation'}]*60}},observer='deterministic:source.read')

    def call(self,service,state,**kwargs):
        return service._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',
            instruction='Select next operation',data={'goal':state['goal'],'budget_remaining':{}},
            allow_input_handoff=True,**kwargs)

    def test_actual_source_bytes_goal_criteria_operator_and_coordinates_survive(self):
        _,service,state=self.state();row=self.source(state)
        state['criteria']=[{'id':'frozen','description':'exact predicate','path':'/implementation/ok','op':'eq','expected':True}]
        state['context']['construction_contract']={'source_pin':{'sha256':'c'*64},'rules':['unread rules']*90}
        before=deepcopy(state)
        task,data,binding=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',
            data={'goal':state['goal']},representation_level=12)
        self.assertEqual(state,before)
        self.assertEqual(data['goal'],state['goal'])
        self.assertEqual(data['reference_frame']['criteria'],state['criteria'])
        self.assertEqual(data['decision_port']['focus*'],{'type':'string','enum':list(state['nodes'])})
        self.assertEqual(data['input_context']['operator_context'],state['context']['operator_context'])
        page=data['latest_tool_result']['result']
        for key in ('content','sha256','start_offset','end_offset','file_complete','path'):
            self.assertEqual(page[key],row['result'][key])
        self.assertNotIn('source_navigation',page)
        self.assertEqual(data['latest_tool_result']['read'],'/observations/'+row['id']+'/result')
        self.assertIn('UNREAD',task)
        self.assertEqual(data['reserved_source_artifact_id'],binding['source_artifact_id'])

    def test_selected_context_text_and_search_results_are_never_metadata_indexed(self):
        for capability,result in [('context.read',{'value':{'source_navigation':'operator literal','content':'text'*400}}),
                                  ('source.search',{'matches':[{'text':'exact match','line':37}]})]:
            value={'capability':capability,'result':result,'read':'/observations/exact/result'}
            self.assertEqual(delivery.source_delivery(value),value)

    def test_path_factoring_reconstructs_every_original_address(self):
        for paths in (['a/ui/navigator.js','a/ui/compass.css'],['a.js'],['a.js','b.css'],[]):
            result=delivery.source_addresses([{'path':path} for path in paths])
            self.assertEqual([result['prefix']+f for f in result['files']] if result else [],paths)

    def test_pure_compaction_admits_saas_without_changing_transport_limit(self):
        _,service,state=self.state();self.source(state)
        state['context']['construction_contract']={'source_pin':{'sha256':'c'*64},'rules':['automatic rule']*200}
        call=self.call(service,state)
        self.assertEqual(call['provider'],'SAAS')
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertEqual(call['transport_preflight']['api_envelope_validation'],'PASS_PURE_OWNER_INPUT_VALIDATION')
        self.assertEqual(state['model_calls'],1)
        self.assertFalse(any(row.get('to')=='LOCAL' for row in state.get('input_routing',[])))
        self.assertEqual(prompt_data(call['prompt'])['goal'],state['goal'])

    def test_irreducible_operator_input_is_blocked_without_local_retry_or_inference(self):
        _,service,state=self.state()
        state['context']['operator_context']['literal']='mandatory literal '*2000
        before=deepcopy(state);call=self.call(service,state)
        self.assertEqual(call['admission_failure']['status'],'INPUT_BUDGET')
        self.assertEqual(call['admission_failure']['routing_status'],'PROVIDER_INPUT_BLOCKED')
        self.assertEqual(state['calls'],[]);self.assertEqual(state['model_calls'],0)
        self.assertEqual(state['source_pins'],before['source_pins'])
        self.assertEqual(state['artifacts'],before['artifacts'])
        self.assertEqual(state['context'],before['context'])
        self.assertNotIn('input_routing',state)

    def test_explicit_saas_choice_does_not_silently_become_local_after_known_absence(self):
        _,service,state=self.state()
        state['known_provider_refusals']={'SAAS':{'state':'TRANSPORT_UNAVAILABLE','call_id':'prior'}}
        call=self.call(service,state)
        self.assertEqual(call['admission_failure']['status'],'PROVIDER_CONNECTION_BLOCKED')
        self.assertEqual(state['calls'],[]);self.assertEqual(state['model_calls'],0)
        self.assertEqual(state['coordinator'],'SAAS')

    def test_frozen_subject_in_measurement_and_final_render_is_identical(self):
        _,service,state=self.state();self.source(state)
        selected={'selected_artifact':{'id':'artifact-a','revision':8,'digest':'d'*64},
            'ref':{'id':'ui:compass','revision':7},'origin':'CONFIGURATION',
            'selection_digest':'e'*64,'materialization_digest':'f'*64,'read':'/input_context/bound_subject'}
        with patch('lion_studio.problem_selection.perception',return_value=selected):
            call=self.call(service,state)
            self.assertEqual(prompt_data(call['prompt'])['subject_binding'],selected)
            self.assertEqual(solving.saas_preflight(state,call),call['transport_preflight'])

    def test_original_binding_and_output_schema_are_not_replaced_by_transport_projection(self):
        _,service,state=self.state();self.source(state)
        original=problem_plan.bind(state);call=self.call(service,state)
        self.assertEqual(call['initial_plan_binding'],original)
        self.assertEqual(call['role_contract']['authority_effect'],'NONE')
        self.assertEqual(state['source_effect'],'NONE')

    def test_unread_source_acquisition_keeps_plan_and_deferral_outside_role_scope(self):
        _,service,state=self.state()
        call=self.call(service,state,representation_level=12)
        data=prompt_data(call['prompt'])
        self.assertIn('source.read',call['role_contract']['allowed_capabilities'])
        self.assertNotIn('goal.plan',call['role_contract']['allowed_capabilities'])
        self.assertNotIn('problem.defer',call['role_contract']['allowed_capabilities'])
        self.assertIsNone(call.get('initial_plan_binding'))

    def test_unshown_contract_is_readable_without_admitting_catalog_discovery(self):
        from lion_studio import problem_context
        _,service,state=self.state();self.source(state)
        task,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',
            data={'goal':state['goal']},representation_level=12)
        self.assertIn('/problem/catalog/<capability>/input_schema',task)
        self.assertIn('context.read',data['allowed_action_ids'])
        self.assertNotIn('capability.discover',data['allowed_action_ids'])
        before=deepcopy(state)
        result=problem_context.read(state,{'pointer':'/problem/catalog/source.search/input_schema'})
        expected=next(row['input_schema'] for row in state['catalog'] if row['id']=='source.search')
        self.assertEqual(result['value'],expected);self.assertEqual(state,before)


if __name__=='__main__':unittest.main()
