"""Integration of exact functional manifests with existing communication sessions."""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from lion_studio.communication_devices import ref
from lion_studio.operational_spaces import OperationalSpaces
from lion_studio.server import StudioHTTPServer
from lion_studio.source_workspace import SourceWorkspace
from lion_studio.store import ConflictError


class FunctionalBindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "source"
        self.root.mkdir()
        (self.root / "entry.py").write_bytes(b"# test source\r\nVALUE = 1\r\n")
        self.server = StudioHTTPServer(("127.0.0.1", 0), Path(self.tmp.name) / "workspace", source_root=self.root)
        self.owner = self.server.functional_spaces
        self.node = self.owner.registry.put({"id": "impl-a", "name": "Implementation", "kind": "implementation_source"}, 0)["artifact"]
        self.functionality = self.owner.save({"name": "Example function", "kind": "FUNCTIONALITY"})["definition"]
        self.scope = self.owner.save({"name": "Function boundary", "kind": "SCOPE", "functionality_id": self.functionality["id"], "seeds": [{"artifact_id": self.node["id"], "role": "IMPLEMENTATION"}]})["definition"]
        self.snapshot = self.owner.capture(self.scope["id"])["snapshot"]

    def tearDown(self):
        self.server.server_close()
        self.tmp.cleanup()

    def bind(self, snapshot=None):
        snapshot = snapshot or self.snapshot
        d = self.server.devices
        data = {"device": ref(d.get("DEVICE", "device-json-map")), "contract": ref(d.get("CONTRACT", "contract-json")),
                "scope": {"kind": "PROJECT", "source": "FUNCTIONAL_SNAPSHOT", "snapshot_id": snapshot["id"]},
                "transform": {"result": "/input/value"}, "prompt_template": ""}
        binding = d.save("BINDING", "functional-bind", "Functional mapper", data)
        function = d.save("FUNCTION", "functional-map", "Functional map", {"binding": ref(binding), "deck": True})
        return binding, function

    def test_manifest_pinned_after_recapture_and_process_restart(self):
        binding, function = self.bind()
        d = self.server.devices
        self.assertEqual(binding["data"]["scope"]["expected_digest"], self.snapshot["digest"])
        session = d.create_session({"session_id": "functional-session", "function": ref(function)})
        old = d.space(session["space_id"])
        self.owner.registry.put({"id": self.node["id"], "name": "Changed"}, self.node["revision"])
        current = self.owner.capture(self.scope["id"])["snapshot"]
        self.assertNotEqual(current["digest"], self.snapshot["digest"])
        self.assertEqual(d.scope_preview(binding["data"]["scope"])["source_digest"], self.snapshot["digest"])
        restored = type(d)(self.server.store.workspace, d.broker, d.store, d.catalogs, d.registry, d.invoke, d.publish_registry, functional_spaces=lambda: OperationalSpaces(self.server.store.workspace, self.root))
        self.assertEqual(restored.space(session["space_id"]), old)
        plan = restored.plan({"request_id": "functional-request", "session_id": session["id"], "input": {"value": 42}})
        self.assertEqual(restored.execute(plan["id"], plan["plan_digest"])["output"], {"result": 42})
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [])
        successor = restored.create_session({"session_id": "functional-successor", "function": ref(function), "predecessor": session["id"]})
        self.assertEqual(successor["binding_epoch"], 2)
        self.assertEqual(restored.session(session["id"])["status"], "FROZEN")

    def test_transport_lens_preserves_contract_and_exact_pins_with_explicit_omissions(self):
        self.owner.registry.put({"id": self.node["id"], "payload": {"owner_description": "large" * 26000,
            "ports": [{"name": "input", "type": "object"}], "input_schema": {"type": "object"}},
            "description": "description" * 300}, self.node["revision"])
        snapshot = self.owner.capture(self.scope["id"])["snapshot"]
        frozen = self.server.devices.scope_preview({"kind": "PROJECT", "source": "FUNCTIONAL_SNAPSHOT", "snapshot_id": snapshot["id"]})
        node = frozen["nodes"][0]
        self.assertEqual(frozen["source_digest"], snapshot["digest"])
        self.assertEqual(node["digest"], snapshot["members"][0]["digest"])
        self.assertEqual(node["communication_contract_data"]["payload"]["ports"], [{"name": "input", "type": "object"}])
        projection = frozen["communication_projection"]
        self.assertEqual(projection["policy"], "lion.functional-communication-manifest/v1")
        self.assertTrue(projection["complete_membership"])
        self.assertFalse(projection["full_artifact_payloads"])
        self.assertIn("/payload/non_contract_fields", projection["omitted_fields"][0]["fields"])
        self.assertIn("/description[1024:]", projection["omitted_fields"][0]["fields"])
        self.assertEqual(len(projection["digest"]), 64)
        self.assertLess(len(__import__("json").dumps(frozen).encode("utf-8")), 95000)

    def test_transport_lens_preserves_exact_boundary_pins_without_owner_metadata(self):
        outside = self.owner.registry.put({"id": "outside", "name": "Outside", "kind": "external"}, 0)["artifact"]
        for index in range(8):
            self.owner.registry.link({"id": "large-edge-" + str(index), "source": self.node["id"], "target": outside["id"],
                "kind": "external_context", "metadata": {"owner_description": "metadata" * 2000}}, 0)
        scope = self.owner.save({**self.scope, "profile": {"max_depth": 0}}, self.scope["revision"])["definition"]
        snapshot = self.owner.capture(scope["id"])["snapshot"]
        frozen = self.server.devices.scope_preview({"kind": "PROJECT", "source": "FUNCTIONAL_SNAPSHOT", "snapshot_id": snapshot["id"]})
        self.assertEqual(len(frozen["boundary_relations"]), 8)
        for edge in frozen["boundary_relations"]:
            original = next(value for value in snapshot["boundary_edges"] if value["id"] == edge["id"])
            for key in ("revision", "digest", "source", "target", "kind", "reason"):
                self.assertEqual(edge[key], original[key])
            self.assertNotIn("metadata", edge)
        self.assertTrue(any(value.get("relation_ids") for value in frozen["communication_projection"]["omitted_fields"]))
        self.assertEqual(frozen["source_digest"], snapshot["digest"])
        self.assertLess(len(__import__("json").dumps(frozen).encode("utf-8")), 95000)

    def test_wrong_digest_rejected_before_binding_or_session(self):
        binding, _ = self.bind()
        scope = deepcopy(binding["data"]["scope"])
        scope["expected_digest"] = "0" * 64
        with self.assertRaisesRegex(ConflictError, "FUNCTIONAL_SNAPSHOT_DIGEST_CHANGED"):
            self.server.devices.scope_preview(scope)
        data = deepcopy(binding["data"])
        data["scope"] = scope
        with self.assertRaises(ConflictError):
            self.server.devices.save("BINDING", "rejected", "Rejected", data)
        self.assertEqual(self.server.devices.history("BINDING", "rejected")["versions"], [])

    def test_functional_scope_rejects_live_root_or_revision(self):
        binding, _ = self.bind()
        for field, value in (("id", "latest"), ("revision", 1), ("root_id", self.node["id"])):
            data = deepcopy(binding["data"])
            data["scope"][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "FUNCTIONAL_SCOPE_FIELDS"):
                self.server.devices.save("BINDING", "rejected", "Rejected", data)


class SourceFormatFactsTests(unittest.TestCase):
    def test_python_bom_parsing_retains_exact_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "source"
            root.mkdir()
            source = root / "sample.py"
            source.write_bytes(b"\xef\xbb\xbfVALUE = 1\r\n")
            owner = SourceWorkspace(Path(folder) / "workspace", root)
            reading = owner.read("sample.py")
            self.assertEqual(reading["diagnostics"], [])
            self.assertTrue(reading["bom"])
            plan = owner.plan("replace_text", "sample.py", reading["sha256"], content="VALUE = 2\n")
            owner.execute(plan["plan_id"], plan["plan_digest"])
            self.assertEqual(source.read_bytes(), b"\xef\xbb\xbfVALUE = 2\r\n")

    def test_exact_byte_facts_and_replace_preserves_uniform_eol_bom(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "source"
            root.mkdir()
            source = root / "sample.txt"
            source.write_bytes(b"\xef\xbb\xbfHello\r\nworld\r\n")
            owner = SourceWorkspace(Path(folder) / "workspace", root)
            reading = owner.read("sample.txt")
            self.assertEqual((reading["encoding"], reading["bom"], reading["newline_mode"], reading["trailing_newline"]), ("UTF-8", True, "CRLF", True))
            plan = owner.plan("replace_text", "sample.txt", reading["sha256"], content="Hello\nnew world\n")
            owner.execute(plan["plan_id"], plan["plan_digest"])
            self.assertEqual(source.read_bytes(), b"\xef\xbb\xbfHello\r\nnew world\r\n")
            source.write_bytes(b"mixed\r\nsecond\nthird")
            mixed = owner.read("sample.txt")
            self.assertEqual(mixed["newline_mode"], "MIXED")
            self.assertFalse(mixed["trailing_newline"])
            plan = owner.plan("replace_text", "sample.txt", mixed["sha256"], content="mixed\nsecond\nthird")
            owner.execute(plan["plan_id"], plan["plan_digest"])
            self.assertEqual(source.read_bytes(), b"mixed\nsecond\nthird")
