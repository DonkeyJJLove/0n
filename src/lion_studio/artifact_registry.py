"""Versioned workspace artifacts, distinct from their source/view memberships.

No imports of inspected programs, model calls, execution or authority promotion.
Sync observes persisted heads in one SQLite transaction. Missing membership is
not source deletion. Explicit tombstones and projection suppression survive sync.
"""
from __future__ import annotations

from copy import deepcopy
from contextlib import nullcontext
import hashlib
import json
import math
from pathlib import Path
from uuid import uuid4

from .artifact_core.safety import canonical as safe_json
from .model import AXES, FACES, normalize_workspace, validate_workspace
from .store import ConflictError, IntegrityError, canonical, digest, now
from .workspace_db import database_path, connect_workspace

SCHEMA = "lion.artifact-registry/v1"
SCOPES = ("AS_IS", "CANDIDATE", "TARGET")
STABILITIES = ("UNKNOWN", "DRAFT", "STABLE", "DEPRECATED")
MODALITIES = ("UNKNOWN", "DECLARED", "OBSERVED", "HYPOTHESIS", "SUPPORTED", "FALSIFIED")
STATUSES = ("ACTIVE", "TOMBSTONE", "SUPERSEDED")
QUALIFICATION_BASES = ("DECLARED", "SOURCE_SNAPSHOT", "READING", "DESIGN", "ANALYSIS")
ANALYSIS_KINDS = ("structure", "impact", "provenance")
MAX_DOCUMENT_BYTES = 4 * 1024 * 1024


def _copy(value):
    return json.loads(safe_json(value, max_bytes=MAX_DOCUMENT_BYTES, max_nodes=100000, max_depth=64))


def _text(value, field, limit=4096, empty=False):
    if type(value) is not str or len(value) > limit or "\0" in value or (not empty and not value.strip()):
        raise ValueError("REGISTRY_TEXT: " + field)
    return value


def _integer(value, field, low=0, high=10_000_000):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("REGISTRY_INTEGER: " + field)
    return value


def _id(identity):
    return "artifact:" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]


def _qualifications(value):
    if type(value) is not list or len(value) > 100:
        raise ValueError("REGISTRY_QUALIFICATIONS_ARRAY")
    for item in value:
        if type(item) is not dict or set(item) - {"basis", "status", "note", "source_ref"}:
            raise ValueError("REGISTRY_QUALIFICATION_SHAPE")
        if item.get("basis") not in QUALIFICATION_BASES or item.get("status") not in MODALITIES:
            raise ValueError("REGISTRY_QUALIFICATION_TYPE")
        if "note" in item:
            _text(item["note"], "qualification.note", empty=True)
        if "source_ref" in item and type(item["source_ref"]) not in (str, dict):
            raise ValueError("REGISTRY_QUALIFICATION_SOURCE")
    return value


def _semantic_view(value):
    """Exclude known scene presentation, retaining contracts and organization."""
    result = deepcopy(value)
    for key in ("position", "size", "revision"):
        result.pop(key, None)
    for tile in result.get("tiles", []):
        if isinstance(tile, dict):
            for key in ("label",):
                tile.pop(key, None)
    axes = result.get("axes")
    if isinstance(axes, dict):
        axes.pop("detail", None)
    metadata = result.get("metadata")
    if isinstance(metadata, dict):
        for key in list(metadata):
            if key.startswith("navigation") or key in {"initial_selection", "initial_scope", "camera", "view_rotation"}:
                metadata.pop(key)
    return result


class ArtifactRegistry:
    """One authoritative artifact history; any number of pinned memberships.

    Manual put takes ownership from sync. Source refreshes still update member
    pins, but cannot overwrite authored edits, restore tombstones or unsuppress
    views. Public methods return JSON envelopes suitable for dispatch/HTTP.
    """

    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()
        self.path = database_path(workspace)
        with connect_workspace(self.workspace) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS artifact_registry_artifacts(
                    id TEXT PRIMARY KEY, identity_ref TEXT NOT NULL UNIQUE,
                    revision INTEGER NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,
                    scope TEXT NOT NULL, stability TEXT NOT NULL, modality TEXT NOT NULL,
                    status TEXT NOT NULL, parent_id TEXT, document TEXT NOT NULL,
                    digest TEXT NOT NULL, authority TEXT NOT NULL, updated_at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS artifact_registry_filter ON artifact_registry_artifacts(status,kind,scope);
                CREATE INDEX IF NOT EXISTS artifact_registry_parent ON artifact_registry_artifacts(parent_id);
                CREATE TABLE IF NOT EXISTS artifact_registry_versions(
                    artifact_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    document TEXT NOT NULL, digest TEXT NOT NULL, created_at TEXT NOT NULL,
                    reason TEXT NOT NULL, PRIMARY KEY(artifact_id,revision));
                CREATE TABLE IF NOT EXISTS artifact_registry_members(
                    member_ref TEXT PRIMARY KEY, artifact_id TEXT NOT NULL, origin TEXT NOT NULL,
                    source_revision TEXT NOT NULL, source_digest TEXT NOT NULL,
                    document TEXT NOT NULL, present INTEGER NOT NULL, suppressed INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS artifact_registry_members_artifact ON artifact_registry_members(artifact_id);
                CREATE TABLE IF NOT EXISTS artifact_registry_relations(
                    id TEXT PRIMARY KEY, revision INTEGER NOT NULL, source TEXT NOT NULL,
                    target TEXT NOT NULL, kind TEXT NOT NULL, scope TEXT NOT NULL,
                    status TEXT NOT NULL, document TEXT NOT NULL, digest TEXT NOT NULL,
                    authority TEXT NOT NULL, updated_at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS artifact_registry_relation_source ON artifact_registry_relations(source,status);
                CREATE INDEX IF NOT EXISTS artifact_registry_relation_target ON artifact_registry_relations(target,status);
                CREATE TABLE IF NOT EXISTS artifact_registry_relation_versions(
                    relation_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    document TEXT NOT NULL, digest TEXT NOT NULL, created_at TEXT NOT NULL,
                    reason TEXT NOT NULL, PRIMARY KEY(relation_id,revision));
                CREATE TABLE IF NOT EXISTS artifact_registry_analyses(
                    id TEXT PRIMARY KEY, artifact_id TEXT NOT NULL, target_revision INTEGER NOT NULL,
                    kind TEXT NOT NULL, freshness TEXT NOT NULL, document TEXT NOT NULL,
                    digest TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS artifact_registry_analysis_target ON artifact_registry_analyses(artifact_id,created_at);
                CREATE TABLE IF NOT EXISTS artifact_registry_analysis_pins(
                    analysis_id TEXT NOT NULL, artifact_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    PRIMARY KEY(analysis_id,artifact_id));
                CREATE INDEX IF NOT EXISTS artifact_registry_analysis_dependency ON artifact_registry_analysis_pins(artifact_id,revision);
                CREATE TABLE IF NOT EXISTS artifact_registry_frames(
                    frame_ref TEXT PRIMARY KEY, source_pin TEXT NOT NULL, synced_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS artifact_registry_member_versions(
                    member_ref TEXT NOT NULL, source_pin TEXT NOT NULL, artifact_id TEXT NOT NULL,
                    source_revision TEXT NOT NULL, document TEXT NOT NULL, created_at TEXT NOT NULL,
                    PRIMARY KEY(member_ref,source_pin));
                CREATE TABLE IF NOT EXISTS artifact_registry_views(
                    view_id TEXT PRIMARY KEY, revision INTEGER NOT NULL,
                    document TEXT NOT NULL, digest TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS artifact_registry_view_versions(
                    view_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    document TEXT NOT NULL, digest TEXT NOT NULL, created_at TEXT NOT NULL,
                    PRIMARY KEY(view_id,revision));
            """)
            # This also supports a workspace opened during the R7 incremental upgrade.
            for table, columns in (("artifact_registry_members", {"frame_ref": "TEXT NOT NULL DEFAULT ''"}),
                                   ("artifact_registry_relations", {"frame_ref": "TEXT NOT NULL DEFAULT ''", "present": "INTEGER NOT NULL DEFAULT 1"}),
                                   ("artifact_registry_frames", {"present": "INTEGER NOT NULL DEFAULT 1"})):
                existing = {row[1] for row in db.execute("PRAGMA table_info(" + table + ")")}
                for name, definition in columns.items():
                    if name not in existing:
                        db.execute("ALTER TABLE " + table + " ADD COLUMN " + name + " " + definition)

    def dispatch(self, operation, arguments=None):
        args = _copy({} if arguments is None else arguments)
        if type(args) is not dict:
            raise ValueError("REGISTRY_ARGUMENTS_OBJECT")
        identity = args.get("id", args.get("artifact_id", args.get("identity_ref")))
        if operation == "summary":
            return self.summary()
        if operation == "query":
            return self.query(**{key: args[key] for key in ("q", "kind", "stability", "modality", "scope", "offset", "limit", "include_deleted") if key in args})
        if operation == "get":
            return self.get(identity, args.get("revision"))
        if operation == "history":
            return self.history(identity, args.get("offset", 0), args.get("limit", 100))
        if operation == "analyses":
            return self.analyses(identity, args.get("offset", 0), args.get("limit", 100))
        if operation == "neighbors":
            return self.neighbors(identity, args.get("depth", 1), args.get("limit", 100))
        if operation in ("put", "save"):
            return self.put(args["artifact"], args.get("expected_revision", 0))
        if operation == "link":
            return self.link(args["relation"], args.get("expected_revision", 0))
        if operation == "analyze":
            return self.analyze(identity, args.get("kind", "structure"), args.get("expected_revision"))
        if operation == "project":
            return self.project(identity, args.get("depth", 1), args.get("max_nodes", 100))
        if operation == "merge-view":
            return self.merge_view(args["project"])
        if operation == "sync":
            return self.sync()
        if operation == "projection.remove":
            return self.suppress_projection(identity, args["member_ref"], args["expected_revision"])
        raise ValueError("REGISTRY_OPERATION_UNKNOWN")

    @staticmethod
    def _resolve(db, identifier):
        _text(identifier, "id")
        row = db.execute("SELECT * FROM artifact_registry_artifacts WHERE id=? OR identity_ref=?", (identifier, identifier)).fetchone()
        if row is None:
            raise KeyError("REGISTRY_ARTIFACT_NOT_FOUND")
        return row

    @staticmethod
    def _decode(row):
        result = json.loads(row["document"])
        if digest(result) != row["digest"]:
            raise IntegrityError("REGISTRY_DIGEST_MISMATCH")
        return result

    @staticmethod
    def _compact(record):
        return {key: record.get(key) for key in ("id", "identity_ref", "name", "kind", "revision", "scope", "stability", "modality", "status", "parent_id", "description")}

    def _artifact(self, db, row):
        record = self._decode(row)
        record["digest"] = row["digest"]
        members = db.execute("SELECT * FROM artifact_registry_members WHERE artifact_id=? ORDER BY member_ref", (record["id"],)).fetchall()
        record["projections"] = [{**json.loads(m["document"]), "member_ref": m["member_ref"],
                                  "source_revision": m["source_revision"], "source_digest": m["source_digest"],
                                  "present": bool(m["present"]), "suppressed": bool(m["suppressed"])} for m in members]
        record["authority"] = row["authority"] if "authority" in row.keys() else "HISTORICAL_VERSION"
        return record

    def get(self, id, revision=None):
        with connect_workspace(self.workspace) as db:
            try:
                head = self._resolve(db, id)
            except KeyError:
                try:
                    return self.get_relation(id, revision)
                except KeyError as error:
                    if error.args == ("REGISTRY_RELATION_NOT_FOUND",) and not db.execute(
                            "SELECT 1 FROM artifact_registry_relations WHERE id=?", (id,)).fetchone():
                        raise KeyError("REGISTRY_OBJECT_NOT_FOUND: " + id) from error
                    raise
            if revision is None:
                artifact = self._artifact(db, head)
            else:
                _integer(revision, "revision", 1)
                row = db.execute("SELECT * FROM artifact_registry_versions WHERE artifact_id=? AND revision=?", (head["id"], revision)).fetchone()
                if row is None:
                    raise KeyError("REGISTRY_REVISION_NOT_FOUND")
                artifact = {**self._decode(row), "digest": row["digest"], "projections": [], "authority": "HISTORICAL_VERSION"}
        return {"schema": SCHEMA, "artifact": artifact, "runtime_effect": "NONE"}

    def resolve_source_file(self, source_root, path, *, _db=None):
        """Resolve only an explicit whole-file root+path, never name or SHA.

        A different source owner keeps its authored metadata. Callers reuse the
        record and attach descriptive relations instead of taking its ownership.
        """
        _text(source_root, "source_root"); _text(path, "source_path")
        kinds = ('implementation_source', 'ui_implementation_source', 'test_source',
                 'documentation_source', 'communication_contract', 'file', 'source_file')
        with (nullcontext(_db) if _db is not None else connect_workspace(self.workspace)) as db:
            # Restrict candidate rows in SQLite before decoding and verifying
            # full documents. UI materialization resolves several source files
            # and their parents; decoding every source artifact for each lookup
            # made Ctrl+U -> Manual wait behind the entire source inventory.
            # This is only a candidate filter: digest verification, descriptor
            # type/fragment checks and ambiguity refusal below remain in force.
            descriptors = ("$.metadata.source_workspace",
                           "$.payload.studio_artifact.metadata.source_workspace")
            predicate = " OR ".join(
                "(json_extract(document, '" + descriptor + ".source_root')=? AND "
                "json_extract(document, '" + descriptor + ".path')=?)"
                for descriptor in descriptors)
            rows = db.execute("SELECT * FROM artifact_registry_artifacts WHERE status='ACTIVE' AND kind IN (" +
                              ','.join('?' for _ in kinds) + ") AND (" + predicate + ") ORDER BY id",
                              (*kinds, source_root, path, source_root, path)).fetchall()
            matches = []
            for row in rows:
                record = self._decode(row)
                metadata = record.get('metadata', {})
                payload = record.get('payload', {})
                descriptors = [metadata.get('source_workspace', {})]
                if isinstance(payload, dict):
                    studio = payload.get('studio_artifact', {})
                    nested = studio.get('metadata', {}) if isinstance(studio, dict) else {}
                    if isinstance(nested, dict):
                        descriptors.append(nested.get('source_workspace', {}))
                if any(isinstance(d, dict) and d.get('source_root') == source_root and d.get('path') == path and not d.get('fragment', False) for d in descriptors):
                    matches.append(self._artifact(db, row))
            if len(matches) > 1:
                raise ConflictError('REGISTRY_SOURCE_IDENTITY_AMBIGUOUS')
            return matches[0] if matches else None

    def get_relation(self, id, revision=None):
        _text(id, "relation.id")
        with connect_workspace(self.workspace) as db:
            if revision is None:
                row = db.execute("SELECT * FROM artifact_registry_relations WHERE id=?", (id,)).fetchone()
            else:
                _integer(revision, "revision", 1)
                row = db.execute("SELECT * FROM artifact_registry_relation_versions WHERE relation_id=? AND revision=?", (id, revision)).fetchone()
            if row is None:
                raise KeyError("REGISTRY_RELATION_NOT_FOUND")
            result = {**self._decode(row), "digest": row["digest"]}
            if "present" in row.keys():
                result["present"] = bool(row["present"])
        return {"schema": SCHEMA, "relation": result, "runtime_effect": "NONE"}

    def query(self, q="", kind="", stability="", modality="", scope="", offset=0, limit=100, include_deleted=False):
        _integer(offset, "offset"); _integer(limit, "limit", 1, 500)
        if type(include_deleted) is not bool:
            raise ValueError("REGISTRY_INCLUDE_DELETED_BOOLEAN")
        conditions, params = [], []
        if not include_deleted:
            conditions.append("status='ACTIVE'")
        for field, value in (("kind", kind), ("stability", stability), ("modality", modality), ("scope", scope)):
            _text(value, field, empty=True)
            if value:
                conditions.append(field + "=?"); params.append(value)
        _text(q, "q", empty=True)
        for word in q.casefold().split():
            conditions.append("lower(name || ' ' || kind || ' ' || identity_ref || ' ' || document) LIKE ? ESCAPE '\\'")
            params.append("%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        clause = " WHERE " + " AND ".join(conditions) if conditions else ""
        with connect_workspace(self.workspace) as db:
            total = db.execute("SELECT COUNT(*) FROM artifact_registry_artifacts" + clause, params).fetchone()[0]
            rows = db.execute("SELECT * FROM artifact_registry_artifacts" + clause + " ORDER BY name COLLATE NOCASE,id LIMIT ? OFFSET ?", (*params, limit, offset)).fetchall()
            items = [{**self._compact(self._decode(row)), "digest": row["digest"]} for row in rows]
        return {"schema": SCHEMA, "items": items, "total": total, "offset": offset, "limit": limit, "has_more": offset + limit < total}

    def snapshot_subtree(self, root_id, expected_revision):
        """Consistent full containment snapshot for communication; never a UI page."""
        _integer(expected_revision, 'revision', 1)
        with connect_workspace(self.workspace) as db:
            db.execute('BEGIN')
            root = self._resolve(db, root_id)
            if root['revision'] != expected_revision:
                raise ConflictError('SCOPE_REVISION_CHANGED')
            cte = '''WITH RECURSIVE subtree(id) AS (
                SELECT id FROM artifact_registry_artifacts WHERE id=?
                UNION SELECT a.id FROM artifact_registry_artifacts a JOIN subtree s ON a.parent_id=s.id) '''
            rows = db.execute(cte + 'SELECT * FROM artifact_registry_artifacts WHERE id IN (SELECT id FROM subtree) ORDER BY id LIMIT 2001', (root['id'],)).fetchall()
            if len(rows)>2000:
                raise ValueError('SCOPE_TOO_LARGE: max 2000; wybierz mniejsze kompletne poddrzewo')
            edges = db.execute(cte + "SELECT * FROM artifact_registry_relations WHERE present=1 AND status='ACTIVE' AND (source IN (SELECT id FROM subtree) OR target IN (SELECT id FROM subtree)) ORDER BY id", (root['id'],)).fetchall()
            return {'root_id':root['id'], 'revision':root['revision'], 'nodes':[self._decode(r) for r in rows], 'relations':[self._decode(r) for r in edges]}

    def summary(self):
        with connect_workspace(self.workspace) as db:
            result = {"schema": SCHEMA, "total": db.execute("SELECT COUNT(*) FROM artifact_registry_artifacts WHERE status='ACTIVE'").fetchone()[0]}
            for field, key in (("kind", "kinds"), ("stability", "stabilities"), ("modality", "modalities"), ("scope", "scopes"), ("status", "statuses")):
                result[key] = {r[0]: r[1] for r in db.execute(f"SELECT {field},COUNT(*) FROM artifact_registry_artifacts GROUP BY {field} ORDER BY {field}")}
            result["relations"] = db.execute("SELECT COUNT(*) FROM artifact_registry_relations WHERE status='ACTIVE' AND present=1").fetchone()[0]
            result["analyses"] = {r[0]: r[1] for r in db.execute("SELECT freshness,COUNT(*) FROM artifact_registry_analyses GROUP BY freshness")}
        result.update(database=str(self.path), effects="NONE", enums={"scopes": SCOPES, "stabilities": STABILITIES, "modalities": MODALITIES, "statuses": STATUSES, "analysis_kinds": ANALYSIS_KINDS})
        return result

    def _normalize(self, raw, previous=None):
        raw = _copy(raw)
        if type(raw) is not dict:
            raise ValueError("REGISTRY_ARTIFACT_OBJECT")
        allowed = {"id", "identity_ref", "name", "kind", "revision", "scope", "stability", "modality", "status", "description", "parent_id", "sources", "qualifications", "metadata", "payload", "supersedes", "lineage_pins", "suppressed_projections", "digest", "projections", "authority", "schema"}
        if set(raw) - allowed:
            raise ValueError("REGISTRY_ARTIFACT_FIELD: " + ",".join(sorted(set(raw) - allowed)))
        out = deepcopy(previous) if previous else {"schema": SCHEMA, "scope": "CANDIDATE", "stability": "DRAFT", "modality": "DECLARED", "status": "ACTIVE", "description": "", "parent_id": None, "sources": [], "qualifications": [], "metadata": {}, "payload": {}, "supersedes": [], "lineage_pins": [], "suppressed_projections": []}
        out.update({k: v for k, v in raw.items() if k not in {"digest", "projections", "authority", "revision", "lineage_pins"}})
        identity = out.get("identity_ref") or out.get("id") or "registry:" + str(uuid4())
        out.setdefault("identity_ref", identity)
        out.setdefault("id", _id(identity))
        for field in ("id", "identity_ref", "name", "kind"):
            _text(out.get(field), field)
        if previous and any(out[k] != previous[k] for k in ("id", "identity_ref")):
            raise ValueError("REGISTRY_IDENTITY_IMMUTABLE")
        for field, choices in (("scope", SCOPES), ("stability", STABILITIES), ("modality", MODALITIES), ("status", STATUSES)):
            if out.get(field) not in choices:
                raise ValueError("REGISTRY_ENUM: " + field)
        _text(out["description"], "description", limit=100000, empty=True)
        if out["parent_id"] is not None:
            _text(out["parent_id"], "parent_id")
        if type(out["sources"]) is not list or len(out["sources"]) > 100 or any(type(v) is not dict for v in out["sources"]):
            raise ValueError("REGISTRY_SOURCES_ARRAY")
        for field in ("metadata",):
            if type(out[field]) is not dict:
                raise ValueError("REGISTRY_MAPPING: " + field)
        _qualifications(out["qualifications"])
        for field in ("supersedes", "suppressed_projections"):
            if type(out[field]) is not list or len(out[field]) > 500 or any(type(v) is not str or not v for v in out[field]) or len(set(out[field])) != len(out[field]):
                raise ValueError("REGISTRY_REFERENCES: " + field)
        out["schema"] = SCHEMA
        return out

    @staticmethod
    def _write(db, record, authority, reason):
        row = db.execute("SELECT * FROM artifact_registry_artifacts WHERE id=?", (record["id"],)).fetchone()
        before = json.loads(row["document"]) if row else None
        unsigned = {k: v for k, v in record.items() if k != "revision"}
        if before and unsigned == {k: v for k, v in before.items() if k != "revision"}:
            if authority == "manual" and row["authority"] != authority:
                db.execute("UPDATE artifact_registry_artifacts SET authority=? WHERE id=?", (authority, record["id"]))
            return before, "UNCHANGED"
        if before and before.get("kind") in {"functional_snapshot", "functional_source_version"}:
            raise ConflictError("REGISTRY_IMMUTABLE_FUNCTIONAL_SNAPSHOT")
        record = deepcopy(unsigned); record["revision"] = (row["revision"] if row else 0) + 1
        stamp, fingerprint = now(), digest(record)
        db.execute("INSERT INTO artifact_registry_versions VALUES(?,?,?,?,?,?)", (record["id"], record["revision"], canonical(record), fingerprint, stamp, reason))
        db.execute("INSERT INTO artifact_registry_artifacts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,name=excluded.name,kind=excluded.kind,scope=excluded.scope,stability=excluded.stability,modality=excluded.modality,status=excluded.status,parent_id=excluded.parent_id,document=excluded.document,digest=excluded.digest,authority=excluded.authority,updated_at=excluded.updated_at", (record["id"], record["identity_ref"], record["revision"], record["name"], record["kind"], record["scope"], record["stability"], record["modality"], record["status"], record["parent_id"], canonical(record), fingerprint, authority, stamp))
        db.execute("UPDATE artifact_registry_analyses SET freshness='STALE' WHERE id IN (SELECT analysis_id FROM artifact_registry_analysis_pins WHERE artifact_id=? AND revision<>?)", (record["id"], record["revision"]))
        # A new child changes an existing parent's neighborhood even though that
        # parent's own semantic revision (and previous pin set) stays unchanged.
        parents = {record.get("parent_id"), (before or {}).get("parent_id")}
        for parent in parents - {None}:
            db.execute("UPDATE artifact_registry_analyses SET freshness='STALE' WHERE kind='impact' AND id IN (SELECT analysis_id FROM artifact_registry_analysis_pins WHERE artifact_id=?)", (parent,))
        return record, "UPDATED" if before else "CREATED"

    def put(self, artifact, expected_revision=0, *, resolve_source=False):
        _integer(expected_revision, "expected_revision")
        raw = _copy(artifact)
        if type(raw) is not dict:
            raise ValueError("REGISTRY_ARTIFACT_OBJECT")
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN IMMEDIATE")
            key = raw.get("id") or (_id(raw["identity_ref"]) if raw.get("identity_ref") else None)
            if resolve_source:
                descriptor = raw.get('metadata', {}).get('source_workspace', {})
                if not isinstance(descriptor, dict) or not descriptor.get('source_root') or not descriptor.get('path') or descriptor.get('fragment'):
                    raise ValueError('REGISTRY_EXPLICIT_WHOLE_SOURCE_REQUIRED')
                shared = self.resolve_source_file(descriptor['source_root'], descriptor['path'], _db=db)
                if shared and shared['id'] != key:
                    return {'schema': SCHEMA, 'status': 'REUSED', 'artifact': shared, 'runtime_effect': 'NONE'}
            row = db.execute("SELECT * FROM artifact_registry_artifacts WHERE id=?", (key,)).fetchone() if key else None
            if (row["revision"] if row else 0) != expected_revision:
                raise ConflictError("REGISTRY_STALE_REVISION")
            record = self._normalize(raw, self._decode(row) if row else None)
            if db.execute("SELECT id FROM artifact_registry_artifacts WHERE identity_ref=? AND id<>?", (record["identity_ref"], record["id"])).fetchone():
                raise ConflictError("REGISTRY_DUPLICATE_IDENTITY")
            parent, seen = record["parent_id"], {record["id"]}
            while parent is not None:
                if parent in seen:
                    raise ValueError("REGISTRY_ORGANIZATION_CYCLE")
                seen.add(parent)
                parent_row = self._resolve(db, parent)
                parent = parent_row["parent_id"]
            for predecessor in record["supersedes"]:
                if predecessor == record["id"]:
                    raise ValueError("REGISTRY_SELF_SUPERSESSION")
                self._resolve(db, predecessor)
            if "supersedes" in raw or not row:
                record["lineage_pins"] = [{"id": predecessor, "revision": self._resolve(db, predecessor)["revision"], "digest": self._resolve(db, predecessor)["digest"]} for predecessor in record["supersedes"]]
            record, status = self._write(db, record, "manual", "Declarative edit")
            for member in db.execute("SELECT member_ref FROM artifact_registry_members WHERE artifact_id=?", (record["id"],)).fetchall():
                suppressed = record["status"] != "ACTIVE" or member[0] in record["suppressed_projections"]
                db.execute("UPDATE artifact_registry_members SET suppressed=? WHERE member_ref=?", (int(suppressed), member[0]))
        return {"schema": SCHEMA, "status": status, "artifact": self.get(record["id"])["artifact"], "runtime_effect": "NONE"}

    def suppress_projection(self, id, member_ref, expected_revision):
        _text(member_ref, "member_ref")
        artifact = self.get(id)["artifact"]
        if not any(m["member_ref"] == member_ref for m in artifact["projections"]):
            raise KeyError("REGISTRY_PROJECTION_NOT_FOUND")
        return self.put({"id": artifact["id"], "suppressed_projections": sorted(set(artifact["suppressed_projections"]) | {member_ref})}, expected_revision)

    def history(self, id, offset=0, limit=100):
        _integer(offset, "offset"); _integer(limit, "limit", 1, 500)
        with connect_workspace(self.workspace) as db:
            try:
                head = self._resolve(db, id)
            except KeyError:
                total = db.execute("SELECT COUNT(*) FROM artifact_registry_relation_versions WHERE relation_id=?", (id,)).fetchone()[0]
                if not total:
                    raise
                rows = db.execute("SELECT * FROM artifact_registry_relation_versions WHERE relation_id=? ORDER BY revision DESC LIMIT ? OFFSET ?", (id, limit, offset)).fetchall()
                return {"items": [{"revision": r["revision"], "digest": r["digest"], "created_at": r["created_at"], "reason": r["reason"], "relation": self._decode(r)} for r in rows], "total": total, "offset": offset, "limit": limit, "has_more": offset + limit < total}
            total = db.execute("SELECT COUNT(*) FROM artifact_registry_versions WHERE artifact_id=?", (head["id"],)).fetchone()[0]
            rows = db.execute("SELECT * FROM artifact_registry_versions WHERE artifact_id=? ORDER BY revision DESC LIMIT ? OFFSET ?", (head["id"], limit, offset)).fetchall()
            items = [{"revision": r["revision"], "digest": r["digest"], "created_at": r["created_at"], "reason": r["reason"], "artifact": self._decode(r)} for r in rows]
            source_total = db.execute("SELECT COUNT(*) FROM artifact_registry_member_versions WHERE artifact_id=?", (head["id"],)).fetchone()[0]
            source_rows = db.execute("SELECT * FROM artifact_registry_member_versions WHERE artifact_id=? ORDER BY created_at DESC,member_ref LIMIT ? OFFSET ?", (head["id"], limit, offset)).fetchall()
            source_history = [{"member_ref": r["member_ref"], "source_pin": r["source_pin"], "source_revision": r["source_revision"], "created_at": r["created_at"], **json.loads(r["document"])} for r in source_rows]
        return {"items": items, "total": total, "offset": offset, "limit": limit, "has_more": offset + limit < total, "source_history": source_history, "source_history_total": source_total, "source_history_has_more": offset + limit < source_total}

    def link(self, relation, expected_revision=0, _db=None, _authority="manual", _frame_ref=""):
        if _db is None:
            with connect_workspace(self.workspace) as db:
                db.execute("BEGIN IMMEDIATE")
                return self.link(relation, expected_revision, db, _authority, _frame_ref)
        db = _db; _integer(expected_revision, "expected_revision")
        raw = _copy(relation)
        if type(raw) is not dict:
            raise ValueError("REGISTRY_RELATION_OBJECT")
        rid = raw.get("id") or "registry-relation:" + str(uuid4())
        _text(rid, "relation.id")
        row = db.execute("SELECT * FROM artifact_registry_relations WHERE id=?", (rid,)).fetchone()
        if row and _authority != "manual" and (row["authority"] != _authority or row["status"] != "ACTIVE"):
            return {"relation": self._decode(row), "status": "PRESERVED"}
        if (row["revision"] if row else 0) != expected_revision:
            raise ConflictError("REGISTRY_RELATION_STALE_REVISION")
        out = self._decode(row) if row else {"schema": "lion.artifact-registry-relation/v1", "id": rid, "name": raw.get("kind", "related_to"), "description": "", "scope": "CANDIDATE", "modality": "DECLARED", "status": "ACTIVE", "qualifications": [], "metadata": {}, "sources": []}
        if set(raw) - {"id", "source", "target", "kind", "name", "description", "scope", "modality", "status", "qualifications", "metadata", "sources", "revision", "schema", "source_revision", "target_revision"}:
            raise ValueError("REGISTRY_RELATION_FIELD")
        out.update({k: v for k, v in raw.items() if k != "revision"})
        for side in ("source", "target"):
            endpoint = out.get(side)
            if isinstance(endpoint, dict):
                endpoint = endpoint.get("artifact_id")
            endpoint_row = self._resolve(db, endpoint)
            out[side] = endpoint_row["id"]
            if side in raw and side + "_revision" not in raw:
                out[side + "_revision"] = endpoint_row["revision"]
            out.setdefault(side + "_revision", endpoint_row["revision"])
            _integer(out[side + "_revision"], side + "_revision", 1)
        _text(out.get("kind"), "relation.kind"); _text(out.get("name"), "relation.name")
        _text(out.setdefault("description", ""), "relation.description", limit=100000, empty=True)
        if out["scope"] not in SCOPES or out["modality"] not in MODALITIES or out["status"] not in STATUSES:
            raise ValueError("REGISTRY_RELATION_ENUM")
        _qualifications(out["qualifications"])
        if type(out["metadata"]) is not dict or type(out["sources"]) is not list:
            raise ValueError("REGISTRY_RELATION_METADATA")
        before = self._decode(row) if row else None
        if before and {k: v for k, v in before.items() if k != "revision"} == {k: v for k, v in out.items() if k != "revision"}:
            return {"relation": before, "status": "UNCHANGED"}
        out["revision"] = (row["revision"] if row else 0) + 1
        stamp, fingerprint = now(), digest(out)
        db.execute("INSERT INTO artifact_registry_relation_versions VALUES(?,?,?,?,?,?)", (rid, out["revision"], canonical(out), fingerprint, stamp, "Explicit relation" if _authority == "manual" else "Persisted source relation"))
        db.execute("INSERT INTO artifact_registry_relations(id,revision,source,target,kind,scope,status,document,digest,authority,updated_at,frame_ref,present) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,source=excluded.source,target=excluded.target,kind=excluded.kind,scope=excluded.scope,status=excluded.status,document=excluded.document,digest=excluded.digest,authority=excluded.authority,updated_at=excluded.updated_at,frame_ref=excluded.frame_ref,present=1", (rid, out["revision"], out["source"], out["target"], out["kind"], out["scope"], out["status"], canonical(out), fingerprint, _authority, stamp, _frame_ref))
        db.execute("UPDATE artifact_registry_analyses SET freshness='STALE' WHERE kind='impact' AND id IN (SELECT analysis_id FROM artifact_registry_analysis_pins WHERE artifact_id IN (?,?))", (out["source"], out["target"]))
        return {"schema": SCHEMA, "relation": out, "status": "UPDATED" if before else "CREATED", "runtime_effect": "NONE"}

    def _neighborhood(self, db, root, depth, limit):
        frontier, selected, edges, truncated = {root}, {root}, {}, False
        for _ in range(depth):
            next_frontier = set()
            for aid in sorted(frontier):
                rows = db.execute("SELECT * FROM artifact_registry_relations WHERE status='ACTIVE' AND present=1 AND (source=? OR target=?) ORDER BY id LIMIT ?", (aid, aid, limit + 1)).fetchall()
                if len(rows) > limit:
                    truncated = True
                for row in rows[:limit]:
                    rel = self._decode(row)
                    if len(edges) >= limit and rel["id"] not in edges:
                        truncated = True; continue
                    edges[rel["id"]] = rel
                    next_frontier.update((rel["source"], rel["target"]))
                children = db.execute("SELECT id,parent_id FROM artifact_registry_artifacts WHERE status='ACTIVE' AND (parent_id=? OR id=(SELECT parent_id FROM artifact_registry_artifacts WHERE id=?)) ORDER BY id LIMIT ?", (aid, aid, limit + 1)).fetchall()
                if len(children) > limit:
                    truncated = True
                next_frontier.update(row["id"] for row in children[:limit])
            next_frontier -= selected
            allowance = max(0, limit - len(selected))
            if len(next_frontier) > allowance:
                truncated = True
            frontier = set(sorted(next_frontier)[:allowance]); selected.update(frontier)
            if not frontier:
                break
        records = {}
        for aid in sorted(selected):
            row = db.execute("SELECT * FROM artifact_registry_artifacts WHERE id=? AND status='ACTIVE'", (aid,)).fetchone()
            if row:
                records[aid] = self._decode(row)
        return records, [r for r in edges.values() if r["source"] in records and r["target"] in records], truncated

    def neighbors(self, id, depth=1, limit=100):
        _integer(depth, "depth", 0, 4); _integer(limit, "limit", 1, 500)
        with connect_workspace(self.workspace) as db:
            root = self._resolve(db, id)
            records, edges, truncated = self._neighborhood(db, root["id"], depth, limit)
            items = [{**edge, "source_artifact": self._compact(records[edge["source"]]), "target_artifact": self._compact(records[edge["target"]])} for edge in edges]
        return {"items": items, "artifacts": [self._compact(v) for v in records.values()], "impact": {"root_id": root["id"], "depth": depth, "artifact_ids": sorted(records), "truncated": truncated, "qualification": "DECLARED_NEIGHBORHOOD_NOT_RUNTIME_CAUSALITY"}}

    def analyze(self, id, kind="structure", expected_revision=None):
        if kind not in ANALYSIS_KINDS:
            raise ValueError("REGISTRY_ANALYSIS_KIND")
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._resolve(db, id); artifact = self._decode(row)
            if expected_revision is not None and _integer(expected_revision, "expected_revision", 1) != row["revision"]:
                raise ConflictError("REGISTRY_ANALYSIS_STALE_REVISION")
            if row["status"] != "ACTIVE":
                raise ValueError("REGISTRY_ANALYSIS_TARGET_NOT_ACTIVE")
            pins = {row["id"]: artifact}; relations = []
            if kind == "impact":
                pins, relations, truncated = self._neighborhood(db, row["id"], 2, 100)
                result = {"artifact_ids": sorted(pins), "relation_ids": sorted(e["id"] for e in relations), "truncated": truncated}
            elif kind == "provenance":
                result = {"sources": artifact["sources"], "qualifications": artifact["qualifications"], "source_status": "DECLARED_REFERENCES_NOT_REVALIDATED", "source_count": len(artifact["sources"])}
            else:
                result = {"identity_ref": artifact["identity_ref"], "kind": artifact["kind"], "scope": artifact["scope"], "parent_id": artifact["parent_id"], "source_count": len(artifact["sources"]), "payload_type": type(artifact["payload"]).__name__, "runtime_binding": "NOT_BOUND"}
            member_pins = []
            for aid in sorted(pins):
                for member in db.execute("SELECT member_ref,source_revision,source_digest,present,suppressed,frame_ref FROM artifact_registry_members WHERE artifact_id=? ORDER BY member_ref", (aid,)):
                    member_pins.append(dict(member))
            analysis = {"schema": "lion.artifact-registry-analysis/v1", "id": "registry-analysis:" + str(uuid4()), "artifact_id": row["id"], "target_revision": row["revision"], "target_digest": row["digest"], "kind": kind, "created_at": now(), "qualification": "DETERMINISTIC_DESIGN_ANALYSIS_NOT_SEMANTIC_VERIFICATION", "result": result, "pins": [{"artifact_id": key, "revision": value["revision"], "digest": digest(value)} for key, value in sorted(pins.items())], "member_pins": member_pins, "relation_pins": [{"id": e["id"], "revision": e["revision"], "digest": digest(e)} for e in relations], "runtime_effect": "NONE"}
            db.execute("INSERT INTO artifact_registry_analyses VALUES(?,?,?,?,?,?,?,?)", (analysis["id"], row["id"], row["revision"], kind, "CURRENT", canonical(analysis), digest(analysis), analysis["created_at"]))
            db.executemany("INSERT INTO artifact_registry_analysis_pins VALUES(?,?,?)", ((analysis["id"], p["artifact_id"], p["revision"]) for p in analysis["pins"]))
        return {"analysis": {**analysis, "freshness": "CURRENT"}, "runtime_effect": "NONE"}

    def analyses(self, id, offset=0, limit=100):
        _integer(offset, "offset"); _integer(limit, "limit", 1, 500)
        with connect_workspace(self.workspace) as db:
            head = self._resolve(db, id)
            rows = db.execute("SELECT * FROM artifact_registry_analyses WHERE artifact_id=? ORDER BY created_at DESC,id LIMIT ? OFFSET ?", (head["id"], limit, offset)).fetchall()
            total = db.execute("SELECT COUNT(*) FROM artifact_registry_analyses WHERE artifact_id=?", (head["id"],)).fetchone()[0]
            items = [{**self._decode(r), "freshness": r["freshness"]} for r in rows]
        return {"items": items, "total": total, "offset": offset, "limit": limit, "has_more": offset + limit < total}

    @staticmethod
    def _view_parts(record):
        payload = record["payload"]
        template = None
        if isinstance(payload, dict):
            for candidate in (payload, payload.get("studio_artifact"), payload.get("design")):
                if isinstance(candidate, dict) and isinstance(candidate.get("parameters"), dict) and isinstance(candidate.get("tiles"), list):
                    template = candidate; break
        parameters = deepcopy(template["parameters"]) if template is not None else {}
        tiles = deepcopy(template["tiles"]) if template is not None else []
        addressed = {t.get("face") for t in tiles if isinstance(t, dict)}
        used = {t.get("id") for t in tiles if isinstance(t, dict)}
        for face in FACES:
            if face not in addressed:
                tid = "face:" + face
                while tid in used:
                    tid += ":empty"
                tiles.append({"id": tid, "face": face, "role": face, "label": face, "ports": []})
                used.add(tid)
        # Keep callable-source metadata as a reference, never as a live binding.
        for tile in tiles:
            metadata = tile.get("metadata", {})
            if isinstance(metadata, dict) and "core_api" in metadata:
                metadata["registry_source_core_api"] = metadata.pop("core_api")
            for port in tile.get("ports", []):
                metadata = port.get("metadata", {})
                if isinstance(metadata, dict) and "core_api" in metadata:
                    metadata["registry_source_core_api"] = metadata.pop("core_api")
        normalized = normalize_workspace({"project_id": "registry:parts", "artifacts": [{"id": record["id"], "parameters": parameters, "tiles": tiles}]})
        node = normalized["artifacts"][0]
        return node["parameters"], node["tiles"]

    def project(self, id, depth=1, max_nodes=100):
        _integer(depth, "depth", 0, 4); _integer(max_nodes, "max_nodes", 1, 450)
        with connect_workspace(self.workspace) as db:
            root = self._resolve(db, id)
            if root["status"] != "ACTIVE":
                raise ValueError("REGISTRY_PROJECTION_TARGET_NOT_ACTIVE")
            records, edges, truncated = self._neighborhood(db, root["id"], depth, max_nodes)
            view_id = "registry-view:" + digest([root["id"], depth, max_nodes])[:24]
            view = db.execute("SELECT * FROM artifact_registry_views WHERE view_id=?", (view_id,)).fetchone()
            layout = self._decode(view).get("layouts", {}) if view else {}
            view_revision = view["revision"] if view else 0
        artifacts = []
        for index, (aid, record) in enumerate(records.items()):
            sources = deepcopy(record["sources"])
            for source in sources:
                for field in ("path", "repo", "ref", "sha256", "status", "pointer"):
                    if source.get(field) is None:
                        source.pop(field, None)
            parameters, tiles = self._view_parts(record)
            node_layout = layout.get(aid, {})
            parent = node_layout.get("parent_id", record["parent_id"])
            artifacts.append({"id": aid, "name": record["name"], "kind": record["kind"], "revision": record["revision"], "description": record["description"], "parent_id": parent if parent in records else None, "position": node_layout.get("position", [3.5 * (index % 8), 3.5 * (index // 8), 0]), "size": node_layout.get("size", 1), "axes": {**AXES, "evidence": "REGISTRY_DECLARATION", "materialization": "DESIGN"}, "sources": sources, "parameters": parameters, "tiles": tiles, "metadata": {"artifact_registry": {"identity_ref": record["identity_ref"], "artifact_id": aid, "revision": record["revision"], "digest": digest(record), "scope": record["scope"], "qualification": "BOUNDED_REGISTRY_VIEW_NOT_RUNTIME_BINDING"}}})
            artifacts[-1]["metadata"]["view_rotation"] = node_layout.get("view_rotation", [0, 0, 0])
        relations = [{"id": e["id"], "kind": "registry:" + e["kind"], "name": e["name"], "description": e.get("description", ""), "source": {"artifact_id": e["source"]}, "target": {"artifact_id": e["target"]}, "source_revision": records[e["source"]]["revision"], "target_revision": records[e["target"]]["revision"], "modality": e["modality"].lower(), "metadata": {"artifact_registry": {"relation_revision": e["revision"], "relation_digest": digest(e), "source_pins": {"source_revision": e["source_revision"], "target_revision": e["target_revision"]}, "qualifications": e["qualifications"]}, "executable": False}} for e in edges]
        project = normalize_workspace({"schema": "lion.polyhedral.studio/v2", "project_id": view_id, "name": root["name"] + " · rejestr", "artifacts": artifacts, "relations": relations, "relation_types": [{"id": k, "label": k, "description": "Registry relation; descriptive only"} for k in sorted({r["kind"] for r in relations})], "metadata": {"artifact_registry": {"schema": SCHEMA, "root_id": root["id"], "view_revision": view_revision, "depth": depth, "max_nodes": max_nodes, "artifact_ids": sorted(records), "relation_ids": sorted(e["id"] for e in edges), "truncated": truncated, "runtime_effect": "NONE"}, "initial_selection": root["id"]}})
        issues = validate_workspace(project)
        if any(i["severity"] == "error" for i in issues):
            raise ValueError("REGISTRY_PROJECTION_INVALID: " + ",".join(sorted({i["code"] for i in issues if i["severity"] == "error"})))
        return {"project": project, "coverage": {"selected_artifacts": len(artifacts), "selected_relations": len(relations), "max_nodes": max_nodes, "truncated": truncated, "registry_preserved": True}, "runtime_effect": "NONE"}

    def merge_view(self, project):
        """Explicit all-or-nothing semantic edits and separately versioned layout.

        Every visible artifact/relation is pinned. New/unbound objects and edge
        topology changes use put/link instead; a scene never rewrites source files.
        """
        document = _copy(project)
        issues = validate_workspace(document)
        if any(i["severity"] == "error" for i in issues):
            raise ValueError("REGISTRY_MERGE_INVALID_V2")
        document = normalize_workspace(document)
        view_pin = document.get("metadata", {}).get("artifact_registry", {})
        if view_pin.get("schema") != SCHEMA:
            raise ValueError("REGISTRY_MERGE_UNBOUND_VIEW")
        _integer(view_pin.get("view_revision"), "view_revision")
        root_id = _text(view_pin.get("root_id"), "root_id")
        depth = _integer(view_pin.get("depth"), "depth", 0, 4)
        maximum = _integer(view_pin.get("max_nodes"), "max_nodes", 1, 450)
        view_id = "registry-view:" + digest([root_id, depth, maximum])[:24]
        if document["project_id"] != view_id:
            raise ValueError("REGISTRY_MERGE_VIEW_ID")
        if sorted(n["id"] for n in document["artifacts"]) != view_pin.get("artifact_ids") or sorted(e["id"] for e in document["relations"]) != view_pin.get("relation_ids"):
            raise ValueError("REGISTRY_MERGE_MEMBERSHIP_USE_PUT_LINK_OR_PROJECTION_REMOVE")
        changed, layouts = [], {}
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN IMMEDIATE")
            current_view = db.execute("SELECT * FROM artifact_registry_views WHERE view_id=?", (view_id,)).fetchone()
            if (current_view["revision"] if current_view else 0) != view_pin["view_revision"]:
                raise ConflictError("REGISTRY_STALE_VIEW_REVISION")
            pinned = []
            for node in document["artifacts"]:
                rotation = node.get("metadata", {}).get("view_rotation", [0, 0, 0])
                if type(rotation) is not list or len(rotation) != 3 or any(type(v) not in (int, float) or not math.isfinite(v) for v in rotation):
                    raise ValueError("REGISTRY_VIEW_ROTATION")
                pin = node.get("metadata", {}).get("artifact_registry", {})
                if pin.get("artifact_id") != node["id"]:
                    raise ValueError("REGISTRY_MERGE_UNBOUND_ARTIFACT")
                row = self._resolve(db, node["id"])
                if row["status"] != "ACTIVE" or pin.get("revision") != row["revision"] or type(pin.get("revision")) is not int or pin.get("digest") != row["digest"]:
                    raise ConflictError("REGISTRY_MERGE_STALE_ARTIFACT")
                pinned.append((node, self._decode(row)))
            relation_pins = []
            for edge in document["relations"]:
                pin = edge.get("metadata", {}).get("artifact_registry", {})
                row = db.execute("SELECT * FROM artifact_registry_relations WHERE id=? AND status='ACTIVE' AND present=1", (edge["id"],)).fetchone()
                if row is None or type(pin.get("relation_revision")) is not int or pin["relation_revision"] != row["revision"] or pin.get("relation_digest") != row["digest"]:
                    raise ConflictError("REGISTRY_MERGE_STALE_RELATION")
                old = self._decode(row)
                if edge["source"] != {"artifact_id": old["source"]} or edge["target"] != {"artifact_id": old["target"]} or edge["kind"] != "registry:" + old["kind"] or edge["bindings"] or edge["gate"] != {"op": "all", "args": []} or edge["critical"] or edge["polarity"] != "positive" or edge["contract_ref"] or edge["group_id"] is not None:
                    raise ValueError("REGISTRY_MERGE_RELATION_TOPOLOGY_USE_LINK")
                relation_pins.append((edge, old))
            # All pins have passed before any authoritative version is appended.
            for node, record in pinned:
                parameters, tiles = self._view_parts(record)
                semantic_change = any(node[key] != record[key] for key in ("name", "kind", "description"))
                parts_change = node["parameters"] != parameters or node["tiles"] != tiles
                if semantic_change or parts_change:
                    for field in ("name", "kind", "description"):
                        record[field] = node[field]
                    if parts_change:
                        payload = deepcopy(record["payload"])
                        if not isinstance(payload, dict):
                            payload = {"value": payload}
                        if isinstance(payload.get("parameters"), dict) and isinstance(payload.get("tiles"), list):
                            payload.update(parameters=node["parameters"], tiles=node["tiles"])
                        else:
                            payload["studio_artifact"] = {"parameters": node["parameters"], "tiles": node["tiles"]}
                        record["payload"] = payload
                    updated, _ = self._write(db, self._normalize(record, record), "manual", "Explicit visual-model semantic merge")
                    changed.append({"id": updated["id"], "revision": updated["revision"]})
                layouts[node["id"]] = {key: deepcopy(node[key]) for key in ("position", "size", "parent_id")}
                layouts[node["id"]]["view_rotation"] = deepcopy(node.get("metadata", {}).get("view_rotation", [0, 0, 0]))
            for edge, old in relation_pins:
                if edge["name"] != old["name"] or edge["description"] != old.get("description", ""):
                    self.link({"id": edge["id"], "name": edge["name"], "description": edge["description"]}, old["revision"], db)
            layout_record = {"root_id": root_id, "depth": depth, "max_nodes": maximum, "layouts": layouts}
            if not current_view or self._decode(current_view) != layout_record:
                revision = (current_view["revision"] if current_view else 0) + 1
                db.execute("INSERT OR REPLACE INTO artifact_registry_views VALUES(?,?,?,?)", (view_id, revision, canonical(layout_record), digest(layout_record)))
                db.execute("INSERT INTO artifact_registry_view_versions VALUES(?,?,?,?,?)", (view_id, revision, canonical(layout_record), digest(layout_record), now()))
        return {"schema": SCHEMA, "status": "MERGED", "changed_artifacts": changed, **self.project(root_id, depth, maximum), "runtime_effect": "NONE"}

    @staticmethod
    def _project_identity(project_id, artifact):
        metadata = artifact.get("metadata", {})
        for key in ("artifact_registry", "artifact_core"):
            explicit = metadata.get(key, {}).get("identity_ref")
            if explicit:
                return explicit
        cid = metadata.get("architecture_catalog_id")
        node = metadata.get("catalog_node_id", metadata.get("architecture_node_id"))
        if cid and node:
            return "catalog:" + cid + ":" + node
        return "studio:" + project_id + ":artifact:" + artifact["id"]

    def _member(self, db, member_ref, origin, identity_ref, candidate, source_revision, source_document, frame_ref=None):
        aid = _id(identity_ref)
        # Generated source namespaces are human-readable. Refuse ambiguous
        # externally supplied delimiter combinations instead of joining objects.
        coordinates = {"catalog_node": ("catalog_id", "node_id"), "project_artifact": ("project_id", "artifact_id")}.get(origin)
        if coordinates:
            condition, keys = ("(artifact_id=? OR member_ref=?)", (aid, member_ref)) if origin == "catalog_node" else ("member_ref=?", (member_ref,))
            for existing in db.execute("SELECT member_ref,document FROM artifact_registry_members WHERE origin=? AND " + condition, (origin, *keys)):
                source = json.loads(existing["document"])["source_ref"]
                if any(source.get(key) != source_document.get(key) for key in coordinates):
                    raise IntegrityError("REGISTRY_SOURCE_IDENTITY_AMBIGUOUS")
        candidate.update(id=aid, identity_ref=identity_ref)
        row = db.execute("SELECT * FROM artifact_registry_artifacts WHERE id=?", (aid,)).fetchone()
        if row is None or (row["authority"] == member_ref and row["status"] == "ACTIVE"):
            record = self._normalize(candidate)
            self._write(db, record, member_ref, "Persisted source refresh")
        member = {"origin": origin, "source_ref": source_document, "qualification": "PERSISTED_MEMBER_REFERENCE_NOT_FRESH_EXTERNAL_OBSERVATION"}
        source_pin = digest([source_revision, source_document])
        db.execute("INSERT INTO artifact_registry_members(member_ref,artifact_id,origin,source_revision,source_digest,document,present,suppressed,frame_ref) VALUES(?,?,?,?,?,?,1,0,?) ON CONFLICT(member_ref) DO UPDATE SET artifact_id=excluded.artifact_id,source_revision=excluded.source_revision,source_digest=excluded.source_digest,document=excluded.document,present=1,frame_ref=excluded.frame_ref", (member_ref, aid, origin, str(source_revision), digest(source_document), canonical(member), frame_ref or member_ref))
        db.execute("INSERT OR IGNORE INTO artifact_registry_member_versions VALUES(?,?,?,?,?,?)", (member_ref, source_pin, aid, str(source_revision), canonical(member), now()))
        # The first membership is also a changed source frame for a pre-existing
        # authored object. Its older analysis had no such member to pin.
        db.execute("UPDATE artifact_registry_analyses SET freshness='STALE' WHERE id IN (SELECT analysis_id FROM artifact_registry_analysis_pins WHERE artifact_id=?)", (aid,))
        return aid

    @staticmethod
    def _frame(db, frame, source_pin, seen):
        seen.add(frame)
        row = db.execute("SELECT source_pin,present FROM artifact_registry_frames WHERE frame_ref=?", (frame,)).fetchone()
        if row and row[0] == source_pin and row[1]:
            return False
        # A frame is a complete persisted project/catalog/head, never a scene page.
        db.execute("UPDATE artifact_registry_members SET present=0 WHERE frame_ref=?", (frame,))
        db.execute("UPDATE artifact_registry_relations SET present=0 WHERE frame_ref=? AND authority<>'manual'", (frame,))
        # Conservative freshness covers exact source/view-frame pins too, even
        # when a manual semantic head prevents automatic source overwrite.
        db.execute("UPDATE artifact_registry_analyses SET freshness='STALE' WHERE id IN (SELECT p.analysis_id FROM artifact_registry_analysis_pins p JOIN artifact_registry_members m ON m.artifact_id=p.artifact_id WHERE m.frame_ref=?)", (frame,))
        db.execute("INSERT OR REPLACE INTO artifact_registry_frames(frame_ref,source_pin,synced_at,present) VALUES(?,?,?,1)", (frame, source_pin, now()))
        return True

    @staticmethod
    def _source_record(name, kind, payload, sources=None, parent_id=None, scope="AS_IS", modality="OBSERVED", basis="SOURCE_SNAPSHOT"):
        return {"name": name or kind, "kind": kind, "payload": payload, "sources": sources or [], "parent_id": parent_id, "scope": scope, "stability": "UNKNOWN", "modality": modality, "qualifications": [{"basis": basis, "status": modality, "note": "Observed persisted representation; semantic truth/runtime not verified"}]}

    def sync(self):
        """Index all persisted heads, never a capped UI page or bounded scene.

        Source tables are read in the registry write transaction. Catalog row
        digests are verified with its existing decoder; corruption rolls back
        every registry change. Only primary source owns automatic semantic edits.
        """
        with connect_workspace(self.workspace) as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            catalog_ids = [r[0] for r in db.execute("SELECT id FROM catalogs")] if "catalogs" in tables else []
        if catalog_ids:
            from .catalog_store import CatalogStore
            catalog_store = CatalogStore(self.workspace, seed=False)
            for cid in catalog_ids:
                catalog_store._ensure_index(cid)
        counts, diagnostics = {"projects": 0, "catalog_nodes": 0, "readings": 0, "knowledge": 0, "relations": 0, "unchanged_frames": 0}, []
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN IMMEDIATE")
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            seen_frames = set()
            pending_relations = []
            if "catalog_node_index" in tables:
                from .catalog_store import CatalogStore
                for catalog in db.execute("SELECT id,revision FROM catalogs ORDER BY id").fetchall():
                    cid, rev = catalog["id"], catalog["revision"]
                    frame = "catalog:" + cid; seen_frames.add(frame)
                    if not db.execute("SELECT 1 FROM catalog_index_revisions WHERE catalog_id=? AND revision=?", (cid, rev)).fetchone():
                        diagnostics.append({"code": "CATALOG_INDEX_NOT_READY", "catalog_id": cid}); continue
                    marker = db.execute("SELECT snapshot_sha256 FROM catalog_index_revisions WHERE catalog_id=? AND revision=?", (cid, rev)).fetchone()
                    if not self._frame(db, frame, digest([rev, marker[0]]), seen_frames):
                        counts["unchanged_frames"] += 1; continue
                    cursor = db.execute("SELECT * FROM catalog_node_index WHERE catalog_id=? AND revision=? ORDER BY node_id", (cid, rev))
                    for row in cursor:
                        node = CatalogStore._read_record(row)
                        identity = "catalog:" + cid + ":" + node["id"]
                        parent = _id("catalog:" + cid + ":" + node["parent_id"]) if node.get("parent_id") else None
                        self._member(db, "catalog:" + cid + ":node:" + node["id"], "catalog_node", identity, self._source_record(node.get("name", node["id"]), node.get("kind", "code"), node, [node["source"]] if node.get("source") else [], parent), rev, {"catalog_id": cid, "revision": rev, "node_id": node["id"], "source": node.get("source", {})}, frame)
                        counts["catalog_nodes"] += 1
                    for row in db.execute("SELECT * FROM catalog_relation_index WHERE catalog_id=? AND revision=? ORDER BY relation_id", (cid, rev)):
                        relation = CatalogStore._read_record(row)
                        pending_relations.append(("catalog:" + cid + ":relation:" + relation["id"], _id("catalog:" + cid + ":" + relation["source"]), _id("catalog:" + cid + ":" + relation["target"]), relation, "SOURCE_SNAPSHOT", frame))
            if "reading_heads" in tables:
                from .artifact_core import Observation, artifactize
                for row in db.execute("SELECT r.identity_ref,r.reading_id,r.document FROM readings r JOIN reading_heads h ON r.reading_id=h.reading_id ORDER BY r.identity_ref"):
                    if not self._frame(db, "reading:" + row["identity_ref"], row["reading_id"], seen_frames):
                        counts["unchanged_frames"] += 1; continue
                    reading = Observation.from_dict(json.loads(row["document"])); artifact = artifactize(reading)
                    record = reading.to_dict()
                    self._member(db, "reading:" + reading.identity_ref, "reading", reading.identity_ref, self._source_record(artifact["name"], artifact["kind"], {"payload": record["payload"], "profile": record["profile"], "facts": record["facts"], "semantic_axes": record["semantic_axes"], "studio_artifact": artifact}, artifact["sources"], basis="READING"), reading.reading_id, {"reading_id": reading.reading_id, "identity_ref": reading.identity_ref, "content_digest": reading.content_digest})
                    counts["readings"] += 1
            if "knowledge_records" in tables:
                for row in db.execute("SELECT * FROM knowledge_records ORDER BY kind,id"):
                    frame = "knowledge:" + row["kind"] + ":" + row["id"]
                    if not self._frame(db, frame, row["document_digest"], seen_frames):
                        counts["unchanged_frames"] += 1; continue
                    document = json.loads(row["document"])
                    if digest(document) != row["document_digest"]:
                        raise IntegrityError("REGISTRY_KNOWLEDGE_DIGEST_MISMATCH")
                    identity = "knowledge:" + row["kind"] + ":" + row["id"]
                    self._member(db, identity, "knowledge", identity, self._source_record(document.get("title", document.get("name", row["id"])), "analysis" if row["kind"] == "description" else "process", document, document.get("sources", []), modality="DECLARED", basis="DECLARED", scope="CANDIDATE"), row["revision"], {"knowledge_kind": row["kind"], "knowledge_id": row["id"], "revision": row["revision"], "target_ref": document.get("target_ref", {})})
                    counts["knowledge"] += 1
            if "projects" in tables:
                for row in db.execute("SELECT id,revision,document FROM projects ORDER BY id").fetchall():
                    pid = row["id"]; frame = "project:" + pid
                    if not self._frame(db, frame, digest([row["revision"], row["document"]]), seen_frames):
                        counts["unchanged_frames"] += 1; continue
                    project = json.loads(row["document"])
                    root_identity = "studio:project:" + pid
                    view_payload = {"project_id": pid, "project_revision": row["revision"], "frame": project.get("frame", {}), "organization": [{key: a.get(key) for key in ("id", "name", "parent_id", "position", "size")} for a in project.get("artifacts", [])], "relation_refs": [{key: r.get(key) for key in ("id", "kind", "source", "target")} for r in project.get("relations", [])], "metadata_ref": {"project_id": pid, "revision": row["revision"], "pointer": "/metadata"}}
                    root_id = self._member(db, "project:" + pid, "project", root_identity, self._source_record(project.get("name", pid), "visual_model", view_payload, basis="DESIGN", modality="DECLARED", scope=project.get("metadata", {}).get("scope", "AS_IS")), row["revision"], {"project_id": pid, "revision": row["revision"]}, frame)
                    mapping = {a["id"]: _id(self._project_identity(pid, a)) for a in project.get("artifacts", [])}
                    for artifact in project.get("artifacts", []):
                        identity = self._project_identity(pid, artifact)
                        self._member(db, "project:" + pid + ":artifact:" + artifact["id"], "project_artifact", identity, self._source_record(artifact.get("name", artifact["id"]), artifact.get("kind", "component"), _semantic_view(artifact), artifact.get("sources", []), None, scope=artifact.get("metadata", {}).get("scope", "AS_IS"), modality="DECLARED", basis="DESIGN"), artifact.get("revision", 1), {"project_id": pid, "project_revision": row["revision"], "artifact_id": artifact["id"], "artifact_revision": artifact.get("revision", 1), "view": {key: artifact[key] for key in ("parent_id", "position", "size") if key in artifact}}, frame)
                        pending_relations.append(("project:" + pid + ":projects:" + artifact["id"], root_id, mapping[artifact["id"]], {"kind": "projects", "name": "View membership"}, "DESIGN", frame))
                    for relation in project.get("relations", []):
                        source, target = relation.get("source", {}).get("artifact_id"), relation.get("target", {}).get("artifact_id")
                        if source in mapping and target in mapping:
                            pending_relations.append(("project:" + pid + ":relation:" + relation["id"], mapping[source], mapping[target], relation, "DESIGN", frame))
                    counts["projects"] += 1
            for member, source, target, relation, basis, frame in pending_relations:
                if not db.execute("SELECT 1 FROM artifact_registry_artifacts WHERE id=?", (source,)).fetchone() or not db.execute("SELECT 1 FROM artifact_registry_artifacts WHERE id=?", (target,)).fetchone():
                    diagnostics.append({"code": "RELATION_ENDPOINT_NOT_INDEXED", "member_ref": member}); continue
                rid = "registry-relation:" + digest(member)[:32]
                current = db.execute("SELECT revision FROM artifact_registry_relations WHERE id=?", (rid,)).fetchone()
                self.link({"id": rid, "source": source, "target": target, "kind": relation.get("kind", "related_to"), "name": relation.get("name", relation.get("kind", "related_to")), "scope": "AS_IS", "modality": "DECLARED" if basis == "DESIGN" else "OBSERVED", "qualifications": [{"basis": basis, "status": "DECLARED" if basis == "DESIGN" else "OBSERVED"}], "metadata": {"member_ref": member, "source_record": relation}, "sources": relation.get("sources", [])}, current["revision"] if current else 0, db, member, frame)
                db.execute("UPDATE artifact_registry_relations SET present=1 WHERE id=?", (rid,))
                counts["relations"] += 1
            # No source deletion inference: retain identities/history, mark only
            # memberships absent from the current persisted source frame set.
            for row in db.execute("SELECT frame_ref,present FROM artifact_registry_frames").fetchall():
                if row[0] not in seen_frames:
                    if row[1]:
                        db.execute("UPDATE artifact_registry_analyses SET freshness='STALE' WHERE id IN (SELECT p.analysis_id FROM artifact_registry_analysis_pins p JOIN artifact_registry_members m ON m.artifact_id=p.artifact_id WHERE m.frame_ref=?)", (row[0],))
                    db.execute("UPDATE artifact_registry_members SET present=0 WHERE frame_ref=?", (row[0],))
                    db.execute("UPDATE artifact_registry_relations SET present=0 WHERE frame_ref=? AND authority<>'manual'", (row[0],))
                    db.execute("UPDATE artifact_registry_frames SET present=0 WHERE frame_ref=?", (row[0],))
        return {"schema": SCHEMA, "status": "SYNCED", "counts": counts, "diagnostics": diagnostics, "absence_interpretation": "NOT_IN_CURRENT_PERSISTED_FRAME_NOT_SOURCE_DELETION", "deletion_policy": "EXPLICIT_TOMBSTONES_AND_SUPPRESSED_PROJECTIONS_NEVER_RESTORED_BY_SYNC", "runtime_effect": "NONE"}
