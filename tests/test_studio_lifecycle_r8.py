"""Reversible project/catalog lifecycle and native-property UI regression."""
import copy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from lion_studio.catalog_store import CatalogStore
from lion_studio.store import ConflictError, Store


def project():
    return {"project_id": "requested", "name": "Mozaika próbna", "revision": 0,
            "metadata": {"owner": "fixture"}, "artifacts": [], "relations": []}


def catalog():
    return {"schema": "lion.architecture/v1", "catalog_id": "test:archive", "name": "Katalog próbny",
            "repositories": [], "layers": [], "nodes": [
                {"id": "root", "name": "Aplikacja", "kind": "application", "parent_id": None, "layer_ids": []},
                {"id": "child", "name": "Moduł", "kind": "module", "parent_id": "root", "layer_ids": []}],
            "relations": [], "processes": [], "coverage": {}, "sources": []}


class LifecycleR8Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "source.py"
        self.source.write_text('"""Źródło pozostaje nienaruszone."""\n', encoding="utf-8")
        self.source_bytes = self.source.read_bytes()
        self.store = Store(self.root / "workspace")
        self.catalogs = CatalogStore(self.root / "workspace", seed=False)
        self.p = self.store.create(project())
        self.c = self.catalogs.save(catalog())

    def tearDown(self):
        self.assertEqual(self.source.read_bytes(), self.source_bytes)
        self.temp.cleanup()

    def test_project_archive_and_restore_append_verified_history(self):
        identity = self.p["project_id"]
        first = copy.deepcopy(self.store.history(identity)[0])
        archived = self.store.archive(identity, 1, reason="Zastąpiony wariant")
        self.assertEqual(archived["revision"], 2)
        self.assertEqual(archived["metadata"]["lifecycle"]["status"], "ARCHIVED")
        self.assertEqual(archived["metadata"]["owner"], "fixture")
        self.assertEqual(self.store.list_projects(), [])
        self.assertTrue(self.store.list_projects(include_archived=True)[0]["archived"])
        self.assertEqual(self.store.list_projects(archived_only=True)[0]["id"], identity)
        self.assertEqual(self.store.events(identity)[-1]["operation"], "archive")
        self.assertEqual(Store(self.root / "workspace").get(identity), archived)
        restored = self.store.restore_archive(identity, 2)
        self.assertEqual(restored["revision"], 3)
        self.assertEqual(restored["metadata"]["lifecycle"]["status"], "ACTIVE")
        self.assertFalse(self.store.list_projects()[0]["archived"])
        self.assertEqual(self.store.list_projects(archived_only=True), [])
        self.assertEqual(self.store.history(identity)[0], first)
        self.assertEqual(self.store.events(identity)[-1]["operation"], "restore_archive")
        self.assertTrue(self.store.verify(identity)["valid"])

    def test_catalog_archive_and_restore_preserve_nodes_and_snapshot_chain(self):
        identity = self.c["catalog_id"]
        first = self.catalogs.get(identity)
        old_hash = self.catalogs.history(identity)[0]["sha256"]
        archived = self.catalogs.archive(identity, 1)
        self.assertEqual(archived["revision"], 2)
        self.assertTrue(archived["archived"])
        self.assertEqual(self.catalogs.list_catalogs(), [])
        self.assertEqual(self.catalogs.list_catalogs(archived_only=True), [archived])
        self.assertEqual(self.catalogs.list_catalogs(include_archived=True), [archived])
        reopened = CatalogStore(self.root / "workspace", seed=False)
        self.assertEqual(reopened.get(identity)["nodes"], first["nodes"])
        self.assertEqual(reopened.get(identity, 1), first)
        restored = reopened.restore_archive(identity, 2)
        self.assertFalse(restored["archived"])
        self.assertEqual(restored["lifecycle_status"], "ACTIVE")
        self.assertEqual(restored["revision"], 3)
        self.assertEqual(reopened.list_catalogs(), [restored])
        history = reopened.history(identity)
        self.assertEqual(len(history), 3)
        self.assertEqual(history[0]["sha256"], old_hash)
        self.assertEqual(history[1]["previous_hash"], history[0]["sha256"])
        self.assertEqual(history[2]["previous_hash"], history[1]["sha256"])

    def test_stale_and_invalid_archive_do_not_write(self):
        for storage, identity in ((self.store, self.p["project_id"]), (self.catalogs, self.c["catalog_id"])):
            before = storage.get(identity)
            for revision in (True, 0, -1, "1", None):
                with self.subTest(storage=type(storage).__name__, revision=revision):
                    with self.assertRaises(ValueError):
                        storage.archive(identity, revision)
            with self.assertRaises(ConflictError):
                storage.archive(identity, 2)
            self.assertEqual(storage.get(identity), before)
            self.assertEqual(len(storage.history(identity)), 1)
            storage.archive(identity, 1)
            archived = storage.get(identity)
            with self.assertRaises(ConflictError):
                storage.restore_archive(identity, 1)
            with self.assertRaises(ValueError):
                storage.archive(identity, 2)
            self.assertEqual(storage.get(identity), archived)
            self.assertEqual(len(storage.history(identity)), 2)

    def test_two_project_archive_writers_only_one_commits(self):
        identity = self.p["project_id"]
        def archive(_):
            try:
                self.store.archive(identity, 1)
                return "saved"
            except ConflictError:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(archive, range(2))), ["saved", "conflict"])
        self.assertEqual(len(self.store.history(identity)), 2)
        self.assertTrue(self.store.verify(identity)["valid"])

    def test_listing_flags_and_restore_of_active_reject_without_changes(self):
        for storage, identity, list_method in ((self.store, self.p["project_id"], self.store.list_projects),
                                               (self.catalogs, self.c["catalog_id"], self.catalogs.list_catalogs)):
            for bad in ("true", 1, None):
                with self.assertRaises(ValueError):
                    list_method(include_archived=bad)
                with self.assertRaises(ValueError):
                    list_method(archived_only=bad)
            with self.assertRaises(ValueError):
                storage.restore_archive(identity, 1)
            self.assertEqual(len(storage.history(identity)), 1)

    def test_archived_project_rejects_save_and_historical_restore(self):
        identity = self.p["project_id"]
        archived = self.store.archive(identity, 1)
        edited = copy.deepcopy(archived)
        edited["name"] = "Unexpected edit"
        edited["metadata"]["lifecycle"]["status"] = "ACTIVE"
        with self.assertRaisesRegex(ConflictError, "PROJECT_ARCHIVED_READ_ONLY"):
            self.store.save(edited, 2)
        with self.assertRaisesRegex(ConflictError, "PROJECT_ARCHIVED_READ_ONLY"):
            self.store.restore(identity, 1, 2)
        with self.assertRaisesRegex(ConflictError, "PROJECT_ARCHIVED_READ_ONLY"):
            self.store.save(archived, 2, operation="restore_archive")
        self.assertEqual(self.store.get(identity), archived)
        self.assertEqual(len(self.store.history(identity)), 2)
        self.assertTrue(self.store.verify(identity)["valid"])
        self.assertEqual(self.store.restore_archive(identity, 2)["revision"], 3)

    def test_archived_catalog_rejects_save_and_historical_restore(self):
        identity = self.c["catalog_id"]
        self.catalogs.archive(identity, 1)
        archived = self.catalogs.get(identity)
        history = self.catalogs.history(identity)
        edited = copy.deepcopy(archived)
        edited["name"] = "Unexpected edit"
        edited["metadata"]["lifecycle"]["status"] = "ACTIVE"
        with self.assertRaisesRegex(ConflictError, "CATALOG_ARCHIVED_READ_ONLY"):
            self.catalogs.save(edited, 2)
        with self.assertRaisesRegex(ConflictError, "CATALOG_ARCHIVED_READ_ONLY"):
            self.catalogs.restore(identity, 1, 2)
        self.assertEqual(self.catalogs.get(identity), archived)
        self.assertEqual(self.catalogs.history(identity), history)
        self.assertEqual(self.catalogs.restore_archive(identity, 2)["revision"], 3)

    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_registry_with_native_readonly_input_list_and_search_lifecycle(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which("node"), str(root / "tests/fixtures/registry_dom_r8.cjs")],
                                cwd=root, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS R8 strict DOM readonly-input.list/search/debounce/55001-pagination/tombstone/restore", result.stdout)

    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_workbench_native_null_and_catalog_lifecycle(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which("node"), str(root / "tests/fixtures/workbench_lifecycle_r8.cjs")],
                                cwd=root, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS R8 workbench native-null/coercion/catalog-archive/restore", result.stdout)


if __name__ == "__main__":
    unittest.main()
