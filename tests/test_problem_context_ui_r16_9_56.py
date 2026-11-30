"""UI owner binding, missing/stale inputs and frozen active context."""
from pathlib import Path
import json,shutil,subprocess,unittest


class ProblemContextUITests(unittest.TestCase):
    def test_generation_uses_resolved_artifact_and_never_retargets_active_run(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/problem_context_ui_r16_9_56.cjs')],
            cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual(json.loads(result.stdout.strip().splitlines()[-1])['checks'],10)


if __name__=='__main__':unittest.main()
