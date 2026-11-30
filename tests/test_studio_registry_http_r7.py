"""R7's real HTTP boundary, source-bound default, visual merge and routed spawn."""
import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from lion_studio.server import StudioHTTPServer, ROOT


class RegistryHTTPR7Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name) / "source"
        cls.root.mkdir()
        (cls.root / "run_studio.py").write_text("def main(value: int) -> int:\n    return value + 1\n", encoding="utf-8")
        (cls.root / "pyproject.toml").write_text('[project]\nname="fixture"\nversion="0.1"\n', encoding="utf-8")
        (cls.root / "configs").mkdir()
        (cls.root / "src/lion_studio").mkdir(parents=True)
        (cls.root / "src/lion_studio/__init__.py").write_text('"""Fixture."""\n', encoding="utf-8")
        (cls.root / "configs/artifact-metaform.json").write_bytes((ROOT / "configs/artifact-metaform.json").read_bytes())
        cls.server = StudioHTTPServer(("127.0.0.1", 0), Path(cls.temp.name) / "workspace", source_root=cls.root)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join(); cls.temp.cleanup()

    def request(self, path, body=None, token=True, headers=None):
        h = {"Content-Type": "application/json", **({"X-Lion-Token": self.server.token} if token else {})}
        h.update(headers or {})
        request = urllib.request.Request(self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=h)
        try:
            response = urllib.request.urlopen(request, timeout=30)
        except urllib.error.HTTPError as error:
            response = error
        data = response.read()
        return response.status, json.loads(data) if "application/json" in response.headers.get("Content-Type", "") else data

    def put(self, identity, **values):
        code, result = self.request("/api/registry/put", {"artifact": {"identity_ref": identity, "name": identity, "kind": "component", **values}, "expected_revision": 0})
        self.assertEqual(code, 200, result)
        return result["artifact"]

    def test_default_self_project_and_refresh_is_preview(self):
        code, state = self.request("/api/state")
        self.assertEqual(code, 200)
        self.assertIn("self_spawn", state["project"]["metadata"])
        before = copy.deepcopy(state["project"])
        code, refreshed = self.request("/api/registry/self-refresh", {"max_files": 100, "max_artifacts": 20})
        self.assertEqual(code, 200, refreshed)
        self.assertEqual(refreshed["status"], "PREVIEW")
        self.assertFalse(refreshed["saved_design"])
        reference = refreshed["project"]["metadata"]["self_reading"]["composition_root"]["call_edges_ref"]
        code, snapshot = self.request("/api/architecture/catalog?catalog_id=" + reference["catalog_id"] + "&revision=" + str(reference["revision"]))
        self.assertEqual(code, 200, snapshot)
        self.assertEqual(snapshot["revision"], reference["revision"])
        from lion_studio.store import digest
        self.assertEqual(digest(snapshot["metadata"]["self_reading_composition_root"]["call_edges"]), reference["sha256"])
        self.assertEqual(self.request("/api/project?id=" + before["project_id"])[1]["project"], before)
        code, info = self.request("/api/registry/workspace")
        self.assertEqual(code, 200, info)
        self.assertEqual(Path(info["database"]).name, "studio.sqlite3")

    def test_real_visual_merge_history_analysis_and_stale_batch(self):
        a = self.put("http:a", payload={"parameters": {"value": {"type": "integer", "value": 0}}})
        b = self.put("http:b")
        code, edge = self.request("/api/registry/link", {"relation": {"source": a["id"], "target": b["id"], "kind": "uses"}, "expected_revision": 0})
        self.assertEqual(code, 200, edge)
        code, projection = self.request("/api/registry/project", {"id": a["id"], "depth": 1})
        self.assertEqual(code, 200, projection)
        draft = projection["project"]
        stale = copy.deepcopy(draft)
        next(x for x in draft["artifacts"] if x["id"] == a["id"])["name"] = "Po edycji sceny"
        code, merged = self.request("/api/registry/merge-view", {"project": draft})
        self.assertEqual(code, 200, merged)
        self.assertEqual(merged["status"], "MERGED")
        self.assertEqual(self.request("/api/registry/history?id=" + a["id"])[1]["total"], 2)
        self.assertEqual(self.request("/api/registry/merge-view", {"project": stale})[0], 409)
        code, analysis = self.request("/api/registry/analyze", {"id": a["id"], "kind": "impact", "expected_revision": 2})
        self.assertEqual(code, 200, analysis)
        self.assertTrue(self.request("/api/registry/analyses?id=" + a["id"])[1]["items"])
        self.assertEqual(self.request("/api/registry/query?limit=true")[0], 400)

    def test_routed_spawn_has_receipt_and_exact_retry(self):
        before = {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        code, result = self.request("/api/registry/spawn", {"binding_id": "http-spawn"})
        self.assertEqual(code, 200, result)
        self.assertEqual(result["status"], "PREPARED")
        self.assertEqual(result["generation"], 1)
        self.assertFalse(result["coverage"]["runnable_distribution_claimed"])
        self.assertEqual(result["routing_receipt"]["provider_ref"], "studio.spawn.prepare")
        self.assertEqual(result["routing_receipt"]["effects"], "CODE_CHANGE")
        retry_code, retry = self.request("/api/registry/spawn", {"binding_id": "http-spawn"})
        self.assertEqual(retry_code, 200, retry)
        self.assertEqual(retry["generation"], 1)
        self.assertEqual(retry["source_digest"], result["source_digest"])
        self.assertEqual(before, {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        self.assertEqual(self.request("/api/registry/get?id=" + result["artifact_id"])[1]["artifact"]["scope"], "CANDIDATE")

    def test_all_registry_writes_still_require_token_and_origin(self):
        for operation, body in (("sync", {}), ("self-refresh", {}), ("spawn", {"binding_id": "forbidden"}), ("merge-view", {}), ("default-project", {}), ("git-observe", {})):
            self.assertEqual(self.request("/api/registry/" + operation, body, token=False)[0], 403)
            self.assertEqual(self.request("/api/registry/" + operation, body, headers={"Origin": "https://outside.example"})[0], 403)
        self.assertEqual(self.request("/api/registry/query", headers={"Host": "outside.example"})[0], 403)

    def test_git_unavailable_is_observation_and_revision_graph_survives(self):
        a = self.put("http:idea", kind="idea", modality="HYPOTHESIS")
        code, observed = self.request("/api/registry/git-observe", {"limit": 10})
        self.assertEqual(code, 200, observed)
        self.assertEqual(observed["status"], "UNAVAILABLE")
        code, versions = self.request("/api/registry/versions?id=" + a["id"])
        self.assertEqual(code, 200, versions)
        self.assertEqual(len(versions["versions"]), 1)
        self.assertEqual(versions["git"]["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
