"""Durable functional scopes composed over the existing artifact registry.

Definitions and immutable manifests are registry artifacts, not another registry
or an execution scheduler. A snapshot records a bounded graph selection and byte
pins; a source declaration and a static candidate never attest runtime behavior.
"""
from __future__ import annotations

from collections import deque
from copy import deepcopy
import hashlib
import json
from pathlib import Path, PurePosixPath
from uuid import uuid4

from .artifact_core.safety import canonical as safe_json
from .artifact_registry import ArtifactRegistry
from .model import AXES, normalize_workspace, validate_workspace
from .self_model import _SourceReadBoundary
from .store import ConflictError, IntegrityError, canonical, digest
from .workspace_db import connect_workspace

SCHEMA = "lion.operational-spaces/v1"
DEFINITION_KINDS = {"FUNCTIONALITY": "functional_definition", "SCOPE": "functional_scope"}
SNAPSHOT_KIND = "functional_snapshot"
SOURCE_VERSION_KIND = "functional_source_version"
MAX_INDEX_NODES, MAX_INDEX_EDGES = 10000, 20000
MAX_SOURCE_BYTES = 1024 * 1024
MAX_FROZEN_SOURCE_BYTES = 4 * 1024 * 1024
MAX_SNAPSHOT_EDGES = 1800
MAX_AUXILIARY_EDGES = 200


def _copy(value):
    return json.loads(safe_json(value, max_bytes=4 * 1024 * 1024,
                               max_nodes=100000, max_depth=64))


def _text(value, name, maximum=4096, empty=False):
    if type(value) is not str or len(value) > maximum or "\0" in value or (not empty and not value.strip()):
        raise ValueError("FUNCTIONAL_SPACE_TEXT: " + name)
    return value


def _integer(value, name, low=0, high=10000000):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("FUNCTIONAL_SPACE_INTEGER: " + name)
    return value


def _effect(**fields):
    return {"schema": SCHEMA, **fields, "runtime_effect": "NONE", "authority_effect": "NONE"}


class OperationalSpaces:
    def __init__(self, workspace, source_root=None):
        self.workspace = Path(workspace).resolve()
        self.registry = ArtifactRegistry(self.workspace)
        self.source_root = Path(source_root).resolve() if source_root is not None else None
        self.source_boundary = _SourceReadBoundary(self.workspace, source_root) if source_root is not None else None
        self.namespace = "source-root:" + hashlib.sha256(str(self.source_root).encode("utf-8")).hexdigest() if source_root is not None else None

    def dispatch(self, operation, arguments=None):
        args = _copy({} if arguments is None else arguments)
        if type(args) is not dict:
            raise ValueError("FUNCTIONAL_SPACE_ARGUMENTS_OBJECT")
        if operation.startswith("changes."):
            from .functional_changes import FunctionalChanges
            return FunctionalChanges(self.workspace, self.source_root).dispatch(operation, args)
        if operation.startswith("catalog."):
            from .functional_catalog import FunctionalCatalog
            return FunctionalCatalog(self.workspace, self.source_root).dispatch(operation, args)
        if operation.startswith("compatibility."):
            from .compatibility_tasks import CompatibilityTasks
            return CompatibilityTasks(self.workspace, self.source_root).dispatch(operation, args)
        methods = {
            "list": (self.list, ()), "get": (self.get, ("id",)),
            "save": (self.save, ("definition", "expected_revision")),
            "preview": (self.preview, ("scope_id", "expected_revision", "snapshot_role", "intent", "lifecycle")),
            "capture": (self.capture, ("scope_id", "expected_revision", "expected_digest", "snapshot_role", "intent", "lifecycle")),
            "snapshots": (self.snapshots, ("scope_id", "functionality_id")),
            "snapshot": (self.snapshot, ("snapshot_id",)),
            "snapshot-source": (self.snapshot_source, ("snapshot_id", "artifact_id")),
            "compare": (self.compare, ("before_id", "after_id")),
            "compendium": (self.compendium, ("snapshot_id",)),
            "project": (self.project, ("snapshot_id",)),
            "memberships": (self.memberships, ("artifact_id",)),
            "index-sources": (self.index_sources, ("paths",)),
            "bootstrap-broker": (self.bootstrap_broker, ()),
        }
        if operation not in methods:
            raise ValueError("FUNCTIONAL_SPACE_OPERATION_UNKNOWN")
        method, fields = methods[operation]
        if set(args) - set(fields):
            raise ValueError("FUNCTIONAL_SPACE_ARGUMENT_UNKNOWN: " + ",".join(sorted(set(args) - set(fields))))
        return method(**args)

    @staticmethod
    def _definition(record):
        if record.get("kind") not in DEFINITION_KINDS.values():
            raise ValueError("FUNCTIONAL_SPACE_DEFINITION_REQUIRED")
        return {**deepcopy(record["payload"]), **{key: record[key] for key in
                ("id", "identity_ref", "revision", "name", "description", "digest") if key in record}}

    def _read_definition(self, db, identifier, required=None):
        row = self.registry._resolve(db, identifier)
        if row["status"] != "ACTIVE":
            raise ValueError("FUNCTIONAL_SPACE_DEFINITION_NOT_ACTIVE")
        record = self.registry._decode(row)
        record["digest"] = row["digest"]
        value = self._definition(record)
        if required and value["kind"] != required:
            raise ValueError("FUNCTIONAL_SPACE_" + required + "_REQUIRED")
        return value

    def list(self):
        with connect_workspace(self.workspace) as db:
            rows = db.execute("SELECT * FROM artifact_registry_artifacts WHERE status='ACTIVE' AND kind IN (?,?) ORDER BY name,id",
                              tuple(DEFINITION_KINDS.values())).fetchall()
            definitions = [self._definition({**self.registry._decode(row), "digest": row["digest"]}) for row in rows]
        return _effect(items=[v for v in definitions if v["kind"] == "FUNCTIONALITY"],
                       scopes=[v for v in definitions if v["kind"] == "SCOPE"],
                       total=sum(v["kind"] == "FUNCTIONALITY" for v in definitions))

    def get(self, id):
        with connect_workspace(self.workspace) as db:
            definition = self._read_definition(db, id)
        scopes = [s for s in self.list()["scopes"] if s["functionality_id"] == definition["id"]] if definition["kind"] == "FUNCTIONALITY" else []
        return _effect(definition=definition, scopes=scopes)

    def save(self, definition, expected_revision=0):
        raw = _copy(definition)
        if type(raw) is not dict:
            raise ValueError("FUNCTIONAL_SPACE_DEFINITION_OBJECT")
        allowed = {"id", "identity_ref", "revision", "digest", "name", "description", "purpose", "kind", "functionality_id", "seeds", "profile", "intent", "lifecycle", "owner"}
        if set(raw) - allowed:
            raise ValueError("FUNCTIONAL_SPACE_DEFINITION_FIELD")
        _integer(expected_revision, "expected_revision")
        kind = raw.get("kind", "FUNCTIONALITY")
        if kind not in DEFINITION_KINDS:
            raise ValueError("FUNCTIONAL_SPACE_KIND")
        _text(raw.get("name"), "name", 500)
        for field in ("description", "purpose", "owner"):
            _text(raw.get(field, ""), field, 50000, empty=True)
        intent, lifecycle = raw.get("intent", "AS_IS"), raw.get("lifecycle", "DRAFT")
        if intent not in {"AS_IS", "CANDIDATE", "TARGET"} or lifecycle not in {"DRAFT", "ACTIVE", "SUPERSEDED"}:
            raise ValueError("FUNCTIONAL_SPACE_STATE")
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN IMMEDIATE")
            previous = None
            if raw.get("id"):
                try:
                    previous = self.registry._resolve(db, raw["id"])
                except KeyError:
                    if expected_revision:
                        raise
            elif raw.get("identity_ref"):
                previous = db.execute("SELECT * FROM artifact_registry_artifacts WHERE identity_ref=?", (_text(raw["identity_ref"], "identity_ref"),)).fetchone()
            if (previous["revision"] if previous else 0) != expected_revision:
                raise ConflictError("FUNCTIONAL_SPACE_STALE_REVISION")
            if previous:
                old = self._definition(self.registry._decode(previous))
                if old["kind"] != kind:
                    raise ValueError("FUNCTIONAL_SPACE_KIND_IMMUTABLE")
                if previous["status"] != "ACTIVE":
                    raise ConflictError("FUNCTIONAL_SPACE_DEFINITION_NOT_ACTIVE")
            payload = {"kind": kind, "purpose": raw.get("purpose", ""), "owner": raw.get("owner", ""), "intent": intent, "lifecycle": lifecycle}
            if kind == "SCOPE":
                functionality = self._read_definition(db, raw.get("functionality_id"), "FUNCTIONALITY")
                seeds = raw.get("seeds", [])
                if type(seeds) is not list or not seeds or len(seeds) > 100:
                    raise ValueError("FUNCTIONAL_SPACE_SEEDS_1_TO_100")
                resolved = []
                for seed in seeds:
                    seed_id = seed.get("artifact_id") if type(seed) is dict else seed
                    row = self.registry._resolve(db, seed_id)
                    if row["status"] != "ACTIVE" or row["kind"] == SNAPSHOT_KIND:
                        raise ValueError("FUNCTIONAL_SPACE_SEED_NOT_ACTIVE_MEMBER")
                    role = _text(seed.get("role", "MEMBER") if type(seed) is dict else "MEMBER", "seed.role", 100)
                    resolved.append({"artifact_id": row["id"], "role": role})
                profile = _copy(raw.get("profile", {}))
                if type(profile) is not dict or set(profile) - {"relation_kinds", "direction", "max_depth", "max_nodes", "exclude_ids"}:
                    raise ValueError("FUNCTIONAL_SPACE_PROFILE")
                relation_kinds = profile.get("relation_kinds", [])
                if type(relation_kinds) is not list or len(relation_kinds) > 100:
                    raise ValueError("FUNCTIONAL_SPACE_RELATION_KINDS")
                relation_kinds = sorted({_text(k, "relation_kind", 100) for k in relation_kinds})
                direction = profile.get("direction", "BOTH")
                if direction not in {"IN", "OUT", "BOTH"}:
                    raise ValueError("FUNCTIONAL_SPACE_DIRECTION")
                exclusions = profile.get("exclude_ids", [])
                if type(exclusions) is not list or len(exclusions) > 300:
                    raise ValueError("FUNCTIONAL_SPACE_EXCLUSIONS")
                exclusions = sorted({self.registry._resolve(db, _text(item, "exclude_id"))["id"] for item in exclusions})
                if set(exclusions) & {s["artifact_id"] for s in resolved}:
                    raise ValueError("FUNCTIONAL_SPACE_SEED_EXCLUDED")
                normalized = {"relation_kinds": relation_kinds, "direction": direction,
                              "max_depth": _integer(profile.get("max_depth", 2), "max_depth", 0, 8),
                              "max_nodes": _integer(profile.get("max_nodes", 150), "max_nodes", 1, 300), "exclude_ids": exclusions}
                if len({s["artifact_id"] for s in resolved}) > normalized["max_nodes"]:
                    raise ValueError("FUNCTIONAL_SPACE_SEEDS_EXCEED_NODE_LIMIT")
                payload.update(functionality_id=functionality["id"], seeds=sorted(resolved, key=lambda s: (s["artifact_id"], s["role"])), profile=normalized)
            identity = previous["identity_ref"] if previous else _text(raw.get("identity_ref", "functional:" + str(uuid4())), "identity_ref")
            record = self.registry._normalize({"id": previous["id"] if previous else raw.get("id", "functional:" + str(uuid4())),
                      "identity_ref": identity, "name": raw["name"], "kind": DEFINITION_KINDS[kind], "scope": intent,
                      "description": raw.get("description", ""), "status": "ACTIVE", "modality": "DECLARED",
                      "metadata": {"operational_spaces": {"schema": SCHEMA, "owner": "ArtifactRegistry"}}, "payload": payload},
                      self.registry._decode(previous) if previous else None)
            record, status = self.registry._write(db, record, "manual", "Functional definition CAS")
            record["digest"] = digest({k: v for k, v in record.items() if k != "digest"})
        return _effect(definition=self._definition(record), status=status)

    @staticmethod
    def _edge_class(edge):
        metadata = edge.get("metadata", {})
        kind = edge["kind"].casefold()
        if metadata.get("proposed") is True or metadata.get("intent") == "TARGET" or edge.get("scope") == "TARGET":
            return "PROPOSED"
        qualifications = edge.get("qualifications", [])
        if "candidate" in kind or metadata.get("qualification") in {"STATIC_CANDIDATE", "HEURISTIC_CANDIDATE"} or edge.get("modality") in {"HYPOTHESIS", "FALSIFIED"} or any(q.get("status") in {"HYPOTHESIS", "FALSIFIED"} for q in qualifications):
            return "CANDIDATE"
        return "ACCEPTED_DECLARATION"

    def _source(self, artifact, db=None, store_sources=False, source_budget=None):
        if artifact.get("kind") in {"ui_component_definition", "ui_component_instance"}:
            return None  # UI identity is not the first implementation file.
        descriptor = artifact.get("metadata", {}).get("source_workspace", {})
        payload = artifact.get("payload", {})
        if not descriptor and type(payload) is dict:
            descriptor = payload.get("studio_artifact", {}).get("metadata", {}).get("source_workspace", {})
        source = next((s for s in artifact.get("sources", []) if s.get("path")), None)
        path = descriptor.get("path") or (payload.get("path") if isinstance(payload, dict) else None) or (source or {}).get("path")
        if not path:
            return None
        root = descriptor.get("source_root") or (payload.get("source_root") if isinstance(payload, dict) else None)
        pin = {"path": path, "source_root": root or "", "namespace": "source-root:" + hashlib.sha256(str(root).encode("utf-8")).hexdigest() if root else "UNRESOLVED_SOURCE_NAMESPACE",
               "sha256": descriptor.get("sha256") or (source or {}).get("sha256") or "", "status": "PIN_ONLY", "atomic_snapshot": False}
        if root and self.source_root is not None and str(Path(root).resolve()) == str(self.source_root):
            try:
                data = self.source_boundary._file(path, MAX_SOURCE_BYTES)
                sha = hashlib.sha256(data).hexdigest()
                text = data.decode("utf-8")
                newline_types = set()
                if "\r\n" in text:
                    newline_types.add("CRLF")
                rest = text.replace("\r\n", "")
                if "\n" in rest:
                    newline_types.add("LF")
                if "\r" in rest:
                    newline_types.add("CR")
                newline_mode = "MIXED" if len(newline_types) > 1 or newline_types == {"CR"} else next(iter(newline_types), "NONE")
                blob_id = "functional-source-version:" + digest([pin["namespace"], path, sha])
                pin.update(sha256=sha, status="SOURCE_SNAPSHOT", bytes=len(data), line_count=max(1, len(text.splitlines())), content_ref=blob_id, encoding="utf-8", bom=data.startswith(b"\xef\xbb\xbf"), newline_mode=newline_mode, trailing_newline=text.endswith(("\n", "\r")))
                if source_budget is not None and blob_id not in source_budget["keys"]:
                    if source_budget["used"] + len(data) > MAX_FROZEN_SOURCE_BYTES:
                        pin.pop("content_ref", None)
                        pin.update(status="SOURCE_BYTE_BUDGET", reason="Combined source byte budget exceeded; bytes were not frozen.")
                        return pin
                    source_budget["used"] += len(data)
                    source_budget["keys"].add(blob_id)
                if store_sources:
                    row = db.execute("SELECT * FROM artifact_registry_artifacts WHERE id=?", (blob_id,)).fetchone()
                    payload = {**pin, "content": text}
                    if row:
                        existing = self.registry._decode(row)
                        if existing["revision"] != 1 or existing["payload"] != payload:
                            raise IntegrityError("FUNCTIONAL_SPACE_SOURCE_VERSION_IMMUTABLE")
                    else:
                        record = self.registry._normalize({"id": blob_id, "identity_ref": blob_id, "name": PurePosixPath(path).name + " @ " + sha[:12], "kind": SOURCE_VERSION_KIND, "scope": "AS_IS", "modality": "OBSERVED", "description": "Immutable UTF-8 source bytes pinned by an operational snapshot.", "metadata": {"operational_spaces": {"immutable": True}}, "payload": payload})
                        self.registry._write(db, record, "manual", "Frozen source bytes for functional snapshot")
            except (OSError, ValueError) as exc:
                pin.update(status="UNAVAILABLE", reason=str(exc)[:500])
        else:
            pin["status"] = "EXTERNAL_PIN_ONLY" if root else "UNRESOLVED_NAMESPACE"
        return pin

    def _resolve(self, db, scope_id, expected_revision=None, snapshot_role="CHECKPOINT", intent=None, lifecycle=None, store_sources=False):
        scope = self._read_definition(db, scope_id, "SCOPE")
        function = self._read_definition(db, scope["functionality_id"], "FUNCTIONALITY")
        if expected_revision is not None and _integer(expected_revision, "expected_revision") != scope["revision"]:
            raise ConflictError("FUNCTIONAL_SPACE_STALE_REVISION")
        intent = scope["intent"] if intent is None else intent
        lifecycle = scope["lifecycle"] if lifecycle is None else lifecycle
        if snapshot_role not in {"BASELINE", "CHECKPOINT", "CANDIDATE", "TARGET", "RECOVERY"} or intent not in {"AS_IS", "CANDIDATE", "TARGET"} or lifecycle not in {"DRAFT", "ACTIVE", "SUPERSEDED"}:
            raise ValueError("FUNCTIONAL_SPACE_SNAPSHOT_STATE")
        rows = db.execute("SELECT * FROM artifact_registry_artifacts WHERE status='ACTIVE' AND kind NOT IN (?,?) ORDER BY id LIMIT ?", (SNAPSHOT_KIND, SOURCE_VERSION_KIND, MAX_INDEX_NODES + 1)).fetchall()
        edge_rows = db.execute("SELECT * FROM artifact_registry_relations WHERE status='ACTIVE' AND present=1 ORDER BY id LIMIT ?", (MAX_INDEX_EDGES + 1,)).fetchall()
        index_truncated = len(rows) > MAX_INDEX_NODES or len(edge_rows) > MAX_INDEX_EDGES
        records = {r["id"]: {**self.registry._decode(r), "digest": r["digest"]} for r in rows[:MAX_INDEX_NODES]}
        edges = [{**self.registry._decode(r), "digest": r["digest"]} for r in edge_rows[:MAX_INDEX_EDGES]]
        # Directly requested seeds remain available even if a large index was capped.
        for seed in scope["seeds"]:
            row = self.registry._resolve(db, seed["artifact_id"])
            if row["status"] != "ACTIVE":
                raise ConflictError("FUNCTIONAL_SPACE_SEED_NO_LONGER_ACTIVE")
            records[row["id"]] = {**self.registry._decode(row), "digest": row["digest"]}
        profile, selected, reasons, depths = scope["profile"], set(), {}, {}
        roles = {seed["artifact_id"]: seed["role"] for seed in scope["seeds"]}
        pending = deque()
        for seed in scope["seeds"]:
            aid = seed["artifact_id"]
            if aid not in selected:
                selected.add(aid); depths[aid] = 0; pending.append(aid)
                reasons[aid] = [{"basis": "EXPLICIT_SEED", "scope_id": scope["id"], "role": seed["role"]}]
        adjacency = {}
        for edge in edges:
            adjacency.setdefault(edge["source"], []).append((edge, edge["target"], "OUT"))
            adjacency.setdefault(edge["target"], []).append((edge, edge["source"], "IN"))
        node_limited = False
        while pending:
            current = pending.popleft()
            if depths[current] >= profile["max_depth"]:
                continue
            for edge, other, direction in adjacency.get(current, []):
                allowed = self._edge_class(edge) == "ACCEPTED_DECLARATION" and (not profile["relation_kinds"] or edge["kind"] in profile["relation_kinds"]) and profile["direction"] in {"BOTH", direction}
                if not allowed or other in selected or other in profile["exclude_ids"] or other not in records:
                    continue
                if len(selected) >= profile["max_nodes"]:
                    node_limited = True
                    continue
                selected.add(other); depths[other] = depths[current] + 1; roles.setdefault(other, "RELATED")
                reasons[other] = [{"basis": "RELATION_TRAVERSAL", "from_artifact_id": current, "relation_id": edge["id"], "relation_revision": edge["revision"], "direction": direction, "depth": depths[other], "path": [*reasons[current][0].get("path", []), edge["id"]]}]
                pending.append(other)
        relations, boundary, candidates, proposed = [], [], [], []
        depth_limited = False
        for edge in edges:
            if edge["source"] not in selected and edge["target"] not in selected:
                continue
            category = self._edge_class(edge)
            if category == "CANDIDATE":
                candidates.append(edge); continue
            if category == "PROPOSED":
                proposed.append(edge); continue
            inside = edge["source"] in selected and edge["target"] in selected
            kinds_allowed = not profile["relation_kinds"] or edge["kind"] in profile["relation_kinds"]
            if inside and kinds_allowed:
                relations.append(edge); continue
            outside = edge["target"] if edge["source"] in selected else edge["source"]
            at = edge["source"] if edge["source"] in selected else edge["target"]
            direction = "OUT" if edge["source"] in selected else "IN"
            if not kinds_allowed:
                reason = "RELATION_KIND_FILTER"
            elif profile["direction"] not in {"BOTH", direction}:
                reason = "DIRECTION_FILTER"
            elif outside in profile["exclude_ids"]:
                reason = "EXPLICIT_EXCLUSION"
            elif outside not in records:
                reason = "OUTSIDE_PINNED_INDEX"
            elif depths[at] >= profile["max_depth"]:
                reason = "DEPTH_LIMIT"; depth_limited = True
            else:
                reason = "NODE_LIMIT"; node_limited = True
            boundary.append({**edge, "reason": reason, "external_reference_only": True})
        # Preserve all traversal witnesses before bounding the remaining display
        # edges, so every admitted member still has an inspectable explanation.
        witnesses = {reason["relation_id"] for rs in reasons.values() for reason in rs if "relation_id" in reason}
        relations.sort(key=lambda edge: (edge["id"] not in witnesses, edge["id"]))
        omitted_edges = {"relations": max(0, len(relations) - MAX_SNAPSHOT_EDGES), "boundary_edges": max(0, len(boundary) - MAX_AUXILIARY_EDGES), "candidates": max(0, len(candidates) - MAX_AUXILIARY_EDGES), "proposed_edges": max(0, len(proposed) - MAX_AUXILIARY_EDGES)}
        relations = sorted(relations[:MAX_SNAPSHOT_EDGES], key=lambda edge: edge["id"])
        boundary, candidates, proposed = boundary[:MAX_AUXILIARY_EDGES], candidates[:MAX_AUXILIARY_EDGES], proposed[:MAX_AUXILIARY_EDGES]
        members, sources, unavailable = [], {}, []
        source_budget = {"used": 0, "keys": set()}
        for aid in sorted(selected):
            record = records[aid]
            source = self._source(record, db, store_sources, source_budget)
            member = {"artifact_id": aid, "identity_ref": record["identity_ref"], "name": record["name"], "kind": record["kind"], "revision": record["revision"], "digest": record["digest"], "role": roles[aid], "sources": deepcopy(record.get("sources", [])), "reasons": reasons[aid], "artifact": record}
            if source:
                member["source"] = source
                sources[(source["namespace"], source["path"])] = source
                if source["status"] != "SOURCE_SNAPSHOT":
                    unavailable.append({"artifact_id": aid, "path": source["path"], "status": source["status"]})
            members.append(member)
        truncated = index_truncated or node_limited or depth_limited or any(omitted_edges.values())
        content = {"schema": SCHEMA, "scope_id": scope["id"], "scope_revision": scope["revision"], "scope_digest": scope["digest"], "scope_name": scope["name"], "functionality_id": function["id"], "functionality_revision": function["revision"], "functionality_digest": function["digest"], "functionality_name": function["name"], "purpose": function["purpose"], "profile": profile, "snapshot_role": snapshot_role, "intent": intent, "lifecycle": lifecycle,
                   "members": members, "relations": relations, "boundary_edges": boundary, "candidates": candidates, "proposed_edges": proposed,
                   "source_version_vector": [sources[k] for k in sorted(sources)],
                   "registry_version_vector": {"definitions": [{"artifact_id": function["id"], "revision": function["revision"], "digest": function["digest"]}, {"artifact_id": scope["id"], "revision": scope["revision"], "digest": scope["digest"]}], "members": [{"artifact_id": m["artifact_id"], "revision": m["revision"], "digest": m["digest"]} for m in members], "relations": [{"relation_id": e["id"], "revision": e["revision"], "digest": e["digest"]} for e in relations]},
                   "coverage": {"universe": "PINNED_REGISTRY_INDEX", "indexed_artifacts": len(records), "indexed_relations": len(edges), "selected_artifacts": len(members), "selected_relations": len(relations), "max_nodes": profile["max_nodes"], "max_depth": profile["max_depth"], "index_truncated": index_truncated, "truncated": truncated, "complete_within_policy": not truncated, "global_complete": False, "source_unavailable": unavailable, "source_byte_limit": MAX_FROZEN_SOURCE_BYTES, "frozen_source_bytes": source_budget["used"], "source_capture_atomic": False, "omitted_edges": omitted_edges, "runtime_observed": False, "call_graph": "NOT_A_RUNTIME_CALL_GRAPH", "candidate_relations_excluded_from_membership": True},
                   "authority_effect": "NONE", "execution_effect": "NONE"}
        fingerprint = digest(content)
        return {**content, "id": "operational-snapshot:" + fingerprint, "digest": fingerprint}

    def preview(self, scope_id, expected_revision=None, snapshot_role="CHECKPOINT", intent=None, lifecycle=None):
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN")
            snapshot = self._resolve(db, scope_id, expected_revision, snapshot_role, intent, lifecycle)
        return _effect(snapshot=snapshot, persisted=False)

    def capture(self, scope_id, expected_revision=None, expected_digest=None, snapshot_role="CHECKPOINT", intent=None, lifecycle=None):
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN IMMEDIATE")
            snapshot = self._resolve(db, scope_id, expected_revision, snapshot_role, intent, lifecycle, store_sources=True)
            if expected_digest is not None and expected_digest != snapshot["digest"]:
                raise ConflictError("FUNCTIONAL_SPACE_PREVIEW_CHANGED")
            row = db.execute("SELECT * FROM artifact_registry_artifacts WHERE id=?", (snapshot["id"],)).fetchone()
            if row:
                if self.registry._decode(row).get("payload") != snapshot:
                    raise IntegrityError("FUNCTIONAL_SPACE_SNAPSHOT_COLLISION")
                status = "UNCHANGED"
            else:
                record = self.registry._normalize({"id": snapshot["id"], "identity_ref": snapshot["id"], "name": snapshot["functionality_name"] + " / " + snapshot["scope_name"], "kind": SNAPSHOT_KIND, "scope": snapshot["intent"], "modality": "OBSERVED", "description": "Immutable bounded operational manifest; not a runtime qualification.", "metadata": {"operational_spaces": {"schema": SCHEMA, "immutable": True}}, "payload": snapshot})
                self.registry._write(db, record, "manual", "Immutable functional snapshot")
                status = "CREATED"
        return _effect(snapshot=snapshot, status=status, persisted=True)

    def snapshot(self, snapshot_id):
        record = self.registry.get(_text(snapshot_id, "snapshot_id"))["artifact"]
        if record["kind"] != SNAPSHOT_KIND or record["revision"] != 1:
            raise IntegrityError("FUNCTIONAL_SPACE_IMMUTABLE_SNAPSHOT_REQUIRED")
        snapshot = record["payload"]
        unsigned = {key: value for key, value in snapshot.items() if key not in {"id", "digest"}}
        if snapshot.get("id") != record["id"] or snapshot.get("digest") != digest(unsigned) or record["id"] != "operational-snapshot:" + snapshot["digest"]:
            raise IntegrityError("FUNCTIONAL_SPACE_SNAPSHOT_DIGEST")
        return _effect(snapshot=snapshot)

    def snapshot_source(self, snapshot_id, artifact_id):
        snapshot = self.snapshot(snapshot_id)["snapshot"]
        member = next((m for m in snapshot["members"] if m["artifact_id"] == artifact_id or m["identity_ref"] == artifact_id), None)
        if member is None:
            raise KeyError("FUNCTIONAL_SPACE_SNAPSHOT_MEMBER_NOT_FOUND")
        source = member.get("source", {})
        if not source.get("content_ref") or source.get("status") != "SOURCE_SNAPSHOT":
            raise ValueError("FUNCTIONAL_SPACE_FROZEN_SOURCE_UNAVAILABLE")
        record = self.registry.get(source["content_ref"])["artifact"]
        read = record["payload"]
        if record["kind"] != SOURCE_VERSION_KIND or record["revision"] != 1 or hashlib.sha256(read.get("content", "").encode("utf-8")).hexdigest() != source["sha256"] or read.get("sha256") != source["sha256"] or read.get("path") != source["path"] or read.get("namespace") != source["namespace"] or read.get("source_root") != source["source_root"]:
            raise IntegrityError("FUNCTIONAL_SPACE_FROZEN_SOURCE_DIGEST")
        read = {**read, "text": read["content"], "readonly": True, "kind": "file", "reason": "IMMUTABLE_OPERATIONAL_SNAPSHOT", "snapshot_id": snapshot_id, "artifact_id": member["artifact_id"]}
        return _effect(read=read, historical=True, currentness="PINNED_SNAPSHOT")

    def snapshots(self, scope_id=None, functionality_id=None):
        if scope_id is not None:
            scope_id = self.get(scope_id)["definition"]["id"]
        if functionality_id is not None:
            functionality_id = self.get(functionality_id)["definition"]["id"]
        with connect_workspace(self.workspace) as db:
            rows = db.execute("SELECT * FROM artifact_registry_artifacts WHERE kind=? AND status='ACTIVE' ORDER BY updated_at DESC,id", (SNAPSHOT_KIND,)).fetchall()
            items = []
            for row in rows:
                snapshot = self.registry._decode(row)["payload"]
                if (scope_id is None or snapshot["scope_id"] == scope_id) and (functionality_id is None or snapshot["functionality_id"] == functionality_id):
                    items.append({key: snapshot[key] for key in ("id", "digest", "scope_id", "scope_revision", "scope_name", "functionality_id", "functionality_name", "snapshot_role", "intent", "lifecycle", "coverage")})
                    items[-1]["created_at"] = row["updated_at"]
        return _effect(items=items, total=len(items))

    def compare(self, before_id, after_id):
        before, after = self.snapshot(before_id)["snapshot"], self.snapshot(after_id)["snapshot"]
        old = {m["artifact_id"]: m for m in before["members"]}
        new = {m["artifact_id"]: m for m in after["members"]}
        shared = sorted(old.keys() & new.keys())
        changed = [{"artifact_id": aid, "before": {k: old[aid].get(k) for k in ("revision", "digest", "source")}, "after": {k: new[aid].get(k) for k in ("revision", "digest", "source")}} for aid in shared if (old[aid]["digest"], old[aid].get("source")) != (new[aid]["digest"], new[aid].get("source"))]
        def edges(key):
            left, right = {e["id"]: e for e in before[key]}, {e["id"]: e for e in after[key]}
            return {"added": sorted(right.keys() - left.keys()), "removed": sorted(left.keys() - right.keys()), "changed": sorted(k for k in left.keys() & right.keys() if left[k] != right[k])}
        comparison = {"before_id": before_id, "after_id": after_id, "same_functionality": before["functionality_id"] == after["functionality_id"], "membership": {"added": sorted(new.keys() - old.keys()), "removed": sorted(old.keys() - new.keys()), "roles_changed": [aid for aid in shared if old[aid]["role"] != new[aid]["role"]]}, "content": {"changed": changed}, "relations": edges("relations"), "candidates": edges("candidates"), "proposed_edges": edges("proposed_edges"), "boundary_edges": edges("boundary_edges"), "evidence": {"changed": [aid for aid in shared if old[aid]["artifact"].get("qualifications") != new[aid]["artifact"].get("qualifications")]}, "currentness": {"changed": [aid for aid in shared if old[aid].get("source", {}).get("status") != new[aid].get("source", {}).get("status")]}, "metadata": {key: {"before": before[key], "after": after[key]} for key in ("snapshot_role", "intent", "lifecycle", "scope_revision", "coverage") if before[key] != after[key]}, "layout": {"changed": [], "qualification": "SCENE_LAYOUT_IS_NOT_FUNCTIONAL_CONTENT"}, "rollback": "COMPARISON_ONLY_USE_EXISTING_PINNED_SOURCE_PLANS_FOR_EFFECTS"}
        return _effect(comparison=comparison)

    def compendium(self, snapshot_id):
        snapshot = self.snapshot(snapshot_id)["snapshot"]
        groups = {"implementation": [], "documentation": [], "tests": [], "contracts": [], "ui": [], "other": []}
        for member in snapshot["members"]:
            path, kind = member.get("source", {}).get("path", ""), member["kind"].casefold()
            role = member["role"].casefold()
            if "test" in role or path.startswith("tests/") or "test" in kind:
                key = "tests"
            elif "contract" in role or "contract" in kind or "contract" in PurePosixPath(path).stem:
                key = "contracts"
            elif "ui" in role or "ui_component" in kind or "/web/" in path:
                key = "ui"
            elif "document" in role or path.endswith((".md", ".txt", ".rst")) or "document" in kind:
                key = "documentation"
            elif path:
                key = "implementation"
            else:
                key = "other"
            groups[key].append(member)
        titles = {"implementation": "Implementacja", "documentation": "Dokumentacja", "tests": "Testy - obecność źródeł, bez stwierdzenia wykonania", "contracts": "Kontrakty", "ui": "Elementy interfejsu", "other": "Pozostałe artefakty"}
        limitations = ["Zakres dotyczy przypiętego indeksu i jawnego profilu; nie dowodzi kompletności aplikacji.", "Obecność testu nie oznacza jego uruchomienia ani poprawnego działania runtime.", "Kandydaci i relacje proponowane nie rozszerzają zaakceptowanego członkostwa.", "Źródła są odczytywane kolejno; manifest nie stanowi atomowego commita repozytorium.", "Zamrożone bajty są dostępne tylko dla źródeł odczytanych w skonfigurowanym katalogu; przywrócenie wymaga osobnego planu."]
        if snapshot["coverage"]["truncated"]:
            limitations.append("Osiągnięto limit grafu; sprawdź krawędzie graniczne i pominięcia.")
        if snapshot["coverage"]["source_unavailable"]:
            limitations.append("Część źródeł jest niedostępna lub ma wyłącznie zewnętrzny pin.")
        sections = [{"key": key, "title": titles[key], "items": items} for key, items in groups.items()]
        lines = ["# " + snapshot["functionality_name"], "", snapshot["purpose"], "", "Migawka: `" + snapshot_id + "`", "Intencja: " + snapshot["intent"] + "; cykl życia: " + snapshot["lifecycle"] + "; rola migawki: " + snapshot["snapshot_role"]]
        for section in sections:
            lines.extend(["", "## " + section["title"], ""])
            for member in section["items"]:
                source = member.get("source", {})
                lines.append("- " + member["name"] + " (`" + member["artifact_id"] + "`, r" + str(member["revision"]) + ")" + (" - `" + source["path"] + "`, SHA256 `" + source.get("sha256", "") + "`" if source else ""))
        lines.extend(["", "## Ograniczenia", "", *["- " + value for value in limitations]])
        compendium = {"title": snapshot["functionality_name"], "purpose": snapshot["purpose"], "snapshot_id": snapshot_id, "digest": snapshot["digest"], "sections": sections, "limitations": limitations, "coverage": snapshot["coverage"], "relations": snapshot["relations"], "boundary_edges": snapshot["boundary_edges"], "candidates": snapshot["candidates"], "proposed_edges": snapshot["proposed_edges"], "markdown": "\n".join(lines)}
        return _effect(compendium=compendium)

    def project(self, snapshot_id):
        snapshot = self.snapshot(snapshot_id)["snapshot"]
        artifacts = []
        for index, member in enumerate(snapshot["members"]):
            record, source = member["artifact"], member.get("source")
            metadata = {"artifact_registry": {"artifact_id": member["artifact_id"], "identity_ref": member["identity_ref"], "revision": member["revision"], "digest": member["digest"]}, "operational_spaces": {"snapshot_id": snapshot_id, "snapshot_digest": snapshot["digest"], "scope_id": snapshot["scope_id"], "functionality_id": snapshot["functionality_id"], "role": member["role"], "reasons": member["reasons"], "readonly_snapshot": True}}
            metadata["functional_space"] = {**metadata["operational_spaces"], "artifact_id": member["artifact_id"], "artifact_revision": member["revision"], "source_sha256": (source or {}).get("sha256"), "relations": [e for e in snapshot["relations"] if member["artifact_id"] in (e["source"], e["target"])]}
            if source:
                metadata.update(self_source={"path": source["path"], "sha256": source.get("sha256", ""), "kind": "file", "line": 1, "end_line": source.get("line_count", 1)}, source_workspace={"schema": "lion.source-model/v1", "path": source["path"], "sha256": source.get("sha256", ""), "source_root": source["source_root"], "fragment": False, "deletable": False})
            artifacts.append({"id": member["artifact_id"], "name": member["name"], "kind": member["kind"], "revision": member["revision"], "description": record.get("description", ""), "position": [3.5 * (index % 8), 3.5 * (index // 8), 0], "parent_id": None, "sources": member["sources"], "axes": {**AXES, "evidence": "PINNED_SCOPE_MANIFEST", "currentness": "PINNED_BYTES_ONLY", "materialization": "SOURCE_DESCRIPTOR"}, "metadata": metadata})
        relations = [{"id": edge["id"], "name": edge["name"], "kind": "functional:" + edge["kind"], "source": {"artifact_id": edge["source"]}, "target": {"artifact_id": edge["target"]}, "source_revision": next(m["revision"] for m in snapshot["members"] if m["artifact_id"] == edge["source"]), "target_revision": next(m["revision"] for m in snapshot["members"] if m["artifact_id"] == edge["target"]), "description": edge.get("description", ""), "metadata": {"executable": False, "operational_spaces": {"snapshot_id": snapshot_id, "relation_revision": edge["revision"], "relation_digest": edge["digest"]}}} for edge in snapshot["relations"]]
        project = normalize_workspace({"project_id": "functional-view:" + snapshot["digest"], "name": snapshot["functionality_name"] + " · " + snapshot["scope_name"], "artifacts": artifacts, "relations": relations, "relation_types": [{"id": key, "label": key, "description": "Pinned descriptive functional relation"} for key in sorted({edge["kind"] for edge in relations})], "metadata": {"operational_spaces": {"schema": SCHEMA, "snapshot_id": snapshot_id, "snapshot_digest": snapshot["digest"], "scope_id": snapshot["scope_id"], "functionality_id": snapshot["functionality_id"], "readonly_snapshot": True, "coverage": snapshot["coverage"]}, "initial_selection": artifacts[0]["id"] if artifacts else None}})
        project["metadata"]["functional_space"] = deepcopy(project["metadata"]["operational_spaces"])
        issues = validate_workspace(project)
        if any(issue["severity"] == "error" for issue in issues):
            raise ValueError("FUNCTIONAL_SPACE_PROJECT_INVALID: " + ",".join(sorted({i["code"] for i in issues if i["severity"] == "error"})))
        return _effect(project=project, coverage=snapshot["coverage"])

    def memberships(self, artifact_id):
        artifact = self.registry.get(artifact_id)["artifact"]
        definitions = self.list()
        functions = {f["id"]: f for f in definitions["items"]}
        items = []
        for scope in definitions["scopes"]:
            manifests = self.snapshots(scope_id=scope["id"])["items"]
            if not manifests:
                continue
            snapshot = self.snapshot(manifests[0]["id"])["snapshot"]
            member = next((m for m in snapshot["members"] if m["artifact_id"] == artifact["id"]), None)
            if member:
                items.append({"functionality": functions.get(scope["functionality_id"]), "scope": scope, "snapshot_id": snapshot["id"], "member": member})
        return _effect(items=items, total=len(items), qualification="LATEST_CAPTURED_MEMBERSHIP_PER_SCOPE")

    def index_sources(self, paths):
        """Admit explicit root-scoped file descriptors; no directory-wide scan."""
        if self.source_boundary is None:
            raise ValueError("FUNCTIONAL_SPACE_SOURCE_ROOT_REQUIRED")
        if type(paths) is not list or len(paths) > 100:
            raise ValueError("FUNCTIONAL_SPACE_SOURCE_LIST_LIMIT")
        items, omissions = [], []
        for relative in sorted(set(paths)):
            _text(relative, "path", 1000)
            try:
                data = self.source_boundary._file(relative, MAX_SOURCE_BYTES)
            except (OSError, ValueError) as exc:
                omissions.append({"path": relative, "reason": str(exc)[:500]}); continue
            sha = hashlib.sha256(data).hexdigest()
            identity = "functional-source:" + digest([self.namespace, relative])
            # The common resolver is also used by SelfModel. A foreign owner's
            # canonical descriptor is reused without overwriting authored state.
            resolved = self.registry.resolve_source_file(str(self.source_root), relative)
            if resolved and resolved.get("metadata", {}).get("operational_spaces", {}).get("owner") != "FIXED_ROOT_SOURCE_ADAPTER":
                items.append(resolved)
                continue
            try:
                previous = self.registry.get(identity)["artifact"]
            except KeyError:
                previous = None
            if previous and previous["status"] != "ACTIVE":
                omissions.append({"path": relative, "reason": "EXISTING_SOURCE_TOMBSTONE_PRESERVED"}); continue
            kind = "test_source" if relative.startswith("tests/") else "documentation_source" if relative.endswith((".md", ".txt", ".rst")) else "communication_contract" if "contract" in PurePosixPath(relative).stem else "ui_implementation_source" if "/web/" in relative else "implementation_source"
            record = {"identity_ref": identity, "name": PurePosixPath(relative).name, "kind": kind, "scope": "AS_IS", "modality": "OBSERVED", "description": relative + "; observed source bytes, no runtime attestation.", "sources": [{"path": relative, "sha256": sha, "status": "SOURCE_SNAPSHOT", "ref": "LOCAL_SOURCE_SHA256:" + sha}], "metadata": {"source_workspace": {"source_root": str(self.source_root), "path": relative, "sha256": sha}, "operational_spaces": {"source_namespace": self.namespace, "owner": "FIXED_ROOT_SOURCE_ADAPTER"}}, "payload": {"path": relative, "source_root": str(self.source_root), "namespace": self.namespace, "bytes": len(data), "line_count": max(1, len(data.decode("utf-8-sig").splitlines()))}, "qualifications": [{"basis": "SOURCE_SNAPSHOT", "status": "OBSERVED", "note": "File-byte observation only; not execution evidence."}]}
            if previous:
                record["id"] = previous["id"]
            items.append(self.registry.put(record, previous["revision"] if previous else 0, resolve_source=True)["artifact"])
        return _effect(items=items, omissions=omissions)

    def bootstrap_broker(self):
        if self.source_boundary is None:
            raise ValueError("FUNCTIONAL_SPACE_SOURCE_ROOT_REQUIRED")
        paths = ["src/lion_studio/communication_devices.py", "src/lion_studio/communication_contracts.py", "src/lion_studio/communication_hub.py", "src/lion_studio/routing_broker.py", "src/lion_studio/server.py", "src/lion_studio/holomosaic.py", "src/lion_studio/web/communication-devices.js", "src/lion_studio/web/control-deck.js", "src/lion_studio/web/broker.html", "docs/R11_KOMUNIKACJA_PL.md", "docs/R11_API.md", "docs/R11_FEDERATION.md", "tests/test_communication_devices_r11.py", "tests/test_communication_http_r11.py", "tests/test_studio_routing_broker.py", "docker/communication-worker/README.md"]
        # Materialize the existing catalog identity before source resolution so
        # the Broker UI, its Help and the source view share canonical members.
        # The catalog owner describes definitions; this does not report a mount.
        from .self_model import SelfModel
        ui = SelfModel(self.workspace, self.source_root, self.registry).subject("ui:deck.holomosaic")["artifact"]
        indexed = self.index_sources(paths)
        if not indexed["items"]:
            raise ValueError("FUNCTIONAL_SPACE_BROKER_SOURCES_UNAVAILABLE")
        # Explicitly curated membership is a declaration, never invented test evidence.
        identity = "functional:broker:" + self.namespace
        try:
            function = self.registry.get(identity)["artifact"]
            functionality = self._definition(function)
        except KeyError:
            try:
                functionality = self.save({"identity_ref": identity, "name": "Broker", "kind": "FUNCTIONALITY", "purpose": "Komunikacja kontraktowa między UI, bindami, artefaktami i modelami; źródła deklaracji oraz ich ograniczenia.", "intent": "AS_IS", "lifecycle": "ACTIVE"})["definition"]
            except ConflictError:
                functionality = self._definition(self.registry.get(identity)["artifact"])
        indexed_members = [*indexed["items"], ui]
        for item in indexed_members:
            relation_id = "functional-source-membership:" + digest([functionality["id"], item["id"]])
            try:
                relation = self.registry.get_relation(relation_id)["relation"]
            except KeyError:
                relation = None
            if relation and relation["status"] != "ACTIVE":
                continue  # explicit removals survive a repeated bootstrap
            self.registry.link({"id": relation_id, "source": item["id"], "target": functionality["id"], "kind": "SOURCE_DECLARATION_FOR", "name": "Deklaracja przynależności źródła", "scope": "AS_IS", "modality": "DECLARED", "description": "Curated source membership; file presence does not attest execution or test success.", "metadata": {"qualification": "CURATED_SOURCE_MEMBERSHIP", "runtime_effect": "NONE"}}, relation["revision"] if relation else 0)
        scopes = [s for s in self.list()["scopes"] if s["functionality_id"] == functionality["id"]]
        scope = next((s for s in scopes if s.get("purpose") == "BROKER_IMPLEMENTATION_BOOTSTRAP"), None)
        seeds = [{"artifact_id": item["id"], "role": "TEST" if item["kind"] == "test_source" else "DOCUMENTATION" if item["kind"] == "documentation_source" else "CONTRACT" if item["kind"] == "communication_contract" else "UI" if item["kind"] in {"ui_implementation_source", "ui_component_definition"} else "IMPLEMENTATION"} for item in indexed_members]
        if scope is None:
            try:
                scope = self.save({"identity_ref": identity + ":scope:implementation", "name": "Implementacja i kontrakty", "kind": "SCOPE", "functionality_id": functionality["id"], "purpose": "BROKER_IMPLEMENTATION_BOOTSTRAP", "seeds": seeds, "profile": {"direction": "BOTH", "max_depth": 1, "max_nodes": 150, "relation_kinds": ["IMPLEMENTS", "DOCUMENTS", "VERIFIES", "CONTRACT_FOR", "SOURCE_DECLARATION_FOR"]}, "intent": "AS_IS", "lifecycle": "ACTIVE"})["definition"]
            except ConflictError:
                scope = self._definition(self.registry.get(identity + ":scope:implementation")["artifact"])
        # New observed source descriptors refresh versions; authored scope seeds
        # are preserved on repeated bootstrap, including user exclusions.
        snapshot = self.capture(scope["id"], scope["revision"], snapshot_role="BASELINE")["snapshot"]
        return _effect(functionality=functionality, scope=scope, snapshot=snapshot, omissions=indexed["omissions"], qualification="CURATED_REAL_SOURCE_MEMBERSHIP_NOT_RUNTIME_QUALIFICATION")
