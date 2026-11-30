"""Exact old-request UI readback and explicit closure through production client."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class WaitingRecoveryUIR1691Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_pending_readback_exact_identity_closure_and_current_task_continuity(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures/waiting_recovery_ui_r16_9_1.cjs')],
                                cwd=root, capture_output=True, text=True, timeout=25, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['qualification'], 'PRODUCTION_CLIENT_AND_STRICT_DOM_NO_LIVE_TRANSPORT_OR_MODELS')
        self.assertEqual(report['checks_count'], 13)
        self.assertIn('successful_pending_read_remains_actionable_after_list_and_mission_refresh_with_json_and_geometry_stable', report['checks'])
        self.assertIn('unavailable_unmatched_and_incomplete_observations_never_masquerade_as_zero_open_waits', report['checks'])
        self.assertIn('successful_close_uses_fresh_old_revision_and_guides_explicit_current_start_without_autoactivation', report['checks'])
        self.assertIn('new_panel_mount_hydrates_exact_historical_pending_with_label_and_current_close_admission_without_read_or_task_replacement', report['checks'])


if __name__ == '__main__':
    unittest.main()
