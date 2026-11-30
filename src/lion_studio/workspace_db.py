"""One transactional SQLite database per workspace, with lossless R6 imports.

Legacy databases are opened read-only, including their committed WAL contents.
Only known durable tables are imported; disposable catalog/FTS projections are
rebuilt by their owning stores. Originals remain untouched as legacy backups.
A later legacy write is reported, never silently merged into the active R7 DB.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import struct
import threading
import time
import warnings

MIGRATION_VERSION = 1
BUSY_TIMEOUT_MS = 30000
LEGACY_TABLES = {
    "architecture.sqlite3": ("catalogs", "catalog_revisions", "simulation_runs"),
    "knowledge.sqlite3": ("knowledge_records", "knowledge_revisions"),
    "readings.sqlite3": ("readings", "reading_events", "reading_heads"),
    "control.sqlite3": ("programs",),
    "broker.sqlite3": ("broker_bindings", "broker_plans", "broker_runs", "broker_ledger"),
    "routing.sqlite3": ("routing_runs", "routing_meta"),
}
_COLUMNS = {
    "catalogs": ("id", "revision", "summary"),
    "catalog_revisions": ("id", "revision", "document", "sha256", "previous_hash", "created_at", "reason"),
    "simulation_runs": ("run_id", "catalog_id", "process_id", "created_at", "sha256", "document"),
    "knowledge_records": ("kind", "id", "revision", "project_id", "object_id", "object_kind", "catalog_id", "node_id", "title", "search_text", "updated_at", "document", "document_digest"),
    "knowledge_revisions": ("kind", "id", "revision", "document", "document_digest"),
    "readings": ("reading_id", "identity_ref", "document"),
    "reading_events": ("sequence", "identity_ref", "reading_id", "previous_reading_id", "status", "observed_at"),
    "reading_heads": ("identity_ref", "reading_id", "sequence"),
    "programs": ("id", "revision", "name", "document"),
    "broker_bindings": ("id", "document", "generation", "status", "pending_run"),
    "broker_plans": ("id", "document", "digest", "status", "created_at", "latest_run_id"),
    "broker_runs": ("id", "plan_id", "kind", "status", "document", "journal", "created_at"),
    "broker_ledger": ("seq", "kind", "subject", "document", "previous_hash", "event_hash"),
    "routing_runs": ("id", "created_at", "status", "request_json", "record_json"),
    "routing_meta": ("key", "value"),
}
_DERIVED = {
    "architecture.sqlite3": {"catalog_index_revisions", "catalog_node_index", "catalog_node_layers",
                              "catalog_relation_index", "catalog_node_search"},
    "knowledge.sqlite3": {"knowledge_search"},
}
for _filename, _prefix in (("architecture.sqlite3", "catalog_node_search"),
                           ("knowledge.sqlite3", "knowledge_search")):
    _DERIVED[_filename].update(_prefix + suffix for suffix in
                              ("_data", "_idx", "_content", "_docsize", "_config"))
_LOCKS_GUARD = threading.Lock()
_LOCKS: dict[str, threading.RLock] = {}
_WARNED_LEGACY: set[tuple[str, str]] = set()


class WorkspaceMigrationError(RuntimeError):
    """Migration stopped without committing imported tables or its marker."""


class LegacyDatabaseChangedWarning(UserWarning):
    """An inactive legacy backup changed after migration; it was not imported."""


def database_path(workspace) -> Path:
    return Path(workspace).resolve() / "studio.sqlite3"


def _quoted(name):
    return '"' + name.replace('"', '""') + '"'


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _file_signature(path):
    def one(candidate):
        try:
            stat = candidate.stat()
        except FileNotFoundError:
            return None
        return {"bytes": stat.st_size, "mtime_ns": stat.st_mtime_ns,
                "device": stat.st_dev, "inode": stat.st_ino}
    return {"database": one(path), "wal": one(Path(str(path) + "-wal"))}


def _hash_values(hasher, values):
    # Length-delimited SQLite values, including storage type and exact BLOB bytes.
    for value in values:
        if value is None:
            data = b"N"
        elif isinstance(value, bytes):
            data = b"B" + value
        elif isinstance(value, str):
            data = b"T" + value.encode("utf-8")
        elif isinstance(value, int):
            data = b"I" + str(value).encode("ascii")
        elif isinstance(value, float):
            data = b"R" + struct.pack(">d", value)
        else:
            raise WorkspaceMigrationError("Unsupported SQLite value during migration")
        hasher.update(str(len(data)).encode("ascii") + b":" + data)


def _same_values(left, right):
    return len(left) == len(right) and all(type(a) is type(b) and a == b for a, b in zip(left, right))


def _table_info(db, table):
    return [tuple(row) for row in db.execute("PRAGMA table_info(" + _quoted(table) + ")")]


def _copy_table(source, target, table, sql, snapshot_hash):
    source_info = _table_info(source, table)
    if not source_info:
        raise WorkspaceMigrationError("Legacy table has no readable schema: " + table)
    if tuple(row[1] for row in source_info) != _COLUMNS[table]:
        raise WorkspaceMigrationError("Unsupported legacy columns in table " + table + "; source was preserved")
    primary = sorted((row[5], row[1]) for row in source_info if row[5])
    if not primary:
        raise WorkspaceMigrationError("Legacy durable table lacks a primary key: " + table)
    existing = target.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    if existing is None:
        target.execute(sql)
    if _table_info(target, table) != source_info:
        raise WorkspaceMigrationError("Incompatible existing schema for legacy table: " + table)
    checked = [row[0] for row in source.execute("PRAGMA integrity_check(" + _quoted(table) + ")")]
    if checked != ["ok"]:
        raise WorkspaceMigrationError("Legacy table failed SQLite integrity check: " + table)
    columns = [row[1] for row in source_info]
    names = ",".join(map(_quoted, columns))
    predicate = " AND ".join(_quoted(name) + " IS ?" for _, name in primary)
    positions = [columns.index(name) for _, name in primary]
    rowid_alias = len(primary) == 1 and next(row[2].upper() for row in source_info if row[5]) == "INTEGER"
    without_rowid = "WITHOUT ROWID" in sql.upper()
    preserve_rowid = not rowid_alias and not without_rowid
    prefix = "rowid," if preserve_rowid else ""
    ordering = "rowid" if not without_rowid else ",".join(_quoted(name) for _, name in primary)
    _hash_values(snapshot_hash, [table, sql])
    copied = identical = total = 0
    for row in source.execute("SELECT " + prefix + names + " FROM " + _quoted(table) + " ORDER BY " + ordering):
        values = tuple(row)
        content = values[1:] if preserve_rowid else values
        key = tuple(content[position] for position in positions)
        if any(value is None for value in key):
            raise WorkspaceMigrationError("NULL legacy primary key in table " + table + "; source was preserved")
        previous = target.execute("SELECT " + names + " FROM " + _quoted(table) + " WHERE " + predicate, key).fetchone()
        _hash_values(snapshot_hash, values)
        total += 1
        if previous is not None:
            if not _same_values(tuple(previous), content):
                raise WorkspaceMigrationError("Conflicting legacy row in table " + table + "; existing data was not overwritten")
            identical += 1
            continue
        try:
            target.execute("INSERT INTO " + _quoted(table) + " (" + prefix + names + ") VALUES (" +
                           ",".join("?" for _ in values) + ")", values)
        except sqlite3.IntegrityError as exc:
            raise WorkspaceMigrationError("Legacy key/rowid collision in table " + table +
                                          "; existing data was not overwritten") from exc
        copied += 1
    # Preserve AUTOINCREMENT high-water marks even when the highest row was deleted.
    if source.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone():
        sequence = source.execute("SELECT seq FROM sqlite_sequence WHERE name=?", (table,)).fetchone()
        if sequence is not None:
            _hash_values(snapshot_hash, ["sqlite_sequence", table, sequence[0]])
            current = target.execute("SELECT seq FROM sqlite_sequence WHERE name=?", (table,)).fetchone()
            if current is None:
                target.execute("INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)", (table, sequence[0]))
            elif sequence[0] > current[0]:
                target.execute("UPDATE sqlite_sequence SET seq=? WHERE name=?", (sequence[0], table))
    return {"source_rows": total, "inserted_rows": copied, "identical_existing_rows": identical}


def _import_legacy(db, workspace, filename):
    path = workspace / filename
    before = _file_signature(path)
    if before["database"] is None:
        return
    if path.resolve() == database_path(workspace):
        raise WorkspaceMigrationError("Legacy path aliases the active database: " + filename)
    snapshot_hash = hashlib.sha256()
    tables, ignored = {}, []
    try:
        source = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
        try:
            source.execute("PRAGMA query_only=ON")
            source.execute("BEGIN")
            entries = source.execute("SELECT type,name,sql FROM sqlite_master WHERE type IN ('table','view','trigger') ORDER BY name").fetchall()
            for kind, name, sql in entries:
                if name in {"sqlite_sequence", "sqlite_stat1", "sqlite_stat2", "sqlite_stat3", "sqlite_stat4"}:
                    if name != "sqlite_sequence":
                        ignored.append(name)
                    continue
                if kind == "table" and name in _DERIVED.get(filename, set()):
                    ignored.append(name)
                    continue
                if kind != "table" or name not in LEGACY_TABLES[filename]:
                    raise WorkspaceMigrationError("Unsupported legacy schema object in " + filename + ": " + name)
            schemas = {name: sql for kind, name, sql in entries if kind == "table"}
            for table in LEGACY_TABLES[filename]:
                if table in schemas:
                    tables[table] = _copy_table(source, db, table, schemas[table], snapshot_hash)
        finally:
            source.close()
    except sqlite3.DatabaseError as exc:
        raise WorkspaceMigrationError("Cannot safely read legacy database " + filename + ": " + str(exc)) from exc
    after = _file_signature(path)
    if before != after:
        raise WorkspaceMigrationError("Legacy database changed during migration; stop old writers and retry: " + filename)
    db.execute("INSERT INTO workspace_legacy_imports VALUES(?,?,?,?,?,?,?)",
               (filename, str(path), _json(after), snapshot_hash.hexdigest(), _json(tables), _json(ignored),
                datetime.now(timezone.utc).isoformat()))


def _invalidate_imported_projections(db):
    # Existing destination indexes may predate newly imported durable rows.
    # Drop the virtual-table root first; SQLite owns its FTS shadow tables.
    imported = {row[0] for row in db.execute("SELECT filename FROM workspace_legacy_imports")}
    if "knowledge.sqlite3" in imported:
        db.execute("DROP TABLE IF EXISTS knowledge_search")
    if "architecture.sqlite3" in imported:
        for table in ("catalog_node_search", "catalog_index_revisions", "catalog_node_layers",
                      "catalog_node_index", "catalog_relation_index"):
            db.execute("DROP TABLE IF EXISTS " + _quoted(table))


def _initialize(db, workspace):
    try:
        present = db.execute("SELECT 1 FROM workspace_schema_migrations WHERE version=?", (MIGRATION_VERSION,)).fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        present = None
    if present:
        return
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("CREATE TABLE IF NOT EXISTS workspace_schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL, details TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS workspace_legacy_imports (filename TEXT PRIMARY KEY, source_path TEXT NOT NULL, source_signature TEXT NOT NULL, snapshot_digest TEXT NOT NULL, tables_json TEXT NOT NULL, rebuilt_projections_json TEXT NOT NULL, imported_at TEXT NOT NULL)")
        if not db.execute("SELECT 1 FROM workspace_schema_migrations WHERE version=?", (MIGRATION_VERSION,)).fetchone():
            for filename in LEGACY_TABLES:
                _import_legacy(db, workspace, filename)
            _invalidate_imported_projections(db)
            for row in db.execute("SELECT filename,source_signature FROM workspace_legacy_imports"):
                if _file_signature(workspace / row[0]) != json.loads(row[1]):
                    raise WorkspaceMigrationError("Legacy database changed during migration; stop old writers and retry: " + row[0])
            db.execute("INSERT INTO workspace_schema_migrations VALUES(?,?,?)",
                       (MIGRATION_VERSION, datetime.now(timezone.utc).isoformat(),
                        _json({"active_database": "studio.sqlite3", "legacy_policy": "READ_ONLY_IMPORT_ONCE",
                               "projection_policy": "REBUILD_DERIVED_FTS_AND_CATALOG_INDEXES"})))
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _legacy_states(db, workspace):
    imported = {row["filename"]: dict(row) for row in db.execute("SELECT * FROM workspace_legacy_imports ORDER BY filename")}
    result = []
    for filename in LEGACY_TABLES:
        signature = _file_signature(workspace / filename)
        row = imported.get(filename)
        if row is not None:
            state = "LEGACY_UNCHANGED" if signature == json.loads(row["source_signature"]) else "LEGACY_CHANGED_NOT_REIMPORTED"
            result.append({**row, "state": state, "current_signature": signature})
        elif signature["database"] is not None:
            result.append({"filename": filename, "state": "LEGACY_ADDED_AFTER_MIGRATION_NOT_IMPORTED",
                           "current_signature": signature})
    return result


def _warn_legacy_changes(db, workspace):
    for item in _legacy_states(db, workspace):
        if item["state"] == "LEGACY_UNCHANGED":
            continue
        key = (str(workspace / item["filename"]), _json(item["current_signature"]))
        with _LOCKS_GUARD:
            if key in _WARNED_LEGACY:
                continue
            _WARNED_LEGACY.add(key)
        warnings.warn(item["filename"] + " changed or appeared after migration; it remains an inactive legacy backup "
                      "and was NOT reimported. See migration_status(workspace).", LegacyDatabaseChangedWarning, stacklevel=3)


@contextmanager
def connect_workspace(workspace):
    """Open the active workspace DB; commit on success and rollback on error.

    Initial import is serialized by a per-workspace thread lock and SQLite's
    BEGIN IMMEDIATE writer lock across processes. Store methods may start their
    own explicit transactions after this helper has finished initialization.
    """
    path = database_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault(str(path), threading.RLock())
    db = sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA busy_timeout=" + str(BUSY_TIMEOUT_MS))
        db.execute("PRAGMA synchronous=FULL")
        with lock:
            deadline = time.monotonic() + BUSY_TIMEOUT_MS / 1000
            while True:
                try:
                    db.execute("PRAGMA journal_mode=WAL")
                    break
                except sqlite3.OperationalError as exc:
                    if "locked" not in str(exc) or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.02)
            _initialize(db, path.parent)
            _warn_legacy_changes(db, path.parent)
        with db:
            yield db
    finally:
        db.close()


def migration_status(workspace):
    """Report migration receipts and stale legacy backups without reading them."""
    with connect_workspace(workspace) as db:
        versions = [dict(row) for row in db.execute("SELECT * FROM workspace_schema_migrations ORDER BY version")]
        legacy = _legacy_states(db, database_path(workspace).parent)
    return {"schema": "lion.workspace-database-status/v1", "database": str(database_path(workspace)),
            "active_database_count": 1, "migrations": versions, "legacy": legacy}
