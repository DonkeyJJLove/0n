"""Measure the projection against file evidence. A ratio always has a denominator."""
from .live_manifest import BOUNDARY

EXCLUDED = BOUNDARY | {"BLOB_BYTE_LIMIT", "LINK_OR_SPECIAL_FILE_NOT_READ",
                       "LINK_OR_REPARSE_POINT_NOT_FOLLOWED"}


def _ratio(matches, candidates):
    return {"numerator": matches, "denominator": candidates,
            "ratio": matches / candidates if candidates else None}


def _relations(catalog, observed, complete):
    if catalog is None:
        return {"available": False}
    nodes = {node["id"]: node for node in catalog.get("nodes", [])}
    totals = {"current": 0, "stale": 0, "unverified": 0, "design_only": 0}

    def proof(source):
        path = source.get("path")
        expected = source.get("sha256")
        if not path or not expected:
            return "unverified"
        row = observed.get(path)
        if row is None:
            return "stale" if complete else "unverified"
        if row.get("reason") or not row.get("sha256"):
            return "unverified"
        return "current" if row["sha256"] == expected else "stale"

    for edge in catalog.get("relations", []):
        if not edge.get("source_ref") or edge.get("qualification") == "USER_DECLARED":
            totals["design_only"] += 1
            continue
        states = [proof(edge["source_ref"])]
        for endpoint in ("source", "target"):
            node = nodes.get(edge.get(endpoint))
            states.append(proof(node.get("source", {})) if node else "stale")
        classification = "stale" if "stale" in states else "unverified" if "unverified" in states else "current"
        totals[classification] += 1
    return {"available": True, **totals, "basis": "STATIC_ENDPOINTS_AND_SOURCE_EVIDENCE"}


def measure_fidelity(model, observed, coverage, catalog=None):
    """Both inputs are path -> source facts in the same bound scope; directories bound coverage."""
    scope = set(model) | set(observed)
    excluded = {p for p in scope if any(row and row.get("reason") in EXCLUDED
                                        for row in (model.get(p), observed.get(p)))}
    model_files = {p for p, r in model.items() if r.get("kind") == "file"} - excluded
    disk_files = {p for p, r in observed.items() if r.get("kind") == "file"} - excluded
    common = model_files & disk_files
    complete = coverage.get("complete") is True
    pairs = [p for p in common if model[p].get("sha256") and observed[p].get("sha256")]
    equal = sum(model[p]["sha256"] == observed[p]["sha256"] for p in pairs)
    absent = model_files - disk_files
    # In a partial census an unvisited file may still exist. A path observed as
    # a directory, however, really has ceased to be the original regular file.
    known_absent = absent if complete else absent & set(observed)
    uncertain = absent - known_absent
    union = model_files | disk_files
    return {"scope": "REGULAR_FILES", "complete": complete, "model": len(model_files), "disk": len(disk_files),
            "only_disk": len(disk_files - model_files), "only_model": len(known_absent), "both": len(common),
            "unknown_presence": len(uncertain), "different_bytes": len(pairs) - equal,
            "unverified_pairs": len(common) - len(pairs), "excluded_entries": len(excluded),
            "unreadable": sum(r.get("reason") == "FILE_READ_FAILED" for r in observed.values()),
            "presence": _ratio(len(common), len(union) - len(uncertain)),
            "bytes": _ratio(equal, len(pairs)), "coverage": _ratio(len(pairs), len(common)),
            "relations": _relations(catalog, observed, complete)}
