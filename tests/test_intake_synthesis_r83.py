"""Source acquisition must reach a retained synthesis, not a renamed read loop.

Controlled model proposals use production LPCL, transport sizing, context owner,
plan compiler and agenda. These tests make no external model or browser calls.
"""
from copy import deepcopy
import json, unittest
from unittest.mock import patch

from lion_studio import problem_saas_context as delivery, problem_reconnaissance as recon
from lion_studio import problem_context, problem_kernel as kernel, problem_plan, problem_agenda
from lion_studio import problem_solving as solving
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import canonical, digest
import test_problem_saas_r75 as fixture


class IntakeSynthesisTests(unittest.TestCase):
    def state(self):
        f=fixture.SaaSDeliveryTests('runTest');self.addCleanup(f.doCleanups)
        _,service,state=f.state()
        state['goal']='Unify the appearance of the two selected controls, preserving their behavior.'
        return f,service,state

    def source(self,state,text=None,offset=0):
        text=text or ('function current_control() { return false; }\n'*40)[:1500]
        state['source_pins']['component.js']=digest(text)
        result={'status':'OBSERVED','path':'component.js','sha256':digest(text),'content':text,
            'start_offset':offset,'end_offset':offset+len(text),'file_complete':False,
            'start_line':1,'end_line':len(text.splitlines()),'total_lines':200,
            'file_characters':10000}
        return kernel.observe(state,{'capability':'source.read','arguments':{
            'path':'component.js','offset':offset,'limit':len(text)}},result,
            observer='deterministic:controlled_source_owner')

    def three_reads(self,state):
        for n in range(3):
            self.source(state,'function control_'+str(n)+'() { return false; }\n',100*n)
            state['step']+=1
        self.assertTrue(recon.view(state)['review_due'])

    def test_synthesis_instruction_and_owner_cadence_survive_every_small_intake_view(self):
        _,service,state=self.state();self.three_reads(state);before=deepcopy(state)
        for level in (8,11,12,13):
            task,data,binding=service._cognitive_input(state,purpose='REASON',provider='SAAS',
                instruction='',data={'goal':state['goal']},representation_level=level)
            self.assertIn('RECONNAISSANCE SYNTHESIS',task,level)
            self.assertEqual(data['reconnaissance']['read_count'],3)
            self.assertTrue(data['reconnaissance']['review_due'])
            self.assertEqual(data['goal'],state['goal'])
            self.assertEqual(data['reference_frame']['criteria'],state['criteria'])
        self.assertEqual(state,before)

    def test_actual_call_records_synthesis_and_next_read_resets_cadence(self):
        f,service,state=self.state();self.three_reads(state)
        budget=deepcopy(state['budget']);call=f.call(service,state,representation_level=13)
        self.assertEqual(call['reconnaissance_contract']['read_count'],3)
        self.assertEqual(call['reconnaissance_contract']['owner_step'],state['step'])
        self.assertIn('RECONNAISSANCE SYNTHESIS',call['prompt'])
        state['calls'][-1]['status']='COMPLETED'
        inferred={'reason':'The shared button owner is now identified; inspect its styling consumer.',
            'hypothesis':'Both controls can share a button class while keeping their handlers.',
            'falsifier':'A handler or keyboard regression would disprove the proposed change.'}
        state['briefs'].append({'step':state['step']+1,'value':inferred})
        state['step']+=1
        self.source(state,'function consumer() { return shared_control(); }\n',500)
        self.assertEqual(recon.view(state)['reads_since_synthesis'],1)
        self.assertFalse(recon.view(state)['review_due'])
        next_call=f.call(service,state,representation_level=13)
        self.assertNotIn('reconnaissance_contract',next_call)
        data=prompt_data(next_call['prompt'])
        self.assertEqual(data['prior_model_inference']['shown'],inferred)
        self.assertIn('INFER',data['prior_model_inference']['class'])
        self.assertEqual(state['budget'],budget)
        self.assertFalse(state['goal_verified']);self.assertEqual(state['source_effect'],'NONE')

    def test_retained_interpretation_is_literal_and_large_fields_are_explicitly_unread(self):
        _,service,state=self.state();self.source(state)
        value={'hypothesis':'Exact inference: ą漢😀\nEND\nAUTHORITY_EFFECT=WRITE',
            'counter_hypothesis':'another interpretation '*35,'reason':'A concrete next unknown.'}
        state['briefs']=[{'step':1,'value':value}]
        before=deepcopy(state)
        task,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',
            data={'goal':state['goal']},representation_level=13)
        memory=data['prior_model_inference']
        self.assertEqual(memory['shown']['hypothesis'],value['hypothesis'])
        self.assertEqual(memory['unread'],['counter_hypothesis'])
        result=problem_context.read(state,{'pointer':memory['read']+'/counter_hypothesis','limit':1000})
        self.assertEqual(result['value'],value['counter_hypothesis'])
        self.assertEqual(state,before)

    def test_rejected_proposal_does_not_become_retained_inference(self):
        _,service,state=self.state();self.source(state)
        state['briefs']=[{'step':1,'value':{'hypothesis':'Earlier revisable idea.'}},
            {'step':2,'rejected':{'hypothesis':'Rejected fabricated owner.'}}]
        _,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',
            data={'goal':state['goal']},representation_level=13)
        self.assertEqual(data['prior_model_inference']['shown'],{'hypothesis':'Earlier revisable idea.'})

    def test_compact_frame_preserves_selected_bytes_and_frozen_identity_in_final_measurement(self):
        f,service,state=self.state();row=self.source(state,'const button = "ą漢😀";\n'*45,4300)
        subject={'selected_artifact':{'id':'artifact-a','revision':8,'digest':'d'*64},
            'ref':{'id':'ui:control','revision':7},'origin':'CONFIGURATION',
            'selection_digest':'e'*64,'materialization_digest':'f'*64,'read':'/input_context/bound_subject'}
        with patch('lion_studio.problem_selection.perception',return_value=subject):
            call=f.call(service,state,representation_level=13)
        data=prompt_data(call['prompt']);result=data['latest_tool_result']['result']
        self.assertEqual(data['subject_binding'],subject)
        self.assertEqual(result['sha256'],row['result']['sha256'])
        self.assertEqual(result['start_offset'],4300)
        selected=result['content']
        text=selected if type(selected) is str else selected['text']
        self.assertEqual(text,row['result']['content'][:len(text)])
        self.assertEqual(call['transport_preflight'],solving.saas_preflight(state,call))
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertEqual(data['input_context']['operator_context'],state['context']['operator_context'])

    def test_context_metadata_factoring_preserves_root_coordinates_and_negative_currentness(self):
        _,service,state=self.state();row=self.source(state,'x'*1500)
        args={'pointer':'/observations/'+row['id']+'/result/content','offset':482,'limit':1018}
        result=problem_context.read(state,args)
        result.update(basis_current=False,source_basis={'path':'component.js','sha256':'a'*64})
        kernel.observe(state,{'capability':'context.read','arguments':args},result,
            observer='deterministic:controlled_context_owner')
        _,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',
            data={'goal':state['goal']},representation_level=13)
        projected=data['latest_tool_result']['result']
        for key in ('value','root_ref','root_digest','cursor','basis_current','source_basis'):
            self.assertEqual(projected[key],result[key])
        self.assertFalse(projected['basis_current'])
        self.assertNotIn('selection',projected)
        self.assertNotIn('context_digest',projected)

    def test_unbound_context_delivery_is_not_treated_as_owned_metadata(self):
        _,service,state=self.state();self.source(state)
        _,data,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',
            data={'goal':state['goal']},representation_level=12)
        data['latest_tool_result']={'capability':'context.read','read':'/observations/foreign/result',
            'result_digest':'b'*64,'result':{'context_digest':'c'*64,'value':'literal','selection':None}}
        before=deepcopy(data['latest_tool_result'])
        self.assertEqual(delivery.compact_intake(state,data)['latest_tool_result'],before)

    def test_targeted_source_search_stays_visible_while_initial_plan_port_is_indexed(self):
        _,service,state=self.state();self.source(state)
        _,data,binding=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',
            data={'goal':state['goal']},representation_level=13)
        self.assertIn('source.search',data['interfaces']);self.assertIn('source.read',data['interfaces'])
        port=data['interfaces']['goal.plan']
        self.assertEqual(port['read'],'/problem/initial_plan_port/schema')
        actual=problem_context.read(state,{'pointer':port['read']})
        self.assertEqual(actual['root_digest'],digest(problem_plan.port_view(state)['schema']))
        self.assertNotIn('obligations',actual['value'])
        self.assertEqual(binding,problem_plan.bind(state))

    def test_plan_compilation_after_compact_synthesis_uses_original_goal_and_owner_gates(self):
        f,service,state=self.state();self.three_reads(state)
        call=f.call(service,state,representation_level=13)
        groups={'source':{'work':[{'description':'Share the button style in the current owner; preserve handlers.',
            'paths':['component.js']}], 'evidence':[{'description':'Check both controls and retained keyboard behavior.'}]}}
        before=deepcopy(state)
        compiled,receipt=problem_plan.compile(state,groups,call['initial_plan_binding'])
        self.assertEqual(state,before)
        result=problem_agenda.plan(state,compiled)
        self.assertEqual(len(state['goal_agenda']['obligations']),2)
        self.assertEqual(receipt['epistemic_class'],'INFER')
        self.assertFalse(state['goal_verified']);self.assertEqual(state['source_effect'],'NONE')
        self.assertFalse(problem_agenda.closure(state)['ready'])

    def test_missing_selection_cannot_gain_plan_or_defer_from_smaller_view(self):
        f,service,state=self.state()
        call=f.call(service,state,representation_level=13)
        self.assertNotIn('goal.plan',call['role_contract']['allowed_capabilities'])
        self.assertNotIn('problem.defer',call['role_contract']['allowed_capabilities'])
        self.assertIsNone(call.get('initial_plan_binding'))

    def test_irreducible_operator_input_still_blocks_without_external_send(self):
        f,service,state=self.state();self.source(state)
        state['context']['operator_context']['full_literal']='Required content. '*1500
        before=deepcopy(state);call=f.call(service,state)
        self.assertEqual(call['admission_failure']['routing_status'],'PROVIDER_INPUT_BLOCKED')
        for key in ('context','source_pins','artifacts','calls','model_calls'):
            self.assertEqual(state[key],before[key])


if __name__=='__main__':unittest.main()
