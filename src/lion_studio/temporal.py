"""Bounded, pure earliest-time analysis of explicitly declared dependencies.

This is a design calculation, not a scheduler or a clock. Containment, display
coordinates, semantic relation kinds and file order never create time edges.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from fractions import Fraction
import heapq
import math

from .model import MAX_ARTIFACTS, MAX_RELATIONS, _json_issues, evaluate_gate, normalize_workspace

UNITS = {"ms": 0.001, "s": 1.0, "min": 60.0, "h": 3600.0}
KINDS = frozenset({"FS", "SS", "FF", "SF"})
ASSUMPTIONS = [
    "Analiza deklaracji projektu; nie uruchamia zadań ani brokerów.",
    "Wspólne zero scenariusza; wynik w sekundach, starty nieujemne.",
    "Bramki korzystają z zapisanych parametrów, bez poprzedzającej symulacji dataflow.",
    "Brak modelu zasobów, kalendarzy i niepewności czasu; cykle nie są rozwiązywane.",
    "Zawieranie, poziom abstrakcji i położenie 3D nie dodają zależności czasu.",
    "COMPLETE nie potwierdza wykonalności zasobowej ani dataflow; deklarowane zależności czasu mogą przekraczać granice zawierania.",
]


def _issue(code, path, message, severity="error"):
    return {"severity": severity, "code": code, "path": path, "message": message}


def _timing(record):
    metadata = record.get("metadata") if isinstance(record, dict) else None
    return metadata.get("timing") if isinstance(metadata, dict) else None


def _seconds(value, unit):
    """Return finite seconds, or raise on arithmetic outside the float range."""
    answer = float(value) * UNITS[unit]
    if not math.isfinite(answer):
        raise OverflowError("Time conversion is not finite")
    return answer


def _value_issues(value, unit, path, nonnegative=True):
    if value is None:
        return []
    if type(value) not in (int, float) or type(value) is float and not math.isfinite(value):
        return [_issue("TIMING_VALUE", path, "Wymagana skończona liczba lub null; bool nie jest liczbą.")]
    if nonnegative and value < 0:
        return [_issue("TIMING_RANGE", path, "Czas zadania nie może być ujemny.")]
    if isinstance(unit, str) and unit in UNITS:
        try:
            _seconds(value, unit)
        except (OverflowError, ValueError):
            return [_issue("TIMING_OVERFLOW", path, "Wartość po przeliczeniu na sekundy przekracza zakres obliczeń.")]
    return []


def validate_timing(project):
    """Validate optional timing declarations without modifying the document.

    Absent/null timing is not a task/dependency. An object with absent duration
    is a task of unknown duration. Unit is always explicit, even for UNKNOWN.
    Workspace identity, ports and gates remain the base validator's concern.
    """
    safety = _json_issues(project)
    if safety:
        return safety
    if not isinstance(project, dict):
        return [_issue("TIMING_PROJECT_TYPE", "", "Projekt musi być obiektem.")]
    issues = []
    collections = {}
    for key, limit in (("artifacts", MAX_ARTIFACTS), ("relations", MAX_RELATIONS)):
        records = project.get(key, [])
        if not isinstance(records, list):
            issues.append(_issue("TIMING_COLLECTION", "/" + key, "Wymagana tablica."))
            records = []
        if len(records) > limit:
            return [_issue("TIMING_LIMIT", "/" + key, "Przekroczono limit lokalnej analizy czasu.")]
        collections[key] = records
    identities = {n.get("id") for n in collections["artifacts"]
                  if isinstance(n, dict) and isinstance(n.get("id"), str)}
    for collection in ("artifacts", "relations"):
        for index, record in enumerate(collections[collection]):
            path = f"/{collection}/{index}/metadata/timing"
            if not isinstance(record, dict):
                issues.append(_issue("TIMING_RECORD", f"/{collection}/{index}", "Wymagany obiekt."))
                continue
            timing = _timing(record)
            if timing is None:
                continue
            if not isinstance(timing, dict):
                issues.append(_issue("TIMING_TYPE", path, "Timing musi być obiektem albo null."))
                continue
            unit = timing.get("unit")
            if not isinstance(unit, str) or unit not in UNITS:
                issues.append(_issue("TIMING_UNIT", path + "/unit", "Wymagana jawna jednostka: ms, s, min albo h."))
            for field in ("description", "source_ref"):
                if field in timing and not isinstance(timing[field], str):
                    issues.append(_issue("TIMING_TEXT", path + "/" + field, "Wymagany tekst."))
            if collection == "artifacts":
                for field, default in (("duration", None), ("release", 0), ("deadline", None)):
                    issues.extend(_value_issues(timing.get(field, default), unit, path + "/" + field))
            else:
                if not isinstance(timing.get("kind"), str) or timing["kind"] not in KINDS:
                    issues.append(_issue("TIMING_KIND", path + "/kind", "Rodzaj zależności: FS, SS, FF albo SF."))
                issues.extend(_value_issues(timing.get("lag", 0), unit, path + "/lag", nonnegative=False))
                for side in ("source", "target"):
                    endpoint = record.get(side)
                    identifier = endpoint.get("artifact_id") if isinstance(endpoint, dict) else None
                    if not isinstance(identifier, str) or identifier not in identities:
                        issues.append(_issue("TIMING_ENDPOINT", f"/{collection}/{index}/{side}", "Zależność czasu wymaga istniejącego artefaktu."))
    return issues


def _cycles(identities, adjacency):
    """Iterative Kosaraju: only SCC members are cycles, not their descendants."""
    visited, finish, reverse = set(), [], defaultdict(list)
    for source in identities:
        for target in adjacency[source]:
            reverse[target].append(source)
    for first in sorted(identities):
        if first in visited:
            continue
        visited.add(first)
        stack = [(first, iter(sorted(adjacency[first])))]
        while stack:
            source, neighbors = stack[-1]
            target = next(neighbors, None)
            if target is None:
                finish.append(source)
                stack.pop()
            elif target not in visited:
                visited.add(target)
                stack.append((target, iter(sorted(adjacency[target]))))
    visited, cyclic, component_of = set(), set(), {}
    for first in reversed(finish):
        if first in visited:
            continue
        component, stack = [], [first]
        visited.add(first)
        while stack:
            source = stack.pop()
            component.append(source)
            for target in reverse[source]:
                if target not in visited:
                    visited.add(target)
                    stack.append(target)
        if len(component) > 1 or first in adjacency[first]:
            cyclic.update(component)
            label = min(component)
            component_of.update({identity: label for identity in component})
    return cyclic, component_of


def _overrides(request, nodes):
    if request is None:
        request = {}
    safe = _json_issues(request)
    if safe:
        return {}, safe
    if not isinstance(request, dict):
        return {}, [_issue("TIMING_REQUEST", "", "Scenariusz musi być obiektem.")]
    declarations = request.get("duration_overrides", {})
    if not isinstance(declarations, dict):
        return {}, [_issue("TIMING_OVERRIDES", "/duration_overrides", "duration_overrides musi być obiektem.")]
    if len(declarations) > MAX_ARTIFACTS:
        return {}, [_issue("TIMING_LIMIT", "/duration_overrides", "Przekroczono limit zmian scenariusza.")]
    issues = []
    for identity, override in declarations.items():
        path = "/duration_overrides/" + identity
        if identity not in nodes or not isinstance(_timing(nodes[identity]), dict):
            issues.append(_issue("TIMING_OVERRIDE_TARGET", path, "Zmiana wymaga istniejącego zadania z jawnym timing."))
        if not isinstance(override, dict):
            issues.append(_issue("TIMING_OVERRIDE_TYPE", path, "Zmiana wymaga obiektu value/unit."))
            continue
        unit = override.get("unit")
        if not isinstance(unit, str) or unit not in UNITS:
            issues.append(_issue("TIMING_UNIT", path + "/unit", "Wymagana jawna jednostka: ms, s, min albo h."))
        if "value" not in override:
            issues.append(_issue("TIMING_OVERRIDE_VALUE", path + "/value", "Wymagane value; null oznacza UNKNOWN."))
        else:
            issues.extend(_value_issues(override["value"], unit, path + "/value"))
    return (deepcopy(declarations) if not issues else {}), issues


def analyze_schedule(project, request=None):
    """Find deterministic nonnegative earliest starts in the declared DAG.

    Unknown durations may leave known starts: SS/SF consume a predecessor's
    start, FS/FF consume its finish. False gates and stale revisions block the
    required dependency rather than deleting it. Cycles are intentionally not
    solved, including feasible systems of cyclic difference constraints.
    """
    # Local import keeps validate_workspace -> validate_timing acyclic.
    from .model import validate_workspace

    diagnostics = validate_workspace(project)
    result = {"status": "INVALID", "unit": "s", "makespan": None,
              "tasks": [], "relations": [], "diagnostics": diagnostics,
              "assumptions": list(ASSUMPTIONS), "scenario": {"duration_overrides": {}}}
    if any(item["severity"] == "error" for item in diagnostics):
        return result
    document = normalize_workspace(project)
    nodes = {node["id"]: node for node in document["artifacts"]}
    overrides, errors = _overrides(request, nodes)
    diagnostics.extend(errors)
    if errors:
        return result
    result["scenario"]["duration_overrides"] = {key: overrides[key] for key in sorted(overrides)}
    edges = sorted((edge for edge in document["relations"] if isinstance(_timing(edge), dict)), key=lambda edge: edge["id"])
    identities = {key for key, node in nodes.items() if isinstance(_timing(node), dict)}
    adjacency, incoming = defaultdict(list), defaultdict(list)
    for edge in edges:
        source, target = edge["source"]["artifact_id"], edge["target"]["artifact_id"]
        identities.update((source, target))
        adjacency[source].append(target)
        incoming[target].append(edge)
    if not identities:
        result["status"] = "EMPTY"
        return result
    tasks, releases = {}, {}
    for identity in sorted(identities):
        timing = _timing(nodes[identity])
        duration = release = deadline = None
        reasons = []
        if isinstance(timing, dict):
            raw_duration, duration_unit = timing.get("duration"), timing["unit"]
            if identity in overrides:
                raw_duration, duration_unit = overrides[identity]["value"], overrides[identity]["unit"]
            duration = None if raw_duration is None else _seconds(raw_duration, duration_unit)
            raw_release = timing.get("release", 0)
            release = None if raw_release is None else _seconds(raw_release, timing["unit"])
            deadline = None if timing.get("deadline") is None else _seconds(timing["deadline"], timing["unit"])
            if duration is None:
                reasons.append("UNKNOWN_DURATION")
            if release is None:
                reasons.append("UNKNOWN_RELEASE")
        else:
            reasons.append("MISSING_TIMING")
        tasks[identity] = {"artifact_id": identity, "name": nodes[identity]["name"], "status": "UNKNOWN",
                           "start": None, "finish": None, "duration": duration, "waiting": None,
                           "deadline": deadline, "deadline_missed": None, "drivers": [], "reasons": reasons}
        releases[identity] = release
    cyclic, component_of = _cycles(identities, adjacency)
    for identity in sorted(cyclic):
        tasks[identity]["status"] = "CYCLE"
        tasks[identity]["reasons"].append("TEMPORAL_CYCLE")
        diagnostics.append(_issue("TEMPORAL_CYCLE", "/tasks/" + identity,
                                  "Cykliczny układ ograniczeń czasu nie jest rozwiązywany.", "warning"))
    values = {identity: nodes[identity]["parameters"] for identity in nodes}
    edge_results = {}
    for edge in edges:
        timing = _timing(edge)
        source, target = edge["source"]["artifact_id"], edge["target"]["artifact_id"]
        lag = None if timing.get("lag", 0) is None else _seconds(timing.get("lag", 0), timing["unit"])
        status, reason = "SCHEDULED", "CONSTRAINT_READY"
        if source in cyclic and target in cyclic and component_of[source] == component_of[target]:
            status, reason = "CYCLE", "TEMPORAL_CYCLE"
        elif any(type(edge.get(side + "_revision")) is not int or edge.get(side + "_revision") != nodes[edge[side]["artifact_id"]]["revision"] for side in ("source", "target")):
            status, reason = "BLOCKED", "STALE_REVISION"
        else:
            gate = evaluate_gate(edge["gate"], values)
            if gate["state"] != "TRUE":
                status, reason = ("BLOCKED" if gate["state"] == "FALSE" else "UNKNOWN"), "GATE_" + gate["state"]
            elif lag is None:
                status, reason = "UNKNOWN", "UNKNOWN_LAG"
        edge_results[edge["id"]] = {"relation_id": edge["id"], "kind": timing["kind"],
                                    "status": status, "lag_seconds": lag, "reason": reason}
    # Removing SCC nodes only from the evaluation order lets their descendants
    # be visited and explicitly blocked instead of mislabelling them as cycles.
    indegree = {identity: sum(edge["source"]["artifact_id"] not in cyclic for edge in incoming[identity])
                for identity in identities if identity not in cyclic}
    ready = [identity for identity, count in indegree.items() if count == 0]
    heapq.heapify(ready)
    while ready:
        identity = heapq.heappop(ready)
        task = tasks[identity]
        release = releases[identity]
        candidates = []
        blocked, unknown = False, release is None
        for edge in incoming[identity]:
            relation = edge_results[edge["id"]]
            source_task = tasks[edge["source"]["artifact_id"]]
            if relation["status"] == "SCHEDULED":
                if source_task["status"] in ("BLOCKED", "CYCLE"):
                    relation.update(status="BLOCKED", reason="PREDECESSOR_" + source_task["status"])
                else:
                    source_time = source_task["finish" if relation["kind"][0] == "F" else "start"]
                    target_duration = task["duration"] if relation["kind"][1] == "F" else 0
                    if source_time is None or target_duration is None:
                        relation.update(status="UNKNOWN", reason="UNKNOWN_REQUIRED_TIME")
                    else:
                        # Sum the three finite float values exactly. A negative
                        # lower bound, even below the float range, cannot bind
                        # a nonnegative start and is deliberately not converted.
                        try:
                            exact = Fraction(source_time) + Fraction(relation["lag_seconds"]) - Fraction(target_duration)
                            constraint = float(exact) if exact >= 0 else None
                            if constraint is not None and not math.isfinite(constraint):
                                raise OverflowError("Nonfinite constraint")
                        except (OverflowError, ValueError):
                            relation.update(status="BLOCKED", reason="TIMING_OVERFLOW")
                            diagnostics.append(_issue("TIMING_OVERFLOW", "/relations/" + edge["id"],
                                                      "Obliczenie ograniczenia przekracza zakres liczbowy.", "warning"))
                        else:
                            if constraint is not None:
                                candidates.append((constraint, edge["id"]))
                            relation["reason"] = "CONSTRAINT_EVALUATED"
            if relation["status"] == "BLOCKED":
                blocked = True
                task["reasons"].append(relation["reason"] + ":" + edge["id"])
            elif relation["status"] in ("UNKNOWN", "CYCLE"):
                unknown = True
                task["reasons"].append(relation["reason"] + ":" + edge["id"])
        if blocked:
            task["status"] = "BLOCKED"
        elif not unknown:
            start = max([0.0, release] + [value for value, _ in candidates])
            task["start"] = start
            task["waiting"] = start - release
            task["drivers"] = sorted(rid for value, rid in candidates if value == start)
            if task["duration"] is not None:
                finish = start + task["duration"]
                if not math.isfinite(finish):
                    task.update(status="BLOCKED", start=None, finish=None, waiting=None, drivers=[])
                    task["reasons"].append("TIMING_OVERFLOW")
                    diagnostics.append(_issue("TIMING_OVERFLOW", "/tasks/" + identity,
                                              "Obliczenie końca zadania przekracza zakres liczbowy.", "warning"))
                else:
                    task.update(status="SCHEDULED", finish=finish)
                    if task["deadline"] is not None:
                        task["deadline_missed"] = finish > task["deadline"]
        for target in adjacency[identity]:
            if target in indegree:
                indegree[target] -= 1
                if indegree[target] == 0:
                    heapq.heappush(ready, target)
    # Edges entering a cycle were intentionally never evaluated above.
    for edge in edges:
        if edge["target"]["artifact_id"] in cyclic and edge_results[edge["id"]]["status"] == "SCHEDULED":
            edge_results[edge["id"]].update(status="CYCLE", reason="TARGET_CYCLE")
    for task in tasks.values():
        task["reasons"] = sorted(set(task["reasons"]))
    result["tasks"] = [tasks[identity] for identity in sorted(tasks)]
    result["relations"] = [edge_results[identity] for identity in sorted(edge_results)]
    complete = all(task["status"] == "SCHEDULED" for task in tasks.values())
    result["status"] = "COMPLETE" if complete else "PARTIAL"
    if complete:
        result["makespan"] = max(task["finish"] for task in tasks.values())
    return result
