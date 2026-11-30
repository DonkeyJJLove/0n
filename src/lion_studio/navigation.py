"""Lazy, reversible scope projections of a complete architecture catalog.

A rendered branch is a view over catalog identities. Aggregated lines summarize
source edges crossing child branches; they are never new runtime connections.
The source tree and the proposed containment tree remain separate coordinates.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import math
from pathlib import PurePosixPath, PureWindowsPath

from .architecture import (_design_endpoint, _integer, project_view, stable_id,
                           validate_catalog)
from .seeds import _artifact, _relation, _ring, _tile

DRAFT_SCHEMA = "lion.navigation-draft/v1"
MAX_CHILDREN = 300
MAX_ANCESTORS = 64
MAX_CONTEXT = 64
MAX_BREADCRUMBS = 256
_CONTAINMENT_KINDS = frozenset({"contains", "containment", "parent_of", "child_of", "lexical_contains"})
_RESERVED_NODE_METADATA = frozenset({"catalog_node_id", "architecture_node_id", "architecture_catalog_id",
    "source_binding", "source_qualification", "architecture_layers", "navigation", "navigation_role",
    "navigation_target_id", "navigation_context", "navigation_skip_merge", "navigation_child_count",
    "navigation_children_loaded"})
_RESERVED_RELATION_METADATA = frozenset({"catalog_relation_id", "architecture_relation_id", "qualification",
    "source_evidence", "runtime_observed"})


def apply_draft(catalog: dict, draft: dict | None) -> dict:
    """Apply unsaved design records to a copy, retaining immutable source facts.

    Existing records accept only a ``design`` overlay. New records use the
    catalog node/relation shape and explicitly declared source qualification.
    A full existing record is accepted if its non-design fields are unchanged.
    """
    result = deepcopy(catalog)
    if draft is None:
        return result
    if not isinstance(draft, dict) or draft.get("schema") != DRAFT_SCHEMA:
        raise ValueError("Nieobsługiwany format roboczej nawigacji.")
    if draft.get("catalog_id") != catalog["catalog_id"]:
        raise ValueError("Szkic nawigacji należy do innego katalogu.")
    revision = draft.get("revision")
    if type(revision) is not int or revision != catalog.get("revision", 0):
        raise ValueError("Szkic nawigacji wymaga tej samej przypiętej rewizji katalogu.")
    for collection in ("nodes", "relations"):
        records = draft.get(collection)
        if not isinstance(records, list):
            raise ValueError("Szkic wymaga tablic nodes i relations.")
        index = {record["id"]: record for record in result[collection]}
        seen = set()
        for record in records:
            if not isinstance(record, dict) or not isinstance(record.get("id"), str) or not record["id"]:
                raise ValueError("Rekord szkicu wymaga tekstowego id.")
            identity = record["id"]
            if identity in seen:
                raise ValueError("Powtórzone id w szkicu nawigacji.")
            seen.add(identity)
            if identity in index:
                existing = index[identity]
                if any(key not in ("id", "design") and value != existing.get(key)
                       for key, value in record.items()):
                    raise ValueError("Szkic może zmieniać opis projektu, nie źródłowe fakty Git.")
                overlay = record.get("design", {})
                if not isinstance(overlay, dict):
                    raise ValueError("Nakładka design musi być obiektem.")
                existing.setdefault("design", {}).update(deepcopy(overlay))
            else:
                new_record = deepcopy(record)
                result[collection].append(new_record)
                index[identity] = new_record
    errors = [issue for issue in validate_catalog(result) if issue["severity"] == "error"]
    if errors:
        raise ValueError(errors[0]["code"] + ": " + errors[0]["message"])
    return result


def _topology(catalog, mode):
    nodes = {node["id"]: node for node in catalog["nodes"]}
    parents, children = {}, defaultdict(list)
    for identity, node in nodes.items():
        design = node.get("design", {})
        parent = design["parent_id"] if mode == "design" and "parent_id" in design else node.get("parent_id")
        if parent is not None and parent not in nodes:
            raise ValueError("Rodzic nawigacji nie istnieje w katalogu.")
        parents[identity] = parent
        children[parent].append(identity)
    # A single memoized walk checks all paths, including cycles outside this view.
    done = set()
    for identity in nodes:
        route, active, current = [], set(), identity
        while current is not None and current not in done:
            if current in active:
                raise ValueError("Cykl zawierania w topologii nawigacji.")
            active.add(current)
            route.append(current)
            current = parents[current]
        done.update(route)
    for identities in children.values():
        identities.sort(key=lambda identity: (nodes[identity].get("kind") != "directory",
            nodes[identity].get("path", ""), nodes[identity].get("name", ""), identity))
    return nodes, parents, children


def _location(node, repositories):
    source = node.get("source", {})
    repo_id = source.get("repo_id") or node.get("repository_id")
    repository = repositories.get(repo_id, {})
    path = source.get("path", node.get("path"))
    local_path = source.get("local_path")
    qualification = "SOURCE_REFERENCE" if local_path else "UNKNOWN"
    if not local_path and repository.get("local_path") and isinstance(path, str):
        base = repository["local_path"]
        cls = PureWindowsPath if "\\" in base or (len(base) > 1 and base[1] == ":") else PurePosixPath
        local_path = str(cls(base).joinpath(*path.replace("\\", "/").split("/")))
        qualification = "DECLARED_PATH_REFERENCE_NOT_FILE_EXISTENCE"
    return {"repo_id": repo_id, "commit": source.get("commit"),
        "identity": source.get("identity") or repository.get("source_basis"),
        "snapshot_digest": source.get("snapshot_digest") or repository.get("snapshot_digest"),
        "ref": source.get("ref") or repository.get("selected_ref") or repository.get("ref") or repository.get("branch"),
        "path": path, "local_path": local_path, "local_path_qualification": qualification,
        "status": source.get("status", "UNKNOWN"), "url": source.get("url"),
        "line_start": source.get("line_start"), "line_end": source.get("line_end"),
        "blob": source.get("blob"), "sha256": source.get("sha256")}


def _owners(nodes, parents, scope_id):
    """Nearest direct child below scope, in O(nodes), without recursive descent."""
    memo = {scope_id: None} if scope_id is not None else {}
    for identity in nodes:
        if identity in memo:
            continue
        current, route = identity, []
        while current not in memo and current is not None:
            parent = parents[current]
            if parent == scope_id:
                memo[current] = current
                break
            route.append(current)
            current = parent
        owner = memo.get(current)
        for item in reversed(route):
            memo[item] = owner
    return memo


def scope_view(catalog: dict, node_id: str | None = None, mode: str = "design", offset: int = 0,
               limit: int = 120, draft: dict | None = None, relation_limit: int = 500,
               context_limit: int = 12) -> dict:
    """Return one lazily loaded scope, with explicit source and boundary context.

    The full catalog is never truncated or modified. ``node_id=None`` is the
    catalog root coordinate; a leaf retains its own scope even when empty.
    Paging loads direct children rather than a global breadth-first prefix.
    """
    if mode not in ("design", "git"):
        raise ValueError("Tryb nawigacji musi być design albo git.")
    offset = _integer(offset, "offset", 0, 10_000_000)
    limit = _integer(limit, "limit", 1, MAX_CHILDREN)
    relation_limit = _integer(relation_limit, "relation_limit", 0, 2000)
    context_limit = _integer(context_limit, "context_limit", 1, MAX_CONTEXT)
    effective = apply_draft(catalog, draft) if draft is not None else catalog
    nodes, parents, children = _topology(effective, mode)
    if node_id is not None and (not isinstance(node_id, str) or node_id not in nodes):
        raise ValueError("Nieznany węzeł nawigacji.")
    repositories = {repository["id"]: repository for repository in effective.get("repositories", [])}
    child_ids = children.get(node_id, [])
    selected = child_ids[offset:offset + limit]
    columns = max(1, math.ceil(math.sqrt(len(selected))))
    rows = max(1, math.ceil(len(selected) / columns))
    selected_indices = {identity: index for index, identity in enumerate(selected)}
    visible = set(selected)
    ancestry, parent = [], parents[node_id] if node_id else None
    while parent is not None:
        ancestry.append(parent)
        parent = parents[parent]
    ancestry.reverse()
    breadcrumb_ids = ancestry + ([node_id] if node_id else [])
    ancestor_ids = ancestry[-MAX_ANCESTORS:]
    included = ancestor_ids + ([node_id] if node_id else []) + selected
    included_set = set(included)
    # project_view provides source signatures, tiles and reviewed design fields.
    # Flatten only a private view input, then restore the chosen coordinates.
    flat_nodes = []
    for identity in included:
        node = deepcopy(nodes[identity])
        node["parent_id"] = None
        if isinstance(node.get("design"), dict):
            node["design"].pop("parent_id", None)
            # Generated navigation metadata cannot be replayed by design overlays.
            node["design"]["metadata"] = {key: value for key, value in node["design"].get("metadata", {}).items()
                                             if key not in _RESERVED_NODE_METADATA}
        flat_nodes.append(node)
    subset = {**effective, "nodes": flat_nodes, "relations": []}
    project = project_view(subset, depth=0, max_nodes=450)
    project["project_id"] = stable_id("architecture-scope", effective["catalog_id"], mode, node_id)
    project["name"] = effective["name"] + " · " + (nodes[node_id].get("design", {}).get("name", nodes[node_id]["name"]) if node_id else "katalog")
    artifacts = {artifact["id"]: artifact for artifact in project["artifacts"]}
    for identity, artifact in artifacts.items():
        node = nodes[identity]
        role = "scope" if identity == node_id else "child" if identity in visible else "ancestor"
        artifact["parent_id"] = parents[identity] if parents[identity] in included_set else None
        if role == "child" and "position" not in node.get("design", {}):
            index = selected_indices[identity]
            artifact["position"] = [round((index % columns - (columns - 1) / 2) * 7.5, 4), 0,
                                    round((index // columns - (rows - 1) / 2) * 7.5, 4)]
        artifact["metadata"].update(navigation_role=role, navigation_skip_merge=role == "ancestor",
            navigation_context=role == "ancestor", navigation_child_count=len(children.get(identity, [])),
            navigation_children_loaded=len(selected) if identity == node_id else 0,
            navigation={"child_count": len(children.get(identity, [])), "source_parent_id": node.get("parent_id"),
                "design_parent_id": node.get("design", {}).get("parent_id", node.get("parent_id")),
                "source_location": _location(node, repositories)})
    owners = _owners(nodes, parents, node_id)
    grouped, internal_by_child = {}, defaultdict(int)
    boundary_targets = {}
    omitted_boundary_relations = 0
    containment_count = 0
    incident_count = 0

    def representation(identity):
        if identity in visible:
            return identity
        owner = owners.get(identity)
        if owner in visible:
            return owner
        # Unloaded sibling pages use their branch as a navigable boundary.
        target = owner if owner is not None else identity
        if target not in boundary_targets:
            if len(boundary_targets) >= context_limit:
                return None
            boundary_targets[target] = stable_id("scope-boundary", effective["catalog_id"], mode, node_id, target)
        return boundary_targets[target]

    for record in sorted(effective.get("relations", []), key=lambda item: item["id"]):
        design = record.get("design", {}) if mode == "design" else {}
        endpoint_ids = []
        for side in ("source", "target"):
            endpoint = _design_endpoint(record, side) if mode == "design" else {"artifact_id": record[side]}
            endpoint_ids.append(endpoint["artifact_id"])
        source, target = endpoint_ids
        if source not in nodes or target not in nodes:
            continue
        source_owner, target_owner = owners.get(source), owners.get(target)
        source_inside = source_owner in visible or source == node_id
        target_inside = target_owner in visible or target == node_id
        if not (source_inside or target_inside):
            continue
        kind = design.get("kind", record["kind"])
        if kind.casefold() in _CONTAINMENT_KINDS:
            containment_count += 1
            continue
        incident_count += 1
        if source_owner is not None and source_owner == target_owner and source_owner in visible:
            internal_by_child[source_owner] += 1
            continue
        shown_source, shown_target = representation(source), representation(target)
        if shown_source is None or shown_target is None:
            omitted_boundary_relations += 1
            continue
        exact = source in visible and target in visible
        key = ("exact", record["id"]) if exact else ("aggregate", shown_source, shown_target, kind)
        group = grouped.setdefault(key, {"source": shown_source, "target": shown_target,
            "kind": kind, "exact": exact, "records": [], "source_relation_ids": []})
        group["records"].append(record)
        group["source_relation_ids"].append(record["id"])
    groups = list(grouped.values())
    groups.sort(key=lambda group: (not group["exact"], group["source"], group["target"], group["kind"], group["source_relation_ids"][0]))
    shown_groups = groups[:relation_limit]
    used_contexts = {endpoint for group in shown_groups for endpoint in (group["source"], group["target"])}
    context_targets = [(target, identity) for target, identity in boundary_targets.items() if identity in used_contexts]
    grid_radius = math.hypot((columns - 1) * 7.5 / 2, (rows - 1) * 7.5 / 2)
    visible_radius = max((math.hypot(artifacts[identity]["position"][0], artifacts[identity]["position"][2])
                          + artifacts[identity].get("size", 1) * 2 for identity in selected), default=0)
    boundary_radius = max(grid_radius + 9, visible_radius + 7, len(context_targets) * 7.5 / (2 * math.pi))
    for context_index, (target, identity) in enumerate(context_targets):
        node = nodes[target]
        ring_position = _ring(context_index, len(context_targets), boundary_radius)
        artifact = _artifact(identity, "↗ " + node.get("design", {}).get("name", node["name"]), "context_boundary", node_id,
            [ring_position[0], 0, ring_position[1]],
            "Kontekst relacji poza bieżącą stroną zakresu; to reprezentacja źródła, nie nowy podartefakt.",
            navigation_role="context_boundary", navigation_context=True, navigation_skip_merge=True,
            navigation_target_id=target, source_binding=deepcopy(node.get("source", {})),
            source_qualification="BOUNDARY_REFERENCE_NOT_CATALOG_CHILD",
            navigation={"child_count": len(children.get(target, [])), "source_location": _location(node, repositories),
                        "target_id": target, "scope_endpoint": target == node_id})
        artifact["tiles"] = [_tile(identity, "context", "Granica zakresu", role="navigation_boundary")]
        project["artifacts"].append(artifact)
        artifacts[identity] = artifact
    exact_count = aggregate_count = 0
    relation_types = {entry["id"] for entry in project["relation_types"]}
    for group in shown_groups:
        record = group["records"][0]
        design = record.get("design", {}) if mode == "design" else {}
        if group["exact"]:
            exact_count += 1
            kind = design.get("kind", "source:" + record["kind"])
            edge = _relation(record["id"], group["source"], group["target"], kind,
                design.get("name", record["kind"]), catalog_relation_id=record["id"], architecture_relation_id=record["id"],
                qualification=record.get("qualification", record.get("semantic", {}).get("qualification", "UNKNOWN")),
                source_evidence=deepcopy(record.get("evidence", record.get("source_ref", {}))), runtime_observed=False)
            for key in ("description", "gate", "bindings", "source_revision", "target_revision", "contract_ref", "polarity", "modality", "critical", "axes", "sources"):
                if key in design:
                    edge[key] = deepcopy(design[key])
            for side in ("source", "target"):
                if mode == "design":
                    edge[side] = _design_endpoint(record, side)
            edge["metadata"].update({key: deepcopy(value) for key, value in design.get("metadata", {}).items()
                if key not in _RESERVED_RELATION_METADATA and not key.startswith("navigation")})
            edge["metadata"].update(navigation_projection="EXACT_SOURCE_RELATION", navigation_skip_merge=False)
        else:
            aggregate_count += 1
            kind = "aggregate:" + group["kind"]
            rid = stable_id("scope-relation", effective["catalog_id"], mode, node_id, group["source"], group["target"], group["kind"])
            edge = _relation(rid, group["source"], group["target"], kind,
                group["kind"] + " × " + str(len(group["records"])),
                qualification="AGGREGATED_SOURCE_RELATIONS", navigation_projection="AGGREGATED_SOURCE_RELATIONS",
                navigation_skip_merge=True, navigation_aggregate=True, runtime_observed=False,
                source_relation_ids=group["source_relation_ids"], source_relation_count=len(group["records"]),
                examples=[{"id": item["id"], "source": item["source"], "target": item["target"],
                           "kind": item["kind"], "qualification": item.get("qualification", item.get("semantic", {}).get("qualification", "UNKNOWN"))}
                          for item in group["records"][:5]])
            edge["description"] = "Podsumowanie relacji źródłowych między gałęziami. Nie definiuje nowego połączenia wykonawczego."
            # These pins identify this derived view only. Actual source pins and
            # relation identities remain in source_relation_ids; a regenerated
            # summary must not produce an uneditable STALE warning after rename.
            edge["source_revision"] = artifacts[group["source"]]["revision"]
            edge["target_revision"] = artifacts[group["target"]]["revision"]
        if kind not in relation_types:
            relation_types.add(kind)
            project["relation_types"].append({"id": kind, "label": group["kind"], "description": "Relacja źródłowa lub jawny projekt."})
        project["relations"].append(edge)
    for identity, count in internal_by_child.items():
        artifacts[identity]["metadata"]["navigation"]["internal_relation_count"] = count
    status = "READY" if selected else "PAGE_OUT_OF_RANGE" if child_ids else "EMPTY_LEAF" if node_id else "EMPTY_CATALOG"
    navigation = {"schema": "lion.scope-navigation/v1", "catalog_id": effective["catalog_id"],
        "revision": effective.get("revision", 0), "node_id": node_id, "parent_id": parents.get(node_id),
        "mode": mode, "offset": offset, "limit": limit, "context_limit": context_limit,
        "total_children": len(child_ids),
        "loaded_children": len(selected), "has_more": offset + limit < len(child_ids), "has_previous": offset > 0,
        "status": status, "source_location": _location(nodes[node_id], repositories) if node_id else None,
        "source_basis": effective.get("coverage", {}).get("source_basis"),
        "source_coverage": {key: deepcopy(effective.get("coverage", {}).get(key))
                            for key in ("status", "complete", "diagnostics")},
        "breadcrumbs": [{"id": identity, "name": nodes[identity].get("design", {}).get("name", nodes[identity]["name"]),
            "kind": nodes[identity]["kind"], "path": nodes[identity].get("path"),
            "source_location": _location(nodes[identity], repositories)} for identity in breadcrumb_ids[-MAX_BREADCRUMBS:]],
        "omitted_ancestors": max(0, len(ancestry) - MAX_ANCESTORS),
        "omitted_breadcrumbs": max(0, len(breadcrumb_ids) - MAX_BREADCRUMBS),
        "relation_summaries": {"exact": exact_count, "aggregated": aggregate_count,
            "source_relations": incident_count, "internal_relations": sum(internal_by_child.values()),
            "internal_by_child": dict(internal_by_child), "containment_relations_excluded": containment_count,
            "total_display_relations": len(groups), "loaded_relations": len(shown_groups),
            "omitted_relations": len(groups) - len(shown_groups), "omitted_boundary_relations": omitted_boundary_relations,
            "boundary_nodes": sum(artifact["metadata"].get("navigation_context", False) for artifact in project["artifacts"])},
        "draft_applied": draft is not None,
        "qualification": "CATALOG_SCOPE_PROJECTION_NOT_RUNTIME_OBSERVATION"}
    project["metadata"].update(initial_scope=node_id, initial_selection=None, navigation=navigation,
        architecture_catalog_id=effective["catalog_id"], architecture_layers=deepcopy(effective.get("layers", [])))
    project["metadata"]["catalog_view"].update(root_node_id=node_id, node_id=node_id,
        revision=effective.get("revision", 0), mode=mode, catalog_nodes=len(nodes),
        catalog_relations=len(effective.get("relations", [])), view_nodes=len(project["artifacts"]),
        view_relations=len(project["relations"]), truncated=navigation["has_more"] or bool(navigation["omitted_ancestors"]) or
        bool(navigation["relation_summaries"]["omitted_relations"]) or bool(omitted_boundary_relations),
        navigation=True, projection_is_not_full_catalog=True)
    return project
