"""Compact contextual toolbox: exact geometry, identity and native-control flows."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class ContextPanelR15_1Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js unavailable')
    def test_context_toolbox_bounds_identity_native_controls_and_async_actions(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), 'tests/fixtures/context_panel_r15_1.cjs'],
                                cwd=root, capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stdout.strip(), 'Fixture produced no completion receipt: ' + result.stderr)
        receipt = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(receipt['status'], 'PASS')
        self.assertEqual(receipt['qualification'], 'PRODUCTION_GEOMETRY_AND_STRICT_DOM_NOT_NATIVE_BROWSER')
        self.assertGreaterEqual(receipt['placement_cases'], 150)
        self.assertGreaterEqual(len(receipt['checks']), 20)


if __name__ == '__main__':
    unittest.main()
