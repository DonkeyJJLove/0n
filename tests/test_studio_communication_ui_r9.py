"""Production communication-deck workflows under a strict DOM surrogate."""
import json
from hashlib import sha256
import tempfile
from pathlib import Path
import shutil
import subprocess
import unittest


class CommunicationUIR9Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_addressed_broker_prompts_parallel_results_and_browser_session(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [shutil.which("node"), str(root / "tests/fixtures/communication_actions_r9.cjs")],
            cwd=root, capture_output=True, text=True, timeout=25,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["qualification"], "STRICT_DOM_SURROGATE_NOT_BROWSER")
        required = {
            "native_broker_is_default_preserves_existing_tabs_and_opening_never_sends",
            "plan_pins_source_context_and_digest_without_dispatch",
            "scene_context_change_blocks_stale_execution",
            "editing_invalidates_exact_plan_then_local_result_has_separate_stages",
            "logical_drone_pins_immutable_prompt_revision_and_saving_never_dispatches",
            "lpcl_saas_is_candidate_and_session_open_is_exact_no_send_without_login_claim",
            "completed_lpcl_transfer_preserves_raw_crlf_fences_provenance_and_previous_drafts_without_automatic_effects",
            "explicit_leg_transport_after_login_keeps_exact_canonical_turn_and_disables_retry_after_attempt",
            "parallel_legs_keep_individual_answers_and_observation_never_reposts",
            "parallel_logical_legs_wait_for_browser_slot_then_use_one_explicit_transport",
            "parallel_branch_editor_enforces_max_four_and_preserves_one",
            "internal_capability_is_typed_registry_function_with_explicit_arguments",
            "worker_descriptor_is_not_reported_as_running_or_completed",
            "verified_completed_worker_displays_deterministic_output_separately_from_model_text",
            "uncertain_effect_survives_reload_and_refresh_only_reconciles_same_request",
            "changing_request_clears_previous_answer_and_keeps_request_identity",
            "operator_can_address_broker_without_a_scene_artifact",
        }
        self.assertTrue(required.issubset(set(report["checks"])))

        # Validate the actual requests emitted by the production UI against the
        # real backend normalizer, not only the DOM fixture's HTTP surrogate.
        from lion_studio.communication_hub import CommunicationHub

        def source_fixture(operation, arguments):
            if operation == "runtime.binding":
                return {"schema": "lion.studio-runtime-binding/v1", "binding_digest": "1" * 64}
            if operation == "runtime.lpcl.template":
                source = "RUN fixture\nPHASE inspect\n"
                return {"source": source, "source_digest": sha256(source.encode()).hexdigest(),
                        "source_ref": "fixture-only:lpcl-template", "dialect": "FIXTURE_ONLY"}
            self.fail("Planning must not execute a provider: " + operation)

        with tempfile.TemporaryDirectory() as temporary:
            hub = CommunicationHub(temporary, source_fixture)
            for profile in report["contract_inputs"]["profiles"]:
                hub.save_profile(profile)
            self.assertGreaterEqual(len(report["contract_inputs"]["plans"]), 10)
            for request in report["contract_inputs"]["plans"]:
                with self.subTest(request_id=request["request_id"]):
                    planned = hub.plan(request)
                    self.assertEqual(planned["status"], "PLANNED")
                    self.assertEqual(planned["request_id"], request["request_id"])


if __name__ == "__main__":
    unittest.main()
