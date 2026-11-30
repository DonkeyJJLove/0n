from pathlib import Path
import json
import shutil
import subprocess
import unittest


class CADVerificationUITests(unittest.TestCase):
    def test_checker_scope_parameters_lost_ack_and_separate_start_use_production_ui(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/cad_verification_ui_r16_9_23.cjs')],cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=25)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual(json.loads(result.stdout.strip().splitlines()[-1])['checks_count'],5)
