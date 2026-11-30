"""Bounded local file effect provider for the Studio routing broker.

This module neither grants canonical LION authority nor implements LPCL. It
materializes an exact, reviewed Studio plan only inside a provider-owned
sandbox. Semantic 9D metadata never authorizes an effect. SQLite records plans,
execution journals, observations, compensations and a local unsigned hash chain.
No shell, import of generated code, network, Git mutation or arbitrary root is
available. External ai_platform admission remains NOT_BOUND.
"""
from __future__ import annotations

from .workspace_db import database_path, connect_workspace

import base64
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import stat
import threading
import time
import uuid
from datetime import datetime, timezone

SCHEMA = "lion.studio-code-plan/v1"
FRAME_SCHEMA = "lion.studio-broker-frame/v1"
RECEIPT_SCHEMA = "lion.studio-code-receipt/v1"
AXES = ("T", "S", "R", "E", "I", "F", "A", "P", "D")
PHASES = ("PHASE_INTENT", "PHASE_EXECUTION_CONTRACT", "CAPABILITY_BINDING", "ACTION_IR", "EFFECT", "COMPLETION")
DEFAULT_EXTENSIONS = (".py", ".js", ".ts", ".json", ".md", ".txt", ".css", ".html", ".yaml", ".yml", ".toml")
PROTECTED = frozenset({".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__", ".idea", ".ssh", ".aws"})
RESERVED = frozenset({"CON", "PRN", "AUX", "NUL", *(f"COM{x}" for x in range(1, 10)), *(f"LPT{x}" for x in range(1, 10))})
_HEX = re.compile(r"^[0-9a-f]{64}$")
_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


class BrokerError(ValueError):
    """Invalid or unbound local effect request."""


class BrokerConflict(BrokerError):
    """A pinned precondition no longer holds."""


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _bytes_digest(value):
    return hashlib.sha256(value).hexdigest()


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _int(value, name, low, high):
    if type(value) is not int or not low <= value <= high:
        raise BrokerError(f"{name}: wymagana liczba całkowita {low}..{high}")
    return value


def _label(value, name, maximum=2000):
    if not isinstance(value, str) or not value.strip() or "\0" in value or len(value) > maximum:
        raise BrokerError(f"{name}: wymagany tekst, maksymalnie {maximum} znaków")
    return value


def semantic_frame(semantic9d=None):
    """Own candidate semantic payload, deliberately not CommunicationEnvelope."""
    axes = {key: None for key in AXES}
    if semantic9d is not None:
        if not isinstance(semantic9d, dict) or set(semantic9d) - set(AXES):
            raise BrokerError("semantic9d dopuszcza wyłącznie osie T,S,R,E,I,F,A,P,D")
        axes.update(deepcopy(semantic9d))
    try:
        encoded = _canonical(axes).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise BrokerError("semantic9d musi być skończonym JSON") from exc
    if len(encoded) > 32768:
        raise BrokerError("semantic9d przekracza 32 KiB")
    return {"schema": "lion.studio-semantic9d/v1", "qualification": "CANDIDATE_SEMANTIC_PROJECTION",
            "authority_effect": "NONE", "axes": axes}


class StudioBroker:
    """Real local code provider used by the independent Studio routing broker."""

    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.path = database_path(workspace)
        self.sandboxes = self.workspace / "broker-worktrees"
        if self.sandboxes.is_symlink():
            raise BrokerError("Katalog broker-worktrees nie może być dowiązaniem")
        self.sandboxes.mkdir(exist_ok=True)
        with _LOCKS_GUARD:
            self._lock = _LOCKS.setdefault(str(self.path), threading.RLock())
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS broker_bindings (
                    id TEXT PRIMARY KEY, document TEXT NOT NULL, generation INTEGER NOT NULL,
                    status TEXT NOT NULL, pending_run TEXT);
                CREATE TABLE IF NOT EXISTS broker_plans (
                    id TEXT PRIMARY KEY, document TEXT NOT NULL, digest TEXT NOT NULL,
                    status TEXT NOT NULL, created_at TEXT NOT NULL, latest_run_id TEXT);
                CREATE TABLE IF NOT EXISTS broker_runs (
                    id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, kind TEXT NOT NULL,
                    status TEXT NOT NULL, document TEXT NOT NULL, journal TEXT,
                    created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS broker_ledger (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
                    subject TEXT NOT NULL, document TEXT NOT NULL,
                    previous_hash TEXT, event_hash TEXT NOT NULL);
            """)
        # Interrupted writes remain explicit. Only a run created by this exact
        # provider can be compensated; foreign edits are never overwritten.
        self.recover()

    @contextmanager
    def connect(self):
        with connect_workspace(self.path.parent) as db:
            yield db

    @contextmanager
    def _provider_lock(self):
        """Cross-process lease: a second broker cannot recover a live writer."""
        with self._lock:
            lock_path = self.workspace / ".broker-provider.lock"
            if lock_path.is_symlink():
                raise BrokerError("Plik blokady providera nie może być dowiązaniem")
            with lock_path.open("a+b") as handle:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0, 2)
                    if handle.tell() == 0:
                        handle.write(b"0")
                        handle.flush()
                    deadline = time.monotonic() + 15
                    while True:
                        try:
                            handle.seek(0)
                            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                            break
                        except OSError:
                            if time.monotonic() >= deadline:
                                raise BrokerConflict("Provider jest zajęty w innym procesie")
                            time.sleep(0.02)
                    try:
                        yield
                    finally:
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    deadline = time.monotonic() + 15
                    while True:
                        try:
                            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                            break
                        except BlockingIOError:
                            if time.monotonic() >= deadline:
                                raise BrokerConflict("Provider jest zajęty w innym procesie")
                            time.sleep(0.02)
                    try:
                        yield
                    finally:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def _event(self, db, kind, subject, document):
        row = db.execute("SELECT event_hash FROM broker_ledger ORDER BY seq DESC LIMIT 1").fetchone()
        previous = row[0] if row else None
        item = {"kind": kind, "subject": subject, "document": document, "previous_hash": previous}
        db.execute("INSERT INTO broker_ledger(kind,subject,document,previous_hash,event_hash) VALUES(?,?,?,?,?)",
                   (kind, subject, _canonical(document), previous, _digest(item)))

    def _binding(self, db, binding_id):
        if not isinstance(binding_id, str) or not _ID.fullmatch(binding_id):
            raise BrokerError("Niepoprawny identyfikator bindingu")
        row = db.execute("SELECT * FROM broker_bindings WHERE id=?", (binding_id,)).fetchone()
        if row is None:
            raise KeyError("Binding brokera nie istnieje")
        result = json.loads(row["document"])
        result.update(generation=row["generation"], status=row["status"], pending_run=row["pending_run"])
        return result

    def create_binding(self, config=None):
        config = config or {}
        if not isinstance(config, dict) or set(config) - {"binding_id", "name", "allowed_extensions", "max_files", "max_bytes"}:
            raise BrokerError("Niepoprawna konfiguracja bindingu; korzeń jest zarządzany przez Studio")
        binding_id = config.get("binding_id", "sandbox-" + uuid.uuid4().hex[:12])
        if not isinstance(binding_id, str) or not _ID.fullmatch(binding_id):
            raise BrokerError("binding_id: 1..64 liter, cyfr, _ lub -")
        if binding_id.upper() in RESERVED:
            raise BrokerError("Zastrzeżony identyfikator bindingu")
        name = _label(config.get("name", "Lokalny sandbox kodu"), "name", 240)
        extensions = config.get("allowed_extensions", list(DEFAULT_EXTENSIONS))
        if (not isinstance(extensions, list) or not extensions or len(extensions) > 32
                or any(not isinstance(x, str) or not re.fullmatch(r"\.[a-z0-9]{1,12}", x) or x in {".env", ".key", ".pem", ".pfx"} for x in extensions)):
            raise BrokerError("allowed_extensions: lista rozszerzeń plików tekstowych")
        policy = {"scope": "APPLICATION_OWNED_SANDBOX", "allowed_extensions": sorted(set(extensions)),
                  "max_files": _int(config.get("max_files", 32), "max_files", 1, 128),
                  "max_bytes": _int(config.get("max_bytes", 1048576), "max_bytes", 1, 4194304),
                  "effect_ceiling": "UTF8_FILE_WRITE", "shell": False, "network": False,
                  "canonical_authority": "NOT_BOUND", "source": "EXPLICIT_LOCAL_BINDING_CONFIGURATION"}
        root = self.sandboxes / binding_id
        with self._provider_lock(), self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM broker_bindings WHERE id=?", (binding_id,)).fetchone():
                raise BrokerConflict("Binding o tym identyfikatorze już istnieje")
            # Never adopt a pre-existing directory (possibly user data or a link).
            if root.exists() or root.is_symlink():
                raise BrokerConflict("Sandbox już istnieje poza rejestrem brokera")
            if self.sandboxes.is_symlink():
                raise BrokerError("Korzeń sandboxów został zastąpiony dowiązaniem")
            root.mkdir()
            document = {"schema": "lion.studio-code-binding/v1", "id": binding_id, "name": name,
                        "root": str(root), "created_at": _now(), "policy": policy}
            db.execute("INSERT INTO broker_bindings VALUES(?,?,0,'READY',NULL)", (binding_id, _canonical(document)))
            self._event(db, "BINDING_CREATED", binding_id, document)
        return self.get_binding(binding_id)

    def get_binding(self, binding_id):
        with self.connect() as db:
            return self._binding(db, binding_id)

    def list_bindings(self):
        with self.connect() as db:
            return [self._binding(db, row[0]) for row in db.execute("SELECT id FROM broker_bindings ORDER BY id")]

    def _safe_path(self, binding, relative, allow_missing_parents=True):
        if (not isinstance(relative, str) or not relative or len(relative) > 512 or "\\" in relative
                or ":" in relative or "\0" in relative or relative.startswith("/") or "//" in relative):
            raise BrokerError("Wymagana względna ścieżka POSIX bez .., dysku i separatora Windows")
        parts = relative.split("/")
        if any(not p or p in {".", ".."} or p.endswith((" ", ".")) for p in parts):
            raise BrokerError("Niedozwolony segment ścieżki")
        for part in parts:
            lower = part.lower()
            if (lower in PROTECTED or lower == ".env" or lower.startswith(".env.")
                    or part.split(".")[0].upper() in RESERVED or any(ord(c) < 32 for c in part)
                    or any(c in '<>"|?*' for c in part)):
                raise BrokerError("Ścieżka zawiera chroniony lub zastrzeżony segment")
        if PurePosixPath(relative).suffix.lower() not in binding["policy"]["allowed_extensions"]:
            raise BrokerError("Rozszerzenie poza kontraktem bindingu")
        # Reconstruct from our own base, never trust an arbitrary stored root.
        root = self.sandboxes / binding["id"]
        if str(root) != binding["root"] or not root.is_dir():
            raise BrokerError("Niespójny lub niezwiązany korzeń sandboxu")
        for directory in (self.sandboxes, root):
            info = directory.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise BrokerError("Korzeń sandboxu nie może być dowiązaniem lub reparse point")
        current = root
        for index, part in enumerate(parts):
            current = current / part
            try:
                info = current.lstat()
            except FileNotFoundError:
                if not allow_missing_parents and index < len(parts) - 1:
                    raise BrokerError("Nie istnieje katalog nadrzędny")
                continue
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise BrokerError("Dowiązania i reparse points są zabronione")
            if index < len(parts) - 1 and not stat.S_ISDIR(info.st_mode):
                raise BrokerError("Rodzic ścieżki nie jest katalogiem")
            if index == len(parts) - 1 and not stat.S_ISREG(info.st_mode):
                raise BrokerError("Cel nie jest zwykłym plikiem")
            if index == len(parts) - 1 and info.st_nlink > 1:
                raise BrokerError("Plik ma dodatkowe twarde dowiązania")
        return current

    def _read(self, binding, relative):
        path = self._safe_path(binding, relative)
        try:
            with path.open("rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
                    raise BrokerError("Cel nie jest samodzielnym plikiem")
                content = handle.read(binding["policy"]["max_bytes"] + 1)
        except FileNotFoundError:
            return None
        if len(content) > binding["policy"]["max_bytes"]:
            raise BrokerError("Plik przekracza kontrakt max_bytes")
        try:
            content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise BrokerError("Broker obsługuje wyłącznie istniejące pliki UTF-8") from exc
        return content

    def _preimages(self, binding, changes):
        journal = []
        total = 0
        for item in changes:
            before = self._read(binding, item["path"])
            observed = _bytes_digest(before) if before is not None else None
            if observed != item["before_sha256"]:
                raise BrokerConflict(f"Nieaktualne bajty wejściowe: {item['path']}")
            after = item["after_text"].encode("utf-8")
            total += len(before or b"") + len(after)
            if total > 2 * binding["policy"]["max_bytes"]:
                raise BrokerError("Łączne bajty przekraczają kontrakt bindingu")
            journal.append({"path": item["path"], "before": base64.b64encode(before).decode("ascii") if before is not None else None,
                            "before_sha256": observed, "after_sha256": item["after_sha256"]})
        return journal

    def propose(self, request):
        if not isinstance(request, dict):
            raise BrokerError("Plan musi być obiektem")
        expected = _int(request.get("expected_generation"), "expected_generation", 0, 2147483647)
        intent = _label(request.get("intent"), "intent")
        incoming = request.get("changes")
        with self._provider_lock(), self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            binding = self._binding(db, request.get("binding_id"))
            if binding["status"] != "READY" or binding["generation"] != expected:
                raise BrokerConflict("Binding niegotowy lub zmieniona generacja")
            if not isinstance(incoming, list) or not 1 <= len(incoming) <= binding["policy"]["max_files"]:
                raise BrokerError("Liczba zmian poza kontraktem bindingu")
            changes, seen, total = [], set(), 0
            for item in incoming:
                if not isinstance(item, dict) or set(item) != {"path", "before_sha256", "after_text"}:
                    raise BrokerError("Zmiana wymaga dokładnie path,before_sha256,after_text")
                path = item["path"]
                self._safe_path(binding, path)
                folded = path.casefold()
                if folded in seen:
                    raise BrokerError("Powtórzona ścieżka zmiany")
                seen.add(folded)
                before = item["before_sha256"]
                if before is not None and (not isinstance(before, str) or not _HEX.fullmatch(before)):
                    raise BrokerError("before_sha256 musi być null lub SHA-256")
                after = item["after_text"]
                if not isinstance(after, str) or "\0" in after:
                    raise BrokerError("after_text wymaga tekstu UTF-8 bez NUL")
                try:
                    raw = after.encode("utf-8")
                except UnicodeEncodeError as exc:
                    raise BrokerError("after_text zawiera niepoprawne znaki Unicode") from exc
                total += len(raw)
                if total > binding["policy"]["max_bytes"]:
                    raise BrokerError("Przekroczono max_bytes kontraktu")
                after_digest = _bytes_digest(raw)
                if after_digest == before:
                    raise BrokerError("Zmiana bez różnicy bajtów")
                changes.append({"path": path, "before_sha256": before, "after_text": after,
                                "after_sha256": after_digest, "after_bytes": len(raw)})
            # Parent/file collisions must fail before any write.
            names = {c["path"].casefold() for c in changes}
            if any(any("/".join(c["path"].casefold().split("/")[:i]) in names
                       for i in range(1, len(c["path"].split("/")))) for c in changes):
                raise BrokerError("Plan używa tej samej ścieżki jako pliku i katalogu")
            self._preimages(binding, changes)
            semantic = semantic_frame(request.get("semantic9d"))
            project_ref = request.get("project_ref")
            if project_ref is not None and (not isinstance(project_ref, (dict, str)) or len(_canonical(project_ref).encode()) > 8192):
                raise BrokerError("project_ref wymaga krótkiego JSON")
            plan_id, stamp = "plan-" + uuid.uuid4().hex, _now()
            action = {"schema": "lion.studio-action-ir/v1", "operation": "WRITE_UTF8_FILES",
                      "binding_id": binding["id"], "effect_ceiling": "UTF8_FILE_WRITE",
                      "change_digests": [{"path": c["path"], "before_sha256": c["before_sha256"], "after_sha256": c["after_sha256"]} for c in changes],
                      "canonical_action_ir": "NOT_BOUND"}
            payload = {"schema": SCHEMA, "plan_id": plan_id, "created_at": stamp,
                       "intent": intent, "binding_id": binding["id"], "binding_policy_digest": _digest(binding["policy"]),
                       "expected_generation": expected, "changes": changes, "project_ref": deepcopy(project_ref),
                       "action_ir": action, "phases": [{"id": f"phase-{i+1}", "stage": name, "provider": "studio.local-file-provider/v1", "status": "PROPOSED"} for i, name in enumerate(PHASES)]}
            payload["frame"] = {"schema": FRAME_SCHEMA, "qualification": "STUDIO_ADAPTER_CANDIDATE",
                                "sender_ref": "studio:operator-proposal", "recipient_ref": "studio:local-file-provider",
                                "payload_ref": plan_id, "semantic_payload": semantic,
                                "canonical_communication_envelope": "NOT_BOUND", "transport": "LOCAL_ROUTING_BROKER"}
            plan_digest = _digest(payload)
            db.execute("INSERT INTO broker_plans VALUES(?,?,?,'PROPOSED',?,NULL)", (plan_id, _canonical(payload), plan_digest, stamp))
            self._event(db, "PLAN_PROPOSED", plan_id, {"plan_digest": plan_digest, "binding_id": binding["id"], "expected_generation": expected})
        return self.get_plan(plan_id)

    def _plan(self, db, plan_id, plan_digest=None):
        row = db.execute("SELECT * FROM broker_plans WHERE id=?", (plan_id,)).fetchone()
        if row is None:
            raise KeyError("Plan brokera nie istnieje")
        document = json.loads(row["document"])
        if _digest(document) != row["digest"]:
            raise BrokerError("Uszkodzony digest zapisanego planu")
        if plan_digest is not None and row["digest"] != plan_digest:
            raise BrokerConflict("Digest planu nie odpowiada dokładnym bajtom")
        return document, row

    def get_plan(self, plan_id):
        with self.connect() as db:
            document, row = self._plan(db, plan_id)
            return {**document, "plan_digest": row["digest"], "status": row["status"], "latest_run_id": row["latest_run_id"], "digest_scope": "IMMUTABLE_PLAN_DOCUMENT"}

    def list_plans(self, limit=50):
        _int(limit, "limit", 1, 200)
        with self.connect() as db:
            return [{"plan_id": r["id"], "plan_digest": r["digest"], "status": r["status"],
                     "created_at": r["created_at"], "latest_run_id": r["latest_run_id"],
                     "binding_id": json.loads(r["document"])["binding_id"], "intent": json.loads(r["document"])["intent"]}
                    for r in db.execute("SELECT * FROM broker_plans ORDER BY created_at DESC LIMIT ?", (limit,))]

    def _check_binding(self, db, plan):
        binding = self._binding(db, plan["binding_id"])
        if binding["generation"] != plan["expected_generation"] or binding["status"] != "READY":
            raise BrokerConflict("Zmieniła się generacja lub gotowość bindingu")
        if _digest(binding["policy"]) != plan["binding_policy_digest"]:
            raise BrokerConflict("Kontrakt bindingu zmienił się od propozycji")
        return binding

    def simulate(self, plan_id, plan_digest):
        if not isinstance(plan_digest, str) or not _HEX.fullmatch(plan_digest):
            raise BrokerError("Symulacja wymaga jawnego plan_digest SHA-256")
        with self._provider_lock(), self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            plan, row = self._plan(db, plan_id, plan_digest)
            if row["status"] not in {"PROPOSED", "SIMULATED"}:
                raise BrokerConflict("Plan wykonany lub zablokowany; symulacja wymaga nowego planu")
            binding = self._check_binding(db, plan)
            self._preimages(binding, plan["changes"])
            run_id, stamp = "simulation-" + uuid.uuid4().hex, _now()
            result = {"schema": RECEIPT_SCHEMA, "run_id": run_id, "plan_id": plan_id, "plan_digest": plan_digest,
                      "kind": "SIMULATION", "qualification": "SIMULATION_ONLY", "status": "SIMULATED",
                      "created_at": stamp, "binding_id": binding["id"], "generation": binding["generation"],
                      "effect": {"state": "NONE", "files": []}, "readback": {"state": "PREIMAGES_VERIFIED", "files": [{"path": c["path"], "sha256": c["before_sha256"]} for c in plan["changes"]]},
                      "predicted": [{"path": c["path"], "sha256": c["after_sha256"], "bytes": c["after_bytes"]} for c in plan["changes"]],
                      "phases": [{"stage": p, "status": "SIMULATED"} for p in PHASES],
                      "canonical_runtime": "NOT_BOUND"}
            result["receipt_digest"] = _digest(result)
            db.execute("INSERT INTO broker_runs VALUES(?,?,?,'SIMULATED',?,NULL,?)", (run_id, plan_id, "SIMULATION", _canonical(result), stamp))
            db.execute("UPDATE broker_plans SET status='SIMULATED',latest_run_id=? WHERE id=?", (run_id, plan_id))
            self._event(db, "PLAN_SIMULATED", run_id, {"plan_id": plan_id, "receipt_digest": result["receipt_digest"]})
        return result

    def _atomic_write(self, binding, relative, content):
        """Replace one file; hook kept small so failure tests exercise real writes."""
        path = self._safe_path(binding, relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._safe_path(binding, relative, allow_missing_parents=False)
        temporary = path.parent / (".lion-write-" + uuid.uuid4().hex)
        try:
            with temporary.open("xb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            self._safe_path(binding, relative, allow_missing_parents=False)
            os.replace(temporary, path)
        finally:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass

    def _compensate(self, binding, journal):
        observations, blocked = [], False
        for item in reversed(journal):
            try:
                current = self._read(binding, item["path"])
                observed = _bytes_digest(current) if current is not None else None
                if observed == item["before_sha256"]:
                    status = "UNCHANGED"
                elif observed == item["after_sha256"]:
                    if item["before"] is None:
                        self._safe_path(binding, item["path"]).unlink()
                    else:
                        self._atomic_write(binding, item["path"], base64.b64decode(item["before"], validate=True))
                    restored = self._read(binding, item["path"])
                    if (_bytes_digest(restored) if restored is not None else None) != item["before_sha256"]:
                        raise BrokerError("Niepowodzenie readback kompensacji")
                    status = "RESTORED"
                else:
                    status, blocked = "FOREIGN_CHANGE_NOT_OVERWRITTEN", True
                observations.append({"path": item["path"], "state": status})
            except (OSError, ValueError) as exc:
                blocked = True
                observations.append({"path": item["path"], "state": "COMPENSATION_BLOCKED", "error": str(exc)[:1000]})
        return observations, blocked

    def execute(self, plan_id, plan_digest, expected_generation):
        if not isinstance(plan_digest, str) or not _HEX.fullmatch(plan_digest):
            raise BrokerError("Wykonanie wymaga jawnego plan_digest SHA-256")
        _int(expected_generation, "expected_generation", 0, 2147483647)
        with self._provider_lock():
            with self.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                plan, row = self._plan(db, plan_id, plan_digest)
                if expected_generation != plan["expected_generation"]:
                    raise BrokerConflict("Żądanie wykonania ma inną generację niż plan")
                # One-use plan, exact retries return the original observation.
                previous = db.execute("SELECT document FROM broker_runs WHERE plan_id=? AND kind='EXECUTION'", (plan_id,)).fetchone()
                if previous:
                    return self._decode_receipt(previous[0])
                if row["status"] not in {"PROPOSED", "SIMULATED"}:
                    raise BrokerConflict("Plan nie dopuszcza wykonania")
                binding = self._check_binding(db, plan)
                journal = self._preimages(binding, plan["changes"])
                run_id, stamp = "execution-" + uuid.uuid4().hex, _now()
                receipt = {"schema": RECEIPT_SCHEMA, "run_id": run_id, "plan_id": plan_id, "plan_digest": plan_digest,
                           "kind": "EXECUTION", "qualification": "OBSERVED_LOCAL_SANDBOX_EFFECT",
                           "created_at": stamp, "binding_id": binding["id"], "generation_before": expected_generation,
                           "status": "EXECUTING", "effect": {"state": "PENDING", "files": []},
                           "readback": {"state": "PENDING", "files": []}, "phases": [], "canonical_runtime": "NOT_BOUND",
                           "journal_digest": _digest(journal)}
                db.execute("INSERT INTO broker_runs VALUES(?,?,?,'EXECUTING',?,?,?)", (run_id, plan_id, "EXECUTION", _canonical(receipt), _canonical(journal), stamp))
                db.execute("UPDATE broker_bindings SET status='EXECUTING',pending_run=? WHERE id=?", (run_id, binding["id"]))
                db.execute("UPDATE broker_plans SET status='EXECUTING',latest_run_id=? WHERE id=?", (run_id, plan_id))
                self._event(db, "EXECUTION_PREPARED", run_id, {"plan_id": plan_id, "plan_digest": plan_digest, "journal_digest": _digest(journal)})
            # Journal is committed before the first material byte. SQLite holds
            # no transaction over I/O; pending_run acts as the durable lease.
            try:
                for change in plan["changes"]:
                    before = self._read(binding, change["path"])
                    if (_bytes_digest(before) if before is not None else None) != change["before_sha256"]:
                        raise BrokerConflict("Bajty zmienione po przygotowaniu wykonania")
                    self._atomic_write(binding, change["path"], change["after_text"].encode("utf-8"))
                    receipt["effect"]["files"].append({"path": change["path"], "state": "REPLACED"})
                readback = []
                for change in plan["changes"]:
                    content = self._read(binding, change["path"])
                    observed = _bytes_digest(content) if content is not None else None
                    match = observed == change["after_sha256"]
                    readback.append({"path": change["path"], "sha256": observed, "expected_sha256": change["after_sha256"], "match": match})
                    if not match:
                        raise BrokerConflict("Readback nie potwierdził dokładnych bajtów")
                receipt.update(status="COMPLETED", generation_after=expected_generation + 1)
                receipt["effect"]["state"] = "APPLIED"
                receipt["readback"] = {"state": "VERIFIED", "files": readback}
                receipt["phases"] = [{"stage": name, "status": "COMPLETED"} for name in PHASES]
            except Exception as exc:
                observations, blocked = self._compensate(binding, journal)
                receipt.update(status="RECOVERY_REQUIRED" if blocked else "COMPENSATED", generation_after=expected_generation,
                               error={"type": type(exc).__name__, "message": str(exc)[:2000]}, compensation=observations)
                receipt["effect"]["state"] = "PARTIAL_COMPENSATION" if blocked else "COMPENSATED"
                receipt["readback"] = {"state": "RECOVERY_REQUIRED" if blocked else "PREIMAGES_RESTORED", "files": observations}
                receipt["phases"] = [{"stage": name, "status": "FAILED" if name in {"EFFECT", "COMPLETION"} else "COMPLETED"} for name in PHASES]
            receipt["finished_at"] = _now()
            receipt["receipt_digest"] = _digest(receipt)
            self._finish(receipt)
            return receipt

    def _finish(self, receipt):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT pending_run FROM broker_bindings WHERE id=?", (receipt["binding_id"],)).fetchone()
            if not row or row[0] != receipt["run_id"]:
                raise BrokerConflict("Binding utracił dzierżawę wykonania")
            ready = receipt["status"] != "RECOVERY_REQUIRED"
            db.execute("UPDATE broker_runs SET status=?,document=? WHERE id=?", (receipt["status"], _canonical(receipt), receipt["run_id"]))
            db.execute("UPDATE broker_plans SET status=? WHERE id=?", (receipt["status"], receipt["plan_id"]))
            db.execute("UPDATE broker_bindings SET generation=?,status=?,pending_run=? WHERE id=?",
                       (receipt["generation_after"], "READY" if ready else "RECOVERY_REQUIRED", None if ready else receipt["run_id"], receipt["binding_id"]))
            self._event(db, "EXECUTION_OBSERVED", receipt["run_id"], {"status": receipt["status"], "receipt_digest": receipt["receipt_digest"]})

    def recover(self):
        """Compensate interrupted journals, never replay an uncertain effect."""
        recovered = []
        with self._provider_lock():
            with self.connect() as db:
                pending = db.execute("SELECT * FROM broker_runs WHERE kind='EXECUTION' AND status='EXECUTING'").fetchall()
            for row in pending:
                receipt = json.loads(row["document"])
                binding = self.get_binding(receipt["binding_id"])
                journal = json.loads(row["journal"])
                if _digest(journal) != receipt.get("journal_digest"):
                    raise BrokerError("Uszkodzony dziennik odzyskiwania; wymagany niezależny readback")
                observations, blocked = self._compensate(binding, journal)
                receipt.update(status="RECOVERY_REQUIRED" if blocked else "COMPENSATED", generation_after=receipt["generation_before"],
                               finished_at=_now(), recovery="INTERRUPTED_EXECUTION_COMPENSATED", compensation=observations,
                               effect={"state": "PARTIAL_COMPENSATION" if blocked else "COMPENSATED", "files": []},
                               readback={"state": "RECOVERY_REQUIRED" if blocked else "PREIMAGES_RESTORED", "files": observations},
                               phases=[{"stage": p, "status": "INTERRUPTED"} for p in PHASES])
                receipt["receipt_digest"] = _digest(receipt)
                self._finish(receipt)
                recovered.append(receipt)
        return recovered

    @staticmethod
    def _decode_receipt(encoded):
        receipt = json.loads(encoded)
        saved = receipt.pop("receipt_digest", None)
        if receipt["status"] != "EXECUTING" and _digest(receipt) != saved:
            raise BrokerError("Uszkodzony digest receipt")
        if saved:
            receipt["receipt_digest"] = saved
        return receipt

    def get_run(self, run_id):
        with self.connect() as db:
            row = db.execute("SELECT document FROM broker_runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError("Nie istnieje taki przebieg brokera")
        return self._decode_receipt(row[0])

    def list_runs(self, limit=50):
        _int(limit, "limit", 1, 200)
        with self.connect() as db:
            rows = db.execute("SELECT id FROM broker_runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self.get_run(row[0]) for row in rows]

    def read_file(self, binding_id, path):
        binding = self.get_binding(binding_id)
        content = self._read(binding, path)
        return {"binding_id": binding_id, "generation": binding["generation"], "path": path,
                "exists": content is not None, "sha256": _bytes_digest(content) if content is not None else None,
                "text": content.decode("utf-8") if content is not None else None,
                "qualification": "LOCAL_FILE_OBSERVATION"}

    def verify_ledger(self):
        previous, count = None, 0
        with self.connect() as db:
            for row in db.execute("SELECT * FROM broker_ledger ORDER BY seq"):
                item = {"kind": row["kind"], "subject": row["subject"], "document": json.loads(row["document"]), "previous_hash": previous}
                if row["previous_hash"] != previous or _digest(item) != row["event_hash"]:
                    raise BrokerError("Niespójny lokalny łańcuch brokera")
                previous, count = row["event_hash"], count + 1
        return {"valid": True, "events": count, "head_hash": previous,
                "qualification": "LOCAL_UNSIGNED_HASH_CHAIN", "truncation_detection": "EXTERNAL_TRUSTED_HEAD_REQUIRED"}

    def status(self):
        return {"schema": "lion.studio-local-provider-status/v1", "provider": "studio.local-file-provider/v1",
                "state": "READY", "scope": "APPLICATION_OWNED_SANDBOX", "root": str(self.sandboxes),
                "canonical_runtime": "NOT_BOUND", "canonical_lpcl": "NOT_BOUND", "shell": False,
                "bindings": len(self.list_bindings()), "ledger": self.verify_ledger()}
