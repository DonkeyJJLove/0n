"""Operator workflow through the artifact catalog, models and compatibility tasks."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class FunctionalWorkspaceR15Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js unavailable')
    def test_artifact_analysis_models_tasks_and_pinned_navigation(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures/functional_workspace_r15.cjs')],
                                cwd=root, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['qualification'], 'STRICT_DOM_SURROGATE_NOT_BROWSER')
        self.assertIn('colon_task_id_and_explicit_operator_test_outcome_fail_and_pass_evidence', report['checks'])
        self.assertIn('historical_analysis_freezes_profile_edits_and_source_editor_pin', report['checks'])
        self.assertIn('dirty_scene_uses_exact_draft_even_with_canonical_pin_and_remains_readonly', report['checks'])
        self.assertGreaterEqual(len(report['checks']), 11)
        self.assertGreaterEqual(report['request_count'], 40)


if __name__ == '__main__':
    unittest.main()
