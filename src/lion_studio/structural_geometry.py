"""Bounded structural layout and measurements, without persistence or execution.

The dependency_layers/v1 profile encodes an observed graph in view coordinates.
X is the longest source-to-target path in the SCC condensation DAG. Y separates
families at the same layer; Z separates weak components. Neither this graph
layer nor a screen angle establishes abstraction, authority or physical units.
Only an explicit apply=True returns changed positions. It never writes files.
"""
from __future__ import annotations

from collections import Counter, deque
from copy import deepcopy
import hashlib
import json
import math

SCHEMA = "lion.structural-layout/v1"
PROFILE = "dependency_layers/v1"
MAX_ARTIFACTS, MAX_RELATIONS = 450, 2000
DEPENDENCY_KINDS = frozenset({"depends_on", "requires", "imports", "import", "calls", "call",
    "dataflow", "precedes", "delegates", "defines", "refines", "realizes", "realized_by",
    "invokes", "exposes", "implements", "uses", "python_import", "python_call"})


def _number(value):
    return type(value) in (int, float) and (type(value) is int or math.isfinite(value))


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _position(record):
    value = record.get("position", [0, 0, 0])
    if not isinstance(value, list) or len(value) != 3 or not all(_number(x) and abs(x) <= 1e9 for x in value):
        raise ValueError("Pozycja wymaga trzech skończonych liczb z zakresu ±1e9.")
    return [float(x) for x in value]


def _endpoint(relation, side):
    value = relation.get(side)
    return value.get("artifact_id") if isinstance(value, dict) else value if isinstance(value, str) else None


def _metadata(record):
    value = record.get("metadata", {})
    if not isinstance(value, dict):
        raise ValueError("metadata musi być obiektem.")
    return value


def _context(record):
    meta = _metadata(record)
    return bool(meta.get("navigation_context") or meta.get("context_only")
                or meta.get("navigation_role") in ("ancestor", "context_boundary"))


def _pinned(record):
    meta = _metadata(record)
    view = meta.get("structural_layout", {})
    return meta.get("geometry_pinned") is True or isinstance(view, dict) and view.get("pinned") is True


def _scc(ids, outgoing):
    """Iterative Kosaraju: deterministic and safe at the node bound."""
    reverse = {key: set() for key in ids}
    for source in ids:
        for target in outgoing[source]:
            reverse[target].add(source)
    visited, order = set(), []
    for start in ids:
        if start in visited:
            continue
        visited.add(start)
        stack = [(start, iter(sorted(outgoing[start])))]
        while stack:
            node, children = stack[-1]
            try:
                child = next(children)
                if child not in visited:
                    visited.add(child)
                    stack.append((child, iter(sorted(outgoing[child]))))
            except StopIteration:
                order.append(node)
                stack.pop()
    visited, groups = set(), []
    for start in reversed(order):
        if start in visited:
            continue
        group, pending = [], [start]
        visited.add(start)
        while pending:
            node = pending.pop()
            group.append(node)
            for child in sorted(reverse[node], reverse=True):
                if child not in visited:
                    visited.add(child)
                    pending.append(child)
        groups.append(sorted(group))
    return sorted(groups, key=lambda group: group[0])


def _hops(start, outgoing):
    result = {start: 0} if start is not None else {}
    pending = deque(result)
    while pending:
        current = pending.popleft()
        for child in sorted(outgoing[current]):
            if child not in result:
                result[child] = result[current] + 1
                pending.append(child)
    return result


def _length(a, b):
    return round(math.dist(a, b), 6)


def _direction(a, b):
    dx, dy, dz = (b[i] - a[i] for i in range(3))
    if dx == dy == dz == 0:
        return {"azimuth_deg": None, "elevation_deg": None, "status": "COINCIDENT"}
    return {"azimuth_deg": round(math.degrees(math.atan2(dy, dx)), 6),
            "elevation_deg": round(math.degrees(math.atan2(dz, math.hypot(dx, dy))), 6),
            "status": "VIEW_DIRECTION"}


def _strength(relation):
    topology = _metadata(relation).get("topology", {})
    value = topology.get("strength") if isinstance(topology, dict) else None
    if isinstance(value, dict) and _number(value.get("value")) and 0 <= value["value"] <= 1 \
            and value.get("unit") in ("normalized", "probability") \
            and isinstance(value.get("meaning"), str) and value["meaning"].strip() \
            and isinstance(value.get("source_ref"), str) and value["source_ref"].strip():
        return {**deepcopy(value), "status": "DECLARED"}
    return {"status": "UNKNOWN", "value": None, "unit": None}


def _abstraction(record):
    topology = _metadata(record).get("topology", {})
    value = topology.get("level") if isinstance(topology, dict) else None
    if isinstance(value, dict) and type(value.get("rank")) is int \
            and isinstance(value.get("frame_ref"), str) and value["frame_ref"].strip() \
            and isinstance(value.get("id"), str) and value["id"].strip():
        return {**deepcopy(value), "status": "DECLARED"}
    return {"status": "UNKNOWN", "rank": None, "frame_ref": None}


def analyze_layout(project, options=None):
    """Return a measured preview or explicitly applied *copy* of a v2 view.

    Options: profile, apply (False), selected_ids (all), focus_id, relation_kinds,
    layer_spacing (8), family_spacing (5), component_spacing (24), respect_pins
    (True). Metadata geometry_pinned=True and navigation_context prevent moves.
    relation_kinds defaults to documented dependency kinds; ['*'] opts into all
    directed relations. The result is not a persistence command or code change.
    """
    if not isinstance(project, dict) or not isinstance(options if options is not None else {}, dict):
        raise ValueError("Projekt i opcje muszą być obiektami.")
    options = deepcopy(options or {})
    allowed = {"profile", "apply", "selected_ids", "focus_id", "relation_kinds",
               "layer_spacing", "family_spacing", "component_spacing", "respect_pins"}
    if set(options) - allowed:
        raise ValueError("Nieznane opcje układu: " + ", ".join(sorted(set(options) - allowed)))
    if options.get("profile", "dependency_layers") not in ("dependency_layers", PROFILE):
        raise ValueError("Dostępny profil: dependency_layers/v1.")
    for key in ("apply", "respect_pins"):
        if key in options and type(options[key]) is not bool:
            raise ValueError(key + " wymaga true albo false.")
    apply = options.get("apply", False)
    respect_pins = options.get("respect_pins", True)
    spaces = {}
    for name, default in (("layer_spacing", 8), ("family_spacing", 5), ("component_spacing", 24)):
        value = options.get(name, default)
        if not _number(value) or not 1 <= value <= 1000:
            raise ValueError(name + " wymaga liczby w zakresie [1,1000].")
        spaces[name] = float(value)
    artifacts, relations = project.get("artifacts"), project.get("relations", [])
    if not isinstance(artifacts, list) or not isinstance(relations, list):
        raise ValueError("artifacts i relations muszą być listami.")
    if len(artifacts) > MAX_ARTIFACTS or len(relations) > MAX_RELATIONS:
        raise ValueError("Układ obsługuje do 450 artefaktów i 2000 relacji w wycinku.")
    by_id = {}
    for record in artifacts:
        if not isinstance(record, dict) or not isinstance(record.get("id"), str) or not record["id"] \
                or record["id"] in by_id:
            raise ValueError("Artefakty wymagają unikalnych niepustych id.")
        _position(record)
        _metadata(record)
        by_id[record["id"]] = record
    ids = sorted(by_id)
    selected = options.get("selected_ids", ids)
    if not isinstance(selected, list) or len(selected) > MAX_ARTIFACTS \
            or any(not isinstance(key, str) or key not in by_id for key in selected):
        raise ValueError("selected_ids musi zawierać istniejące id z tego widoku.")
    selected = set(selected)
    focus = options.get("focus_id", ids[0] if ids else None)
    if focus is not None and (not isinstance(focus, str) or focus not in by_id):
        raise ValueError("focus_id nie istnieje w tym widoku.")
    kinds = options.get("relation_kinds", sorted(DEPENDENCY_KINDS))
    if not isinstance(kinds, list) or len(kinds) > 100 or not kinds \
            or any(not isinstance(k, str) or not k or len(k) > 100 for k in kinds):
        raise ValueError("relation_kinds wymaga od 1 do 100 nazw typów, albo ['*'].")
    kinds = sorted(set(k.lower() for k in kinds))
    if "*" in kinds and kinds != ["*"]:
        raise ValueError("Typ '*' musi być jedynym typem relacji.")
    outgoing, neighbors = {key: set() for key in ids}, {key: set() for key in ids}
    valid, measurable, excluded, invalid, relation_ids = [], [], [], [], set()
    for relation in relations:
        if not isinstance(relation, dict) or not isinstance(relation.get("id"), str) \
                or not relation["id"] or relation["id"] in relation_ids:
            raise ValueError("Relacje wymagają unikalnych niepustych id.")
        relation_ids.add(relation["id"])
        _metadata(relation)
        source, target = _endpoint(relation, "source"), _endpoint(relation, "target")
        if not isinstance(source, str) or not isinstance(target, str) or source not in by_id or target not in by_id:
            invalid.append(relation["id"])
            continue
        kind = relation.get("kind", "")
        if not isinstance(kind, str):
            raise ValueError("Typ relacji musi być tekstem.")
        measurable.append((relation, source, target))
        if kinds != ["*"] and kind.lower() not in kinds:
            excluded.append(relation["id"])
            continue
        valid.append((relation, source, target))
        outgoing[source].add(target)
        neighbors[source].add(target)
        neighbors[target].add(source)
    groups = _scc(ids, outgoing)
    component_of = {key: index for index, group in enumerate(groups) for key in group}
    dag = {i: set() for i in range(len(groups))}
    indegree = {i: 0 for i in dag}
    for source in ids:
        for target in outgoing[source]:
            a, b = component_of[source], component_of[target]
            if a != b and b not in dag[a]:
                dag[a].add(b)
                indegree[b] += 1
    layer = {i: 0 for i in dag}
    queue = deque(sorted(i for i in dag if indegree[i] == 0))
    while queue:
        current = queue.popleft()
        for child in sorted(dag[current]):
            layer[child] = max(layer[child], layer[current] + 1)
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    weak, remaining = [], set(ids)
    for start in ids:
        if start not in remaining:
            continue
        reached = set(_hops(start, neighbors))
        weak.append(sorted(reached))
        remaining -= reached
    # A large SCC must not be drawn as many coincident bodies: its ring radius
    # gives adjacent centres at least family_spacing. Component lanes and slots
    # reserve the ring diameter. This is not a general shape-collision solver.
    radii = {i: spaces["family_spacing"] / (2 * math.sin(math.pi / len(group)))
             if len(group) > 1 else 0.0 for i, group in enumerate(groups)}
    proposed, weak_of = {}, {}
    cluster_z, previous_radius = 0.0, 0.0
    for cluster, members in enumerate(weak):
        cluster_radius = max(radii[component_of[key]] for key in members)
        if cluster:
            cluster_z += previous_radius + cluster_radius + spaces["component_spacing"]
        previous_radius = cluster_radius
        ranks = {}
        for key in members:
            weak_of[key] = cluster
            ranks.setdefault(layer[component_of[key]], []).append(key)
        for rank, rank_members in sorted(ranks.items()):
            component_ids = sorted({component_of[key] for key in rank_members},
                key=lambda i: (str(by_id[groups[i][0]].get("parent_id") or ""), groups[i][0]))
            span = sum(2 * radii[i] for i in component_ids) + spaces["family_spacing"] * (len(component_ids) - 1)
            cursor_y = -span / 2
            for component in component_ids:
                radius = radii[component]
                centre_y = cursor_y + radius
                cursor_y += 2 * radius + spaces["family_spacing"]
                group = groups[component]
                for index, key in enumerate(group):
                    angle = 2 * math.pi * index / len(group)
                    proposed[key] = [round(rank * spaces["layer_spacing"], 6),
                        round(centre_y + radius * math.cos(angle), 6),
                        round(cluster_z + radius * math.sin(angle), 6)]
    directed_hops, undirected_hops = _hops(focus, outgoing), _hops(focus, neighbors)
    incoming_count, outgoing_count, pair_count = Counter(), Counter(), Counter()
    for _, source, target in valid:
        incoming_count[target] += 1
        outgoing_count[source] += 1
        pair_count[(source, target)] += 1
    copied = deepcopy(project)
    current = {key: _position(record) for key, record in by_id.items()}
    moved, blocked, node_metrics = [], [], []
    for record in copied["artifacts"]:
        key = record["id"]
        reason = "CONTEXT" if _context(record) else "PINNED" if respect_pins and _pinned(record) else "NOT_SELECTED" if key not in selected else None
        if apply and reason is None:
            record["position"] = proposed[key][:]
            if current[key] != proposed[key]:
                moved.append(key)
        elif reason:
            blocked.append({"id": key, "reason": reason})
        parent = record.get("parent_id")
        depth, seen, cursor = 0, set(), key
        while cursor in by_id and by_id[cursor].get("parent_id") in by_id and cursor not in seen:
            seen.add(cursor)
            cursor = by_id[cursor]["parent_id"]
            depth += 1
        if cursor in seen:
            depth = None
        component = component_of[key]
        node_metrics.append({"id": key, "layer": layer[component], "scc_id": groups[component][0],
            "scc_size": len(groups[component]), "cyclic": len(groups[component]) > 1 or key in outgoing[key],
            "weak_component": weak_of[key], "family": parent, "containment_depth": depth,
            "abstraction": _abstraction(record), "in_relations": incoming_count[key],
            "out_relations": outgoing_count[key], "distinct_neighbors": len(neighbors[key]),
            "directed_hops_from_focus": directed_hops.get(key),
            "undirected_hops_from_focus": undirected_hops.get(key),
            "position": current[key], "proposed_position": proposed[key],
            "move_distance": _length(current[key], proposed[key]), "move_blocked": reason})
    after = {record["id"]: _position(record) for record in copied["artifacts"]}
    edge_metrics, source_hops = [], {}
    selected_relation_ids = {row[0]["id"] for row in valid}
    all_pair_count = Counter((source, target) for _, source, target in measurable)
    for relation, source, target in sorted(measurable, key=lambda row: row[0]["id"]):
        if source not in source_hops:
            source_hops[source] = _hops(source, outgoing)
        strength = _strength(relation)
        ideal = round(spaces["layer_spacing"] / (1 + strength["value"]), 6) if strength["status"] == "DECLARED" else None
        distance = _length(current[source], current[target])
        edge_metrics.append({"id": relation["id"], "source": source, "target": target,
            "kind": relation.get("kind", ""), "layer_delta": layer[component_of[target]] - layer[component_of[source]],
            "graph_included": relation["id"] in selected_relation_ids,
            "dependency_hops_source_target": source_hops[source].get(target),
            "same_scc": component_of[source] == component_of[target],
            "multiplicity": pair_count[(source, target)],
            "all_type_pair_multiplicity": all_pair_count[(source, target)], "strength": strength,
            "view_distance": distance, "result_distance": _length(after[source], after[target]),
            "proposed_distance": _length(proposed[source], proposed[target]),
            "direction": _direction(current[source], current[target]),
            "result_direction": _direction(after[source], after[target]),
            "proposed_direction": _direction(proposed[source], proposed[target]),
            "ideal_distance": ideal, "distance_residual": round(distance - ideal, 6) if ideal is not None else None,
            "result_distance_residual": round(_length(after[source], after[target]) - ideal, 6) if ideal is not None else None,
            "ideal_basis": "DECLARED_WEIGHT_PROFILE_HEURISTIC" if ideal is not None else "UNKNOWN_WEIGHT",
            "unit": "view_unit", "is_physical_distance": False})
    graph_pin = {"nodes": [{"id": key, "parent_id": by_id[key].get("parent_id"),
                 "abstraction": _abstraction(by_id[key])} for key in ids],
        "relations": [{"id": record["id"], "source": source, "target": target,
            "kind": record.get("kind", ""), "strength": _strength(record)}
            for record, source, target in sorted(valid, key=lambda row: row[0]["id"])], "kinds": kinds}
    geometry_pin = [{"id": key, "position": current[key], "pinned": _pinned(by_id[key]),
                     "context": _context(by_id[key])} for key in ids]
    coverage = {"artifacts": len(ids), "relations_total": len(relations), "relations_used": len(valid),
        "excluded_kind_ids": sorted(excluded), "unresolved_endpoint_ids": sorted(invalid),
        "strong_components": len(groups), "weak_components": len(weak),
        "unreachable_from_focus": sorted(set(ids) - set(directed_hops)),
        "truncated": False, "source_scope": "LOADED_VIEW_ONLY", "max_artifacts": MAX_ARTIFACTS,
        "max_relations": MAX_RELATIONS, "shape_collision_free_claimed": False}
    metadata = copied.setdefault("metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("metadata projektu musi być obiektem.")
    signature = {"schema": SCHEMA, "profile": PROFILE, "status": "APPLIED_TO_COPY" if apply else "PREVIEW",
        "graph_digest": _digest(graph_pin), "geometry_digest": _digest(geometry_pin),
        "focus_id": focus, "relation_kinds": kinds, "spacing": spaces,
        "moved_ids": sorted(moved), "blocked": sorted(blocked, key=lambda row: row["id"]),
        "runtime_effect": "NONE", "source_mutation": False}
    metadata["structural_layout"] = deepcopy(signature)
    return {"schema": SCHEMA, "profile": PROFILE, "status": signature["status"], "project": copied,
        "pins": {"project_id": project.get("project_id"), "revision": project.get("revision"),
                 "graph_digest": signature["graph_digest"], "geometry_digest": signature["geometry_digest"]},
        "proposed_positions": {key: proposed[key] for key in ids},
        "metrics": {"nodes": sorted(node_metrics, key=lambda row: row["id"]), "relations": edge_metrics},
        "coverage": coverage, "legend": {
            "x": "Długość najdłuższej ścieżki source → target w DAG po zwinięciu cykli SCC × layer_spacing.",
            "y": "Kolejność rodzin (parent_id, id) na warstwie; cykl SCC tworzy pierścień w YZ.",
            "z": "Rozdzielenie słabo spójnych składowych i członków cyklu SCC.",
            "layer": "Warstwa grafu zależności; nie jest deklarowanym poziomem abstrakcji.",
            "distance": "Odległość euklidesowa środka brył w view_unit; nie pomiar fizyczny ani dowód siły semantycznej.",
            "angle": "Azymut od +X ku +Y oraz elewacja ku +Z, w stopniach; współbieżne środki: UNKNOWN.",
            "ideal": "Heurystyka profilu: layer_spacing / (1 + jawna siła [0,1]); brak siły z kontekstem: UNKNOWN.",
            "residual": "view_distance − ideal_distance; znak i jednostka dotyczą wyłącznie tego profilu.",
            "coupling": "Liczba wybranych relacji wejścia/wyjścia i ich krotność; nie częstotliwość wykonania.",
            "ownership": "Ręczny układ zmienia się dopiero przez apply=true; przypięcia i kontekst są respektowane.",
            "hop": "Najkrótsza liczba krawędzi od focus_id; null oznacza nieosiągalność w wycinku."}}
