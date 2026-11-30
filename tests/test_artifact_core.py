import hashlib
import json
import unittest
from dataclasses import FrozenInstanceError

from lion_studio.artifact_core import (Observation, ReadingProfile, ReaderRegistry, ReadingError,
    observe_value, artifactize, project_from_readings, artifact_id)
from lion_studio.artifact_core.safety import canonical, digest
from lion_studio.model import FACES, validate_workspace


def profile():
    return {"schema": "lion.reading-profile/v1", "id": "test.quantities", "version": "1.0",
        "geometry": "truncated-octahedron-14",
        "face_bindings": {"input": {"pointer": "/amount", "role": "quantity-input"}},
        "parameter_bindings": {
            "amount": {"pointer": "/amount", "type": "number", "unit": "s", "schema_ref": "urn:test:duration"},
            "enabled": {"pointer": "/enabled", "type": "boolean", "unit": ""},
            "missing": {"pointer": "/missing", "type": "number", "unit": "s"}},
        "ports": [{"id": "amount-out", "face": "output", "direction": "out", "parameter": "amount",
                   "schema_ref": "urn:test:duration", "contract_ref": "urn:test:copy-duration"}]}


class ArtifactCoreTests(unittest.TestCase):
    def test_new_projection_separates_siblings_without_inferring_relations(self):
        readings = [observe_value({'v': i}, 'layout:' + str(i)) for i in range(7)]
        a = project_from_readings(readings, project_id='layout:test')
        b = project_from_readings(list(reversed(readings)), project_id='layout:test')
        positions = {node['id']: node['position'] for node in a['artifacts']}
        self.assertEqual(positions, {node['id']: node['position'] for node in b['artifacts']})
        self.assertEqual(len({tuple(position) for position in positions.values()}), 7)
        self.assertEqual(a['relations'], [])
        self.assertEqual([reading.to_dict()['payload']['v'] for reading in readings], list(range(7)))

    def test_identity_content_profile_and_reading_are_distinct(self):
        a = observe_value({"b": 2, "a": 1}, "test:one")
        same = observe_value({"a": 1, "b": 2}, "test:one")
        moved = observe_value({"a": 1, "b": 2}, "test:two")
        changed = observe_value({"a": 1, "b": 3}, "test:one")
        self.assertEqual(a.to_dict(), same.to_dict())
        self.assertEqual(a.content_digest, moved.content_digest)
        self.assertNotEqual(a.reading_id, moved.reading_id)
        self.assertNotEqual(a.content_digest, changed.content_digest)
        self.assertEqual(artifactize(a)["id"], artifactize(changed)["id"])
        self.assertNotEqual(artifactize(a)["id"], artifactize(moved)["id"])
        self.assertEqual(a.content_digest, hashlib.sha256(b'{"a":1,"b":2}').hexdigest())

    def test_immutable_reading_preserves_original_bytes_and_fresh_exports(self):
        source = {"x": [1, 2]}
        observation = observe_value(source, "test:immutable")
        original = observation.to_dict()
        source["x"].append(3)
        exported = observation.to_dict()
        exported["payload"]["x"].append(4)
        self.assertEqual(observation.to_dict(), original)
        with self.assertRaises(FrozenInstanceError):
            observation._json = b"{}"

    def test_python_objects_and_subclasses_are_not_introspected(self):
        calls = []
        class Dangerous:
            @property
            def secret(self):
                calls.append("property")
                raise AssertionError("must not read properties")
            def __getattribute__(self, name):
                calls.append("getattribute")
                raise AssertionError("must not introspect")
            def __repr__(self):
                calls.append("repr")
                raise AssertionError("must not render")
        class CustomDict(dict):
            def items(self):
                calls.append("items")
                raise AssertionError("must not call overridden methods")
        for value in (Dangerous(), CustomDict(x=1)):
            read = observe_value(value, "test:unsafe")
            self.assertEqual(read.status, "UNSUPPORTED")
            self.assertEqual(read.to_dict()["diagnostics"][0]["code"], "UNSUPPORTED_PYTHON_TYPE")
            self.assertIsNone(read.content_digest)
            with self.assertRaises(ReadingError):
                artifactize(read)
        self.assertEqual(calls, [])

    def test_cycles_nonfinite_depth_and_byte_limits_are_diagnostics(self):
        cycle = []
        cycle.append(cycle)
        nested = 1
        for _ in range(35):
            nested = [nested]
        for value, code in ((cycle, "CYCLIC_INPUT"), ({"x": float("nan")}, "NONFINITE_VALUE"),
                            (nested, "INPUT_LIMIT"), ("x" * (1024 * 1024 + 1), "INPUT_LIMIT"),
                            ({1: "x"}, "JSON_KEY"), ("bad\ud800", "INVALID_JSON")):
            with self.subTest(code=code):
                read = observe_value(value, "test:invalid")
                self.assertEqual(read.status, "UNSUPPORTED")
                self.assertEqual(read.to_dict()["diagnostics"][0]["code"], code)

    def test_unsupported_receipt_roundtrip_retains_unknown_and_refuses_projection(self):
        read = observe_value(object(), "test:unreadable")
        self.assertEqual(Observation.from_dict(read.to_dict()).to_dict(), read.to_dict())
        forged = read.to_dict()
        forged["payload"] = {"pretend": "observed"}
        forged["reading_id"] = "reading:" + digest({k: v for k, v in forged.items() if k != "reading_id"})
        with self.assertRaises(ReadingError):
            Observation.from_dict(forged)
        with self.assertRaises(ReadingError):
            artifactize(read)

    def test_expected_content_pin_is_checked_without_discarding_actual_read(self):
        original = observe_value({"x": 1}, "test:pin")
        same = observe_value({"x": 1}, "test:pin", context={"expected_content_digest": original.content_digest})
        changed = observe_value({"x": 2}, "test:pin", context={"expected_content_digest": original.content_digest})
        self.assertEqual(same.to_dict()["diagnostics"], [])
        self.assertEqual(changed.status, "READ")
        self.assertEqual(changed.to_dict()["payload"], {"x": 2})
        self.assertEqual(changed.to_dict()["diagnostics"][0]["code"], "CONTENT_PIN_MISMATCH")
        self.assertEqual(Observation.from_dict(changed.to_dict()).to_dict(), changed.to_dict())
        with self.assertRaisesRegex(ReadingError, "expected digest"):
            artifactize(changed)

    def test_unknown_faces_and_axes_do_not_invent_contracts(self):
        read = observe_value({"role": "execute", "authority_effect": "ALLOW"}, "test:no-inference")
        record = read.to_dict()
        self.assertEqual(set(record["faces"]), set(FACES))
        self.assertEqual(record["faces"]["contract"]["status"], "UNKNOWN")
        self.assertTrue(all(axis["status"] == "UNKNOWN" for axis in record["semantic_axes"].values()))
        artifact = artifactize(read)
        self.assertEqual(len(artifact["tiles"]), 14)
        self.assertTrue(all(not tile["ports"] for tile in artifact["tiles"]))
        self.assertEqual(artifact["metadata"]["artifact_core"]["runtime_binding"], "NOT_BOUND")

    def test_zero_false_null_missing_and_mismatch_remain_distinct(self):
        artifact = artifactize(observe_value({"amount": 0, "enabled": False}, "test:typed", profile=profile()))
        self.assertEqual(artifact["parameters"]["amount"]["value"], 0)
        self.assertIs(artifact["parameters"]["enabled"]["value"], False)
        self.assertEqual(artifact["parameters"]["amount"]["metadata"]["reading_status"], "READ")
        self.assertEqual(artifact["parameters"]["missing"]["metadata"]["reading_status"], "UNKNOWN")
        null = artifactize(observe_value({"amount": None}, "test:typed", profile=profile()))
        wrong = artifactize(observe_value({"amount": True}, "test:typed", profile=profile()))
        self.assertEqual(null["parameters"]["amount"]["metadata"]["reading_status"], "OBSERVED_NULL")
        self.assertEqual(wrong["parameters"]["amount"]["metadata"]["reading_status"], "TYPE_MISMATCH")
        port = next(tile for tile in artifact["tiles"] if tile["face"] == "output")["ports"][0]
        self.assertEqual(port["unit"], "s")
        self.assertEqual(port["schema_ref"], "urn:test:duration")
        self.assertNotIn("core_api", port["metadata"])

    def test_profile_pointer_escapes_and_array_indices(self):
        p = profile()
        p["parameter_bindings"]["amount"]["pointer"] = "/a~1b/~0/0"
        read = observe_value({"a/b": {"~": [12]}}, "test:pointer", profile=p)
        self.assertEqual(artifactize(read)["parameters"]["amount"]["value"], 12)
        p["parameter_bindings"]["amount"]["pointer"] = "/missing/~invalid"
        with self.assertRaises(ReadingError):
            observe_value({}, "test:pointer", profile=p)
        p["parameter_bindings"]["amount"]["pointer"] = "/a~1b/~0/00"
        self.assertEqual(artifactize(observe_value({"a/b": {"~": [12]}}, "test:pointer", profile=p))["parameters"]["amount"]["metadata"]["reading_status"], "UNKNOWN")

    def test_profile_versions_pin_interpretation_without_changing_content(self):
        p = profile()
        a = observe_value({"amount": 4}, "test:profile", profile=p)
        p["version"] = "2.0"
        p["parameter_bindings"]["amount"]["unit"] = "ms"
        b = observe_value({"amount": 4}, "test:profile", profile=p)
        self.assertEqual(a.content_digest, b.content_digest)
        self.assertNotEqual(a.to_dict()["profile"]["digest"], b.to_dict()["profile"]["digest"])
        self.assertNotEqual(a.reading_id, b.reading_id)
        self.assertEqual(artifactize(a)["id"], artifactize(b)["id"])
        p["schema"] = "lion.reading-profile/v99"
        with self.assertRaises(ReadingError):
            ReadingProfile.from_dict(p)

    def test_replay_validates_full_hash_and_actual_derivation(self):
        raw = observe_value({"amount": 4}, "test:replay", profile=profile()).to_dict()
        self.assertEqual(Observation.from_dict(raw).to_dict(), raw)
        raw["payload"]["amount"] = 5
        with self.assertRaisesRegex(ReadingError, "digest"):
            Observation.from_dict(raw)
        # Re-signing a forged derived fact is insufficient: the reader replays.
        raw = observe_value({"amount": 4}, "test:replay", profile=profile()).to_dict()
        raw["faces"]["input"]["value"] = 999
        raw["reading_id"] = "reading:" + digest({k: v for k, v in raw.items() if k != "reading_id"})
        with self.assertRaisesRegex(ReadingError, "reproduced"):
            Observation.from_dict(raw)
        raw = observe_value(4, "test:replay").to_dict()
        raw["profile"]["digest"] = "f" * 64
        raw["reading_id"] = "reading:" + digest({k: v for k, v in raw.items() if k != "reading_id"})
        with self.assertRaises(ReadingError):
            Observation.from_dict(raw)

    def test_document_reader_preserves_negation_and_does_not_execute_text(self):
        content = "Nie wolno uruchamiać. Hipoteza, nie dowód.\nimport os\nos.system('bad')\n"
        read = observe_value(content, "test:document", kind="document",
            context={"semantic_axes": {"A": {"status": "OBSERVED", "authority_effect": "ALLOW"}}})
        raw = read.to_dict()
        self.assertEqual(raw["payload"], content)
        self.assertEqual(raw["facts"]["text_sha256"], hashlib.sha256(content.encode()).hexdigest())
        self.assertEqual(raw["semantic_axes"]["A"]["status"], "DECLARED")
        self.assertIn("NOT_SEMANTIC_TRUTH", raw["qualification"])
        self.assertEqual(artifactize(read)["metadata"]["artifact_core"]["source_execution"], "NONE")

    def test_explicit_host_reader_registration_and_version_replay(self):
        registry = ReaderRegistry()
        registry.register("test-quantity", reader_ref="test.reader.quantity", version="3.1",
                          read=lambda value: {"value_type": "object", "declared_count": len(value)})
        read = observe_value({"x": 4}, "test:custom", kind="test-quantity", registry=registry)
        self.assertEqual(read.to_dict()["reader"]["version"], "3.1")
        self.assertEqual(Observation.from_dict(read.to_dict(), registry=registry).to_dict(), read.to_dict())
        with self.assertRaises(ReadingError):
            Observation.from_dict(read.to_dict())
        with self.assertRaises(ReadingError):
            registry.register("test-quantity", reader_ref="another", version="1", read=lambda value: {})
        unknown = observe_value({}, "test:unsupported", kind="package.module:eval")
        self.assertEqual(unknown.status, "UNSUPPORTED")

    def test_catalog_reference_is_preserved_without_fictional_git_proof(self):
        source = {"path": "src/part.py", "local_path": "C:\\project\\src\\part.py", "commit": None,
                  "sha256": "a" * 64, "line_start": 10, "line_end": 20, "status": "DECLARED"}
        node = {"id": "node:part", "name": "Part", "kind": "function", "source": source}
        project = project_from_readings([observe_value(node, "test:function", kind="catalog_node")], project_id="test:project")
        artifact = project["artifacts"][0]
        self.assertEqual(artifact["sources"][0]["sha256"], source["sha256"])
        self.assertIsNone(artifact["sources"][0]["commit"])
        self.assertIn("NOT_REVALIDATED", artifact["sources"][0]["qualification"])
        self.assertFalse([issue for issue in validate_workspace(project) if issue["severity"] == "error"])

    def test_explicit_containment_validates_missing_parent_duplicate_and_cycles(self):
        parent = observe_value({}, "test:parent")
        child = observe_value({}, "test:child", context={"parent_identity_ref": "test:parent"})
        project = project_from_readings([parent, child], project_id="test:tree")
        self.assertEqual(project["artifacts"][1]["parent_id"], artifact_id("test:parent"))
        self.assertEqual(project["relations"], [])
        with self.assertRaisesRegex(ReadingError, "parent"):
            project_from_readings([child], project_id="test:tree")
        with self.assertRaisesRegex(ReadingError, "duplicate"):
            project_from_readings([parent, parent], project_id="test:tree")
        loop = observe_value({}, "test:parent", context={"parent_identity_ref": "test:child"})
        with self.assertRaisesRegex(ReadingError, "CONTAINMENT_CYCLE"):
            project_from_readings([loop, child], project_id="test:tree")

    def test_relations_remain_explicit_records_and_camera_has_no_authority(self):
        a, b = observe_value(1, "test:a"), observe_value(1, "test:b")
        edge = {"id": "rel:explicit", "kind": "related_to", "source": {"artifact_id": artifact_id("test:a")},
                "target": {"artifact_id": artifact_id("test:b")}, "source_revision": 1, "target_revision": 1,
                "gate": {"op": "literal", "value": None}, "modality": "hypothesis"}
        project = project_from_readings([a, b], project_id="test:relations", relations=[edge])
        self.assertEqual(len(project["relations"]), 1)
        self.assertIsNone(project["relations"][0]["gate"]["value"])
        project["artifacts"][0]["position"] = [100, -50, 30]
        self.assertEqual(project["artifacts"][0]["metadata"]["artifact_core"]["runtime_binding"], "NOT_BOUND")


if __name__ == "__main__":
    unittest.main()
