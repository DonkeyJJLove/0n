"""Real mission reducer; controlled pre-send and response-owner observations.

No live provider, shared database or browser operation is used by these tests.
"""
from copy import deepcopy
import json,time,unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace

from lion_studio import problem_transport_wait as wait,problem_generation as generation
from lion_studio.problem_solving import ProblemModels,ProblemSolving,program_input_digest
from lion_studio.store import ConflictError
import test_problem_loop_r16_9_24 as fixture
import test_canonical_saas_r16_1 as canonical_fixture


def exchange(run,call):
    pins={'request_id':'native-request','conversation_id':'native-conversation',
        'request_message_id':'native-message','binding_epoch':1,'lane_id':'native-lane',
        'context_digest':'a'*64,'shared_context_digest':'b'*64,'projection_digest':'c'*64}
    proof={**pins,'schema':'lion.canonical-saas-pre-dispatch-refusal/v1',
        'stage':'EXACT_TURN_PREPARATION','turn_lookup_revision':'EXACT_REQUEST_TURN_RESOLUTION_V2',
        'attempt_admitted':False,'external_send_count':0,'authority_effect':'NONE',
        'automatic_queue_dispatch':False,'reply_effect':'NO_SEND_ATTEMPT_ADMITTED',
        'retry_policy':'EXPLICIT_RECHECK_SAME_REQUEST_ONLY',
        'error':'EXACT_BROWSER_GENERATING_NO_ATTEMPT_ADMITTED'}
    transport={**pins,'attempt_admitted':False,'external_send_count':0,'turn_preparation':proof,
        'reason':proof['error']}
    return {'id':call['id'],'state':'QUEUED','send_count':0,
        'identity_digest':'d'*64,'canonical_request_id':pins['request_id'],
        'canonical_conversation_id':pins['conversation_id'],'conversation_id':run['conversation']['id'],
        'canonical_readback_status':'OBSERVED','canonical_can_dispatch':True,
        'canonical_sent_message_sha256':call['transport_preflight']['compiled_sha256'],
        'canonical_leg':{'can_dispatch':True,'transport_attempt_admitted':False,
            'dispatch_pins':pins,'transport':transport}}


class ProjectionTests(unittest.TestCase):
    def state(self):
        run={'context':{'transport_continuation_policy':wait.POLICY},'deadline_unix':2000,'conversation':{'id':'local-conversation'}}
        call={'id':'call','provider':'SAAS','started_unix':1000,'timeout_seconds':300,
            'transport_preflight':{'compiled_sha256':'e'*64}}
        return run,call,exchange(run,call)

    def test_exact_unadmitted_busy_turn_can_continue_without_claiming_an_inference(self):
        run,call,ex=self.state();before=deepcopy(ex);v=wait.inspect(run,call,ex,1010)
        self.assertEqual(ex,before);self.assertTrue(v['automatic_continuation']);self.assertFalse(v['paused'])
        self.assertEqual(v['external_send_count'],0);self.assertEqual(v['request_id'],'native-request')
        self.assertEqual(v['deadline_unix'],1300);self.assertNotIn('answer',v)

    def test_all_transport_and_proof_pins_must_match_in_type_and_value(self):
        for target in ('transport','proof'):
            for key in wait.PINS:
                with self.subTest(target=target,key=key):
                    run,call,ex=self.state();d=ex['canonical_leg']['transport']
                    if target=='proof':d=d['turn_preparation']
                    d[key]=True if key=='binding_epoch' else 'foreign'
                    v=wait.inspect(run,call,ex,1010)
                    self.assertTrue(v['paused']);self.assertFalse(v['can_resume'])
                    self.assertIsNone(v['external_send_count'])

    def test_unavailable_owner_read_cannot_turn_cached_zero_into_send_permission(self):
        run,call,ex=self.state();ex['canonical_readback_status']='UNAVAILABLE'
        ex['canonical_observation_error']={'code':'RUNTIME_UNAVAILABLE'}
        v=wait.inspect(run,call,ex,1010)
        self.assertFalse(v['automatic_continuation']);self.assertFalse(v['can_resume'])
        self.assertEqual(v['reason'],'EXACT_TRANSPORT_READBACK_UNAVAILABLE')

    def test_admitted_unknown_or_delivered_send_never_enters_pre_send_continuation(self):
        for state,count in [('SEND_UNKNOWN',1),('QUEUED',1),('DELIVERED',1),('QUEUED',True)]:
            run,call,ex=self.state();ex.update(state=state,send_count=count)
            self.assertIsNone(wait.inspect(run,call,ex,1010))

    def test_historical_program_is_visible_but_not_implicitly_upgraded(self):
        run,call,ex=self.state();run['context'].pop('transport_continuation_policy')
        v=wait.inspect(run,call,ex,1010)
        self.assertTrue(v['paused']);self.assertFalse(v['automatic_continuation']);self.assertFalse(v['can_resume'])

    def test_missing_or_empty_owner_pins_and_missing_wire_hash_never_authorize_continuation(self):
        for key in [*wait.PINS,'compiled_sha256','conversation_id']:
            run,call,ex=self.state()
            if key=='compiled_sha256':call['transport_preflight'].pop(key);ex.pop('canonical_sent_message_sha256')
            else:
                ex['canonical_leg']['dispatch_pins'][key]=None
                ex['canonical_leg']['transport'][key]=None
                ex['canonical_leg']['transport']['turn_preparation'][key]=None
            self.assertFalse(wait.inspect(run,call,ex,1010)['can_resume'])

    def test_wait_budget_expires_without_retiring_or_replaying_the_original_request(self):
        run,call,ex=self.state();v=wait.inspect(run,call,ex,1300)
        self.assertTrue(v['paused']);self.assertTrue(v['can_resume'])
        self.assertFalse(wait.inspect(run,call,ex,2000)['can_resume'])

    def test_draft_login_and_structural_refusal_do_not_get_automatic_retry(self):
        for reason in ['EXACT_BROWSER_DRAFT_PRESENT_NO_ATTEMPT_ADMITTED','EXACT_BROWSER_WORK_MODE_NO_ATTEMPT_ADMITTED',
                       'EXACT_TURN_LOOKUP_NONADVANCING_SEQUENCE_NO_ATTEMPT_ADMITTED']:
            run,call,ex=self.state();ex['canonical_leg']['transport']['turn_preparation']['error']=reason
            self.assertFalse(wait.inspect(run,call,ex,1010)['automatic_continuation'])


class ReducerTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.ProblemLoopTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.clock=time.time();self.resume=[];self.submits=[]
        broker=self.f.owner.devices.broker;broker.get=self.get;broker.resume=self.transport;broker.cancel_unsent=lambda *a:{"status":"NOT_SENT"}
        self.models=ProblemModels(self.f.owner)
        self.models.submit=self.submit
        self.service=ProblemSolving(self.f.owner,models=self.models,background=False)
        self.clock_patch=patch('lion_studio.problem_solving.time.time',side_effect=lambda:self.clock)
        self.clock_patch.start();self.addCleanup(self.clock_patch.stop)
        self.run=self.service.prepare({'id':'exact-continuation','description':'Read the supplied number',
            'coordinator':'SAAS','planning_review_policy':'MODEL_PLAN_REVIEW_V1','coordination_policy':generation.POLICY,'context':{'number':42},
            'budget':{'max_steps':24,'max_seconds':1800}})['run']
        self.service.start({'id':self.run['id'],'expected_digest':self.run['digest']})
        self.resume_error=False;self.hold_busy=False;self.owner_unavailable=False

    def submit(self,run,call):
        self.submits.append(deepcopy(call));self.ex=exchange(run,call)
        return self.models.read(run,call)

    def get(self,id):
        self.assertEqual(id,self.ex['id'])
        if self.owner_unavailable:raise OSError('Controlled owner outage')
        return deepcopy(self.ex)

    def transport(self,id,identity):
        self.assertEqual((id,identity),(self.ex['id'],self.ex['identity_digest']))
        self.resume.append(id)
        if self.resume_error:raise OSError('Unknown transport boundary')
        if not self.hold_busy:
            self.ex.update(state='DELIVERED',send_count=1,response=json.dumps(
                fixture.brief('context.read',{'pointer':'/operator_context/number'})))

    def advance(self,**kwargs):
        return self.service.advance(self.run['id'],**kwargs)['run']

    def test_busy_then_ready_uses_same_call_request_and_original_budgets(self):
        first=self.advance();self.assertEqual(first['calls'][-1]['status'],'WAITING_TRANSPORT')
        self.assertEqual(first['execution_status']['presentation_state'],'WAITING_TRANSPORT')
        self.assertFalse(first['execution_status']['waiting_for_model']);self.assertEqual(self.resume,[])
        self.clock+=2;self.advance();self.assertEqual(self.resume,[])
        self.clock+=4;resumed=self.advance()
        self.assertEqual(self.resume,[self.ex['id']]);self.assertEqual(len(self.submits),1)
        self.assertEqual(resumed['model_calls'],1);self.assertEqual(resumed['budget'],first['budget'])
        self.assertEqual(resumed['pending']['capability'],'context.read');self.assertEqual(resumed['source_effect'],'NONE')
        observed=self.advance();self.assertEqual(observed['observations'][-1]['result']['value'],42)

    def test_foreground_readback_never_dispatches(self):
        self.advance();self.clock+=6
        r=self.advance(readback_only=True);self.assertEqual(self.resume,[])
        self.assertEqual(r['active_call'],self.ex['id']);self.assertEqual(len(self.submits),1)

    def test_expired_wait_pauses_and_explicit_resume_does_not_create_another_model_call(self):
        first=self.advance();self.clock+=301;paused=self.advance()
        self.assertTrue(paused['execution_status']['wait']['paused']);self.assertFalse(paused['execution_status']['active'])
        body={'id':paused['id'],'call_id':paused['active_call'],'wait_token':paused['execution_status']['wait']['token']}
        out=self.service.api('resume-transport',body)['run']
        self.assertEqual(len(self.resume),1);self.assertEqual(len(self.submits),1);self.assertEqual(out['model_calls'],1)
        self.assertEqual(out['pending']['capability'],'context.read')
        with self.assertRaises(ConflictError):self.service.resume_transport(body)
        self.assertEqual(len(self.resume),1);self.assertEqual(out['deadline_unix'],first['deadline_unix'])

    def test_cancelled_and_expired_mission_cannot_continue_transport(self):
        self.advance();self.clock+=1801;out=self.advance()
        self.assertEqual(out['state'],'TIMED_OUT');self.assertEqual(self.resume,[])
        with self.assertRaises(ConflictError):
            self.service.resume_transport({'id':out['id'],'call_id':out['active_call'],'wait_token':'stale'})

    def test_outage_after_zero_attempt_pauses_without_guessing_send_count(self):
        self.advance();self.owner_unavailable=True;self.clock+=6;out=self.advance()
        self.assertFalse(out['execution_status']['waiting_for_model']);self.assertFalse(out['execution_status']['active'])
        self.assertIsNone(out['execution_status']['wait']['external_send_count']);self.assertEqual(self.resume,[])
        self.assertFalse(out['execution_status']['wait']['can_resume'])

    def test_cancelled_mission_cannot_resume_and_foreground_read_cannot_relaunch_a_paused_wait(self):
        self.advance();self.clock+=301;paused=self.advance();self.service._launch=Mock()
        self.service.readback({'id':paused['id']});self.service._launch.assert_not_called()
        current=self.service.get(paused['id'])['run']
        self.service.cancel({'id':current['id'],'expected_revision':current['revision']})
        self.clock+=6;out=self.advance();self.assertEqual(self.resume,[])
        with self.assertRaises(ConflictError):
            self.service.resume_transport({'id':out['id'],'call_id':out['active_call'],'wait_token':'old'})

    def test_unknown_after_continuation_is_observe_only(self):
        self.advance();self.resume_error=True;self.clock+=6;out=self.advance()
        self.assertEqual(out['state'],'OUTCOME_UNKNOWN');self.assertEqual(len(self.resume),1)
        self.clock+=6;self.advance(readback_only=True)
        self.assertEqual(len(self.resume),1);self.assertEqual(len(self.submits),1)

    def test_changed_policy_cannot_inherit_the_activated_program(self):
        self.advance();r=self.service._load(self.run['id'])['payload'];before=program_input_digest(r)
        r['context']['transport_continuation_policy']='other'
        with self.assertRaisesRegex(ConflictError,'BOUND_INPUT_CHANGED'):self.service._current(r)
        self.service._save(r);self.clock+=6;out=self.advance()
        self.assertEqual(self.resume,[]);self.assertEqual(out['calls'][-1]['status'],'WAITING_TRANSPORT')

    def test_prior_owner_observation_job_still_active_is_a_known_no_new_attempt(self):
        self.advance();broker=self.f.owner.devices.broker
        broker.resume=Mock(side_effect=ValueError('CANONICAL_EXACT_OPERATION_STILL_ACTIVE'))
        self.clock+=6;out=self.advance()
        self.assertEqual(out['state'],'REASONING');self.assertEqual(out['calls'][-1]['status'],'WAITING_TRANSPORT')
        self.assertFalse(out['calls'][-1]['transport_continuation']['uncertain'])
        self.assertEqual(self.resume,[]);broker.resume.assert_called_once()

    def test_automatic_continuation_consumes_the_displayed_token_before_owner_boundary(self):
        first=self.advance();old_token=first['execution_status']['wait']['token']
        original=self.f.owner.devices.broker.resume
        def guarded(*args):
            current=self.service._load(first['id'])['payload'];call=current['calls'][-1]
            self.assertTrue(call['transport_continuation']['uncertain'])
            self.assertFalse(call['last_observation']['transport_wait']['can_resume'])
            self.assertIsNone(call['last_observation']['transport_wait']['token'])
            return original(*args)
        self.f.owner.devices.broker.resume=guarded;self.clock+=6;self.advance()
        self.assertEqual(len(self.resume),1)
        with self.assertRaises(ConflictError):self.service.resume_transport({'id':first['id'],'call_id':first['active_call'],'wait_token':old_token})

    def test_changed_current_context_blocks_transport_before_boundary(self):
        self.advance();self.service._current=Mock(side_effect=ConflictError('PROBLEM_BOUND_INPUT_CHANGED'))
        self.clock+=6;out=self.advance()
        self.assertEqual(self.resume,[]);self.assertEqual(out['state'],'OUTCOME_UNKNOWN')


class BrokerChainTests(unittest.TestCase):
    def test_real_broker_and_hub_continue_only_the_original_unadmitted_native_request(self):
        f=canonical_fixture.CanonicalSaaSR16_1Tests();f.setUp();self.addCleanup(f.doCleanups)
        busy=[True];native_dispatch=[]
        def upstream(operation,args):
            if operation=='runtime.conversations.dispatch':
                native_dispatch.append(deepcopy(args))
                if busy[0]:
                    pins={k:args[k] for k in wait.PINS}
                    proof={**pins,'schema':'lion.canonical-saas-pre-dispatch-refusal/v1',
                        'stage':'EXACT_TURN_PREPARATION','turn_lookup_revision':'EXACT_REQUEST_TURN_RESOLUTION_V2',
                        'attempt_admitted':False,'external_send_count':0,'authority_effect':'NONE',
                        'automatic_queue_dispatch':False,'reply_effect':'NO_SEND_ATTEMPT_ADMITTED',
                        'retry_policy':'EXPLICIT_RECHECK_SAME_REQUEST_ONLY',
                        'error':'EXACT_BROWSER_GENERATING_NO_ATTEMPT_ADMITTED'}
                    return {**pins,'status':'WAITING_TURN_READY','state':'WAITING_TURN_READY',
                        'attempt_admitted':False,'external_send_count':0,'turn_preparation':proof}
                f.owner.answer='Controlled exact answer'
            return f.owner(operation,args)
        f.hub.invoke=upstream
        planned=f.plan();f.execute(planned)
        queued=f.wait(lambda:(x if (x:=f.broker.get(planned['id'])).get('canonical_can_dispatch') else None))
        self.assertEqual(queued['send_count'],0)
        run={'id':'owned-program','active_call':planned['id'],'state':'REASONING','deadline_unix':time.time()+600,
            'conversation':f.cv,'context':{'transport_continuation_policy':wait.POLICY}}
        call={'id':planned['id'],'provider':'SAAS','started_unix':time.time(),'timeout_seconds':300,
            'transport_preflight':{'compiled_sha256':planned['canonical_sent_message_sha256']}}
        owner=SimpleNamespace(devices=SimpleNamespace(broker=f.broker),
            registry=SimpleNamespace(get=lambda id:{'artifact':{'payload':deepcopy(run)}}))
        models=ProblemModels(owner)
        # can_dispatch is an owner capability, not a guarantee that the next
        # concurrent read has finished. Wait for the actual validated fresh
        # zero-attempt observation; a pending read must never grant continuation.
        first=f.wait(lambda:(value if (value:=models.read(run,call)).get('status')=='WAITING_TRANSPORT'
            and value.get('transport_wait',{}).get('automatic_continuation')is True else None))
        self.assertEqual(first['status'],'WAITING_TRANSPORT');self.assertTrue(first['transport_wait']['automatic_continuation'])
        busy[0]=False
        f.wait(lambda:not f.broker._jobs)
        models.continue_transport(run,call,first['transport_wait'])
        answer=f.wait(lambda:(x if (x:=models.read(run,call))['status']=='COMPLETED' else None))
        self.assertEqual(answer['answer'],'Controlled exact answer')
        self.assertEqual(len(native_dispatch),2)
        self.assertEqual({k:native_dispatch[0][k]for k in wait.PINS},{k:native_dispatch[1][k]for k in wait.PINS})
        self.assertEqual(f.owner.count('runtime.conversations.chat'),1)
        self.assertEqual(f.owner.count('runtime.conversations.create'),1)


if __name__=='__main__':unittest.main()
