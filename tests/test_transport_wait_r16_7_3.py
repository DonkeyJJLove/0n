import time,unittest
from unittest.mock import patch
from copy import deepcopy
import test_fleet_r16_7 as fixture
from lion_studio.development_fleet import FleetWorkflow

class TransportWaitingTests(unittest.TestCase):
    setUp=fixture.FleetTests.setUp
    ready=fixture.FleetTests.ready
    start=fixture.FleetTests.start
    until=fixture.FleetTests.until
    invoke=fixture.FleetTests.invoke
    wait_for=fixture.FleetTests.wait_for
    def busy(self):
        run=self.ready()
        def invoke(op,args):
            if op=='runtime.conversations.dispatch':
                self.owner.calls.append((op,deepcopy(args)))
                return {'status':'WAITING_TRANSPORT_SLOT','state':'WAITING_TRANSPORT_SLOT','attempt_admitted':False,'external_send_count':0,'reason':'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK'}
            return self.owner(op,args)
        self.hub.invoke=invoke
        self.start(run)
        return self.until(run['id'],{'BLOCKED','REJECTED'})
    def test_busy_transport_is_visible_immediately_without_fake_saas_sample(self):
        run=self.busy()
        self.assertEqual(run['state'],'BLOCKED')
        self.assertEqual(run['reason'],'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK')
        self.assertEqual(run['fleet_active_transport']['send_count'],0)
        self.assertNotIn('response_started_unix',run['sequence']['active'])
        self.assertEqual(run['budget_observation']['transport_phase'],'WAITING_TRANSPORT')
        self.assertEqual(self.local_calls,[])
        self.assertFalse(self.service.observations.view(run)['active'])
        dispatched=self.owner.count('runtime.conversations.dispatch')
        with patch('lion_studio.development_fleet.time.time',return_value=time.time()+601):
            later=self.service.observe(run['id'])['run']
        self.assertEqual(later['state'],'BLOCKED')
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),dispatched)
    def test_explicit_resume_after_gate_release_uses_same_packet_and_completes(self):
        run=self.busy();request=run['fleet_active_transport']['request_id'];chats=len(self.owner.chats)
        self.hub.invoke=self.owner
        self.start(run)
        result=self.until(run['id'],{'CHANGES_APPLIED','REJECTED','BLOCKED','WORKER_FAILED','OUTCOME_UNKNOWN'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(self.broker.get(request)['state'],'DELIVERED')
        self.assertGreaterEqual(len(self.owner.chats),chats)
        self.assertEqual(sum(c['client_request_id']==self.owner.chats[0]['client_request_id'] for c in self.owner.chats),1)
    def test_response_clock_starts_from_transport_receipt_and_never_moves_on_poll(self):
        class Owner:
            class Observations:
                def __init__(self):self.calls=[]
                def begin(self,*args):self.calls.append(args)
            observations=Observations()
        owner=Owner();fleet=object.__new__(FleetWorkflow);fleet.o=owner
        run={'id':'r','deadline_unix':4000,'sequence':{'kind':'plan','active':{'admitted_unix':100,'call_kind':'context','response_budget_seconds':600,'deadline_unix':4000}}}
        fleet.observe_transport_clock(run,{'id':'q','state':'QUEUED','send_count':0})
        self.assertFalse(owner.observations.calls)
        ex={'id':'q','state':'QUEUED','send_count':1,'canonical_leg':{'transport':{'state':'BOUND_SENT','sent_at':'1970-01-01T00:16:40+00:00'}}}
        fleet.observe_transport_clock(run,ex)
        self.assertEqual(run['sequence']['active']['deadline_unix'],1600)
        self.assertEqual(run['sequence']['active']['response_started_unix'],1000)
        ex['canonical_leg']['transport']['sent_at']='1970-01-01T00:30:00+00:00'
        fleet.observe_transport_clock(run,ex)
        self.assertEqual(run['sequence']['active']['deadline_unix'],1600)
        self.assertEqual(len(owner.observations.calls),1)

class LateObservationTests(unittest.TestCase):
    def scenario(self,clock):
        from types import SimpleNamespace
        from unittest.mock import Mock
        import json
        from lion_studio.development_fleet import ACK_ID,ACK_SCHEMA
        run={'id':'mission','state':'SUBMITTED','deadline_unix':100,'sequence':{'kind':'plan','deadline_unix':100,'index':0,'receipts':[],
            'calls':[{'kind':'context','schema':ACK_SCHEMA,'part_digest':'a'*64}],
            'active':{'request_id':'q','deadline_unix':10,'response_started_unix':8,'response_budget_seconds':2}}}
        exchange={'id':'q','state':'DELIVERED','completed_at':'1970-01-01T00:00:09+00:00','response':json.dumps({'schema':ACK_ID,'part_digest':'a'*64}),'response_digest':'b'*64}
        owner=SimpleNamespace(devices=SimpleNamespace(broker=SimpleNamespace(get=lambda _:exchange)),_result=lambda x:x,_load=lambda _:run,
            _transport_metadata=lambda t,e:t,observations=SimpleNamespace(finish=Mock()),_cancel_unsent=Mock(),_retire=Mock())
        fleet=object.__new__(FleetWorkflow);fleet.o=owner;fleet.save=lambda x:x;fleet.submit_call=Mock()
        with patch('lion_studio.development_fleet.time.time',return_value=clock):result=fleet.observe(run,run)
        return result,fleet,owner
    def test_on_time_context_response_survives_later_poll(self):
        run,fleet,owner=self.scenario(20)
        self.assertEqual(run['state'],'SUBMITTED');self.assertEqual(run['sequence']['index'],1)
        fleet.submit_call.assert_called_once();owner._retire.assert_not_called()
    def test_overall_expired_mission_cannot_continue_even_with_on_time_packet(self):
        run,fleet,owner=self.scenario(101)
        self.assertEqual(run['state'],'TIMED_OUT');fleet.submit_call.assert_not_called();owner._retire.assert_called_once()
