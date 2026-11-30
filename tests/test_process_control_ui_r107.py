"""Production UI transitions with controlled HTTP and a strict DOM double."""
from pathlib import Path
import json
import shutil
import subprocess
import unittest


class ProcessControlUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js unavailable')
    def test_real_manual_client_rejects_busy_and_failed_open_explicitly(self):
        root = Path(__file__).resolve().parents[1]
        value = subprocess.run([shutil.which('node'), str(root/'tests/fixtures/manual_open_r107.cjs')],
                               cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(value.returncode, 0, value.stdout+value.stderr)
        proof = json.loads(value.stdout.strip().splitlines()[-1])
        self.assertEqual(proof['status'], 'PASS')
        self.assertEqual(proof['checks_count'], 5)
        self.assertEqual(proof['new_saas_sends'], 0)

    @unittest.skipUnless(shutil.which('node'), 'Node.js unavailable')
    def test_busy_continuation_logic_and_lazy_json(self):
        root = Path(__file__).resolve().parents[1]
        value = subprocess.run([shutil.which('node'), str(root/'tests/fixtures/process_control_ui_r107.cjs')],
                               cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(value.returncode, 0, value.stdout+value.stderr)
        proof = json.loads(value.stdout.strip().splitlines()[-1])
        self.assertEqual(proof['status'], 'PASS')
        self.assertGreaterEqual(proof['checks_count'], 12)
        self.assertEqual(proof['new_saas_sends'], 0)


if __name__ == '__main__':
    unittest.main()
