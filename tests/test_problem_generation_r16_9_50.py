"""Captured counterexamples and the shared work frontier, not model quality claims."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from lion_studio import problem_spans as spans,problem_generation as gen
from lion_studio import problem_agenda as agenda,problem_kernel as kernel,problem_worker as worker
from lion_studio import problem_reconnaissance as recon
from lion_studio.cognitive_prompt import cognitive_prompt,prompt_data
from lion_studio.store import digest
import test_problem_worker_port_r16_9_48 as fixtures


def approved_work_opinions(state):
    """Explicit controlled intermediate opinions for post-review fixtures."""
    from lion_studio import problem_work_review as review
    for work in state['goal_agenda']['obligations']:
        found=gen.attempt(state,work)
        if found and found['result'].get('status')=='PROPOSED' and not found['result'].get('needs'):
            review.retain(state,review.binding(state,work,found),{
                'verdict':'APPROVE','summary':'Controlled work-candidate opinion; no behavior proof.',
                'findings':[],'blocking_issues':[],'unverified':[]},call_id='controlled-work-review',provider='CONTROLLED')


class LiteralInputTests(unittest.TestCase):
    def files(self,content='// header\n'+'a'*850+'\nconst result=1;\n',offset=0):
        return [{'source_index':0,'path':'component.js','content':content,'start_offset':offset,
            'end_offset':offset+len(content),'new_file':False}]

    def test_exact_literal_crosses_display_span_without_a_model_coordinate_guess(self):
        files=self.files();literal=files[0]['content'][840:870]
        edits,receipt=spans.resolve_literal({'edits':[{'file':0,'match':literal,'replacement':'changed'}],'needs':[]},files)
        self.assertEqual(edits,{'component.js':[(840,870,'changed')]})
        self.assertEqual(receipt['policy'],spans.LITERAL_POLICY)

    def test_selected_window_and_file_are_a_real_scope_boundary(self):
        files=self.files('current input',offset=300);before=deepcopy(files)
        with self.assertRaisesRegex(ValueError,'NOT_UNIQUE_OR_ABSENT'):
            spans.resolve_literal({'edits':[{'file':0,'match':'text elsewhere','replacement':'x'}],'needs':[]},files)
        self.assertEqual(files,before)
        result,_=spans.resolve_literal({'edits':[{'file':0,'match':'input','replacement':'output'}],'needs':[]},files)
        self.assertEqual(result['component.js'],[(308,313,'output')])

    def test_ambiguous_literal_is_never_automatically_relocated(self):
        files=self.files('same\nsame\n')
        with self.assertRaises(spans.SpanBindingError) as raised:
            spans.resolve_literal({'edits':[{'file':0,'match':'same','replacement':'new'}],'needs':[]},files)
        self.assertEqual(raised.exception.diagnostic['selected_occurrences'],2)
        self.assertEqual(raised.exception.diagnostic['captured_match_offsets'],[0,5])

    def test_existing_empty_match_bool_index_mixed_ports_and_overlaps_are_rejected(self):
        files=self.files('abcdef')
        for edit in [{'file':0,'match':'','replacement':'rewrite'},
                {'file':True,'match':'abc','replacement':'x'},
                {'file':0,'span':0,'match':'abc','replacement':'x'}]:
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                spans.resolve_literal({'edits':[edit],'needs':[]},files)
        with self.assertRaisesRegex(ValueError,'OVERLAP'):
            spans.resolve_literal({'edits':[{'file':0,'match':'abc','replacement':'x'},
                {'file':0,'match':'bcd','replacement':'y'}],'needs':[]},files)

    def test_new_file_creation_and_no_change_are_distinct(self):
        files=self.files('');files[0]['new_file']=True
        result,_=spans.resolve_literal({'edits':[{'file':0,'match':'','replacement':'NEW'}],'needs':[]},files)
        self.assertEqual(result['component.js'],[(0,0,'NEW')])
        result,_=spans.resolve_literal({'edits':[{'file':0,'match':'abc','replacement':'abc'}],'needs':[]},self.files('abc'))
        self.assertEqual(result,{})

    def test_measured_and_invoked_v6_grammar_are_identical(self):
        import test_local_model_invocations_r16_9_2 as inv
        h=inv.LocalModelInvocationTests();h.setUp();self.addCleanup(h.doCleanups);h.context_tokens=8192
        files=self.files('const result=1;')
        prompt,_=cognitive_prompt(spans.LITERAL_INSTRUCTION,{'files':files},mission_id='mission',call_id='literal-worker',provider='LOCAL')
        h.response['choices']=[{'message':{'content':'{"edits":[],"needs":[]}'},'finish_reason':'stop'}]
        observed=h.bridge.invoke_model({**h.arguments('literal-worker'),'message':prompt,'instruction_profile':'SOURCE_WORKER_V6'})
        self.assertEqual(observed['status'],'COMPLETED')
        sent=h.generations()[0][2];measured=next(data for _,path,data in h.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        self.assertEqual(sent['response_format']['json_schema']['schema'],spans.literal_schema(files))


class ProgramVersionTests(unittest.TestCase):
    def service(self):
        import test_problem_loop_r16_9_24 as loop
        h=loop.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        return h.service([])

    def test_new_coordination_policy_is_explicit_and_bound_to_admitted_program(self):
        from lion_studio.problem_solving import program_input_digest
        service=self.service()
        run=service.prepare({'id':'new-generation','description':'Generate the requested artifact','acceptance_policy':agenda.POLICY,
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1','coordination_policy':gen.POLICY})['run']
        self.assertEqual(run['coordination_policy'],gen.POLICY)
        self.assertEqual(run['program']['binding']['criteria_digest'],program_input_digest(run))
        previous=run['program']['binding']['criteria_digest'];run.pop('coordination_policy')
        self.assertNotEqual(program_input_digest(run),previous)

    def test_earlier_client_protocol_keeps_its_original_owner_projection(self):
        service=self.service()
        run=service.prepare({'id':'earlier-client','description':'Generate the requested artifact','acceptance_policy':agenda.POLICY,
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1'})['run']
        self.assertNotIn('coordination_policy',run);self.assertFalse(gen.enabled(run))

    def test_unknown_coordination_protocol_is_not_silently_reinterpreted(self):
        service=self.service()
        with self.assertRaisesRegex(ValueError,'PROBLEM_COORDINATION_POLICY'):
            service.prepare({'id':'unknown-generation','description':'Generate the requested artifact','acceptance_policy':agenda.POLICY,
                'planning_review_policy':'MODEL_PLAN_REVIEW_V1','coordination_policy':'unknown'})

    def test_saas_source_group_choice_is_not_displayed_as_an_output_array(self):
        import test_problem_final_prompt_budget_r16_9_32 as budget
        h=budget.FinalPromptBudgetTests('runTest');self.addCleanup(h.doCleanups)
        _,service,_,state=h.start()
        call=service._prepare_call(state);data=prompt_data(call['prompt'])
        source=data['interfaces']['goal.plan']['source*']
        self.assertIsInstance(source,dict);self.assertEqual(source['oneOf'][1],{'type':'null'})
        self.assertEqual(source['oneOf'][0]['work*']['type'],'array')
        self.assertIn('paths*',source['oneOf'][0]['work*']['items'])

    def test_initial_role_keeps_discovered_ids_and_the_actual_plan_prerequisite(self):
        from lion_studio.problem_tools import action_response_schema
        service=self.service()
        state=service.prepare({'id':'discovery-controls','description':'Create the requested new file',
            'acceptance_policy':agenda.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'coordination_policy':gen.POLICY})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        operation={'capability':'capability.discover','arguments':{'id':'source.worker'}}
        kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:capability.discover')
        _,data,_=service._cognitive_input(state,purpose='REASON',provider='LOCAL',instruction='',data={})
        self.assertIn('source.worker',data['operation_subjects']['discovered_capability_ids'])
        schema=action_response_schema(worker_code=True,strict_carrier=True,focus_ids=data['focus_ids'],
            allowed_ids=data['allowed_action_ids'],initial_plan_binding=data['initial_plan_binding'],
            operation_subjects=data['operation_subjects'])
        # Intake already receives every admitted interface. Previously seen
        # catalog IDs survive, but rediscovery is not a planning prerequisite.
        self.assertNotIn('capability.discover',data['allowed_action_ids'])
        self.assertNotIn('source.worker',data['allowed_action_ids'])
        self.assertTrue(any(r['properties']['capability']['enum']==['goal.plan']
            for r in schema['properties']['operation']['oneOf']))
        _,saas,_=service._cognitive_input(state,purpose='REASON',provider='SAAS',instruction='',data={},representation_level=8)
        self.assertEqual(saas['latest_observation']['current_admission'],'PLAN_REQUIRED')
        self.assertEqual(saas['latest_observation']['next'],'goal.plan')
        self.assertNotIn('UNREAD_CATALOG',saas['latest_observation'].get('delivery',''))


class GenerationFrontierTests(unittest.TestCase):
    def state(self):
        h=fixtures.WorkerPortTests('runTest');self.addCleanup(h.doCleanups)
        holder,fixture,state,tools=h.fixture();state['coordination_policy']=gen.POLICY
        first=state['goal_agenda']['obligations'][0]
        kernel.observe(state,{'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':first['id']},
            'work_obligation_digest':digest(first)}, {'status':'PROPOSED','needs':[],'changed_paths':['a.py']},
            observer='deterministic:worker_patch_binding')
        approved_work_opinions(state)
        op={'capability':'source.read','arguments':{'path':'b.py'}}
        kernel.observe(state,op,tools.run(state,op),observer='deterministic:source.read')
        return fixture,state,tools

    def operation(self,state,key):
        work=next(r for r in state['goal_agenda']['obligations'] if r['id']==key)
        return {'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':key,
            'sources':[{'path':work['paths'][0],'selection':'CURRENT_FILE'}]},'work_obligation_digest':digest(work)}

    def test_source_availability_and_failed_attempt_have_one_unambiguous_view(self):
        _,state,_=self.state();op=self.operation(state,'b')
        kernel.observe(state,op,{'status':'FAILED','reason':'Exact patch not bound'},observer='deterministic:worker_patch_binding')
        before=deepcopy(state);row=next(r for r in agenda.view(state)['obligations'] if r['id']=='b')
        self.assertEqual(row['availability_status'],'PROPOSED')
        self.assertEqual(row['status'],'NEEDS_REPAIR')
        self.assertEqual(gen.focus(state)['work']['id'],'b')
        self.assertEqual(next(r for r in recon.construction_frontier(state)['work'] if r['obligation_id']=='b')['status'],'NEEDS_REPAIR')
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state,before)

    def test_reading_a_file_is_not_a_delivered_implementation(self):
        _,state,_=self.state()
        row=next(r for r in agenda.view(state)['obligations'] if r['id']=='b')
        self.assertEqual(row['status'],'READY_TO_IMPLEMENT')
        self.assertEqual(row['availability_status'],'PROPOSED')
        self.assertFalse(agenda.view(state)['ready_for_review'])

    def test_one_patch_does_not_complete_sibling_work_on_the_same_files(self):
        _,state,_=self.state();second=deepcopy(state['goal_agenda']['obligations'][1]);second['paths']=['a.py']
        agenda.revise(state,{'reason':'The second independent behavior uses the same source',
            'obligations':[second]})
        rows={r['id']:r for r in agenda.view(state)['obligations']}
        self.assertEqual(rows['a']['status'],'PROPOSED')
        self.assertEqual(rows['b']['availability_status'],'PROPOSED')
        self.assertEqual(rows['b']['status'],'READY_TO_IMPLEMENT')
        self.assertEqual(gen.focus(state)['work']['id'],'b')
        self.assertTrue(recon.construction_missing(state,'code'));self.assertFalse(agenda.closure(state)['ready'])

    def test_proposed_work_with_missing_behavior_keeps_a_focused_repair_packet(self):
        _,state,_=self.state();op=self.operation(state,'b')
        kernel.observe(state,op,{'status':'PROPOSED','needs':[]},observer='deterministic:worker_patch_binding')
        approved_work_opinions(state)
        selected=gen.focus(state);self.assertEqual(selected['mode'],'EVIDENCE_REPAIR')
        self.assertEqual(selected['evidence']['id'],'proof')
        before=deepcopy(state);data=gen.packet(state,{},'SAAS',selected)
        index=data['work_focus']['works']
        self.assertEqual({state['goal_agenda']['obligations'][r[0]]['id'] for r in index['rows']},{'a','b'})
        self.assertIn('INDEX_ONLY',index['delivery'])
        self.assertIn('agenda_index is not a tool id',data['interfaces']['source.worker']['obligation_id*'])
        self.assertEqual(data['goal'],state['goal']);self.assertEqual(state,before)
        self.assertFalse(agenda.closure(state)['ready'])

    def test_old_programs_keep_their_original_projection(self):
        _,state,_=self.state();state.pop('coordination_policy');op=self.operation(state,'b')
        kernel.observe(state,op,{'status':'FAILED','reason':'Old failure'},observer='deterministic:worker_patch_binding')
        self.assertEqual(next(r for r in agenda.view(state)['obligations'] if r['id']=='b')['status'],'PROPOSED')
        self.assertIsNone(gen.focus(state))

    def test_unrelated_candidate_change_does_not_answer_a_work_input_need(self):
        _,state,_=self.state();op=self.operation(state,'b')
        result={'status':'NO_CHANGES_PROPOSED','needs':['Need exact implementation input in b.py']}
        kernel.observe(state,op,result,observer='deterministic:worker_patch_binding')
        worker.retain_input_need(state,op,result,'call-b')
        initial=deepcopy(worker.input_need(state,'b'));self.assertTrue(initial)
        state['artifacts']['code']['value']['changes'][0]['content']='VALUE=999\n'
        self.assertEqual(worker.input_need(state,'b'),initial)
        self.assertEqual(next(r for r in agenda.view(state)['obligations'] if r['id']=='b')['status'],'NEEDS_INPUT')

    def test_exact_file_need_does_not_offer_directory_listing_and_keeps_directory_types(self):
        _,state,_=self.state();op=self.operation(state,'b')
        result={'status':'NO_CHANGES_PROPOSED','needs':['b.py']}
        kernel.observe(state,op,result,observer='deterministic:worker_patch_binding')
        worker.retain_input_need(state,op,result,'needs-b')
        data=gen.packet(state,{},'LOCAL',gen.focus(state))
        self.assertNotIn('source.discover',data['allowed_action_ids'])
        self.assertIn('source.read',data['allowed_action_ids'])
        self.assertIn('source_directory_choices',data)
        self.assertNotIn('b.py',[r['path'] for r in data['source_directory_choices']])

    def test_exact_missing_input_is_not_cleared_by_an_overlapping_sibling_patch(self):
        _,state,_=self.state()
        work=next(row for row in state['goal_agenda']['obligations'] if row['id']=='b')
        work['paths']=['a.py','b.py']
        op=self.operation(state,'b');result={'status':'NO_CHANGES_PROPOSED','needs':['b.py']}
        kernel.observe(state,op,result,observer='deterministic:worker_patch_binding')
        worker.retain_input_need(state,op,result,'exact-b')
        before=deepcopy(worker.input_need(state,'b'))
        self.assertEqual(before['requested_paths'],['b.py'])
        state['artifacts']['code']['value']['changes'][0]['content']='VALUE=999\n'
        self.assertEqual(worker.input_need(state,'b'),before)
        state['knowledge_ledger']['roots']['new-b']={'root_ref':'b.py','kind':'RANGE','ranges':[[50,100]],'fields':[],'values':[]}
        self.assertIsNone(worker.input_need(state,'b'))

    def test_fresh_relevant_source_acquisition_changes_only_that_need_basis(self):
        _,state,_=self.state();op=self.operation(state,'b')
        result={'status':'NO_CHANGES_PROPOSED','needs':['Need more of b.py']}
        kernel.observe(state,op,result,observer='deterministic:worker_patch_binding');worker.retain_input_need(state,op,result,'call-b')
        self.assertIsNotNone(worker.input_need(state,'b'))
        state['knowledge_ledger']['roots']['new-b']={'root_ref':'b.py','kind':'RANGE','ranges':[[50,100]],'fields':[],'values':[]}
        self.assertIsNone(worker.input_need(state,'b'))
        self.assertEqual(next(r for r in agenda.view(state)['obligations'] if r['id']=='b')['status'],'READY_TO_IMPLEMENT')

    def test_saas_focus_retains_full_operator_input_and_the_actual_work_failure(self):
        _,state,_=self.state();op=self.operation(state,'b')
        kernel.observe(state,op,{'status':'FAILED','reason':'Exact patch failed'},observer='deterministic:worker_patch_binding')
        selected=gen.focus(state);before=deepcopy(state)
        value=gen.packet(state,{'budget_remaining':{'steps':10}},'SAAS',selected)
        self.assertEqual(value['goal'],state['goal'])
        self.assertEqual(value['input_context']['operator_context'],state['context'].get('operator_context',{}))
        self.assertEqual(value['reference_frame']['criteria'],state['criteria'])
        self.assertEqual(value['work_focus']['work'],state['goal_agenda']['obligations'][1])
        self.assertEqual(value['work_attempt']['result']['reason'],'Exact patch failed')
        self.assertLess(len(json.dumps(value)),7000);self.assertEqual(state,before)

    def test_navigation_is_a_static_index_not_read_coverage(self):
        value=gen.navigation("panel.addEventListener('click',f);\nswitch(x){case 'collapse':break;}\n",'component.js')
        self.assertEqual(value['kind'],'LEXICAL_CANDIDATES_NOT_AST')
        self.assertEqual([r['line'] for r in value['items']],[1,2])
        self.assertIn('NOT_BEHAVIOR_PROOF',value['qualification'])
        value=gen.navigation('def real(value):\n    return value + 1\n','module.py')
        self.assertEqual(value['kind'],'PYTHON_AST');self.assertEqual(value['items'][0]['end_line'],2)

    def test_large_automatic_navigation_never_replaces_the_literal_selected_source(self):
        _,state,_=self.state()
        index=gen.navigation('\n'.join('function declared'+str(i)+'(){}' for i in range(100)),'b.js')
        content='EXACT_SELECTED_SOURCE_'*180
        observed=kernel.observe(state,{'capability':'source.read','arguments':{'path':'b.js'}},
            {'status':'OBSERVED','path':'b.js','content':content,'source_navigation':index},observer='deterministic:source.read')
        before=deepcopy(observed)
        value=recon.latest_delivery(state)
        self.assertEqual(value['result']['content'],content)
        self.assertFalse(value['result']['source_navigation']['complete'])
        self.assertLess(len(json.dumps(value['result']['source_navigation'])),900)
        self.assertEqual(value['result']['source_navigation']['read'],'/observations/'+observed['id']+'/result/source_navigation')
        self.assertEqual(observed,before)

    def test_failure_index_points_to_the_original_case_not_a_filtered_offset(self):
        _,state,_=self.state()
        kernel.observe(state,self.operation(state,'b'),{'status':'PROPOSED','needs':[]},observer='deterministic:worker_patch_binding')
        approved_work_opinions(state)
        observed=kernel.observe(state,{'capability':'source.check','arguments':{'artifact_id':'code'}},
            {'status':'FAIL','artifact_id':'code','artifact_digest':digest(state['artifacts']['code']),
             'behavior':{'status':'FAIL','cases':[{'case':'preserved','status':'PASS'},
                {'case':'requested-behavior','status':'FAIL','actual':'not implemented'}]}},observer='deterministic:source.check')
        selected=gen.focus(state);self.assertEqual(selected['mode'],'EVIDENCE_REPAIR')
        value=gen.packet(state,{},'SAAS',selected)['candidate_observation']
        self.assertEqual(value['failed_case_count'],1)
        failure=value['failed_case_index'][0]
        self.assertEqual(value['read']+value['failed_case_read_suffix'].format(index=failure['index']),
            '/observations/'+observed['id']+'/result/behavior/cases/1')
        self.assertEqual(value['failed_case_index'][0]['case'],'requested-behavior')

    def test_model_selected_work_read_survives_without_a_duplicate_sibling_plan(self):
        from lion_studio import problem_context
        _,state,_=self.state()
        kernel.observe(state,self.operation(state,'b'),{'status':'PROPOSED','needs':[]},observer='deterministic:worker_patch_binding')
        approved_work_opinions(state)
        args={'pointer':'/problem/goal_agenda/obligations/1','limit':1500}
        actual=problem_context.read(state,args)
        kernel.observe(state,{'capability':'context.read','arguments':args},actual,observer='deterministic:context.read')
        before=deepcopy(state);value=gen.packet(state,{},'SAAS',gen.focus(state))
        self.assertEqual(value['latest_tool_result']['result']['value'],state['goal_agenda']['obligations'][1])
        self.assertEqual(value['work_focus']['selected_work_from'],'latest_tool_result.result.value')
        self.assertEqual(value['goal'],state['goal']);self.assertEqual(state,before)
        self.assertFalse(agenda.closure(state)['ready'])

    def test_partial_work_field_page_does_not_claim_the_work_meaning_is_delivered(self):
        from lion_studio import problem_context
        _,state,_=self.state()
        kernel.observe(state,self.operation(state,'b'),{'status':'PROPOSED','needs':[]},observer='deterministic:worker_patch_binding')
        approved_work_opinions(state)
        args={'pointer':'/problem/goal_agenda/obligations/1','limit':1}
        actual=problem_context.read(state,args)
        kernel.observe(state,{'capability':'context.read','arguments':args},actual,observer='deterministic:context.read')
        value=gen.packet(state,{},'SAAS',gen.focus(state))
        self.assertEqual(value['latest_tool_result']['result']['value'],actual['value'])
        self.assertFalse(value['latest_tool_result']['result']['cursor']['complete'])
        self.assertNotIn('selected_work_from',value['work_focus'])
        self.assertIn('INDEX_ONLY',value['work_focus']['works']['delivery'])

    def test_evidence_projection_keeps_every_selected_literal_source_byte(self):
        _,state,_=self.state()
        kernel.observe(state,self.operation(state,'b'),{'status':'PROPOSED','needs':[]},observer='deterministic:worker_patch_binding')
        approved_work_opinions(state)
        supplied=gen.packet(state,{},'LOCAL',gen.focus(state))
        literal='FULL_LITERAL_SOURCE_'*220
        supplied['latest_tool_result']={'capability':'source.read','read':'/observations/selected/result',
            'result':{'status':'OBSERVED','path':'b.py','content':literal,'next_read':{'path':'b.py','offset':len(literal)}}}
        before=deepcopy(supplied);value=gen.evidence_packet(state,supplied)
        self.assertEqual(value['latest_tool_result']['result']['content'],literal)
        self.assertEqual(value['latest_tool_result']['result']['next_read'],before['latest_tool_result']['result']['next_read'])
        self.assertEqual(supplied,before);self.assertFalse(agenda.closure(state)['ready'])

    def test_array_projection_unambiguously_requires_a_json_array(self):
        from lion_studio.problem_recovery import compact_schema
        value=compact_schema({'type':'array','items':{'type':'string'},'minItems':0,'maxItems':8})
        self.assertEqual(value,{'type':'array','items':'string','count':[0,8]})
        self.assertEqual(value['type'],'array','Bounds metadata is not a response object template')

    def test_one_selectable_file_cannot_generate_a_duplicate_batch(self):
        from lion_studio.problem_tools import action_response_schema
        schema=worker.constrain_selection_grammar(action_response_schema(worker_code=True,allowed_ids=['source.worker']),
            {'worker_source_inventory':[{'path':'only.css','file_characters':40}],
             'known_source_paths':['only.css'],'source_destination_paths':['only.css'],
             'source_work_bindings':[{'artifact_id':'code','obligation_id':'style','paths':['only.css','large.js']}]})
        option=schema['properties']['operation']['oneOf'][0]
        self.assertEqual(option['properties']['arguments']['properties']['sources']['maxItems'],1)


    def test_worker_feedback_is_correlated_to_work_not_the_last_global_failure(self):
        _,state,_=self.state();op=self.operation(state,'b')
        kernel.observe(state,op,{'status':'FAILED','reason':'B exact input failed'},observer='deterministic:worker_patch_binding')
        for _ in range(6):
            kernel.observe(state,{'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':'a'}},
                {'status':'FAILED','reason':'A unrelated patch failed'},observer='deterministic:worker_patch_binding')
        op['arguments']['task']='Repair B using its exact input'
        data=worker.task_data(state,op,{'files':[],'work_obligation':state['goal_agenda']['obligations'][1]})
        self.assertIn('B exact input failed',json.dumps(data['feedback']))
        self.assertNotIn('A unrelated patch failed',json.dumps(data['feedback']))


class ObservedSurfaceTests(unittest.TestCase):
    def test_isolated_observer_returns_precise_errors_and_no_input_values(self):
        from pathlib import Path
        import shutil,subprocess
        root=Path(__file__).resolve().parents[1]
        script=r"""
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const body={querySelectorAll:()=>nodes},rect=()=>({x:10,y:20,width:100,height:30});
const node=(tag,id,label='')=>({tagName:tag,id,textContent:label,value:'NEVER_RETURN_THIS',parentElement:body,
getAttribute:()=>null,getBoundingClientRect:rect});
const nodes=[node('BUTTON','real-button','Real action'),node('INPUT','private-input')];
const document={body,querySelectorAll:s=>nodes.filter(n=>'#'+n.id===s)};
const context=vm.createContext({document,CSS:{escape:x=>x},getComputedStyle:()=>({display:'block',visibility:'visible',opacity:'1'})});
vm.runInContext(fs.readFileSync('src/lion_studio/data/declarative-ui-observer.js','utf8'),context);
const api=context.__lionUI,failed=api.dispatch('point',['#invented-button']);
assert.equal(failed.ok,false);assert(failed.error.reason.includes('exactly one element: #invented-button'));
assert.equal(api.dispatch('__proto__',[]).ok,false);
const result=api.dispatch('landmarks',[]);assert(result.ok);assert(result.value.complete);
assert.equal(result.value.items[0].selector,'#real-button');assert.equal(result.value.items[0].label,'Real action');
assert(!JSON.stringify(result).includes('NEVER_RETURN_THIS'));
console.log('PASS');
"""
        value=subprocess.run([shutil.which('node'),'-e',script],cwd=root,capture_output=True,text=True,timeout=20)
        self.assertEqual(value.returncode,0,value.stderr);self.assertEqual(value.stdout.strip(),'PASS')

    def test_surface_index_is_an_explicit_read_without_acceptance_or_write(self):
        value={'schema':'lion.observed-ui-landmarks/v1','phase':'INITIAL_DOM','total':50,'complete':True,
            'items':[{'selector':'#actual-'+str(i),'label':'Actual visible element '*10,'visible':True} for i in range(50)],
            'qualification':'OBSERVED_DOM_INDEX;NO_ACTION_OR_ACCEPTANCE_PROOF'}
        before=deepcopy(value);projection=gen.surface_view(value,'/observations/native/result/behavior/surface_observation')
        self.assertEqual(projection['total'],50);self.assertFalse(projection['complete'])
        self.assertEqual(projection['items'][0],value['items'][0]);self.assertLess(len(json.dumps(projection)),1200)
        self.assertEqual(value,before);self.assertIn('NO_ACTION_OR_ACCEPTANCE_PROOF',projection['qualification'])



class DiagnosticCandidateTests(unittest.TestCase):
    def candidate(self):
        import test_problem_verification_design_r16_9_29 as design
        h=design.VerificationDesignTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        service,state=h.candidate();state['coordination_policy']=gen.POLICY
        from lion_studio.problem_solving import PLAN_REVIEW_POLICY,program_input_digest,semantic_projection
        state['planning_review_policy']=PLAN_REVIEW_POLICY
        plan=state['goal_agenda']['plan_digest']
        state['model_plan_reviews']={plan:{'plan_digest':plan,'epistemic_class':'INFER',
            'authority_effect':'NONE','execution_effect':'NONE','verdict':'ACCEPT'}}
        state['program']['binding']['criteria_digest']=program_input_digest(state)
        work=state['goal_agenda']['obligations'][0]
        operation={'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':work['id']},
            'work_obligation_digest':digest(work)}
        kernel.observe(state,operation,{'status':'FAILED','reason':'Incomplete implementation'},observer='deterministic:worker_patch_binding')
        state['semantic_cloud']=semantic_projection(state)
        return service,state

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_incomplete_work_can_be_observed_without_binding_completion(self,_provider):
        service,state=self.candidate();before=deepcopy(state['artifacts'])
        self.assertIsNone(service._verification_call(state))
        call=service._verification_call(state,diagnostic=True)
        self.assertEqual(call['role'],'Obserwator roboczego kandydata')
        data=prompt_data(call['prompt']);self.assertTrue(data['verification_focus']['diagnostic_only'])
        from lion_studio.problem_tools import action_response_schema
        schema=action_response_schema(allowed_ids=data['allowed_action_ids'],verification_focus=data['verification_focus'])
        operation=next(row for row in schema['properties']['operation']['oneOf']
            if row['properties']['capability']['enum']==['source.check'])
        self.assertNotIn('obligation_ids',operation['properties']['arguments']['properties'])
        self.assertNotIn('obligation_ids',operation['properties']['arguments']['required'])
        self.assertEqual(state['artifacts'],before);self.assertFalse(agenda.closure(state)['ready'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_positive_diagnostic_is_not_goal_evidence_or_publication(self,_provider):
        import test_problem_verification_repair_r16_9_30 as repair
        service,state=self.candidate();h=repair.VerificationRepairTests('runTest')
        config=h.configuration(corrected=True)
        import test_problem_loop_r16_9_24 as loop
        operation=loop.brief('source.check',{'artifact_id':'code',
            'behavior_provider':'DECLARATIVE_UI_NATIVE_BROWSER_V1','configuration':config})
        self.assertIsNotNone(kernel.reserve(state,operation))
        with patch('lion_studio.problem_verifiers.verify',return_value=h.behavior(state,config,'PASS')):
            state=service._operate(state)['run']
        observed=next(row for row in reversed(state['observations']) if row['operation']['capability']=='source.check')
        self.assertEqual(observed['result']['status'],'PASS')
        self.assertNotIn('goal_evidence_binding',observed['operation'])
        self.assertFalse(state['goal_agenda'].get('behavior_bindings'))
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')
        value=gen.packet(state,{},'SAAS',gen.focus(state))
        self.assertEqual(value['candidate_observation']['behavior_status'],'PASS')
        self.assertIsNone(service._verification_call(state,diagnostic=True),'An answered probe returns to implementation')

    def test_old_program_does_not_acquire_the_new_probe_path(self):
        service,state=self.candidate();state.pop('coordination_policy')
        self.assertIsNone(service._verification_call(state,diagnostic=True))

    def test_legacy_checker_receipt_is_bound_once_and_returns_control_to_work(self):
        from lion_studio import problem_verifiers as verifiers
        service,state=self.candidate();key='CONTROLLED_LEGACY_OBSERVER'
        response={'status':'FAIL','cases':[],'findings':['Controlled observed failure']}
        calls=[]
        def observe(run,config):calls.append(deepcopy(run));return deepcopy(response)
        owner={key:{'description':{'purpose':'Controlled negative observer'},
            'configuration_schema':{'type':'object'},'supports':lambda run:True,'verify':observe}}
        changes=[{**row,'expected_sha256':state['candidate_source_bases']['code'][row['path']]}
            for row in state['artifacts']['code']['value']['changes']]
        with patch.object(verifiers,'providers',return_value=owner):
            result=verifiers.verify(state,service.o.source,changes,key,{})
            self.assertEqual(result['source_pins_digest'],digest(calls[0]['source_pins']))
            self.assertEqual(result['status'],'FAIL');self.assertEqual(response.keys(),{'status','cases','findings'})
            self.assertEqual(verifiers.verify(state,service.o.source,changes,key,{}),result)
            self.assertEqual(len(calls),1)
            kernel.observe(state,{'capability':'source.check','arguments':{'artifact_id':'code',
                'behavior_provider':key,'configuration':{}}},
                {'status':'FAIL','artifact_id':'code','artifact_digest':digest(state['artifacts']['code']),
                    'behavior':result},observer='deterministic:source.check')
            self.assertIsNone(service._verification_call(state,diagnostic=True))
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_foreign_checker_input_binding_is_rejected_before_cache(self):
        from lion_studio import problem_verifiers as verifiers
        service,state=self.candidate();key='CONTROLLED_FOREIGN_OBSERVER'
        owner={key:{'description':{},'configuration_schema':{'type':'object'},'supports':lambda run:True,
            'verify':lambda run,config:{'status':'PASS','source_pins_digest':'foreign'}}}
        with patch.object(verifiers,'providers',return_value=owner),self.assertRaisesRegex(ValueError,'SOURCE_RECEIPT_MISMATCH'):
            verifiers.verify(state,service.o.source,[],key,{})
        self.assertFalse(state.get('behavior_receipts'));self.assertFalse(agenda.closure(state)['ready'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_bound_failure_returns_to_solver_instead_of_redesigning_the_same_test(self,_provider):
        import test_problem_verification_repair_r16_9_30 as repair
        service,state=self.candidate();work=state['goal_agenda']['obligations'][0]
        kernel.observe(state,{'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':work['id']},
            'work_obligation_digest':digest(work)}, {'status':'PROPOSED','needs':[]},observer='deterministic:worker_patch_binding')
        approved_work_opinions(state)
        service._save(state)
        h=repair.VerificationRepairTests('runTest');state,observed=h.check(service,state,h.configuration(corrected=True),'FAIL')
        before=deepcopy(state);calls=state['model_calls']
        self.assertEqual(next(row for row in agenda.view(state)['obligations'] if row['id']=='click')['status'],'FAIL')
        self.assertIsNone(service._verification_call(state))
        self.assertEqual(state['model_calls'],calls);self.assertEqual(state,before)
        call=service._prepare_call(state)
        self.assertEqual(call['role'],'Diagnosta nieudanego sprawdzenia')
        data=prompt_data(call['prompt'])
        self.assertEqual(data['verification_failure_focus']['observation_refs'],[observed['id']])
        self.assertIn('source.worker',data['allowed_action_ids'])
        self.assertIn('goal.revise',data['allowed_action_ids'])
        self.assertNotIn('source.check',data['allowed_action_ids'])
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_explicit_test_requirement_revision_keeps_the_old_failure_and_allows_new_design(self,_provider):
        import test_problem_verification_repair_r16_9_30 as repair
        service,state=self.candidate();work=state['goal_agenda']['obligations'][0]
        kernel.observe(state,{'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':work['id']},
            'work_obligation_digest':digest(work)}, {'status':'PROPOSED','needs':[]},observer='deterministic:worker_patch_binding')
        approved_work_opinions(state)
        service._save(state)
        h=repair.VerificationRepairTests('runTest');state,observed=h.check(service,state,h.configuration(corrected=True),'FAIL')
        self.assertIsNone(service._verification_call(state))
        requirement=deepcopy(state['goal_agenda']['obligations'][1]);requirement['description']='Observe actual output text after the click; keep the full requested behavior'
        agenda.revise(state,{'reason':'The model-selected property was wrong; retain the counterexample and correct its test contract',
            'obligations':[requirement]})
        self.assertIsNotNone(service._verification_call(state))
        self.assertIn(observed['id'],[row['id'] for row in state['observations']])
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
