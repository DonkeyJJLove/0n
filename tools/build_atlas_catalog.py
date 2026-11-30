#!/usr/bin/env python3
"""Convert the supplied atlas dataset to a portable metadata-only catalog.

No source statement, literal argument default, operational value or full file
body is copied. Input is data and is never evaluated or imported. Rebuilding
with identical input produces identical gzip bytes (fixed timestamp).
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from copy import deepcopy
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lion_studio.architecture import SCHEMA, stable_id, validate_catalog

LAYER_DEFINITIONS = [
    ("implementation", "Implementacja", "source_role"),
    ("contracts", "Kontrakty i schematy", "source_role"),
    ("knowledge", "Wiedza i dokumentacja", "source_role"),
    ("evidence", "Dowody i historia", "source_role"),
    ("operations", "Wdrożenie i operacje", "source_role"),
    ("tests", "Testy i falsyfikacja", "source_role"),
    ("governance", "Metarama i reguły", "source_role"),
]


def _layers(file):
    kind, path = file.get("kind", ""), file["path"].lower()
    result = []
    if kind in ("SOURCE_MODULE", "CONTRACT_IMPLEMENTATION", "EXPERIMENTAL_SOURCE", "THIRD_PARTY_RUNTIME_COMPONENT", "RESEARCH_TOOL"):
        result.append("implementation")
    if "CONTRACT" in kind or "SCHEMA" in kind or "/contracts/" in path or path.endswith(".schema.json"):
        result.append("contracts")
    if "DOCUMENT" in kind or kind in ("VERSIONED_KNOWLEDGE", "PROPOSED_SPECIFICATION") or path.endswith(".md"):
        result.append("knowledge")
    if "HISTORICAL" in kind or "RESULT" in kind or "/evidence/" in path or "/history/" in path:
        result.append("evidence")
    if "DEPLOYMENT" in kind or "WORKFLOW" in kind or kind == "PROTECTED_OPERATIONAL_ASSET":
        result.append("operations")
    if "TEST" in kind or "FIXTURE" in kind:
        result.append("tests")
    if kind in ("STANDARD", "SCOPE_INSTRUCTION") or "/architecture/" in path or "/standards/" in path:
        result.append("governance")
    return list(dict.fromkeys(result or ["knowledge"]))


def _safe_type(node):
    """Retain type structure, omitting every literal and evaluated expression."""
    if node is None:
        return None
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return (_safe_type(node.value) or "UNKNOWN") + "." + node.attr
    if isinstance(node, ast.Subscript):
        return (_safe_type(node.value) or "UNKNOWN") + "[" + (_safe_type(node.slice) or "UNKNOWN") + "]"
    if isinstance(node, ast.Tuple):
        return ", ".join(_safe_type(x) or "UNKNOWN" for x in node.elts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return (_safe_type(node.left) or "UNKNOWN") + " | " + (_safe_type(node.right) or "UNKNOWN")
    if isinstance(node, ast.Constant) and node.value is None:
        return "None"
    return "UNKNOWN"


def signature_contract(signature, kind):
    """Named parameters, kinds and type syntax; default values are never saved."""
    try:
        if kind == "CLASS":
            parsed = ast.parse("class " + signature + ":\n pass").body[0]
            return {"kind": "class", "bases": [_safe_type(x) for x in parsed.bases], "default_values": "OMITTED"}
        parsed = ast.parse("def " + signature + ":\n pass").body[0]
        args = parsed.args
        regular = args.posonlyargs + args.args
        defaults_from = len(regular) - len(args.defaults)
        parameters = []
        for i, item in enumerate(regular):
            parameters.append({"name": item.arg, "kind": "POSITIONAL_ONLY" if i < len(args.posonlyargs) else "POSITIONAL_OR_KEYWORD",
                "annotation": _safe_type(item.annotation), "has_default": i >= defaults_from})
        if args.vararg:
            parameters.append({"name": args.vararg.arg, "kind": "VAR_POSITIONAL", "annotation": _safe_type(args.vararg.annotation), "has_default": False})
        for item, default in zip(args.kwonlyargs, args.kw_defaults):
            parameters.append({"name": item.arg, "kind": "KEYWORD_ONLY", "annotation": _safe_type(item.annotation), "has_default": default is not None})
        if args.kwarg:
            parameters.append({"name": args.kwarg.arg, "kind": "VAR_KEYWORD", "annotation": _safe_type(args.kwarg.annotation), "has_default": False})
        return {"kind": "callable", "parameters": parameters, "returns": _safe_type(parsed.returns),
                "default_values": "OMITTED", "qualification": "STATIC_SIGNATURE_NOT_RUNTIME_CONTRACT"}
    except (SyntaxError, ValueError, TypeError):
        # A failure must never trigger a fallback that republishes raw text.
        return {"kind": "unknown", "parameters": [], "default_values": "OMITTED", "qualification": "SIGNATURE_PARSE_UNKNOWN"}


def _source(file, repositories, start=None, end=None):
    native, repo, path = file.get("source", {}), repositories[file["repo"]], file["path"]
    commit, tree, blob = native.get("head"), native.get("tree"), native.get("git_blob_oid")
    protected = file.get("kind") == "PROTECTED_OPERATIONAL_ASSET"
    if protected:
        commit = tree = blob = None
    url = None
    if repo.get("remote") and commit and re.fullmatch(r"[0-9a-fA-F]{40,64}", commit):
        url = repo["remote"].removesuffix(".git") + "/blob/" + commit + "/" + quote(path, safe="/")
        if start:
            url += "#L" + str(start) + ("-L" + str(end) if end and end != start else "")
    local = repo["local_path"].rstrip("\\/") + "\\" + path.replace("/", "\\")
    return {"repo_id": file["repo"], "path": path, "commit": commit, "tree": tree, "blob": blob,
            "sha256": None if protected else native.get("sha256"), "line_start": start, "line_end": end,
            "url": url, "local_path": local,
            "status": "PROTECTED_METADATA_ONLY" if protected else "PINNED_SOURCE_SNAPSHOT" if commit else "LOCAL_SNAPSHOT_UNVERIFIED",
            "scope": native.get("scope", "UNKNOWN"), "payload_read": bool(native.get("payload_read")),
            "observed_at": native.get("local_observation_time"), "local_matches_git": file.get("comparison", "UNKNOWN")}


def build_catalog(dataset, input_sha256=""):
    summary = dataset.get("summary", {})
    observation = summary.get("source_observation", {})
    roots = observation.get("roots", {})
    repositories = {
        "ai_platform": {"id": "ai_platform", "name": "ai_platform", "remote": roots.get("disk_ai_platform", {}).get("remote"),
            "local_path": roots.get("disk_ai_platform", {}).get("path", "ai_platform"),
            "commit": summary.get("source_head"), "tree": summary.get("source_tree"),
            "branch": "master", "branch_qualification": "SUPPLIED_HISTORICAL_METADATA_NOT_LIVE_REF",
            "status": "SUPPLIED_SNAPSHOT", "local_presence": "OBSERVED_AT_SNAPSHOT", "live_state": "UNKNOWN"},
        "polyhedral": {"id": "polyhedral", "name": "0!n",
            "remote": None, "local_path": roots.get("disk_polyhedral", {}).get("path", "0!n"),
            "commit": None, "tree": None, "branch": None, "status": "LOCAL_SUPPLIED_SNAPSHOT",
            "local_presence": "OBSERVED_AT_SNAPSHOT", "live_state": "UNKNOWN"},
    }
    # These descriptors make absent coverage visible. Paths are configured
    # conventions, never a claim that these repositories exist locally.
    federation_names = ("swarm", "chunk-chunk", "glitchlab", "HA2D", "hipotezy_nadawcze_LLM", "mosaic_lab_pro.py", "sbom", "SymulacjaKaskadySieciowej", "writeups")
    for name in federation_names:
        repositories[name] = {"id": name, "name": name, "remote": None,
            "local_path": name, "commit": None, "tree": None,
            "branch": None, "status": "NOT_IN_SUPPLIED_ATLAS", "local_presence": "UNKNOWN",
            "live_state": "UNKNOWN", "path_qualification": "CONFIGURED_CONVENTION_REQUIRES_DISCOVERY"}
    catalog = {"schema": SCHEMA, "catalog_id": "ai-platform-atlas-" + str(summary.get("source_head") or input_sha256)[:12],
        "name": "LION · ai_platform — atlas źródeł i relacji", "revision": 0,
        "repositories": list(repositories.values()),
        "layers": [{"id": identity, "name": name, "dimension": dimension, "qualification": "ANALYTICAL_SOURCE_ROLE_NOT_RUNTIME_LAYER"}
                   for identity, name, dimension in LAYER_DEFINITIONS],
        "nodes": [], "relations": [], "processes": [], "sources": [{"id": "supplied-atlas-dataset", "kind": "USER_SUPPLIED_ATLAS",
            "sha256": input_sha256, "observed_at": observation.get("finished_at"), "snapshot_created_at": summary.get("created_at"),
            "source_head": summary.get("source_head"), "source_tree": summary.get("source_tree"),
            "qualification": "HISTORICAL_SUPPLIED_SOURCE_NOT_LIVE_OBSERVATION"}], "coverage": {}}
    nodes = catalog["nodes"]
    for repo in repositories.values():
        nodes.append({"id": "repo:" + repo["id"], "name": repo["name"], "kind": "repository", "parent_id": None,
            "repository_id": repo["id"], "path": "", "layer_ids": [],
            "source": {"repo_id": repo["id"], "path": "", "commit": repo["commit"], "tree": repo["tree"], "blob": None,
                "sha256": None, "line_start": None, "line_end": None, "local_path": repo["local_path"],
                "url": repo["remote"] + "/tree/" + repo["commit"] if repo["remote"] and repo["commit"] else None,
                "status": repo["status"]},
            "semantic": {"role": "Repozytorium w federacji; zawartość i bieżący stan wymagają własnej obserwacji.",
                "qualification": "SOURCE_REPOSITORY_DESCRIPTOR"}, "metadata": {"coverage_status": repo["status"]}})
    directory_ids = {(d["repo"], d["path"]): d["id"] for d in dataset.get("directories", [])}
    pinned_directories = set()
    for file in dataset["files"]:
        if file.get("source", {}).get("head"):
            parent_path = PurePosixPath(file["path"]).parent
            while True:
                pinned_directories.add((file["repo"], str(parent_path)))
                if str(parent_path) == ".":
                    break
                parent_path = parent_path.parent
    for directory in dataset.get("directories", []):
        repo, path = directory["repo"], directory["path"]
        parent_path = str(PurePosixPath(path).parent)
        parent = "repo:" + repo if path in ("", ".") else directory_ids.get((repo, parent_path), "repo:" + repo)
        pinned_commit = repositories[repo]["commit"] if (repo, path) in pinned_directories else None
        pinned_url = repositories[repo]["remote"] + "/tree/" + pinned_commit if repositories[repo]["remote"] and pinned_commit else None
        if pinned_url and path not in ("", "."):
            pinned_url += "/" + quote(path, safe="/")
        nodes.append({"id": directory["id"], "name": "Źródła repozytorium" if path in ("", ".") else PurePosixPath(path).name, "kind": "directory", "path": path,
            "parent_id": parent, "repository_id": repo, "layer_ids": [],
            "source": {"repo_id": repo, "path": path, "commit": pinned_commit, "tree": repositories[repo]["tree"] if pinned_commit else None, "blob": None, "sha256": None,
                "line_start": None, "line_end": None, "url": pinned_url,
                "local_path": repositories[repo]["local_path"].rstrip("\\/") + "\\" + path.replace("/", "\\"),
                "status": "DIRECTORY_AGGREGATION_NOT_COMPONENT"},
            "semantic": {"role": "Fizyczna grupa źródeł; nie jest automatycznie komponentem ani właścicielem semantyki.", "qualification": "STRUCTURAL_ONLY"},
            "metadata": {"source_kind": "DIRECTORY_AGGREGATION", "local_coverage": directory.get("local_coverage", "UNKNOWN")}})
    file_map = {file["id"]: file for file in dataset["files"]}
    symbol_count = section_count = field_count = concept_count = 0
    for file in dataset["files"]:
        repo, path = file["repo"], file["path"]
        layers = _layers(file)
        parent = directory_ids.get((repo, str(PurePosixPath(path).parent)), "repo:" + repo)
        protected = file.get("kind") == "PROTECTED_OPERATIONAL_ASSET"
        source = _source(file, repositories, 1 if file.get("source", {}).get("lines", 0) else None,
                         file.get("source", {}).get("lines") or None)
        process = file.get("process", {})
        node = {"id": file["id"], "name": PurePosixPath(path).name, "kind": "file", "path": path,
            "parent_id": parent, "repository_id": repo, "layer_ids": layers, "source": source,
            "semantic": {"role": file.get("role", ""), "qualification": "PROTECTED_METADATA_ONLY" if protected else "SOURCE_DERIVED_DRAFT_REQUIRES_REVIEW",
                "runtime_observed": False, "causal_strength": "UNKNOWN"},
            "metadata": {"source_kind": file.get("kind"), "family": file.get("family"),
                "comparison": file.get("comparison", "UNKNOWN"), "coverage": deepcopy(file.get("coverage", {})),
                "face_roles": file.get("position", {}).get("face_roles", []),
                "plane_candidate": file.get("position", {}).get("plane_candidate"),
                "plane_qualification": "ANALYTICAL_NOT_RUNTIME_BINDING", "horizons": ["H", "P", "F"],
                "flow_candidates": process.get("flow_candidates", []), "exact_native_flow_slots": process.get("exact_native_flow_slots", []),
                "run_phase": "NOT_OBSERVED", "generation": "UNKNOWN", "physical_distance": "UNKNOWN",
                "strength": "UNKNOWN", "dynamic_dependencies_complete": False,
                "native_graph": {key: file["native"].get(key) for key in ("source_file_id", "symbol_count", "call_expressions", "source_graph_sha256", "runtime_target_proof")} if file.get("native") else None}}
        # Contract identity fields are identifiers, never arbitrary document values.
        node["metadata"]["declared_schema_refs"] = {key: value for key, value in file.get("metadata", {}).items()
            if key in ("schema", "schema_id", "schema_version", "$id") and isinstance(value, str) and len(value) <= 200}
        nodes.append(node)
        if protected:
            continue
        symbol_nodes = []
        for i, symbol in enumerate(file.get("symbols", [])):
            identity = stable_id("symbol", file["id"], symbol["name"], symbol["kind"], symbol.get("start_line"), symbol.get("end_line"), i)
            symbol_node = {"id": identity, "name": symbol["name"], "kind": symbol["kind"].lower(), "path": path,
                "parent_id": file["id"], "repository_id": repo, "layer_ids": layers,
                "source": _source(file, repositories, symbol.get("start_line"), symbol.get("end_line")),
                "semantic": {"role": "Deklaracja źródłowa " + symbol["kind"].lower() + "; nie jest potwierdzeniem wywołania.", "qualification": "STATIC_AST_DECLARATION"},
                "metadata": {"qualified_name": symbol["name"], "signature_contract": signature_contract(symbol.get("signature", ""), symbol["kind"]),
                    "runtime_instance": None, "default_values_omitted": True}}
            symbol_nodes.append(symbol_node)
        # Choose the nearest lexically containing declaration, preserving method
        # and nested-function structure independently from semantic abstraction.
        stack = []
        for symbol_node in sorted(symbol_nodes, key=lambda x: (x["source"].get("line_start") or 0, -(x["source"].get("line_end") or 0), x["id"])):
            start, end = symbol_node["source"].get("line_start"), symbol_node["source"].get("line_end")
            while stack:
                candidate = stack[-1]
                cs, ce = candidate["source"].get("line_start"), candidate["source"].get("line_end")
                if start and end and cs and ce and cs <= start <= end <= ce and candidate["name"] != symbol_node["name"]:
                    break
                stack.pop()
            if stack:
                symbol_node["parent_id"] = stack[-1]["id"]
            stack.append(symbol_node)
        nodes.extend(symbol_nodes)
        symbol_count += len(symbol_nodes)
        section_stack = []
        for i, heading in enumerate(file.get("headings", [])):
            level = heading.get("level", 1)
            while section_stack and section_stack[-1][0] >= level:
                section_stack.pop()
            identity = stable_id("section", file["id"], heading.get("line"), i)
            nodes.append({"id": identity, "name": heading.get("text", "Sekcja")[:300], "kind": "section", "path": path,
                "parent_id": section_stack[-1][1] if section_stack else file["id"], "repository_id": repo, "layer_ids": layers,
                "source": _source(file, repositories, heading.get("line"), heading.get("line")),
                "semantic": {"role": "Nagłówek dokumentu; treść dokumentu pozostaje w źródle.", "qualification": "SOURCE_HEADING"},
                "metadata": {"heading_level": level}})
            section_stack.append((level, identity))
            section_count += 1
        for key in sorted(file.get("metadata", {})):
            identity = stable_id("field", file["id"], key)
            nodes.append({"id": identity, "name": key, "kind": "field", "path": path, "parent_id": file["id"],
                "repository_id": repo, "layer_ids": layers, "source": {**_source(file, repositories), "pointer": "/" + key.replace("~", "~0").replace("/", "~1")},
                "semantic": {"role": "Nazwa pola metadanych; wartość i pozostałe pola dokumentu nie są kopiowane.", "qualification": "SOURCE_FIELD_NAME_ONLY"},
                "metadata": {"field_value": "OMITTED"}})
            field_count += 1
        for owner in file.get("owners", []):
            identity = stable_id("concept", repo, owner)
            nodes.append({"id": identity, "name": owner, "kind": "concept", "path": path, "parent_id": file["id"],
                "repository_id": repo, "layer_ids": ["governance"], "source": _source(file, repositories),
                "semantic": {"role": "Zadeklarowany właściciel znaczenia w źródłowym atlasie.", "qualification": "SOURCE_OWNER_DECLARATION_NOT_AUTHORITY"}, "metadata": {}})
            concept_count += 1
    missing_edges = []
    for i, edge in enumerate(dataset.get("edges", [])):
        if edge.get("s") not in file_map or edge.get("t") not in file_map:
            missing_edges.append({"index": i, "source": edge.get("s"), "target": edge.get("t"), "kind": edge.get("k")})
            continue
        catalog["relations"].append({"id": stable_id("source-edge", edge["s"], edge["t"], edge["k"], i),
            "source": edge["s"], "target": edge["t"], "kind": edge["k"],
            "qualification": edge.get("c", "STATIC_SOURCE_RELATION_NOT_RUNTIME_CALL"),
            "evidence": {"atlas_pointer": "$/edges/" + str(i), "reference": edge.get("e", ""), "count": edge.get("n", 1)},
            "metadata": {"runtime_observed": False, "causal_strength": "UNKNOWN", "latency": "UNKNOWN"}})
    catalog["coverage"] = {"status": "SOURCE_SNAPSHOT_WITH_EXPLICIT_GAPS", "source_kind": "USER_SUPPLIED_ATLAS",
        "live_observation": False, "runtime_observed": False, "source_mutation": False,
        "source_head": summary.get("source_head"), "source_tree": summary.get("source_tree"),
        "observed_at": observation.get("finished_at"), "files": len(dataset["files"]),
        "files_by_repository": dict(Counter(f["repo"] for f in dataset["files"])),
        "directories": len(dataset.get("directories", [])), "symbols": symbol_count, "sections": section_count,
        "metadata_field_names": field_count, "owner_concepts": concept_count,
        "source_relations": len(catalog["relations"]), "supplied_source_relations": len(dataset.get("edges", [])),
        "missing_relation_endpoints": missing_edges,
        "declared_atlas_totals": {key: summary.get(key) for key in ("file_cards", "directory_cards", "symbol_cards", "section_and_field_cards", "edges", "unresolved_expressions_and_imports", "native_file_relations", "signature_port_candidates")},
        "source_comparison": deepcopy(summary.get("comparison", {})),
        "source_capture": deepcopy(summary.get("capture", {})),
        "protected_files": sum(f.get("kind") == "PROTECTED_OPERATIONAL_ASSET" for f in dataset["files"]),
        "fully_semantically_reviewed_repository": False, "complete_dynamic_dependency_closure": False,
        "unresolved_expressions_and_imports": summary.get("unresolved_expressions_and_imports"),
        "excluded_directories": {key: value.get("excluded_directories", []) for key, value in roots.items()},
        "gaps": ["Atlas jest historyczną obserwacją; bieżące repozytoria i gałęzie wymagają odczytu Git.",
            "Import obejmuje wszystkie pliki, deklaracje i relacje obecne w dostarczonym zbiorze, nie cały możliwy graf runtime.",
            "Liczba relacji i pól w podsumowaniu atlasu obejmuje bogatsze projekcje, których pełnych rekordów nie ma w zbiorze HTML.",
            "Nierozstrzygnięte wyrażenia/importy nie są zastępowane domyślnymi wywołaniami.",
            "Repozytoria federacji bez zawartości w atlasie mają pokrycie NOT_IN_SUPPLIED_ATLAS; lokalna obecność pozostaje UNKNOWN.",
            "Sygnatury zachowują nazwy i rodzaje parametrów; wartości domyślne oraz treści źródeł są pominięte."]}
    issues = validate_catalog(catalog)
    if issues:
        raise ValueError(json.dumps(issues[:5], ensure_ascii=False))
    return catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "src/lion_studio/data/ai_platform_architecture.json.gz")
    args = parser.parse_args()
    payload = args.input.read_bytes()
    catalog = build_catalog(json.loads(payload.decode("utf-8-sig")), hashlib.sha256(payload).hexdigest())
    output = json.dumps(catalog, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(gzip.compress(output, compresslevel=9, mtime=0))
    print(json.dumps({"output": str(args.output), "bytes": args.output.stat().st_size,
        "nodes": len(catalog["nodes"]), "relations": len(catalog["relations"]), "coverage": catalog["coverage"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
