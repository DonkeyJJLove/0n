import json
from pathlib import Path
import shutil
import subprocess
import unittest


class SourceResolutionUITests(unittest.TestCase):
    def test_primary_action_reads_exact_sources_and_prepares_without_automatic_start(self):
        root = Path(__file__).resolve().parents[1]
        node = shutil.which('node'); self.assertIsNotNone(node)
        r = subprocess.run([node, str(root/'tests/fixtures/source_resolution_ui_r16_9_15.cjs')],
            cwd=root, capture_output=True, text=True, timeout=25)
        self.assertEqual(r.returncode, 0, r.stdout+r.stderr)
        result = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(result['status'], 'PASS'); self.assertEqual(result['checks'], 6)


if __name__ == '__main__': unittest.main()
