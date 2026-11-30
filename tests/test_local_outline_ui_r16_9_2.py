"""Production LOCAL UI states and exact owner invocation readback boundary."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class LocalOutlineUIR1692Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_bounded_attempts_exact_readback_unknown_and_known_failure_actions(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures/local_outline_ui_r16_9_2.cjs')],
                                cwd=root, capture_output=True, text=True, timeout=25, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['qualification'], 'PRODUCTION_CLIENT_AND_STRICT_DOM_NO_NATIVE_LAYOUT_OR_LIVE_MODELS')
        self.assertEqual(report['checks_count'], 10)
        self.assertIn('unknown_transition_clears_running_message_and_role_label_and_pauses_automatic_polling_without_replay', report['checks'])
        self.assertIn('explicit_primary_reads_exact_invocation_identity_and_pending_result_stays_uncertain_without_inference', report['checks'])
        self.assertIn('known_legacy_truncation_exposes_real_successor_prepare_with_same_goal_pins_and_predecessor_without_launch', report['checks'])
        self.assertIn('validated_readback_restores_outline_ready_with_same_goal_pins_budget_and_requires_separate_saas_start', report['checks'])


if __name__ == '__main__':
    unittest.main()
