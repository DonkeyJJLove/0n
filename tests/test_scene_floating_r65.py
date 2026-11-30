"""Exercise free-space labels against real JS production code and render output."""
from pathlib import Path
import json,shutil,subprocess,unittest

ROOT=Path(__file__).resolve().parents[1]
class FloatingSceneTests(unittest.TestCase):
    def check_group(self,group):
        self.assertIsNotNone(shutil.which('node'),'Node is required for renderer acceptance')
        result=subprocess.run(['node','tests/fixtures/scene_floating_r65.mjs',group],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',timeout=60)
        self.assertEqual(result.returncode,0,result.stdout+'\n'+result.stderr)
        value=json.loads(result.stdout);self.assertEqual(value['status'],'PASS')
    def test_free_space_placement(self):self.check_group('placement')
    def test_camera_and_manipulator_motion(self):self.check_group('motion')
    def test_capacity_and_cost(self):self.check_group('limits')
    def test_renderer_gizmos_and_context(self):self.check_group('renderer')

if __name__=='__main__':unittest.main()
