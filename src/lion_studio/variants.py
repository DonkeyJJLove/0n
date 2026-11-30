"""Bounded experiments over immutable architecture variants and pinned criteria.

A passing sample is a candidate invariant, never a promoted norm or independent
runtime evidence. Baseline, candidates and criteria are retained separately;
changes to the camera or XYZ cannot change a public interface contract.
"""
from __future__ import annotations

from copy import deepcopy

from .model import (FACES, PARAMETER_TYPES, _gate_issues, _json_issues,
                    evaluate_gate, normalize_workspace, validate_workspace)
from .store import canonical, changes, digest

SCHEMA = "lion.variant-comparison/v1"
SUPPORTED = "SUPPORTED_IN_THIS_SAMPLE"
FALSIFIED = "FALSIFIED"
UNKNOWN = "UNKNOWN"
MAX_VARIANTS, MAX_CRITERIA = 16, 100
MAX_INPUT_BYTES = 16 * 1024 * 1024
MAX_PROJECT_BYTES = 8 * 1024 * 1024
MAX_CRITERIA_BYTES = 1024 * 1024
MAX_CONTRACT_DETAILS = 2000
MAX_FIELD_DETAILS = 1000


def _bounded(value, maximum):
    if _json_issues(value):
        raise ValueError("VARIANT_JSON_INVALID: wymagany skończony, ograniczony JSON")
    if len(canonical(value).encode("utf-8")) > maximum:
        raise ValueError("VARIANT_SIZE_LIMIT")


def _text(value, field, maximum=240):
    if not isinstance(value, str) or not value.strip() or "\0" in value or len(value) > maximum:
        raise ValueError(f"{field}: wymagany niepusty tekst do {maximum} znaków")
    return value


def _annotations(value, field):
    if not isinstance(value, list) or len(value) > 200 or any(not isinstance(item, (str, dict)) for item in value):
        raise ValueError(field + ": wymagana tablica do 200 tekstów lub obiektów")
    return deepcopy(value)


def _criteria(criteria):
    if not isinstance(criteria, list) or not 1 <= len(criteria) <= MAX_CRITERIA:
        raise ValueError("VARIANT_CRITERIA_LIMIT: od 1 do 100 kryteriów")
    _bounded(criteria, MAX_CRITERIA_BYTES)
    normalized, seen = [], set()
    for criterion in criteria:
        if not isinstance(criterion, dict) or set(criterion) - {"id", "title", "kind", "scope", "assumptions", "evidence_refs", "gate"}:
            raise ValueError("Nieznane pola kryterium")
        item = deepcopy(criterion)
        cid = _text(item.get("id"), "criterion.id")
        if cid in seen:
            raise ValueError("Identyfikatory kryteriów muszą być unikalne")
        seen.add(cid)
        _text(item.setdefault("title", cid), "criterion.title", 500)
        kind = item.get("kind")
        if kind not in ("valid_model", "public_contract_preserved", "parameter_gate"):
            raise ValueError("Nieznany rodzaj kryterium")
        scope = item.setdefault("scope", {})
        if not isinstance(scope, dict) or set(scope) - {"artifact_ids"}:
            raise ValueError("scope dopuszcza wyłącznie artifact_ids")
        if "artifact_ids" in scope:
            ids = scope["artifact_ids"]
            if not isinstance(ids, list) or len(ids) > 500:
                raise ValueError("scope.artifact_ids wymaga tablicy do 500 identyfikatorów")
            for aid in ids:
                _text(aid, "scope.artifact_ids", 500)
            if len(set(ids)) != len(ids):
                raise ValueError("Powtórzone identyfikatory w zakresie kryterium")
        for field in ("assumptions", "evidence_refs"):
            item[field] = _annotations(item.get(field, []), "criterion." + field)
        if kind == "valid_model" and scope:
            raise ValueError("valid_model bada cały projekt; scope musi być pusty")
        if kind == "public_contract_preserved" and not scope.get("artifact_ids"):
            raise ValueError("public_contract_preserved wymaga jawnych scope.artifact_ids")
        if kind == "parameter_gate":
            if "gate" not in item or any(issue["severity"] == "error" for issue in _gate_issues(item["gate"])):
                raise ValueError("parameter_gate wymaga poprawnej bramki modelera")
            refs = _references(item["gate"])
            if "artifact_ids" in scope and not {aid for aid, _ in refs} <= set(scope["artifact_ids"]):
                raise ValueError("Bramka odwołuje się poza zadeklarowany zakres kryterium")
        elif "gate" in item:
            raise ValueError("gate jest dozwolone wyłącznie w parameter_gate")
        normalized.append(item)
    return normalized


def _references(gate):
    refs, stack = set(), [gate]
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            if isinstance(value.get("artifact_id"), str) and isinstance(value.get("parameter"), str):
                refs.add((value["artifact_id"], value["parameter"]))
            stack.extend(value.values())
        elif isinstance(value, list):
            stack.extend(value)
    return sorted(refs)


def _artifact_index(project):
    artifacts = project.get("artifacts", [])
    if not isinstance(artifacts, list):
        return {}, {"*"}
    index, ambiguous = {}, set()
    for node in artifacts:
        if not isinstance(node, dict) or not isinstance(node.get("id"), str):
            ambiguous.add("*")
            continue
        aid = node["id"]
        if aid in index:
            ambiguous.add(aid)
        index[aid] = node
    return index, ambiguous


def _provider(record, errors, path):
    metadata = record.get("metadata", {})
    if not isinstance(metadata, dict):
        errors.append({"path": path + "/metadata", "code": "INVALID_METADATA"})
        return None
    binding = metadata.get("core_api", {})
    if not isinstance(binding, dict):
        errors.append({"path": path + "/metadata/core_api", "code": "INVALID_PROVIDER_BINDING"})
        return None
    return deepcopy(binding)


def _contract(node):
    errors = []
    projection = {"artifact_id": node.get("id"), "provider_binding": _provider(node, errors, ""), "tiles": []}
    tiles = node.get("tiles", [])
    if not isinstance(tiles, list):
        return projection, [{"path": "/tiles", "code": "INVALID_TILES"}]
    tile_ids = set()
    for tile in tiles:
        if not isinstance(tile, dict):
            errors.append({"path": "/tiles", "code": "INVALID_TILE"})
            continue
        tid = tile.get("id")
        path = "/tiles/" + str(tid)
        if not isinstance(tid, str) or not tid or tid in tile_ids:
            errors.append({"path": path, "code": "AMBIGUOUS_TILE_ID"})
        tile_ids.add(tid if isinstance(tid, str) else "")
        if tile.get("face") not in FACES or not isinstance(tile.get("role"), str):
            errors.append({"path": path, "code": "INVALID_TILE_ROLE"})
        tile_binding = _provider(tile, errors, path)
        out = {"id": tid, "face": tile.get("face"), "role": tile.get("role"),
               "provider_binding": tile_binding, "ports": []}
        ports, port_ids = tile.get("ports", []), set()
        if not isinstance(ports, list):
            errors.append({"path": path + "/ports", "code": "INVALID_PORTS"})
            ports = []
        for port in ports:
            if not isinstance(port, dict):
                errors.append({"path": path + "/ports", "code": "INVALID_PORT"})
                continue
            pid = port.get("id")
            ppath = path + "/ports/" + str(pid)
            if not isinstance(pid, str) or not pid or pid in port_ids:
                errors.append({"path": ppath, "code": "AMBIGUOUS_PORT_ID"})
            port_ids.add(pid if isinstance(pid, str) else "")
            if (port.get("direction") not in ("in", "out", "inout") or
                    not isinstance(port.get("type"), str) or port["type"] not in PARAMETER_TYPES or
                    not isinstance(port.get("unit"), str) or not isinstance(port.get("schema_ref"), str) or
                    not isinstance(port.get("parameter"), str) or type(port.get("capacity")) is not int or port["capacity"] < 0):
                errors.append({"path": ppath, "code": "INVALID_PORT_CONTRACT"})
            binding = _provider(port, errors, ppath)
            out["ports"].append({"id": pid, **{key: deepcopy(port.get(key)) for key in
                                                    ("direction", "type", "unit", "schema_ref", "capacity", "parameter")},
                                 "provider_binding": binding,
                                 "effective_provider_binding": deepcopy(binding or tile_binding)})
        out["ports"].sort(key=lambda p: str(p["id"]))
        projection["tiles"].append(out)
    projection["tiles"].sort(key=lambda t: str(t["id"]))
    return projection, errors


def _contract_scope(project, artifact_ids):
    normalized = normalize_workspace(project)
    nodes, ambiguous = _artifact_index(normalized)
    result, errors = {}, []
    for aid in sorted(artifact_ids):
        if aid not in nodes or aid in ambiguous or "*" in ambiguous:
            result[aid] = None
            errors.append({"artifact_id": aid, "code": "MISSING_ARTIFACT" if aid not in nodes else "AMBIGUOUS_ARTIFACT"})
        else:
            projection, issues = _contract(nodes[aid])
            result[aid] = projection
            errors.extend({"artifact_id": aid, **issue} for issue in issues)
    return {"contracts": result, "issues": errors}


def _gate_scope(project, criterion):
    nodes, ambiguous = _artifact_index(project)
    values, missing = {}, []
    for aid, parameter in _references(criterion["gate"]):
        if aid not in nodes or aid in ambiguous or "*" in ambiguous:
            missing.append({"artifact_id": aid, "parameter": parameter})
            continue
        parameters = nodes[aid].get("parameters", {})
        record = parameters.get(parameter) if isinstance(parameters, dict) else None
        if isinstance(record, dict):
            values.setdefault(aid, {})[parameter] = {key: deepcopy(record[key]) for key in ("value", "type", "unit") if key in record}
        else:
            missing.append({"artifact_id": aid, "parameter": parameter})
    return {"gate": deepcopy(criterion["gate"]), "values": values, "missing": missing}


def _gate_result(scope):
    answer = evaluate_gate(scope["gate"], scope["values"])
    return {"classification": {"TRUE": SUPPORTED, "FALSE": FALSIFIED, "UNKNOWN": UNKNOWN}[answer["state"]],
            "gate_result": answer}


def _aggregate(classifications):
    return FALSIFIED if FALSIFIED in classifications else UNKNOWN if UNKNOWN in classifications else SUPPORTED


def compare_variants(base_project, variants, criteria, expected_criteria_digest=None):
    """Compare 1..16 supplied candidates against exactly the same 1..100 criteria.

    ``criteria_digest`` fingerprints the exact submitted list, before defaults.
    Valid-model evaluation uses the real model validator; parameter gates use its
    three-valued evaluator. Contract preservation checks normalized public fields
    on the explicitly named artifacts, never screen position or current values.
    Full counterexample projects remain in the returned variants. Bounded detail
    summaries may be omitted; their counts and digests still cover the full set.
    """
    normalized_criteria = _criteria(criteria)
    criteria_hash = digest(criteria)
    if expected_criteria_digest is not None:
        if not isinstance(expected_criteria_digest, str) or expected_criteria_digest != criteria_hash:
            raise ValueError("VARIANT_CRITERIA_STALE: kryteria różnią się od przypiętego zestawu")
    if not isinstance(base_project, dict):
        raise ValueError("base_project musi być obiektem")
    _bounded(base_project, MAX_PROJECT_BYTES)
    if not isinstance(variants, list) or not 1 <= len(variants) <= MAX_VARIANTS:
        raise ValueError("VARIANT_COUNT_LIMIT: od 1 do 16 wariantów")
    _bounded({"base_project": base_project, "variants": variants, "criteria": criteria}, MAX_INPUT_BYTES)
    prepared, seen = [], set()
    for variant in variants:
        if not isinstance(variant, dict) or set(variant) - {"id", "title", "project", "assumptions", "evidence_refs"}:
            raise ValueError("Wariant wymaga id i project; nie może nadpisywać kryteriów")
        item = deepcopy(variant)
        vid = _text(item.get("id"), "variant.id")
        if vid in seen:
            raise ValueError("Identyfikatory wariantów muszą być unikalne")
        seen.add(vid)
        _text(item.setdefault("title", vid), "variant.title", 500)
        if not isinstance(item.get("project"), dict):
            raise ValueError("variant.project musi być obiektem")
        _bounded(item["project"], MAX_PROJECT_BYTES)
        for field in ("assumptions", "evidence_refs"):
            item[field] = _annotations(item.get(field, []), "variant." + field)
        prepared.append(item)
    baseline = deepcopy(base_project)
    baseline_digest = digest(baseline)
    baseline_results, base_scopes, baseline_scope_digests = [], {}, {}
    baseline_validator_cache, baseline_contract_cache = None, {}
    for criterion in normalized_criteria:
        kind, cid = criterion["kind"], criterion["id"]
        if kind == "valid_model":
            if baseline_validator_cache is None:
                baseline_validator_cache = validate_workspace(baseline)
            issues, scope = baseline_validator_cache, baseline
            evaluation = {"classification": FALSIFIED if any(i["severity"] == "error" for i in issues) else SUPPORTED,
                          "issues": issues[:100], "issue_count": len(issues), "issue_digest": digest(issues),
                          "issues_truncated": len(issues) > 100}
        elif kind == "public_contract_preserved":
            scope_key = tuple(sorted(criterion["scope"]["artifact_ids"]))
            if scope_key not in baseline_contract_cache:
                baseline_contract_cache[scope_key] = _contract_scope(baseline, scope_key)
            scope = baseline_contract_cache[scope_key]
            evaluation = {"classification": UNKNOWN if scope["issues"] else SUPPORTED, "issues": scope["issues"][:100],
                          "issue_count": len(scope["issues"]), "issue_digest": digest(scope["issues"])}
        else:
            scope = _gate_scope(baseline, criterion)
            evaluation = _gate_result(scope)
        base_scopes[cid] = scope
        baseline_scope_digests[cid] = baseline_digest if kind == "valid_model" else digest(scope)
        baseline_results.append({"criterion_id": cid, "scope_digest": baseline_scope_digests[cid], **evaluation})
    results, counterexamples, detail_count, field_count = [], [], 0, 0
    summaries = {item["id"]: {"criterion_id": item["id"], "supported": 0, "falsified": 0, "unknown": 0} for item in normalized_criteria}
    for variant in prepared:
        candidate = variant["project"]
        source_digest = digest(candidate)
        tests, validator_cache, contract_cache = [], None, {}
        for criterion in normalized_criteria:
            cid, kind = criterion["id"], criterion["kind"]
            if kind == "valid_model":
                if validator_cache is None:
                    validator_cache = validate_workspace(candidate)
                issues, scope = validator_cache, candidate
                answer = {"classification": FALSIFIED if any(i["severity"] == "error" for i in issues) else SUPPORTED, "issues": issues[:100],
                          "issue_count": len(issues), "issue_digest": digest(issues), "issues_truncated": len(issues) > 100}
            elif kind == "parameter_gate":
                scope = _gate_scope(candidate, criterion)
                answer = _gate_result(scope)
            else:
                scope_key = tuple(sorted(criterion["scope"]["artifact_ids"]))
                if scope_key not in contract_cache:
                    scope_value = _contract_scope(candidate, scope_key)
                    contract_cache[scope_key] = (scope_value, digest(scope_value))
                scope = contract_cache[scope_key][0]
                before = base_scopes[cid]
                different = [aid for aid in sorted(before["contracts"]) if before["contracts"][aid] != scope["contracts"][aid]]
                classification = UNKNOWN if before["issues"] else FALSIFIED if different or scope["issues"] else SUPPORTED
                changed = []
                for aid in different:
                    if detail_count >= MAX_CONTRACT_DETAILS:
                        break
                    detail_count += 1
                    old, new = before["contracts"][aid], scope["contracts"][aid]
                    delta = changes(old, new)
                    remaining = max(0, MAX_FIELD_DETAILS - field_count)
                    paths = [row["path"][:1000] for row in delta[:min(8, remaining)]]
                    field_count += len(paths)
                    changed.append({"artifact_id": aid, "change": "REMOVED" if new is None else "ADDED" if old is None else "MODIFIED",
                                    "before_digest": digest(old), "after_digest": digest(new), "changed_paths": paths,
                                    "field_change_count": len(delta), "paths_truncated": len(paths) < len(delta)})
                answer = {"classification": classification, "changed_contracts": changed, "changed_contract_count": len(different),
                          "changed_contracts_digest": digest(different), "details_truncated": len(changed) < len(different),
                          "issues": scope["issues"][:100], "issue_count": len(scope["issues"])}
            scope_hash = source_digest if kind == "valid_model" else contract_cache[scope_key][1] if kind == "public_contract_preserved" else digest(scope)
            answer.update(criterion_id=cid, criteria_digest=criteria_hash, baseline_scope_digest=baseline_scope_digests[cid],
                          scope_digest=scope_hash, formalization_status="CANDIDATE")
            tests.append(answer)
            key = {SUPPORTED: "supported", FALSIFIED: "falsified", UNKNOWN: "unknown"}[answer["classification"]]
            summaries[cid][key] += 1
            if answer["classification"] == FALSIFIED:
                counterexamples.append({"variant_id": variant["id"], "criterion_id": cid, "project_digest": source_digest,
                                        "scope_digest": answer["scope_digest"], "criteria_digest": criteria_hash})
        results.append({**variant, "project_digest": source_digest, "criteria_digest": criteria_hash,
                        "classification": _aggregate([test["classification"] for test in tests]), "results": tests})
    for summary in summaries.values():
        summary["classification"] = FALSIFIED if summary["falsified"] else UNKNOWN if summary["unknown"] else SUPPORTED
        summary["formalization_status"] = "CANDIDATE"
        summary["independent_evidence_count"] = None
    return {"schema": SCHEMA, "qualification": "EXPERIMENT_ONLY", "experiment_only": True,
            "formalization_status": "CANDIDATE", "runtime_effect": "NONE", "authority_effect": "NONE",
            "criteria_digest": criteria_hash, "criteria": deepcopy(criteria), "normalized_criteria": normalized_criteria,
            "baseline": {"project": baseline, "project_digest": baseline_digest, "results": baseline_results},
            "variants": results, "criteria_summary": list(summaries.values()), "counterexamples": counterexamples,
            "classification": _aggregate([summary["classification"] for summary in summaries.values()]),
            "evidence_counting": "Variant counts describe this submitted sample, not independent evidence or general validity.",
            "normalization": "Studio/v2 defaults; public contract excludes XYZ, camera, display labels and current parameter values.",
            "limits": {"variants": MAX_VARIANTS, "criteria": MAX_CRITERIA, "input_bytes": MAX_INPUT_BYTES,
                       "contract_details": MAX_CONTRACT_DETAILS, "field_details": MAX_FIELD_DETAILS}}
