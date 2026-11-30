from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lion_studio.functional_changes import FunctionalChanges
from lion_studio.operational_spaces import OperationalSpaces
from lion_studio.source_workspace import SourceConflict
from lion_studio.store import ConflictError


class FunctionalChangesTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name) / 'source'
        self.root.mkdir()
        self.workspace = Path(self.temp.name) / 'workspace'
        self.before = {'core.py': b'\xef\xbb\xbfvalue = 1\r\n', 'guide.md': '# Cel\nŁobuz\n'.encode()}
        for path, data in self.before.items():
            (self.root / path).write_bytes(data)
        self.spaces = OperationalSpaces(self.workspace, self.root)
        indexed = self.spaces.index_sources(list(self.before))['items']
        self.members = {item['sources'][0]['path']: item['id'] for item in indexed}
        function = self.spaces.save({'kind': 'FUNCTIONALITY', 'name': 'Zmiana kodu i opisu'})['definition']
        scope = self.spaces.save({'kind': 'SCOPE', 'name': 'Implementacja', 'functionality_id': function['id'],
                                 'seeds': list(self.members.values())})['definition']
        self.snapshot = self.spaces.capture(scope['id'])['snapshot']
        self.changes = FunctionalChanges(self.workspace, self.root)

    def tearDown(self):
        self.temp.cleanup()

    def plan(self):
        return self.changes.plan(self.snapshot['id'], [
            {'artifact_id': self.members['core.py'], 'content': '\ufeffvalue = 2\r\n'},
            {'artifact_id': self.members['guide.md'], 'content': '# Cel\nNowy opis\n'}])['bundle']

    def test_policy_preflights_forward_and_restore_and_resumes_after_pause(self):
        owner = self.changes.source
        policy = owner.meta_sbom

        def control(action, digest=None):
            return policy.control(action, digest, expected_generation=policy.status()['generation'])

        def execute(bundle):
            return self.changes.execute(bundle['id'], bundle['revision'])['bundle']

        def restore(bundle):
            return self.changes.restore(bundle['id'], bundle['revision'])['bundle']

        control('enroll')
        bundle = self.plan()
        original_plans = [s['plan_id'] for s in bundle['steps']]
        waiting = execute(bundle)
        decisions = waiting['meta_sbom_wait']['plans']
        control('approve', decisions[0]['digest'])
        waiting = execute(waiting)
        self.assertEqual(waiting['status'], 'PLANNED')
        for name, data in self.before.items():
            self.assertEqual((self.root / name).read_bytes(), data)
        self.assertEqual(owner.receipts()['total'], 0)
        control('approve', decisions[1]['digest'])
        real_execute = owner.execute
        def intervene(plan_id, plan_digest):
            if plan_id == original_plans[1]:
                control('pause')
            return real_execute(plan_id, plan_digest)
        with patch.object(owner, 'execute', side_effect=intervene):
            partial = execute(waiting)
        self.assertEqual(partial['status'], 'PARTIAL')
        self.assertEqual([r['plan_id'] for r in partial['receipts']], original_plans[:1])
        self.assertEqual(partial['meta_sbom_wait']['plans'][0]['reason'], 'META_SBOM_PAUSED')
        control('resume')
        control('approve', decisions[1]['digest'])
        applied = execute(partial)
        self.assertEqual(applied['status'], 'APPLIED')
        self.assertEqual([r['plan_id'] for r in applied['receipts']], original_plans)
        waiting = restore(applied)
        reverse = waiting['meta_sbom_wait']['plans']
        control('approve', reverse[0]['digest'])
        waiting = restore(waiting)
        self.assertEqual(owner.receipts()['total'], 2)
        control('approve', reverse[1]['digest'])
        self.assertEqual(restore(waiting)['status'], 'RESTORED')
        for name, data in self.before.items():
            self.assertEqual((self.root / name).read_bytes(), data)

    def test_plan_apply_receipts_and_exact_restore(self):
        bundle = self.plan()
        self.assertEqual(bundle['status'], 'PLANNED')
        self.assertEqual((self.root / 'core.py').read_bytes(), self.before['core.py'])
        done = self.changes.execute(bundle['id'], bundle['revision'])['bundle']
        self.assertEqual(done['status'], 'APPLIED')
        self.assertEqual(len(done['receipts']), 2)
        self.assertTrue(all(item['readback']['verified'] for item in done['receipts']))
        self.assertEqual((self.root / 'core.py').read_bytes(), b'\xef\xbb\xbfvalue = 2\r\n')
        again = self.changes.execute(done['id'], done['revision'])
        self.assertTrue(again['idempotent'])
        self.assertEqual(self.changes.source.receipts()['total'], 2)
        restored = self.changes.restore(done['id'], done['revision'])['bundle']
        self.assertEqual(restored['status'], 'RESTORED')
        for name, data in self.before.items():
            self.assertEqual((self.root / name).read_bytes(), data)

    def test_stale_second_file_stops_before_first_effect(self):
        bundle = self.plan()
        (self.root / 'guide.md').write_text('foreign', encoding='utf-8')
        with self.assertRaises(SourceConflict):
            self.changes.execute(bundle['id'], bundle['revision'])
        self.assertEqual((self.root / 'core.py').read_bytes(), self.before['core.py'])
        self.assertEqual(self.changes.source.receipts()['total'], 0)

    def test_partial_failure_reconcile_resume_does_not_repeat_first_effect(self):
        bundle = self.plan()
        real = self.changes.source.execute
        calls = []
        def fail_second(plan_id, pin):
            calls.append(plan_id)
            if len(calls) == 2:
                raise SourceConflict('injected second step failure')
            return real(plan_id, pin)
        with patch.object(self.changes.source, 'execute', side_effect=fail_second):
            interrupted = self.changes.execute(bundle['id'], bundle['revision'])['bundle']
        self.assertEqual(interrupted['status'], 'INTERRUPTED')
        self.assertEqual(len(interrupted['receipts']), 1)
        reconciled = self.changes.reconcile(interrupted['id'], interrupted['revision'])['bundle']
        self.assertEqual(reconciled['status'], 'PARTIAL')
        done = self.changes.execute(reconciled['id'], reconciled['revision'])['bundle']
        self.assertEqual(done['status'], 'APPLIED')
        self.assertEqual(self.changes.source.receipts()['total'], 2)

    def test_receipt_lost_after_effect_reconciles_owner_journal(self):
        bundle = self.plan()
        real = self.changes.source.execute
        def lose_ack(plan_id, pin):
            real(plan_id, pin)
            raise OSError('receipt was committed before caller lost its response')
        with patch.object(self.changes.source, 'execute', side_effect=lose_ack):
            result = self.changes.execute(bundle['id'], bundle['revision'])
        self.assertEqual(result['runtime_effect'], 'UNKNOWN_RECONCILE_REQUIRED')
        interrupted = result['bundle']
        self.assertEqual(interrupted['receipts'], [])
        reconciled = self.changes.reconcile(interrupted['id'], interrupted['revision'])['bundle']
        self.assertEqual(reconciled['status'], 'PARTIAL')
        done = self.changes.execute(reconciled['id'], reconciled['revision'])['bundle']
        self.assertEqual(done['status'], 'APPLIED')
        self.assertEqual(self.changes.source.receipts()['total'], 2)

    def test_foreign_postimage_blocks_whole_restore(self):
        bundle = self.plan()
        done = self.changes.execute(bundle['id'], bundle['revision'])['bundle']
        (self.root / 'core.py').write_text('foreign = 9\n', encoding='utf-8')
        with self.assertRaises(SourceConflict):
            self.changes.restore(done['id'], done['revision'])
        self.assertEqual((self.root / 'guide.md').read_text(), '# Cel\nNowy opis\n')
        self.assertEqual(self.changes.source.receipts()['total'], 2)

    def test_partial_restore_reconcile_and_resume_skip_completed_restore(self):
        bundle = self.plan()
        done = self.changes.execute(bundle['id'], bundle['revision'])['bundle']
        real, calls = self.changes.source.restore, []
        def fail_second(receipt_id, pin):
            calls.append(receipt_id)
            if len(calls) == 2:
                raise SourceConflict('injected restore failure')
            return real(receipt_id, pin)
        with patch.object(self.changes.source, 'restore', side_effect=fail_second):
            partial = self.changes.restore(done['id'], done['revision'])['bundle']
        self.assertEqual(partial['status'], 'RESTORE_PARTIAL')
        self.assertEqual(len(partial['restore_receipts']), 1)
        reviewed = self.changes.reconcile(partial['id'], partial['revision'])['bundle']
        self.assertEqual(reviewed['status'], 'RESTORE_PARTIAL')
        restored = self.changes.restore(reviewed['id'], reviewed['revision'])['bundle']
        self.assertEqual(restored['status'], 'RESTORED')
        self.assertEqual(self.changes.source.receipts()['total'], 4)
        for name, data in self.before.items():
            self.assertEqual((self.root / name).read_bytes(), data)

    def test_duplicate_target_and_wrong_revision_rejected(self):
        bundle = self.plan()
        with self.assertRaises(ConflictError):
            self.changes.execute(bundle['id'], bundle['revision'] - 1)
        change = {'artifact_id': self.members['core.py'], 'content': 'value = 2\n'}
        with self.assertRaises(ValueError):
            self.changes.plan(self.snapshot['id'], [change, change])

    def test_snapshot_stale_cannot_prepare_new_change(self):
        (self.root / 'guide.md').write_text('foreign', encoding='utf-8')
        with self.assertRaises(SourceConflict):
            self.plan()


if __name__ == '__main__':
    unittest.main()
