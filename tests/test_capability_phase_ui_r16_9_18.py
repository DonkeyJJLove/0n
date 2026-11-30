import json
from pathlib import Path
import shutil
import subprocess
import unittest


class CapabilityPhaseUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'),'Node.js unavailable')
    def test_phase_resolution_upgrade_and_construction_preserve_ui_without_automatic_start(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/capability_phase_ui_r16_9_18.cjs')],
            cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=25)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        report=json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'],'PASS');self.assertEqual(report['checks_count'],6)


if __name__=='__main__':unittest.main()
