"""A readable edit interface does not displace source or approve a plan."""
from copy import deepcopy
import json,unittest
from unittest.mock import patch
from lion_studio import problem_plan_revision as revision,problem_plan_context as workspace
from lion_studio import problem_context as context,problem_kernel as kernel,problem_agenda as agenda
from lion_studio import problem_cognitive_workspace as cognitive,problem_ranges as ranges
from lion_studio import problem_saas_context as wire
from lion_studio.problem_solving import saas_preflight,model_plan_review_required
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest
import test_plan_context_r103 as fixture

class TransitionWorkspaceTests(unittest.TestCase):
    def state(self):
        h=fixture.PlanContextTests('runTest');self.addCleanup(h.doCleanups)
        service,state,_,supplied,_=h.fixture()
        return service,state,supplied

    def packet(self,state,supplied):
        binding=revision.bind(state)
        return workspace.packet(state,revision.packet(state,supplied,binding,'SAAS',8),binding)

    def test_registered_read_returns_same_compact_grammar_and_has_no_effect(self):
        _,state,_=self.state();before=deepcopy(state)
        result=context.read(state,{'pointer':revision.PORT_READ+'/compact_schema','limit':10000})
        self.assertEqual(result['value'],revision.COMPACT_REPAIR_PORT)
        self.assertEqual(state,before);self.assertEqual(state['source_effect'],'NONE')

    def test_full_schema_is_derived_from_current_compiler_and_handles(self):
        _,state,_=self.state();bound=revision.bind(state);port=revision.port_view(state)
        self.assertEqual(port['schema'],revision.schema(revision.controls(bound)))
        self.assertEqual(port['binding_digest'],bound['binding_digest'])
        self.assertEqual(port['plan_digest'],state['goal_agenda']['plan_digest'])
        self.assertEqual(port['qualification'],'CURRENT_OWNER_INTERFACE;UNREAD_UNTIL_DELIVERED;NOT_PLAN_ACCEPTANCE_OR_AUTHORITY')

    def test_overload_can_index_only_exact_automatic_grammar(self):
        _,state,supplied=self.state();data=self.packet(state,supplied);before=deepcopy(data)
        projected=workspace.allocate_background(state,data)
        self.assertEqual(projected['repair_port']['read'],revision.PORT_READ+'/compact_schema')
        for field in('goal','frozen_criteria','input_context','previous_assessment','latest_tool_result'):
            self.assertEqual(projected[field],before[field])
        self.assertEqual(data,before)

    def test_unknown_grammar_is_not_silently_discarded(self):
        _,state,supplied=self.state();data=self.packet(state,supplied)
        for changed in ('Literal operator addition '+revision.COMPACT_REPAIR_PORT,{'operator':'custom interface'}):
            data['repair_port']=changed
            self.assertEqual(workspace.allocate_background(state,data)['repair_port'],changed)

    def test_explicit_grammar_read_is_literal_even_when_automatic_copy_is_indexed(self):
        _,state,supplied=self.state();args={'pointer':revision.PORT_READ+'/compact_schema','limit':10000}
        kernel.observe(state,{'capability':'context.read','arguments':args},context.read(state,args),
            observer='deterministic:context.read')
        data=cognitive.prioritize_delivery(state,self.packet(state,supplied),'PLAN_REPAIR')
        self.assertEqual(data['latest_tool_result']['result']['value'],revision.COMPACT_REPAIR_PORT)
        self.assertIn('read',data['repair_port']);self.assertEqual(state['artifacts'],{})

    def test_alias_can_read_interface_and_old_frame_cannot_read_successor(self):
        _,state,_=self.state();call={'plan_revision_contract':revision.bind(state)}
        op,_=revision.compile_response(state,call,json.dumps({'read':{
            'pointer':revision.PORT_READ+'/compact_schema','limit':10000}}))
        observed=context.read(state,op['arguments'])
        kernel.observe(state,op,observed,observer='deterministic:context.read')
        bound=revision.bind(state);newcall={'plan_revision_contract':bound}
        address,_=revision.compile_response(state,newcall,json.dumps({'read':{'pointer':'@delivery/value','limit':10000}}))
        self.assertEqual(context.read(state,address['arguments'])['value'],revision.COMPACT_REPAIR_PORT)
        with self.assertRaisesRegex(ValueError,'BASIS_CHANGED'):
            revision.compile_response(state,call,json.dumps({'read':{'pointer':'@delivery/value'}}))

    def test_legacy_and_unplanned_contexts_have_no_new_interface(self):
        _,state,_=self.state();state['context'].pop('plan_repair_context_policy')
        self.assertNotIn('plan_revision_port',context.roots(state)['problem'])
        self.assertIsNone(revision.port_view(state))
        _,state,_=self.state();state['goal_agenda']=None
        self.assertIsNone(revision.port_view(state))

    def test_acquisition_only_gate_stays_read_only_in_discovered_schema(self):
        _,state,_=self.state()
        with patch('lion_studio.problem_plan_acquisition.required',return_value=True):
            port=revision.port_view(state)
        self.assertIn('INPUT_REQUIRED',port['compact_schema'])
        self.assertEqual([b['required'][0]for b in port['schema']['oneOf']],['read','source_read','source_search'])

    def test_read_then_valid_amendment_preserves_goal_and_requires_new_review(self):
        service,state,supplied=self.state();before=deepcopy(state);call={'plan_revision_contract':revision.bind(state)}
        op,_=revision.compile_response(state,call,json.dumps({'read':{'pointer':revision.PORT_READ+'/compact_schema'}}))
        kernel.observe(state,op,context.read(state,op['arguments']),observer='deterministic:context.read')
        current={'plan_revision_contract':revision.bind(state)}
        operation,_=revision.compile_response(state,current,json.dumps({
            'reason':'Merge duplicate work while preserving every outcome and evidence dependency.',
            'changes':[{'row':'r0','set':{'description':'First behavior and shared movement without duplication'}}],
            'supersedes':[{'row':'r1','replaced_by':['r0']}]}))
        agenda.revise(state,operation['arguments'])
        self.assertTrue(model_plan_review_required(state))
        self.assertEqual(state['goal'],before['goal']);self.assertEqual(state['criteria'],before['criteria'])
        self.assertEqual(state['artifacts'],{});self.assertFalse(state['goal_verified'])
        self.assertEqual(state['source_effect'],'NONE')
        self.assertEqual(state['goal_agenda']['obligations'][-1]['depends_on'],['original:work:0'])

    def test_reading_interface_does_not_make_invalid_amendment_valid(self):
        _,state,_=self.state();context.read(state,{'pointer':revision.PORT_READ+'/compact_schema'})
        with self.assertRaises(ValueError):revision.compile_response(state,{'plan_revision_contract':revision.bind(state)},
            json.dumps({'reason':'invalid row','changes':[{'row':'r99','set':{'description':'unknown'}}]}))
        self.assertFalse(state['goal_verified']);self.assertEqual(state['artifacts'],{})

    def test_maximum_review_and_unicode_search_have_finite_readable_delivery(self):
        service,state,supplied=self.state();review=state['model_plan_reviews'][state['goal_agenda']['plan_digest']]
        review['assessment']='Specific current critique; preserve required behavior. '*28
        state['context']['operator_context']['required_note']='Exact operator context. '*20
        text='rule target{'+('ż😀\\"x'*300)+'}\n';path='other-owner.css';state['source_pins'][path]='a'*64
        args={'path':path,'needle':'target'}
        kernel.observe(state,{'capability':'source.search','arguments':args},
            {'status':'OBSERVED','path':path,'sha256':'a'*64,**ranges.search(text,args)},
            observer='deterministic:source.search')
        before=deepcopy(state)
        with patch.object(service,'_current'):
            call=service._new_call(state,purpose='PLAN_REPAIR',provider='SAAS',role='Repair designer',
                instruction='Repair the plan.',data=supplied)
        self.assertNotIn('admission_failure',call)
        self.assertEqual(call['transport_preflight'],saas_preflight(state,call))
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        data=prompt_data(call['prompt']);self.assertEqual(data['previous_assessment']['assessment'],review['assessment'])
        self.assertEqual(data['input_context']['operator_context'],before['context']['operator_context'])
        self.assertEqual(state['artifacts'],{});self.assertEqual(state['source_effect'],'NONE')

    def test_initial_source_index_does_not_prevent_reading_another_project_owner(self):
        service,state,_=self.state();path=service.o.root/'other-owner.js';path.write_text('export const owner = 1;\n')
        known=deepcopy(state['context'].get('source_index',[]))
        result=service.tools.run(state,{'capability':'source.read','arguments':{'path':'other-owner.js','limit':100}})
        self.assertEqual(result['status'],'OBSERVED');self.assertIn('export const owner',result['content'])
        self.assertEqual(state['context'].get('source_index',[]),known);self.assertEqual(state['source_effect'],'NONE')
        with self.assertRaises(ValueError):service.tools.run(state,{'capability':'source.read','arguments':{'path':'../outside.js'}})

    def search(self):
        _,state,supplied=self.state();path='other-owner.css';text=('target '+('x'*850)+'\n')*8
        state['source_pins'][path]='a'*64;args={'path':path,'needle':'target'}
        row=kernel.observe(state,{'capability':'source.search','arguments':args},
            {'status':'OBSERVED','path':path,'sha256':'a'*64,**ranges.search(text,args)},observer='deterministic:source.search')
        return state,self.packet(state,supplied),row

    def test_partial_match_keeps_exact_cursor_for_following_search_page(self):
        state,data,row=self.search()
        def measure(packet):
            shown=packet['latest_tool_result']['result']['matches']
            size=6000+len(shown['text'])if type(shown)is dict and'text'in shown else 8000
            return 'prompt',{}, {'characters':size,'limit':7000}
        fitted=wire.fit_tool_window(state,data,measure)
        self.assertIsNotNone(fitted)
        self.assertEqual(fitted[0]['latest_tool_result']['result']['next_offset'],row['result']['next_offset'])
        self.assertIsNotNone(row['result']['next_offset'])
        self.assertEqual(fitted[2]['following_read']['offset'],1)

    def test_forged_search_cursor_cannot_use_genuine_result_digest(self):
        state,data,_=self.search();data['latest_tool_result']['result']['next_offset']=999999
        self.assertIsNone(wire.fit_tool_window(state,data,lambda _:self.fail('foreign cursor measured')))

if __name__=='__main__':unittest.main()
