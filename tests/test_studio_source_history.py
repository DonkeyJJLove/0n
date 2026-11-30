"""Run the browser's source exploration state keeper with actual JS semantics."""
from pathlib import Path
import shutil
import subprocess
import unittest


class SourceViewHistoryTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Optional Node JS checks require node")
    def test_source_drafts_undo_and_revision_scoped_cache_survive_return(self):
        check = Path(__file__).with_name("source_view_history_checks.mjs")
        result = subprocess.run([shutil.which("node"), str(check)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("revision pin PASS", result.stdout)
