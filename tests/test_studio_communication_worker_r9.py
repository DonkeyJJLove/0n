"""Real HTTP acceptance for the bounded, optional R9 deterministic worker."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lion_studio.communication_profiles import canonical, digest
from lion_studio.communication_workers import WorkerAdapters, SCHEMA

ENTRY = Path(__file__).resolve().parents[1] / "tools/communication_worker.py"
spec = importlib.util.spec_from_file_location("studio_deterministic_worker_r9", ENTRY)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
TOKEN = "test-worker-token-not-a-real-secret"


@contextmanager
def running(database, *, store=None, token=TOKEN, handler=None):
    store = store or worker.WorkerStore(database)
    server = worker.WorkerHTTPServer(("127.0.0.1", 0), store, token=token)
    if handler is not None:
        server.RequestHandlerClass = handler
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", store
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def make_task(request_id="compute-" + "a" * 40, capability="json.digest", arguments=None):
    payload = {"source": {"artifact_id": "studio:self", "revision": "1", "port": "analysis"},
               "capability": capability, "arguments": {"value": {"hello": "0!n"}} if arguments is None else arguments,
               "context_digest": digest({"purpose": "test"})}
    return {"schema": SCHEMA, "worker_ref": "worker.json.local", "request_id": request_id,
            "payload": payload, "payload_digest": digest(payload), "authority_effect": "NONE", "execution_effect": "NONE"}


def http(origin, path, body=None, *, token=TOKEN, headers=None, raw=None):
    headers = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {}), **(headers or {})}
    if raw is None and body is not None:
        raw = canonical(body).encode("utf-8")
    request = Request(origin + path, data=raw, headers=headers)
    try:
        with urlopen(request, timeout=15) as response:
            return response.status, json.loads(response.read())
    except HTTPError as exc:
        return exc.code, json.loads(exc.read())


class CommunicationWorkerR9Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.database = self.root / "runtime/worker.sqlite3"

    def tearDown(self):
        self.temp.cleanup()

    def adapter(self, origin):
        token_file = self.root / "worker-token"
        token_file.write_text(TOKEN, encoding="utf-8")
        (self.root / "communication-workers.json").write_text(canonical({"schema": SCHEMA, "workers": [{
            "worker_ref": "worker.json.local", "origin": origin, "contract_ref": SCHEMA,
            "capabilities": list(worker.CAPABILITIES), "token_file": str(token_file), "timeout_seconds": 10}]}), encoding="utf-8")
        return WorkerAdapters(self.root)

    def test_real_http_adapter_result_correlates_and_survives_restart(self):
        task = make_task()
        with running(self.database) as (origin, _):
            adapter = self.adapter(origin)
            binding = adapter.binding("worker.json.local", "json.digest")
            result = adapter.submit(binding, task)
            self.assertEqual("COMPLETED", result["status"])
            self.assertEqual(task["request_id"], result["request_id"])
            self.assertEqual(task["payload_digest"], result["payload_digest"])
            self.assertEqual(task["payload"]["source"], result["source"])
            self.assertEqual(task["payload"]["context_digest"], result["context_digest"])
            self.assertEqual(digest(result["output"]), result["output_digest"])
            self.assertEqual(digest({"hello": "0!n"}), result["output"]["sha256"])
            self.assertEqual(result, adapter.observe(binding, task))
        with running(self.database) as (origin, _):
            adapter = self.adapter(origin)
            binding = adapter.binding("worker.json.local", "json.digest")
            self.assertEqual(result, adapter.observe(binding, task))
            self.assertEqual(result, adapter.submit(binding, task))
        with sqlite3.connect(self.database) as db:
            self.assertEqual(1, db.execute("SELECT COUNT(*) FROM worker_results").fetchone()[0])

    def test_parallel_duplicate_is_one_durable_receipt_conflict_is_refused(self):
        task = make_task()
        with running(self.database) as (origin, _):
            with ThreadPoolExecutor(max_workers=8) as pool:
                responses = list(pool.map(lambda _: http(origin, "/v1/artifact/compute", task), range(8)))
            self.assertTrue(all(status == 200 for status, _ in responses))
            self.assertTrue(all(result == responses[0][1] for _, result in responses))
            changed = make_task(arguments={"value": "different"})
            status, result = http(origin, "/v1/artifact/compute", changed)
            self.assertEqual(409, status)
            self.assertEqual("WORKER_REQUEST_ID_CONFLICT", result["code"])
            self.assertEqual(responses[0][1], http(origin, "/v1/artifact/compute/" + task["request_id"])[1])
        with sqlite3.connect(self.database) as db:
            self.assertEqual(1, db.execute("SELECT COUNT(*) FROM worker_results").fetchone()[0])

    def test_bad_digest_effect_and_shell_capability_have_no_admission(self):
        with running(self.database) as (origin, _):
            task = make_task()
            task["payload_digest"] = "0" * 64
            self.assertEqual("WORKER_PAYLOAD_DIGEST_MISMATCH", http(origin, "/v1/artifact/compute", task)[1]["code"])
            task = make_task()
            task["authority_effect"] = "ALLOW"
            self.assertEqual("WORKER_NO_AUTHORITY_OR_EXECUTION_EFFECT", http(origin, "/v1/artifact/compute", task)[1]["code"])
            for capability in ("shell", "python.eval", "files.read", "docker.run"):
                status, value = http(origin, "/v1/artifact/compute", make_task(capability=capability))
                self.assertEqual(422, status)
                self.assertEqual("WORKER_CAPABILITY_NOT_SUPPORTED", value["code"])
        with sqlite3.connect(self.database) as db:
            self.assertEqual(0, db.execute("SELECT COUNT(*) FROM worker_results").fetchone()[0])

    def test_authentication_browser_origin_and_dns_host_are_refused(self):
        with running(self.database) as (origin, _):
            self.assertEqual(200, http(origin, "/health", token=None)[0])
            self.assertEqual(401, http(origin, "/v1/capabilities", token=None)[0])
            self.assertEqual(401, http(origin, "/v1/artifact/compute", make_task(), token="wrong")[0])
            self.assertEqual(403, http(origin, "/health", headers={"Origin": "http://example.invalid"})[0])
            self.assertEqual(403, http(origin, "/health", headers={"Host": "example.invalid"})[0])
            status, value = http(origin, "/v1/capabilities")
            self.assertEqual(200, status)
            self.assertEqual(list(worker.CAPABILITIES), value["capabilities"])
            self.assertEqual("SQLITE_ATOMIC_RESULT", value["durability"])

    def test_receipt_and_observation_digest_tampering_are_rejected(self):
        with running(self.database) as (origin, _):
            adapter = self.adapter(origin)
            task = make_task()
            binding = adapter.binding("worker.json.local", "json.digest")
            receipt = adapter.submit(binding, task)
            for field, value in (("worker_ref", "another"), ("request_id", "another"),
                                 ("payload_digest", "0" * 64), ("output_digest", "0" * 64),
                                 ("task_digest", "0" * 64), ("context_digest", "0" * 64),
                                 ("source", {"artifact_id": "another"}),
                                 ("authority_effect", "ALLOW")):
                corrupted = dict(receipt, **{field: value})
                with self.subTest(field=field), self.assertRaises(ValueError):
                    adapter._validate(corrupted, {"worker_ref": "worker.json.local"}, task)
            status, value = http(origin, "/v1/artifact/compute/" + task["request_id"] + "?payload_digest=" + "0" * 64)
            self.assertEqual(409, status)
            self.assertEqual("WORKER_OBSERVATION_DIGEST_MISMATCH", value["code"])

    def test_missing_result_is_not_completion_or_resubmission(self):
        with running(self.database) as (origin, _):
            adapter = self.adapter(origin)
            task = make_task()
            binding = adapter.binding("worker.json.local", "json.digest")
            result = adapter.observe(binding, task)
            self.assertEqual("NOT_FOUND", result["status"])
            self.assertNotIn("output", result)
            self.assertEqual(404, http(origin, "/v1/artifact/compute/" + task["request_id"])[0])
        with sqlite3.connect(self.database) as db:
            self.assertEqual(0, db.execute("SELECT COUNT(*) FROM worker_results").fetchone()[0])

    def test_hub_source_address_and_encoded_request_id_are_preserved(self):
        task = make_task("compute:encoded-id")
        task["payload"]["source"] = {"artifact_id": "artifact:repo/module@1", "revision": "revision/" + "x" * 140, "port": "output/value"}
        task["payload_digest"] = digest(task["payload"])
        with running(self.database) as (origin, _):
            adapter = self.adapter(origin)
            binding = adapter.binding("worker.json.local", "json.digest")
            receipt = adapter.submit(binding, task)
            self.assertEqual(task["payload"]["source"], receipt["source"])
            self.assertEqual(receipt, adapter.observe(binding, task))

    def test_graph_dag_cycle_and_invalid_reference(self):
        with running(self.database) as (origin, _):
            adapter = self.adapter(origin)
            binding = adapter.binding("worker.json.local", "graph.analyze")
            arguments = {"nodes": ["b", "a", "c"], "edges": [{"source": "a", "target": "b"}, {"source": "b", "target": "c"}]}
            value = adapter.submit(binding, make_task(capability="graph.analyze", arguments=arguments))["output"]
            self.assertTrue(value["acyclic"])
            self.assertEqual(["a", "b", "c"], value["topological_order"])
            arguments["edges"].append({"source": "c", "target": "a"})
            value = adapter.submit(binding, make_task("compute-cycle", "graph.analyze", arguments))["output"]
            self.assertFalse(value["acyclic"])
            self.assertEqual([["a", "b", "c"]], value["strongly_connected_components"])
            self.assertIsNone(value["topological_order"])
            arguments["edges"].append({"source": "a", "target": "missing"})
            status, value = http(origin, "/v1/artifact/compute", make_task("compute-invalid", "graph.analyze", arguments))
            self.assertEqual(422, status)
            self.assertEqual("WORKER_GRAPH_UNKNOWN_ENDPOINT", value["code"])

    def test_inspect_and_limits_do_not_admit_malformed_json(self):
        with running(self.database) as (origin, _):
            output = http(origin, "/v1/artifact/compute", make_task(capability="json.inspect", arguments={"value": {"a": [1, True, None]}}))[1]["output"]
            self.assertEqual({"object": 1, "array": 1, "number": 1, "boolean": 1, "null": 1, "string": 0}, output["counts"])
            self.assertEqual(5, output["value_count"])
            for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e10000}', b'{invalid'):
                status, _ = http(origin, "/v1/artifact/compute", raw=raw)
                self.assertIn(status, (400, 422))
            status, _ = http(origin, "/v1/artifact/compute", raw=b"x" * (worker.MAX_BODY + 1))
            self.assertEqual(413, status)

    def test_database_worker_identity_and_nonloopback_auth_are_required(self):
        worker.WorkerStore(self.database)
        with self.assertRaisesRegex(worker.Refused, "IDENTITY_MISMATCH"):
            worker.WorkerStore(self.database, "worker.other")
        self.assertEqual(2, worker.main(["--host", "0.0.0.0", "--workspace", str(self.root / "blocked")]))
        self.assertFalse((self.root / "blocked").exists())

    def test_interrupted_transaction_has_no_durable_completion(self):
        store = worker.WorkerStore(self.database)
        task = make_task()
        with patch.object(worker, "compute", side_effect=RuntimeError("simulated process-level failure")):
            with self.assertRaisesRegex(RuntimeError, "simulated"):
                store.submit(task)
        result = worker.WorkerStore(self.database).observe(task["request_id"], task["payload_digest"])
        self.assertEqual("NOT_FOUND", result["status"])
        self.assertNotIn("output", result)
        with sqlite3.connect(self.database) as db:
            self.assertEqual(0, db.execute("SELECT COUNT(*) FROM worker_results").fetchone()[0])

    def test_hub_executes_real_worker_and_retains_no_resend_on_reexecution(self):
        from lion_studio.communication_hub import CommunicationHub
        with running(self.database) as (origin, _):
            adapter = self.adapter(origin)
            hub = CommunicationHub(self.root, lambda *_: self.fail("worker must not invoke another provider"), workers=adapter)
            planned = hub.plan({"request_id": "worker-hub-001", "source": {"artifact_id": "artifact:repo/module", "port": "output/value"}, "legs": [{
                "leg_id": "digest", "kind": "WORKER", "worker_ref": "worker.json.local", "capability": "json.digest", "arguments": {"value": "hello"}}, {
                "leg_id": "digest-parallel", "kind": "WORKER", "worker_ref": "worker.json.local", "capability": "json.digest", "arguments": {"value": "world"}}]})
            result = hub.execute(planned["request_id"], planned["plan_digest"])
            self.assertEqual("COMPLETED", result["status"])
            self.assertEqual(digest("hello"), result["legs"][0]["result"]["output"]["sha256"])
            self.assertEqual(digest("world"), result["legs"][1]["result"]["output"]["sha256"])
            self.assertEqual("SATISFIED", result["aggregation"]["status"])
            self.assertEqual(result["legs"], hub.execute(planned["request_id"], planned["plan_digest"])["legs"])
        with sqlite3.connect(self.database) as db:
            self.assertEqual(2, db.execute("SELECT COUNT(*) FROM worker_results").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
