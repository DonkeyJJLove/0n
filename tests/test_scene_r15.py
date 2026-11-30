"""R15 scene selection and projected manipulation regressions using production JS."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node unavailable")
class SceneR15Tests(unittest.TestCase):
    def _run(self, script, expected):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [shutil.which("node"), str(root / "tests" / script)],
            cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(len(report["checks"]), expected)
        self.assertIn("qualification", report)

    def test_production_renderer_projection_picking_and_pointer_protocol(self):
        self._run("renderer_scene_r15.mjs", 8)

    def test_production_controls_selection_context_and_dropdown_change(self):
        self._run("fixtures/scene_controls_r15.cjs", 4)
