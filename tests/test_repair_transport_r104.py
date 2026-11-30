"""Bound read allocation and exact continuations, without live inference."""
from copy import deepcopy
import json,unittest
from unittest.mock import patch
from hashlib import sha256
from lion_studio import problem_plan_context as workspace,problem_plan_revision as revision
from lion_studio import problem_saas_context as wire,problem_context as context,problem_kernel as kernel
from lion_studio import problem_cognitive_workspace as cognitive,problem_ranges as ranges
from lion_studio import problem_decision as decision
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_solving import saas_preflight
from lion_studio.problem_component_context import SCHEMA
from lion_studio.store import digest
import test_plan_context_r103 as fixture

class RepairTransportTests(unittest.TestCase):
    def state(self):
        h=fixture.PlanContextTests('runTest');self.addCleanup(h.doCleanups)
        service,state,_,supplied,text=h.fixture()
        state['context']['ui_component_index']={'schema':SCHEMA,'nearby':'\n'.join(
            'component:'+str(i)+'\tDeclared processing component '+str(i)for i in range(15)),
            'names':'Same immutable directory','components':{}}
        return service,state,supplied,text

    def data(self,state,supplied):
        bound=revision.bind(state)
        data=workspace.packet(state,revision.packet(state,supplied,bound,'SAAS',8),bound)
        return wire.with_subject(state,data)

    def call(self,service,state,supplied):
        with patch.object(service,'_current'):
            call=service._new_call(state,purpose='PLAN_REPAIR',provider='SAAS',role='Repair designer',
                instruction='Repair the plan.',data=supplied)
        self.assertNotIn('admission_failure',call)
        self.assertEqual(call['provider'],'SAAS')
        self.assertEqual(saas_preflight(state,call),call['transport_preflight'])
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        return call

    def test_directory_allocation_survives_final_renderer(self):
        _,state,supplied,_=self.state();before=deepcopy(state);data=self.data(state,supplied)
        indexed=cognitive.prioritize_delivery(state,data,'PLAN_REPAIR')
        rendered=wire.with_subject(state,indexed)
        self.assertNotIn('nearby_names',rendered['ui_component_lookup'])
        self.assertEqual(rendered['ui_component_lookup']['read'],'/input_context/ui_component_index/nearby')
        for key in ('goal','frozen_criteria','input_context','subject_binding','previous_assessment'):
            self.assertEqual(rendered.get(key),data.get(key))
        self.assertEqual(state,before)

    def test_unknown_directory_fields_are_not_silently_indexed(self):
        _,state,supplied,_=self.state();data=self.data(state,supplied)
        data['ui_component_lookup']['operator_note']='Keep this literal value.'
        self.assertEqual(workspace.allocate_background(state,data),data)

    def test_alias_compiles_to_exact_owner_and_does_not_execute(self):
        _,state,supplied,text=self.state();data=self.data(state,supplied);before=deepcopy(state)
        binding=revision.bind(state)
        op,receipt=revision.compile_response(state,{'plan_revision_contract':binding},json.dumps({
            'read':{'pointer':'@delivery/value','offset':7,'limit':50},'reason':'Read remaining actual input.'}))
        self.assertEqual(op['arguments']['pointer'],binding['read_context']['refs']['@delivery']+'/value')
        self.assertEqual(context.read(state,op['arguments'])['value'],text[7:57])
        self.assertEqual(receipt['authority_effect'],'NONE');self.assertEqual(state,before)

    def test_unknown_alias_and_alias_in_a_file_path_are_rejected(self):
        _,state,_,_=self.state();call={'plan_revision_contract':revision.bind(state)}
        for value in ({'read':{'pointer':'@other/value'}},{'source_read':{'path':'@delivery'}},
                {'source_search':{'path':'@delivery','needle':'value'}}):
            with self.subTest(value=value),self.assertRaises(ValueError):
                revision.compile_response(state,call,json.dumps(value))

    def test_foreign_goal_source_pin_or_context_cannot_rebind_old_alias(self):
        for field in ('goal','context','pin'):
            _,state,_,_=self.state();binding=revision.bind(state)
            if field=='goal':state['goal']+=' another result'
            elif field=='context':state['context_digest']='0'*64
            else:state['source_pins']['a.js']='0'*64
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'BASIS_CHANGED'):
                revision.compile_response(state,{'plan_revision_contract':binding},json.dumps({'read':{'pointer':'@delivery'}}))

    def test_new_delivery_cannot_reinterpret_previous_alias(self):
        _,state,_,_=self.state();binding=revision.bind(state)
        op={'capability':'context.read','arguments':{'pointer':'/input_context/owner_text','offset':1,'limit':40}}
        kernel.observe(state,op,context.read(state,op['arguments']),observer='deterministic:context.read')
        with self.assertRaisesRegex(ValueError,'BASIS_CHANGED'):
            revision.compile_response(state,{'plan_revision_contract':binding},json.dumps({'read':{'pointer':'@delivery/value'}}))

    def test_forged_literal_cannot_use_a_real_read_frame(self):
        _,state,supplied,_=self.state();data=self.data(state,supplied)
        data['latest_tool_result']['result']['value']='Foreign selected bytes'
        self.assertIsNone(wire.fit_tool_window(state,data,lambda _:self.fail('untrusted read measured')))

    def test_stale_frame_is_not_used_to_shorten_addresses(self):
        _,state,supplied,_=self.state();data=self.data(state,supplied)
        data['repair_read_binding_digest']='f'*64
        root=workspace.read_binding(state)['refs']['@delivery']+'/value'
        self.assertEqual(wire._wire_read(state,data,root),root)
        self.assertIsNone(wire.fit_tool_window(state,data,lambda _:self.fail('stale frame measured')))

    def test_large_unicode_selected_context_reassembles_with_actual_read_owner(self):
        service,state,supplied,_=self.state()
        text=('źródło 😀\\"\n\tvalue '*150)
        state['context']['owner_text']=text
        op={'capability':'context.read','arguments':{'pointer':'/input_context/owner_text','limit':10000}}
        kernel.observe(state,op,context.read(state,op['arguments']),observer='deterministic:context.read')
        preserved=deepcopy(state['observations'][-1]);pieces=[]
        for _ in range(30):
            call=self.call(service,state,supplied);data=prompt_data(call['prompt'])
            result=data['latest_tool_result']['result'];value=result['value']
            if type(value)is str:pieces.append(value);break
            self.assertEqual(value['units'],'CHARACTERS');pieces.append(value['text'])
            self.assertGreater(value['next_offset'],value['offset'])
            if value['complete']:break
            operation,receipt=revision.compile_response(state,call,json.dumps({'read':value['next_read']}))
            call.update(status='COMPLETED',plan_revision_compilation=receipt)
            kernel.observe(state,operation,context.read(state,operation['arguments']),observer='deterministic:context.read')
        else:self.fail('finite continuation failed')
        self.assertEqual(''.join(pieces),text);self.assertIn(preserved,state['observations'])
        self.assertEqual(state['source_effect'],'NONE');self.assertEqual(state['artifacts'],{})

    def test_search_coordinates_and_source_contents_remain_original(self):
        _,state,supplied,_=self.state();text='a'*50+' target '+('ż😀\\"'*300)
        path='component.js';state['source_pins'][path]=sha256(text.encode()).hexdigest()
        args={'path':path,'needle':'target'}
        row=kernel.observe(state,{'capability':'source.search','arguments':args},
            {'status':'OBSERVED','path':path,'sha256':state['source_pins'][path],**ranges.search(text,args)},
            observer='deterministic:source.search')
        before=deepcopy(row);data=self.data(state,supplied)
        self.assertNotIn('@read_root',workspace.read_binding(state)['refs'])
        self.assertNotIn('root_ref',data['latest_tool_result']['result'])
        self.assertEqual(data['latest_tool_result']['result']['matches'],before['result']['matches'])
        self.assertEqual(row,before)

    def test_unknown_line_bounds_are_omitted_not_clamped_and_limits_are_characters(self):
        text='\n'.join('line-'+str(i)for i in range(169))
        page=ranges.select(text,{'limit':169})
        self.assertEqual(page['content'],text[:169]);self.assertEqual(page['end_line'],100)
        with self.assertRaisesRegex(ValueError,'PROBLEM_SOURCE_RANGE'):
            ranges.select(text,{'start_line':1,'end_line':1200,'limit':1200})

    def test_role_port_explains_display_label_while_length_validation_stays_strict(self):
        _,state,_,_=self.state()
        _,data=decision.packet('Choose an operation.',{},['root'])
        data.update(goal=state['goal'],selected_sources=[],capability_registration={'current_role_allowed_ids':['source.read']})
        shown=wire.intake(state,data,None)
        self.assertIn('reasoning in ROOT reason',shown['decision_port']['operation*']['role*'])
        value={'focus':'root','reason':'Read the actual source.','operation':{
            'capability':'source.read','arguments':{'path':'component.js'},'role':'x'*101}}
        with self.assertRaisesRegex(ValueError,'PORT_LENGTH'):decision.decode(value)

    def test_one_character_tail_is_delivered_without_an_empty_followup(self):
        _,state,supplied,_=self.state();state['context']['owner_text']='prefix-'*100+'😀'
        args={'pointer':'/input_context/owner_text','offset':700,'limit':1}
        kernel.observe(state,{'capability':'context.read','arguments':args},context.read(state,args),
            observer='deterministic:context.read')
        data=self.data(state,supplied);before=deepcopy(state)
        def measure(packet):
            value=packet['latest_tool_result']['result']['value']
            text=value.get('text')if type(value)is dict else value
            return 'prompt',{}, {'characters':6999+len(text),'limit':7000}
        fitted=wire.fit_tool_window(state,data,measure)
        self.assertIsNotNone(fitted);value=fitted[0]['latest_tool_result']['result']['value']
        self.assertEqual(value['text'],'😀');self.assertTrue(value['complete'])
        self.assertIsNone(value['next_read']);self.assertIsNone(fitted[2]['next_read'])
        self.assertEqual(state,before)

    def test_irreducible_operator_context_still_has_no_admission_or_local_retry(self):
        service,state,supplied,_=self.state();state['context']['operator_context']['literal']='required '*2000
        before=deepcopy(state)
        with patch.object(service,'_current'):
            call=service._new_call(state,purpose='PLAN_REPAIR',provider='SAAS',role='Repair designer',
                instruction='Repair the plan.',data=supplied)
        self.assertEqual(call['admission_failure']['routing_status'],'PROVIDER_INPUT_BLOCKED')
        for key in ('calls','model_calls','context','source_pins','artifacts'):
            self.assertEqual(state[key],before[key])
        self.assertNotIn('input_routing',state)

if __name__=='__main__':unittest.main()
