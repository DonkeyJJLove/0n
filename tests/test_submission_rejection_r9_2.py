"""Known schema refusals are terminal observations, never a resend license."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from lion_studio.communication_hub import CommunicationHub
from lion_studio.runtime_bridge import RuntimeBridge, _canonical_chat_path
from lion_studio.workspace_db import connect_workspace
from test_communication_hub import Owner


class SubmissionRejectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.bridge = RuntimeBridge(self.workspace)
        self.bridge._conversation_journal()

    def legacy(self):
        return {"client_request_id": "client-legacy", "conversation_id": "conv-legacy", "route": "SAAS",
                "gateway_origin": "http://127.0.0.1:8780", "request_digest": "a" * 64, "created_at": "2026-10-18T18:25:31Z",
                "status": "SUBMISSION_UNCONFIRMED", "correlation_id": None, "accepted_result": None,
                "request": {"message": "Twój model?", "route": "SAAS", "studio_saas_transport": "CHATGPT_SENTINELX_MCP"},
                "error": "RUNTIME_HTTP_400:gateway:model chat schema"}

    def save(self, record):
        raw = json.dumps(record, ensure_ascii=False)
        with connect_workspace(self.workspace) as db:
            db.execute("INSERT INTO runtime_conversation_requests VALUES(?,?,?,?,?)",
                       (record["client_request_id"], record["conversation_id"], record["created_at"], raw, record["correlation_id"]))
        return raw

    def test_exact_legacy_rejection_is_read_only_projection_of_original_journal(self):
        record = self.legacy(); raw = self.save(record)
        result = self.bridge.conversations("pending", {"conversation_id": "conv-legacy", "client_request_id": "client-legacy"})
        proof = result["items"][0]["submission_observation"]
        self.assertFalse(proof["question_submitted"])
        self.assertTrue(proof["legacy_body_marker"])
        self.assertEqual(proof["stage"], "CANONICAL_HTTP_VALIDATION")
        self.assertEqual(result["items"][0]["status"], "SUBMISSION_UNCONFIRMED")
        with connect_workspace(self.workspace) as db:
            self.assertEqual(db.execute("SELECT document FROM runtime_conversation_requests").fetchone()[0], raw)

    def test_other_http_errors_acceptance_or_origin_never_acquire_no_submission_proof(self):
        for changed in ({"error": "RUNTIME_HTTP_400:gateway:provider already accepted"},
                        {"error": "RUNTIME_HTTP_400:gateway:model chat schema:private"},
                        {"correlation_id": "already-accepted"}, {"accepted_result": {}},
                        {"gateway_origin": "http://127.0.0.1:18780"},
                        {"request": {"message": "Twój model?", "route": "SAAS"}}):
            with self.subTest(changed=changed):
                self.assertIsNone(self.bridge._submission_rejection({**self.legacy(), **changed}))

    def test_exact_client_lookup_recovers_old_request_after_more_than_one_hundred_others(self):
        self.save(self.legacy())
        for index in range(105):
            self.save({**self.legacy(), "client_request_id": "other-" + str(index)})
        records = self.bridge.conversations("pending", {"conversation_id": "conv-legacy", "client_request_id": "client-legacy"})["items"]
        self.assertEqual([row["client_request_id"] for row in records], ["client-legacy"])

    def test_encoded_canonical_identifiers_are_supported_without_path_or_query_escape(self):
        self.assertTrue(_canonical_chat_path("/api/conversations/urn%3Aconversation-1/chat"))
        for path in ("/api/conversations/a%2Fb/chat", "/api/conversations/a/chat?token=private",
                     "/api/conversations/%FF/chat", "/api/chat"):
            with self.subTest(path=path):
                self.assertFalse(_canonical_chat_path(path))


class HubRejectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.owner = Owner()
        self.pending_records = []
        self.chat_error = "CANONICAL_CHAT_SCHEMA_REJECTED_NO_ADMISSION"

        def invoke(operation, arguments):
            if operation == "runtime.conversations.chat":
                self.owner.calls.append((operation, deepcopy(arguments)))
                raise ValueError(self.chat_error)
            if operation == "runtime.conversations.pending":
                self.owner.calls.append((operation, deepcopy(arguments)))
                return {"items": deepcopy(self.pending_records)}
            return self.owner(operation, arguments)

        self.hub = CommunicationHub(self.temp.name, invoke)

    def body(self):
        return {"request_id": "request-r92", "source": {"artifact_id": "urn:0n:studio:operator"},
                "message": "Twój model?", "legs": [{"leg_id": "model-saas", "kind": "MODEL", "route": "SAAS"}]}

    def test_typed_rejection_stops_pending_state_and_never_dispatches_or_reexecutes(self):
        plan = self.hub.plan(self.body())
        first = self.hub.execute(plan["request_id"], plan["plan_digest"])
        self.assertEqual(first["status"], "FAILED")
        self.assertEqual(first["legs"][0]["status"], "REJECTED_BEFORE_SUBMISSION")
        self.assertFalse(first["legs"][0]["submission_observation"]["question_submitted"])
        self.assertFalse(first["legs"][0]["can_dispatch"])
        calls = deepcopy(self.owner.calls)
        self.hub.execute(plan["request_id"], plan["plan_digest"])
        self.hub.status(plan["request_id"], refresh=True)
        self.assertEqual(self.owner.calls, calls)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 0)

    def test_legacy_400_is_classified_only_from_exact_typed_journal_evidence(self):
        self.chat_error = "RUNTIME_HTTP_400:gateway:model chat schema"
        plan = self.hub.plan(self.body()); leg = plan["plan"]["legs"][0]
        initial = self.hub.execute(plan["request_id"], plan["plan_digest"])
        self.assertEqual(initial["legs"][0]["status"], "SUBMISSION_UNCONFIRMED")
        self.pending_records = [{"conversation_id": "cv-r9", "client_request_id": leg["client_request_id"], "route": "SAAS",
            "request": {"message": leg["compiled_message"]}, "submission_observation": {
                "code": "CANONICAL_CHAT_SCHEMA_REJECTED_NO_ADMISSION", "stage": "CANONICAL_HTTP_VALIDATION",
                "outcome": "REJECTED_BEFORE_QUESTION_SUBMISSION", "question_submitted": False,
                "client_request_id": leg["client_request_id"], "conversation_id": "cv-r9"}}]
        observed = self.hub.status(plan["request_id"], refresh=True)
        self.assertEqual(observed["legs"][0]["status"], "REJECTED_BEFORE_SUBMISSION")
        self.assertEqual(observed["legs"][0]["error"]["code"], "RUNTIME_HTTP_400")
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 0)

    def test_generic_400_remains_uncertain_and_wrong_request_evidence_cannot_close_it(self):
        self.chat_error = "RUNTIME_HTTP_400:gateway:generic private provider detail"
        plan = self.hub.plan(self.body())
        initial = self.hub.execute(plan["request_id"], plan["plan_digest"])
        self.pending_records = [{"client_request_id": "another-request", "conversation_id": "cv-r9", "route": "SAAS",
            "request": {"message": "Twój model?"}, "submission_observation": {"question_submitted": False,
                "outcome": "REJECTED_BEFORE_QUESTION_SUBMISSION", "code": "CANONICAL_CHAT_SCHEMA_REJECTED_NO_ADMISSION"}}]
        observed = self.hub.status(plan["request_id"], refresh=True)
        self.assertEqual(initial["legs"][0]["status"], observed["legs"][0]["status"])
        self.assertEqual(observed["legs"][0]["status"], "SUBMISSION_UNCONFIRMED")
        self.assertNotIn("private", json.dumps(observed))
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)

    def test_missing_or_old_adapter_capability_is_known_pre_question_refusal(self):
        self.chat_error = "CANONICAL_SCOPED_SAAS_TRANSPORT_UNAVAILABLE: upgrade the adapter"
        plan = self.hub.plan(self.body())
        run = self.hub.execute(plan["request_id"], plan["plan_digest"])
        proof = run["legs"][0]["submission_observation"]
        self.assertEqual(proof["stage"], "TRANSPORT_CAPABILITY_CHECK")
        self.assertFalse(proof["question_submitted"])
        self.assertEqual(run["status"], "FAILED")

