"""Broker-owned artifact readings and a content-addressed observation journal.

The head is the latest accepted interpretation in this workspace, not a claim
that its external source remains current. Readers and projectors stay pure.
"""
from __future__ import annotations

from .workspace_db import database_path, connect_workspace

from contextlib import contextmanager
from pathlib import Path
import json
import sqlite3

from .artifact_core import Observation, artifactize, observe_value, project_from_readings
from .store import canonical, digest, now


class ReadingStore:
    def __init__(self, workspace):
        self.path = database_path(workspace)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS readings (reading_id TEXT PRIMARY KEY, identity_ref TEXT NOT NULL, document TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS reading_events (sequence INTEGER PRIMARY KEY AUTOINCREMENT, identity_ref TEXT NOT NULL, reading_id TEXT NOT NULL, previous_reading_id TEXT, status TEXT NOT NULL, observed_at TEXT NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS reading_identity ON reading_events(identity_ref,sequence)")
            db.execute("CREATE TABLE IF NOT EXISTS reading_heads (identity_ref TEXT PRIMARY KEY, reading_id TEXT NOT NULL, sequence INTEGER NOT NULL)")

    @contextmanager
    def connect(self):
        with connect_workspace(self.path.parent) as db:
            yield db

    def append(self, observation):
        return self.append_many([observation])[0]

    def append_many(self, observations, *, batch_owner=None, batch_digest=None):
        """A resumable self-reading batch advances its heads once per owner transition."""
        if (batch_owner is None) != (batch_digest is None):
            raise ValueError("INCOMPLETE_READING_BATCH_IDENTITY")

        if not isinstance(observations, list) or len(observations) > 500:
            raise ValueError("READINGS_ARRAY_LIMIT: 0..500")
        records = [Observation.from_dict(item.to_dict() if type(item) is Observation else item).to_dict() for item in observations]
        if any(record["status"] != "READ" for record in records):
            raise ValueError("UNSUPPORTED_READING_CANNOT_ADVANCE_HEAD")
        if len({record["identity_ref"] for record in records}) != len(records):
            raise ValueError("DUPLICATE_READING_IDENTITY")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if batch_owner is not None:
                db.execute("CREATE TABLE IF NOT EXISTS reading_batch_heads(owner TEXT PRIMARY KEY, digest TEXT NOT NULL)")
                prior = db.execute("SELECT digest FROM reading_batch_heads WHERE owner=?", (batch_owner,)).fetchone()
                if prior and prior[0] == batch_digest:
                    return []
                db.execute("INSERT OR REPLACE INTO reading_batch_heads VALUES(?,?)", (batch_owner,batch_digest))
            return [self._append(db, record) for record in records]

    @staticmethod
    def _append(db, record):
        identity, reading_id = record["identity_ref"], record["reading_id"]
        expected = record["context"].get("expected_previous_reading_id")
        expected_content = record["context"].get("expected_content_digest")
        head = db.execute("SELECT reading_id FROM reading_heads WHERE identity_ref=?", (identity,)).fetchone()
        previous = head[0] if head else None
        content_stale = expected_content is not None and expected_content != record["content_digest"]
        predecessor_stale = expected is not None and expected != previous and previous != reading_id
        status = "STALE" if content_stale or predecessor_stale else "UNCHANGED" if previous == reading_id else "ACCEPTED"
        existing = db.execute("SELECT document FROM readings WHERE reading_id=?", (reading_id,)).fetchone()
        encoded = canonical(record)
        if existing is not None and existing[0] != encoded:
            raise ValueError("READING_DIGEST_COLLISION")
        db.execute("INSERT OR IGNORE INTO readings VALUES(?,?,?)", (reading_id, identity, encoded))
        cursor = db.execute("INSERT INTO reading_events(identity_ref,reading_id,previous_reading_id,status,observed_at) VALUES(?,?,?,?,?)",
                            (identity, reading_id, previous, status, now()))
        sequence = cursor.lastrowid
        if status != "STALE":
            db.execute("INSERT OR REPLACE INTO reading_heads VALUES(?,?,?)", (identity, reading_id, sequence))
        return {"schema": "lion.reading-ledger-event/v1", "identity_ref": identity, "reading_id": reading_id,
                "previous_reading_id": previous, "current_reading_id": previous if status == "STALE" else reading_id,
                "sequence": sequence, "status": status, "deduplicated": existing is not None,
                "qualification": "WORKSPACE_READING_HISTORY_NOT_EXTERNAL_SOURCE_FRESHNESS"}

    def get(self, *, reading_id=None, identity_ref=None):
        if not isinstance(reading_id or identity_ref, str) or bool(reading_id) == bool(identity_ref):
            raise ValueError("READING_KEY: supply one reading_id or identity_ref")
        with self.connect() as db:
            if identity_ref:
                row = db.execute("SELECT r.document FROM readings r JOIN reading_heads h ON h.reading_id=r.reading_id WHERE h.identity_ref=?", (identity_ref,)).fetchone()
            else:
                row = db.execute("SELECT document FROM readings WHERE reading_id=?", (reading_id,)).fetchone()
        if row is None:
            raise KeyError("Nie ma takiego odczytu")
        return {"observation": Observation.from_dict(json.loads(row[0])).to_dict()}

    @staticmethod
    def _limit(value):
        if type(value) is not int or not 1 <= value <= 200:
            raise ValueError("READING_LIMIT: 1..200")
        return value

    def list(self, limit=100):
        with self.connect() as db:
            rows = db.execute("SELECT h.sequence,r.document FROM reading_heads h JOIN readings r ON r.reading_id=h.reading_id ORDER BY h.sequence DESC LIMIT ?", (self._limit(limit),)).fetchall()
        items = []
        for row in rows:
            record = json.loads(row["document"])
            items.append({**{key: record[key] for key in ("identity_ref", "reading_id", "content_digest", "kind", "status")},
                          "profile": {key: record["profile"][key] for key in ("id", "version", "digest")}, "sequence": row["sequence"]})
        return {"items": items, "qualification": "WORKSPACE_HEADS_NOT_REOBSERVED_SOURCES"}

    def history(self, identity_ref, limit=100):
        if not isinstance(identity_ref, str) or not identity_ref:
            raise ValueError("READING_IDENTITY_REQUIRED")
        with self.connect() as db:
            rows = db.execute("SELECT * FROM reading_events WHERE identity_ref=? ORDER BY sequence DESC LIMIT ?", (identity_ref, self._limit(limit))).fetchall()
        return {"items": [dict(row) for row in rows]}


class ArtifactService:
    """Composition adapter, called exclusively through a selected routing broker."""

    def __init__(self, workspace):
        self.readings = ReadingStore(workspace)

    def dispatch(self, operation, arguments):
        # A generated CoreAPI input port wraps its structured value in request.
        args = arguments.get("request", arguments)
        if not isinstance(args, dict):
            raise ValueError("ARTIFACT_ARGUMENTS_OBJECT_REQUIRED")
        if operation == "readings":
            return self.readings.list(args.get("limit", 100))
        if operation == "reading":
            return self.readings.get(reading_id=args.get("reading_id"), identity_ref=args.get("identity_ref"))
        if operation == "history":
            return self.readings.history(args["identity_ref"], args.get("limit", 100))
        if operation == "observe":
            observation = observe_value(args["value"], args["identity_ref"], kind=args.get("kind", "json_value"),
                                        profile=args.get("profile"), context=args.get("context"))
            record = observation.to_dict()
            if observation.status != "READ":
                return {"status": "UNSUPPORTED", "observation": record, "artifact": None, "project": None, "runtime_effect": "NONE"}
            content_stale = record["context"].get("expected_content_digest", record["content_digest"]) != record["content_digest"]
            artifact = None if content_stale else artifactize(observation)
            ledger = self.readings.append(observation)
            result = {"status": "READ" if ledger["status"] != "STALE" else "STALE", "observation": record,
                      "artifact": artifact if ledger["status"] != "STALE" else None, "ledger": ledger, "runtime_effect": "NONE"}
            # Parent identity may refer to another reading. A single preview must
            # not silently remove it or invent a parent; the batch projection
            # resolves it explicitly when that parent is included.
            result["project"] = None if ledger["status"] == "STALE" or record["context"].get("parent_identity_ref") else self._project([record], args)
            return result
        if operation == "project":
            project = self._project(args["readings"], args)
            ledger = self.readings.append_many(args["readings"])
            return {"status": "STALE" if any(row["status"] == "STALE" for row in ledger) else "PROJECTED",
                    "project": None if any(row["status"] == "STALE" for row in ledger) else project,
                    "ledger": ledger, "runtime_effect": "NONE"}
        if operation == "reconcile":
            from .artifact_evolution import reconcile_readings
            return reconcile_readings(args["previous"], args["current"])
        if operation == "process.compile":
            from .artifact_evolution import compile_process
            return compile_process(args["project"], args.get("feedback_bounds"))
        if operation == "evolve":
            from .artifact_evolution import evolve
            return evolve(args)
        if operation == "self.read":
            from .self_reading import default_source_root, read_self_model
            result = read_self_model(args.get("root", default_source_root()),
                                     **{key: args[key] for key in ("descriptor", "source_mode", "ref", "max_files", "max_artifacts", "include_catalog") if key in args})
            readings = result.pop("readings", [])
            events = self.readings.append_many(readings)
            result["ledger_summary"] = {"retained": len(events), "counts": {state: sum(row["status"] == state for row in events) for state in ("ACCEPTED", "UNCHANGED", "STALE")},
                                        "resolution": "artifact.reading by reading_id", "scope": "BOUNDED_SCENE_READINGS"}
            return result
        raise ValueError("ARTIFACT_OPERATION_UNKNOWN")

    @staticmethod
    def _project(readings, args):
        if not isinstance(readings, list):
            raise ValueError("READINGS_ARRAY_REQUIRED")
        identities = sorted(item.get("identity_ref", "") for item in readings if isinstance(item, dict))
        return project_from_readings(readings, project_id=args.get("project_id", "factory:" + digest(identities)[:24]),
                                     name=args.get("name", "Fabryka artefaktów"), relations=args.get("relations"))
