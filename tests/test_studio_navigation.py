"""Lazy scopes, independent source/design coordinates and qualified graph context."""
from copy import deepcopy
import math
import unittest

from lion_studio.architecture import SCHEMA, bundled_catalog, validate_catalog
from lion_studio.model import validate_workspace
from lion_studio.navigation import DRAFT_SCHEMA, apply_draft, scope_view


def catalog_fixture():
    records = [("r", None, "repository"), ("a", "r", "directory"), ("a1", "a", "file"),
        ("a2", "a1", "function"), ("b", "r", "directory"), ("b1", "b", "file"),
        ("c", "r", "file"), ("x", None, "repository"), ("x1", "x", "file")]
    catalog = {"schema": SCHEMA, "catalog_id": "nav-test", "name": "Navigation", "revision": 4,
        "repositories": [{"id": "repo", "name": "Repo", "branch": "main", "local_path": "C:\\Code\\Repo"}],
        "layers": [], "nodes": [{"id": identity, "name": identity, "kind": kind, "parent_id": parent,
            "repository_id": "repo", "path": identity + ".py", "layer_ids": [],
            "source": {"repo_id": "repo", "path": identity + ".py", "commit": "a" * 40, "status": "PINNED_GIT"},
            "semantic": {"qualification": "STATIC_SOURCE", "role": "source role"}}
            for identity, parent, kind in records],
        "relations": [{"id": identity, "source": source, "target": target, "kind": kind,
                      "qualification": "STATIC_CANDIDATE"}
            for identity, source, target, kind in [("ab1", "a2", "b1", "CALLS"), ("ab2", "a1", "b1", "CALLS"),
                ("ax", "a1", "x1", "IMPORTS"), ("direct", "a", "b", "USES"),
                ("internal", "a1", "a2", "CALLS"), ("scope", "r", "a1", "defines"),
                ("contains", "a", "a1", "CONTAINS")]],
        "processes": [], "sources": [], "coverage": {"runtime_observed": False}}
    return catalog


def make_draft(nodes=None, relations=None, **overrides):
    return {"schema": DRAFT_SCHEMA, "catalog_id": "nav-test", "revision": 4,
            "nodes": nodes or [], "relations": relations or [], **overrides}


def errors(view):
    return [item for item in validate_workspace(view) if item["severity"] == "error"]


class ScopeNavigationTests(unittest.TestCase):
    def test_each_scope_loads_actual_direct_children_and_preserves_empty_leaf(self):
        catalog = catalog_fixture()
        for identity, expected in [(None, ["r", "x"]), ("r", ["a", "b", "c"]),
                                   ("a", ["a1"]), ("a1", ["a2"]), ("a2", [])]:
            with self.subTest(identity=identity):
                view = scope_view(catalog, identity)
                children = [item["id"] for item in view["artifacts"] if item["metadata"]["navigation_role"] == "child"]
                self.assertEqual(children, expected)
                self.assertEqual(view["metadata"]["initial_scope"], identity)
                self.assertEqual(view["metadata"]["navigation"]["total_children"], len(expected))
                self.assertEqual(errors(view), [])
        leaf = scope_view(catalog, "a2")
        self.assertEqual(leaf["metadata"]["navigation"]["status"], "EMPTY_LEAF")
        self.assertEqual([item["id"] for item in leaf["metadata"]["navigation"]["breadcrumbs"]], ["r", "a", "a1", "a2"])

    def test_descendants_beyond_old_projection_limit_are_independently_reachable(self):
        catalog = catalog_fixture()
        catalog["relations"] = []
        catalog["nodes"] = catalog["nodes"][:1]
        previous = "r"
        for index in range(800):
            identity = f"n{index:04d}"
            catalog["nodes"].append({"id": identity, "name": identity, "kind": "directory", "parent_id": previous})
            previous = identity
        view = scope_view(catalog, "n0798", limit=1)
        self.assertIn("n0799", {item["id"] for item in view["artifacts"]})
        self.assertEqual(view["metadata"]["navigation"]["parent_id"], "n0797")
        self.assertLessEqual(len(view["artifacts"]), 450)
        self.assertGreater(view["metadata"]["navigation"]["omitted_ancestors"], 0)
        self.assertGreater(view["metadata"]["navigation"]["omitted_breadcrumbs"], 0)
        self.assertEqual(errors(view), [])

    def test_paging_is_deterministic_without_claiming_unloaded_children_are_absent(self):
        catalog = catalog_fixture()
        first = scope_view(catalog, "r", limit=2)
        second = scope_view(catalog, "r", offset=2, limit=2)
        self.assertEqual(first["metadata"]["navigation"]["total_children"], 3)
        self.assertTrue(first["metadata"]["navigation"]["has_more"])
        self.assertEqual(second["metadata"]["navigation"]["loaded_children"], 1)
        self.assertTrue(second["metadata"]["navigation"]["has_previous"])
        self.assertEqual(second["project_id"], first["project_id"])
        beyond = scope_view(catalog, "r", offset=20)
        self.assertEqual(beyond["metadata"]["navigation"]["status"], "PAGE_OUT_OF_RANGE")
        self.assertEqual(beyond["metadata"]["navigation"]["total_children"], 3)

    def test_default_grid_separates_large_scope_and_preserves_explicit_design_positions(self):
        catalog = catalog_fixture()
        catalog["nodes"] = catalog["nodes"][:1]
        catalog["relations"] = []
        for index in range(100):
            catalog["nodes"].append({"id": f"child-{index:03d}", "name": str(index), "kind": "file", "parent_id": "r"})
        catalog["nodes"][1]["design"] = {"position": [91, 2, -40]}
        before = deepcopy(catalog)
        view = scope_view(catalog, "r", limit=120)
        explicit = next(item for item in view["artifacts"] if item["id"] == "child-000")
        self.assertEqual(explicit["position"], [91, 2, -40])
        positions = [item["position"] for item in view["artifacts"]
                     if item["metadata"]["navigation_role"] == "child" and item["id"] != "child-000"]
        minimum_distance = min(math.dist(first, second) for index, first in enumerate(positions) for second in positions[index + 1:])
        self.assertGreaterEqual(minimum_distance, 6)
        self.assertTrue(all(position[1] == 0 for position in positions))
        self.assertEqual(catalog, before)
        self.assertEqual(view["artifacts"], scope_view(catalog, "r", limit=120)["artifacts"])
        self.assertEqual(errors(view), [])

    def test_context_ring_stays_outside_grid_and_explicit_positions(self):
        catalog = catalog_fixture()
        next(item for item in catalog["nodes"] if item["id"] == "a")["design"] = {"position": [40, 0, 30]}
        view = scope_view(catalog, "r")
        real_radius = max(math.hypot(item["position"][0], item["position"][2]) for item in view["artifacts"]
                          if item["metadata"]["navigation_role"] == "child")
        context_positions = [item["position"] for item in view["artifacts"]
                             if item["metadata"]["navigation_role"] == "context_boundary"]
        self.assertTrue(context_positions)
        self.assertTrue(all(math.hypot(position[0], position[2]) >= real_radius + 6 for position in context_positions))

    def test_git_and_design_containment_remain_independent(self):
        catalog = catalog_fixture()
        node = next(item for item in catalog["nodes"] if item["id"] == "a1")
        node["design"] = {"parent_id": "b", "name": "Renamed", "position": [8, 4, 2]}
        git_a = scope_view(catalog, "a", mode="git")
        design_a = scope_view(catalog, "a", mode="design")
        design_b = scope_view(catalog, "b", mode="design")
        self.assertEqual(git_a["metadata"]["navigation"]["total_children"], 1)
        self.assertEqual(design_a["metadata"]["navigation"]["total_children"], 0)
        artifact = next(item for item in design_b["artifacts"] if item["id"] == "a1")
        self.assertEqual(artifact["parent_id"], "b")
        self.assertEqual(artifact["position"], [8, 4, 2])
        self.assertEqual(artifact["metadata"]["navigation"]["source_parent_id"], "a")
        self.assertEqual(artifact["metadata"]["navigation"]["design_parent_id"], "b")
        self.assertEqual(artifact["metadata"]["source_binding"]["path"], "a1.py")
        self.assertEqual(errors(design_b), [])

    def test_descendant_links_aggregate_between_visible_branches_with_exact_provenance(self):
        view = scope_view(catalog_fixture(), "r")
        aggregate = next(edge for edge in view["relations"] if edge["kind"] == "aggregate:CALLS")
        self.assertEqual(aggregate["source"], {"artifact_id": "a"})
        self.assertEqual(aggregate["target"], {"artifact_id": "b"})
        self.assertEqual(aggregate["metadata"]["qualification"], "AGGREGATED_SOURCE_RELATIONS")
        self.assertEqual(aggregate["metadata"]["source_relation_ids"], ["ab1", "ab2"])
        self.assertEqual(aggregate["metadata"]["source_relation_count"], 2)
        self.assertTrue(aggregate["metadata"]["navigation_skip_merge"])
        self.assertNotIn("catalog_relation_id", aggregate["metadata"])
        self.assertFalse(aggregate["metadata"]["runtime_observed"])
        self.assertEqual(aggregate["bindings"], [])
        exact = next(edge for edge in view["relations"] if edge["id"] == "direct")
        self.assertEqual(exact["kind"], "source:USES")
        self.assertEqual(exact["metadata"]["catalog_relation_id"], "direct")
        self.assertEqual(view["metadata"]["navigation"]["relation_summaries"]["containment_relations_excluded"], 1)
        self.assertEqual(view["metadata"]["navigation"]["relation_summaries"]["internal_by_child"], {"a": 1})

    def test_external_boundaries_follow_real_target_and_are_not_new_catalog_children(self):
        view = scope_view(catalog_fixture(), "r")
        context = next(item for item in view["artifacts"] if item["metadata"].get("navigation_target_id") == "x1")
        self.assertEqual(context["metadata"]["navigation_role"], "context_boundary")
        self.assertTrue(context["metadata"]["navigation_skip_merge"])
        self.assertNotIn("catalog_node_id", context["metadata"])
        boundary_edge = next(edge for edge in view["relations"] if edge["kind"] == "aggregate:IMPORTS")
        self.assertEqual(boundary_edge["target"]["artifact_id"], context["id"])
        target = scope_view(catalog_fixture(), context["metadata"]["navigation_target_id"])
        self.assertEqual(target["metadata"]["navigation"]["node_id"], "x1")
        self.assertEqual(errors(view), [])

    def test_unloaded_sibling_boundary_points_to_its_real_branch(self):
        view = scope_view(catalog_fixture(), "r", limit=1)
        self.assertEqual(view["metadata"]["navigation"]["loaded_children"], 1)
        context = next(item for item in view["artifacts"] if item["metadata"].get("navigation_target_id") == "b")
        aggregate = next(edge for edge in view["relations"] if edge["kind"] == "aggregate:CALLS")
        self.assertEqual(aggregate["target"]["artifact_id"], context["id"])
        self.assertEqual(errors(view), [])

    def test_relation_limit_and_context_limit_report_omission(self):
        catalog = catalog_fixture()
        for index in range(100):
            identity = f"external-{index}"
            catalog["nodes"].append({"id": identity, "name": identity, "kind": "external", "parent_id": None})
            catalog["relations"].append({"id": "relation-" + identity, "source": "a1", "target": identity, "kind": "USES"})
        view = scope_view(catalog, "r", relation_limit=1)
        self.assertEqual(len(view["relations"]), 1)
        summary = view["metadata"]["navigation"]["relation_summaries"]
        self.assertGreater(summary["omitted_relations"], 0)
        self.assertGreater(summary["omitted_boundary_relations"], 0)
        self.assertLessEqual(summary["boundary_nodes"], 64)
        self.assertLessEqual(len(view["artifacts"]), 450)
        self.assertEqual(errors(view), [])

    def test_context_limit_defaults_to_twelve_and_explicit_limits_preserve_catalog(self):
        catalog = catalog_fixture()
        for index in range(80):
            identity = f"external-{index:03d}"
            catalog["nodes"].append({"id": identity, "name": identity, "kind": "external", "parent_id": None})
            catalog["relations"].append({"id": "relation-" + identity, "source": "a1", "target": identity, "kind": "USES"})
        before = deepcopy(catalog)
        default = scope_view(catalog, "r")
        self.assertEqual(default["metadata"]["navigation"]["context_limit"], 12)
        self.assertLessEqual(default["metadata"]["navigation"]["relation_summaries"]["boundary_nodes"], 12)
        for limit in (3, 64):
            with self.subTest(context_limit=limit):
                view = scope_view(catalog, "r", context_limit=limit)
                navigation = view["metadata"]["navigation"]
                self.assertEqual(navigation["context_limit"], limit)
                self.assertEqual(navigation["relation_summaries"]["boundary_nodes"], limit)
                self.assertGreater(navigation["relation_summaries"]["omitted_boundary_relations"], 0)
                self.assertEqual(navigation["total_children"], 3)
                self.assertEqual(errors(view), [])
        self.assertEqual(catalog, before)

    def test_context_limit_rejects_out_of_range_and_noninteger_values(self):
        for value in (0, 65, True, 12.0, "12", None):
            with self.subTest(context_limit=value), self.assertRaises(ValueError):
                scope_view(catalog_fixture(), "r", context_limit=value)

    def test_unsaved_draft_replays_overlay_and_new_object_without_persisting(self):
        catalog = catalog_fixture()
        before = deepcopy(catalog)
        draft = {"schema": DRAFT_SCHEMA, "catalog_id": catalog["catalog_id"], "revision": 4, "nodes": [
            {"id": "a1", "design": {"parent_id": "b", "name": "Unsaved"}},
            {"id": "manual", "name": "New", "kind": "component", "parent_id": "b",
             "source": {"status": "USER_DECLARED_NO_GIT_BINDING"}}], "relations": [
            {"id": "manual-edge", "source": "a1", "target": "manual", "kind": "related_to"}]}
        view = scope_view(catalog, "b", draft=draft)
        self.assertEqual(view["metadata"]["navigation"]["total_children"], 3)
        self.assertTrue(view["metadata"]["navigation"]["draft_applied"])
        self.assertEqual(next(item for item in view["artifacts"] if item["id"] == "a1")["name"], "Unsaved")
        self.assertEqual(catalog, before)
        self.assertEqual(errors(view), [])

    def test_cycle_and_source_fact_mutation_drafts_are_rejected(self):
        catalog = catalog_fixture()
        with self.assertRaisesRegex(ValueError, "CYCLE"):
            apply_draft(catalog, make_draft(nodes=[{"id": "a", "design": {"parent_id": "a2"}}]))
        with self.assertRaisesRegex(ValueError, "Git"):
            apply_draft(catalog, make_draft(nodes=[{"id": "a", "source": {"path": "fake"}}]))
        with self.assertRaises(ValueError):
            scope_view(catalog, draft={"schema": DRAFT_SCHEMA, "catalog_id": "elsewhere"})

    def test_draft_requires_exact_revision_identity_and_record_arrays(self):
        catalog = catalog_fixture()
        for missing in ("schema", "catalog_id", "revision", "nodes", "relations"):
            draft = make_draft()
            draft.pop(missing)
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                apply_draft(catalog, draft)
        for revision in (True, 3, 5, "4", None):
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                apply_draft(catalog, make_draft(revision=revision))
        with self.assertRaisesRegex(ValueError, "Powtórzone"):
            apply_draft(catalog, make_draft(nodes=[{"id": "a", "design": {}}, {"id": "a", "design": {}}]))

    def test_relation_overlay_coordinates_follow_mode_without_rewriting_source_endpoints(self):
        catalog = catalog_fixture()
        record = next(edge for edge in catalog["relations"] if edge["id"] == "direct")
        record["design"] = {"source": "b", "target": "c", "kind": "supports", "name": "Reviewed relationship"}
        design_view = scope_view(catalog, "r", mode="design")
        git_view = scope_view(catalog, "r", mode="git")
        design_edge = next(edge for edge in design_view["relations"] if edge["id"] == "direct")
        git_edge = next(edge for edge in git_view["relations"] if edge["id"] == "direct")
        self.assertEqual((design_edge["source"]["artifact_id"], design_edge["target"]["artifact_id"]), ("b", "c"))
        self.assertEqual(design_edge["kind"], "supports")
        self.assertEqual((git_edge["source"]["artifact_id"], git_edge["target"]["artifact_id"]), ("a", "b"))
        self.assertEqual(git_edge["kind"], "source:USES")
        self.assertEqual((record["source"], record["target"]), ("a", "b"))
        self.assertEqual(errors(design_view), [])

    def test_exact_relation_pins_replay_while_derived_summary_uses_current_view_pins(self):
        catalog = catalog_fixture()
        next(node for node in catalog["nodes"] if node["id"] == "a")["design"] = {"source_artifact_revision": 3}
        next(edge for edge in catalog["relations"] if edge["id"] == "direct")["design"] = {"source_revision": 2, "target_revision": 1}
        view = scope_view(catalog, "r")
        self.assertEqual(next(item for item in view["artifacts"] if item["id"] == "a")["revision"], 3)
        exact = next(edge for edge in view["relations"] if edge["id"] == "direct")
        self.assertEqual(exact["source_revision"], 2)
        aggregate = next(edge for edge in view["relations"] if edge["kind"] == "aggregate:CALLS")
        self.assertEqual(aggregate["source_revision"], 3)
        warnings = [issue for issue in validate_workspace(view) if issue["code"] == "STALE_REVISION"]
        self.assertEqual(len(warnings), 1)
        self.assertEqual(errors(view), [])

    def test_relation_design_metadata_cannot_rebind_catalog_identity_or_claim_observation(self):
        catalog = catalog_fixture()
        record = next(edge for edge in catalog["relations"] if edge["id"] == "direct")
        record["source_ref"] = {"path": "actual.py"}
        record["design"] = {"metadata": {"catalog_relation_id": "other-edge", "architecture_relation_id": "elsewhere",
            "runtime_observed": True, "source_evidence": {"path": "invented.py"}, "qualification": "LIVE_VERIFIED",
            "navigation_aggregate": True, "timing": {"kind": "FS", "lag": 1, "unit": "s"}}}
        view = scope_view(catalog, "r")
        edge = next(item for item in view["relations"] if item["id"] == "direct")
        self.assertEqual(edge["metadata"]["catalog_relation_id"], "direct")
        self.assertEqual(edge["metadata"]["architecture_relation_id"], "direct")
        self.assertFalse(edge["metadata"]["runtime_observed"])
        self.assertEqual(edge["metadata"]["source_evidence"], {"path": "actual.py"})
        self.assertEqual(edge["metadata"]["qualification"], "STATIC_CANDIDATE")
        self.assertFalse(edge["metadata"].get("navigation_aggregate", False))
        self.assertEqual(edge["metadata"]["timing"]["lag"], 1)

    def test_relation_input_order_does_not_change_aggregate_provenance_or_context_allocation(self):
        catalog = catalog_fixture()
        reordered = deepcopy(catalog)
        reordered["relations"].reverse()
        first, second = scope_view(catalog, "r"), scope_view(reordered, "r")
        self.assertEqual(first["artifacts"], second["artifacts"])
        self.assertEqual(first["relations"], second["relations"])

    def test_source_location_keeps_unknowns_without_inventing_git_coordinates(self):
        catalog = catalog_fixture()
        node = next(item for item in catalog["nodes"] if item["id"] == "a2")
        node.pop("source")
        node.pop("repository_id")
        node.pop("path")
        view = scope_view(catalog, "a2")
        location = view["metadata"]["navigation"]["source_location"]
        self.assertIsNone(location["repo_id"])
        self.assertIsNone(location["commit"])
        self.assertIsNone(location["ref"])
        self.assertIsNone(location["path"])
        self.assertIsNone(location["local_path"])
        self.assertEqual(location["status"], "UNKNOWN")

    def test_selected_git_ref_has_priority_over_repository_default_branch(self):
        catalog = catalog_fixture()
        catalog["repositories"][0]["selected_ref"] = "feature/architecture"
        view = scope_view(catalog, "a2")
        self.assertEqual(view["metadata"]["navigation"]["source_location"]["ref"], "feature/architecture")

    def test_full_catalog_scope_is_valid_without_mutating_input(self):
        catalog = bundled_catalog()
        before = deepcopy(catalog)
        public_atlas = catalog["catalog_id"] == "0n-public-geometry-v1"
        root = "repo:studio" if public_atlas else "repo:ai_platform"
        view = scope_view(catalog, root)
        self.assertEqual(validate_catalog(catalog), [])
        self.assertEqual(catalog, before)
        self.assertEqual(errors(view), [])
        self.assertEqual(view["metadata"]["navigation"]["source_location"]["repo_id"], root.split(":")[1])
        self.assertGreater(view["metadata"]["navigation"]["total_children"], 0)
        self.assertLessEqual(len(view["artifacts"]), 450)
        self.assertLessEqual(len(view["relations"]), 2000)
        self.assertGreater(view["metadata"]["navigation"]["relation_summaries"]["internal_relations"], 0)
        branch = next(item for item in view["artifacts"] if item["metadata"]["navigation_role"] == "child")
        inside = scope_view(catalog, branch["id"])
        self.assertEqual(inside["metadata"]["navigation"]["total_children"], 1 if public_atlas else 53)
        if public_atlas:
            package = scope_view(catalog, "directory:src/lion_polyhedral")
            self.assertGreater(package["metadata"]["navigation"]["relation_summaries"]["exact"], 0)
            self.assertEqual(errors(package), [])
        else:
            self.assertGreater(inside["metadata"]["navigation"]["relation_summaries"]["aggregated"], 0)
        self.assertEqual(errors(inside), [])

    def test_bounds_invalid_modes_unknown_nodes_and_real_empty_catalog(self):
        catalog = catalog_fixture()
        for options in [{"mode": "runtime"}, {"node_id": "missing"}, {"limit": True}, {"limit": 301},
                        {"offset": -1}, {"relation_limit": 2001}]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                scope_view(catalog, **options)
        catalog["nodes"] = []
        catalog["relations"] = []
        view = scope_view(catalog)
        self.assertEqual(view["metadata"]["navigation"]["status"], "EMPTY_CATALOG")
        self.assertEqual(errors(view), [])


if __name__ == "__main__":
    unittest.main()
