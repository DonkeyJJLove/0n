"""Real retirement fences and existing owner closure; no live sends."""
from copy import deepcopy
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
import json,unittest,shutil,subprocess
from pathlib import Path
from lion_studio.problem_solving import ProblemSolving,ProblemModels
from lion_studio import problem_retirement as retirement,problem_provider_progress as progress
from lion_studio import problem_generation as generation
from lion_studio.store import ConflictError
import test_problem_loop_r16_9_24 as base


class ExactBroker(base.Broker):
    def __init__(self):self.ex=None;self.closes=[];self.unsent=[];self.queue_blocked=True;self.error=None;self.pending=False;self.tamper=None;self.conversations=0
    def conversation(self,name,binding=None):
        self.conversations+=1
        return {**super().conversation(name,binding), 'id':'hm-conv-private-'+str(self.conversations)}
    def get(self,id):
        if getattr(self,'check_fence',None):self.check_fence()
        if self.error:raise self.error
        if self.ex is None:raise KeyError(id)
        return deepcopy(self.ex)
    def cancel_unsent(self,id,pin):
        self.unsent.append(id);self.ex.update(state='CANCELLED')
        return {'cancelled':True,'exchange':deepcopy(self.ex)}
    def close_waiting(self,id,native):
        self.closes.append((id,native));pins=self.ex['canonical_leg']['dispatch_pins']
        value={'schema':'lion.canonical-saas-close-wait-result/v1',**pins,
            'dispatch_digest':'d'*64,'external_send_count':0,'prior_external_send_count':1,
            'authority_effect':'NONE','automatic_queue_dispatch':False,
            'closed':not self.pending,'state':'WAITING_CANONICAL_TERMINAL_READBACK'if self.pending else
                'RECONCILED'if self.ex.get('response')else'ABANDONED_NO_RESPONSE'}
        if self.tamper:self.tamper(value)
        if value['closed']:self.queue_blocked=False;self.ex['state']='CANCELLED'if not self.ex.get('response')else'DELIVERED'
        return value
    def bind(self,run):
        call=next(c for c in run['calls']if c['id']==run['active_call'])
        pins={'request_id':'saas-private-exact','conversation_id':'conv-private-exact',
            'request_message_id':'msg-user-private-exact','binding_epoch':1,'lane_id':'lane-private-exact',
            'context_digest':'a'*64,'shared_context_digest':'b'*64,'projection_digest':'c'*64}
        self.ex={'id':call['id'],'conversation_id':run['conversation']['id'],'state':'QUEUED','send_count':1,
            'projection_digest':'c'*64,'canonical_request_id':pins['request_id'],
            'canonical_sent_message_sha256':call['transport_preflight']['compiled_sha256'],
            'canonical_leg':{'dispatch_pins':pins,'transport':{'external_send_count':1,'dispatch_digest':'d'*64},
                'status':'TRANSPORT_ATTEMPTED','response_relay':{'request_id':pins['request_id'],'status':'WAITING_TURN_COMPLETION'}}}


class RetirementTests(unittest.TestCase):
    def fixture(self):
        h=base.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        broker=ExactBroker();h.owner.devices.broker=broker
        models=base.Models([{'status':'IN_PROGRESS'}]);service=ProblemSolving(h.owner,models=models,background=False)
        prepared=service.prepare({'id':'retirement-private','description':'Inspect the selected artifact',
            'coordinator':'SAAS','review_provider':'SAAS'})['run']
        service.start({'id':prepared['id'],'expected_digest':prepared['digest']})
        run=service.advance(prepared['id'])['run'];broker.bind(run)
        return h,service,models,broker,run
    def cancel(self,service,run,close=True):
        return service.cancel({'id':run['id'],'expected_revision':run['revision'],'close_waiting':close})['run']
    def test_retirement_is_durable_before_owner_io_and_registry_lock_is_released(self):
        h,s,m,b,r=self.fixture();seen=[]
        def fence():
            current=s._load(r['id'])['payload'];self.assertEqual(current['state'],'CANCELLED')
            self.assertTrue(s.mission.snapshot(r['id'])['retired'])
            acquired=[]
            def observe():
                ok=h.owner.lock.acquire(timeout=1);acquired.append(ok)
                if ok:h.owner.lock.release()
            worker=Thread(target=observe);worker.start();worker.join(2)
            self.assertEqual(acquired,[True]);seen.append(True)
        b.check_fence=fence;r=self.cancel(s,r)
        self.assertTrue(seen);self.assertTrue(r['transport_retirement']['closed'])
        self.assertIsNone(r['active_call']);self.assertEqual(len(b.closes),1)
        self.assertFalse(r['goal_verified']);self.assertEqual(r['source_effect'],'NONE');self.assertEqual(len(m.calls),1)
    def test_owner_outage_cannot_undo_cancel_and_can_be_reconciled_later(self):
        _,s,_,b,r=self.fixture();b.error=OSError('private owner unavailable');r=self.cancel(s,r)
        self.assertEqual(r['state'],'CANCELLED');self.assertTrue(r['progress']['retired'])
        self.assertFalse(r['transport_retirement']['closed']);self.assertTrue(r['active_call'])
        b.error=None;r=self.cancel(s,r);self.assertTrue(r['transport_retirement']['closed'])
    def test_legacy_cancel_does_not_implicitly_close_an_admitted_wait(self):
        _,s,_,b,r=self.fixture();r=self.cancel(s,r,False)
        self.assertEqual(r['state'],'CANCELLED');self.assertEqual(b.closes,[])
        self.assertEqual(r['transport_retirement']['reason'],'ADMITTED_WAIT_REQUIRES_EXPLICIT_OPERATOR_CLOSURE')
    def test_pending_canonical_cancellation_is_resumable_and_closed_cancel_is_idempotent(self):
        _,s,m,b,r=self.fixture();b.pending=True;r=self.cancel(s,r)
        self.assertFalse(r['transport_retirement']['closed']);self.assertEqual(r['state'],'CANCELLED')
        b.pending=False;r=self.cancel(s,r);before=(r['revision'],len(r['journal']['events']))
        r=self.cancel(s,r);self.assertEqual((r['revision'],len(r['journal']['events'])),before)
        self.assertEqual(len(b.closes),2);self.assertEqual(len(m.calls),1)
    def test_unknown_handoff_and_missing_exact_admission_do_not_clear_the_wait(self):
        _,s,_,b,r=self.fixture();b.ex.update(send_count=0,state='CANONICAL_SUBMITTING')
        r=self.cancel(s,r);self.assertFalse(r['transport_retirement']['closed']);self.assertEqual(b.closes,[])
        self.assertTrue(b.queue_blocked)
    def test_wrong_owner_proof_does_not_become_a_closed_transport(self):
        for key,value in [('request_id','foreign'),('external_send_count',True),('binding_epoch',True),('dispatch_digest','e'*64),('authority_effect','ALLOW')]:
            with self.subTest(key=key):
                _,s,_,b,r=self.fixture();b.tamper=lambda x,k=key,v=value:x.update({k:v});r=self.cancel(s,r)
                self.assertFalse(r['transport_retirement']['closed']);self.assertIsNotNone(r['active_call'])
                self.assertEqual(r['state'],'CANCELLED')
    def test_foreign_conversation_or_changed_payload_cannot_be_cancelled(self):
        for key in ['conversation_id','canonical_sent_message_sha256']:
            _,s,_,b,r=self.fixture();b.ex[key]='foreign';r=self.cancel(s,r)
            self.assertFalse(r['transport_retirement']['closed']);self.assertEqual(b.closes,[])
    def test_unsent_plan_uses_only_the_existing_unsent_cancellation(self):
        _,s,_,b,r=self.fixture();b.ex.update(state='PLANNED',send_count=0)
        r=self.cancel(s,r);self.assertTrue(r['transport_retirement']['closed'])
        self.assertEqual(b.closes,[]);self.assertEqual(len(b.unsent),1)
        self.assertEqual(r['transport_retirement']['prior_send_count'],0)
    def test_absence_after_dispatch_is_unknown_but_exact_absence_before_dispatch_is_closed(self):
        _,s,_,b,r=self.fixture();call=deepcopy(r['calls'][-1]);b.ex=None
        self.assertFalse(retirement.resolve(b,r,call,True)['closed'])
        call['dispatch_started']=False;self.assertTrue(retirement.resolve(b,r,call,True)['closed'])
    def test_stale_revision_boolean_or_extra_authority_fields_are_refused_before_io(self):
        _,s,_,b,r=self.fixture()
        with self.assertRaises(ConflictError):s.cancel({'id':r['id'],'expected_revision':r['revision']-1,'close_waiting':True})
        for change in [{'close_waiting':'yes'},{'expected_revision':True},{'clear_all':True}]:
            with self.assertRaisesRegex(ValueError,'PROBLEM_CANCEL_FIELDS'):
                s.cancel({'id':r['id'],'expected_revision':r['revision'],**change})
        self.assertEqual(b.closes,[]);self.assertNotEqual(s.get(r['id'])['run']['state'],'CANCELLED')
    def test_an_already_delivered_answer_is_archived_without_adopting_its_operation(self):
        h,s,m,b,r=self.fixture();b.ex.update(state='DELIVERED',response='proposed source write')
        r=self.cancel(s,r);self.assertEqual(r['transport_retirement']['owner_closure']['state'],'RECONCILED')
        self.assertEqual(r['state'],'CANCELLED');self.assertFalse(r['goal_verified'])
        self.assertEqual(r['source_effect'],'NONE');self.assertEqual(len(m.calls),1)
        memory=progress.experience(r)['rows'][0]
        self.assertEqual(memory['retired_with_answer_receipt'],1)
        self.assertEqual(memory['operator_retired_without_answer'],0)
    def test_cancelled_late_action_is_history_only_with_no_source_write(self):
        h,s,m,b,r=self.fixture();(h.root/'value.py').write_text('VALUE=1\n')
        r=self.cancel(s,r,False);id=r['active_call']
        m.results[id]={'status':'COMPLETED','answer':json.dumps(base.brief('source.edit',
            {'artifact_id':'implementation','path':'value.py','old_text':'VALUE=1','new_text':'VALUE=2'}))}
        r=s.readback({'id':r['id']})['run'];self.assertEqual(r['state'],'CANCELLED')
        self.assertIn('HISTORICAL_ONLY',r['calls'][-1]['late_result_disposition'])
        self.assertEqual((h.root/'value.py').read_text(),'VALUE=1\n');self.assertEqual(len(m.calls),1)
    def test_next_mission_uses_its_new_identity_after_the_old_owner_wait_is_closed(self):
        _,s,m,b,r=self.fixture();r=self.cancel(s,r)
        m.start_blockage=lambda: {'reason':'OLD_OWNER_WAIT'}if b.queue_blocked else None
        p=s.prepare({'id':'next-private-mission','description':'Analyze a different artifact','coordinator':'SAAS'})['run']
        next_run=s.start({'id':p['id'],'expected_digest':p['digest']})['run']
        self.assertEqual(next_run['state'],'REASONING');self.assertNotEqual(next_run['mission_id'],r['mission_id'])
        self.assertEqual(next_run['calls'],[]);self.assertEqual(len(m.calls),1)
    def test_historic_counts_keep_transport_abandonment_separate_from_model_quality(self):
        _,s,_,_,r=self.fixture();r=self.cancel(s,r)
        value=progress.experience(r);saas=value['rows'][0]
        self.assertEqual(saas['completed_answers'],0);self.assertEqual(saas['operator_retired_without_answer'],1)
        self.assertEqual(saas['unresolved_outcomes'],0);self.assertIn('NOT_REASONING_QUALITY',value['qualification'])
        p=s.prepare({'id':'next-with-memory','description':'Analyze the next artifact','predecessor_id':r['id']})['run']
        prior=p['context']['experience']['provider_experience'];self.assertEqual(prior['mission_id'],r['id'])
        self.assertFalse(p['goal_verified']);self.assertEqual(p['source_effect'],'NONE')
    def test_tail_counts_are_not_claimed_to_be_complete_historical_evidence(self):
        run={'id':'prior','calls':[{'provider':'SAAS','status':'COMPLETED'}],
            'history_carriers':{'fields':{'calls':{'count':35}}}}
        value=progress.experience(run);self.assertEqual(value['coverage'],'RETAINED_TAIL_ONLY')
        self.assertEqual(value['total_calls'],35);self.assertEqual(value['retained_calls'],1)
    def test_provider_stage_uses_only_the_matching_current_owner_relay(self):
        _,s,_,b,r=self.fixture();value=progress.view(b.ex)
        self.assertEqual(value['stage'],'WAITING_COGNITIVE_COMPLETION')
        b.ex['canonical_leg']['response_relay']['request_id']='foreign'
        self.assertEqual(progress.view(b.ex)['stage'],'SENT_WAITING_EXACT_RESPONSE')
        del b.ex['canonical_request_id'];del b.ex['canonical_leg']['response_relay']['request_id']
        self.assertEqual(progress.view(b.ex)['stage'],'SENT_WAITING_EXACT_RESPONSE')
    def test_pause_retains_the_exact_cognitive_wait_and_never_cancels_or_resends(self):
        _,s,_,b,r=self.fixture();r['context']['transport_continuation_policy']='EXACT_UNADMITTED_TRANSPORT_V1'
        call=deepcopy(r['calls'][-1]);call['started_unix']=1;call['timeout_seconds']=1;r['deadline_unix']=9999999999
        value=ProblemModels(s.o).read(r,call)
        self.assertEqual(value['status'],'OUTCOME_UNKNOWN')
        self.assertEqual(value['response_wait']['provider_progress']['stage'],'WAITING_COGNITIVE_COMPLETION')
        self.assertEqual(b.closes,[]);self.assertEqual(b.unsent,[])

    @unittest.skipUnless(shutil.which('node'),'UI projection requires Node')
    def test_ui_distinguishes_pending_operator_cleanup_from_closed_history(self):
        path=Path(__file__).resolve().parents[1]/'src/lion_studio/web/problem-solving.js'
        script='''const fs=require('node:fs');(async()=>{
          const code=fs.readFileSync(process.argv[1],'utf8');
          const m=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
          const a=m.problemExecution({state:'CANCELLED',transport_retirement:{closed:false,reason:'WAITING_CANONICAL_TERMINAL_READBACK'}});
          const b=m.problemExecution({state:'CANCELLED',transport_retirement:{closed:true,reason:'EXACT_ADMITTED_WAIT_CLOSED'}});
          const c=m.problemExecution({state:'OUTCOME_UNKNOWN',execution_status:{presentation_state:'RESPONSE_OBSERVATION_PAUSED',wait:{provider_progress:{stage:'WAITING_COGNITIVE_COMPLETION'}}}});
          if(!a.stopped||a.waiting||!a.text.includes('Uzgodnij')||!b.text.includes('Historia zachowana')||!c.text.includes('zakończenia odpowiedzi modelu'))process.exit(2);
          console.log('PASS');})();'''
        child=subprocess.run([shutil.which('node'),'-e',script,str(path)],capture_output=True,text=True,encoding='utf-8',timeout=10)
        self.assertEqual(child.returncode,0,child.stderr);self.assertIn('PASS',child.stdout)

    def test_retired_no_response_then_new_saas_local_cycle_has_real_fail_repair_publication_and_git(self):
        import test_cognitive_mission_r86 as cycle
        helper=cycle.CognitiveMissionTests('runTest');self.addCleanup(helper.doCleanups)
        original_prepare=ProblemSolving.prepare
        def prepare(service,body):return original_prepare(service,{**body,'version_control':'GIT_REVIEW_V1','delivery_mode':'SOURCE_CHANGE'})
        with patch.object(ProblemSolving,'prepare',prepare):
            h,service,models,start=helper.fixture(coordinator='SAAS');broker=ExactBroker();h.owner.devices.broker=broker
            original_submit=models.submit
            def pending(run,call):models.calls.append(deepcopy(call));return {'status':'IN_PROGRESS'}
            models.submit=pending;old=service.advance(start['id'])['run'];broker.bind(old)
            old_call=old['active_call'];old=service.cancel({'id':old['id'],'expected_revision':old['revision'],'close_waiting':True})['run']
            self.assertTrue(old['transport_retirement']['closed']);self.assertEqual(old['state'],'CANCELLED')
            models.submit=original_submit
            selected=start['bound_subject']
            body={'id':'next-real-cycle','description':cycle.GOAL,'coordinator':'SAAS','review_provider':'SAAS',
                'ref':start['reference'],'context':start['context']['operator_context'],
                'selection_policy':'BOUND_ARTIFACT_V1','selection':{k:selected[k]for k in ('origin','context_digest','selection_digest')},
                'work_dispatch_policy':'COORDINATOR_WORK_V1','planning_review_policy':'MODEL_PLAN_REVIEW_V1',
                'coordination_policy':generation.POLICY,'predecessor_id':old['id'],
                'budget':{'max_steps':64,'max_model_calls':128}}
            prepared=service.prepare(body)['run'];new=service.start({'id':prepared['id'],'expected_digest':prepared['digest']})['run']
            self.assertNotEqual(new['conversation']['id'],old['conversation']['id'])
            models.results[old_call]={'status':'COMPLETED','answer':'A late old proposal must stay historical'}
            before=len(models.calls);archival=service.readback({'id':old['id']})['run']
            self.assertEqual(archival['state'],'CANCELLED');self.assertEqual(len(models.calls),before)
            result,states=helper.drive(service,new)
        self.assertEqual(result['state'],'RESULT_READY',str(result.get('defer')))
        self.assertEqual(result['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(result['git_finalization']['state'],'COMPLETE')
        self.assertEqual(models.worker_turns,2)
        checks=[o['result']['status']for o in result['observations']if o['operation']['capability']=='source.check']
        self.assertIn('FAIL',checks);self.assertIn('PASS',checks)
        self.assertTrue(all(c['id']!=old_call for c in result['calls']))


if __name__=='__main__':unittest.main()
