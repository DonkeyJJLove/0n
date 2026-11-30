import json,shutil,subprocess,unittest
from pathlib import Path


class TransportUITests(unittest.TestCase):
    def test_production_projection_and_exact_resume_client(self):
        root=Path(__file__).resolve().parents[1]
        p=subprocess.run([shutil.which('node'),str(root/'tests/fixtures/transport_continuation_r81.cjs')],
            cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=25)
        self.assertEqual(p.returncode,0,p.stdout+p.stderr)
        self.assertEqual(json.loads(p.stdout.splitlines()[-1])['checks_count'],6)
