"""Run the sidebar status regressions through the Studio test runner."""
from pathlib import Path
import shutil
import subprocess
import unittest


class SaaSIndicatorTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_scoped_delivery_and_local_transport(self):
        suite = Path(__file__).with_suffix(".mjs")
        result = subprocess.run(
            [shutil.which("node"), "--test", str(suite)],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
