import json,time,unittest
from copy import deepcopy
from pathlib import Path
from threading import Event
import test_fleet_r16_7 as fixture
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_worker import intent_digest
from lion_studio.development_behavior import verify_behavior,_validated
from lion_studio.store import digest,ConflictError

FIXTURE=json.loads((Path(__file__).parent/'fixtures/launcher_rejected_r16_7_8.json').read_text(encoding='utf-8'))
BASE=FIXTURE['before'];BAD=FIXTURE['candidate']
GOOD=BAD.replace('    try:', '    outcome = "SUCCESS"\n    try:',1).replace('e.code == 0','e.code is None or e.code == 0')

class RevisionTests(unittest.TestCase):
    invoke=fixture.FleetTests.invoke
    setUp=fixture.FleetTests.setUp
    until=fixture.FleetTests.until
    wait_for=fixture.FleetTests.wait_for
    start=fixture.FleetTests.start
    def ready(self,bad_second=False):
        first=fixture.FleetTests.ready(self)
        (self.root/'run_studio.py').write_bytes(BASE.encode())
        run=self.service.prepare({'id':'development-revision','description':'Dodaj pod koniec programu print ze statystykami wykonania',
            'execution_mode':'IMPLEMENT','ref':{'kind':'SOURCE_FILE','id':'run_studio.py'},
            'source_selection':[{'path':'run_studio.py','sha256':__import__('hashlib').sha256(BASE.encode()).hexdigest()}]})['run']
        original=self.owner.plan_factory
        def plan(data):
            p=original(data);p['steps'][0].update(target_refs=[run['branch']['root_id']],source_refs=['run_studio.py'])
            t=p['worker_tasks'][0];t['order'].update(request_id=run['id'],intent_digest=intent_digest(run),
                instruction='Dodaj statystyki wykonania programu zgodne z trusted_behavior_contract; obsłuż uwagi review_feedback.',source_refs=['run_studio.py'])
            return p
        self.owner.plan_factory=plan;self.calls=[];self.reviews=[]
        def local(op,args):
            if op=='runtime.binding':return {'enabled':True,'binding_digest':'a'*64,'local_model_url':'http://127.0.0.1:8772'}
            data=prompt_data(args['message']);self.calls.append(data)
            content=BAD if len(self.calls)==1 else BAD+'\n# unresolved defect\n' if bad_second else GOOD
            f=data['files'][0]
            out={'schema':'lion.source-worker-edits/v1','order_digest':data['order_digest'],
                'changes':[{'path':f['path'],'expected_sha256':f['sha256'],'old_text':f['content'],'new_text':content}]}
            return {'status':'COMPLETED','provider':'local_model','answer':json.dumps(out),
                'runtime_model_receipt':{'requested_recipient':'local_model','endpoint':'http://127.0.0.1:8772/v1/chat/completions','model_inference_observed':True,'request_payload_sha256':digest(out)}}
        self.service.invoke=local
        def review(data,pin):
            self.reviews.append(data)
            failed=data['checks']['behavioral_tests']=='FAIL'
            return {'schema':'lion.source-worker-review/v1','request_id':data['request_id'],'review_digest':pin,
                'verdict':'REJECT' if failed else 'APPROVE','summary':'Sprawdzenie zachowania',
                'findings':data['behavior_evidence']['findings'] if failed else [],'unverified':[]}
        self.owner.review_factory=review
        return run
    def test_actual_failed_launcher_is_revised_reviewed_and_reconciled(self):
        run=self.ready();self.start(run)
        r=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN','BLOCKED'})
        self.assertEqual(r['state'],'CHANGES_APPLIED',r.get('reason'))
        self.assertEqual(len(self.calls),2);self.assertEqual(len({digest(d) for d in self.reviews}),2)
        self.assertEqual(self.reviews[0]['checks']['behavioral_tests'],'FAIL')
        self.assertEqual(next(d for d in self.reviews if d['candidate_round']==2)['checks']['behavioral_tests'],'PASS')
        self.assertNotEqual(self.calls[0]['files'],self.calls[1]['files'])
        self.assertEqual(self.calls[1]['files'][0]['content'],BAD)
        self.assertIn('review_feedback',self.calls[1]);self.assertNotEqual(self.calls[0]['request_id'],self.calls[1]['request_id'])
        self.assertEqual(len(r['candidate_history']),1)
        self.assertEqual(r['candidate_history'][0]['candidate_changes'][0]['content'],BAD)
        self.assertEqual((self.root/'run_studio.py').read_text(),GOOD)
        self.assertGreaterEqual(len(r['behavior_verification']['cases']),6)
        phases=self.service._mission(r).snapshot(run['id'])['phases']
        self.assertTrue(all(p['result']['state']=='PASS' for p in phases),phases)
        self.assertEqual(r['candidate_round'],2)
    def test_exhaustion_cannot_loop_or_write(self):
        run=self.ready(bad_second=True);self.start(run)
        r=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(r['state'],'REJECTED',r.get('reason'));self.assertIn('REPAIR_BUDGET',r['reason'])
        self.assertEqual(len(self.calls),2);self.assertEqual((self.root/'run_studio.py').read_text(),BASE)
        before=len(self.owner.calls)
        for _ in range(4):self.service.observe(run['id'])
        self.assertEqual(len(self.owner.calls),before)
    def test_approve_cannot_override_failing_independent_checks(self):
        run=self.ready(bad_second=True)
        self.owner.review_factory=lambda d,p:{'schema':'lion.source-worker-review/v1','request_id':d['request_id'],
            'review_digest':p,'verdict':'APPROVE','summary':'OK','findings':[],'unverified':[]}
        self.start(run);r=self.until(run['id'],{'REJECTED','CHANGES_APPLIED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(r['state'],'REJECTED');self.assertEqual(len(self.calls),2)
        self.assertEqual((self.root/'run_studio.py').read_text(),BASE)
    def test_needs_evidence_stops_without_fabricating_tests(self):
        run=fixture.FleetTests.ready(self);calls=[]
        self.owner.review_factory=lambda d,p:({'schema':'lion.source-worker-review/v1','request_id':d['request_id'],
            'review_digest':p,'verdict':'NEEDS_EVIDENCE','summary':'Brak dowodu','findings':[],'unverified':['test integracyjny']})
        self.start(run);r=self.until(run['id'],{'REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(r['state'],'REJECTED');self.assertEqual(len(self.local_calls),1)
        self.assertIn('NEEDS_EVIDENCE',r['reason'])
    def test_cancel_during_revision_does_not_apply_or_replay(self):
        run=self.ready();invoke=self.service.invoke;entered,release=Event(),Event();self.addCleanup(release.set)
        def held(op,args):
            if op=='runtime.model.invoke' and len(self.calls)==1:entered.set();release.wait(8)
            return invoke(op,args)
        self.service.invoke=held;self.start(run);self.assertTrue(entered.wait(10))
        r=self.service.get(run['id'])['run'];self.service.cancel({'id':run['id'],'expected_revision':r['revision']})
        release.set();self.wait_for(lambda:run['id'] not in self.service.fleet.jobs)
        self.assertEqual(self.service.get(run['id'])['run']['state'],'CANCELLED')
        self.assertEqual((self.root/'run_studio.py').read_text(),BASE)
    def test_correct_first_candidate_carries_without_extra_inference(self):
        run=fixture.FleetTests.ready(self);self.start(run)
        r=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(r['state'],'CHANGES_APPLIED',r.get('reason'));self.assertEqual(len(self.local_calls),1)
        self.assertEqual(r['candidate_history'],[])
        self.assertEqual(r['candidate_round'],1)
        for phase in ('LOCAL_REVISION','VERIFY_REVISION','SAAS_REVISION_REVIEW'):
            states=self.service._mission(r).snapshot(run['id'])['phases']
            self.assertEqual(next(p for p in states if p['phase_id']==phase)['result']['state'],'PASS')

    def test_changed_source_before_revision_cannot_be_written(self):
        run=self.ready();review=self.owner.review_factory
        def mutate(data,pin):
            value=review(data,pin)
            if data['candidate_round']==1:(self.root/'run_studio.py').write_bytes(('# external edit\n'+BASE).encode())
            return value
        self.owner.review_factory=mutate;self.start(run)
        r=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN','BLOCKED'})
        self.assertNotEqual(r['state'],'CHANGES_APPLIED');self.assertEqual(len(self.calls),1)
        self.assertEqual((self.root/'run_studio.py').read_text(),'# external edit\n'+BASE)

    def test_revision_in_progress_after_restart_requires_readback_not_inference(self):
        run=self.ready();invoke=self.service.invoke;entered,release=Event(),Event();self.addCleanup(release.set)
        def held(op,args):
            if op=='runtime.model.invoke' and len(self.calls)==1:entered.set();release.wait(8)
            return invoke(op,args)
        self.service.invoke=held;self.start(run);self.assertTrue(entered.wait(10))
        from lion_studio.development_fleet import FleetWorkflow
        reader=FleetWorkflow(self.service)
        with self.service.lock:
            row=self.service._load(run['id']);r=reader.observe(row,deepcopy(row['payload']))['run']
        self.assertEqual(r['state'],'OUTCOME_UNKNOWN');self.assertIn('NO_REPLAY',r['reason'])
        release.set();self.wait_for(lambda:run['id'] not in self.service.fleet.jobs)
        self.assertEqual((self.root/'run_studio.py').read_text(),BASE)

    def test_specific_launcher_print_goal_does_not_import_entire_application(self):
        fixture.FleetTests.ready(self);(self.root/'run_studio.py').write_bytes(BASE.encode())
        (self.root/'statistics_observations.py').write_text('def statistics_execution(): return 1\n')
        r=self.service.prepare({'id':'narrow-launcher','execution_mode':'IMPLEMENT',
            'description':'Dodaj pod koniec programu print ze statystykami wykonania',
            'ref':{'kind':'SOURCE_FILE','id':'run_studio.py'}})['run']
        self.assertEqual([p['path'] for p in r['source_pins']],['run_studio.py'])
        self.assertEqual(r['coverage']['functional_source_selection']['basis'],'SELECTED_LAUNCHER_PROCESS_STATS_V1')
        self.assertIn('trusted_behavior_contract',prompt_data(r['prompt_preview']))

    def test_exact_primary_launcher_scope_drops_implicit_import_closure(self):
        fixture.FleetTests.ready(self);(self.root/'run_studio.py').write_bytes(BASE.encode())
        from lion_studio.development_sources import automatic_sources
        seeds=[{'path':p,'sha256':self.service.source.read(p)['sha256']} for p in ('run_studio.py','core.py')]
        paths,report=automatic_sources(self.service.source,'Dodaj print ze statystykami wykonania programu',seeds,primary_path='run_studio.py')
        self.assertEqual([p['path'] for p in paths],['run_studio.py'])
        self.assertEqual(report['excluded'],[{'path':'core.py','reason':'OUTSIDE_SELECTED_LAUNCHER_PROCESS_STATS_SCOPE'}])
        broad,_=automatic_sources(self.service.source,'Rozwiń system statystyk',seeds,primary_path='run_studio.py')
        self.assertTrue({'run_studio.py','core.py'}<={p['path'] for p in broad})

    def test_legacy_mission_selection_is_preserved(self):
        fixture.FleetTests.ready(self)
        self.assertIs(self.service.fleet.mission_for({}),self.service.fleet.mission)
        self.assertIs(self.service.fleet.mission_for({'repair_policy':'FINITE_REVIEW_REPAIR_V1'}),self.service.fleet.revision_mission)

class BehaviorTests(unittest.TestCase):
    def run_for(self,code):return {'description':'statystyki wykonania programu','source_baseline':{'run_studio.py':BASE},'candidate_changes':[{'path':'run_studio.py','content':code}]}
    def test_actual_failure_and_correction(self):
        bad=verify_behavior(self.run_for(BAD));good=verify_behavior(self.run_for(GOOD))
        from hashlib import sha256
        self.assertEqual(sha256(BASE.encode()).hexdigest(),FIXTURE['before_sha256'])
        self.assertEqual(sha256(BAD.encode()).hexdigest(),FIXTURE['candidate_sha256'])
        self.assertEqual(bad['status'],'FAIL');self.assertEqual(good['status'],'PASS')
        self.assertEqual([r['case'] for r in bad['cases'] if r['status']=='FAIL'],['normal return','SystemExit(None)'])
    def test_dangerous_and_unbounded_constructs_are_never_executed(self):
        for body in ['open("x","w")','import os','while True: pass','print(main.__globals__)','a = "x" * 999999999','exec("x")']:
            with self.subTest(body=body):
                code=BASE.replace('    main(["--port", "18765", *sys.argv[1:]])','    '+body)
                self.assertEqual(verify_behavior(self.run_for(code))['status'],'FAIL')
    def test_general_code_is_not_claimed_as_tested(self):
        run=self.run_for(GOOD);run['description']='Dodaj komentarz'
        self.assertEqual(verify_behavior(run)['status'],'NOT_RUN')

if __name__=='__main__':unittest.main()
