"""Real registry revisions and clock retirement around a saved-candidate child."""
from copy import deepcopy
import time
import unittest
from unittest.mock import patch

from lion_studio.development_verification_continuation import _parent_for_candidate, control
from lion_studio.store import ConflictError
import test_unsent_review_r16_9_20 as harness


class ParentLifecycleTests(unittest.TestCase):
    for _name in ['setUp', 'base_setup', 'invoke', 'local', 'provider', 'wait_for', 'finish_jobs',
                  'worker_plan', 'route_invocations', 'read_until', 'parent', 'body', 'child',
                  'explicit_start', 'assert_parent_unchanged', 'stopped_parent']:
        locals()[_name] = getattr(harness.UnsentReviewFlowTests, _name)
    del _name

    def archived_parent(self):
        parent = self.stopped_parent()
        run = deepcopy(self.service._load(parent['id'])['payload'])
        run['deadline_unix'] = time.time() - 5
        run['sequence']['deadline_unix'] = run['deadline_unix']
        self.service.fleet.save(run)
        self.parent_record = deepcopy(self.service._load(parent['id']))
        return self.service.get(parent['id'])['run']

    def expire_parent(self, parent):
        def cancel_observation(run):
            run['cancellation'] = {'cancelled':False, 'reason':'CANONICAL_REQUEST_ALREADY_ADMITTED',
                'transport_state':'FAILED'}
        with patch.object(self.service, '_cancel_unsent', side_effect=cancel_observation):
            result = self.service.observe(parent['id'])['run']
        self.assertEqual(result['state'], 'TIMED_OUT')
        return result

    def test_clock_retirement_and_repeated_owner_readback_do_not_invalidate_saved_candidate(self):
        parent = self.archived_parent(); child = self.child(parent, 'clock-retired-parent')
        original = deepcopy(self.service._load(child['id'])['payload'])
        self.expire_parent(parent)
        for _ in range(3):
            observed = self.service.observe(parent['id'])['run']
            self.assertEqual(observed['state'], 'TIMED_OUT')
            self.assertTrue(self.service.get(child['id'])['run']['verification_control']['can_start'])
        control_before = self.service.get(child['id'])['run']['verification_control']
        self.assertTrue(control_before['parent_observation']['lifecycle_changed'])
        self.assertEqual(control_before['parent_observation']['saved_revision'], original['verification_parent']['revision'])
        self.service._current(original)
        self.assertEqual(self.http_model_calls, [])
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 0)
        self.explicit_start(child)
        result = self.read_until(child['id'], {'CHANGES_APPLIED', 'NEEDS_VERIFICATION', 'REJECTED', 'WORKER_FAILED'})
        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        final = self.service._load(child['id'])['payload']
        self.assertEqual(final['verification_parent'], original['verification_parent'])
        self.assertEqual(final['program'], original['program'])
        self.assertEqual(final['candidate_changes'], original['candidate_changes'])
        self.assertEqual(self.http_model_calls, [])

    def test_retired_parent_material_changes_still_block_before_activation(self):
        parent = self.archived_parent(); child = self.child(parent, 'protected-material')
        self.expire_parent(parent)
        initial = deepcopy(self.service._load(parent['id'])['payload'])
        mutations = [
            lambda v: v['candidate_changes'][0].update(content='# changed candidate'),
            lambda v: v.update(description='Changed goal'),
            lambda v: v['budget'].update(max_seconds=v['budget']['max_seconds'] + 1),
            lambda v: v.update(source_root_binding='0' * 64),
            lambda v: v['sequence'].update(index=1),
            lambda v: v.update(source_effect='SOURCE_CHANGED'),
            lambda v: v.update(cancelled_at='explicit cancellation'),
            lambda v: v.update(new_execution_option=True),
            lambda v: v.update(review_transport={'request_id':'different-request',
                'identity_digest':'f' * 64, 'conversation_id':'foreign-conversation'}),
        ]
        for mutate in mutations:
            changed = deepcopy(initial); mutate(changed)
            self.service.fleet.save(changed)
            with self.subTest(mutation=mutate), self.assertRaises(ConflictError):
                self.explicit_start(child)
            head = self.service.registry.get(parent['id'])['artifact']
            self.service.registry.put({'id':parent['id'], 'payload':deepcopy(initial)}, head['revision'])
        self.assertEqual(self.http_model_calls, [])
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 0)

    def test_new_send_unknown_or_delivered_proof_does_not_gain_clock_exception(self):
        parent = self.archived_parent(); child = self.child(parent, 'changed-canonical-proof')
        self.expire_parent(parent)
        for state in ['SEND_UNKNOWN', 'DELIVERED']:
            with self.subTest(state=state):
                self.old_exchange.update(state=state, send_count=1)
                with self.assertRaisesRegex(ConflictError, 'UNSENT_REVIEW_CHANGED'):
                    self.explicit_start(child)
        self.assertEqual(self.http_model_calls, [])
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 0)

    def test_historical_revision_is_required_and_its_digest_is_not_replaced_by_latest(self):
        parent = self.archived_parent(); child = self.child(parent, 'exact-history-anchor')
        self.expire_parent(parent)
        run = deepcopy(self.service._load(child['id'])['payload'])
        real_get = self.service.registry.get
        def changed_saved(identifier, revision=None):
            value = real_get(identifier, revision=revision)
            if revision is not None:
                value['artifact']['digest'] = '0' * 64
            return value
        with patch.object(self.service.registry, 'get', side_effect=changed_saved):
            with self.assertRaisesRegex(ConflictError, 'PARENT_SNAPSHOT_CHANGED'):
                _parent_for_candidate(self.service.fleet, run)
        with patch.object(self.service.registry, 'get', side_effect=lambda identifier, revision=None:
                (_ for _ in ()).throw(KeyError('missing snapshot')) if revision is not None else real_get(identifier)):
            with self.assertRaisesRegex(ConflictError, 'PARENT_SNAPSHOT_UNAVAILABLE'):
                _parent_for_candidate(self.service.fleet, run)

    def test_own_expiry_offers_new_program_only_before_any_review_request(self):
        parent = self.archived_parent(); child = self.child(parent, 'expired-before-provider')
        self.service.ensure_provider = lambda: (_ for _ in ()).throw(ValueError(
            'CANONICAL_CONNECTION_BLOCKED: RUNTIME_HEALTH_PREDICATE_INVALID'))
        blocked = self.explicit_start(child)
        self.expire_parent(parent)
        run = deepcopy(self.service._load(child['id'])['payload'])
        run['deadline_unix'] = time.time() - 1
        self.service.fleet.save(run)
        value = self.service.get(child['id'])['run']['verification_control']
        self.assertFalse(value['can_start'])
        self.assertTrue(value['renewal']['can_prepare'])
        self.assertFalse(value['renewal']['automatic_start'])
        self.assertEqual(value['last_provider_failure']['qualification'], 'LAST_ATTEMPT;NOT_A_FRESH_PROVIDER_OBSERVATION')
        args = value['renewal']['prepare']
        from lion_studio.development_verification_continuation import prepare
        new = prepare(self.service.fleet, {'id':'new-explicit-review', **args})['run']
        self.assertEqual(new['state'], 'PREPARED')
        self.assertEqual(new['candidate_changes'], run['candidate_changes'])
        self.assertNotEqual(new['program']['canonical_source_digest'], run['program']['canonical_source_digest'])
        self.assertNotIn('operator_activation', new)
        self.assertEqual(self.http_model_calls, [])
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 0)
        for changed in [{'call_count':1}, {'sequence':{'active':{'request_id':'already-admitted'}}},
                        {'verification_review_intent':{'package_digest':'persisted-intent'}}]:
            probe = {**run, **changed}
            self.assertNotIn('renewal', control(self.service.fleet, probe))

    def test_explicit_parent_cancellation_or_future_deadline_is_not_a_clock_observation(self):
        parent = self.archived_parent(); child = self.child(parent, 'not-a-clock-transition')
        initial = deepcopy(self.service._load(parent['id'])['payload'])
        for changes in [{'state':'CANCELLED'}, {'state':'TIMED_OUT', 'reason':'Operator cancelled'},
                        {'state':'TIMED_OUT', 'reason':'FLEET_STAGE_TIME_BUDGET_EXHAUSTED', 'ended_unix':True},
                        {'state':'TIMED_OUT', 'reason':'FLEET_STAGE_TIME_BUDGET_EXHAUSTED',
                            'ended_unix':time.time(), 'deadline_unix':time.time() + 60}]:
            self.service.fleet.save({**initial, **changes})
            with self.assertRaisesRegex(ConflictError, 'PARENT_CHANGED'):
                self.explicit_start(child)
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 0)


if __name__ == '__main__':
    unittest.main()
