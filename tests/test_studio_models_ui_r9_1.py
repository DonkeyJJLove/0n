"""Actual Models UI routing and Hub contracts; strict DOM, not browser QA."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class ModelsRoutingUIR91Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_models_select_exact_recipient_and_keep_gateway_local_and_saas_separate(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [shutil.which("node"), str(root / "tests/fixtures/models_routing_r9_1.cjs")],
            cwd=root, capture_output=True, text=True, timeout=25,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["qualification"], "STRICT_DOM_SURROGATE_NOT_BROWSER")
        expected = {
            "models_distinguishes_recipient_from_gateway_channel_and_selection_never_sends",
            "model_generated_self_description_is_separate_from_qualified_upstream_receipt",
            "local_gateway_and_each_local_model_keep_separate_answers_and_histories",
            "origin_changes_with_same_model_id_or_gateway_clear_answers_and_never_forward_prior_history",
            "each_model_invoke_pins_fresh_runtime_binding_and_missing_pin_fails_closed",
            "saas_exact_form_text_has_explicit_route_and_plan_preview_without_local_history_or_send",
            "recipient_message_language_context_and_selected_project_changes_invalidate_saas_plan",
            "saas_queue_session_transport_and_completed_answer_have_separate_stages_and_exact_transport_only",
            "reload_restores_same_saas_request_with_get_only_and_keeps_recipient_results_separate",
            "uncertain_execute_with_failed_observation_disables_resend_and_survives_reload",
            "canonical_shortcut_transfers_current_draft_and_selects_saas_without_post",
        }
        self.assertTrue(expected.issubset(report["checks"]))

        # The production UI's real payloads must be accepted by the actual Hub
        # normalizer. The source fixture only allows read-only runtime binding.
        from lion_studio.communication_hub import CommunicationHub

        def read_binding(operation, arguments):
            self.assertEqual(operation, "runtime.binding", "Planning must never call a model or a send operation")
            return {"schema": "lion.studio-runtime-binding/v1", "binding_digest": "1" * 64}

        with tempfile.TemporaryDirectory() as temporary:
            hub = CommunicationHub(temporary, read_binding)
            plans = report["contract_inputs"]["plans"]
            self.assertGreaterEqual(len(plans), 8)
            for request in plans:
                with self.subTest(request_id=request["request_id"]):
                    self.assertNotIn("history", request)
                    self.assertEqual(request["legs"], [{"leg_id": "model-saas", "kind": "MODEL", "route": "SAAS"}])
                    planned = hub.plan(request)
                    self.assertEqual(planned["status"], "PLANNED")
                    self.assertEqual(planned["plan"]["message"], request["message"])
                    self.assertEqual(planned["plan"]["legs"][0]["route"], "SAAS")
                    self.assertIn(request["message"].strip(), planned["plan"]["legs"][0]["compiled_message"])
                    observed = hub.status(request["request_id"], refresh=True)
                    self.assertEqual(observed["legs"][0]["status"], "PLANNED")
                    self.assertEqual(observed["request_summary"]["message"], request["message"])


if __name__ == "__main__":
    unittest.main()
