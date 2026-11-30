"""R12 regression checks for the integrated communication dialog and deck chat."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class CommunicationUIR12Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_shared_chat_context_recovery_and_immutable_plan_ui(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [shutil.which('node'), str(root / 'tests/fixtures/r12_communication_ui.cjs')],
            cwd=root, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['qualification'], 'STRICT_DOM_SURROGATE_NOT_BROWSER_OR_LIVE_SAAS')
        self.assertGreaterEqual(report['api_calls'], 40)
        for check in (
            'backend_opens_as_integrated_dialog_with_bind_tabs',
            'first_preview_keeps_draft_visible_and_never_executes',
            'input_change_invalidates_visible_plan_and_request_identity',
            'new_thread_drops_upstream_mapping_and_target',
            'saved_sessions_load_pinned_contract_revisions',
            'late_timeline_from_previous_session_is_ignored',
            'late_catalog_from_previous_context_is_ignored',
            'all_mutable_chat_controls_lock_for_async_actions_and_unlock_after_render',
            'failed_execute_preserves_draft_and_retries_same_request',
            'unmount_stops_observation_and_discards_pending_responses',
            'local_and_worker_unknown_outcomes_never_offer_native_url_recovery',
            'saas_unknown_outcome_keeps_explicit_native_readback_recovery',
            'validated_local_result_remains_visible_and_chainable_without_saas_readback',
            'validated_null_output_is_visible_chainable_and_capturable',
        ):
            self.assertIn(check, report['checks'])


if __name__ == '__main__':
    unittest.main()
