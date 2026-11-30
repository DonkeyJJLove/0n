from copy import deepcopy
import json
import time
import unittest

from lion_studio.canonical_delivery import delivered_response
from lion_studio.development_review import REVIEWED_PHASES, review_prompt
from lion_studio.branch_development import BranchDevelopment
import test_development_worker_r16_6 as worker_fixture
import test_branch_canonical_r16_1 as branch_fixture


class DiagnosticsConnectionTests(unittest.TestCase):
    def test_diagnostics_connection_closes_on_success_and_failure(self):
        import sqlite3
        import tempfile
        from lion_studio.diagnostics import FlightRecorder
        with tempfile.TemporaryDirectory() as directory:
            log = FlightRecorder(directory)
            with log.connect() as db:
                db.execute("INSERT INTO settings VALUES ('qualification','pass')")
            with self.assertRaises(sqlite3.ProgrammingError): db.execute('SELECT 1')
            with self.assertRaisesRegex(RuntimeError, 'rollback'):
                with log.connect() as failed:
                    failed.execute("UPDATE settings SET value='fail' WHERE key='qualification'")
                    raise RuntimeError('rollback')
            with self.assertRaises(sqlite3.ProgrammingError): failed.execute('SELECT 1')
            with log.connect() as observed:
                self.assertEqual(observed.execute("SELECT value FROM settings WHERE key='qualification'").fetchone()[0], 'pass')


class BackgroundPublicationTests(unittest.TestCase):
    def broker(self):
        import threading
        from lion_studio.canonical_saas import CanonicalSaaSBroker, ADAPTER
        broker = object.__new__(CanonicalSaaSBroker)
        broker._jobs_lock = threading.RLock(); broker._read_locks = {}
        broker._raw = lambda _: {'route': 'SAAS', 'canonical_adapter': ADAPTER, 'state': 'DELIVERED'}
        self.published = []; broker._notify = self.published.append
        return broker

    def test_background_publishes_delivery_already_observed_by_foreground(self):
        broker = self.broker()
        broker._refresh('exact-request', notify=False)
        self.assertEqual(self.published, [])
        broker._refresh('exact-request', notify=True)
        self.assertEqual(self.published, ['exact-request'])

    def test_background_waits_for_foreground_instead_of_stopping_on_stale_flags(self):
        import threading
        broker = self.broker(); lock = threading.Lock(); lock.acquire()
        broker._read_locks['exact-request'] = lock
        finished = threading.Event()
        thread = threading.Thread(target=lambda: (broker._refresh('exact-request', notify=True), finished.set()))
        thread.start()
        try: self.assertFalse(finished.wait(.05))
        finally: lock.release(); thread.join(2)
        self.assertTrue(finished.is_set())
        self.assertEqual(self.published, ['exact-request'])


class NativeDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.request = {'message_id': 'msg-user-one', 'lane_id': 'lane-one',
                        'correlation_id': 'corr-one', 'binding_epoch': 1}
        # Native envelope: no event.provider or event.request_message_id.
        self.event = {'state': 'DELIVERED', 'conversation_id': 'conv-one', 'binding_epoch': 1,
            'message_id': 'msg-user-one', 'lane_id': 'lane-one', 'correlation_id': 'corr-one',
            'response_message_id': 'msg-assistant-one', 'event_id': 'evt-one', 'sequence': 2,
            'response_message': {'message_id': 'msg-assistant-one', 'role': 'ASSISTANT', 'content': '{"answer":1}',
                'metadata': {'request_leg': 'SAAS', 'request_message_id': 'msg-user-one', 'request_route': 'SAAS'}}}

    def test_native_windows_shape_is_accepted_and_old_filter_is_reproduced(self):
        self.assertIsNone(self.event.get('provider'))
        self.assertIsNone(self.event.get('request_message_id'))
        self.assertIsNotNone(delivered_response(self.event, self.request, 'conv-one'))

    def test_contradictory_aliases_are_not_inferred(self):
        for key, value in [('provider', 'LOCAL'), ('request_message_id', 'other')]:
            event = {**self.event, key: value}
            with self.assertRaisesRegex(ValueError, 'DELIVERY_CONTRACT_MISMATCH'):
                delivered_response(event, self.request, 'conv-one')

    def test_wrong_identity_or_other_leg_is_not_an_answer(self):
        for key, value in [('lane_id', 'other'), ('correlation_id', 'other'), ('binding_epoch', 2), ('conversation_id', 'other')]:
            self.assertIsNone(delivered_response({**self.event, key: value}, self.request, 'conv-one'))
        event = deepcopy(self.event); event['response_message']['metadata']['request_leg'] = 'LOCAL'
        self.assertIsNone(delivered_response(event, self.request, 'conv-one'))

    def test_response_metadata_cannot_point_at_another_request(self):
        event = deepcopy(self.event); event['response_message']['metadata']['request_message_id'] = 'other'
        with self.assertRaisesRegex(ValueError, 'DELIVERY_CONTRACT_MISMATCH'):
            delivered_response(event, self.request, 'conv-one')


class ReviewedFlowTests(unittest.TestCase):
    setUp = worker_fixture.WorkerMissionTests.setUp
    ready = worker_fixture.WorkerMissionTests.ready
    start = worker_fixture.WorkerMissionTests.start
    terminal = worker_fixture.WorkerMissionTests.terminal
    wait_for = worker_fixture.WorkerMissionTests.wait_for
    proposal = worker_fixture.WorkerMissionTests.proposal
    invoke = worker_fixture.WorkerMissionTests.invoke

    def pending_review(self):
        run, _ = self.ready()
        self.factory = self.owner.review_factory
        self.owner.review_factory = lambda *_: None
        self.start(run)
        # Source plans and registry mirrors perform real filesystem/SQLite I/O.
        # Windows Defender and shared-host load may exceed the old 3s fixture
        # polling allowance; this is still bounded below the 10s watch budget.
        deadline = time.monotonic() + 9
        while len(self.owner.chats) != 2 and time.monotonic() < deadline:
            observed = self.service.get(run['id'])['run']
            self.assertNotIn(observed['state'], {'WORKER_FAILED', 'OUTCOME_UNKNOWN', 'REJECTED'}, observed.get('reason'))
            time.sleep(.02)
        self.assertEqual(len(self.owner.chats), 2, self.service.get(run['id'])['run'].get('reason'))
        return self.service.get(run['id'])['run']

    def test_worker_output_waits_for_saas_review_and_never_writes_early(self):
        run = self.pending_review()
        self.assertEqual(run['state'], 'REVIEW_PENDING')
        self.assertEqual((self.root/'core.py').read_bytes(), self.original)
        self.assertEqual(len(self.local_calls), 1)
        self.assertEqual(run['review_package']['checks']['behavioral_tests'], 'NOT_RUN')
        self.assertEqual([p.phase_id for p in REVIEWED_PHASES],
            ['LOCAL_WORKER', 'VERIFY_CHANGES', 'SAAS_REVIEW', 'APPLY_CHANGES', 'RECONCILE_CHANGES'])
        self.assertEqual(self.owner.count('runtime.conversations.create'), 1)
        self.owner.review_factory = self.factory
        result = self.terminal(run['id'])
        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        self.assertEqual(result['saas_review']['verdict'], 'APPROVE')
        self.assertEqual(len(self.local_calls), 1)

    def test_review_rejection_and_missing_evidence_leave_sources_unchanged(self):
        run = self.pending_review()
        self.owner.review_factory = lambda data, pin: {**self.factory(data, pin),
            'verdict': 'NEEDS_EVIDENCE', 'unverified': ['Warunek działania nie został sprawdzony.']}
        result = self.terminal(run['id'])
        self.assertEqual(result['state'], 'REJECTED', result.get('reason'))
        self.assertIn('NEEDS_EVIDENCE', result['reason'])
        self.assertEqual((self.root/'core.py').read_bytes(), self.original)
        self.start(run); self.service.observe(run['id'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 2)
        self.assertEqual(len(self.local_calls), 1)

    def test_review_digest_substitution_is_rejected(self):
        run = self.pending_review()
        self.owner.review_factory = lambda data, pin: {**self.factory(data, pin), 'review_digest': 'f'*64}
        result = self.terminal(run['id'])
        self.assertEqual(result['state'], 'REJECTED')
        self.assertIn('REVIEW_BINDING_MISMATCH', result['reason'])
        self.assertEqual((self.root/'core.py').read_bytes(), self.original)

    def test_negative_code_review_has_no_source_effect(self):
        run = self.pending_review()
        self.owner.review_factory = lambda data, pin: {**self.factory(data, pin),
            'verdict': 'REJECT', 'findings': ['Zmiana nie realizuje polecenia.']}
        result = self.terminal(run['id'])
        self.assertEqual(result['state'], 'REJECTED')
        self.assertEqual((self.root/'core.py').read_bytes(), self.original)

    def test_approval_with_unresolved_evidence_is_not_accepted(self):
        run = self.pending_review()
        self.owner.review_factory = lambda data, pin: {**self.factory(data, pin), 'unverified': ['Istotny brak dowodu.']}
        result = self.terminal(run['id'])
        self.assertEqual(result['state'], 'REJECTED')
        self.assertIn('UNRESOLVED_FINDINGS', result['reason'])
        self.assertEqual((self.root/'core.py').read_bytes(), self.original)

    def test_user_edit_during_review_cannot_be_overwritten(self):
        run = self.pending_review()
        (self.root/'core.py').write_text('# user edit\n' + self.original.decode())
        self.owner.review_factory = self.factory
        result = self.terminal(run['id'])
        self.assertEqual(result['state'], 'REJECTED')
        self.assertEqual((self.root/'core.py').read_text(), '# user edit\n' + self.original.decode())

    def test_cancelled_review_never_accepts_a_late_approval(self):
        run = self.pending_review()
        # Hold the owner lock while acquiring the CAS token. Background status
        # observations are allowed to advance a revision, not to invalidate the
        # cancellation assertion by racing this test's old UI snapshot.
        with self.service.lock:
            run = self.service.get(run['id'])['run']
            cancelled = self.service.cancel({'id': run['id'], 'expected_revision': run['revision']})['run']
        self.assertEqual(cancelled['state'], 'CANCELLED')
        self.owner.review_factory = self.factory
        self.assertEqual(self.service.observe(run['id'])['run']['state'], 'CANCELLED')
        self.assertEqual((self.root/'core.py').read_bytes(), self.original)

    def test_restart_pending_review_reads_same_request_without_reexecuting_worker(self):
        run = self.pending_review()
        other = BranchDevelopment(self.workspace, self.model, self.devices, self.registry,
            source_root=self.root, invoke=self.service.invoke)
        self.service = other
        self.owner.review_factory = self.factory
        result = self.terminal(run['id'])
        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        self.assertEqual(len(self.local_calls), 1)
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 2)

    def test_review_context_is_never_silently_truncated(self):
        with self.assertRaisesRegex(ValueError, 'REVIEW_CONTEXT_BUDGET'):
            review_prompt({'digest': 'a'*64, 'data': {'code': 'x'*7000}})


class HistoricalReadbackTests(unittest.TestCase):
    setUp = branch_fixture.BranchCanonicalR161Tests.setUp
    prepare = branch_fixture.BranchCanonicalR161Tests.prepare
    start = branch_fixture.BranchCanonicalR161Tests.start
    wait_for = branch_fixture.BranchCanonicalR161Tests.wait_for
    proposal = branch_fixture.BranchCanonicalR161Tests.proposal
    invoke = branch_fixture.BranchCanonicalR161Tests.invoke

    def bound(self):
        from review_fixture_r16_6_5 import ReviewOwner
        self.owner = ReviewOwner(); self.hub.invoke = self.owner
        run = self.prepare(); self.start(run)
        self.wait_for(lambda: self.owner.count('runtime.conversations.dispatch') == 1)
        self.broker.close()
        return self.service.get(run['id'])['run']

    def test_legacy_cursor_that_skipped_delivery_is_recovered_without_send(self):
        run = self.bound()
        self.hub._update(run['transport']['canonical_hub_request_id'], 'saas', event_cursor=2, delivery_contract_revision=None)
        self.owner.answer = json.dumps(self.proposal(run))
        result = self.service.observe(run['id'])['run']
        self.assertEqual(result['state'], 'PLAN_READY', result.get('reason'))
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 1)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'), 1)
        reads = [args['after'] for op, args in self.owner.calls if op == 'runtime.conversations.events']
        self.assertEqual(reads[-1], 0)

    def test_expired_mission_exposes_answer_without_reactivating_program(self):
        from unittest.mock import patch
        run = self.bound()
        with patch('lion_studio.branch_development.time.time', return_value=run['deadline_unix']+1):
            expired = self.service.observe(run['id'])['run']
        self.assertEqual(expired['state'], 'TIMED_OUT')
        self.owner.answer = json.dumps(self.proposal(run))
        result = self.service.observe(run['id'])['run']
        self.assertEqual(result['state'], 'TIMED_OUT')
        self.assertEqual(result['digest'], run['digest'])
        self.assertEqual(result['deadline_unix'], run['deadline_unix'])
        self.assertIsNone(result['result'])
        self.assertFalse(result['response_observation']['accepted_for_execution'])
        self.assertEqual(json.loads(result['response_observation']['response']), self.proposal(run))
        self.assertEqual((self.root/'core.py').read_bytes(), self.original)
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 1)
