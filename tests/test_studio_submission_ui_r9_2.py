"""Typed no-admission evidence and draft-only recovery in production deck JS."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class SubmissionRejectionUIR92Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_http_rejection_is_terminal_without_resend_and_archive_restores_draft(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [shutil.which("node"), str(root / "tests/fixtures/submission_rejection_r9_2.cjs")],
            cwd=root, capture_output=True, text=True, timeout=25,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["qualification"], "STRICT_DOM_SURROGATE_NOT_BROWSER")
        required = {
            "proven_pre_submission_rejection_has_critical_banner_before_plan_and_no_false_admission_or_answer",
            "terminal_rejection_stops_polling_and_hides_transport_despite_connected_local_services",
            "copy_rejected_task_restores_exact_message_and_language_only_without_changing_archive_or_posting",
            "reload_reads_rejection_and_restores_draft_without_resend_then_explicit_plan_has_new_identity",
            "legacy_uncertain_record_keeps_original_status_and_displays_read_only_rejection_assessment",
            "unproven_or_network_uncertainty_is_not_reclassified_from_error_text_and_remains_read_only_observable",
            "typed_no_submission_proof_overrides_stale_can_dispatch_flag",
            "parallel_polling_continues_for_pending_legs_then_stops_and_generic_copy_retains_archive_without_post",
            "mixed_completed_saas_answer_survives_scoped_rejection_notice_and_rejected_lpcl_has_no_transfer_or_resend",
        }
        self.assertTrue(required.issubset(report["checks"]))
        # The sole execute is the deliberately rejected initial request. Neither
        # observation, reload, archive copy nor a new explicit plan resends it.
        self.assertEqual(report["execution_calls"], 1)
        self.assertEqual(report["transport_calls"], 0)


if __name__ == "__main__":
    unittest.main()
