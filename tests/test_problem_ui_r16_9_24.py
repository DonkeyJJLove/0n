from pathlib import Path
import json
import shutil
import subprocess
import unittest


class ProblemUITests(unittest.TestCase):
    def test_production_view_preserves_open_json_and_reads_without_dispatch(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root/'tests/fixtures/problem_ui_r16_9_24.cjs')],
                                cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout.strip().splitlines()[-1])['checks_count'], 10)


if __name__ == '__main__': unittest.main()
