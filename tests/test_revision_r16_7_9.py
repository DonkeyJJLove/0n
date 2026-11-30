import json,unittest
from pathlib import Path
from copy import deepcopy
import test_fleet_r16_7 as fixture
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_worker import intent_digest,worker_prompt,REVISION_PROMPT_CHARACTERS
from lion_studio.development_fleet import FleetWorkflow,Overlay
from lion_studio.development_revision import feedback,worker_feedback
from lion_studio.development_behavior import verify_behavior,CONTRACT
from lion_studio.store import digest

INCIDENT=json.loads((Path(__file__).parent/'fixtures/launcher_rejected_r16_7_9.json').read_text(encoding='utf-8'))
BASE=INCIDENT['before'];FIRST=INCIDENT['first'];SECOND=INCIDENT['second']
GOOD=SECOND.replace('    try:\n','    outcome = "SUCCESS"\n    try:\n',1)

class ActualRevisionTests(unittest.TestCase):
    setUp=fixture.FleetTests.setUp;invoke=fixture.FleetTests.invoke;until=fixture.FleetTests.until;wait_for=fixture.FleetTests.wait_for;start=fixture.FleetTests.start
    def ready(self,*,second_fails=False):
        fixture.FleetTests.ready(self);(self.root/'run_studio.py').write_bytes(BASE.encode())
        run=self.service.prepare({'id':'development-incident9','description':INCIDENT['description'],'execution_mode':'IMPLEMENT',
            'ref':{'kind':'SOURCE_FILE','id':'run_studio.py'},'source_selection':[{'path':'run_studio.py','sha256':INCIDENT['sha256']['before']}]})['run']
        original=self.owner.plan_factory
        def plan(data):
            p=original(data);p['steps'][0].update(target_refs=[run['branch']['root_id']],source_refs=['run_studio.py'])
            p['worker_tasks'][0]['order']={**INCIDENT['order'],'request_id':run['id'],'intent_digest':intent_digest(run)}
            return p
        self.owner.plan_factory=plan;self.calls=[];self.prompts=[];self.reviews=[]
        def local(op,args):
            if op=='runtime.binding':return {'enabled':True,'binding_digest':'a'*64,'local_model_url':'http://127.0.0.1:8772'}
            data=prompt_data(args['message']);self.calls.append(data);self.prompts.append(args['message']);f=data['files'][0]
            if data.get('proposal_basis')=='REJECTED_CANDIDATE_POSTIMAGE':
                # This controlled adapter only repairs if the real rejected
                # postimage and executable counterexamples reached its input.
                self.assertEqual(f['content'],FIRST);fb=data['review_feedback']
                self.assertEqual(fb['findings'],INCIDENT['first_review']['findings'])
                self.assertGreaterEqual(len(fb['counterexamples']),3)
                self.assertTrue(all(c['violations'] for c in fb['counterexamples']))
                content=SECOND if second_fails else GOOD
            else:
                self.assertEqual(f['content'],BASE);content=FIRST
            out={'schema':'lion.source-worker-edits/v1','order_digest':data['order_digest'],'changes':[{'path':f['path'],
                'expected_sha256':f['sha256'],'old_text':f['content'],'new_text':content}]}
            return {'status':'COMPLETED','provider':'local_model','answer':json.dumps(out),
                'runtime_model_receipt':{'requested_recipient':'local_model','endpoint':'http://127.0.0.1:8772/v1/chat/completions','model_inference_observed':True,'request_payload_sha256':digest(out)}}
        self.service.invoke=local
        def review(data,pin):
            self.reviews.append(data)
            if data['candidate_round']==1:
                return {**deepcopy(INCIDENT['first_review']),'request_id':run['id'],'review_digest':pin}
            checks=data['behavior_evidence'];passed=checks['status']=='PASS'
            return {'schema':'lion.source-worker-review/v1','request_id':run['id'],'review_digest':pin,
                'verdict':'APPROVE' if passed else 'REJECT','summary':'Kontrola kandydata','findings':[] if passed else checks['findings'],'unverified':[]}
        self.owner.review_factory=review
        return run
    def test_actual_first_candidate_repair_sees_postimage_and_all_actionable_findings(self):
        run=self.ready();self.start(run);r=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN','BLOCKED'})
        self.assertEqual(r['state'],'CHANGES_APPLIED',r.get('reason'));self.assertEqual(len(self.calls),2)
        self.assertEqual((self.root/'run_studio.py').read_text(),GOOD)
        self.assertEqual(r['candidate_history'][0]['candidate_changes'][0]['content'],FIRST)
        self.assertEqual(r['behavior_verification']['status'],'PASS');self.assertEqual(len(r['behavior_verification']['cases']),9)
        self.assertNotEqual(self.calls[0]['files'][0]['sha256'],self.calls[1]['files'][0]['sha256'])
        self.assertLessEqual(max(map(len,self.prompts)),REVISION_PROMPT_CHARACTERS)
        self.assertEqual(r['source_pins'][0]['sha256'],INCIDENT['sha256']['before'])
    def test_actual_second_failure_names_the_unfixed_case_not_only_the_budget(self):
        run=self.ready(second_fails=True);self.start(run);r=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(r['state'],'REJECTED',r.get('reason'));self.assertEqual((self.root/'run_studio.py').read_text(),BASE)
        self.assertEqual(r['terminal_detail']['code'],'FLEET_BEHAVIOR_CHECK_FAILED')
        self.assertIn('normal return',r['reason']);self.assertIn('REPAIR_BUDGET',r['reason'])
        self.assertTrue(any('normal return' in e['message'] for e in r['observations']['events']))
    def test_natural_polish_stopping_goal_keeps_primary_launcher_scope(self):
        fixture.FleetTests.ready(self);(self.root/'run_studio.py').write_bytes(BASE.encode())
        from lion_studio.development_sources import automatic_sources
        seeds=[{'path':p,'sha256':self.service.source.read(p)['sha256']} for p in ('run_studio.py','core.py')]
        rows,report=automatic_sources(self.service.source,INCIDENT['description'],seeds,primary_path='run_studio.py')
        self.assertEqual([x['path'] for x in rows],['run_studio.py']);self.assertEqual(len(report['excluded']),1)

class FeedbackTests(unittest.TestCase):
    def proposal(self,content):return {'repair_policy':'FINITE_REVIEW_REPAIR_V2','description':INCIDENT['description'],
        'source_baseline':{'run_studio.py':BASE},'candidate_changes':[{'path':'run_studio.py','content':content,'expected_sha256':INCIDENT['sha256']['before']}]}
    def test_old_actual_observation_reproduces_without_new_interpretation(self):
        run=self.proposal(SECOND);run['repair_policy']='FINITE_REVIEW_REPAIR_V1';r=verify_behavior(run)
        self.assertEqual(r['status'],'FAIL');self.assertEqual(r['cases'],[]);self.assertIn('call target',r['findings'][0])
    def test_actionable_tail_is_never_starved_by_earlier_prose(self):
        value=deepcopy(INCIDENT['first_review']);value['findings']=['x'*500 for _ in range(11)]+['CRITICAL_LAST_FINDING']
        b=verify_behavior(self.proposal(FIRST));f=feedback(value,b,'f'*64,policy='FINITE_REVIEW_REPAIR_V2',candidate_changes=self.proposal(FIRST)['candidate_changes'])
        p=worker_feedback(f);self.assertEqual(p['findings'],value['findings']);self.assertEqual(p['unverified'],value['unverified']);self.assertEqual(len(p['counterexamples']),5)
        self.assertEqual(len(p['regression_contract']),9)
        self.assertEqual(p['regression_contract'][0]['expected']['outcome'],'SUCCESS')
    def test_feedback_budget_fails_before_model_instead_of_slicing_findings(self):
        value=deepcopy(INCIDENT['first_review']);value['findings']=['x'*1000 for _ in range(12)]
        b=verify_behavior(self.proposal(FIRST));run=self.proposal(FIRST);run.update(id='budget-repair',candidate_round=2,budget={'worker_seconds':300},program={'mission_id':'audit'},
            local_runtime_binding={'binding_digest':'a'*64,'local_model_url':'http://127.0.0.1:8772'},prompt_language='LPCL/1.2',context_policy='PINNED_SOURCE_WINDOWS_V1',planning_data={'trusted_behavior_contract':CONTRACT})
        run['repair_feedback']=feedback(value,b,'f'*64,policy=run['repair_policy'],candidate_changes=run['candidate_changes'])
        spec={'id':'t1','drone_id':'drone:builder-01','order':INCIDENT['order']};child,order=FleetWorkflow.child_order(run,spec,{'run_studio.py':FIRST})
        with self.assertRaisesRegex(ValueError,'CONTEXT_BUDGET'):worker_prompt(Overlay({'run_studio.py':FIRST}),child,order)

if __name__=='__main__':unittest.main()
