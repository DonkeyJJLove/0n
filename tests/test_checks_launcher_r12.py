"""The documented checks command must bootstrap fresh child interpreters."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class ChecksLauncherR12Tests(unittest.TestCase):
    def test_launcher_exports_project_imports_to_fresh_child_from_other_directory(self):
        root = Path(__file__).resolve().parents[1]
        script = '''import runpy, subprocess, sys, json
runpy.run_path(sys.argv[1], run_name="isolated_checks_bootstrap_probe")
child = subprocess.run([sys.executable, "-B", "-c", "import lion_studio, json; print(json.dumps(lion_studio.__file__))"], capture_output=True, text=True)
print(json.dumps({"code": child.returncode, "out": child.stdout, "error": child.stderr}))
'''
        environment = {k: v for k, v in os.environ.items() if k not in {'PYTHONPATH', 'PYTHONHOME'}}
        with tempfile.TemporaryDirectory() as tmp:
            process = subprocess.run([sys.executable, '-B', '-c', script, str(root / 'run_checks.py')],
                                     cwd=tmp, env=environment, text=True, capture_output=True, timeout=20)
        self.assertEqual(process.returncode, 0, process.stderr)
        result = json.loads(process.stdout)
        self.assertEqual(result['code'], 0, result['error'])
        self.assertEqual(Path(json.loads(result['out'])).resolve(), (root / 'src/lion_studio/__init__.py').resolve())


if __name__ == '__main__':
    unittest.main()
