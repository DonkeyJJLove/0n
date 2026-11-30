"""Geometry, semantic boundaries and measured costs of the production view code."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which('node'), 'Node unavailable')
class SceneClarityR64Tests(unittest.TestCase):
    def check_group(self, group):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root/'tests/fixtures/scene_clarity_r64.mjs'), group],
                                cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['status'], 'PASS')
        self.assertGreaterEqual(len(report['checks']), 4)
        self.assertEqual(report['authority_effect'], 'NONE')

    def test_layouts_follow_declared_structure_without_mutating_the_model(self):
        self.check_group('layouts')

    def test_legends_respect_obstacles_selection_and_finite_capacity(self):
        self.check_group('legends')

    def test_real_renderer_keeps_identity_and_blocks_diagram_coordinate_writes(self):
        self.check_group('renderer')
