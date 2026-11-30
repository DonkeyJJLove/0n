import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from uuid import uuid4
from unittest.mock import patch

from lion_studio.server import StudioHTTPServer


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.server = StudioHTTPServer(("127.0.0.1", 0), cls.temp.name)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.temp.cleanup()

    def request(self, path, body=None, token=True, headers=None):
        h = {"Content-Type": "application/json"}
        if token:
            h["X-Lion-Token"] = self.server.token
        h.update(headers or {})
        request = urllib.request.Request(self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=h)
        try:
            response = urllib.request.urlopen(request, timeout=5)
        except urllib.error.HTTPError as exc:
            response = exc
        data = response.read()
        return response.status, json.loads(data) if "application/json" in response.headers.get("Content-Type", "") else data

    def test_full_project_cycle_and_assistant_export(self):
        code, value = self.request("/api/new", {"template": "demo"})
        self.assertEqual(code, 200, value)
        p = value["project"]
        p["name"] = "Badanie — zależności"
        code, saved = self.request("/api/project", {"project": p, "expected_revision": p["revision"], "reason": "Sprawdzenie edycji"})
        self.assertEqual(code, 200, saved)
        self.assertEqual(saved["project"]["revision"], 2)
        code, conflict = self.request("/api/project", {"project": p, "expected_revision": 1})
        self.assertEqual(code, 409)
        code, data = self.request(f"/api/export?project_id={p['project_id']}&format=assistant")
        self.assertEqual(code, 200)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            doc = json.loads(archive.read("project.json"))
            self.assertEqual(doc["name"], p["name"])
            self.assertEqual(len(archive.read("events.jsonl").decode().splitlines()), 2)
            self.assertIn("revisions/000001.json", archive.namelist())
            self.assertTrue(json.loads(archive.read("integrity.json"))["valid"])

    def test_gate_simulation_is_not_persistent_mutation(self):
        _, value = self.request("/api/new", {"template": "demo"})
        p = value["project"]
        code, simulation = self.request("/api/simulate", {"project": p, "max_steps": 10})
        self.assertEqual(code, 200, simulation)
        _, after = self.request("/api/project?id=" + p["project_id"])
        self.assertEqual(after["project"], p)
        self.assertEqual(len(after["events"]), 1)

    def test_schedule_scenario_and_export_do_not_change_project(self):
        from lion_studio.model import normalize_workspace
        p = normalize_workspace({"project_id": str(uuid4()), "name": "Plan dwóch prac",
            "artifacts": [
                {"id": "a", "name": "Badanie", "metadata": {"timing": {"duration": 2, "unit": "s"}}},
                {"id": "b", "name": "Budowa", "metadata": {"timing": {"duration": 3, "unit": "s", "deadline": 8}}}],
            "relations": [{"id": "r", "source": {"artifact_id": "a"}, "target": {"artifact_id": "b"},
                "source_revision": 1, "target_revision": 1, "metadata": {"timing": {"kind": "FS", "lag": 0, "unit": "s"}}}]})
        code, created = self.request("/api/import/save", {"document": p})
        self.assertEqual(code, 200, created)
        p = created["project"]
        code, baseline = self.request("/api/schedule", {"project": p})
        self.assertEqual(code, 200, baseline)
        self.assertEqual(baseline["makespan"], 5)
        code, scenario = self.request("/api/schedule", {"project": p, "duration_overrides": {"a": {"value": 7000, "unit": "ms"}}})
        self.assertEqual(code, 200, scenario)
        self.assertEqual(scenario["makespan"], 10)
        self.assertTrue(next(t for t in scenario["tasks"] if t["artifact_id"] == "b")["deadline_missed"])
        _, current = self.request("/api/project?id=" + p["project_id"])
        self.assertEqual(current["project"], p)
        self.assertEqual(len(current["events"]), 1)
        _, data = self.request(f"/api/export?project_id={p['project_id']}&format=assistant")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertEqual(json.loads(archive.read("schedule.json"))["makespan"], 5)
        bad = json.loads(json.dumps(p))
        bad["artifacts"][0]["metadata"]["timing"]["duration"] = True
        self.assertEqual(self.request("/api/schedule", {"project": bad})[0], 422)
        self.assertEqual(self.request("/api/schedule", {"project": p}, token=False)[0], 403)

    def test_token_origin_host_and_traversal(self):
        self.assertEqual(self.request("/api/new", {"template": "blank"}, token=False)[0], 403)
        self.assertEqual(self.request("/api/state", headers={"Origin": "https://other.example"})[0], 403)
        self.assertEqual(self.request("/api/state", headers={"Host": "attacker.example"})[0], 403)
        self.assertEqual(self.request("/%2e%2e/server.py")[0], 404)

    def test_invalid_project_does_not_create_history(self):
        before = len(self.server.store.list_projects())
        code, value = self.request("/api/import/save", {"document": {"schema": "unknown", "artifacts": []}})
        self.assertEqual(code, 400, value)
        self.assertEqual(len(self.server.store.list_projects()), before)

    def test_r1_fixture_import_as_new_project(self):
        from lion_studio.server import ROOT
        doc = json.loads((ROOT / "examples/mosaic_fixture.json").read_text(encoding="utf-8"))
        code, value = self.request("/api/import/save", {"document": doc})
        self.assertEqual(code, 200, value)
        self.assertEqual(value["project"]["schema"], "lion.polyhedral.studio/v2")
        self.assertGreater(len(value["project"]["artifacts"]), 1)

    def test_materializer_is_candidate_zip(self):
        _, state = self.request("/api/state")
        code, data = self.request(f"/api/export?project_id={state['project']['project_id']}&format=materialize")
        self.assertEqual(code, 200, data if isinstance(data, dict) else "")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertIn("project.snapshot.json", archive.namelist())
            self.assertTrue(all(not name.startswith("/") and ".." not in name.split("/") for name in archive.namelist()))

    def test_reject_non_loopback_server(self):
        with self.assertRaises(ValueError):
            StudioHTTPServer(("0.0.0.0", 0), self.temp.name)

    def test_startup_with_ascii_redirected_console(self):
        from lion_studio.server import main
        from pathlib import Path
        with tempfile.TemporaryDirectory() as temp:
            raw = io.BytesIO()
            with io.TextIOWrapper(raw, encoding="ascii") as output:
                with patch("sys.stdout", output), patch("sys.stderr", output), patch.object(StudioHTTPServer, "serve_forever"):
                    main(["--no-browser", "--port", "0", "--workspace", str(Path(temp) / "źródła")])
                output.flush()
                self.assertIn(b"http://127.0.0.1:", raw.getvalue())
                self.assertIn(b"Ctrl+C", raw.getvalue())


if __name__ == "__main__":
    unittest.main()
