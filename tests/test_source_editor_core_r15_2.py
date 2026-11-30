"""Editor buffer semantics. Native glyph rendering is a separate qualification."""
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node is required for editor regressions")
class SourceEditorCoreR15_2Tests(unittest.TestCase):
    def test_real_module_buffer_navigation_and_metrics(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which("node"), str(root / "tests/fixtures/source_editor_core_r15_2.mjs")],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('"status":"PASS"', result.stdout)
        self.assertIn('"checks":25', result.stdout)


if __name__ == "__main__":
    unittest.main()
