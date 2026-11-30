"""Finite admitted response observation; cancellation never implies replay."""
from copy import deepcopy
import json
import unittest
from unittest.mock import Mock
from lion_studio import problem_transport_wait as wait
from lion_studio.problem_solving import ProblemSolving
import test_transport_continuation_r81 as fixture


class ResponseDeadlineTests(unittest.TestCase):
    def helper(self):
        h=fixture.ReducerTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        h.advance();h.ex.update(state='QUEUED',send_count=1)
        h.ex['canonical_request_id']='exact-admitted-native-request'
        h.clock+=301
        h.f.owner.devices.broker.read_waiting=Mock(side_effect=AssertionError('No implicit close/replay'))
        return h

    def test_timeout_is_outcome_unknown_and_stops_automatic_loop(self):
        h=self.helper();state=h.advance();call=state['calls'][-1]
        self.assertEqual(state['state'],'OUTCOME_UNKNOWN');self.assertEqual(call['status'],'OUTCOME_UNKNOWN')
        self.assertEqual(state['execution_status']['presentation_state'],'RESPONSE_OBSERVATION_PAUSED')
        self.assertFalse(state['execution_status']['active']);self.assertFalse(ProblemSolving._automatic_readback(state))
        self.assertEqual(call['last_observation']['response_wait']['request_id'],'exact-admitted-native-request')
        self.assertEqual(len(h.submits),1);self.assertEqual(h.resume,[])
        self.assertFalse(state['goal_verified']);self.assertEqual(state['source_effect'],'NONE')

    def test_repeated_read_does_not_increment_revision_or_add_history(self):
        h=self.helper();state=h.advance();before=(state['revision'],len(state['journal']['events']))
        for _ in range(3):
            state=h.service.readback({'id':state['id']})['run']
            self.assertEqual((state['revision'],len(state['journal']['events'])),before)
        self.assertEqual(len(h.submits),1);self.assertEqual(h.resume,[])

    def test_late_exact_response_can_be_read_without_resend(self):
        h=self.helper();state=h.advance();original=state['active_call']
        h.ex.update(state='DELIVERED',response=json.dumps(fixture.fixture.brief('context.read',{'pointer':'/operator_context/number'})))
        state=h.service.readback({'id':state['id']})['run']
        self.assertIsNone(state['active_call']);self.assertEqual(state['calls'][-1]['status'],'COMPLETED')
        self.assertEqual(state['calls'][-1]['id'],original);self.assertEqual(len(h.submits),1)
        self.assertEqual(h.resume,[]);self.assertFalse(state['goal_verified'])

    def test_cancelled_late_response_is_history_only(self):
        h=self.helper();state=h.advance()
        state=h.service.cancel({'id':state['id'],'expected_revision':state['revision']})['run']
        h.ex.update(state='DELIVERED',response=json.dumps(fixture.fixture.brief('context.read',{'pointer':'/operator_context/number'})))
        state=h.service.readback({'id':state['id']})['run']
        self.assertEqual(state['state'],'CANCELLED');self.assertIsNone(state['pending'])
        self.assertIn('HISTORICAL_ONLY',state['calls'][-1]['late_result_disposition'])
        self.assertEqual(len(h.submits),1);self.assertEqual(h.resume,[])

    def test_wrong_exchange_and_legacy_program_cannot_inherit_pause_policy(self):
        run,call,ex=fixture.ProjectionTests('runTest').state();call['dispatch_started']=True
        ex.update(state='QUEUED',send_count=1)
        self.assertIsNotNone(wait.response_pause(run,call,ex,1400))
        for mutate in [lambda r,c,e:e.update(id='foreign'),lambda r,c,e:e.update(send_count=True),
                lambda r,c,e:r.update(context={}),lambda r,c,e:e.update(state='DELIVERED')]:
            r,c,e=deepcopy((run,call,ex));mutate(r,c,e);self.assertIsNone(wait.response_pause(r,c,e,1400))

    def test_owner_outage_at_deadline_pauses_without_guessing_send_count(self):
        h=self.helper();h.owner_unavailable=True;state=h.advance()
        self.assertEqual(state['state'],'OUTCOME_UNKNOWN')
        observed=state['calls'][-1]['last_observation']['response_wait']
        self.assertIsNone(observed['external_send_count']);self.assertIn('UNKNOWN',observed['qualification'])
        self.assertFalse(ProblemSolving._automatic_readback(state));self.assertEqual(len(h.submits),1)
