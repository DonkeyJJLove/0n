from pathlib import Path
import json
import shutil
import subprocess
import unittest


class BoundSceneTests(unittest.TestCase):
    def test_identity_survives_subject_graph_canvas_and_browser_projection(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/bound_scene_r16_9_56.cjs')],
            cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=25)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual(json.loads(result.stdout.strip().splitlines()[-1])['checks_count'],12)


if __name__=='__main__':unittest.main()
