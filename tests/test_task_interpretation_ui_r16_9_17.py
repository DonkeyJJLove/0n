"""Precise attempt diagnostics and advisory findings preserve the active reader."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class TaskInterpretationUIR16917Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_visible_validation_attempt_history_safe_text_and_preserved_reader(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/task_interpretation_ui_r16_9_17.cjs')],
            cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=25)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        report=json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'],'PASS')
        self.assertEqual(report['checks_count'],5)
        self.assertIn('exact_current_and_both_attempt_validation_errors_are_visible_without_replay_action',report['checks'])
        self.assertIn('diagnostic_refresh_is_text_only_and_preserves_open_json_scroll_focus_geometry_and_selection',report['checks'])
        self.assertIn('accepted_advisory_need_findings_are_distinct_from_rejection_and_do_not_grant_capability_or_start_saas',report['checks'])


if __name__=='__main__':unittest.main()
