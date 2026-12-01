"""Cross the persisted overlay, live projection, history, and public transfer over HTTP."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lion_studio.server import StudioHTTPServer


class LiveOperatorHTTPTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)

    def serve(self, name):
        root = self.root / (name + "-source")
        root.mkdir(exist_ok=True)
        (root / "run_studio.py").write_text("value = 1\n", encoding="utf-8")
        s = StudioHTTPServer(("127.0.0.1", 0), self.root / (name + "-db"), source_root=root)
        thread = threading.Thread(target=s.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return s, root

    def request(self, s, path, body=None, expected=200, raw=False):
        req = Request(f"http://127.0.0.1:{s.server_port}" + path,
                      headers={"Content-Type":"application/json","X-Lion-Token":s.token},
                      data=None if body is None else json.dumps(body).encode())
        try:
            res = urlopen(req, timeout=10)
        except HTTPError as error:
            res = error
        with res:
            data = res.read()
            self.assertEqual(res.status, expected, data[:400])
        return data if raw else json.loads(data)

    def generation(self, server, pid):
        self.request(server, "/api/live/reconcile", {"project_id":pid})
        deadline = time.monotonic() + 10
        query = urlencode({"project_id":pid})
        while time.monotonic() < deadline:
            status = self.request(server, "/api/live/status?" + query)
            if not status.get("checking"):
                self.assertEqual(status["status"], "READY", status.get("conflicts") or status.get("reason"))
                return status["generation"]
            time.sleep(.025)
        self.fail("Generation did not settle")

    def view(self, server, pid, generation):
        query = urlencode({"project_id":pid, "generation":generation})
        return self.request(server, "/api/live/view?" + query)["project"]

    def artifact(self, project):
        return next(a for a in project["artifacts"] if a["name"] == "file.py")

    def test_operator_edit_stale_save_rebase_history_and_transfer(self):
        s, root = self.serve("original")
        pid = self.request(s, "/api/projects")["default_project_id"]
        file = root / "file.py"
        file.write_text("version = 1")
        g1 = self.generation(s, pid)
        initial = self.view(s,pid,g1)
        initial_pos = self.artifact(initial)["position"]
        before = deepcopy(initial)
        self.artifact(before).update(position=[3,4,5],description="Ręczna adnotacja")
        saved = self.request(s,"/api/project",{"project":before,"expected_revision":before["revision"]})["project"]
        self.assertEqual(saved["revision"],initial["revision"]+1)
        g2 = self.generation(s,pid)
        live = self.view(s,pid,g2)
        self.assertEqual(self.artifact(live)["position"],[3,4,5])
        self.assertEqual(self.artifact(live)["description"],"Ręczna adnotacja")
        self.assertEqual(self.artifact(self.view(s,pid,g1))["position"],initial_pos)

        file.write_text("version = 2")
        g3 = self.generation(s,pid)
        self.assertGreater(g3,g2)
        self.artifact(live)["position"] = [7,8,9]
        self.request(s,"/api/project",{"project":live,"expected_revision":live["revision"]},expected=409)
        # Reapply only the intended field to the current source, preserving its new SHA.
        rebased = self.view(s,pid,g3)
        self.assertNotEqual(self.artifact(rebased)["metadata"]["source_binding"]["sha256"],
                            self.artifact(live)["metadata"]["source_binding"]["sha256"])
        self.artifact(rebased)["position"] = [7,8,9]
        self.request(s,"/api/project",{"project":rebased,"expected_revision":rebased["revision"]})
        g4 = self.generation(s,pid)
        self.assertEqual(self.artifact(self.view(s,pid,g4))["position"],[7,8,9])
        self.assertEqual(self.artifact(self.view(s,pid,g2))["position"],[3,4,5])

        other,_ = self.serve("clean")
        url = "/api/project-definition?" + urlencode({"project_id":pid})
        public = self.request(s,url,raw=True)
        self.assertNotIn(str(root).encode(),public)
        reply = self.request(other,"/api/project-definition/import",
                             {"definition":json.loads(public),"expected_revision":0})
        self.assertEqual(reply["status"],"CREATED")
        self.assertEqual(self.request(other,url,raw=True), public)
