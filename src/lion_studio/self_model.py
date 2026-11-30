"""Source-bound UI definitions and client-reported instances in the common registry.

The JSON catalog is the single component construction declaration. Selectors only
locate an instance; they never determine identity. Registry records are derived
from that declaration, not a second editable application model. Instance liveness
is a bounded, expiring observation cache; it does not attest code execution.
"""
from __future__ import annotations

from copy import deepcopy
import ast
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import threading
import time

from .artifact_core.safety import canonical as safe_json
from .model import normalize_workspace, validate_workspace
from .store import ConflictError, Store, digest, now
from .source_workspace import (PROTECTED as SOURCE_PROTECTED, EXTENSIONS as SOURCE_EXTENSIONS,
                               SourceWorkspace, SourceError, _secret, _relative_parts, _linked)
from .repositories import _protected

SCHEMA = "lion.self-subject/v1"
CATALOG_SCHEMA = "lion.ui-component-catalog/v1"
PROJECT_ID = "self-model:0n-ui"
MAX_SOURCE_BYTES = 1024 * 1024
MAX_SNIPPET_CHARS = 6000
MAX_SOURCE_FILES = 32
INSTANCE_TTL = 45
MAX_INSTANCES = 1000
_ID = re.compile(r"^[A-Za-z0-9_.:@/+-]{1,240}$")
_PROTECTED = frozenset({"workspace", "results", "upload", "uploads", "node_modules", "__pycache__", "browser-profile", "profile", "profiles", "cookies", "credentials", "secrets"})


def _copy(value):
    return json.loads(safe_json(value, max_bytes=4 * 1024 * 1024, max_nodes=100000, max_depth=48))


def _text(value, field, limit=240):
    if type(value) is not str or not value.strip() or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError("SELF_MODEL_TEXT: " + field)
    return value


def _identity(kind, value):
    return kind + ":" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]


def definition_id(component_id):
    return _identity("ui-definition", component_id)


def _source_path(value, *, directory=False):
    if directory and value == "":
        return value
    _text(value, "source.path", 1000)
    _relative_parts(value)
    parts = PurePosixPath(value)
    if (parts.is_absolute() or parts.as_posix() != value or "\\" in value or
            any(x in {"", ".", ".."} or ":" in x or x.startswith(".") or x.casefold() in _PROTECTED | SOURCE_PROTECTED or _secret(x) for x in parts.parts) or _protected(value)):
        raise ValueError("SELF_MODEL_SOURCE_BOUNDARY")
    if not directory and parts.suffix.casefold() not in SOURCE_EXTENSIONS and parts.name not in {"LICENSE", "Dockerfile", "Makefile"}:
        raise ValueError("SELF_MODEL_SOURCE_EXTENSION")
    return value


class _SourceReadBoundary(SourceWorkspace):
    """Reuse the source owner's fixed-root privacy and anchored read checks.

    Deliberately initialize no journal, recovery, lock file or effect provider.
    Only inherited _path/_reason/_file helpers are used by this read adapter.
    """
    def __init__(self, workspace, root):
        root = Path(root).absolute()
        if not root.is_dir() or _linked(root):
            raise SourceError("SOURCE_ROOT_NOT_A_REAL_DIRECTORY")
        self.root = root.resolve()
        self.workspace = Path(workspace).resolve()
        info = self.root.stat()
        self._root_identity = (info.st_dev, info.st_ino)


def _redact(text):
    # Redact literal credentials, including multiline private-key material. The
    # sent source remains data and its digest always identifies original bytes.
    text = re.sub(r"-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?-----END [^-]*PRIVATE KEY-----", "[REDACTED_PRIVATE_KEY]", text)
    text = re.sub(r"(?i)\b(?:sk-(?:proj-)?|gh[pousr]_)[A-Za-z0-9_-]{12,}", "[REDACTED_CREDENTIAL]", text)
    text = re.sub(r"(?i)([\"']?(?:password|passwd|api[_-]?key|(?:access|refresh|id)[_-]?token|client[_-]?secret|secret|authorization|cookie)[\"']?\s*[:=]\s*)([\"'])(?:(?!\2)[^\n])*?\2", r"\1\2[REDACTED]\2", text)
    text = re.sub(r"(?im)^(\s*(?:password|passwd|api[_-]?key|(?:access|refresh|id)[_-]?token|client[_-]?secret|secret|authorization|cookie)\s*[:=]\s*)(?![\"'])([^\n#]+)", r"\1[REDACTED]", text)
    return text


def load_component_catalog(path=None):
    """Validate the one shared declaration before any DOM/registry consumer."""
    path = Path(path) if path is not None else Path(__file__).with_name("data") / "ui_components.json"
    raw = path.read_bytes()
    if len(raw) > 512 * 1024:
        raise ValueError("UI_CATALOG_BYTE_LIMIT")
    catalog = _copy(json.loads(raw.decode("utf-8-sig")))
    if catalog.get("schema") != CATALOG_SCHEMA or not isinstance(catalog.get("items"), list) or not 1 <= len(catalog["items"]) <= 250:
        raise ValueError("UI_CATALOG_SCHEMA")
    known = set()
    for item in catalog["items"]:
        cid = _text(item.get("component_id"), "component_id")
        if not cid.startswith("ui:") or not _ID.fullmatch(cid) or cid in known:
            raise ValueError("UI_CATALOG_IDENTITY")
        known.add(cid)
        if type(item.get("definition_revision")) is not int or item["definition_revision"] < 1:
            raise ValueError("UI_CATALOG_REVISION")
        for key in ("name", "role", "boundary"):
            _text(item.get(key), key, 4000)
        selectors = item.get("selectors")
        if type(selectors) is not list or not 1 <= len(selectors) <= 8:
            raise ValueError("UI_CATALOG_LOCATORS")
        for selector in selectors:
            _text(selector, "selector", 1000)
        sources = item.get("source_refs")
        if type(sources) is not list or not 1 <= len(sources) <= 16:
            raise ValueError("UI_CATALOG_SOURCE_REFS")
        for source in sources:
            _source_path(source.get("path"))
            if source.get("role") not in {"implementation", "producer", "consumer", "configuration"}:
                raise ValueError("UI_CATALOG_SOURCE_ROLE")
            if source.get("anchor") is not None:
                _text(source["anchor"], "source.anchor", 500)
        if type(item.get("navigation")) is not dict:
            raise ValueError("UI_CATALOG_NAVIGATION")
    by_id = {item["component_id"]: item for item in catalog["items"]}
    for item in catalog["items"]:
        parent, seen = item.get("parent_component_id"), {item["component_id"]}
        while parent is not None:
            if parent not in by_id or parent in seen:
                raise ValueError("UI_CATALOG_CONTAINMENT")
            seen.add(parent)
            parent = by_id[parent].get("parent_component_id")
    return catalog


class SelfModel:
    def __init__(self, workspace, source_root, registry, *, catalog_path=None, clock=None, store=None):
        self.workspace, self.source_root = Path(workspace).resolve(), Path(source_root).absolute()
        self.registry = registry
        self.store = store or Store(self.workspace)
        self._catalog_path = Path(catalog_path) if catalog_path else Path(__file__).with_name("data") / "ui_components.json"
        self._clock = clock or time.monotonic
        self._instances = {}
        self._source_boundary = _SourceReadBoundary(self.workspace, self.source_root)
        self.source_root = self._source_boundary.root
        self._lock = threading.RLock()
        self._load()

    def _load(self):
        self._catalog = load_component_catalog(self._catalog_path)
        self._components = {item["component_id"]: item for item in self._catalog["items"]}
        self._catalog_digest = digest(self._catalog)

    def catalog(self):
        with self._lock:
            # A catalog edit changes definitions; no stale startup-only snapshot.
            self._load()
            result = deepcopy(self._catalog)
            for item in result["items"]:
                item.update(artifact_ref={"kind": "UI_COMPONENT", "id": item["component_id"]},
                            definition_id=definition_id(item["component_id"]), definition_digest=digest(item))
            result.update(catalog_digest=self._catalog_digest,
                          coverage={"definitions": len(result["items"]), "runtime_observed": False,
                                    "status": "DECLARATIVE_INVENTORY", "instance_ttl_seconds": INSTANCE_TTL,
                                    "boundary_rule": self._catalog["component_boundary_rule"]}, runtime_effect="NONE")
            return result

    def _source(self, path, role="implementation", anchor=None):
        """Read only declared/source-referenced bytes inside this app's sources."""
        path = _source_path(path)
        result = {"path": path, "role": role, "status": "UNKNOWN", "execution": "UNKNOWN"}
        current = self.source_root
        try:
            # Same source owner: case aliases, workspace boundaries, protected
            # paths, links and hardlinks retain its existing rejection policy.
            self._source_boundary._path(path)
            reason = self._source_boundary._reason(path, True)
            if reason:
                return {**result, "status": reason}
            for part in PurePosixPath(path).parts:
                current /= part
                info = current.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                    return {**result, "status": "LINK_NOT_READ"}
            before = current.lstat()
            if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_SOURCE_BYTES:
                return {**result, "status": "SOURCE_BYTE_LIMIT_OR_SPECIAL_FILE"}
            payload = self._source_boundary._file(path, MAX_SOURCE_BYTES)
            after = current.lstat()
            if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) or len(payload) != before.st_size:
                return {**result, "status": "SOURCE_CHANGED_DURING_READ"}
            sha = hashlib.sha256(payload).hexdigest()
            result.update(status="SOURCE_SNAPSHOT", sha256=sha, bytes=len(payload), content_basis="LOCAL_SOURCE_BYTES_NOT_RUNTIME_PROOF")
            try:
                text = payload.decode("utf-8-sig")
                redacted = _redact(text)
                start = 0
                anchor_found = False
                if anchor:
                    match = re.search(re.escape(anchor), redacted)
                    if match:
                        anchor_found = True
                        start = max(0, redacted.rfind("\n", 0, max(0, match.start() - 150)) + 1)
                snippet = redacted[start:start + MAX_SNIPPET_CHARS]
                line_start = redacted[:start].count("\n") + 1
                result.update(snippet=snippet, snippet_digest=hashlib.sha256(snippet.encode("utf-8")).hexdigest(),
                              snippet_line_start=line_start, snippet_line_end=line_start + snippet.count("\n"),
                              snippet_truncated=start > 0 or start + len(snippet) < len(redacted),
                              excerpt_anchor=anchor, excerpt_anchor_found=anchor_found,
                              excerpt_qualification="BOUNDED_SOURCE_EXCERPT_NOT_FULL_IMPLEMENTATION",
                              redaction="CREDENTIAL_LITERAL_FILTER_APPLIED")
            except UnicodeError:
                result["content_status"] = "NON_UTF8_METADATA_ONLY"
        except FileNotFoundError:
            result["status"] = "SOURCE_MISSING"
        except OSError:
            result["status"] = "SOURCE_UNAVAILABLE"
        except SourceError as error:
            result["status"] = "LINK_NOT_READ" if "LINK_OR_REPARSE" in str(error) else "SOURCE_OWNER_REJECTED: " + str(error)[:160]
        return result

    def _directory_snapshot(self, relative):
        relative = _source_path(relative, directory=True)
        folder = self._source_boundary._path(relative, allow_root=True)
        if not folder.is_dir():
            raise ValueError("SELF_MODEL_SOURCE_DIRECTORY_REQUIRED")
        entries, omissions, sources, pending = [], [], [], [(relative, 0)]
        total_bytes, visited, truncated = 0, 0, False
        while pending:
            at, depth = pending.pop(0)
            current = self._source_boundary._path(at, allow_root=True)
            if depth > 8:
                omissions.append({"path": at, "reason": "DIRECTORY_DEPTH_LIMIT"})
                truncated = True
                continue
            children = []
            with os.scandir(current) as stream:
                for child in stream:
                    if len(children) >= 256:
                        truncated = True
                        omissions.append({"path": at, "reason": "DIRECTORY_ENTRY_LIMIT"})
                        break
                    children.append(child.name)
            for name in sorted(children, key=lambda item: (item.casefold(), item)):
                visited += 1
                path = (at + "/" if at else "") + name
                if visited > 256 or len(sources) >= 64:
                    truncated = True
                    omissions.append({"path": at, "reason": "DIRECTORY_SNAPSHOT_BUDGET"})
                    pending.clear()
                    break
                try:
                    _source_path(path, directory=True)
                    target = self._source_boundary._path(path)
                    info = target.lstat()
                    if stat.S_ISDIR(info.st_mode):
                        entries.append({"path": path, "kind": "directory"})
                        pending.append((path, depth + 1))
                        continue
                    if not stat.S_ISREG(info.st_mode):
                        raise ValueError("SPECIAL_FILE_NOT_READ")
                    if info.st_size + total_bytes > 2 * MAX_SOURCE_BYTES:
                        truncated = True
                        omissions.append({"path": path, "reason": "DIRECTORY_SOURCE_BYTE_BUDGET"})
                        continue
                    source = self._source(path)
                    if source["status"] != "SOURCE_SNAPSHOT":
                        omissions.append({"path": path, "reason": source["status"]})
                        continue
                    total_bytes += source["bytes"]
                    entries.append({"path": path, "kind": "file", "bytes": source["bytes"], "sha256": source["sha256"]})
                    sources.append(source)
                except (ValueError, SourceError, OSError):
                    omissions.append({"path": path, "reason": "SOURCE_OWNER_PRIVACY_OR_LINK_BOUNDARY"})
        manifest = {"path": relative, "entries": sorted(entries, key=lambda item: item["path"]),
                    "omissions": omissions, "coverage": {"status": "PARTIAL" if omissions or truncated else "COMPLETE_BOUNDED_SNAPSHOT",
                    "files_read": len(sources), "entries_visited": visited, "source_bytes": total_bytes,
                    "max_files": 64, "max_entries": 256, "max_source_bytes": 2 * MAX_SOURCE_BYTES,
                    "max_depth": 8, "truncated": truncated, "atomic_snapshot": False}}
        manifest_bytes = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return {**manifest, "manifest_digest": hashlib.sha256(manifest_bytes).hexdigest(), "sources": sources}

    def _source_consumers(self, relative, source_paths):
        """Bounded static candidates, never a runtime call graph or owner claim."""
        declared, candidates = {}, []
        selected = set(source_paths)
        for item in self._components.values():
            if any(source["path"] in selected for source in item["source_refs"]):
                for source in item["source_refs"]:
                    if source["path"] not in selected:
                        declared[source["path"]] = {"path": source["path"], "role": source["role"],
                            "basis": "DECLARED_COMPONENT_DEPENDENCY", "component_id": item["component_id"]}
        needles = {relative, PurePosixPath(relative).name, *source_paths, *(PurePosixPath(path).name for path in source_paths)} - {"", "."}
        files = sorted((self.source_root / "src/lion_studio").glob("*.py"))[:128]
        scanned, byte_count, truncated = 0, 0, False
        for file in files:
            path = file.relative_to(self.source_root).as_posix()
            if path in selected:
                continue
            try:
                data = self._source_boundary._file(path, MAX_SOURCE_BYTES)
                if byte_count + len(data) > 3 * MAX_SOURCE_BYTES:
                    truncated = True
                    break
                byte_count += len(data)
                scanned += 1
                syntax = ast.parse(data.decode("utf-8-sig"), filename=path)
                matches = []
                for item in ast.walk(syntax):
                    if isinstance(item, ast.Constant) and isinstance(item.value, str) and item.value in needles:
                        matches.append({"line": item.lineno, "reference": item.value, "basis": "STATIC_LITERAL_REFERENCE_CANDIDATE"})
                    elif isinstance(item, ast.ImportFrom):
                        leaf = PurePosixPath(relative).stem
                        if item.module and item.module.split(".")[-1] == leaf:
                            matches.append({"line": item.lineno, "reference": item.module, "basis": "STATIC_IMPORT_CANDIDATE"})
                if matches:
                    declared.setdefault(path, {"path": path, "role": "consumer", "basis": "STATIC_SOURCE_REFERENCE_CANDIDATE"})
                    candidates.append({"path": path, "references": matches[:16]})
            except (OSError, SourceError, UnicodeError, SyntaxError, ValueError, RecursionError):
                continue
        dependencies = []
        for entry in list(declared.values())[:24]:
            try:
                source = self._source(entry["path"], entry["role"])
            except ValueError:
                continue
            dependencies.append({**source, "relation_basis": entry["basis"], "component_id": entry.get("component_id")})
        return dependencies, {"qualification": "DECLARATIONS_AND_STATIC_CANDIDATES_NOT_RUNTIME_CAUSALITY",
                              "static_candidates": candidates[:24], "scanned_python_files": scanned,
                              "scan_byte_budget": 3 * MAX_SOURCE_BYTES, "dependency_limit": 24,
                              "truncated": truncated or len(declared) > 24,
                              "dynamic_dispatch_and_external_sources": "UNRESOLVED"}

    def _source_subject(self, ref, context, register=True):
        relative = "" if ref["kind"] == "SOURCE_DIRECTORY" and ref["id"] == "." else ref["id"]
        directory = ref["kind"] == "SOURCE_DIRECTORY"
        _source_path(relative, directory=directory)
        if directory:
            snapshot = self._directory_snapshot(relative)
            manifest = {key: value for key, value in snapshot.items() if key != "sources"}
            snippet = json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2)[:MAX_SNIPPET_CHARS]
            target_source = {"path": relative or ".", "role": "implementation", "sha256": snapshot["manifest_digest"],
                             "status": "DIRECTORY_MANIFEST_SNAPSHOT", "digest_kind": "BOUNDED_MANIFEST_SHA256", "content_basis": "BOUNDED_DIRECTORY_MANIFEST_NOT_FILE_BYTES",
                             "snippet": snippet, "snippet_line_start": 1, "snippet_line_end": snippet.count("\n") + 1,
                             "snippet_truncated": len(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2)) > len(snippet)}
            direct_sources = snapshot["sources"]
            record_id = _identity("ui-source-directory", relative)
            raw = {"id": record_id, "identity_ref": "self-source-directory:" + relative, "name": PurePosixPath(relative).name or "Katalog źródłowy Studio",
                   "kind": "source_directory", "scope": "AS_IS", "stability": "UNKNOWN", "modality": "OBSERVED",
                   "description": "Bounded fixed-root directory manifest; source bytes and static consumers are distinct from execution.",
                   "sources": [{key: value for key, value in self._pin(target_source).items() if key != "role"}],
                   "metadata": {"self_model": {"owner": "UI_COMPONENT_CATALOG", "materialization": "BOUNDED_DIRECTORY_SNAPSHOT", "execution": "UNKNOWN"}},
                   "payload": {"path": relative, "manifest": manifest}}
            record = self._upsert(raw) if register else self.registry.get(record_id)["artifact"]
            coverage = {"scope": "FIXED_ROOT_BOUNDED_DIRECTORY", **snapshot["coverage"]}
        else:
            target_source = self._source(relative)
            if target_source["status"] != "SOURCE_SNAPSHOT":
                raise ValueError("SELF_MODEL_SOURCE_NOT_READABLE: " + target_source["status"])
            direct_sources = [target_source]
            record_id = _identity("ui-source", relative)
            record = self._ensure_source_record(target_source) if register else (
                self.registry.resolve_source_file(str(self.source_root), relative) or self.registry.get(record_id)["artifact"])
            record_id = record["id"]
            coverage = {"scope": "FIXED_ROOT_SOURCE_FILE", "status": "SOURCE_SNAPSHOT", "atomic_snapshot": False,
                        "source_files": 1, "max_source_bytes": MAX_SOURCE_BYTES, "excerpt_complete": not target_source.get("snippet_truncated", True)}
        if ref.get("sha256") is not None and ref["sha256"] != target_source["sha256"]:
            raise ConflictError("SELF_MODEL_SOURCE_STALE_PIN")
        if "revision" in ref and ref["revision"] != record["revision"]:
            raise ConflictError("SELF_MODEL_SOURCE_STALE_REVISION")
        dependencies, dependency_coverage = self._source_consumers(relative, [source["path"] for source in direct_sources])
        if register:
            if directory:
                for source in direct_sources:
                    member = self._ensure_source_record(source)
                    self._link(record, member, "CONTAINS_SOURCE_SNAPSHOT")
            for source in dependencies:
                dependency = self._ensure_source_record(source)
                self._link(dependency, record, "STATIC_SOURCE_CONTEXT_CANDIDATE" if source["relation_basis"].startswith("STATIC") else "DECLARED_SOURCE_CONTEXT")
        relations = [{"id": _identity("source-context", record_id + "|" + source["path"]), "kind": "related_to", "source": source["path"], "target": record_id,
                      "metadata": {"role": "SOURCE_CONTEXT_DEPENDENCY", "qualification": source["relation_basis"], "executable": False}}
                     for source in dependencies]
        sources = [target_source, *(direct_sources[:7] if directory else []), *dependencies]
        core = {**self._core_record(record), "kind": ref["kind"], "materialization": "BOUNDED_DIRECTORY_SNAPSHOT" if directory else "SOURCE_BYTES",
                "evidence": "SOURCE_SNAPSHOT", "currentness": coverage["status"], "execution": "UNKNOWN", "visibility": "NOT_APPLICABLE",
                "function": "Directory data/source boundary with separately pinned static consumers." if directory else "Fixed-root source implementation; statements describe bytes, not running code."}
        return {"ref": {"kind": ref["kind"], "id": relative or ".", "revision": record["revision"], "digest": target_source["sha256"]},
                "identity_ref": record["identity_ref"], "artifact": record, "core": core, "definition": None, "instances": [],
                "sources": sources, "dependencies": [{**self._pin(source), "relation_basis": source["relation_basis"]} for source in dependencies],
                "relations": relations, "target_ref": {"project_id": "self-model:fixed-root-sources", "project_revision": record["revision"], "artifact_id": record["id"]},
                "coverage": {**coverage, "dependency_discovery": dependency_coverage, "runtime_attested": False}}

    @staticmethod
    def _pin(source):
        return {key: source[key] for key in ("path", "role", "status", "sha256", "bytes", "content_basis") if key in source}

    def _upsert(self, record, *, source_file=False):
        try:
            existing = self.registry.get(record["id"])["artifact"]
        except KeyError:
            existing = None
        if existing and existing.get("metadata", {}).get("self_model", {}).get("owner") != "UI_COMPONENT_CATALOG":
            raise ConflictError("SELF_MODEL_REGISTRY_OWNERSHIP_CONFLICT")
        def generated_view(value):
            result = {key: deepcopy(item) for key, item in value.items() if key not in {"revision", "digest", "projections", "authority"}}
            result.get("metadata", {}).get("self_model", {}).pop("generated_record_digest", None)
            return result
        if existing:
            expected = existing.get("metadata", {}).get("self_model", {}).get("generated_record_digest")
            if expected and expected != digest(generated_view(existing)):
                raise ConflictError("SELF_MODEL_AUTHORED_OVERRIDE_PRESERVED")
        normalized = self.registry._normalize(record, existing)
        normalized["metadata"]["self_model"]["generated_record_digest"] = digest(generated_view(normalized))
        # Public registry put enforces CAS and keeps the complete version history.
        return self.registry.put(normalized, existing["revision"] if existing else 0,
                                 **({"resolve_source": True} if source_file else {}))["artifact"]

    def _link(self, source, target, role):
        rid = _identity("ui-map", source["id"] + "|" + role + "|" + target["id"])
        try:
            previous = self.registry.get_relation(rid)["relation"]
        except KeyError:
            previous = None
        return self.registry.link({"id": rid, "source": source["id"], "target": target["id"],
                                   "kind": "related_to", "name": role, "scope": "AS_IS", "modality": "DECLARED",
                                   "metadata": {"role": role, "self_model": True, "executable": False},
                                   "qualifications": [{"basis": "SOURCE_SNAPSHOT", "status": "DECLARED"}]},
                                  previous["revision"] if previous else 0)["relation"]

    def _ensure_definition(self, cid, seen=None):
        seen = set() if seen is None else seen
        if cid in seen:
            raise ValueError("UI_CATALOG_CONTAINMENT")
        seen.add(cid)
        item = self._components[cid]
        parent = self._ensure_definition(item["parent_component_id"], seen) if item.get("parent_component_id") else None
        sources = [self._source(source["path"], source["role"], source.get("anchor")) for source in item["source_refs"]]
        pins = [self._pin(source) for source in sources]
        record = self._upsert({"id": definition_id(cid), "identity_ref": "self-ui-definition:" + cid,
                               "name": item["name"], "kind": "ui_component_definition", "scope": "AS_IS", "stability": "DRAFT", "modality": "DECLARED",
                               "description": item["role"], "parent_id": parent["id"] if parent else None,
                               "sources": [{k: v for k, v in source.items() if k != "role"} for source in pins],
                               "metadata": {"self_model": {"owner": "UI_COMPONENT_CATALOG", "component_id": cid,
                                              "catalog_schema": CATALOG_SCHEMA, "definition_digest": digest(item),
                                              "execution": "UNKNOWN", "visibility": "UNKNOWN", "materialization": "DEFINITION"}},
                               "payload": {"definition": item, "source_dependencies": pins},
                               "qualifications": [{"basis": "SOURCE_SNAPSHOT", "status": "DECLARED", "note": "Definition and source bytes do not attest execution."}]})
        for source in sources:
            implementation = self._ensure_source_record(source)
            role = {"implementation": "IMPLEMENTS", "configuration": "CONFIGURES", "producer": "PRODUCES_INPUT_FOR", "consumer": "CONSUMES_OUTPUT_OF"}[source["role"]]
            self._link(implementation, record, role)
        return record

    def _ensure_source_record(self, source):
        source_id, identity = _identity("ui-source", source["path"]), "self-ui-source:" + source["path"]
        canonical_source = self.registry.resolve_source_file(str(self.source_root), source["path"])
        if canonical_source and canonical_source["id"] != source_id:
            return canonical_source
        try:
            legacy = self.registry.get(source_id)["artifact"]
        except KeyError:
            legacy = None
        if legacy:
            bound_root = legacy.get("metadata", {}).get("source_workspace", {}).get("source_root")
            if bound_root and bound_root != str(self.source_root):
                # The old path-only identity remains readable in its own root.
                source_id = _identity("ui-source", str(self.source_root) + "|" + source["path"])
                identity = "self-ui-source-root:" + digest([str(self.source_root), source["path"]])
        return self._upsert({"id": source_id,
                                          "identity_ref": identity, "name": PurePosixPath(source["path"]).name,
                                          "kind": "implementation_source", "scope": "AS_IS", "stability": "UNKNOWN", "modality": "OBSERVED" if source["status"] == "SOURCE_SNAPSHOT" else "UNKNOWN",
                                          "description": "Pinned implementation/configuration source; no execution observation.",
                                          "sources": [{k: v for k, v in self._pin(source).items() if k != "role"}],
                                          "metadata": {"self_model": {"owner": "UI_COMPONENT_CATALOG", "execution": "UNKNOWN", "materialization": "SOURCE_BYTES"},
                                                       "source_workspace": {"source_root": str(self.source_root), "path": source["path"], "sha256": source.get("sha256")}},
                                          "payload": {"path": source["path"], "pin": {k: v for k, v in self._pin(source).items() if k != "role"}}}, source_file=True)

    def _resolve_ref(self, ref):
        if isinstance(ref, str):
            return {"kind": "UI_COMPONENT" if ref in self._components else "REGISTRY", "id": ref}
        if type(ref) is not dict:
            raise ValueError("SELF_MODEL_REFERENCE_REQUIRED")
        ref = _copy(ref)
        if not (ref.get("kind") == "SOURCE_DIRECTORY" and ref.get("id") == ""):
            _text(ref.get("id"), "ref.id", 1000)
        ref.setdefault("kind", "UI_COMPONENT" if ref["id"] in self._components else "REGISTRY")
        if ref["kind"] not in {"UI_COMPONENT", "REGISTRY", "ARTIFACT", "RELATION", "UI_INSTANCE", "SOURCE_FILE", "SOURCE_DIRECTORY", "FUNCTIONAL_OBJECT"}:
            raise ValueError("SELF_MODEL_REFERENCE_KIND")
        if ref["kind"] == "FUNCTIONAL_OBJECT":
            _text(ref.get("snapshot_id"), "ref.snapshot_id", 200)
        if "revision" in ref and (type(ref["revision"]) is not int or ref["revision"] < 1):
            raise ValueError("SELF_MODEL_REFERENCE_REVISION")
        return ref

    @staticmethod
    def _context(context):
        if context is None:
            return {}
        if type(context) is not dict:
            raise ValueError("SELF_MODEL_CONTEXT_OBJECT")
        result = _copy(context)
        for key in ("project_id", "session_id", "mount_epoch", "instance_ref"):
            if key in result and result[key] is not None:
                _text(result[key], "context." + key, 1000)
        if "project_revision" in result and (type(result["project_revision"]) is not int or result["project_revision"] < 0):
            raise ValueError("SELF_MODEL_CONTEXT_REVISION")
        if "ui_element" in result:
            element = result["ui_element"]
            fields = {"component_id", "definition_revision", "mount_id", "mount_epoch", "tag", "role", "label", "locator", "basis"}
            if type(element) is not dict or set(element) - fields:
                raise ValueError("SELF_MODEL_UI_ELEMENT_FIELDS")
            for key in ("component_id", "tag", "locator"):
                _text(element.get(key), "ui_element." + key, 2000)
            if type(element.get("definition_revision")) is not int or element["definition_revision"] < 1:
                raise ValueError("SELF_MODEL_UI_ELEMENT_REVISION")
            for key in ("mount_id", "mount_epoch", "role", "label"):
                if key in element:
                    _text(element[key], "ui_element." + key, 1000)
            element["basis"] = "CLIENT_REPORTED_UI_ELEMENT"
        return result

    def _instance_view(self, item):
        out = deepcopy(item)
        elapsed = self._clock() - out.pop("_seen_at")
        if not out["mounted"]:
            currentness = "UNMOUNTED"
        elif elapsed >= INSTANCE_TTL:
            currentness = "EXPIRED"
        else:
            currentness = "REPORTED_FRESH"
        out.update(currentness=currentness, visibility="UNKNOWN" if currentness == "EXPIRED" else "VISIBLE" if out["visible"] else "HIDDEN",
                   materialization="CLIENT_REPORTED_INSTANCE", evidence="CLIENT_REPORTED", execution="UNKNOWN")
        return out

    def _matching_instances(self, component_id, context):
        selected = []
        for item in self._instances.values():
            if item["component_id"] != component_id:
                continue
            if any(context.get(key) is not None and context[key] != item.get(key) for key in ("project_id", "session_id")):
                continue
            if context.get("instance_ref") and context["instance_ref"] != item["instance_id"]:
                continue
            selected.append(self._instance_view(item))
        return sorted(selected, key=lambda item: item["instance_id"])

    def report_instances(self, payload):
        payload = _copy(payload)
        if type(payload) is not dict or set(payload) - {"session_id", "project_id", "mount_epoch", "instances"}:
            raise ValueError("UI_INSTANCE_REPORT_SHAPE")
        scope = {key: _text(payload.get(key), key) for key in ("session_id", "project_id", "mount_epoch")}
        rows = payload.get("instances")
        if type(rows) is not list or len(rows) > 250:
            raise ValueError("UI_INSTANCE_REPORT_LIMIT")
        validated = []
        ids = set()
        for row in rows:
            if type(row) is not dict or set(row) - {"component_id", "mount_id", "mounted", "visible"}:
                raise ValueError("UI_INSTANCE_REPORT_ENTRY")
            cid = _text(row.get("component_id"), "component_id")
            mount = _text(row.get("mount_id"), "mount_id")
            if cid not in self._components or any(type(row.get(key)) is not bool for key in ("mounted", "visible")):
                raise ValueError("UI_INSTANCE_REPORT_TYPES")
            if row["visible"] and not row["mounted"]:
                raise ValueError("UI_INSTANCE_VISIBLE_WITHOUT_MOUNT")
            iid = _identity("ui-instance", digest([cid, scope, mount]))
            if iid in ids:
                raise ValueError("UI_INSTANCE_DUPLICATE")
            ids.add(iid)
            validated.append({**scope, **row, "instance_id": iid, "definition_id": definition_id(cid),
                              "observation": "CLIENT_REPORTED", "reported_at": now(), "_seen_at": self._clock()})
        with self._lock:
            # Validate the entire request before changing any observation.
            pending = deepcopy(self._instances)
            expired = [key for key, item in pending.items() if self._clock() - item["_seen_at"] > 3600]
            for key in expired:
                del pending[key]
            # A new mount epoch invalidates older mounts in the same session and
            # project. Two projects or sessions deliberately retain distinct IDs.
            for item in pending.values():
                if item["session_id"] == scope["session_id"] and item["project_id"] == scope["project_id"] and item["mount_epoch"] != scope["mount_epoch"]:
                    item["mounted"] = False
                    item["visible"] = False
            if len(set(pending) | ids) > MAX_INSTANCES:
                # Stale observations are a cache, not permanent runtime truth.
                # Keep fresh mounts and evict oldest ended/expired leases first.
                expendable = sorted((item["_seen_at"], key) for key, item in pending.items()
                                    if key not in ids and (not item["mounted"] or self._clock() - item["_seen_at"] >= INSTANCE_TTL))
                for _, key in expendable:
                    del pending[key]
                    if len(set(pending) | ids) <= MAX_INSTANCES:
                        break
                if len(set(pending) | ids) > MAX_INSTANCES:
                    raise ValueError("UI_INSTANCE_CACHE_LIMIT")
            for item in validated:
                pending[item["instance_id"]] = item
            self._instances = pending
            return {"schema": "lion.ui-instance-observations/v1", "items": [self._instance_view(item) for item in validated],
                    "reported_at": now(), "execution": "UNKNOWN", "runtime_effect": "NONE"}

    def _ui_subject(self, ref, context, register=True):
        cid = ref["id"]
        if cid not in self._components:
            # Registry-projection artifacts keep their definition identity.
            cid = next((key for key in self._components if definition_id(key) == cid), None)
        if cid not in self._components:
            raise KeyError("UI_COMPONENT_NOT_FOUND")
        record = self._ensure_definition(cid) if register else self.registry.get(definition_id(cid))["artifact"]
        # UI catalog pins are explicit descriptor revisions; a registry artifact
        # revision pin is carried separately in target_ref.
        if "revision" in ref and ref["revision"] != self._components[cid]["definition_revision"]:
            raise ConflictError("UI_COMPONENT_STALE_DEFINITION")
        item = deepcopy(self._components[cid])
        instances = self._matching_instances(cid, context)
        sources = [self._source(source["path"], source["role"], source.get("anchor")) for source in item["source_refs"]]
        neighborhood = self.registry.neighbors(record["id"], depth=1, limit=80)
        relations = neighborhood.get("items", [])
        observed = any(instance["currentness"] == "REPORTED_FRESH" and instance["mounted"] for instance in instances)
        core = {"identity": cid, "revision": record["revision"], "kind": "UI_COMPONENT", "name": item["name"], "function": item["role"],
                "roles": [item["role"]], "boundary": item["boundary"], "composition": {"parent_component_id": item.get("parent_component_id")},
                "inputs": item["inputs"], "outputs": item["outputs"], "materialization": "DEFINITION", "evidence": "SOURCE_DECLARATION",
                "currentness": "CURRENT_SOURCE_SNAPSHOT" if all(source["status"] == "SOURCE_SNAPSHOT" for source in sources) else "PARTIAL",
                "execution": "UNKNOWN", "visibility": "CLIENT_REPORTED_VISIBLE" if any(i["currentness"] == "REPORTED_FRESH" and i["visible"] for i in instances) else "CLIENT_REPORTED_HIDDEN" if observed else "UNKNOWN",
                "actions": ["show_on_scene", "help", "relations", "locate_ui"]}
        return {"ref": {"kind": "UI_COMPONENT", "id": cid, "revision": item["definition_revision"], "digest": digest(item)},
                "identity_ref": record["identity_ref"], "artifact": record, "core": core, "definition": item, "instances": instances,
                "sources": sources, "dependencies": [self._pin(source) for source in sources if source["role"] != "implementation"],
                "relations": relations, "target_ref": {"project_id": PROJECT_ID, "project_revision": record["revision"], "artifact_id": record["id"]},
                "coverage": {"scope": "DECLARED_COMPONENT_AND_PINNED_DEPENDENCIES", "source_files": len(sources),
                             "runtime_attested": False, "instances": "CLIENT_REPORTED_NOT_SERVER_ATTESTED", "registry_neighbors_truncated": neighborhood.get("impact", {}).get("truncated", False)}}

    def _registry_subject(self, ref, context, register=True):
        result = self.registry.get(ref["id"])
        record = result.get("artifact", result.get("relation"))
        if "revision" in ref and ref["revision"] != record["revision"]:
            raise ConflictError("SELF_MODEL_REGISTRY_STALE_REFERENCE")
        if record.get("metadata", {}).get("self_model", {}).get("component_id"):
            return self._ui_subject({"kind": "UI_COMPONENT", "id": record["metadata"]["self_model"]["component_id"]}, context, register)
        source_ref = self._source_reference(record)
        if source_ref:
            return self._source_subject(source_ref, context, register)
        is_relation = "relation" in result
        neighborhood = self.registry.neighbors(record["source"] if is_relation else record["id"], depth=1, limit=40)
        nodes = [self.registry.get(node["id"])["artifact"] for node in neighborhood.get("artifacts", [])]
        sources, omitted = self._sources_for_records([record, *nodes])
        return {"ref": {"kind": "REGISTRY", "id": record["id"], "revision": record["revision"], "digest": digest(record)},
                "identity_ref": record.get("identity_ref", record["id"]), "artifact": record,
                "core": self._core_record(record), "definition": None, "instances": [], "sources": sources,
                "dependencies": [{"id": node["id"], "revision": node["revision"], "digest": digest(node)} for node in nodes],
                "relations": neighborhood.get("items", []),
                "target_ref": {"project_id": "registry:self-model", "project_revision": record["revision"],
                               "relation_id" if is_relation else "artifact_id": record["id"]},
                "coverage": {"scope": "REGISTRY_NEIGHBORHOOD", "truncated": neighborhood.get("impact", {}).get("truncated", False), "source_omissions": omitted, "runtime_attested": False}}

    @staticmethod
    def _core_record(record):
        axes = record.get("axes", {})
        return {"identity": record["id"], "revision": record["revision"], "kind": record.get("kind", "UNKNOWN"), "name": record.get("name", record["id"]),
                "function": record.get("description", ""), "roles": [tile.get("role") for tile in record.get("tiles", []) if tile.get("role")],
                "boundary": record.get("parent_id"), "inputs": [tile for tile in record.get("tiles", []) if tile.get("face") == "input"],
                "outputs": [tile for tile in record.get("tiles", []) if tile.get("face") == "output"],
                "materialization": axes.get("materialization", "UNKNOWN"), "evidence": axes.get("evidence", record.get("modality", "UNKNOWN")),
                "currentness": axes.get("currentness", "UNKNOWN"), "execution": "UNKNOWN", "visibility": "UNKNOWN", "actions": ["help", "relations", "show_on_scene"]}

    def _sources_for_records(self, records):
        unique, omitted = {}, []
        for record in records:
            for source in record.get("sources", []):
                path = source.get("path")
                if not isinstance(path, str) or not path or path in unique:
                    continue
                from .source_inventory import local_repository_id
                if source.get("repo") and source["repo"] not in {"0n.studio", "local:0n", local_repository_id(self.source_root)}:
                    omitted.append({"path": path, "reason": "EXTERNAL_SOURCE_REQUIRES_PINNED_PROVIDER", "source": {k: v for k, v in source.items() if k in {"repo", "ref", "sha256"}}})
                    continue
                if len(unique) >= MAX_SOURCE_FILES:
                    omitted.append({"path": path, "reason": "SOURCE_FILE_LIMIT"})
                    continue
                try:
                    observed = self._source(path)
                except ValueError:
                    omitted.append({"path": path, "reason": "PROTECTED_OR_NONLOCAL_SOURCE"})
                    continue
                observed["expected_sha256"] = source.get("sha256")
                if source.get("sha256") and source["sha256"] != observed.get("sha256"):
                    observed["currentness"] = "SOURCE_CHANGED_SINCE_ARTIFACT_PIN"
                unique[path] = observed
        return list(unique.values()), omitted

    def _functional_subject(self, ref, context):
        from .operational_spaces import OperationalSpaces
        spaces = OperationalSpaces(self.workspace, self.source_root)
        snapshot = spaces.snapshot(ref["snapshot_id"])["snapshot"]
        if ref.get("snapshot_digest") and ref["snapshot_digest"] != snapshot["digest"]:
            raise ConflictError("SELF_MODEL_FUNCTIONAL_SNAPSHOT_PIN_CHANGED")
        member = next((m for m in snapshot["members"] if ref["id"] in (m["artifact_id"], m["identity_ref"])), None)
        relation = next((e for e in snapshot["relations"] if e["id"] == ref["id"]), None) if member is None else None
        if member is None and relation is None:
            raise KeyError("SELF_MODEL_FUNCTIONAL_OBJECT_NOT_IN_SNAPSHOT")
        record = deepcopy(member["artifact"] if member else relation)
        subject_id = record["id"]
        if "revision" in ref and ref["revision"] != record["revision"]:
            raise ConflictError("SELF_MODEL_FUNCTIONAL_OBJECT_STALE_REVISION")
        related = [e for e in snapshot["relations"] if subject_id in (e["source"], e["target"])] if member else [relation]
        neighbor_ids = {subject_id} if member else {relation["source"], relation["target"]}
        for edge in related:
            neighbor_ids.update((edge["source"], edge["target"]))
        sources, omitted = [], []
        ordered = ([member] if member else []) + [m for m in snapshot["members"] if m["artifact_id"] in neighbor_ids and m is not member]
        for node in ordered[:MAX_SOURCE_FILES]:
            pin = node.get("source")
            if not pin:
                continue
            if not pin.get("content_ref"):
                omitted.append({"path": pin.get("path"), "reason": pin.get("status", "FROZEN_SOURCE_UNAVAILABLE")})
                continue
            reading = spaces.snapshot_source(snapshot["id"], node["artifact_id"])["read"]
            text = _redact(reading["text"])
            snippet = text[:MAX_SNIPPET_CHARS]
            sources.append({"path": reading["path"], "role": "implementation" if node is member else "consumer",
                            "sha256": reading["sha256"], "bytes": reading["bytes"], "status": "SOURCE_SNAPSHOT",
                            "currentness": "PINNED_FUNCTIONAL_SNAPSHOT", "content_basis": "FROZEN_SOURCE_BYTES_NOT_CURRENT_RUNTIME",
                            "source_root": reading["source_root"], "snippet": snippet,
                            "snippet_digest": hashlib.sha256(snippet.encode("utf-8")).hexdigest(),
                            "snippet_line_start": 1, "snippet_line_end": snippet.count("\n") + 1,
                            "snippet_truncated": len(snippet) < len(text), "redaction": "CREDENTIAL_LITERAL_FILTER_APPLIED"})
        space_context = {"snapshot_id": snapshot["id"], "snapshot_digest": snapshot["digest"],
                         "scope_id": snapshot["scope_id"], "functionality_id": snapshot["functionality_id"],
                         "artifact_id": subject_id, "artifact_revision": record["revision"],
                         "readonly_snapshot": True, "relations": deepcopy(related)}
        if member:
            space_context.update(source_sha256=(member.get("source") or {}).get("sha256"), reasons=member["reasons"])
        record.setdefault("metadata", {})["functional_space"] = space_context
        core = self._core_record(record)
        core.update(currentness="PINNED_FUNCTIONAL_SNAPSHOT", materialization="PINNED_SNAPSHOT_OBJECT",
                    evidence="PINNED_SOURCE_MANIFEST", execution="UNKNOWN")
        return {"ref": {"kind": "FUNCTIONAL_OBJECT", "id": subject_id, "revision": record["revision"],
                        "snapshot_id": snapshot["id"], "snapshot_digest": snapshot["digest"]},
                "identity_ref": member["identity_ref"] if member else relation["id"], "artifact": record, "core": core,
                "definition": None, "instances": [], "sources": sources,
                "dependencies": [{"id": snapshot["id"], "digest": snapshot["digest"]}], "relations": related,
                "target_ref": {"project_id": "functional-view:" + snapshot["digest"], "project_revision": 0,
                               "artifact_id" if member else "relation_id": subject_id},
                "coverage": {"scope": "IMMUTABLE_FUNCTIONAL_SNAPSHOT", "snapshot_id": snapshot["id"],
                             "snapshot_digest": snapshot["digest"], "source_omissions": omitted,
                             "truncated": len(ordered) > MAX_SOURCE_FILES, "index": snapshot["coverage"], "runtime_attested": False}}

    def _project_subject(self, ref, context, register=True):
        pid = ref.get("project_id", context.get("project_id"))
        _text(pid, "project_id")
        draft = context.get("project")
        if draft is not None:
            project = normalize_workspace(draft)
            if project.get("project_id") != pid or any(issue["severity"] == "error" for issue in validate_workspace(project)):
                raise ValueError("SELF_MODEL_DRAFT_PROJECT_INVALID")
            basis = "CLIENT_DRAFT_NOT_PERSISTED"
        else:
            project = self.store.get(pid)
            basis = "PERSISTED_PROJECT"
        if context.get("project_revision") is not None and context["project_revision"] != project["revision"]:
            raise ConflictError("SELF_MODEL_PROJECT_STALE_REFERENCE")
        key = "relations" if ref["kind"] == "RELATION" else "artifacts"
        record = next((node for node in project[key] if node["id"] == ref["id"]), None)
        if record is None:
            raise KeyError("SELF_MODEL_PROJECT_OBJECT_NOT_FOUND")
        if "revision" in ref and ref["revision"] != record.get("revision", 1):
            raise ConflictError("SELF_MODEL_OBJECT_STALE_REFERENCE")
        functional = project.get("metadata", {}).get("functional_space")
        if functional:
            return self._functional_subject({"kind": "FUNCTIONAL_OBJECT", "id": record["id"],
                                            "snapshot_id": functional.get("snapshot_id"),
                                            "snapshot_digest": functional.get("snapshot_digest"),
                                            "revision": record.get("revision", 1)}, context)
        if record.get("metadata", {}).get("self_model", {}).get("component_id"):
            return self._ui_subject({"kind": "UI_COMPONENT", "id": record["metadata"]["self_model"]["component_id"]}, context, register)
        source_ref = record.get("metadata", {}).get("self_model", {}).get("source_ref") or self._source_reference(record)
        if isinstance(source_ref, dict) and source_ref.get("kind") in {"SOURCE_FILE", "SOURCE_DIRECTORY"}:
            return self._source_subject(self._resolve_ref(source_ref), context, register)
        node_ids = {record["id"]} if key == "artifacts" else {record[side]["artifact_id"] for side in ("source", "target")}
        related = [edge for edge in project["relations"] if edge["source"]["artifact_id"] in node_ids or edge["target"]["artifact_id"] in node_ids]
        for edge in related:
            node_ids.update(edge[side]["artifact_id"] for side in ("source", "target"))
        nodes = [node for node in project["artifacts"] if node["id"] in node_ids][:80]
        sources, omitted = self._sources_for_records([record, *nodes, *related[:160]])
        # Geometry never enters the architecture freshness digest.
        dependencies = [{"id": node["id"], "revision": node["revision"], "digest": digest(self._semantic_record(node))} for node in nodes if node["id"] != record["id"]]
        return {"ref": {"kind": ref["kind"], "id": record["id"], "project_id": pid, "revision": record.get("revision", 1), "digest": digest(self._semantic_record(record))},
                "identity_ref": "project:" + pid + ":" + record["id"], "artifact": record, "core": self._core_record({"revision": 1, **record}),
                "definition": None, "instances": [], "sources": sources, "dependencies": dependencies, "relations": related[:160],
                "target_ref": {"project_id": pid, "project_revision": project["revision"], "relation_id" if key == "relations" else "artifact_id": record["id"]},
                "coverage": {"scope": basis, "producer_consumer_neighbors": len(nodes), "source_omissions": omitted,
                             "truncated": len(node_ids) > len(nodes) or len(related) > 160, "runtime_attested": False}}

    @staticmethod
    def _source_reference(record):
        identity = record.get("identity_ref") or record.get("metadata", {}).get("artifact_registry", {}).get("identity_ref", "")
        if not isinstance(identity, str):
            return None
        if identity.startswith("self-ui-source:"):
            return {"kind": "SOURCE_FILE", "id": identity.removeprefix("self-ui-source:")}
        if identity.startswith("self-source-directory:"):
            return {"kind": "SOURCE_DIRECTORY", "id": identity.removeprefix("self-source-directory:") or "."}
        return None

    @staticmethod
    def _semantic_record(record):
        result = deepcopy(record)
        for field in ("position", "size", "revision", "digest", "projections", "authority"):
            result.pop(field, None)
        for field in ("view_rotation", "geometry_pinned", "camera", "initial_selection", "initial_scope"):
            result.get("metadata", {}).pop(field, None)
        return result

    def subject(self, ref, context=None, *, register=True):
        with self._lock:
            self._load()
            context, ref = self._context(context), self._resolve_ref(ref)
            if ref["kind"] == "UI_INSTANCE":
                observation = self._instances.get(ref["id"])
                if observation is None:
                    raise KeyError("UI_INSTANCE_NOT_OBSERVED")
                context = {**context, "instance_ref": ref["id"], "session_id": observation["session_id"], "project_id": observation["project_id"]}
                ref = {"kind": "UI_COMPONENT", "id": observation["component_id"]}
            if ref["kind"] == "UI_COMPONENT":
                result = self._ui_subject(ref, context, register)
            elif ref["kind"] == "FUNCTIONAL_OBJECT":
                result = self._functional_subject(ref, context)
            elif ref["kind"] in {"ARTIFACT", "RELATION"}:
                result = self._project_subject(ref, context, register)
            elif ref["kind"] in {"SOURCE_FILE", "SOURCE_DIRECTORY"}:
                result = self._source_subject(ref, context, register)
            else:
                result = self._registry_subject(ref, context, register)
            if context.get("ui_element"):
                element = context["ui_element"]
                definition = result.get("definition") or {}
                if element["component_id"] != definition.get("component_id"):
                    raise ValueError("SELF_MODEL_UI_ELEMENT_COMPONENT_MISMATCH")
                if element["definition_revision"] != definition.get("definition_revision"):
                    raise ConflictError("SELF_MODEL_UI_ELEMENT_STALE_REVISION")
                result["core"]["ui_element"] = deepcopy(element)
            structural_context = {key: context[key] for key in ("project_id", "instance_ref", "record_ref", "ui_element") if key in context}
            fingerprint = {"identity_ref": result["identity_ref"], "subject": self._semantic_record(result["artifact"]),
                           "source_pins": [self._pin(source) for source in result["sources"]],
                           "definition_digest": digest(result.get("definition")),
                           "dependencies": [{k: v for k, v in pin.items() if k != "revision"} for pin in result["dependencies"]], "relations": [self._semantic_record(edge) for edge in result["relations"]],
                           "context": structural_context, "coverage": result["coverage"]}
            result.update(schema=SCHEMA, context_digest=digest(fingerprint),
                          projection_digest=digest({"identity_ref": result["identity_ref"], "source_pins": fingerprint["source_pins"], "relations": fingerprint["relations"]}),
                          context=structural_context, qualification="SOURCE_AND_CLIENT_OBSERVATIONS_NOT_RUNTIME_EXECUTION", runtime_effect="NONE")
            result["core"]["sources"] = [self._pin(source) for source in result["sources"]]
            result["core"]["relations"] = deepcopy(result["relations"])
            return result

    def fresh_subject(self, ref, context=None):
        """Pure source/currentness readback, safe inside another CAS transaction."""
        return self.subject(ref, context, register=False)

    def project(self, ref, context=None):
        subject = self.subject(ref, context)
        if subject["ref"]["kind"] == "FUNCTIONAL_OBJECT":
            from .operational_spaces import OperationalSpaces
            result = OperationalSpaces(self.workspace, self.source_root).project(subject["ref"]["snapshot_id"])
            project = result["project"]
            focus_id = subject["artifact"]["id"]
            if focus_id not in {node["id"] for node in project["artifacts"]}:
                focus_id = subject["artifact"].get("source")
            project["metadata"]["initial_selection"] = focus_id
            return {"schema": "lion.self-model-projection/v1", "project": project, "subject": subject,
                    "focus_id": focus_id, "runtime_effect": "NONE", "operator_project_modified": False}
        if subject["ref"]["kind"] in {"UI_COMPONENT", "REGISTRY", "SOURCE_FILE", "SOURCE_DIRECTORY"}:
            result = self.registry.project(subject["artifact"].get("source", subject["artifact"]["id"]) if subject["artifact"].get("schema") == "lion.artifact-registry-relation/v1" else subject["artifact"]["id"], depth=1, max_nodes=80)
            project = result["project"]
            for node in project["artifacts"]:
                record = self.registry.get(node["id"])["artifact"]
                own = record.get("metadata", {}).get("self_model", {})
                if own.get("component_id"):
                    node["metadata"]["self_model"] = {"component_id": own["component_id"], "definition_id": node["id"], "kind": "UI_COMPONENT_DEFINITION"}
                source_ref = self._source_reference(record)
                if source_ref:
                    node["metadata"]["self_model"] = {"kind": source_ref["kind"], "source_ref": source_ref,
                                                       "implementation_id": record["id"],
                                                       "subject_context": {key: value for key, value in subject["context"].items() if key == "project_id"}}
        else:
            record = deepcopy(subject["artifact"])
            if subject["ref"]["kind"] == "RELATION":
                raise ValueError("SELF_MODEL_RELATION_PROJECTION_USE_EXISTING_SCENE")
            record["parent_id"], record["position"] = None, [0, 0, 0]
            project = normalize_workspace({"project_id": "self-subject-view:" + digest(subject["identity_ref"])[:24],
                                           "name": record["name"] + " · opis", "artifacts": [record]})
        focus_id = subject["artifact"]["id"]
        # A representation of a concrete mount is a distinct, transient object.
        # Its identity comes from the client observation, never its CSS locator.
        if subject["ref"]["kind"] == "UI_COMPONENT":
            for instance in subject["instances"][:32]:
                iid = instance["instance_id"]
                project["artifacts"].append({"id": iid, "name": subject["core"]["name"] + " · instancja", "kind": "ui_component_instance",
                                             "revision": 1, "parent_id": subject["artifact"]["id"], "position": [0, 0, 3],
                                             "description": "Client-reported mount; execution remains UNKNOWN.",
                                             "metadata": {"self_model": {"kind": "UI_INSTANCE", "component_id": subject["ref"]["id"],
                                                            "definition_id": subject["artifact"]["id"], "instance_ref": iid,
                                                            "project_id": instance["project_id"], "session_id": instance["session_id"], "observation": instance}},
                                             "axes": {"evidence": "CLIENT_REPORTED", "materialization": "REPORTED_INSTANCE", "currentness": instance["currentness"]}})
                project["relations"].append({"id": _identity("ui-representation", iid + "|" + subject["artifact"]["id"]),
                                             "kind": "related_to", "name": "REPRESENTS", "source": {"artifact_id": iid},
                                             "target": {"artifact_id": subject["artifact"]["id"]},
                                             "metadata": {"role": "REPRESENTS", "executable": False, "observation_basis": "CLIENT_REPORTED"}})
                if context and context.get("instance_ref") == iid:
                    focus_id = iid
            if subject["instances"] and "related_to" not in {item["id"] for item in project["relation_types"]}:
                project["relation_types"].append({"id": "related_to", "label": "Reprezentacja", "description": "Typed role metadata distinguishes representation from containment."})
        project["metadata"].update(self_model={"schema": SCHEMA, "transient": True, "subject_ref": subject["ref"],
                                              "context_digest": subject["context_digest"], "projection_digest": subject["projection_digest"],
                                              "runtime_effect": "NONE", "operator_project_preserved": True},
                                   initial_selection=focus_id)
        focused = next((node for node in project["artifacts"] if node["id"] == focus_id), None)
        if focused is not None:
            focused.setdefault("metadata", {}).setdefault("self_model", {})["subject_context"] = deepcopy(subject["context"])
        project = normalize_workspace(project)
        if any(issue["severity"] == "error" for issue in validate_workspace(project)):
            raise ValueError("SELF_MODEL_PROJECTION_INVALID")
        return {"schema": "lion.self-model-projection/v1", "project": project, "subject": subject,
                "focus_id": focus_id, "runtime_effect": "NONE", "operator_project_modified": False}


def audit_component_coverage(source_root, catalog=None):
    """A deterministic acceptance probe, not a claim of complete semantic reading.

    Compare explicit stable source annotations and independently discoverable tab
    constructors/HTML section boundaries with the shared catalog. This catches a
    newly introduced semantic section even when nobody added it to the catalog.
    """
    root = Path(source_root)
    catalog = load_component_catalog() if catalog is None else _copy(catalog)
    ids = {item["component_id"] for item in catalog["items"]}
    selectors = {selector for item in catalog["items"] for selector in item["selectors"]}
    files = sorted((root / "src/lion_studio/web").glob("*.js")) + [root / "src/lion_studio/web/index.html"]
    unknown, read = [], []
    for path in files:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        read.append(path.relative_to(root).as_posix())
        for match in re.finditer(r"data-lion-component[\"']?\s*[:=]\s*[\"'](ui:[A-Za-z0-9_.:-]+)", text):
            if match[1] not in ids:
                unknown.append({"path": path.relative_to(root).as_posix(), "component_id": match[1], "reason": "ANNOTATION_WITHOUT_DEFINITION"})
        def located(identity):
            return any(re.search(r"#" + re.escape(identity) + r"(?![A-Za-z0-9_-])", selector) for selector in selectors)
        if path.suffix == ".html":
            for tag in re.finditer(r"<(?:section|aside|main|dialog)\b[^>]*\bid=[\"']([^\"']+)[\"']", text):
                if not located(tag[1]):
                    unknown.append({"path": path.relative_to(root).as_posix(), "id": tag[1], "reason": "SEMANTIC_HTML_SECTION_WITHOUT_BINDING"})
        else:
            for tag in re.finditer(r"el\(\s*['\"](?:section|aside|main|dialog)['\"]\s*,\s*\{[^}]{0,500}?\bid\s*:\s*['\"]([^'\"]+)['\"](?=\s*[,}])", text):
                if not located(tag[1]):
                    unknown.append({"path": path.relative_to(root).as_posix(), "id": tag[1], "reason": "SEMANTIC_JS_SECTION_WITHOUT_BINDING"})
    # Tab arrays are explicit semantic constructors. This is deliberately
    # independent of the catalog and catches a new tab in the existing shell.
    deck = (root / "src/lion_studio/web/control-deck.js").read_text(encoding="utf-8")
    match = re.search(r"const tabs\s*=\s*(\[.*?\]);", deck)
    if match:
        for key in re.findall(r"\[\s*['\"]([^'\"]+)['\"]\s*,", match[1]):
            if "ui:deck." + key not in ids:
                unknown.append({"component_id": "ui:deck." + key, "reason": "TAB_WITHOUT_DEFINITION"})
    return {"schema": "lion.ui-coverage-audit/v1", "status": "PASS" if not unknown else "FAIL", "unmapped": unknown,
            "definitions": len(ids), "files_read_by_deterministic_probe": read,
            "qualification": "EXPLICIT_BINDINGS_AND_KNOWN_CONSTRUCTORS_NOT_GENERAL_SEMANTIC_COMPLETENESS"}
