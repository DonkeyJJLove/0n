"""Real loopback HTTP acceptance of the R8 modeling paths on isolated sources."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lion_studio.model import validate_workspace
from lion_studio.server import StudioHTTPServer


class ModelingHTTPR8Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root, self.workspace = self.base / "source", self.base / "workspace"
        self.root.mkdir()
        self.source = '''from utilities import scale

def helper(value: int) -> int:
    return value + 1

def main(value: int = 7) -> int:
    """Entry contract documentation."""
    return helper(scale(value))

def keep():
    return 42
'''
        self.files = {"run_studio.py": 'from core import main\n\nif __name__ == "__main__":\n    main()\n',
            "core.py": self.source,
            "caller.py": 'from core import main\n\ndef launch():\n    return main(4)\n',
            "utilities.py": 'raise RuntimeError("DO_NOT_EXECUTE_SOURCE")\n\ndef scale(value):\n    return value * 2\n',
            "docs/architecture.md": '# Architecture\nSource model.\n\n## Entry contract\n`core.main` accepts an integer.\n'}
        for path, content in self.files.items():
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content.encode("utf-8"))
        self.before = self.snapshot()
        self.server = StudioHTTPServer(("127.0.0.1", 0), self.workspace, source_root=self.root)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)
        self.temp.cleanup()

    def snapshot(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes()
                for path in self.root.rglob("*") if path.is_file()}

    def request(self, path, body=None, *, token=True, headers=None):
        request_headers = {"Content-Type": "application/json"}
        if token:
            request_headers["X-Lion-Token"] = self.server.token
        request_headers.update(headers or {})
        request = Request(self.url + path,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None,
            headers=request_headers)
        try:
            response = urlopen(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            return response.status, json.loads(raw)

    def ok(self, path, body=None, **kwargs):
        status, result = self.request(path, body, **kwargs)
        self.assertEqual(status, 200, (path, result))
        return result

    def source_model(self):
        return self.ok("/api/source/analyze", {"path": "core.py", "symbol": {"qualified_name": "main", "line": 6}})

    def test_source_exploration_function_interior_and_geometry_are_source_read_only(self):
        state = self.ok("/api/state")
        self.assertEqual(state["source_root"], str(self.root))
        info = self.ok("/api/source/info")
        self.assertEqual(info["source_root"], str(self.root))
        self.assertEqual(info["routing_receipt"]["provider_ref"], "source.info")
        listed = self.ok("/api/source/list?" + urlencode({"path": "", "q": "core"}))
        self.assertTrue(any(item["path"] == "core.py" for item in listed["items"]))
        self.assertFalse(any(item["path"] == "caller.py" for item in listed["items"]))
        source = self.ok("/api/source/read?path=core.py")
        self.assertEqual(source["text"], self.source)
        self.assertEqual(source["sha256"], hashlib.sha256(self.source.encode()).hexdigest())
        result = self.source_model()
        self.assertEqual(result["routing_receipt"]["provider_ref"], "source.analyze")
        self.assertEqual(result["routing_receipt"]["effects"], "NONE")
        model = result["project"]
        self.assertEqual([issue for issue in validate_workspace(model) if issue["severity"] == "error"], [])
        selected = next(record for record in model["artifacts"] if record["id"] == model["metadata"]["initial_scope"])
        self.assertEqual(selected["metadata"]["self_source"]["qualified_name"], "main")
        children = [record for record in model["artifacts"] if record["parent_id"] == selected["id"]]
        self.assertTrue({"contract", "document", "code_fragment", "call_site"} <= {record["kind"] for record in children})
        self.assertTrue(any(record["metadata"].get("candidate_path") == "utilities.py" for record in model["artifacts"]))
        self.assertTrue(any(edge["kind"] == "calls_to" for edge in model["relations"]))
        self.assertTrue(all(edge["gate"] == {"op": "literal", "value": False} for edge in model["relations"]))
        moved = deepcopy(model)
        movable = next(record for record in moved["artifacts"] if record["kind"] == "function")
        movable["position"] = [125, 77, -12]
        preview = self.ok("/api/geometry/analyze", {"project": moved, "options": {"relation_kinds": ["*"]}})
        self.assertEqual(preview["status"], "PREVIEW")
        self.assertEqual(preview["project"]["artifacts"], moved["artifacts"])
        applied = self.ok("/api/geometry/analyze", {"project": moved, "options": {"apply": True, "relation_kinds": ["*"]}})
        self.assertEqual(applied["status"], "APPLIED_TO_COPY")
        after = next(record for record in applied["project"]["artifacts"] if record["id"] == movable["id"])
        self.assertNotEqual(after["position"], movable["position"])
        self.assertEqual(after["metadata"]["self_source"], movable["metadata"]["self_source"])
        document = self.ok("/api/source/analyze", {"path": "docs/architecture.md", "symbol": {"qualified_name": "Architecture / Entry contract", "line": 4}})
        self.assertTrue(any(record["kind"] == "document_fragment" for record in document["project"]["artifacts"]))
        self.assertEqual(self.snapshot(), self.before)

    def test_pinned_source_delete_restore_is_routed_and_leaves_callers_unchanged(self):
        reading = self.ok("/api/source/read?path=core.py")
        caller_before = (self.root / "caller.py").read_bytes()
        plan = self.ok("/api/source/plan", {"kind": "delete_symbol", "path": "core.py",
            "expected_sha256": reading["sha256"], "symbol": {"qualified_name": "main", "line": 6}})
        self.assertEqual(self.snapshot(), self.before)
        self.assertEqual(plan["impact"]["caller_rewrite"], "NONE")
        self.assertTrue(any(item["kind"] == "CALL_CANDIDATE" for item in plan["impact"]["items"]))
        receipt = self.ok("/api/source/execute", {"plan_id": plan["plan_id"], "plan_digest": plan["plan_digest"]})
        self.assertEqual(receipt["status"], "APPLIED")
        self.assertEqual(receipt["routing_receipt"]["effects"], "SOURCE_CHANGE")
        self.assertTrue(receipt["readback"]["verified"])
        current = (self.root / "core.py").read_text(encoding="utf-8")
        self.assertNotIn("def main(", current)
        self.assertIn("def helper(", current)
        self.assertIn("def keep(", current)
        self.assertEqual((self.root / "caller.py").read_bytes(), caller_before)
        stale_status, stale = self.request("/api/source/plan", {"kind": "delete_file", "path": "core.py", "expected_sha256": reading["sha256"]})
        self.assertEqual(stale_status, 409, stale)
        restored = self.ok("/api/source/restore", {"receipt_id": receipt["receipt_id"], "receipt_digest": receipt["receipt_digest"]})
        self.assertEqual(restored["status"], "RESTORED")
        self.assertEqual(restored["routing_receipt"]["effects"], "SOURCE_CHANGE")
        duplicate = self.ok("/api/source/restore", {"receipt_id": receipt["receipt_id"], "receipt_digest": receipt["receipt_digest"]})
        self.assertTrue(duplicate["idempotent"])
        self.assertEqual(self.snapshot(), self.before)
        self.assertGreaterEqual(self.ok("/api/source/receipts")["total"], 2)

    def test_project_catalog_archive_is_reversible_read_only_and_has_no_source_effect(self):
        state = self.ok("/api/state")
        default = state["project"]
        blocked, result = self.request("/api/projects/archive", {"project_id": default["project_id"], "expected_revision": default["revision"]})
        self.assertEqual(blocked, 400, result)
        project = self.ok("/api/new", {"template": "blank", "name": "Archive fixture"})["project"]
        archived = self.ok("/api/projects/archive", {"project_id": project["project_id"], "expected_revision": project["revision"]})
        self.assertEqual(archived["source_effect"], "NONE")
        self.assertEqual(archived["project"]["metadata"]["lifecycle"]["status"], "ARCHIVED")
        status, failure = self.request("/api/project", {"project": archived["project"], "expected_revision": archived["project"]["revision"]})
        self.assertEqual(status, 409, failure)
        self.assertFalse(any(row["id"] == project["project_id"] for row in self.ok("/api/projects")["projects"]))
        self.assertTrue(any(row["id"] == project["project_id"] and row["archived"] for row in self.ok("/api/projects?include_archived=true")["projects"]))
        restored = self.ok("/api/projects/restore-archive", {"project_id": project["project_id"], "expected_revision": archived["project"]["revision"]})
        self.assertEqual(restored["project"]["metadata"]["lifecycle"]["status"], "ACTIVE")
        events = self.ok("/api/events?" + urlencode({"project_id": project["project_id"]}))["events"]
        self.assertEqual([event["operation"] for event in events][-2:], ["archive", "restore_archive"])
        self.assertTrue(self.server.store.verify(project["project_id"])["valid"])
        catalog = {"schema": "lion.architecture/v1", "catalog_id": "http:r8:archive", "name": "Catalog fixture",
            "repositories": [], "layers": [], "nodes": [{"id": "root", "name": "Root", "kind": "application", "parent_id": None, "layer_ids": []}],
            "relations": [], "processes": [], "sources": [], "coverage": {}}
        saved = self.ok("/api/architecture/import", {"catalog": catalog})
        old = self.ok("/api/architecture/catalog?catalog_id=" + catalog["catalog_id"])
        archived_catalog = self.ok("/api/architecture/archive", {"catalog_id": catalog["catalog_id"], "expected_revision": saved["revision"]})["catalog"]
        stale_doc = deepcopy(old)
        stale_doc["revision"] = archived_catalog["revision"]
        update_status, update = self.request("/api/architecture/update", {"catalog": stale_doc, "expected_revision": archived_catalog["revision"]})
        self.assertEqual(update_status, 409, update)
        old_again = self.ok("/api/architecture/catalog?" + urlencode({"catalog_id": catalog["catalog_id"], "revision": old["revision"]}))
        self.assertEqual(old_again, old)
        resumed = self.ok("/api/architecture/restore-archive", {"catalog_id": catalog["catalog_id"], "expected_revision": archived_catalog["revision"]})["catalog"]
        self.assertFalse(resumed["archived"])
        history = self.ok("/api/architecture/history?catalog_id=" + catalog["catalog_id"])["history"]
        self.assertEqual(len(history), 3)
        self.assertEqual(history[1]["previous_hash"], history[0]["sha256"])
        self.assertEqual(history[2]["previous_hash"], history[1]["sha256"])
        self.assertEqual(self.snapshot(), self.before)

    def test_offline_services_do_not_disable_object_actions_lpcl_or_local_dispatch(self):
        self.workspace.joinpath("services.json").write_text(json.dumps({"schema": "lion.studio-services/v1", "services": [
            {"id": "unavailable", "name": "Offline fixture", "health_url": "http://127.0.0.1:1/health", "dependencies": []}]}), encoding="utf-8")
        checked = self.ok("/api/services/check", {})
        self.assertEqual(checked["status"], "UNAVAILABLE")
        self.assertFalse(checked["automatic_restart"])
        self.assertEqual(checked["routing_receipt"]["effects"], "NONE")
        model = self.source_model()["project"]
        identity = model["metadata"]["initial_scope"]
        actions = self.ok("/api/core/object/actions", {"project": model, "artifact_id": identity})
        self.assertTrue(actions["local_compiler_available"])
        action = next(item for item in actions["items"] if item["command_id"] == "local:model.validate")
        self.assertTrue(action["callable"])
        self.assertEqual(action["connection"], "LOCAL")
        prepared = self.ok("/api/core/object/plan", {"project": model, "artifact_id": identity,
            "command_id": action["command_id"], "registry_digest": actions["registry_digest"]})
        self.assertEqual(prepared["status"], "PREPARED")
        self.assertEqual(prepared["compilation"]["status"], "CANONICAL_COMPILED")
        self.assertEqual(prepared["execution"], "EXPLICIT_CORE_DISPATCH_REQUIRED")
        dispatch = self.ok("/api/core/dispatch", prepared["execution_request"])
        self.assertEqual(dispatch["status"], "COMPLETED")
        self.assertEqual(dispatch["receipt"]["effects"], "NONE")
        self.assertEqual(dispatch["receipt"]["provider_ref"], "model.validate")
        stale_code, stale = self.request("/api/core/object/plan", {"project": model, "artifact_id": identity,
            "command_id": action["command_id"], "registry_digest": "0" * 64})
        self.assertEqual(stale_code, 400, stale)
        self.assertEqual(self.snapshot(), self.before)

    def test_new_routes_reject_missing_tokens_foreign_roots_bad_paths_and_malformed_geometry(self):
        model = self.source_model()["project"]
        for path, body in (("/api/source/analyze", {"path": "core.py"}),
                           ("/api/source/plan", {"kind": "delete_file", "path": "core.py", "expected_sha256": "0" * 64}),
                           ("/api/geometry/analyze", {"project": model}),
                           ("/api/projects/archive", {"project_id": "none", "expected_revision": 1}),
                           ("/api/services/check", {}),
                           ("/api/core/object/actions", {"project": model, "artifact_id": model["metadata"]["initial_scope"]})):
            with self.subTest(path=path):
                self.assertEqual(self.request(path, body, token=False)[0], 403)
                self.assertEqual(self.request(path, body, headers={"Origin": "https://outside.invalid"})[0], 403)
        for query in ({"path": "../outside.py"}, {"path": "/etc/passwd"}, {"path": "core.py", "source_root": str(self.base)}, {"path": "core.py", "root": str(self.base)}):
            with self.subTest(query=query):
                code, failure = self.request("/api/source/read?" + urlencode(query))
                self.assertEqual(code, 400, failure)
        for project in ({"artifacts": []}, {**model, "schema": "foreign/schema"}):
            with self.subTest(project_schema=project.get("schema")):
                code, failure = self.request("/api/geometry/analyze", {"project": project})
                self.assertEqual(code, 400, failure)
        self.assertEqual(self.snapshot(), self.before)


if __name__ == "__main__":
    unittest.main()
