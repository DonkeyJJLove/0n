"""R6 -> R7 database consolidation: durable bytes, rollback and real WAL reads."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings

from lion_studio.artifact_core import observe_value
from lion_studio.artifact_service import ReadingStore
from lion_studio.catalog_store import CatalogStore
from lion_studio.control_plane import ProgramStore
from lion_studio.knowledge import KnowledgeStore
from lion_studio.lpcl import default_program
from lion_studio.model import normalize_workspace
from lion_studio.routing_broker import RoutingBroker
from lion_studio.store import Store, ConflictError
from lion_studio.studio_broker import StudioBroker
from lion_studio.workspace_db import (LEGACY_TABLES, LegacyDatabaseChangedWarning,
                                     WorkspaceMigrationError, connect_workspace,
                                     database_path, migration_status)


def catalog():
    return {"schema": "lion.architecture/v1", "catalog_id": "catalog:test", "name": "Źródła żółwia",
            "repositories": [], "layers": [], "nodes": [
                {"id": "root", "name": "Żółw LPCL", "kind": "application", "parent_id": None, "layer_ids": []}],
            "relations": [], "processes": [], "coverage": {}, "sources": []}


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def export_tables(source, destination, tables):
    """Make an R6 fixture from actual store schemas and exact saved row values."""
    with sqlite3.connect(destination) as target:
        for table in tables:
            schema = source.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
            if schema is None:
                continue
            target.execute(schema[0])
            columns = [row[1] for row in source.execute("PRAGMA table_info(" + quote(table) + ")")]
            names = "rowid," + ",".join(map(quote, columns))
            for row in source.execute("SELECT " + names + " FROM " + quote(table)):
                target.execute("INSERT INTO " + quote(table) + " (" + names + ") VALUES (" +
                               ",".join("?" for _ in row) + ")", tuple(row))
            if source.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone():
                sequence = source.execute("SELECT seq FROM sqlite_sequence WHERE name=?", (table,)).fetchone()
                if sequence is not None:
                    target.execute("UPDATE sqlite_sequence SET seq=? WHERE name=?", (sequence[0], table))


class WorkspaceDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def legacy_fixture(self):
        project_store = Store(self.root)
        project = project_store.create(normalize_workspace({"project_id": "old", "name": "Pierwsza próba"}))
        project["name"] = "Rewizja żółwia"
        self.project = project_store.save(project, 1)
        catalogs = CatalogStore(self.root, seed=False)
        catalogs.save(catalog())
        self.catalog = catalogs.get("catalog:test")
        self.simulation_id = catalogs.save_simulation({"status": "COMPLETE", "process_id": "process:test"}, "catalog:test")
        knowledge = KnowledgeStore(self.root)
        self.description = knowledge.save({"title": "Temperatura żółwia",
            "target_ref": {"project_id": self.project["project_id"], "artifact_id": "a", "project_revision": 2}})
        self.algorithm = knowledge.save_algorithm({"name": "Wzrost", "rules": [
            {"source": {"artifact_id": "a", "parameter": "x"},
             "target": {"artifact_id": "b", "parameter": "x"}, "transform": "offset", "offset": 1}]})
        ProgramStore(self.root).save({"id": "program:test", "name": "Dokładny tekst", "source": default_program()}, 0)
        self.program = ProgramStore(self.root).get("program:test")
        readings = ReadingStore(self.root)
        self.old_reading = observe_value({"value": 0}, "object:test")
        readings.append(self.old_reading)
        self.reading = observe_value({"value": 1}, "object:test")
        readings.append(self.reading)
        routing = RoutingBroker(self.root)
        self.routed = routing.dispatch({"operation": "model.validate", "arguments": {"project": self.project}})
        broker = StudioBroker(self.root)
        self.binding = broker.create_binding({"binding_id": "fixture"})
        plan = broker.propose({"binding_id": "fixture", "expected_generation": 0, "intent": "Pinned candidate",
            "changes": [{"path": "src/main.py", "before_sha256": None, "after_text": "value = 'żółw'\n"}]})
        self.executed = broker.execute(plan["plan_id"], plan["plan_digest"], 0)
        with project_store.connect() as db:
            # High-water marks have to survive independently of max(sequence).
            db.execute("UPDATE sqlite_sequence SET seq=500 WHERE name='reading_events'")
            db.commit()
            saved = sqlite3.connect(":memory:")
            db.backup(saved)
        try:
            database_path(self.root).unlink()
            for filename, tables in LEGACY_TABLES.items():
                export_tables(saved, self.root / filename, tables)
            export_tables(saved, database_path(self.root), ("projects", "revisions"))
        finally:
            saved.close()
        # A disposable FTS index may be absent, stale or unsupported on the receiver.
        with sqlite3.connect(self.root / "knowledge.sqlite3") as db:
            try:
                db.execute("CREATE VIRTUAL TABLE knowledge_search USING fts5(kind UNINDEXED,id UNINDEXED,body)")
                db.execute("INSERT INTO knowledge_search VALUES('description','wrong','wrong data')")
            except sqlite3.OperationalError:
                pass
        self.legacy_bytes = {name: (self.root / name).read_bytes() for name in LEGACY_TABLES}

    def test_all_seven_stores_share_one_database_after_lossless_idempotent_migration(self):
        self.legacy_fixture()
        store = Store(self.root)
        self.assertEqual(store.get(self.project["project_id"]), self.project)
        self.assertEqual(store.verify(self.project["project_id"])["revisions"], 2)
        catalogs = CatalogStore(self.root, seed=False)
        self.assertEqual(catalogs.get("catalog:test"), self.catalog)
        self.assertEqual(catalogs.get_simulation(self.simulation_id)["status"], "COMPLETE")
        # The imported snapshot is authoritative, not a copied stale projection.
        self.assertEqual(catalogs.status()["indexed_revision_count"], 0)
        self.assertEqual(catalogs.query("catalog:test", query="Żółw")["total"], 1)
        self.assertEqual(catalogs.status()["indexed_revision_count"], 1)
        knowledge = KnowledgeStore(self.root)
        self.assertEqual(knowledge.get(self.description["id"]), self.description)
        self.assertEqual(knowledge.get_algorithm(self.algorithm["id"]), self.algorithm)
        self.assertEqual(knowledge.list(query="temperatura")["total"], 1)
        self.assertEqual(ProgramStore(self.root).get(self.program["id"]), self.program)
        readings = ReadingStore(self.root)
        self.assertEqual(readings.get(identity_ref="object:test")["observation"], self.reading.to_dict())
        self.assertEqual(readings.get(reading_id=self.old_reading.reading_id)["observation"], self.old_reading.to_dict())
        self.assertEqual(len(readings.history("object:test")["items"]), 2)
        event = readings.append(observe_value({"value": 2}, "object:test"))
        self.assertGreater(event["sequence"], 500)
        self.assertEqual(RoutingBroker(self.root).get_run(self.routed["id"]), self.routed)
        broker = StudioBroker(self.root)
        self.assertEqual(broker.get_run(self.executed["run_id"]), self.executed)
        self.assertEqual(broker.get_binding("fixture")["generation"], 1)
        self.assertTrue(broker.verify_ledger()["valid"])
        stores = (store, catalogs, knowledge, ProgramStore(self.root), readings, broker, RoutingBroker(self.root))
        self.assertEqual({item.path for item in stores}, {database_path(self.root)})
        status = migration_status(self.root)
        self.assertEqual(len(status["legacy"]), 6)
        self.assertEqual(len(status["migrations"]), 1)
        self.assertTrue(all(item["state"] == "LEGACY_UNCHANGED" for item in status["legacy"]))
        for filename, old in self.legacy_bytes.items():
            self.assertEqual((self.root / filename).read_bytes(), old)
        with connect_workspace(self.root) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("SELECT count(*) FROM reading_events").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT count(*) FROM workspace_legacy_imports").fetchone()[0], 6)

    def test_existing_destination_fts_is_rebuilt_including_imported_records(self):
        self.legacy_fixture()
        # An interrupted earlier upgrade can leave a destination FTS table that
        # does not contain the durable records about to be imported.
        with sqlite3.connect(database_path(self.root)) as db:
            try:
                db.execute("CREATE VIRTUAL TABLE knowledge_search USING fts5(kind UNINDEXED,id UNINDEXED,body)")
                db.execute("INSERT INTO knowledge_search VALUES('description','wrong','stale')")
            except sqlite3.OperationalError:
                pass
        knowledge = KnowledgeStore(self.root)
        self.assertEqual(knowledge.list(query="temperatura")["total"], 1)
        self.assertEqual(knowledge.list(query="stale")["total"], 0)

    def test_committed_wal_rows_are_imported_without_checkpointing_or_modifying_source(self):
        path = self.root / "readings.sqlite3"
        legacy = sqlite3.connect(path)
        self.addCleanup(legacy.close)
        legacy.execute("PRAGMA journal_mode=WAL")
        legacy.execute("PRAGMA wal_autocheckpoint=0")
        legacy.execute("CREATE TABLE reading_heads(identity_ref TEXT PRIMARY KEY, reading_id TEXT NOT NULL, sequence INTEGER NOT NULL)")
        legacy.execute("INSERT INTO reading_heads VALUES('wal:object','reading:wal',7)")
        legacy.commit()
        before = path.read_bytes()
        wal_before = Path(str(path) + "-wal").read_bytes()
        with connect_workspace(self.root) as db:
            self.assertEqual(tuple(db.execute("SELECT * FROM reading_heads").fetchone()), ('wal:object','reading:wal',7))
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(Path(str(path) + "-wal").read_bytes(), wal_before)

    def test_legacy_wal_writer_during_import_aborts_snapshot_and_can_retry(self):
        path = self.root / "readings.sqlite3"
        writer = sqlite3.connect(path)
        self.addCleanup(writer.close)
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("CREATE TABLE reading_heads(identity_ref TEXT PRIMARY KEY,reading_id TEXT NOT NULL,sequence INTEGER NOT NULL)")
        writer.execute("INSERT INTO reading_heads VALUES('object','reading:before',1)")
        writer.commit()
        from lion_studio import workspace_db
        original = workspace_db._copy_table
        def concurrent_write(source, target, table, sql, snapshot_hash):
            result = original(source, target, table, sql, snapshot_hash)
            writer.execute("UPDATE reading_heads SET reading_id='reading:after',sequence=2")
            writer.commit()
            return result
        with patch.object(workspace_db, "_copy_table", side_effect=concurrent_write):
            with self.assertRaisesRegex(WorkspaceMigrationError, "changed during migration"):
                with connect_workspace(self.root):
                    pass
        with connect_workspace(self.root) as db:
            self.assertEqual(tuple(db.execute("SELECT reading_id,sequence FROM reading_heads").fetchone()),
                             ("reading:after",2))
            self.assertEqual(db.execute("SELECT count(*) FROM workspace_legacy_imports").fetchone()[0],1)

    def test_conflict_rolls_back_all_imported_tables_and_keeps_existing_project(self):
        self.legacy_fixture()
        with sqlite3.connect(database_path(self.root)) as db:
            db.execute("CREATE TABLE routing_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            db.execute("INSERT INTO routing_meta VALUES('broker_id','existing-other-broker')")
        with self.assertRaisesRegex(WorkspaceMigrationError, "Conflicting legacy row"):
            Store(self.root)
        with sqlite3.connect(database_path(self.root)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM projects").fetchone()[0], 1)
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='catalogs'").fetchone())
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='workspace_schema_migrations'").fetchone())
            db.execute("DELETE FROM routing_meta")
        # A corrected collision can retry the whole transaction once.
        self.assertEqual(Store(self.root).get(self.project["project_id"]), self.project)
        self.assertEqual(len(migration_status(self.root)["legacy"]), 6)

    def test_identical_existing_rows_are_kept_but_rowid_collisions_fail_closed(self):
        with sqlite3.connect(self.root / 'control.sqlite3') as db:
            db.execute("CREATE TABLE programs(id TEXT, revision INTEGER, name TEXT, document TEXT, PRIMARY KEY(id,revision))")
            db.execute("INSERT INTO programs VALUES('same',1,'Name','{}')")
        with sqlite3.connect(database_path(self.root)) as db:
            db.execute("CREATE TABLE programs(id TEXT, revision INTEGER, name TEXT, document TEXT, PRIMARY KEY(id,revision))")
            db.execute("INSERT INTO programs VALUES('same',1,'Name','{}')")
        with connect_workspace(self.root) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM programs").fetchone()[0], 1)
        receipt = migration_status(self.root)["legacy"][0]
        self.assertEqual(json.loads(receipt["tables_json"])["programs"]["identical_existing_rows"], 1)
        with tempfile.TemporaryDirectory() as other:
            other = Path(other)
            for filename, identifier in (("control.sqlite3", "new"), ("studio.sqlite3", "existing")):
                with sqlite3.connect(other / filename) as db:
                    db.execute("CREATE TABLE programs(id TEXT, revision INTEGER, name TEXT, document TEXT, PRIMARY KEY(id,revision))")
                    db.execute("INSERT INTO programs VALUES(?,1,'Name','{}')", (identifier,))
            with self.assertRaisesRegex(WorkspaceMigrationError, "rowid collision"):
                with connect_workspace(other):
                    pass

    def test_null_primary_keys_fail_explicitly_instead_of_deduplicating_rows(self):
        with sqlite3.connect(self.root / "control.sqlite3") as db:
            db.execute("CREATE TABLE programs(id TEXT,revision INTEGER,name TEXT,document TEXT,PRIMARY KEY(id,revision))")
            db.executemany("INSERT INTO programs VALUES(NULL,1,'Name','{}')", [(),()])
        with self.assertRaisesRegex(WorkspaceMigrationError, "NULL legacy primary key"):
            with connect_workspace(self.root):
                pass
        with sqlite3.connect(self.root / "control.sqlite3") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM programs").fetchone()[0], 2)

    def test_corrupt_or_unknown_legacy_schema_never_commits_partial_import(self):
        (self.root / 'knowledge.sqlite3').write_bytes(b'not a sqlite database')
        with self.assertRaises(WorkspaceMigrationError):
            with connect_workspace(self.root):
                pass
        (self.root / 'knowledge.sqlite3').unlink()
        with sqlite3.connect(self.root / 'knowledge.sqlite3') as db:
            db.execute("CREATE TABLE unknown_private_data(id TEXT PRIMARY KEY,document TEXT)")
        with self.assertRaisesRegex(WorkspaceMigrationError, "Unsupported legacy schema object"):
            with connect_workspace(self.root):
                pass
        with sqlite3.connect(database_path(self.root)) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='workspace_schema_migrations'").fetchone())

    def test_interrupted_import_rolls_back_and_retries_without_duplicate_events(self):
        self.legacy_fixture()
        from lion_studio import workspace_db
        original = workspace_db._import_legacy
        def interrupted(db, workspace, filename):
            original(db, workspace, filename)
            if filename == 'readings.sqlite3':
                raise RuntimeError('simulated power loss before commit')
        with patch.object(workspace_db, '_import_legacy', side_effect=interrupted), self.assertRaises(RuntimeError):
            Store(self.root)
        self.assertEqual(len(ReadingStore(self.root).history('object:test')['items']), 2)
        self.assertEqual(len(migration_status(self.root)['legacy']), 6)

    def test_later_legacy_write_is_diagnosed_and_is_never_reimported(self):
        self.legacy_fixture()
        Store(self.root)
        with sqlite3.connect(self.root / 'readings.sqlite3') as db:
            db.execute("UPDATE reading_heads SET reading_id='reading:foreign'")
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always', LegacyDatabaseChangedWarning)
            current = ReadingStore(self.root).get(identity_ref='object:test')['observation']
            status = migration_status(self.root)
        self.assertEqual(current, self.reading.to_dict())
        self.assertTrue(any(isinstance(item.message, LegacyDatabaseChangedWarning) for item in caught))
        self.assertEqual(next(item for item in status['legacy'] if item['filename']=='readings.sqlite3')['state'],
                         'LEGACY_CHANGED_NOT_REIMPORTED')

    def test_concurrent_first_open_and_optimistic_writes_share_one_migration(self):
        self.legacy_fixture()
        def open_store(_):
            return Store(self.root).get(self.project['project_id'])
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(list(pool.map(open_store, range(16))), [self.project] * 16)
        def write(number):
            candidate = dict(self.project, name=str(number))
            try:
                Store(self.root).save(candidate, self.project['revision'])
                return 'saved'
            except ConflictError:
                return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(write, [1,2])), ['saved','conflict'])
        with connect_workspace(self.root) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM workspace_schema_migrations').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT count(*) FROM workspace_legacy_imports').fetchone()[0], 6)
        self.assertEqual(Store(self.root).verify(self.project['project_id'])['revisions'], 3)

    def test_separate_processes_can_initialize_the_same_workspace(self):
        self.legacy_fixture()
        script = "from lion_studio.store import Store; import sys; print(len(Store(sys.argv[1]).list_projects()))"
        processes = [subprocess.Popen([sys.executable, '-c', script, str(self.root)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(3)]
        for process in processes:
            out, err = process.communicate(timeout=30)
            self.assertEqual(process.returncode, 0, err)
            self.assertEqual(out.strip(), '1')
        self.assertEqual(len(migration_status(self.root)['legacy']), 6)

    def test_fresh_workspace_creates_no_legacy_database_files_and_rolls_back_caller_errors(self):
        stores = [Store(self.root), CatalogStore(self.root, seed=False), KnowledgeStore(self.root),
                  ReadingStore(self.root), ProgramStore(self.root), StudioBroker(self.root), RoutingBroker(self.root)]
        self.assertEqual({item.path for item in stores}, {database_path(self.root)})
        self.assertEqual(sorted(path.name for path in self.root.glob('*.sqlite3')), ['studio.sqlite3'])
        with self.assertRaises(RuntimeError):
            with connect_workspace(self.root) as db:
                db.execute("INSERT INTO routing_meta VALUES('rollback','yes')")
                raise RuntimeError('caller failure')
        with connect_workspace(self.root) as db:
            self.assertIsNone(db.execute("SELECT value FROM routing_meta WHERE key='rollback'").fetchone())
            self.assertEqual(db.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
            self.assertEqual(db.execute('PRAGMA synchronous').fetchone()[0], 2)
            self.assertEqual(db.execute('PRAGMA busy_timeout').fetchone()[0], 30000)


if __name__ == '__main__':
    unittest.main()
