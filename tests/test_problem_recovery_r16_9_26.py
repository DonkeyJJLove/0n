"""Observed stagnation, exact pages, model interfaces and result lifecycle.

Controlled model decisions check orchestration, never claim live cognition.
Actual model runs are separately recorded by the release qualification.
"""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import unittest
from lion_studio import problem_kernel as k, problem_context as ctx, problem_worker as worker
from lion_studio.problem_recovery import frame
from lion_studio.problem_tools import ProblemTools, catalog, action_response_schema
from lion_studio.problem_solving import model_projection, saas_preflight
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as f


class RecoveryTests(unittest.TestCase):
    def fixture(self):
        fixture=f.ProblemLoopTests();fixture.setUp();self.addCleanup(fixture.doCleanups);return fixture

    def setup_source(self, text, path='module.js'):
        fixture=self.fixture();(fixture.root/path).write_bytes(text.encode('utf-8'))
        return fixture,k.create('pages','Resolve the supplied requirement',{},catalog()),ProblemTools(fixture.owner.source)

    def test_default_read_pages_large_source_without_model_guessing_end_line(self):
        text=''.join('// line %d %s\n'%(i,'x'*800) for i in range(80))
        fixture,state,tools=self.setup_source(text)
        args={'path':'module.js'};parts=[]
        while args:
            result=tools.run(state,{'capability':'source.read','arguments':args})
            self.assertLessEqual(len(result['content']),10000)
            self.assertGreaterEqual(result['start_line'],1)
            parts.append(result['content']);args=result['next_read']
        self.assertEqual(''.join(parts),text);self.assertGreater(len(parts),1)
        self.assertEqual(state['source_pins']['module.js'],fixture.owner.source.read('module.js')['sha256'])

    def test_single_minified_line_is_addressable_without_cutting_or_losing_characters(self):
        text='const value="'+'abcż'*6000+'";\n'
        fixture,state,tools=self.setup_source(text);args={'path':'module.js'};parts=[];offsets=[]
        while args:
            result=tools.run(state,{'capability':'source.read','arguments':args})
            parts.append(result['content']);offsets.append(result['start_offset']);args=result['next_read']
        self.assertEqual(''.join(parts),text)
        self.assertEqual(offsets,[0,10000,20000]);self.assertFalse(result['file_complete'])

    def test_source_pages_preserve_exact_windows_crlf_bytes(self):
        text=''.join('// line %d %s\r\n'%(i,'ż'*800) for i in range(40))
        fixture,state,tools=self.setup_source(text);args={'path':'module.js'};parts=[]
        while args:
            result=tools.run(state,{'capability':'source.read','arguments':args})
            parts.append(result['content']);args=result['next_read']
        self.assertEqual(''.join(parts).encode('utf-8'),(fixture.root/'module.js').read_bytes())
        self.assertEqual(''.join(parts),text)

    def test_explicit_oversized_range_reports_exact_returned_page_and_next_read(self):
        fixture,state,tools=self.setup_source(('// '+'x'*900+'\n')*40)
        result=tools.run(state,{'capability':'source.read','arguments':{'path':'module.js','start_line':1,'end_line':40}})
        self.assertLess(result['end_line'],40);self.assertFalse(result['file_complete'])
        self.assertEqual(result['next_read']['start_line'],result['end_line']+1)
        self.assertEqual(len(result['content']),result['end_offset']-result['start_offset'])

    def test_character_slice_uses_original_text_offsets_and_bounds(self):
        fixture,state,tools=self.setup_source('const x="żółw";\n')
        result=tools.run(state,{'capability':'source.read','arguments':{'path':'module.js','offset':9,'limit':4}})
        self.assertEqual(result['content'],'żółw');self.assertEqual(result['start_offset'],9)
        for args in ({'start_line':0},{'offset':1000},{'limit':0},{'limit':True}):
            with self.assertRaises(ValueError):tools.run(state,{'capability':'source.read','arguments':{'path':'module.js',**args}})

    def test_source_read_projection_exposes_literal_content_and_correct_page_pointer(self):
        fixture,state,tools=self.setup_source('const x="'+'q'*14000+'";\n')
        op={'capability':'source.read','arguments':{'path':'module.js','offset':4000,'limit':4000}}
        result=tools.run(state,op);row=k.observe(state,op,result,observer='deterministic:source.read')
        view=ctx.observation(row,900)['result']['content']
        self.assertIn('text',view);self.assertEqual(view['offset'],0)
        reread=tools.run(state,{'capability':'context.read','arguments':{'pointer':view['read'],'offset':view['offset'],'limit':len(view['text'])}})
        self.assertEqual(reread['value'],view['text'])

    def test_context_slice_projection_continues_at_original_pointer_without_double_offset(self):
        state=k.create('read','Read input',{'text':''.join(chr(65+i%26) for i in range(15000))},catalog())
        tools=ProblemTools();op={'capability':'context.read','arguments':{'pointer':'/input_context/text','offset':4000,'limit':4000}}
        result=tools.run(state,op);row=k.observe(state,op,result,observer='deterministic:context.read')
        window=ctx.observation(row,900)['result']['value']
        self.assertEqual(window['read'],'/input_context/text');self.assertEqual(window['offset'],4000)
        next_value=tools.run(state,{'capability':'context.read','arguments':{'pointer':window['read'],'offset':window['next_offset'],'limit':100}})['value']
        self.assertEqual(next_value,state['context']['text'][window['next_offset']:window['next_offset']+100])

    def test_failed_empty_anchor_is_not_forgotten_after_successful_reread(self):
        fixture,state,tools=self.setup_source('.panel { width: 100px; }\n','panel.css')
        read={'capability':'source.read','arguments':{'path':'panel.css'}}
        k.observe(state,read,tools.run(state,read),observer='deterministic:source.read')
        edit={'capability':'source.edit','arguments':{'artifact_id':'code','path':'panel.css','old_text':'','new_text':'.panel { width: 200px; }'}}
        with self.assertRaisesRegex(ValueError,'EMPTY_ANCHOR'):tools.run(state,edit)
        k.observe(state,edit,{'status':'FAILED','reason':'PROBLEM_EMPTY_ANCHOR_ON_EXISTING_TEXT'},observer='deterministic:source.edit')
        k.observe(state,read,tools.run(state,read),observer='deterministic:source.read')
        view=model_projection(state)
        self.assertEqual(view['repair_frame']['unresolved_obstacles'][0]['capability'],'source.edit')
        selection=view['repair_frame']['pinned_ranges'][0]['selection']
        self.assertEqual(selection,{'path':'panel.css','start_line':1,'end_line':1})
        self.assertIn('source.worker',view['interfaces']);self.assertNotIn('source.edit',[c['id'] for c in view['capabilities']])
        self.assertEqual(state['artifacts'],{});self.assertEqual((fixture.root/'panel.css').read_text(),'.panel { width: 100px; }\n')

    def test_repair_frame_is_addressable_and_does_not_create_evidence(self):
        state=k.create('repair','Review failure',{},catalog());tools=ProblemTools()
        k.observe(state,{'capability':'source.edit','arguments':{}},{'status':'FAILED','reason':'empty'},observer='deterministic:test')
        before=k.evidence_digest(state)
        result=tools.run(state,{'capability':'context.read','arguments':{'pointer':'/problem/recovery'}})
        self.assertEqual(result['value'],frame(state));self.assertEqual(before,k.evidence_digest(state))

    def test_worker_can_patch_only_selected_part_of_a_minified_line(self):
        text='/*'+'x'*12000+'*/\nconst LIMIT = 1;\n'
        fixture,state,tools=self.setup_source(text)
        tools.run(state,{'capability':'source.read','arguments':{'path':'module.js'}})
        args={'artifact_id':'code','provider':'LOCAL','task':'Set LIMIT to 2.',
              'sources':[{'path':'module.js','start_line':1,'end_line':2,'offset':11990,'limit':100}]}
        op=k.reserve(state,f.brief('source.worker',args));binding=worker.capture(state,op,tools.source)
        response=json.dumps({'changes':[{'source_index':0,'old_text':'LIMIT = 1','new_text':'LIMIT = 2'}]})
        result=worker.accept(state,op,binding,response,tools)
        self.assertEqual(result['status'],'PROPOSED');self.assertEqual((fixture.root/'module.js').read_text(),text)
        self.assertIn('LIMIT = 2',state['artifacts']['code']['value']['changes'][0]['content'])
        with self.assertRaises(ValueError):worker.accept(state,op,binding,json.dumps({'changes':[
            {'source_index':0,'old_text':'/*'+('x'*10),'new_text':'/*short'}]}),tools)

    def test_worker_refuses_implicitly_shortened_full_range(self):
        fixture,state,tools=self.setup_source(('// '+'x'*900+'\n')*40)
        tools.run(state,{'capability':'source.read','arguments':{'path':'module.js'}})
        op={'capability':'source.worker','arguments':{'artifact_id':'code','provider':'LOCAL','task':'Inspect.',
            'sources':[{'path':'module.js','start_line':1,'end_line':40}]}}
        with self.assertRaisesRegex(ValueError,'RANGE_BUDGET'):worker.capture(state,op,tools.source)

    def test_coordinator_v2_grammar_excludes_edit_primitive_preserves_worker_and_v1(self):
        def names(schema):return[c['properties']['capability']['enum'][0] for c in schema['properties']['operation']['oneOf']]
        self.assertIn('source.edit',names(action_response_schema()))
        new=names(action_response_schema(worker_code=True))
        self.assertNotIn('source.edit',new);self.assertIn('source.worker',new);self.assertIn('data.aggregate',new)

    def test_capability_purpose_never_cuts_a_contract_identifier_midword(self):
        state=k.create('descriptions','Describe interfaces',{},catalog());projected=model_projection(state)
        entries={row['id']:row for row in catalog()}
        for row in projected['capabilities']:self.assertEqual(row['purpose'],entries[row['id']]['description'])
        self.assertIn('SOURCE_CHANGES',next(r['purpose'] for r in projected['capabilities'] if r['id']=='artifact.propose'))

    def test_source_patch_batch_cannot_masquerade_as_a_report_or_partial_kind(self):
        state=k.create('typing','Produce a result',{},catalog());tools=ProblemTools()
        for kind in ['SOURCE_C','REPORT','custom-semantic-label']:
            with self.assertRaisesRegex(ValueError,'SOURCE_RESULT_PROTOCOL_REQUIRED'):
                tools.run(state,{'capability':'artifact.propose','arguments':{'id':'code','kind':kind,
                    'value':{'changes':[{'path':'settings.py','content':'LIMIT = 5\n'}]}}})
        self.assertEqual(state['artifacts'],{});self.assertEqual(state['source_effect'],'NONE')
        tools.run(state,{'capability':'artifact.propose','arguments':{'id':'data','kind':'REPORT',
            'value':{'changes':[{'description':'A conceptual change, not a source-patch protocol.'}]}}})
        self.assertEqual(state['artifacts']['data']['kind'],'REPORT')

    def test_legacy_mislabelled_source_batch_cannot_bypass_finish_protocol(self):
        state=k.create('legacy-type','Complete a result',{},catalog());tools=ProblemTools()
        state['artifacts']['code']={'id':'code','kind':'SOURCE_C','value':{'changes':[{'path':'a.py','content':'x = 2\n'}]}}
        with self.assertRaisesRegex(ValueError,'SOURCE_RESULT_PROTOCOL_REQUIRED'):
            tools.run(state,{'capability':'problem.finish','arguments':{'artifact_id':'code','summary':'Applied'}})
        self.assertFalse(state['goal_verified']);self.assertEqual(state['source_effect'],'NONE')

    def test_mislabelled_batch_then_worker_recovery_reaches_real_source_postimage(self):
        fixture=self.fixture();(fixture.root/'settings.py').write_text('LIMIT = 1\nLABEL = "keep"\n',encoding='utf-8')
        proposals=[f.brief('artifact.propose',{'id':'implementation','kind':'SOURCE_C',
            'value':{'changes':[{'path':'settings.py','content':'LIMIT = 2\n'}]}}),
            f.brief('source.read',{'path':'settings.py'}),
            f.brief('source.worker',{'artifact_id':'implementation','provider':'LOCAL','task':'Set LIMIT to 2 and preserve LABEL.',
                'sources':[{'path':'settings.py','start_line':1,'end_line':2}]}),
            {'changes':[{'source_index':0,'old_text':'LIMIT = 1','new_text':'LIMIT = 2'}]}]
        service=fixture.service(proposals);state=fixture.execute(service)
        self.assertEqual(state['state'],'RESULT_READY');self.assertEqual(state['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual((fixture.root/'settings.py').read_text(),'LIMIT = 2\nLABEL = "keep"\n')
        self.assertEqual(state['artifacts']['implementation']['kind'],'SOURCE_CHANGES')

    def test_real_runtime_port_measures_and_uses_coordinator_v2_worker_grammar(self):
        import test_local_model_invocations_r16_9_2 as inv
        fixture=inv.LocalModelInvocationTests();fixture.setUp();self.addCleanup(fixture.doCleanups);fixture.context_tokens=8192
        fixture.response['choices']=[{'message':{'content':json.dumps(f.brief('source.read',{'path':'module.js'}))},'finish_reason':'stop'}]
        value=fixture.bridge.invoke_model({**fixture.arguments('coordinator-v2'),'instruction_profile':'TIGER_NEXT_ACTION_V2'})
        self.assertEqual(value['status'],'COMPLETED')
        sent=fixture.generations()[0][2];measured=next(data for method,path,data in fixture.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        self.assertEqual(sent['response_format']['json_schema']['schema'],action_response_schema(worker_code=True))
        self.assertIn('do not emit source.edit',sent['messages'][0]['content'])

    def test_saas_oversize_working_set_is_indexed_before_admission_without_provider_bounce(self):
        fixture=self.fixture();service=fixture.service([])
        prepared=service.prepare({'id':'saas-fit','description':'Porównaj wynik z pełnym celem. '+('warunek '*65),'coordinator':'SAAS'})['run']
        state=service.start({'id':prepared['id'],'expected_digest':prepared['digest']})['run']
        state['artifacts']={f'item{i}':{'id':f'item{i}','kind':'REPORT','value':{'description':'x'*4000}} for i in range(3)}
        service._save(state);call=service._prepare_call(state)
        self.assertEqual(call['provider'],'SAAS');self.assertEqual(state['model_calls'],1)
        self.assertEqual(call['transport_preflight'],saas_preflight(state,call))
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertGreater(state['reasoning_input_projection']['level'],0)
        data=prompt_data(call['prompt']);self.assertEqual(data['goal'],state['goal'])
        self.assertEqual(fixture.models.calls,[]);self.assertNotIn('input_routing',state)
        self.assertIn('repair_frame',data)

    def test_mandatory_goal_too_large_for_saas_is_preserved_in_known_local_handoff(self):
        fixture=self.fixture();service=fixture.service([]);goal='Wymaganie: '+('ą'*5800)
        state=service.prepare({'id':'mandatory','description':goal,'coordinator':'SAAS'})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        call=service._prepare_call(state)
        self.assertEqual(call['provider'],'LOCAL');self.assertEqual(prompt_data(call['prompt'])['goal'],goal)
        self.assertEqual(state['model_calls'],1);self.assertEqual(state['input_routing'][0]['external_send_count'],0)

    def test_terminal_event_is_durable_idempotent_and_get_does_not_advance(self):
        fixture=self.fixture();service=fixture.service([{'invalid':True}]*6)
        state=fixture.execute(service)
        self.assertEqual(state['state'],'DEFERRED');self.assertEqual(state['events'][-1]['kind'],'TERMINAL')
        self.assertEqual(state['events'][-1]['step'],state['step'])
        record=deepcopy(service._load(state['id'])['payload']);before=len(record['events'])
        service._save(record);latest=service.get(state['id'])['run']
        self.assertEqual(len(latest['events']),before);self.assertFalse(latest['execution_status']['active'])
        revision=latest['revision'];calls=len(fixture.models.calls)
        self.assertEqual(service.get(state['id'])['run']['revision'],revision);self.assertEqual(len(fixture.models.calls),calls)

    def test_successor_keeps_exact_prior_obstacle_as_history_without_restarting_parent(self):
        fixture=self.fixture();service=fixture.service([{'invalid':True}]*6)
        previous=fixture.execute(service);calls=len(fixture.models.calls)
        child=service.prepare({'id':'successor','description':'Solve a different problem','predecessor_id':previous['id']})['run']
        self.assertEqual(child['state'],'PREPARED');self.assertEqual(len(fixture.models.calls),calls)
        self.assertTrue(child['context']['experience']['obstacles'])
        self.assertEqual(service.get(previous['id'])['run']['state'],'DEFERRED')

    def test_two_file_task_materializes_only_after_both_acceptance_conditions(self):
        fixture=self.fixture();(fixture.root/'settings.py').write_text('LIMIT = 1\n',encoding='utf-8')
        (fixture.root/'theme.css').write_text('.panel { width: 100px; }\n',encoding='utf-8')
        def order(path,task):return f.brief('source.worker',{'artifact_id':'implementation','provider':'LOCAL','task':task,
            'sources':[{'path':path,'start_line':1,'end_line':1}]})
        proposals=[f.brief('source.read',{'path':'settings.py'}),f.brief('source.read',{'path':'theme.css'}),
            order('settings.py','Set LIMIT to 2.'),{'changes':[{'source_index':0,'old_text':'LIMIT = 1','new_text':'LIMIT = 2'}]},
            order('theme.css','Set width to 200px.'),{'changes':[{'source_index':0,'old_text':'width: 100px','new_text':'width: 200px'}]}]
        criteria=[{'id':'limit','description':'Required limit','check':{'path':'/implementation/value/changes/0/content',
            'predicate':{'op':'contains','value':'LIMIT = 2'}}},
            {'id':'width','description':'Required width','check':{'path':'/implementation/value/changes/1/content',
            'predicate':{'op':'contains','value':'width: 200px'}}}]
        service=fixture.service(proposals);state=fixture.execute(service,criteria=criteria)
        self.assertEqual(state['state'],'RESULT_READY');self.assertTrue(state['goal_verified'])
        self.assertEqual(state['materialization']['worker_calls'],2)
        self.assertEqual((fixture.root/'settings.py').read_text(),'LIMIT = 2\n')
        self.assertEqual((fixture.root/'theme.css').read_text(),'.panel { width: 200px; }\n')
        self.assertEqual(state['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(state['events'][-1]['kind'],'TERMINAL')

    def test_ui_projection_distinguishes_terminal_stagnation_from_waiting_model(self):
        path=Path(__file__).parents[1]/'src/lion_studio/web/problem-solving.js'
        script="""import fs from 'node:fs';import assert from 'node:assert/strict';
        const m=await import('data:text/javascript;base64,'+Buffer.from(fs.readFileSync(process.argv[1],'utf8')).toString('base64'));
        const stopped=m.problemExecution({state:'DEFERRED',step:13,active_call:null,defer:{reason:'OBSERVATIONS_DID_NOT_REDUCE_UNCERTAINTY'}});
        assert.equal(stopped.stopped,true);assert.equal(stopped.waiting,false);assert.match(stopped.text,/krok 13/);assert.match(stopped.text,/Brak wykonywanej/);
        assert.equal(m.problemExecution({state:'REASONING',active_call:'exact-call'}).waiting,true);
        assert.equal(m.problemExecution({state:'RESULT_READY'}).stopped,true);console.log('PASS');"""
        result=subprocess.run(['node','--input-type=module','-e',script,str(path)],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':unittest.main()
