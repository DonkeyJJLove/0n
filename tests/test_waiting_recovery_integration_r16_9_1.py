"""Real isolated owners with controlled browser receipts, never live SaaS/model.

RuntimeBridge validation, registry CAS, canonical envelopes/projection and the
LOCAL-first mission flow run. Browser terminal receipts are inert boundary
fixtures; original owner FAILED-event semantics are tested separately in Node.
"""
from copy import deepcopy
from hashlib import sha256
import unittest
import test_local_outline_integration_r16_9 as outline_fixture
from lion_studio.runtime_bridge import RuntimeBridge
from lion_studio.store import ConflictError
from lion_studio.communication_hub import digest as hub_digest


class WaitingRecoveryIntegrationTests(unittest.TestCase):
    invoke=outline_fixture.LocalOutlineIntegrationTests.invoke
    wait_for=outline_fixture.LocalOutlineIntegrationTests.wait_for
    setUp_base=outline_fixture.LocalOutlineIntegrationTests.setUp
    finish_jobs=outline_fixture.LocalOutlineIntegrationTests.finish_jobs
    local=outline_fixture.LocalOutlineIntegrationTests.local
    prepare=outline_fixture.LocalOutlineIntegrationTests.prepare
    start=outline_fixture.LocalOutlineIntegrationTests.start
    read_until=outline_fixture.LocalOutlineIntegrationTests.read_until
    ready=outline_fixture.LocalOutlineIntegrationTests.ready
    provider=outline_fixture.LocalOutlineIntegrationTests.provider

    def setUp(self):
        self.setUp_base()
        self.boundary_calls=[];self.notifications=[];self.blocked=True
        self.read_state='WAITING_TURN_COMPLETION';self.close_proof=False;self.gateway_answer=None
        self.bridge=object.__new__(RuntimeBridge);self.bridge._browser_request=self.browser_boundary
        self.exact=dict(request_id='saas-retired-exact',conversation_id='conv-retired-exact',
            request_message_id='msg-retired-user',binding_epoch=1,lane_id='lane-retired-saas',
            context_digest='1'*64,shared_context_digest='2'*64,projection_digest='3'*64)
        self.dispatch_digest='d'*64
        old=self.prepare('retired-exact-mission');cv=self.broker.conversation('Isolated history')
        ex=self.broker.plan({'request_id':'exchange-retired-exact','conversation_id':cv['id'],
            'message':'Historical fixture intent; never dispatched','route':'SAAS','role':'MODEL'})
        ex.update(state='QUEUED',send_count=1,canonical_request_id=self.exact['request_id'],
            canonical_conversation_id=self.exact['conversation_id'],canonical_leg=self.leg())
        with self.broker.db() as db:self.broker._save(db,ex)
        self.old_exchange=deepcopy(ex)
        row=self.registry.get(old['id'])['artifact'];payload=deepcopy(row['payload'])
        payload.update(state='TIMED_OUT',reason='FLEET_STAGE_TIME_BUDGET_EXHAUSTED',
            fleet_active_transport={'request_id':ex['id']})
        self.registry.put({'id':row['id'],'payload':payload},row['revision']);self.retired_before=deepcopy(payload)
        real_invoke=self.invoke
        def gateway(op,args):
            if op=='communication.status' and args['request_id']==ex['canonical_hub_request_id']:
                return {'request_id':ex['canonical_hub_request_id'],'plan_digest':ex['canonical_hub_plan_digest'],'legs':[self.leg()]}
            if op in {'runtime.conversations.read-waiting','runtime.conversations.close-waiting'}:
                return self.bridge.conversation_browser(op.split('.')[-1],args)
            return real_invoke(op,args)
        self.broker.invoke=gateway;local=self.local
        def application(op,args):
            if op=='runtime.conversations.browser-status':
                return {'status':'SCOPED_DISPATCH_READY','blocker_count':int(self.blocked),
                    'blockers':[{**self.exact,'state':'SEND_COMMITTED','dispatch_digest':self.dispatch_digest,'recovery_eligible':True}] if self.blocked else []}
            return local(op,args)
        self.service.invoke=application
        def provider():
            self.provider_calls.append('EXPLICIT_SAAS_START')
            if self.blocked:raise ValueError('CANONICAL_CONNECTION_BLOCKED: EXACT_UNRESOLVED_SEND_REQUIRES_READBACK')
            return {'state':'CANONICAL_NODE_READY'}
        self.service.ensure_provider=provider
        self.current=self.ready('current-outline-mission');self.assertEqual(self.current['state'],'OUTLINE_READY')
        self.wait_for(lambda:not self.service.fleet.outline_jobs)
        self.current_record=deepcopy(self.registry.get(self.current['id'])['artifact'])
        self.broker.on_readback=lambda rid:self.notifications.append(rid)

    def leg(self):
        p=self.exact
        row={'leg_id':'saas','route':'SAAS','status':'BOUND_SENT','conversation_id':p['conversation_id'],
            'transport_attempt_admitted':True,'dispatch_pins':deepcopy(p),
            'transport':{'schema':'lion.canonical-saas-dispatch-once-result/v1','dispatch_digest':self.dispatch_digest,'external_send_count':1,'state':'SEND_COMMITTED'},
            'canonical_request':{'message_id':p['request_message_id'],'binding_epoch':p['binding_epoch'],
                'lane_id':p['lane_id'],'context_digest':p['context_digest'],'correlation_id':'corr-retired'}}
        if self.gateway_answer is not None:
            row.update(status='COMPLETED',answer=self.gateway_answer,answer_digest=hub_digest(self.gateway_answer),
                response_ref={'conversation_id':p['conversation_id'],'provider':'SAAS','message_id':'msg-retired-answer','event_id':'evt-retired-delivered'})
        return row

    def browser_boundary(self,path,body):
        self.boundary_calls.append((path,deepcopy(body)))
        for key,value in self.exact.items():self.assertEqual(body[key],value)
        self.assertEqual(body['dispatch_digest'],self.dispatch_digest)
        common={**self.exact,'dispatch_digest':self.dispatch_digest,'external_send_count':0,
            'prior_external_send_count':1,'automatic_queue_dispatch':False,'authority_effect':'NONE'}
        if path=='/v1/canonical/read-wait':
            state=self.read_state;closed=state=='RESPONDED'
            result={**common,'schema':'lion.canonical-saas-read-wait-result/v1','state':state,'closed':closed,
                'response_observed':closed,'readback_revision':'EXACT_ADMITTED_RESPONSE_READBACK_V1'}
            if closed:
                result.update(response_digest=sha256((self.gateway_answer or 'receipt pending projection').encode()).hexdigest(),receipt_digest='e'*64);self.blocked=False
            return result,{}
        self.assertEqual(path,'/v1/canonical/close-wait')
        state='ABANDONED_NO_RESPONSE' if self.close_proof else 'WAITING_CANONICAL_TERMINAL_READBACK'
        result={**common,'schema':'lion.canonical-saas-close-wait-result/v1','state':state,'closed':self.close_proof,
            'terminal_closure':{'broker_status':'CANCELLED','response_observed':False,
                'canonical_event_id':'evt-retired-failed' if self.close_proof else None,
                'canonical_event_digest':'f'*64 if self.close_proof else None}}
        if self.close_proof:self.blocked=False
        return result,{}

    def action(self,operation,**change):
        row=self.registry.get(self.retired_before['id'])['artifact']
        return self.service.post_api(operation,{'id':row['id'],'expected_revision':row['revision'],
            'expected_canonical_request_id':self.exact['request_id'],**change})

    def unchanged(self):
        self.assertEqual(self.registry.get(self.current['id'])['artifact'],self.current_record)
        self.assertEqual((self.root/'core.py').read_bytes(),self.original);self.assertEqual(self.notifications,[])
        old=self.registry.get(self.retired_before['id'])['artifact']['payload']
        for key in ('state','reason','description','source_baseline'):self.assertEqual(old.get(key),self.retired_before.get(key))

    def test_pending_read_explicit_close_and_fresh_explicit_start_are_separate(self):
        self.assertEqual(self.start(self.current)['state'],'OUTLINE_READY')
        self.current_record=deepcopy(self.registry.get(self.current['id'])['artifact'])
        result=self.action('read-waiting');self.assertEqual(result['readback']['state'],'WAITING_TURN_COMPLETION',result)
        self.assertFalse(result['readback']['answer_observed']);self.assertTrue(self.blocked);self.unchanged()
        waiting=self.action('close-waiting');self.assertFalse(waiting['closed']);self.assertTrue(self.blocked)
        self.assertEqual(self.broker._raw(self.old_exchange['id'])['state'],'QUEUED');self.unchanged()
        self.close_proof=True;closed=self.action('close-waiting');self.assertTrue(closed['closed']);self.assertFalse(self.blocked)
        ex=self.broker._raw(self.old_exchange['id']);self.assertEqual(ex['state'],'CANCELLED');self.assertIsNone(ex['response'])
        self.assertEqual(ex['send_count'],1);self.assertEqual(ex['canonical_leg']['transport']['external_send_count'],1);self.unchanged()
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0);self.assertEqual(self.owner.count('runtime.conversations.dispatch'),0)
        self.assertEqual(len(self.model_calls),1);self.assertEqual(self.service.get_api('recovery',{})['items'],[])
        self.start(self.current);self.wait_for(lambda:self.owner.count('runtime.conversations.chat')>0)
        self.assertEqual(len(self.model_calls),1)
        self.assertEqual(self.service.get(self.current['id'])['run']['task_outline'],self.current['task_outline'])
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_old_gateway_delivery_is_archival_and_has_no_foreground_notify(self):
        self.read_state='RESPONDED';self.gateway_answer='Exact old response; not current task approval.'
        result=self.action('read-waiting');readback=result['readback'];self.assertEqual(readback['state'],'ANSWER_OBSERVED',readback)
        self.assertEqual(readback['response'],self.gateway_answer);self.assertTrue(readback['answer_observed'])
        ex=self.broker._raw(self.old_exchange['id']);self.assertEqual(ex['state'],'DELIVERED')
        self.assertEqual(ex['proof']['method'],'CANONICAL_DELIVERED_EVENT');self.assertEqual(ex['proof']['canonical_response_ref']['event_id'],'evt-retired-delivered')
        self.assertEqual(ex['send_count'],1);self.unchanged();self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(len(self.model_calls),1)

    def test_transport_receipt_without_gateway_delivery_is_not_answer(self):
        self.read_state='RESPONDED';result=self.action('read-waiting')
        self.assertEqual(result['readback']['state'],'WAITING_OWNER_DELIVERY');self.assertFalse(result['readback']['answer_observed'])
        self.assertNotIn('response',result['readback']);self.unchanged()

    def test_current_or_substituted_identity_refused_before_browser_effect(self):
        for change in [{'id':self.current['id'],'expected_revision':self.current_record['revision']},
                {'expected_canonical_request_id':'saas-other'},{'expected_revision':0}]:
            with self.assertRaises((ConflictError,ValueError)):self.action('read-waiting',**change)
        self.assertEqual(self.boundary_calls,[]);self.unchanged()


if __name__=='__main__':unittest.main()
