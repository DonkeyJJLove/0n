"""Pinned local effects, durable receipts, concurrency and recovery contracts."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from lion_studio.studio_broker import BrokerConflict, BrokerError, StudioBroker, semantic_frame


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


class PowerLoss(BaseException):
    pass


class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.b = StudioBroker(self.tmp.name)
        self.binding = self.b.create_binding({'binding_id': 'test'})
        self.root = Path(self.binding['root'])

    def plan(self, changes=None, generation=0):
        return self.b.propose({'binding_id': 'test', 'expected_generation': generation, 'intent': 'Code candidate',
            'semantic9d': {'S': 'implementation'}, 'changes': changes or [self.change('src/main.py', 'value = 1\n')]})

    def change(self, path, after, before=None):
        return {'path': path, 'before_sha256': sha(before) if before is not None else None, 'after_text': after}

    def execute(self, plan):
        return self.b.execute(plan['plan_id'], plan['plan_digest'], plan['expected_generation'])

    def test_binding_cannot_adopt_external_or_existing_directory(self):
        self.assertEqual(self.root.parent, Path(self.tmp.name) / 'broker-worktrees')
        self.assertEqual(self.binding['policy']['canonical_authority'], 'NOT_BOUND')
        with self.assertRaises(BrokerError):
            self.b.create_binding({'root': '/tmp/external'})
        with self.assertRaises(BrokerConflict):
            self.b.create_binding({'binding_id': 'test'})
        (self.root.parent / 'foreign').mkdir()
        with self.assertRaises(BrokerConflict):
            self.b.create_binding({'binding_id': 'foreign'})

    def test_simulation_no_write_and_real_execution_exact_idempotent_readback(self):
        plan = self.plan()
        sim = self.b.simulate(plan['plan_id'], plan['plan_digest'])
        self.assertEqual(sim['effect']['state'], 'NONE')
        self.assertEqual(self.b.get_binding('test')['generation'], 0)
        self.assertFalse((self.root / 'src/main.py').exists())
        receipt = self.execute(plan)
        self.assertEqual(receipt['status'], 'COMPLETED')
        self.assertEqual(receipt['readback']['state'], 'VERIFIED')
        self.assertTrue(all(f['match'] for f in receipt['readback']['files']))
        self.assertEqual((self.root / 'src/main.py').read_text(), 'value = 1\n')
        self.assertEqual(receipt, self.execute(plan))
        self.assertEqual(self.b.get_run(receipt['run_id']), receipt)
        self.assertEqual(self.b.read_file('test', 'src/main.py')['sha256'], sha('value = 1\n'))
        self.assertEqual(len([r for r in self.b.list_runs() if r['kind'] == 'EXECUTION']), 1)
        self.assertTrue(self.b.verify_ledger()['valid'])

    def test_update_pins_exact_preimage_and_generation(self):
        self.execute(self.plan())
        plan = self.plan([self.change('src/main.py', 'value = 2\n', 'value = 1\n')], 1)
        self.assertEqual(self.execute(plan)['generation_after'], 2)
        with self.assertRaises(BrokerConflict):
            self.plan(generation=1)

    def test_wrong_digest_and_generation_before_any_effect(self):
        plan = self.plan()
        with self.assertRaises(BrokerConflict):
            self.b.execute(plan['plan_id'], '0' * 64, 0)
        with self.assertRaises(BrokerConflict):
            self.b.execute(plan['plan_id'], plan['plan_digest'], 1)
        self.assertFalse((self.root / 'src/main.py').exists())
        self.assertEqual(self.b.list_runs(), [])

    def test_missing_or_malformed_digest_never_bypasses_public_pin(self):
        plan = self.plan()
        for invalid in [None, "", "bad", "0" * 63, "A" * 64, 0, False, {}, []]:
            for operation in ["simulate", "execute"]:
                with self.subTest(operation=operation, digest=invalid), self.assertRaises(BrokerError):
                    if operation == "execute":
                        self.b.execute(plan["plan_id"], invalid, 0)
                    else:
                        self.b.simulate(plan["plan_id"], invalid)
                self.assertFalse((self.root / "src/main.py").exists())
                self.assertEqual(self.b.list_runs(), [])
        with self.assertRaises(TypeError):
            self.b.simulate(plan["plan_id"])
        with self.assertRaises(TypeError):
            self.b.execute(plan["plan_id"], expected_generation=0)
        self.assertEqual(self.b.get_plan(plan["plan_id"])["plan_digest"], plan["plan_digest"])

    def test_stale_preimage_stops_entire_plan(self):
        target = self.root / 'old.py'
        target.write_text('old')
        plan = self.plan([self.change('first.py', 'first'), self.change('old.py', 'new', 'old')])
        target.write_text('external')
        with self.assertRaises(BrokerConflict):
            self.execute(plan)
        self.assertFalse((self.root / 'first.py').exists())
        self.assertEqual(target.read_text(), 'external')
        self.assertEqual(self.b.list_runs(), [])

    def test_traversal_protected_and_windows_aliases_rejected(self):
        for path in ['../x.py', '/x.py', 'C:/x.py', 'x\\f.py', 'x//f.py', './x.py', 'x/../f.py',
                     '.git/x.json', '.env', '.env.local.json', '.venv/a.py', 'CON.py', 'foo./x.py',
                     'foo /x.py', 'x:y.py', 'file.exe', 'x/\0.py', 'x/<a>.py']:
            with self.subTest(path=path), self.assertRaises(BrokerError):
                self.plan([self.change(path, 'x')])

    def test_duplicate_parent_collision_invalid_inputs_and_limits(self):
        for changes in [[self.change('A.py', 'a'), self.change('a.py', 'b')],
                        [self.change('a.py', 'a'), self.change('a.py/b.py', 'b')],
                        [{'path': 'a.py', 'before_sha256': 'bad', 'after_text': 'a'}],
                        [self.change('a.py', '\0')]]:
            with self.subTest(changes=changes), self.assertRaises(BrokerError):
                self.plan(changes)
        with self.assertRaises(BrokerError):
            self.b.propose({'binding_id': 'test', 'expected_generation': True, 'intent': 'x', 'changes': []})
        small = self.b.create_binding({'binding_id': 'small', 'max_bytes': 2})
        with self.assertRaises(BrokerError):
            self.b.propose({'binding_id': small['id'], 'expected_generation': 0, 'intent': 'x', 'changes': [self.change('a.py', 'long')]})

    def test_symlink_and_hardlink_refused_no_outside_changes(self):
        outside = Path(self.tmp.name) / 'outside'
        outside.mkdir()
        target = outside / 'target.py'
        target.write_text('unchanged')
        try:
            (self.root / 'link').symlink_to(outside, target_is_directory=True)
            (self.root / 'leaf.py').symlink_to(target)
        except OSError:
            self.skipTest('Symlink unavailable')
        for path in ['link/new.py', 'leaf.py']:
            with self.assertRaises(BrokerError):
                self.plan([self.change(path, 'changed')])
        os.link(target, self.root / 'hard.py')
        with self.assertRaises(BrokerError):
            self.plan([self.change('hard.py', 'changed', 'unchanged')])
        self.assertEqual(target.read_text(), 'unchanged')
        self.assertFalse((outside / 'new.py').exists())

    def test_partial_failure_compensates_existing_and_new_files(self):
        (self.root / 'old.py').write_text('old')
        plan = self.plan([self.change('new.py', 'new'), self.change('old.py', 'changed', 'old'), self.change('last.py', 'last')])
        real = self.b._atomic_write
        def fail(binding, path, content):
            if path == 'last.py':
                raise OSError('disk unavailable')
            real(binding, path, content)
        with patch.object(self.b, '_atomic_write', side_effect=fail):
            receipt = self.execute(plan)
        self.assertEqual(receipt['status'], 'COMPENSATED')
        self.assertEqual((self.root / 'old.py').read_text(), 'old')
        self.assertFalse((self.root / 'new.py').exists())
        self.assertFalse((self.root / 'last.py').exists())
        self.assertEqual(self.b.get_binding('test')['generation'], 0)
        self.assertEqual(self.execute(plan), receipt)

    def test_foreign_edit_not_overwritten_and_binding_stays_locked(self):
        plan = self.plan([self.change('first.py', 'first'), self.change('last.py', 'last')])
        real = self.b._atomic_write
        def fail(binding, path, content):
            if path == 'last.py':
                (self.root / 'first.py').write_text('foreign')
                raise OSError('disk unavailable')
            real(binding, path, content)
        with patch.object(self.b, '_atomic_write', side_effect=fail):
            receipt = self.execute(plan)
        self.assertEqual(receipt['status'], 'RECOVERY_REQUIRED')
        self.assertEqual((self.root / 'first.py').read_text(), 'foreign')
        self.assertEqual(self.b.get_binding('test')['status'], 'RECOVERY_REQUIRED')
        with self.assertRaises(BrokerConflict):
            self.plan()

    def test_restart_compensates_uncertain_effect_never_replays(self):
        plan = self.plan([self.change('first.py', 'first'), self.change('last.py', 'last')])
        real = self.b._atomic_write
        def interrupted(binding, path, content):
            if path == 'last.py':
                raise PowerLoss()
            real(binding, path, content)
        with patch.object(self.b, '_atomic_write', side_effect=interrupted), self.assertRaises(PowerLoss):
            self.execute(plan)
        self.assertTrue((self.root / 'first.py').exists())
        restarted = StudioBroker(self.tmp.name)
        receipt = restarted.list_runs()[0]
        self.assertEqual(receipt['status'], 'COMPENSATED')
        self.assertEqual(receipt['recovery'], 'INTERRUPTED_EXECUTION_COMPENSATED')
        self.assertFalse((self.root / 'first.py').exists())
        self.assertEqual(restarted.get_binding('test')['status'], 'READY')
        self.assertEqual(restarted.execute(plan['plan_id'], plan['plan_digest'], 0), receipt)

    def test_concurrent_exact_retry_once_other_plan_stale(self):
        plan = self.plan()
        other = self.plan([self.change('other.py', 'other')])
        second = StudioBroker(self.tmp.name)
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(b.execute, plan['plan_id'], plan['plan_digest'], 0) for b in [self.b, second]]
            receipts = [j.result(timeout=5) for j in jobs]
        self.assertEqual(receipts[0], receipts[1])
        self.assertEqual(len(self.b.list_runs()), 1)
        with self.assertRaises(BrokerConflict):
            self.execute(other)
        self.assertFalse((self.root / 'other.py').exists())

    def test_constructor_cannot_compensate_live_writer(self):
        entered, release = threading.Event(), threading.Event()
        real = self.b._atomic_write
        def blocked(binding, path, content):
            entered.set()
            if not release.wait(3):
                raise RuntimeError('test synchronization timeout')
            real(binding, path, content)
        plan = self.plan()
        with patch.object(self.b, '_atomic_write', side_effect=blocked), ThreadPoolExecutor(max_workers=2) as pool:
            writer = pool.submit(self.execute, plan)
            self.assertTrue(entered.wait(2))
            constructor = pool.submit(StudioBroker, self.tmp.name)
            self.assertFalse(constructor.done())
            release.set()
            receipt = writer.result(timeout=5)
            restarted = constructor.result(timeout=5)
        self.assertEqual(receipt['status'], 'COMPLETED')
        self.assertEqual(restarted.get_run(receipt['run_id'])['status'], 'COMPLETED')

    def test_cross_process_lease_blocks_recovery_of_live_writer(self):
        entered, release = threading.Event(), threading.Event()
        real = self.b._atomic_write
        def blocked(binding, path, content):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization timeout")
            real(binding, path, content)
        plan = self.plan()
        code = ("import json,sys;from lion_studio.studio_broker import StudioBroker;"
                "print('START',flush=True);b=StudioBroker(sys.argv[1]);"
                "print(json.dumps(b.get_binding('test')),flush=True)")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
        with patch.object(self.b, "_atomic_write", side_effect=blocked), ThreadPoolExecutor(max_workers=1) as pool:
            writer = pool.submit(self.execute, plan)
            self.assertTrue(entered.wait(2))
            child = subprocess.Popen([sys.executable, "-c", code, self.tmp.name], env=env,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(), "START")
                time.sleep(0.08)
                self.assertIsNone(child.poll())
                release.set()
                receipt = writer.result(timeout=5)
                out, err = child.communicate(timeout=5)
                self.assertEqual(child.returncode, 0, err)
                observed = json.loads(out)
                self.assertEqual(observed["generation"], 1)
                self.assertEqual(receipt["status"], "COMPLETED")
            finally:
                release.set()
                if child.poll() is None:
                    child.kill()
                    child.communicate()

    def test_plan_and_receipt_corruption_detected(self):
        plan = self.plan()
        receipt = self.execute(plan)
        with self.b.connect() as db:
            raw = json.loads(db.execute('SELECT document FROM broker_runs').fetchone()[0])
            raw['status'] = 'FAKE'
            db.execute('UPDATE broker_runs SET document=?', (json.dumps(raw),))
        with self.assertRaises(BrokerError):
            self.b.get_run(receipt['run_id'])
        with self.assertRaises(BrokerError):
            self.execute(plan)
        with self.b.connect() as db:
            raw = json.loads(db.execute('SELECT document FROM broker_plans').fetchone()[0])
            raw['intent'] = 'modified'
            db.execute('UPDATE broker_plans SET document=?', (json.dumps(raw),))
        with self.assertRaises(BrokerError):
            self.b.get_plan(plan['plan_id'])

    def test_9d_never_grants_authority_or_claims_canonical_binding(self):
        semantic = semantic_frame({'S': 'write', 'D': {'decision': 'ALLOW'}})
        self.assertEqual(semantic['authority_effect'], 'NONE')
        self.assertEqual(set(semantic['axes']), set('TSREIFAPD'))
        for invalid in [{'authority': 'ALLOW'}, {'E': float('nan')}]:
            with self.assertRaises(BrokerError):
                semantic_frame(invalid)
        plan = self.plan()
        self.assertEqual(plan['frame']['canonical_communication_envelope'], 'NOT_BOUND')
        self.assertEqual(plan['action_ir']['canonical_action_ir'], 'NOT_BOUND')


if __name__ == '__main__':
    unittest.main()
