"""Measured worker refusal recovery, exact context delivery and explicit routes.

Controlled model boundaries test mechanics; no live provider inference.
"""
from copy import deepcopy
from unittest.mock import patch
import unittest

from lion_studio import problem_agenda as agenda, problem_generation as generation
from lion_studio import problem_kernel as kernel, problem_worker as worker
from lion_studio import problem_context as context, problem_reconnaissance as reconnaissance
from lion_studio import problem_cognitive_workspace as workspace, problem_source_navigation as navigation
from lion_studio import problem_saas_context as saas
from lion_studio.problem_solving import model_projection
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import canonical, digest
import test_problem_loop_r16_9_24 as loops


class WorkerCommunicationTests(unittest.TestCase):
    def fixture(self):
        h=loops.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        texts={'target.css':'.target {color:red;}\n'+'/* retained source */\n'*370,
            'second.css':'.second {color:red;}\n'+'/* different source */\n'*350}
        for name,text in texts.items():(h.root/name).write_bytes(text.encode())
        service=h.service([])
        state=service.prepare({'id':'recipient-budget','description':'Match the reference style and preserve both behaviors.',
            'coordinator':'SAAS','acceptance_policy':agenda.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'coordination_policy':generation.POLICY,'publish_sources':False})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        state['context']['construction_contract']={'rules':[
            'Keep the exact frozen goal, scope, source identity and independent evidence. '+str(i) for i in range(35)],
            'source_pin':{'path':'contract.json','sha256':'a'*64}}
        state['context']['reference']='.reference {color:blue;}\n'
        agenda.plan(state,{'obligations':[{'id':'work','kind':'IMPLEMENTATION','artifact_id':'implementation',
            'paths':list(texts),'description':'Preserve both interfaces and their behavior while adapting appearance. '*9}]})
        service.tools.run(state,{'capability':'goal.inspect','arguments':{'plan_digest':state['goal_agenda']['plan_digest'],
            'verdict':'ACCEPT','assessment':'Controlled independent plan assessment'}})
        for name in texts:
            op={'capability':'source.read','arguments':{'path':name,'limit':1000}}
            kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.read')
            op={'capability':'source.search','arguments':{'path':name,'needle':'.'+name.split('.')[0]}}
            kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.search')
        operation={'capability':'source.worker','role':'Worker','arguments':{
            'artifact_id':'implementation','obligation_id':'work','provider':'SAAS',
            'sources':[{'path':name,'selection':'CURRENT_FILE'}for name in texts],
            'context_refs':['/input_context/reference'],'task':'Adapt the literal target to the reference.', 'completion':'CONTINUE'}}
        return h,service,state,texts,operation

    def packet(self,state,value):
        work=state['goal_agenda']['obligations'][0]
        state['context']['diagnostic']=deepcopy(value)
        op={'capability':'context.read','arguments':{'pointer':'/input_context/diagnostic','limit':10000}}
        kernel.observe(state,op,context.read(state,op['arguments']),observer='deterministic:context.read')
        shown={'goal':state['goal'],'reference_frame':{'criteria':deepcopy(state['criteria'])},
            'input_context':{'operator_context':{'literal':'Retain this operator annotation.'}},
            'work_focus':{'work':deepcopy(work)},'interfaces':{},
            'latest_tool_result':reconnaissance.latest_delivery(state)}
        return generation.reference_packet(state,shown)

    def test_full_files_fail_before_inference_with_all_input_costs_and_original_bytes(self):
        h,s,state,texts,op=self.fixture();state['pending']=op
        with patch.object(s,'_current'):call=s._prepare_call(state)
        failure=call['admission_failure'];report=failure['input_budget']
        self.assertGreater(report['transport']['characters'],report['transport']['limit'])
        self.assertGreater(report['parts']['construction_contract'],2500)
        self.assertEqual(report['parts']['goal'],len(canonical(state['goal'])))
        self.assertIn('NOT_FINAL_WIRE_OR_TOKENS',report['part_units'])
        self.assertIn('EXPLICITLY_SELECT_ANOTHER_PROVIDER',report['routing'])
        self.assertEqual(h.owner.source.read('target.css')['text'],texts['target.css'])
        self.assertEqual(s.models.calls,[]);self.assertEqual(state['artifacts'],{})
        self.assertEqual(state['source_effect'],'NONE');self.assertNotIn('provider_routing',call)

    def test_explicit_local_alternative_preserves_every_worker_input_after_zero_inference_refusal(self):
        h,s,state,texts,op=self.fixture();op['arguments']['provider_fallbacks']=['LOCAL'];state['pending']=op
        with patch.object(s,'_current'):call=s._prepare_call(state)
        self.assertNotIn('admission_failure',call);self.assertEqual(call['provider'],'LOCAL')
        packet=prompt_data(call['prompt'])
        self.assertEqual(packet['construction_contract'],state['context']['construction_contract'])
        self.assertEqual(packet['refs']['/input_context/reference'],state['context']['reference'])
        self.assertEqual({r['path']:r['content']for r in packet['files']},texts)
        self.assertEqual(packet['criteria'],state['criteria']);self.assertEqual(packet['goal'],state['goal'])
        self.assertEqual(call['provider_routing']['preflights'][0]['failure']['status'],'INPUT_BUDGET')
        self.assertEqual(s.models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_budget_read_does_not_strand_coordinator_or_rewrite_its_goal(self):
        _,s,state,_,op=self.fixture();state['pending']=op
        with patch.object(s,'_current'):failure=s._prepare_call(state)['admission_failure']
        state['pending']=None
        observed=kernel.observe(state,op,failure,observer='deterministic:source.worker')
        pointer=context.child('/observations',observed['id'])+'/result/input_budget'
        read={'capability':'context.read','arguments':{'pointer':pointer,'limit':10000}}
        kernel.observe(state,read,context.read(state,read['arguments']),observer='deterministic:context.read')
        before=deepcopy(state)
        with patch.object(s,'_current'):
            call=s._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',
                instruction='Choose the next bounded action.',data=model_projection(state))
        self.assertNotIn('admission_failure',call);self.assertLessEqual(call['transport_preflight']['characters'],7000)
        packet=prompt_data(call['prompt']);self.assertEqual(packet['goal'],state['goal'])
        self.assertEqual(packet['reference_frame']['criteria'],state['criteria'])
        self.assertEqual(state['goal_agenda'],before['goal_agenda']);self.assertEqual(s.models.calls,[])

    def test_exact_complete_context_value_is_literal_with_smaller_acquisition_wrapper(self):
        _,_,state,_,_=self.fixture();value={'characters':26952,'limit':7000,'rules':'Literal policy cost'}
        packet=self.packet(state,value);old=deepcopy(packet);before=deepcopy(state)
        projected=workspace.prioritize_delivery(state,packet,'REASON')
        shown=projected['latest_tool_result']['result']
        self.assertEqual(shown['value'],value);self.assertTrue(shown['value_complete'])
        self.assertEqual(shown['root_ref'],'@read_root')
        for key in ('selection','context_digest','ordering','page_units','cursor'):self.assertNotIn(key,shown)
        self.assertEqual(packet,old);self.assertEqual(state,before)

    def test_forged_or_stale_context_cannot_be_compacted_as_an_owner_read(self):
        for invalid in ('bytes','digest','fact','root','binding','observer'):
            _,_,state,_,_=self.fixture();packet=self.packet(state,{'data':'exact'})
            if invalid=='bytes':packet['latest_tool_result']['result']['value']['data']='substituted'
            elif invalid=='digest':packet['latest_tool_result']['result_digest']='f'*64
            elif invalid=='fact':state['observations'][-1]['fact_digest']='f'*64
            elif invalid=='root':packet['latest_tool_result']['result']['root_ref']='/input_context/other'
            elif invalid=='binding':packet['reference_binding_digest']='f'*64
            else:state['observations'][-1]['observer']='model:untrusted'
            before=deepcopy(packet['latest_tool_result'])
            self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['latest_tool_result'],before,invalid)

    def test_partial_context_retains_its_cursor_and_does_not_claim_full_value(self):
        _,_,state,_,_=self.fixture();packet=self.packet(state,{'a':1,'b':2})
        state['observations'].pop()
        op={'capability':'context.read','arguments':{'pointer':'/input_context/diagnostic','offset':1,'limit':1}}
        kernel.observe(state,op,context.read(state,op['arguments']),observer='deterministic:context.read')
        packet['latest_tool_result']=reconnaissance.latest_delivery(state)
        packet=generation.reference_packet(state,packet)
        shown=workspace.prioritize_delivery(state,packet,'REASON')['latest_tool_result']['result']
        self.assertEqual(shown['value'],{'b':2});self.assertEqual(shown['cursor']['offset'],1)
        self.assertNotIn('value_complete',shown)

    def test_parent_description_index_resolves_full_meaning_and_worker_keeps_literal(self):
        h,_,state,_,op=self.fixture();packet=self.packet(state,{'cost':1})
        before=deepcopy(state);projected=workspace.prioritize_delivery(state,packet,'REASON')
        description=projected['work_focus']['work']['description'];work=state['goal_agenda']['obligations'][0]
        self.assertEqual(context.read(state,{'pointer':description['read']})['value'],work['description'])
        self.assertIn('UNREAD_PARENT_MEANING',description['delivery'])
        binding=worker.capture(state,op,h.owner.source);task=worker.task_data(state,op,binding)
        self.assertEqual(task['work_obligation']['description'],work['description']);self.assertEqual(state,before)

    def test_foreign_or_changed_work_description_is_not_indexed(self):
        for invalid in ('meaning','paths','binding'):
            _,_,state,_,_=self.fixture();packet=self.packet(state,{'cost':1})
            if invalid=='meaning':packet['work_focus']['work']['description']+='A different operator requirement.'
            elif invalid=='paths':packet['work_focus']['work']['paths']=['foreign.css']
            else:packet['reference_binding_digest']='f'*64
            before=deepcopy(packet['work_focus'])
            self.assertEqual(workspace.prioritize_delivery(state,packet,'REASON')['work_focus'],before)

    def test_recent_actual_ranges_are_visible_before_whole_file_choices(self):
        _,_,state,_,_=self.fixture()
        from lion_studio.problem_recovery import frame
        ranges=[r['selection']for r in frame(state)['pinned_ranges']]
        choices=[{'path':'target.css','selection':'CURRENT_FILE'},*ranges]
        supplied={'source_selections':choices,'work_focus':{'work':deepcopy(state['goal_agenda']['obligations'][0])},'interfaces':{}}
        before=deepcopy(state);result=navigation.compact_packet(state,supplied)
        table=result['coordinate_table'];self.assertTrue(table['rows'])
        selected=[dict(zip(table['columns'],row))for row in table['rows']]
        target=next(row for row in selected if table['paths'][row['path_index']]=='target.css')
        self.assertIsNone(target['selection']);self.assertIsInstance(target['limit'],int)
        self.assertEqual(state,before);self.assertEqual(supplied['source_selections'],choices)

    def test_report_retains_every_explicit_reference_and_has_no_token_or_quality_guess(self):
        supplied={'goal':'literal','criteria':[{'id':'keep'}], 'task':'one step',
            'files':[{'path':'x.py','content':'x'*900}], 'refs':{'/input_context/data':'Ż🌌'*600},
            'construction_contract':{'rules':['Retain every rule.']}}
        before=deepcopy(supplied);report=worker.input_budget_report(supplied,{'characters':8500,'limit':7000})
        self.assertEqual(report['parts']['refs'],len(canonical(supplied['refs'])))
        self.assertEqual(report['transport'],{'characters':8500,'limit':7000})
        self.assertEqual(supplied,before);self.assertNotIn('quality_score',report);self.assertNotIn('token_count',report)

    def test_bound_root_alias_can_page_the_same_verified_value_with_digest_and_continuation(self):
        _,_,state,_,_=self.fixture();value={'text':'Łódź 🌌 and exact retained data. '*20}
        packet=self.packet(state,value);packet=workspace.prioritize_delivery(state,packet,'REASON')
        self.assertEqual(packet['latest_tool_result']['result']['root_ref'],'@read_root')
        limit=len(canonical(packet))+733-80
        def measure(candidate):
            size=len(canonical(candidate))
            return 'literal',{}, {'characters':size+733,'input_characters':size,'limit':limit}
        before=deepcopy(state);fitted=saas.fit_tool_window(state,packet,measure)
        self.assertIsNotNone(fitted);shown,rendered,receipt=fitted
        self.assertLessEqual(rendered[2]['characters'],limit)
        self.assertEqual(receipt['representation'],'JSON_TEXT')
        self.assertEqual(receipt['root_digest'],digest(value))
        owner=generation.work_reference_binding(state)['refs']['@delivery']+'/value'
        self.assertEqual(receipt['next_read']['pointer'],owner)
        text=shown['latest_tool_result']['result']['value']['text']
        self.assertTrue(canonical(value).startswith(text));self.assertTrue(text)
        self.assertEqual(state,before)
        state['context']['diagnostic']={'successor':'must not replace the captured read'}
        following=context.read(state,receipt['next_read'])
        self.assertEqual(following['value'],canonical(value)[receipt['next_offset']:
            receipt['next_offset']+receipt['next_read']['limit']])

    def test_foreign_root_alias_or_binding_never_gets_a_paging_continuation(self):
        for invalid in ('alias','binding'):
            _,_,state,_,_=self.fixture();packet=self.packet(state,{'text':'literal '*100})
            packet=workspace.prioritize_delivery(state,packet,'REASON')
            if invalid=='alias':packet['latest_tool_result']['result']['root_ref']='@unknown'
            else:packet['reference_binding_digest']='f'*64
            self.assertIsNone(saas.fit_tool_window(state,packet,lambda value:('literal',{},
                {'input_characters':9000,'characters':9000,'limit':7000})))

    def test_explicit_small_saas_task_uses_captured_range_and_retains_full_parent_policy(self):
        h,s,state,texts,op=self.fixture()
        found=next(r for r in state['observations']if r['operation']['capability']=='source.search'
            and r['result'].get('path')=='target.css')
        op['arguments']['sources']=[deepcopy(found['result']['matches'][0]['selection'])]
        op['arguments']['task']='Adapt this captured rule; preserve all other behavior.'
        state['pending']=op
        with patch.object(s,'_current'):call=s._prepare_call(state)
        self.assertNotIn('admission_failure',call);self.assertEqual(call['provider'],'SAAS')
        packet=prompt_data(call['prompt']);binding=call['worker_binding']
        self.assertEqual(packet['construction_contract'],state['context']['construction_contract'])
        self.assertEqual(packet['work_obligation']['description'],state['goal_agenda']['obligations'][0]['description'])
        self.assertEqual(packet['files'][0]['content'],found['result']['matches'][0]['content'])
        self.assertEqual([f['path']for f in binding['files']],['target.css'])
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertEqual(s.models.calls,[]);self.assertEqual(h.owner.source.read('target.css')['text'],texts['target.css'])


if __name__=='__main__':unittest.main()
