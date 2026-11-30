from pathlib import Path
import json,shutil,subprocess,unittest
class UnsentReviewUITests(unittest.TestCase):
    def test_saved_candidate_review_action_works_despite_old_failed_dispatch_and_keeps_reader_state(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/unsent_review_ui_r16_9_20.cjs')],
            cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=25)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        report=json.loads(result.stdout.strip().splitlines()[-1]);self.assertEqual(report['status'],'PASS')
        self.assertGreaterEqual(report['checks_count'],6)
if __name__=='__main__':unittest.main()
