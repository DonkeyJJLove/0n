"""Scene context stays attached to the graph currently shown to the operator."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class SceneContextR15Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js unavailable')
    def test_visible_perspective_selection_does_not_select_hidden_operator_graph(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), 'tests/fixtures/scene_context_r15.cjs'],
                                cwd=root, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(len(report['checks']), 6)
