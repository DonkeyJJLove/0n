import copy
import json
import tempfile
import unittest
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from lion_studio.store import Store, ConflictError, IntegrityError, digest


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(self.temp.name)
        self.project = self.store.create({"project_id": "requested", "name": "Próba", "revision": 0, "artifacts": [], "relations": []})

    def tearDown(self):
        self.temp.cleanup()

    def test_reopen_preserves_unicode_and_verified_history(self):
        p = copy.deepcopy(self.project)
        p["name"] = "Świat wewnętrzny"
        p = self.store.save(p, 1, reason="zmiana nazwy")
        reopened = Store(self.temp.name)
        self.assertEqual(reopened.get(p["project_id"]), p)
        self.assertEqual(reopened.verify(p["project_id"])["revisions"], 2)
        self.assertEqual(reopened.events(p["project_id"])[-1]["reason"], "zmiana nazwy")

    def test_stale_save_rolls_back_document_and_log(self):
        p = self.store.save(self.project, 1)
        with self.assertRaises(ConflictError):
            self.store.save(self.project, 1)
        self.assertEqual(self.store.get(p["project_id"]), p)
        self.assertEqual(len(self.store.events(p["project_id"])), 2)

    def test_undo_is_compensating_revision(self):
        p = copy.deepcopy(self.project)
        p["name"] = "Changed"
        p = self.store.save(p, 1)
        restored = self.store.restore(p["project_id"], 1, 2)
        self.assertEqual(restored["name"], "Próba")
        self.assertEqual(restored["revision"], 3)
        self.assertEqual(self.store.events(p["project_id"])[-1]["operation"], "restore:1")
        self.assertTrue(self.store.verify(p["project_id"])["valid"])

    def test_two_writers_only_one_commits(self):
        def attempt(n):
            p = copy.deepcopy(self.project)
            p["name"] = str(n)
            try:
                self.store.save(p, 1)
                return "saved"
            except ConflictError:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(attempt, [1, 2])), ["saved", "conflict"])
        self.assertEqual(len(self.store.events(self.project["project_id"])), 2)

    def test_tampered_history_detected(self):
        with self.store.connect() as db:
            event = self.store.events(self.project["project_id"])[0]
            event["reason"] = "tampered"
            db.execute("UPDATE revisions SET event=?", (json.dumps(event),))
        with self.assertRaises(IntegrityError):
            self.store.verify(self.project["project_id"])

    def test_tampered_current_document_detected(self):
        with self.store.connect() as db:
            p = copy.deepcopy(self.project)
            p["name"] = "tampered"
            db.execute("UPDATE projects SET document=?", (json.dumps(p),))
        with self.assertRaises(IntegrityError):
            self.store.verify(self.project["project_id"])

    def test_sqlite_backup_restores_exact_history(self):
        path = Path(self.temp.name) / "backup.sqlite3"
        self.store.backup(path)
        self.assertTrue(path.is_file())
        import sqlite3
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM revisions").fetchone()[0], 1)

    def test_nonfinite_write_is_atomic(self):
        p = copy.deepcopy(self.project)
        p["bad"] = float("nan")
        with self.assertRaises(ValueError):
            self.store.save(p, 1)
        self.assertEqual(self.store.get(p["project_id"])["revision"], 1)
        self.assertEqual(len(self.store.events(p["project_id"])), 1)


if __name__ == "__main__":
    unittest.main()
