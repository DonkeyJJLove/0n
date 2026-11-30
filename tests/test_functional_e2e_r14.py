"""Independent real HTTP acceptance of the integrated functional-space flow.

Runs only against an isolated temporary workspace/source tree. No account,
browser, SaaS request, inference worker or user installation is contacted.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lion_studio.communication_devices import ref
from lion_studio.operational_spaces import OperationalSpaces
from lion_studio.server import StudioHTTPServer
from lion_studio.source_workspace import SourceWorkspace, SourceConflict


class FunctionalFlowHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "source"
        self.root.mkdir()
        paths = [
            "src/lion_studio/communication_devices.py", "src/lion_studio/communication_contracts.py",
            "src/lion_studio/communication_hub.py", "src/lion_studio/routing_broker.py",
            "src/lion_studio/server.py", "src/lion_studio/holomosaic.py",
            "src/lion_studio/web/communication-devices.js", "src/lion_studio/web/control-deck.js",
            "src/lion_studio/web/broker.html", "docs/R11_KOMUNIKACJA_PL.md", "docs/R11_API.md",
            "docs/R11_FEDERATION.md", "tests/test_communication_devices_r11.py",
            "tests/test_communication_http_r11.py", "tests/test_studio_routing_broker.py",
            "docker/communication-worker/README.md",
        ]
        for index, path in enumerate(paths):
            self.write(path, ("# Źródło testowe " + str(index) + "\n") if path.endswith(".md") else
                       ("def sample():\n    return " + str(index) + "\n") if path.endswith(".py") else
                       ("// source fixture " + str(index) + "\n"))
        self.source_path = paths[0]
        self.original = b'\xef\xbb\xbf# \xc5\xbb\xc3\xb3\xc5\x82\xc4\x87\r\ndef broker():\r\n    return 1\r\n'
        self.write(self.source_path, self.original)
        self.server = StudioHTTPServer(("127.0.0.1", 0), Path(self.tmp.name) / "workspace", source_root=self.root)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)
        self.addCleanup(self.stop)

    def stop(self):
        self.server.shutdown()
        self.thread.join(timeout=10)
        self.server.server_close()
        self.tmp.cleanup()

    def write(self, relative, value):
        target = self.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(value if isinstance(value, bytes) else value.encode("utf-8"))

    def request(self, path, body=None, query=None, token=True, headers=None):
        if query:
            path += "?" + urlencode(query)
        auth = {"Content-Type": "application/json"}
        if token:
            auth["X-Lion-Token"] = self.server.token
        auth.update(headers or {})
        req = Request(self.url + path, data=None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8"), headers=auth)
        try:
            response = urlopen(req, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def api(self, operation, body=None, **query):
        status, result = self.request("/api/functional-spaces/" + operation, body, query)
        self.assertEqual(status, 200, result)
        return result

    def device(self, operation, body=None, **query):
        status, result = self.request("/api/devices/" + operation, body, query)
        self.assertEqual(status, 200, result)
        return result

    def test_real_http_flow_keeps_identity_history_and_exact_broker_context(self):
        first = self.api("bootstrap-broker", {})
        repeated = self.api("bootstrap-broker", {})
        self.assertEqual(first["functionality"]["id"], repeated["functionality"]["id"])
        self.assertEqual(first["scope"]["id"], repeated["scope"]["id"])
        self.assertEqual(self.api("list")["total"], 1, "Bootstrap must not create hidden duplicate functionalities")
        baseline = first["snapshot"]
        self.assertFalse(baseline["coverage"]["global_complete"])
        self.assertFalse(baseline["coverage"]["runtime_observed"])
        self.assertTrue(all(member["reasons"] for member in baseline["members"]))
        member = next(member for member in baseline["members"] if member.get("source", {}).get("path") == self.source_path)
        reading = self.api("snapshot-source", snapshot_id=baseline["id"], artifact_id=member["artifact_id"])["read"]
        self.assertEqual(reading["sha256"], hashlib.sha256(self.original).hexdigest())
        self.assertEqual(reading["text"].encode("utf-8"), self.original)
        project = self.api("project", snapshot_id=baseline["id"])["project"]
        node = next(item for item in project["artifacts"] if item["id"] == member["artifact_id"])
        self.assertEqual(node["metadata"]["artifact_registry"]["identity_ref"], member["identity_ref"])
        self.assertEqual(node["metadata"]["functional_space"]["snapshot_id"], baseline["id"])
        current_bytes = self.original.replace(b"return 1", b"return 2")
        self.write(self.source_path, current_bytes)
        second = self.api("capture", {"scope_id": first["scope"]["id"], "expected_revision": first["scope"]["revision"]})["snapshot"]
        self.assertNotEqual(second["digest"], baseline["digest"])
        historical = self.api("snapshot-source", snapshot_id=baseline["id"], artifact_id=member["artifact_id"])["read"]
        self.assertEqual(historical["text"].encode("utf-8"), self.original)
        self.assertEqual(self.api("snapshot", snapshot_id=baseline["id"])["snapshot"], baseline)
        difference = self.api("compare", before_id=baseline["id"], after_id=second["id"])["comparison"]
        self.assertIn(member["artifact_id"], [item["artifact_id"] for item in difference["content"]["changed"]])
        self.assertEqual(difference["membership"]["added"], [])
        compendium = self.api("compendium", snapshot_id=baseline["id"])["compendium"]
        populated = {item["key"] for item in compendium["sections"] if item["items"]}
        self.assertTrue({"implementation", "documentation", "tests", "contracts", "ui"}.issubset(populated))
        self.assertEqual(compendium["digest"], baseline["digest"])

        catalog = self.device("catalog")["records"]
        record = lambda kind, key: next(value for value in catalog if value["kind"] == kind and value["id"] == key)
        binding = self.device("save", {"kind": "BINDING", "id": "review-bind", "name": "Pinned scope bind", "data": {
            "device": ref(record("DEVICE", "device-json-map")), "contract": ref(record("CONTRACT", "contract-json")),
            "scope": {"kind": "PROJECT", "source": "FUNCTIONAL_SNAPSHOT", "snapshot_id": baseline["id"], "expected_digest": baseline["digest"]},
            "transform": {"answer": "/input/source"}, "prompt_template": ""}})
        function = self.device("save", {"kind": "FUNCTION", "id": "review-function", "name": "Pinned scope function", "data": {"binding": ref(binding), "deck": True}})
        session = self.device("session/create", {"session_id": "review-session", "function": ref(function)})
        frozen = self.device("space", id=session["space_id"])
        self.assertEqual(frozen["snapshot"]["source_digest"], baseline["digest"])
        self.write(self.source_path, current_bytes.replace(b"return 2", b"return 3"))
        self.api("capture", {"scope_id": first["scope"]["id"]})
        self.assertEqual(self.device("space", id=session["space_id"]), frozen)
        plan = self.device("plan", {"request_id": "review-request", "session_id": session["id"], "input": {"source": {"value": 7}}})
        execution = self.device("execute", {"request_id": plan["id"], "plan_digest": plan["plan_digest"]})
        self.assertEqual(execution["output"], {"answer": {"value": 7}})
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [], "JSON mapper flow must not dispatch SaaS")

    def test_read_operations_cannot_create_definitions_or_bypass_session_authorization(self):
        for headers, token in (({}, False), ({"Origin": "https://unrelated.invalid"}, True), ({"Host": "unrelated.invalid"}, True)):
            status, _ = self.request("/api/functional-spaces/bootstrap-broker", {}, token=token, headers=headers)
            self.assertEqual(status, 403)
        status, _ = self.request("/api/functional-spaces/capture")
        self.assertEqual(status, 400)
        self.assertEqual(self.api("list")["total"], 0)
        status, error = self.request("/api/functional-spaces/list", query={"path": "../../secret"})
        self.assertEqual(status, 400, error)
        self.assertEqual(self.api("list")["total"], 0)

    def test_definition_cas_has_one_winner_and_stale_preview_never_persists(self):
        initial = self.api("bootstrap-broker", {})
        definition = initial["scope"]
        values = []
        for suffix in ("A", "B"):
            copy = deepcopy(definition)
            copy["name"] += " " + suffix
            values.append({"definition": copy, "expected_revision": definition["revision"]})
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda body: self.request("/api/functional-spaces/save", body), values))
        self.assertCountEqual([status for status, _ in results], [200, 409], results)
        current = self.api("get", id=definition["id"])["definition"]
        preview = self.api("preview", scope_id=definition["id"])["snapshot"]
        before = self.api("snapshots", scope_id=definition["id"])["total"]
        self.write(self.source_path, self.original + b"# concurrent change\r\n")
        status, result = self.request("/api/functional-spaces/capture", {"scope_id": definition["id"], "expected_revision": current["revision"], "expected_digest": preview["digest"]})
        self.assertEqual(status, 409, result)
        self.assertEqual(self.api("snapshots", scope_id=definition["id"])["total"], before)

    def test_graph_cut_keeps_candidate_edges_outside_membership_and_namespaces_distinct(self):
        registry = self.server.functional_spaces.registry
        a = registry.put({"identity_ref": "repo-one:file:same.py", "name": "same.py", "kind": "implementation_source"})["artifact"]
        b = registry.put({"identity_ref": "repo-two:file:same.py", "name": "same.py", "kind": "implementation_source"})["artifact"]
        guess = registry.put({"identity_ref": "repo-one:guess", "name": "Guess", "kind": "idea"})["artifact"]
        target = registry.put({"identity_ref": "repo-one:future", "name": "Future", "kind": "idea", "scope": "TARGET"})["artifact"]
        registry.link({"id": "required-edge", "source": a["id"], "target": b["id"], "kind": "USES"})
        registry.link({"id": "guessed-edge", "source": a["id"], "target": guess["id"], "kind": "USES", "qualifications": [{"basis": "ANALYSIS", "status": "HYPOTHESIS"}]})
        registry.link({"id": "proposed-edge", "source": a["id"], "target": target["id"], "kind": "USES", "metadata": {"proposed": True}})
        function = self.api("save", {"definition": {"name": "Graph fixture", "kind": "FUNCTIONALITY"}})["definition"]
        definition = {"name": "One selected artifact", "kind": "SCOPE", "functionality_id": function["id"],
                      "seeds": [{"artifact_id": a["id"], "role": "IMPLEMENTATION"}],
                      "profile": {"relation_kinds": ["USES"], "direction": "OUT", "max_depth": 2, "max_nodes": 1}}
        scope = self.api("save", {"definition": definition})["definition"]
        bounded = self.api("capture", {"scope_id": scope["id"]})["snapshot"]
        self.assertEqual([item["artifact_id"] for item in bounded["members"]], [a["id"]])
        self.assertTrue(bounded["coverage"]["truncated"])
        self.assertFalse(bounded["coverage"]["complete_within_policy"])
        self.assertEqual({edge["id"] for edge in bounded["candidates"]}, {"guessed-edge"})
        self.assertEqual({edge["id"] for edge in bounded["proposed_edges"]}, {"proposed-edge"})
        self.assertTrue(any(edge["id"] == "required-edge" and edge["reason"] == "NODE_LIMIT" for edge in bounded["boundary_edges"]))
        updated = deepcopy(scope)
        updated["profile"]["max_nodes"] = 2
        scope2 = self.api("save", {"definition": updated, "expected_revision": scope["revision"]})["definition"]
        expanded = self.api("capture", {"scope_id": scope2["id"]})["snapshot"]
        self.assertEqual({member["artifact_id"] for member in expanded["members"]}, {a["id"], b["id"]})
        self.assertEqual(len({member["identity_ref"] for member in expanded["members"]}), 2)
        self.assertEqual(expanded["coverage"]["selected_relations"], 1)
        self.assertTrue(expanded["coverage"]["complete_within_policy"])
        self.assertFalse(expanded["coverage"]["global_complete"])
        why = next(member for member in expanded["members"] if member["artifact_id"] == b["id"])["reasons"]
        self.assertTrue(any(reason.get("relation_id") == "required-edge" for reason in why))

    def test_foreign_snapshot_same_path_and_hash_never_becomes_a_local_write_plan(self):
        foreign_root = Path(self.tmp.name) / "another-repository"
        foreign_file = foreign_root / self.source_path
        foreign_file.parent.mkdir(parents=True)
        foreign_file.write_bytes(self.original)
        foreign = OperationalSpaces(self.server.store.workspace, foreign_root)
        member = foreign.index_sources([self.source_path])["items"][0]
        function = foreign.save({"name": "Foreign functionality", "kind": "FUNCTIONALITY"})["definition"]
        scope = foreign.save({"name": "Foreign scope", "kind": "SCOPE", "functionality_id": function["id"], "seeds": [member["id"]]})["definition"]
        snapshot = foreign.capture(scope["id"])["snapshot"]
        status, result = self.request("/api/functional-spaces/changes.plan", {
            "snapshot_id": snapshot["id"], "changes": [{"artifact_id": member["id"], "content": "# wrong repository\n"}]})
        self.assertEqual(status, 409, result)
        self.assertEqual((self.root / self.source_path).read_bytes(), self.original)
        self.assertEqual(foreign_file.read_bytes(), self.original)
        self.assertEqual(self.server.functional_spaces.dispatch("changes.list", {})["total"], 0)

    def test_code_and_documentation_bundle_has_explicit_effect_and_exact_restore(self):
        baseline = self.api("bootstrap-broker", {})["snapshot"]
        doc_path = "docs/R11_API.md"
        doc_original = (self.root / doc_path).read_bytes()
        members = {item.get("source", {}).get("path"): item for item in baseline["members"]}
        plan = self.api("changes.plan", {"snapshot_id": baseline["id"], "title": "Kod i kontrakt opisu", "changes": [
            {"artifact_id": members[self.source_path]["artifact_id"], "content": self.original.decode("utf-8").replace("return 1", "return 9")},
            {"artifact_id": members[doc_path]["artifact_id"], "content": "# Kontrakt\nNowa dokumentacja.\n"},
        ]})["bundle"]
        self.assertEqual(plan["status"], "PLANNED")
        self.assertEqual((self.root / self.source_path).read_bytes(), self.original)
        self.assertEqual((self.root / doc_path).read_bytes(), doc_original)
        applied = self.api("changes.execute", {"id": plan["id"], "expected_revision": plan["revision"]})["bundle"]
        self.assertEqual(applied["status"], "APPLIED")
        self.assertEqual(len(applied["receipts"]), 2)
        self.assertTrue(all(item["readback"]["verified"] for item in applied["receipts"]))
        self.assertEqual((self.root / self.source_path).read_bytes(), self.original.replace(b"return 1", b"return 9"))
        historical = self.api("snapshot-source", snapshot_id=baseline["id"], artifact_id=members[self.source_path]["artifact_id"])["read"]
        self.assertEqual(historical["text"].encode("utf-8"), self.original)
        restored = self.api("changes.restore", {"id": applied["id"], "expected_revision": applied["revision"]})["bundle"]
        self.assertEqual(restored["status"], "RESTORED")
        self.assertEqual((self.root / self.source_path).read_bytes(), self.original)
        self.assertEqual((self.root / doc_path).read_bytes(), doc_original)

    def test_frozen_manifest_and_bytes_cannot_be_overwritten_through_public_registry(self):
        snapshot = self.api("bootstrap-broker", {})["snapshot"]
        blob_id = next(member["source"]["content_ref"] for member in snapshot["members"] if member.get("source", {}).get("content_ref"))
        for identity in (snapshot["id"], blob_id):
            record = self.server.functional_spaces.registry.get(identity)["artifact"]
            record["payload"]["bad_mutation"] = True
            status, result = self.request("/api/registry/put", {"artifact": record, "expected_revision": record["revision"]})
            self.assertEqual(status, 409, result)
        self.assertEqual(self.api("snapshot", snapshot_id=snapshot["id"])["snapshot"], snapshot)

    def test_source_identity_is_shared_in_both_registration_orders_without_owner_takeover(self):
        snapshot = self.api("bootstrap-broker", {})["snapshot"]
        member = next(item for item in snapshot["members"] if item.get("source", {}).get("path") == self.source_path)
        subject = self.server.self_model.subject({"kind": "SOURCE_FILE", "id": self.source_path})
        self.assertEqual(subject["target_ref"]["artifact_id"], member["artifact_id"])
        membership = self.api("memberships", artifact_id=subject["target_ref"]["artifact_id"])
        self.assertEqual(membership["total"], 1)

        other_workspace = Path(self.tmp.name) / "reverse-order-workspace"
        other = StudioHTTPServer(("127.0.0.1", 0), other_workspace, source_root=self.root)
        try:
            original_subject = other.self_model.subject({"kind": "SOURCE_FILE", "id": self.source_path})
            aid = original_subject["target_ref"]["artifact_id"]
            before = other.self_model.registry.get(aid)["artifact"]
            boot = other.functional_spaces.bootstrap_broker()
            captured = next(item for item in boot["snapshot"]["members"] if item.get("source", {}).get("path") == self.source_path)
            after = other.self_model.registry.get(aid)["artifact"]
            self.assertEqual(captured["artifact_id"], aid)
            self.assertEqual(after, before, "Functional indexing must not rewrite the SelfModel owner's generated descriptor")
            reread = other.self_model.subject({"kind": "SOURCE_FILE", "id": self.source_path})
            self.assertEqual(reread["target_ref"]["artifact_id"], aid)
        finally:
            other.server_close()

    def test_help_of_historical_scene_uses_canonical_identity_and_frozen_sources(self):
        baseline = self.api("bootstrap-broker", {})["snapshot"]
        member = next(item for item in baseline["members"] if item.get("source", {}).get("path") == self.source_path)
        project = self.api("project", snapshot_id=baseline["id"])["project"]
        self.write(self.source_path, self.original.replace(b"return 1", b"return 5"))
        node = next(item for item in project["artifacts"] if item["id"] == member["artifact_id"])
        subject = self.server.self_model.subject({"kind": "ARTIFACT", "id": node["id"], "revision": node["revision"], "project_id": project["project_id"]},
                                                {"project_id": project["project_id"], "project_revision": project["revision"], "project": project})
        self.assertEqual(subject["identity_ref"], member["identity_ref"])
        source = next(item for item in subject["sources"] if item.get("path") == self.source_path)
        self.assertEqual(source["sha256"], hashlib.sha256(self.original).hexdigest())
        self.assertIn("return 1", source.get("snippet", source.get("text", "")))
        self.assertNotIn("return 5", source.get("snippet", source.get("text", "")))
        status, delivered = self.request("/api/self-model/subject", {"ref": subject["ref"]})
        self.assertEqual(status, 200, delivered)
        pinned_subject = delivered.get("subject", delivered)
        self.assertEqual(pinned_subject["identity_ref"], member["identity_ref"])
        projected = self.server.self_model.project(subject["ref"])
        focused = next(item for item in projected["project"]["artifacts"] if item["id"] == projected["focus_id"])
        self.assertEqual(focused["id"], member["artifact_id"])
        self.assertEqual(focused["metadata"]["functional_space"]["snapshot_id"], baseline["id"])
        wrong_pin = {**subject["ref"], "snapshot_digest": "0" * 64}
        status, rejected = self.request("/api/self-model/subject", {"ref": wrong_pin})
        self.assertEqual(status, 409, rejected)

    def test_binding_compacts_descriptors_without_losing_snapshot_pins(self):
        registry = self.server.functional_spaces.registry
        record = registry.put({"identity_ref": "owner:large-source", "name": "Large source descriptor", "kind": "implementation_source",
            "metadata": {"source_workspace": {"source_root": str(self.root), "path": self.source_path}},
            "payload": {"large_owner_description": "Fixture " * 16000}})["artifact"]
        function = self.api("save", {"definition": {"name": "Large owner metadata", "kind": "FUNCTIONALITY"}})["definition"]
        scope = self.api("save", {"definition": {"name": "One large descriptor", "kind": "SCOPE", "functionality_id": function["id"], "seeds": [record["id"]]}})["definition"]
        snapshot = self.api("capture", {"scope_id": scope["id"]})["snapshot"]
        self.assertGreater(len(json.dumps(snapshot).encode("utf-8")), 95000)
        frozen = self.device("scope/preview", {"scope": {"kind": "PROJECT", "source": "FUNCTIONAL_SNAPSHOT", "snapshot_id": snapshot["id"], "expected_digest": snapshot["digest"]}})
        self.assertEqual(frozen["source_digest"], snapshot["digest"])
        self.assertEqual({node["id"] for node in frozen["nodes"]}, {member["artifact_id"] for member in snapshot["members"]})
        for node in frozen["nodes"]:
            member = next(item for item in snapshot["members"] if item["artifact_id"] == node["id"])
            pin = node["metadata"]["functional_snapshot_member"]
            self.assertEqual((pin["identity_ref"], pin["revision"], pin["digest"]), (member["identity_ref"], member["revision"], member["digest"]))

    def test_interrupted_restore_can_resume_without_repeating_completed_effects(self):
        snapshot = self.api("bootstrap-broker", {})["snapshot"]
        paths = [self.source_path, "docs/R11_API.md"]
        originals = {path: (self.root / path).read_bytes() for path in paths}
        members = {item.get("source", {}).get("path"): item for item in snapshot["members"]}
        bundle = self.api("changes.plan", {"snapshot_id": snapshot["id"], "changes": [
            {"artifact_id": members[path]["artifact_id"], "content": "# changed " + path + "\n"} for path in paths]})["bundle"]
        applied = self.api("changes.execute", {"id": bundle["id"], "expected_revision": bundle["revision"]})["bundle"]
        restore = SourceWorkspace.restore
        calls = []
        def fail_second(owner, receipt_id, receipt_digest):
            calls.append(receipt_id)
            if len(calls) == 2:
                raise SourceConflict("injected second restore failure")
            return restore(owner, receipt_id, receipt_digest)
        with patch.object(SourceWorkspace, "restore", fail_second):
            interrupted = self.api("changes.restore", {"id": applied["id"], "expected_revision": applied["revision"]})["bundle"]
        self.assertEqual(interrupted["status"], "RESTORE_PARTIAL")
        self.assertEqual(len(interrupted["restore_receipts"]), 1)
        reconciled = self.api("changes.reconcile", {"id": interrupted["id"], "expected_revision": interrupted["revision"]})["bundle"]
        resumed = self.api("changes.restore", {"id": reconciled["id"], "expected_revision": reconciled["revision"]})["bundle"]
        self.assertEqual(resumed["status"], "RESTORED")
        self.assertEqual(len(resumed["restore_receipts"]), 2)
        for path, data in originals.items():
            self.assertEqual((self.root / path).read_bytes(), data)
        self.assertEqual(SourceWorkspace(self.server.store.workspace, self.root).receipts()["total"], 4)


if __name__ == "__main__":
    unittest.main()
