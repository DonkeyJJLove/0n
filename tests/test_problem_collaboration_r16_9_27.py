"""Cross-file continuity, actual source-owner effects and review routing.

Model decisions here are controlled. Native live-model qualification is
separate; these cases do not pretend to measure reasoning quality.
"""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from lion_studio import problem_kernel as k, problem_worker as worker, problem_workspace as shared
from lion_studio.problem_tools import ProblemTools, catalog, action_response_schema, BLOCKED
from lion_studio.problem_solving import model_projection, saas_preflight
from lion_studio.problem_ranges import select, search
from lion_studio.cognitive_prompt import cognitive_prompt, prompt_data
from lion_studio.communication_contracts import validate
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as f


class CollaborationTests(unittest.TestCase):
    def fixture(self):
        value=f.ProblemLoopTests();value.setUp();self.addCleanup(value.doCleanups);return value

    def source(self, files=None):
        fixture=self.fixture();state=k.create('shared','Implement the complete operator goal',{},catalog())
        state['source_workflow']={'policy':shared.POLICY,'artifact_id':None};tools=ProblemTools(fixture.owner.source)
        for path,content in (files or {'logic.py':'value = 1\n'}).items():
            (fixture.root/path).write_bytes(content.encode())
            tools.run(state,{'capability':'source.read','arguments':{'path':path}})
        return fixture,state,tools

    def task(self,path='logic.py',key='code',start=1,end=1,completion='CONTINUE'):
        return {'capability':'source.worker','arguments':{'artifact_id':key,'provider':'LOCAL',
            'task':'Implement the missing behavior while retaining earlier changes.', 'completion':completion,
            'sources':[{'path':path,'start_line':start,'end_line':end}]}}

    def patch(self,state,tools,old,new,path='logic.py',key='code'):
        op=self.task(path,key);binding=worker.capture(state,op,tools.source)
        return worker.accept(state,op,binding,json.dumps({'changes':[{'source_index':0,'old_text':old,'new_text':new}]}),tools)

    def test_first_success_binds_one_candidate_and_later_steps_preserve_it(self):
        fixture,state,tools=self.source({'logic.py':'value = 1\n','theme.css':'.panel{width:100px;color:red}\n'})
        self.patch(state,tools,'value = 1','value = 2')
        self.patch(state,tools,'width:100px','width:200px','theme.css')
        self.assertEqual(state['source_workflow']['artifact_id'],'code')
        self.assertEqual(len(state['artifacts']),1)
        rows=state['artifacts']['code']['value']['changes']
        self.assertEqual([c['path'] for c in rows],['logic.py','theme.css'])
        self.assertEqual(rows[0]['content'],'value = 2\n');self.assertIn('color:red',rows[1]['content'])
        self.assertEqual((fixture.root/'logic.py').read_text(),'value = 1\n')

    def test_relabelled_worker_is_rejected_before_inference_or_candidate_mutation(self):
        fixture,state,tools=self.source();self.patch(state,tools,'value = 1','value = 2');before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'continue artifact_id=code'):
            worker.capture(state,self.task(key='new-label'),tools.source)
        self.assertEqual(state,before);self.assertEqual((fixture.root/'logic.py').read_text(),'value = 1\n')

    def test_direct_source_batch_cannot_fork_bound_working_candidate(self):
        _,state,tools=self.source();self.patch(state,tools,'value = 1','value = 2')
        with self.assertRaisesRegex(ValueError,'WORKING_CANDIDATE_ID'):
            tools.run(state,{'capability':'artifact.propose','arguments':{'id':'fresh','kind':'SOURCE_CHANGES',
                'value':{'changes':[{'path':'logic.py','content':'value = 9\n'}]}}})
        self.assertNotIn('fresh',state['artifacts'])

    def test_failed_first_worker_does_not_bind_a_phantom_candidate(self):
        _,state,tools=self.source({'logic.py':'value = 1\n# 1\n'})
        op=self.task(end=2);binding=worker.capture(state,op,tools.source)
        with self.assertRaises(ValueError):
            worker.accept(state,op,binding,json.dumps({'changes':[{'source_index':0,'old_text':'1','new_text':'2'}]}),tools)
        self.assertIsNone(state['source_workflow']['artifact_id']);self.assertFalse(state['artifacts'])

    def test_critic_obligations_survive_unrelated_reads_and_reach_builder_exactly(self):
        _,state,tools=self.source();self.patch(state,tools,'value = 1','value = 2')
        review={'verdict':'REJECT','summary':'Implement the missing second behavior',
            'blocking_issues':['Keep the working first behavior. '+('ż'*1500)],
            'unverified':['Observe both normal and exceptional paths.'],'findings':['First feature is correct.']}
        state['last_review']={'call_id':'critic-1','provider':'SAAS','candidate_digest':digest(state['artifacts']['code']),'value':review}
        for i in range(6):k.observe(state,{'capability':'context.read','arguments':{}},{'status':'OBSERVED','value':i},observer='deterministic:read')
        op=self.task();data=worker.task_data(state,op,worker.capture(state,op,tools.source))
        self.assertEqual(data['review_feedback']['blocking_issues'],review['blocking_issues'])
        self.assertEqual(data['review_feedback']['unverified'],review['unverified'])
        self.assertEqual(model_projection(state)['review_feedback'],data['review_feedback'])
        self.assertEqual(data['files'][0]['content'],'value = 2\n')
        self.assertEqual(data['source_workspace']['artifact_id'],'code')
        self.assertTrue(data['review_feedback']['applies_to_current_bytes'])
        self.patch(state,tools,'value = 2','value = 3')
        self.assertFalse(shared.feedback(state)['applies_to_current_bytes'])
        self.assertEqual(shared.feedback(state)['blocking_issues'],review['blocking_issues'])

    def test_continue_then_review_two_files_materializes_one_complete_candidate(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n');(fixture.root/'theme.css').write_text('.panel{width:100px}\n')
        proposals=[f.brief('source.read',{'path':'logic.py'}),
            f.brief('source.worker',self.task()['arguments']),{'changes':[{'source_index':0,'old_text':'value = 1','new_text':'value = 2'}]},
            f.brief('source.read',{'path':'theme.css'}),
            f.brief('source.worker',self.task('theme.css',completion='REVIEW')['arguments']),
            {'changes':[{'source_index':0,'old_text':'width:100px','new_text':'width:200px'}]}]
        service=fixture.service(proposals);run=fixture.execute(service,goal='Change both requested values, preserve all other code.')
        self.assertEqual(run['state'],'RESULT_READY');self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(sum(c['purpose']=='REVIEW' for c in fixture.models.calls),1)
        self.assertEqual(len(run['artifacts']),1);self.assertEqual(len(run['publication']['receipts']),2)
        self.assertEqual((fixture.root/'logic.py').read_text(),'value = 2\n')
        self.assertEqual((fixture.root/'theme.css').read_text(),'.panel{width:200px}\n')
        self.assertTrue(any(e['kind']=='DRAFT' for e in run['events']))
        self.assertFalse(run['goal_verified'],'Controlled critique cannot invent behavioral proof')

    def test_rejected_whole_goal_is_repaired_on_same_candidate_then_published(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n');(fixture.root/'theme.css').write_text('.panel{width:100px}\n')
        review={'verdict':'REJECT','summary':'The second file is still missing','findings':['First file is correct'],
            'blocking_issues':['Update the second file without discarding the first.'],'unverified':[]}
        proposals=[f.brief('source.read',{'path':'logic.py'}),f.brief('source.worker',self.task(completion='REVIEW')['arguments']),
            {'changes':[{'source_index':0,'old_text':'value = 1','new_text':'value = 2'}]},
            f.brief('source.read',{'path':'theme.css'}),f.brief('source.worker',self.task('theme.css',completion='REVIEW')['arguments']),
            {'changes':[{'source_index':0,'old_text':'width:100px','new_text':'width:200px'}]}]
        service=fixture.service(proposals,reviews=[review,{'verdict':'APPROVE','summary':'Both changes present','findings':[],
            'blocking_issues':[],'unverified':[]}]);run=fixture.execute(service,goal='Implement both changes')
        self.assertEqual(run['state'],'RESULT_READY');self.assertEqual(len(run['artifacts']),1)
        calls=[c for c in fixture.models.calls if c['purpose']=='SOURCE_WORKER']
        data=prompt_data(calls[1]['prompt']);self.assertEqual(data['review_feedback']['blocking_issues'],review['blocking_issues'])
        self.assertEqual(data['source_workspace']['paths'][0]['path'],'logic.py')
        self.assertEqual((fixture.root/'logic.py').read_text(),'value = 2\n');self.assertIn('width:200px',(fixture.root/'theme.css').read_text())

    def test_read_and_search_use_draft_coordinates_without_changing_original_pin(self):
        fixture,state,tools=self.source();self.patch(state,tools,'value = 1','value = 2\nother = 3')
        original=tools.run(state,{'capability':'source.read','arguments':{'path':'logic.py'}})
        draft=tools.run(state,{'capability':'source.read','arguments':{'path':'logic.py','artifact_id':'code'}})
        result=tools.run(state,{'capability':'source.search','arguments':{'path':'logic.py','artifact_id':'code','needle':'other'}})
        self.assertEqual(original['content'],'value = 1\n');self.assertEqual(draft['content'],'value = 2\nother = 3\n')
        self.assertEqual(result['matches'][0]['selection']['start_line'],2)
        self.assertEqual(original['sha256'],draft['sha256']);self.assertNotEqual(draft['draft_sha256'],draft['sha256'])
        self.assertEqual((fixture.root/'logic.py').read_text(),'value = 1\n')

    def test_literal_search_locates_late_minified_code_and_worker_can_patch_its_window(self):
        text='const filler="'+'x'*15000+'";function handler(){return 1;}\n'
        fixture,state,tools=self.source({'logic.js':text})
        op={'capability':'source.search','arguments':{'path':'logic.js','needle':'function handler'}}
        result=tools.run(state,op);k.observe(state,op,result,observer='deterministic:search')
        selected=result['matches'][0]['selection'];self.assertGreater(selected['offset'],10000)
        task=self.task('logic.js');task['arguments']['sources']=[selected]
        binding=worker.capture(state,task,tools.source)
        worker.accept(state,task,binding,json.dumps({'changes':[{'source_index':0,'old_text':'return 1','new_text':'return 2'}]}),tools)
        self.assertEqual(state['artifacts']['code']['value']['changes'][0]['content'],text.replace('return 1','return 2'))
        self.assertEqual((fixture.root/'logic.js').read_text(),text)
        self.assertEqual(model_projection(state)['repair_frame']['pinned_ranges'][0]['selection'],selected)

    def test_search_paginates_repeated_matches_and_never_invents_matches(self):
        content='\r\n'.join('MATCH '+str(i) for i in range(11));offset=0;matches=[]
        while True:
            result=search(content,{'path':'a.txt','needle':'MATCH','offset':offset});matches.extend(result['matches'])
            if result['next_offset'] is None:break
            offset=result['next_offset']
        self.assertEqual([r['selection']['start_line'] for r in matches],list(range(1,12)))
        self.assertEqual(search(content,{'path':'a.txt','needle':'ABSENT'})['matches'],[])
        for row in matches:self.assertEqual(select(content,row['selection'])['content'],row['content'])

    def test_search_multiline_unicode_and_crlf_ranges_match_exact_source_selector(self):
        for content,needle in [('a\r\nżółw\r\nb\r\n','żółw'),('first\u2028second\u2029third\n','second'),('a\nb\nc\n','a\nb')]:
            with self.subTest(content=repr(content)):
                row=search(content,{'path':'text','needle':needle})['matches'][0]
                self.assertEqual(select(content,row['selection'])['content'],row['content'])

    def test_search_and_read_new_file_draft_do_not_create_it(self):
        fixture,state,tools=self.source();op=self.task('new.py')
        binding=worker.capture(state,op,tools.source)
        worker.accept(state,op,binding,json.dumps({'changes':[{'source_index':0,'old_text':'','new_text':'value = 7\n'}]}),tools)
        read=tools.run(state,{'capability':'source.read','arguments':{'path':'new.py','artifact_id':'code'}})
        found=tools.run(state,{'capability':'source.search','arguments':{'path':'new.py','artifact_id':'code','needle':'value'}})
        self.assertEqual(read['content'],'value = 7\n');self.assertIsNone(read['sha256']);self.assertTrue(found['matches'])
        self.assertFalse((fixture.root/'new.py').exists())

    def test_source_search_does_not_touch_excluded_fixture(self):
        class NoSource:
            def __getattr__(self,key):raise AssertionError('Source metadata must not be accessed')
        state=k.create('safe','Read source',{},catalog());tools=ProblemTools(NoSource())
        for name in ['source.read','source.search']:
            with self.assertRaisesRegex(ValueError,'EXCLUDED_HISTORICAL_FIXTURE'):
                tools.run(state,{'capability':name,'arguments':{'path':BLOCKED.upper(),'needle':'x'}})

    def test_draft_read_rejects_external_drift_without_rebinding_candidate(self):
        fixture,state,tools=self.source();self.patch(state,tools,'value = 1','value = 2')
        (fixture.root/'logic.py').write_text('value = 9\n')
        for name in ['source.read','source.search']:
            value=tools.run(state,{'capability':name,'arguments':{'path':'logic.py','artifact_id':'code','needle':'value'}})
            self.assertEqual(value['status'],'STALE_INPUT')
        self.assertEqual(state['artifacts']['code']['value']['changes'][0]['content'],'value = 2\n')

    def test_v3_runtime_grammar_carries_candidate_identity_and_completion_contract(self):
        import test_local_model_invocations_r16_9_2 as inv
        fixture=inv.LocalModelInvocationTests();fixture.setUp();self.addCleanup(fixture.doCleanups);fixture.context_tokens=8192
        data={'source_workspace':{'artifact_id':'shared-code'},'capabilities':[], 'focus_ids':['root']}
        prompt,_=cognitive_prompt('Select a bounded operation',data,mission_id='mission',call_id='test',provider='LOCAL')
        fixture.response['choices']=[{'message':{'content':json.dumps(f.brief('source.read',{'path':'a.py'}))},'finish_reason':'stop'}]
        value=fixture.bridge.invoke_model({**fixture.arguments('coordinator-v3'),'message':prompt,'instruction_profile':'TIGER_NEXT_ACTION_V3'})
        self.assertEqual(value['status'],'COMPLETED');sent=fixture.generations()[0][2]
        measured=next(data for method,path,data in fixture.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        schema=sent['response_format']['json_schema']['schema'];self.assertEqual(schema,action_response_schema(worker_code=True,workspace=data['source_workspace'],focus_ids=['root']))
        options=schema['properties']['operation']['oneOf'];entry=next(x for x in options if x['properties']['capability']['enum']==['source.worker'])
        args=entry['properties']['arguments'];self.assertIn('completion',args['required'])
        self.assertEqual(args['properties']['artifact_id']['enum'],['shared-code'])

    def test_compact_deltas_reconstruct_every_changed_character_in_unicode_and_minified_code(self):
        for before,after in [('żółw\r\nalpha\n','żółw!\r\nBeta\n'),('x'*30000+' old '+'y'*10000,'x'*30000+' NEW '+'y'*10000),('', 'new\n'),('all','')]:
            edits=shared.deltas(before,after);actual=before
            for e in reversed(edits):
                self.assertEqual(before[e['start_offset']:e['end_offset']],e['old_text'])
                actual=actual[:e['start_offset']]+e['new_text']+actual[e['end_offset']:]
            self.assertEqual(actual,after)

    def test_saas_review_uses_real_compiled_limit_with_all_code_changes_preserved(self):
        fixture=self.fixture();before='const text="'+'x'*8500+'"; const answer=1;\n'
        (fixture.root/'large.js').write_text(before)
        service=fixture.service([]);run=service.prepare({'id':'review-fit','description':'Change answer to 2 while preserving the existing long text.'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        op={'capability':'source.read','arguments':{'path':'large.js'}}
        k.observe(run,op,service.tools.run(run,op),observer='deterministic:source.read')
        service.tools.run(run,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'large.js','old_text':'answer=1','new_text':'answer=2'}})
        k.reserve(run,f.brief('problem.finish',{'artifact_id':'code','summary':'Full candidate ready'}));service._save(run)
        service._prepare_review(run,run['pending']);call=run['calls'][-1]
        self.assertEqual(call['provider'],'SAAS');self.assertLessEqual(saas_preflight(run,call)['characters'],7000)
        data=prompt_data(call['prompt']);self.assertEqual(data['goal'],run['goal']);self.assertEqual(data['criteria_status'],[])
        changes=data['candidate_changes'][0]['edits'];actual=before
        for e in reversed(changes):actual=actual[:e['start_offset']]+e['new_text']+actual[e['end_offset']:]
        self.assertEqual(actual,before.replace('answer=1','answer=2'))
        self.assertEqual(fixture.models.calls,[]);self.assertNotIn('input_routing',run)

    def test_exhausted_step_budget_never_emits_false_candidate_submitted_event(self):
        fixture,state,tools=self.source();self.patch(state,tools,'value = 1','value = 2')
        service=fixture.service([]);state.update(state='REASONING',step=state['budget']['max_steps'],events=[])
        service._submit_worker_candidate(state,'code')
        self.assertEqual(state['state'],'DEFERRED');self.assertFalse(any(e['kind']=='SUBMISSION' for e in state['events']))

    def test_missing_result_is_actionable_failure_not_key_error_or_completion(self):
        _,state,tools=self.source()
        with self.assertRaisesRegex(ValueError,'RESULT_ARTIFACT_MISSING'):
            tools.run(state,{'capability':'problem.finish','arguments':{'artifact_id':'missing','summary':'done'}})
        self.assertEqual(state['source_effect'],'NONE');self.assertFalse(state['goal_verified'])

    def test_production_ui_keeps_critic_details_open_across_draft_updates(self):
        import subprocess,shutil
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/problem_collaboration_r16_9_27.cjs')],
            cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=25)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual(json.loads(result.stdout.strip().splitlines()[-1])['checks_count'],13)

    def test_explicit_reviewer_is_part_of_frozen_program_and_overrides_role_location(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n');service=fixture.service([])
        run=service.prepare({'id':'local-critic','description':'Set value to 2','review_provider':'LOCAL'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        service.tools.run(run,{'capability':'source.read','arguments':{'path':'logic.py'}})
        service.tools.run(run,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'logic.py','old_text':'value = 1','new_text':'value = 2'}})
        k.reserve(run,f.brief('problem.finish',{'artifact_id':'code','summary':'Ready','review_provider':'SAAS'}));service._save(run)
        service._prepare_review(run,run['pending']);self.assertEqual(run['calls'][-1]['provider'],'LOCAL')
        changed=deepcopy(run);changed['review_provider']='SAAS'
        from lion_studio.store import ConflictError
        with self.assertRaisesRegex(ConflictError,'BOUND_INPUT_CHANGED'):service._current(changed)

    def test_explicit_saas_review_does_not_silently_switch_provider_on_input_refusal(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n');service=fixture.service([])
        run=service.prepare({'id':'fixed-saas','description':'ż'*5900,'review_provider':'SAAS'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        service.tools.run(run,{'capability':'source.read','arguments':{'path':'logic.py'}})
        service.tools.run(run,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'logic.py','old_text':'value = 1','new_text':'value = 2'}})
        k.reserve(run,f.brief('problem.finish',{'artifact_id':'code','summary':'Ready'}));service._save(run)
        service._prepare_review(run,run['pending'])
        self.assertFalse(run['calls']);self.assertNotIn('input_routing',run)
        self.assertEqual(run['observations'][-1]['result']['status'],'INPUT_BUDGET')
        self.assertEqual(fixture.models.calls,[])

    def test_coordinator_cannot_bypass_builder_by_proposing_a_whole_code_batch(self):
        _,state,_=self.source();state['state']='REASONING'
        self.assertIsNone(k.reserve(state,f.brief('artifact.propose',{'id':'code','kind':'SOURCE_CHANGES',
            'value':{'changes':[{'path':'logic.py','content':'value = 99\n'}]}})))
        self.assertIn('SOURCE_REQUIRES_WORKER',state['observations'][-1]['result']['reason'])
        self.assertFalse(state['artifacts'])

    def test_current_draft_overrides_historical_disk_and_old_hypothesis_in_projection(self):
        _,state,tools=self.source();op={'capability':'source.read','arguments':{'path':'logic.py'}}
        k.observe(state,op,tools.run(state,op),observer='deterministic:source.read')
        self.patch(state,tools,'value = 1','value = 2')
        state['briefs']=[{'step':1,'value':f.brief('source.read',{'path':'logic.py'})}]
        view=model_projection(state)
        self.assertEqual(view['source_workspace']['current_files'][0]['content'],'value = 2\n')
        self.assertNotIn('content',view['recent_observations'][0]['result'])
        self.assertIn('HISTORICAL_HYPOTHESIS',view['last_brief']['qualification'])

    def test_partial_worker_observes_bound_checks_without_triggering_a_review(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n')
        service=fixture.service([f.brief('source.worker',self.task()['arguments']),
            {'changes':[{'source_index':0,'old_text':'value = 1','new_text':'value = 2'}]}])
        criterion={'id':'value','description':'Required literal', 'check':{'path':'/code/value/changes/0/content','predicate':{'op':'contains','value':'value = 2'}}}
        run=service.prepare({'id':'partial-checks','description':'Implement the whole goal','criteria':[criterion]})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        for _ in range(2):run=service.advance(run['id'])['run']
        self.assertEqual(run['state'],'REASONING');self.assertIsNone(run['pending'])
        self.assertEqual(run['criteria_status'][0]['status'],'PASS')
        self.assertEqual(len(fixture.models.calls),2)
        self.assertEqual([c['purpose'] for c in fixture.models.calls],['REASON','SOURCE_WORKER'])
        self.assertEqual((fixture.root/'logic.py').read_text(),'value = 1\n')
        self.assertIn('BOUND_CHECKS_PASS',model_projection(run)['source_workspace']['next'])
        self.assertTrue(any(o['observer']=='deterministic:worker_input_capture' for o in run['observations']))

    def test_owner_input_capture_never_refreshes_an_existing_drifted_pin(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n');service=fixture.service([])
        run=service.prepare({'id':'pin-drift','description':'Change a pinned source'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        service.tools.run(run,{'capability':'source.read','arguments':{'path':'logic.py'}})
        pin=run['source_pins']['logic.py'];(fixture.root/'logic.py').write_text('value = 9\n')
        k.reserve(run,f.brief('source.worker',self.task()['arguments']))
        service._save(run);service.advance(run['id']);run=service.get(run['id'])['run']
        self.assertEqual(run['source_pins']['logic.py'],pin);self.assertEqual(fixture.models.calls,[])
        self.assertIn('READ_AND_PIN_SOURCE_FIRST',run['observations'][-1]['result']['reason'])

    def test_invalid_source_window_or_search_offset_does_not_create_a_pin(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n')
        state=k.create('atomic-read','Read an exact scope',{},catalog());tools=ProblemTools(fixture.owner.source)
        for op in [{'capability':'source.read','arguments':{'path':'logic.py','start_line':20}},
                   {'capability':'source.search','arguments':{'path':'logic.py','needle':'value','offset':10000}}]:
            with self.assertRaises(ValueError):tools.run(state,op)
            self.assertFalse(state.get('source_pins'));self.assertNotIn('source_rebindings',state)

    def test_focus_grammar_uses_actual_problem_nodes_and_never_artifact_labels(self):
        _,state,tools=self.source();self.patch(state,tools,'value = 1','value = 2')
        view=model_projection(state);self.assertEqual(view['focus_ids'],['root'])
        schema=action_response_schema(worker_code=True,workspace=view['source_workspace'],focus_ids=view['focus_ids'])
        answer=f.brief('problem.finish',{'artifact_id':'code','summary':'Ready'})
        validate(answer['focus'],schema['properties']['focus'],'brief.focus')
        answer['focus']='code'
        with self.assertRaisesRegex(ValueError,'PORT_ENUM'):validate(answer['focus'],schema['properties']['focus'],'brief.focus')
        state['state']='REASONING';self.assertIsNone(k.reserve(state,answer))
        self.assertIn('UNKNOWN_FOCUS',state['observations'][-1]['result']['reason'])

    def test_focus_grammar_handles_multiple_existing_nodes_and_refuses_invalid_indexes(self):
        schema=action_response_schema(workspace={},focus_ids=['root','alternative'])
        self.assertEqual(schema['properties']['focus']['enum'],['root','alternative'])
        for value in [[],['root','root'],[''],[None],['x']*129]:
            with self.assertRaisesRegex(ValueError,'FOCUS_GRAMMAR'):action_response_schema(focus_ids=value)

    def test_observed_pure_results_stay_reusable_after_contract_failures(self):
        state=k.create('data','Create the requested data artifact',{'numbers':[3,7,14]},catalog());tools=ProblemTools()
        op={'capability':'data.aggregate','arguments':{'values':[3,7,14],'operation':'mean'}}
        k.observe(state,op,tools.run(state,op),observer='deterministic:arithmetic')
        for _ in range(4):k.observe(state,{'capability':'decision_contract','arguments':{}},
            {'status':'REJECTED_PROPOSAL','reason':'PROBLEM_REPEATED_ACTION_WITHOUT_NEW_EVIDENCE'},observer='deterministic:decision_contract')
        view=model_projection(state);value=view['reusable_results'][0]
        self.assertEqual(value['result']['value'],8);self.assertEqual(value['arguments'],op['arguments'])
        self.assertIn('DO_NOT_RECALCULATE',value['next'])
        self.assertFalse(state['artifacts']);self.assertFalse(state['goal_verified'])

    def test_successful_review_and_source_readback_clear_obsolete_stop_markers(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n')
        service=fixture.service([f.brief('source.read',{'path':'logic.py'}),
            f.brief('source.edit',{'artifact_id':'code','path':'logic.py','old_text':'value = 1','new_text':'value = 2'}),
            f.brief('problem.finish',{'artifact_id':'code','summary':'Ready'})])
        original=fixture.models.submit
        def submit(run,call):
            if call['purpose']=='REVIEW':
                current=deepcopy(service._load(run['id'])['payload']);current['stalls']=2
                current['reason']='OLD_RESOLVED_DIAGNOSTIC';current['blockage']={'status':'HISTORICAL'};service._save(current)
            return original(run,call)
        fixture.models.submit=submit;run=fixture.execute(service)
        self.assertEqual(run['state'],'RESULT_READY');self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertNotIn('defer',run);self.assertNotIn('reason',run);self.assertNotIn('blockage',run)
        self.assertIsNone(run['execution_status']['stop_reason'])
        self.assertEqual((fixture.root/'logic.py').read_text(),'value = 2\n')

    def test_finish_grammar_tracks_frozen_outputs_without_forbidding_intermediate_artifacts(self):
        state=k.create('outputs','Produce named outputs',{},catalog(),criteria=[{'id':'mean','description':'Expected result',
            'check':{'path':'/wynik/value/mean','predicate':{'op':'equals','value':8}}}])
        tools=ProblemTools();tools.run(state,{'capability':'artifact.propose','arguments':{'id':'intermediate','kind':'DATA','value':{'mean':8}}})
        view=model_projection(state);self.assertEqual(view['required_outputs'][0]['id'],'wynik')
        self.assertFalse(view['required_outputs'][0]['present']);self.assertEqual(view['finish_artifact_ids'],[])
        schema=action_response_schema(workspace={},finish_ids=view['finish_artifact_ids'])
        choices=schema['properties']['operation']['oneOf']
        self.assertFalse(any(e['properties']['capability']['enum']==['problem.finish'] for e in choices))
        self.assertTrue(any(e['properties']['capability']['enum']==['artifact.propose'] for e in choices))
        tools.run(state,{'capability':'artifact.propose','arguments':{'id':'wynik','kind':'DATA','value':{'mean':8}}})
        ids=model_projection(state)['finish_artifact_ids'];self.assertEqual(ids,['wynik'])
        entry=next(e for e in action_response_schema(workspace={},finish_ids=ids)['properties']['operation']['oneOf']
            if e['properties']['capability']['enum']==['problem.finish'])
        self.assertEqual(entry['properties']['arguments']['properties']['artifact_id']['enum'],['wynik'])
        self.assertFalse(state['goal_verified'])

    def test_finish_observes_bound_data_predicates_without_a_redundant_model_check_round(self):
        fixture=self.fixture();service=fixture.service([
            f.brief('data.aggregate',{'values':[3,7,14],'operation':'mean'}),
            f.brief('artifact.propose',{'id':'wynik','kind':'DATA_RESULT','value':{'mean':8}}),
            f.brief('problem.finish',{'artifact_id':'wynik','summary':'Observed result'})])
        criterion={'id':'mean','description':'Mean is 8','check':{'path':'/wynik/value/mean','predicate':{'op':'equals','value':8}}}
        run=fixture.execute(service,criteria=[criterion])
        self.assertEqual(run['state'],'RESULT_READY');self.assertTrue(run['goal_verified'])
        self.assertEqual(len(fixture.models.calls),3)
        self.assertTrue(any(o['observer']=='deterministic:acceptance_gate' and o['operation']['capability']=='evidence.check' for o in run['observations']))
        self.assertEqual(run['source_effect'],'NONE')

    def test_no_change_on_unreviewed_draft_enters_independent_review_once(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n')
        second=self.task()['arguments'];second['task']='Inspect the current draft; do not repeat an already present edit.'
        service=fixture.service([f.brief('source.worker',self.task()['arguments']),
            {'changes':[{'source_index':0,'old_text':'value = 1','new_text':'value = 2'}]},
            f.brief('source.worker',second),{'changes':[]}])
        run=fixture.execute(service,goal='Set value to 2')
        self.assertEqual(run['state'],'RESULT_READY');self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(sum(c['purpose']=='REVIEW' for c in fixture.models.calls),1)
        self.assertTrue(any(e['kind']=='RECONCILE' for e in run['events']))
        self.assertFalse(run['goal_verified']);self.assertEqual((fixture.root/'logic.py').read_text(),'value = 2\n')

    def test_reworded_finish_summary_and_worker_role_do_not_create_new_action_identity(self):
        state=k.create('identity','Solve a goal',{},catalog())
        a={'capability':'problem.finish','arguments':{'artifact_id':'result','summary':'First wording'}}
        b=deepcopy(a);b['arguments']['summary']='Different wording'
        self.assertEqual(k.action_signature(state,a),k.action_signature(state,b))
        a=self.task();b=deepcopy(a);a['arguments']['role']='Builder';b['arguments']['role']='Another label'
        self.assertEqual(k.action_signature(state,a),k.action_signature(state,b))
        b['arguments']['task']='A different concrete task'
        self.assertNotEqual(k.action_signature(state,a),k.action_signature(state,b))


if __name__=='__main__':unittest.main()
