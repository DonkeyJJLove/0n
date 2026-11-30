import hashlib
import json
from copy import deepcopy
from pathlib import Path
import unittest

from lion_studio.model import simulate_workspace, validate_workspace
from lion_studio.importers import describe_file_interface
from lion_studio.seeds import DATA_PATH, new_project


class StudioSeedTests(unittest.TestCase):
    def test_templates_are_valid_independent_documents(self):
        for template in ("federation", "studio", "demo", "temporal", "blank"):
            with self.subTest(template=template):
                first, second = new_project(template), new_project(template)
                self.assertNotEqual(first["project_id"], second["project_id"])
                self.assertEqual([], validate_workspace(first))
                self.assertFalse(first["metadata"]["runtime_observed"])
                first["frame"]["assumptions"].append("local edit")
                self.assertNotIn("local edit", second["frame"]["assumptions"])
                json.dumps(first, allow_nan=False)

    def test_demo_true_false_unknown_and_changed_conditions(self):
        project = new_project("demo")
        result = simulate_workspace(project)
        self.assertEqual("CONVERGED_WITH_BLOCKS", result["status"])
        values = result["values"]
        self.assertEqual(8, values["demo:plan"]["duration"]["value"])
        self.assertEqual(8, values["demo:accepted"]["duration"]["value"])
        self.assertIsNone(values["demo:false"]["duration"]["value"])
        self.assertIsNone(values["demo:unknown"]["duration"]["value"])
        self.assertEqual({"GATE_FALSE", "GATE_UNKNOWN"}, {x["reason"] for x in result["blocked"]})
        producer = next(a for a in project["artifacts"] if a["id"] == "demo:producer")
        producer["parameters"]["completed"]["value"] = False
        producer["parameters"]["observed"]["value"] = True
        changed = simulate_workspace(project)["values"]
        self.assertIsNone(changed["demo:accepted"]["duration"]["value"])
        self.assertEqual(8, changed["demo:false"]["duration"]["value"])
        self.assertEqual(8, changed["demo:unknown"]["duration"]["value"])
        # Simulation is a separate result; the editable project retains its inputs.
        plan = next(a for a in project["artifacts"] if a["id"] == "demo:plan")
        self.assertIsNone(plan["parameters"]["duration"]["value"])

    def test_federation_preserves_source_claims_and_has_no_executable_wires(self):
        project = new_project("federation")
        data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
        repos = [a for a in project["artifacts"] if a["kind"] == "repository"]
        self.assertEqual(10, len(repos))
        self.assertTrue(all(a["parent_id"] == "federation" for a in repos))
        self.assertEqual({r["repository"] for r in data["repository_roles"]["records"]},
                         {a["metadata"]["repository"] for a in repos})
        for node in repos:
            self.assertEqual("SNAPSHOT_ONLY", node["axes"]["currentness"])
            self.assertEqual(data["repository_roles"]["source"]["attachment_sha256"], node["sources"][0]["sha256"])
            pointer = node["sources"][0]["pointer"]
            record = data["repository_roles"]["records"][int(pointer.rsplit("/", 1)[1])]
            self.assertEqual(record["repository"], node["metadata"]["repository"])
        edges = [r for r in project["relations"] if r["id"].startswith("federation-edge:")]
        self.assertEqual(18, len(edges))
        self.assertEqual("NO_EXECUTABLE_RELATIONS", simulate_workspace(project)["status"])
        target = next(a for a in project["artifacts"] if a["id"] == "native:bean-factory")
        self.assertEqual("TARGET", target["axes"]["materialization"])

    def test_studio_describes_current_local_bytes_without_runtime_claims(self):
        project = new_project("studio")
        nodes = {a["id"]: a for a in project["artifacts"]}
        self.assertEqual(1, nodes["studio"]["metadata"]["topology"]["level"]["rank"])
        self.assertEqual(2, nodes["studio:frame"]["metadata"]["topology"]["level"]["rank"])
        model = nodes["studio:model"]
        self.assertEqual(0, model["metadata"]["topology"]["level"]["rank"])
        self.assertEqual("L5", model["axes"]["detail"])
        self.assertFalse(model["metadata"]["runtime_observed"])
        import lion_studio.model as model_module
        actual = hashlib.sha256(Path(model_module.__file__).read_bytes()).hexdigest()
        self.assertEqual(actual, model["sources"][0]["sha256"])
        self.assertEqual("sha256:" + actual, model["sources"][0]["ref"])
        descriptor = nodes["studio:file:model:0"]
        interface = descriptor["metadata"]["file_interface"]
        self.assertEqual(describe_file_interface("src/lion_studio/model.py", Path(model_module.__file__).read_bytes()), interface)
        self.assertEqual("lion.file-interface/v1", interface["schema"])
        self.assertEqual("AST_PARSED_NOT_EXECUTED", interface["analysis"])
        self.assertEqual(actual, interface["sha256"])
        self.assertEqual(actual, descriptor["sources"][0]["sha256"])
        self.assertEqual(interface["bytes"], descriptor["sources"][0]["bytes"])
        validate_export = next(e for e in interface["exports"] if e["qualified_name"] == "validate_workspace")
        self.assertEqual(["data"], [p["name"] for p in validate_export["signature"]["parameters"]])
        self.assertTrue(validate_export["symbol_ref"].startswith("symbol-locator-"))
        self.assertTrue(all(i["resolution"] == "UNRESOLVED_RUNTIME" for i in interface["imports"]))
        self.assertEqual("NO_EXECUTABLE_RELATIONS", simulate_workspace(project)["status"])
        self.assertTrue(all(r["source"]["artifact_id"] == "studio:frame"
                            for r in project["relations"] if r["kind"] == "defines"))
        for descriptor_id, relative_path in [
            ("studio:file:model:1", "src/lion_studio/topology.py"),
            ("studio:file:temporal:0", "src/lion_studio/temporal.py"),
        ]:
            with self.subTest(descriptor=descriptor_id):
                descriptor = nodes[descriptor_id]
                actual_file = Path(__file__).resolve().parents[1] / relative_path
                expected = describe_file_interface(relative_path, actual_file.read_bytes())
                self.assertEqual(expected, descriptor["metadata"]["file_interface"])
                self.assertEqual(expected["sha256"], descriptor["sources"][0]["sha256"])
        dependencies = {(r["source"]["artifact_id"], r["target"]["artifact_id"])
                        for r in project["relations"] if r["kind"] == "supports"}
        self.assertIn(("studio:server", "studio:routing_broker"), dependencies)
        self.assertIn(("studio:routing_broker", "studio:temporal"), dependencies)
        self.assertIn(("studio:temporal", "studio:model"), dependencies)

    def test_temporal_fork_join_preserves_independent_levels_and_declared_sources(self):
        project = new_project("temporal")
        nodes = {a["id"]: a for a in project["artifacts"]}
        self.assertEqual(6, len(nodes))
        self.assertTrue(all(a["parent_id"] == "temporal" for key, a in nodes.items() if key != "temporal"))
        self.assertNotIn("timing", nodes["temporal"]["metadata"])
        self.assertNotIn("timing", nodes["temporal:frame"]["metadata"])
        self.assertEqual(2, nodes["temporal:frame"]["metadata"]["topology"]["level"]["rank"])
        timing_edges = [r for r in project["relations"] if "timing" in r["metadata"]]
        self.assertEqual(4, len(timing_edges))
        for relation in project["relations"]:
            for side in ("source", "target"):
                node = nodes[relation[side]["artifact_id"]]
                self.assertEqual(node["revision"], relation[side + "_revision"])
            if "timing" in relation["metadata"]:
                self.assertEqual("FS", relation["metadata"]["timing"]["kind"])
                self.assertEqual("peer", relation["metadata"]["topology"]["level_relation"])
                self.assertEqual("DECLARED_DESIGN_NOT_RUNTIME", relation["metadata"]["timing_source"])
            else:
                self.assertEqual("defines", relation["kind"])
                self.assertEqual("defines", relation["metadata"]["topology"]["level_relation"])
        document = Path(__file__).resolve().parents[1] / "docs/TEMPORAL_RELATIONS.md"
        digest = hashlib.sha256(document.read_bytes()).hexdigest()
        self.assertTrue(all(a["sources"][0]["sha256"] == digest for a in nodes.values()))
        self.assertTrue(all(not a["sources"][0]["runtime_verified_here"] for a in nodes.values()))

    def test_temporal_baseline_and_duration_scenarios_do_not_mutate_project(self):
        from lion_studio.temporal import analyze_schedule

        project = new_project("temporal")
        original = deepcopy(project)
        baseline = analyze_schedule(project)
        self.assertEqual("COMPLETE", baseline["status"])
        self.assertEqual(9, baseline["makespan"])
        tasks = {t["artifact_id"]: t for t in baseline["tasks"]}
        expected = {"research": (0, 2, 0), "prototype": (2, 7, 2),
                    "test-design": (2, 5, 2), "validation": (7, 9, 7)}
        for key, values in expected.items():
            task = tasks["temporal:" + key]
            self.assertEqual(values, (task["start"], task["finish"], task["waiting"]))
            self.assertEqual("SCHEDULED", task["status"])
        self.assertEqual(["temporal:fs:prototype:validation"], tasks["temporal:validation"]["drivers"])
        self.assertFalse(tasks["temporal:validation"]["deadline_missed"])
        for key, value, unit, makespan in [
            ("test-design", 5, "s", 9),
            ("test-design", 7, "s", 11),
            ("test-design", 7000, "ms", 11),
            ("test-design", 1, "s", 9),
            ("prototype", 3, "s", 7),
        ]:
            with self.subTest(artifact=key, duration=value, unit=unit):
                result = analyze_schedule(project, {"duration_overrides": {
                    "temporal:" + key: {"value": value, "unit": unit}}})
                self.assertEqual("COMPLETE", result["status"])
                self.assertEqual(makespan, result["makespan"])
                validation = next(t for t in result["tasks"] if t["artifact_id"] == "temporal:validation")
                self.assertEqual(makespan > 9, validation["deadline_missed"])
        self.assertEqual(original, project)

    def test_temporal_layout_and_semantic_links_do_not_change_schedule(self):
        from lion_studio.temporal import analyze_schedule

        project = new_project("temporal")
        baseline = analyze_schedule(project)
        for index, artifact in enumerate(project["artifacts"]):
            artifact["position"] = [100 * index, -20 * index, 5]
            artifact["size"] = 0.5 + index
        # No temporal edge is removed; frame definitions do not impose time.
        project["relations"] = [r for r in project["relations"] if r["kind"] != "defines"]
        project["groups"] = []
        changed = analyze_schedule(project)
        self.assertEqual(baseline["tasks"], changed["tasks"])
        self.assertEqual(baseline["makespan"], changed["makespan"])


if __name__ == "__main__":
    unittest.main()
