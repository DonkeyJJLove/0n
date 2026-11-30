import copy
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from lion_studio.knowledge import (KnowledgeStore, normalize_description,
                                  normalize_algorithm, simulate_algorithm)
from lion_studio.store import ConflictError, IntegrityError


def description(**changes):
    value = {"target_ref": {"project_id": "p", "artifact_id": "a", "project_revision": 1},
             "title": "Sterowanie temperaturą", "summary": "Reguła modelowa dla żółwia", "tags": ["laboratorium"]}
    value.update(changes)
    return value


def project(a=2, b=0, kind="number"):
    return {"project_id": "p", "revision": 1, "name": "Test", "artifacts": [
        {"id": "a", "parameters": {"x": {"type": kind, "value": a, "unit": "s"}}},
        {"id": "b", "parameters": {"x": {"type": kind, "value": b, "unit": "s"}}}], "relations": []}


def algorithm(**changes):
    value = {"name": "Podwojenie", "rules": [
        {"source": {"artifact_id": "a", "parameter": "x"},
         "target": {"artifact_id": "b", "parameter": "x"}, "transform": "scale", "factor": 2}]}
    value.update(changes)
    return value


class KnowledgeStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = KnowledgeStore(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_reopen_preserves_typed_nine_axes_and_history(self):
        d = description(semantic_axes={"T": {"epoch": 3}, "S": ["local", "design"], "R": "owner"},
                        inputs=[{"name": "temperature", "type": "number"}],
                        evidence_refs=[{"uri": "git:repo@commit/path.py#L9", "scope": "declared"}])
        saved = self.store.save(d)
        self.assertEqual(saved["revision"], 1)
        self.assertEqual(len(saved["semantic_axes"]), 9)
        self.assertIsNone(saved["semantic_axes"]["D"])
        revised = copy.deepcopy(saved)
        revised["summary"] = "Inna hipoteza"
        revised = self.store.save(revised, 1)
        reopened = KnowledgeStore(self.temp.name)
        self.assertEqual(reopened.get(saved["id"]), revised)
        self.assertEqual(reopened.get(saved["id"], 1), saved)
        self.assertEqual(reopened.history(saved["id"]), [saved, revised])
        self.assertEqual(revised["created_at"], saved["created_at"])
        self.assertNotIn("id", d)

    def test_stale_and_concurrent_writers_do_not_overwrite(self):
        saved = self.store.save(description())
        def write(n):
            d = copy.deepcopy(saved)
            d["title"] = str(n)
            try:
                self.store.save(d, 1)
                return "saved"
            except ConflictError:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(write, [1, 2])), ["saved", "conflict"])
        self.assertEqual(len(self.store.history(saved["id"])), 2)
        with self.assertRaises(ConflictError):
            self.store.save(saved, 0)

    def test_search_pagination_and_target_filters(self):
        first = self.store.save(description())
        self.store.save(description(title="Inny obiekt", target_ref={"project_id": "q", "artifact_id": "a", "project_revision": 3}))
        self.store.save(description(title="Kontrakt relacji", target_ref={"project_id": "p", "relation_id": "e", "project_revision": 1,
                                                                    "catalog_id": "c", "catalog_revision": 2, "node_id": "source-e"}))
        hits = self.store.list(query="temperaturą", target_ref={"project_id": "p", "artifact_id": "a"})
        self.assertEqual([item["id"] for item in hits["items"]], [first["id"]])
        self.assertEqual(self.store.list(target_ref={"catalog_id": "c", "node_id": "source-e"})["total"], 1)
        self.assertEqual(self.store.list(limit=1, offset=1)["total"], 3)
        self.assertEqual(len(self.store.list(limit=1, offset=1)["items"]), 1)
        self.assertEqual(self.store.list(query='" OR * --')["total"], 0)
        self.assertEqual(self.store.list(query="!!!")["total"], 0)
        self.store.save(description(title="Ta sama nazwa relacji", target_ref={"project_id": "p", "relation_id": "a", "project_revision": 1}))
        self.assertEqual(self.store.list(target_ref={"project_id": "p", "artifact_id": "a"})["total"], 1)
        self.assertEqual(self.store.list(target_ref={"project_id": "p", "relation_id": "a"})["total"], 1)
        self.store.fts = False
        self.assertEqual(self.store.list(query="STEROWANIE")["total"], 1)

    def test_fulltext_index_can_be_recreated_from_preserved_records(self):
        saved = self.store.save(description())
        if not self.store.fts:
            self.skipTest("FTS5 nie jest dostępne w tym interpreterze")
        with self.store.connect() as db:
            db.execute("DROP TABLE knowledge_search")
        reopened = KnowledgeStore(self.temp.name)
        matches = reopened.list(query="temperaturą")
        self.assertEqual([item["id"] for item in matches["items"]], [saved["id"]])

    def test_algorithm_records_have_independent_history(self):
        saved = self.store.save_algorithm(algorithm())
        updated = copy.deepcopy(saved)
        updated["rules"][0]["factor"] = 3
        updated = self.store.save_algorithm(updated, 1)
        self.assertEqual(self.store.get_algorithm(saved["id"]), updated)
        self.assertEqual(self.store.algorithm_history(saved["id"]), [saved, updated])
        self.assertEqual(self.store.list_algorithms(query="Podwojenie")["total"], 1)
        self.assertEqual(self.store.list()["total"], 0)

    def test_corrupt_snapshot_is_not_served_as_valid(self):
        saved = self.store.save(description())
        with self.store.connect() as db:
            db.execute("UPDATE knowledge_records SET document=?", (json.dumps({"title": "tampered"}),))
        with self.assertRaises(IntegrityError):
            self.store.get(saved["id"])
        with self.assertRaises(IntegrityError):
            self.store.list()

    def test_description_validation_rejects_shape_and_resource_abuse(self):
        invalid = [description(title=""), description(tags="x"), description(summary=None),
                   description(epistemic_status="PROVEN"), description(semantic_axes={"authority": True}),
                   description(target_ref={"project_id": "p", "artifact_id": "a", "project_revision": True}),
                   description(target_ref={"project_id": "p", "artifact_id": "a", "relation_id": "e", "project_revision": 1}),
                   description(target_ref={"project_id": "p", "artifact_id": "a", "project_revision": 1, "catalog_id": "c"}),
                   description(hypotheses=[5]), description(metadata={"big": "x" * 1024 * 1024})]
        for d in invalid:
            with self.subTest(document=str(d)[:80]), self.assertRaises(ValueError):
                self.store.save(d)
        self.assertEqual(self.store.list()["total"], 0)
        with self.assertRaises(ValueError):
            self.store.list(limit=True)
        with self.assertRaises(ValueError):
            self.store.save(description(), True)
        cyclic = {}; cyclic["self"] = cyclic
        with self.assertRaises(ValueError):
            normalize_description(description(metadata=cyclic))


class AlgorithmTests(unittest.TestCase):
    def test_repeated_run_is_deterministic_and_does_not_mutate_inputs(self):
        p, a = project(), algorithm()
        before_p, before_a = copy.deepcopy(p), copy.deepcopy(a)
        one = simulate_algorithm(a, p)
        two = simulate_algorithm(a, p)
        self.assertEqual(one, two)
        self.assertEqual(p, before_p)
        self.assertEqual(a, before_a)
        self.assertEqual(one["status"], "COMPLETE")
        self.assertEqual(one["candidate"]["artifacts"][1]["parameters"]["x"]["value"], 4)
        self.assertEqual(one["candidate"]["revision"], 1)
        self.assertEqual(one["qualification"], "SIMULATION_ONLY")
        self.assertEqual(one["runtime_effect"], "NONE")
        self.assertNotEqual(one["input_digest"], one["output_digest"])

    def test_clamp_offset_threshold_and_conditions(self):
        a = algorithm()
        rule = a["rules"][0]
        rule.pop("factor")
        rule.update(transform="clamp", min=0, max=1)
        self.assertEqual(simulate_algorithm(a, project())["trace"][0]["output"], 1)
        rule.pop("min"); rule.pop("max")
        rule.update(transform="offset", offset=-3)
        self.assertEqual(simulate_algorithm(a, project())["trace"][0]["output"], -1)
        rule.pop("offset")
        rule.update(transform="threshold", threshold=2, above=9, below=-9)
        self.assertEqual(simulate_algorithm(a, project())["trace"][0]["output"], 9)
        rule["condition"] = {"op": "gt", "value": 10}
        result = simulate_algorithm(a, project())
        self.assertEqual(result["trace"][0]["status"], "SKIPPED")
        self.assertEqual(result["changed_parameters"], 0)

    def test_unknown_propagates_and_known_condition_can_skip_it(self):
        a = algorithm()
        result = simulate_algorithm(a, project(a=None))
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertIsNone(result["candidate"]["artifacts"][1]["parameters"]["x"]["value"])
        a["rules"][0]["condition"] = {"op": "known"}
        result = simulate_algorithm(a, project(a=None))
        self.assertEqual(result["trace"][0]["status"], "SKIPPED")
        self.assertEqual(result["candidate"]["artifacts"][1]["parameters"]["x"]["value"], 0)
        a["rules"][0]["condition"] = {"op": "gt", "value": 0}
        result = simulate_algorithm(a, project(a=None))
        self.assertEqual(result["status"], "UNKNOWN")

    def test_missing_source_is_unknown_but_missing_target_is_blocked(self):
        a = algorithm()
        a["rules"][0]["source"]["parameter"] = "absent"
        self.assertEqual(simulate_algorithm(a, project())["status"], "UNKNOWN")
        a["rules"][0]["target"]["artifact_id"] = "absent"
        self.assertEqual(simulate_algorithm(a, project())["status"], "BLOCKED")

    def test_synchronous_updates_do_not_read_other_writes_in_same_iteration(self):
        a = algorithm(iterations=2)
        a["rules"].append({"id": "back", "source": {"artifact_id": "b", "parameter": "x"},
                           "target": {"artifact_id": "a", "parameter": "x"}, "transform": "offset", "offset": 1})
        result = simulate_algorithm(a, project())
        values = {node["id"]: node["parameters"]["x"]["value"] for node in result["candidate"]["artifacts"]}
        self.assertEqual(values, {"a": 5, "b": 2})
        self.assertEqual(len(result["trace"]), 4)

    def test_competing_writes_are_reported_and_not_applied(self):
        a = algorithm()
        second = copy.deepcopy(a["rules"][0])
        second.update(id="other", factor=3)
        a["rules"].append(second)
        result = simulate_algorithm(a, project())
        self.assertEqual(result["status"], "CONFLICT")
        self.assertEqual(result["candidate"]["artifacts"][1]["parameters"]["x"]["value"], 0)
        self.assertTrue(all(row["status"] == "CONFLICT" for row in result["trace"]))
        a["rules"][1]["factor"] = 2
        self.assertEqual(simulate_algorithm(a, project())["status"], "COMPLETE")

    def test_binding_type_and_numeric_overflow_block_changes(self):
        a = algorithm()
        a["rules"][0]["factor"] = 0.5
        self.assertEqual(simulate_algorithm(a, project(kind="integer"))["status"], "BLOCKED")
        a["rules"][0]["factor"] = 1e308
        self.assertEqual(simulate_algorithm(a, project(a=1e308))["status"], "BLOCKED")
        p = project()
        p["artifacts"][0]["parameters"]["x"]["value"] = True
        self.assertEqual(simulate_algorithm(algorithm(), p)["status"], "BLOCKED")

    def test_stale_project_pin_blocks_before_rules(self):
        a = algorithm(target_ref={"project_id": "p", "artifact_id": "a", "project_revision": 2})
        result = simulate_algorithm(a, project())
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["trace"][0]["reason"], "STALE_PROJECT_PIN")
        self.assertEqual(result["input_digest"], result["output_digest"])

    def test_units_require_declared_matching_conversion(self):
        p, a = project(), algorithm()
        p["artifacts"][1]["parameters"]["x"]["unit"] = "ms"
        result = simulate_algorithm(a, p)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["trace"][0]["reason"], "UNIT_CONVERSION_REQUIRED")
        a["rules"][0].update(factor=1000, unit_conversion={"from": "s", "to": "ms"})
        result = simulate_algorithm(a, p)
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(result["trace"][0]["output"], 2000)
        a["rules"][0]["unit_conversion"]["from"] = "minutes"
        self.assertEqual(simulate_algorithm(a, p)["status"], "BLOCKED")
        a["rules"][0].pop("unit_conversion")
        for node in p["artifacts"]:
            node["parameters"]["x"].pop("unit")
        self.assertEqual(simulate_algorithm(a, p)["status"], "COMPLETE")

    def test_rule_language_limits_and_no_eval_or_shell(self):
        for changes in [{"iterations": 51}, {"iterations": True}, {"rules": []}, {"rules": [{}] * 101}]:
            with self.subTest(changes=str(changes)[:80]), self.assertRaises(ValueError):
                normalize_algorithm(algorithm(**changes))
        for transform in ["eval", "shell", "python", "identity"]:
            a = algorithm(); a["rules"][0]["transform"] = transform
            with self.assertRaises(ValueError):
                simulate_algorithm(a, project())
        for changes in [{"factor": True}, {"factor": float("nan")}, {"condition": {"op": "eval", "value": "1"}}, {"source": {"artifact_id": "a", "parameter": "x", "code": "print(1)"}}]:
            a = algorithm(); a["rules"][0].update(changes)
            with self.assertRaises(ValueError):
                normalize_algorithm(a)
        with self.assertRaises(ValueError):
            simulate_algorithm(algorithm(), project(), iterations=0)
        with self.assertRaises(ValueError):
            simulate_algorithm(algorithm(), project(), iterations=True)


if __name__ == "__main__":
    unittest.main()
