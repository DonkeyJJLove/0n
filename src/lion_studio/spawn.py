"""Prepare a bounded editable Studio candidate through the existing file broker.

This copies observed source bytes, not generated code. The live application is
never replaced or started. Binary resources and excluded trees remain explicit
coverage gaps; this is not a claim of a complete runnable distribution.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
from threading import RLock

from .studio_broker import BrokerConflict, BrokerError, DEFAULT_EXTENSIONS, RESERVED, StudioBroker

SCHEMA = "lion.studio-spawn-manifest/v1"
MANIFEST_PATH = "STUDIO_SPAWN_MANIFEST.json"
RUNTIME_EFFECT = "CODE_CHANGE_IN_OWNED_CANDIDATE_NOT_LIVE_APP"
SOURCE_TREES = ("src/lion_studio", "src/lion_polyhedral", "configs", "specs")
ROOT_FILES = ("run_studio.py", "run_core.py", "run_broker.py", "run_demo.py", "run_checks.py",
              "install_upgrade.py", "pyproject.toml", "README.md", "LICENSE.txt")
EXCLUDED_TREES = (".git", "workspace", "broker-worktrees", "docs/legacy-lion", "build", "dist",
                  "backups", ".venv", "venv", "node_modules", "__pycache__", "tests", "tokens", "secrets", "credentials")
MAX_SCAN_ENTRIES = 4096
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_SHA = re.compile(r"^[0-9a-f]{64}$")
_PREPARATION_LOCK = RLock()
_PROTECTED = frozenset({"workspace", "broker-worktrees", "legacy-lion", "legacydocs", "backup", "backups",
    "venv", "node_modules", "__pycache__", "build", "dist", "tests", "tokens", "secrets", "credentials",
    "deployment-bindings.local.json", "browser-owner-helper.local.py", "project-location.json",
    "ai_platform_architecture.json.gz", "reviewed-preclick-incident.json"})


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _integer(value, name, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("SPAWN_LIMIT: " + name + f" requires {minimum}..{maximum}")
    return value


def _configuration(arguments):
    if type(arguments) is not dict or set(arguments) - {"binding_id", "max_files", "max_bytes", "max_file_bytes"}:
        raise ValueError("SPAWN_ARGUMENTS: binding_id and finite limits only")
    identity = arguments.get("binding_id")
    if type(identity) is not str or not _ID.fullmatch(identity) or identity.upper() in RESERVED:
        raise ValueError("SPAWN_BINDING_ID")
    maximum = _integer(arguments.get("max_bytes", 4 * 1024 * 1024), "max_bytes", 4096, 4 * 1024 * 1024)
    return {"binding_id": identity,
            "max_files": _integer(arguments.get("max_files", 128), "max_files", 2, 128),
            "max_bytes": maximum,
            "max_file_bytes": _integer(arguments.get("max_file_bytes", min(1024 * 1024, maximum)),
                                       "max_file_bytes", 1, maximum)}


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _protected(name):
    lower = name.casefold()
    stem = lower.rsplit(".", 1)[0]
    return (lower.startswith(".") or lower in _PROTECTED or lower.endswith(".egg-info")
            or stem in {"token", "tokens", "secret", "secrets", "credentials"}
            or stem.endswith(("_token", "_secret", "_credentials"))
            or lower.endswith((".bak", ".backup", ".local.md", "~"))
            or (".moon" in lower and lower.endswith(".json")))


def _allowed_path(relative):
    if (type(relative) is not str or not relative or len(relative) > 512 or "\\" in relative
            or ":" in relative or "\0" in relative):
        return False
    parts = relative.split("/")
    if any(not part or part in {".", ".."} or _protected(part) or part.endswith((" ", "."))
           or part.split(".")[0].upper() in RESERVED or any(ord(c) < 32 or c in '<>"|?*' for c in part)
           for part in parts):
        return False
    return relative in ROOT_FILES or any(relative.startswith(tree + "/") for tree in SOURCE_TREES)


def _read_source(root, relative, maximum):
    """Read one bounded regular file, refusing links and detectable source drift."""
    path = root
    for part in relative.split("/"):
        path /= part
        if _linked(path.lstat()):
            raise ValueError("SPAWN_SOURCE_LINK_REFUSED: " + relative)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ValueError("SPAWN_SOURCE_NOT_REGULAR: " + relative)
    if before.st_size > maximum:
        raise ValueError("SPAWN_SOURCE_FILE_LIMIT: " + relative)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as handle:
        opened = os.fstat(handle.fileno())
        if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
            raise ValueError("SPAWN_SOURCE_CHANGED: " + relative)
        data = handle.read(maximum + 1)
    after = path.lstat()
    signature = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    if len(data) > maximum or signature(before) != signature(after):
        raise ValueError("SPAWN_SOURCE_CHANGED: " + relative)
    return data


def _inventory(root, config):
    paths, omitted, scanned = [], [], 0
    seen_paths = set()

    def visit(path):
        nonlocal scanned
        scanned += 1
        if scanned > MAX_SCAN_ENTRIES:
            raise ValueError("SPAWN_SCAN_LIMIT: whitelist exceeds 4096 entries")
        info = path.lstat()
        relative = path.relative_to(root).as_posix()
        # Refuse links even when their target extension would otherwise be omitted.
        if _linked(info):
            raise ValueError("SPAWN_SOURCE_LINK_REFUSED: " + relative)
        if _protected(path.name):
            return
        if stat.S_ISDIR(info.st_mode):
            with os.scandir(path) as entries:
                children = []
                for entry in entries:
                    if len(children) + scanned >= MAX_SCAN_ENTRIES:
                        raise ValueError("SPAWN_SCAN_LIMIT: directory exceeds bounded inventory")
                    children.append(entry)
            for child in sorted(children, key=lambda entry: entry.name):
                visit(path / child.name)
        elif stat.S_ISREG(info.st_mode):
            if not _allowed_path(relative):
                raise ValueError("SPAWN_SOURCE_PATH_REFUSED: " + relative)
            if relative.casefold() in seen_paths:
                raise ValueError("SPAWN_SOURCE_PATH_COLLISION: " + relative)
            seen_paths.add(relative.casefold())
            if path.suffix.casefold() not in DEFAULT_EXTENSIONS:
                omitted.append({"path": relative, "bytes": info.st_size, "reason": "BROKER_UTF8_EXTENSION_ONLY"})
            elif info.st_size > config["max_file_bytes"]:
                omitted.append({"path": relative, "bytes": info.st_size, "reason": "FILE_BYTE_LIMIT"})
            else:
                paths.append(relative)
        else:
            raise ValueError("SPAWN_SOURCE_NOT_REGULAR: " + relative)

    for relative in (*ROOT_FILES, *SOURCE_TREES):
        path = root / relative
        ancestor = root
        for part in relative.split("/"):
            ancestor /= part
            if ancestor.is_symlink() or ancestor.exists() and _linked(ancestor.lstat()):
                raise ValueError("SPAWN_SOURCE_LINK_REFUSED: " + relative)
        if path.exists() or path.is_symlink():
            visit(path)
    # Entrypoints and definitions precede lexical source order when limits bind.
    paths.sort(key=lambda relative: (relative not in ROOT_FILES, not relative.startswith(("configs/", "specs/")), relative))
    selected, contents, total = [], {}, 0
    for relative in paths:
        if len(selected) >= config["max_files"] - 1:
            omitted.append({"path": relative, "reason": "FILE_COUNT_LIMIT"})
            continue
        raw = _read_source(root, relative, config["max_file_bytes"])
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            omitted.append({"path": relative, "bytes": len(raw), "reason": "BROKER_UTF8_TEXT_ONLY"})
            continue
        if "\0" in text:
            omitted.append({"path": relative, "bytes": len(raw), "reason": "BROKER_NUL_REFUSED"})
            continue
        if total + len(raw) > config["max_bytes"]:
            omitted.append({"path": relative, "bytes": len(raw), "reason": "TOTAL_BYTE_LIMIT"})
            continue
        selected.append({"path": relative, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
        contents[relative] = text
        total += len(raw)
    return selected, contents, omitted, scanned


def _manifest(root, config, request_digest):
    selected, contents, omitted, scanned = _inventory(root, config)
    while selected:
        files = sorted(selected, key=lambda item: item["path"])
        coverage = {"scope": "WHITELISTED_EDITABLE_STUDIO_TEXT_FILES", "complete": not omitted,
                    "copied_file_count": len(files), "omitted_file_count": len(omitted),
                    "omitted": sorted(omitted, key=lambda item: item["path"]),
                    "source_trees": list(SOURCE_TREES), "root_files": list(ROOT_FILES),
                    "excluded_trees": list(EXCLUDED_TREES), "scanned_entries": scanned,
                    "dot_paths_excluded": True, "token_secret_credential_files_excluded": True,
                    "runnable_distribution_claimed": False}
        manifest = {"schema": SCHEMA, "binding_id": config["binding_id"], "configuration": config,
                    "request_digest": request_digest, "source_root": str(root),
                    "source_basis": "ACTUAL_BOUNDED_FILESYSTEM_READ_SET_NOT_ATOMIC_TREE",
                    "published_manifest_used": False, "source_digest": _digest(files),
                    "files": files, "coverage": coverage, "runtime_effect": RUNTIME_EFFECT,
                    "authority_effect": "NONE", "source_execution": "NONE", "activation": "NOT_REQUESTED"}
        manifest["manifest_digest"] = _digest(manifest)
        encoded = _json(manifest) + "\n"
        if sum(item["bytes"] for item in selected) + len(encoded.encode("utf-8")) <= config["max_bytes"]:
            return manifest, {**contents, MANIFEST_PATH: encoded}
        removed = selected.pop()
        contents.pop(removed["path"])
        omitted.append({"path": removed["path"], "bytes": removed["bytes"], "reason": "MANIFEST_RESERVED_BYTE_BUDGET"})
    raise ValueError("SPAWN_MANIFEST_BUDGET: no source file and its explicit manifest fit the limits")


def _validate_manifest(manifest, config, root, request_digest):
    if type(manifest) is not dict or manifest.get("schema") != SCHEMA:
        raise ValueError("SPAWN_MANIFEST_INVALID")
    unsigned = {key: value for key, value in manifest.items() if key != "manifest_digest"}
    if _digest(unsigned) != manifest.get("manifest_digest"):
        raise ValueError("SPAWN_MANIFEST_DIGEST")
    if (manifest.get("configuration") != config or manifest.get("request_digest") != request_digest
            or manifest.get("source_root") != str(root) or manifest.get("binding_id") != config["binding_id"]):
        raise BrokerConflict("SPAWN_BINDING_REQUEST_MISMATCH: use a new binding_id for a different snapshot request")
    files = manifest.get("files")
    if type(files) is not list or not 1 <= len(files) < config["max_files"]:
        raise ValueError("SPAWN_MANIFEST_FILES")
    seen = set()
    for item in files:
        if (type(item) is not dict or set(item) != {"path", "bytes", "sha256"}
                or not _allowed_path(item["path"]) or item["path"].casefold() in seen
                or Path(item["path"]).suffix.casefold() not in DEFAULT_EXTENSIONS
                or type(item["sha256"]) is not str or not _SHA.fullmatch(item["sha256"])):
            raise ValueError("SPAWN_MANIFEST_FILE_INVALID")
        _integer(item["bytes"], "manifest file bytes", 0, config["max_file_bytes"])
        seen.add(item["path"].casefold())
    if _digest(files) != manifest.get("source_digest"):
        raise ValueError("SPAWN_SOURCE_DIGEST")
    coverage = manifest.get("coverage")
    if type(coverage) is not dict or coverage.get("copied_file_count") != len(files):
        raise ValueError("SPAWN_MANIFEST_COVERAGE")
    if (manifest.get("runtime_effect") != RUNTIME_EFFECT or manifest.get("authority_effect") != "NONE"
            or manifest.get("source_execution") != "NONE" or manifest.get("activation") != "NOT_REQUESTED"):
        raise ValueError("SPAWN_MANIFEST_EFFECT_SCOPE")
    return manifest


def _prepared(owner, binding, manifest, *, replay, receipt=None):
    if binding["generation"] != 1 or binding["status"] != "READY":
        raise BrokerConflict("SPAWN_CANDIDATE_ALREADY_EDITED_OR_NOT_READY: preparation never overwrites candidate edits")
    observations = []
    for item in manifest["files"]:
        read = owner.read_file(binding["id"], item["path"])
        if not read["exists"] or read["sha256"] != item["sha256"]:
            raise BrokerConflict("SPAWN_CANDIDATE_READBACK_MISMATCH: " + item["path"])
        observations.append({"path": item["path"], "sha256": read["sha256"], "match": True})
    result = {"status": "PREPARED", "binding_id": binding["id"], "generation": binding["generation"],
              "path": binding["root"], "file_count": len(manifest["files"]),
              "materialized_file_count": len(manifest["files"]) + 1, "manifest_path": MANIFEST_PATH,
              "manifest": manifest, "source_digest": manifest["source_digest"],
              "source_pin": {"digest": manifest["source_digest"], "basis": manifest["source_basis"],
                             "currentness": "PINNED_INITIAL_READ_NOT_REFRESHED_ON_RETRY"},
              "coverage": manifest["coverage"], "runtime_effect": RUNTIME_EFFECT,
              "authority_effect": "NONE", "source_files_written": False, "activation": "NOT_REQUESTED",
              "code_generated": False, "idempotent_replay": replay,
              "readback": {"state": "VERIFIED", "files": observations}}
    if receipt is not None:
        result["execution_receipt"] = receipt
    return result


def _spawn_plan(owner, binding_id, request_digest, manifest_text=None):
    """Locate exact journal IDs without depending on the global recent-list window.

    This is a read-only lookup in the existing broker connection. Public getters
    still validate the immutable plan and receipt. All mutations use the existing
    binding/propose/execute methods; no parallel effect journal is introduced.
    """
    with owner.connect() as db:
        ids = [row[0] for row in db.execute(
            "SELECT id FROM broker_plans WHERE json_extract(document,'$.binding_id')=? "
            "AND json_extract(document,'$.project_ref.spawn_request_digest')=? "
            "ORDER BY created_at DESC,id DESC LIMIT 16", (binding_id, request_digest))]
    for plan_id in ids:
        plan = owner.get_plan(plan_id)
        reference = plan.get("project_ref")
        if not isinstance(reference, dict) or reference.get("spawn_request_digest") != request_digest:
            continue
        if manifest_text is not None and not any(change["path"] == MANIFEST_PATH and
                change["after_text"] == manifest_text for change in plan["changes"]):
            continue
        return plan
    return None


def _prepare_candidate(arguments, *, source_root=None, broker=None, _attempt=0):
    """Snapshot finite editable sources into an owned binding, never the live app.

    ``binding_id`` is the idempotency key. Exact retries verify the original
    pinned candidate; they do not refresh live source or overwrite later edits.
    The optional root and StudioBroker are trusted host integrations, not JSON
    arguments. No inspected source is imported, run, or treated as authority.
    """
    config = _configuration(arguments)
    root = Path(source_root) if source_root is not None else Path(__file__).parents[2]
    root = root.absolute()
    if not root.is_dir() or _linked(root.lstat()):
        raise ValueError("SPAWN_SOURCE_ROOT: regular editable Studio root required")
    root = root.resolve()
    if not (root / "src/lion_studio").is_dir() or not (root / "run_studio.py").is_file():
        raise ValueError("SPAWN_SOURCE_ROOT: src/lion_studio and run_studio.py required")
    owner = StudioBroker(root / "workspace") if broker is None else broker
    if not isinstance(owner, StudioBroker):
        raise TypeError("SPAWN_BROKER: an existing StudioBroker is required")
    workspace = Path(owner.workspace).resolve()
    if any(workspace == root / tree or (root / tree) in workspace.parents for tree in SOURCE_TREES):
        raise ValueError("SPAWN_WORKSPACE_INSIDE_SOURCE_REFUSED")
    request_digest = _digest({"configuration": config, "source_root": str(root)})
    name = "Studio source candidate " + request_digest
    try:
        binding = owner.get_binding(config["binding_id"])
    except KeyError:
        binding = None
    if binding is not None:
        if (binding["name"] != name or binding["policy"]["max_files"] != config["max_files"]
                or binding["policy"]["max_bytes"] != config["max_bytes"]):
            raise BrokerConflict("SPAWN_BINDING_ALREADY_EXISTS: the binding belongs to another request")
        saved = owner.read_file(binding["id"], MANIFEST_PATH)
        if saved["exists"]:
            manifest = _validate_manifest(json.loads(saved["text"]), config, root, request_digest)
            original = _spawn_plan(owner, binding["id"], request_digest, saved["text"])
            if original is None:
                raise BrokerConflict("SPAWN_PINNED_PLAN_NOT_FOUND: manifest must match the immutable preparation plan")
            if original["status"] != "COMPLETED" or not original["latest_run_id"]:
                raise BrokerConflict("SPAWN_PINNED_PLAN_NOT_COMPLETED")
            observation = owner.get_run(original["latest_run_id"])
            if (observation.get("kind") != "EXECUTION" or observation.get("status") != "COMPLETED"
                    or observation.get("readback", {}).get("state") != "VERIFIED"):
                raise BrokerConflict("SPAWN_PINNED_PLAN_READBACK_UNVERIFIED")
            return _prepared(owner, binding, manifest, replay=True, receipt=observation)
        if binding["generation"] != 0 or binding["status"] != "READY":
            raise BrokerConflict("SPAWN_PREPARATION_NOT_READY")

    # Resume an immutable proposal if the caller stopped before execution.
    plan = None
    if binding is not None:
        plan = _spawn_plan(owner, binding["id"], request_digest)
    if plan is None:
        manifest, contents = _manifest(root, config, request_digest)
        if binding is None:
            try:
                binding = owner.create_binding({"binding_id": config["binding_id"], "name": name,
                    "max_files": config["max_files"], "max_bytes": config["max_bytes"],
                    "allowed_extensions": list(DEFAULT_EXTENSIONS)})
            except BrokerConflict:
                # Concurrent preparations share the binding key, never overwrite.
                if _attempt >= 2:
                    raise BrokerConflict("SPAWN_CONCURRENT_PREPARATION: retry the same binding after the active request") from None
                return _prepare_candidate(arguments, source_root=root, broker=owner, _attempt=_attempt + 1)
        plan = owner.propose({"binding_id": binding["id"], "expected_generation": 0,
            "intent": "Prepare bounded editable Studio source candidate; do not activate or replace the live application.",
            "project_ref": {"spawn_request_digest": request_digest, "source_digest": manifest["source_digest"]},
            "changes": [{"path": path, "before_sha256": None, "after_text": text}
                        for path, text in sorted(contents.items())]})
    else:
        change = next((item for item in plan["changes"] if item["path"] == MANIFEST_PATH), None)
        if change is None:
            raise ValueError("SPAWN_PLAN_MANIFEST_MISSING")
        manifest = _validate_manifest(json.loads(change["after_text"]), config, root, request_digest)
    expected = {item["path"]: item for item in manifest["files"]}
    changes = plan["changes"]
    if (plan.get("binding_id") != binding["id"] or plan.get("expected_generation") != 0
            or len(changes) != len(expected) + 1
            or {item["path"] for item in changes} != set(expected) | {MANIFEST_PATH}):
        raise ValueError("SPAWN_PLAN_FILE_SET_MISMATCH")
    for change in changes:
        if change["before_sha256"] is not None:
            raise ValueError("SPAWN_PLAN_PREIMAGE_MUST_BE_ABSENT")
        raw = change["after_text"].encode("utf-8")
        if change["path"] == MANIFEST_PATH:
            if change["after_text"] != _json(manifest) + "\n":
                raise ValueError("SPAWN_PLAN_MANIFEST_MISMATCH")
        else:
            item = expected[change["path"]]
            if len(raw) != item["bytes"] or hashlib.sha256(raw).hexdigest() != item["sha256"]:
                raise ValueError("SPAWN_PLAN_SOURCE_PIN_MISMATCH")
    try:
        receipt = owner.execute(plan["plan_id"], plan["plan_digest"], 0)
    except BrokerConflict:
        # An exact concurrent request may already have completed the same bytes.
        if _attempt >= 2:
            raise BrokerConflict("SPAWN_PREPARATION_CONFLICT: inspect the existing binding and plan") from None
        return _prepare_candidate(arguments, source_root=root, broker=owner, _attempt=_attempt + 1)
    if receipt["status"] != "COMPLETED" or receipt.get("readback", {}).get("state") != "VERIFIED":
        return {"status": receipt["status"], "binding_id": binding["id"], "path": binding["root"],
                "runtime_effect": RUNTIME_EFFECT, "activation": "NOT_REQUESTED", "execution_receipt": receipt}
    binding = owner.get_binding(binding["id"])
    # Verify the materialized manifest as well as every copied file through the
    # broker's public readback API; never trust a published user MANIFEST.json.
    saved = owner.read_file(binding["id"], MANIFEST_PATH)
    if not saved["exists"] or saved["text"] != _json(manifest) + "\n":
        raise BrokerConflict("SPAWN_MANIFEST_READBACK_MISMATCH")
    return _prepared(owner, binding, manifest, replay=False, receipt=receipt)


def prepare_candidate(arguments, *, source_root=None, broker=None):
    """Prepare or verify the same pinned candidate identified by ``binding_id``.

    Only binding_id/max_files/max_bytes/max_file_bytes are accepted from JSON.
    The optional root and broker are host integration points. Preparations are
    serialized in this process; the existing broker generation/lease protects
    effects across processes. A concurrent conflict never authorizes overwrite.
    """
    with _PREPARATION_LOCK:
        return _prepare_candidate(arguments, source_root=source_root, broker=broker)
