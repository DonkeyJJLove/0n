"""Production workspace transitions and shared modeler geometry through strict DOM."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class MissionWorkspaceR169Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_compact_workspace_local_outline_exact_recovery_and_real_polyhedra(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures/mission_workspace_r16_9.cjs')],
                                cwd=root, capture_output=True, text=True, timeout=25, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['qualification'], 'PRODUCTION_UI_AND_SHARED_GEOMETRY_WITH_STRICT_DOM_NOT_BROWSER_OR_LIVE_MODELS')
        self.assertEqual(report['checks_count'], 13)
        self.assertIn('observed_outline_remains_visible_and_saas_requires_explicit_second_start', report['checks'])
        self.assertIn('poll_preserves_native_polyhedral_faces_relation_selection_outline_json_focus_and_scroll', report['checks'])
        self.assertIn('uncertain_local_outline_only_reads_receipts_and_never_reinvokes_or_sends', report['checks'])


if __name__ == '__main__':
    unittest.main()
