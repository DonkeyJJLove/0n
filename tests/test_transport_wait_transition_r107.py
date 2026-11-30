"""Fresh owner waits replace stale shapes; no live services or model calls."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import unittest

import test_transport_continuation_r81 as fixture
from lion_studio import problem_transport_wait as wait


def admitted_exchange(run, call, admitted):
    value = fixture.exchange(run, call)
    pins = deepcopy(value['canonical_leg']['dispatch_pins'])
    value.update(send_count=1, canonical_readback_status='OBSERVED')
    value['canonical_leg'].update(transport_attempt_admitted=True,
        # The controlled read clock is frozen; round the fixture timestamp
        # down so ISO microsecond rounding cannot make it appear future.
        dispatch_admitted_at=datetime.fromtimestamp(int(admitted), timezone.utc).isoformat(),
        transport={**pins, 'schema': 'lion.canonical-saas-dispatch-once-result/v1',
            'state': 'SEND_COMMITTED', 'status': 'SEND_COMMITTED',
            'external_send_count': 1, 'dispatch_digest': 'f' * 64,
            'authority_effect': 'NONE', 'automatic_queue_dispatch': False,
            'consumer_enabled': False, 'reply_effect': 'SEND_ATTEMPT_ONLY_NOT_MODEL_RESULT'})
    return value


class TransportFixture:
    def setUp(self):
        self.h = fixture.ReducerTests('runTest')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        self.first = self.h.advance()
        self.h.hold_busy = True

    def current(self):
        return deepcopy(self.h.service._load(self.h.run['id'])['payload'])

    def seed_previous(self, value, *, state='REASONING'):
        run = self.current(); call = run['calls'][-1]
        call['last_observation'] = deepcopy(value)
        call['status'] = value['status']; run['state'] = state
        self.h.service._save(run)

    def assert_one_call(self, result):
        self.assertEqual(len(self.h.submits), 1)
        self.assertEqual(result['model_calls'], 1)
        self.assertEqual(len(result['calls']), 1)
        self.assertEqual(result['active_call'], self.first['active_call'])
        self.assertEqual(result['budget'], self.first['budget'])


class TransportWaitTransitionTests(TransportFixture, unittest.TestCase):
    def test_actual_unknown_admission_projection_then_exact_zero_wait(self):
        # ProblemModels.read really projects this interim owner response as
        # IN_PROGRESS without transport_wait; no fabricated model value.
        self.h.ex['send_count'] = None
        self.h.clock += 1
        pending = self.h.advance()
        self.assertEqual(pending['calls'][-1]['last_observation']['status'], 'IN_PROGRESS')
        self.assertNotIn('transport_wait', pending['calls'][-1]['last_observation'])
        self.h.ex['send_count'] = 0
        self.h.clock += 5
        result = self.h.advance()
        self.assertEqual(result['calls'][-1]['status'], 'WAITING_TRANSPORT')
        self.assertEqual(self.h.resume, [self.first['active_call']])
        self.assertNotEqual((result.get('blockage') or {}).get('owner_reason'), "'transport_wait'")
        self.assert_one_call(result)


class DispatchObservationClockTests(unittest.TestCase):
    def state(self):
        run, call, _ = fixture.ProjectionTests('runTest').state()
        run['deadline_unix'] = 5000
        run['context']['response_observation_policy'] = {'policy': wait.RESPONSE_POLICY,
            'max_seconds': 600, 'clock_basis': wait.DISPATCH_CLOCK}
        call.update(dispatch_started=True, response_observation_seconds=600,
            response_observation_clock_basis=wait.DISPATCH_CLOCK)
        return run, call, admitted_exchange(run, call, 1720)

    def test_delayed_admission_uses_exact_dispatch_then_times_out_after_ten_minutes(self):
        run, call, exchange = self.state()
        self.assertIsNone(wait.response_pause(run, call, exchange, 2200))
        self.assertEqual(wait.response_deadline(run, call, exchange, 2200), 2320)
        paused = wait.response_pause(run, call, exchange, 2320)
        self.assertEqual(paused['clock_basis'], wait.DISPATCH_CLOCK)
        self.assertEqual(paused['response_started_unix'], 1720)
        self.assertEqual(paused['deadline_unix'], 2320)

    def test_global_deadline_remains_absolute_after_long_zero_send_wait(self):
        run, call, exchange = self.state(); run['deadline_unix'] = 2100
        self.assertEqual(wait.response_deadline(run, call, exchange, 2200), 2100)
        self.assertIsNotNone(wait.response_pause(run, call, exchange, 2200))

    def test_old_missions_calls_and_local_keep_original_clock(self):
        mutations = [lambda r,c,e:r['context']['response_observation_policy'].pop('clock_basis'),
            lambda r,c,e:c.pop('response_observation_clock_basis'),
            lambda r,c,e:c.update(response_observation_seconds=599),
            lambda r,c,e:c.update(provider='LOCAL')]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                run, call, exchange = self.state(); mutate(run, call, exchange)
                self.assertEqual(wait.response_deadline(run, call, exchange, 2200),
                    1300 if call['provider'] == 'LOCAL' or call.get('response_observation_seconds') == 599 else 1600)

    def test_foreign_incomplete_or_zero_send_proof_cannot_extend_window(self):
        mutations = [lambda r,c,e:e.update(id='foreign'),
            lambda r,c,e:e.update(conversation_id='foreign'),
            lambda r,c,e:e.update(canonical_sent_message_sha256='0' * 64),
            lambda r,c,e:e.update(send_count=0), lambda r,c,e:e.update(send_count=True),
            lambda r,c,e:e['canonical_leg']['transport'].update(external_send_count=0),
            lambda r,c,e:e['canonical_leg']['dispatch_pins'].update(binding_epoch=True),
            lambda r,c,e:e['canonical_leg']['transport'].update(lane_id='foreign'),
            lambda r,c,e:e['canonical_leg']['transport'].pop('request_id'),
            lambda r,c,e:e['canonical_leg'].update(transport_attempt_admitted=False),
            lambda r,c,e:e.update(canonical_readback_status='UNKNOWN')]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                run, call, exchange = self.state(); mutate(run, call, exchange)
                self.assertEqual(wait.response_deadline(run, call, exchange, 2200), 1600)

    def test_invalid_future_and_pre_call_dates_do_not_extend_window(self):
        values = ['not a date', '1970-01-01T00:28:40',
            datetime.fromtimestamp(2201, timezone.utc).isoformat(),
            datetime.fromtimestamp(999, timezone.utc).isoformat(), None, True]
        for timestamp in values:
            with self.subTest(timestamp=timestamp):
                run, call, exchange = self.state()
                exchange['canonical_leg']['dispatch_admitted_at'] = timestamp
                self.assertEqual(wait.response_deadline(run, call, exchange, 2200), 1600)
        run, call, exchange = self.state()
        exchange['canonical_admitted_at'] = exchange['canonical_leg'].pop('dispatch_admitted_at')
        self.assertEqual(wait.response_deadline(run, call, exchange, 2200), 1600)

    def test_actual_reducer_delayed_dispatch_and_eight_minute_answer_keeps_one_send(self):
        h = fixture.ReducerTests('runTest'); h.setUp(); self.addCleanup(h.doCleanups)
        h.f.owner.devices.broker.max_watch_seconds = 600
        prepared = h.service.prepare({'id': 'dispatch-clock-new', 'description': 'Read number',
            'coordinator': 'SAAS', 'planning_review_policy': 'MODEL_PLAN_REVIEW_V1',
            'coordination_policy': fixture.generation.POLICY, 'context': {'number': 42},
            'budget': {'max_steps': 24, 'max_seconds': 1800}})['run']
        h.run = prepared
        h.service.start({'id': prepared['id'], 'expected_digest': prepared['digest']})
        first = h.advance(); h.clock += 720
        paused = h.advance()
        self.assertEqual(first['context']['response_observation_policy']['clock_basis'], wait.DISPATCH_CLOCK)
        self.assertEqual(first['calls'][-1]['response_observation_clock_basis'], wait.DISPATCH_CLOCK)
        def dispatch(identifier, identity):
            self.assertEqual(identifier, first['active_call']); h.resume.append(identifier)
            current = h.service._load(h.run['id'])['payload']; call = current['calls'][-1]
            h.ex = admitted_exchange(current, call, h.clock)
        h.f.owner.devices.broker.resume = dispatch
        continued = h.service.resume_transport({'id': paused['id'], 'call_id': paused['active_call'],
            'wait_token': paused['execution_status']['wait']['token']})['run']
        self.assertNotEqual(continued['state'], 'OUTCOME_UNKNOWN')
        self.assertEqual(continued['calls'][-1]['status'], 'IN_PROGRESS')
        h.clock += 480
        h.ex.update(state='DELIVERED', response=json.dumps(fixture.fixture.brief('context.read',
            {'pointer': '/operator_context/number'})))
        result = h.advance()
        self.assertEqual(result['calls'][-1]['status'], 'COMPLETED')
        self.assertEqual(len(h.submits), 1); self.assertEqual(len(h.resume), 1)
        self.assertEqual(result['model_calls'], 1)
        self.assertEqual(result['deadline_unix'], first['deadline_unix'])


class TransportContinuationClaimTests(TransportFixture, unittest.TestCase):
    def test_pending_stored_shape_uses_new_verified_wait_and_consumes_its_token(self):
        self.seed_previous({'status': 'ADMISSION_PENDING'})
        original = self.h.f.owner.devices.broker.resume
        def guarded(*arguments):
            selected = self.current()['calls'][-1]
            self.assertTrue(selected['transport_continuation']['uncertain'])
            wait = selected['last_observation']['transport_wait']
            self.assertEqual(wait['reason'], 'EXACT_BROWSER_GENERATING_NO_ATTEMPT_ADMITTED')
            self.assertEqual(wait['external_send_count'], 0)
            self.assertFalse(wait['can_resume']); self.assertIsNone(wait['token'])
            return original(*arguments)
        self.h.f.owner.devices.broker.resume = guarded
        self.h.clock += 6
        result = self.h.advance()
        self.assertEqual(len(self.h.resume), 1)
        self.assertFalse(result['calls'][-1]['transport_continuation']['uncertain'])
        self.assert_one_call(result)

    def test_unknown_outcome_read_is_observation_only_then_explicit_zero_attempt_resume(self):
        self.seed_previous({'status': 'OUTCOME_UNKNOWN', 'reason': 'CONTROLLED_READ_OUTAGE'}, state='OUTCOME_UNKNOWN')
        self.h.clock += 6
        observed = self.h.advance()
        self.assertEqual(self.h.resume, [])
        self.assertEqual(observed['calls'][-1]['status'], 'WAITING_TRANSPORT')
        token = observed['execution_status']['wait']['token']
        result = self.h.service.resume_transport({'id': observed['id'],
            'call_id': observed['active_call'], 'wait_token': token})['run']
        self.assertEqual(len(self.h.resume), 1)
        self.assert_one_call(result)

    def test_retained_admitted_send_cannot_be_lowered_by_new_zero_projection(self):
        prior = {'status': 'OUTCOME_UNKNOWN',
            'receipt': {'request_id': self.first['active_call'], 'send_count': 1, 'state': 'QUEUED'},
            'response_wait': {'external_send_count': 1, 'paused': True}}
        self.seed_previous(prior, state='OUTCOME_UNKNOWN')
        self.h.clock += 6
        result = self.h.advance()
        self.assertEqual(self.h.resume, [])
        self.assertEqual(result['calls'][-1]['last_observation'], prior)
        self.assert_one_call(result)

    def test_concurrent_cursor_change_discards_stale_read_before_resume(self):
        original = self.h.models.read
        def racing_read(run, call):
            value = original(run, call)
            current = self.current()
            current['calls'][-1]['transport_continuation']['checks'] += 1
            self.h.service._save(current)
            return value
        self.h.models.read = racing_read
        self.h.clock += 6
        result = self.h.advance()
        self.assertEqual(self.h.resume, [])
        self.assertEqual(result['calls'][-1]['transport_continuation']['checks'], 1)
        self.assert_one_call(result)

    def test_concurrent_uncertain_boundary_cannot_be_overwritten_by_stale_zero(self):
        original = self.h.models.read
        def racing_read(run, call):
            value = original(run, call)
            current = self.current()
            current['calls'][-1]['transport_continuation']['uncertain'] = True
            self.h.service._save(current)
            return value
        self.h.models.read = racing_read
        self.h.clock += 6
        result = self.h.advance()
        self.assertEqual(self.h.resume, [])
        self.assertTrue(result['calls'][-1]['transport_continuation']['uncertain'])
        self.assert_one_call(result)

    def test_changed_exact_native_pins_do_not_continue_another_turn(self):
        self.h.ex['canonical_request_id'] = 'different-native-request'
        leg = self.h.ex['canonical_leg']
        for binding in (leg['dispatch_pins'], leg['transport'], leg['transport']['turn_preparation']):
            binding['request_id'] = 'different-native-request'
        self.h.clock += 6
        result = self.h.advance()
        self.assertEqual(self.h.resume, [])
        self.assertEqual(result['calls'][-1]['last_observation']['transport_wait']['request_id'], 'native-request')
        self.assert_one_call(result)

    def test_unconfirmed_owner_read_never_creates_continuation_permission(self):
        self.seed_previous({'status': 'ADMISSION_PENDING'})
        self.h.ex['canonical_leg']['transport']['turn_preparation']['external_send_count'] = None
        self.h.clock += 6
        result = self.h.advance()
        self.assertEqual(self.h.resume, [])
        self.assertFalse(result['calls'][-1]['last_observation']['transport_wait']['can_resume'])
        self.assert_one_call(result)


if __name__ == '__main__':
    unittest.main()
