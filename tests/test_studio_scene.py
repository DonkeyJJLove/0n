"""Real renderer geometry/interaction regressions; Node is optional for Python users."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node unavailable; run native browser acceptance")
class RendererSceneTests(unittest.TestCase):
    def test_geometry_camera_isolation_and_explicit_edit_boundaries(self):
        result = subprocess.run(
            [shutil.which("node"), str(Path(__file__).with_name("renderer_scene_checks.mjs"))],
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(len(report["checks"]), 10)
        self.assertIn("playback_camera_frames_model_relations_and_restores_operator_pose", report["checks"])
        self.assertIn("file_scenario_steps_have_distinct_3d_camera_targets", report["checks"])
