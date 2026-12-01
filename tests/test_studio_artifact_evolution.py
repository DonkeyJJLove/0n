import copy
import unittest

from lion_studio.artifact_evolution import compile_process, evolve, reconcile_readings
from lion_studio.model import normalize_workspace
from lion_studio.store import digest


def node(identity, value=1, parent=None):
    return {"id": identity, "parent_id": parent,
            "parameters": {"value": {"type": "number", "value": value, "unit": "s"}},
            "tiles": [{"id": "io", "face": "routing", "role": "transfer", "ports": [
                {"id": "port", "direction": "inout", "type": "number", "unit": "s", "parameter": "value", "schema_ref": "value/v1"}]}]}


def edge(identity, source, target, gate=None):
    return {"id": identity, "kind": "dataflow", "source_revision": 1, "target_revision": 1,
            "source": {"artifact_id": source, "tile_id": "io", "port_id": "port"},
            "target": {"artifact_id": target, "tile_id": "io", "port_id": "port"},
            "bindings": [{"source_parameter": "value", "target_parameter": "value", "transform": "identity"}],
            "gate": gate if gate is not None else {"op": "literal", "value": True}}


def project(nodes=None, edges=None):
    return normalize_workspace({"project_id": "evolution-example", "revision": 1,
                                "artifacts": nodes if nodes is not None else [node("a")], "relations": edges or []})


def criteria():
    return [{"id": "valid", "kind": "valid_model", "scope": {}},
            {"id": "interface", "kind": "public_contract_preserved", "scope": {"artifact_ids": ["a"]}}]


def algorithm():
    return {"schema": "lion.model-algorithm/v1", "name": "Increase one bounded generation", "iterations": 1,
            "rules": [{"id": "plus-one", "source": {"artifact_id": "a", "parameter": "value"},
                       "target": {"artifact_id": "a", "parameter": "value"}, "transform": "offset", "offset": 1}]}


class ArtifactProcessTests(unittest.TestCase):
    def test_typed_explicit_relations_make_levels_while_containment_is_descriptive(self):
        base = project([node("root"), node("child", parent="root"), node("a"), node("b"), node("c")],
                       [edge("ab", "a", "b"), edge("bc", "b", "c"),
                        {"id": "meaning", "kind": "related_to", "source": {"artifact_id": "root"}, "target": {"artifact_id": "child"}}])
        result = compile_process(base)
        self.assertEqual(result["status"], "READY")
        self.assertEqual([[part["artifact_ids"] for part in batch] for batch in result["schedule"]], [[["a"]], [["b"]], [["c"]]])
        self.assertEqual(result["descriptive_relation_ids"], ["meaning"])
        self.assertEqual(result["edges"][0]["ports"]["source"]["schema_ref"], "value/v1")
        self.assertEqual(result["runtime_effect"], "NONE")

    def test_unknown_false_stale_and_type_mismatch_are_not_scheduled(self):
        for value, expected in [(None, "BLOCKED"), (False, "NO_ACTIVE_RELATIONS")]:
            base = project([node("a"), node("b")], [edge("ab", "a", "b", {"op": "literal", "value": value})])
            result = compile_process(base)
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["schedule"], [])
        base = project([node("a"), node("b")], [edge("ab", "a", "b")])
        base["relations"][0]["source_revision"] = 2
        self.assertEqual(compile_process(base)["blocked"][0]["reason"], "STALE")
        base["artifacts"][1]["tiles"][0]["ports"][0]["type"] = "string"
        self.assertEqual(compile_process(base)["status"], "INVALID")

    def test_cycles_require_each_feedback_relation_to_have_a_finite_bound(self):
        base = project([node("a"), node("b")], [edge("ab", "a", "b"), edge("ba", "b", "a")])
        result = compile_process(base)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["blocked"][0]["reason"], "UNBOUNDED_FEEDBACK")
        result = compile_process(base, {"ab": 2, "ba": 3})
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["schedule"][0][0]["feedback"])
        self.assertEqual(result["schedule"][0][0]["relation_iteration_limits"], {"ab": 2, "ba": 3})
        for bounds in ({"ab": True}, {"ab": 0}, {"ab": 101}, {"absent": 2}):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                compile_process(base, bounds)

    def test_schedule_digest_is_deterministic_and_inputs_are_not_mutated(self):
        base = project([node("a"), node("b"), node("c")], [edge("ab", "a", "b"), edge("ac", "a", "c")])
        before = copy.deepcopy(base)
        self.assertEqual(compile_process(base), compile_process(base))
        self.assertEqual(base, before)
        self.assertEqual(len(compile_process(base)["schedule"][1]), 2)
        self.assertEqual(compile_process(base)["schedule"][0][0]["outgoing_relation_ids"], ["ab", "ac"])

    def test_boundary_crossing_unknown_port_contract_and_competing_writes_stop(self):
        base = project([node("root"), node("a", parent="root"), node("b")], [edge("ab", "a", "b")])
        self.assertEqual(compile_process(base)["blocked"][0]["reason"], "BOUNDARY_CROSSING")
        base = project([node("a"), node("b")], [edge("ab", "a", "b")])
        base["artifacts"][0]["tiles"][0]["ports"][0]["schema_ref"] = ""
        self.assertEqual(compile_process(base)["blocked"][0]["reason"], "UNKNOWN_PORT_CONTRACT")
        base = project([node("a"), node("b"), node("c")], [edge("ac", "a", "c"), edge("bc", "b", "c")])
        result = compile_process(base)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["blocked"][0]["reason"], "COMPETING_WRITERS")


class ArtifactEvolutionTests(unittest.TestCase):
    def test_default_requires_real_supplied_readback_and_stops_after_plan(self):
        base = project()
        request = {"base_project": base, "criteria": criteria(), "generation_limit": 3, "algorithm": algorithm()}
        result = evolve(request)
        self.assertEqual(result["status"], "AWAITING_READBACK")
        self.assertEqual(len(result["generations"]), 1)
        self.assertEqual(result["completed_generations"], 0)
        self.assertEqual(result["final_project_digest"], digest(base))
        plan = result["generations"][0]["plan"]
        self.assertEqual(plan["effect"], "NONE")
        self.assertEqual(plan["base_project_digest"], digest(base))
        self.assertEqual(result["runtime_effect"], "NONE")

    def test_finite_numeric_generations_keep_exact_criteria_and_source_immutable(self):
        base = project()
        request = {"base_project": base, "criteria": criteria(), "expected_criteria_digest": digest(criteria()),
                   "generation_limit": 3, "algorithm": algorithm(), "readback_mode": "simulated"}
        original = copy.deepcopy(request)
        result = evolve(request)
        self.assertEqual(result["completed_generations"], 3)
        final = result["projects"][result["final_project_digest"]]
        self.assertEqual(final["artifacts"][0]["parameters"]["value"]["value"], 4)
        self.assertEqual(request, original)
        self.assertEqual(result, evolve(request))
        self.assertTrue(all(g["criteria_digest"] == digest(criteria()) for g in result["generations"]))
        self.assertTrue(all(g["readback"]["source"] == "SYNTHETIC_READBACK" for g in result["generations"]))
        self.assertEqual(result["formalization_status"], "CANDIDATE")

    def test_contract_break_is_falsified_retained_and_cannot_creep_across_generations(self):
        base, bad = project(), project()
        bad["artifacts"][0]["tiles"][0]["ports"][0]["schema_ref"] = "value/v2"
        result = evolve({"base_project": base, "criteria": criteria(), "generations": [{"candidates": [{"id": "broken", "project": bad}]}]})
        self.assertEqual(result["status"], "FALSIFIED")
        self.assertEqual(result["projects"][digest(bad)], bad)
        self.assertEqual(result["counterexamples"][0]["criterion_id"], "interface")
        self.assertIsNone(result["generations"][0]["plan"])

    def test_unknown_algorithm_and_unknown_gates_stop_without_a_plan(self):
        base = project([node("a", None)])
        result = evolve({"base_project": base, "criteria": criteria(), "algorithm": algorithm(), "readback_mode": "simulated"})
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertIsNone(result["generations"][0]["plan"])
        base = project([node("a"), node("b")], [edge("ab", "a", "b", {"op": "literal", "value": None})])
        result = evolve({"base_project": base, "criteria": criteria(), "generations": [{"candidates": [{"id": "same", "project": base}]}]})
        self.assertEqual(result["status"], "UNKNOWN")

    def test_readback_divergence_blocks_next_generation_and_preserves_observed_project(self):
        base, next_project, foreign = project(), project(), project()
        next_project["artifacts"][0]["parameters"]["value"]["value"] = 2
        foreign["artifacts"][0]["parameters"]["value"]["value"] = 999
        request = {"base_project": base, "criteria": criteria(), "generation_limit": 2,
                   "generations": [{"candidates": [{"id": "next", "project": next_project}], "readback": {"project": foreign}},
                                   {"candidates": [{"id": "forbidden", "project": next_project}]}]}
        result = evolve(request)
        self.assertEqual(result["status"], "READBACK_MISMATCH")
        self.assertEqual(len(result["generations"]), 1)
        self.assertEqual(result["projects"][digest(foreign)], foreign)
        self.assertEqual(result["final_project_digest"], digest(base))

    def test_supplied_readback_can_continue_but_is_never_a_runtime_attestation(self):
        base = project()
        result = evolve({"base_project": base, "criteria": criteria(), "generations": [
            {"candidates": [{"id": "same", "project": base}], "readback": {"project": base}}]})
        self.assertEqual(result["completed_generations"], 1)
        self.assertEqual(result["generations"][0]["readback"]["source"], "SUPPLIED_READBACK_NOT_RUNTIME_ATTESTATION")

    def test_display_changes_and_array_order_do_not_create_semantic_delta(self):
        base = project([node("a"), node("b")])
        moved = copy.deepcopy(base)
        moved["revision"] = 7
        moved["metadata"]["camera"] = {"distance": 500}
        moved["artifacts"].reverse()
        moved["artifacts"][1]["position"] = [100, 200, 300]
        moved["artifacts"][1]["size"] = 3
        moved["artifacts"][1]["metadata"]["view_rotation"] = [0.1, 0.2, 0.3]
        result = evolve({"base_project": base, "criteria": criteria(), "generations": [{"candidates": [{"id": "move", "project": moved}], "readback": {"project": base}}]})
        delta = result["generations"][0]["plan"]["changes"]
        self.assertFalse(delta["semantic_changed"])
        self.assertEqual(delta["changed_objects"], 0)
        self.assertTrue(result["generations"][0]["readback"]["matched"])

    def test_selection_is_explicit_deterministic_and_cannot_switch_project_identity(self):
        base, changed = project(), project()
        changed["artifacts"][0]["parameters"]["value"]["value"] = 2
        request = {"base_project": base, "criteria": criteria(), "selection": "smallest_delta",
                   "generations": [{"candidates": [{"id": "changed", "project": changed}, {"id": "same", "project": base}]}]}
        self.assertEqual(evolve(request)["generations"][0]["selected_id"], "same")
        changed["project_id"] = "other"
        request["generations"][0]["candidates"] = [{"id": "foreign", "project": changed}]
        self.assertIn("PROJECT_ID_MISMATCH", evolve(request)["generations"][0]["candidates"][0]["selection_blockers"])

    def test_smallest_delta_counts_relation_definitions_and_project_fields(self):
        base = project()
        changed = copy.deepcopy(base)
        changed["relation_types"] = [
            {**row, "description": "Measured flow"} if row["id"] == "dataflow" else row
            for row in base["relation_types"] if row["id"] != "related_to"
        ] + [{"id": "observes", "label": "Observation", "description": ""}]
        changed["frame"]["assumptions"].append("local")
        changed["metadata"]["source"] = "operator"
        changed["name"] = "Revised model"
        changed["external_ref"] = "model/v2"
        result = evolve({"base_project": base, "criteria": criteria(), "selection": "smallest_delta",
                         "generations": [{"candidates": [{"id": "a-revised", "project": changed},
                                                        {"id": "z-original", "project": base}]}]})
        frame = result["generations"][0]
        self.assertEqual(frame["selected_id"], "z-original")
        delta = next(c["delta"] for c in frame["candidates"] if c["id"] == "a-revised")
        self.assertTrue(delta["semantic_changed"])
        self.assertEqual(delta["changed_objects"], 4)
        self.assertEqual([(r["collection"], r["id"], r["state"]) for r in delta["records"]], [
            ("relation_types", "dataflow", "CHANGED"), ("relation_types", "observes", "ADDED"),
            ("relation_types", "related_to", "REMOVED"), ("project", base["project_id"], "CHANGED")])
        self.assertEqual([f["path"] for f in delta["records"][-1]["fields"]],
                         ["/external_ref", "/frame/assumptions", "/metadata/source", "/name"])

    def test_readback_distinguishes_canonical_json_even_when_python_values_compare_equal(self):
        base = project()
        base["metadata"]["flags"] = [True]
        base["artifacts"][0]["metadata"]["setting"] = 1
        observed = copy.deepcopy(base)
        observed["metadata"]["flags"] = [1]
        observed["artifacts"][0]["metadata"]["setting"] = 1.0
        result = evolve({"base_project": base, "criteria": criteria(), "generations": [
            {"candidates": [{"id": "unchanged", "project": base}], "readback": {"project": observed}}]})
        self.assertEqual(result["status"], "READBACK_MISMATCH")
        readback = result["generations"][0]["readback"]
        self.assertFalse(readback["matched"])
        delta = readback["delta"]
        self.assertNotEqual(delta["before_semantic_digest"], delta["after_semantic_digest"])
        self.assertTrue(delta["semantic_changed"])
        self.assertEqual(delta["changed_objects"], 2)
        self.assertEqual([(r["collection"], r["fields"][0]["path"]) for r in delta["records"]],
                         [("artifacts", "/metadata/setting"), ("project", "/metadata/flags")])

    def test_criteria_mutation_dynamic_callbacks_and_nonfinite_limits_are_rejected(self):
        base = project()
        request = {"base_project": base, "criteria": criteria(), "algorithm": algorithm()}
        for limit in (True, 0, 17, "2"):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                evolve({**request, "generation_limit": limit})
        for frames in (None, 3, "script", {}):
            with self.subTest(frames=frames), self.assertRaises(ValueError):
                evolve({"base_project": base, "criteria": criteria(), "generations": frames})
        with self.assertRaisesRegex(ValueError, "CRITERIA_STALE"):
            evolve({**request, "expected_criteria_digest": "0" * 64})
        with self.assertRaises(ValueError):
            evolve({**request, "callback": lambda: None})
        with self.assertRaises(ValueError):
            evolve({"base_project": base, "criteria": criteria(), "generations": [{"candidates": [{"id": "x", "project": base}], "criteria": []}]})
        cyclic = {}; cyclic["self"] = cyclic
        with self.assertRaises(ValueError):
            evolve(cyclic)


class ReadingReconciliationTests(unittest.TestCase):
    def reading(self, value, identity="object:a", **kwargs):
        from lion_studio.artifact_core import observe_value
        return observe_value(value, identity, **kwargs).to_dict()

    def test_payload_change_addition_removal_stable_identity_and_no_clock(self):
        a, changed, b = self.reading({"x": 1}), self.reading({"x": 2}), self.reading([], "object:b")
        result = reconcile_readings([a], [changed, b])
        self.assertEqual(result["counts"], {"added": 1, "changed": 1, "removed": 0, "stale": 0, "unchanged": 0})
        self.assertIn("content_digest", result["records"][0]["changed_fields"])
        self.assertEqual(reconcile_readings([a], [a])["counts"]["unchanged"], 1)
        self.assertEqual(reconcile_readings([a], [])["counts"]["removed"], 1)
        self.assertEqual(reconcile_readings([a], [])["records"][0]["evidence_state"], "ABSENT_FROM_SUPPLIED_FRAME")
        self.assertEqual(result["absence_interpretation"], "FRAME_ABSENCE_NOT_SOURCE_DELETION")
        self.assertEqual(result, reconcile_readings([a], [changed, b]))

    def test_stale_predecessor_pin_duplicate_and_tampered_readings_are_rejected(self):
        a = self.reading(1)
        stale = self.reading(2, context={"expected_previous_reading_id": "reading:" + "0" * 64})
        self.assertEqual(reconcile_readings([a], [stale])["counts"]["stale"], 1)
        with self.assertRaises(ValueError):
            reconcile_readings([a, a], [])
        changed = copy.deepcopy(a); changed["payload"] = "tampered"
        with self.assertRaises(ValueError):
            reconcile_readings([a], [changed])

    def test_reader_profile_change_is_distinct_from_unchanged_payload(self):
        from lion_studio.artifact_core import default_profile
        old = self.reading({"x": 1})
        profile = default_profile().to_dict()
        profile["version"] = "2.0"
        new = self.reading({"x": 1}, profile=profile)
        result = reconcile_readings([old], [new])
        self.assertEqual(result["counts"]["changed"], 1)
        self.assertIn("profile", result["records"][0]["changed_fields"])
        self.assertNotIn("content_digest", result["records"][0]["changed_fields"])

    def test_unsupported_and_stale_content_remain_unknown_without_invented_artifacts(self):
        unsupported = self.reading({}, kind="not-a-registered-reader")
        previous = self.reading({})
        result = reconcile_readings([previous], [unsupported])
        self.assertEqual(result["records"][0]["evidence_state"], "UNKNOWN")
        stale = self.reading({"changed": True}, context={"expected_content_digest": previous["content_digest"]})
        self.assertEqual(reconcile_readings([previous], [stale])["counts"]["stale"], 1)
        result = evolve({"base_readings": [unsupported], "project_id": "unknown:base",
                         "criteria": criteria()[:1], "generations": [{"candidates": [{"id": "x", "project": project()}]}]})
        self.assertEqual(result["status"], "BASE_UNKNOWN")
        self.assertEqual(result["projects"], {})
        self.assertEqual(result["generations"], [])
        self.assertIsNone(result["final_project_digest"])

    def test_unknown_candidate_and_readback_reading_stop_finite_evolution(self):
        unsupported = self.reading({}, kind="not-a-registered-reader")
        base = project()
        request = {"base_project": base, "criteria": criteria()[:1], "generations": [
            {"candidates": [{"id": "unreadable", "readings": [unsupported]}]}]}
        result = evolve(request)
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(result["generations"][0]["candidates"][0]["reading_projection"], "NOT_BUILT")
        self.assertEqual(result["generations"][0]["comparison"]["classification"], "UNKNOWN")
        self.assertEqual(result["generations"][0]["comparison"]["criteria_summary"][0]["supported"], 0)
        self.assertEqual(result["generations"][0]["candidates"][0]["results"][0]["classification"], "UNKNOWN")
        self.assertIsNone(result["generations"][0]["plan"])
        request["generations"] = [{"candidates": [{"id": "same", "project": base}], "readback": {"readings": [unsupported]}}]
        self.assertEqual(evolve(request)["status"], "READBACK_UNKNOWN")

    def test_reading_frames_are_artifactized_and_reconciled_before_selection(self):
        a = self.reading({"x": 1})
        b = self.reading({"x": 2})
        result = evolve({"base_readings": [a], "project_id": "readings:test", "criteria": [{"id": "valid", "kind": "valid_model", "scope": {}}],
                         "readback_mode": "simulated", "generations": [{"candidates": [{"id": "new-reading", "readings": [b]}]}]})
        self.assertEqual(result["completed_generations"], 1)
        self.assertEqual(result["generations"][0]["reading_deltas"]["new-reading"]["counts"]["changed"], 1)


if __name__ == "__main__":
    unittest.main()
