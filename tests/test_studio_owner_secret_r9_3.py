import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]


class OwnerSecretR93Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js required')
    def test_private_pipe_errors_and_paths_do_not_expose_secret(self):
        run = subprocess.run([shutil.which('node'), str(ROOT / 'tools/browser_bridge/test_owner_secret.cjs')],
            capture_output=True, text=True, timeout=20)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(result['checks'], 10)
        self.assertNotIn('fixture-not-production', run.stdout + run.stderr)

    def test_helper_rejects_arbitrary_file_arguments_with_symbolic_error(self):
        helper = ROOT / 'tools/browser_bridge/owner-secret.py'
        run = subprocess.run([sys.executable, str(helper), 'arbitrary-private-file'],
            capture_output=True, text=True, timeout=10)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, '')
        self.assertEqual(run.stderr.strip(), 'EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE')


if __name__ == '__main__':
    unittest.main()
