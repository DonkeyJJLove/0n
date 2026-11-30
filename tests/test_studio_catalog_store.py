import tempfile
import unittest

from lion_studio.catalog_store import CatalogStore
from lion_studio.store import ConflictError


def fixture():
    return {"schema": "lion.architecture/v1", "catalog_id": "test:manual", "name": "Ręczna mozaika", "repositories": [],
            "layers": [], "nodes": [{"id": "root", "name": "Aplikacja", "kind": "application", "parent_id": None, "layer_ids": []}],
            "relations": [], "processes": [], "coverage": {}, "sources": []}


class CatalogStoreTests(unittest.TestCase):
    def test_revisions_conflict_restore_and_reopen(self):
        with tempfile.TemporaryDirectory() as root:
            store = CatalogStore(root, seed=False)
            doc = fixture()
            self.assertEqual(store.save(doc)["revision"], 1)
            self.assertNotIn("revision", doc)
            changed = store.get(doc["catalog_id"])
            changed["name"] = "Nowy wariant"
            self.assertEqual(store.save(changed, 1)["revision"], 2)
            with self.assertRaises(ConflictError):
                store.save(changed, 1)
            self.assertEqual(store.restore(doc["catalog_id"], 1, 2)["revision"], 3)
            reopened = CatalogStore(root, seed=False)
            self.assertEqual(reopened.get(doc["catalog_id"])["name"], doc["name"])
            history = reopened.history(doc["catalog_id"])
            self.assertEqual(len(history), 3)
            self.assertEqual(history[2]["previous_hash"], history[1]["sha256"])
            self.assertEqual(len(reopened.list_catalogs()), 1)

    def test_unknown_revision_and_invalid_catalog_preserve_state(self):
        with tempfile.TemporaryDirectory() as root:
            store = CatalogStore(root, seed=False)
            with self.assertRaises(KeyError):
                store.get("missing")
            doc = fixture()
            doc["nodes"].append(dict(doc["nodes"][0]))
            with self.assertRaises(ValueError):
                store.save(doc)
            self.assertEqual(store.list_catalogs(), [])

    def test_integrity_check_detects_modified_snapshot(self):
        from lion_studio.store import IntegrityError
        with tempfile.TemporaryDirectory() as root:
            store = CatalogStore(root, seed=False)
            store.save(fixture())
            with store.connect() as db:
                db.execute("UPDATE catalog_revisions SET sha256='tampered'")
            with self.assertRaises(IntegrityError):
                store.get("test:manual")


if __name__ == "__main__":
    unittest.main()
