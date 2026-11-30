"""Compile structured internal CLI addresses from the model, never from source code.

A geometric face is a contract address, not permission to execute. Only explicit
provider_ref bindings to the broker's allowlist become callable. Other ports and
relations remain inspectable descriptions, with stable content fingerprints.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from urllib.parse import quote

from .model import FACES, _json_issues, evaluate_gate, normalize_workspace, validate_workspace

SCHEMA = "lion.core-api-registry/v1"
GEOMETRY_PROFILE = "truncated-octahedron-14"


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _address(*parts):
    return "/".join(quote(str(part), safe="") for part in parts)


def _binding(record):
    metadata = record.get("metadata", {})
    return metadata.get("core_api", {}) if isinstance(metadata, dict) and isinstance(metadata.get("core_api", {}), dict) else {}


def compile_registry(project, providers=None):
    """Return a reproducible registry; the input document is never modified."""
    issues = _json_issues(project)
    if issues or not isinstance(project, dict):
        raise ValueError("CoreAPI project must be bounded JSON")
    document = normalize_workspace(project)
    issues = validate_workspace(document)
    if any(item["severity"] == "error" for item in issues):
        raise ValueError("CORE_PROJECT_INVALID: " + next(item["code"] for item in issues if item["severity"] == "error"))
    if not isinstance(document.get("artifacts"), list) or not isinstance(document.get("relations"), list):
        raise ValueError("CORE_PROJECT_COLLECTIONS_INVALID")
    provider_ids = set(providers or ())
    commands = []
    for artifact in sorted((item for item in document["artifacts"] if isinstance(item, dict)), key=lambda item: str(item.get("id", ""))):
        if not isinstance(artifact, dict):
            continue
        base = _address("artifact", artifact.get("id"))
        commands.append({"id": base, "kind": "artifact", "operation": "core.describe",
                         "artifact_id": artifact.get("id"), "revision": artifact.get("revision"),
                         "name": artifact.get("name"), "description": artifact.get("description", ""),
                         "parent_id": artifact.get("parent_id"), "position": deepcopy(artifact.get("position")),
                         "topology": deepcopy(artifact.get("metadata", {}).get("topology")) if isinstance(artifact.get("metadata"), dict) else None,
                         "callable": True, "effects": "NONE"})
        tiles = artifact.get("tiles", [])
        if not isinstance(tiles, list):
            continue
        for tile in sorted((item for item in tiles if isinstance(item, dict)), key=lambda item: str(item.get("id", ""))):
            ports = tile.get("ports", [])
            if not isinstance(ports, list):
                continue
            for port in sorted((item for item in ports if isinstance(item, dict)), key=lambda item: str(item.get("id", ""))):
                binding = _binding(port) or _binding(tile)
                provider = binding.get("provider_ref") if isinstance(binding.get("provider_ref"), str) else None
                bound = provider in provider_ids
                provider_contract = providers.get(provider, {}).get("contract_ref") if isinstance(providers, dict) and isinstance(providers.get(provider), dict) else None
                contract_matches = bool(binding.get("contract_ref")) and binding.get("contract_ref") == provider_contract
                commands.append({"id": _address("artifact", artifact.get("id"), "face", tile.get("face"), "tile", tile.get("id"), "port", port.get("id")),
                                 "kind": "port", "artifact_id": artifact.get("id"), "revision": artifact.get("revision"),
                                 "face": tile.get("face"), "tile_id": tile.get("id"), "port_id": port.get("id"),
                                 "role": tile.get("role"), "direction": port.get("direction"), "type": port.get("type"),
                                 "schema_ref": port.get("schema_ref", ""), "description": port.get("description", tile.get("description", "")),
                                 "provider_ref": provider, "contract_ref": binding.get("contract_ref", ""),
                                 "input_argument": binding.get("input_argument", "input"),
                                 "callable": bound and contract_matches and tile.get("face") in FACES and port.get("direction") in ("in", "inout"),
                                 "binding_status": "BOUND" if bound and contract_matches else "CONTRACT_MISMATCH" if bound else "NOT_BOUND",
                                 "argument_defaults": deepcopy(binding.get("arguments", {}))})
    for relation in sorted((item for item in document["relations"] if isinstance(item, dict)), key=lambda item: str(item.get("id", ""))):
        if not isinstance(relation, dict):
            continue
        commands.append({"id": _address("relation", relation.get("id")), "kind": "relation",
                         "operation": "core.describe", "relation_id": relation.get("id"),
                         "relation_kind": relation.get("kind"), "source": deepcopy(relation.get("source")),
                         "target": deepcopy(relation.get("target")), "source_revision": relation.get("source_revision"),
                         "target_revision": relation.get("target_revision"), "contract_ref": relation.get("contract_ref", ""),
                         "gate": deepcopy(relation.get("gate")), "callable": True, "effects": "NONE"})
    processes = document.get("metadata", {}).get("evolution_processes", []) if isinstance(document.get("metadata"), dict) else []
    if isinstance(processes, list):
        for process in processes:
            if isinstance(process, dict) and isinstance(process.get("id"), str):
                commands.append({"id": _address("process", process["id"]), "kind": "process",
                                 "provider_ref": "evolution.simulate", "process_id": process["id"],
                                 "callable": "evolution.simulate" in provider_ids,
                                 "argument_defaults": {"process": deepcopy(process)}})
    commands.sort(key=lambda item: item["id"])
    content = {"schema": SCHEMA, "project_id": document.get("project_id"), "revision": document.get("revision"),
               "project_digest": digest(document),
               "geometry_profile": GEOMETRY_PROFILE, "face_roles": list(FACES), "commands": commands,
               "diagnostics": issues}
    content["digest"] = digest(content)
    return content


def resolve_command(project, command_id, providers, *, registry_digest=None, revision=None, relation_id=None):
    registry = compile_registry(project, providers)
    if registry_digest != registry["digest"]:
        raise ValueError("CORE_REGISTRY_STALE: supply the exact registry_digest from list/describe")
    command = next((item for item in registry["commands"] if item["id"] == command_id), None)
    if command is None:
        raise ValueError("CORE_COMMAND_UNKNOWN")
    if not command["callable"]:
        raise ValueError("CORE_PROVIDER_NOT_BOUND")
    if command["kind"] == "port":
        if type(revision) is not int or revision != command["revision"]:
            raise ValueError("CORE_ARTIFACT_STALE")
        errors = [item for item in registry["diagnostics"] if item["severity"] == "error"]
        if errors:
            raise ValueError("CORE_PROJECT_INVALID: " + errors[0]["code"])
        endpoint = {"artifact_id": command["artifact_id"], "tile_id": command["tile_id"], "port_id": command["port_id"]}
        incoming = [item for item in project.get("relations", []) if isinstance(item, dict)
                    and item.get("kind") in ("dataflow", "exposes") and item.get("target") == endpoint]
        if incoming and relation_id is None:
            raise ValueError("CORE_RELATION_REQUIRED: incoming control/dataflow contracts cannot be bypassed")
        if relation_id is not None:
            document = normalize_workspace(project)
            relation = next((item for item in document["relations"] if item.get("id") == relation_id), None)
            if relation is None or relation.get("target") != endpoint:
                raise ValueError("CORE_RELATION_ENDPOINT_MISMATCH")
            if relation.get("kind") not in ("dataflow", "exposes"):
                raise ValueError("CORE_RELATION_NOT_EXECUTABLE")
            if not relation.get("contract_ref") or relation.get("contract_ref") != command["contract_ref"]:
                raise ValueError("CORE_RELATION_CONTRACT_MISMATCH")
            nodes = {item["id"]: item for item in document["artifacts"]}
            for side in ("source", "target"):
                node = nodes.get(relation[side]["artifact_id"], {})
                if relation.get(side + "_revision") != node.get("revision"):
                    raise ValueError("CORE_RELATION_STALE")
            index = document["relations"].index(relation)
            if any(item["code"] == "BOUNDARY_CROSSING" and item["path"] == f"/relations/{index}" for item in registry["diagnostics"]):
                raise ValueError("CORE_BOUNDARY_REQUIRES_EXPLICIT_EXPOSES")
            gate = evaluate_gate(relation.get("gate"), {key: item.get("parameters", {}) for key, item in nodes.items()})
            if gate["state"] != "TRUE":
                raise ValueError("CORE_RELATION_GATE_BLOCKED: " + str(gate["reason"]))
    return command
