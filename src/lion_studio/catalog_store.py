"""Versioned large architecture catalogs, independent of bounded 3D projects."""
from __future__ import annotations

from .workspace_db import database_path, connect_workspace

from contextlib import contextmanager
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
import zlib

from .store import ConflictError, IntegrityError, canonical, digest, now


class CatalogStore:
    """Immutable snapshots with a disposable, revision-pinned SQLite projection.

    ``get`` verifies the complete snapshot. Indexed reads verify returned record
    hashes and their snapshot pin without decompressing unrelated source data.
    The projection can always be rebuilt from a verified immutable snapshot.
    """

    INDEX_SCHEMA = 3

    def __init__(self, workspace, seed=True):
        self.path = database_path(workspace)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS catalogs(
                    id TEXT PRIMARY KEY, revision INTEGER NOT NULL, summary TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS catalog_revisions(
                    id TEXT NOT NULL, revision INTEGER NOT NULL, document BLOB NOT NULL,
                    sha256 TEXT NOT NULL, previous_hash TEXT NOT NULL, created_at TEXT NOT NULL,
                    reason TEXT NOT NULL, PRIMARY KEY(id, revision));
                CREATE TABLE IF NOT EXISTS live_catalog_objects(
                    sha256 TEXT PRIMARY KEY, payload BLOB NOT NULL) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS simulation_runs(
                    run_id TEXT PRIMARY KEY, catalog_id TEXT, process_id TEXT, created_at TEXT NOT NULL,
                    sha256 TEXT NOT NULL, document BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS catalog_index_revisions(
                    catalog_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    snapshot_sha256 TEXT NOT NULL, index_schema INTEGER NOT NULL,
                    node_count INTEGER NOT NULL, relation_count INTEGER NOT NULL,
                    fts_ready INTEGER NOT NULL, indexed_at TEXT NOT NULL,
                    PRIMARY KEY(catalog_id, revision));
                CREATE TABLE IF NOT EXISTS catalog_node_index(
                    catalog_id TEXT NOT NULL, revision INTEGER NOT NULL, node_id TEXT NOT NULL,
                    parent_id TEXT, kind TEXT NOT NULL, repository_id TEXT NOT NULL,
                    path TEXT NOT NULL, name TEXT NOT NULL, searchable TEXT NOT NULL,
                    child_count INTEGER NOT NULL, document TEXT NOT NULL, sha256 TEXT NOT NULL,
                    compact TEXT NOT NULL, compact_sha256 TEXT NOT NULL,
                    PRIMARY KEY(catalog_id, revision, node_id));
                CREATE INDEX IF NOT EXISTS catalog_nodes_parent ON catalog_node_index(catalog_id, revision, parent_id);
                CREATE INDEX IF NOT EXISTS catalog_nodes_kind ON catalog_node_index(catalog_id, revision, kind);
                CREATE INDEX IF NOT EXISTS catalog_nodes_sort ON catalog_node_index(catalog_id, revision, repository_id, path, kind, name, node_id);
                CREATE TABLE IF NOT EXISTS catalog_node_layers(
                    catalog_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    layer_id TEXT NOT NULL, node_id TEXT NOT NULL,
                    PRIMARY KEY(catalog_id, revision, layer_id, node_id));
                CREATE TABLE IF NOT EXISTS catalog_relation_index(
                    catalog_id TEXT NOT NULL, revision INTEGER NOT NULL, relation_id TEXT NOT NULL,
                    source_id TEXT NOT NULL, target_id TEXT NOT NULL,
                    design_source_id TEXT NOT NULL, design_target_id TEXT NOT NULL,
                    ordinal INTEGER NOT NULL, document TEXT NOT NULL, sha256 TEXT NOT NULL,
                    PRIMARY KEY(catalog_id, revision, relation_id));
                CREATE INDEX IF NOT EXISTS catalog_relations_source ON catalog_relation_index(catalog_id, revision, source_id, ordinal);
                CREATE INDEX IF NOT EXISTS catalog_relations_target ON catalog_relation_index(catalog_id, revision, target_id, ordinal);
                CREATE INDEX IF NOT EXISTS catalog_relations_design_source ON catalog_relation_index(catalog_id, revision, design_source_id, ordinal);
                CREATE INDEX IF NOT EXISTS catalog_relations_design_target ON catalog_relation_index(catalog_id, revision, design_target_id, ordinal);
            """)
            try:
                db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS catalog_node_search USING fts5(searchable, tokenize='trigram')")
                self.fts_available = True
            except sqlite3.OperationalError:
                # Some supported Python/SQLite builds omit FTS5 or its trigram
                # tokenizer. Ordinary indexes and identical substring semantics
                # remain available; no extension or network service is required.
                self.fts_available = False
        if seed:
            from .architecture import bundled_catalog
            bundled = bundled_catalog()
            with self.connect() as db:
                exists = db.execute("SELECT 1 FROM catalogs WHERE id=?", (bundled["catalog_id"],)).fetchone()
            if not exists:
                try:
                    self.save(bundled, None, "Dołączony atlas źródłowy; nie jest bieżącą obserwacją Git/runtime")
                except ConflictError:
                    pass

    @contextmanager
    def connect(self):
        with connect_workspace(self.path.parent) as db:
            yield db

    def list_catalogs(self, include_archived=False, archived_only=False):
        if type(include_archived) is not bool or type(archived_only) is not bool:
            raise ValueError("Flagi archiwum muszą być wartościami logicznymi")
        with self.connect() as db:
            items = [json.loads(row[0]) for row in db.execute("SELECT summary FROM catalogs ORDER BY id")]
        return [item for item in items if
                (not archived_only or item.get("archived", False)) and
                (include_archived or archived_only or not item.get("archived", False))]

    @staticmethod
    def _decode_snapshot(row, db):
        from . import live_catalog_storage as shared
        try:
            raw = row["document"]
            document = shared.decode(db, raw) if raw.startswith(shared.PREFIX) else json.loads(gzip.decompress(raw))
        except (ValueError, OSError, EOFError) as exc:
            raise IntegrityError("Uszkodzony zapis katalogu") from exc
        if digest(document) != row["sha256"]:
            raise IntegrityError("Niezgodny digest katalogu")
        return document

    def get(self, catalog_id, revision=None):
        with self.connect() as db:
            if revision is None:
                row = db.execute("SELECT r.* FROM catalog_revisions r JOIN catalogs c ON c.id=r.id AND c.revision=r.revision WHERE c.id=?", (catalog_id,)).fetchone()
            else:
                row = db.execute("SELECT * FROM catalog_revisions WHERE id=? AND revision=?", (catalog_id, revision)).fetchone()
            if row is None:
                raise KeyError("Nie znaleziono katalogu lub rewizji")
            return self._decode_snapshot(row, db)

    def _write_index(self, db, document, snapshot_sha256):
        """Called inside the same transaction as snapshot save or lazy backfill."""
        from .architecture import _compact, _design_endpoint, _index
        cid, revision = document["catalog_id"], document["revision"]
        old_rows = db.execute("SELECT rowid FROM catalog_node_index WHERE catalog_id=? AND revision=?", (cid, revision)).fetchall()
        if self.fts_available and old_rows:
            db.executemany("DELETE FROM catalog_node_search WHERE rowid=?", ((row[0],) for row in old_rows))
        for table in ("catalog_node_layers", "catalog_node_index", "catalog_relation_index", "catalog_index_revisions"):
            db.execute(f"DELETE FROM {table} WHERE catalog_id=? AND revision=?", (cid, revision))
        nodes, children, _, _ = _index(document)
        rows, layers = [], []
        for identity, node in nodes.items():
            searchable = " ".join(str(node.get(k, "")) for k in ("id", "name", "path", "kind", "repository_id"))
            searchable += " " + str(node.get("semantic", {}).get("role", ""))
            compact = _compact(node, children)
            rows.append((cid, revision, identity, node.get("parent_id"), node.get("kind", ""),
                         node.get("repository_id") or "", node.get("path", ""), node.get("name", ""),
                         searchable.casefold(), len(children.get(identity, [])), self._pack_record(node), digest(node),
                         b"LC1\0", digest(compact)))
            layers.extend((cid, revision, layer, identity) for layer in set(node.get("layer_ids", [])))
        db.executemany("INSERT INTO catalog_node_index VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        db.executemany("INSERT INTO catalog_node_layers VALUES(?,?,?,?)", layers)
        if self.fts_available:
            db.execute("INSERT INTO catalog_node_search(rowid,searchable) SELECT rowid,searchable FROM catalog_node_index WHERE catalog_id=? AND revision=?", (cid, revision))
        relations = document.get("relations", [])
        db.executemany("INSERT INTO catalog_relation_index VALUES(?,?,?,?,?,?,?,?,?,?)", (
            (cid, revision, relation["id"], relation["source"], relation["target"],
             _design_endpoint(relation, "source")["artifact_id"], _design_endpoint(relation, "target")["artifact_id"],
             ordinal, self._pack_record(relation), digest(relation)) for ordinal, relation in enumerate(relations)))
        db.execute("INSERT INTO catalog_index_revisions VALUES(?,?,?,?,?,?,?,?)",
                   (cid, revision, snapshot_sha256, self.INDEX_SCHEMA, len(nodes), len(relations), int(self.fts_available), now()))

    def _ensure_index(self, catalog_id, revision=None):
        if revision is not None and (isinstance(revision, bool) or not isinstance(revision, int) or revision < 1):
            raise ValueError("revision musi być dodatnią liczbą całkowitą lub null")
        with self.connect() as db:
            if revision is None:
                row = db.execute("SELECT r.revision,r.sha256 FROM catalog_revisions r JOIN catalogs c ON c.id=r.id AND c.revision=r.revision WHERE c.id=?", (catalog_id,)).fetchone()
            else:
                row = db.execute("SELECT revision,sha256 FROM catalog_revisions WHERE id=? AND revision=?", (catalog_id, revision)).fetchone()
            if row is None:
                raise KeyError("Nie znaleziono katalogu lub rewizji")
            revision = row["revision"]
            marker = db.execute("SELECT * FROM catalog_index_revisions WHERE catalog_id=? AND revision=?", (catalog_id, revision)).fetchone()
            if marker is not None and marker["snapshot_sha256"] != row["sha256"]:
                raise IntegrityError("Indeks wskazuje inny digest rewizji katalogu")
            if marker is not None and marker["index_schema"] == self.INDEX_SCHEMA and (not self.fts_available or marker["fts_ready"]):
                return revision
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM catalog_revisions WHERE id=? AND revision=?", (catalog_id, revision)).fetchone()
            if row is None:
                raise KeyError("Nie znaleziono katalogu lub rewizji")
            marker = db.execute("SELECT * FROM catalog_index_revisions WHERE catalog_id=? AND revision=?", (catalog_id, revision)).fetchone()
            if marker is None or marker["index_schema"] != self.INDEX_SCHEMA or (self.fts_available and not marker["fts_ready"]):
                self._write_index(db, self._decode_snapshot(row, db), row["sha256"])
            elif marker["snapshot_sha256"] != row["sha256"]:
                raise IntegrityError("Indeks wskazuje inny digest rewizji katalogu")
        return revision

    @staticmethod
    def _pack_record(document):
        # Search/filter columns stay ordinary indexed SQL values. Only the
        # returned record is decompressed, rather than the entire architecture.
        return b"LZ1\0" + zlib.compress(canonical(document).encode("utf-8"), level=3)

    @staticmethod
    def _read_record(row, compact=False):
        key = "compact" if compact else "document"
        hash_key = "compact_sha256" if compact else "sha256"
        try:
            payload = row[key]
            if compact and payload == b"LC1\0":
                from .architecture import _compact
                node = CatalogStore._read_record(row)
                result = _compact(node, {node["id"]: range(row["child_count"])})
                if digest(result) != row[hash_key]:
                    raise IntegrityError("Niezgodny digest rekordu indeksu katalogu")
                return result
            if isinstance(payload, bytes):
                if not payload.startswith(b"LZ1\0"):
                    raise ValueError("Nieznany format kompresji rekordu")
                payload = zlib.decompress(payload[4:])
            result = json.loads(payload)
        except (ValueError, TypeError, zlib.error) as exc:
            raise IntegrityError("Uszkodzony rekord indeksu katalogu") from exc
        if digest(result) != row[hash_key]:
            raise IntegrityError("Niezgodny digest rekordu indeksu katalogu")
        return result

    def query(self, catalog_id, query="", kind="", layer="", parent_id=None,
              offset=0, limit=100, revision=None):
        """Same deterministic result as architecture.query_catalog, without full decode."""
        from .architecture import _integer
        offset = _integer(offset, "offset", 0, 10_000_000)
        limit = _integer(limit, "limit", 1, 500)
        if not all(isinstance(value, str) for value in (query, kind, layer)):
            raise ValueError("query, kind oraz layer muszą być tekstem.")
        if parent_id is not None and not isinstance(parent_id, str):
            raise ValueError("parent_id musi być tekstem lub null.")
        revision = self._ensure_index(catalog_id, revision)
        conditions, args = ["n.catalog_id=?", "n.revision=?"], [catalog_id, revision]
        with self.connect() as db:
            if parent_id and not db.execute("SELECT 1 FROM catalog_node_index WHERE catalog_id=? AND revision=? AND node_id=?", (catalog_id, revision, parent_id)).fetchone():
                raise ValueError("Nieznany rodzic w katalogu.")
            if parent_id is not None:
                if parent_id:
                    conditions.append("n.parent_id=?")
                    args.append(parent_id)
                else:
                    conditions.append("n.parent_id IS NULL")
            if kind:
                conditions.append("n.kind=?")
                args.append(kind)
            if layer:
                conditions.append("EXISTS(SELECT 1 FROM catalog_node_layers l WHERE l.catalog_id=n.catalog_id AND l.revision=n.revision AND l.node_id=n.node_id AND l.layer_id=?)")
                args.append(layer)
            words = query.casefold().split()
            # FTS only narrows candidates. instr enforces the legacy literal
            # substring semantics, including punctuation, %, _ and Unicode.
            long_words = [word for word in words if len(word) >= 3 and word.isprintable()]
            if self.fts_available and long_words:
                conditions.append("n.rowid IN (SELECT rowid FROM catalog_node_search WHERE catalog_node_search MATCH ?)")
                args.append(" AND ".join('"' + word.replace('"', '""') + '"' for word in long_words))
            for word in words:
                conditions.append("instr(n.searchable,?)>0")
                args.append(word)
            where = " AND ".join(conditions)
            # For a small directory/root page, choosing the global sort index
            # would otherwise scan an entire revision to avoid a tiny sort.
            source = "catalog_node_index AS n" + (" INDEXED BY catalog_nodes_parent" if parent_id is not None else "")
            total = db.execute("SELECT count(*) FROM " + source + " WHERE " + where, args).fetchone()[0]
            rows = db.execute("SELECT n.* FROM " + source + " WHERE " + where +
                              " ORDER BY n.repository_id,n.path,n.kind,n.name,n.node_id LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
        return {"items": [self._read_record(row, compact=True) for row in rows], "total": total,
                "offset": offset, "limit": limit, "has_more": offset + limit < total}

    def node_detail(self, catalog_id, node_id, offset=0, limit=100, revision=None):
        from .architecture import _integer
        offset = _integer(offset, "offset", 0, 10_000_000)
        limit = _integer(limit, "limit", 1, 500)
        if not isinstance(node_id, str):
            raise ValueError("node_id musi być tekstem.")
        revision = self._ensure_index(catalog_id, revision)
        with self.connect() as db:
            row = db.execute("SELECT * FROM catalog_node_index WHERE catalog_id=? AND revision=? AND node_id=?", (catalog_id, revision, node_id)).fetchone()
            if row is None:
                raise ValueError("Nieznany węzeł katalogu.")
            node = self._read_record(row)
            ancestors, visited = [], {node_id}
            parent = node.get("parent_id")
            while parent is not None and parent not in visited:
                visited.add(parent)
                ancestor = db.execute("SELECT * FROM catalog_node_index WHERE catalog_id=? AND revision=? AND node_id=?", (catalog_id, revision, parent)).fetchone()
                if ancestor is None:
                    raise IntegrityError("Brak rodzica w indeksie katalogu")
                ancestors.append(self._read_record(ancestor, compact=True))
                parent = ancestor["parent_id"]
            counts, relations = {}, {}
            for label, column in (("incoming", "target_id"), ("outgoing", "source_id")):
                values = (catalog_id, revision, node_id)
                counts[label] = db.execute(f"SELECT count(*) FROM catalog_relation_index WHERE catalog_id=? AND revision=? AND {column}=?", values).fetchone()[0]
                selected = db.execute(f"SELECT document,sha256 FROM catalog_relation_index WHERE catalog_id=? AND revision=? AND {column}=? ORDER BY ordinal LIMIT ? OFFSET ?", (*values, limit, offset)).fetchall()
                relations[label] = [self._read_record(relation) for relation in selected]
        return {"node": node, "ancestors": list(reversed(ancestors)), **relations,
                "incoming_total": counts["incoming"], "outgoing_total": counts["outgoing"],
                "children_count": row["child_count"], "offset": offset, "limit": limit}

    def status(self):
        """Operational database facts; no decompression, repair or source execution."""
        with self.connect() as db:
            counts = {key: db.execute("SELECT count(*) FROM " + table).fetchone()[0] for key, table in (
                ("catalog_count", "catalogs"), ("revision_count", "catalog_revisions"),
                ("indexed_revision_count", "catalog_index_revisions"), ("node_entries", "catalog_node_index"),
                ("relation_entries", "catalog_relation_index"), ("simulation_count", "simulation_runs"))}
            journal_mode = db.execute("PRAGMA journal_mode").fetchone()[0]
        sizes = {suffix or "database": Path(str(self.path) + suffix).stat().st_size if Path(str(self.path) + suffix).exists() else 0
                 for suffix in ("", "-wal", "-shm")}
        return {"schema": "lion.catalog-storage-status/v1", "index_schema": self.INDEX_SCHEMA,
                "engine": "SQLite", "search_engine": "FTS5_TRIGRAM" if self.fts_available else "SQLITE_LITERAL_SUBSTRING",
                "journal_mode": journal_mode, "bytes": sizes, **counts,
                "index_policy": "VERIFIED_SNAPSHOT_LAZY_BACKFILL_PER_REVISION",
                "indexed_read_integrity": "RETURNED_RECORD_DIGEST_AND_SNAPSHOT_PIN"}

    def history(self, catalog_id):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT revision,sha256,previous_hash,created_at,reason FROM catalog_revisions WHERE id=? ORDER BY revision", (catalog_id,))]

    def save_live(self, catalog, base_catalog_id=None):
        """Publish an independently restorable r1 checkpoint, sharing unchanged shards.

        A previous pin may belong to a different source or be absent after a
        restart. Content addresses support both cases without an ancestor dependency.
        """
        if not str(catalog.get("catalog_id", "")).startswith("live-catalog:"):
            raise ValueError("Checkpoint wymaga tożsamości katalogu LIVE.")
        return self.save(catalog, None, "Przygotowanie obserwacji źródeł", _live_checkpoint=True)

    def save(self, catalog, expected_revision=None, reason="Edycja architektury", *, _lifecycle_change=False, _live_checkpoint=False):
        from .architecture import validate_catalog, catalog_summary
        issues = validate_catalog(catalog)
        errors = [i for i in issues if i.get("severity", "error") == "error"]
        if errors:
            raise ValueError("Niepoprawny katalog: " + "; ".join(str(i.get("message", i)) for i in errors[:8]))
        if isinstance(expected_revision, bool) or (expected_revision is not None and not isinstance(expected_revision, int)):
            raise ValueError("expected_revision musi być liczbą całkowitą lub null")
        if type(_lifecycle_change) is not bool:
            raise ValueError("_lifecycle_change musi być wartością logiczną")
        if _live_checkpoint:
            # r1 is fixed for this immutable ID. Freeze once, and bind its full
            # digest to exactly those bytes before constructing shared shards.
            encoded = canonical({**catalog, "revision": 1}).encode("utf-8")
            checkpoint_sha = hashlib.sha256(encoded).hexdigest()
            doc = json.loads(encoded)
        else:
            doc = json.loads(canonical(catalog))
        cid = doc["catalog_id"]
        if _live_checkpoint:
            from . import live_catalog_storage as shared
            raw, objects = shared.prepare(doc)
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT revision,summary FROM catalogs WHERE id=?", (cid,)).fetchone()
            actual = current[0] if current else None
            if expected_revision != actual:
                raise ConflictError(f"Katalog zmienił się: oczekiwano {expected_revision}, jest {actual}. Odśwież katalog.")
            if current and json.loads(current["summary"]).get("archived", False) and not _lifecycle_change:
                raise ConflictError("CATALOG_ARCHIVED_READ_ONLY: Najpierw przywróć model z archiwum.")
            revision = (actual or 0) + 1
            previous = db.execute("SELECT sha256 FROM catalog_revisions WHERE id=? AND revision=?", (cid, actual)).fetchone()
            doc["revision"] = revision
            sha = checkpoint_sha if _live_checkpoint else digest(doc)
            summary = catalog_summary(doc)
            summary.update({"catalog_id": cid, "revision": revision, "sha256": sha})
            lifecycle = doc.get("metadata", {}).get("lifecycle", {})
            summary.update(lifecycle_status=lifecycle.get("status", "ACTIVE"),
                           archived=lifecycle.get("status") == "ARCHIVED")
            if _live_checkpoint:
                shared.store_objects(db, objects)
            else:
                raw = gzip.compress(canonical(doc).encode("utf-8"), mtime=0)
            db.execute("INSERT INTO catalog_revisions VALUES(?,?,?,?,?,?,?)", (cid, revision, raw, sha, previous[0] if previous else "", now(), str(reason)[:2000]))
            db.execute("INSERT OR REPLACE INTO catalogs VALUES(?,?,?)", (cid, revision, canonical(summary)))
            if not _live_checkpoint:
                self._write_index(db, doc, sha)
        return summary

    def restore(self, catalog_id, revision, expected_revision):
        old = self.get(catalog_id, revision)
        return self.save(old, expected_revision, f"Przywrócenie rewizji {revision} jako nowej rewizji")

    def _set_archive(self, catalog_id, expected_revision, archived, reason):
        """Archive the model as another immutable snapshot, retaining all nodes."""
        if type(expected_revision) is not int or expected_revision < 1:
            raise ValueError("expected_revision musi być dodatnią liczbą całkowitą")
        document = self.get(catalog_id)
        if document["revision"] != expected_revision:
            raise ConflictError(f"Katalog ma rewizję {document['revision']}; oczekiwano {expected_revision}.")
        lifecycle = document.setdefault("metadata", {}).setdefault("lifecycle", {})
        if (lifecycle.get("status") == "ARCHIVED") == archived:
            raise ValueError("Katalog jest już w archiwum" if archived else "Katalog nie jest w archiwum")
        lifecycle.update(status="ARCHIVED" if archived else "ACTIVE", reason=str(reason)[:2000])
        lifecycle["archived_at" if archived else "restored_at"] = now()
        return self.save(document, expected_revision, reason, _lifecycle_change=True)

    def archive(self, catalog_id, expected_revision, reason="Archiwizacja katalogu"):
        return self._set_archive(catalog_id, expected_revision, True, reason)

    def restore_archive(self, catalog_id, expected_revision, reason="Przywrócenie katalogu z archiwum"):
        return self._set_archive(catalog_id, expected_revision, False, reason)

    def save_simulation(self, result, catalog_id=None):
        sha = digest(result)
        run_id = "simulation:" + sha
        raw = gzip.compress(canonical(result).encode("utf-8"), mtime=0)
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO simulation_runs VALUES(?,?,?,?,?,?)", (run_id, catalog_id, result.get("process_id"), now(), sha, raw))
        return run_id

    def list_simulations(self, catalog_id=None):
        with self.connect() as db:
            if catalog_id:
                rows = db.execute("SELECT run_id,catalog_id,process_id,created_at,sha256 FROM simulation_runs WHERE catalog_id=? ORDER BY created_at DESC LIMIT 100", (catalog_id,))
            else:
                rows = db.execute("SELECT run_id,catalog_id,process_id,created_at,sha256 FROM simulation_runs ORDER BY created_at DESC LIMIT 100")
            return [dict(row) for row in rows]

    def get_simulation(self, run_id):
        with self.connect() as db:
            row = db.execute("SELECT sha256,document FROM simulation_runs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError("Nie znaleziono symulacji")
        doc = json.loads(gzip.decompress(row["document"]))
        if digest(doc) != row["sha256"]:
            raise IntegrityError("Niezgodny digest symulacji")
        return doc
