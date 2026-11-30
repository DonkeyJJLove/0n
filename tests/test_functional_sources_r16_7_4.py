import json,tempfile,unittest
from pathlib import Path
from hashlib import sha256
from copy import deepcopy
import test_fleet_r16_7 as fixture
from fleet_fixture_r16_7 import outline_reply, bound_worker_reply
from lion_studio.source_workspace import SourceWorkspace
from lion_studio.development_sources import discover,window,selected_sources
from lion_studio.development_worker import worker_prompt,verify_edits,intent_digest
from lion_studio.store import digest

class SourceDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)/'source';self.root.mkdir()
        (self.root/'run_studio.py').write_text('from stats import summarize\nsummarize()\n')
        (self.root/'stats.py').write_text('def summarize(tasks):\n    return {"count": len(tasks)}\n')
        (self.root/'auth.json').write_text('{"secret":"must not be read"}')
        self.source=SourceWorkspace(Path(self.temp.name)/'workspace',self.root)
    def test_ranked_real_sources_include_import_owner_and_exclude_credentials(self):
        result=discover(self.source,'Stwórz podsumowanie statystyk wykonania programu',['run_studio.py'])
        paths=[x['path'] for x in result['candidates']]
        self.assertIn('stats.py',paths);self.assertIn('run_studio.py',paths);self.assertNotIn('auth.json',paths)
        self.assertEqual(result['external_send_count'],0);self.assertEqual(result['source_write_count'],0)
        self.assertTrue(next(x for x in result['candidates'] if x['path']=='stats.py')['symbols'])
    def test_selection_rechecks_current_full_hash_and_refuses_escape(self):
        row=self.source.read('stats.py');selection=[{'path':'stats.py','sha256':row['sha256']}]
        self.assertEqual(selected_sources(self.source,selection)[0]['path'],'stats.py')
        (self.root/'stats.py').write_text('# changed\n')
        with self.assertRaisesRegex(ValueError,'SELECTION_CHANGED'):selected_sources(self.source,selection)
        for path in ['../outside.py','auth.json','workspace/state.json']:
            with self.assertRaises(ValueError):selected_sources(self.source,[{'path':path,'sha256':'0'*64}])
    def test_large_source_window_has_exact_offsets_and_visible_omissions(self):
        text='# filler\n'*900+'def summarize_stats(tasks):\n    return len(tasks)\n'+'# other\n'*900
        part=window(text,'summarize_stats',900)
        self.assertFalse(part['complete']);self.assertIn('def summarize_stats',part['content'])
        self.assertEqual(text[part['start_offset']:part['end_offset']],part['content'])
        self.assertEqual(sha256(part['content'].encode()).hexdigest(),part['sha256'])

class SourceGapWorkflowTests(unittest.TestCase):
    setUp=fixture.FleetTests.setUp
    ready=fixture.FleetTests.ready
    start=fixture.FleetTests.start
    until=fixture.FleetTests.until
    invoke=fixture.FleetTests.invoke
    wait_for=fixture.FleetTests.wait_for
    def test_missing_context_archives_plan_and_waits_for_sources_without_workers(self):
        run=self.ready();factory=self.owner.plan_factory
        def missing(data):
            plan=factory(data);plan.update(worker_tasks=[],unknowns=['Brakuje kodu rejestru wykonania i widoku statystyk.'],
                needs=[{'kind':'INPUT_FILE','path':'stats.py','reason':'Potrzebny kod rejestru wykonania i widoku statystyk.'}]);return plan
        self.owner.plan_factory=missing;self.start(run)
        result=self.until(run['id'],{'NEEDS_SOURCE','REJECTED','WORKER_FAILED'})
        self.assertEqual(result['state'],'NEEDS_SOURCE',result.get('reason'));self.assertTrue(result['result']['steps'])
        self.assertTrue(result['source_gap']['missing']);self.assertEqual(self.local_calls,[])
        sends=self.owner.count('runtime.conversations.dispatch')
        for _ in range(2):self.service.observe(run['id'])
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),sends)
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)
    def test_legacy_rejected_plan_is_readable_without_rewriting_history_or_sending(self):
        run=self.ready();row=self.service._load(run['id']);payload=deepcopy(row['payload'])
        plan=self.owner.plan_factory(payload['planning_data']);plan.update(worker_tasks=[],unknowns=['Brak źródeł API.'])
        payload.update(state='REJECTED',reason='FLEET_PLAN_NEEDS_SOURCE: brak',raw_response=json.dumps(plan));saved=self.service._save(row,payload)
        calls=len(self.owner.calls);view=self.service.get(run['id'])['run']
        self.assertEqual(view['state'],'NEEDS_SOURCE');self.assertEqual(view['result'],plan)
        self.assertEqual(self.service._load(run['id'])['payload']['state'],'REJECTED');self.assertEqual(len(self.owner.calls),calls)
        self.assertEqual(view['state_projection']['stored_state'],'REJECTED')
    def test_explicit_source_selection_rebinds_real_paths_and_full_sha_before_send(self):
        run=self.ready();(self.root/'stats.py').write_text('def summarize(tasks):\n    return len(tasks)\n')
        row=self.service.source.read('stats.py')
        new=self.service.prepare({'id':'functional-stats','execution_mode':'IMPLEMENT','description':'Rozwiń statystyki.',
            'ref':{'kind':'SOURCE_FILE','id':'core.py'},'source_selection':[{'path':'stats.py','sha256':row['sha256']}]})['run']
        self.assertEqual([p['path'] for p in new['source_pins']],['stats.py']);self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(new['planning_data']['source_package'][0]['sha256'],row['sha256'])
        self.assertIn('EXPLICIT_PINNED_SOURCE_SET',new['coverage']['functional_source_selection']['basis'])
    def test_large_module_runs_worker_review_and_pinned_source_write(self):
        self.original=('def unused():\n    return 1\n'+'# filler content\n'*600+'def summarize_stats(tasks):\n    return len(tasks)\n').encode()
        (self.root/'core.py').write_bytes(self.original);run=self.ready();factory=self.owner.plan_factory
        def plan(data):
            value=factory(data);value['worker_tasks'][0]['order']['instruction']='Dodaj komentarz test w summarize_stats.';return value
        self.owner.plan_factory=plan
        self.assertFalse(run['planning_data']['source_package'][0]['context_window']['complete'])
        self.start(run);result=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','NEEDS_SOURCE','BLOCKED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        text=(self.root/'core.py').read_text();self.assertIn('# test\n',text);self.assertIn('def summarize_stats',text)
        self.assertGreater(len(text),5000);self.assertEqual(result['review_package']['data']['files'][0]['qualification'],'COMPLETE_DIFF_WITH_EXPLICIT_BOUNDED_CONTEXT;FULL_POSTIMAGE_SYNTAX_CHECKED')

    def test_stats_goal_reaches_real_source_change_with_controlled_models(self):
        self.ready();original='def summarize_stats(tasks):\n    return len(tasks)\n'
        (self.root/'core.py').write_text(original)
        run=self.service.prepare({'id':'stats-implementation','execution_mode':'IMPLEMENT','description':'Stwórz podsumowanie wykonania programu, takie ogólne statystyki','ref':{'kind':'SOURCE_FILE','id':'core.py'}})['run']
        def plan(data):
            return {'schema':'lion.fleet-implementation-plan/v1','title':'Statystyki wykonania','summary':'Liczniki rzeczywistych zadań.',
                'steps':[{'id':'s1','title':'Agregacja','description':'Dodaj liczniki ukończonych i wszystkich zadań.','source_refs':['core.py'],'target_refs':[run['branch']['root_id']],'depends_on':[],'verification':['Liczniki wynikają ze stanów zadań.']}],
                'unknowns':[],'changes':[],'worker_tasks':[{'id':'stats','drone_id':'drone:builder-01','depends_on':[],
                'order':{'schema':'lion.source-worker-order/v1','request_id':data['request_id'],'intent_digest':data['intent_digest'],'worker_ref':'worker.source.local','instruction':'Zmień summarize_stats: zwróć tasks_total i completed.','source_refs':['core.py'],'verification':['Puste wejście ma dwa zera.']}}]}
        self.owner.plan_factory=plan
        def invoke(op,args):
            if op=='runtime.binding':return {'enabled':True,'binding_digest':'a'*64,'local_model_url':'http://127.0.0.1:8772'}
            if args.get('instruction_profile')=='LOCAL_TASK_OUTLINE_V1':return outline_reply(args,self.outline_calls)
            from lion_studio.cognitive_prompt import prompt_data
            data=prompt_data(args['message']);row=data['files'][0]
            new="def summarize_stats(tasks):\n    return {'tasks_total': len(tasks), 'completed': sum(t['state'] == 'COMPLETED' for t in tasks)}\n"
            answer={'schema':'lion.source-worker-edits/v1','order_digest':data['order_digest'],'changes':[{'path':'core.py','expected_sha256':row['sha256'],'old_text':original,'new_text':new}]}
            return bound_worker_reply(args,{'status':'COMPLETED','provider':'local_model','answer':json.dumps(answer),'runtime_model_receipt':{'requested_recipient':'local_model','endpoint':'http://127.0.0.1:8772/v1/chat/completions','model_inference_observed':True,'request_payload_sha256':'b'*64}})
        self.service.invoke=invoke;self.start(run)
        result=self.until(run['id'],{'CHANGES_APPLIED','NEEDS_SOURCE','REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'));self.assertIn("'tasks_total'",(self.root/'core.py').read_text())
        self.assertEqual(result['saas_review']['verdict'],'APPROVE');self.assertEqual(result['change_bundle']['status'],'APPLIED')

class WorkerWindowTests(unittest.TestCase):
    def test_actual_reported_saas_response_is_a_valid_source_gap_proposal(self):
        from lion_studio.development_plan_format import parse_plan
        fixture=json.loads((Path(__file__).parent/'fixtures/source_gap_response_r16_7_4.json').read_text())
        self.assertEqual(sha256(fixture['response'].encode()).hexdigest(),fixture['response_digest'])
        plan,_=parse_plan(fixture['response'])
        self.assertEqual(fixture['selected_paths'],['run_studio.py']);self.assertFalse(plan['worker_tasks']);self.assertTrue(plan['unknowns']);self.assertTrue(plan['steps'])

    def source(self,text,path='module.py'):
        class Source:
            def read(self,p):return {'text':text,'sha256':sha256(text.encode()).hexdigest(),'readonly':False}
        return Source()
    def binding(self,text,path='module.py'):
        run={'id':'worker','description':'Change summarize_stats','source_writable':True,'source_pins':[{'path':path,'sha256':sha256(text.encode()).hexdigest()}],'context_policy':'PINNED_SOURCE_WINDOWS_V1'}
        order={'schema':'lion.source-worker-order/v1','request_id':run['id'],'intent_digest':intent_digest(run),'worker_ref':'worker.source.local','instruction':'Update summarize_stats only','source_refs':[path],'verification':['Summary correct']}
        return run,order
    def test_anchors_outside_presented_window_are_rejected_despite_matching_full_hash(self):
        text='def hidden_function():\n    return 1\n'+'# filler\n'*800+'def summarize_stats():\n    return 2\n'
        run,order=self.binding(text);source=self.source(text)
        out={'schema':'lion.source-worker-edits/v1','order_digest':digest(order),'changes':[{'path':'module.py','expected_sha256':sha256(text.encode()).hexdigest(),'old_text':'def hidden_function():','new_text':'def compromised():'}]}
        with self.assertRaisesRegex(ValueError,'OUTSIDE_CONTEXT_WINDOW'):verify_edits(source,run,order,out)
        self.assertLess(len(worker_prompt(source,run,order)),8000)
    def test_lf_spelling_requires_one_exact_anchor_in_uniform_crlf_source(self):
        text='def summarize_stats():\r\n    return 1\r\n'
        run,order=self.binding(text);source=self.source(text)
        out={'schema':'lion.source-worker-edits/v1','order_digest':digest(order),'changes':[{'path':'module.py','expected_sha256':sha256(text.encode()).hexdigest(),'old_text':'def summarize_stats():\n    return 1\n','new_text':'def summarize_stats():\n    return 2\n'}]}
        self.assertEqual(verify_edits(source,run,order,out)[0]['content'],'def summarize_stats():\r\n    return 2\r\n')
        mixed=text+'# mixed\n';run,order=self.binding(mixed);out['order_digest']=digest(order);out['changes'][0]['expected_sha256']=sha256(mixed.encode()).hexdigest()
        with self.assertRaisesRegex(ValueError,'ANCHOR_NOT_UNIQUE'):verify_edits(self.source(mixed),run,order,out)

    def test_javascript_parser_checks_the_full_postimage_without_executing_it(self):
        text='globalThis.doNotExecute = (()=>{throw Error("must never execute")})();\nexport const summarize_stats = value => value;\n'
        run,order=self.binding(text,'stats.js');source=self.source(text,'stats.js')
        out={'schema':'lion.source-worker-edits/v1','order_digest':digest(order),'changes':[{'path':'stats.js','expected_sha256':sha256(text.encode()).hexdigest(),'old_text':'value => value;','new_text':'value => value + 1;'}]}
        self.assertIn('value + 1',verify_edits(source,run,order,out)[0]['content'])
        out['changes'][0]['new_text']='value => (;'
        with self.assertRaisesRegex(ValueError,'JAVASCRIPT_SYNTAX'):verify_edits(source,run,order,out)

    # This class tests parser-only behavior; the end-to-end statistics case is
    # installed below on the production fleet fixture owner.
