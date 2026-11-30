import json,time,unittest
from copy import deepcopy
import test_branch_canonical_r16_1 as fixture
from fleet_fixture_r16_7 import FleetOwner,outline_reply,start_execution,bound_worker_reply
from lion_studio.development_worker import intent_digest

class FleetTests(unittest.TestCase):
    setUp=fixture.BranchCanonicalR161Tests.setUp
    invoke=fixture.BranchCanonicalR161Tests.invoke
    wait_for=fixture.BranchCanonicalR161Tests.wait_for
    def ready(self,two=False,budget=None,long=False):
        if long:(self.root/'core.py').write_text('# context line\n'*180+self.original.decode())
        self.owner=FleetOwner();self.hub.invoke=self.owner;self.local_calls=[];self.outline_calls=[]
        def invoke(op,args):
            if op=='runtime.binding':return {'enabled':True,'binding_digest':'a'*64,'local_model_url':'http://127.0.0.1:8772'}
            if args.get('instruction_profile')=='LOCAL_TASK_OUTLINE_V1':return outline_reply(args,self.outline_calls)
            from lion_studio.cognitive_prompt import prompt_data
            data=prompt_data(args['message']) if args['message'].startswith('RUN=cognitive-') else json.loads(args['message'].split('\nDATA:\n',1)[1]);self.local_calls.append(data)
            f=data['files'][0];first=f['content']
            out={'schema':'lion.source-worker-edits/v1','order_digest':data['order_digest'],'changes':[{'path':f['path'],'expected_sha256':f['sha256'],'old_text':first,'new_text':'# test\n'+first}]}
            return bound_worker_reply(args,{'status':'COMPLETED','provider':'local_model','answer':json.dumps(out),'runtime_model_receipt':{'requested_recipient':'local_model','endpoint':'http://127.0.0.1:8772/v1/chat/completions','model_inference_observed':True,'request_payload_sha256':'b'*64}})
        self.service.invoke=invoke
        self.broker.on_readback=lambda rid:self.service.advance_pending(request_id=rid)
        self.broker.max_watch_seconds=30
        run=self.service.prepare({'id':'development-fleet','execution_mode':'IMPLEMENT','description':'Dodaj komentarz: test','ref':{'kind':'SOURCE_FILE','id':'core.py'},'budget':budget or {}})['run']
        def plan(data):
            tasks=[]
            for i in range(2 if two else 1):
                tasks.append({'id':'t'+str(i+1),'drone_id':'drone:builder-%02d'%(i+1),'depends_on':[] if i==0 else ['t1'],
                    'order':{'schema':'lion.source-worker-order/v1','request_id':run['id'],'intent_digest':intent_digest(run),
                     'worker_ref':'worker.source.local','instruction':'Dodaj komentarz test.','source_refs':['core.py'],'verification':['Komentarz test; AST bez zmian.']}})
            return {'schema':'lion.fleet-implementation-plan/v1','title':'Pełny plan','summary':'Zakres, implementacja i sprawdzenie.',
                'steps':[{'id':'s1','title':'Implementacja','description':'Wykonaj zadania, zweryfikuj, zachowaj rollback.',
                'target_refs':[run['branch']['root_id']],'source_refs':['core.py'],'depends_on':[],'verification':['Komentarz istnieje.']}],
                'unknowns':[],'changes':[],'worker_tasks':tasks}
        self.owner.plan_factory=plan
        return run
    def start(self,run):return start_execution(self.service,run)
    def until(self,id,states,*,admitted_deadline=None):
        # Compiler integration callers wait within the mission's existing
        # admitted budget; the ordinary short fixture wait stays unchanged.
        deadline=time.monotonic()+(15 if admitted_deadline is None else max(0,admitted_deadline-time.time()))
        while time.monotonic()<deadline:
            r=self.service.observe(id)['run']
            if r['state'] in states|{'OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN'}:return r
            time.sleep(.02)
        self.fail(str(r.get('reason'))+' '+r['state'])
    def test_real_fleet_artifacts_and_two_dependent_workers_apply(self):
        run=self.ready(two=True);self.assertEqual(self.local_calls,[])
        self.start(run)
        result=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN','BLOCKED'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(len(self.local_calls),2)
        self.assertTrue(self.local_calls[1]['files'][0]['content'].startswith('# test\n'))
        self.assertEqual((self.root/'core.py').read_text().count('# test'),2)
        for drone in result['logical_fleet']:
            self.assertEqual(self.registry.get(run['id']+':fleet:'+drone['id'])['artifact']['kind'],'LOGICAL_DRONE')
        self.assertEqual(self.owner.count('runtime.conversations.create'),1)
        self.assertEqual(result['program']['compilation']['fleet_mission_ir']['fleet_class'],'HYBRID')
        self.assertEqual(result['budget_observation']['task_limit'],4)
    def test_conflicting_unordered_file_tasks_rejected_before_worker(self):
        run=self.ready(two=True);f=self.owner.plan_factory
        def bad(data):
            p=f(data);p['worker_tasks'][1]['depends_on']=[];return p
        self.owner.plan_factory=bad;self.start(run)
        result=self.until(run['id'],{'REJECTED','BLOCKED'})
        self.assertIn('CONFLICTING_SOURCE',result['reason']);self.assertEqual(self.local_calls,[])
    def test_single_task_runs_review_without_history_overflow(self):
        run=self.ready();self.start(run)
        result=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','BLOCKED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
    def test_limits_are_explicit_and_old_short_budget_is_not_silently_extended(self):
        with self.assertRaisesRegex(ValueError,'MAX_SECONDS'):self.ready(budget={'max_seconds':10})

    def test_full_context_is_packetized_losslessly_and_acked_before_plan(self):
        run=self.ready(long=True,budget={'packet_characters':1000})
        self.start(run);r=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','BLOCKED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(r['state'],'CHANGES_APPLIED',r.get('reason'))
        self.assertGreater(self.owner.count('runtime.conversations.chat'),2)
        self.assertEqual(len(self.local_calls),1)
        self.assertIn('# context line',self.local_calls[0]['files'][0]['content'])
    def test_wrong_packet_digest_does_not_admit_worker(self):
        run=self.ready(long=True)
        self.owner.ack_transform=lambda value:{**value,'part_digest':'f'*64}
        self.start(run);r=self.until(run['id'],{'REJECTED','BLOCKED','WORKER_FAILED'})
        self.assertIn('CONTEXT_RECEIPT',r['reason']);self.assertEqual(self.local_calls,[])
    def test_review_decline_leaves_all_source_bytes_unchanged(self):
        run=self.ready(two=True)
        self.owner.review_factory=lambda data,pin:{'schema':'lion.source-worker-review/v1','request_id':data['request_id'],'review_digest':pin,'verdict':'REJECT','summary':'Błąd integracji','findings':['Kontrprzykład'],'unverified':[]}
        self.start(run);r=self.until(run['id'],{'REJECTED','BLOCKED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(r['state'],'REJECTED',r.get('reason'));self.assertEqual((self.root/'core.py').read_bytes(),self.original)
    def test_declared_fleet_is_materialized_before_first_provider_submission(self):
        run=self.ready();original=self.owner.__call__
        def observer(op,args):
            if op=='runtime.conversations.chat':
                self.assertEqual(self.registry.get(run['id']+':fleet')['artifact']['kind'],'LOGICAL_FLEET')
                for drone in run['logical_fleet']:self.registry.get(run['id']+':fleet:'+drone['id'])
            return original(op,args)
        self.hub.invoke=observer;self.start(run)
        r=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','BLOCKED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(r['state'],'CHANGES_APPLIED',r.get('reason'))

    def test_cancellation_during_local_inference_prevents_review_and_source_write(self):
        from threading import Event
        entered,release=Event(),Event();self.addCleanup(release.set)
        run=self.ready(two=True);original=self.service.invoke
        def held(op,args):
            if op=='runtime.model.invoke' and args.get('instruction_profile')!='LOCAL_TASK_OUTLINE_V1':entered.set();release.wait(8)
            return original(op,args)
        self.service.invoke=held;self.start(run);self.assertTrue(entered.wait(8))
        current=self.service.get(run['id'])['run']
        self.service.cancel({'id':run['id'],'expected_revision':current['revision']})
        release.set();self.wait_for(lambda:run['id'] not in self.service.fleet.jobs)
        after=self.service.get(run['id'])['run'];self.assertEqual(after['state'],'CANCELLED')
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)
        self.assertEqual(len(self.local_calls),1);self.assertFalse(after.get('review_transport'))

    def test_expired_saas_packet_is_not_sent_again_and_never_admits_worker(self):
        run=self.ready();self.owner.plan_factory=lambda data:None
        self.start(run);self.wait_for(lambda:self.owner.count('runtime.conversations.dispatch')>=1)
        self.wait_for(lambda:self.service.get(run['id'])['run']['sequence']['calls'][self.service.get(run['id'])['run']['sequence']['index']]['kind']=='final')
        with self.service.lock:
            row=self.service._load(run['id']);payload=deepcopy(row['payload']);payload['sequence']['active']['deadline_unix']=time.time()-1
            self.service._save(row,payload)
        result=self.service.observe(run['id'])['run'];self.assertEqual(result['state'],'TIMED_OUT')
        before=self.owner.count('runtime.conversations.chat')
        for _ in range(3):self.service.observe(run['id'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),before);self.assertEqual(self.local_calls,[])
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_explicit_resume_reuses_only_the_same_proven_unsent_packet(self):
        run=self.ready();self.owner.bridge_status='UNAVAILABLE';self.start(run)
        blocked=self.until(run['id'],{'BLOCKED','REJECTED'})
        self.assertEqual(blocked['state'],'BLOCKED',blocked.get('reason'))
        count=self.owner.count('runtime.conversations.chat');active=blocked['fleet_active_transport']['request_id']
        self.owner.bridge_status='SCOPED_DISPATCH_READY'
        self.start(blocked)
        result=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','BLOCKED','OUTCOME_UNKNOWN','WORKER_FAILED'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(sum(c['client_request_id']==self.owner.chats[0]['client_request_id'] for c in self.owner.chats),1)
        self.assertEqual(self.owner.count('runtime.conversations.create'),1)

    def test_verification_text_is_losslessly_adapted_before_workers_without_new_saas_send(self):
        run=self.ready(two=True);factory=self.owner.plan_factory
        def legacy(data):
            value=factory(data)
            for step in value['steps']:step['verification']=step['verification'][0]
            for task in value['worker_tasks']:task['order']['verification']=task['order']['verification'][0]
            return value
        self.owner.plan_factory=legacy;self.start(run)
        result=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN','BLOCKED'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual([c['operation'] for c in result['plan_format']['changes']],
            ['TEXT_AS_SINGLE_ARRAY_ITEM']*3+['PINNED_SOURCE_PATH_TO_TARGET'])
        self.assertEqual(len(self.local_calls),2)
        self.assertIn('Odczytano zapis planu według przypiętego kontraktu: 4 uzgodnień',' '.join(e['message'] for e in result['observations']['events']))
        self.assertGreater(result['observations']['counts']['delivered'],0)
        self.assertEqual(result['observations']['counts']['proposed'],3)
        self.assertEqual(len(self.outline_calls),1)
        stages={r['stage'] for r in result['observations']['references']}
        self.assertTrue({'VERIFY_CHANGES','APPLY_CHANGES','RECONCILE_CHANGES'}<=stages)
        self.assertIsInstance(json.loads(result['raw_response'])['worker_tasks'][0]['order']['verification'],str)
