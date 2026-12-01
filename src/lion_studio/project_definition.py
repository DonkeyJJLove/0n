"""Portable, inert project geometry and relationships. Operational data stays local."""
from __future__ import annotations

import re
from copy import deepcopy
from uuid import NAMESPACE_URL, uuid5

from . import model
from .store import ConflictError, canonical, digest

SCHEMA = "lion.project-definition/v1"
# Portable descriptions are deliberately separate from private metadata, sources,
# parameters, expressions, bindings, adapter settings and operational history.
TOP = ("project_id", "name")
NODE = ("id", "name", "kind", "description", "parent_id", "revision", "position", "size")
EDGE = ("id", "name", "kind", "description", "source_revision", "target_revision",
        "group_id", "polarity", "modality", "critical")
ENDPOINT = ("artifact_id", "tile_id", "port_id")
TILE = ("id", "face", "role", "label", "description")
PORT = ("id", "name", "direction", "type", "unit", "capacity")
GROUP = ("id", "name", "description", "artifact_ids", "relation_ids")
TYPE = ("id", "label", "description")
_UNPUBLISHABLE = re.compile(
    r"(?:[a-zA-Z]:[\\/]|\\\\|(?:^|[\s\x22'(=])/(?!/)[A-Za-z0-9._-]|://|"
    r"\b(?:AKIA[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9]{16,}|sk-[A-Za-z0-9_-]{16,})\b|"
    r"-----BEGIN [^-]*PRIVATE KEY|\b(?:password|passwd|secret|token|api[_-]?key)\s*[:=]\s*\S+)", re.I)


def _pick(record, keys):
    result = {}
    for key in keys:
        if key not in record:
            continue
        value = record[key]
        if key == "position":
            valid = isinstance(value, list) and len(value) == 3 and all(type(n) in (float, int) for n in value)
        elif key in ("artifact_ids", "relation_ids"):
            valid = isinstance(value, list) and all(isinstance(item, str) for item in value)
        elif key in ("size", "capacity"):
            valid = type(value) in (int, float)
        elif key in ("revision", "source_revision", "target_revision"):
            valid = type(value) is int or (value is None and key != "revision")
        elif key == "critical":
            valid = type(value) is bool
        else:
            valid = isinstance(value, str) or (value is None and key in ("parent_id", "group_id", "tile_id", "port_id"))
        if not valid:
            raise ValueError(f"Niewłaściwy typ jawnego pola definicji: {key}")
        result[key] = deepcopy(value)
    return result


def _sorted(records):
    return sorted(records, key=lambda row: row["id"])


def _public_leaf(value):
    if isinstance(value, str) and _UNPUBLISHABLE.search(value):
        raise ValueError("Definicja zawiera lokalną ścieżkę lub dane dostępu w jawnym polu. Popraw to pole przed eksportem.")
    if isinstance(value, list):
        for item in value:
            _public_leaf(item)
    if isinstance(value, dict):
        for item in value.values():
            _public_leaf(item)


def export_definition(project):
    if project.get("schema") == "lion.polyhedral.mosaic.candidate.v1":
        original_id = project.get("project_id")
        legacy_digest = digest(project)
        project = model.migrate_workspace(project)
        project["project_id"] = original_id or str(uuid5(NAMESPACE_URL, "lion:mosaic:r1:" + legacy_digest))
    doc = model.normalize_workspace(project)
    for row in [doc, *doc["artifacts"], *doc["relations"], *doc["groups"]]:
        flags = row.get("metadata") or {}
        if flags.get("private") is True or flags.get("local_only") is True or any(
                str(flags.get(k, "")).casefold() in {"private", "local_only", "confidential"}
                for k in ("visibility", "classification", "privacy")):
            raise ValueError("Projekt zawiera element oznaczony jako prywatny. Wybierz publiczną definicję.")
    out = _pick(doc, TOP)
    out["artifacts"] = []
    for node in _sorted(doc["artifacts"]):
        portable = _pick(node, NODE)
        portable["tiles"] = []
        for tile in _sorted(node["tiles"]):
            t = _pick(tile, TILE)
            t["ports"] = [_pick(port, PORT) for port in _sorted(tile["ports"])]
            portable["tiles"].append(t)
        out["artifacts"].append(portable)
    out["relations"] = []
    for edge in _sorted(doc["relations"]):
        portable = _pick(edge, EDGE)
        for side in ("source", "target"):
            portable[side] = _pick(edge[side], ENDPOINT)
        out["relations"].append(portable)
    out["relation_types"] = [_pick(row, TYPE) for row in _sorted(doc["relation_types"])]
    out["groups"] = [_pick(row, GROUP) for row in _sorted(doc["groups"])]
    for group in out["groups"]:
        group["artifact_ids"].sort()
        group["relation_ids"].sort()
    _public_leaf(out)
    return {"schema": SCHEMA, "project": out}


def _merge_records(old, public, *, nested=None):
    """Update an explicit public projection without replacing kept local metadata."""
    by_id = {row["id"]: row for row in old}
    result = []
    for row in public:
        merged = deepcopy(by_id.get(row["id"], {}))
        for key, value in row.items():
            if nested and key == nested[0]:
                merged[key] = _merge_records(merged.get(key, []), value, nested=nested[1:] or None)
            else:
                merged[key] = deepcopy(value)
        result.append(merged)
    return result


def import_definition(store, definition, expected_revision):
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("Podaj oczekiwaną rewizję (0 przy pierwszym imporcie).")
    if not isinstance(definition, dict) or definition.get("schema") != SCHEMA or not isinstance(definition.get("project"), dict):
        raise ValueError("Nieobsługiwany schemat przenośnej definicji.")
    public = definition["project"]
    issues = model.validate_workspace(public)
    if any(issue["severity"] == "error" for issue in issues):
        raise ValueError("Definicja niepoprawna: " + ", ".join(issue["code"] for issue in issues if issue["severity"] == "error")[:500])
    if canonical(definition) != canonical(export_definition(public)):
        raise ValueError("Nieznane, brakujące lub niekanoniczne pola publicznej definicji.")
    pid = public["project_id"]
    try:
        current = store.get(pid)
    except KeyError:
        current = None
    if (current["revision"] if current else 0) != expected_revision:
        raise ConflictError("Tożsamość projektu lub oczekiwana rewizja jest już zajęta.")
    if current and canonical(export_definition(current)) == canonical(definition):
        return {"project": current, "status": "UNCHANGED"}
    doc = deepcopy(current or {})
    doc.update(_pick(public, TOP))
    doc["artifacts"] = _merge_records(doc.get("artifacts", []), public["artifacts"], nested=("tiles", "ports"))
    for key in ("relations", "groups", "relation_types"):
        doc[key] = _merge_records(doc.get(key, []), public[key])
    doc = model.normalize_workspace(doc)
    errors = [x["code"] for x in model.validate_workspace(doc) if x["severity"] == "error"]
    if errors:
        raise ValueError("Kolizja z lokalnymi powiązaniami: " + ", ".join(errors)[:500])
    persisted = store.save(doc, expected_revision, reason="Import przenośnej definicji projektu",
                           create=current is None, operation="import_definition")
    return {"project": persisted, "status": "UPDATED" if current else "CREATED"}
