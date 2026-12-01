import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch

from lion_studio.catalog_store import CatalogStore
from lion_studio import live_catalog_storage as shared
from lion_studio.store import ConflictError, IntegrityError, digest


class LiveCatalogStorageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = CatalogStore(temporary.name, seed=False)
        self.base = {"schema": "lion.architecture/v1", "catalog_id": "live-catalog:a", "name": "Źródło",
                     "repositories": [], "layers": [], "processes": [], "sources": [], "coverage": {},
                     "nodes": [{"id": str(i), "name": "file " + str(i), "path": str(i), "kind": "file",
                                "parent_id": None, "layer_ids": [],
                                "source": {"observed_at": "one", "snapshot_digest": "a", "sha256": digest(i)}}
                               for i in range(600)], "relations": []}
        self.base["nodes"][0]["source"].pop("snapshot_digest")
        self.base["nodes"][1]["source"]["snapshot_digest"] = None
        self.base["nodes"][2]["source"]["observed_at"] = "uncommon"
        self.base["relations"] = [{"id": "r", "source": "0", "target": "1", "kind": "defines",
                                   "source_ref": {"observed_at": "one", "snapshot_digest": "a"}}]

    def count(self):
        with self.store.connect() as db:
            return dict(db.execute("SELECT COUNT(*) AS n, sum(length(payload)) AS size FROM live_catalog_objects").fetchone())

    def test_exact_restore_growth_and_lazy_queries(self):
        self.store.save_live(self.base)
        first = self.count()
        other = deepcopy(self.base)
        other["catalog_id"] = "live-catalog:b"
        for node in other["nodes"]:
            for key, old, new in (("snapshot_digest", "a", "b"), ("observed_at", "one", "two")):
                if node["source"].get(key) == old:
                    node["source"][key] = new
        other["relations"][0]["source_ref"].update(observed_at="two", snapshot_digest="b")
        other["nodes"][15]["description"] = "Jeden zmieniony wiersz"
        other["nodes"].insert(10, {"id":"extra","name":"Dodatkowy","kind":"file","parent_id":None,"layer_ids":[]})
        self.store.save_live(other, self.base["catalog_id"])
        second = self.count()
        self.assertLessEqual(second["n"]-first["n"], 4)
        self.assertLess(second["size"]-first["size"], first["size"]//5)
        for doc in (self.base, other):
            self.assertEqual(self.store.get(doc["catalog_id"], 1), {**doc, "revision":1})
        self.assertEqual(self.store.status()["indexed_revision_count"], 0)
        self.assertEqual(self.store.query(other["catalog_id"], query="Dodatkowy")["total"], 1)
        self.assertEqual(self.store.status()["indexed_revision_count"], 1)
        self.assertEqual(self.store.node_detail(other["catalog_id"], "extra")["node"]["name"], "Dodatkowy")
        with self.assertRaises(ConflictError):
            self.store.save_live(other)
        self.assertEqual(self.count(), second)

    def test_corruption_and_interruption_fail_closed(self):
        original = shared.store_objects
        def fail(db, objects):
            original(db, objects)
            raise RuntimeError("przerwanie")
        with patch.object(shared, "store_objects", side_effect=fail), self.assertRaises(RuntimeError):
            self.store.save_live(self.base)
        self.assertEqual(self.count()["n"], 0)
        with self.assertRaises(KeyError):
            self.store.get(self.base["catalog_id"])
        self.store.save_live(self.base)
        with self.store.connect() as db:
            db.execute("UPDATE live_catalog_objects SET payload=? WHERE sha256=(SELECT MIN(sha256) FROM live_catalog_objects)",(b"damaged",))
        with self.assertRaises(IntegrityError):
            self.store.get(self.base["catalog_id"])

    def test_legacy_and_checkpoint_can_coexist(self):
        antique = deepcopy(self.base)
        antique["catalog_id"] = "historical"
        self.store.save(antique)
        self.store.save_live(self.base, "historical")
        self.assertEqual(self.store.get("historical", 1), {**antique, "revision":1})
        self.assertEqual(self.store.get(self.base["catalog_id"], 1), {**self.base, "revision":1})
