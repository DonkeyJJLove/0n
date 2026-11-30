from pathlib import Path
import subprocess
import unittest


class ProblemConnectionRefusalTest(unittest.TestCase):
    def test_recorded_causes_and_read_only_details(self):
        fixture = Path(__file__).with_name('fixtures') / 'problem_connection_refusal.cjs'
        result = subprocess.run(['node', str(fixture)], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
