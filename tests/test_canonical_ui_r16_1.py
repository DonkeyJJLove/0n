"""Canonical connection controls use actual UI code with a controlled DOM."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class CanonicalUIR161Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node is unavailable')
    def test_connection_state_and_canonical_identity_controls(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures/canonical_ui_r16_1.cjs')],
            cwd=root, capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(len(report['checks']), 5)
        self.assertEqual(report['qualification'], 'ACTUAL_UI_CODE_CONTROLLED_DOM_AND_CANONICAL_SERVICE_BOUNDARY_NOT_LIVE_SAAS')

    @unittest.skipUnless(shutil.which('node'), 'Node is unavailable')
    def test_broker_chat_uses_canonical_readback_and_startup_state(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures/canonical_chat_ui_r16_1.cjs')],
            cwd=root, capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['checks'], 4)



if __name__ == '__main__':
    unittest.main()
