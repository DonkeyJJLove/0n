"""Explicit retired-response recovery over controlled owners, no live effects."""
from copy import deepcopy
from datetime import datetime,timezone,timedelta
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

import test_development_recovery_r16_8_2 as fixture
from lion_studio.development_recovery import read_waiting
from lion_studio.runtime_bridge import RuntimeBridge,RuntimeBridgeError
from lion_studio.store import ConflictError


def owner_result(state='WAITING_TURN_COMPLETION',closed=False):
    result={'schema':'lion.canonical-saas-read-wait-result/v1',**fixture.pins(),'dispatch_digest':'d'*64,
        'state':state,'closed':closed,'response_observed':state=='RESPONDED',
        'readback_revision':'EXACT_ADMITTED_RESPONSE_READBACK_V1','external_send_count':0,
        'prior_external_send_count':1,'automatic_queue_dispatch':False,'authority_effect':'NONE'}
    if state=='RESPONDED':result.update(response_digest='e'*64,receipt_digest='f'*64)
    return result


class DevelopmentReadTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixture.RecoveryTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.owner=self.fixture.owner;self.records=self.fixture.records;self.calls=[]
        self.ex=deepcopy(self.fixture.ex);self.result=owner_result()
        def read(rid,canonical):
            self.calls.append((rid,canonical));return {'exchange':deepcopy(self.ex),'owner_readback':deepcopy(self.result),'projection_error':None}
        self.owner.devices.broker.read_waiting=read

    def body(self):return self.fixture.body()

    def test_pending_read_invokes_exact_owner_and_preserves_retired_history_and_current_draft(self):
        before=deepcopy(self.records);result=read_waiting(self.owner,self.body())
        self.assertEqual(self.calls,[('exchange-old','saas-old')])
        self.assertEqual(result['readback']['state'],'WAITING_TURN_COMPLETION')
        self.assertFalse(result['readback']['answer_observed']);self.assertNotIn('response',result['readback'])
        self.assertEqual(result['run']['revision'],8)
        self.assertEqual(self.records['new'],before['new'])
        for key,value in before['old']['payload'].items():self.assertEqual(self.records['old']['payload'][key],value)
        self.assertEqual(result['external_send_count'],0)
        self.assertEqual(result['recovery']['items'][0]['revision'],8)
        stored=result['recovery']['items'][0]['last_readback']
        self.assertEqual(stored['state'],'WAITING_TURN_COMPLETION')
        self.assertEqual(stored['qualification'],'LAST_STORED_OBSERVATION;NOT_FRESH_OWNER_EVIDENCE')

    def test_stored_read_summary_is_not_projected_onto_another_exchange(self):
        read_waiting(self.owner,self.body())
        self.records['old']['payload']['waiting_readback']['canonical_request_id']='saas-foreign'
        result=fixture.recovery_status(self.owner)
        self.assertNotIn('last_readback',result['items'][0])

    def test_existing_answer_requires_real_gateway_event_and_exact_response_bytes(self):
        self.result=owner_result('RESPONDED',True);answer='Archiwalna odpowiedź.'
        self.result['response_digest']=sha256(answer.encode()).hexdigest()
        self.ex.update(state='DELIVERED',response=answer,response_digest=sha256(answer.encode()).hexdigest(),
            canonical_response_message_id='assistant-old',proof={'method':'CANONICAL_DELIVERED_EVENT',
                'canonical_response_ref':{'provider':'SAAS','conversation_id':'conv-old','message_id':'assistant-old','event_id':'event-old'}})
        result=read_waiting(self.owner,self.body())
        self.assertEqual(result['readback']['state'],'ANSWER_OBSERVED')
        self.assertTrue(result['readback']['answer_observed']);self.assertEqual(result['readback']['response'],answer)
        self.assertEqual(self.records['old']['payload']['state'],'TIMED_OUT')
        self.assertEqual(self.records['new']['payload'],self.fixture.draft)

    def test_mc_receipt_without_gateway_proof_does_not_claim_answer(self):
        self.result=owner_result('RESPONDED',True);self.ex.update(state='DELIVERED',response='unproven',response_digest='e'*64)
        result=read_waiting(self.owner,self.body())
        self.assertEqual(result['readback']['state'],'WAITING_OWNER_DELIVERY')
        self.assertFalse(result['readback']['answer_observed']);self.assertNotIn('response',result['readback'])

    def test_terminal_no_response_does_not_fabricate_answer_or_change_retirement(self):
        self.result=owner_result('TERMINAL_NO_RESPONSE',True)
        result=read_waiting(self.owner,self.body())
        self.assertEqual(result['readback']['state'],'TERMINAL_NO_RESPONSE')
        self.assertFalse(result['readback']['answer_observed']);self.assertNotIn('response',result['readback'])
        self.assertEqual(result['run']['state'],'TIMED_OUT')

    def test_active_foreign_stale_and_wrong_request_refuse_before_owner_handoff(self):
        original=deepcopy(self.records)
        for change in ('active','source','revision','request'):
            with self.subTest(change=change):
                self.records.clear();self.records.update(deepcopy(original));body=self.body()
                if change=='active':self.records['old']['payload']['state']='SUBMITTED'
                elif change=='source':self.records['old']['payload']['source_root_binding']='foreign'
                elif change=='revision':body['expected_revision']=6
                else:body['expected_canonical_request_id']='saas-foreign'
                with self.assertRaises(ConflictError):read_waiting(self.owner,body)
        self.assertEqual(self.calls,[])

    def test_read_dependency_failure_is_not_reported_as_no_waiting_or_success(self):
        self.owner.devices.broker.read_waiting=lambda *args:(_ for _ in ()).throw(RuntimeError('EXACT_OWNER_UNAVAILABLE'))
        result=read_waiting(self.owner,self.body())
        self.assertEqual(result['readback']['state'],'READBACK_UNAVAILABLE')
        self.assertFalse(result['readback']['answer_observed']);self.assertFalse(result['readback']['closed'])
        self.assertEqual(len(result['recovery']['items']),1)

    def test_committed_annotation_ack_loss_reads_same_proof_without_repeating_handoff(self):
        put=self.owner.registry.put
        def interrupted(*args):put(*args);raise OSError('committed registry acknowledgement lost')
        self.owner.registry.put=interrupted
        result=read_waiting(self.owner,self.body())
        self.assertEqual(result['annotation']['status'],'CONFIRMED_BY_READBACK')
        self.assertEqual(result['run']['revision'],8);self.assertEqual(len(self.calls),1)

    def test_post_api_routes_read_to_old_run_only(self):
        from lion_studio.branch_development import BranchDevelopment
        result=BranchDevelopment.post_api(self.owner,'read-waiting',self.body())
        self.assertEqual(result['schema'],'lion.development-read-waiting/v1')
        self.assertEqual(result['run']['id'],'old');self.assertEqual(self.records['new']['payload'],self.fixture.draft)


class ReadBridgeTests(unittest.TestCase):
    def body(self):
        return {'schema':'lion.canonical-saas-read-wait/v1',**fixture.pins(),'dispatch_digest':'d'*64,
            'expires_at':(datetime.now(timezone.utc)+timedelta(seconds=60)).isoformat(timespec='milliseconds').replace('+00:00','Z')}

    def test_exact_read_route_and_registered_operation_do_not_dispatch_new_send(self):
        owner=object.__new__(RuntimeBridge);calls=[]
        owner._browser_request=lambda path,body:(calls.append((path,deepcopy(body))) or (owner_result(),{}))
        body=self.body();result=owner.conversation_browser('read-waiting',body)
        self.assertEqual(calls,[('/v1/canonical/read-wait',body)]);self.assertEqual(result['external_send_count'],0)
        from lion_studio.routing_broker import RoutingBroker
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);broker=RoutingBroker(Path(temp.name))
        operations=[];broker._runtime_owner=SimpleNamespace(conversation_browser=lambda op,body:(operations.append(op) or owner_result()))
        result=broker.dispatch({'operation':'runtime.conversations.read-waiting','arguments':self.body()})
        self.assertEqual(result['status'],'COMPLETED',result);self.assertEqual(operations,['read-waiting'])

    def test_invalid_identity_effect_or_unproven_completion_is_rejected(self):
        for key,value in [('request_id','saas-other'),('external_send_count',1),('prior_external_send_count',True),
                ('automatic_queue_dispatch',True),('state','COMPLETED'),('response_observed',True),('closed',True),
                ('readback_revision','old')]:
            with self.subTest(key=key):
                result=owner_result();result[key]=value;owner=object.__new__(RuntimeBridge)
                owner._browser_request=lambda *args:(result,{})
                with self.assertRaises(RuntimeBridgeError):owner.conversation_browser('read-waiting',self.body())

    def test_bad_expiry_extra_fields_and_supplied_answer_never_reach_node(self):
        owner=object.__new__(RuntimeBridge);owner._browser_request=lambda *args:(_ for _ in ()).throw(AssertionError('no Node request'))
        for body in ({**self.body(),'answer':'fake'},{**self.body(),'expires_at':'2020-01-01T00:00:00.000Z'}):
            with self.assertRaises(ValueError):owner.conversation_browser('read-waiting',body)


class CanonicalReadTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixture.CanonicalCloseTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.owner=self.fixture.owner;self.owner._raw=lambda rid:self.fixture.stored()
        self.fixture.result=owner_result();self.refreshes=[]
        def refresh(rid,**kwargs):self.refreshes.append((rid,kwargs));return self.fixture.stored()
        self.owner._refresh=refresh

    def test_read_calls_targeted_node_then_waits_for_fresh_gateway_read_without_notify(self):
        result=self.owner.read_waiting('exchange-old','saas-old')
        self.assertEqual(self.fixture.calls[0][0],'runtime.conversations.read-waiting')
        self.assertEqual(self.refreshes,[('exchange-old',{'wait_for_readback':True})])
        self.assertEqual(result['owner_readback']['state'],'WAITING_TURN_COMPLETION')
        self.assertEqual(self.fixture.stored()['send_count'],1);self.assertIsNone(self.fixture.stored()['response'])

    def test_wrong_old_request_is_refused_before_any_owner_call(self):
        with self.assertRaisesRegex(ValueError,'REQUEST_MISMATCH'):self.owner.read_waiting('exchange-old','saas-other')
        self.assertEqual(self.fixture.calls,[]);self.assertEqual(self.refreshes,[])

    def test_owner_receipt_survives_gateway_read_failure_without_false_answer(self):
        self.fixture.result=owner_result('RESPONDED',True)
        self.owner._refresh=lambda *args,**kwargs:(_ for _ in ()).throw(RuntimeError('GATEWAY_UNAVAILABLE'))
        result=self.owner.read_waiting('exchange-old','saas-old')
        self.assertEqual(result['owner_readback']['state'],'RESPONDED')
        self.assertEqual(result['projection_error'],'GATEWAY_UNAVAILABLE')
        self.assertIsNone(result['exchange']['response'])
        self.assertEqual(self.fixture.stored()['waiting_readback_owner']['state'],'RESPONDED')


if __name__=='__main__':unittest.main()
