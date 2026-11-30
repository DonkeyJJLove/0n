"""Exact recorded Generation cursor and live execution control separation."""
from pathlib import Path
import json
import shutil
import subprocess
import unittest


class GenerationReplayTests(unittest.TestCase):
    def _run_fixture(self, name, checks):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([shutil.which('node'), str(root / 'tests' / 'fixtures' / name)],
                                cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['checks'], checks)

    def test_read_only_cursor_fences_async_replies_and_retains_exact_snapshot(self):
        self._run_fixture('process_replay_r16_9_57.cjs', 11)

    def test_generation_replay_and_task_stack_do_not_retarget_live_execution(self):
        self._run_fixture('generation_replay_ui_r16_9_57.cjs', 10)


if __name__ == '__main__':
    unittest.main()
