"""Crash and known-refusal counterexamples over real local mission journals.

The LOCAL and SaaS answers are fixed fixtures. These tests never call a model,
native bridge, network service, or the operator's source tree.
"""
from copy import deepcopy
import json
import time
import unittest
from unittest.mock import patch

import test_fleet_r16_7 as fleet_fixture
from fleet_fixture_r16_7 import start_execution
from lion_studio.branch_development import BranchDevelopment


class SimulatedProcessLoss(BaseException):
    """A process loss cannot be caught as a returned provider exception."""


class FleetTransitionTests(unittest.TestCase):
    setUp = fleet_fixture.FleetTests.setUp
    ready = fleet_fixture.FleetTests.ready
    invoke = fleet_fixture.FleetTests.invoke
    wait_for = fleet_fixture.FleetTests.wait_for

    def configure(self, *, large_candidate=False):
        prepared = self.ready(budget={'max_input_bytes': 20000} if large_candidate else {})
        original = self.service.invoke

        def local(operation, arguments):
            value = original(operation, arguments)
            # The real runtime now owns an exact invocation identity. This
            # deterministic fixture mirrors that receipt without calling it.
            if arguments.get('_local_invocation_id') and isinstance(value, dict):
                value['local_invocation'] = {
                    'invocation_id': arguments['_local_invocation_id'],
                    'invocation_context_digest': arguments['_local_invocation_context_digest'],
                    'runtime_binding_digest': 'a' * 64,
                }
            if large_candidate and arguments.get('instruction_profile') == 'SOURCE_WORKER_V2':
                proposal = json.loads(value['answer'])
                edit = proposal['changes'][0]
                edit['new_text'] = '# test\n#' + 'x' * 25000 + '\n' + edit['old_text']
                value['answer'] = json.dumps(proposal)
            return value

        self.service.invoke = local
        self.services = [self.service]
        self.addCleanup(self.finish_jobs)
        return prepared

    def finish_jobs(self):
        deadline = time.monotonic() + 5
        while any(s.fleet.jobs or s.fleet.outline_jobs for s in self.services) and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertFalse(any(s.fleet.jobs or s.fleet.outline_jobs for s in self.services))

    def until(self, identifier, states):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            observed = self.service.observe(identifier)['run']
            if observed['state'] in states:
                return observed
            time.sleep(.01)
        self.fail(str(observed.get('reason')) + ' ' + observed['state'])

    def test_ack_checkpoint_crash_recovers_next_exact_call_without_reconsuming_ack(self):
        prepared = self.configure()
        self.broker.on_readback = None
        submitted = start_execution(self.service, prepared)
        self.assertEqual(submitted['state'], 'SUBMITTED', submitted.get('reason'))
        active_id = submitted['sequence']['active']['request_id']
        self.wait_for(lambda: self.broker.get(active_id)['state'] == 'DELIVERED')
        self.assertEqual(submitted['sequence']['calls'][0]['kind'], 'context')
        original_submit = self.service.fleet.submit_call

        def crash_after_checkpoint(run):
            raise SimulatedProcessLoss('ACK saved; next call was not admitted')

        self.service.fleet.submit_call = crash_after_checkpoint
        try:
            with self.assertRaises(SimulatedProcessLoss):
                self.service.observe(prepared['id'])
        finally:
            self.service.fleet.submit_call = original_submit
        saved = deepcopy(self.service._load(prepared['id'])['payload'])
        self.assertEqual(saved['sequence']['index'], 1)
        self.assertEqual(len(saved['sequence']['receipts']), 1)
        self.assertEqual(len(self.owner.chats), 1)

        # Restart the actual mission adapter, keeping only durable journals.
        self.service = BranchDevelopment(self.workspace, self.model, self.devices, self.registry,
            source_root=self.root, invoke=self.service.invoke,
            ensure_provider=lambda: {'state': 'CANONICAL_NODE_READY'})
        self.services.append(self.service)
        observed = self.until(prepared['id'], {
            'CHANGES_APPLIED', 'REJECTED', 'OUTCOME_UNKNOWN', 'WORKER_FAILED', 'BLOCKED'})
        self.assertEqual(observed['state'], 'CHANGES_APPLIED', observed.get('reason'))
        request_ids = [entry['client_request_id'] for entry in self.owner.chats]
        self.assertEqual(len(request_ids), len(set(request_ids)), 'an admitted call was replayed')
        self.assertEqual(len(self.local_calls), 1)
        self.assertEqual((self.root / 'core.py').read_text(), '# test\n' + self.original.decode())

    def test_review_input_budget_refusal_is_known_and_stops_before_review_send(self):
        prepared = self.configure(large_candidate=True)
        start_execution(self.service, prepared)
        stopped = self.until(prepared['id'], {
            'DEFERRED', 'NEEDS_CAPABILITY', 'REJECTED', 'WORKER_FAILED', 'OUTCOME_UNKNOWN', 'CHANGES_APPLIED'})
        self.assertEqual(stopped.get('reason'), 'FLEET_STAGE_INPUT_BUDGET_EXCEEDED')
        self.assertNotEqual(stopped['state'], 'OUTCOME_UNKNOWN',
            'a deterministic refusal before admission is not an uncertain provider/source effect')
        self.assertIn(stopped['state'], {'DEFERRED', 'NEEDS_CAPABILITY', 'REJECTED', 'WORKER_FAILED'})
        self.assertEqual(stopped['change_bundle']['status'], 'PLANNED')
        self.assertFalse(stopped.get('review_transport'))
        self.assertEqual(stopped['sequence']['kind'], 'plan')
        self.assertEqual((self.root / 'core.py').read_bytes(), self.original)
        self.assertEqual(len(self.local_calls), 1)
        count = len(self.owner.chats)
        for _ in range(2):
            self.service.observe(prepared['id'])
        self.assertEqual(len(self.owner.chats), count)
        self.assertEqual(len(self.local_calls), 1)

    def test_planned_next_call_crash_recovers_only_that_proven_unexecuted_request(self):
        prepared = self.configure()
        self.broker.on_readback = None
        submitted = start_execution(self.service, prepared)
        self.assertEqual(submitted['state'], 'SUBMITTED', submitted.get('reason'))
        active_id = submitted['sequence']['active']['request_id']
        self.wait_for(lambda: self.broker.get(active_id)['state'] == 'DELIVERED')
        original_execute = self.broker.execute

        def crash_before_execute(request_id, expected, *args, **kwargs):
            if request_id.endswith('-fleet-plan-1'):
                raise SimulatedProcessLoss('next exact plan saved; execution not admitted')
            return original_execute(request_id, expected, *args, **kwargs)

        self.broker.execute = crash_before_execute
        try:
            with self.assertRaises(SimulatedProcessLoss):
                self.service.observe(prepared['id'])
        finally:
            self.broker.execute = original_execute
        saved = deepcopy(self.service._load(prepared['id'])['payload'])
        self.assertEqual(saved['sequence']['index'], 1)
        self.assertEqual(saved['sequence']['active']['sequence_index'], 1)
        pending_id = saved['sequence']['active']['request_id']
        pending = self.broker._raw(pending_id)
        self.assertEqual(pending['state'], 'PLANNED')
        self.assertEqual(pending['send_count'], 0)
        self.assertEqual(len(self.owner.chats), 1)

        self.service = BranchDevelopment(self.workspace, self.model, self.devices, self.registry,
            source_root=self.root, invoke=self.service.invoke,
            ensure_provider=lambda: {'state': 'CANONICAL_NODE_READY'})
        self.services.append(self.service)
        # The next observation must progress the single admitted, proven
        # unexecuted request. It cannot wait for a response to a nonexistent send.
        self.service.observe(prepared['id'])
        self.wait_for(lambda: self.broker._raw(pending_id)['state'] != 'PLANNED')
        observed = self.until(prepared['id'], {
            'CHANGES_APPLIED', 'REJECTED', 'OUTCOME_UNKNOWN', 'WORKER_FAILED', 'BLOCKED'})
        self.assertEqual(observed['state'], 'CHANGES_APPLIED', observed.get('reason'))
        request_ids = [entry['client_request_id'] for entry in self.owner.chats]
        self.assertEqual(len(request_ids), len(set(request_ids)))
        self.assertEqual(len(self.local_calls), 1)

    def test_fleet_source_apply_ack_loss_reconciles_same_owner_receipts_without_replay(self):
        from lion_studio.functional_changes import FunctionalChanges
        prepared = self.configure()
        original_dispatch = FunctionalChanges.dispatch

        def lose_apply_ack(owner, operation, arguments):
            result = original_dispatch(owner, operation, arguments)
            if operation == 'changes.execute':
                raise OSError('controlled process gap after source owner committed')
            return result

        with patch.object(FunctionalChanges, 'dispatch', lose_apply_ack):
            start_execution(self.service, prepared)
            unknown = self.until(prepared['id'], {
                'OUTCOME_UNKNOWN', 'CHANGES_APPLIED', 'WORKER_FAILED', 'REJECTED'})
        self.assertEqual(unknown['state'], 'OUTCOME_UNKNOWN', unknown.get('reason'))
        self.wait_for(lambda: prepared['id'] not in self.service.fleet.jobs)
        expected = '# test\n' + self.original.decode()
        self.assertEqual((self.root / 'core.py').read_text(), expected)
        calls = len(self.owner.chats)
        recovered = self.service.reconcile_worker({
            'id': prepared['id'], 'expected_revision': unknown['revision']})['run']
        self.assertEqual(recovered['state'], 'CHANGES_APPLIED', recovered.get('reason'))
        self.assertEqual(recovered['source_effect'], 'SOURCE_CHANGED')
        self.assertEqual(recovered['goal_status'], 'NOT_VERIFIED')
        self.assertEqual(recovered['progress']['driver']['state'], 'COMPLETE')
        self.assertEqual(len(self.local_calls), 1)
        self.assertEqual(len(self.owner.chats), calls)
        self.assertEqual((self.root / 'core.py').read_text(), expected)

    def test_known_truncated_worker_output_is_a_measured_failure_without_source_or_replay(self):
        prepared = self.configure()
        original_invoke = self.service.invoke

        def truncated_worker(operation, arguments):
            value = original_invoke(operation, arguments)
            if arguments.get('instruction_profile') == 'SOURCE_WORKER_V2':
                value.update(status='TRUNCATED', finish_reason='length',
                    reason='RUNTIME_MODEL_OUTPUT_TRUNCATED', answer='{"changes":[PRIVATE-PARTIAL',
                    usage={'prompt_tokens': 2048, 'completion_tokens': 4096, 'total_tokens': 6144})
                value['runtime_model_receipt']['local_capacity'] = {
                    'input_tokens': 2048, 'context_tokens': 8192,
                    'requested_output_tokens': 4096, 'effective_output_tokens': 4096,
                    'reserve_tokens': 64,
                }
            return value

        self.service.invoke = truncated_worker
        start_execution(self.service, prepared)
        failed = self.until(prepared['id'], {'WORKER_FAILED', 'OUTCOME_UNKNOWN', 'REJECTED', 'CHANGES_APPLIED'})
        self.assertEqual(failed['state'], 'WORKER_FAILED', failed.get('reason'))
        prefix = 'DEVELOPMENT_LOCAL_TRUNCATED: '
        self.assertTrue(failed['reason'].startswith(prefix), failed['reason'])
        details = json.loads(failed['reason'][len(prefix):])
        self.assertEqual(details['provider_status'], 'TRUNCATED')
        self.assertEqual(details['provider_reason'], 'RUNTIME_MODEL_OUTPUT_TRUNCATED')
        self.assertEqual(details['finish_reason'], 'length')
        self.assertEqual(details['usage']['completion_tokens'], 4096)
        self.assertEqual(details['local_capacity']['effective_output_tokens'], 4096)
        self.assertNotIn('PRIVATE-PARTIAL', failed['reason'])
        self.assertFalse(failed.get('change_bundle'))
        self.assertFalse(failed.get('review_transport'))
        self.assertEqual((self.root / 'core.py').read_bytes(), self.original)
        calls = len(self.owner.chats)
        for _ in range(2):
            self.service.observe(prepared['id'])
            self.service.start({'id': prepared['id'], 'expected_digest': prepared['digest']})
        self.assertEqual(len(self.local_calls), 1)
        self.assertEqual(len(self.owner.chats), calls)

    def test_expired_planned_call_recovery_cannot_execute_after_the_original_deadline(self):
        prepared = self.configure()
        self.broker.on_readback = None
        submitted = start_execution(self.service, prepared)
        self.assertEqual(submitted['state'], 'SUBMITTED', submitted.get('reason'))
        self.wait_for(lambda: self.broker.get(submitted['sequence']['active']['request_id'])['state'] == 'DELIVERED')
        original_execute = self.broker.execute

        def crash_before_execute(request_id, expected, *args, **kwargs):
            raise SimulatedProcessLoss('next plan saved, but not executed')

        self.broker.execute = crash_before_execute
        try:
            with self.assertRaises(SimulatedProcessLoss):
                self.service.observe(prepared['id'])
        finally:
            self.broker.execute = original_execute
        with self.service.lock:
            row = self.service._load(prepared['id'])
            saved = deepcopy(row['payload'])
            deadline = time.time() - 1
            saved['deadline_unix'] = deadline
            saved['sequence']['deadline_unix'] = deadline
            saved['sequence']['active']['deadline_unix'] = deadline
            self.service._save(row, saved)
        planned_id = saved['sequence']['active']['request_id']
        self.assertEqual(self.broker._raw(planned_id)['state'], 'PLANNED')
        self.assertEqual(self.broker._raw(planned_id)['send_count'], 0)
        execute_calls = []
        with patch.object(self.broker, 'execute', side_effect=lambda *args: execute_calls.append(args)):
            expired = self.service.observe(prepared['id'])['run']
        self.assertEqual(expired['state'], 'TIMED_OUT', expired.get('reason'))
        self.assertEqual(expired['deadline_unix'], deadline)
        self.assertEqual(execute_calls, [])
        self.assertEqual(len(self.owner.chats), 1)
        self.assertEqual(len(self.local_calls), 0)
        self.assertEqual((self.root / 'core.py').read_bytes(), self.original)


if __name__ == '__main__':
    unittest.main()
