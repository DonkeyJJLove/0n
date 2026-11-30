"""Production deck and actual Hub delivery records, without browser/model sends."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class DeliveryReadinessUIR93Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_exact_turn_and_response_observations_keep_original_request_and_delivered_answer(self):
        from lion_studio.communication_hub import CommunicationHub
        from test_communication_hub import Owner

        root = Path(__file__).resolve().parents[1]
        owner = Owner()
        ready = False
        relay = {"request_id": "saas-r9", "status": "RECONCILIATION_BLOCKED", "error": "EXACT_RESPONSE_READBACK_REQUIRED"}
        pin_names = ("request_id", "conversation_id", "request_message_id", "binding_epoch", "lane_id", "context_digest", "shared_context_digest", "projection_digest")

        def runtime(operation, arguments):
            value = owner(operation, arguments)
            if operation == "runtime.conversations.browser-status":
                return {**value, "response_relay": deepcopy(relay)}
            if operation != "runtime.conversations.dispatch":
                return value
            pins = {key: arguments[key] for key in pin_names}
            if ready:
                return {**pins, "status": "BOUND_SENT", "external_send_count": 1}
            proof = {"schema": "lion.canonical-saas-pre-dispatch-refusal/v1", "turn_lookup_revision": "EXACT_REQUEST_TURN_RESOLUTION_V1", **pins,
                     "stage": "EXACT_TURN_PREPARATION", "state": "WAITING_TURN_READY", "error": "EXACT_TURN_NOT_READY_NO_ATTEMPT_ADMITTED",
                     "code": "EXACT_TURN_NOT_READY_NO_ATTEMPT_ADMITTED", "attempt_admitted": False, "external_send_count": 0,
                     "reply_effect": "NO_SEND_ATTEMPT_ADMITTED", "retry_policy": "EXPLICIT_RECHECK_SAME_REQUEST_ONLY"}
            return {**pins, "status": "WAITING_TURN_READY", "attempt_admitted": False, "external_send_count": 0, "turn_preparation": proof}

        with tempfile.TemporaryDirectory() as temporary:
            hub = CommunicationHub(Path(temporary) / "workspace", runtime)
            plan = hub.plan({"request_id": "actual-hub-ui-contract", "source": {"artifact_id": "urn:0n:studio:operator"},
                             "message": "Actual source contract objective.", "output_language": "pl", "legs": [{"leg_id": "model-saas", "kind": "MODEL", "route": "SAAS"}]})
            preparation = hub.execute(plan["request_id"], plan["plan_digest"])
            self.assertEqual(preparation["legs"][0]["turn_preparation"]["stage"], "EXACT_TURN_PREPARATION")
            self.assertTrue(preparation["legs"][0]["can_dispatch"])
            ready = True
            hub.transport(plan["request_id"], plan["plan_digest"], "model-saas")
            forwarded = hub.status(plan["request_id"], refresh=True)
            self.assertEqual(forwarded["legs"][0]["response_relay"], relay)
            owner.answer = "Canonical response from the actual Hub record."
            completed = hub.status(plan["request_id"], refresh=True)
            self.assertEqual(completed["legs"][0]["status"], "COMPLETED")
            # A final answer may coexist with an older relay observation in the
            # journal. The UI must preserve that answer as its dominant result.
            self.assertEqual(completed["legs"][0]["response_relay"], relay)
            fixture = Path(temporary) / "hub_records.json"
            fixture.write_text(json.dumps({"runs": [
                {"expected": "PREPARATION", "run": preparation},
                {"expected": "RELAY", "run": forwarded},
                {"expected": "COMPLETED", "run": completed},
            ]}), encoding="utf-8")
            environment = {**os.environ, "LION_DELIVERY_FIXTURE_PATH": str(fixture)}
            result = subprocess.run(
                [shutil.which("node"), str(root / "tests/fixtures/delivery_readiness_r9_3.cjs")],
                cwd=root, env=environment, capture_output=True, text=True, timeout=25,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["qualification"], "STRICT_DOM_SURROGATE_NOT_BROWSER")
        self.assertTrue({
            "strict_dom_matches_native_replacechildren_null_and_undefined_text_coercion",
            "models_and_communication_omit_absent_rejection_banner_without_literal_null_or_dispatch",
            "typed_exact_turn_preparation_explains_no_browser_attempt_without_reposting_accepted_question",
            "explicit_continuation_uses_same_request_and_digest_after_adapter_repair_without_new_plan_or_execute",
            "relay_status_and_safe_error_are_visible_only_for_matching_exact_request_and_never_claim_answer",
            "responded_receipt_is_not_canonical_answer_and_final_delivered_answer_dominates_stale_relay_state",
            "exact_saas_thread_binding_is_read_only_and_distinct_from_mission_unbound_foreign_pins_never_claim_thread",
            "terminal_preparation_block_has_no_resend_and_mismatched_or_untyped_proof_is_not_promoted",
            "actual_communication_hub_preparation_relay_and_final_records_render_under_the_same_read_only_ui_contract",
        }.issubset(report["checks"]))
        self.assertEqual(report["continuation_calls"], [{"request_id": "existing-accepted-request", "plan_digest": "b" * 64, "leg_id": "model-saas"}])


if __name__ == "__main__":
    unittest.main()
