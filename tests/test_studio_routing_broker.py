"""Routing must stay reproducible, independent, durable and contract-bound."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import patch

from lion_studio.core_api import compile_registry, digest
from lion_studio.routing_broker import RoutingBroker, RemoteRoutingBroker, create_broker_server
from lion_studio.seeds import new_project


class RoutingBrokerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.broker = RoutingBroker(self.workspace)
        self.project = new_project("demo")

    def bound_project(self):
        project = deepcopy(self.project)
        artifact = project["artifacts"][0]
        artifact["tiles"].append({"id": "mock-in", "face": "cognition", "role": "model-proposal", "ports": [
            {"id": "request", "direction": "in", "type": "number", "unit": "", "parameter": "", "capacity": 0,
             "metadata": {"core_api": {"provider_ref": "model.mock", "contract_ref": "lion.mock-model/v1"}}}]})
        return project

    def invoke_bound(self, project, **extra):
        registry = compile_registry(project, self.broker.providers)
        command = next(c for c in registry["commands"] if c.get("provider_ref") == "model.mock")
        return self.broker.dispatch({"operation": command["id"], "arguments": {"input": 4}, "project": project,
                                     "revision": command["revision"], "registry_digest": registry["digest"], **extra})

    def test_registry_reproducible_and_immutable(self):
        project = self.bound_project()
        before = deepcopy(project)
        first = compile_registry(project, self.broker.providers)
        second = compile_registry(project, self.broker.providers)
        self.assertEqual(first, second)
        self.assertEqual(project, before)
        self.assertEqual(len(first["face_roles"]), 14)
        self.assertTrue(any(c["kind"] == "relation" for c in first["commands"]))
        self.assertTrue(any(c["kind"] == "port" and c["binding_status"] == "NOT_BOUND" for c in first["commands"]))

    def test_malformed_registry_shapes_are_clean_refusals(self):
        for field, value in (("artifacts", [7]), ("metadata", [])):
            project = deepcopy(self.project)
            project[field] = value
            with self.assertRaises(ValueError):
                compile_registry(project, self.broker.providers)

    def test_pipeline_aggregate_budget_stops_before_later_provider(self):
        invoked = []
        self.broker.register_provider("large.test", lambda a: {"data": "x" * 3000})
        self.broker.register_provider("later.test", lambda a: invoked.append(True))
        with patch("lion_studio.routing_broker.MAX_BODY", 70000):
            result = self.broker.pipeline({"steps": [{"id": "big", "operation": "large.test"},
                {"id": "later", "operation": "later.test", "depends_on": ["big"]}]})
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["error"]["code"], "PIPELINE_RESULT_LIMIT")
        self.assertFalse(invoked)
        self.assertTrue(result["result"]["results_omitted"])

    def test_generated_port_routes_only_exact_contract(self):
        project = self.bound_project()
        result = self.invoke_bound(project)
        self.assertEqual(result["status"], "COMPLETED", result)
        self.assertEqual(result["result"]["proposal"], 4)
        self.assertEqual(result["receipt"]["provider_kind"], "model")
        self.assertFalse(result["receipt"]["production_observed"])
        bad = self.invoke_bound(project, registry_digest="wrong")
        self.assertEqual(bad["status"], "FAILED")
        bad = self.invoke_bound(project, revision=999)
        self.assertEqual(bad["status"], "FAILED")
        bad = self.invoke_bound(project, arguments={"input": "text"})
        self.assertEqual(bad["status"], "FAILED")
        project["artifacts"][0]["tiles"][-1]["ports"][0]["metadata"]["core_api"]["contract_ref"] = "other"
        self.assertEqual(self.invoke_bound(project)["status"], "FAILED")

    def test_unknown_provider_is_refusal_and_survives_restart(self):
        result = self.broker.dispatch({"operation": "os.system", "arguments": {"command": "anything"}})
        self.assertEqual(result["status"], "FAILED")
        restarted = RoutingBroker(self.workspace)
        self.assertEqual(restarted.get_run(result["id"]), result)
        self.assertEqual(restarted.broker_id, self.broker.broker_id)

    def test_shared_9d_separate_from_provider_arguments(self):
        axes = {key: index for index, key in enumerate("TSREIFAPD")}
        result = self.broker.dispatch({"operation": "model.mock", "arguments": {"input": "x"}, "semantic9d": axes})
        self.assertEqual(result["semantic9d"]["axes"], axes)
        self.assertNotIn("semantic9d", result["result"])
        with self.assertRaises(ValueError):
            self.broker.dispatch({"operation": "model.mock", "semantic9d": {"axes": {"T": 1}}})
        for extra in ({"schema": "lion.communication-envelope/v1"}, {"authority_effect": "ALLOW"}, {"status": "OBSERVED"}):
            with self.assertRaises(ValueError):
                self.broker.dispatch({"operation": "model.mock", "semantic9d": {"axes": axes, **extra}})

    def test_deterministic_and_model_composition_has_child_receipts(self):
        result = self.broker.pipeline({"project": self.project, "steps": [
            {"id": "analysis", "operation": "model.simulate"},
            {"id": "model", "operation": "model.mock", "depends_on": ["analysis"],
             "bindings": [{"step_id": "analysis", "pointer": "/status", "argument": "input"}]}]})
        self.assertEqual(result["status"], "COMPLETED", result)
        steps = result["result"]["steps"]
        self.assertEqual(len(steps), 2)
        self.assertEqual(steps[1]["result"]["proposal"], steps[0]["result"]["status"])
        self.assertEqual(steps[1]["receipt"]["previous_digest"], steps[0]["receipt"]["digest"])
        self.assertEqual(result["receipt"]["previous_digest"], steps[1]["receipt"]["digest"])
        self.assertEqual(result["receipt"]["digest"], digest({k: v for k, v in result["receipt"].items() if k != "digest"}))

    def test_pipeline_stops_after_failed_step(self):
        result = self.broker.pipeline({"steps": [{"id": "fail", "operation": "UNKNOWN"},
                                                     {"id": "later", "operation": "model.mock", "depends_on": ["fail"]}]})
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(len(result["result"]["steps"]), 1)
        with self.assertRaises(ValueError):
            self.broker.pipeline({"steps": [{"id": "cyclic", "operation": "model.mock", "depends_on": ["cyclic"]}]})

    def test_compensated_effect_delivery_is_not_pipeline_success(self):
        self.broker.register_provider("test.compensated", lambda a: {"status": "COMPENSATED", "readback": "restored"})
        result = self.broker.pipeline({"steps": [{"id": "effect", "operation": "test.compensated"},
                                                     {"id": "later", "operation": "model.mock", "depends_on": ["effect"]}]})
        self.assertEqual(result["status"], "FAILED")
        child = result["result"]["steps"][0]
        self.assertEqual(child["receipt"]["routing_status"], "DELIVERED")
        self.assertEqual(child["provider_outcome"], "COMPENSATED")
        self.assertEqual(len(result["result"]["steps"]), 1)

    def test_incoming_relation_gate_cannot_be_bypassed(self):
        project = deepcopy(self.project)
        node = next(item for item in project["artifacts"] if item["id"] == "demo:plan")
        port = node["tiles"][0]["ports"][0]
        port["metadata"] = {"core_api": {"provider_ref": "model.mock", "contract_ref": "lion.mock-model/v1"}}
        relation = next(item for item in project["relations"] if item["id"] == "demo:scale")
        relation["contract_ref"] = "lion.mock-model/v1"
        relation["gate"] = {"op": "literal", "value": False}
        registry = compile_registry(project, self.broker.providers)
        command = next(item for item in registry["commands"] if item.get("provider_ref") == "model.mock")
        request = {"operation": command["id"], "project": project, "registry_digest": registry["digest"], "revision": node["revision"], "arguments": {"input": 4}}
        self.assertIn("CORE_RELATION_REQUIRED", self.broker.dispatch(request)["error"]["message"])
        request["relation_id"] = relation["id"]
        self.assertIn("CORE_RELATION_GATE_BLOCKED", self.broker.dispatch(request)["error"]["message"])
        relation["gate"] = {"op": "literal", "value": True}
        self.assertEqual(self.broker.dispatch(request)["status"], "FAILED")  # full-project digest changed
        request["registry_digest"] = compile_registry(project, self.broker.providers)["digest"]
        self.assertEqual(self.broker.dispatch(request)["status"], "COMPLETED")

    def test_model_provider_registration_requires_host_callable(self):
        self.broker.register_provider("local.test", lambda a: {"value": a["input"] * 2}, kind="model", contract_ref="test/v1")
        self.assertEqual(self.broker.status()["external_model"], "BOUND")
        self.assertEqual(self.broker.dispatch({"operation": "local.test", "arguments": {"input": 3}})["result"], {"value": 6})
        with self.assertRaises(ValueError):
            self.broker.register_provider("bad", "http://not-an-adapter")

    def test_independent_http_adapter_and_auth(self):
        server = create_broker_server(self.workspace, 0)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = "http://127.0.0.1:" + str(server.server_port)
        client = RemoteRoutingBroker(url, server.token_file)
        self.assertEqual(client.status()["transport"], "INDEPENDENT_LOOPBACK_HTTP")
        result = client.dispatch({"operation": "model.mock", "arguments": {"input": 5}})
        self.assertEqual(result["result"]["proposal"], 5)
        self.assertEqual(client.get_run(result["id"]), result)
        self.assertTrue(client.list_runs())
        self.assertIn("registry", client.capabilities(self.project))
        with self.assertRaises(HTTPError) as caught:
            urlopen(Request(url + "/health"), timeout=5)
        self.assertEqual(caught.exception.code, 403)
        with self.assertRaises(ValueError):
            RemoteRoutingBroker("http://example.com:18866", server.token_file)

    def test_internal_cli_lists_and_invokes_broker(self):
        root = Path(__file__).resolve().parents[1]
        proc = subprocess.run([sys.executable, str(root / "run_core.py"), "invoke", "--workspace", str(self.workspace)],
                              input=json.dumps({"operation": "model.mock", "arguments": {"input": "CLI"}}),
                              text=True, capture_output=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["result"]["proposal"], "CLI")

    def test_broker_executable_is_an_independent_process(self):
        root = Path(__file__).resolve().parents[1]
        proc = subprocess.Popen([sys.executable, str(root / "run_broker.py"), "--workspace", str(self.workspace), "--port", "0"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            line = proc.stdout.readline().strip()
            self.assertTrue(line.startswith("LION broker http://127.0.0.1:"), line)
            client = RemoteRoutingBroker(line.split(" ")[-1], self.workspace / "broker.token")
            result = client.pipeline({"steps": [{"id": "model", "operation": "model.mock", "arguments": {"input": "separate process"}}]})
            self.assertEqual(result["status"], "COMPLETED", result)
            self.assertEqual(client.get_run(result["id"]), result)
            self.assertEqual(proc.poll(), None)
        finally:
            proc.terminate()
            proc.communicate(timeout=10)

    def test_code_change_is_delegated_to_effect_owner(self):
        binding = self.broker.dispatch({"operation": "code.binding.create", "arguments": {"binding_id": "routing-test"}})
        self.assertEqual(binding["status"], "COMPLETED", binding)
        proposal = self.broker.dispatch({"operation": "code.propose", "arguments": {"binding_id": "routing-test", "expected_generation": 0,
            "intent": "local candidate", "changes": [{"path": "src/main.py", "before_sha256": None, "after_text": "answer = 42\n"}]}})
        self.assertEqual(proposal["status"], "COMPLETED", proposal)
        plan = proposal["result"]
        args = {"plan_id": plan["plan_id"], "plan_digest": plan["plan_digest"], "expected_generation": 0}
        simulation = self.broker.dispatch({"operation": "code.simulate", "arguments": args})
        self.assertEqual(simulation["status"], "COMPLETED", simulation)
        self.assertFalse((Path(binding["result"]["root"]) / "src/main.py").exists())
        execution = self.broker.dispatch({"operation": "code.execute", "arguments": args})
        self.assertEqual(execution["status"], "COMPLETED", execution)
        self.assertEqual(execution["result"]["readback"]["state"], "VERIFIED")
        self.assertEqual(execution["receipt"]["effects"], "CODE_CHANGE")
        self.assertFalse(execution["receipt"]["production_observed"])


if __name__ == "__main__":
    unittest.main()
