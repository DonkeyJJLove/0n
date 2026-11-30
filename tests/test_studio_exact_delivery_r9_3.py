"""Pinned upstream Consumer plus real relay/lookup over isolated HTTP/SQLite.

The SaaS/browser and MC/canonical adapters are fixtures. A passing lifecycle
does not attest a real model answer, a login or a production delivery receipt.
"""
from pathlib import Path
import shutil
import subprocess
import unittest


class ExactDeliveryLifecycleR93Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_actual_pinned_consumer_executes_exact_lifecycle_and_recovery_guards(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [shutil.which("node"), "--test", str(root / "tools/browser_bridge/test_exact_delivery_flow.cjs")],
            cwd=root, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
