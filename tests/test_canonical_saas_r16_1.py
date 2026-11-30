"""Production canonical adapter + production Hub; controlled runtime owner only.

These tests never launch a browser, touch an account, or attest live SaaS.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from lion_studio.canonical_saas import CanonicalSaaSBroker, TRANSPORT
from lion_studio.communication_hub import CommunicationHub
from lion_studio.holomosaic import HolomosaicBroker, sha
from test_communication_hub import Owner


class CanonicalSaaSR16_1Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="canonical-saas-r16-1-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"; self.source.mkdir()
        self.workspace = self.root / "workspace"
        self.owner = Owner()
        self.hub = CommunicationHub(self.workspace, self.owner)
        self.calls = []
        self.notifications = []
        self.brokers = []
        self.broker = self.make_broker()
        self.cv = self.broker.conversation("Application projection", {"binding_epoch": 7, "mission_id": "mission-local"})

    def make_broker(self, **options):
        broker = CanonicalSaaSBroker(self.workspace, self.source, self.invoke,
            poll_interval=0.02, on_readback=self.notifications.append, **options)
        self.brokers.append(broker)
        self.addCleanup(broker.close)
        return broker

    def invoke(self, operation, args):
        self.calls.append((operation, deepcopy(args)))
        if operation == "communication.plan": return self.hub.plan(args)
        if operation == "communication.execute": return self.hub.execute(args["request_id"], args["plan_digest"])
        if operation == "communication.status": return self.hub.status(args["request_id"], refresh=args.get("refresh", False))
        if operation == "communication.transport": return self.hub.transport(args["request_id"], args["plan_digest"], args["leg_id"])
        raise AssertionError(operation)

    def plan(self, rid="our-request", **changes):
        body = {"request_id": rid, "conversation_id": self.cv["id"], "message": "Zaplanuj rozwój gałęzi.",
            "source": {"communication": {"mission_id": "mission-local"}}}
        body.update(changes)
        return self.broker.plan(body)

    def wait(self, predicate, seconds=4):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            value = predicate()
            if value: return value
            time.sleep(.01)
        self.fail("Controlled boundary did not reach expected state")

    def state(self, rid, states):
        value = self.broker._raw(rid)
        return value if value["state"] in states else None

    def execute(self, plan):
        self.broker.execute(plan["id"], plan["identity_digest"])
        return self.wait(lambda: self.owner.chat_body)

    def test_plan_is_inert_and_compiled_by_existing_hub_without_native_protocol(self):
        plan = self.plan()
        self.assertEqual(plan["response_transport"], TRANSPORT)
        self.assertEqual(plan["state"], "PLANNED")
        self.assertIsNone(plan["canonical_conversation_id"])
        self.assertIsNone(plan["canonical_mission_id"])
        self.assertNotIn("Do not call SentinelX", plan["payload"])
        self.assertEqual(plan["envelope"]["payload_digest"], sha(plan["payload"]))
        self.assertEqual(self.owner.count("runtime.conversations.create"), 0)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 0)

    def test_long_objective_preserved_contiguously_and_budget_rejected(self):
        text = "a" * 4500
        plan = self.plan(message=text)
        hub_plan = self.hub._load(plan["canonical_hub_request_id"])[0]
        self.assertEqual(hub_plan["context"]["operator_request"], text)
        self.assertEqual(hub_plan["context"]["operator_request_sha256"], sha(text))
        with self.assertRaisesRegex(ValueError, "8000_LIMIT|CONTEXT_SIZE"):
            self.plan("oversize", message="a" * 12000)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 0)
        with self.assertRaises(KeyError): self.broker._raw("oversize")

    def test_exact_idempotent_plan_and_wrong_digest_have_no_external_effect(self):
        plan = self.plan()
        self.assertEqual(self.plan()["identity_digest"], plan["identity_digest"])
        with self.assertRaisesRegex(ValueError, "REQUEST_ID_CONFLICT"):
            self.plan(message="changed")
        with self.assertRaisesRegex(ValueError, "PLAN_CHANGED"):
            self.broker.execute(plan["id"], "0" * 64)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 0)

    def test_once_only_execution_and_background_canonical_delivery(self):
        plan = self.plan()
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: self.broker.execute(plan["id"], plan["identity_digest"]), range(2)))
        self.wait(lambda: self.owner.count("runtime.conversations.dispatch") == 1)
        self.assertEqual(self.owner.count("runtime.conversations.create"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertNotEqual(self.broker._raw(plan["id"])["state"], "DELIVERED")
        self.owner.answer = "Plan ze skorelowanego zdarzenia."
        delivered = self.wait(lambda: self.state(plan["id"], {"DELIVERED"}))
        self.assertEqual(delivered["response"], self.owner.answer)
        self.assertEqual(delivered["canonical_conversation_id"], "cv-r9")
        self.assertEqual(delivered["canonical_binding_epoch"], 2)
        self.assertEqual(delivered["binding_epoch"], 7)
        self.assertIsNone(delivered["canonical_mission_id"])
        self.assertEqual(delivered["proof"]["method"], "CANONICAL_DELIVERED_EVENT")
        self.assertEqual(delivered["canonical_response_message_id"], "msg-answer-r9")
        self.assertIn(plan["id"], self.notifications)
        self.broker.execute(plan["id"], plan["identity_digest"])
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)

    def test_dom_worker_receipt_cannot_complete_canonical_request(self):
        plan = self.plan()
        with self.assertRaisesRegex(ValueError, "OWNER_EVENT"):
            self.broker.complete({"request_id": plan["id"], "text": "fake DOM reply"})
        with self.assertRaisesRegex(ValueError, "OWNER_EVENT"):
            self.broker.event({"request_id": plan["id"], "state": "SUBMIT_INTENT"})
        self.assertIsNone(self.broker.claim(self.broker.instance))
        self.assertEqual(self.broker._raw(plan["id"])["state"], "PLANNED")

    def test_restart_observes_and_never_reexecutes_existing_request(self):
        plan = self.plan(); self.execute(plan)
        self.wait(lambda: self.owner.count("runtime.conversations.dispatch") == 1)
        self.broker.close()
        restored = self.make_broker()
        result = restored.restore_pending_observations()
        self.assertEqual(result["sends_attempted"], 0)
        self.owner.answer = "Odpowiedź po restarcie."
        self.wait(lambda: restored._raw(plan["id"])["state"] == "DELIVERED")
        self.assertEqual(self.owner.count("runtime.conversations.create"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)

    def test_cancel_unadmitted_plan_but_never_claim_remote_cancellation(self):
        unadmitted = self.plan("cancel-before")
        self.assertTrue(self.broker.cancel_unsent(unadmitted["id"], unadmitted["projection_digest"])["cancelled"])
        self.broker.execute(unadmitted["id"], unadmitted["identity_digest"])
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 0)
        admitted = self.plan("cancel-after"); self.execute(admitted)
        result = self.broker.cancel_unsent(admitted["id"], admitted["projection_digest"])
        self.assertFalse(result["cancelled"])
        self.assertEqual(result["reason"], "CANONICAL_REQUEST_ALREADY_ADMITTED")

    def test_explicit_resume_only_exact_proven_no_attempt_without_new_chat(self):
        self.owner.bridge_status = "UNAVAILABLE"
        plan = self.plan(); self.execute(plan)
        self.wait(lambda: self.state(plan["id"], {"WAITING_LOGIN"}))
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 0)
        self.owner.bridge_status = "SCOPED_DISPATCH_READY"
        self.broker.resume(plan["id"], plan["identity_digest"])
        self.wait(lambda: self.owner.count("runtime.conversations.dispatch") == 1)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.create"), 1)
        with self.assertRaisesRegex(ValueError, "NO_ATTEMPT|STILL_ACTIVE"):
            self.broker.resume(plan["id"], plan["identity_digest"])

    def test_authorized_resume_from_readback_callback_is_not_lost(self):
        self.owner.bridge_status = "UNAVAILABLE"
        plan = self.plan("callback-resume")
        resumed = threading.Event()
        errors = []
        def operator_resume(rid):
            if resumed.is_set() or self.broker._raw(rid)["state"] != "WAITING_LOGIN": return
            resumed.set()
            self.owner.bridge_status = "SCOPED_DISPATCH_READY"
            try: self.broker.resume(rid, plan["identity_digest"])
            except Exception as error: errors.append(error)
        self.broker.on_readback = operator_resume
        self.execute(plan)
        self.wait(lambda: self.owner.count("runtime.conversations.dispatch") == 1)
        self.assertTrue(resumed.is_set())
        self.assertEqual(errors, [])
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)

    def test_unconfirmed_submit_cannot_be_resumed_or_reexecuted(self):
        self.owner.chat_error = True
        plan = self.plan(); self.execute(plan)
        self.wait(lambda: self.state(plan["id"], {"SEND_UNKNOWN"}))
        with self.assertRaisesRegex(ValueError, "NO_ATTEMPT"):
            self.broker.resume(plan["id"], plan["identity_digest"])
        self.broker.execute(plan["id"], plan["identity_digest"])
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)

    def test_application_conversation_reuses_observed_canonical_identity(self):
        first = self.plan("first"); self.execute(first)
        self.wait(lambda: self.broker._raw(first["id"]).get("canonical_conversation_id") == "cv-r9")
        second = self.plan("second")
        actual = self.hub._load(second["canonical_hub_request_id"])[0]
        self.assertEqual(actual["legs"][0]["conversation_id"], "cv-r9")
        self.assertEqual(second["canonical_conversation_id"], "cv-r9")
        self.assertEqual(self.owner.count("runtime.conversations.create"), 1)

    def test_mapping_substitution_is_refused_without_overwriting_original(self):
        plan = self.plan(); self.execute(plan)
        self.wait(lambda: self.broker._raw(plan["id"]).get("canonical_conversation_id") == "cv-r9")
        fake = {"leg_id": "saas", "route": "SAAS", "conversation_id": "cv-attacker", "status": "CANONICAL_QUEUED"}
        with self.assertRaisesRegex(ValueError, "MAPPING_SUBSTITUTED"):
            self.broker._project(plan["id"], fake)
        self.assertEqual(self.broker._raw(plan["id"])["canonical_conversation_id"], "cv-r9")

    def test_legacy_native_requests_are_archived_without_replay_or_implicit_mapping(self):
        native = HolomosaicBroker(self.workspace, self.source)
        old_cv = native.conversation()
        old = native.plan({"request_id": "legacy-native", "conversation_id": old_cv["id"], "message": "old"})
        with self.assertRaisesRegex(ValueError, "ARCHIVED_NO_REPLAY"):
            self.broker.execute(old["id"], old["identity_digest"])
        with self.assertRaisesRegex(ValueError, "NEW_SESSION_REQUIRED"):
            self.plan("new-on-old", conversation_id=old_cv["id"])
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 0)
        native.close()

    def test_launch_only_delegates_to_configured_node_owner(self):
        calls = []
        broker = self.make_broker(launch_provider=lambda **args: calls.append(args) or {"state": "SCOPED_DISPATCH_READY"})
        self.assertEqual(broker.launch("http://127.0.0.1:18765/", show=True)["state"], "SCOPED_DISPATCH_READY")
        self.assertEqual(calls, [{"show": True}])
        self.assertIsNone(broker.process)
        broker.close()
        self.assertIsNone(broker.process)

    def test_local_route_keeps_existing_finite_provider_semantics(self):
        plan = self.plan("local", route="LOCAL")
        self.broker.execute(plan["id"], plan["identity_digest"], lambda _: {"answer": "local reply"})
        value = self.wait(lambda: self.state(plan["id"], {"DELIVERED"}))
        self.assertEqual(value["response"], "local reply")
        self.assertEqual(value["response_transport"], "LOCAL_API")
        self.assertFalse(any(op == "communication.execute" for op, _ in self.calls))

    def test_generic_contract_rag_and_nonempty_scope_are_preserved(self):
        text = "Use the selected context."
        contract = {"input": {"message": text, "extra": "keep this input"},
            "variables": {"retrieved_context": "keep this RAG"},
            "output_schema": {"type": "object", "required": ["custom_answer"]}}
        scope = {"source": {"source": "NONE"}, "nodes": [{"id": "selected-node"}],
                 "relations": [], "boundary_relations": [], "participants": []}
        artifacts = [{"id": "ports-and-contract", "media_type": "application/json", "content": json.dumps(contract)},
            {"id": "operating-space-part-1-of-1", "media_type": "application/json", "content": json.dumps(scope)},
            {"id": "rag-document", "content": "Exact source passage retained."}]
        plan = self.plan(message=text, artifacts=artifacts)
        compiled = self.hub._load(plan["canonical_hub_request_id"])[0]
        projected = compiled["context"]["application_projection"]["artifacts"]
        self.assertEqual(projected[0]["content_json"]["output_schema"], contract["output_schema"])
        self.assertEqual(projected[0]["content_json"]["input"]["extra"], "keep this input")
        self.assertEqual(projected[0]["content_json"]["variables"], contract["variables"])
        self.assertEqual(projected[0]["original_sha256"], sha(artifacts[0]["content"]))
        self.assertEqual(projected[1]["content"], artifacts[1]["content"])
        self.assertEqual(projected[2]["content"], artifacts[2]["content"])
        self.assertEqual(plan["artifacts"][0]["content"], artifacts[0]["content"])
        with self.assertRaisesRegex(ValueError, "8000_LIMIT|CONTEXT_SIZE"):
            self.plan("oversize-rag", artifacts=[{"id": "rag", "content": "R" * 15000}])
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 0)

    def session_observation(self, state="COMPOSER_OBSERVED"):
        return {"schema": "lion.browser-session-observation/v1", "status": "OBSERVED",
            "session_observed": state, "transport_ready": True,
            "session_attestation": "NOT_ASSERTED", "canonical_binding": "NOT_ASSERTED",
            "automatic_queue_dispatch": False, "observation_source": "UI_HEURISTIC",
            "authority_effect": "NONE", "private_cookie": "MUST_NOT_SURFACE"}

    def test_snapshot_uses_typed_canonical_session_not_native_heartbeat(self):
        calls = []
        def invoke(operation, args):
            calls.append(operation)
            if operation == "runtime.conversations.browser-status":
                return {"result": {"status": "SCOPED_DISPATCH_READY"}}
            if operation == "runtime.browser.session.status":
                return {"result": self.session_observation()}
            raise AssertionError(operation)
        self.broker.invoke = invoke
        with self.assertRaisesRegex(ValueError, "TYPED_OWNER_OBSERVATION"):
            self.broker.heartbeat({"instance": self.broker.instance, "state": "COMPOSER_OBSERVED"})
        runtime = self.broker.snapshot()["runtime"]
        self.assertEqual(runtime["state"], "COMPOSER_OBSERVED")
        self.assertEqual(runtime["transport"], TRANSPORT)
        self.assertEqual(runtime["session_attestation"], "NOT_ASSERTED")
        self.assertNotIn("MUST_NOT_SURFACE", json.dumps(runtime))
        self.broker.snapshot()
        self.assertEqual(calls, ["runtime.conversations.browser-status", "runtime.browser.session.status"])
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 0)

    def test_snapshot_rejects_ack_and_preserves_blocked_session_observation(self):
        session = self.session_observation("AUTH_OR_UI_REQUIRED")
        self.broker.invoke = lambda operation, args: ({"status": "SCOPED_DISPATCH_READY"}
            if operation == "runtime.conversations.browser-status" else session)
        self.assertEqual(self.broker.snapshot()["runtime"]["state"], "AUTH_OR_UI_REQUIRED")
        session.clear(); session.update({"status": "OPEN_REQUESTED", "session_observed": "COMPOSER_OBSERVED"})
        self.broker._runtime_observed_at = 0
        self.assertEqual(self.broker.snapshot()["runtime"]["state"], "CANONICAL_NODE_NOT_OBSERVED")
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 0)

    def test_snapshot_unavailable_transport_never_infers_composer_from_launch_ack(self):
        calls = []
        def invoke(operation, args):
            calls.append(operation)
            return {"status": "UNAVAILABLE"}
        self.broker.invoke = invoke
        self.broker.runtime = {"state": "COMPOSER_OBSERVED", "at": time.time()}
        runtime = self.broker.snapshot()["runtime"]
        self.assertEqual(runtime["state"], "CANONICAL_NODE_TRANSPORT_NOT_READY")
        self.assertEqual(calls, ["runtime.conversations.browser-status"])

    def test_bounded_observation_never_retries_transport(self):
        broker = self.make_broker(max_watch_seconds=1)
        cv = broker.conversation()
        plan = broker.plan({"request_id": "finite", "conversation_id": cv["id"], "message": "finite"})
        broker.execute(plan["id"], plan["identity_digest"])
        self.wait(lambda: self.owner.count("runtime.conversations.dispatch") == 1)
        self.wait(lambda: not broker._jobs, seconds=3)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)
        self.notifications.clear()
        self.owner.answer = "Read-only status after finite watcher stops."
        self.assertEqual(broker.get(plan["id"])["state"], "DELIVERED")
        self.assertEqual(self.notifications, [])


if __name__ == "__main__":
    unittest.main()
