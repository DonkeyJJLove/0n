"""Real HTTP regression for the canonical handler that rejected R9.1's hint.

The upstream schema/authentication here deliberately run before submit_chat.
The provider is a bounded recording fixture: no model or production MC calls.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import threading
import unittest


ENTRY = Path(__file__).resolve().parents[1] / "tools/runtime_gateway.py"
spec = importlib.util.spec_from_file_location("studio_gateway_http_r9_2", ENTRY)
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class GatewayHTTPTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.barrier = None
        owner = self

        def control(operation, arguments):
            value = {"operation": operation, "arguments": dict(arguments)}
            owner.calls.append(value)
            return value

        self.gateway = SimpleNamespace(control_provider=control)

        def submit(threads, gateway, cid, payload):
            if payload.get("message") == "explode":
                raise RuntimeError("UPSTREAM_FIXTURE_ERROR")
            if payload.get("message") == "parallel":
                owner.barrier.wait(timeout=5)
            operation = "local_probe" if payload["route"] == "LOCAL" else "saas_request"
            return gateway.control_provider(operation, {"question": cid, "authority_effect": "NONE"})

        self.module = SimpleNamespace(submit_chat=submit)

        def make_handler(gateway):
            class Handler(BaseHTTPRequestHandler):
                protocol_version = "HTTP/1.1"

                def log_message(self, *_):
                    pass

                def out(self, value, code=200):
                    raw = json.dumps(value).encode("utf-8")
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)

                def do_GET(self):
                    return self.out({"original_get": True})

                def do_POST(self):
                    # This order is the defect-revealing contract. The old
                    # wrapper stripped the extra key after this rejection.
                    raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                    if self.headers.get("Authorization") != "Bearer fixture":
                        return self.out({"error": "upstream authentication"}, 401)
                    try:
                        value = json.loads(raw)
                        allowed = {"message", "route", "client_request_id", "output_language", "synchronization_checkpoint_digest", "attachments"}
                        if type(value) is not dict or set(value) - allowed:
                            raise ValueError("model chat schema")
                        if not isinstance(value.get("message"), str) or value.get("route") not in ("LOCAL", "SAAS", "DUAL"):
                            raise ValueError("original request validation")
                        result = owner.module.submit_chat(None, gateway, self.path.split("/")[-2], value)
                        return self.out(result, 201)
                    except ValueError as exc:
                        return self.out({"error": str(exc)}, 400)
                    except RuntimeError as exc:
                        return self.out({"error": str(exc)}, 500)
            return Handler

        self.module.make_handler = make_handler
        adapter.install(self.module)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.module.make_handler(self.gateway))
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    @contextmanager
    def connection(self):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=8)
        try:
            yield conn
        finally:
            conn.close()

    def post(self, *, route="SAAS", extra=None, header=adapter.TRANSPORT, path="/api/conversations/cv-A/chat", message="hello", auth=True, conn=None):
        body = {"message": message, "route": route, "client_request_id": "fixture-request", **(extra or {})}
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = "Bearer fixture"
        if header is not None:
            headers[adapter.REQUEST_HEADER] = header
        if conn is None:
            with self.connection() as owned:
                return self.post(route=route, extra=extra, header=header, path=path, message=message, auth=auth, conn=owned)
        conn.request("POST", path, json.dumps(body), headers)
        response = conn.getresponse()
        return response.status, json.loads(response.read())

    def test_old_json_hint_is_rejected_before_submit_not_silently_accepted(self):
        status, result = self.post(header=None, extra={adapter.REQUEST_FIELD: adapter.TRANSPORT})
        self.assertEqual(status, 400)
        self.assertEqual(result["error"], "model chat schema")
        self.assertEqual(self.calls, [])

    def test_header_preserves_strict_body_and_forwards_scoped_provider_transport(self):
        for route in ("SAAS", "DUAL"):
            with self.subTest(route=route):
                status, result = self.post(route=route)
                self.assertEqual(status, 201)
                self.assertEqual(result["operation"], "saas_request")
                self.assertEqual(result["arguments"]["transport"], adapter.TRANSPORT)
                self.assertEqual(result["arguments"]["authority_effect"], "NONE")
        self.assertEqual(len(self.calls), 2)

    def test_unmarked_default_and_local_requests_are_unchanged(self):
        for route in ("SAAS", "LOCAL"):
            with self.subTest(route=route):
                status, result = self.post(route=route, header=None)
                self.assertEqual(status, 201)
                self.assertNotIn("transport", result["arguments"])
        self.assertEqual(self.calls[1]["operation"], "local_probe")

    def test_upstream_authentication_and_original_body_validation_remain_active(self):
        self.assertEqual(self.post(auth=False)[0], 401)
        self.assertEqual(self.post(extra={"unexpected": True})[0], 400)
        self.assertEqual(self.calls, [])

    def test_invalid_transport_and_wrong_path_do_not_reach_provider(self):
        for header, path in (("OTHER", "/api/conversations/cv-A/chat"),
                             (adapter.TRANSPORT, "/api/chat"),
                             (adapter.TRANSPORT, "/api/conversations/cv-A/chat/extra"),
                             (adapter.TRANSPORT, "/api/conversations/cv%2FA/chat")):
            with self.subTest(header=header, path=path):
                status, result = self.post(header=header, path=path)
                self.assertEqual(status, 400)
                self.assertEqual(result["error"], "STUDIO_TRANSPORT_SELECTION_INVALID")
        self.assertEqual(self.calls, [])

    def test_local_route_cannot_be_marked_as_saas(self):
        status, result = self.post(route="LOCAL")
        self.assertEqual(status, 400)
        self.assertEqual(result["error"], "STUDIO_TRANSPORT_SELECTION_INVALID")
        self.assertEqual(self.calls, [])

    def test_duplicate_transport_headers_are_rejected(self):
        with self.connection() as conn:
            raw = json.dumps({"message": "hello", "route": "SAAS"})
            conn.putrequest("POST", "/api/conversations/cv-A/chat")
            conn.putheader("Authorization", "Bearer fixture")
            conn.putheader("Content-Length", str(len(raw)))
            conn.putheader(adapter.REQUEST_HEADER, adapter.TRANSPORT)
            conn.putheader(adapter.REQUEST_HEADER, adapter.TRANSPORT)
            conn.endheaders(raw.encode())
            response = conn.getresponse()
            self.assertEqual(response.status, 400)
            self.assertEqual(json.loads(response.read())["error"], "STUDIO_TRANSPORT_SELECTION_INVALID")
        self.assertEqual(self.calls, [])

    def test_marked_and_unmarked_concurrent_calls_share_gateway_without_context_leakage(self):
        self.barrier = threading.Barrier(2)
        original_control = self.gateway.control_provider
        with ThreadPoolExecutor(max_workers=2) as pool:
            marked = pool.submit(self.post, message="parallel")
            ordinary = pool.submit(self.post, message="parallel", header=None)
            self.assertEqual(marked.result()[1]["arguments"]["transport"], adapter.TRANSPORT)
            self.assertNotIn("transport", ordinary.result()[1]["arguments"])
        self.assertIs(self.gateway.control_provider, original_control)

    def test_request_context_resets_on_same_http_worker_after_success_and_error(self):
        with self.connection() as conn:
            self.assertEqual(self.post(conn=conn)[0], 201)
            self.assertNotIn("transport", self.post(conn=conn, header=None)[1]["arguments"])
            self.assertEqual(self.post(conn=conn, message="explode")[0], 500)
            self.assertNotIn("transport", self.post(conn=conn, header=None)[1]["arguments"])
        self.assertIsNone(adapter._REQUEST_TRANSPORT.get())

    def test_capability_identifies_header_revision_without_claiming_model_readiness(self):
        with self.connection() as conn:
            conn.request("GET", "/api/studio/transport")
            response = conn.getresponse()
            value = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertEqual(value["request_header"], adapter.REQUEST_HEADER)
        self.assertIsNone(value["request_field"])
        self.assertEqual(value["adapter_revision"], "CANONICAL_HTTP_ENVELOPE_V4")
        self.assertEqual(value["http_body_contract"], "UPSTREAM_UNCHANGED")
        self.assertFalse(value["automatic_queue_dispatch"])
        self.assertFalse(value["global_mediator_heartbeat"])
        self.assertEqual(value["session_attestation"], "NOT_ASSERTED")


if __name__ == "__main__":
    unittest.main()
