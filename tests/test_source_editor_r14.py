"""Source editor and snapshot-aware history regressions with actual JS semantics.

The DOM surrogate exercises state and protocol behavior; it is not a browser
rendering test. Native alignment requires a separate release acceptance run.
"""
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node is required for browser module regressions")
class SourceEditorR14Tests(unittest.TestCase):
    def check_script(self, relative):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which("node"), str(root / relative)],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('"status":"PASS"', result.stdout)

    def test_unicode_eol_gutter_relations_and_historic_source(self):
        self.check_script("tests/fixtures/source_editor_r14.cjs")

    def test_same_identity_fresh_content_does_not_restore_old_cache(self):
        self.check_script("tests/source_view_history_r14.mjs")


if __name__ == "__main__":
    unittest.main()
