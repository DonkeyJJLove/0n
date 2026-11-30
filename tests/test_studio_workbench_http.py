import copy
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch
from pathlib import Path

from lion_studio.catalog_store import CatalogStore
from lion_studio.evolution import default_process
from lion_studio.server import StudioHTTPServer


def small_catalog():
    return {"schema": "lion.architecture/v1", "catalog_id": "http:architecture", "name": "Źródło i projekt", "repositories": [], "layers": [],
            "nodes": [{"id": "app", "name": "Aplikacja", "kind": "application", "parent_id": None, "layer_ids": [], "semantic": {"role": "korzeń"}},
                      {"id": "file", "name": "model.py", "kind": "file", "parent_id": "app", "layer_ids": [], "source": {"path": "model.py", "commit": "a" * 40}, "semantic": {"role": "model źródłowy"}}],
            "relations": [{"id": "rel", "source": "app", "target": "file", "kind": "defines", "qualification": "STATIC_CANDIDATE"}],
            "processes": [], "sources": [], "coverage": {"status": "TEST_FIXTURE"}}


class WorkbenchHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.server = StudioHTTPServer(("127.0.0.1", 0), self.temp.name)
        self.server._catalogs = CatalogStore(self.temp.name, seed=False)
        self.server.catalogs.save(small_catalog())
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self, path, data=None, token=True):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Lion-Token"] = self.server.token
        request = urllib.request.Request(self.url + path, data=json.dumps(data).encode() if data is not None else None, headers=headers)
        try:
            response = urllib.request.urlopen(request, timeout=20)
        except urllib.error.HTTPError as exc:
            response = exc
        return response.status, json.loads(response.read())

    def test_query_roots_paging_node_and_catalog_history(self):
        status, roots = self.request("/api/architecture/query?catalog_id=http:architecture&parent_id=")
        self.assertEqual(status, 200)
        self.assertEqual([n["id"] for n in roots["items"]], ["app"])
        _, all_nodes = self.request("/api/architecture/query?catalog_id=http:architecture&limit=1")
        self.assertEqual(all_nodes["total"], 2)
        self.assertEqual(len(all_nodes["items"]), 1)
        _, node = self.request("/api/architecture/node?catalog_id=http:architecture&node_id=file")
        self.assertEqual(node["node"]["source"]["commit"], "a" * 40)
        self.assertEqual(self.request("/api/architecture/history?catalog_id=http:architecture")[1]["history"][0]["revision"], 1)

    def test_catalog_updates_guard_revisions_and_restore(self):
        doc = self.server.catalogs.get("http:architecture")
        doc["name"] = "Zmieniony projekt"
        self.assertEqual(self.request("/api/architecture/update", {"catalog": doc, "expected_revision": 1})[1]["revision"], 2)
        self.assertEqual(self.request("/api/architecture/update", {"catalog": doc, "expected_revision": 1})[0], 409)
        self.assertEqual(self.request("/api/architecture/restore", {"catalog_id": doc["catalog_id"], "revision": 1, "expected_revision": 2})[1]["revision"], 3)
        self.assertEqual(self.server.catalogs.get(doc["catalog_id"])["name"], "Źródło i projekt")

    def test_3d_view_edits_roundtrip_preserves_source_and_complete_catalog(self):
        code, response = self.request("/api/architecture/view", {"catalog_id": "http:architecture", "node_id": "app", "depth": 1})
        self.assertEqual(code, 200, response)
        project = response["project"]
        node = next(a for a in project["artifacts"] if a["metadata"]["catalog_node_id"] == "file")
        node["name"] = "Proponowany moduł"
        node["metadata"]["timing"] = {"duration": 5, "unit": "s", "release": 0}
        code, summary = self.request("/api/architecture/merge-view", {"catalog_id": "http:architecture", "project": project, "expected_revision": 1})
        self.assertEqual(code, 200, summary)
        doc = self.server.catalogs.get("http:architecture")
        self.assertEqual(len(doc["nodes"]), 2)
        source_node = next(n for n in doc["nodes"] if n["id"] == "file")
        self.assertEqual(source_node["source"]["commit"], "a" * 40)
        self.assertEqual(source_node["name"], "model.py")
        self.assertEqual(source_node["design"]["name"], "Proponowany moduł")
        reopened = self.request("/api/architecture/view", {"catalog_id": "http:architecture", "node_id": "app", "depth": 1})[1]["project"]
        self.assertTrue(any(a["name"] == "Proponowany moduł" for a in reopened["artifacts"]))
        restored = next(a for a in reopened["artifacts"] if a["metadata"]["catalog_node_id"] == "file")
        self.assertEqual(restored["metadata"]["timing"]["duration"], 5)
        self.assertEqual(restored["metadata"]["source_binding"]["commit"], "a" * 40)

    def test_saved_process_reopens_and_simulation_is_archived(self):
        doc = self.server.catalogs.get("http:architecture")
        process = default_process(doc)
        process["name"] = "Własny proces"
        doc["processes"] = [process]
        self.server.catalogs.save(doc, 1)
        _, response = self.request("/api/evolution/default?catalog_id=http:architecture")
        self.assertEqual(response["process"]["name"], "Własny proces")
        _, result = self.request("/api/evolution/simulate", {"process": process, "generations": 2})
        self.assertEqual(result["effect"], "SIMULATION_ONLY")
        self.assertEqual(len(result["generations"]), 2)
        self.assertEqual(len(self.request("/api/evolution/runs?catalog_id=http:architecture")[1]["runs"]), 1)
        saved = self.request("/api/evolution/run?run_id=" + result["archive_ref"])[1]
        self.assertEqual(saved["events"], result["events"])

    def test_navigation_is_pinned_lazy_and_does_not_write_catalog_revisions(self):
        payload = {"catalog_id": "http:architecture", "revision": 1, "node_id": "app"}
        code, result = self.request("/api/architecture/navigate", payload)
        self.assertEqual(code, 200, result)
        self.assertEqual(result["project"]["metadata"]["navigation"]["total_children"], 1)
        self.assertEqual(result["draft"]["nodes"], [])
        # A concurrent catalog change cannot silently move a pinned source view.
        catalog = self.server.catalogs.get(payload["catalog_id"])
        catalog["name"] = "Newer revision"
        self.server.catalogs.save(catalog, 1)
        code, leaf = self.request("/api/architecture/navigate", {**payload, "node_id": "file", "project": result["project"], "prior_draft": result["draft"]})
        self.assertEqual(code, 200, leaf)
        self.assertEqual(leaf["project"]["metadata"]["navigation"]["status"], "EMPTY_LEAF")
        self.assertEqual(leaf["project"]["metadata"]["navigation"]["revision"], 1)
        self.assertEqual(len(self.server.catalogs.history(payload["catalog_id"])), 2)
        self.assertEqual(self.request("/api/architecture/navigate", {**payload, "revision": True})[0], 400)
        self.assertEqual(self.request("/api/architecture/navigate", payload, token=False)[0], 403)

    def test_manual_artifact_and_offscreen_edits_survive_navigation_and_merge(self):
        from lion_studio.seeds import _artifact
        payload = {"catalog_id": "http:architecture", "revision": 1, "node_id": "app"}
        first = self.request("/api/architecture/navigate", payload)[1]
        project = first["project"]
        next(a for a in project["artifacts"] if a["id"] == "file")["name"] = "Edited file"
        manual = _artifact("manual-child", "My contract", "contract", "app")
        manual["metadata"].update(catalog_node_id="manual-child", manual_design=True, navigation_role="child")
        project["artifacts"].append(manual)
        code, inside = self.request("/api/architecture/navigate", {**payload, "node_id": "manual-child", "project": project, "prior_draft": first["draft"]})
        self.assertEqual(code, 200, inside)
        self.assertEqual(inside["project"]["metadata"]["navigation"]["node_id"], "manual-child")
        code, saved = self.request("/api/architecture/merge-view", {"catalog_id": payload["catalog_id"], "expected_revision": 1, "project": inside["project"]})
        self.assertEqual(code, 200, saved)
        catalog = self.server.catalogs.get(payload["catalog_id"])
        self.assertEqual(len(catalog["nodes"]), 3)
        self.assertEqual(next(n for n in catalog["nodes"] if n["id"] == "file")["design"]["name"], "Edited file")
        self.assertEqual(next(n for n in catalog["nodes"] if n["id"] == "manual-child")["parent_id"], "app")
        self.assertEqual(self.request("/api/architecture/merge-view", {"catalog_id": payload["catalog_id"], "expected_revision": 1, "project": inside["project"]})[0], 409)

    def test_same_commit_reindex_preserves_manual_work_and_processes(self):
        doc = self.server.catalogs.get("http:architecture")
        doc["nodes"][1]["design"] = {"name": "Moja koncepcja"}
        doc["processes"] = [default_process(doc)]
        self.server.catalogs.save(doc, 1)
        with patch("lion_studio.repositories.index_repository", return_value=small_catalog()):
            code, result = self.request("/api/repositories/index", {"path": self.temp.name})
        self.assertEqual(code, 200, result)
        saved = self.server.catalogs.get(doc["catalog_id"])
        self.assertEqual(saved["nodes"][1]["design"]["name"], "Moja koncepcja")
        self.assertEqual(len(saved["processes"]), 1)

    def test_new_routes_require_token_and_reject_malformed_input(self):
        self.assertEqual(self.request("/api/evolution/simulate", {"process": default_process()}, token=False)[0], 403)
        self.assertEqual(self.request("/api/architecture/import", {"catalog": []})[0], 400)
        doc = small_catalog()
        doc["nodes"][0]["semantic"] = []
        self.assertEqual(self.request("/api/architecture/import", {"catalog": doc})[0], 400)

    def test_local_document_index_query_and_3d_navigation_are_not_empty(self):
        root = Path(self.temp.name) / "writeups"
        (root / "badania").mkdir(parents=True)
        (root / "badania" / "model.md").write_text("# Hipoteza\n## Test\n", encoding="utf-8")
        code, summary = self.request("/api/repositories/index", {"path": str(root), "source_mode": "filesystem"})
        self.assertEqual(code, 200, summary)
        self.assertEqual(summary["node_count"], 5)
        cid = summary["catalog_id"]
        _, result = self.request("/api/architecture/query?" + urllib.parse.urlencode({"catalog_id": cid, "parent_id": ""}))
        source_root = result["items"][0]
        code, view = self.request("/api/architecture/navigate", {"catalog_id": cid, "revision": summary["revision"], "node_id": source_root["id"]})
        self.assertEqual(code, 200, view)
        self.assertEqual(view["project"]["metadata"]["navigation"]["loaded_children"], 1)
        self.assertTrue(any(node["name"] == "badania" for node in view["project"]["artifacts"]))
        self.assertEqual(view["project"]["metadata"]["navigation"]["source_location"]["identity"], "LOCAL_FILESYSTEM_SNAPSHOT")

    def test_unknown_git_index_is_rejected_without_persisting_empty_catalog(self):
        before = self.server.catalogs.list_catalogs()
        empty = small_catalog()
        empty.update(catalog_id="failed:index", nodes=[], relations=[], coverage={"status": "UNKNOWN", "diagnostics": ["GIT_OWNERSHIP_UNKNOWN"]})
        with patch("lion_studio.repositories.index_repository", return_value=empty):
            code, result = self.request("/api/repositories/index", {"path": self.temp.name, "source_mode": "git"})
        self.assertEqual(code, 400, result)
        self.assertIn("GIT_OWNERSHIP_UNKNOWN", result["error"])
        self.assertEqual(self.server.catalogs.list_catalogs(), before)


if __name__ == "__main__":
    unittest.main()
