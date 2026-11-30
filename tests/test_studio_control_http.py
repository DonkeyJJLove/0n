"""Cross-component ingress tests for the new control deck and separate broker."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
import io
import zipfile
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from lion_studio.lpcl import default_program
from lion_studio.routing_broker import create_broker_server, RemoteRoutingBroker
from lion_studio.seeds import new_project
from lion_studio.server import StudioHTTPServer


class ControlHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.server = StudioHTTPServer(("127.0.0.1", 0), Path(self.temp.name) / "studio")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
        self.temp.cleanup()

    def request(self, path, body=None):
        request = Request(self.url + path, data=json.dumps(body).encode("utf-8") if body is not None else None,
                          headers={"Content-Type": "application/json", "X-Lion-Token": self.server.token})
        try:
            response = urlopen(request, timeout=20)
        except HTTPError as exc:
            response = exc
        with response:
            return response.status, json.loads(response.read())

    def test_lpcl_exact_source_persists_with_real_compilation_and_conflict(self):
        source = default_program().replace("\n", "\r\n")
        code, compiled = self.request("/api/lpcl/compile", {"source": source})
        self.assertEqual(code, 200, compiled)
        self.assertEqual(compiled["status"], "CANONICAL_COMPILED")
        self.assertEqual(compiled["runtime_effect"], "NONE")
        code, saved = self.request("/api/lpcl/programs", {"document": {"name": "Program żółć", "source": source}, "expected_revision": 0})
        self.assertEqual(code, 200, saved)
        self.assertEqual(saved["source"], source)
        self.assertEqual(saved["source_digest"], compiled["source_digest"])
        self.assertEqual(self.request("/api/lpcl/program?id=" + saved["id"])[1], saved)
        self.assertEqual(self.request("/api/lpcl/programs", {"document": saved, "expected_revision": 0})[0], 409)
        self.assertEqual(self.request("/api/lpcl/compile", {"source": "RUN not valid"})[0], 400)

    def test_plan_simulation_material_effect_retry_and_preimage_refusal(self):
        code, binding = self.request("/api/broker/bindings", {"name": "HTTP scoped writer"})
        self.assertEqual(code, 200, binding)
        request = {"binding_id": binding["id"], "expected_generation": 0, "intent": "Utwórz kandydata",
                   "changes": [{"path": "src/candidate.py", "before_sha256": None, "after_text": "value = 'żółć'\n"}],
                   "semantic9d": {"F": "candidate", "D": "proposal"}}
        code, plan = self.request("/api/broker/plans", request)
        self.assertEqual(code, 200, plan)
        pin = {"plan_id": plan["plan_id"], "plan_digest": plan["plan_digest"]}
        self.assertEqual(self.request("/api/broker/simulate", pin)[0], 200)
        target = Path(binding["root"]) / "src/candidate.py"
        self.assertFalse(target.exists())
        self.assertEqual(self.request("/api/broker/execute", {"plan_id": plan["plan_id"], "expected_generation": 0})[0], 400)
        code, executed = self.request("/api/broker/execute", {**pin, "expected_generation": 0})
        self.assertEqual(code, 200, executed)
        self.assertEqual(executed["status"], "COMPLETED")
        self.assertEqual(executed["readback"]["state"], "VERIFIED")
        self.assertEqual(target.read_text(encoding="utf-8"), "value = 'żółć'\n")
        code, duplicate = self.request("/api/broker/execute", {**pin, "expected_generation": 0})
        self.assertEqual(code, 200, duplicate)
        self.assertEqual(duplicate["run_id"], executed["run_id"])
        self.assertEqual(duplicate["receipt_digest"], executed["receipt_digest"])
        read = self.request("/api/broker/read?binding_id=" + binding["id"] + "&path=src/candidate.py")[1]
        self.assertEqual(read["sha256"], plan["changes"][0]["after_sha256"])
        self.assertEqual(self.request("/api/broker/plans", {**request, "expected_generation": 1})[0], 400)

    def test_selfmodel_generates_callable_ports_and_cli_registry_rejects_stale(self):
        project = new_project("studio")
        code, catalog = self.request("/api/core/commands", {"project": project})
        self.assertEqual(code, 200, catalog)
        registry = catalog["registry"]
        command = next(c for c in registry["commands"] if c.get("provider_ref") == "model.simulate")
        self.assertTrue(command["callable"])
        request = {"operation": command["id"], "project": project, "arguments": {"request": {"max_steps": 3}},
                   "registry_digest": registry["digest"], "revision": command["revision"]}
        code, run = self.request("/api/core/dispatch", request)
        self.assertEqual(code, 200, run)
        self.assertEqual(run["status"], "COMPLETED")
        self.assertEqual(run["receipt"]["provider_ref"], "model.simulate")
        stale = self.request("/api/core/dispatch", {**request, "registry_digest": "0" * 64})[1]
        self.assertEqual(stale["status"], "FAILED")
        self.assertIn("STALE", stale["error"]["message"])

    def test_studio_remote_client_uses_independent_broker_owned_worktree(self):
        remote_root = Path(self.temp.name) / "separate-broker"
        broker = create_broker_server(remote_root, 0)
        thread = threading.Thread(target=broker.serve_forever, daemon=True); thread.start()
        try:
            self.server._routing = RemoteRoutingBroker("http://127.0.0.1:" + str(broker.server_port), broker.token_file)
            code, binding = self.request("/api/broker/bindings", {"name": "remote owner"})
            self.assertEqual(code, 200, binding)
            self.assertTrue(Path(binding["root"]).is_relative_to(remote_root))
            self.assertEqual(len(self.request("/api/broker/bindings")[1]["items"]), 1)
            code, result = self.request("/api/simulate", {"project": new_project("demo")})
            self.assertEqual(code, 200, result)
            self.assertEqual(result["status"], "CONVERGED_WITH_BLOCKS")
            self.assertEqual(result["routing_receipt"]["broker_id"], broker.broker.broker_id)
        finally:
            broker.shutdown(); broker.server_close(); thread.join()

    def test_assistant_export_includes_exact_lpcl_and_routing_evidence(self):
        saved = self.request("/api/lpcl/programs", {"document": {"name": "Export", "source": default_program()}})[1]
        self.request("/api/core/dispatch", {"operation": "model.mock", "arguments": {"input": "context"}})
        expected_heads = self.server.control.dispatch("artifact.readings", {"limit": 100})["result"]
        with urlopen(self.url + "/api/export?format=assistant", timeout=20) as response:
            raw = response.read()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            programs = json.loads(archive.read("control/programs-index.json"))
            source = json.loads(archive.read("control/programs/001.json"))
            runs = json.loads(archive.read("control/routing-runs.json"))
            self.assertEqual(programs["scope"], "WORKSPACE_RECENT_NOT_PROJECT_BOUND")
            self.assertEqual(source["source_digest"], saved["source_digest"])
            self.assertEqual(source["source"], saved["source"])
            self.assertTrue(any(r["receipt"]["provider_ref"] == "model.mock" for r in runs["items"]))
            heads = json.loads(archive.read("control/reading-heads.json"))
            self.assertEqual(heads["scope"], "BROKER_WORKSPACE_RECENT_NOT_PROJECT_BOUND")
            self.assertEqual(heads["items"], expected_heads["items"])
            self.assertEqual(heads["qualification"], expected_heads["qualification"])
            self.assertLessEqual(len(heads["items"]), 100)
            self.assertTrue(all(item["status"] == "READ" and set(item["profile"]) == {"id", "version", "digest"}
                                for item in heads["items"]))

    def test_invalid_analysis_stops_dependent_routing_step(self):
        code, result = self.request("/api/core/pipeline", {"steps": [
            {"id": "validate", "operation": "model.validate", "arguments": {"project": {}}},
            {"id": "dependent", "operation": "model.mock", "depends_on": ["validate"], "arguments": {"input": "must not run"}},
        ]})
        self.assertEqual(code, 200, result)
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(len(result["result"]["steps"]), 1)
        self.assertEqual(result["result"]["steps"][0]["provider_outcome"], "INVALID")

    def test_variant_experiment_keeps_counterexample_without_formal_promotion(self):
        request = json.loads((Path(__file__).resolve().parents[1] / "examples/variant_comparison.json").read_text(encoding="utf-8"))
        code, run = self.request("/api/core/dispatch", request)
        self.assertEqual(code, 200, run)
        self.assertEqual(run["status"], "COMPLETED")
        result = run["result"]
        self.assertEqual(result["formalization_status"], "CANDIDATE")
        self.assertEqual(result["qualification"], "EXPERIMENT_ONLY")
        self.assertEqual(result["criteria_digest"], request["arguments"]["expected_criteria_digest"])
        self.assertEqual(result["classification"], "FALSIFIED")
        self.assertTrue(result["counterexamples"])
        self.assertEqual(run["receipt"]["effects"], "NONE")


if __name__ == "__main__":
    unittest.main()
