"""End-to-end knowledge and algorithm routes exercise the actual routing boundary."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

from lion_studio.server import StudioHTTPServer


class KnowledgeHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.server = StudioHTTPServer(("127.0.0.1", 0), self.temp.name)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)
        self.project = self.server.store.get(self.server.store.list_projects()[0]["id"])
        self.node_id = self.project["artifacts"][0]["id"]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self, path, body=None, token=True):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Lion-Token"] = self.server.token
        request = urllib.request.Request(self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            response = urllib.request.urlopen(request, timeout=10)
        except urllib.error.HTTPError as exc:
            response = exc
        return response.status, json.loads(response.read())

    def description(self):
        return {"title": "Opis HTTP", "purpose": "Test przypięcia opisu do konkretnego projektu",
                "target_ref": {"project_id": self.project["project_id"], "artifact_id": self.node_id,
                               "project_revision": self.project["revision"]}}

    def test_description_roundtrip_history_search_and_conflict(self):
        code, first = self.request("/api/knowledge/descriptions", {"document": self.description(), "expected_revision": 0})
        self.assertEqual(code, 200, first)
        changed = dict(first, summary="Nowa hipoteza")
        code, second = self.request("/api/knowledge/descriptions", {"document": changed, "expected_revision": 1})
        self.assertEqual(code, 200, second)
        self.assertEqual(second["revision"], 2)
        code, _ = self.request("/api/knowledge/descriptions", {"document": changed, "expected_revision": 1})
        self.assertEqual(code, 409)
        target = urllib.parse.urlencode({"q": "hipoteza", "target_ref": json.dumps({"project_id": self.project["project_id"], "artifact_id": self.node_id})})
        code, matches = self.request("/api/knowledge/descriptions?" + target)
        self.assertEqual(code, 200, matches)
        self.assertEqual([item["id"] for item in matches["items"]], [first["id"]])
        self.assertEqual(self.request("/api/knowledge/description?id=" + first["id"] + "&revision=1")[1], first)
        self.assertEqual(len(self.request("/api/knowledge/history?id=" + first["id"])[1]["items"]), 2)
        self.assertEqual(self.server.store.get(self.project["project_id"]), self.project)

    def test_token_and_validation_boundaries_cover_new_writes(self):
        code, _ = self.request("/api/knowledge/descriptions", {"document": self.description()}, token=False)
        self.assertEqual(code, 403)
        malformed = self.description(); malformed["semantic_axes"] = {"AUTHORITY": True}
        self.assertEqual(self.request("/api/knowledge/descriptions", {"document": malformed})[0], 400)
        self.assertEqual(self.request("/api/knowledge/descriptions?limit=999")[0], 400)

    def test_algorithm_simulation_is_routed_archived_and_never_saves_project(self):
        candidate = dict(self.project)
        candidate["artifacts"] = [{"id": "a", "parameters": {"x": {"type": "number", "value": 3, "unit": "s"}}},
                                  {"id": "b", "parameters": {"x": {"type": "number", "value": 0, "unit": "s"}}}]
        # This scenario replaces the source-bound scene with two test objects;
        # its relations must refer to that candidate, not the default Studio.
        candidate["relations"] = []
        config = {"name": "Reguła HTTP", "target_ref": {"project_id": candidate["project_id"], "artifact_id": "a", "project_revision": candidate["revision"]},
                  "rules": [{"source": {"artifact_id": "a", "parameter": "x"}, "target": {"artifact_id": "b", "parameter": "x"}, "transform": "scale", "factor": 2, "offset": 1}]}
        code, saved = self.request("/api/knowledge/algorithms", {"document": config})
        self.assertEqual(code, 200, saved)
        self.assertEqual(self.request("/api/knowledge/algorithm?id=" + saved["id"])[1], saved)
        self.assertEqual(self.request("/api/knowledge/algorithms?q=HTTP")[1]["total"], 1)
        code, result = self.request("/api/knowledge/algorithms/simulate", {"config": saved, "project": candidate})
        self.assertEqual(code, 200, result)
        self.assertEqual(result["candidate"]["artifacts"][1]["parameters"]["x"]["value"], 7)
        self.assertEqual(result["qualification"], "SIMULATION_ONLY")
        self.assertEqual(result["runtime_effect"], "NONE")
        receipt = result["routing_receipt"]
        self.assertEqual(receipt["provider_ref"], "algorithm.simulate")
        self.assertEqual(receipt["effects"], "NONE")
        self.assertEqual(receipt["status"], "COMPLETED")
        archived = self.request("/api/core/run?id=" + receipt["run_id"])[1]
        self.assertEqual(archived["receipt"], receipt)
        self.assertEqual(archived["result"]["output_digest"], result["output_digest"])
        self.assertEqual(self.server.store.get(self.project["project_id"]), self.project)


if __name__ == "__main__":
    unittest.main()
