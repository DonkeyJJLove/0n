"""Exercise request-scoped turn admission and result reconciliation in Node."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class ExactRelayTests(unittest.TestCase):
    def test_exact_request_relay(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node runtime unavailable")
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [node, str(root / "tools/browser_bridge/test_exact_relay.cjs")],
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["cases"], 19)
        self.assertEqual(report["production_requests"], 0)
        self.assertFalse(report["actual_saas_answer"])


if __name__ == "__main__":
    unittest.main()
