from copy import deepcopy
import json
from pathlib import Path
import unittest

from lion_studio.model import (SCHEMA, normalize_workspace, validate_workspace,
                               evaluate_gate, simulate_workspace, migrate_workspace)


def node(identity, value=None, kind="number", unit="", parent=None, direction="inout", capacity=0):
    return {"id": identity, "parent_id": parent, "parameters": {"value": {"type": kind, "value": value, "unit": unit}},
            "tiles": [{"id": "t", "face": "output", "ports": [{"id": "p", "direction": direction, "type": kind,
                      "unit": unit, "parameter": "value", "capacity": capacity}]}]}


def relation(identity, source, target, *, kind="dataflow", gate=None, factor=1, offset=0):
    return {"id": identity, "kind": kind, "source": {"artifact_id": source, "tile_id": "t", "port_id": "p"},
            "target": {"artifact_id": target, "tile_id": "t", "port_id": "p"}, "source_revision": 1, "target_revision": 1,
            "bindings": [{"source_parameter": "value", "target_parameter": "value", "transform": "scale" if factor != 1 or offset != 0 else "identity", "factor": factor, "offset": offset}],
            "gate": gate or {"op": "all", "args": []}}


def project(nodes=None, edges=None):
    return normalize_workspace({"schema": SCHEMA, "project_id": "test-project", "artifacts": nodes or [], "relations": edges or []})


def errors(p):
    return [i for i in validate_workspace(p) if i["severity"] == "error"]


class ValidationTests(unittest.TestCase):
    def test_normalization_preserves_extensions_and_invalid_supplied_values(self):
        raw = {"project_id": "x", "metadata": {"custom": [1]}, "artifacts": [{"id": "a", "position": "bad", "extra": {"x": 2}}]}
        normalized = normalize_workspace(raw)
        self.assertEqual(normalized["artifacts"][0]["position"], "bad")
        self.assertEqual(normalized["artifacts"][0]["extra"], {"x": 2})
        normalized["metadata"]["custom"].append(2)
        self.assertEqual(raw["metadata"]["custom"], [1])
        self.assertTrue(errors(normalized))

    def test_bool_is_not_number_and_nonfinite_is_invalid(self):
        for value in (True, "3", float("nan"), float("inf")):
            with self.subTest(value=value):
                self.assertTrue(errors(project([node("a", value)])))

    def test_malformed_inputs_return_issues_not_exceptions(self):
        good = project([node("a", 2), node("b")], [relation("r", "a", "b")])
        cases = [None, [], True, 4, "text"]
        for path in (("artifacts",), ("relations",), ("groups",), ("frame",),
                     ("artifacts", 0), ("artifacts", 0, "id"), ("artifacts", 0, "parent_id"),
                     ("artifacts", 0, "tiles"), ("artifacts", 0, "tiles", 0, "ports"),
                     ("artifacts", 0, "parameters"), ("relations", 0, "source"),
                     ("relations", 0, "kind"), ("relations", 0, "bindings"), ("relations", 0, "gate")):
            for value in (None, [], {}, True, 4, "bad"):
                changed = deepcopy(good); target = changed
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value; cases.append(changed)
        for case in cases:
            with self.subTest(case=str(case)[:180]):
                self.assertIsInstance(validate_workspace(case), list)

    def test_cycles_dangling_duplicate_and_limits(self):
        p = project([node("a", parent="b"), node("b", parent="a")])
        self.assertIn("CONTAINMENT_CYCLE", {x["code"] for x in errors(p)})
        p = project([node("a"), node("a")])
        self.assertIn("DUPLICATE_ID", {x["code"] for x in errors(p)})
        p = project([node("a", parent="absent")])
        self.assertIn("PARENT_REFERENCE", {x["code"] for x in errors(p)})
        self.assertIn("WORKSPACE_LIMIT", {x["code"] for x in errors(project([node(str(i)) for i in range(501)]))})
        cycle = {}; cycle["loop"] = cycle
        self.assertEqual(validate_workspace(cycle)[0]["code"], "CYCLIC_JSON")

    def test_same_face_can_have_multiple_tiles(self):
        a = node("a"); other = deepcopy(a["tiles"][0]); other["id"] = "other"; a["tiles"].append(other)
        self.assertEqual(errors(project([a])), [])

    def test_semantic_cycles_and_artifact_only_endpoints_are_valid(self):
        p = project([node("a"), node("b")], [{"id": "ab", "kind": "supports", "source": {"artifact_id": "a"}, "target": {"artifact_id": "b"}},
                                             {"id": "ba", "kind": "supports", "source": {"artifact_id": "b"}, "target": {"artifact_id": "a"}}])
        self.assertEqual(errors(p), [])
        self.assertEqual(simulate_workspace(p)["status"], "NO_EXECUTABLE_RELATIONS")

    def test_units_require_explicit_conversion_and_match_bound_parameters(self):
        p = project([node("a", 100, unit="cm"), node("b", unit="m")], [relation("r", "a", "b", factor=.01)])
        self.assertIn("UNIT_MISMATCH", {x["code"] for x in errors(p)})
        p["relations"][0]["bindings"][0]["unit_conversion"] = {"from": "cm", "to": "m"}
        self.assertEqual(errors(p), [])
        self.assertEqual(simulate_workspace(p)["values"]["b"]["value"]["value"], 1)
        p["artifacts"][0]["tiles"][0]["ports"][0]["parameter"] = ""
        p["artifacts"][0]["parameters"]["value"]["unit"] = "kg"
        self.assertIn("BINDING_PORT_UNIT", {x["code"] for x in errors(p)})

    def test_shared_exposed_alias_capacity(self):
        nodes = [node("p", direction="in", capacity=1), node("child", parent="p", direction="in", capacity=1), node("a", 1, direction="out"), node("b", 2, direction="out")]
        edges = [relation("ex", "p", "child", kind="exposes"), relation("a-p", "a", "p")]
        p = project(nodes, edges); self.assertEqual(errors(p), [])
        p["relations"].append(relation("b-p", "b", "p"))
        self.assertIn("CAPACITY_EXCEEDED", {x["code"] for x in errors(p)})


class GateTests(unittest.TestCase):
    def test_kleene_truth_tables(self):
        literal = lambda v: {"op": "literal", "value": v}
        cases = [("all", [True, None], "UNKNOWN"), ("all", [False, None], "FALSE"),
                 ("any", [True, None], "TRUE"), ("any", [False, None], "UNKNOWN"),
                 ("all", [], "TRUE"), ("any", [], "FALSE")]
        for op, args, expected in cases:
            self.assertEqual(evaluate_gate({"op": op, "args": [literal(x) for x in args]}, {})["state"], expected)
        self.assertEqual(evaluate_gate({"op": "not", "arg": literal(None)}, {})["state"], "UNKNOWN")

    def test_typed_comparisons_missing_values_units_and_bool(self):
        gate = {"op": "gte", "left": {"artifact_id": "a", "parameter": "v"}, "right": {"value": 4, "type": "number", "unit": "m"}}
        values = {"a": {"v": {"value": 5, "type": "number", "unit": "m"}}}
        self.assertEqual(evaluate_gate(gate, values)["state"], "TRUE")
        for change in ({"value": None}, {"type": "boolean", "value": True}, {"unit": "cm"}):
            v = deepcopy(values); v["a"]["v"].update(change)
            self.assertEqual(evaluate_gate(gate, v)["state"], "UNKNOWN")
        del values["a"]["v"]["unit"]
        self.assertEqual(evaluate_gate(gate, values)["state"], "UNKNOWN")
        self.assertEqual(evaluate_gate(gate, {})["state"], "UNKNOWN")

    def test_membership_and_nested_equality_do_not_coerce_bool_to_integer(self):
        gate = {"op": "in", "left": {"value": True, "type": "boolean", "unit": ""}, "right": {"value": [1], "type": "array", "unit": ""}}
        self.assertEqual(evaluate_gate(gate, {})["state"], "FALSE")
        gate = {"op": "eq", "left": {"value": {"a": True}, "type": "object", "unit": ""}, "right": {"value": {"a": 1}, "type": "object", "unit": ""}}
        self.assertEqual(evaluate_gate(gate, {})["state"], "FALSE")

    def test_gate_depth_nodes_invalid_ops_and_references(self):
        gate = {"op": "literal", "value": True}
        for _ in range(17): gate = {"op": "not", "arg": gate}
        self.assertEqual(evaluate_gate(gate, {})["state"], "UNKNOWN")
        wide = {"op": "all", "args": [{"op": "literal", "value": True}] * 256}
        self.assertEqual(evaluate_gate(wide, {})["state"], "UNKNOWN")
        for bad in ({"op": "eval", "code": "boom"}, {"op": "literal", "value": 1}, {"op": "all"}, {"op": "eq", "left": {}, "right": []}):
            self.assertEqual(evaluate_gate(bad, {})["state"], "UNKNOWN")


class SimulationTests(unittest.TestCase):
    def test_pipeline_is_synchronous_deterministic_and_does_not_mutate(self):
        p = project([node("a", 3), node("b"), node("c")], [relation("ab", "a", "b", factor=2), relation("bc", "b", "c", offset=1)])
        before = deepcopy(p); result = simulate_workspace(p)
        self.assertEqual(result["status"], "CONVERGED")
        self.assertEqual(result["values"]["c"]["value"]["value"], 7)
        self.assertEqual(result["steps"], 3)
        self.assertEqual(p, before)
        self.assertEqual(result, simulate_workspace(p))

    def test_stale_boolean_revision_and_cross_scope_block(self):
        for value in (0, 2, None, True):
            p = project([node("a", 1), node("b")], [relation("r", "a", "b")]); p["relations"][0]["source_revision"] = value
            r = simulate_workspace(p)
            self.assertEqual(r["blocked"][0]["reason"], "STALE_REVISION")
            self.assertIsNone(r["values"]["b"]["value"]["value"])
        p = project([node("a", 1), node("parent"), node("b", parent="parent")], [relation("r", "a", "b")])
        self.assertEqual(simulate_workspace(p)["blocked"][0]["reason"], "BOUNDARY_CROSSING")

    def test_exposes_propagates_through_public_boundary(self):
        p = project([node("a", 7, direction="out"), node("parent", direction="in"), node("child", parent="parent", direction="in")],
                    [relation("a-parent", "a", "parent"), relation("parent-child", "parent", "child", kind="exposes")])
        self.assertEqual(errors(p), [])
        self.assertEqual(simulate_workspace(p)["values"]["child"]["value"]["value"], 7)

    def test_competing_writes_abort_entire_step_even_when_values_equal(self):
        p = project([node("a", 1), node("b", 1), node("c"), node("d")],
                    [relation("ac", "a", "c"), relation("bc", "b", "c"), relation("ad", "a", "d")])
        r = simulate_workspace(p)
        self.assertEqual(r["status"], "CONFLICT")
        self.assertIsNone(r["values"]["c"]["value"]["value"])
        self.assertIsNone(r["values"]["d"]["value"]["value"])

    def test_cycles_step_limit_and_numeric_overflow(self):
        p = project([node("a", 1), node("b", 2)], [relation("ab", "a", "b", offset=1), relation("ba", "b", "a", offset=1)])
        self.assertEqual(simulate_workspace(p, {"max_steps": 5})["status"], "STEP_LIMIT")
        for limit in (0, 101, True, "10"):
            self.assertEqual(simulate_workspace(p, {"max_steps": limit})["status"], "INVALID")
        p = project([node("a", 1e308), node("b")], [relation("ab", "a", "b", factor=1e308)])
        self.assertEqual(simulate_workspace(p)["blocked"][0]["reason"], "NONFINITE_RESULT")

    def test_false_unknown_gates_and_target_type_are_not_silent_writes(self):
        for truth, expected in ((False, "GATE_FALSE"), (None, "GATE_UNKNOWN")):
            p = project([node("a", 1), node("b")], [relation("ab", "a", "b", gate={"op": "literal", "value": truth})])
            self.assertEqual(simulate_workspace(p)["blocked"][0]["reason"], expected)
        p = project([node("a", "oops", kind="any"), node("b", kind="number")], [relation("ab", "a", "b")])
        self.assertEqual(simulate_workspace(p)["blocked"][0]["reason"], "RESULT_TYPE_MISMATCH")


class MigrationTests(unittest.TestCase):
    def test_r1_fixture_keeps_provenance_and_acceptance_without_runtime_claims(self):
        file = Path(__file__).parents[1] / "examples" / "mosaic_fixture.json"
        raw = json.loads(file.read_text(encoding="utf-8")); before = deepcopy(raw)
        migrated = migrate_workspace(raw)
        self.assertEqual(errors(migrated), [])
        self.assertEqual(len(migrated["artifacts"]), 7)
        self.assertEqual(len(migrated["relations"]), 2)
        self.assertEqual(migrated["metadata"]["migration"]["original_document"], raw)
        route = next(r for r in migrated["relations"] if r["id"] == "route-001")
        self.assertEqual(route["metadata"]["r1_link"]["accepted_by"], raw["links"][0]["accepted_by"])
        self.assertTrue(all(a["axes"]["materialization"] == "DESIGN" for a in migrated["artifacts"]))
        self.assertEqual(raw, before)
        self.assertEqual(simulate_workspace(migrated)["status"], "CONVERGED_WITH_BLOCKS")

    def test_invalid_r1_digest_or_unknown_schema_does_not_migrate(self):
        file = Path(__file__).parents[1] / "examples" / "mosaic_fixture.json"
        raw = json.loads(file.read_text(encoding="utf-8")); raw["artifacts"][0]["semantic_digest"] = "0" * 64
        with self.assertRaises(ValueError): migrate_workspace(raw)
        with self.assertRaises(ValueError): migrate_workspace({"schema": "unknown"})
        p = project(); self.assertEqual(migrate_workspace(p), p)


if __name__ == "__main__":
    unittest.main()
