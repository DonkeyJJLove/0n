"""Exact owner diagnostics survive the real pause reducer without effects."""
from copy import deepcopy
import unittest
import test_response_handoff_r100 as handoff
from lion_studio.problem_provider_progress import view


class ResponseObservationTests(unittest.TestCase):
    def fixture(self,state='WAITING_TURN_COMPLETION',turn='PENDING'):
        helper=handoff.ExactReadbackTests('runTest')
        self.addCleanup(helper.doCleanups)
        h=helper.fixture();read=h.f.owner.devices.broker.read_waiting
        def observed(*args):
            result=read(*args);owner=result['owner_readback']
            owner.update(state=state,turn_status=turn,turn_observed_at=1793822000000)
            owner['session_observation']={'schema':'lion.exact-response-session-observation/v1',
                'request_id':owner['request_id'],'observed_at':1793822000123,
                'generation_observed':'IDLE','native_thread_matches':True,
                'qualification':'UI_HEURISTIC_NOT_MODEL_LIVENESS_OR_COMPLETION',
                'private_input':'DO_NOT_COPY','error':'DO_NOT_COPY'}
            return result
        h.f.owner.devices.broker.read_waiting=observed
        return h,helper

    def test_exact_pending_idle_observation_reaches_pause_without_claiming_answer_or_relaunch(self):
        h,helper=self.fixture();r=h.advance()
        pause=r['calls'][-1]['last_observation']['response_wait']
        for data in (pause['provider_progress'],pause['owner_readback']):
            self.assertEqual(data['turn_status'],'PENDING')
            self.assertEqual(data['turn_observed_at'],1793822000000)
            self.assertEqual(data['session_observation']['generation_observed'],'IDLE')
            self.assertEqual(data['session_observation']['observed_at'],1793822000123)
            self.assertNotIn('DO_NOT_COPY',str(data))
        for _ in range(3):h.advance()
        self.assertEqual(len(helper.owner_reads),1);self.assertEqual(len(h.submits),1)
        self.assertEqual(h.resume,[]);self.assertEqual(r['state'],'OUTCOME_UNKNOWN')
        self.assertFalse(r['goal_verified']);self.assertIsNone(r['pending'])

    def test_failed_ingress_reaches_unknown_pause_without_terminal_closure_or_retry(self):
        h,helper=self.fixture('READBACK_UNKNOWN','FAILED');r=h.advance()
        pause=r['calls'][-1]['last_observation']['response_wait']
        self.assertEqual(pause['owner_readback']['state'],'READBACK_UNKNOWN')
        self.assertFalse(pause['owner_readback']['closed'])
        self.assertEqual(pause['provider_progress']['stage'],'RESPONSE_STATE_UNKNOWN')
        self.assertEqual(pause['provider_progress']['turn_status'],'FAILED')
        self.assertEqual(len(h.submits),1);self.assertEqual(len(helper.owner_reads),1)
        self.assertFalse(r['goal_verified']);self.assertIsNone(r['pending'])

    def test_persisted_owner_observation_is_selected_only_for_original_request(self):
        h,_=self.fixture();read=h.f.owner.devices.broker.read_waiting(h.ex['id'],h.ex['canonical_request_id'])
        exchange=deepcopy(h.ex);exchange['waiting_readback_owner']=read['owner_readback']
        self.assertEqual(view(exchange)['turn_status'],'PENDING')
        exchange['waiting_readback_owner']['request_id']='saas-foreign'
        self.assertNotIn('turn_status',view(exchange))
        self.assertNotIn('session_observation',view(exchange))

    def test_unbound_or_foreign_session_metadata_is_not_reported_as_current_generation(self):
        h,_=self.fixture();read=h.f.owner.devices.broker.read_waiting(h.ex['id'],h.ex['canonical_request_id'])
        owner=read['owner_readback'];owner['session_observation']['native_thread_matches']=False
        self.assertEqual(view(h.ex,owner)['session_observation']['generation_observed'],'UNKNOWN')
        owner['session_observation']['request_id']='saas-foreign'
        self.assertNotIn('session_observation',view(h.ex,owner))


if __name__=='__main__':unittest.main()
