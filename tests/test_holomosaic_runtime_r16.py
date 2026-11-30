"""R16 runtime admission and safe pre-submit controls, without a live account."""
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from lion_studio.holomosaic import HolomosaicBroker


class HolomosaicRuntimeR16Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.broker = HolomosaicBroker(self.tmp.name, Path(__file__).resolve().parents[1])
        self.conversation = self.broker.conversation('Runtime admission')

    def tearDown(self):
        self.broker.process = None
        self.broker.close()
        self.tmp.cleanup()

    def plan(self, request_id='runtime-r16', route='SAAS'):
        return self.broker.plan({'request_id': request_id,
                                 'conversation_id': self.conversation['id'],
                                 'message': 'Plan a bounded source change.', 'route': route})

    def queued(self, request_id='runtime-r16'):
        plan = self.plan(request_id)
        return self.broker.execute(plan['id'], plan['identity_digest'])

    def claimed(self):
        self.queued()
        return self.broker.claim(self.broker.instance)

    def event(self, job, state):
        return self.broker.event({'request_id': job['id'], 'state': state,
                                  'instance': self.broker.instance})

    def test_only_explicit_loopback_origin_can_enable_auto_launch(self):
        for url in ('https://127.0.0.1:18765', 'http://localhost:18765',
                    'http://127.0.0.1', 'http://user@127.0.0.1:18765',
                    'http://127.0.0.1:18765/api', 'http://127.0.0.1:18765/?token=secret',
                    'http://127.0.0.1:18765/#fragment', 'http://127.0.0.1:bad'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.broker.configure_runtime(url, auto_launch=True)
            self.assertFalse(self.broker.auto_launch)
        self.broker.configure_runtime('http://127.0.0.1:18765/', auto_launch=True)
        self.assertTrue(self.broker.auto_launch)

    def test_launch_failure_does_not_admit_request(self):
        self.broker.configure_runtime('http://127.0.0.1:18765', auto_launch=True)
        plan = self.plan()
        with patch.object(self.broker, '_launch', side_effect=ValueError('PROFILE_UNAVAILABLE')):
            with self.assertRaisesRegex(ValueError, 'PROFILE_UNAVAILABLE'):
                self.broker.execute(plan['id'], plan['identity_digest'])
        self.assertEqual(self.broker.get(plan['id'])['state'], 'PLANNED')
        self.assertEqual(self.broker.get(plan['id'])['send_count'], 0)
        self.assertIsNone(self.broker.claim(self.broker.instance))
        runtime = self.broker.snapshot()['runtime']
        self.assertEqual(runtime['state'], 'FAILED')
        self.assertEqual(runtime['error'], 'PROFILE_UNAVAILABLE')

    def test_valid_execution_launches_before_queue_and_repeat_does_not_relaunch(self):
        self.broker.configure_runtime('http://127.0.0.1:18765', auto_launch=True)
        plan = self.plan()
        def launch(url, show):
            self.assertEqual(url, self.broker.launch_url)
            self.assertFalse(show)
            self.assertEqual(self.broker.get(plan['id'])['state'], 'PLANNED')
            return {'state': 'STARTING'}
        with patch.object(self.broker, 'launch', side_effect=launch) as started:
            first = self.broker.execute(plan['id'], plan['identity_digest'])
            again = self.broker.execute(plan['id'], plan['identity_digest'])
        started.assert_called_once()
        self.assertEqual(first['state'], 'QUEUED')
        self.assertEqual(again, first)
        self.assertEqual(first['send_count'], 0)

    def test_changed_identity_never_launches_browser(self):
        self.broker.configure_runtime('http://127.0.0.1:18765', auto_launch=True)
        plan = self.plan()
        with patch.object(self.broker, 'launch') as started:
            with self.assertRaisesRegex(ValueError, 'HM_PLAN_CHANGED'):
                self.broker.execute(plan['id'], '0' * 64)
        started.assert_not_called()
        self.assertEqual(self.broker.get(plan['id'])['state'], 'PLANNED')

    def test_local_execution_does_not_launch_native_browser(self):
        self.broker.configure_runtime('http://127.0.0.1:18765', auto_launch=True)
        plan = self.plan(route='LOCAL')
        with patch.object(self.broker, 'launch') as started, patch('lion_studio.holomosaic.threading.Thread'):
            result = self.broker.execute(plan['id'], plan['identity_digest'])
        started.assert_not_called()
        self.assertEqual(result['state'], 'LOCAL_SUBMITTING')

    def test_heartbeat_preserves_active_request_stage(self):
        self.broker.heartbeat({'instance': self.broker.instance, 'state': 'PROCESSING',
                               'active_request_id': 'request-live', 'stage': 'WAITING_MODEL_RESPONSE'})
        runtime = self.broker.snapshot()['runtime']
        self.assertEqual(runtime['state'], 'PROCESSING')
        self.assertEqual(runtime['active_request_id'], 'request-live')
        self.assertEqual(runtime['stage'], 'WAITING_MODEL_RESPONSE')
        with self.assertRaisesRegex(ValueError, 'HM_WORKER_INSTANCE_MISMATCH'):
            self.broker.heartbeat({'instance': 'foreign', 'state': 'COMPOSER_OBSERVED'})
        self.assertEqual(self.broker.snapshot()['runtime']['active_request_id'], 'request-live')

    def test_dead_child_overrides_stale_readiness_and_expiration(self):
        self.broker.process = Mock(poll=Mock(return_value=17))
        self.broker.runtime = {'state': 'COMPOSER_OBSERVED', 'at': 0}
        runtime = self.broker.snapshot()['runtime']
        self.assertEqual(runtime['state'], 'BROWSER_EXITED')
        self.assertEqual(runtime['process_exit_code'], 17)
        self.assertEqual(runtime['error'], 'HM_BROWSER_PROCESS_EXITED')
        for state in ('PROFILE_IN_USE', 'FAILED', 'STOPPED', 'NOT_STARTED'):
            self.broker.runtime = {'state': state, 'at': 0, 'error': 'specific reason'}
            self.assertEqual(self.broker.snapshot()['runtime']['state'], state)
            self.assertEqual(self.broker.snapshot()['runtime']['error'], 'specific reason')

    def test_live_child_with_stale_heartbeat_is_not_ready(self):
        self.broker.process = Mock(poll=Mock(return_value=None))
        self.broker.runtime = {'state': 'COMPOSER_OBSERVED', 'at': time.time() - 21}
        self.assertEqual(self.broker.snapshot()['runtime']['state'], 'HEARTBEAT_EXPIRED')

    def test_resume_requires_explicit_matching_identity_and_clears_old_worker(self):
        job = self.claimed()
        self.event(job, 'WAITING_LOGIN')
        with self.assertRaisesRegex(ValueError, 'HM_PLAN_CHANGED'):
            self.broker.resume(job['id'], '0' * 64)
        resumed = self.broker.resume(job['id'], job['identity_digest'])
        self.assertEqual(resumed['state'], 'QUEUED')
        self.assertEqual(resumed['send_count'], 0)
        self.assertNotIn('worker_instance', resumed)
        self.assertEqual(self.broker.claim(self.broker.instance)['id'], job['id'])

    def test_resume_never_repeats_uncertain_send_or_recovery(self):
        job = self.claimed()
        self.event(job, 'SUBMIT_INTENT')
        self.event(job, 'SEND_UNKNOWN')
        for state in ('SEND_UNKNOWN', 'RECOVERY_QUEUED'):
            if state == 'RECOVERY_QUEUED':
                self.broker.recover(job['id'], 'https://chatgpt.com/c/native-id')
            with self.subTest(state=state), self.assertRaisesRegex(ValueError, 'HM_PRE_SUBMIT_RESUME_NOT_ALLOWED'):
                self.broker.resume(job['id'], job['identity_digest'])
            self.assertEqual(self.broker.get(job['id'])['send_count'], 1)

    def test_all_proven_pre_submit_worker_failures_can_resume(self):
        for index, state in enumerate(('WAITING_LOGIN', 'DRAFT_PRESENT', 'FAILED')):
            job = self.queued('pre-submit-' + str(index))
            job = self.broker.claim(self.broker.instance)
            self.event(job, state)
            resumed = self.broker.resume(job['id'], job['identity_digest'])
            self.assertEqual(resumed['state'], 'QUEUED')
            # Cancel it so the next assertion owns a separate queue entry.
            self.broker.cancel_unsent(job['id'], job['projection_digest'])

    def test_cancelled_queue_is_idempotent_and_cannot_later_claim(self):
        job = self.queued()
        cancelled = self.broker.cancel_unsent(job['id'], job['projection_digest'])
        self.assertTrue(cancelled['cancelled'])
        self.assertEqual(cancelled['exchange']['state'], 'CANCELLED')
        self.assertEqual(cancelled['exchange']['send_count'], 0)
        self.assertEqual(self.broker.cancel_unsent(job['id'], job['projection_digest']), cancelled)
        self.assertIsNone(self.broker.claim(self.broker.instance))
        self.assertEqual(self.broker.execute(job['id'], job['identity_digest'])['state'], 'CANCELLED')
        with self.assertRaisesRegex(ValueError, 'HM_PRE_SUBMIT_RESUME_NOT_ALLOWED'):
            self.broker.resume(job['id'], job['identity_digest'])

    def test_cancel_requires_exact_projection_and_preserves_live_claim(self):
        job = self.claimed()
        with self.assertRaisesRegex(ValueError, 'HM_PLAN_CHANGED'):
            self.broker.cancel_unsent(job['id'], '0' * 64)
        for state in ('CLAIMED', 'SUBMIT_INTENT', 'SEND_UNKNOWN'):
            if state != 'CLAIMED':
                self.event(job, state)
            result = self.broker.cancel_unsent(job['id'], job['projection_digest'])
            self.assertFalse(result['cancelled'])
            self.assertEqual(result['reason'], 'HM_SEND_ALREADY_ADMITTED')
            self.assertEqual(result['exchange']['state'], state)
        self.assertEqual(self.broker.get(job['id'])['send_count'], 1)

    def test_cancel_does_not_apply_to_local_provider(self):
        job = self.plan(route='LOCAL')
        result = self.broker.cancel_unsent(job['id'], job['projection_digest'])
        self.assertFalse(result['cancelled'])
        self.assertEqual(result['exchange']['state'], 'PLANNED')

    def test_cancel_and_claim_race_has_one_truthful_winner(self):
        for index in range(8):
            job = self.queued('cancel-race-' + str(index))
            with ThreadPoolExecutor(max_workers=2) as pool:
                cancelling = pool.submit(self.broker.cancel_unsent, job['id'], job['projection_digest'])
                claiming = pool.submit(self.broker.claim, self.broker.instance)
                result, claimed = cancelling.result(), claiming.result()
            if result['cancelled']:
                self.assertIsNone(claimed)
                self.assertEqual(self.broker.get(job['id'])['state'], 'CANCELLED')
            else:
                self.assertEqual(claimed['id'], job['id'])
                self.assertEqual(self.broker.get(job['id'])['state'], 'CLAIMED')
                self.event(claimed, 'FAILED')
                self.broker.cancel_unsent(job['id'], job['projection_digest'])


if __name__ == '__main__':
    unittest.main()
