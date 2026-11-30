"""Versioned, declared foundations of the Studio's own artifact world."""
from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path

from .store import digest

MAX_DEFINITION_SOURCE_BYTES = 4 * 1024 * 1024


def definition_source(root, relative):
    """Hash bounded regular files inside the declared source root only."""
    if (type(relative) is not str or not relative or "\\" in relative or ":" in relative
            or any(part in {"", ".", ".."} for part in relative.split("/"))):
        raise ValueError("Źródło fundamentu musi być bezpieczną ścieżką względną")
    root = Path(root).resolve()
    source = root.joinpath(*relative.split("/"))
    result = {"path": relative, "sha256": None, "status": "SOURCE_NOT_FOUND",
              "byte_limit": MAX_DEFINITION_SOURCE_BYTES}
    try:
        current = root
        for part in relative.split("/"):
            current = current / part
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                return {**result, "status": "SOURCE_LINK_NOT_READ"}
        if not source.resolve().is_relative_to(root):
            return {**result, "status": "SOURCE_OUTSIDE_ROOT"}
        if not stat.S_ISREG(info.st_mode):
            return {**result, "status": "SOURCE_NOT_REGULAR_FILE"}
        if info.st_size > MAX_DEFINITION_SOURCE_BYTES:
            return {**result, "status": "SOURCE_BYTE_LIMIT"}
        # Verify the opened file is the regular file inspected above before
        # reading any bytes; do not follow a replacement between lstat and open.
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(source, flags), "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino) or not stat.S_ISREG(opened.st_mode):
                return {**result, "status": "SOURCE_CHANGED_DURING_READ"}
            if opened.st_size > MAX_DEFINITION_SOURCE_BYTES:
                return {**result, "status": "SOURCE_BYTE_LIMIT"}
            fingerprint, count = hashlib.sha256(), 0
            while True:
                block = stream.read(min(65536, MAX_DEFINITION_SOURCE_BYTES + 1 - count))
                if not block:
                    break
                count += len(block)
                if count > MAX_DEFINITION_SOURCE_BYTES:
                    return {**result, "status": "SOURCE_BYTE_LIMIT"}
                fingerprint.update(block)
            final = os.fstat(stream.fileno())
            if (opened.st_size, opened.st_mtime_ns) != (final.st_size, final.st_mtime_ns):
                return {**result, "status": "SOURCE_CHANGED_DURING_READ"}
        return {**result, "sha256": fingerprint.hexdigest(), "bytes": count, "status": "LOCAL_DEFINITION_REFERENCE"}
    except (FileNotFoundError, NotADirectoryError):
        return result
    except OSError:
        return {**result, "status": "SOURCE_UNREADABLE"}


def ensure_foundations(registry, source_root):
    root = Path(source_root).resolve()
    path = root / "configs/artifact-metaform.json"
    if not path.is_file():
        return {"status": "NO_SOURCE_DEFINITIONS", "created": 0}
    if path.stat().st_size > 256 * 1024:
        raise ValueError("Definicje fundamentu przekraczają limit")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "lion.studio-foundations/v1" or not isinstance(data.get("records"), list) or len(data["records"]) > 50:
        raise ValueError("Nieobsługiwany format fundamentu Studio")
    mapping, created = {}, 0
    app = None
    for definition in data["records"]:
        identity = definition["identity_ref"]
        try:
            artifact = registry.get(identity)["artifact"]
        except KeyError:
            source = definition_source(root, definition["path"])
            record = {key: definition[key] for key in ("identity_ref", "name", "kind", "description", "payload")}
            record.update(scope=definition.get("scope", "AS_IS"), stability="DRAFT", modality="DECLARED",
                parent_id=app, sources=[source],
                qualifications=[{"basis": "DECLARED", "status": "DECLARED", "note": "Wersjonowany fundament projektu; nie poświadczenie wykonania ani uprawnienie."}],
                metadata={"foundation": {"version": data["version"], "source_digest": digest(data), "automatic_overwrite": False}})
            artifact = registry.put(record, 0)["artifact"]
            created += 1
        mapping[identity] = artifact["id"]
        if identity == "0n:application:studio":
            app = artifact["id"]
    for edge in data.get("relations", []):
        source, target = mapping[edge["source"]], mapping[edge["target"]]
        identity = "foundation-relation:" + digest(edge)[:32]
        # Seed never edits a relation already authored, superseded or withdrawn.
        with _connection(registry) as db:
            exists = db.execute("SELECT 1 FROM artifact_registry_relations WHERE id=?", (identity,)).fetchone()
        if not exists:
            registry.link({"id": identity, "source": source, "target": target, "kind": edge["kind"],
                "name": edge["kind"], "scope": "CANDIDATE" if edge["kind"] == "proposes_evolution_of" else "AS_IS", "modality": "DECLARED",
                "qualifications": [{"basis": "DECLARED", "status": "DECLARED"}],
                "metadata": {"foundation": True, "executable": False}}, 0)
    return {"status": "READY", "created": created, "artifacts": mapping,
            "qualification": "DECLARATIONS_ON_VERSIONED_SOURCE_NOT_AUTONOMY_GRANT"}


def _connection(registry):
    from .workspace_db import connect_workspace
    return connect_workspace(registry.workspace)
