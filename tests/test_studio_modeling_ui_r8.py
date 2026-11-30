"""Production JS workflows in a strict DOM surrogate, never a browser claim."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class ModelingUIR8Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_object_context_scope_lpcl_source_plans_and_project_lifecycle(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which("node"), str(root / "tests/fixtures/modeling_actions_r8.cjs")],
                                cwd=root, capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report["qualification"], "STRICT_DOM_SURROGATE_NOT_BROWSER")
        self.assertEqual(report["status"], "PASS")
        self.assertGreaterEqual(len(report["checks"]), 27)
        self.assertIn("production_renderer_actual_label_hit_routes_selected_object", report["checks"])
        self.assertIn("stale_project_before_and_during_plan_is_rejected", report["checks"])
        self.assertIn("source_change_banner_preserves_model_pin_and_opens_actual_file", report["checks"])
        self.assertIn("documentation_both_directions_preserve_dependencies_and_review_without_execution", report["checks"])
        self.assertIn("bound_port_context_opens_argument_editor_with_exact_snapshot_and_no_empty_plan", report["checks"])
        self.assertIn("production_port_editor_forwards_explicit_arguments_relation_and_pinned_snapshot", report["checks"])
        self.assertIn("r82_models_local_only_default_and_final_text_reply", report["checks"])
        self.assertIn("r82_reload_keeps_conversation_consumer_and_observes_durable_answer_without_repost", report["checks"])
        self.assertIn("r82_sorted_persisted_uncertain_request_retry_retains_identity", report["checks"])
        self.assertIn("r82_switching_conversation_clears_prior_ingress_and_transcript", report["checks"])
        self.assertIn("r82_rebinding_resets_local_cursor_and_mismatched_epoch_cannot_advance", report["checks"])
        self.assertIn("r82_fresh_models_prefers_local_when_both_services_are_ready", report["checks"])
        self.assertIn("r82_models_saas_shortcut_selects_saas_without_sending_or_losing_model_draft", report["checks"])


if __name__ == "__main__":
    unittest.main()
