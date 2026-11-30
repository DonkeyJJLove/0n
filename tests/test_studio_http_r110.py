"""Real HTTP faults and the production JavaScript request/connection clients."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class StudioHTTPRecoveryTests(unittest.TestCase):
    def test_http_failure_deadline_session_and_connection_recovery(self):
        node = shutil.which('node')
        if node is None:
            self.skipTest('Node is required for the actual JavaScript client')
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([node, str(root/'tests/fixtures/studio_http_r110.cjs')],
            cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout+'\n'+result.stderr)
        proof = json.loads(result.stdout)
        self.assertEqual(proof['status'], 'PASS')
        self.assertGreaterEqual(proof['checks_count'], 13)
        self.assertEqual(proof['new_saas_sends'], 0)

    def test_actual_mission_controls_recover_from_unresponsive_http(self):
        node = shutil.which('node')
        if node is None:
            self.skipTest('Node is required for the actual mission UI')
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([node, str(root/'tests/fixtures/studio_http_ui_r110.cjs')],
            cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout+'\n'+result.stderr)
        proof = json.loads(result.stdout)
        self.assertEqual(proof['status'], 'PASS')
        self.assertGreaterEqual(proof['checks_count'], 2)


if __name__ == '__main__':
    unittest.main()
