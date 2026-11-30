import importlib.util
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest


class RuntimeGuardTests(unittest.TestCase):
    @unittest.skipIf(os.name == 'nt', 'Windows guard requires the real profile owner SID')
    def test_gateway_and_lifetime_guardian_block_apply_without_termination(self):
        helpers = Path(__file__).resolve().parents[1] / 'tools/r16_2_upgrade'
        sys.path.insert(0, str(helpers))
        spec = importlib.util.spec_from_file_location('guard_r1661', helpers/'r16_6_1_runtime_guard.py')
        guard = importlib.util.module_from_spec(spec); spec.loader.exec_module(guard)
        for name in ['runtime_gateway.py','owned_runtime.py']:
            with self.subTest(name=name), tempfile.TemporaryDirectory(prefix='r1661-guard-') as tmp:
                root = Path(tmp); script = root/name; script.write_text('import time\ntime.sleep(30)\n')
                child = subprocess.Popen([sys.executable,'-B',str(script)])
                try:
                    deadline = time.monotonic()+3
                    while time.monotonic()<deadline:
                        try:
                            guard.check_runtime_stopped(root)
                        except ValueError as error:
                            # /proc can be mounted in the host PID namespace
                            # while this test runs in a nested PID namespace.
                            observed = [int(pid) for pid in re.findall(r'(\d+) \(', str(error))]
                            namespaces = []
                            for pid in observed:
                                try:
                                    status = Path(f'/proc/{pid}/status').read_text()
                                    match = re.search(r'^NSpid:\s+(.+)$',status,re.M)
                                    if match: namespaces.extend(int(value) for value in match[1].split())
                                except FileNotFoundError: pass
                            self.assertIn(child.pid, [*observed,*namespaces])
                            break
                        time.sleep(.01)
                    else: self.fail('Owned project process was not observed')
                    self.assertIsNone(child.poll())
                finally:
                    child.terminate(); child.wait(timeout=3)
                guard.check_runtime_stopped(root)
