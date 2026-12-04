"""R1 acceptance tests for the source owner's META-SBOM decisions and receipts."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import multiprocessing
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from lion_studio.functional_changes import FunctionalChanges
from lion_studio.operational_spaces import OperationalSpaces
from lion_studio.source_workspace import SourceConflict, SourceWorkspace, source_writer_lock


def sha(data):
    return hashlib.sha256(data).hexdigest()


def execute_in_child(workspace, root, plan, start, results):
    try:
        owner = SourceWorkspace(workspace, root)
        start.wait(timeout=20)
        receipt = owner.execute(plan['plan_id'], plan['plan_digest'])
        results.put((receipt['receipt_id'], receipt.get('idempotent', False)))
    except Exception as error:
        results.put(('ERROR', repr(error)))


def exit_after_source_write(workspace, root, plan):
    owner = SourceWorkspace(workspace, root)
    transition = owner._transition

    def interrupt(*args):
        transition(*args)
        os._exit(37)

    owner._transition = interrupt
    owner.execute(plan['plan_id'], plan['plan_digest'])


class MetaSbomSourceTests(unittest.TestCase):
    original = b'value = 1\n'
    changed = b'value = 2\n'

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'source'
        self.root.mkdir()
        self.workspace = Path(tmp.name) / 'workspace'
        self.path = self.root / 'model.py'
        self.path.write_bytes(self.original)
        self.owner = SourceWorkspace(self.workspace, self.root)
        self.control('enroll')

    def control(self, action, digest=None, owner=None):
        owner = owner or self.owner
        generation = owner.meta_sbom.status()['generation']
        with source_writer_lock(owner.workspace, owner.root):
            return owner.meta_sbom.control(action, digest=digest, expected_generation=generation)

    def plan(self, name='model.py', content=changed):
        return self.owner.plan('replace_text', name, sha((self.root / name).read_bytes()),
                               content=content.decode('utf-8'))

    @staticmethod
    def execute(owner, plan):
        return owner.execute(plan['plan_id'], plan['plan_digest'])

    def fresh(self):
        return SourceWorkspace(self.workspace, self.root)

    def test_publication_requires_a_durable_origin_before_consuming_approval(self):
        plan = self.owner.plan('replace_text', 'model.py', sha(self.original),
                               content=self.changed.decode('utf-8'),
                               origin={'kind':'PROBLEM_PUBLICATION', 'run_id':'no-stored-mission'})
        digest = plan['meta_sbom']['digest']
        self.control('approve', digest)
        with self.assertRaisesRegex(SourceConflict, 'META_SBOM_ORIGIN_UNKNOWN'):
            self.execute(self.owner, plan)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(self.request(digest)['state'], 'APPROVED')
        self.assertEqual(self.owner.receipts()['total'], 0)

    def request(self, digest, owner=None):
        rows = (owner or self.owner).meta_sbom.status()['requests']
        return next(row for row in rows if row['digest'] == digest)

    def test_studio_markers_activate_persistently_while_sibling_root_is_unenrolled(self):
        studio = self.root.parent / 'studio-copy'
        marker = studio / 'src/lion_studio/server.py'
        marker.parent.mkdir(parents=True)
        marker.write_text('# fixture', encoding='utf-8')
        (studio / 'run_studio.py').write_text('# fixture', encoding='utf-8')
        model = studio / self.path.name
        model.write_bytes(self.original)
        owner = SourceWorkspace(self.workspace, studio)
        self.assertTrue(owner.meta_sbom.status()['protected'])
        marker.unlink()
        reopened = SourceWorkspace(self.workspace, studio)
        protected = reopened.plan('replace_text', model.name, sha(self.original), content=self.changed.decode())
        with self.assertRaises(SourceConflict):
            self.execute(reopened, protected)
        self.assertEqual(model.read_bytes(), self.original)
        separate = self.root.parent / 'ordinary-source'
        separate.mkdir()
        (separate / self.path.name).write_bytes(self.original)
        sibling = SourceWorkspace(self.workspace, separate)
        self.assertFalse(sibling.meta_sbom.status()['protected'])
        plan = sibling.plan('replace_text', self.path.name, sha(self.original), content=self.changed.decode())
        sibling.execute(plan['plan_id'], plan['plan_digest'])
        self.assertEqual((separate / self.path.name).read_bytes(), self.changed)
        self.assertEqual(model.read_bytes(), self.original)

    def test_stored_plan_approval_receipt_and_independent_readback(self):
        plan = self.plan()
        manifest_digest = plan['meta_sbom']['digest']
        self.assertTrue(plan['meta_sbom']['protected'])
        with self.assertRaises(SourceConflict):
            self.execute(self.owner, plan)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(self.owner.receipts()['total'], 0)
        independent = self.fresh()
        proposed = self.request(manifest_digest, independent)
        self.assertEqual(proposed['state'], 'PENDING')
        self.assertEqual(proposed['plan_id'], plan['plan_id'])
        self.assertEqual(proposed['manifest'], plan['meta_sbom']['manifest'])
        before, = proposed['manifest']['before']['entries']
        after, = proposed['manifest']['after']['entries']
        self.assertEqual(before['sha256'], sha(self.original))
        self.assertEqual(after['sha256'], sha(self.changed))
        self.assertEqual((before['bytes'], after['bytes']), (len(self.original), len(self.changed)))
        self.assertNotIn('contents', proposed['manifest']['after'])
        self.control('approve', manifest_digest, independent)
        self.assertEqual(self.request(manifest_digest)['state'], 'APPROVED')
        receipt = self.execute(self.owner, plan)
        self.assertEqual(receipt['meta_sbom_digest'], manifest_digest)
        self.assertEqual(self.path.read_bytes(), self.changed)
        monitor = self.fresh()
        row = self.request(manifest_digest, monitor)
        self.assertEqual((row['state'], row['receipt_id']), ('APPLIED', receipt['receipt_id']))
        self.assertEqual(row['readback'], 'CONFIRMED')
        events = [event for event in monitor.meta_sbom.status()['events'] if event['digest'] == manifest_digest]
        self.assertEqual([event['kind'] for event in events[:3]], ['APPLIED', 'CLAIMED', 'APPROVED'])
        self.assertIn('DENIED', [event['kind'] for event in events])
        readback = monitor.execution_readback(plan['plan_id'], plan['plan_digest'])
        self.assertTrue(readback['current_matches_after'])
        self.assertEqual([r['receipt_id'] for r in readback['receipts']], [receipt['receipt_id']])
        # Replay after drift must return the original receipt and preserve the editor's bytes.
        self.path.write_bytes(b'value = 3\n')
        replay = self.execute(monitor, plan)
        self.assertEqual(replay['receipt_id'], receipt['receipt_id'])
        self.assertTrue(replay['idempotent'])
        self.assertFalse(replay['current_matches_recorded_postimage'])
        self.assertEqual(self.path.read_bytes(), b'value = 3\n')
        self.assertEqual(monitor.receipts()['total'], 1)

    def test_monitor_detects_foreign_same_size_edit_between_writer_and_readback(self):
        plan = self.plan()
        digest = plan['meta_sbom']['digest']
        self.control('approve', digest)
        original_transition = self.owner._transition

        def editor_saves_after_transition(*args):
            original_transition(*args)
            self.path.write_bytes(b'value = 8\n')

        with patch.object(self.owner, '_transition', side_effect=editor_saves_after_transition):
            receipt = self.execute(self.owner, plan)
        self.assertFalse(receipt['readback']['verified'])
        self.assertFalse(receipt['current_matches_recorded_postimage'])
        self.assertEqual(self.path.read_bytes(), b'value = 8\n')
        monitor = self.fresh().meta_sbom.status()
        row, = [r for r in monitor['requests'] if r['digest'] == digest]
        self.assertEqual(row['readback'], 'VIOLATION')
        event, = [e for e in monitor['events'] if e['digest'] == digest and e['readback'] == 'VIOLATION']
        self.assertEqual(event['run_id'], row['run_id'])

    def test_changed_target_and_same_length_bytes_need_independent_approval(self):
        other = self.root / 'other.py'
        other.write_bytes(self.original)
        approved = self.plan()
        new_path = self.plan(other.name)
        new_bytes = self.plan(content=b'value = 3\n')
        digests = {p['meta_sbom']['digest'] for p in (approved, new_path, new_bytes)}
        self.assertEqual(len(digests), 3)
        self.control('approve', approved['meta_sbom']['digest'])
        for proposed in (new_path, new_bytes):
            with self.subTest(path=proposed['path'], plan=proposed['plan_id']):
                with self.assertRaises(SourceConflict):
                    self.execute(self.owner, proposed)
        self.assertEqual((self.path.read_bytes(), other.read_bytes()), (self.original, self.original))
        self.assertEqual(self.owner.receipts()['total'], 0)
        self.execute(self.owner, approved)
        self.assertEqual((self.path.read_bytes(), other.read_bytes()), (self.changed, self.original))

    def assert_permanently_stale(self, plan, reason):
        owner = self.fresh()
        digest = plan['meta_sbom']['digest']
        status = owner.meta_sbom.status()
        row = self.request(digest, owner)
        self.assertEqual((row['state'], row['reason']), ('STALE', reason))
        self.assertTrue(any(event['kind'] == 'DENIED' and event['reason'] == reason
                            and event['digest'] == digest for event in status['events']))
        with self.assertRaises(ValueError):
            self.control('approve', digest, owner)
        with self.assertRaises(SourceConflict):
            self.execute(owner, plan)
        self.assertEqual(owner.receipts()['total'], 0)

    def test_live_preimage_drift_permanently_invalidates_approval_after_bytes_are_restored(self):
        plan = self.plan()
        self.control('approve', plan['meta_sbom']['digest'])
        self.path.write_bytes(b'value = 9\n')
        with self.assertRaises(SourceConflict):
            self.execute(self.owner, plan)
        self.assertEqual(self.path.read_bytes(), b'value = 9\n')
        self.path.write_bytes(self.original)
        self.assert_permanently_stale(plan, 'TARGET_PREIMAGE_CHANGED')
        self.assertEqual(self.path.read_bytes(), self.original)
        fresh = self.plan()
        self.assertNotEqual(fresh['meta_sbom']['digest'], plan['meta_sbom']['digest'])
        self.control('approve', fresh['meta_sbom']['digest'])
        self.execute(self.owner, fresh)
        self.assertEqual(self.path.read_bytes(), self.changed)

    def test_dependency_drift_during_preflight_permanently_invalidates_approval(self):
        dependency = self.root / 'spec.txt'
        dependency.write_bytes(b'first')
        plan = self.owner.plan('replace_text', self.path.name, sha(self.original),
                               content=self.changed.decode(),
                               dependencies=[{'path': dependency.name, 'sha256': sha(b'first')}])
        self.control('approve', plan['meta_sbom']['digest'])
        dependency.write_bytes(b'other')
        with self.assertRaisesRegex(SourceConflict, 'SOURCE_DEPENDENCY_CHANGED'):
            self.owner.publication_preflight([plan])
        self.assertEqual(dependency.read_bytes(), b'other')
        dependency.write_bytes(b'first')
        self.assert_permanently_stale(plan, 'DEPENDENCY_CHANGED')
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(dependency.read_bytes(), b'first')

    def test_overlapping_parent_and_child_owners_do_not_inherit_paused_root_authority(self):
        group = self.root.parent / 'group'
        enrolled = group / 'protected'
        subset = enrolled / 'src'
        subset.mkdir(parents=True)
        target = subset / 'value.py'
        target.write_bytes(self.original)
        sibling = group / 'fixture.py'
        sibling.write_bytes(self.original)
        outer = SourceWorkspace(self.workspace, group)
        inner = SourceWorkspace(self.workspace, subset)
        def proposed(owner, path):
            return owner.plan('replace_text', path, sha(self.original), content=self.changed.decode())
        before_enrollment = [proposed(outer, 'protected/src/value.py'), proposed(inner, 'value.py')]
        guarded = SourceWorkspace(self.workspace, enrolled)
        self.control('enroll', owner=guarded)
        self.control('pause', owner=guarded)
        for owner, path, old in zip((outer, inner), ('protected/src/value.py', 'value.py'), before_enrollment):
            with self.subTest(path=path):
                with self.assertRaisesRegex(ValueError, 'META_SBOM_USE_ENROLLED_SOURCE_ROOT'):
                    proposed(owner, path)
                with self.assertRaisesRegex(ValueError, 'META_SBOM_USE_ENROLLED_SOURCE_ROOT'):
                    self.execute(owner, old)
                self.assertEqual(owner.receipts()['total'], 0)
        with self.assertRaisesRegex(ValueError, 'META_SBOM_USE_ENROLLED_SOURCE_ROOT'):
            self.control('enroll', owner=inner)
        self.assertEqual(target.read_bytes(), self.original)
        unrelated = proposed(outer, 'fixture.py')
        self.execute(outer, unrelated)
        self.assertEqual(sibling.read_bytes(), self.changed)
        self.assertEqual(target.read_bytes(), self.original)

    def test_workspace_ledger_identity_is_local_and_cannot_import_another_approval(self):
        # Studio decisions apply within this database under the operator's OS account.
        first = self.plan()
        original_digest = first['meta_sbom']['digest']
        self.control('approve', original_digest)
        separate_workspace = self.workspace.parent / 'separate-workspace'
        separate = SourceWorkspace(separate_workspace, self.root)
        self.assertEqual(separate.meta_sbom.status()['requests'], [])
        self.control('enroll', owner=separate)
        second = separate.plan('replace_text', self.path.name, sha(self.original), content=self.changed.decode())
        self.assertNotEqual(first['meta_sbom']['manifest']['scope'], second['meta_sbom']['manifest']['scope'])
        with self.assertRaises(ValueError):
            self.control('approve', original_digest, owner=separate)
        with self.assertRaises(SourceConflict):
            self.execute(separate, second)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(self.request(original_digest)['state'], 'APPROVED')

    def test_stale_approval_after_pause_and_resume_has_no_effect(self):
        plan = self.plan()
        manifest_digest = plan['meta_sbom']['digest']
        old_generation = self.owner.meta_sbom.status()['generation']
        self.control('approve', manifest_digest)
        self.control('pause')
        with self.assertRaises(SourceConflict):
            self.execute(self.owner, plan)
        self.control('resume')
        with self.assertRaises(ValueError):
            with source_writer_lock(self.workspace, self.root):
                self.owner.meta_sbom.control('approve', digest=manifest_digest, expected_generation=old_generation)
        with self.assertRaises(SourceConflict):
            self.execute(self.owner, plan)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(self.owner.receipts()['total'], 0)

    def test_two_operator_clients_using_one_generation_cannot_approve_different_intents(self):
        first = self.plan()
        second = self.plan(content=b'value = 3\n')
        generation = self.owner.meta_sbom.status()['generation']
        ready = Barrier(2)

        def decide(plan):
            owner = self.fresh()
            ready.wait(timeout=10)
            with source_writer_lock(self.workspace, self.root):
                try:
                    owner.meta_sbom.control('approve', digest=plan['meta_sbom']['digest'],
                                            expected_generation=generation)
                except ValueError as error:
                    return str(error)
            return 'APPROVED'

        with ThreadPoolExecutor(max_workers=2) as callers:
            results = list(callers.map(decide, (first, second)))
        self.assertCountEqual(results, ['APPROVED', 'META_SBOM_STALE_GENERATION'])
        state = self.owner.meta_sbom.status()
        self.assertEqual(state['generation'], generation + 1)
        self.assertCountEqual([r['state'] for r in state['requests']], ['APPROVED', 'PENDING'])
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_revoke_and_foreign_root_cannot_authorize_an_effect(self):
        plan = self.plan()
        digest = plan['meta_sbom']['digest']
        foreign_root = self.root.parent / 'other-source'
        foreign_root.mkdir()
        foreign_path = foreign_root / self.path.name
        foreign_path.write_bytes(self.original)
        foreign = SourceWorkspace(self.workspace, foreign_root)
        self.control('enroll', owner=foreign)
        with self.assertRaises((KeyError, ValueError)):
            self.control('approve', digest, owner=foreign)
        self.control('approve', digest)
        self.control('revoke', digest)
        self.assertEqual(self.request(digest, self.fresh())['state'], 'REVOKED')
        with self.assertRaises(SourceConflict):
            self.execute(self.owner, plan)
        with self.assertRaises(SourceConflict):
            self.execute(foreign, plan)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(foreign_path.read_bytes(), self.original)
        self.assertEqual(self.owner.receipts()['total'], 0)

    def test_restore_is_a_new_decision_bound_to_the_original_receipt(self):
        plan = self.plan()
        authorized = plan['meta_sbom']['digest']
        self.control('approve', authorized)
        receipt = self.execute(self.owner, plan)
        owner = self.fresh()
        with self.assertRaises(SourceConflict):
            owner.restore(receipt['receipt_id'], receipt['receipt_digest'])
        self.assertEqual(self.path.read_bytes(), self.changed)
        rollback, = (r for r in owner.meta_sbom.status()['requests'] if r['kind'] == 'RESTORE')
        self.assertNotEqual(rollback['digest'], authorized)
        self.assertEqual(rollback['state'], 'PENDING')
        self.control('approve', rollback['digest'], owner)
        restored = owner.restore(receipt['receipt_id'], receipt['receipt_digest'])
        self.assertEqual(restored['meta_sbom_digest'], rollback['digest'])
        self.assertEqual(restored['restored_receipt'], receipt['receipt_id'])
        self.assertEqual(self.path.read_bytes(), self.original)
        fresh = self.fresh()
        again = fresh.restore(receipt['receipt_id'], receipt['receipt_digest'])
        self.assertEqual(again['receipt_id'], restored['receipt_id'])
        self.assertEqual(fresh.receipts()['total'], 2)
        self.assertEqual(self.request(rollback['digest'], fresh)['state'], 'RESTORED')

    def test_two_processes_consume_one_decision_and_observe_one_source_receipt(self):
        plan = self.plan()
        digest = plan['meta_sbom']['digest']
        self.control('approve', digest)
        ctx = multiprocessing.get_context('spawn')
        start, results = ctx.Barrier(2), ctx.Queue()
        children = [ctx.Process(target=execute_in_child,
                                args=(self.workspace, self.root, plan, start, results)) for _ in range(2)]
        try:
            for child in children:
                child.start()
            replies = [results.get(timeout=30) for _ in children]
            for child in children:
                child.join(timeout=5)
                self.assertEqual(child.exitcode, 0)
            self.assertNotIn('ERROR', [r[0] for r in replies], replies)
            self.assertEqual(len({r[0] for r in replies}), 1)
            self.assertEqual(sorted(r[1] for r in replies), [False, True])
        finally:
            for child in children:
                if child.is_alive():
                    child.terminate()
                    child.join(timeout=5)
            results.close()
            results.join_thread()
        monitor = self.fresh()
        self.assertEqual(self.request(digest, monitor)['state'], 'APPLIED')
        self.assertEqual(monitor.receipts()['total'], 1)
        self.assertEqual(self.path.read_bytes(), self.changed)

    def test_process_interruption_before_receipt_recovers_without_new_authority(self):
        plan = self.plan()
        digest = plan['meta_sbom']['digest']
        self.control('approve', digest)
        child = multiprocessing.get_context('spawn').Process(target=exit_after_source_write,
                    args=(self.workspace, self.root, plan))
        child.start()
        try:
            child.join(timeout=20)
            self.assertEqual(child.exitcode, 37)
        finally:
            if child.is_alive():
                child.terminate()
                child.join(timeout=5)
        self.assertEqual(self.path.read_bytes(), self.changed)
        self.assertEqual(self.request(digest)['state'], 'CLAIMED')
        self.assertEqual(self.owner.receipts()['total'], 0)
        self.assertEqual(self.path.read_bytes(), self.changed)
        owner = self.fresh()
        row = self.request(digest, owner)
        self.assertEqual((row['state'], row['readback']), ('COMPENSATED', 'CONFIRMED'))
        self.assertIsNone(row.get('receipt_id'))
        self.assertEqual(self.path.read_bytes(), self.original)
        readback = owner.execution_readback(plan['plan_id'], plan['plan_digest'])
        self.assertTrue(readback['current_matches_before'])
        self.assertEqual(readback['receipts'], [])
        self.assertEqual([run['status'] for run in readback['runs']], ['COMPENSATED'])
        with self.assertRaises(SourceConflict):
            self.execute(owner, plan)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(owner.receipts()['total'], 0)

    def test_functional_change_dispatch_cannot_publish_without_source_approval(self):
        spaces = OperationalSpaces(self.workspace, self.root)
        member, = spaces.index_sources([self.path.name])['items']
        function = spaces.save({'kind': 'FUNCTIONALITY', 'name': 'Local fixture'})['definition']
        scope = spaces.save({'kind': 'SCOPE', 'name': 'Test', 'functionality_id': function['id'],
                             'seeds': [member['id']]})['definition']
        snapshot = spaces.capture(scope['id'])['snapshot']
        changes = FunctionalChanges(self.workspace, self.root)
        args = {'snapshot_id': snapshot['id'], 'changes': [{'artifact_id': member['id'],
                                                            'content': self.changed.decode('utf-8')}]}
        bundle = changes.dispatch('changes.plan', args)['bundle']
        def act(op, current):
            return changes.dispatch('changes.' + op, {'id': current['id'],
                                                      'expected_revision': current['revision']})['bundle']
        blocked = act('execute', bundle)
        self.assertNotEqual(blocked['status'], 'APPLIED')
        self.assertEqual(blocked['receipts'], [])
        self.assertEqual(self.path.read_bytes(), self.original)
        pending, = (r for r in self.owner.meta_sbom.status()['requests']
                    if r['plan_id'] == bundle['steps'][0]['plan_id'])
        self.control('approve', pending['digest'])
        reconciled = act('reconcile', blocked)
        applied = act('execute', reconciled)
        self.assertEqual(applied['status'], 'APPLIED')
        self.assertEqual(applied['receipts'][0]['meta_sbom_digest'], pending['digest'])
        self.assertEqual(self.path.read_bytes(), self.changed)


if __name__ == '__main__':
    unittest.main()
