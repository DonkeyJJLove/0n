from pathlib import Path
import json
import shutil
import subprocess
import unittest


class ParentLifecycleUITests(unittest.TestCase):
    def test_expired_review_renewal_and_provider_failure_use_real_ui_and_client(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests/fixtures/parent_lifecycle_ui_r16_9_22.cjs')],
            cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['checks_count'], 6)


if __name__ == '__main__':
    unittest.main()
