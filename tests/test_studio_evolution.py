"""Behavioral checks for pure, typed and explicitly uncertain generations."""
from copy import deepcopy
import hashlib
import json
import unittest
from unittest.mock import patch

from lion_studio.evolution import default_process, simulate_process, validate_process


def event(result, identity, generation=1):
    return next(item for item in result["events"] if item["stage_id"] == identity and item["generation"] == generation)


def process(stages, **fields):
    return {"schema": "lion.evolution-process/v1", "id": "test", "name": "Test", "stages": stages, **fields}


def stage(identity, **fields):
    return {"id": identity, "kind": "transform", "duration": 1, "inputs": [],
            "outputs": [{"name": "result", "type": "lion.test/v1"}], **fields}


class EvolutionSimulationTests(unittest.TestCase):
    def test_generation_overrides_bind_to_exact_simulation_generation(self):
        for key in ("01", "０１", "²", "0", "51"):
            with self.subTest(key=key):
                result = simulate_process(default_process(), 2, {"verification_passes": {
                    "type": "boolean", "value": True, "by_generation": {key: False}}})
                self.assertEqual(result["status"], "INVALID")
                self.assertEqual(result["events"], [])
                issue = next(item for item in result["diagnostics"] if item["code"] == "EVOLUTION_GENERATION_VALUES")
                self.assertEqual(issue["path"], "/assumptions/verification_passes/by_generation")

    def test_default_multigeneration_explicit_feedback_and_candidate_hashes(self):
        spec = default_process()
        result = simulate_process(spec, 3)
        self.assertEqual(validate_process(spec), [])
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(result["effect"], "SIMULATION_ONLY")
        self.assertEqual(result["metrics"]["steps"], 27)
        self.assertEqual(result["metrics"]["makespan"], 27)
        self.assertEqual([item["selected_mutation"] for item in result["generations"]], ["refine"] * 3)
        self.assertEqual(event(result, "intention", 2)["inputs"]["previous_generation"]["ref"],
                         "generation:1/stage:next_generation/output:result")
        self.assertEqual(event(result, "intention", 2)["inputs"]["previous_generation"]["value"]["decision"]["selected_mutation"], "refine")
        for artifact in result["artifacts"]:
            digest = hashlib.sha256(json.dumps(artifact["descriptor"], sort_keys=True, ensure_ascii=False,
                                              separators=(",", ":"), allow_nan=False).encode()).hexdigest()
            self.assertEqual(artifact["sha256"], digest)
            self.assertEqual(artifact["descriptor"]["evidence_status"], "SIMULATED")
        self.assertEqual(len({item["sha256"] for item in result["artifacts"]}), 27)

    def test_repeatability_and_input_immutability(self):
        spec = default_process()
        scenario = {"verification_passes": {"type": "boolean", "value": True, "by_generation": {"2": False}}}
        before_spec, before_scenario = deepcopy(spec), deepcopy(scenario)
        first = simulate_process(spec, 4, scenario)
        second = simulate_process(spec, 4, scenario)
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))
        self.assertEqual(spec, before_spec)
        self.assertEqual(scenario, before_scenario)

    def test_failed_verification_selects_repair_and_next_generation_can_recover(self):
        result = simulate_process(default_process(), 2, {"verification_passes": {
            "type": "boolean", "value": True, "by_generation": {"1": False}}})
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(event(result, "verify")["status"], "FAILED")
        self.assertEqual(event(result, "evaluate")["status"], "COMPLETED")
        self.assertEqual(result["generations"][0]["selected_mutation"], "repair")
        self.assertEqual(event(result, "intention", 2)["inputs"]["previous_generation"]["value"]["decision"]["selected_mutation"], "repair")
        self.assertEqual(event(result, "verify", 2)["status"], "COMPLETED")
        self.assertEqual(result["generations"][1]["selected_mutation"], "refine")
        self.assertEqual(result["metrics"]["actual_test_runs"], 0)

    def test_hypothesis_falsification_blocks_materialization_but_remains_observable(self):
        result = simulate_process(default_process(), 1, {"hypothesis_viable": False})
        self.assertEqual(event(result, "hypothesis")["status"], "FALSIFIED")
        self.assertEqual(event(result, "contract")["status"], "BLOCKED")
        self.assertEqual(event(result, "materialize_candidate")["status"], "BLOCKED")
        observation = event(result, "evaluate")["inputs"]["hypothesis"]
        self.assertEqual(observation["state"], "KNOWN")
        self.assertEqual(observation["value"]["status"], "FALSIFIED")
        self.assertEqual(result["generations"][0]["selected_mutation"], "repair")

    def test_missing_research_prevents_false_claim_of_hypothesis_or_test_outcome(self):
        result = simulate_process(default_process(), 1, {"research_available": False, "hypothesis_viable": False,
                                                          "verification_passes": False})
        self.assertEqual(event(result, "research")["status"], "BLOCKED")
        self.assertEqual(event(result, "hypothesis")["status"], "BLOCKED")
        self.assertEqual(event(result, "verify")["status"], "BLOCKED")
        self.assertEqual(result["generations"][0]["selected_mutation"], "investigate")

    def test_explicit_unknown_not_promoted_to_false_or_success(self):
        result = simulate_process(default_process(), 1, {"verification_passes": None})
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(event(result, "verify")["status"], "UNKNOWN")
        self.assertEqual(event(result, "verify")["gate"], "UNKNOWN")
        self.assertEqual(result["generations"][0]["selected_mutation"], "investigate")

    def test_undeclared_required_assumption_stays_unknown(self):
        spec = process([stage("a", inputs=[{"name": "external", "type": "number", "source": {"kind": "assumption", "name": "missing"}}])])
        result = simulate_process(spec, 1)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(event(result, "a")["inputs"]["external"]["state"], "UNKNOWN")
        self.assertEqual(event(result, "a")["status"], "UNKNOWN")

    def test_unknown_higher_priority_mutation_prevents_unsupported_selection(self):
        spec = process([stage("choice", kind="evaluate")], mutations=[
            {"id": "unknown", "priority": 10, "when": {"op": "literal", "value": None}},
            {"id": "fallback", "priority": 1, "when": {"op": "literal", "value": True}}])
        result = simulate_process(spec, 1)
        self.assertEqual(event(result, "choice")["decision"]["status"], "UNKNOWN")
        self.assertIsNone(result["generations"][0]["selected_mutation"])

    def test_mutation_ties_resolve_by_stable_id_and_false_candidates_reject(self):
        spec = process([stage("choice", kind="evaluate")], mutations=[
            {"id": name, "priority": 10, "when": {"op": "literal", "value": True}} for name in ("z", "a")])
        self.assertEqual(simulate_process(spec, 1)["generations"][0]["selected_mutation"], "a")
        for item in spec["mutations"]:
            item["when"]["value"] = False
        result = simulate_process(spec, 1)
        self.assertEqual(event(result, "choice")["status"], "REJECTED")
        self.assertEqual(event(result, "choice")["decision"]["reason"], "NO_ADMISSIBLE_MUTATION")

    def test_kleene_gates_and_typed_comparisons(self):
        cases = [({"op": "and", "args": [{"op": "literal", "value": None}, {"op": "literal", "value": False}]}, "FALSE"),
                 ({"op": "or", "args": [{"op": "literal", "value": None}, {"op": "literal", "value": True}]}, "TRUE"),
                 ({"op": "not", "arg": {"op": "literal", "value": None}}, "UNKNOWN"),
                 ({"op": "eq", "left": {"value": True}, "right": {"value": 1}}, "UNKNOWN"),
                 ({"op": "gte", "left": {"value": 2.5}, "right": {"value": 2}}, "TRUE")]
        for gate, expected in cases:
            with self.subTest(gate=gate):
                result = simulate_process(process([stage("a", gate=gate)]), 1)
                self.assertEqual(event(result, "a")["gate"], expected)

    def test_user_dag_parallel_time_and_explicit_typed_passthrough(self):
        a = stage("a", duration=4, outputs=[{"name": "number", "type": "integer", "source": {"kind": "literal", "value": 7}}])
        b = stage("b", duration=2)
        c = stage("c", duration=3, depends_on=["b"], inputs=[{"name": "n", "type": "number", "source": {"kind": "stage", "stage_id": "a", "output": "number"}}],
                  outputs=[{"name": "copied", "type": "number", "source": {"kind": "input", "name": "n"}}])
        result = simulate_process(process([c, b, a]), 1)
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(event(result, "c")["start"], 4)
        self.assertEqual(event(result, "c")["finish"], 7)
        self.assertEqual(event(result, "c")["outputs"]["copied"]["value"], 7)
        self.assertEqual(event(result, "c")["predecessors"], ["generation:1/stage:a", "generation:1/stage:b"])

    def test_order_dependency_does_not_imply_required_success(self):
        spec = process([stage("failed", kind="verify", gate={"op": "literal", "value": False}),
                        stage("observe", depends_on=["failed"])])
        result = simulate_process(spec, 1)
        self.assertEqual(event(result, "failed")["status"], "FAILED")
        self.assertEqual(event(result, "observe")["status"], "COMPLETED")

    def test_undeclared_primitive_output_is_unknown_not_synthetic(self):
        result = simulate_process(process([stage("a", outputs=[{"name": "cost", "type": "number"}])]), 1)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertIsNone(event(result, "a")["outputs"]["cost"]["value"])
        self.assertEqual(event(result, "a")["outputs"]["cost"]["reason"], "UNDECLARED_OUTPUT_VALUE")

    def test_contract_type_errors_and_boolean_is_not_number(self):
        spec = process([stage("a", outputs=[{"name": "x", "type": "boolean", "source": {"kind": "literal", "value": True}}]),
                        stage("b", inputs=[{"name": "x", "type": "number", "source": {"kind": "stage", "stage_id": "a", "output": "x"}}])])
        self.assertIn("EVOLUTION_CONTRACT_TYPE", [item["code"] for item in validate_process(spec)])
        result = simulate_process(default_process(), 1, {"verification_passes": 1})
        self.assertEqual(result["status"], "INVALID")

    def test_stage_cycle_rejected_and_feedback_is_only_cross_generation_loop(self):
        spec = process([stage("a", depends_on=["b"]), stage("b", depends_on=["a"])])
        result = simulate_process(spec)
        self.assertEqual(result["status"], "INVALID")
        self.assertEqual(result["events"], [])
        self.assertIn("EVOLUTION_CYCLE", [item["code"] for item in result["diagnostics"]])
        self.assertEqual(validate_process(default_process()), [])

    def test_gate_status_references_also_form_causal_dag(self):
        spec = process([stage("a", gate={"op": "status", "stage_id": "b", "equals": "COMPLETED"}), stage("b")])
        result = simulate_process(spec, 1)
        self.assertEqual([item["stage_id"] for item in result["events"]], ["b", "a"])
        spec["stages"][1]["depends_on"] = ["a"]
        self.assertEqual(simulate_process(spec, 1)["status"], "INVALID")

    def test_generation_and_step_limits_are_enforced_before_execution(self):
        for count in (True, 0, 51, 1.5, "3"):
            with self.subTest(count=count):
                result = simulate_process(default_process(), count)
                self.assertEqual(result["status"], "INVALID")
                self.assertFalse(result["events"])
        spec = process([stage(f"stage:{i}") for i in range(41)])
        result = simulate_process(spec, 50)
        self.assertIn("EVOLUTION_STEP_LIMIT", [item["code"] for item in result["diagnostics"]])
        self.assertEqual(simulate_process(process([stage("a")]), 50)["metrics"]["steps"], 50)

    def test_unknown_time_remains_unknown_across_generation_barrier(self):
        result = simulate_process(process([stage("a", duration=None)]), 2)
        self.assertEqual(event(result, "a")["status"], "COMPLETED")
        self.assertEqual(event(result, "a")["timing_status"], "UNKNOWN")
        self.assertIsNone(event(result, "a", 2)["start"])
        self.assertEqual(result["status"], "PARTIAL")

    def test_time_bounds_prevent_nonfinite_result(self):
        for duration in (True, -1, float("inf"), 1e101):
            with self.subTest(duration=duration):
                self.assertEqual(simulate_process(process([stage("a", duration=duration)]), 1)["status"], "INVALID")
        result = simulate_process(process([stage("a", duration=1e100)]), 50)
        self.assertEqual(result["status"], "COMPLETE")
        json.dumps(result, allow_nan=False)

    def test_malformed_documents_return_diagnostics_without_throwing(self):
        examples = [None, [], {}, process([stage("a", gate={"op": []})]),
                    process([stage("a", gate={"op": "eq", "left": {"assumption": {}}, "right": {"value": 1}})]),
                    process([stage("a", gate={"op": "gt", "left": {"input": []}, "right": {"value": 1}})]),
                    process([stage("a", inputs=[{"name": "x", "type": "number", "source": {"kind": "stage", "stage_id": {}, "output": "x"}}])]),
                    process([stage("a", outputs=[{"name": "x", "type": "number", "source": None}])]),
                    process([stage("a", depends_on=["missing"])])]
        for spec in examples:
            with self.subTest(spec=spec):
                result = simulate_process(spec)
                self.assertEqual(result["status"], "INVALID")
                self.assertTrue(result["diagnostics"])
        cyclic = default_process()
        cyclic["metadata"] = cyclic
        self.assertEqual(simulate_process(cyclic)["status"], "INVALID")

    def test_source_mappings_preserve_git_catalog_refs_as_reviewable_draft(self):
        catalog = {"catalog_id": "catalog:ai_platform", "nodes": [
            {"id": "file:contract", "name": "models", "repository_id": "ai_platform", "source": {"path": "schemas/contract.json", "commit": "abc"}},
            {"id": "file:factory", "name": "factory", "repository_id": "ai_platform", "source": {"path": "factory/bean.py", "blob": "def"}}]}
        before = deepcopy(catalog)
        spec = default_process(catalog)
        mapped = {item["id"]: item["architecture_refs"] for item in spec["stages"]}
        self.assertIn("file:contract", mapped["contract"])
        self.assertIn("file:factory", mapped["materialize_candidate"])
        self.assertEqual(spec["qualification"], "SOURCE_MAPPED_DESIGN_DRAFT")
        self.assertEqual(spec["architecture_catalog_id"], catalog["catalog_id"])
        self.assertEqual(catalog, before)

    def test_no_code_file_network_or_ai_execution(self):
        spec = default_process()
        spec["command"] = "raise RuntimeError('must remain data')"
        spec["assumptions"]["intention"]["value"] = "__import__('os').system('never')"
        with patch("builtins.open", side_effect=AssertionError("file I/O")), \
             patch("subprocess.run", side_effect=AssertionError("subprocess")), \
             patch("socket.socket", side_effect=AssertionError("network")), \
             patch("builtins.eval", side_effect=AssertionError("eval")):
            result = simulate_process(spec, 2)
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(result["metrics"]["actual_executions"], 0)
        self.assertEqual(result["metrics"]["materialized_files"], 0)

    def test_large_display_values_keep_hash_and_internal_semantics(self):
        value = "a" * 4096
        first = stage("a", inputs=[{"name": "data", "type": "string", "source": {"kind": "assumption", "name": "text"}}],
                      outputs=[{"name": "result", "type": "string", "source": {"kind": "input", "name": "data"}}])
        second = stage("b", inputs=[{"name": "data", "type": "string", "source": {"kind": "stage", "stage_id": "a", "output": "result"}}],
                       gate={"op": "eq", "left": {"input": "data"}, "right": {"assumption": "text"}})
        result = simulate_process(process([first, second], assumptions={"text": {"type": "string", "value": value}}), 1)
        self.assertEqual(result["status"], "COMPLETE")
        shown = event(result, "b")["inputs"]["data"]
        self.assertEqual(shown["state"], "KNOWN")
        self.assertTrue(shown["value_omitted"])
        self.assertIsNone(shown["value"])
        self.assertEqual(shown["value_bytes"], 4098)
        self.assertEqual(shown["value_sha256"], hashlib.sha256(json.dumps(value).encode()).hexdigest())
        self.assertEqual(event(result, "b")["gate"], "TRUE")

    def test_input_and_value_byte_limits_reject_expansion_before_execution(self):
        spec = default_process()
        spec["metadata"] = "z" * (256 * 1024)
        self.assertEqual(simulate_process(spec, 1)["diagnostics"][0]["code"], "EVOLUTION_INPUT_LIMIT")
        spec = default_process()
        spec["assumptions"]["intention"]["value"] = "z" * 8192
        self.assertIn("EVOLUTION_VALUE_LIMIT", [item["code"] for item in simulate_process(spec, 1)["diagnostics"]])
        result = simulate_process(default_process(), 1, {"intention": "z" * (256 * 1024)})
        self.assertEqual(result["status"], "INVALID")
        spec = default_process()
        spec["assumptions"]["intention"]["value"] = "\ud800"
        self.assertEqual(simulate_process(spec, 1)["diagnostics"][0]["code"], "EVOLUTION_JSON_ENCODING")

    def test_trace_limit_returns_bounded_partial_result_without_silent_truncation(self):
        large_refs = [f"node:{i}:" + "x" * 100 for i in range(1000)]
        spec = process([stage("a", architecture_refs=large_refs)])
        result = simulate_process(spec, 50)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertTrue(result["metrics"]["trace_truncated"])
        self.assertEqual(result["metrics"]["requested_generations"], 50)
        self.assertGreater(result["metrics"]["steps"], 0)
        self.assertLess(result["metrics"]["steps"], 50)
        encoded = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        self.assertLessEqual(len(encoded), 8 * 1024 * 1024)
        self.assertIn("EVOLUTION_TRACE_LIMIT", [item["code"] for item in result["diagnostics"]])
        self.assertIsNone(result["generations"][-1]["finish"])


if __name__ == "__main__":
    unittest.main()
