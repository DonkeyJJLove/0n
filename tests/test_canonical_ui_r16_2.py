"""Exercise the production UI at canonical connection and prepare boundaries."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which('node'), 'Node is unavailable')
class CanonicalUIR162Tests(unittest.TestCase):
    def run_fixture(self, filename):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures' / filename)],
            cwd=root, capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        return report

    def test_card_has_explicit_login_and_truthful_readiness(self):
        report = self.run_fixture('canonical_ui_r16_2.cjs')
        self.assertEqual(len(report['checks']), 6)

    def test_actual_prepare_failure_and_lost_ack_handlers(self):
        report = self.run_fixture('preparation_recovery_ui_r16_2.cjs')
        self.assertEqual(len(report['checks']), 3)

    def test_communication_controls_connect_in_background_and_login_explicitly(self):
        report = self.run_fixture('canonical_chat_ui_r16_2.cjs')
        self.assertEqual(report['checks'], 5)


if __name__ == '__main__':
    unittest.main()
