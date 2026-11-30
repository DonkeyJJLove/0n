"""Project a bounded, read-only RuntimeBridge observation into ordinary artifacts.

Geometry describes contracts and source-reported relationships. It never starts a
worker, admits a mission or supplies execution authority. Offline design templates
use the same fourteen faces and remain separate from observed runtime identities.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
from urllib.parse import quote
from uuid import uuid4

from .model import FACES, MAX_ARTIFACTS, MAX_RELATIONS, _json_issues, normalize_workspace, validate_workspace

PROJECTION_SCHEMA = "lion.runtime-fleet-projection/v1"
ARTIFACT_SCHEMA = "lion.runtime-artifact/v1"
OWNER = "lion.studio.runtime-fleet"
MAX_SNAPSHOT_BYTES = 8 * 1024 * 1024
MAX_RUNTIME_ENTITIES = 400
ROOT_ID = "runtime:root"

FACE_ROLES = {
    "identity": ("Tożsamość", "runtime_identity"),
    "contract": ("Kontrakty", "typed_contract"),
    "boundary": ("Granica działania", "effect_boundary"),
    "provenance": ("Źródło i obserwacja", "source_provenance"),
    "lifecycle": ("Cykl życia", "reported_lifecycle"),
    "observability": ("Telemetria", "observation"),
    "input": ("Wejście", "typed_request"),
    "output": ("Wyjście", "typed_result"),
    "context": ("Kontekst", "semantic_context"),
    "knowledge": ("Pamięć i dowody", "evidence_reference"),
    "cognition": ("Analiza i propozycja", "model_proposal"),
    "composition": ("Kompozycja", "contained_artifacts"),
    "routing": ("Routing", "independent_broker"),
    "evolution": ("Rozwój", "candidate_evolution"),
}
RELATION_TYPES = (
    ("runtime_assignment", "Zaobserwowane przypisanie", "Źródło zgłasza przypisanie; relacja nie udziela uprawnień."),
    ("runtime_route", "Zaobserwowana trasa", "Źródło zgłasza końce trasy; brak domyślnego wywołania."),
    ("runtime_capability", "Zgłoszona zdolność", "Zdolność zgłoszona przez odczytany endpoint; nie jest nadaniem authority."),
)
_BINDINGS = {
    "runtime.model.invoke": "lion.runtime-model-proposal/v1",
    "model.simulate": "lion.studio.model/simulate-v2",
}


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _text(value, default=""):
    return value if isinstance(value, str) and value.strip() and "\0" not in value else default


def _identity(value):
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return str(value) if str(value).strip() and "\0" not in str(value) else ""
    return ""


def _rid(kind, source_id):
    return "runtime:" + kind + ":" + quote(str(source_id), safe="")


def _parameter(value, type_="string"):
    return {"type": type_, "value": value, "unit": "", "origin": "SOURCE_REPORTED"}


def _port(pid, direction, type_, schema_ref, parameter=""):
    return {"id": pid, "name": pid, "direction": direction, "type": type_, "unit": "",
            "parameter": parameter, "capacity": 0, "schema_ref": schema_ref}


def _shell(aid, kind, name, parent, status, *, designed=False, provider_ref=None):
    request_schema = _BINDINGS.get(provider_ref, "lion.runtime-work-request/v1")
    metadata = {"schema": ARTIFACT_SCHEMA, "geometry_profile": "truncated-octahedron-14",
                "runtime_status": status, "authority_effect": "NONE", "runtime_effect": "NONE",
                "runtime_observed": not designed, "invocation_binding": "NOT_BOUND",
                "independent_broker_required": True}
    node = {"id": aid, "name": name, "kind": kind, "parent_id": parent, "revision": 1,
            "description": "Projektowany artefakt; nie uruchomiono procesu." if designed else
                           "Deskryptor odczytanej obserwacji. Status jest twierdzeniem wskazanego źródła.",
            "owner_ref": "", "position": [0, 0, 0], "size": 1, "parameters": {
                "runtime_status": _parameter(status), "authority_effect": _parameter("NONE")},
            "axes": {"evidence": "DECLARED" if designed else "OBSERVED_SOURCE_REPORT",
                     "materialization": "DESIGN" if designed else "RUNTIME_DESCRIPTOR",
                     "currentness": "UNVERIFIED" if designed else "OBSERVATION_SNAPSHOT_ONLY",
                     "plane": "SEM", "detail": "L2", "temporal": "FUTURE" if designed else "PRESENT",
                     "domain": "runtime"}, "metadata": metadata, "sources": [], "tiles": []}
    for face in FACES:
        label, role = FACE_ROLES[face]
        ports = []
        if face == "contract":
            ports = [_port("manifest", "out", "object", ARTIFACT_SCHEMA)]
        elif face == "input":
            ports = [_port("request", "in", "object", request_schema)]
            if provider_ref:
                ports[0]["metadata"] = {"core_api": {"provider_ref": provider_ref,
                    "contract_ref": _BINDINGS[provider_ref], "input_argument": "request", "arguments": {}}}
                metadata["invocation_binding"] = "EXPLICIT_PROVIDER_REFERENCE"
        elif face == "output":
            ports = [_port("result", "out", "object", "lion.runtime-work-result/v1")]
        elif face == "lifecycle":
            ports = [_port("status", "out", "string", "lion.runtime-status/v1", "runtime_status")]
        elif face == "observability":
            ports = [_port("observation", "out", "object", "lion.studio-runtime-snapshot/v1")]
        elif face == "routing":
            ports = [_port("route", "inout", "object", "lion.hmk9d-semantic-payload/v1")]
        elif face == "context":
            ports = [_port("context", "in", "object", "lion.semantic-context-reference/v1")]
        node["tiles"].append({"id": aid + ":" + face, "face": face, "role": role,
                              "label": label, "description": "", "ports": ports})
    return node


def create_runtime_artifact(kind, *, name=None, artifact_id=None, parent_id=None, provider_ref=None):
    """Create a DESIGNED_OFFLINE drone/worker shell; no source or runtime effects.

    An explicit provider reference describes a CoreAPI binding candidate. The
    broker must still resolve the provider, contract and revision when invoked.
    """
    if kind not in ("logical_drone", "worker"):
        raise ValueError("FLEET_TEMPLATE_KIND: logical_drone or worker required")
    if provider_ref is not None and (not isinstance(provider_ref, str) or provider_ref not in _BINDINGS):
        raise ValueError("FLEET_TEMPLATE_PROVIDER: unsupported provider contract")
    if name is not None and (not _text(name) or len(name) > 200):
        raise ValueError("FLEET_TEMPLATE_NAME: nonempty text up to 200 characters required")
    if artifact_id is not None and (not _text(artifact_id) or artifact_id.startswith("runtime:") or len(artifact_id) > 200):
        raise ValueError("FLEET_TEMPLATE_ID: offline IDs cannot occupy the runtime namespace")
    if parent_id is not None and not _text(parent_id):
        raise ValueError("FLEET_TEMPLATE_PARENT: expected artifact ID")
    aid = artifact_id or "designed:" + kind + ":" + uuid4().hex
    node = _shell(aid, kind, name or ("Dron logiczny" if kind == "logical_drone" else "Worker"),
                  parent_id, "DESIGNED_OFFLINE", designed=True, provider_ref=provider_ref)
    node["metadata"].update(design_status="DESIGNED_OFFLINE", effect_admission="NOT_REQUESTED",
        protocol={"semantic_payload_schema": "lion.hmk9d-semantic-payload/v1",
                  "axes": {key: None for key in "TSREIFAPD"}, "authority_effect": "NONE",
                  "transport_binding": "NOT_BOUND"})
    node["sources"] = [{"path": "studio-template://runtime-artifact/v1/" + kind,
                        "ref": ARTIFACT_SCHEMA, "status": "DESIGN_TEMPLATE", "pointer": "$"}]
    return node


def _project(project):
    if not isinstance(project, dict) or _json_issues(project):
        raise ValueError("FLEET_PROJECT_INVALID: bounded JSON project required")
    result = normalize_workspace(project)
    if "catalog_view" in result["metadata"] and not isinstance(result["metadata"]["catalog_view"], dict):
        raise ValueError("FLEET_CATALOG_VIEW_INVALID")
    errors = [item for item in validate_workspace(result) if item["severity"] == "error"]
    if errors:
        raise ValueError("FLEET_PROJECT_INVALID: " + errors[0]["code"])
    return result


def _catalog_overlay(record, document, *, relation=False):
    """Bind new geometry to the catalog's editable overlay coordinate.

    Source-derived views keep their immutable Git records. A new runtime/design
    object needs its own catalog identity before navigation collects the draft;
    otherwise merge_view invents a different identity and entering it fails.
    Relations acquire catalog_relation_id only after the first catalog merge.
    """
    catalog_id = _text(document.get("metadata", {}).get("catalog_view", {}).get("catalog_id"))
    if not catalog_id:
        return
    metadata = record["metadata"]
    metadata.update(manual_design=True, architecture_catalog_id=catalog_id,
                    navigation_skip_merge=False)
    if relation:
        metadata["navigation_projection"] = "RUNTIME_DESIGN_OVERLAY"
    else:
        metadata.update(catalog_node_id=record["id"], architecture_node_id=record["id"],
                        navigation_role="child", navigation_target_id=record["id"],
                        navigation_context=False)


def add_runtime_artifact(project, kind, *, name=None, provider_ref=None, parent_id=None):
    """Return an independent project with one offline design artifact appended."""
    document = _project(project)
    if parent_id is not None and (not _text(parent_id) or parent_id not in {node["id"] for node in document["artifacts"]}):
        raise ValueError("FLEET_TEMPLATE_PARENT_UNKNOWN")
    if len(document["artifacts"]) >= MAX_ARTIFACTS:
        raise ValueError("FLEET_PROJECT_LIMIT: artifact capacity exceeded")
    node = create_runtime_artifact(kind, name=name, parent_id=parent_id, provider_ref=provider_ref)
    _catalog_overlay(node, document)
    document["artifacts"].append(node)
    document["metadata"]["initial_selection"] = node["id"]
    document["metadata"]["initial_scope"] = parent_id
    return {"project": document, "artifact": deepcopy(node), "summary": {
        "status": "DESIGNED_OFFLINE", "kind": kind, "artifact_id": node["id"],
        "authority_effect": "NONE", "runtime_effect": "NONE"}}


def _managed(record):
    projection = record.get("metadata", {}).get("runtime_projection", {})
    return isinstance(projection, dict) and projection.get("owner") == OWNER


def project_runtime_fleet(project, snapshot):
    """Overlay only source-reported entities and links from RuntimeBridge.

    Stable source IDs map to stable ``runtime:`` IDs. Missing entities are retained
    as missing observations, preserving user references and layout. Counts alone
    never materialize workers. This function only returns JSON; it performs no IO.
    """
    document = _project(project)
    if not isinstance(snapshot, dict) or _json_issues(snapshot):
        raise ValueError("FLEET_SNAPSHOT_INVALID: bounded JSON object required")
    if snapshot.get("schema") != "lion.studio-runtime-snapshot/v1":
        raise ValueError("FLEET_SNAPSHOT_SCHEMA: lion.studio-runtime-snapshot/v1 required")
    encoded = json.dumps(snapshot, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(encoded) > MAX_SNAPSHOT_BYTES:
        raise ValueError("FLEET_SNAPSHOT_LIMIT")
    snapshot_digest = hashlib.sha256(encoded).hexdigest()
    observed_at = _text(snapshot.get("observed_at"), "UNKNOWN")
    status = _text(snapshot.get("status"), "UNKNOWN")
    old_nodes = {node["id"]: node for node in document["artifacts"]}
    old_edges = {edge["id"]: edge for edge in document["relations"]}
    managed_edge_keys = {_text(edge["metadata"]["runtime_projection"].get("stable_relation_key"), edge["id"]): edge
                         for edge in old_edges.values() if _managed(edge)}
    nodes, relations, diagnostics, aliases = {}, {}, [], {}
    source_refs = snapshot.get("source_refs", [])
    if not isinstance(source_refs, list):
        raise ValueError("FLEET_SNAPSHOT_SOURCE_REFS: array required")
    services = snapshot.get("services", {})
    if not isinstance(services, dict):
        raise ValueError("FLEET_SNAPSHOT_SERVICES: object required")

    def source(service, pointer):
        refs = [ref for ref in source_refs if isinstance(ref, dict) and ref.get("service") == service]
        if pointer == "$/mission" or pointer.startswith("$/mission/"):
            matching = next((ref for ref in refs if "process" in _text(ref.get("path"))), {})
        elif pointer.startswith("$/missions/"):
            matching = next((ref for ref in refs if "recent" in _text(ref.get("path"))), {})
        elif pointer.startswith("$/models/"):
            matching = next((ref for ref in refs if "/models" in _text(ref.get("path"))), {})
        elif pointer.startswith("$/services/gateway/state"):
            matching = next((ref for ref in refs if "/api/state" in _text(ref.get("path"))), {})
        else:
            matching = next((ref for ref in refs if _text(ref.get("path")) == "/health"), {})
        endpoint = _text(matching.get("path"), "runtime://" + service)
        return {"path": endpoint, "ref": "snapshot-sha256:" + snapshot_digest,
                "sha256": snapshot_digest, "status": "OBSERVED_SOURCE_REPORT", "pointer": pointer,
                "service": service, "observed_at": _text(matching.get("observed_at"), observed_at),
                "digest_scope": "NORMALIZED_RUNTIMEBRIDGE_SNAPSHOT", "runtime_verified_here": False}

    def add(kind, source_id, record, parent=ROOT_ID, service="mission_control", pointer="$"):
        if not source_id:
            diagnostics.append({"code": "ENTITY_ID_MISSING", "pointer": pointer, "kind": kind})
            return None
        aid = ROOT_ID if kind == "root" else _rid(kind, source_id)
        if aid in nodes:
            diagnostics.append({"code": "DUPLICATE_SOURCE_ID", "pointer": pointer, "artifact_id": aid})
            return aid
        if len(nodes) >= MAX_RUNTIME_ENTITIES:
            raise ValueError("FLEET_ENTITY_LIMIT")
        if aid in old_nodes and not _managed(old_nodes[aid]):
            raise ValueError("FLEET_NAMESPACE_COLLISION: " + aid)
        runtime_status = _text(record.get("status"), _text(record.get("phase"), "UNKNOWN"))
        label = _text(record.get("name"), _text(record.get("title"), _text(record.get("role"), str(source_id))))
        node = _shell(aid, "application" if kind == "root" else kind, label, parent, runtime_status)
        node["sources"] = [source(service, pointer)]
        node["metadata"].update(runtime_record=deepcopy(record), source_id=str(source_id),
            source_service=service, runtime_projection={"schema": PROJECTION_SCHEMA, "owner": OWNER,
                "kind": kind, "source_id": str(source_id), "observed_at": observed_at,
                "snapshot_digest": snapshot_digest, "status": "IN_LATEST_OBSERVATION"},
            semantic9d={"schema": "lion.hmk9d-semantic-payload/v1", "axes": {
                "T": observed_at, "S": service, "R": _text(record.get("role"), kind),
                "E": "SOURCE_REPORTED", "I": str(source_id), "F": "READ_ONLY_OBSERVATION",
                "A": "NONE", "P": parent, "D": "RUNTIME_SNAPSHOT"}, "authority_effect": "NONE"})
        old = old_nodes.get(aid)
        if old:
            for field in ("position", "size"):
                node[field] = deepcopy(old[field])
            node["metadata"]["runtime_projection"]["previous_revision"] = old["revision"]
        _catalog_overlay(node, document)
        nodes[aid] = node
        aliases.setdefault((kind, str(source_id)), aid)
        return aid

    def edge(source_id, target_id, kind, service, pointer, *, record=None):
        if not source_id or not target_id or source_id not in nodes or target_id not in nodes:
            diagnostics.append({"code": "RELATION_ENDPOINT_UNRESOLVED", "pointer": pointer})
            return
        stable_key = "runtime:relation:" + _digest([source_id, target_id, kind])[:24]
        previous = managed_edge_keys.get(stable_key)
        identity = previous["id"] if previous else stable_key
        if identity in old_edges and not _managed(old_edges[identity]):
            raise ValueError("FLEET_NAMESPACE_COLLISION: " + identity)
        if identity in relations:
            return
        result = {"id": identity, "name": dict((x[0], x[1]) for x in RELATION_TYPES).get(kind, kind),
            "kind": kind, "source": {"artifact_id": source_id}, "target": {"artifact_id": target_id},
            "source_revision": 1, "target_revision": 1, "contract_ref": "lion.runtime-observation/v1",
            "description": "Relacja zgłoszona w obserwacji; nie uruchamia przepływu ani działania.",
            "group_id": None, "polarity": "positive", "modality": "source_reported", "critical": False,
            "axes": {"evidence": "OBSERVED_SOURCE_REPORT", "materialization": "RUNTIME_DESCRIPTOR",
                     "currentness": "OBSERVATION_SNAPSHOT_ONLY"}, "bindings": [],
            "gate": {"op": "literal", "value": None}, "sources": [source(service, pointer)],
            "metadata": {"authority_effect": "NONE", "runtime_effect": "NONE", "is_runtime_call": False,
                "runtime_projection": {"schema": PROJECTION_SCHEMA, "owner": OWNER,
                    "snapshot_digest": snapshot_digest, "observed_at": observed_at,
                    "stable_relation_key": stable_key},
                "source_record": deepcopy(record or {})}}
        if previous and _text(previous.get("metadata", {}).get("catalog_relation_id")):
            result["metadata"]["catalog_relation_id"] = previous["metadata"]["catalog_relation_id"]
        _catalog_overlay(result, document, relation=True)
        relations[identity] = result

    add("root", "root", {"name": "LION · runtime federacji", "status": status}, parent=None,
        service="runtime_bridge", pointer="$")
    for service, record in services.items():
        if not isinstance(record, dict):
            raise ValueError("FLEET_SERVICE_RECORD_INVALID")
        record = {key: deepcopy(value) for key, value in record.items() if key not in ("state", "models")}
        record.setdefault("name", service)
        add("model_provider" if service == "local_model" else "service", service,
            record, service=service, pointer="$/services/" + service)

    missions = snapshot.get("missions", [])
    if not isinstance(missions, list):
        raise ValueError("FLEET_MISSIONS_ARRAY_REQUIRED")
    focus = snapshot.get("mission")
    if focus is not None and not isinstance(focus, dict):
        raise ValueError("FLEET_MISSION_OBJECT_REQUIRED")
    focus_id = _identity(snapshot.get("focus_mission_id")) or _identity((focus or {}).get("mission_id")) or _identity((focus or {}).get("id"))
    mission_records = []
    for index, rec in enumerate(missions):
        if not isinstance(rec, dict):
            raise ValueError("FLEET_MISSION_RECORD_INVALID")
        mid = _identity(rec.get("mission_id")) or _identity(rec.get("id"))
        mission_records.append((mid, rec, "$/missions/" + str(index)))
    if focus is not None:
        # Detail wins over a recent-missions summary for the same source identity.
        mission_records = [(mid, rec, pointer) for mid, rec, pointer in mission_records if mid != focus_id]
        mission_records.append((focus_id, focus, "$/mission"))
    for mid, rec, pointer in mission_records:
        compact = {key: deepcopy(value) for key, value in rec.items()
                   if key not in ("logical", "workers", "phases", "model_calls", "fleets")}
        service_id = aliases.get(("service", "mission_control"), ROOT_ID)
        mission_id = add("mission", mid, compact, parent=service_id, pointer=pointer)
        if mission_id:
            edge(service_id, mission_id, "runtime_route", "mission_control", pointer)
        for field, kind, keys in (("fleets", "fleet", ("fleet_id", "id")),
                                  ("logical", "logical_drone", ("logical_id", "id")),
                                  ("workers", "worker", ("pod_uid", "pod_name", "worker_id", "id"))):
            rows = rec.get(field, [])
            if not isinstance(rows, list):
                raise ValueError("FLEET_" + field.upper() + "_ARRAY_REQUIRED")
            for index, row in enumerate(rows):
                if not isinstance(row, dict):
                    raise ValueError("FLEET_ENTITY_RECORD_INVALID")
                raw_id = next((_identity(row.get(key)) for key in keys if _identity(row.get(key))), "")
                scoped_id = str(mid) + "/" + raw_id if raw_id and mid else ""
                aid = add(kind, scoped_id, row, parent=mission_id or service_id,
                          pointer=pointer + "/" + field + "/" + str(index))
                if aid:
                    nodes[aid]["metadata"]["runtime_local_id"] = raw_id
                    aliases[(kind, str(mid) + "/" + raw_id)] = aid
                    edge(mission_id, aid, "runtime_assignment", "mission_control", pointer + "/" + field + "/" + str(index))
        for index, row in enumerate(rec.get("workers", [])):
            raw_worker = next((_identity(row.get(key)) for key in ("pod_uid", "pod_name", "worker_id", "id") if _identity(row.get(key))), "")
            logical = _identity(row.get("logical_id"))
            if logical:
                edge(aliases.get(("logical_drone", str(mid) + "/" + logical)),
                     aliases.get(("worker", str(mid) + "/" + raw_worker)),
                     "runtime_assignment", "mission_control", pointer + "/workers/" + str(index), record={"logical_id": logical})

    gateway = services.get("gateway", {})
    material = gateway.get("state", {}).get("material", {}) if isinstance(gateway.get("state"), dict) else {}
    processes = material.get("rows", []) if isinstance(material, dict) else []
    if not isinstance(processes, list):
        raise ValueError("FLEET_MATERIAL_ROWS_ARRAY_REQUIRED")
    for index, record in enumerate(processes):
        if not isinstance(record, dict):
            raise ValueError("FLEET_MATERIAL_RECORD_INVALID")
        raw_id = next((_identity(record.get(key)) for key in ("drone_id", "runtime_identity", "id", "worker_id", "logical_id", "pid", "name") if _identity(record.get(key))), "")
        aid = add("material_process", raw_id, record,
                  parent=aliases.get(("service", "gateway"), ROOT_ID), service="gateway",
                  pointer="$/services/gateway/state/material/rows/" + str(index))
        if aid:
            nodes[aid]["metadata"]["runtime_class"] = "GATEWAY_MATERIAL_PROCESS_NOT_KUBERNETES_WORKER"

    models = snapshot.get("models", [])
    if not isinstance(models, list):
        raise ValueError("FLEET_MODELS_ARRAY_REQUIRED")
    for index, record in enumerate(models):
        if not isinstance(record, dict):
            raise ValueError("FLEET_MODEL_RECORD_INVALID")
        raw_id = _identity(record.get("id")) or _identity(record.get("model"))
        parent = aliases.get(("model_provider", "local_model"), ROOT_ID)
        aid = add("model", raw_id, record, parent=parent, service="local_model", pointer="$/models/" + str(index))
        if aid:
            edge(parent, aid, "runtime_capability", "local_model", "$/models/" + str(index))

    # A new snapshot can become smaller without invalidating manual links. Retained
    # rows cease to assert current presence and remain inspectable historical data.
    missing = []
    for aid, old in old_nodes.items():
        if _managed(old) and aid not in nodes:
            node = deepcopy(old)
            node["metadata"]["runtime_projection"].update(status="NOT_IN_LATEST_SNAPSHOT",
                latest_observed_at=observed_at, latest_snapshot_digest=snapshot_digest)
            node["metadata"]["runtime_status"] = "NOT_IN_LATEST_SNAPSHOT"
            node["parameters"]["runtime_status"]["value"] = "NOT_IN_LATEST_SNAPSHOT"
            node["axes"]["currentness"] = "MISSING_IN_LATEST_OBSERVATION"
            nodes[aid] = node
            missing.append(aid)
    if len(nodes) + sum(not _managed(node) for node in old_nodes.values()) > MAX_ARTIFACTS:
        raise ValueError("FLEET_PROJECT_LIMIT: artifact capacity exceeded")
    for aid, node in nodes.items():
        old = old_nodes.get(aid)
        if not old:
            continue
        candidate = deepcopy(node)
        candidate["revision"] = old["revision"]
        # This helper-only bookkeeping must not force a new revision by itself.
        candidate["metadata"]["runtime_projection"].pop("previous_revision", None)
        baseline = deepcopy(old)
        baseline["metadata"]["runtime_projection"].pop("previous_revision", None)
        node["metadata"]["runtime_projection"].pop("previous_revision", None)
        node["revision"] = old["revision"] if candidate == baseline else old["revision"] + 1
    for relation in relations.values():
        for side in ("source", "target"):
            relation[side + "_revision"] = nodes[relation[side]["artifact_id"]]["revision"]
    # A source-reported edge can also be referenced by a manual group. Retain a
    # vanished observation as stale instead of leaving such references dangling.
    missing_relations = []
    for identity, old in old_edges.items():
        if _managed(old) and identity not in relations:
            relation = deepcopy(old)
            relation["axes"]["currentness"] = "MISSING_IN_LATEST_OBSERVATION"
            relation["metadata"]["runtime_projection"].update(status="NOT_IN_LATEST_SNAPSHOT",
                latest_observed_at=observed_at, latest_snapshot_digest=snapshot_digest)
            for side in ("source", "target"):
                endpoint = relation[side]["artifact_id"]
                if endpoint in nodes:
                    relation[side + "_revision"] = nodes[endpoint]["revision"]
            relations[identity] = relation
            missing_relations.append(identity)
    preserved_edges = [edge for edge in document["relations"] if not _managed(edge)]
    if len(preserved_edges) + len(relations) > MAX_RELATIONS:
        raise ValueError("FLEET_PROJECT_LIMIT: relation capacity exceeded")
    document["artifacts"] = [node for node in document["artifacts"] if not _managed(node)] + list(nodes.values())
    document["relations"] = preserved_edges + list(relations.values())
    existing_types = {item["id"] for item in document["relation_types"]}
    document["relation_types"].extend({"id": kind, "label": label, "description": description}
        for kind, label, description in RELATION_TYPES if kind not in existing_types)
    document["metadata"]["runtime_projection"] = {"schema": PROJECTION_SCHEMA,
        "snapshot_digest": snapshot_digest, "observed_at": observed_at, "status": status,
        "authority_effect": "NONE", "runtime_effect": "NONE", "missing_ids": missing}
    document["metadata"].update(initial_scope=ROOT_ID, initial_selection=ROOT_ID)
    # A stable initial ring places siblings independently inside each scope. The
    # next projection retains every existing coordinate and therefore manual work.
    children = {}
    for node in nodes.values():
        children.setdefault(node["parent_id"], []).append(node)
    for peers in children.values():
        for index, node in enumerate(peers):
            if node["id"] not in old_nodes and len(peers) > 1:
                angle = 2 * math.pi * index / len(peers)
                node["position"] = [round(6 * math.cos(angle), 4), round(6 * math.sin(angle), 4), 0]
    errors = [item for item in validate_workspace(document) if item["severity"] == "error"]
    if errors:
        raise ValueError("FLEET_PROJECTION_INVALID: " + errors[0]["code"])
    counts = {}
    for node in nodes.values():
        if node["id"] not in missing:
            kind = node["metadata"]["runtime_projection"]["kind"]
            counts[kind] = counts.get(kind, 0) + 1
    return {"project": document, "summary": {"schema": PROJECTION_SCHEMA, "status": "PROJECTED",
        "runtime_status": status, "snapshot_digest": snapshot_digest, "observed_at": observed_at,
        "artifact_count": len(nodes), "relation_count": len(relations), "counts": counts,
        "missing_ids": missing, "missing_relation_ids": missing_relations, "diagnostics": diagnostics, "authority_effect": "NONE", "runtime_effect": "NONE"}}
