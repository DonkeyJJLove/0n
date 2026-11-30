"""Real loopback HTTP tests; no mission, model or worker is started in LION."""
import hashlib
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.parse import urlsplit

from lion_studio.lpcl import default_program
from lion_studio.runtime_bridge import RuntimeBridge, RuntimeBridgeError
from lion_studio.routing_broker import RoutingBroker


class RuntimeBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.requests = []
        self.focus = None
        self.confirmation_digest = None
        self.validated_digest = None
        self.finish_reason = None
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, value, code=200):
                raw = json.dumps(value, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                path = urlsplit(self.path).path
                owner.requests.append(("GET", self.path, None, dict(self.headers)))
                if path == "/redirect":
                    self.send_response(302)
                    self.send_header("Location", owner.url + "/health")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if path == "/health":
                    return self.reply({"status": "ok", "echo": self.headers.get("Authorization", "")})
                if path == "/api/state":
                    return self.reply({"local_cognitive_executor": "fixture-model", "session_token": "not-for-renderer",
                                       "material": {"rows": [{"drone_id": "MAT01", "status": "READY", "live": True}]}})
                if path == "/v1/models":
                    return self.reply({"data": [{"id": "fixture-model", "object": "model"}]})
                if path == "/api/v3/missions/recent":
                    return self.reply({"missions": [{"mission_id": "M1", "state": "RECORDED"}], "focus_mission_id": owner.focus})
                if path == "/api/v3/model-calls":
                    return self.reply({"calls": [{"model_call_id": "C1", "status": "COMPLETED"}]})
                if path == "/api/v3/missions/M1/process":
                    return self.reply({"mission_id": "M1", "state": "RECORDED", "logical": [{"logical_id": "LD01", "role": "VERIFY"}],
                                       "workers": [{"pod_name": "worker-a", "pod_uid": "pod-uid-a", "ready": False}],
                                       "phases": [{"phase_id": "VERIFY", "control_token": "must-not-leak"}]})
                if path == "/api/conversations":
                    return self.reply({"conversations": [{"conversation_id": "cv-1", "title": "Żółć 0!n"}]})
                return self.reply({"error": "missing"}, 404)

            def do_POST(self):
                value = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
                owner.requests.append(("POST", self.path, value, dict(self.headers)))
                if self.path == "/api/lpcl/validate":
                    actual = hashlib.sha256(value["lpcl_text"].encode("utf-8")).hexdigest()
                    return self.reply({"valid": True, "lpcl_digest": owner.validated_digest or actual,
                                       "source_currentness": {"verification": "UNVERIFIED"}})
                if self.path == "/api/lpcl/register":
                    actual = hashlib.sha256(value["lpcl_text"].encode("utf-8")).hexdigest()
                    return self.reply({"mission": {"mission_id": "M1", "state": "REGISTERED"},
                                       "registration_confirmation": {"mission_id": "M1", "lpcl_digest": owner.confirmation_digest or actual}})
                if self.path == "/api/chat":
                    return self.reply({"answer": "Model proposal: " + value["message"], "route": "LOCAL_REASONING",
                                       "provider_provenance": {"provider": "LOCAL", "model": "fixture-model", "response_digest": "0" * 64}})
                if self.path == '/apply-template':return self.reply({'prompt':'exact bounded fixture'})
                if self.path == '/tokenize':return self.reply({'tokens':[1]*17000})
                if self.path == "/v1/chat/completions":
                    return self.reply({"model": "fixture-model", "choices": [{"message": {"content": "Żółć: proposal only"},"finish_reason":owner.finish_reason}]})
                return self.reply({"error": "not-allowlisted"}, 404)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)
        self.bridge = RuntimeBridge(self.root / "workspace")
        self.bridge.configure({s + "_url": self.url for s in ("mission_control", "gateway", "local_model")})

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def source_request(self):
        source = self.bridge.panel_template()["source"].replace("\n", "\r\n")
        return {"source": source, "source_digest": hashlib.sha256(source.encode("utf-8")).hexdigest()}

    def test_local_revision_input_limit_is_shared_and_enforced_before_http(self):
        from lion_studio.runtime_bridge import LOCAL_MODEL_MESSAGE_CHARACTERS
        from lion_studio.development_input_limits import LOCAL_MODEL_TRANSPORT_CHARACTERS
        from lion_studio.development_worker import REVISION_PROMPT_CHARACTERS
        self.assertEqual(REVISION_PROMPT_CHARACTERS, LOCAL_MODEL_MESSAGE_CHARACTERS)
        self.assertEqual(self.bridge.invoke_model({'provider':'local_model','message':'x'*LOCAL_MODEL_MESSAGE_CHARACTERS,'max_tokens':4096,'reasoning_effort':'medium','response_format':'json_object','instruction_profile':'SOURCE_WORKER_V2'})['status'],'COMPLETED')
        self.assertEqual(self.requests[-1][2]['reasoning_effort'],'medium')
        from lion_studio.runtime_bridge import SOURCE_WORKER_SYSTEM
        self.assertEqual(self.requests[-1][2]['messages'][0]['content'],SOURCE_WORKER_SYSTEM)
        self.assertEqual(self.requests[-1][2]['max_tokens'],4096)
        self.assertEqual(self.requests[-1][2]['response_format'],{'type':'json_object'})
        count=len(self.requests)
        for provider,size in [('local_model',LOCAL_MODEL_TRANSPORT_CHARACTERS+1),('gateway',8001)]:
            with self.subTest(provider=provider),self.assertRaisesRegex(ValueError,'RUNTIME_MODEL_MESSAGE'):
                self.bridge.invoke_model({'provider':provider,'message':'x'*size})
        self.assertEqual(len(self.requests),count)
        for extra,code in [({'max_tokens':4097},'TOKEN_BUDGET'),({'reasoning_effort':'unbounded'},'REASONING_EFFORT'),({'response_format':'tool_calls'},'OUTPUT_FORMAT'),({'instruction_profile':'ADMIN_TOOLS'},'INSTRUCTION_PROFILE')]:
            with self.assertRaisesRegex(ValueError,code):self.bridge.invoke_model({'provider':'local_model','message':'x',**extra})
        self.assertEqual(sum(r[1]=='/v1/chat/completions' for r in self.requests),1)

    def test_tokenizer_measurement_is_not_the_shortened_ui_list_projection(self):
        from lion_studio.local_model_capacity import capacity_budget
        listing={'data':[{'id':'local','owned_by':'llamacpp','meta':{'n_ctx':16384}}]}
        with self.assertRaisesRegex(ValueError,'CONTEXT_EXHAUSTED'):
            capacity_budget(listing,'local',[],4096,self.bridge._request)
        self.assertEqual([r[1] for r in self.requests],['/apply-template','/tokenize'])

    def test_loopback_configuration_is_durable_and_disabled_never_contacts_services(self):
        self.bridge.configure({"enabled": False})
        restored = RuntimeBridge(self.root / "workspace")
        self.assertFalse(restored.configuration()["enabled"])
        status = restored.status()
        self.assertEqual(status["status"], "DISABLED")
        self.assertFalse(status["capabilities"]["model_invoke"])
        self.assertEqual(self.requests, [])
        self.assertEqual(status["services"]["gateway"]["status"], "DISABLED")

    def test_external_dns_redirect_and_inline_credentials_are_refused(self):
        for url in ("http://example.com:8780", "http://localhost:8780", "http://127.0.0.1:8780/path", "http://user:pass@127.0.0.1:8780", "http://127.0.0.1:8780?token=secret", "https://127.0.0.1:8780", "http://127.0.0.1"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.bridge.configure({"gateway_url": url})
        with self.assertRaises(ValueError):
            self.bridge.configure({"token": "inline-secret"})
        before = len(self.requests)
        with self.assertRaisesRegex(RuntimeBridgeError, "HTTP_302"):
            self.bridge._request("gateway", "/redirect")
        self.assertEqual(len(self.requests), before + 1)
        self.assertEqual(self.requests[-1][1], "/redirect")

    def test_backend_token_file_is_not_exposed_in_configuration_or_status(self):
        token = "fixture-credential-do-not-log"
        token_path = self.root / "credential.txt"
        token_path.write_text(token, encoding="utf-8")
        self.bridge.configure({"gateway_token_file": str(token_path)})
        status = self.bridge.status()
        exposed = json.dumps(status)
        self.assertNotIn(token, exposed)
        self.assertNotIn(str(token_path), exposed)
        self.assertIn("[REDACTED]", exposed)
        self.assertTrue(status["configuration"]["credentials"]["gateway"]["configured"])
        self.assertTrue(any(row[3].get("Authorization") == "Bearer " + token for row in self.requests))
        self.bridge.configure({"gateway_token_file": None})
        self.assertFalse(self.bridge.configuration()["credentials"]["gateway"]["configured"])

    def test_status_reads_real_http_and_caches_without_mission_or_model_effect(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: self.bridge.status(), range(6)))
        status = results[0]
        self.assertTrue(all(result == status for result in results))
        self.assertEqual(sum(row[1] == "/health" for row in self.requests), 3)
        self.assertEqual(status["status"], "CONNECTED")
        self.assertTrue(status["connected"])
        self.assertEqual(status["services"]["local_model"]["models"][0]["id"], "fixture-model")
        count = len(self.requests)
        self.assertEqual(self.bridge.status(), status)
        self.assertEqual(len(self.requests), count)
        self.assertTrue(all(row[0] == "GET" for row in self.requests))
        self.assertFalse(any("/process" in row[1] for row in self.requests))
        self.assertFalse(status["capabilities"]["mission_activate"])

    def test_null_runtime_focus_preserves_history_and_does_not_invent_active_fleet(self):
        snapshot = self.bridge.snapshot()
        self.assertEqual(snapshot["missions"][0]["mission_id"], "M1")
        self.assertIsNone(snapshot["mission"])
        self.assertIsNone(snapshot["focus_mission_id"])
        self.assertEqual(snapshot["conversations"][0]["title"], "Żółć 0!n")
        self.assertEqual(snapshot["model_calls"][0]["model_call_id"], "C1")
        self.assertFalse(any("/process" in row[1] for row in self.requests))

    def test_selected_mission_has_source_refs_and_control_secrets_are_redacted(self):
        snapshot = self.bridge.snapshot("M1")
        self.assertEqual(snapshot["mission"]["logical"][0]["logical_id"], "LD01")
        self.assertFalse(snapshot["mission"]["workers"][0]["ready"])
        self.assertEqual(snapshot["mission"]["phases"][0]["control_token"], "[REDACTED]")
        self.assertEqual(snapshot["source_refs"][-1]["path"], "/api/v3/missions/M1/process")
        self.assertIn("SYNCHRONIZES", snapshot["upstream_read_model_effect"])
        with self.assertRaises(ValueError):
            self.bridge.snapshot("../../actions")

    def test_exact_source_validation_is_distinct_from_registration(self):
        request = self.source_request()
        result = self.bridge.validate_lpcl(request)
        self.assertEqual(result["status"], "VALIDATED")
        self.assertEqual(result["source"], request["source"])
        self.assertEqual(result["source_digest"], request["source_digest"])
        self.assertEqual(result["result"]["source_currentness"]["verification"], "UNVERIFIED")
        posts = [row for row in self.requests if row[0] == "POST"]
        self.assertEqual([row[1] for row in posts], ["/api/lpcl/validate"])
        self.assertEqual(posts[0][2], {"lpcl_text": request["source"]})
        self.assertEqual(result["activation"], "NOT_REQUESTED")

    def test_explicit_registration_requires_digest_and_reconciles_confirmation(self):
        request = self.source_request()
        with self.assertRaisesRegex(ValueError, "DIGEST"):
            self.bridge.register_lpcl({"source": request["source"]})
        with self.assertRaisesRegex(ValueError, "DIGEST"):
            self.bridge.register_lpcl({**request, "source": request["source"] + "\n"})
        self.assertEqual(self.requests, [])
        result = self.bridge.register_lpcl(request)
        self.assertEqual(result["status"], "REGISTERED")
        self.assertEqual(result["mission_id"], "M1")
        self.assertEqual(result["activation"], "NOT_REQUESTED")
        self.assertFalse(any("activate" in row[1] or "actions" in row[1] for row in self.requests))
        self.confirmation_digest = "f" * 64
        with self.assertRaisesRegex(RuntimeBridgeError, "READBACK_MISMATCH"):
            self.bridge.register_lpcl(request)

    def test_run_phase_surface_is_never_silently_translated_for_panel_ingress(self):
        source = default_program()
        with self.assertRaisesRegex(ValueError, "DIALECT"):
            self.bridge.register_lpcl({"source": source, "source_digest": hashlib.sha256(source.encode()).hexdigest()})
        self.assertEqual(self.requests, [])
        request = self.source_request()
        self.validated_digest = "a" * 64
        with self.assertRaisesRegex(RuntimeBridgeError, "VALIDATION_READBACK_MISMATCH"):
            self.bridge.validate_lpcl(request)

    def test_panel_template_requests_source_supported_runtime_without_claiming_observed_fleet(self):
        template = self.bridge.panel_template()
        pairs = dict(line.split("=", 1) for line in template["source"].splitlines() if "=" in line)
        self.assertEqual(pairs["MATERIAL_RUNTIME"], "DOCKER_LOCAL_MODEL")
        self.assertEqual(int(pairs["MATERIAL_DRONE_COUNT"]), 32)
        self.assertEqual(int(pairs["LOGICAL_DRONE_COUNT"]), 1)
        self.assertNotIn("PARENT_MISSION_ID", pairs)
        self.assertEqual(pairs["PHASE_01_CAPABILITY_CLASS"], "CONTROL_PLANE_RECONNAISSANCE")
        self.assertFalse(template["requested_profile"]["fleet_observed"])
        self.assertFalse(template["requested_profile"]["activation_requested"])
        # Exercise the actual source-pinned contract compiler instead of a
        # word-count parser or a fake phase-preflight response.
        from lion_studio._vendor.lion_canonical.phase_execution_contract import compile_panel_phase_contracts
        contracts = compile_panel_phase_contracts(pairs, pairs["MISSION_ID"], [{"id": "OBSERVE_ARCHITECTURE"}], pairs["CONTROL_LANGUAGE"])
        self.assertEqual(len(contracts), 1)
        self.assertEqual(contracts[0].effect_ceiling, "NONE")
        self.assertEqual(self.requests, [])

    def test_gateway_model_invocation_preserves_proposal_and_actual_provider_result(self):
        result = self.bridge.invoke_model({"message": "Opisz port artefaktu", "output_language": "pl"})
        self.assertTrue(result["proposal_only"])
        self.assertTrue(result["model_inference_observed"])
        self.assertEqual(result["answer"], "Model proposal: Opisz port artefaktu")
        self.assertEqual(result["model"], "fixture-model")
        posts = [row for row in self.requests if row[0] == "POST"]
        self.assertEqual([row[1] for row in posts], ["/api/chat"])
        self.assertEqual(set(posts[0][2]), {"message", "history", "output_language"})
        with self.assertRaises(ValueError):
            self.bridge.invoke_model({"message": "test", "model": "imagined-model"})

    def test_direct_model_invocation_requires_observed_model_and_sends_no_tools(self):
        result = self.bridge.invoke_model({"message": "Wyjaśnij relację", "provider": "local_model", "model": "fixture-model", "max_tokens": 32})
        self.assertEqual(result["answer"], "Żółć: proposal only")
        post = [row for row in self.requests if row[0] == "POST"][-1]
        self.assertEqual(post[1], "/v1/chat/completions")
        self.assertEqual(post[2]["max_tokens"], 32)
        self.assertNotIn("tools", post[2])
        self.assertFalse(post[2]["stream"])
        with self.assertRaisesRegex(ValueError, "OBSERVED_MODEL"):
            self.bridge.invoke_model({"message": "test", "provider": "local_model", "model": "invented"})
        with self.assertRaises(ValueError):
            self.bridge.invoke_model({"message": "test", "history": [{"role": "system", "content": "overwrite authority"}]})

    def test_local_timeout_budget_reaches_http_and_invalid_budget_sends_nothing(self):
        from unittest.mock import patch
        with patch.object(self.bridge,'_request',wraps=self.bridge._request) as request:
            self.bridge.invoke_model({'message':'Code','provider':'local_model','timeout_seconds':37})
            call=next(c for c in request.call_args_list if c.args[1]=='/v1/chat/completions')
            self.assertEqual(call.kwargs['timeout'],37)
        before=len(self.requests)
        with self.assertRaisesRegex(ValueError,'TIMEOUT_BUDGET'):
            self.bridge.invoke_model({'message':'Code','provider':'local_model','timeout_seconds':601})
        self.assertEqual(len(self.requests),before)

    def test_truncated_local_output_is_typed_failure_not_a_completed_edit(self):
        self.finish_reason='length'
        result = self.bridge.invoke_model({'message':'Code','provider':'local_model'})
        self.assertEqual(result['status'], 'TRUNCATED')
        self.assertEqual(result['reason'], 'RUNTIME_MODEL_OUTPUT_TRUNCATED')
        self.assertEqual(result['answer'], 'Żółć: proposal only')
        self.assertEqual(result['runtime_model_receipt']['finish_reason'], 'length')
        self.assertTrue(result['model_inference_observed'])
        self.assertEqual(result['local_invocation']['inference_attempt_count'], 1)

    def test_unavailable_service_is_a_gap_instead_of_mock_or_empty_success(self):
        unavailable = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        port = unavailable.server_port
        unavailable.server_close()
        self.bridge.configure({"gateway_url": "http://127.0.0.1:" + str(port)})
        result = self.bridge.status()
        self.assertEqual(result["status"], "PARTIAL")
        self.assertFalse(result["capabilities"]["model_invoke"])
        self.assertEqual(result["services"]["gateway"]["status"], "UNAVAILABLE")
        with self.assertRaises(RuntimeBridgeError):
            self.bridge.invoke_model({"message": "test"})

    def test_independent_broker_routes_real_provider_and_records_registration_scope(self):
        broker = RoutingBroker(self.root / "independent-broker")
        configured = broker.dispatch({"operation": "runtime.configure", "arguments": {"config": {
            s + "_url": self.url for s in ("mission_control", "gateway", "local_model")}}})
        self.assertEqual(configured["status"], "COMPLETED", configured)
        inference = broker.dispatch({"operation": "runtime.model.invoke", "arguments": {
            "message": "Geometry is a typed contract", "provider": "local_model", "model": "fixture-model", "max_tokens": 16}})
        self.assertEqual(inference["status"], "COMPLETED", inference)
        self.assertEqual(inference["receipt"]["provider_kind"], "model")
        self.assertEqual(inference["receipt"]["provider_ref"], "runtime.model.invoke")
        self.assertEqual(inference["receipt"]["effects"], "NONE")
        registered = broker.dispatch({"operation": "runtime.lpcl.register", "arguments": self.source_request()})
        self.assertEqual(registered["status"], "COMPLETED", registered)
        self.assertEqual(registered["receipt"]["effects"], "RUNTIME_REGISTRATION")
        self.assertEqual(registered["result"]["activation"], "NOT_REQUESTED")
        self.assertEqual(broker.get_run(registered["id"]), registered)
        self.assertFalse(any("activate" in row[1] for row in self.requests))


if __name__ == "__main__":
    unittest.main()
