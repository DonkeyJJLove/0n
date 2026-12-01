"""Finite read–candidate–falsification–plan–readback design experiments.

This module only computes immutable JSON. A selected candidate is not an
authorization or an executed code change. A submitted readback is declared
evidence; a simulated readback is explicitly synthetic. Neither starts workers,
loads source modules, changes a repository, or promotes criteria to a norm.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy

from .model import _json_issues, evaluate_gate, normalize_workspace, validate_workspace
from .store import canonical, changes, digest
from .variants import compare_variants, SUPPORTED, FALSIFIED, UNKNOWN

SCHEMA = "lion.artifact-evolution/v1"
MAX_BYTES = 16 * 1024 * 1024
MAX_GENERATIONS = 16
MAX_READINGS = 500
PROJECT_COLLECTIONS = ("artifacts", "relations", "groups", "relation_types")


def _bounded(value):
    if _json_issues(value):
        raise ValueError("EVOLUTION_JSON_INVALID: wymagany ograniczony, skończony JSON")
    if len(canonical(value).encode("utf-8")) > MAX_BYTES:
        raise ValueError("EVOLUTION_SIZE_LIMIT")


def _text(value, field):
    if not isinstance(value, str) or not value.strip() or "\0" in value or len(value) > 1000:
        raise ValueError(field + ": wymagany niepusty tekst do 1000 znaków")
    return value


def _readings(values):
    from .artifact_core import Observation
    if not isinstance(values, list) or len(values) > MAX_READINGS:
        raise ValueError("READINGS_LIMIT: wymagana tablica do 500 odczytów")
    result = {}
    for value in values:
        reading = Observation.from_dict(value.to_dict() if isinstance(value, Observation) else value).to_dict()
        identity = reading["identity_ref"]
        if identity in result:
            raise ValueError("DUPLICATE_READING_IDENTITY: " + identity)
        result[identity] = reading
    _bounded(list(result.values()))
    return result


def reconcile_readings(previous, current):
    """Join verified readings by stable object identity, never list position/time.

    A different reading profile or reader is reported even if the payload did not
    change. ``context.expected_previous_reading_id`` is an optional exact
    predecessor pin. Its mismatch is STALE, not a fresh observation of a change.
    """
    old, new = _readings(previous), _readings(current)
    records = []
    for identity in sorted(old.keys() | new.keys()):
        before, after = old.get(identity), new.get(identity)
        reasons = []
        context = after.get("context", {}) if after else {}
        same_reading = bool(before and after and before["reading_id"] == after["reading_id"])
        stale = bool(after and ((context.get("expected_previous_reading_id") is not None and
                               context["expected_previous_reading_id"] != (before or {}).get("reading_id") and
                               not same_reading) or
                              (context.get("expected_content_digest") is not None and
                               context["expected_content_digest"] != after.get("content_digest"))))
        if before and after:
            for field in ("schema", "kind", "content_digest", "profile", "reader", "status", "context"):
                if before.get(field) != after.get(field):
                    reasons.append(field)
        state = "STALE" if stale else "ADDED" if before is None else "REMOVED" if after is None else "CHANGED" if reasons else "UNCHANGED"
        records.append({"identity_ref": identity, "state": state, "changed_fields": reasons,
                        "before_reading_id": before.get("reading_id") if before else None,
                        "after_reading_id": after.get("reading_id") if after else None,
                        "before_content_digest": before.get("content_digest") if before else None,
                        "after_content_digest": after.get("content_digest") if after else None,
                        "evidence_state": "ABSENT_FROM_SUPPLIED_FRAME" if after is None else "UNKNOWN" if after.get("status") != "READ" else "DECLARED_READBACK"})
    result = {"schema": "lion.reading-reconciliation/v1", "qualification": "DESIGN_ANALYSIS", "runtime_effect": "NONE",
              "absence_interpretation": "FRAME_ABSENCE_NOT_SOURCE_DELETION",
              "previous_digest": digest([old[k] for k in sorted(old)]),
              "current_digest": digest([new[k] for k in sorted(new)]), "records": records,
              "counts": {key.lower(): sum(row["state"] == key for row in records)
                         for key in ("ADDED", "CHANGED", "REMOVED", "STALE", "UNCHANGED")}}
    result["reconciliation_digest"] = digest(result)
    return result


def _project_projection(project):
    """Semantic design projection; known presentation fields cannot affect it."""
    out = normalize_workspace(project)
    out.pop("revision", None)
    for key in ("camera", "scene", "view_state"):
        out.get("metadata", {}).pop(key, None)
    for node in out["artifacts"]:
        for key in ("position", "size"):
            node.pop(key, None)
        node["metadata"].pop("view_rotation", None)
        for tile in node["tiles"]:
            tile.pop("label", None)
            tile["ports"].sort(key=lambda item: item["id"])
        node["tiles"].sort(key=lambda item: item["id"])
    for field in PROJECT_COLLECTIONS:
        out[field].sort(key=lambda item: item["id"])
    return out


def _project_delta(before, after):
    old, new = _project_projection(before), _project_projection(after)
    result = {"before_semantic_digest": digest(old), "after_semantic_digest": digest(new)}
    if result["before_semantic_digest"] == result["after_semantic_digest"]:
        return {**result, "records": [], "changed_objects": 0, "semantic_changed": False}
    records = []
    for field in PROJECT_COLLECTIONS:
        a, b = {x["id"]: x for x in old[field]}, {x["id"]: x for x in new[field]}
        for identity in sorted(a.keys() | b.keys()):
            fields = changes(a.get(identity), b.get(identity), exact_json=True)
            if fields:
                records.append({"collection": field, "id": identity,
                                "state": "ADDED" if identity not in a else "REMOVED" if identity not in b else "CHANGED",
                                "fields": fields})
    # The project owns the frame, metadata and additional top-level properties.
    # Count it once, independently of the objects in the four collections.
    project_fields = changes({k: v for k, v in old.items() if k not in PROJECT_COLLECTIONS},
                             {k: v for k, v in new.items() if k not in PROJECT_COLLECTIONS},
                             exact_json=True)
    if project_fields:
        records.append({"collection": "project", "id": old["project_id"],
                        "state": "CHANGED", "fields": project_fields})
    result.update(records=records, changed_objects=len(records), semantic_changed=bool(records))
    return result


def _components(nodes, edges):
    """Deterministic iterative Kosaraju, including isolated nodes."""
    forward, reverse = {n: [] for n in nodes}, {n: [] for n in nodes}
    for source, target in edges:
        forward[source].append(target)
        reverse[target].append(source)
    for graph in (forward, reverse):
        for key in graph:
            graph[key] = sorted(set(graph[key]))
    seen, order = set(), []
    for start in sorted(nodes):
        if start in seen:
            continue
        stack = [(start, False)]
        while stack:
            node, done = stack.pop()
            if done:
                order.append(node)
            elif node not in seen:
                seen.add(node)
                stack.append((node, True))
                stack.extend((child, False) for child in reversed(forward[node]) if child not in seen)
    components, seen = [], set()
    for start in reversed(order):
        if start in seen:
            continue
        members, stack = [], [start]
        seen.add(start)
        while stack:
            node = stack.pop()
            members.append(node)
            for child in reverse[node]:
                if child not in seen:
                    seen.add(child)
                    stack.append(child)
        components.append(sorted(members))
    return sorted(components)


def compile_process(project, feedback_bounds=None):
    """Compile explicit typed dataflow/exposes edges to finite design batches.

    Containment and semantic relationships remain descriptive. FALSE gates make
    edges inactive; UNKNOWN gates, stale endpoint pins and unbounded feedback
    stop scheduling. This compilation does not invoke the bound providers.
    """
    _bounded(project)
    if feedback_bounds is None:
        feedback_bounds = {}
    if not isinstance(feedback_bounds, dict) or len(feedback_bounds) > 2000:
        raise ValueError("feedback_bounds wymaga mapy relation_id → limit")
    for key, value in feedback_bounds.items():
        _text(key, "feedback_bounds.id")
        if type(value) is not int or not 1 <= value <= 100:
            raise ValueError("feedback_bounds: limit 1..100")
    diagnostics = validate_workspace(project)
    result = {"schema": "lion.artifact-process/v1", "qualification": "DESIGN_COMPILATION", "runtime_effect": "NONE",
              "project_digest": digest(project), "status": "INVALID", "diagnostics": diagnostics,
              "edges": [], "schedule": [], "feedback_bounds": deepcopy(feedback_bounds)}
    if any(item["severity"] == "error" for item in diagnostics):
        result["process_digest"] = digest(result)
        return result
    document = normalize_workspace(project)
    nodes = {node["id"]: node for node in document["artifacts"]}
    values = {key: value["parameters"] for key, value in nodes.items()}
    port_index = {(node["id"], tile["id"], port["id"]): port for node in nodes.values()
                  for tile in node["tiles"] for port in tile["ports"]}
    executable = sorted((edge for edge in document["relations"] if edge["kind"] in ("dataflow", "exposes")), key=lambda edge: edge["id"])
    active, blocked = [], []
    known_ids = {edge["id"] for edge in executable}
    if set(feedback_bounds) - known_ids:
        raise ValueError("feedback_bounds wskazuje nieistniejącą relację przepływu")
    for edge in executable:
        pins = all(type(edge.get(side + "_revision")) is int and edge[side + "_revision"] == nodes[edge[side]["artifact_id"]]["revision"]
                   for side in ("source", "target"))
        gate = evaluate_gate(edge["gate"], values)
        state = "STALE" if not pins else "UNKNOWN" if not edge["bindings"] else gate["state"]
        ports = {side: port_index[(edge[side]["artifact_id"], edge[side]["tile_id"], edge[side]["port_id"])]
                 for side in ("source", "target")}
        if state == "TRUE" and any(port["type"] == "any" or not port["schema_ref"] for port in ports.values()):
            state = "UNKNOWN_PORT_CONTRACT"
        if state == "TRUE" and edge["kind"] == "dataflow" and nodes[edge["source"]["artifact_id"]]["parent_id"] != nodes[edge["target"]["artifact_id"]]["parent_id"]:
            state = "BOUNDARY_CROSSING"
        entry = {"relation_id": edge["id"], "kind": edge["kind"], "state": state, "gate": gate,
                 "source": deepcopy(edge["source"]), "target": deepcopy(edge["target"]),
                 "contract_ref": edge["contract_ref"], "bindings": deepcopy(edge["bindings"]),
                 "ports": deepcopy(ports)}
        result["edges"].append(entry)
        if state == "TRUE":
            active.append(edge)
        elif state != "FALSE":
            blocked.append({"relation_id": edge["id"], "reason": state})
    result["descriptive_relation_ids"] = sorted(edge["id"] for edge in document["relations"] if edge["kind"] not in ("dataflow", "exposes"))
    result["blocked"] = blocked
    writers = defaultdict(list)
    for edge in active:
        for binding in edge["bindings"]:
            writers[(edge["target"]["artifact_id"], binding["target_parameter"])].append(edge["id"])
    for (identity, parameter), ids in sorted(writers.items()):
        if len(ids) > 1:
            blocked.append({"artifact_id": identity, "parameter": parameter, "relation_ids": sorted(ids), "reason": "COMPETING_WRITERS"})
    pairs = [(edge["source"]["artifact_id"], edge["target"]["artifact_id"]) for edge in active]
    connected = {item for pair in pairs for item in pair}
    components = _components(connected, pairs)
    memberships = {node: index for index, members in enumerate(components) for node in members}
    dag, indegree, local_edges = defaultdict(set), {i: 0 for i in range(len(components))}, defaultdict(list)
    for edge in active:
        source, target = memberships[edge["source"]["artifact_id"]], memberships[edge["target"]["artifact_id"]]
        if source == target:
            local_edges[source].append(edge["id"])
        elif target not in dag[source]:
            dag[source].add(target)
            indegree[target] += 1
    cyclic = {i for i, members in enumerate(components) if len(members) > 1 or any(s == t == members[0] for s, t in pairs)}
    for index in sorted(cyclic):
        missing = sorted(set(local_edges[index]) - set(feedback_bounds))
        if missing:
            blocked.append({"artifact_ids": components[index], "relation_ids": missing, "reason": "UNBOUNDED_FEEDBACK"})
    if not blocked:
        pending = sorted(i for i, degree in indegree.items() if degree == 0)
        while pending:
            level, following = [], []
            for index in pending:
                edge_ids = sorted(local_edges[index])
                level.append({"artifact_ids": components[index], "feedback": index in cyclic,
                              "relation_ids": edge_ids, "iterations": max((feedback_bounds[e] for e in edge_ids), default=1),
                              "incoming_relation_ids": sorted(edge["id"] for edge in active if edge["target"]["artifact_id"] in components[index] and edge["source"]["artifact_id"] not in components[index]),
                              "outgoing_relation_ids": sorted(edge["id"] for edge in active if edge["source"]["artifact_id"] in components[index] and edge["target"]["artifact_id"] not in components[index]),
                              "relation_iteration_limits": {e: feedback_bounds[e] for e in edge_ids if e in feedback_bounds}})
                for target in sorted(dag[index]):
                    indegree[target] -= 1
                    if indegree[target] == 0:
                        following.append(target)
            result["schedule"].append(level)
            pending = sorted(following)
    result["status"] = "BLOCKED" if blocked else "READY" if active else "NO_ACTIVE_RELATIONS" if executable else "NO_EXECUTABLE_RELATIONS"
    result["execution_semantics"] = "Bounded design schedule only; each feedback edge retains its own declared iteration limit."
    result["process_digest"] = digest(result)
    return result


def _materialize_readings(readings, template):
    from .artifact_core import project_from_readings
    _readings(readings)  # Reject duplicate identity or unverified raw reading.
    return project_from_readings(readings, project_id=template["project_id"], name=template.get("name", "Odczyt artefaktów"))


def _blocked_readings(readings):
    return [{"identity_ref": item["identity_ref"], "reading_id": item["reading_id"],
             "reason": "UNSUPPORTED_READING" if item["status"] != "READ" else "STALE_CONTENT_PIN"}
            for item in _readings(readings).values() if item["status"] != "READ" or
            item.get("context", {}).get("expected_content_digest", item["content_digest"]) != item["content_digest"]]


def evolve(request):
    """Run at most 16 deterministic candidate generations against pinned criteria.

    Input accepts explicit generation candidates (``project``, ``readings`` or a
    configured numeric ``algorithm``), or a top-level algorithm repeated up to
    ``generation_limit``. ``readback_mode=provided`` stops at an explicit plan
    unless that generation contains a matching supplied readback. The opt-in
    ``simulated`` mode uses a synthetic copy, clearly marked in every proof.
    """
    _bounded(request)
    allowed = {"base_project", "base_readings", "project_id", "name", "criteria", "expected_criteria_digest",
               "generation_limit", "generations", "algorithm", "readback_mode", "selection", "feedback_bounds"}
    if not isinstance(request, dict) or set(request) - allowed:
        raise ValueError("EVOLUTION_REQUEST_FIELDS")
    if ("base_project" in request) == ("base_readings" in request):
        raise ValueError("Wymagane dokładnie jedno base_project albo base_readings")
    supplied_frames = request.get("generations", [])
    if "generations" in request and not isinstance(supplied_frames, list):
        raise ValueError("EVOLUTION_GENERATIONS_INVALID")
    limit = request.get("generation_limit", len(supplied_frames) or 1)
    if type(limit) is not int or not 1 <= limit <= MAX_GENERATIONS:
        raise ValueError("EVOLUTION_GENERATION_LIMIT: 1..16")
    mode, selection = request.get("readback_mode", "provided"), request.get("selection", "first_supported")
    if mode not in ("provided", "simulated") or selection not in ("first_supported", "smallest_delta"):
        raise ValueError("EVOLUTION_POLICY_INVALID")
    frames = request.get("generations")
    if frames is None:
        if "algorithm" not in request:
            raise ValueError("Wymagane generations albo konfigurowalny algorithm")
        frames = [{"candidates": [{"id": "algorithm", "algorithm": request["algorithm"]}]} for _ in range(limit)]
    if not isinstance(frames, list) or not 1 <= len(frames) <= limit or "algorithm" in request and "generations" in request:
        raise ValueError("EVOLUTION_GENERATIONS_INVALID")
    criteria = deepcopy(request.get("criteria"))
    pin = digest(criteria)
    if request.get("expected_criteria_digest", pin) != pin:
        raise ValueError("EVOLUTION_CRITERIA_STALE")
    if "base_readings" in request:
        template = {"project_id": _text(request.get("project_id"), "project_id"), "name": request.get("name", "Ewolucja odczytów")}
        blocked = _blocked_readings(request["base_readings"])
        if blocked:
            # Validate the criteria grammar without inventing an artifact for an
            # unreadable value. No project projection is emitted in this case.
            empty = normalize_workspace({"project_id": template["project_id"]})
            compare_variants(empty, [{"id": "grammar-check", "project": empty}], criteria, pin)
            result = {"schema": SCHEMA, "qualification": "SIMULATION_ONLY", "formalization_status": "CANDIDATE",
                      "runtime_effect": "NONE", "authority_effect": "NONE", "criteria": criteria, "criteria_digest": pin,
                      "status": "BASE_UNKNOWN", "blocked_readings": blocked, "generation_limit": limit,
                      "generations": [], "completed_generations": 0, "projects": {}, "final_project_digest": None,
                      "base_readings": deepcopy(request["base_readings"]), "selection_policy": selection, "readback_mode": mode,
                      "counterexamples": []}
            result["proof_digest"] = digest(result)
            _bounded(result)
            return result
        baseline = _materialize_readings(request["base_readings"], template)
        current_readings = deepcopy(request["base_readings"])
    else:
        baseline, current_readings = deepcopy(request["base_project"]), None
    # The real comparator validates criteria even if the original model is invalid.
    compare_variants(baseline, [{"id": "baseline", "project": baseline}], criteria, pin)
    baseline_issues = validate_workspace(baseline)
    result = {"schema": SCHEMA, "qualification": "SIMULATION_ONLY", "formalization_status": "CANDIDATE",
              "runtime_effect": "NONE", "authority_effect": "NONE", "criteria": criteria, "criteria_digest": pin,
              "baseline_digest": digest(baseline), "generation_limit": limit, "generations": [],
              "status": "BASE_INVALID" if any(i["severity"] == "error" for i in baseline_issues) else "GENERATION_LIMIT",
              "baseline_diagnostics": baseline_issues, "projects": {digest(baseline): deepcopy(baseline)},
              "selection_policy": selection, "readback_mode": mode, "counterexamples": []}
    if result["status"] == "BASE_INVALID":
        result.update(final_project_digest=None, completed_generations=0)
        result["proof_digest"] = digest(result)
        _bounded(result)
        return result
    current = deepcopy(baseline)
    for number, frame in enumerate(frames, 1):
        if not isinstance(frame, dict) or set(frame) - {"candidates", "readback"}:
            raise ValueError("Klatka generacji nie może zmieniać kryteriów ani polityki")
        candidates = frame.get("candidates")
        if not isinstance(candidates, list) or not 1 <= len(candidates) <= 16:
            raise ValueError("EVOLUTION_CANDIDATES_LIMIT: 1..16")
        prepared, generation_sources, simulations, reading_deltas, unknown_projections = [], {}, {}, {}, {}
        for candidate in candidates:
            if not isinstance(candidate, dict) or set(candidate) - {"id", "title", "project", "readings", "algorithm", "assumptions", "evidence_refs"}:
                raise ValueError("EVOLUTION_CANDIDATE_FIELDS")
            cid = _text(candidate.get("id"), "candidate.id")
            if sum(key in candidate for key in ("project", "readings", "algorithm")) != 1:
                raise ValueError("Kandydat wymaga dokładnie jednego project/readings/algorithm")
            if "readings" in candidate:
                generation_sources[cid] = deepcopy(candidate["readings"])
                unknown_projections[cid] = _blocked_readings(candidate["readings"])
                project = deepcopy(current) if unknown_projections[cid] else _materialize_readings(candidate["readings"], current)
                if current_readings is not None:
                    reading_deltas[cid] = reconcile_readings(current_readings, candidate["readings"])
            elif "algorithm" in candidate:
                from .knowledge import simulate_algorithm
                simulations[cid] = simulate_algorithm(candidate["algorithm"], current)
                project = simulations[cid]["candidate"]
            else:
                project = candidate["project"]
            prepared.append({key: deepcopy(value) for key, value in candidate.items() if key in ("id", "title", "assumptions", "evidence_refs")})
            prepared[-1]["project"] = deepcopy(project)
        comparison = compare_variants(baseline, prepared, criteria, pin)
        # An unreadable source has no candidate project. The retained current
        # document above only satisfies comparator input shape; never count its
        # tests as evidence for that missing projection.
        summary_index = {row["criterion_id"]: row for row in comparison["criteria_summary"]}
        for candidate in comparison["variants"]:
            if not unknown_projections.get(candidate["id"]):
                continue
            candidate["classification"] = UNKNOWN
            for test in candidate["results"]:
                summary = summary_index[test["criterion_id"]]
                summary[{SUPPORTED: "supported", FALSIFIED: "falsified", UNKNOWN: "unknown"}[test["classification"]]] -= 1
                summary["unknown"] += 1
                test.update(classification=UNKNOWN, reason="READING_NOT_PROJECTED", scope_digest=None)
        comparison["counterexamples"] = [item for item in comparison["counterexamples"] if not unknown_projections.get(item["variant_id"])]
        for summary in comparison["criteria_summary"]:
            summary["classification"] = FALSIFIED if summary["falsified"] else UNKNOWN if summary["unknown"] else SUPPORTED
        comparison["classification"] = FALSIFIED if any(s["classification"] == FALSIFIED for s in comparison["criteria_summary"]) else UNKNOWN if any(s["classification"] == UNKNOWN for s in comparison["criteria_summary"]) else SUPPORTED
        proof = {"generation": number, "input_project_digest": digest(current), "criteria_digest": pin,
                 "comparison": {key: deepcopy(value) for key, value in comparison.items() if key not in ("baseline", "variants")},
                 "candidates": [], "reading_deltas": reading_deltas, "selected_id": None, "plan": None, "readback": None}
        eligible = []
        for candidate in comparison["variants"]:
            cid, document = candidate["id"], candidate["project"]
            result["projects"][candidate["project_digest"]] = deepcopy(document)
            delta = _project_delta(current, document) if not any(i["severity"] == "error" for i in validate_workspace(document)) else None
            process = compile_process(document, request.get("feedback_bounds"))
            reasons = []
            if document.get("project_id") != baseline.get("project_id"):
                reasons.append("PROJECT_ID_MISMATCH")
            if simulations.get(cid, {}).get("status", "COMPLETE") != "COMPLETE":
                reasons.append("ALGORITHM_" + simulations[cid]["status"])
            if reading_deltas.get(cid, {}).get("counts", {}).get("stale"):
                reasons.append("STALE_READING")
            if unknown_projections.get(cid):
                reasons.append("UNKNOWN_READING")
            if candidate["classification"] != SUPPORTED:
                reasons.append(candidate["classification"])
            if process["status"] in ("INVALID", "BLOCKED"):
                reasons.append("PROCESS_" + process["status"])
                reasons.extend("PROCESS_" + item["reason"] for item in process.get("blocked", []))
            summary = {key: deepcopy(value) for key, value in candidate.items() if key != "project"}
            summary.update(delta=delta, process=process, selection_blockers=reasons)
            if unknown_projections.get(cid):
                summary.update(reading_projection="NOT_BUILT", blocked_readings=unknown_projections[cid],
                               readings=deepcopy(generation_sources[cid]), project_digest=None, delta=None)
            if cid in simulations:
                summary["algorithm"] = {key: value for key, value in simulations[cid].items() if key != "candidate"}
            proof["candidates"].append(summary)
            if not reasons:
                eligible.append((cid, document, delta))
        result["counterexamples"].extend({"generation": number, **item} for item in comparison["counterexamples"])
        if not eligible:
            proof["status"] = "NO_SUPPORTED_CANDIDATE"
            result["status"] = "UNKNOWN" if any(any("UNKNOWN" in reason or "STALE" in reason or "UNBOUNDED" in reason for reason in row["selection_blockers"]) for row in proof["candidates"]) else "FALSIFIED"
            result["generations"].append(proof)
            break
        if selection == "smallest_delta":
            eligible.sort(key=lambda item: (item[2]["changed_objects"], item[0]))
        cid, selected, delta = eligible[0]
        plan = {"schema": "lion.artifact-evolution-plan/v1", "generation": number, "status": "CANDIDATE",
                "effect": "NONE", "base_project_digest": digest(current), "candidate_project_digest": digest(selected),
                "criteria_digest": pin, "selected_id": cid, "changes": deepcopy(delta),
                "execution_required": "A separate explicit broker plan with its own binding, policy and readback is required for code effects."}
        plan["plan_digest"] = digest(plan)
        proof.update(selected_id=cid, plan=plan)
        readback = frame.get("readback")
        if readback is None and mode == "provided":
            proof["status"] = result["status"] = "AWAITING_READBACK"
            result["generations"].append(proof)
            break
        if readback is None:
            observed, after_readings, source = deepcopy(selected), generation_sources.get(cid), "SYNTHETIC_READBACK"
        else:
            if not isinstance(readback, dict) or set(readback) - {"project", "readings"} or sum(key in readback for key in ("project", "readings")) != 1:
                raise ValueError("readback wymaga dokładnie jednego project albo readings")
            after_readings = readback.get("readings")
            blocked = _blocked_readings(after_readings) if after_readings is not None else []
            if blocked:
                proof["status"] = result["status"] = "READBACK_UNKNOWN"
                proof["readback"] = {"source": "SUPPLIED_READBACK_NOT_RUNTIME_ATTESTATION", "matched": False,
                                     "project_digest": None, "blocked_readings": blocked, "readings": deepcopy(after_readings),
                                     "runtime_effect": "NONE", "authority_effect": "NONE"}
                result["generations"].append(proof)
                break
            observed = _materialize_readings(after_readings, selected) if after_readings is not None else readback["project"]
            source = "SUPPLIED_READBACK_NOT_RUNTIME_ATTESTATION"
        issues = validate_workspace(observed)
        valid = not any(issue["severity"] == "error" for issue in issues)
        readback_delta = _project_delta(selected, observed) if valid else None
        matched = valid and not readback_delta["semantic_changed"]
        result["projects"][digest(observed)] = deepcopy(observed)
        proof["readback"] = {"source": source, "matched": matched, "project_digest": digest(observed),
                             "candidate_project_digest": digest(selected), "diagnostics": issues,
                             "delta": readback_delta,
                             "runtime_effect": "NONE", "authority_effect": "NONE"}
        if after_readings is not None and cid in generation_sources:
            proof["readback"]["reading_delta"] = reconcile_readings(generation_sources[cid], after_readings)
            if proof["readback"]["reading_delta"]["counts"]["stale"]:
                matched = proof["readback"]["matched"] = False
        if not matched:
            proof["status"] = result["status"] = "READBACK_MISMATCH"
            result["generations"].append(proof)
            break
        proof["status"] = "SIMULATED_GENERATION_COMPLETE"
        result["generations"].append(proof)
        current, current_readings = deepcopy(observed), deepcopy(after_readings)
        _bounded(result)
    result["final_project_digest"] = digest(current)
    result["completed_generations"] = sum(item["status"] == "SIMULATED_GENERATION_COMPLETE" for item in result["generations"])
    result["proof_digest"] = digest(result)
    _bounded(result)
    return result
