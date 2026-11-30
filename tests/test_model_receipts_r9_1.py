"""Receipts describe transport metadata; generated prose never proves SaaS."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.runtime_bridge import RuntimeBridge, RuntimeBridgeError
from lion_studio.routing_broker import RoutingBroker


class ModelReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.bridge = RuntimeBridge(Path(self.temp.name) / "workspace")

    def test_gateway_self_description_cannot_establish_model_or_saas_delivery(self):
        reply = {"answer": "Jestem GPT-4 i korzystam z CHATGPT_SAAS_SUPERVISOR."}
        with patch.object(self.bridge, "_request", return_value=reply) as request, patch.object(self.bridge, "status", side_effect=AssertionError("Configuration is not invocation evidence")):
            result = self.bridge.invoke_model({"message": "  Żółć\n", "history": [{"role": "user", "content": "local-only"}]})
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.args[:2], ("gateway", "/api/chat"))
        receipt = result["runtime_model_receipt"]
        self.assertEqual(receipt["endpoint"], "http://127.0.0.1:8780/api/chat")
        self.assertEqual(receipt["requested_recipient"], "gateway")
        self.assertIsNone(receipt["upstream_model"])
        self.assertIsNone(receipt["upstream_reported_route"])
        self.assertIsNone(result["model"])
        self.assertEqual(receipt["model_identity_qualification"], "NOT_OBSERVED")
        self.assertFalse(receipt["saas_delivery_observed"])
        self.assertFalse(receipt["model_inference_observed"])
        payload = request.call_args.args[2]
        self.assertEqual(payload["message"], "  Żółć\n")
        wire = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        self.assertEqual(receipt["request_payload_sha256"], sha256(wire).hexdigest())
        self.assertNotIn("local-only", json.dumps(receipt))

    def test_gateway_reported_identity_is_qualified_and_does_not_prove_saas(self):
        reply = {"answer": "Jestem inny niż metadane.", "route": "LOCAL_REASONING", "id": "request-1",
                 "provider_provenance": {"model": "observed-local-id", "provider": "LOCAL"}}
        with patch.object(self.bridge, "_request", return_value=reply):
            result = self.bridge.invoke_model({"message": "Pytanie"})
        receipt = result["runtime_model_receipt"]
        self.assertEqual(result["model"], "observed-local-id")
        self.assertEqual(receipt["upstream_model_source"], "PROVIDER_PROVENANCE_MODEL")
        self.assertEqual(receipt["model_identity_qualification"], "UPSTREAM_REPORTED_NOT_INDEPENDENTLY_ATTESTED")
        self.assertEqual(receipt["upstream_reported_route"], "LOCAL_REASONING")
        self.assertEqual(receipt["upstream_request_id"], "request-1")
        self.assertFalse(receipt["saas_delivery_observed"])

    def test_malformed_provenance_is_not_a_model_name_or_server_crash(self):
        for provenance in ("GPT-4", [], {"model": {"name": "bad"}}, {"model": "bad\nname"}):
            with self.subTest(provenance=provenance), patch.object(self.bridge, "_request", return_value={"answer": "proposal", "provider_provenance": provenance}):
                result = self.bridge.invoke_model({"message": "Pytanie"})
                self.assertIsNone(result["model"])
                if not isinstance(provenance, dict):
                    self.assertFalse(result["model_inference_observed"])

    def test_no_final_text_keeps_request_receipt_without_fabricating_answer(self):
        with patch.object(self.bridge, "_request", side_effect=[{"data": [{"id": "local-a"}]},
                {"id": "request-2", "model": "local-a", "choices": [{"message": {"content": None}, "finish_reason": "length"}]}]):
            result = self.bridge.invoke_model({"provider": "local_model", "model": "local-a", "message": "Pytanie"})
        self.assertEqual(result["status"], "NO_FINAL_TEXT")
        self.assertEqual(result["answer"], "")
        receipt = result["runtime_model_receipt"]
        self.assertEqual(receipt["requested_model"], "local-a")
        self.assertEqual(receipt["upstream_model"], "local-a")
        self.assertEqual(receipt["endpoint"], "http://127.0.0.1:8772/v1/chat/completions")
        self.assertFalse(receipt["saas_delivery_observed"])

    def test_local_requested_id_cannot_substitute_for_missing_upstream_identity(self):
        with patch.object(self.bridge, "_request", side_effect=[{"data": [{"id": "local-a"}]},
                {"choices": [{"message": {"content": "Jestem GPT-4"}}]}]):
            result = self.bridge.invoke_model({"provider": "local_model", "model": "local-a", "message": "Pytanie"})
        receipt = result["runtime_model_receipt"]
        self.assertEqual(receipt["requested_model"], "local-a")
        self.assertIsNone(receipt["upstream_model"])
        self.assertEqual(receipt["upstream_model_source"], "NOT_REPORTED")

    def test_concurrent_origin_edit_after_discovery_prevents_model_post(self):
        original = self.bridge._request
        calls = []

        def discovery_then_edit(service, path, *args, **kwargs):
            calls.append(path)
            if path == "/v1/models":
                self.bridge.configure({"local_model_url": "http://127.0.0.1:18772"})
                return {"data": [{"id": "local-a"}]}
            return original(service, path, *args, **kwargs)

        with patch.object(self.bridge, "_request", side_effect=discovery_then_edit), self.assertRaisesRegex(RuntimeBridgeError, "BINDING_CHANGED_NO_RESEND"):
            self.bridge.invoke_model({"provider": "local_model", "model": "local-a", "message": "Pytanie"})
        self.assertEqual(calls, ["/v1/models", "/v1/chat/completions"])

    def test_renderer_configuration_digest_rejects_edit_before_request_admission(self):
        configuration = self.bridge.configuration()
        self.assertEqual(configuration["binding_digest"], self.bridge.binding()["binding_digest"])
        self.assertNotIn("token_file", json.dumps(configuration))
        broker = RoutingBroker(self.bridge.workspace)
        broker._runtime_owner = self.bridge
        self.bridge.configure({"gateway_url": "http://127.0.0.1:18780"})
        with patch.object(self.bridge, "_request", side_effect=AssertionError("No network after stale pin")), self.assertRaisesRegex(RuntimeBridgeError, "BINDING_CHANGED_NO_RESEND"):
            broker._runtime("model.invoke", {"provider": "gateway", "message": "private history",
                "history": [{"role": "user", "content": "private old endpoint context"}],
                "_expected_runtime_binding_digest": configuration["binding_digest"]})

    def test_valid_renderer_configuration_digest_is_removed_before_typed_invoke(self):
        broker = RoutingBroker(self.bridge.workspace)
        broker._runtime_owner = self.bridge
        with patch.object(self.bridge, "_request", return_value={"answer": "proposal"}):
            result = broker._runtime("model.invoke", {"provider": "gateway", "message": "Pytanie",
                "_expected_runtime_binding_digest": self.bridge.configuration()["binding_digest"]})
        self.assertEqual(result["status"], "COMPLETED")
        self.assertFalse(result["runtime_model_receipt"]["saas_delivery_observed"])

