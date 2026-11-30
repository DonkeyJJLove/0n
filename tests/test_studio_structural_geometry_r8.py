from copy import deepcopy
import json
import math
from pathlib import Path
import shutil
import subprocess
import unittest

from lion_studio.structural_geometry import analyze_layout, PROFILE


def node(identifier, position=None, parent=None, **metadata):
    return {"id": identifier, "name": identifier, "parent_id": parent, "position": position or [0, 0, 0],
            "revision": 3, "parameters": {"sample": {"value": 7, "type": "number"}},
            "tiles": [{"id": identifier + ":identity", "face": "identity", "ports": []}],
            "metadata": metadata}


def edge(identifier, source, target, kind="calls", **metadata):
    return {"id": identifier, "kind": kind, "source": {"artifact_id": source},
            "target": {"artifact_id": target}, "contract_ref": "contract:sample", "metadata": metadata}


def project(nodes=None, relations=None):
    return {"schema": "lion.polyhedral.studio/v2", "project_id": "p", "revision": 8,
            "artifacts": nodes if nodes is not None else [node("a"), node("b"), node("c")],
            "relations": relations if relations is not None else [edge("ab", "a", "b"), edge("bc", "b", "c")],
            "metadata": {"source_descriptor": "fixture-only"}}


def metric_map(result, kind="nodes"):
    return {row["id"]: row for row in result["metrics"][kind]}


class StructuralGeometryR8Tests(unittest.TestCase):
    def test_preview_is_pure_and_explicit_apply_changes_only_geometry_and_layout_metadata(self):
        original = project()
        before = deepcopy(original)
        preview = analyze_layout(original)
        self.assertEqual(original, before)
        self.assertEqual(preview["profile"], PROFILE)
        self.assertEqual(preview["status"], "PREVIEW")
        self.assertEqual([a["position"] for a in preview["project"]["artifacts"]], [[0, 0, 0]] * 3)
        changed = analyze_layout(original, {"apply": True})
        self.assertEqual(changed["status"], "APPLIED_TO_COPY")
        self.assertNotEqual(changed["project"]["artifacts"][1]["position"], [0, 0, 0])
        self.assertEqual(changed["project"]["revision"], 8)
        for actual, source in zip(changed["project"]["artifacts"], before["artifacts"]):
            self.assertEqual({k: v for k, v in actual.items() if k != "position"},
                             {k: v for k, v in source.items() if k != "position"})
        self.assertEqual(changed["project"]["relations"], before["relations"])
        changed["project"]["artifacts"][0]["parameters"]["sample"]["value"] = 999
        self.assertEqual(original, before)

    def test_scc_cycle_is_one_layer_and_condensation_longest_paths_are_used(self):
        data = project([node(key) for key in "abcde"], [edge("ab", "a", "b"), edge("ba", "b", "a"),
            edge("bc", "b", "c"), edge("ad", "a", "d"), edge("dc", "d", "c"), edge("ce", "c", "e")])
        result = analyze_layout(data)
        metrics = metric_map(result)
        self.assertEqual([metrics[key]["layer"] for key in "abcde"], [0, 0, 2, 1, 3])
        self.assertEqual(metrics["a"]["scc_size"], 2)
        self.assertTrue(metrics["a"]["cyclic"])
        self.assertNotEqual(result["proposed_positions"]["a"], result["proposed_positions"]["b"])
        self.assertTrue(metric_map(result, "relations")["ba"]["same_scc"])

    def test_unreachable_and_isolated_nodes_have_unknown_hops_not_zero_or_infinite(self):
        data = project([node(key) for key in "abcd"], [edge("ab", "a", "b"), edge("cb", "c", "b")])
        result = analyze_layout(data, {"focus_id": "a"})
        rows = metric_map(result)
        self.assertEqual(rows["a"]["directed_hops_from_focus"], 0)
        self.assertEqual(rows["b"]["directed_hops_from_focus"], 1)
        self.assertIsNone(rows["c"]["directed_hops_from_focus"])
        self.assertEqual(rows["c"]["undirected_hops_from_focus"], 2)
        self.assertIsNone(rows["d"]["undirected_hops_from_focus"])
        self.assertEqual(result["coverage"]["weak_components"], 2)
        self.assertNotEqual(result["proposed_positions"]["a"][2], result["proposed_positions"]["d"][2])
        json.dumps(result, allow_nan=False)

    def test_reordered_input_is_deterministic_and_changed_edges_change_derived_layers(self):
        first = project()
        reordered = deepcopy(first)
        reordered["artifacts"].reverse()
        reordered["relations"].reverse()
        a, b = analyze_layout(first), analyze_layout(reordered)
        self.assertEqual(a["proposed_positions"], b["proposed_positions"])
        self.assertEqual(a["metrics"], b["metrics"])
        self.assertEqual(a["pins"], b["pins"])
        swapped = project(relations=[edge("ba", "b", "a"), edge("ac", "a", "c")])
        c = analyze_layout(swapped)
        self.assertNotEqual(a["pins"]["graph_digest"], c["pins"]["graph_digest"])
        self.assertNotEqual(a["proposed_positions"], c["proposed_positions"])

    def test_translation_preserves_distance_direction_and_semantic_graph_pin(self):
        data = project([node("a", [1, 3, -2]), node("b", [4, 7, 10])], [edge("ab", "a", "b")])
        original = analyze_layout(data)
        moved = deepcopy(data)
        for artifact in moved["artifacts"]:
            artifact["position"] = [value + delta for value, delta in zip(artifact["position"], [13, -7, 99])]
        transformed = analyze_layout(moved)
        before, after = original["metrics"]["relations"][0], transformed["metrics"]["relations"][0]
        self.assertEqual(before["view_distance"], 13)
        self.assertEqual(before["view_distance"], after["view_distance"])
        self.assertEqual(before["direction"], after["direction"])
        self.assertEqual(original["pins"]["graph_digest"], transformed["pins"]["graph_digest"])
        self.assertNotEqual(original["pins"]["geometry_digest"], transformed["pins"]["geometry_digest"])
        self.assertEqual(original["proposed_positions"], transformed["proposed_positions"])

    def test_strength_requires_context_and_zero_is_valid_while_missing_is_unknown(self):
        data = project([node(key) for key in "abc"], [edge("ab", "a", "b", topology={"strength": {
            "value": 0, "unit": "normalized", "meaning": "declared coupling", "source_ref": "evidence:fixture"}}),
            edge("bc", "b", "c", topology={"strength": {"value": 1, "unit": "normalized"}})])
        result = analyze_layout(data)
        rows = metric_map(result, "relations")
        self.assertEqual(rows["ab"]["strength"]["status"], "DECLARED")
        self.assertEqual(rows["ab"]["ideal_distance"], 8)
        self.assertEqual(rows["ab"]["distance_residual"], -8)
        self.assertEqual(rows["bc"]["strength"]["status"], "UNKNOWN")
        self.assertIsNone(rows["bc"]["ideal_distance"])
        self.assertIsNone(rows["bc"]["distance_residual"])
        self.assertIsNone(rows["ab"]["direction"]["azimuth_deg"])
        self.assertEqual(rows["ab"]["direction"]["status"], "COINCIDENT")

    def test_pins_context_and_selection_protect_user_owned_geometry(self):
        data = project([node("a", [7, 9, 4], geometry_pinned=True),
            node("b", [8, 7, 5], navigation_role="ancestor"),
            node("c", [6, 7, 8]), node("d", [11, 12, 13])],
            [edge("ab", "a", "b"), edge("bc", "b", "c"), edge("cd", "c", "d")])
        result = analyze_layout(data, {"apply": True, "selected_ids": ["a", "b", "c"]})
        positions = {row["id"]: row["position"] for row in result["project"]["artifacts"]}
        self.assertEqual(positions["a"], [7, 9, 4])
        self.assertEqual(positions["b"], [8, 7, 5])
        self.assertEqual(positions["d"], [11, 12, 13])
        self.assertNotEqual(positions["c"], [6, 7, 8])
        self.assertEqual({row["id"]: row["move_blocked"] for row in result["metrics"]["nodes"]},
                         {"a": "PINNED", "b": "CONTEXT", "c": None, "d": "NOT_SELECTED"})

    def test_dependency_layer_containment_and_abstraction_have_distinct_provenance(self):
        data = project([node("a", parent="b", topology={"level": {"id": "high", "rank": 99, "frame_ref": "design"}}),
                        node("b")], [edge("ab", "a", "b")])
        rows = metric_map(analyze_layout(data))
        self.assertEqual(rows["a"]["layer"], 0)
        self.assertEqual(rows["a"]["containment_depth"], 1)
        self.assertEqual(rows["a"]["abstraction"]["rank"], 99)
        self.assertEqual(rows["b"]["layer"], 1)
        self.assertEqual(rows["b"]["abstraction"]["status"], "UNKNOWN")
        data["artifacts"][1]["parent_id"] = "a"
        self.assertIsNone(metric_map(analyze_layout(data))["a"]["containment_depth"])

    def test_multiplicity_is_not_collapsed_and_edge_filter_coverage_is_explicit(self):
        data = project([node("a"), node("b")], [edge("ab1", "a", "b"), edge("ab2", "a", "b"),
            edge("evidence", "b", "a", "evidence_for"), edge("outside", "a", "external")])
        result = analyze_layout(data)
        self.assertEqual(result["coverage"]["relations_used"], 2)
        self.assertEqual(result["coverage"]["excluded_kind_ids"], ["evidence"])
        self.assertEqual(result["coverage"]["unresolved_endpoint_ids"], ["outside"])
        self.assertEqual(metric_map(result)["a"]["out_relations"], 2)
        self.assertEqual(metric_map(result, "relations")["ab1"]["multiplicity"], 2)
        excluded = metric_map(result, "relations")["evidence"]
        self.assertFalse(excluded["graph_included"])
        self.assertIsNone(excluded["dependency_hops_source_target"])
        self.assertEqual(excluded["all_type_pair_multiplicity"], 1)
        all_types = analyze_layout(data, {"relation_kinds": ["*"]})
        self.assertTrue(metric_map(all_types)["a"]["cyclic"])

    def test_bounds_and_malformed_controls_fail_without_partial_changes(self):
        for options in ({"apply": "true"}, {"layer_spacing": True}, {"layer_spacing": float("nan")},
                        {"selected_ids": ["outside"]}, {"relation_kinds": ["*", "calls"]},
                        {"focus_id": "missing"}, {"profile": "invented"}, {"execute": True}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                analyze_layout(project(), options)
        with self.assertRaises(ValueError):
            analyze_layout(project([node(str(i)) for i in range(451)], []))
        with self.assertRaises(ValueError):
            analyze_layout(project(relations=[edge(str(i), "a", "b") for i in range(2001)]))
        with self.assertRaises(ValueError):
            analyze_layout(project([node("a", [0, float("inf"), 0])], []))
        with self.assertRaises(ValueError):
            analyze_layout(project([node("a"), node("a")], []))
        with self.assertRaises(ValueError):
            analyze_layout(project(relations=[edge("duplicate", "a", "b"), edge("duplicate", "a", "b")]))

    def test_maximum_finite_chain_uses_iterative_graph_traversal(self):
        data = project([node(str(i).zfill(3)) for i in range(450)],
            [edge(str(i), str(i).zfill(3), str(i+1).zfill(3)) for i in range(449)])
        result = analyze_layout(data)
        self.assertEqual(metric_map(result)["449"]["layer"], 449)
        self.assertEqual(metric_map(result)["449"]["directed_hops_from_focus"], 449)
        json.dumps(result, allow_nan=False)

    def test_large_cycles_reserve_finite_ring_spacing_instead_of_collapsing_members(self):
        ids = [str(i).zfill(3) for i in range(60)]
        data = project([node(key) for key in ids],
            [edge(str(i), key, ids[(i + 1) % len(ids)]) for i, key in enumerate(ids)])
        result = analyze_layout(data)
        positions = result["proposed_positions"]
        self.assertGreaterEqual(math.dist(positions[ids[0]], positions[ids[1]]), 4.99999)
        self.assertEqual({row["layer"] for row in result["metrics"]["nodes"]}, {0})
        self.assertTrue(all(row["cyclic"] for row in result["metrics"]["nodes"]))
        self.assertFalse(result["coverage"]["shape_collision_free_claimed"])

    @unittest.skipUnless(shutil.which("node"), "Node.js is not available")
    def test_browser_pure_presenters_keep_unknown_zero_units_and_stale_snapshot_distinct(self):
        module = Path(__file__).resolve().parents[1] / "src/lion_studio/web/structural-layout.js"
        script = r"""
const fs = require('node:fs'), assert = require('node:assert/strict');
(async () => {
 const source = fs.readFileSync(process.argv[1], 'utf8');
 const m = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
 assert.equal(m.formatMetric(0, 'hop'), '0 hop');
 assert.equal(m.formatMetric(null, 'hop'), 'UNKNOWN');
 assert.equal(m.formatMetric(Infinity), 'UNKNOWN');
 assert.equal(m.formatMetric(-0.00000001), '0');
 const result = {schema:m.LAYOUT_SCHEMA, coverage:{artifacts:2,relations_used:1,relations_total:3,strong_components:2,weak_components:1},metrics:{nodes:[{id:'a',layer:0,scc_id:'a',scc_size:1,cyclic:false,containment_depth:0,abstraction:{status:'UNKNOWN'},in_relations:0,out_relations:1,distinct_neighbors:1,directed_hops_from_focus:0,undirected_hops_from_focus:0,move_distance:0,move_blocked:'PINNED'}],relations:[{id:'r',source:'a',target:'b',kind:'calls',layer_delta:1,same_scc:false,multiplicity:1,strength:{status:'UNKNOWN'},view_distance:0,proposed_distance:8,direction:{azimuth_deg:null,elevation_deg:null},ideal_distance:null,distance_residual:null,ideal_basis:'UNKNOWN_WEIGHT'}]}};
 const nodeRows = new Map(m.inspectLayout(result,{type:'artifact',id:'a'}));
 assert.equal(nodeRows.get('Warstwa grafu'),'0 layer');
 assert.equal(nodeRows.get('Deklarowana abstrakcja'),'UNKNOWN');
 assert.equal(nodeRows.get('Ochrona pozycji'),'PINNED');
 const relationRows = new Map(m.inspectLayout(result,{type:'relation',id:'r'}));
 assert.equal(relationRows.get('Odległość w obecnym widoku'),'0 view_unit');
 assert.equal(relationRows.get('Odległość idealna profilu'),'UNKNOWN');
 assert.match(m.summarizeLayout(result), /1\/3 relacji/);
 assert.deepEqual(m.inspectLayout(result,{type:'artifact',id:'missing'}),[]);
 assert.equal(m.sameProjectSnapshot({project_id:'p',revision:1},{project_id:'p',revision:2}),false);
 assert.equal(m.sameProjectSnapshot({project_id:'p',revision:1},{project_id:'p',revision:1}),true);
 process.stdout.write('structural layout presenter assertions: PASS\n');
})().catch(error=>{console.error(error);process.exit(1);});
"""
        result = subprocess.run([shutil.which("node"), "-e", script, str(module)],
            capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
