"""Declarative topology; no coordinates, physical inference, or law execution.

A larger rank denotes a higher abstraction within one explicitly named frame.
Levels do not derive from axes.detail, containment, tile faces, or display layout.
"""
from __future__ import annotations

from copy import deepcopy
import math

LEVEL_RELATIONS = frozenset({"peer", "defines", "realizes", "refines"})
DYNAMICS_MODES = frozenset({"static", "event", "continuous"})
NORMALIZED_STRENGTH_UNITS = frozenset({"normalized", "probability"})


def _issue(code, path, message, severity="error"):
    return {"severity": severity, "code": code, "path": path, "message": message}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _finite_number(value):
    return type(value) is int or type(value) is float and math.isfinite(value)


def _metadata_topology(record):
    if not isinstance(record, dict) or not isinstance(record.get("metadata"), dict):
        return None
    return record["metadata"].get("topology")


def _level(record):
    topology = _metadata_topology(record)
    level = topology.get("level") if isinstance(topology, dict) else None
    return level if isinstance(level, dict) else None


def _valid_level(level):
    return (isinstance(level, dict) and _text(level.get("id")) and
            type(level.get("rank")) is int and _text(level.get("frame_ref")))


def _collection(project, key):
    value = project.get(key, []) if isinstance(project, dict) else []
    return value if isinstance(value, list) else []


def _artifact_map(project):
    # Duplicate/invalid IDs are diagnosed by the workspace validator. Avoid
    # arbitrarily choosing one level for duplicate identities in this view.
    result, duplicates = {}, set()
    for artifact in _collection(project, "artifacts"):
        if not isinstance(artifact, dict) or not _text(artifact.get("id")):
            continue
        identifier = artifact["id"]
        if identifier in result:
            duplicates.add(identifier)
        result[identifier] = artifact
    return {key: value for key, value in result.items() if key not in duplicates}


def _endpoint_id(relation, side):
    endpoint = relation.get(side)
    identifier = endpoint.get("artifact_id") if isinstance(endpoint, dict) else None
    return identifier if _text(identifier) else None


def _comparison(source, target):
    source_level, target_level = _level(source), _level(target)
    if not _valid_level(source_level) or not _valid_level(target_level):
        return "incomparable", "MISSING_OR_INVALID_LEVEL"
    if source_level["frame_ref"] != target_level["frame_ref"]:
        return "incomparable", "DIFFERENT_FRAMES"
    difference = source_level["rank"] - target_level["rank"]
    return ("same" if difference == 0 else "upper" if difference > 0 else "lower"), "DECLARED_RANKS"


def _measurement_issues(value, kind, path):
    if value is None:
        return []
    if not isinstance(value, dict):
        return [_issue("TOPOLOGY_MEASUREMENT_TYPE", path, "Pomiar musi być obiektem lub null (UNKNOWN).")]
    issues = []
    number = value.get("value")
    if number is not None:
        if not _finite_number(number):
            issues.append(_issue("TOPOLOGY_MEASUREMENT_VALUE", path + "/value", "Wartość wymaga skończonej liczby; bool nie jest liczbą."))
        elif number < 0:
            issues.append(_issue("TOPOLOGY_MEASUREMENT_RANGE", path + "/value", "Odległość i siła nie mogą być ujemne."))
        elif kind == "strength" and isinstance(value.get("unit"), str) and value["unit"] in NORMALIZED_STRENGTH_UNITS and number > 1:
            issues.append(_issue("TOPOLOGY_STRENGTH_RANGE", path + "/value", "Siła normalized/probability musi należeć do [0,1]."))
    fields = ("metric", "unit", "method", "source_ref") if kind == "distance" else ("unit", "meaning", "source_ref")
    for field in fields:
        entry = value.get(field)
        if entry is not None and not isinstance(entry, str):
            issues.append(_issue("TOPOLOGY_MEASUREMENT_FIELD", path + "/" + field, "Pole pomiaru musi być tekstem lub null."))
    if number is not None and any(not _text(value.get(field)) for field in fields):
        issues.append(_issue("TOPOLOGY_MEASUREMENT_CONTEXT", path, "Pomiar bez pełnej jednostki, metody/znaczenia i źródła pozostaje UNKNOWN.", "warning"))
    return issues


def _law_present(law):
    return _text(law) or isinstance(law, dict) and bool(law)


def _dynamics_issues(value, path):
    if value is None:
        return []
    if not isinstance(value, dict):
        return [_issue("TOPOLOGY_DYNAMICS_TYPE", path, "Dynamika musi być obiektem lub null (UNKNOWN).")]
    issues = []
    mode = value.get("mode")
    if mode is not None and (not isinstance(mode, str) or mode not in DYNAMICS_MODES):
        issues.append(_issue("TOPOLOGY_DYNAMICS_MODE", path + "/mode", "Tryb: static, event albo continuous."))
    law = value.get("law")
    if law is not None and not isinstance(law, (str, dict)):
        issues.append(_issue("TOPOLOGY_DYNAMICS_LAW", path + "/law", "Prawo jest deklaracją tekstową lub obiektem; nie jest wykonywane."))
    unit = value.get("time_unit")
    if unit is not None and not isinstance(unit, str):
        issues.append(_issue("TOPOLOGY_DYNAMICS_TIME_UNIT", path + "/time_unit", "Jednostka czasu musi być tekstem lub null."))
    if mode in ("event", "continuous") and (not _law_present(law) or not _text(unit)):
        issues.append(_issue("TOPOLOGY_DYNAMICS_CONTEXT", path, "Dynamika event/continuous bez prawa i jednostki czasu pozostaje UNKNOWN.", "warning"))
    return issues


def validate_topology(project) -> list[dict]:
    """Return errors/warnings without mutation, evaluation, or graph execution.

    Optional absent/null topology is unknown, not invalid. Malformed provided
    topology is diagnosed. This supplements, rather than duplicates, validation
    of the workspace's IDs, endpoints, parent links, JSON, and collection limits.
    """
    if not isinstance(project, dict):
        return [_issue("TOPOLOGY_PROJECT_TYPE", "", "Projekt musi być obiektem.")]
    issues = []
    by_id = _artifact_map(project)
    for index, artifact in enumerate(_collection(project, "artifacts")):
        topology = _metadata_topology(artifact)
        path = f"/artifacts/{index}/metadata/topology"
        if topology is None:
            continue
        if not isinstance(topology, dict):
            issues.append(_issue("TOPOLOGY_TYPE", path, "Topologia musi być obiektem lub null."))
            continue
        level = topology.get("level")
        if level is None:
            continue
        if not isinstance(level, dict):
            issues.append(_issue("TOPOLOGY_LEVEL_TYPE", path + "/level", "Poziom wymaga id, rank i frame_ref."))
            continue
        for field in ("id", "frame_ref"):
            if not _text(level.get(field)):
                issues.append(_issue("TOPOLOGY_LEVEL_FIELD", path + "/level/" + field, "Wymagany niepusty tekst."))
        if type(level.get("rank")) is not int:
            issues.append(_issue("TOPOLOGY_LEVEL_RANK", path + "/level/rank", "Rank musi być liczbą całkowitą; bool jest niedozwolony."))
    for index, relation in enumerate(_collection(project, "relations")):
        if not isinstance(relation, dict):
            continue
        topology = _metadata_topology(relation)
        path = f"/relations/{index}/metadata/topology"
        if topology is None:
            continue
        if not isinstance(topology, dict):
            issues.append(_issue("TOPOLOGY_TYPE", path, "Topologia musi być obiektem lub null."))
            continue
        declared = topology.get("level_relation")
        if declared is not None and (not isinstance(declared, str) or declared not in LEVEL_RELATIONS):
            issues.append(_issue("TOPOLOGY_LEVEL_RELATION", path + "/level_relation", "Relacja poziomów: peer, defines, realizes albo refines."))
        comparison, reason = _comparison(by_id.get(_endpoint_id(relation, "source")), by_id.get(_endpoint_id(relation, "target")))
        if declared == "peer" and comparison in ("upper", "lower"):
            issues.append(_issue("TOPOLOGY_PEER_RANK", path + "/level_relation", "Relacja peer łączy różne rank w jednej ramie.", "warning"))
        elif declared == "defines" and comparison in ("same", "lower"):
            issues.append(_issue("TOPOLOGY_DEFINES_DIRECTION", path + "/level_relation", "defines powinno prowadzić z wyższego rank do niższego w jednej ramie.", "warning"))
        if isinstance(declared, str) and declared in LEVEL_RELATIONS:
            if comparison == "incomparable":
                issues.append(_issue("TOPOLOGY_LEVELS_INCOMPARABLE", path + "/level_relation", "Nie można porównać poziomów: " + reason + ".", "warning"))
        for kind in ("distance", "strength"):
            issues.extend(_measurement_issues(topology.get(kind), kind, path + "/" + kind))
        issues.extend(_dynamics_issues(topology.get("dynamics"), path + "/dynamics"))
    return issues


def _measurement_summary(value, kind):
    fields = ("metric", "unit", "method", "source_ref") if kind == "distance" else ("unit", "meaning", "source_ref")
    if not isinstance(value, dict):
        return {"status": "UNKNOWN", "reason": "NOT_PROVIDED" if value is None else "INVALID_DECLARATION"}
    errors = [issue for issue in _measurement_issues(value, kind, "") if issue["severity"] == "error"]
    known = not errors and value.get("value") is not None and all(_text(value.get(field)) for field in fields)
    return {"status": "DECLARED" if known else "UNKNOWN",
            "reason": "EXPLICIT_MEASUREMENT_NOT_VERIFIED" if known else "INVALID_OR_INCOMPLETE_MEASUREMENT",
            "declaration": deepcopy(value)}


def _dynamics_summary(value):
    if not isinstance(value, dict):
        return {"status": "UNKNOWN", "reason": "NOT_PROVIDED" if value is None else "INVALID_DECLARATION"}
    issues = _dynamics_issues(value, "")
    known = not issues and isinstance(value.get("mode"), str) and value["mode"] in DYNAMICS_MODES
    return {"status": "DECLARED" if known else "UNKNOWN",
            "reason": "DECLARATIVE_LAW_NOT_EXECUTED" if known else "INVALID_OR_INCOMPLETE_DYNAMICS",
            "declaration": deepcopy(value)}


def topology_summary(project) -> dict:
    """Describe source relative to target without deriving physics from layout."""
    by_id = _artifact_map(project)
    relationships = []
    for relation in _collection(project, "relations"):
        if not isinstance(relation, dict):
            continue
        source_id, target_id = _endpoint_id(relation, "source"), _endpoint_id(relation, "target")
        source, target = by_id.get(source_id), by_id.get(target_id)
        comparison, reason = _comparison(source, target)
        topology = _metadata_topology(relation)
        topology = topology if isinstance(topology, dict) else {}
        relationships.append({
            "relation_id": relation.get("id"), "source_id": source_id, "target_id": target_id,
            "level_relation": comparison, "comparison_basis": reason,
            "declared_level_relation": deepcopy(topology.get("level_relation")),
            "source_level": deepcopy(_level(source)), "target_level": deepcopy(_level(target)),
            "distance": _measurement_summary(topology.get("distance"), "distance"),
            "strength": _measurement_summary(topology.get("strength"), "strength"),
            "dynamics": _dynamics_summary(topology.get("dynamics")),
        })
    return {"schema": "lion.topology-summary/v1", "rank_convention": "HIGHER_RANK_IS_HIGHER_ABSTRACTION",
            "perspective": "SOURCE_RELATIVE_TO_TARGET", "display_coordinates_used": False,
            "relationships": relationships}
