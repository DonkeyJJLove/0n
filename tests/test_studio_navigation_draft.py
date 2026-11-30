"""Unsaved design work survives lazy scope changes without rewriting Git facts."""
from copy import deepcopy
import json
import unittest

from lion_studio.architecture import validate_catalog
from lion_studio.navigation import apply_draft, scope_view
from lion_studio.seeds import _artifact, _relation
from lion_studio.view_edits import collect_draft


def draft_catalog():
    paths = [
        ("repo", "repository", "", None),
        ("left", "directory", "src", "repo"),
        ("right", "directory", "contracts", "repo"),
        ("a", "file", "src/a.py", "left"),
        ("b", "file", "contracts/b.py", "right"),
        ("call", "function", "src/a.py", "a"),
    ]
    return {
        "schema": "lion.architecture/v1", "catalog_id": "draft-test", "revision": 7,
        "name": "Pinned architecture", "repositories": [{"id": "repo", "name": "Repo"}],
        "layers": [], "nodes": [
            {"id": identity, "name": identity, "kind": kind, "parent_id": parent,
             "path": path, "repository_id": "repo", "layer_ids": [],
             "source": {"repo_id": "repo", "path": path, "commit": "a" * 40,
                        "blob": "b" * 40, "status": "PINNED_SOURCE"},
             "semantic": {"role": "Source observation", "qualification": "STATIC_CANDIDATE"},
             "metadata": {"source_marker": identity}}
            for identity, kind, path, parent in paths],
        "relations": [
            {"id": "observed", "source": "a", "target": "b", "kind": "imports",
             "qualification": "STATIC_CANDIDATE", "evidence": {"path": "src/a.py", "line_start": 2}}
        ],
        "processes": [], "sources": [], "coverage": {"live_observation": False},
    }


def artifact(project, identity):
    return next(item for item in project["artifacts"] if item["id"] == identity)


class NavigationDraftTests(unittest.TestCase):
    def test_source_references_and_relation_contract_fields_survive_navigation(self):
        catalog = draft_catalog()
        next(n for n in catalog["nodes"] if n["id"] == "b")["parent_id"] = "left"
        view = scope_view(catalog, "left")
        reference = {"path": "docs/contract.md", "repo": "repo", "ref": "declared", "sha256": "", "status": "DECLARED", "pointer": "L1"}
        artifact(view, "a")["sources"].append(reference)
        edge = next(r for r in view["relations"] if r["id"] == "observed")
        edge.update(contract_ref="contract:admission/v1", critical=True, modality="required", polarity="negative")
        edge["sources"].append(reference)
        edge["axes"]["currentness"] = "PINNED"
        draft, _ = collect_draft(catalog, view)
        reopened = scope_view(catalog, "left", draft=draft)
        restored = next(r for r in reopened["relations"] if r["id"] == "observed")
        self.assertIn(reference, artifact(reopened, "a")["sources"])
        self.assertEqual(restored["contract_ref"], "contract:admission/v1")
        self.assertTrue(restored["critical"])
        self.assertEqual(restored["modality"], "required")
        self.assertEqual(restored["polarity"], "negative")
        self.assertEqual(restored["axes"]["currentness"], "PINNED")
        self.assertEqual(restored["sources"], [reference])
        effective = apply_draft(catalog, draft)
        self.assertEqual(effective["relations"][0]["evidence"], catalog["relations"][0]["evidence"])

    def test_edits_from_two_scopes_and_new_child_survive_a_third_scope(self):
        catalog = draft_catalog()
        original = deepcopy(catalog)
        left = scope_view(catalog, "left")
        artifact(left, "a")["name"] = "Materializer candidate"
        first, _ = collect_draft(catalog, left)

        inside = scope_view(catalog, "a", draft=first)
        inside["artifacts"].append(_artifact("manual-check", "Admission check", "contract", "a"))
        inside["relations"].append(_relation("manual-edge", "manual-check", "call", "requires", "Checks callable"))
        second, _ = collect_draft(catalog, inside, prior_draft=first)

        right = scope_view(catalog, "right", draft=second)
        artifact(right, "b")["position"] = [7, -2, 3]
        third, _ = collect_draft(catalog, right, prior_draft=second)
        # Serialization is the same boundary used by saved/exported projects.
        third = json.loads(json.dumps(third))
        effective = apply_draft(catalog, third)
        nodes = {node["id"]: node for node in effective["nodes"]}
        self.assertEqual(nodes["a"]["design"]["name"], "Materializer candidate")
        self.assertEqual(nodes["b"]["design"]["position"], [7, -2, 3])
        manual = [node for node in nodes.values() if node["name"] == "Admission check"]
        self.assertEqual(len(manual), 1)
        self.assertEqual(manual[0]["parent_id"], "a")
        edge = next(edge for edge in effective["relations"] if edge["id"] != "observed")
        self.assertEqual(edge["source"], manual[0]["id"])
        self.assertEqual(edge["target"], "call")
        self.assertEqual(validate_catalog(effective), [])
        self.assertEqual(catalog, original)
        reopened = scope_view(catalog, "a", draft=third)
        self.assertIn(manual[0]["id"], {item["id"] for item in reopened["artifacts"]})

    def test_git_scope_name_edit_preserves_a_different_design_parent(self):
        catalog = draft_catalog()
        next(node for node in catalog["nodes"] if node["id"] == "a")["design"] = {"parent_id": "right"}
        source_view = scope_view(catalog, "left", mode="git")
        artifact(source_view, "a")["name"] = "Reviewed name"
        draft, _ = collect_draft(catalog, source_view)
        effective = apply_draft(catalog, draft)
        node = next(node for node in effective["nodes"] if node["id"] == "a")
        self.assertEqual(node["parent_id"], "left")
        self.assertEqual(node["design"]["parent_id"], "right")
        self.assertEqual(node["design"]["name"], "Reviewed name")
        design_view = scope_view(catalog, "right", mode="design", draft=draft)
        self.assertIn("a", {item["id"] for item in design_view["artifacts"]})
        self.assertEqual(artifact(design_view, "a")["parent_id"], "right")

    def test_git_relation_name_edit_preserves_the_planned_direction_and_kind(self):
        catalog = draft_catalog()
        other_file = next(node for node in catalog["nodes"] if node["id"] == "b")
        other_file.update(parent_id="left", path="src/b.py")
        other_file["source"]["path"] = "src/b.py"
        planned = {"source": "b", "target": "a", "kind": "requires", "name": "Planned reverse",
                   "source_endpoint": {"artifact_id": "b"}, "target_endpoint": {"artifact_id": "a"},
                   "source_revision": 2, "target_revision": 4}
        catalog["relations"][0]["design"] = deepcopy(planned)
        project = scope_view(catalog, "left", mode="git")
        edge = next(edge for edge in project["relations"] if edge["id"] == "observed")
        self.assertEqual(edge["source"]["artifact_id"], "a")
        self.assertEqual(edge["target"]["artifact_id"], "b")
        edge["name"] = "Reviewed source dependency"
        draft, _ = collect_draft(catalog, project)
        effective = apply_draft(catalog, draft)
        record = effective["relations"][0]
        self.assertEqual(record["source"], "a")
        self.assertEqual(record["target"], "b")
        self.assertEqual(record["design"], {**planned, "name": "Reviewed source dependency", "qualification": "USER_DECLARED_DESIGN"})
        reopened = scope_view(catalog, "left", mode="design", draft=draft)
        projected = next(edge for edge in reopened["relations"] if edge["id"] == "observed")
        self.assertEqual(projected["source"]["artifact_id"], "b")
        self.assertEqual(projected["target"]["artifact_id"], "a")
        self.assertEqual(projected["kind"], "requires")

    def test_rebinding_only_revision_pins_survives_leaving_and_reopening_scope(self):
        catalog = draft_catalog()
        nodes = {node["id"]: node for node in catalog["nodes"]}
        nodes["b"].update(parent_id="left", path="src/b.py")
        nodes["b"]["source"]["path"] = "src/b.py"
        nodes["a"]["design"] = {"source_artifact_revision": 3}
        nodes["b"]["design"] = {"source_artifact_revision": 5}
        catalog["relations"][0]["design"] = {"source_revision": 1, "target_revision": 1}
        project = scope_view(catalog, "left")
        edge = next(edge for edge in project["relations"] if edge["id"] == "observed")
        edge["source_revision"] = artifact(project, edge["source"]["artifact_id"])["revision"]
        edge["target_revision"] = artifact(project, edge["target"]["artifact_id"])["revision"]
        self.assertEqual((edge["source_revision"], edge["target_revision"]), (3, 5))
        draft, _ = collect_draft(catalog, project)
        elsewhere = scope_view(catalog, "right", draft=draft)
        retained, _ = collect_draft(catalog, elsewhere, prior_draft=draft)
        reopened = scope_view(catalog, "left", draft=retained)
        edge = next(edge for edge in reopened["relations"] if edge["id"] == "observed")
        self.assertEqual((edge["source_revision"], edge["target_revision"]), (3, 5))
        self.assertEqual((artifact(reopened, "a")["revision"], artifact(reopened, "b")["revision"]), (3, 5))
        effective = apply_draft(catalog, retained)
        self.assertEqual(effective["relations"][0]["source"], "a")
        self.assertEqual(effective["relations"][0]["target"], "b")
        self.assertEqual(catalog["relations"][0]["design"], {"source_revision": 1, "target_revision": 1})

    def test_explicit_design_reparenting_does_not_move_the_source_file(self):
        catalog = draft_catalog()
        project = scope_view(catalog, "left", mode="design")
        artifact(project, "a")["parent_id"] = "repo"
        draft, _ = collect_draft(catalog, project)
        effective = apply_draft(catalog, draft)
        node = next(node for node in effective["nodes"] if node["id"] == "a")
        self.assertEqual(node["parent_id"], "left")
        self.assertEqual(node["design"]["parent_id"], "repo")
        self.assertEqual(node["source"]["path"], "src/a.py")

    def test_generated_boundaries_and_aggregate_edges_never_become_catalog_records(self):
        catalog = draft_catalog()
        # At repo level a->b is a branch summary; at left level b is external context.
        for scope in ("repo", "left"):
            with self.subTest(scope=scope):
                project = scope_view(catalog, scope)
                summaries = [edge for edge in project["relations"] if edge["metadata"].get("navigation_skip_merge")]
                self.assertTrue(summaries)
                draft, _ = collect_draft(catalog, project)
                effective = apply_draft(catalog, draft)
                self.assertEqual({node["id"] for node in effective["nodes"]}, {node["id"] for node in catalog["nodes"]})
                self.assertEqual({edge["id"] for edge in effective["relations"]}, {"observed"})
                self.assertNotIn("design", effective["relations"][0])

    def test_editing_one_scope_preserves_all_raw_source_records(self):
        catalog = draft_catalog()
        original = deepcopy(catalog)
        project = scope_view(catalog, "left")
        item = artifact(project, "a")
        item["name"] = "Proposed role"
        item["metadata"]["source_binding"]["path"] = "forged/path.py"
        item["sources"] = [{"path": "other/path.py"}]
        draft, _ = collect_draft(catalog, project)
        effective = apply_draft(catalog, draft)
        for before, after in zip(original["nodes"], effective["nodes"]):
            self.assertEqual({k: v for k, v in before.items() if k != "design"},
                             {k: v for k, v in after.items() if k != "design"})
        self.assertEqual(original["relations"], effective["relations"])
        self.assertEqual(catalog, original)

    def test_draft_cannot_be_replayed_on_a_newer_catalog_revision(self):
        catalog = draft_catalog()
        draft, _ = collect_draft(catalog, scope_view(catalog, "left"))
        changed = deepcopy(catalog)
        changed["revision"] += 1
        with self.assertRaises(ValueError):
            apply_draft(changed, draft)
        with self.assertRaises(ValueError):
            collect_draft(changed, scope_view(changed, "right"), prior_draft=draft)

    def test_apply_draft_rejects_source_rewrite_and_dangling_manual_relationship(self):
        catalog = draft_catalog()
        draft = {"schema": "lion.navigation-draft/v1", "catalog_id": catalog["catalog_id"],
                 "revision": catalog["revision"], "nodes": [{"id": "a", "source": {"path": "fake.py"}}], "relations": []}
        with self.assertRaises(ValueError):
            apply_draft(catalog, draft)
        draft["nodes"] = []
        draft["relations"] = [{"id": "manual", "source": "a", "target": "missing", "kind": "requires"}]
        with self.assertRaises(ValueError):
            apply_draft(catalog, draft)

    def test_design_cycle_introduced_after_navigation_is_rejected_globally(self):
        catalog = draft_catalog()
        project = scope_view(catalog, "a")
        artifact(project, "a")["parent_id"] = "call"
        with self.assertRaises(ValueError):
            draft, _ = collect_draft(catalog, project)
            apply_draft(catalog, draft)


if __name__ == "__main__":
    unittest.main()
