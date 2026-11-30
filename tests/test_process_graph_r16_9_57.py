from pathlib import Path
import json
import shutil
import subprocess
import unittest


class ProcessGraphTests(unittest.TestCase):
    def test_schematic_identity_status_and_graph_interaction(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [shutil.which('node'), str(root / 'tests/fixtures/process_graph_r16_9_57.cjs')],
            cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        proof = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(proof['status'], 'PASS')
        self.assertEqual(proof['checks_count'], 13)


if __name__ == '__main__':
    unittest.main()
