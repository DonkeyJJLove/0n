import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

class GatewayGuardTests(unittest.TestCase):
    @unittest.skipIf(os.name=='nt','Linux process observation; Windows owner SID requires native token')
    def test_orphan_project_gateway_is_observed_and_guard_does_not_terminate_it(self):
        helpers=Path(__file__).resolve().parents[1]/'tools/r16_2_upgrade';sys.path.insert(0,str(helpers))
        spec=importlib.util.spec_from_file_location('guard_r166',helpers/'r16_6_runtime_guard.py');guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
        with tempfile.TemporaryDirectory(prefix='r166-guard-') as tmp:
            root=Path(tmp);script=root/'runtime_gateway.py';script.write_text('import time\ntime.sleep(30)\n')
            child=subprocess.Popen([sys.executable,'-B',str(script)])
            try:
                deadline=time.monotonic()+3
                while time.monotonic()<deadline:
                    try:guard.check_runtime_stopped(root)
                    except ValueError as error:
                        self.assertIn(str(child.pid),str(error));break
                    time.sleep(.01)
                else:self.fail('Gateway was not observed')
                self.assertIsNone(child.poll())
            finally:child.terminate();child.wait(timeout=3)
            guard.check_runtime_stopped(root)
