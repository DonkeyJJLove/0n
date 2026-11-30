import copy
import json
import unittest

from lion_studio.model import normalize_workspace, validate_workspace
from lion_studio.store import digest
from lion_studio.variants import compare_variants, SUPPORTED, FALSIFIED, UNKNOWN


def base_project():
    return normalize_workspace({"project_id": "experiment:base", "name": "Model bazowy", "revision": 1,
        "artifacts": [{"id": "component", "name": "Komponent", "kind": "component",
                       "parameters": {"load": {"type": "number", "value": 4, "unit": "s"}},
                       "tiles": [{"id": "public-input", "face": "input", "role": "accept_work", "ports": [
                           {"id": "load-port", "direction": "in", "type": "number", "parameter": "load", "unit": "s",
                            "capacity": 1, "schema_ref": "contract:load/v1", "metadata": {"core_api": {
                                "provider_ref": "algorithm.simulate", "contract_ref": "lion.algorithm-simulation/v1"}}}]}]}],
        "relations": [], "metadata": {"camera": {"azimuth": 0}}})


def criteria():
    return [{"id": "model-valid", "title": "Poprawna struktura", "kind": "valid_model", "scope": {},
             "assumptions": ["Walidacja modelu nie dowodzi działania runtime"], "evidence_refs": []},
            {"id": "contract-stable", "title": "Stabilny publiczny interfejs", "kind": "public_contract_preserved",
             "scope": {"artifact_ids": ["component"]}, "assumptions": [], "evidence_refs": []}]


def candidate(project, vid="v"):
    return {"id": vid, "title": vid, "project": copy.deepcopy(project)}


class VariantComparisonTests(unittest.TestCase):
    def test_position_camera_label_and_current_value_do_not_change_public_contract(self):
        base = base_project()
        self.assertFalse([x for x in validate_workspace(base) if x["severity"] == "error"])
        moved = copy.deepcopy(base)
        moved["metadata"]["camera"] = {"azimuth": 2.5, "distance": 77}
        node = moved["artifacts"][0]
        node.update(position=[100, -500, 22], size=4, name="Nowa etykieta")
        node["tiles"][0]["label"] = "Nowy opis widoku"
        node["parameters"]["load"]["value"] = 99
        result = compare_variants(base, [candidate(moved)], criteria())
        self.assertEqual(result["classification"], SUPPORTED)
        test = result["variants"][0]["results"][1]
        self.assertEqual(test["classification"], SUPPORTED)
        self.assertEqual(test["scope_digest"], test["baseline_scope_digest"])
        self.assertNotEqual(result["baseline"]["project_digest"], result["variants"][0]["project_digest"])
        self.assertEqual(test["changed_contract_count"], 0)

    def test_port_change_falsifies_and_retains_exact_counterexample(self):
        base, bad = base_project(), base_project()
        bad["artifacts"][0]["tiles"][0]["ports"][0]["direction"] = "out"
        submitted = candidate(bad, "counterexample")
        result = compare_variants(base, [submitted], criteria())
        test = result["variants"][0]["results"][1]
        self.assertEqual(test["classification"], FALSIFIED)
        self.assertEqual(test["changed_contracts"][0]["artifact_id"], "component")
        self.assertEqual(test["changed_contract_count"], 1)
        self.assertEqual(result["variants"][0]["project"], bad)
        self.assertEqual(result["counterexamples"][0]["project_digest"], digest(bad))
        self.assertEqual(result["formalization_status"], "CANDIDATE")
        self.assertTrue(result["experiment_only"])
        self.assertEqual(result["authority_effect"], "NONE")

    def test_all_contract_dimensions_are_compared(self):
        cases = [("direction", "out"), ("type", "integer"), ("unit", "ms"),
                 ("capacity", 9), ("schema_ref", "different:v2"), ("parameter", "other")]
        for key, value in cases:
            bad = base_project()
            bad["artifacts"][0]["tiles"][0]["ports"][0][key] = value
            with self.subTest(key=key):
                self.assertEqual(compare_variants(base_project(), [candidate(bad)], criteria()[1:])["classification"], FALSIFIED)
        for key, value in [("face", "output"), ("role", "other")]:
            bad = base_project(); bad["artifacts"][0]["tiles"][0][key] = value
            with self.subTest(key=key):
                self.assertEqual(compare_variants(base_project(), [candidate(bad)], criteria()[1:])["classification"], FALSIFIED)
        bad = base_project()
        bad["artifacts"][0]["tiles"][0]["ports"][0]["metadata"]["core_api"]["provider_ref"] = "model.mock"
        self.assertEqual(compare_variants(base_project(), [candidate(bad)], criteria()[1:])["classification"], FALSIFIED)

    def test_unknown_gate_remains_unknown_and_false_gate_is_counterexample(self):
        base, unknown, false = base_project(), base_project(), base_project()
        unknown["artifacts"][0]["parameters"]["load"]["value"] = None
        false["artifacts"][0]["parameters"]["load"]["value"] = -1
        gate = {"op": "gte", "left": {"artifact_id": "component", "parameter": "load"},
                "right": {"value": 0, "type": "number", "unit": "s"}}
        c = [{"id": "load-nonnegative", "kind": "parameter_gate", "scope": {"artifact_ids": ["component"]}, "gate": gate}]
        result = compare_variants(base, [candidate(unknown, "unknown"), candidate(false, "false")], c)
        self.assertEqual([v["classification"] for v in result["variants"]], [UNKNOWN, FALSIFIED])
        self.assertEqual(result["variants"][0]["results"][0]["gate_result"]["state"], "UNKNOWN")
        self.assertEqual(result["baseline"]["results"][0]["gate_result"]["state"], "TRUE")
        self.assertEqual(len(result["counterexamples"]), 1)
        self.assertEqual(result["criteria_summary"][0]["independent_evidence_count"], None)

    def test_exact_criteria_digest_is_pinned_and_reused_for_every_variant(self):
        base, c = base_project(), criteria()
        pin = digest(c)
        result = compare_variants(base, [candidate(base, "a"), candidate(base, "b")], c, pin)
        self.assertEqual(result["criteria_digest"], pin)
        self.assertTrue(all(test["criteria_digest"] == pin for v in result["variants"] for test in v["results"]))
        changed = copy.deepcopy(c); changed[0]["assumptions"].append("Zmieniono kryteria")
        with self.assertRaisesRegex(ValueError, "VARIANT_CRITERIA_STALE"):
            compare_variants(base, [candidate(base)], changed, pin)

    def test_baseline_candidates_and_criteria_are_unchanged(self):
        base, variants, c = base_project(), [candidate(base_project())], criteria()
        before = copy.deepcopy((base, variants, c))
        one = compare_variants(base, variants, c)
        two = compare_variants(base, variants, c)
        self.assertEqual(one, two)
        self.assertEqual((base, variants, c), before)
        one["variants"][0]["project"]["name"] = "Changed returned copy"
        one["criteria"][0]["title"] = "Changed returned copy"
        self.assertEqual((base, variants, c), before)

    def test_invalid_model_uses_actual_validator(self):
        bad = base_project()
        bad["artifacts"][0]["tiles"][0]["ports"][0]["direction"] = "nonexistent"
        result = compare_variants(base_project(), [candidate(bad)], criteria()[:1])
        self.assertEqual(result["classification"], FALSIFIED)
        issues = result["variants"][0]["results"][0]["issues"]
        self.assertTrue(any(issue["code"] == "PORT_DIRECTION" for issue in issues))

    def test_missing_and_ambiguous_public_artifacts_do_not_claim_support(self):
        base, deleted = base_project(), base_project()
        deleted["artifacts"] = []
        result = compare_variants(base, [candidate(deleted)], criteria()[1:])
        self.assertEqual(result["classification"], FALSIFIED)
        self.assertEqual(result["variants"][0]["results"][0]["changed_contracts"][0]["change"], "REMOVED")
        result = compare_variants(deleted, [candidate(base)], criteria()[1:])
        self.assertEqual(result["classification"], UNKNOWN)
        duplicated = base_project(); duplicated["artifacts"].append(copy.deepcopy(duplicated["artifacts"][0]))
        result = compare_variants(base, [candidate(duplicated)], criteria()[1:])
        self.assertEqual(result["classification"], FALSIFIED)

    def test_sample_repetition_is_not_independent_evidence_or_norm_promotion(self):
        base = base_project()
        result = compare_variants(base, [candidate(base, "same-a"), candidate(base, "same-b")], criteria())
        self.assertEqual(result["criteria_summary"][0]["supported"], 2)
        self.assertIsNone(result["criteria_summary"][0]["independent_evidence_count"])
        self.assertTrue(all(item["formalization_status"] == "CANDIDATE" for item in result["criteria_summary"]))
        self.assertIn("not independent evidence", result["evidence_counting"])

    def test_rule_injection_scope_escape_and_malformed_criteria_are_rejected(self):
        base = base_project()
        bad = candidate(base); bad["criteria"] = []
        with self.assertRaises(ValueError):
            compare_variants(base, [bad], criteria())
        invalid = [[], [{"id": "x", "kind": "eval", "scope": {}}],
                   [{"id": "x", "kind": "public_contract_preserved", "scope": {}}],
                   [{"id": "x", "kind": "valid_model", "scope": {"artifact_ids": ["component"]}}],
                   [{"id": "x", "kind": "parameter_gate", "scope": {"artifact_ids": ["other"]}, "gate": {"op": "eq", "left": {"artifact_id": "component", "parameter": "load"}, "right": {"value": 4, "type": "number", "unit": "s"}}}],
                   [{"id": "x", "kind": "parameter_gate", "gate": {"op": "python"}}]]
        for c in invalid:
            with self.subTest(criteria=c), self.assertRaises(ValueError):
                compare_variants(base, [candidate(base)], c)

    def test_finite_json_and_input_limits(self):
        base = base_project()
        for variants, c in [([], criteria()), ([candidate(base, str(i)) for i in range(17)], criteria()),
                            ([candidate(base)], [{"id": str(i), "kind": "valid_model"} for i in range(101)])]:
            with self.assertRaises(ValueError):
                compare_variants(base, variants, c)
        bad = base_project(); bad["artifacts"][0]["position"][0] = float("nan")
        with self.assertRaises(ValueError):
            compare_variants(base, [candidate(bad)], criteria())
        bad = base_project(); bad["metadata"]["large"] = "x" * (8 * 1024 * 1024)
        with self.assertRaises(ValueError):
            compare_variants(base, [candidate(bad)], criteria())
        cyclic = {}; cyclic["self"] = cyclic
        with self.assertRaises(ValueError):
            compare_variants(cyclic, [candidate(base)], criteria())


if __name__ == "__main__":
    unittest.main()
