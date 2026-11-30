"""Read-only LOCAL/SaaS evidence distinction in the production mission panel."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class PlanHypothesesUIR16910Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_local_hypotheses_and_current_plan_keep_distinct_authority_and_stable_readers(self):
        root=Path(__file__).resolve().parents[1]
        completed=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/outline_hypotheses_ui_r16_9_10.cjs')],
            cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=30)
        self.assertEqual(completed.returncode,0,completed.stdout+completed.stderr)
        report=json.loads(completed.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'],'PASS');self.assertEqual(report['checks_count'],5)


if __name__=='__main__':unittest.main()
