"""Merge user design overlays from a bounded 3D view into its complete catalog."""
from __future__ import annotations

import json
from .store import canonical


def preserve_reindex(current, fresh):
    """Enrich the same commit without replacing prior manual modeling work."""
    if current["catalog_id"] != fresh["catalog_id"]:
        raise ValueError("Nie można scalić katalogów różnych snapshotów")
    result = json.loads(canonical(fresh))
    for key in ("nodes", "relations", "layers"):
        # A Git object cannot change within a pinned commit. Existing descriptions
        # and overlays win; a deeper reindex can add previously unmodeled entries.
        merged = {entry["id"]: entry for entry in result[key]}
        merged.update({entry["id"]: entry for entry in current[key]})
        result[key] = list(merged.values())
    result["processes"] = json.loads(canonical(current.get("processes", [])))
    result.setdefault("coverage", {})["reindex_policy"] = "SAME_COMMIT_ENRICHMENT_PRESERVES_EXISTING_MODEL"
    return result


_RESERVED = {"catalog_node_id", "architecture_node_id", "architecture_catalog_id", "source_binding",
             "source_qualification", "architecture_layers", "signature_contract", "port_qualification", "design_overlay"}


def _user_metadata(metadata):
    return {k: v for k, v in metadata.items() if k not in _RESERVED and not k.startswith("navigation")}


def _context(artifact):
    metadata = artifact.get("metadata", {})
    return (metadata.get("navigation_context", False) or metadata.get("navigation_skip_merge", False)
            or metadata.get("navigation_role") in ("ancestor", "context_boundary"))


def _aggregate(relation):
    metadata = relation.get("metadata", {})
    return (metadata.get("navigation_aggregate", False) or metadata.get("navigation_skip_merge", False)
            or metadata.get("navigation_projection") == "AGGREGATED_SOURCE_RELATIONS")


def merge_view(catalog, project, *, changed_node_ids=None, changed_relation_ids=None,
               node_field_changes=None, relation_field_changes=None):
    origin = project.get("metadata", {}).get("catalog_view", {})
    if origin.get("catalog_id") != catalog["catalog_id"]:
        raise ValueError("Widok nie pochodzi z tego katalogu")
    result = json.loads(canonical(catalog))
    nodes = {n["id"]: n for n in result["nodes"]}
    relations = {r["id"]: r for r in result["relations"]}
    mapping, changed = {}, {"nodes": 0, "relations": 0, "new_nodes": 0, "new_relations": 0}
    bound, created = set(), set()
    # Ancestors are mapping-only: an editable child's real catalog parent must
    # resolve even though the ancestor itself is a readonly navigation context.
    for artifact in project["artifacts"]:
        source_id = artifact.get("metadata", {}).get("catalog_node_id")
        if _context(artifact) and not source_id:
            continue
        manual = artifact.get("metadata", {}).get("manual_design") is True and source_id == artifact["id"]
        if source_id and source_id not in nodes and not manual:
            raise ValueError("Widok wskazuje nieistniejący element katalogu")
        if source_id in bound:
            raise ValueError("Dwa artefakty widoku wskazują ten sam element katalogu. Kopia wymaga odrębnej tożsamości.")
        if source_id:
            bound.add(source_id)
        node_id = source_id or f"{catalog['catalog_id']}:manual:{artifact['id']}"
        mapping[artifact["id"]] = node_id
    edited = []
    for artifact in project["artifacts"]:
        if _context(artifact) or (changed_node_ids is not None and artifact["id"] not in changed_node_ids):
            continue
        edited.append(artifact)
        node_id = mapping[artifact["id"]]
        if node_id not in nodes:
            node = {"id": node_id, "name": artifact["name"], "kind": artifact["kind"], "parent_id": None,
                    "layer_ids": [], "source": {"status": "USER_DECLARED_NO_GIT_BINDING"},
                    "semantic": {"role": artifact.get("description", ""), "qualification": "USER_DECLARED"}}
            nodes[node_id] = node
            result["nodes"].append(node)
            created.add(node_id)
            changed["new_nodes"] += 1
        node = nodes[node_id]
        previous_design = node.get("design", {})
        # Observed source, parent, layer and semantic qualifications stay intact.
        # Edits describe the proposed architecture rather than rewriting Git facts.
        node["design"] = {**node.get("design", {}), "name": artifact["name"], "description": artifact.get("description", ""),
                          "kind": artifact["kind"], "position": artifact.get("position"), "size": artifact.get("size"),
                          "parameters": artifact.get("parameters", {}), "tiles": artifact.get("tiles", []),
                          "sources": artifact.get("sources", []),
                          "metadata": _user_metadata(artifact.get("metadata", {})),
                          "owner_ref": artifact.get("owner_ref", ""), "axes": artifact.get("axes", {}),
                          "qualification": "USER_DECLARED_DESIGN", "source_artifact_revision": artifact.get("revision")}
        if node_field_changes is not None and node_id not in created:
            keys = node_field_changes.get(artifact["id"], set()) | {"qualification", "source_artifact_revision"}
            node["design"] = {**previous_design, **{key: value for key, value in node["design"].items() if key in keys}}
        changed["nodes"] += 1
    git_mode = project.get("metadata", {}).get("navigation", {}).get("mode") == "git"
    for artifact in edited:
        node = nodes[mapping[artifact["id"]]]
        parent = artifact.get("parent_id")
        # A Git coordinate is an observation, never a reparenting command.
        # A missing ancestor in a bounded old projection also cannot detach it.
        parent_changed = node_field_changes is None or "parent_id" in node_field_changes.get(artifact["id"], set()) or node["id"] in created
        if parent_changed and not git_mode and (parent is None or parent in mapping):
            if parent is not None or node.get("parent_id") is None or project.get("metadata", {}).get("navigation"):
                node["design"]["parent_id"] = mapping.get(parent)
        if node["id"] in created:
            node["parent_id"] = mapping.get(parent)
    for relation in project["relations"]:
        if _aggregate(relation) or (changed_relation_ids is not None and relation["id"] not in changed_relation_ids):
            continue
        if any(relation[side]["artifact_id"] not in mapping for side in ("source", "target")):
            continue
        existing = relation.get("metadata", {}).get("catalog_relation_id")
        if existing and existing not in relations:
            raise ValueError("Widok wskazuje nieistniejącą relację katalogu")
        rid = existing or f"{catalog['catalog_id']}:manual:{relation['id']}"
        source, target = mapping[relation["source"]["artifact_id"]], mapping[relation["target"]["artifact_id"]]
        new_relation = rid not in relations
        if new_relation:
            record = {"id": rid, "source": source, "target": target, "kind": relation["kind"], "qualification": "USER_DECLARED_DESIGN"}
            relations[rid] = record
            result["relations"].append(record)
            changed["new_relations"] += 1
        previous_design = relations[rid].get("design", {})
        relations[rid]["design"] = {"name": relation.get("name"), "kind": relation["kind"], "source": source, "target": target,
                                    "source_endpoint": {**relation["source"], "artifact_id": source},
                                    "target_endpoint": {**relation["target"], "artifact_id": target},
                                    "description": relation.get("description", ""), "gate": relation.get("gate"),
                                    "source_revision": relation.get("source_revision"), "target_revision": relation.get("target_revision"),
                                    **{key: relation.get(key) for key in ("contract_ref", "polarity", "modality", "critical", "axes", "sources")},
                                    "bindings": relation.get("bindings", []), "metadata": relation.get("metadata", {}),
                                    "qualification": "USER_DECLARED_DESIGN"}
        if relation_field_changes is not None and not new_relation:
            keys = relation_field_changes.get(relation["id"], set()) | {"qualification"}
            keys |= {side + "_endpoint" for side in ("source", "target") if side in keys}
            relations[rid]["design"] = {**previous_design, **{key: value for key, value in relations[rid]["design"].items() if key in keys}}
        changed["relations"] += 1
    result.setdefault("coverage", {})["view_merge_policy"] = "UPSERT_DESIGN_OVERLAYS; NO_SOURCE_REWRITE; NO_DELETE_PROPAGATION"
    return result, changed


def collect_draft(catalog, project, prior_draft=None):
    """Accumulate edits across scopes without writing a catalog revision.

    Compare against the same pinned projection, so merely navigating does not
    turn generated tiles, source edges or layout into user declarations.
    """
    from .architecture import project_view
    from .navigation import DRAFT_SCHEMA, apply_draft, scope_view

    effective = apply_draft(catalog, prior_draft)
    origin = project.get("metadata", {}).get("catalog_view", {})
    if origin.get("catalog_id") != catalog["catalog_id"]:
        raise ValueError("Widok nie pochodzi z tego katalogu")
    if origin.get("revision", catalog.get("revision", 0)) != catalog.get("revision", 0):
        raise ValueError("Widok i szkic wymagają tej samej przypiętej rewizji katalogu")
    nav = project.get("metadata", {}).get("navigation")
    if nav:
        baseline = scope_view(effective, nav.get("node_id"), mode=nav.get("mode", "design"),
                              offset=nav.get("offset", 0), limit=nav.get("limit", 120), context_limit=nav.get("context_limit", 12))
    else:
        baseline = project_view(effective, origin.get("node_id"), depth=origin.get("depth", 1),
                                max_nodes=max(1, min(450, origin.get("view_nodes", 300))))
    node_fields = ("name", "description", "kind", "parent_id", "position", "size", "parameters", "tiles", "owner_ref", "axes", "sources")
    relation_fields = ("name", "kind", "source", "target", "source_revision", "target_revision", "description", "gate", "bindings", "contract_ref", "polarity", "modality", "critical", "axes", "sources")

    def editable(record, fields):
        return {**{key: record.get(key) for key in fields}, "metadata": _user_metadata(record.get("metadata", {}))}

    old_nodes = {node["id"]: node for node in baseline["artifacts"]}
    old_relations = {rel["id"]: rel for rel in baseline["relations"]}
    def differences(records, previous, fields, skip):
        found = {}
        for record in records:
            if skip(record):
                continue
            current = editable(record, fields)
            before = editable(previous[record["id"]], fields) if record["id"] in previous else {}
            keys = {key for key in current if key not in before or current[key] != before[key]}
            if keys:
                found[record["id"]] = keys
        return found

    node_changes = differences(project["artifacts"], old_nodes, node_fields, _context)
    relation_changes = differences(project["relations"], old_relations, relation_fields, _aggregate)
    merged, changes = merge_view(effective, project, changed_node_ids=set(node_changes), changed_relation_ids=set(relation_changes),
                                 node_field_changes=node_changes, relation_field_changes=relation_changes)
    draft = {"schema": DRAFT_SCHEMA, "catalog_id": catalog["catalog_id"], "revision": catalog.get("revision", 0), "nodes": [], "relations": []}
    for collection in ("nodes", "relations"):
        original = {record["id"]: record for record in catalog[collection]}
        for record in merged[collection]:
            previous = original.get(record["id"])
            if previous is None:
                draft[collection].append(record)
            elif record.get("design") != previous.get("design"):
                draft[collection].append({"id": record["id"], "design": record.get("design", {})})
    # Validate the complete dual topology, including offscreen draft records.
    apply_draft(catalog, draft)
    return draft, changes
