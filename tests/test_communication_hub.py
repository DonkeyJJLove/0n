"""Durable routing tests; fixtures never attest a real SaaS/browser session."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from lion_studio.communication_hub import CommunicationHub, _safe_error
from lion_studio.communication_profiles import digest
from lion_studio.communication_workers import WorkerAdapters, SCHEMA


class Owner:
    def __init__(self):
        self.calls = []
        self.lock = threading.Lock()
        self.binding_digest = "a" * 64
        self.chat_body = None
        self.chat_error = False
        self.bridge_status = "SCOPED_DISPATCH_READY"
        self.answer = None
        self.event_epoch = 2
        self.candidate_changes = {}
        self.request_changes = {}
        self.dispatch_status = "BOUND_SENT"
        self.local_status = "COMPLETED"
        self.internal_status = "VALID"
        self.local_barrier = None

    def __call__(self, operation, args):
        with self.lock:
            self.calls.append((operation, deepcopy(args)))
        if operation == "runtime.binding":
            return {"schema": "lion.studio-runtime-binding/v1", "binding_digest": self.binding_digest, "gateway_url": "http://127.0.0.1:8780", "local_model_url": "http://127.0.0.1:8772", "enabled": True}
        if operation == "runtime.lpcl.template":
            source = "CONTROL_LANGUAGE=LPCL/1.2\nMISSION_ID=FIXTURE"
            return {"source": source, "source_digest": sha256(source.encode()).hexdigest(), "source_ref": "fixture:actual-template", "dialect": "LPCL_PANEL_1_2"}
        if operation == "runtime.model.invoke":
            if self.local_barrier:
                self.local_barrier.wait(timeout=3)
            return {"status": self.local_status, "answer": "local proposal" if self.local_status == "COMPLETED" else "", "authority_effect": "NONE", "proposal_only": True}
        if operation == "model.validate":
            return {"status": self.internal_status}
        if operation == "runtime.conversations.create":
            return {"conversation_id": "cv-r9"}
        if operation == "runtime.conversations.chat":
            self.chat_body = deepcopy(args)
            if self.chat_error:
                raise TimeoutError("fixture possibly accepted, no retry")
            return {"conversation_id": "cv-r9", "binding_epoch": 2, "correlation_id": "corr-r9", "client_request_id": args["client_request_id"], "status": "SAAS_QUEUED", "state": "SAAS_QUEUED"}
        if operation == "runtime.conversations.messages":
            if self.chat_body is None:
                return {"conversation_id": "cv-r9", "messages": []}
            row = {"conversation_id": "cv-r9", "message_id": "msg-user-r9", "role": "USER", "lane_id": "lane-saas", "binding_epoch": 2, "correlation_id": "corr-r9", "context_digest": "1" * 64,
                   "content": self.chat_body["message"], "metadata": {"client_request_id": self.chat_body["client_request_id"], "request_route": "SAAS", "request_leg": "SAAS", "shared_context_digest": "2" * 64}}
            row.update(self.request_changes)
            return {"conversation_id": "cv-r9", "messages": [row]}
        if operation == "runtime.conversations.events":
            event = {"state": "DELIVERED", "provider": "SAAS", "conversation_id": "cv-r9", "binding_epoch": self.event_epoch, "correlation_id": "corr-r9", "lane_id": "lane-saas", "request_message_id": "msg-user-r9", "response_message_id": "msg-answer-r9", "event_id": "evt-r9",
                     "response_message": {"message_id": "msg-answer-r9", "role": "ASSISTANT", "content": self.answer}}
            return {"conversation_id": "cv-r9", "binding_epoch": self.event_epoch, "events": [event] if self.answer else [], "next_cursor": 1}
        if operation == "runtime.conversations.browser-status":
            return {"status": self.bridge_status}
        if operation == "runtime.conversations.dispatch-candidates":
            wrong = {"request_id": "saas-other", "conversation_id": "cv-r9", "request_message_id": "msg-other", "binding_epoch": 2, "lane_id": "lane-saas", "context_digest": "1" * 64, "shared_context_digest": "2" * 64, "projection_digest": "3" * 64}
            exact = {**wrong, "request_id": "saas-r9", "request_message_id": "msg-user-r9", **self.candidate_changes}
            return {"candidates": [wrong, exact]}
        if operation == "runtime.conversations.dispatch":
            if self.dispatch_status in ("WAITING_TURN_READY", "WAITING_TRANSPORT_SLOT"):
                return {"status": self.dispatch_status, "attempt_admitted": False, "external_send_count": 0}
            return {"status": self.dispatch_status}
        raise ValueError("UNEXPECTED_FIXTURE_OPERATION " + operation)

    def count(self, op):
        return sum(operation == op for operation, _ in self.calls)


class CommunicationHubTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name)
        self.owner = Owner()
        self.hub = CommunicationHub(self.workspace, self.owner)

    def tearDown(self):
        self.tmp.cleanup()

    def body(self, kind="MODEL", route="LOCAL", request_id="request-1"):
        leg = {"leg_id": "leg-1", "kind": kind}
        if kind in ("MODEL", "DRONE", "LPCL"):
            leg["route"] = route
        else:
            leg["capability"] = "communication.inspect"
        return {"request_id": request_id, "source": {"artifact_id": "urn:0n:studio:operator", "revision": 1, "port": "communication"}, "message": "Opisz zależności 0!n.", "context": {"source": "Żółć"}, "legs": [leg]}

    def run_plan(self, body):
        plan = self.hub.plan(body)
        return self.hub.execute(plan["request_id"], plan["plan_digest"])

    def test_local_is_actual_injected_inference_and_durable_idempotent(self):
        body = self.body()
        plan = self.hub.plan(body)
        self.assertEqual(self.owner.count("runtime.model.invoke"), 0)
        prompt = plan["plan"]["legs"][0]
        self.assertEqual(prompt["sent_bytes_sha256"], sha256(prompt["compiled_message"].encode()).hexdigest())
        run = self.hub.execute(plan["request_id"], plan["plan_digest"])
        self.assertEqual(run["status"], "COMPLETED")
        self.assertEqual(run["legs"][0]["answer"], "local proposal")
        restored = CommunicationHub(self.workspace, self.owner)
        replay = restored.execute(plan["request_id"], plan["plan_digest"])
        self.assertEqual(replay["legs"][0]["answer"], "local proposal")
        self.assertEqual(self.owner.count("runtime.model.invoke"), 1)
        self.assertEqual(self.hub.plan(body)["plan_digest"], plan["plan_digest"])
        self.assertTrue((self.workspace / "studio.sqlite3").exists())
        self.assertEqual(list(self.workspace.glob("*.sqlite3")), [self.workspace / "studio.sqlite3"])

    def test_request_identity_collision_rejected_before_any_send(self):
        self.hub.plan(self.body())
        body = self.body(); body["message"] = "Changed"
        with self.assertRaisesRegex(ValueError, "CONTENT_COLLISION"):
            self.hub.plan(body)
        self.assertEqual(self.owner.count("runtime.model.invoke"), 0)

    def test_status_recovers_original_task_from_one_durable_request_without_sending(self):
        body = self.body(route="SAAS")
        body["message"] = "  Zadanie operatora.\n  "
        body["output_language"] = "pl"
        planned = self.hub.plan(body)
        before = deepcopy(self.owner.calls)
        restored = CommunicationHub(self.workspace, self.owner).status(planned["request_id"])
        self.assertEqual(restored["request_summary"], {"message": body["message"], "output_language": "pl"})
        self.assertEqual(restored["legs"][0]["status"], "PLANNED")
        self.assertEqual(self.owner.calls, before)
        self.assertNotIn("context", restored["request_summary"])

    def test_message_bytes_digest_matches_trimmed_transport_field_without_changing_raw_objective(self):
        body = self.body(route="SAAS")
        body["message"] = "Opisz zależności.\n  \t"
        plan = self.hub.plan(body)
        leg = plan["plan"]["legs"][0]
        self.assertEqual(plan["plan"]["message"], body["message"])
        self.assertEqual(leg["compiled_message"], leg["compiled_message"].strip())
        self.assertTrue(leg["compiled_message"].endswith("Opisz zależności."))
        self.assertEqual(leg["sent_bytes_scope"], "COMPILED_MESSAGE_UTF8_ONLY_NOT_HTTP_BODY_OR_BROWSER_CONTEXT")
        self.hub.execute(plan["request_id"], plan["plan_digest"])
        sent_field = self.owner.chat_body["message"].strip()
        self.assertEqual(leg["sent_bytes_sha256"], sha256(sent_field.encode("utf-8")).hexdigest())
        self.assertEqual(leg["prompt_digest"], digest(sent_field))

    def test_wrong_plan_digest_rejected(self):
        plan = self.hub.plan(self.body())
        with self.assertRaisesRegex(ValueError, "EXECUTE_PLAN_DIGEST"):
            self.hub.execute(plan["request_id"], "0" * 64)

    def test_actual_parallel_execution_and_no_duplicate_concurrent_admission(self):
        self.owner.local_barrier = threading.Barrier(2)
        body = self.body(); body["legs"].append({"leg_id": "leg-2", "kind": "MODEL", "route": "LOCAL"})
        plan = self.hub.plan(body)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.hub.execute(plan["request_id"], plan["plan_digest"]), range(2)))
        run = self.hub.status(plan["request_id"])
        self.assertEqual(run["status"], "COMPLETED")
        self.assertEqual(len(run["aggregation"]["successful_legs"]), 2)
        self.assertEqual(self.owner.count("runtime.model.invoke"), 2)

    def test_source_address_is_declared_not_authority(self):
        plan = self.hub.plan(self.body())
        self.assertEqual(plan["plan"]["address_qualification"], "DECLARED_ADDRESS_NOT_VERIFIED_OWNERSHIP")
        self.assertEqual(plan["plan"]["source"]["revision"], "1")
        self.assertEqual(plan["plan"]["semantic9d"]["qualification"], "CANDIDATE_SEMANTIC_PROJECTION")
        self.assertEqual(set(plan["plan"]["semantic9d"]["axes"]), set("TSREIFAPD"))

    def test_drone_uses_exact_versioned_prompt_not_worker(self):
        body = self.body("DRONE")
        plan = self.hub.plan(body)
        leg = plan["plan"]["legs"][0]
        self.assertEqual(leg["profile_ref"], "drone.architect@1")
        self.assertIn(leg["profile"]["instructions"], leg["compiled_message"])
        self.assertNotIn("worker_ref", leg)

    def test_prompt_profile_immutable_and_custom_revision_usable(self):
        profile = {"id": "drone.custom", "revision": 1, "title": "Własny", "purpose": "DRONE", "instructions": "Znajdź kontrprzykład."}
        saved = self.hub.save_profile(profile)
        self.assertEqual(saved["profile_ref"], "drone.custom@1")
        changed = {**profile, "instructions": "Inna instrukcja"}
        with self.assertRaisesRegex(ValueError, "IMMUTABLE"):
            self.hub.save_profile(changed)
        changed["revision"] = 2
        self.hub.save_profile(changed)
        body = self.body("DRONE"); body["legs"][0]["profile_ref"] = "drone.custom@2"
        self.assertIn("Inna instrukcja", self.hub.plan(body)["plan"]["legs"][0]["compiled_message"])

    def test_lpcl_uses_real_injected_template_and_never_registers(self):
        body = self.body("LPCL", "SAAS")
        plan = self.hub.plan(body)
        leg = plan["plan"]["legs"][0]
        self.assertIn("CONTROL_LANGUAGE=LPCL/1.2", leg["compiled_message"])
        self.assertEqual(leg["lpcl_template"]["source_ref"], "fixture:actual-template")
        self.assertEqual(self.hub.plan(body)["plan_digest"], plan["plan_digest"])
        run = self.hub.execute(plan["request_id"], plan["plan_digest"])
        self.assertTrue(run["legs"][0]["proposal_only"])
        self.assertEqual(self.owner.count("runtime.lpcl.register"), 0)

    def test_local_lpcl_and_profile_purpose_mismatch_rejected(self):
        with self.assertRaisesRegex(ValueError, "LPCL_REQUIRES_SAAS"):
            self.hub.plan(self.body("LPCL"))
        body = self.body("DRONE"); body["legs"][0]["profile_ref"] = "lpcl.proposer@1"
        with self.assertRaisesRegex(ValueError, "PURPOSE_MISMATCH"):
            self.hub.plan(body)

    def test_saas_submits_and_dispatches_only_own_bound_message_once(self):
        run = self.run_plan(self.body(route="SAAS"))
        self.assertEqual(run["status"], "PENDING")
        self.assertEqual(run["legs"][0]["status"], "TRANSPORT_ATTEMPTED")
        calls = [args for op, args in self.owner.calls if op == "runtime.conversations.dispatch"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["request_id"], "saas-r9")
        self.assertEqual(calls[0]["request_message_id"], "msg-user-r9")
        self.hub.execute(run["request_id"], run["plan_digest"])
        self.hub.status(run["request_id"], refresh=True)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)

    def test_only_exact_delivery_event_can_complete_saas(self):
        run = self.run_plan(self.body(route="SAAS"))
        self.owner.answer = "SaaS proposal"
        self.owner.event_epoch = 1
        still = self.hub.status(run["request_id"], refresh=True)
        self.assertEqual(still["status"], "PENDING")
        self.owner.event_epoch = 2
        completed = self.hub.status(run["request_id"], refresh=True)
        self.assertEqual(completed["status"], "COMPLETED")
        self.assertEqual(completed["legs"][0]["answer"], "SaaS proposal")
        self.assertEqual(completed["legs"][0]["response_ref"]["provider"], "SAAS")

    def test_wrong_candidate_never_causes_other_request_send(self):
        self.owner.candidate_changes = {"request_message_id": "msg-other"}
        run = self.run_plan(self.body(route="SAAS"))
        self.assertEqual(run["legs"][0]["status"], "CANONICAL_QUEUED")
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 0)

    def test_saas_uncertain_post_never_resent_even_after_restart(self):
        self.owner.chat_error = True
        run = self.run_plan(self.body(route="SAAS"))
        self.assertEqual(run["legs"][0]["status"], "SUBMISSION_UNCONFIRMED")
        restored = CommunicationHub(self.workspace, self.owner)
        restored.execute(run["request_id"], run["plan_digest"])
        restored.status(run["request_id"], refresh=True)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 0)

    def test_missing_session_refresh_never_dispatches_but_explicit_execution_can_continue(self):
        self.owner.bridge_status = "UNAVAILABLE"
        run = self.run_plan(self.body(route="SAAS"))
        self.assertEqual(run["legs"][0]["status"], "WAITING_SESSION")
        self.owner.bridge_status = "SCOPED_DISPATCH_READY"
        self.hub.status(run["request_id"], refresh=True)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 0)
        self.hub.execute(run["request_id"], run["plan_digest"])
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 0)
        resumed = self.hub.transport(run["request_id"], run["plan_digest"], "leg-1")
        self.assertEqual(resumed["legs"][0]["status"], "TRANSPORT_ATTEMPTED")
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)

    def test_proven_no_attempt_turn_wait_can_explicitly_continue(self):
        self.owner.dispatch_status = "WAITING_TURN_READY"
        run = self.run_plan(self.body(route="SAAS"))
        self.assertFalse(run["legs"][0]["transport_attempt_admitted"])
        self.owner.dispatch_status = "BOUND_SENT"
        self.hub.transport(run["request_id"], run["plan_digest"], "leg-1")
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 2)

    def test_uncertain_dispatch_never_retries(self):
        self.owner.dispatch_status = "DISPATCH_UNCONFIRMED"
        run = self.run_plan(self.body(route="SAAS"))
        self.hub.execute(run["request_id"], run["plan_digest"])
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)

    def test_proven_no_attempt_browser_backpressure_retains_exact_continuation(self):
        self.owner.dispatch_status = "WAITING_TRANSPORT_SLOT"
        run = self.run_plan(self.body(route="SAAS"))
        self.assertEqual(run["legs"][0]["status"], "WAITING_TRANSPORT_SLOT")
        self.assertTrue(run["legs"][0]["can_dispatch"])
        self.owner.dispatch_status = "BOUND_SENT"
        resumed = self.hub.transport(run["request_id"], run["plan_digest"], "leg-1")
        self.assertEqual(resumed["legs"][0]["status"], "TRANSPORT_ATTEMPTED")
        self.assertFalse(resumed["legs"][0]["can_dispatch"])
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        with self.assertRaisesRegex(ValueError, "PROVEN_NO_ATTEMPT"):
            self.hub.transport(run["request_id"], run["plan_digest"], "leg-1")

    def test_reconciliation_paginates_beyond_500_events_and_persists_local_cursor(self):
        run = self.run_plan(self.body(route="SAAS"))
        self.owner.answer = "Late answer"
        original = self.hub.invoke
        pages = []
        def paginated(operation, args):
            if operation != "runtime.conversations.events":
                return original(operation, args)
            after = args["after"]
            pages.append(after)
            if after < 5000:
                return {"conversation_id": "cv-r9", "binding_epoch": 2, "next_cursor": after + 500,
                        "events": [{"state": "QUEUED", "sequence": after + i + 1} for i in range(500)]}
            value = original(operation, args)
            value["next_cursor"] = 5001
            return value
        self.hub.invoke = paginated
        first = self.hub.status(run["request_id"], refresh=True)
        self.assertEqual(first["status"], "PENDING")
        self.assertEqual(first["legs"][0]["event_cursor"], 5000)
        second = self.hub.status(run["request_id"], refresh=True)
        self.assertEqual(second["status"], "COMPLETED")
        self.assertEqual(second["legs"][0]["answer"], "Late answer")
        self.assertEqual(pages, list(range(0, 5001, 500)))
        self.assertEqual(self.owner.count("runtime.conversations.cursor"), 0)

    def test_concurrent_answer_observation_cannot_be_overwritten_by_transport_receipt(self):
        original = self.hub.invoke
        def answer_before_transport_returns(operation, args):
            if operation == "runtime.conversations.dispatch":
                self.owner.answer = "Already observed answer"
                observed = self.hub.status("request-1", refresh=True)
                self.assertEqual(observed["status"], "COMPLETED")
            return original(operation, args)
        self.hub.invoke = answer_before_transport_returns
        run = self.run_plan(self.body(route="SAAS"))
        self.assertEqual(run["status"], "COMPLETED")
        self.assertEqual(run["legs"][0]["answer"], "Already observed answer")

    def test_model_request_carries_expected_config_digest_and_atomic_guard_refusal(self):
        original = self.hub.invoke
        seen = []
        def guarded(operation, args):
            if operation == "runtime.model.invoke":
                seen.append(args["_expected_runtime_binding_digest"])
                raise ValueError("RUNTIME_BINDING_CHANGED_NO_RESEND")
            return original(operation, args)
        self.hub.invoke = guarded
        run = self.run_plan(self.body())
        self.assertEqual(seen, ["a" * 64])
        self.assertEqual(run["legs"][0]["status"], "RUNTIME_BINDING_CHANGED_NO_RESEND")
        self.assertEqual(self.owner.count("runtime.model.invoke"), 0)

    def test_allowlisted_diagnostic_preserves_provider_but_redacts_all_detail(self):
        secret = "secret-token-and-C:\\private\\credentials.txt"
        for message, code, provider in (
            ("RUNTIME_UNAVAILABLE:local_model:" + secret, "RUNTIME_UNAVAILABLE", "local_model"),
            ("RUNTIME_HTTP_503:gateway:" + secret, "RUNTIME_HTTP_503", "gateway"),
            ("WORKER_RESULT_DIGEST:" + secret, "WORKER_RESULT_DIGEST", None),
            ("COMMUNICATION_RECONCILIATION_EPOCH:" + secret, "COMMUNICATION_RECONCILIATION_EPOCH", None),
            ("RUNTIME_UNAVAILABLE:" + secret, "RUNTIME_UNAVAILABLE", None),
            ("UNTRUSTED_PROVIDER_" + secret, "COMMUNICATION_PROVIDER_ERROR", None),
        ):
            safe = _safe_error(ValueError(message))
            self.assertEqual(safe["code"], code)
            self.assertEqual(safe.get("provider"), provider)
            self.assertNotIn(secret, json.dumps(safe))

    def test_known_local_preflight_refusal_failed_without_retry(self):
        original = self.hub.invoke
        def refused(operation, args):
            if operation == "runtime.model.invoke":
                raise ValueError("RUNTIME_MODEL_SELECTION_REQUIRES_OBSERVED_MODEL_ID:private-model-detail")
            return original(operation, args)
        self.hub.invoke = refused
        run = self.run_plan(self.body())
        self.assertEqual(run["status"], "FAILED")
        self.assertEqual(run["legs"][0]["status"], "FAILED")
        self.assertEqual(run["legs"][0]["error"]["code"], "RUNTIME_MODEL_SELECTION_REQUIRES_OBSERVED_MODEL_ID")
        self.assertNotIn("private-model-detail", json.dumps(run))
        self.hub.execute(run["request_id"], run["plan_digest"])
        self.assertEqual(self.owner.count("runtime.model.invoke"), 0)

    def test_unavailable_local_and_saas_network_outcomes_remain_uncertain(self):
        original = self.hub.invoke
        def unavailable(operation, args):
            if operation == "runtime.model.invoke":
                raise ValueError("RUNTIME_UNAVAILABLE:local_model:private-network-detail")
            if operation == "runtime.conversations.chat":
                original(operation, args)  # accepted upstream before lost reply
                raise ValueError("RUNTIME_UNAVAILABLE:gateway:private-network-detail")
            return original(operation, args)
        self.hub.invoke = unavailable
        local = self.run_plan(self.body())
        saas = self.run_plan(self.body(route="SAAS", request_id="request-saas"))
        for run, provider in ((local, "local_model"), (saas, "gateway")):
            self.assertEqual(run["legs"][0]["status"], "SUBMISSION_UNCONFIRMED")
            self.assertEqual(run["legs"][0]["error"], {"code": "RUNTIME_UNAVAILABLE", "type": "ValueError", "provider": provider})
            self.assertNotIn("private-network-detail", json.dumps(run))
            self.hub.execute(run["request_id"], run["plan_digest"])
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 0)

    def test_internal_validation_exception_is_failed_and_secret_is_not_retained(self):
        original = self.hub.invoke
        def invalid(operation, args):
            if operation == "model.validate":
                raise ValueError("bad-source /private/context/source.py secret-token")
            return original(operation, args)
        self.hub.invoke = invalid
        body = self.body("INTERNAL"); body["legs"][0].update(capability="model.validate", arguments={"project": {}})
        run = self.run_plan(body)
        self.assertEqual(run["status"], "FAILED")
        self.assertEqual(run["legs"][0]["status"], "FAILED")
        self.assertEqual(run["legs"][0]["error"]["code"], "COMMUNICATION_PROVIDER_ERROR")
        self.assertNotIn("secret-token", json.dumps(run))

    def test_failed_internal_routing_receipt_never_becomes_completed(self):
        original = self.hub.invoke
        def failed_receipt(operation, args):
            if operation == "model.simulate":
                return {"status": "STEP_LIMIT", "routing_receipt": {"status": "FAILED"}}
            return original(operation, args)
        self.hub.invoke = failed_receipt
        body = self.body("INTERNAL"); body["legs"][0].update(capability="model.simulate", arguments={"project": {}})
        run = self.run_plan(body)
        self.assertEqual(run["status"], "FAILED")
        self.assertEqual(run["legs"][0]["provider_outcome"], "STEP_LIMIT")

    def test_config_change_blocks_execution_and_cross_origin_reconciliation(self):
        plan = self.hub.plan(self.body())
        self.owner.binding_digest = "b" * 64
        run = self.hub.execute(plan["request_id"], plan["plan_digest"])
        self.assertEqual(run["legs"][0]["status"], "RUNTIME_BINDING_CHANGED_NO_RESEND")
        self.assertEqual(self.owner.count("runtime.model.invoke"), 0)
        self.owner.binding_digest = "a" * 64
        run2 = self.run_plan(self.body(route="SAAS", request_id="req-2"))
        self.owner.answer = "Answer from another origin"
        self.owner.binding_digest = "c" * 64
        observed = self.hub.status(run2["request_id"], refresh=True)
        self.assertEqual(observed["legs"][0]["status"], "RUNTIME_BINDING_CHANGED_NO_RESEND")
        self.assertNotIn("answer", observed["legs"][0])

    def test_invalid_internal_result_not_success_and_only_readonly_registry_exposed(self):
        self.owner.internal_status = "INVALID"
        body = self.body("INTERNAL"); body["legs"][0].update(capability="model.validate", arguments={"project": {}})
        run = self.run_plan(body)
        self.assertEqual(run["status"], "FAILED")
        self.assertEqual(run["legs"][0]["transport_status"], "RETURNED")
        bad = self.body("INTERNAL", request_id="req-other"); bad["legs"][0]["capability"] = "source.delete"
        with self.assertRaisesRegex(ValueError, "NOT_BOUND"):
            self.hub.plan(bad)

    def test_local_unavailable_not_no_final_text(self):
        self.owner.local_status = "UNAVAILABLE"
        run = self.run_plan(self.body())
        self.assertEqual(run["status"], "FAILED")
        self.assertEqual(run["legs"][0]["status"], "FAILED")

    def test_first_success_retains_outstanding_legs_and_distinct_provenance(self):
        self.owner.bridge_status = "UNAVAILABLE"
        body = self.body(); body["aggregation"] = "FIRST_SUCCESS"
        body["legs"].append({"leg_id": "leg-saas", "kind": "MODEL", "route": "SAAS"})
        run = self.run_plan(body)
        self.assertEqual(run["status"], "PENDING")
        self.assertEqual(run["aggregation"]["status"], "SATISFIED")
        self.assertEqual(run["aggregation"]["selected_leg"], "leg-1")
        self.assertEqual(run["aggregation"]["outstanding_legs"], ["leg-saas"])

    def test_worker_missing_owner_not_fake_ready(self):
        body = self.body("WORKER"); body["legs"][0].update(worker_ref="docker.worker-1", capability="json.digest", arguments={"value": {"x": 1}})
        run = self.run_plan(body)
        self.assertEqual(run["status"], "FAILED")
        self.assertEqual(run["legs"][0]["status"], "NOT_CONFIGURED")
        self.assertEqual(self.hub.catalog()["worker_status"], "NOT_CONFIGURED")

    def test_oversize_prompt_and_illegal_semantic_authority_rejected_without_send(self):
        body = self.body(); body["context"] = {"large": "x" * 7900}
        with self.assertRaisesRegex(ValueError, "PROMPT_8000"):
            self.hub.plan(body)
        body = self.body(); body["semantic9d"] = {"axes": {key: None for key in "TSREIFAPD"}, "authority_effect": "ALLOW"}
        with self.assertRaisesRegex(ValueError, "CANNOT_AUTHORIZE"):
            self.hub.plan(body)
        self.assertEqual(self.owner.count("runtime.model.invoke"), 0)

    def test_unknown_fields_addresses_and_more_than_four_legs_rejected(self):
        for patch in ({"url": "http://evil.example"}, {"command": "docker exec arbitrary"}):
            body = self.body(); body.update(patch)
            with self.assertRaises(ValueError):
                self.hub.plan(body)
        body = self.body(); body["legs"] *= 5
        with self.assertRaises(ValueError):
            self.hub.plan(body)

    def test_modified_persisted_plan_digest_is_detected(self):
        self.hub.plan(self.body())
        with closing(sqlite3.connect(self.workspace / "studio.sqlite3")) as db, db:
            db.execute("UPDATE communication_requests SET document='{}'")
        with self.assertRaisesRegex(ValueError, "PLAN_DIGEST_MISMATCH"):
            self.hub.status("request-1")


class WorkerConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name)
        self.adapter = WorkerAdapters(self.workspace)

    def tearDown(self):
        self.tmp.cleanup()

    def config(self, origin="http://127.0.0.1:18900"):
        value = {"schema": SCHEMA, "workers": [{"worker_ref": "worker-1", "origin": origin, "contract_ref": SCHEMA, "capabilities": ["json.digest"]}]}
        (self.workspace / "communication-workers.json").write_text(json.dumps(value))
        return value

    def test_config_is_host_owned_and_pinned_not_reported_live(self):
        value = self.config()
        self.assertEqual(self.adapter.catalog()[0]["status"], "CONFIGURED_NOT_LIVE_ATTESTED")
        binding = self.adapter.binding("worker-1", "json.digest")
        value["workers"][0]["origin"] = "http://127.0.0.1:18901"
        (self.workspace / "communication-workers.json").write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "CHANGED_SINCE_PLAN"):
            self.adapter._binding(binding)

    def test_dns_public_urls_inline_credentials_and_effect_contracts_rejected(self):
        for origin in ("http://example.com:80", "http://8.8.8.8:80", "http://user:secret@127.0.0.1:80", "http://127.0.0.1:80/path", "http://169.254.169.254:80"):
            self.config(origin)
            with self.assertRaises(ValueError):
                self.adapter.catalog()
        value = self.config(); value["workers"][0]["command"] = "docker exec"
        (self.workspace / "communication-workers.json").write_text(json.dumps(value))
        with self.assertRaises(ValueError):
            self.adapter.catalog()

    def test_worker_receipt_exact_identity_effects_and_output_digest(self):
        row = self.config()["workers"][0]
        task = {"request_id": "compute-1", "payload_digest": "a" * 64, "payload": {"source": {"artifact_id": "artifact-a"}, "context_digest": "c" * 64}}
        value = {"schema": SCHEMA, "worker_ref": "worker-1", "request_id": task["request_id"], "payload_digest": task["payload_digest"], "status": "COMPLETED", "authority_effect": "NONE", "execution_effect": "NONE", "output": {"x": 1}, "output_digest": digest({"x": 1}), "task_digest": digest(task), "source": task["payload"]["source"], "context_digest": task["payload"]["context_digest"]}
        self.assertEqual(self.adapter._validate(value, row, task), value)
        for patch in ({"request_id": "other"}, {"authority_effect": "ALLOW"}, {"execution_effect": "CODE_CHANGE"}, {"output_digest": "b" * 64}):
            with self.assertRaises(ValueError):
                self.adapter._validate({**value, **patch}, row, task)


if __name__ == "__main__":
    unittest.main()
