"""Revision-correct SQL queries, one-time migration and atomic index writes."""
from copy import deepcopy
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.architecture import node_detail, query_catalog
from lion_studio.catalog_store import CatalogStore
from lion_studio.store import IntegrityError


def fixture():
    nodes = [
        {"id": "root", "name": "Mozaika", "kind": "application", "parent_id": None, "layer_ids": ["design"]},
        {"id": "folder", "name": "Źródła", "kind": "directory", "parent_id": "root", "path": "src", "layer_ids": ["implementation"]},
        {"id": "function:ß", "name": "Straße %_value", "kind": "function", "parent_id": "folder", "path": "src/a.py", "layer_ids": ["implementation"],
         "semantic": {"role": 'LPCL "proces" łańcuch'}, "design": {"name": "Proces", "description": "Opis projektu"}},
        {"id": "function:b", "name": "B", "kind": "function", "parent_id": "folder", "path": "src/b.py", "layer_ids": ["implementation"]},
    ]
    return {"schema": "lion.architecture/v1", "catalog_id": "test:indexed", "name": "SQLite test", "repositories": [],
            "layers": [{"id": "design", "name": "Projekt"}, {"id": "implementation", "name": "Kod"}],
            "nodes": nodes, "relations": [
                {"id": "r1", "kind": "CALLS", "source": "function:ß", "target": "function:b"},
                {"id": "r2", "kind": "RETURNS", "source": "function:b", "target": "function:ß"},
                {"id": "r3", "kind": "RELATES", "source": "folder", "target": "function:b"}],
            "processes": [], "coverage": {}, "sources": []}


class IndexedStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = CatalogStore(self.temp.name, seed=False)
        self.store.save(fixture())

    def test_indexed_results_are_identical_to_legacy_unicode_and_literal_filters(self):
        document = self.store.get("test:indexed")
        cases = [{}, {"parent_id": ""}, {"parent_id": "root"}, {"parent_id": "folder"},
                 {"kind": "function", "layer": "implementation", "offset": 1, "limit": 1}]
        cases.extend({"query": text} for text in ("src/a.py", "STRASSE", "%_", '"proces"', "łańcuch LPCL", "ß", "a", "not-there", ":ß"))
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                self.assertEqual(self.store.query("test:indexed", **kwargs), query_catalog(document, **kwargs))
        for identity in ("root", "folder", "function:ß", "function:b"):
            for offset in (0, 1, 20):
                self.assertEqual(self.store.node_detail("test:indexed", identity, offset=offset, limit=1),
                                 node_detail(document, identity, offset=offset, limit=1))

    def test_warm_query_and_detail_do_not_decompress_or_rebuild_whole_catalog(self):
        with patch("lion_studio.catalog_store.gzip.decompress", side_effect=AssertionError("full decode")), \
             patch("lion_studio.architecture._index", side_effect=AssertionError("whole graph rebuild")):
            self.assertEqual(self.store.query("test:indexed", query="LPCL")["total"], 1)
            self.assertEqual(self.store.node_detail("test:indexed", "function:b")["incoming_total"], 2)

    def test_historical_queries_and_restored_revision_remain_independent(self):
        changed = self.store.get("test:indexed")
        changed["nodes"][-1]["name"] = "Changed"
        changed["relations"].pop()
        self.store.save(changed, 1)
        self.assertEqual(self.store.query("test:indexed", query="Changed")["total"], 1)
        self.assertEqual(self.store.query("test:indexed", query="Changed", revision=1)["total"], 0)
        self.assertEqual(self.store.node_detail("test:indexed", "function:b", revision=1)["incoming_total"], 2)
        self.assertEqual(self.store.node_detail("test:indexed", "function:b", revision=2)["incoming_total"], 1)
        self.store.restore("test:indexed", 1, 2)
        self.assertEqual(self.store.query("test:indexed", query="Changed")["total"], 0)
        self.assertEqual(self.store.status()["indexed_revision_count"], 3)

    def test_old_database_additive_migration_backfills_once_and_preserves_snapshot(self):
        before = self.store.get("test:indexed")
        with self.store.connect() as db:
            db.execute("DROP TABLE catalog_node_search") if self.store.fts_available else None
            for table in ("catalog_node_layers", "catalog_node_index", "catalog_relation_index", "catalog_index_revisions"):
                db.execute("DROP TABLE " + table)
        migrated = CatalogStore(self.temp.name, seed=False)
        self.assertEqual(migrated.status()["indexed_revision_count"], 0)
        with patch.object(migrated, "_decode_snapshot", wraps=migrated._decode_snapshot) as decode:
            migrated.query("test:indexed", query="LPCL")
            migrated.node_detail("test:indexed", "root")
            self.assertEqual(decode.call_count, 1)
        self.assertEqual(migrated.get("test:indexed"), before)
        self.assertEqual(len(migrated.history("test:indexed")), 1)

    def test_index_failure_rolls_back_snapshot_current_pointer_and_projection(self):
        before = self.store.get("test:indexed")
        candidate = deepcopy(before)
        candidate["nodes"][-1]["name"] = "Must roll back"
        original_write = self.store._write_index

        def failing_write(db, document, sha):
            original_write(db, document, sha)
            raise RuntimeError("simulated failure after index insertion")

        with patch.object(self.store, "_write_index", side_effect=failing_write), self.assertRaises(RuntimeError):
            self.store.save(candidate, 1)
        self.assertEqual(self.store.get("test:indexed"), before)
        self.assertEqual(self.store.query("test:indexed", query="Must roll back")["total"], 0)
        self.assertEqual(self.store.status()["indexed_revision_count"], 1)
        self.assertEqual(len(self.store.history("test:indexed")), 1)

    def test_interrupted_backfill_is_atomic_and_next_read_can_retry(self):
        with self.store.connect() as db:
            db.execute("DELETE FROM catalog_index_revisions")
        original_write = self.store._write_index

        def interrupted(db, document, sha):
            original_write(db, document, sha)
            raise RuntimeError("interrupted migration")

        with patch.object(self.store, "_write_index", side_effect=interrupted), self.assertRaises(RuntimeError):
            self.store.query("test:indexed")
        self.assertEqual(self.store.status()["indexed_revision_count"], 0)
        self.assertEqual(self.store.query("test:indexed")["total"], 4)
        self.assertEqual(self.store.status()["indexed_revision_count"], 1)
        self.assertEqual(self.store.status()["node_entries"], 4)

    def test_projection_hash_and_snapshot_pin_detect_corruption(self):
        with self.store.connect() as db:
            db.execute("UPDATE catalog_node_index SET compact='{}' WHERE node_id='root'")
        with self.assertRaises(IntegrityError):
            self.store.query("test:indexed", parent_id="")
        with self.store.connect() as db:
            db.execute("UPDATE catalog_revisions SET sha256='tampered'")
        with self.assertRaises(IntegrityError):
            self.store.node_detail("test:indexed", "function:b")

    def test_corrupted_compressed_row_fails_instead_of_returning_partial_details(self):
        with self.store.connect() as db:
            db.execute("UPDATE catalog_node_index SET document=? WHERE node_id='function:b'", (b"LZ1\0bad-zlib",))
        with self.assertRaises(IntegrityError):
            self.store.node_detail("test:indexed", "function:b")
        with self.assertRaises(IntegrityError):
            self.store.query("test:indexed", query="src/b.py")

    def test_portable_no_fts_path_and_later_backfill_match(self):
        self.store.fts_available = False
        changed = self.store.get("test:indexed")
        changed["nodes"][-1]["name"] = "Second LPCL"
        self.store.save(changed, 1)
        self.assertEqual(self.store.query("test:indexed", query="LPCL")["total"], 2)
        reopened = CatalogStore(self.temp.name, seed=False)
        self.assertEqual(reopened.query("test:indexed", query="LPCL")["total"], 2)
        self.assertEqual(reopened.status()["node_entries"], 8)

    def test_validation_and_unknown_revision_do_not_silently_fall_back_to_latest(self):
        for kwargs in ({"revision": 99},):
            with self.assertRaises(KeyError):
                self.store.query("test:indexed", **kwargs)
        for kwargs in ({"revision": True}, {"revision": 0}, {"offset": True}, {"limit": 501}, {"parent_id": "missing"}, {"query": []}):
            with self.assertRaises(ValueError):
                self.store.query("test:indexed", **kwargs)


if __name__ == "__main__":
    unittest.main()
