"""Verify the local registration, OS socket owner, scope and operator generation."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest

from lion_studio.studio_lifecycle import ControlRegistration, Scope, _operation_lock


@unittest.skipUnless(os.name == "nt" or sys.platform.startswith("linux"), "Desktop process identity")
class LocalControlTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = self.root / "data"
        self.server = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        self.port = self.server.server_port
        self.server.self_workspace = SimpleNamespace(root=self.root)
        self.server.store = SimpleNamespace(workspace=self.workspace)
        self.scope = self.scope_for(self.workspace)
        self.addCleanup(self.server.server_close)

    def scope_for(self, workspace):
        scope = Scope(self.root, workspace, self.port)
        self.addCleanup(shutil.rmtree, scope.directory)
        return scope

    def test_unregistered_port_cannot_be_opened_or_stopped(self):
        self.assertEqual(self.scope.inspect()["state"], "OCCUPIED")
        result, ok = self.scope.operate("stop", expected_instance="0" * 64)
        self.assertFalse(ok)
        self.assertFalse(result["can_open"])
        self.assertFalse(result["can_stop"])
        self.assertTrue(self.server.socket.fileno() >= 0)

    def start_serving(self):
        reg = ControlRegistration(self.scope, self.server.shutdown)
        def run():
            self.server.serve_forever(poll_interval=.05)
            self.server.server_close()
            reg.close(completed=True)
        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        def cleanup():
            if worker.is_alive():
                self.server.shutdown()
            worker.join(2)
        self.addCleanup(cleanup)
        return reg

    def test_stale_click_different_workspace_and_cooperative_close(self):
        self.start_serving()
        target = self.scope.inspect()
        ref = self.scope.instance_ref(target)
        self.assertEqual((target["pid"], target["state"]), (os.getpid(), "RUNNING"))
        self.assertTrue(target["can_stop"])
        for invalid in (None, "previous-instance"):
            status, ok = self.scope.operate("stop", expected_instance=invalid)
            self.assertFalse(ok)
            self.assertEqual(status["reason"], "INSTANCE_CONFIRMATION_MISMATCH")
        sibling = self.scope_for(self.root / "elsewhere")
        self.assertFalse(sibling.operate("stop", expected_instance=ref)[1])
        self.scope.write("stop", {"generation": "0" * 64})
        self.assertTrue(self.scope.inspect()["can_stop"])
        status, ok = self.scope.operate("stop", expected_instance=ref, wait=3)
        self.assertTrue(ok)
        self.assertEqual(status["state"], "STOPPED")
        self.assertEqual(self.scope.read("closed")["generation"], target["generation"])
        self.assertTrue(self.scope.operate("stop")[1])

    def test_corrupt_and_reused_pid_are_refused(self):
        self.start_serving()
        original = self.scope.read("active")
        wrong_birth = {**original["identity"], "birth": original["identity"]["birth"] + 1}
        for damage in ({"pid": None}, {"pid": -1}, {"generation": []},
                       {"identity": wrong_birth}, {"scope": {}}):
            self.scope.write("active", {**original, **damage})
            self.assertFalse(self.scope.inspect()["can_stop"])
        self.scope.write("active", original)
        self.assertTrue(self.scope.inspect()["can_stop"])

    def test_concurrent_operator_cannot_start_second_instance(self):
        self.server.server_close()
        with _operation_lock(self.scope.directory / "operation.lock"):
            with self.assertRaisesRegex(ValueError, "CONTROL_OPERATION_IN_PROGRESS"):
                self.scope.operate("start")
        self.assertTrue(self.scope.inspect()["can_start"])


if __name__ == "__main__":
    unittest.main()
