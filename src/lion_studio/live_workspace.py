"""Read-only live projections of explicitly registered local project sources."""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass, field
import gzip
import hashlib
import json
from pathlib import Path
import threading
import time

from . import live_manifest as inventory
from .architecture import project_view
from .catalog_store import CatalogStore
from .live_overlay import apply_overlay, restore_view_groups
from .source_inventory import index_directory, local_repository_id
from .source_workspace import _format_facts, _syntax, _text
from .store import ConflictError, canonical, digest, now
from .workspace_db import connect_workspace

SCHEMA = "lion.live-observation/v1"
ANALYZER = "source-inventory/v2"
FULL_INTERVAL = 45
FALLBACK_INTERVAL = 2
PARTIAL_RETRY_INTERVAL = 20
STABILITY_INTERVAL = 0.075
DEFAULT_FILES = 20000


@dataclass
class Session:
    project_id: str
    root: Path
    scope: str
    watch: object
    lock: threading.Lock = field(default_factory=threading.Lock)
    future: object = None
    unstable_checks: int = 0
    checked: float = 0
    full: float = 0
    revision: int = 0
    cache: dict | None = None
    result: dict | None = None
    request_full: bool = True
    last_access: float = field(default_factory=time.monotonic)
    analysis_cache: dict = field(default_factory=dict)
    saved_design_cache: dict = field(default_factory=dict)
    base_pin: tuple | None = None
    base_catalog: dict | None = None
    view_cache: tuple | None = None
    relations: tuple | None = None
    failed_reads: frozenset | None = None


def _unpack(raw):
    return json.loads(gzip.decompress(raw))


def _pack(value):
    return gzip.compress(canonical(value).encode(), compresslevel=2, mtime=0)


class LiveWorkspace:
    def __init__(self, self_workspace, *, max_files=DEFAULT_FILES, include_symbols=True):
        self.owner = self_workspace
        self.workspace = Path(self_workspace.workspace).resolve()
        self.store = self_workspace.store
        self.catalogs = CatalogStore(self.workspace, seed=False)
        self.max_files = max_files
        self.include_symbols = include_symbols
        self.sessions = {}
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="studio-live")
        self.closed = False
        self.stop = threading.Event()
        self.scheduler = None
        with connect_workspace(self.workspace) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS live_registered_roots(
                    catalog_id TEXT PRIMARY KEY, root TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS live_generations(
                    scope TEXT NOT NULL, generation INTEGER NOT NULL, operation TEXT NOT NULL,
                    project_id TEXT NOT NULL, project_revision INTEGER NOT NULL,
                    catalog_id TEXT NOT NULL, catalog_revision INTEGER NOT NULL,
                    manifest BLOB NOT NULL, summary TEXT NOT NULL,
                    PRIMARY KEY(scope,generation));
                CREATE TABLE IF NOT EXISTS live_scenes(
                    scope TEXT NOT NULL, generation INTEGER NOT NULL, document BLOB NOT NULL,
                    PRIMARY KEY(scope,generation));
                CREATE TABLE IF NOT EXISTS live_overlay_anchors(
                    scope TEXT NOT NULL, project_revision INTEGER NOT NULL, document BLOB NOT NULL,
                    PRIMARY KEY(scope,project_revision));
                CREATE TABLE IF NOT EXISTS live_heads(
                    scope TEXT PRIMARY KEY, generation INTEGER NOT NULL, summary TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS live_checks(
                    id INTEGER PRIMARY KEY, scope TEXT NOT NULL, at TEXT NOT NULL, summary TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS live_checks_scope ON live_checks(scope,id);
            """)

    def register_catalog(self, catalog_id, root):
        path = Path(root).resolve(strict=True)
        if not path.is_dir() or not catalog_id.startswith(local_repository_id(path) + ":"):
            raise ValueError("LIVE_REGISTRATION_UNVERIFIED")
        with connect_workspace(self.workspace) as db:
            db.execute("INSERT OR IGNORE INTO live_registered_roots VALUES(?,?)", (catalog_id, str(path)))

    def _binding(self, project_id):
        project = self.store.get(project_id)
        metadata = project.get("metadata", {})
        spawn = metadata.get("self_spawn", {})
        if metadata.get("lifecycle", {}).get("status") == "ARCHIVED":
            return project, None
        owner_id = self.owner._get("self_project_id")
        if project_id == owner_id:
            if spawn.get("qualification") == "SOURCE_ROOT_NOT_CONFIGURED":
                return project, None
            if (spawn.get("source_mode", "filesystem") != "filesystem"
                    or not spawn.get("source_root") or Path(spawn["source_root"]).resolve() != self.owner.root):
                return project, None
            return project, self.owner.root
        catalog_id = metadata.get("catalog_view", {}).get("catalog_id") or metadata.get("architecture_catalog_id")
        with connect_workspace(self.workspace) as db:
            row = db.execute("SELECT root FROM live_registered_roots WHERE catalog_id=?", (catalog_id,)).fetchone()
            if not row and type(metadata.get("live_generation")) is int:
                # A normal save of a live view carries the published catalog. Only
                # a generation already published by this project may supply its root.
                row = db.execute("SELECT json_extract(summary,'$.source_root') FROM live_generations "
                                 "WHERE project_id=? AND generation=? AND catalog_id=? AND scope=?",
                                 (project_id,metadata["live_generation"],catalog_id,metadata.get("live_scope"))).fetchone()
        return project, Path(row[0]) if row else None

    @staticmethod
    def _scope(project, root):
        return "live:" + digest([project, str(root)])[:40]

    @staticmethod
    def _empty(project_id, root=None, reason="OBSERVATION_PENDING"):
        supported = root is not None
        return {"schema": SCHEMA, "project_id": project_id, "scope": LiveWorkspace._scope(project_id, root) if supported else None,
                "source_root": str(root) if supported else None, "state": "PENDING" if supported else "UNSUPPORTED",
                "status": "CHECKING" if supported else "UNAVAILABLE", "reason": reason, "generation": None,
                "previous_generation": None, "cursor": 0, "observed_at": None, "checked_at": None,
                "changes": [], "change_counts": {}, "metrics": {}, "coverage": {"complete": False}}

    def _head(self, scope):
        with connect_workspace(self.workspace) as db:
            row = db.execute("SELECT summary FROM live_heads WHERE scope=?", (scope,)).fetchone()
        return json.loads(row[0]) if row else None

    def _session(self, project_id, root):
        from .live_watch import ProjectWatch
        if root == self.workspace or self.workspace in root.parents:
            raise ValueError("LIVE_ROOT_IS_PRIVATE_WORKSPACE")
        scope = self._scope(project_id, root)
        with self.lock:
            if self.closed:
                raise ValueError("LIVE_WORKSPACE_CLOSED")
            if scope not in self.sessions:
                if len(self.sessions) >= 6:
                    idle = sorted((v for v in self.sessions.values() if not v.future or v.future.done()),
                                  key=lambda v:v.last_access)
                    if not idle:
                        raise ValueError("LIVE_OBSERVER_CAPACITY")
                    self.sessions.pop(idle[0].scope)
                    idle[0].watch.close()
                self.sessions[scope] = Session(project_id, root, scope, ProjectWatch(root))
            if self.scheduler is None:
                self.scheduler = threading.Thread(target=self._schedule, name="studio-live-observer", daemon=True)
                self.scheduler.start()
            return self.sessions[scope]

    def _schedule(self):
        while not self.stop.wait(0.25):
            with self.lock:
                sessions = list(self.sessions.values())
            for session in sessions:
                if self.stop.is_set():
                    return
                try:
                    if time.monotonic() - session.last_access > 300 and session.project_id != self.owner.default_project_id():
                        with self.lock:
                            if self.sessions.get(session.scope) is session and (not session.future or session.future.done()):
                                self.sessions.pop(session.scope)
                                session.watch.close()
                        continue
                    self._status(session.project_id, False, scheduled=True)
                except (KeyError, OSError, ValueError):
                    continue

    def peek(self, project_id):
        _, root = self._binding(project_id)
        if root is None:
            return self._empty(project_id, reason="NO_REGISTERED_FILESYSTEM_SOURCE")
        scope = self._scope(project_id, root)
        with self.lock:
            s = self.sessions.get(scope)
            head = self._head(scope)
            result = s.result if s else None
            if result and (result.get("generation") or 0) >= (head or {}).get("generation", 0):
                return deepcopy(result)
        return head or self._empty(project_id, root)

    def status(self, project_id, force=False):
        return self._status(project_id, force, scheduled=False)

    def _status(self, project_id, force, *, scheduled):
        if type(force) is not bool:
            raise ValueError("LIVE_INVALID_FORCE")
        project, root = self._binding(project_id)
        if root is None:
            return self._empty(project_id, reason="NO_REGISTERED_FILESYSTEM_SOURCE")
        session = self._session(project_id, root)
        with session.lock:
            if not scheduled:
                session.last_access = time.monotonic()
            if session.future is None or session.future.done():
                changed, lost = self._poll(session)
                clock = time.monotonic()
                fallback = not session.watch.available and clock - session.checked >= FALLBACK_INTERVAL
                # Give a transient mixed read one early retry after the writes settle.
                # Continued churn and persistent read failures retain the normal backoff.
                retry_after = 1 if session.unstable_checks == 1 else PARTIAL_RETRY_INTERVAL
                retry_due = session.result and session.result["status"] in {"PARTIAL", "UNAVAILABLE"} and clock-session.checked >= retry_after
                known_gaps = (session.failed_reads if session.result
                    and session.result.get("reason") == "INCOMPLETE_SOURCE_COVERAGE" and session.cache is not None else None)
                full = (force or lost or fallback or session.request_full or clock - session.full >= FULL_INTERVAL
                        or (retry_due and not known_gaps))
                if changed and (session.cache is None or session.result and
                                session.result["status"] in {"PARTIAL","UNAVAILABLE","CONFLICT"} and not known_gaps):
                    full = True
                if full or changed or retry_due or (session.revision and project["revision"] != session.revision):
                    paths = None if full else changed | (known_gaps or set())
                    # A directory event may report only an indirect change. With
                    # no trustworthy paths a complete inventory is required.
                    paths = paths or None
                    if session.result is None:
                        session.result = self._head(session.scope) or self._empty(project_id, root)
                    session.result = {**session.result, "state": "PENDING", "status": "CHECKING",
                                      "reason": "RECONCILING", "checking": True}
                    session.request_full = False
                    session.future = self.pool.submit(self._observe, session, project, paths)
            result = deepcopy(session.result)
        return result or self.peek(project_id)

    def _poll(self, session):
        changed, lost = session.watch.poll()
        if not changed:
            return set(), lost
        # A registered data directory may have any name: SQLite journalling
        # there must never retrigger the observer which owns that database.
        paths = {p for p in session.watch.paths
                 if session.root / p != self.workspace and self.workspace not in (session.root / p).parents}
        if "." in paths:
            return set(), True
        return paths, lost

    def _old_manifest(self, scope, generation):
        if not generation:
            return {}
        with connect_workspace(self.workspace) as db:
            row = db.execute("SELECT manifest FROM live_generations WHERE scope=? AND generation=?",
                             (scope, generation)).fetchone()
        return _unpack(row[0]) if row else {}

    def _base(self, project, session):
        metadata = project.get("metadata", {})
        pin = metadata.get("self_spawn") or metadata.get("catalog_view") or {}
        if type(metadata.get("live_generation")) is int:
            v = metadata.get("catalog_view") or {}
            with connect_workspace(self.workspace) as db:
                owned = db.execute("SELECT catalog_id,catalog_revision FROM live_generations "
                                   "WHERE scope=? AND project_id=? AND generation=?",
                                   (session.scope,project["project_id"],metadata["live_generation"])).fetchone()
            if owned and (v.get("catalog_id"),v.get("revision")) == tuple(owned):
                pin = v
        cid = pin.get("catalog_id") or metadata.get("architecture_catalog_id")
        rev = pin.get("catalog_revision") or pin.get("revision")
        if cid and type(rev) is int:
            if session.base_pin == (cid,rev):
                return session.base_catalog
            try:
                session.base_catalog = self.catalogs.get(cid, rev)
                session.base_pin = (cid,rev)
                return session.base_catalog
            except KeyError:
                pass
        return None

    @staticmethod
    def _base_rows(catalog):
        rows = {}
        for node in (catalog or {}).get("nodes", []):
            path = node.get("path")
            if not path or node["kind"] not in {"file", "directory", "link"}:
                continue
            source, meta = node.get("source", {}), node.get("metadata", {})
            rows[path] = {"kind": node["kind"], "sha256": source.get("sha256"), "bytes": meta.get("bytes",0),
                          "reason": meta.get("content_status") if source.get("status") == "METADATA_ONLY" else None,
                          "identity": None}
        return rows

    @staticmethod
    def _relation_proofs(catalog):
        """Keep only the previous graph facts needed to compare semantic relations."""
        relations = []
        endpoints = set()
        for edge in catalog.get("relations", ()):
            source = edge.get("source_ref") or {}
            endpoints.update((edge.get("source"),edge.get("target")))
            relations.append({"source":edge.get("source"),"target":edge.get("target"),
                              "qualification":edge.get("qualification"),
                              "source_ref":{"path":source.get("path"),"sha256":source.get("sha256")} if source else {}})
        nodes = [{"id":node["id"],"source":{"path":node.get("source",{}).get("path"),
                                             "sha256":node.get("source",{}).get("sha256")}}
                 for node in catalog.get("nodes",()) if node["id"] in endpoints]
        return {"nodes":nodes, "relations":relations}

    def _previous_graph(self, session, head, fallback):
        if not head:
            return fallback
        if session.relations and session.relations[0] == head.get("catalog_id"):
            return session.relations[1]
        previous = self.catalogs.get(head["catalog_id"],head["catalog_revision"])
        session.relations = (head["catalog_id"],self._relation_proofs(previous))
        return session.relations[1]

    def _overlay_anchors(self, session, project, base, old, rows):
        with connect_workspace(self.workspace) as db:
            stored = db.execute("SELECT document FROM live_overlay_anchors WHERE scope=? AND project_revision=?",
                                (session.scope,project["revision"])).fetchone()
        if stored:
            return _unpack(stored[0])
        anchors = self._base_rows(base)
        for path, anchor in anchors.items():
            current = old.get(path) or rows.get(path)
            if current and current.get("sha256") and current["sha256"] == anchor["sha256"]:
                anchor["identity"] = current.get("identity")
        return anchors

    def _observe(self, s, project, paths):
        start = time.monotonic()
        opened = now()
        head = self._head(s.scope)
        status = head or self._empty(s.project_id, s.root)
        prior = status.get("generation") or 0
        base = None
        attempted_full = paths is None
        try:
            from .live_git import observe_git, source_membership
            from .live_fidelity import measure_fidelity
            if s.root.is_symlink() or not s.root.is_dir() or s.root.resolve() != s.root:
                raise OSError("SOURCE_ROOT_UNAVAILABLE")
            members, scope_error = source_membership(s.root)
            if scope_error:
                raise ValueError(scope_error)
            evidence = observe_git(s.root)
            git_before = digest(evidence)
            selected = {p for p in paths or () if p != ".git" and not p.startswith(".git/")} if paths is not None else None
            if paths and any(p.rpartition("/")[2] == ".gitignore" or p.startswith(".git/") or p==".git" for p in paths):
                selected = None
            # Any root switch, restart, or lost watcher starts from an independent full scan.
            total = 0
            same = False
            for attempt in range(2):
                attempted_full = attempted_full or selected is None
                first, c1 = inventory.scan(s.root, max_files=self.max_files, prior=s.cache, paths=selected, workspace=self.workspace, members=members)
                time.sleep(STABILITY_INTERVAL)
                second, coverage = inventory.scan(s.root, max_files=self.max_files, prior=s.cache, paths=selected, workspace=self.workspace, members=members)
                total += c1["source_bytes_read"] + coverage["source_bytes_read"]
                verified_paths, lost = self._poll(s)
                detected = bool(verified_paths)
                rows = inventory.manifest(second)
                same = (inventory.manifest(first) == rows and c1["diagnostics"] == coverage["diagnostics"]
                        and not lost and not detected)
                if same:
                    break
                selected = None if lost or selected is None or not verified_paths else selected | verified_paths
            git_after = observe_git(s.root)
            current_members, scope_error = source_membership(s.root)
            same = same and git_before == digest(git_after) and members == current_members and not scope_error
            note = dict(checked_at=now(), started_at=opened, checking=False, git=git_after,
                        metrics={"source_bytes_read":total, "passes":2 * (attempt + 1), "duration_ms":round((time.monotonic()-start)*1000),
                                 "strategy":"FULL" if selected is None else "CHANGED_PATHS",
                                 "notifier_available":s.watch.available, "notifier":s.watch.diagnostics,
                                 "changed_path_count":len(selected or ())},
                        coverage=coverage)
            complete = coverage["complete"]
            if not same or not complete and not any(r.get("sha256") for r in rows.values()):
                reason = "OBSERVATION_UNSTABLE" if not same else "NO_READABLE_SOURCE_EVIDENCE"
                status = {**status, **note, "status":"PARTIAL", "state":"PARTIAL", "reason":reason,
                          "uncertain":coverage["diagnostics"] or [reason]}
                status["coverage"] = {**coverage, "complete":False}
                old = self._old_manifest(s.scope,prior) if prior else self._base_rows(self._base(project,s))
                incomplete = measure_fidelity(old,rows,status["coverage"],None)
                status["fidelity"] = {"before":incomplete,"after":None,"basis":"UNPUBLISHED_PARTIAL_OBSERVATION"}
                self._record(s, status, prior)
                return
            note["last_complete_at"] = now() if selected is None and complete else status.get("last_complete_at")
            note["last_complete_generation"] = head.get("last_complete_generation") if head else None
            byte_key = inventory.content_key(rows)
            # If coverage is partial, observations may confirm readable files but
            # cannot establish that an unvisited prior path has been deleted.
            # Carry that address and its diagnostic, never its older hash as current bytes.
            observed_rows = rows
            if not complete:
                previous = self._old_manifest(s.scope,prior) if prior else self._base_rows(self._base(project,s))
                second = dict(second)
                for path, old_row in sorted(previous.items(), key=lambda entry: (entry[0].count("/"),entry[0])):
                    if path in second:
                        continue
                    parent = path.rpartition("/")[0]
                    if parent and (parent not in second or second[parent][0]["kind"] != "directory"):
                        continue
                    if members is not None and path not in members:
                        continue
                    second[path] = ({**old_row,"sha256":None,"bytes":0,"reason":"NOT_COVERED","identity":None}, None)
                rows = inventory.manifest(second)
            key = digest([s.scope, ANALYZER, inventory.POLICY, self.include_symbols, self.max_files, byte_key,
                          complete,coverage["diagnostics"],inventory.content_key(rows) if not complete else None])
            operation = digest([key, project["revision"], git_before])
            if head and head.get("operation") == operation:
                status = {**head, **note, "status":"READY", "state":"FRESH", "reason":"UNCHANGED", "uncertain":[]}
                # A failed check may have temporarily attached partial metrics to
                # the head. Retrieve the last published numbers when stability returns.
                if (head.get("fidelity") or {}).get("after") is None:
                    with connect_workspace(self.workspace) as db:
                        confirmed = db.execute("SELECT summary FROM live_generations WHERE scope=? AND generation=?", (s.scope,prior)).fetchone()
                    if confirmed:
                        status["fidelity"] = json.loads(confirmed[0]).get("fidelity",{})
                if status.get("fidelity"):
                    status["fidelity"] = {**status["fidelity"],"last_checked_at":note["checked_at"]}
                if not complete:
                    status.update(status="PARTIAL",state="PARTIAL",reason="INCOMPLETE_SOURCE_COVERAGE",uncertain=coverage["diagnostics"])
                elif head.get("conflicts"):
                    status.update(status="CONFLICT", state="CONFLICT", reason="OVERLAY_REVIEW_REQUIRED")
                self._record(s, status, prior)
            else:
                base = self._base(project,s)
                old = self._old_manifest(s.scope, prior) if prior else self._base_rows(base)
                changes = inventory.differences(old, rows,complete=complete)
                anchors = self._overlay_anchors(s,project,base,old if prior else {},rows)
                overlay_changes = inventory.differences(anchors,rows,complete=complete)
                # Reuse a prepared catalog across retries and Git-only changes.
                cid = "live-catalog:" + digest([key, project["project_id"], project["revision"]])
                try:
                    catalog = self.catalogs.get(cid, 1)
                    conflicts = catalog.get("metadata", {}).get("live_conflicts", [])
                except KeyError:
                    catalog = index_directory(str(s.root), include_symbols=self.include_symbols, max_files=self.max_files,
                                              observation=(second, coverage), analysis_cache=s.analysis_cache)
                    note["metrics"]["cached_analyses"] = catalog["coverage"].get("cached_files",0)
                    note["metrics"]["semantic_files"] = len(s.analysis_cache)
                    catalog["catalog_id"] = cid
                    catalog, conflicts = apply_overlay(project, base, catalog, overlay_changes, own_candidate=True,
                                                       saved_design_cache=s.saved_design_cache)
                    catalog.setdefault("metadata", {}).update(live_conflicts=conflicts, live_projection_key=key)
                    try:
                        self.catalogs.save_live(catalog, (head or {}).get("catalog_id"))
                    except ConflictError:
                        # Same content-addressed, project-scoped preparation by a second process.
                        self.catalogs.get(cid, 1)
                # In the interval spent deriving the graph new events invalidate the candidate.
                catalog["revision"] = 1
                prepared_view = self._render(project,catalog,prior+1,s.scope)
                current_changed, current_lost = self._poll(s)
                if current_changed or current_lost or git_before != digest(observe_git(s.root)):
                    status = {**status, **note, "status":"PARTIAL", "state":"PARTIAL", "reason":"SOURCE_CHANGED_BEFORE_PUBLICATION"}
                    self._record(s, status, prior)
                    return
                generation = prior + 1
                status = {"schema": SCHEMA, "project_id": s.project_id, "scope":s.scope, "source_root":str(s.root),
                          "status":"CONFLICT" if conflicts else "READY","state":"CONFLICT" if conflicts else "FRESH",
                          "reason":"OVERLAY_REVIEW_REQUIRED" if conflicts else "TWO_CONCORDANT_OBSERVATIONS",
                          "basis":"WORKING_TREE", "analyzer":ANALYZER, "options":{"include_symbols":self.include_symbols,"max_files":self.max_files},
                          "generation":generation, "previous_generation":prior or None, "cursor":generation,
                          "catalog_id":cid, "catalog_revision":1, "project_revision":project["revision"],
                          "observed_at":now(), "source_digest":byte_key, "projection_digest":key, "operation":operation,
                          "changes":changes[:150], "change_counts":dict(Counter(c["kind"] for c in changes)),
                          "changes_truncated":len(changes)>150, "conflicts":conflicts[:150], "uncertain":[], **note}
                previous_facts = measure_fidelity(old,observed_rows,coverage,self._previous_graph(s,head,base))
                if not complete:
                    status.update(status="PARTIAL",state="PARTIAL",reason="INCOMPLETE_SOURCE_COVERAGE",uncertain=coverage["diagnostics"])
                else:
                    status["last_complete_generation"] = generation
                status["fidelity"] = {"before":previous_facts,
                                      "after":measure_fidelity(self._base_rows(catalog),observed_rows,coverage,catalog),
                                      "basis":"PUBLISHED_GENERATION","last_checked_at":note["checked_at"]}
                status["metrics"]["duration_ms"] = round((time.monotonic()-start)*1000)
                with connect_workspace(self.workspace) as db:
                    db.execute("BEGIN IMMEDIATE")
                    r = db.execute("SELECT revision FROM projects WHERE id=?", (s.project_id,)).fetchone()
                    active = db.execute("SELECT generation FROM live_heads WHERE scope=?", (s.scope,)).fetchone()
                    if not r or r[0] != project["revision"] or (active[0] if active else 0) != prior:
                        raise ConflictError("LIVE_PUBLICATION_CONFLICT")
                    db.execute("INSERT INTO live_generations VALUES(?,?,?,?,?,?,?,?,?)",(
                        s.scope,generation,operation,s.project_id,project["revision"],cid,1,_pack(rows),canonical(status)))
                    db.execute("INSERT INTO live_scenes VALUES(?,?,?)",(s.scope,generation,_pack(prepared_view)))
                    db.execute("INSERT OR IGNORE INTO live_overlay_anchors VALUES(?,?,?)",(s.scope,project["revision"],_pack(anchors)))
                    db.execute("INSERT OR REPLACE INTO live_heads VALUES(?,?,?)",(s.scope,generation,canonical(status)))
                    self._telemetry(db,s,status)
                s.relations = (cid,self._relation_proofs(catalog))
            s.cache = {p:entry for p,entry in second.items() if entry[0]["reason"] != "NOT_COVERED"}
            s.revision = project["revision"]
            failed_reads = frozenset(path for path, row in rows.items() if row["reason"] == "FILE_READ_FAILED")
            s.failed_reads = (failed_reads if coverage["only_failed_file_reads"] and 0 < len(failed_reads) <= 128 else None)
        except Exception as error:
            # Callback workers must expose fault state even if the derived analyzer
            # or storage raises a failure distinct from an expected read conflict.
            status = {**(self._head(s.scope) or self._empty(s.project_id, s.root)), "checked_at":now(),
                      "state":"CONFLICT" if isinstance(error, ConflictError) else "UNAVAILABLE",
                      "status":"CONFLICT" if isinstance(error, ConflictError) else "UNAVAILABLE",
                      "reason":str(error)[:350] or type(error).__name__, "checking":False}
            current = self._head(s.scope)
            if isinstance(error, ConflictError) and current and current.get("generation") != prior:
                status = current
            else:
                # Record the failed attempt without replacing a concurrent publication.
                with connect_workspace(self.workspace) as db:
                    self._telemetry(db,s,status)
        finally:
            with s.lock:
                transient = status.get("reason") in {"OBSERVATION_UNSTABLE", "SOURCE_CHANGED_BEFORE_PUBLICATION"}
                s.unstable_checks = s.unstable_checks + 1 if transient else 0
                s.checked = time.monotonic()
                s.result = status
                # Checks on known read failures cannot postpone the periodic whole-root scan.
                if attempted_full:
                    s.full = s.checked

    def _record(self, session, status, prior):
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN IMMEDIATE")
            if prior:
                changed = db.execute("UPDATE live_heads SET summary=? WHERE scope=? AND generation=?",
                                     (canonical(status), session.scope, prior)).rowcount
                if not changed:
                    raise ConflictError("LIVE_PUBLICATION_CONFLICT")
            self._telemetry(db, session, status)

    @staticmethod
    def _telemetry(db, session, status):
        compact = {key: status.get(key) for key in ("status", "reason", "generation", "metrics")}
        db.execute("INSERT INTO live_checks(scope,at,summary) VALUES(?,?,?)",(session.scope, now(), canonical(compact)))
        db.execute("""DELETE FROM live_checks WHERE scope=? AND id NOT IN
                   (SELECT id FROM live_checks WHERE scope=? ORDER BY id DESC LIMIT 48)""",(session.scope,session.scope))

    def _generation(self, project_id, generation):
        if type(generation) is not int or generation < 1:
            raise ValueError("LIVE_GENERATION_REQUIRED")
        _, root = self._binding(project_id)
        if root is None:
            raise ValueError("NO_REGISTERED_FILESYSTEM_SOURCE")
        with connect_workspace(self.workspace) as db:
            row = db.execute("SELECT * FROM live_generations WHERE scope=? AND generation=? AND project_id=?",
                             (self._scope(project_id, root), generation, project_id)).fetchone()
        if row is None:
            raise KeyError("LIVE_GENERATION_NOT_FOUND")
        return row, root

    @staticmethod
    def _render(source, catalog, generation, scope):
        from .navigation import scope_view
        root_id = next(n["id"] for n in catalog["nodes"] if not n.get("parent_id"))
        p = scope_view(catalog, root_id, mode="design",limit=36)
        for key in ("project_id","name","revision","frame","created_at","updated_at"):
            if key in source:
                p[key] = source[key]
        p["metadata"]={**source["metadata"],**p["metadata"],"live_generation":generation,"live_scope":scope}
        return restore_view_groups(p,catalog)

    def view(self, project_id, generation):
        row, root = self._generation(project_id,generation)
        session = self.sessions.get(row["scope"])
        if session and session.view_cache and session.view_cache[0] == generation:
            return deepcopy(session.view_cache[1])
        with connect_workspace(self.workspace) as db:
            prepared = db.execute("SELECT document FROM live_scenes WHERE scope=? AND generation=?", (row["scope"],generation)).fetchone()
            if not prepared:
                old = db.execute("SELECT document FROM revisions WHERE project_id=? AND revision=?",
                                 (project_id,row["project_revision"])).fetchone()
        if prepared:
            p = _unpack(prepared[0])
        else:
            p = self._render(json.loads(old[0]),self.catalogs.get(row["catalog_id"],row["catalog_revision"]),generation,row["scope"])
        view = {"project":p, "project_id":project_id, "generation":generation, "source_root":str(root),
                "catalog_id":row["catalog_id"], "catalog_revision":row["catalog_revision"],
                "observation":json.loads(row["summary"]) if row["summary"] else None}
        if session:
            session.view_cache = (generation, deepcopy(view))
        return view

    def selection_view(self, project_id, generation, scope, catalog_id, catalog_revision,
                       project_revision):
        """Resolve a UI lens against the published owner, without starting a scan.

        Project CAS and live catalog identities are independent. Older published
        views can be read but cannot authorize a new mission. PARTIAL coverage
        is retained; the caller checks the selected node's actual source pin.
        """
        if (type(generation) is not int or generation < 1
                or type(project_revision) is not int or project_revision < 0
                or type(catalog_revision) is not int or catalog_revision < 1
                or not isinstance(scope, str) or not isinstance(catalog_id, str)):
            raise ConflictError("DEVELOPMENT_LIVE_SELECTION_PIN_REQUIRED")
        packet = self.view(project_id, generation)
        project = packet["project"]
        metadata = project.get("metadata", {})
        observation = packet.get("observation") or {}
        if (packet.get("project_id") != project_id or project.get("project_id") != project_id
                or packet.get("generation") != generation or metadata.get("live_generation") != generation
                or metadata.get("live_scope") != scope or observation.get("scope") != scope
                or packet.get("catalog_id") != catalog_id or packet.get("catalog_revision") != catalog_revision
                or project.get("revision") != project_revision
                or observation.get("project_revision") != project_revision
                or metadata.get("catalog_view", {}).get("catalog_id") != catalog_id
                or metadata.get("catalog_view", {}).get("revision") != catalog_revision):
            raise ConflictError("DEVELOPMENT_LIVE_SELECTION_PIN_CHANGED")
        return {"project": project, "scope": scope, "generation": generation,
                "catalog_id": catalog_id, "catalog_revision": catalog_revision,
                "project_revision": project_revision, "coverage_status": observation.get("status", "UNKNOWN"),
                "historical": not self.selection_current(project_id, scope, generation, project_revision,
                                                          catalog_id, catalog_revision)}

    def selection_current(self, project_id, scope, generation, project_revision, catalog_id, catalog_revision):
        saved, root = self._binding(project_id)
        if root is None or self._scope(project_id, root) != scope or saved["revision"] != project_revision:
            return False
        head = self._head(scope)
        return bool(head and head.get("generation") == generation
                    and head.get("project_revision") == project_revision
                    and head.get("catalog_id") == catalog_id and head.get("catalog_revision") == catalog_revision)

    def files(self, project_id, generation, path="", q="", offset=0, limit=100):
        inventory.valid_path(path, root=True)
        if not isinstance(q,str) or len(q)>500 or type(offset) is not int or offset < 0 or type(limit) is not int or not 1<=limit<=500:
            raise ValueError("LIVE_INVALID_PAGE")
        row, root = self._generation(project_id,generation)
        rows = _unpack(row["manifest"])
        if path and (path not in rows or rows[path]["kind"]!="directory" or rows[path]["reason"]):
            raise ValueError("LIVE_DIRECTORY_UNAVAILABLE")
        items=[]
        for rel, item in rows.items():
            parent, _, name = rel.rpartition("/")
            if parent == path and q.casefold() in name.casefold():
                items.append({**{k:v for k,v in item.items() if k != "identity"}, "path":rel, "name":name,
                              "readonly":bool(item["reason"]), "generation":generation})
        items.sort(key=lambda i:(i["kind"]!="directory",i["name"].casefold(),i["name"]))
        return {"project_id":project_id,"generation":generation,"scope":row["scope"],"source_root":str(root),"path":path,
                "items":items[offset:offset+limit],"total":len(items),"offset":offset,"limit":limit}

    def read(self, project_id, generation, path):
        inventory.valid_path(path)
        row, root = self._generation(project_id, generation)
        member = _unpack(row["manifest"]).get(path)
        if not member or member["kind"]!="file" or not member["sha256"] or member["reason"]:
            raise ConflictError("LIVE_GENERATION_FILE_UNAVAILABLE")
        try:
            raw = inventory.read_bytes(root,path)
        except OSError as exc:
            raise ConflictError("LIVE_PINNED_BYTES_UNAVAILABLE") from exc
        sha = hashlib.sha256(raw).hexdigest()
        if sha != member["sha256"]:
            raise ConflictError("LIVE_PINNED_BYTES_CHANGED")
        text = _text(raw)
        return {"project_id":project_id,"generation":generation,"source_root":str(root),"path":path,"kind":"file",
                "sha256":sha,"bytes":len(raw),"text":text,"readonly":False,"reason":None,
                "qualification":"CURRENT_BYTES_MATCH_PIN",**_format_facts(text),**_syntax(text,path)}

    def close(self):
        with self.lock:
            self.closed = True
        self.stop.set()
        if self.scheduler:
            self.scheduler.join()
        self.pool.shutdown(wait=True,cancel_futures=True)
        with self.lock:
            for session in self.sessions.values():
                session.watch.close()
            self.sessions.clear()
