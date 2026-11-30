"""Committed source receipts stay authoritative while compatibility is advisory."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lion_studio.compatibility_tasks import CompatibilityTasks
from lion_studio.functional_changes import FunctionalChanges
from lion_studio.operational_spaces import OperationalSpaces
from lion_studio.routing_broker import RoutingBroker


class CompatibilityIntegrationR15Tests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'source'; self.root.mkdir()
        self.workspace = Path(self.temp.name) / 'workspace'
        self.path = self.root / 'main.py'; self.path.write_bytes(b'value = 1\n')
        self.spaces = OperationalSpaces(self.workspace, self.root)
        self.member = self.spaces.index_sources(['main.py'])['items'][0]
        function = self.spaces.save({'kind': 'FUNCTIONALITY', 'name': 'Value'})['definition']
        self.scope = self.spaces.save({'kind': 'SCOPE', 'name': 'Implementation', 'functionality_id': function['id'],
                    'seeds': [self.member['id']]})['definition']
        self.baseline = self.spaces.capture(self.scope['id'], snapshot_role='BASELINE')['snapshot']
        self.tasks = CompatibilityTasks(self.workspace, self.root)
        self.tasks.save_rule({'name': 'Review value after change', 'paths': ['main.py'], 'events': ['SOURCE_CHANGED'],
            'tasks': [{'key': 'review', 'title': 'Review value contract', 'kind': 'REVIEW'}]})
        self.routing = RoutingBroker(self.workspace); self.routing.source_root = self.root
        self.changes = FunctionalChanges(self.workspace, self.root)

    def owner_plan(self):
        before = self.routing._source('read', {'path': 'main.py'})
        return self.routing._source('plan', {'kind': 'replace_text', 'path': 'main.py', 'expected_sha256': before['sha256'], 'content': 'value = 2\n'})

    def bundle(self):
        return self.changes.dispatch('changes.plan', {'snapshot_id': self.baseline['id'],
            'changes': [{'artifact_id': self.member['id'], 'content': 'value = 2\n'}]})['bundle']

    def test_routing_source_execute_and_restore_emit_tasks_with_exact_owner_receipts(self):
        plan = self.owner_plan()
        applied = self.routing._source('execute', {'plan_id': plan['plan_id'], 'plan_digest': plan['plan_digest']})
        self.assertEqual('APPLIED', applied['status']); self.assertEqual(b'value = 2\n', self.path.read_bytes())
        self.assertEqual('RECORDED', applied['compatibility']['status']); self.assertEqual(1, len(applied['compatibility']['items']))
        original = self.routing._source_owner.receipts()['items'][0]
        self.assertEqual(original, {key: value for key, value in applied.items() if key != 'compatibility'})
        # Explicitly adopt the applied bytes as the next baseline. Restoring the
        # old bytes must now create a new requirement, rather than bypass hooks.
        newer = self.spaces.capture(self.scope['id'], snapshot_role='BASELINE')['snapshot']
        restored = self.routing._source('restore', {'receipt_id': applied['receipt_id'], 'receipt_digest': applied['receipt_digest']})
        self.assertEqual('RESTORED', restored['status']); self.assertEqual(b'value = 1\n', self.path.read_bytes())
        self.assertEqual('RECORDED', restored['compatibility']['status']); self.assertEqual(1, len(restored['compatibility']['items']))
        self.assertEqual(newer['id'], restored['compatibility']['evaluations'][0]['snapshot_id'])
        self.assertNotEqual(applied['compatibility']['items'][0]['id'], restored['compatibility']['items'][0]['id'])
        self.assertEqual(2, self.routing._source_owner.receipts()['total'])

    def test_observer_failure_after_source_commit_preserves_applied_and_does_not_repeat_effect(self):
        plan = self.owner_plan()
        with patch.object(CompatibilityTasks, 'observe', side_effect=OSError('injected advisory outage')):
            result = self.routing._source('execute', {'plan_id': plan['plan_id'], 'plan_digest': plan['plan_digest']})
        self.assertEqual('APPLIED', result['status']); self.assertTrue(result['readback']['verified'])
        self.assertEqual(b'value = 2\n', self.path.read_bytes()); self.assertEqual('NEEDS_RETRY', result['compatibility']['status'])
        self.assertEqual('compatibility.observe', result['compatibility']['retry_operation'])
        receipt = self.routing._source_owner.receipts()['items'][0]
        self.assertEqual(receipt, {key: value for key, value in result.items() if key != 'compatibility'})
        again = self.routing._source('execute', {'plan_id': plan['plan_id'], 'plan_digest': plan['plan_digest']})
        self.assertTrue(again['idempotent']); self.assertEqual(result['receipt_id'], again['receipt_id'])
        self.assertEqual(1, self.routing._source_owner.receipts()['total'])
        self.assertEqual('RECORDED', again['compatibility']['status']); self.assertEqual(1, len(again['compatibility']['items']))

    def test_functional_execute_restore_and_reconcile_attach_advisory_without_new_effect_owner(self):
        bundle = self.bundle()
        applied = self.changes.dispatch('changes.execute', {'id': bundle['id'], 'expected_revision': bundle['revision']})
        self.assertEqual('APPLIED', applied['bundle']['status']); self.assertEqual('SOURCE_CHANGED', applied['runtime_effect'])
        self.assertEqual(1, len(applied['compatibility']['items']))
        reconciled = self.changes.dispatch('changes.reconcile', {'id': bundle['id'], 'expected_revision': applied['bundle']['revision']})
        self.assertEqual('APPLIED', reconciled['bundle']['status']); self.assertEqual('RECORDED', reconciled['compatibility']['status'])
        self.assertEqual(applied['compatibility']['items'][0]['id'], reconciled['compatibility']['items'][0]['id'])
        self.assertEqual(1, self.changes.source.receipts()['total'])
        restored = self.changes.dispatch('changes.restore', {'id': bundle['id'], 'expected_revision': reconciled['bundle']['revision']})
        self.assertEqual('RESTORED', restored['bundle']['status']); self.assertEqual('RECORDED', restored['compatibility']['status'])
        self.assertEqual(1, restored['compatibility']['summary']['evaluated_scopes'])
        self.assertEqual(b'value = 1\n', self.path.read_bytes()); self.assertEqual(2, self.changes.source.receipts()['total'])

    def test_functional_observer_failure_never_relabels_committed_bundle_or_receipts(self):
        bundle = self.bundle()
        with patch.object(CompatibilityTasks, 'observe', side_effect=RuntimeError('advisory failed after commit')):
            applied = self.changes.dispatch('changes.execute', {'id': bundle['id'], 'expected_revision': bundle['revision']})
        self.assertEqual('APPLIED', applied['bundle']['status']); self.assertEqual('SOURCE_CHANGED', applied['runtime_effect'])
        self.assertEqual('NEEDS_RETRY', applied['compatibility']['status']); self.assertEqual(1, len(applied['bundle']['receipts']))
        persisted = self.changes.get(bundle['id'])['bundle']
        self.assertEqual(applied['bundle'], persisted)
        repeated = self.changes.dispatch('changes.execute', {'id': bundle['id'], 'expected_revision': persisted['revision']})
        self.assertTrue(repeated['idempotent']); self.assertEqual(1, self.changes.source.receipts()['total'])
        self.assertEqual('RECORDED', repeated['compatibility']['status'])

    def test_lost_source_ack_reconciles_receipt_then_reuses_existing_compatibility_tasks(self):
        bundle = self.bundle(); real_execute = self.changes.source.execute
        def lose_ack(plan_id, plan_digest):
            real_execute(plan_id, plan_digest)
            raise OSError('caller lost committed source receipt')
        with patch.object(self.changes.source, 'execute', side_effect=lose_ack):
            interrupted = self.changes.dispatch('changes.execute', {'id': bundle['id'], 'expected_revision': bundle['revision']})
        self.assertEqual('INTERRUPTED', interrupted['bundle']['status'])
        self.assertEqual('UNKNOWN_RECONCILE_REQUIRED', interrupted['runtime_effect'])
        self.assertEqual('RECORDED', interrupted['compatibility']['status'])
        self.assertEqual(1, len(interrupted['compatibility']['items']))
        reconciled = self.changes.dispatch('changes.reconcile', {'id': bundle['id'], 'expected_revision': interrupted['bundle']['revision']})
        self.assertEqual('APPLIED', reconciled['bundle']['status']); self.assertEqual(1, self.changes.source.receipts()['total'])
        self.assertEqual(interrupted['compatibility']['items'][0]['id'], reconciled['compatibility']['items'][0]['id'])

    def test_explicit_baseline_survives_later_checkpoint_and_target_capture(self):
        self.path.write_bytes(b'value = 2\n')
        checkpoint = self.spaces.capture(self.scope['id'], snapshot_role='CHECKPOINT')['snapshot']
        target = self.spaces.capture(self.scope['id'], snapshot_role='TARGET', intent='TARGET')['snapshot']
        observed = self.tasks.observe(['main.py'])
        self.assertEqual(1, len(observed['items']))
        self.assertEqual(self.baseline['id'], observed['evaluations'][0]['snapshot_id'])
        self.assertNotIn(observed['evaluations'][0]['snapshot_id'], {checkpoint['id'], target['id']})
        self.assertEqual('LATEST_EXPLICIT_AS_IS_BASELINE_ELSE_LATEST_AS_IS_CHECKPOINT', observed['summary']['baseline_policy'])


if __name__ == '__main__':
    unittest.main()
