"""Scope, expiration and independent authority of Studio process controls."""
import http.client
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from lion_studio.meta_operator import issue_web_code
from lion_studio.server import StudioHTTPServer
from lion_studio.source_workspace import SourceWorkspace


class OperatorControlPanelTests(unittest.TestCase):
    def test_scoped_cli_copy_and_separate_decision_submission(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('Node is required for the operator panel fixture')
        fixture = Path(__file__).parent / 'fixtures' / 'meta_sbom_operator_ui.cjs'
        result = subprocess.run([node, str(fixture)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class OperatorControlHttpTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "studio"
        self.workspace = Path(tmp.name) / "workspace"
        (self.root / "src/lion_studio").mkdir(parents=True)
        (self.root / "run_studio.py").write_text("# test launcher\n")
        (self.root / "src/lion_studio/server.py").write_text("# test server\n")
        self.server = StudioHTTPServer(("127.0.0.1", 0), self.workspace, source_root=self.root)
        self.addCleanup(self.server.server_close)
        thread = Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.owner = SourceWorkspace(self.workspace, self.root)

    def request(self, payload=None, code=None, session=True):
        headers = {}
        if session:
            headers["X-Lion-Token"] = self.server.token
        if code:
            headers["X-Lion-Meta-Operator"] = code
        with self.subTest(action=payload.get("action") if payload else "status"):
            connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
            try:
                if payload is None:
                    connection.request("GET", "/api/meta-sbom/status", headers=headers)
                else:
                    headers["Content-Type"] = "application/json"
                    connection.request("POST", "/api/meta-sbom/control", json.dumps(payload), headers)
                response = connection.getresponse()
                return response.status, json.loads(response.read())
            finally:
                connection.close()

    def test_control_requires_both_session_and_single_use_action_code(self):
        self.assertEqual(self.request(session=False)[0], 403)
        status, initial = self.request()
        self.assertEqual(status, 200)
        self.assertTrue(initial["protected"])
        g = initial["generation"]
        pause = {"action": "pause", "expected_generation": g}
        self.assertEqual(self.request(pause)[0], 403)
        code = issue_web_code(self.workspace, self.root, "pause", None, g)
        self.assertEqual(self.request(pause, code, session=False)[0], 403)
        self.assertEqual(self.request(dict(pause, action="resume"), code)[0], 403)
        status, changed = self.request(pause, code)
        self.assertEqual(status, 200)
        self.assertTrue(changed["paused"])
        self.assertEqual(self.request(pause, code)[0], 403)
        self.assertNotIn(code, json.dumps(changed))

    def test_code_cannot_be_used_for_a_second_plan_or_after_its_expiry(self):
        first = self.owner.plan_create_text("first.txt", "green\n")["meta_sbom"]["digest"]
        other = self.owner.plan_create_text("other.txt", "green\n")["meta_sbom"]["digest"]
        g = self.owner.meta_sbom.status()["generation"]
        command = {"action": "approve", "digest": first, "expected_generation": g}
        code = issue_web_code(self.workspace, self.root, "approve", first, g)
        self.assertEqual(self.request(dict(command, digest=other), code)[0], 403)
        with patch("lion_studio.meta_operator.time.time", return_value=4_000_000_000):
            self.assertEqual(self.request(command, code)[0], 403)
        self.assertTrue(all(r["state"] == "PENDING" for r in self.owner.meta_sbom.status()["requests"]))
        self.assertFalse((self.root / "first.txt").exists())
        self.assertFalse((self.root / "other.txt").exists())
