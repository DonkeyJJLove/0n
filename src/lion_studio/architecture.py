"""Portable architecture catalog, independent from the bounded 3D project view.

Catalogs describe source observations and editable design claims. Neither a path
reference, AST relationship nor geometric parent is evidence of a runtime call.
This module never imports, evaluates or runs catalogued source files.
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from copy import deepcopy
import gzip
import hashlib
import json
import math
from pathlib import Path

SCHEMA = "lion.architecture/v1"
DATA_PATH = Path(__file__).with_name("data") / "ai_platform_architecture.json.gz"
if not DATA_PATH.is_file():
    DATA_PATH = DATA_PATH.with_name("ai_platform_architecture.public.json.gz")
_BUNDLED = None


def stable_id(namespace: str, *parts) -> str:
    """Content-independent identity; changing a role preserves a source identity."""
    value = json.dumps([namespace, *parts], ensure_ascii=False, separators=(",", ":"))
    return namespace + ":" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]


def _integer(value, name, minimum=0, maximum=500):
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"{name}: oczekiwano liczby całkowitej {minimum}..{maximum}.")
    return value


def _finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def validate_catalog(catalog: dict) -> list[dict]:
    """Validate topology without confusing containment, layers and relations."""
    issues = []

    def issue(code, path, message):
        issues.append({"severity": "error", "code": code, "path": path, "message": message})

    if not isinstance(catalog, dict):
        return [{"severity": "error", "code": "CATALOG_TYPE", "path": "$", "message": "Katalog musi być obiektem."}]
    if catalog.get("schema") != SCHEMA:
        issue("CATALOG_SCHEMA", "$/schema", "Nieobsługiwany format katalogu architektury.")
    for key in ("catalog_id", "name"):
        if not isinstance(catalog.get(key), str) or not catalog[key].strip():
            issue("CATALOG_IDENTITY", "$/" + key, "Brak niepustej tożsamości lub nazwy.")
    maps = {}
    for key in ("repositories", "layers", "nodes", "relations", "processes", "sources"):
        value = catalog.get(key)
        if not isinstance(value, list):
            issue("CATALOG_ARRAY", "$/" + key, "Oczekiwano tablicy.")
            value = []
        if key in ("sources", "processes"):
            continue
        index = {}
        for i, entry in enumerate(value):
            path = f"$/{key}/{i}"
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not entry.get("id"):
                issue("CATALOG_ENTRY", path, "Element wymaga tekstowego id.")
                continue
            if entry["id"] in index:
                issue("CATALOG_DUPLICATE", path + "/id", "Powtórzona tożsamość.")
            index[entry["id"]] = entry
        maps[key] = index
    nodes = maps["nodes"]
    for identity, node in nodes.items():
        path = "$/nodes/" + identity
        if not isinstance(node.get("name"), str) or not isinstance(node.get("kind"), str) or not node.get("kind"):
            issue("CATALOG_NODE", path, "Węzeł wymaga name oraz kind.")
        parent = node.get("parent_id")
        if parent is not None and not isinstance(parent, str):
            issue("CATALOG_PARENT", path + "/parent_id", "Rodzic musi być tekstową tożsamością lub null.")
        elif parent is not None and parent not in nodes:
            issue("CATALOG_PARENT", path + "/parent_id", "Rodzic nie istnieje.")
        elif parent == identity:
            issue("CATALOG_CYCLE", path + "/parent_id", "Węzeł nie może zawierać samego siebie.")
        layers = node.get("layer_ids", [])
        if not isinstance(layers, list) or any(not isinstance(x, str) or x not in maps["layers"] for x in layers):
            issue("CATALOG_LAYER", path + "/layer_ids", "Warstwa musi istnieć w katalogu.")
        repo = node.get("repository_id")
        if repo is not None and (not isinstance(repo, str) or repo not in maps["repositories"]):
            issue("CATALOG_REPOSITORY", path + "/repository_id", "Nieznane repozytorium źródłowe.")
        if "path" in node and not isinstance(node["path"], str):
            issue("CATALOG_PATH", path + "/path", "Ścieżka musi być tekstem.")
        for key in ("semantic", "metadata", "design"):
            if key in node and not isinstance(node[key], dict):
                issue("CATALOG_MAPPING", path + "/" + key, "Oczekiwano obiektu.")
        design = node.get("design")
        if isinstance(design, dict):
            for key in ("name", "description", "kind"):
                if key in design and not isinstance(design[key], str):
                    issue("CATALOG_DESIGN", path + "/design/" + key, "Pole projektu musi być tekstem.")
            if "parent_id" in design and design["parent_id"] is not None and not isinstance(design["parent_id"], str):
                issue("CATALOG_DESIGN", path + "/design/parent_id", "Rodzic projektu musi być tekstem lub null.")
            elif "parent_id" in design and design["parent_id"] is not None and design["parent_id"] not in nodes:
                issue("CATALOG_DESIGN_PARENT", path + "/design/parent_id", "Rodzic projektu nie istnieje w katalogu.")
            position = design.get("position")
            if "position" in design and (not isinstance(position, list) or len(position) != 3 or not all(_finite_number(x) for x in position)):
                issue("CATALOG_DESIGN", path + "/design/position", "Położenie wymaga trzech skończonych liczb.")
            for key, expected in (("parameters", dict), ("tiles", list), ("sources", list)):
                if key in design and not isinstance(design[key], expected):
                    issue("CATALOG_DESIGN", path + "/design/" + key, "Niepoprawny rodzaj pola projektu.")
        source = node.get("source", {})
        if not isinstance(source, dict):
            issue("CATALOG_SOURCE", path + "/source", "Źródło musi być obiektem.")
        else:
            for key in ("repo_id", "path", "commit", "tree", "blob", "sha256", "url", "local_path", "status", "pointer"):
                if key in source and source[key] is not None and not isinstance(source[key], str):
                    issue("CATALOG_SOURCE", path + "/source/" + key, "Pole źródła musi być tekstem lub null.")
            start, end = source.get("line_start"), source.get("line_end")
            if start is not None and (isinstance(start, bool) or not isinstance(start, int) or start < 1):
                issue("CATALOG_RANGE", path + "/source/line_start", "Początek zakresu musi być dodatnią liczbą całkowitą.")
            elif end is not None and (isinstance(end, bool) or not isinstance(end, int) or end < (start or 1)):
                issue("CATALOG_RANGE", path + "/source/line_end", "Koniec zakresu nie może poprzedzać początku.")
    # Iterative parent walk supports deep source trees without recursion limits.
    done = set()
    for identity in nodes:
        if identity in done:
            continue
        route, active = [], set()
        current = identity
        while isinstance(current, str) and current in nodes and current not in done:
            if current in active:
                issue("CATALOG_CYCLE", "$/nodes/" + identity, "Cykl zawierania w katalogu.")
                break
            active.add(current)
            route.append(current)
            current = nodes[current].get("parent_id")
        done.update(route)
    # Design containment is a separate topology over the same complete catalog.
    # Missing overrides inherit source parents, so a short bounded view cannot
    # hide a cycle through objects omitted from that particular view.
    done = set()
    for identity in nodes:
        if identity in done:
            continue
        route, active = [], set()
        current = identity
        while isinstance(current, str) and current in nodes and current not in done:
            if current in active:
                issue("CATALOG_DESIGN_CYCLE", "$/nodes/" + identity + "/design/parent_id", "Cykl zawierania w projekcie architektury.")
                break
            active.add(current)
            route.append(current)
            current_node = nodes[current]
            design = current_node.get("design")
            current = design["parent_id"] if isinstance(design, dict) and "parent_id" in design else current_node.get("parent_id")
        done.update(route)
    for identity, relation in maps["relations"].items():
        for key in ("source", "target"):
            endpoint = relation.get(key)
            if not isinstance(endpoint, str) or endpoint not in nodes:
                issue("CATALOG_ENDPOINT", f"$/relations/{identity}/{key}", "Relacja wskazuje nieistniejący węzeł.")
        if not isinstance(relation.get("kind"), str) or not relation.get("kind"):
            issue("CATALOG_RELATION_KIND", f"$/relations/{identity}/kind", "Brak typu relacji.")
        for key in ("semantic", "metadata", "design", "evidence", "source_ref"):
            if key in relation and not isinstance(relation[key], dict):
                issue("CATALOG_MAPPING", f"$/relations/{identity}/{key}", "Oczekiwano obiektu.")
        design = relation.get("design")
        if isinstance(design, dict):
            for key, expected in (("metadata", dict), ("gate", dict), ("bindings", list)):
                if key in design and not isinstance(design[key], expected):
                    issue("CATALOG_DESIGN", f"$/relations/{identity}/design/{key}", "Niepoprawny rodzaj pola projektu relacji.")
            for key in ("name", "kind", "description"):
                if key in design and not isinstance(design[key], str):
                    issue("CATALOG_DESIGN", f"$/relations/{identity}/design/{key}", "Pole projektu relacji musi być tekstem.")
            for key in ("source", "target"):
                endpoint = design.get(key, relation.get(key))
                endpoint_id = endpoint.get("artifact_id") if isinstance(endpoint, dict) else endpoint
                if not isinstance(endpoint_id, str) or endpoint_id not in nodes:
                    issue("CATALOG_DESIGN_ENDPOINT", f"$/relations/{identity}/design/{key}", "Projekt relacji wskazuje nieistniejący węzeł.")
                addressed = design.get(key + "_endpoint")
                if key + "_endpoint" in design:
                    if not isinstance(addressed, dict):
                        issue("CATALOG_DESIGN_ENDPOINT", f"$/relations/{identity}/design/{key}_endpoint", "Adres portu wymaga obiektu.")
                    else:
                        for field in ("artifact_id", "tile_id", "port_id"):
                            if field in addressed and (not isinstance(addressed[field], str) or not addressed[field]):
                                issue("CATALOG_DESIGN_ENDPOINT", f"$/relations/{identity}/design/{key}_endpoint/{field}", "Adres portu wymaga tekstowej tożsamości.")
                        if "artifact_id" in addressed and addressed["artifact_id"] != endpoint_id:
                            issue("CATALOG_DESIGN_ENDPOINT", f"$/relations/{identity}/design/{key}_endpoint/artifact_id", "Adres portu i węzeł końca relacji muszą być zgodne.")
    if not isinstance(catalog.get("coverage"), dict):
        issue("CATALOG_COVERAGE", "$/coverage", "Katalog wymaga jawnego opisu pokrycia.")
    return issues


def load_catalog(path: str | Path) -> dict:
    path = Path(path)
    # Bounded decompression prevents a small untrusted archive exhausting memory.
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as stream:
        payload = stream.read(128 * 1024 * 1024 + 1)
    if len(payload) > 128 * 1024 * 1024:
        raise ValueError("Katalog przekracza limit 128 MiB po dekompresji.")
    catalog = json.loads(payload.decode("utf-8-sig"))
    issues = validate_catalog(catalog)
    if issues:
        raise ValueError("Nieprawidłowy katalog: " + issues[0]["message"])
    return catalog


def bundled_catalog() -> dict:
    """Return an isolated copy, so manual edits never modify the shipped snapshot."""
    global _BUNDLED
    if _BUNDLED is None:
        _BUNDLED = load_catalog(DATA_PATH)
    return deepcopy(_BUNDLED)


def _index(catalog):
    nodes = {node["id"]: node for node in catalog.get("nodes", [])}
    children, incoming, outgoing = defaultdict(list), defaultdict(list), defaultdict(list)
    for node in nodes.values():
        children[node.get("parent_id")].append(node["id"])
    for identities in children.values():
        identities.sort(key=lambda x: (nodes[x].get("kind") != "directory", nodes[x].get("path", ""), nodes[x].get("name", ""), x))
    for relation in catalog.get("relations", []):
        incoming[relation["target"]].append(relation)
        outgoing[relation["source"]].append(relation)
    return nodes, children, incoming, outgoing


def _design_endpoint(relation, key):
    """Replay canonical catalog IDs plus optional tile/port address details."""
    design = relation.get("design", {})
    endpoint = design.get(key, relation[key]) if isinstance(design, dict) else relation[key]
    if isinstance(endpoint, dict):
        result = deepcopy(endpoint)
    else:
        result = {"artifact_id": endpoint}
    addressed = design.get(key + "_endpoint") if isinstance(design, dict) else None
    if isinstance(addressed, dict):
        result.update(deepcopy(addressed))
        # The canonical endpoint ID wins; the other dictionary supplies ports.
        result["artifact_id"] = endpoint.get("artifact_id") if isinstance(endpoint, dict) else endpoint
    return result


def _compact(node, children):
    compact = {**{key: deepcopy(node.get(key)) for key in ("id", "name", "kind", "parent_id", "layer_ids", "repository_id", "path", "source", "semantic")},
               "child_count": len(children.get(node["id"], []))}
    design = node.get("design", {})
    if isinstance(design, dict):
        for key in ("name", "kind"):
            if key in design:
                compact["source_" + key] = compact[key]
                compact[key] = design[key]
        compact["has_design_overlay"] = bool(design)
    return compact


def catalog_summary(catalog: dict) -> dict:
    nodes, children, _, _ = _index(catalog)
    counts = Counter(layer for node in nodes.values() for layer in node.get("layer_ids", []))
    return {"schema": catalog["schema"], "catalog_id": catalog["catalog_id"], "name": catalog["name"],
            "node_count": len(nodes), "relation_count": len(catalog.get("relations", [])),
            "repository_count": len(catalog.get("repositories", [])),
            "kinds": dict(sorted(Counter(node["kind"] for node in nodes.values()).items())),
            "relation_kinds": dict(sorted(Counter(r["kind"] for r in catalog.get("relations", [])).items())),
            "layers": [{**deepcopy(layer), "count": counts[layer["id"]]} for layer in catalog.get("layers", [])],
            "repositories": deepcopy(catalog.get("repositories", [])), "coverage": deepcopy(catalog.get("coverage", {})),
            "process_count": len(catalog.get("processes", [])),
            "roots": [_compact(nodes[x], children) for x in children.get(None, [])]}


def query_catalog(catalog: dict, query: str = "", kind: str = "", layer: str = "", parent_id=None,
                  offset: int = 0, limit: int = 100) -> dict:
    offset = _integer(offset, "offset", 0, 10_000_000)
    limit = _integer(limit, "limit", 1, 500)
    if not all(isinstance(x, str) for x in (query, kind, layer)):
        raise ValueError("query, kind oraz layer muszą być tekstem.")
    if parent_id is not None and not isinstance(parent_id, str):
        raise ValueError("parent_id musi być tekstem lub null.")
    nodes, children, _, _ = _index(catalog)
    if parent_id and parent_id not in nodes:
        raise ValueError("Nieznany rodzic w katalogu.")
    identities = children.get(parent_id or None, []) if parent_id is not None else list(nodes)
    words = query.casefold().split()
    found = []
    for identity in identities:
        node = nodes[identity]
        if kind and node.get("kind") != kind:
            continue
        if layer and layer not in node.get("layer_ids", []):
            continue
        searchable = " ".join(str(node.get(k, "")) for k in ("id", "name", "path", "kind", "repository_id"))
        searchable += " " + str(node.get("semantic", {}).get("role", ""))
        if words and not all(word in searchable.casefold() for word in words):
            continue
        found.append(identity)
    found.sort(key=lambda x: (nodes[x].get("repository_id", ""), nodes[x].get("path", ""), nodes[x].get("kind", ""), nodes[x].get("name", ""), x))
    return {"items": [_compact(nodes[x], children) for x in found[offset:offset + limit]],
            "total": len(found), "offset": offset, "limit": limit, "has_more": offset + limit < len(found)}


def node_detail(catalog: dict, node_id: str, offset: int = 0, limit: int = 100) -> dict:
    offset = _integer(offset, "offset", 0, 10_000_000)
    limit = _integer(limit, "limit", 1, 500)
    nodes, children, incoming, outgoing = _index(catalog)
    if node_id not in nodes:
        raise ValueError("Nieznany węzeł katalogu.")
    ancestors, visited = [], {node_id}
    parent = nodes[node_id].get("parent_id")
    while parent in nodes and parent not in visited:
        visited.add(parent)
        ancestors.append(_compact(nodes[parent], children))
        parent = nodes[parent].get("parent_id")
    ancestors.reverse()
    return {"node": deepcopy(nodes[node_id]), "ancestors": ancestors,
            "incoming": deepcopy(incoming[node_id][offset:offset + limit]),
            "outgoing": deepcopy(outgoing[node_id][offset:offset + limit]),
            "incoming_total": len(incoming[node_id]), "outgoing_total": len(outgoing[node_id]),
            "children_count": len(children[node_id]), "offset": offset, "limit": limit}


def project_view(catalog: dict, node_id: str | None = None, depth: int = 1, max_nodes: int = 300) -> dict:
    """Create an editable bounded projection; never truncate the stored catalog."""
    from .seeds import _artifact, _base, _port, _relation, _ring, _tile

    depth = _integer(depth, "depth", 0, 20)
    max_nodes = _integer(max_nodes, "max_nodes", 1, 450)
    nodes, children, incoming, outgoing = _index(catalog)
    if node_id is not None and node_id not in nodes:
        raise ValueError("Nieznany węzeł widoku.")
    roots = [node_id] if node_id else children.get(None, [])
    wanted, seen = [], set()
    queue = deque((identity, 0) for identity in roots)
    while queue:
        identity, level = queue.popleft()
        if identity in seen:
            continue
        seen.add(identity)
        wanted.append(identity)
        if level < depth:
            queue.extend((child, level + 1) for child in children.get(identity, []))
    ancestors = []
    parent = nodes[node_id].get("parent_id") if node_id else None
    while parent in nodes and parent not in ancestors:
        ancestors.append(parent)
        parent = nodes[parent].get("parent_id")
    # Selected object always fits, even when ancestry alone exceeds the view limit.
    all_requested = list(reversed(ancestors)) + wanted
    selected = all_requested[:max_nodes]
    if node_id and node_id not in selected:
        selected = wanted[:max_nodes]
    selected_set = set(selected)
    project = _base(catalog["name"] + " · " + (nodes[node_id]["name"] if node_id else "przegląd"), "architecture_view")
    project["project_id"] = stable_id("architecture-view", catalog["catalog_id"], node_id, depth, max_nodes)
    effective = [(r, _design_endpoint(r, "source"), _design_endpoint(r, "target")) for r in catalog.get("relations", [])]
    view_relations = [r for r, source, target in effective if source["artifact_id"] in selected_set and target["artifact_id"] in selected_set]
    shown_relations = view_relations[:2000]
    project["metadata"].update(initial_scope=node_id, initial_selection=node_id or (selected[0] if selected else None),
        architecture_catalog_id=catalog["catalog_id"], catalog_view={"schema": SCHEMA, "catalog_id": catalog["catalog_id"],
            "root_node_id": node_id, "node_id": node_id, "revision": catalog.get("revision", 0), "depth": depth, "catalog_nodes": len(nodes),
            "catalog_relations": len(catalog.get("relations", [])), "requested_nodes": len(all_requested),
            "view_nodes": len(selected), "omitted_nodes": len(all_requested) - len(selected),
            "view_relations": len(shown_relations), "omitted_internal_relations": len(view_relations) - len(shown_relations),
            "external_relations": sum(source["artifact_id"] in selected_set or target["artifact_id"] in selected_set for _, source, target in effective) - len(view_relations),
            "truncated": len(all_requested) > len(selected) or len(view_relations) > len(shown_relations),
            "catalog_preserved": True, "projection_is_not_full_catalog": True},
        architecture_layers=deepcopy(catalog.get("layers", [])), source_coverage=deepcopy(catalog.get("coverage", {})))
    for identity in selected:
        node = nodes[identity]
        parent = node.get("parent_id") if node.get("parent_id") in selected_set else None
        siblings = [x for x in children.get(node.get("parent_id"), []) if x in selected_set]
        position = _ring(siblings.index(identity), len(siblings), 5) if len(siblings) > 1 else [0, 0, 0]
        source = node.get("source", {})
        source_ref = {"repo": node.get("repository_id", ""), "path": source.get("path", ""),
            "ref": source.get("commit") or "LOCAL_SNAPSHOT_UNVERIFIED", "sha256": source.get("sha256") or "",
            "status": source.get("status", "UNKNOWN"), "pointer": f"L{source.get('line_start') or 1}",
            "url": source.get("url"), "runtime_verified_here": False}
        artifact = _artifact(identity, node["name"], node["kind"], parent, position,
            node.get("semantic", {}).get("role", ""), [source_ref], architecture_node_id=identity,
            catalog_node_id=identity, architecture_catalog_id=catalog["catalog_id"], architecture_layers=node.get("layer_ids", []),
            source_binding=deepcopy(source), source_qualification=node.get("semantic", {}).get("qualification", "UNKNOWN"))
        artifact["axes"].update(evidence="SOURCE_DERIVED_VIEW", materialization="SOURCE_DESCRIPTOR",
            currentness="SNAPSHOT_ONLY", temporal="HISTORICAL", detail="L4")
        artifact["tiles"] = [_tile(identity, "provenance", "Źródło i zakres", role="source_reference"),
                              _tile(identity, "composition", "Zawieranie i warstwy", role="architecture_projection")]
        if "contracts" in node.get("layer_ids", []):
            artifact["tiles"].append(_tile(identity, "contract", "Kontrakt źródłowy", role="source_contract"))
        signature = node.get("metadata", {}).get("signature_contract", {})
        if isinstance(signature, dict) and signature.get("kind") == "callable":
            primitive = {"str": "string", "int": "integer", "float": "number", "bool": "boolean", "list": "array", "dict": "object"}
            candidate_ports = [_port("arg:" + p["name"], "in", primitive.get(p.get("annotation"), "any"), name=p["name"])
                               for p in signature.get("parameters", []) if p.get("name") not in ("self", "cls")]
            artifact["tiles"].append(_tile(identity, "input", "Parametry deklaracji", role="source_signature_candidate", ports=candidate_ports))
            artifact["tiles"].append(_tile(identity, "output", "Wynik deklaracji", role="source_signature_candidate",
                ports=[_port("return", "out", primitive.get(signature.get("returns"), "any"), name="return")]))
            artifact["metadata"].update(signature_contract=deepcopy(signature),
                port_qualification="STATIC_SIGNATURE_CANDIDATES_NO_VALUES_OR_RUNTIME_BINDING")
        design = node.get("design", {})
        if isinstance(design, dict):
            revision = design.get("source_artifact_revision")
            if isinstance(revision, int) and not isinstance(revision, bool) and revision >= 1:
                artifact["revision"] = revision
            for key in ("name", "description", "kind", "position", "size", "parameters", "tiles", "owner_ref", "axes", "sources"):
                if key in design:
                    artifact[key] = deepcopy(design[key])
            if isinstance(design.get("metadata"), dict):
                reserved = {"catalog_node_id", "architecture_node_id", "architecture_catalog_id", "source_binding", "source_qualification", "architecture_layers", "signature_contract", "port_qualification", "design_overlay"}
                artifact["metadata"].update({k: deepcopy(v) for k, v in design["metadata"].items() if k not in reserved})
            if "parent_id" in design and (design["parent_id"] is None or design["parent_id"] in selected_set):
                artifact["parent_id"] = design["parent_id"]
            if design:
                artifact["metadata"]["design_overlay"] = True
        project["artifacts"].append(artifact)
    if node_id and not any(a.get("parent_id") == node_id for a in project["artifacts"]):
        selected_artifact = next((a for a in project["artifacts"] if a["id"] == node_id), None)
        project["metadata"]["initial_scope"] = selected_artifact.get("parent_id") if selected_artifact else None
    types = {r["id"] for r in project["relation_types"]}
    for relation in shown_relations:
        # Native names can coincide with executable dataflow semantics: prefixing
        # guarantees a source relationship cannot become an executable binding.
        kind = "source:" + relation["kind"]
        if kind not in types:
            project["relation_types"].append({"id": kind, "label": relation["kind"], "description": "Relacja opisu źródłowego, bez potwierdzenia wykonania."})
            types.add(kind)
        edge = _relation(relation["id"], relation["source"], relation["target"], kind, relation["kind"],
            architecture_relation_id=relation["id"], catalog_relation_id=relation["id"],
            qualification=relation.get("qualification", relation.get("semantic", {}).get("qualification", "UNKNOWN")),
            source_evidence=deepcopy(relation.get("evidence", relation.get("source_ref", {}))), runtime_observed=False)
        design = relation.get("design", {})
        if isinstance(design, dict):
            for key in ("name", "kind", "description", "gate", "bindings", "source_revision", "target_revision", "contract_ref", "polarity", "modality", "critical", "axes", "sources"):
                if key in design:
                    edge[key] = deepcopy(design[key])
            for key in ("source", "target"):
                endpoint = _design_endpoint(relation, key)
                if endpoint.get("artifact_id") in selected_set:
                    edge[key] = endpoint
            if isinstance(design.get("metadata"), dict):
                reserved = {"catalog_relation_id", "architecture_relation_id", "qualification", "source_evidence", "runtime_observed"}
                edge["metadata"].update({key: deepcopy(value) for key, value in design["metadata"].items()
                                         if key not in reserved and not key.startswith("navigation")})
        project["relations"].append(edge)
    return project
