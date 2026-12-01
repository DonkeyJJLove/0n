"""Rebind operator-owned edits to a live projection without changing a historical pin."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy

from .architecture import _design_endpoint, project_view, validate_catalog
from .navigation import apply_draft
from .view_edits import collect_draft, merge_view


def _manual(node):
    return node.get("source", {}).get("status") == "USER_DECLARED_NO_GIT_BINDING"


def _file_index(catalog):
    result = defaultdict(list)
    for node in catalog["nodes"]:
        source = node.get("source", {})
        sha = source.get("sha256")
        if node["kind"] == "file" and sha:
            result[sha].append(node)
    return result


def _repository_roots(catalog):
    return {r.get("local_path") or r.get("path") or r["id"] for r in catalog.get("repositories", [])}


def _observable(node):
    if node.get("source", {}).get("status") == "METADATA_ONLY":
        return False
    reason = str(node.get("metadata", {}).get("content_status", ""))
    return not any(marker in reason for marker in (
        "LINK", "REPARSE", "SPECIAL_FILE", "READ_FAILED", "NOT_COVERED", "GIT_IGNORED",
        "PROTECTED", "TOTAL_BYTE_LIMIT", "FILE_SIZE_POLICY", "GENERATED_OR_VENDOR"))


def _mapping(base, fresh, changes):
    """Match source addresses only inside the same registered root."""
    fresh_nodes = {node["id"]: node for node in fresh["nodes"] if _observable(node)}
    by_path = defaultdict(list)
    for node in fresh_nodes.values():
        if node["kind"] in {"file", "directory", "application"}:
            by_path[node["kind"], node.get("path")].append(node)
    old_blobs, new_blobs = _file_index(base), _file_index(fresh)
    verified = {(v.get("old_path"), v.get("new_path")) for v in (changes or ())
                if isinstance(v, dict) and v.get("identity_verified") is True}
    mapping = {}
    for node in base["nodes"]:
        nid = node["id"]
        target = fresh_nodes.get(nid)
        if _manual(node) or not _observable(node):
            continue
        if target and target.get("parent_id") is None and node.get("parent_id") is None and not node.get("path") and not target.get("path"):
            mapping[nid] = nid
            continue
        if target and target.get("kind") == node.get("kind") and target.get("path") == node.get("path"):
            mapping[nid] = nid
            continue
        paths = by_path[node["kind"], node.get("path")]
        if len(paths) == 1:
            mapping[nid] = paths[0]["id"]
            continue
        sha = node.get("source", {}).get("sha256")
        if node["kind"] != "file" or not sha or len(old_blobs[sha]) != 1 or len(new_blobs[sha]) != 1:
            continue
        moved = new_blobs[sha][0]
        if (node.get("path"), moved.get("path")) in verified:
            mapping[nid] = moved["id"]
    return mapping


def _portable_design(current, base):
    origin = current.get("metadata", {}).get("catalog_view", {})
    if origin:
        meta = current["metadata"]
        if not meta.get("navigation") and not meta.get("navigation_draft"):
            # Most open projects carry the initial generated scene unchanged. Compare
            # exactly those rows before asking the draft subsystem to clone its atlas.
            baseline = project_view(base, origin.get("node_id"), depth=origin.get("depth", 1),
                                    max_nodes=max(1, min(450, origin.get("view_nodes", 300))))
            if current.get("artifacts") == baseline["artifacts"] and current.get("relations") == baseline["relations"]:
                return base
        draft, _ = collect_draft(base, current, current.get("metadata", {}).get("navigation_draft"))
        return apply_draft(base, draft)
    project = deepcopy(current)
    project.setdefault("metadata", {})["catalog_view"] = {"catalog_id": base["catalog_id"]}
    return merge_view(base, project)[0]


def _saved_design(current, base, cache):
    """Reuse only an immutable saved project revision and its verified source pin."""
    key = (current.get("project_id"), current.get("revision"), base.get("catalog_id"), base.get("revision"))
    cacheable = cache is not None and key[0] and type(key[1]) is int and key[2] and type(key[3]) is int
    if cacheable and cache.get("key") == key:
        return cache["value"]
    old = _portable_design(current, base)
    manual = (bool(current.get("groups")) or any(n.get("design") or _manual(n) for n in old["nodes"])
              or any(r.get("design") or r.get("qualification") == "USER_DECLARED_DESIGN" for r in old["relations"]))
    value = (old, manual)
    if cacheable:
        cache.clear()
        cache.update(key=key, value=value)
    return value


def apply_overlay(current, base_catalog, next_catalog, changes=None, *, own_candidate=False, saved_design_cache=None):
    """Return (effective catalog, pending records). Each pending record points to its owner."""
    # A newly built private candidate can serve an unchanged operator projection directly.
    result = next_catalog if own_candidate else deepcopy(next_catalog)
    if not current:
        return result, []
    conflicts = []
    def pending(item, reason, collection="nodes"):
        conflicts.append({"id": item, "collection": collection, "reason": reason,
                          "project_id": current.get("project_id"), "project_revision": current.get("revision")})

    if base_catalog is None:
        if current.get("metadata", {}).get("catalog_view") or any(
                n.get("metadata", {}).get("catalog_node_id") for n in current.get("artifacts", ())):
            pending(current.get("project_id"), "BASE_PIN_UNAVAILABLE", "project")
            return result, conflicts
        saved_design_cache = None  # synthetic base has no immutable source pin
        base_catalog = {**next_catalog, "catalog_id": current["project_id"], "nodes": [],
                        "relations": [], "processes": []}
    if _repository_roots(base_catalog) != _repository_roots(next_catalog):
        pending(current.get("project_id"), "SOURCE_ROOT_CHANGED", "project")
        return result, conflicts
    try:
        old, manual_design = _saved_design(current, base_catalog, saved_design_cache)
    except (ValueError, KeyError) as error:
        pending(current.get("project_id"), "BASE_OVERLAY_CONFLICT: " + str(error), "project")
        return result, conflicts

    if not manual_design:
        result.setdefault("metadata", {})["operator_projection"] = {
            "groups": [], "edge_groups": {}, "relation_types": deepcopy(current.get("relation_types", []))}
        return result, conflicts

    if own_candidate:
        # Preserve the raw candidate as fallback if manual edits fail validation.
        result = deepcopy(next_catalog)
    mapping = _mapping(old, next_catalog, changes)
    nodes = {node["id"]: node for node in result["nodes"]}
    manual = {node["id"]: node for node in old["nodes"] if _manual(node)}
    # Resolve chains of manual parents without reparenting unresolved objects.
    while manual:
        completed = []
        for nid, node in manual.items():
            parent = node.get("parent_id")
            if parent and parent not in mapping:
                continue
            if nid in nodes:
                pending(nid, "MANUAL_ID_COLLISION")
            else:
                record = deepcopy(node)
                record["parent_id"] = mapping.get(parent)
                result["nodes"].append(record)
                nodes[nid] = record
                mapping[nid] = nid
            completed.append(nid)
        if not completed:
            break
        for nid in completed:
            del manual[nid]
    for nid in manual:
        pending(nid, "MANUAL_PARENT_UNRESOLVED")

    for node in old["nodes"]:
        design = node.get("design")
        if not design:
            continue
        nid = node["id"]
        if nid not in mapping:
            if nid not in manual:
                pending(nid, "SOURCE_MISSING_OR_AMBIGUOUS")
            continue
        overlay = deepcopy(design)
        if overlay.get("parent_id") is not None:
            parent = overlay["parent_id"]
            if parent in mapping:
                overlay["parent_id"] = mapping[parent]
            else:
                pending(nid, "DESIGN_PARENT_UNRESOLVED")
                overlay.pop("parent_id")
        nodes[mapping[nid]]["design"] = overlay

    new_edges = {r["id"]: r for r in result["relations"]}
    by_ends = defaultdict(list)
    for rid, rel in new_edges.items():
        by_ends[rel["source"], rel["target"], rel["kind"]].append(rid)
    relation_map = {}
    for rel in old["relations"]:
        rid = rel["id"]
        targets = {side: mapping.get(rel[side]) for side in ("source", "target")}
        matches = by_ends[targets["source"], targets["target"], rel["kind"]]
        identity = rid if rid in matches else matches[0] if len(matches) == 1 else None
        is_manual = rel.get("qualification") == "USER_DECLARED_DESIGN"
        if not is_manual and identity:
            relation_map[rid] = identity
        if not rel.get("design") and not is_manual:
            continue
        endpoints = {side: _design_endpoint(rel, side) for side in ("source", "target")}
        if any(ep["artifact_id"] not in mapping for ep in endpoints.values()):
            pending(rid, "RELATION_ENDPOINT_UNRESOLVED", "relations")
            continue
        if is_manual:
            if rid in new_edges:
                pending(rid, "MANUAL_ID_COLLISION", "relations")
                continue
            identity = rid
            record = deepcopy(rel)
            for side, endpoint in endpoints.items():
                record[side] = mapping[endpoint["artifact_id"]]
            result["relations"].append(record)
            new_edges[rid] = record
        if identity is None:
            pending(rid, "SOURCE_RELATION_UNRESOLVED", "relations")
            continue
        relation_map[rid] = identity
        design = deepcopy(rel.get("design", {}))
        for side, endpoint in endpoints.items():
            if side in design or side + "_endpoint" in design:
                target = mapping[endpoint["artifact_id"]]
                design[side] = target
                design[side + "_endpoint"] = {**endpoint, "artifact_id": target}
        new_edges[identity]["design"] = design

    def source_ids(rows, field):
        return {r["id"]: r.get("metadata", {}).get(field) or base_catalog["catalog_id"] + ":manual:" + r["id"]
                for r in rows}

    node_refs = source_ids(current["artifacts"], "catalog_node_id")
    edge_refs = source_ids(current["relations"], "catalog_relation_id")
    visible_nodes, visible_edges = set(node_refs.values()), set(edge_refs.values())
    prior = base_catalog.get("metadata", {}).get("operator_projection", {})
    old_groups = {g["id"]: g for g in prior.get("groups", ())}
    groups = []
    for group in current.get("groups", ()):
        gid = group["id"]
        previous = old_groups.get(gid, {})
        record = deepcopy(group)
        for key, refs, visible, remap in (
            ("artifact_ids", node_refs, visible_nodes, mapping),
            ("relation_ids", edge_refs, visible_edges, relation_map),
        ):
            # A bounded view can change membership only for its visible items.
            # Unseen members remain owned by the previous complete definition.
            members = [r for r in previous.get(key, ()) if r not in visible]
            members.extend(refs.get(member, member) for member in group[key])
            if any(member not in remap for member in members):
                pending(gid, "GROUP_MEMBER_UNRESOLVED", "groups")
            record[key] = list(dict.fromkeys(remap[member] for member in members if member in remap))
        groups.append(record)
    valid_groups = {g["id"] for g in groups}
    edge_groups = {relation_map[r]: gid for r, gid in prior.get("edge_groups", {}).items()
                   if r not in visible_edges and r in relation_map and gid in valid_groups}
    for rel in current["relations"]:
        saved = edge_refs[rel["id"]]
        if saved in relation_map and rel.get("group_id"):
            edge_groups[relation_map[saved]] = rel["group_id"]
    section = {"groups": groups, "relation_types": deepcopy(current.get("relation_types", [])),
               "edge_groups": edge_groups}
    result.setdefault("metadata", {})["operator_projection"] = section
    issues = validate_catalog(result)
    if issues:
        pending(current["project_id"], "OVERLAY_CONFLICT: " + issues[0]["code"], "project")
        return deepcopy(next_catalog), conflicts
    return result, conflicts


def restore_view_groups(project, catalog):
    """Project group membership into this particular bounded scene."""
    section = catalog.get("metadata", {}).get("operator_projection", {})
    if not section:
        return project
    nodes = {n["id"] for n in project["artifacts"]}
    edges = {r["id"] for r in project["relations"]}
    project["groups"] = [{**deepcopy(group), "artifact_ids": [n for n in group["artifact_ids"] if n in nodes],
                          "relation_ids": [r for r in group["relation_ids"] if r in edges]}
                         for group in section["groups"]]
    groups = {g["id"] for g in project["groups"]}
    for edge in project["relations"]:
        group = section["edge_groups"].get(edge["id"])
        if group in groups:
            edge["group_id"] = group
    types = {r["id"] for r in project["relation_types"]}
    project["relation_types"].extend(deepcopy(t) for t in section["relation_types"] if t["id"] not in types)
    return project
