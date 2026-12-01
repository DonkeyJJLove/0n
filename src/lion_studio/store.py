"""Transactional design history. Hashes detect changes, not actor identity."""
from __future__ import annotations

from .workspace_db import database_path, connect_workspace

import copy
import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from pathlib import Path


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


class ConflictError(Exception):
    pass


class IntegrityError(Exception):
    pass


def changes(old, new, path="", *, exact_json=False):
    """Compact structural delta. exact_json compares leaves as encoded by digest()."""
    if not exact_json and old == new:
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        result = []
        for key in sorted(old.keys() | new.keys()):
            p = path + "/" + str(key).replace("~", "~0").replace("/", "~1")
            if key not in old:
                result.append({"op": "add", "path": p, "after_digest": digest(new[key])})
            elif key not in new:
                result.append({"op": "remove", "path": p, "before_digest": digest(old[key])})
            else:
                result.extend(changes(old[key], new[key], p, exact_json=exact_json))
        return result
    # Arrays are atomic in the delta. Compare them (and scalars) here so
    # nested dictionaries are traversed only once in exact mode.
    if exact_json and canonical(old) == canonical(new):
        return []
    return [{"op": "replace", "path": path or "/", "before_digest": digest(old), "after_digest": digest(new)}]


class Store:
    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.path = database_path(workspace)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, revision INTEGER NOT NULL,
                    updated_at TEXT NOT NULL, document TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS revisions (
                    project_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    document TEXT NOT NULL, event TEXT NOT NULL,
                    PRIMARY KEY (project_id, revision));
            """)

    @contextmanager
    def connect(self):
        with connect_workspace(self.path.parent) as db:
            yield db

    def list_projects(self, include_archived=False, archived_only=False):
        if type(include_archived) is not bool or type(archived_only) is not bool:
            raise ValueError("Flagi archiwum muszą być wartościami logicznymi")
        with self.connect() as db:
            rows = db.execute("SELECT id,name,revision,updated_at,document FROM projects ORDER BY updated_at DESC").fetchall()
        result = []
        for row in rows:
            status = json.loads(row["document"]).get("metadata", {}).get("lifecycle", {}).get("status", "ACTIVE")
            archived = status == "ARCHIVED"
            if (archived_only and not archived) or (archived and not include_archived and not archived_only):
                continue
            result.append({**{key: row[key] for key in ("id", "name", "revision", "updated_at")},
                           "lifecycle_status": status, "archived": archived})
        return result

    def get(self, project_id):
        with self.connect() as db:
            row = db.execute("SELECT document FROM projects WHERE id=?", (project_id,)).fetchone()
        if row is None:
            raise KeyError("Projekt nie istnieje")
        return json.loads(row[0])

    def events(self, project_id, limit=None):
        with self.connect() as db:
            rows = db.execute("SELECT event FROM revisions WHERE project_id=? ORDER BY revision", (project_id,)).fetchall()
        events = [json.loads(row[0]) for row in rows]
        return events[-limit:] if limit else events

    def history(self, project_id):
        with self.connect() as db:
            return [json.loads(r[0]) for r in db.execute("SELECT document FROM revisions WHERE project_id=? ORDER BY revision", (project_id,))]

    def create(self, document, actor="user", reason="Nowy projekt"):
        document = copy.deepcopy(document)
        document["project_id"] = str(uuid.uuid4())
        document["revision"] = 0
        return self.save(document, 0, actor, reason, create=True)

    def save(self, document, expected_revision, actor="user", reason="Edycja", create=False, operation="save", *, verify_live=False):
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int):
            raise ValueError("expected_revision musi być liczbą całkowitą")
        document = copy.deepcopy(document)
        project_id = document["project_id"]
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT revision,document FROM projects WHERE id=?", (project_id,)).fetchone()
            if create and row is not None:
                raise ConflictError("Projekt już istnieje")
            if not create and row is None:
                raise KeyError("Projekt nie istnieje; użyj importu jako nowego projektu")
            if verify_live:
                metadata = document["metadata"]
                generation, scope = metadata.get("live_generation"), metadata.get("live_scope")
                pin = metadata.get("catalog_view", {})
                if type(generation) is not int or not isinstance(scope, str):
                    raise ConflictError("LIVE_EDIT_PIN_REQUIRED")
                active = db.execute("""SELECT g.catalog_id,g.catalog_revision,g.project_revision
                    FROM live_heads h JOIN live_generations g USING(scope,generation)
                    WHERE h.scope=? AND h.generation=? AND g.project_id=?""",
                    (scope, generation, project_id)).fetchone()
                if (active is None or pin.get("catalog_id") != active["catalog_id"]
                        or pin.get("revision") != active["catalog_revision"]
                        or active["project_revision"] != expected_revision):
                    raise ConflictError("LIVE_EDIT_BASE_CHANGED")
            revision = row[0] if row else 0
            if revision != expected_revision:
                raise ConflictError(f"Projekt ma rewizję {revision}; edycja bazuje na {expected_revision}. Wczytaj bieżącą wersję lub wyeksportuj swoją kopię.")
            before = json.loads(row[1]) if row else None
            if before and before.get("metadata", {}).get("lifecycle", {}).get("status") == "ARCHIVED":
                restoring_archive = (operation == "restore_archive" and
                                     document.get("metadata", {}).get("lifecycle", {}).get("status") == "ACTIVE")
                if not restoring_archive:
                    raise ConflictError("PROJECT_ARCHIVED_READ_ONLY: Najpierw przywróć projekt z archiwum.")
            previous = db.execute("SELECT event FROM revisions WHERE project_id=? ORDER BY revision DESC LIMIT 1", (project_id,)).fetchone()
            previous_hash = json.loads(previous[0])["event_hash"] if previous else None
            document["revision"] = revision + 1
            stamp = now()
            event = {
                "event_id": str(uuid.uuid4()), "project_id": project_id, "revision": revision + 1,
                "recorded_at": stamp, "actor": str(actor)[:120], "actor_identity": "DECLARED_LABEL",
                "operation": "create" if create else operation, "reason": str(reason)[:8000],
                "before_digest": digest(before) if before else None, "after_digest": digest(document),
                "previous_hash": previous_hash, "changes": changes(before or {}, document),
                "result_class": "LOCAL_DESIGN_REVISION", "runtime_effect": "NONE",
            }
            event["event_hash"] = digest(event)
            encoded = canonical(document)
            db.execute("INSERT INTO revisions VALUES(?,?,?,?)", (project_id, revision + 1, encoded, canonical(event)))
            db.execute("INSERT INTO projects VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,revision=excluded.revision,updated_at=excluded.updated_at,document=excluded.document", (project_id, document["name"], revision + 1, stamp, encoded))
        return document

    def restore(self, project_id, revision, expected_revision, reason="Przywrócenie rewizji"):
        with self.connect() as db:
            row = db.execute("SELECT document FROM revisions WHERE project_id=? AND revision=?", (project_id, revision)).fetchone()
        if row is None:
            raise KeyError("Nie ma takiej rewizji")
        return self.save(json.loads(row[0]), expected_revision, "user", reason, operation=f"restore:{revision}")

    def _set_archive(self, project_id, expected_revision, archived, reason, actor):
        """Append a reversible design revision; source files and history are retained.

        The application owns its default-project policy. A caller must select a
        different default before archiving that project.
        """
        if type(expected_revision) is not int or expected_revision < 1:
            raise ValueError("expected_revision musi być dodatnią liczbą całkowitą")
        document = self.get(project_id)
        if document["revision"] != expected_revision:
            raise ConflictError(f"Projekt ma rewizję {document['revision']}; oczekiwano {expected_revision}.")
        lifecycle = document.setdefault("metadata", {}).setdefault("lifecycle", {})
        if (lifecycle.get("status") == "ARCHIVED") == archived:
            raise ValueError("Projekt jest już w archiwum" if archived else "Projekt nie jest w archiwum")
        lifecycle.update(status="ARCHIVED" if archived else "ACTIVE", reason=str(reason)[:2000])
        lifecycle["archived_at" if archived else "restored_at"] = now()
        return self.save(document, expected_revision, actor, reason,
                         operation="archive" if archived else "restore_archive")

    def archive(self, project_id, expected_revision, reason="Archiwizacja projektu", actor="user"):
        return self._set_archive(project_id, expected_revision, True, reason, actor)

    def restore_archive(self, project_id, expected_revision, reason="Przywrócenie projektu z archiwum", actor="user"):
        return self._set_archive(project_id, expected_revision, False, reason, actor)

    def verify(self, project_id):
        with self.connect() as db:
            rows = db.execute("SELECT revision,document,event FROM revisions WHERE project_id=? ORDER BY revision", (project_id,)).fetchall()
            current = db.execute("SELECT document,revision FROM projects WHERE id=?", (project_id,)).fetchone()
        if current is None or not rows:
            raise IntegrityError("Brak historii projektu")
        head = None
        last = None
        for expected, row in enumerate(rows, 1):
            event = json.loads(row["event"])
            saved_hash = event.pop("event_hash", None)
            doc = json.loads(row["document"])
            if (row["revision"] != expected or event["revision"] != expected or doc["revision"] != expected
                    or event["previous_hash"] != head or digest(event) != saved_hash
                    or event["after_digest"] != digest(doc) or event["before_digest"] != last):
                raise IntegrityError(f"Niespójna historia przy rewizji {expected}")
            head, last = saved_hash, digest(doc)
        if current["revision"] != len(rows) or digest(json.loads(current["document"])) != last:
            raise IntegrityError("Bieżący projekt różni się od historii")
        return {"valid": True, "revisions": len(rows), "head_hash": head,
                "scope": "local hash chain; not signed; truncation needs an external trusted head"}

    def backup(self, destination):
        with self.connect() as source, closing(sqlite3.connect(destination)) as target:
            source.backup(target)
