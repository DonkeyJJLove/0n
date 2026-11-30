"""Source-owner boundaries with controlled gateway/LOCAL replies, no live SaaS.

Fresh tasks reach the planner with selected context. The explicit discovery
API remains available; its keyword ranking does not define default write scope.
"""
import json,unittest
from copy import deepcopy
from unittest.mock import patch
import test_fleet_r16_7 as fixture
from fleet_fixture_r16_7 import outline_reply
from lion_studio.development_sources import automatic_sources
from lion_studio.development_sources import discover
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import ConflictError

GOAL='Stwórz podsumowanie wykonania programu, takie ogólne statystyki'

class AutomaticContextTests(unittest.TestCase):
    setUp=fixture.FleetTests.setUp
    ready=fixture.FleetTests.ready
    start=fixture.FleetTests.start
    until=fixture.FleetTests.until
    invoke=fixture.FleetTests.invoke
    wait_for=fixture.FleetTests.wait_for

    def fresh(self,description=GOAL,**extra):
        self.previous=self.ready();self.previous_record=deepcopy(self.service._load(self.previous['id']))
        (self.root/'run_studio.py').write_text('from execution_stats import summarize_stats\n')
        (self.root/'execution_stats.py').write_text('def summarize_stats(tasks):\n    return len(tasks)\n')
        (self.root/'stats-view.js').write_text('export const renderStats = stats => String(stats);\n')
        return self.service.prepare({'id':'fresh-statistics','execution_mode':'IMPLEMENT','description':description,
            'ref':{'kind':'SOURCE_FILE','id':'run_studio.py'},**extra})['run']

    def test_new_goal_reaches_model_with_only_selected_source_and_original_description(self):
        description='Dodaj na końcu podsumowanie działania aplikacji.'
        run=self.fresh(description=description);paths=[p['path'] for p in run['source_pins']]
        self.assertEqual(paths,['run_studio.py'])
        self.assertEqual(run['description'],description)
        self.assertEqual(run['planning_data']['description'],description)
        self.assertEqual(prompt_data(run['prompt_preview'])['description'],description)
        report=run['coverage']['functional_source_selection'];self.assertEqual(report['basis'],'MODEL_INTERPRETATION_SOURCE_CONTEXT_V1')
        # The wire carries the original description once, alongside context.
        self.assertEqual(run['planning_data']['functional_context'],{key:value for key,value in report.items() if key!='description'})
        self.assertEqual(set(paths),{p['path'] for p in prompt_data(run['prompt_preview'])['source_package']})
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0);self.assertFalse(self.local_calls)
        self.assertEqual(self.service._load(self.previous['id']),self.previous_record)

    def test_exact_comment_goal_keeps_selected_file_scope(self):
        self.ready();(self.root/'statistics.py').write_text('def count_tasks():\n    return 0\n')
        run=self.service.prepare({'id':'local-comment','execution_mode':'IMPLEMENT','description':'Dodaj komentarz: Coś tam',
            'ref':{'kind':'SOURCE_FILE','id':'core.py'}})['run']
        self.assertEqual([p['path'] for p in run['source_pins']],['core.py'])
        self.assertEqual(run['coverage']['functional_source_selection']['basis'],'MODEL_INTERPRETATION_SOURCE_CONTEXT_V1')

    def test_existing_import_pins_do_not_consume_new_context_recommendations(self):
        self.ready();seeds=[]
        for i in range(6):
            path='bootstrap'+str(i)+'.py';(self.root/path).write_text('VALUE = 1\n');row=self.service.source.read(path)
            seeds.append({'path':path,'sha256':row['sha256']})
        (self.root/'statistics_summary.py').write_text('def summarize_stats(tasks):\n    return len(tasks)\n')
        (self.root/'statistics-view.js').write_text('export const renderStats = stats => String(stats);\n')
        sources,report=automatic_sources(self.service.source,GOAL,seeds)
        self.assertTrue({s['path'] for s in seeds}|{'statistics_summary.py','statistics-view.js'} <= {s['path'] for s in sources})
        self.assertEqual(len(report['evidence']),2)

    def test_import_matches_a_module_path_not_an_arbitrary_filename_suffix(self):
        self.ready();(self.root/'run_studio.py').write_text('from server import main\n')
        (self.root/'server.py').write_text('def main():\n    return 1\n')
        (self.root/'check_server.py').write_text('def check():\n    return 1\n')
        found=discover(self.service.source,'Rozwiń server',['run_studio.py'])
        rows={r['path']:r for r in found['candidates']}
        self.assertEqual(rows['server.py']['reason'],'IMPORTED_MODULE')
        self.assertEqual(rows['check_server.py']['reason'],'QUERY_AND_SOURCE_MATCH')

    def test_manual_selection_has_precedence(self):
        self.ready();row=self.service.source.read('core.py')
        run=self.fresh(source_selection=[{'path':'core.py','sha256':row['sha256']}])
        self.assertEqual([p['path'] for p in run['source_pins']],['core.py'])
        self.assertEqual(run['coverage']['functional_source_selection']['basis'],'EXPLICIT_PINNED_SOURCE_SET')

    def test_repeated_prepare_returns_pinned_program_without_rediscovery(self):
        run=self.fresh();(self.root/'execution_stats.py').write_text('# edited after preparation\n')
        with patch('lion_studio.development_sources.discover',side_effect=AssertionError('must not rediscover')):
            again=self.service.prepare({'id':run['id'],'execution_mode':'IMPLEMENT','description':GOAL,'ref':{'kind':'SOURCE_FILE','id':'run_studio.py'}})['run']
        self.assertEqual(again['digest'],run['digest']);self.assertEqual(again['source_pins'],run['source_pins'])
        # An unselected import is context to request, not an admitted write pin.
        self.service._current(again)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        (self.root/'run_studio.py').write_text('# selected file edited after preparation\n')
        with self.assertRaisesRegex(ConflictError,'DEVELOPMENT_(SUBJECT|SOURCE)_CHANGED'):self.start(again)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_scope_budget_keeps_seed_and_records_large_excluded_suggestion(self):
        self.ready();(self.root/'summary_statistics.py').write_text('# summary\n'*60000)
        row=self.service.source.read('core.py')
        sources,report=automatic_sources(self.service.source,GOAL,[{'path':'core.py','sha256':row['sha256']}])
        self.assertEqual([s['path'] for s in sources],['core.py']);self.assertEqual(report['excluded'],[{'path':'summary_statistics.py','reason':'SOURCE_SCOPE_BUDGET'}])

    def test_changed_discovery_pin_is_not_silently_accepted(self):
        self.ready();(self.root/'statistics.py').write_text('def summary():\n    return 0\n')
        from lion_studio.development_sources import discover
        original=discover
        def racing(*args,**kwargs):
            result=original(*args,**kwargs);(self.root/'statistics.py').write_text('# raced\n');return result
        row=self.service.source.read('core.py')
        with patch('lion_studio.development_sources.discover',side_effect=racing):
            with self.assertRaisesRegex(ValueError,'SELECTION_CHANGED'):
                automatic_sources(self.service.source,GOAL,[{'path':'core.py','sha256':row['sha256']}])

    def test_typed_input_need_requires_new_pinned_program_before_two_workers_can_write(self):
        run=self.fresh();before={p:(self.root/p).read_bytes() for p in ['run_studio.py','execution_stats.py','stats-view.js']}
        self.assertEqual([p['path'] for p in run['source_pins']],['run_studio.py'])
        # Controlled planner output proves typed-gap handling, not a live
        # model's interpretation of the natural-language statistics request.
        self.owner.plan_factory=lambda data:{'schema':'lion.fleet-implementation-plan/v2',
            'title':'Potrzebne źródła','summary':'Najpierw odczytaj implementację i widok.',
            'steps':[{'id':'scope','title':'Kontekst','description':'Poproś o konkretne pliki.',
                'source_refs':['run_studio.py'],'target_refs':['source:run_studio.py'],'depends_on':[],
                'verification':['Źródła mają bieżące przypięcia.']}],
            'unknowns':[],'changes':[],'worker_tasks':[],
            'needs':[{'kind':'INPUT_FILE','path':path,'reason':'Potrzebny kod przed zleceniem implementacji.'}
                for path in ('execution_stats.py','stats-view.js')]}
        self.start(run)
        first=self.until(run['id'],{'NEEDS_SOURCE','REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN'})
        self.assertEqual(first['state'],'NEEDS_SOURCE',first.get('reason'))
        self.assertEqual(self.local_calls,[])
        self.assertEqual({p:(self.root/p).read_bytes() for p in before},before)
        self.assertEqual({n['path'] for n in first['coordination']['needs']},{'execution_stats.py','stats-view.js'})
        first_record=deepcopy(self.service._load(first['id']))
        sends=self.owner.count('runtime.conversations.chat')
        selection=[{'path':path,'sha256':self.service.source.read(path)['sha256']} for path in before]
        next_run=self.service.prepare({'id':'statistics-with-requested-inputs','execution_mode':'IMPLEMENT',
            'description':GOAL,'ref':{'kind':'SOURCE_FILE','id':'run_studio.py'},
            'source_selection':selection,'predecessor_id':first['id']})['run']
        self.assertEqual(next_run['state'],'PREPARED',next_run.get('reason'))
        self.assertEqual({p['path'] for p in next_run['source_pins']},set(before))
        self.assertEqual(next_run['coverage']['functional_source_selection']['basis'],'EXPLICIT_PINNED_SOURCE_SET')
        self.assertEqual(next_run['coordination']['predecessor_id'],first['id'])
        self.assertNotIn('operator_activation',next_run)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),sends)
        self.assertEqual(self.local_calls,[])
        def plan(data):
            tasks=[];steps=[]
            for i,path in enumerate(['execution_stats.py','stats-view.js'],1):
                tasks.append({'id':'t'+str(i),'drone_id':'drone:builder-%02d'%i,'depends_on':[],
                    'order':{'schema':'lion.source-worker-order/v1','request_id':data['request_id'],'intent_digest':data['intent_digest'],
                    'worker_ref':'worker.source.local','instruction':'Dodaj tasks_total w podsumowaniu i widoku.','source_refs':[path],'verification':['Wartość tasks_total wynika z wejścia.']}})
                steps.append({'id':'s'+str(i),'title':'Statystyki','description':'Implementacja i sprawdzenie.','source_refs':[path],
                    'target_refs':['source:'+path],'depends_on':[],'verification':['tasks_total dostępne.']})
            return {'schema':'lion.fleet-implementation-plan/v1','title':'Statystyki','summary':'Agregacja i widok.',
                'steps':steps,'unknowns':[],'changes':[],'worker_tasks':tasks}
        self.owner.plan_factory=plan
        replacements={'execution_stats.py':"def summarize_stats(tasks):\n    return {'tasks_total': len(tasks)}\n",
            'stats-view.js':'export const renderStats = stats => String(stats.tasks_total);\n'}
        parent_invoke=self.service.invoke
        def invoke(op,args):
            if op=='runtime.binding':return parent_invoke(op,args)
            if args.get('instruction_profile')=='LOCAL_TASK_OUTLINE_V1':return outline_reply(args,self.outline_calls)
            data=prompt_data(args['message']);self.local_calls.append(data);row=data['files'][0]
            value={'schema':'lion.source-worker-edits/v1','order_digest':data['order_digest'],'changes':[{'path':row['path'],
                'expected_sha256':row['sha256'],'old_text':row['content'],'new_text':replacements[row['path']]}]}
            return {'status':'COMPLETED','provider':'local_model','answer':json.dumps(value),'runtime_model_receipt':{
                'requested_recipient':'local_model','endpoint':'http://127.0.0.1:8772/v1/chat/completions','model_inference_observed':True,'request_payload_sha256':'b'*64}}
        self.service.invoke=invoke;self.start(next_run)
        result=self.until(next_run['id'],{'CHANGES_APPLIED','NEEDS_SOURCE','REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'));self.assertEqual(len(self.local_calls),2)
        self.assertEqual(result['saas_review']['verdict'],'APPROVE');self.assertEqual(result['change_bundle']['status'],'APPLIED')
        for path in replacements:self.assertIn('tasks_total',(self.root/path).read_text())
        self.assertEqual((self.root/'run_studio.py').read_bytes(),before['run_studio.py'])
        self.assertEqual(self.service._load(first['id']),first_record)
        self.assertEqual(self.service._load(self.previous['id']),self.previous_record)
