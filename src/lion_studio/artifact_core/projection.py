"""Project readings into the existing Studio v2 model without copying its domain.

The projection has no persistence or execution side effects. Geometry carries
stable face addresses; camera position and rotation never establish meaning.
"""
from __future__ import annotations

import hashlib
import math

from ..model import AXES, FACES, MAX_ARTIFACTS, normalize_workspace, validate_workspace
from .readers import Observation
from .safety import json_copy, pointer, text, type_matches, ReadingError


def artifact_id(identity_ref):
    text(identity_ref, "identity_ref")
    return "artifact:" + hashlib.sha256(identity_ref.encode("utf-8")).hexdigest()[:32]


def _reading(value, registry=None):
    if type(value) is Observation:
        value = value.to_dict()
    record = Observation.from_dict(value, registry=registry).to_dict()
    if record["status"] != "READ":
        raise ReadingError("UNSUPPORTED_PROJECTION", "An unsupported reading cannot be projected as an observed artifact")
    if any(item["code"] == "CONTENT_PIN_MISMATCH" for item in record["diagnostics"]):
        raise ReadingError("STALE_CONTENT_PIN", "Reading content differs from the explicit expected digest")
    return record


def artifactize(reading, *, registry=None):
    """Produce a v2 artifact from one verified reading, with 14 addressed faces.

Unknown parameters have value=None plus an explicit reading_status. A declared
port is a contract description, not an executable provider or an authority.
"""
    record = _reading(reading, registry)
    profile, context = record["profile"]["definition"], record["context"]
    identity = artifact_id(record["identity_ref"])
    parameters = {}
    for name, binding in profile["parameter_bindings"].items():
        known, value = pointer(record["payload"], binding["pointer"])
        typed = known and (value is None or type_matches(value, binding["type"]))
        status = "READ" if typed and value is not None else "OBSERVED_NULL" if typed else "TYPE_MISMATCH" if known else "UNKNOWN"
        parameters[name] = {"type": binding["type"], "value": value if typed else None, "unit": binding["unit"],
            "schema_ref": binding.get("schema_ref", ""), "origin": "EXPLICIT_READING_PROFILE",
            "metadata": {"reading_status": status, "pointer": binding["pointer"],
                         "reading_id": record["reading_id"], "unit_status": "DECLARED" if binding["unit"] else "UNKNOWN"}}
    tiles = []
    for face in FACES:
        role = record["faces"][face]
        ports = []
        for declared in profile["ports"]:
            if declared["face"] != face:
                continue
            parameter = parameters[declared["parameter"]]
            ports.append({"id": declared["id"], "name": declared["id"], "direction": declared["direction"],
                "parameter": declared["parameter"], "type": parameter["type"], "unit": parameter["unit"],
                "schema_ref": declared.get("schema_ref", parameter["schema_ref"]), "capacity": 0,
                "metadata": {"qualification": "DECLARED_CONTRACT_NOT_RUNTIME_BINDING",
                    "contract_ref": declared.get("contract_ref", ""), "reading_profile_digest": record["profile"]["digest"]}})
        tiles.append({"id": "face:" + face, "face": face, "role": role["role"], "label": face,
                      "description": "Explicit reading surface", "ports": ports,
                      "metadata": {"reading_status": role["status"], "pointer": role["pointer"],
                                   "reading_id": record["reading_id"], "meaning_status": "READ_VALUE_NOT_SEMANTIC_VERIFICATION"}})
    sources = json_copy(context.get("sources", []))
    if not sources and record["kind"] == "catalog_node":
        source = record["payload"].get("source")
        if type(source) is dict and source:
            # Keep source provenance as supplied. It is a reference, not a second
            # filesystem read, a fabricated Git revision or a runtime observation.
            sources = [json_copy(source)]
    for source in sources:
        # Catalog v1 allows null for absent locators. Studio v2 represents an
        # unknown textual source field by omission, never the string 'None'.
        for key in ("path", "repo", "ref", "sha256", "status", "pointer"):
            if source.get(key, "") is None:
                source.pop(key, None)
        source["qualification"] = "DECLARED_SOURCE_REFERENCE_NOT_REVALIDATED"
    artifact = {"id": identity, "name": context.get("name") or record["facts"].get("name") or record["identity_ref"],
        "kind": context.get("artifact_kind") or record["facts"].get("object_kind") or "observed_value",
        "revision": 1, "parent_id": None, "description": context.get("description", ""),
        "owner_ref": "", "position": [0, 0, 0], "size": 1, "axes": {**AXES,
            "evidence": "REPRESENTATION_READ", "currentness": "READING_SNAPSHOT", "materialization": "DESIGN"},
        "parameters": parameters, "tiles": tiles, "sources": sources,
        "metadata": {"artifact_core": {"schema": "lion.artifact-projection/v1", "identity_ref": record["identity_ref"],
            "reading_id": record["reading_id"], "content_digest": record["content_digest"],
            "reader": record["reader"], "profile": {key: record["profile"][key] for key in ("id", "version", "digest")},
            "semantic_axes": record["semantic_axes"], "schema_ref": context.get("schema_ref", ""),
            "unit": context.get("unit", ""), "parent_identity_ref": context.get("parent_identity_ref"),
            "qualification": record["qualification"], "runtime_binding": "NOT_BOUND",
            "source_execution": "NONE", "effects": "NONE"}}}
    # Use the established v2 normalizer and validator, never a parallel artifact
    # domain model. Even a trusted adapter must emit well-shaped source records.
    check = normalize_workspace({"project_id": "projection-check", "artifacts": [artifact]})
    errors = [issue for issue in validate_workspace(check) if issue["severity"] == "error"]
    if errors:
        raise ReadingError("ARTIFACT_INVALID", "Projected artifact is invalid: " + ", ".join(sorted({issue["code"] for issue in errors})))
    return check["artifacts"][0]


def project_from_readings(readings, *, project_id, name="Artefakty odczytane", relations=None, registry=None):
    """Create a validated v2 design projection, resolving only explicit parents.

Relations must already be explicit v2 records. No shared word, nearby coordinate
or matching value automatically creates a dataflow or grants a callable port.
"""
    text(project_id, "project_id")
    text(name, "project name")
    if type(readings) not in (list, tuple) or len(readings) > MAX_ARTIFACTS:
        raise ReadingError("READING_LIMIT", "A project accepts at most 500 explicit readings")
    artifacts, identities = [], set()
    for reading in readings:
        artifact = artifactize(reading, registry=registry)
        if artifact["id"] in identities:
            raise ReadingError("DUPLICATE_IDENTITY", "A projection cannot contain duplicate stable object identities")
        identities.add(artifact["id"])
        artifacts.append(artifact)
    for artifact in artifacts:
        parent = artifact["metadata"]["artifact_core"]["parent_identity_ref"]
        if parent is not None:
            parent_id = artifact_id(parent)
            if parent_id not in identities:
                raise ReadingError("MISSING_PARENT", "Explicit parent is absent from this projection")
            artifact["parent_id"] = parent_id
    # A deterministic presentation of a newly created projection. Positions
    # neither infer relationships nor participate in process semantics.
    siblings = {}
    for artifact in artifacts:
        siblings.setdefault(artifact["parent_id"], []).append(artifact)
    for group in siblings.values():
        ordered = sorted(group, key=lambda item: item["id"])
        columns = math.ceil(math.sqrt(len(ordered)))
        rows = math.ceil(len(ordered) / columns)
        for index, artifact in enumerate(ordered):
            artifact["position"] = [3.5 * (index % columns - (columns - 1) / 2),
                                    3.5 * (index // columns - (rows - 1) / 2), 0]
    relation_records = [] if relations is None else json_copy(relations)
    if type(relation_records) is not list:
        raise ReadingError("RELATIONS_SHAPE", "Relations require an explicit array of v2 relation records")
    kinds = {edge.get("kind") for edge in relation_records if type(edge) is dict and type(edge.get("kind")) is str}
    project = normalize_workspace({"schema": "lion.polyhedral.studio/v2", "project_id": project_id,
        "name": name, "revision": 0, "artifacts": artifacts, "relations": relation_records,
        "relation_types": [{"id": kind, "label": kind, "description": "Explicit supplied relation"}
                           for kind in sorted(kinds | {"dataflow", "exposes", "related_to"})],
        "metadata": {"artifact_core": {"schema": "lion.artifact-project/v1", "effects": "NONE",
            "qualification": "DETERMINISTIC_DESIGN_PROJECTION", "identity_basis": "EXPLICIT_IDENTITY_REF",
            "relations_basis": "EXPLICIT_RECORDS_ONLY", "geometry": "truncated-octahedron-14"}}})
    issues = validate_workspace(project)
    errors = [issue for issue in issues if issue["severity"] == "error"]
    if errors:
        raise ReadingError("PROJECT_INVALID", "Projected model is invalid: " + ", ".join(sorted({issue["code"] for issue in errors})))
    project["metadata"]["artifact_core"]["validation_issues"] = issues
    return project
