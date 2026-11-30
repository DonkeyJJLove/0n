"""Production source explorer workflows in a strict DOM surrogate, not a browser."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class SourceExplorerUIR8Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_source_scope_pinned_edits_restore_symbols_and_historical_views(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [shutil.which("node"), str(root / "tests/fixtures/source_explorer_r8.cjs")],
            cwd=root, capture_output=True, text=True, timeout=25,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report["qualification"], "STRICT_DOM_SURROGATE_NOT_BROWSER")
        self.assertEqual(report["status"], "PASS")
        self.assertGreaterEqual(report["api_calls"], 23)
        self.assertGreaterEqual(len(report["checks"]), 14)
        for check in (
            "external_absolute_source_never_falls_back_to_relative_studio_file",
            "edit_conflict_preserves_draft_and_emits_no_success_event",
            "restore_preserves_historical_editor_and_offers_explicit_reanalysis",
            "unresolved_function_and_synthetic_fragment_never_delete_entire_file",
            "readonly_source_without_project_shows_its_reason_in_dialog",
        ):
            self.assertIn(check, report["checks"])


if __name__ == "__main__":
    unittest.main()
