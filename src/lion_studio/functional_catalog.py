"""Artifact-centred functional descriptions and bounded source analysis.

ArtifactRegistry remains the identity and persistence owner. Functional profiles
are annotations of an existing artifact, never replacement identities. Static
source evidence, authored future goals and runtime observations stay separate.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path, PurePosixPath

from .artifact_registry import ArtifactRegistry
from .self_model import _SourceReadBoundary
from .source_workspace import _syntax
from .store import ConflictError, IntegrityError, digest, now
from .workspace_db import connect_workspace

SCHEMA = "lion.functional-catalog/v1"
PROFILE_KIND = "functional_profile"
INTERNAL_KINDS = frozenset({PROFILE_KIND, "functional_snapshot", "functional_source_version",
                            "FUNCTIONAL_CHANGE_BUNDLE", "COMPATIBILITY_RULE", "COMPATIBILITY_TASK"})
MAX_CATALOG = 10000
MAX_RELATIONS = 200
MAX_SOURCES = 128
MAX_SOURCE_BYTES = 1024 * 1024
MAX_SCAN_BYTES = 4 * 1024 * 1024
PERSPECTIVES = {"AS_IS", "TARGET", "GENERATION"}


def _text(value, name, maximum=32000, empty=True):
    if type(value) is not str or len(value) > maximum or "\0" in value or (not empty and not value.strip()):
        raise ValueError("FUNCTIONAL_CATALOG_TEXT: " + name)
    return value


def _integer(value, name, low=0, high=10000000):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("FUNCTIONAL_CATALOG_INTEGER: " + name)
    return value


def _effect(**fields):
    return {"schema": SCHEMA, **fields, "runtime_effect": "NONE", "authority_effect": "NONE"}


class FunctionalCatalog:
    def __init__(self, workspace, source_root=None):
        self.workspace = Path(workspace).resolve()
        self.registry = ArtifactRegistry(workspace)
        self.source_root = Path(source_root).resolve() if source_root is not None else None
        self.boundary = _SourceReadBoundary(workspace, source_root) if source_root is not None else None

    def dispatch(self, operation, arguments=None):
        if not operation.startswith("catalog."):
            raise ValueError("FUNCTIONAL_CATALOG_OPERATION_UNKNOWN")
        args = {} if arguments is None else arguments
        if type(args) is not dict:
            raise ValueError("FUNCTIONAL_CATALOG_ARGUMENTS_OBJECT")
        methods = {
            "catalog.list": (self.list, {"q", "kind", "described_only", "description_state", "offset", "limit"}),
            "catalog.detail": (self.detail, {"artifact_id", "expected_revision", "perspective", "snapshot_id", "snapshot_digest", "project"}),
            "catalog.analyze": (self.analyze, {"artifact_id", "expected_revision", "perspective", "snapshot_id", "snapshot_digest", "project"}),
            "catalog.describe": (self.describe, {"artifact_id", "description", "expected_revision", "expected_artifact_revision"}),
            "catalog.resolve": (self.resolve, {"artifact_id", "project_id", "object_id", "path", "project"}),
        }
        if operation not in methods:
            raise ValueError("FUNCTIONAL_CATALOG_OPERATION_UNKNOWN")
        method, allowed = methods[operation]
        if set(args) - allowed:
            raise ValueError("FUNCTIONAL_CATALOG_ARGUMENT_UNKNOWN: " + ",".join(sorted(set(args) - allowed)))
        return method(**deepcopy(args))

    def _artifact(self, identifier, db=None):
        _text(identifier, "artifact_id", 4096, False)
        if db is None:
            with connect_workspace(self.workspace) as connection:
                return self._artifact(identifier, connection)
        try:
            row = self.registry._resolve(db, identifier)
        except KeyError as error:
            # Registry.get also accepts relation IDs. An unknown scene artifact
            # must not be reported as a missing relation in this artifact API.
            raise KeyError("FUNCTIONAL_CATALOG_ARTIFACT_NOT_FOUND: " + identifier) from error
        if row["status"] != "ACTIVE":
            raise ValueError("FUNCTIONAL_CATALOG_ARTIFACT_NOT_ACTIVE")
        return self.registry._artifact(db, row)

    @staticmethod
    def _compact(record):
        result = {key: deepcopy(record.get(key)) for key in
                  ("id", "identity_ref", "name", "kind", "description", "revision", "digest", "scope", "modality", "status")}
        descriptor = FunctionalCatalog._descriptor(record)
        if descriptor:
            result["metadata"] = {"source_workspace": descriptor}
            result["sources"] = [{key: descriptor[key] for key in ("path", "sha256") if key in descriptor}]
        return result

    @staticmethod
    def _profile_id(artifact_id):
        return "functional-profile:" + hashlib.sha256(artifact_id.encode("utf-8")).hexdigest()

    @staticmethod
    def _owner_description(artifact):
        metadata = artifact.get("metadata", {})
        adapter, model = metadata.get("operational_spaces", {}), metadata.get("self_model", {})
        source_adapter = type(adapter) is dict and adapter.get("owner") == "FIXED_ROOT_SOURCE_ADAPTER"
        source_adapter = source_adapter or (type(model) is dict and model.get("materialization") == "SOURCE_BYTES")
        # A generated path/hash sentence is provenance metadata. It does not
        # satisfy the user's request to describe what the artifact does.
        if source_adapter:
            return "", ""
        payload = artifact.get("payload", {})
        purpose = payload.get("purpose", "") if type(payload) is dict and artifact.get("kind") in {"functional_definition", "functional_scope"} else ""
        return artifact.get("description", ""), purpose if type(purpose) is str else ""

    def _profile(self, artifact, db=None, verify_sources=True):
        if db is None:
            with connect_workspace(self.workspace) as connection:
                return self._profile(artifact, connection, verify_sources)
        row = db.execute("SELECT * FROM artifact_registry_artifacts WHERE id=? AND status='ACTIVE'",
                         (self._profile_id(artifact["id"]),)).fetchone()
        if row is None:
            present, purpose = self._owner_description(artifact)
            return {"id": self._profile_id(artifact["id"]), "revision": 0, "artifact_id": artifact["id"],
                    "artifact_revision": artifact["revision"], "present": present, "purpose": purpose, "future": "",
                    "generation": {"number": 1, "predecessor_id": "", "goal": "", "acceptance_criteria": []},
                    **{key: [] for key in ("responsibilities", "inputs", "outputs", "compatibility", "tags")},
                    "currentness": "MISSING", "qualification": "AUTHORED_MODEL_NOT_RUNTIME_OBSERVATION"}
        record = self.registry._decode(row)
        if record["kind"] != PROFILE_KIND or record["payload"].get("artifact_id") != artifact["id"]:
            raise IntegrityError("FUNCTIONAL_CATALOG_PROFILE_IDENTITY_MISMATCH")
        currentness = "CURRENT" if record["payload"]["artifact_revision"] == artifact["revision"] else "STALE_ARTIFACT_REVISION"
        source_currentness, changed_sources = "NOT_RECHECKED", []
        if verify_sources:
            source_currentness = "MATCHES_DESCRIPTION_PINS"
            for pin in record["payload"].get("source_version_vector", []):
                root = pin.get("source_root")
                if self.boundary is None or not root or Path(root).resolve() != self.source_root:
                    source_currentness = "SOURCE_UNAVAILABLE"
                    changed_sources.append({**pin, "current_sha256": None, "reason": "SOURCE_NAMESPACE_UNAVAILABLE"})
                    continue
                try:
                    actual = hashlib.sha256(self.boundary._file(pin["path"], MAX_SOURCE_BYTES)).hexdigest()
                except (OSError, ValueError):
                    actual = None
                if actual != pin["sha256"]:
                    source_currentness = "STALE_SOURCE"
                    changed_sources.append({**pin, "current_sha256": actual})
            if source_currentness in {"STALE_SOURCE", "SOURCE_UNAVAILABLE"} and currentness == "CURRENT":
                currentness = source_currentness
            elif record["payload"].get("source_omissions") and currentness == "CURRENT":
                currentness = "SOURCE_COVERAGE_INCOMPLETE"
        return {**deepcopy(record["payload"]), "id": record["id"], "revision": record["revision"],
                "digest": row["digest"], "currentness": currentness, "source_currentness": source_currentness,
                "changed_sources": changed_sources, "qualification": "AUTHORED_MODEL_NOT_RUNTIME_OBSERVATION"}

    def list(self, q="", kind="", described_only=False, description_state="", offset=0, limit=100):
        _text(q, "q", 1000); _text(kind, "kind", 240)
        _integer(offset, "offset"); _integer(limit, "limit", 1, 500)
        if type(described_only) is not bool or description_state not in {"", "DESCRIBED", "MISSING"}:
            raise ValueError("FUNCTIONAL_CATALOG_DESCRIPTION_FILTER")
        with connect_workspace(self.workspace) as db:
            rows = db.execute("SELECT * FROM artifact_registry_artifacts WHERE status='ACTIVE' ORDER BY name COLLATE NOCASE,id LIMIT ?", (MAX_CATALOG + 1,)).fetchall()
            truncated = len(rows) > MAX_CATALOG
            items = []
            kinds = {}
            for row in rows[:MAX_CATALOG]:
                if row["kind"] in INTERNAL_KINDS:
                    continue
                record = self.registry._decode(row)
                profile = self._profile(record, db, verify_sources=False)
                authored = profile["revision"] > 0
                owner_description, owner_purpose = self._owner_description(record)
                described = authored or bool(owner_description.strip()) or bool(owner_purpose.strip())
                if kind and record["kind"] != kind:
                    continue
                if (described_only or description_state == "DESCRIBED") and not described:
                    continue
                if description_state == "MISSING" and described:
                    continue
                search = " ".join(str(value) for value in (record["name"], record["kind"], record["identity_ref"], record.get("description", ""),
                                    profile.get("present", ""), profile.get("purpose", ""), profile.get("future", ""), " ".join(profile.get("tags", [])))).casefold()
                if any(word not in search for word in q.casefold().split()):
                    continue
                descriptor = self._descriptor(record)
                items.append({**self._compact({**record, "digest": row["digest"]}), "described": described,
                              "description_state": "DESCRIBED" if described else "MISSING", "profile_revision": profile["revision"],
                              "description_origin": "FUNCTIONAL_PROFILE" if authored else "OWNER_DESCRIPTION" if described else "SOURCE_METADATA_ONLY" if record.get("description") else "NONE",
                              "profile_currentness": profile["currentness"], "summary": profile.get("present") or record.get("description", ""),
                              "purpose": profile.get("purpose", ""), "source": descriptor, "tags": profile.get("tags", [])})
                kinds[record["kind"]] = kinds.get(record["kind"], 0) + 1
        return _effect(items=items[offset:offset + limit], total=len(items), offset=offset, limit=limit,
                       has_more=offset + limit < len(items), kinds=kinds,
                       coverage={"owner": "ArtifactRegistry", "indexed_limit": MAX_CATALOG, "truncated": truncated,
                                 "scope": "REGISTERED_ARTIFACTS", "source_bytes_read": False})

    def resolve(self, artifact_id=None, project_id=None, object_id=None, path=None, project=None):
        modes = int(artifact_id is not None) + int(project_id is not None or object_id is not None or project is not None) + int(path is not None)
        if modes != 1:
            raise ValueError("FUNCTIONAL_CATALOG_EXACTLY_ONE_REFERENCE")
        basis = "CANONICAL_REGISTRY_REFERENCE"
        if artifact_id is not None:
            artifact = self._artifact(artifact_id)
        elif path is not None:
            if self.source_root is None:
                raise ValueError("FUNCTIONAL_CATALOG_SOURCE_ROOT_REQUIRED")
            _text(path, "path", 2048, False)
            artifact = self.registry.resolve_source_file(str(self.source_root), path)
            if artifact is None:
                from .operational_spaces import OperationalSpaces
                result = OperationalSpaces(self.workspace, self.source_root).index_sources([path])
                if not result["items"]:
                    raise ValueError("FUNCTIONAL_CATALOG_SOURCE_UNAVAILABLE: " + json.dumps(result["omissions"], ensure_ascii=False))
                artifact = result["items"][0]
            basis = "EXPLICIT_FIXED_ROOT_SOURCE"
        else:
            _text(project_id, "project_id", 240, False); _text(object_id, "object_id", 500, False)
            if project is not None:
                draft, node = self._draft(project, object_id)
                if draft["project_id"] != project_id:
                    raise ValueError("FUNCTIONAL_CATALOG_DRAFT_PROJECT_ID_MISMATCH")
                return _effect(artifact_id=node["id"], artifact=self._compact({"revision": 1, **node}),
                               basis="CLIENT_DRAFT_NOT_PERSISTED", context={"project_id": draft["project_id"],
                               "project_revision": draft.get("revision", 0), "currentness": "CLIENT_DRAFT_NOT_PERSISTED", "readonly": True})
            from .store import Store
            project = Store(self.workspace).get(project_id)
            node = next((item for item in project.get("artifacts", []) if item["id"] == object_id), None)
            if node is None:
                raise KeyError("FUNCTIONAL_CATALOG_PROJECT_ARTIFACT_NOT_FOUND")
            # Sync the persisted owner, never register the browser's draft as a
            # canonical artifact by guessing from its display ID.
            self.registry.sync()
            artifact = self._artifact(self.registry._project_identity(project_id, node))
            basis = "PERSISTED_PROJECT_PROJECTION"
        return _effect(artifact_id=artifact["id"], artifact=self._compact(artifact), basis=basis)

    def describe(self, artifact_id, description, expected_revision=0, expected_artifact_revision=None):
        _integer(expected_revision, "expected_revision")
        if type(description) is not dict or set(description) - {"present", "purpose", "future", "generation", "responsibilities", "inputs", "outputs", "compatibility", "tags"}:
            raise ValueError("FUNCTIONAL_CATALOG_DESCRIPTION_OBJECT")
        model = {key: _text(description.get(key, ""), key) for key in ("present", "purpose", "future")}
        for key in ("responsibilities", "inputs", "outputs", "compatibility", "tags"):
            value = description.get(key, [])
            if type(value) is not list or len(value) > 100:
                raise ValueError("FUNCTIONAL_CATALOG_DESCRIPTION_ARRAY: " + key)
            model[key] = [_text(item, key, 4096, False) for item in value]
        generation = description.get("generation", {})
        if type(generation) is not dict or set(generation) - {"number", "predecessor_id", "goal", "acceptance_criteria"}:
            raise ValueError("FUNCTIONAL_CATALOG_GENERATION_OBJECT")
        criteria = generation.get("acceptance_criteria", [])
        if type(criteria) is not list or len(criteria) > 100:
            raise ValueError("FUNCTIONAL_CATALOG_GENERATION_CRITERIA")
        model["generation"] = {"number": _integer(generation.get("number", 1), "generation.number", 1),
                               "predecessor_id": _text(generation.get("predecessor_id", ""), "generation.predecessor_id", 4096),
                               "goal": _text(generation.get("goal", ""), "generation.goal"),
                               "acceptance_criteria": [_text(item, "acceptance_criteria", 4096, False) for item in criteria]}
        if len(json.dumps(model, ensure_ascii=False).encode("utf-8")) > 256 * 1024:
            raise ValueError("FUNCTIONAL_CATALOG_DESCRIPTION_BYTE_LIMIT")
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN IMMEDIATE")
            artifact = self._artifact(artifact_id, db)
            if artifact["kind"] in INTERNAL_KINDS:
                raise ValueError("FUNCTIONAL_CATALOG_DESCRIPTION_TARGET")
            if expected_artifact_revision is not None and _integer(expected_artifact_revision, "expected_artifact_revision", 1) != artifact["revision"]:
                raise ConflictError("FUNCTIONAL_CATALOG_STALE_ARTIFACT_REVISION")
            predecessor = model["generation"]["predecessor_id"]
            if predecessor:
                parent = self._artifact(predecessor, db)
                if parent["kind"] in INTERNAL_KINDS:
                    raise ValueError("FUNCTIONAL_CATALOG_GENERATION_PREDECESSOR")
                model["generation"]["predecessor_id"] = parent["id"]
            identifier = self._profile_id(artifact["id"])
            previous = db.execute("SELECT * FROM artifact_registry_artifacts WHERE id=?", (identifier,)).fetchone()
            if (previous["revision"] if previous else 0) != expected_revision:
                raise ConflictError("FUNCTIONAL_CATALOG_STALE_DESCRIPTION_REVISION")
            if previous and (previous["kind"] != PROFILE_KIND or self.registry._decode(previous)["payload"].get("artifact_id") != artifact["id"]):
                raise IntegrityError("FUNCTIONAL_CATALOG_PROFILE_IDENTITY_MISMATCH")
            if previous and previous["status"] != "ACTIVE":
                raise ConflictError("FUNCTIONAL_CATALOG_PROFILE_NOT_ACTIVE")
            payload = {"artifact_id": artifact["id"], "artifact_revision": artifact["revision"], "artifact_digest": artifact["digest"],
                       **model, "updated_at": now()}
            source_records = {artifact["id"]: artifact}
            for relation in db.execute("SELECT source,target FROM artifact_registry_relations WHERE status='ACTIVE' AND present=1 AND (source=? OR target=?) ORDER BY id LIMIT ?", (artifact["id"], artifact["id"], MAX_RELATIONS)):
                other = relation["target"] if relation["source"] == artifact["id"] else relation["source"]
                row = db.execute("SELECT * FROM artifact_registry_artifacts WHERE id=? AND status='ACTIVE'", (other,)).fetchone()
                if row:
                    source_records[other] = {**self.registry._decode(row), "digest": row["digest"]}
            payload["source_version_vector"] = []
            payload["source_omissions"] = []
            source_bytes = 0
            for candidate in source_records.values():
                reading = self._source(candidate, max_bytes=max(0, MAX_SCAN_BYTES - source_bytes))
                if reading and reading["status"] == "SOURCE_SNAPSHOT":
                    payload["source_version_vector"].append({key: reading[key] for key in ("artifact_id", "path", "source_root", "sha256")})
                    source_bytes += reading["bytes"]
                elif reading:
                    payload["source_omissions"].append({key: reading[key] for key in ("artifact_id", "path", "status")})
            payload["source_observation"] = "SEQUENTIAL_FIXED_ROOT_BYTE_READS_NOT_ATOMIC_REPOSITORY_SNAPSHOT"
            record = self.registry._normalize({"id": identifier, "identity_ref": identifier, "name": "Funkcjonalność · " + artifact["name"],
                         "kind": PROFILE_KIND, "scope": "AS_IS", "modality": "DECLARED", "status": "ACTIVE", "parent_id": artifact["id"],
                         "description": model["present"], "payload": payload,
                         "metadata": {"functional_catalog": {"schema": SCHEMA, "annotation_of": artifact["id"], "execution": "NONE"}}},
                         self.registry._decode(previous) if previous else None)
            self.registry._write(db, record, "manual", "Authored functional description CAS")
            profile = self._profile(artifact, db)
        return _effect(profile=profile, artifact=self._compact(artifact))

    @staticmethod
    def _descriptor(record):
        metadata = record.get("metadata", {})
        payload = record.get("payload", {})
        descriptor = metadata.get("source_workspace", {})
        if not descriptor and type(payload) is dict:
            studio = payload.get("studio_artifact", {})
            studio_meta = studio.get("metadata", {}) if type(studio) is dict else {}
            descriptor = studio_meta.get("source_workspace", {}) if type(studio_meta) is dict else {}
        if not descriptor and type(payload) is dict and payload.get("source_root") and payload.get("path"):
            descriptor = {"path": payload["path"], "source_root": payload["source_root"]}
        if type(descriptor) is not dict or type(descriptor.get("path")) is not str or not descriptor["path"]:
            return None
        if descriptor.get("source_root") is not None and type(descriptor.get("source_root")) is not str:
            return {"path": descriptor["path"], "source_root": "", "namespace_error": "SOURCE_ROOT_NOT_TEXT"}
        if descriptor.get("source_root") and ("\0" in descriptor["source_root"] or len(descriptor["source_root"]) > 4096):
            return {"path": descriptor["path"], "source_root": "", "namespace_error": "SOURCE_ROOT_INVALID_TEXT"}
        return {key: deepcopy(descriptor[key]) for key in ("path", "source_root", "sha256", "fragment", "symbol") if key in descriptor}

    def _source(self, record, frozen=None, max_bytes=MAX_SOURCE_BYTES):
        descriptor = self._descriptor(record)
        if frozen is not None:
            descriptor = {key: frozen.get(key) for key in ("path", "source_root", "sha256")}
        if not descriptor:
            return None
        result = {**descriptor, "artifact_id": record["id"], "declared_sha256": descriptor.get("sha256", ""),
                  "status": "PIN_ONLY", "currentness": "UNKNOWN", "runtime_attested": False}
        if max_bytes <= 0:
            return {**result, "status": "SOURCE_BYTE_BUDGET"}
        if record.get("status", "ACTIVE") != "ACTIVE" and frozen is None:
            return {**result, "status": "ARTIFACT_NOT_ACTIVE"}
        if frozen is not None:
            if not frozen.get("content_ref"):
                return {**result, "status": frozen.get("status", "HISTORICAL_SOURCE_NOT_FROZEN"), "currentness": "PINNED_SNAPSHOT"}
            blob = self._artifact(frozen["content_ref"])
            payload = blob.get("payload", {})
            text = payload.get("content")
            if type(text) is not str or hashlib.sha256(text.encode("utf-8")).hexdigest() != frozen.get("sha256"):
                raise IntegrityError("FUNCTIONAL_CATALOG_HISTORICAL_SOURCE_MISMATCH")
            if len(text.encode("utf-8")) > max_bytes:
                return {**result, "status": "SOURCE_BYTE_BUDGET", "currentness": "PINNED_SNAPSHOT"}
            result.update(status="SOURCE_SNAPSHOT", currentness="PINNED_SNAPSHOT", bytes=len(text.encode("utf-8")), historical=True)
        elif not descriptor.get("source_root"):
            return {**result, "status": "UNRESOLVED_SOURCE_NAMESPACE"}
        elif self.source_root is None or Path(descriptor["source_root"]).resolve() != self.source_root:
            return {**result, "status": "EXTERNAL_PIN_ONLY"}
        else:
            try:
                data = self.boundary._file(descriptor["path"], min(max_bytes, MAX_SOURCE_BYTES))
                text = data.decode("utf-8-sig")
                sha = hashlib.sha256(data).hexdigest()
                result.update(status="SOURCE_SNAPSHOT", sha256=sha, bytes=len(data),
                              currentness="MATCHES_DECLARED_PIN" if sha == descriptor.get("sha256") else "SOURCE_CHANGED")
            except (OSError, UnicodeError, ValueError) as error:
                return {**result, "status": "UNAVAILABLE", "reason": str(error)[:500]}
        syntax = _syntax(text, descriptor["path"])
        result.update(line_count=max(1, len(text.splitlines())), symbols=syntax["symbols"][:300],
                      imports=syntax["imports"][:300], diagnostics=syntax["diagnostics"][:100],
                      structure_qualification="STATIC_SOURCE_DECLARATIONS_NOT_RUNTIME")
        result["structure_truncated"] = any(len(syntax[key]) > 300 for key in ("symbols", "imports"))
        return result

    def _relations(self, artifact, snapshot=None):
        if snapshot is not None:
            records = {item["artifact_id"]: item["artifact"] for item in snapshot["members"]}
            all_edges = [*snapshot.get("relations", []), *snapshot.get("boundary_edges", []), *snapshot.get("candidates", []), *snapshot.get("proposed_edges", [])]
            edges = [edge for edge in all_edges if artifact["id"] in (edge.get("source"), edge.get("target"))]
            truncated = len(edges) > MAX_RELATIONS
        else:
            with connect_workspace(self.workspace) as db:
                rows = db.execute("SELECT * FROM artifact_registry_relations WHERE status='ACTIVE' AND present=1 AND (source=? OR target=?) ORDER BY id LIMIT ?",
                                  (artifact["id"], artifact["id"], MAX_RELATIONS + 1)).fetchall()
                edges = [{**self.registry._decode(row), "digest": row["digest"]} for row in rows]
                truncated = len(edges) > MAX_RELATIONS
                ids = {edge[side] for edge in edges[:MAX_RELATIONS] for side in ("source", "target")}
                records = {}
                for identifier in sorted(ids):
                    row = db.execute("SELECT * FROM artifact_registry_artifacts WHERE id=?", (identifier,)).fetchone()
                    if row:
                        records[identifier] = {**self.registry._decode(row), "digest": row["digest"]}
        items = []
        from .operational_spaces import OperationalSpaces
        for edge in edges[:MAX_RELATIONS]:
            other = edge["target"] if edge["source"] == artifact["id"] else edge["source"]
            items.append({**deepcopy(edge), "direction": "OUT" if edge["source"] == artifact["id"] else "IN",
                          "other_artifact": self._compact(records[other]) if other in records else {"id": other, "name": other, "kind": "BOUNDARY_PIN"},
                          "qualification": OperationalSpaces._edge_class(edge)})
        return {"items": items, "total": len(items), "truncated": truncated}, records

    def _knowledge(self, artifact):
        targets = set()
        for projection in artifact.get("projections", []):
            reference = projection.get("source_ref", {})
            if reference.get("project_id") and reference.get("artifact_id"):
                targets.add((reference["project_id"], reference["artifact_id"]))
        with connect_workspace(self.workspace) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            values = []
            if "knowledge_records" in tables:
                clauses, parameters = ["object_id=?"], [artifact["id"]]
                for project_id, object_id in sorted(targets):
                    clauses.append("(project_id=? AND object_id=?)")
                    parameters.extend([project_id, object_id])
                for row in db.execute("SELECT document,document_digest FROM knowledge_records WHERE kind='description' AND (" + " OR ".join(clauses) + ") ORDER BY id LIMIT 101", parameters):
                    document = json.loads(row["document"])
                    if digest(document) != row["document_digest"]:
                        raise IntegrityError("FUNCTIONAL_CATALOG_KNOWLEDGE_DIGEST_MISMATCH")
                    values.append(document)
        return {"items": values[:100], "total": min(len(values), 100), "truncated": len(values) > 100,
                "owner": "KnowledgeStore", "qualification": "EXISTING_AUTHORED_DESCRIPTIONS"}

    def _documentation(self, artifact, paths):
        items = []
        with connect_workspace(self.workspace) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='documentation_links'").fetchone():
                return items
            rows = db.execute("SELECT d.* FROM documentation_links d JOIN (SELECT id,MAX(revision) revision FROM documentation_links GROUP BY id) h ON d.id=h.id AND d.revision=h.revision ORDER BY d.id LIMIT 5001").fetchall()
            for row in rows[:5000]:
                document = json.loads(row["document"])
                if digest(document) != row["document_digest"]:
                    raise IntegrityError("FUNCTIONAL_CATALOG_DOCUMENTATION_DIGEST_MISMATCH")
                if document.get("artifact_id") == artifact["id"] or document.get("source_path") in paths:
                    items.append({"id": document["id"], "revision": document["revision"], "path": document.get("doc_path"),
                                  "source_path": document.get("source_path"), "qualification": "PINNED_DOCUMENTATION_LINK", "owner": "DocumentationModel"})
        return items[:100]

    @staticmethod
    def _draft(project, identifier):
        from .artifact_core.safety import canonical as safe_json
        from .model import normalize_workspace, validate_workspace
        # Validate the actual supplied frame before selecting a node; a draft
        # is not an instruction to index or overwrite the saved owner frame.
        draft = normalize_workspace(json.loads(safe_json(project, max_bytes=8 * 1024 * 1024, max_nodes=100000, max_depth=64)))
        if any(issue["severity"] == "error" for issue in validate_workspace(draft)):
            raise ValueError("FUNCTIONAL_CATALOG_DRAFT_INVALID")
        matches = [node for node in draft["artifacts"] if identifier in
                   (node["id"], node.get("metadata", {}).get("artifact_registry", {}).get("artifact_id"))]
        if len(matches) != 1:
            raise KeyError("FUNCTIONAL_CATALOG_DRAFT_ARTIFACT_NOT_FOUND_OR_AMBIGUOUS")
        return draft, matches[0]

    def _draft_detail(self, project, artifact_id, expected_revision, perspective):
        draft, node = self._draft(project, artifact_id)
        functional = draft.get("metadata", {}).get("functional_space")
        if functional:
            if not functional.get("snapshot_id") or not functional.get("snapshot_digest"):
                raise ValueError("FUNCTIONAL_CATALOG_DRAFT_SNAPSHOT_PINS_REQUIRED")
            return self._detail(node["id"], expected_revision, perspective, functional["snapshot_id"], functional["snapshot_digest"], discover=False)
        artifact = {"identity_ref": "draft:" + draft["project_id"] + ":" + node["id"], "description": "", "revision": 1, "scope": "CANDIDATE", "modality": "DECLARED", "status": "ACTIVE", **deepcopy(node)}
        artifact["digest"] = digest(node)
        if expected_revision is not None and _integer(expected_revision, "expected_revision", 1) != artifact["revision"]:
            raise ConflictError("FUNCTIONAL_CATALOG_STALE_DRAFT_ARTIFACT_REVISION")
        records = {item["id"]: item for item in draft["artifacts"]}
        all_edges = [edge for edge in draft["relations"] if node["id"] in (edge["source"]["artifact_id"], edge["target"]["artifact_id"])]
        relations = []
        selected_ids = {node["id"]}
        for edge in all_edges[:MAX_RELATIONS]:
            source, target = edge["source"]["artifact_id"], edge["target"]["artifact_id"]
            other = target if source == node["id"] else source
            selected_ids.add(other)
            relations.append({"id": edge["id"], "name": edge.get("name", edge["kind"]), "kind": edge["kind"],
                              "source": source, "target": target, "direction": "OUT" if source == node["id"] else "IN",
                              "other_artifact": self._compact({"revision": 1, **records[other]}),
                              "qualification": "CLIENT_DRAFT_DECLARATION", "description": edge.get("description", "")})
        evidence = {key: [] for key in ("code", "documentation", "tests", "dependencies", "contracts", "gaps")}
        sources, selected_source, source_bytes = [], None, 0
        for identifier in [node["id"], *sorted(selected_ids - {node["id"]})]:
            record = records[identifier]
            # Namespace validation is the same as persisted source analysis.
            # Bare historical paths never inherit the current host root.
            reading = self._source(record, max_bytes=max(0, MAX_SCAN_BYTES - source_bytes))
            if reading:
                sources.append(reading)
                source_bytes += reading.get("bytes", 0)
                if identifier == node["id"]:
                    selected_source = reading
                evidence[self._source_group(reading, record)].append({**reading, "name": record["name"],
                         "basis": "CLIENT_DRAFT_SOURCE_REFERENCE", "execution": "NOT_OBSERVED"})
        evidence["dependencies"] = [{"artifact_id": edge["other_artifact"]["id"], "name": edge["other_artifact"]["name"],
                                      "relation_id": edge["id"], "kind": edge["kind"], "direction": edge["direction"],
                                      "qualification": "CLIENT_DRAFT_DECLARATION", "basis": "CLIENT_DRAFT_RELATION"} for edge in relations]
        evidence["gaps"].append("Analiza dotyczy bieżącej, niezapisanej wersji sceny. Opisy i reguły można przypisać po zapisaniu projektu; nie zmieniono zapisanej tożsamości artefaktu.")
        if not sources:
            evidence["gaps"].append("Brak jawnego powiązania źródła z katalogiem właściciela w bieżącym zakresie.")
        profile = {"id": None, "revision": 0, "artifact_id": node["id"], "artifact_revision": artifact["revision"],
                   "present": node.get("description", ""), "purpose": "", "future": "",
                   "generation": {"number": 1, "predecessor_id": "", "goal": "", "acceptance_criteria": []},
                   **{key: [] for key in ("responsibilities", "inputs", "outputs", "compatibility", "tags")},
                   "currentness": "CLIENT_DRAFT_NOT_PERSISTED", "qualification": "UNSAVED_CLIENT_MODEL"}
        return _effect(artifact=self._compact(artifact), profile=profile, source=selected_source, sources=sources,
                       evidence=evidence, relations={"items": relations, "total": len(relations), "truncated": len(all_edges) > MAX_RELATIONS},
                       memberships={"items": [], "total": 0, "qualification": "DRAFT_NOT_ADMITTED_TO_REGISTRY"},
                       knowledge={"items": [], "total": 0, "owner": "KnowledgeStore", "qualification": "DRAFT_HAS_NO_PERSISTED_DESCRIPTION_TARGET"},
                       perspective=perspective, summary={key: profile[key] for key in ("present", "purpose", "future", "generation")},
                       context={"artifact_id": node["id"], "artifact_revision": artifact["revision"], "artifact_digest": artifact["digest"],
                                "project_id": draft["project_id"], "project_revision": draft.get("revision", 0),
                                "currentness": "CLIENT_DRAFT_NOT_PERSISTED", "readonly": True,
                                "canonical_artifact_id": node.get("metadata", {}).get("artifact_registry", {}).get("artifact_id")},
                       actions=["ANALYZE", "OPEN_RELATED_SOURCE", "SAVE_PROJECT_TO_DESCRIBE"],
                       coverage={"relations_truncated": len(all_edges) > MAX_RELATIONS, "source_count": len(sources),
                                 "dependency_scan": {"scope": "CLIENT_DRAFT_DIRECT_RELATIONS_ONLY", "scanned_files": 0, "scanned_bytes": 0, "truncated": False},
                                 "runtime_attested": False, "qualification": "CLIENT_DRAFT_NOT_PERSISTED", "global_complete": False})

    @staticmethod
    def _source_group(source, record):
        path = source.get("path", "").casefold()
        kind = record.get("kind", "").casefold()
        if path.startswith("tests/") or PurePosixPath(path).name.startswith("test_") or "test" in kind:
            return "tests"
        if path.endswith((".md", ".markdown", ".txt", ".rst")) or "documentation" in kind:
            return "documentation"
        if "contract" in path or "contract" in kind:
            return "contracts"
        return "code"

    def detail(self, artifact_id, expected_revision=None, perspective="AS_IS", snapshot_id=None, snapshot_digest=None, project=None):
        return self._detail(artifact_id, expected_revision, perspective, snapshot_id, snapshot_digest, discover=False, project=project)

    def analyze(self, artifact_id, expected_revision=None, perspective="AS_IS", snapshot_id=None, snapshot_digest=None, project=None):
        return self._detail(artifact_id, expected_revision, perspective, snapshot_id, snapshot_digest, discover=True, project=project)

    def _detail(self, artifact_id, expected_revision, perspective, snapshot_id, snapshot_digest, discover, project=None):
        if perspective not in PERSPECTIVES:
            raise ValueError("FUNCTIONAL_CATALOG_PERSPECTIVE")
        if (snapshot_id is None) != (snapshot_digest is None):
            raise ValueError("FUNCTIONAL_CATALOG_SNAPSHOT_ID_AND_DIGEST_REQUIRED")
        if project is not None and snapshot_id is None:
            return self._draft_detail(project, artifact_id, expected_revision, perspective)
        from .operational_spaces import OperationalSpaces
        spaces = OperationalSpaces(self.workspace, self.source_root)
        snapshot, frozen_sources = None, {}
        if snapshot_id is not None:
            _text(snapshot_digest, "snapshot_digest", 64, False)
            snapshot = spaces.snapshot(snapshot_id)["snapshot"]
            if snapshot["digest"] != snapshot_digest:
                raise ConflictError("FUNCTIONAL_CATALOG_SNAPSHOT_DIGEST_CHANGED")
            member = next((item for item in snapshot["members"] if artifact_id in (item["artifact_id"], item["identity_ref"])), None)
            if member is None:
                raise KeyError("FUNCTIONAL_CATALOG_ARTIFACT_NOT_IN_SNAPSHOT")
            artifact = deepcopy(member["artifact"])
            artifact["digest"] = member["digest"]
            frozen_sources = {item["artifact_id"]: item["source"] for item in snapshot["members"] if item.get("source")}
        else:
            artifact = self._artifact(artifact_id)
        if expected_revision is not None and _integer(expected_revision, "expected_revision", 1) != artifact["revision"]:
            raise ConflictError("FUNCTIONAL_CATALOG_STALE_ARTIFACT_REVISION")
        relations, records = self._relations(artifact, snapshot)
        records[artifact["id"]] = artifact
        profile = self._profile(artifact, verify_sources=snapshot is None)
        source_bytes = 0
        source_files = 0
        def read_source(record):
            nonlocal source_bytes, source_files
            pin = frozen_sources.get(record["id"])
            if snapshot is not None and pin is None:
                descriptor = self._descriptor(record)
                return {**descriptor, "artifact_id": record["id"], "status": "HISTORICAL_SOURCE_NOT_FROZEN", "currentness": "PINNED_SNAPSHOT"} if descriptor else None
            reading = self._source(record, pin, max_bytes=max(0, MAX_SCAN_BYTES - source_bytes) if source_files < MAX_SOURCES else 0)
            if reading and reading.get("status") == "SOURCE_SNAPSHOT":
                source_bytes += reading.get("bytes", 0)
                source_files += 1
            return reading
        source = read_source(artifact)
        evidence = {key: [] for key in ("code", "documentation", "tests", "dependencies", "contracts", "gaps")}
        sources = []
        for identifier in [artifact["id"], *sorted(set(records) - {artifact["id"]})]:
            record = records[identifier]
            # A historical record without archived bytes remains a pin. Never
            # substitute today's bytes from an identical-looking path.
            reading = source if identifier == artifact["id"] else read_source(record)
            if reading:
                sources.append(reading)
                group = self._source_group(reading, record)
                evidence[group].append({**deepcopy(reading), "name": record["name"],
                                        "basis": "SELECTED_SOURCE" if identifier == artifact["id"] else "RELATED_ARTIFACT_SOURCE",
                                        "execution": "NOT_OBSERVED"})
        paths = {item["path"] for item in sources}
        if snapshot is None:
            evidence["documentation"].extend(self._documentation(artifact, paths))
        for edge in relations["items"]:
            evidence["dependencies"].append({"artifact_id": edge["other_artifact"]["id"], "name": edge["other_artifact"]["name"],
                                             "relation_id": edge["id"], "kind": edge["kind"], "direction": edge["direction"],
                                             "qualification": edge["qualification"], "basis": "REGISTERED_RELATION"})
        scan_coverage = {"scanned_files": 0, "scanned_bytes": 0, "truncated": False, "scope": "NOT_REQUESTED"}
        if discover and snapshot is None:
            candidates, scan_coverage = self._static_candidates(sources)
            evidence["dependencies"].extend(candidates)
        elif discover:
            scan_coverage["scope"] = "PINNED_SNAPSHOT_ONLY"
        if not sources:
            evidence["gaps"].append("Nie przypisano źródeł do tego artefaktu ani jego bezpośrednich relacji.")
        if not evidence["tests"]:
            evidence["gaps"].append("Nie ma powiązanych źródeł testów. To nie dowodzi braku testów w projekcie.")
        if not evidence["documentation"]:
            evidence["gaps"].append("Nie ma powiązanej dokumentacji w zarejestrowanym zakresie.")
        for reading in sources:
            if reading["status"] != "SOURCE_SNAPSHOT":
                evidence["gaps"].append(reading.get("path", "") + ": " + reading["status"])
        memberships = spaces.memberships(artifact["id"]) if snapshot is None else {"items": [{"scope_id": snapshot["scope_id"], "functionality_id": snapshot["functionality_id"], "snapshot_id": snapshot["id"], "member": member}], "total": 1, "qualification": "PINNED_SNAPSHOT_MEMBERSHIP"}
        return _effect(artifact=self._compact(artifact), profile=profile, source=source, sources=sources, evidence=evidence,
                       relations=relations, memberships=memberships, knowledge=self._knowledge(artifact), perspective=perspective,
                       summary={"present": profile["present"] or artifact.get("description", ""), "purpose": profile["purpose"],
                                "future": profile["future"], "generation": profile["generation"], "model_status": "AUTHORED" if profile["revision"] else "DESCRIPTION_REQUIRED"},
                       context={"artifact_id": artifact["id"], "artifact_revision": artifact["revision"], "artifact_digest": artifact["digest"],
                                "snapshot_id": snapshot_id, "snapshot_digest": snapshot_digest,
                                "currentness": "PINNED_SNAPSHOT" if snapshot else "CURRENT_REGISTERED_ARTIFACT", "profile_basis": "CURRENT_AUTHORED_ANNOTATION"},
                       actions=["ANALYZE", "DESCRIBE", "MODEL_FUTURE", "MODEL_GENERATION", "DEFINE_COMPATIBILITY_RULE", "OPEN_RELATED_SOURCE"],
                       coverage={"relations_truncated": relations["truncated"], "source_count": len(sources), "source_bytes_read": source_bytes,
                                 "source_byte_limit": MAX_SCAN_BYTES, "source_file_limit": MAX_SOURCES, "dependency_scan": scan_coverage,
                                 "runtime_attested": False, "qualification": "STATIC_SOURCE_AND_DECLARED_RELATIONS", "global_complete": False})

    def _static_candidates(self, selected_sources):
        selected = {item["path"]: item for item in selected_sources if item.get("status") == "SOURCE_SNAPSHOT" and item.get("path", "").endswith(".py")}
        coverage = {"scanned_files": 0, "scanned_bytes": 0, "truncated": False, "scope": "REGISTERED_FIXED_ROOT_PYTHON_SOURCES"}
        if not selected or self.boundary is None:
            return [], coverage
        targets = {path.removesuffix(".py").replace("/", "."): path for path in selected}
        # An exact import/module match is a source candidate. A basename match
        # is deliberately insufficient to merge identity or declare a caller.
        aliases = {module.removeprefix("src."): path for module, path in targets.items() if module.startswith("src.")}
        targets.update(aliases)
        with connect_workspace(self.workspace) as db:
            rows = db.execute("SELECT * FROM artifact_registry_artifacts WHERE status='ACTIVE' ORDER BY id LIMIT ?", (MAX_CATALOG + 1,)).fetchall()
            coverage["truncated"] = len(rows) > MAX_CATALOG
            candidates = []
            seen_paths = set()
            for row in rows[:MAX_CATALOG]:
                record = self.registry._decode(row)
                descriptor = self._descriptor(record)
                if not descriptor or not descriptor.get("path", "").endswith(".py") or descriptor.get("path") in seen_paths:
                    continue
                root = descriptor.get("source_root")
                if not root or Path(root).resolve() != self.source_root:
                    continue
                path = descriptor["path"]
                seen_paths.add(path)
                if coverage["scanned_files"] >= MAX_SOURCES:
                    coverage["truncated"] = True; break
                try:
                    data = self.boundary._file(path, MAX_SOURCE_BYTES)
                    if coverage["scanned_bytes"] + len(data) > MAX_SCAN_BYTES:
                        coverage["truncated"] = True; break
                    text = data.decode("utf-8-sig")
                except (ValueError, OSError, UnicodeError):
                    continue
                coverage["scanned_files"] += 1; coverage["scanned_bytes"] += len(data)
                for imported in _syntax(text, path)["imports"]:
                    module = imported["module"]
                    if imported.get("level"):
                        package = path.removesuffix(".py").split("/")[:-1]
                        up = imported["level"] - 1
                        module = ".".join([*package[:len(package) - up], *module.split(".")]) if up <= len(package) else ""
                    possible = {module, module + "." + imported["name"] if imported.get("name") else module}
                    for target in sorted({targets[value] for value in possible if value in targets}):
                        if path == target:
                            continue
                        candidates.append({"artifact_id": record["id"], "name": record["name"], "path": path, "target_path": target,
                                           "line": imported["line"], "sha256": hashlib.sha256(data).hexdigest(), "kind": "IMPORT_CANDIDATE",
                                           "qualification": "STATIC_CANDIDATE", "basis": "PYTHON_IMPORT_DECLARATION", "execution": "NOT_OBSERVED"})
                        if len(candidates) >= 200:
                            coverage["truncated"] = True
                            return candidates, coverage
        return candidates, coverage
