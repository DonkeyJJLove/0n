"""Exercise production coordination controls through the existing strict DOM."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class CoordinationUIR168Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_predecessor_range_selection_defer_and_proof_controls(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures/coordination_ui_r16_8.cjs')],
                                cwd=root, capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['qualification'], 'PRODUCTION_UI_WITH_STRICT_DOM_NOT_NATIVE_PIXELS_OR_LIVE_SAAS')
        self.assertEqual(report['checks_count'], 11)
        self.assertIn('range_successor_keeps_goal_and_pins_uses_new_intent_and_never_auto_starts', report['checks'])
        self.assertIn('budget_replan_explicitly_changes_strategy_keeps_scope_and_does_not_send_or_repeat', report['checks'])
        self.assertIn('new_goal_resets_lineage_and_prepare_defer_never_dispatches_saas', report['checks'])


if __name__ == '__main__':
    unittest.main()
