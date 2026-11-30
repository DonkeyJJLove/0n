"""Operational graph scopes: real pins, multiple views, limits and stale controls."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.model import validate_workspace
from lion_studio.operational_spaces import OperationalSpaces
from lion_studio.self_model import SelfModel
from lion_studio.store import ConflictError
from lion_studio.workspace_db import connect_workspace


class OperationalSpacesR14Tests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name) / "source"; self.source.mkdir()
        self.workspace = Path(self.temp.name) / "workspace"
        self.spaces = OperationalSpaces(self.workspace, self.source)
        self.registry = self.spaces.registry

    def file(self, path="src/main.py", content="def hello():\n    return 'zażółć 🦁'\n"):
        target = self.source / path; target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
        return self.spaces.index_sources([path])["items"][0]

    def artifact(self, name):
        return self.registry.put({"identity_ref": "test:" + name, "name": name, "kind": "idea", "scope": "AS_IS"})["artifact"]

    def function(self, name="Function"):
        return self.spaces.save({"name": name, "kind": "FUNCTIONALITY", "purpose": "Purpose", "intent": "AS_IS", "lifecycle": "ACTIVE"})["definition"]

    def scope(self, seeds, function=None, **profile):
        return self.spaces.save({"name": "Implementation", "kind": "SCOPE", "functionality_id": (function or self.function())["id"], "seeds": seeds, "profile": profile})["definition"]

    def edge(self, source, target, kind="IMPLEMENTS", **fields):
        return self.registry.link({"id": "edge:" + source["id"] + target["id"] + kind, "source": source["id"], "target": target["id"], "kind": kind, "scope": "AS_IS", **fields})["relation"]

    def test_definitions_durable_multiple_scopes_and_many_memberships(self):
        member = self.file(); first = self.function("First"); second = self.function("Second")
        s1 = self.scope([member["id"]], first); s2 = self.scope([member["id"]], first); s3 = self.scope([member["id"]], second)
        for scope in (s1, s2, s3):
            self.spaces.capture(scope["id"])
        reopened = OperationalSpaces(self.workspace, self.source)
        self.assertEqual(2, reopened.list()["total"])
        self.assertEqual(2, len(reopened.get(first["id"])["scopes"]))
        self.assertEqual(3, reopened.memberships(member["id"])["total"])
        self.assertEqual(1, len({item["member"]["artifact_id"] for item in reopened.memberships(member["id"])["items"]}))

    def test_parallel_cas_one_winner_and_history_retained(self):
        function = self.function()
        def update(name):
            try:
                return self.spaces.save({**function, "name": name}, function["revision"])["definition"]["revision"]
            except ConflictError:
                return "CONFLICT"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(update, ("A", "B")))
        self.assertEqual([2, "CONFLICT"], sorted(results, key=str))
        self.assertEqual(2, self.registry.history(function["id"])["total"])

    def test_bound_direction_type_exclusion_cycles_and_candidate_separation(self):
        a, b, c, d, e = [self.artifact(name) for name in "abcde"]
        ab = self.edge(a, b); self.edge(b, a); self.edge(b, c)
        candidate = self.edge(a, d, "MAY_CALL_CANDIDATE")
        proposed = self.edge(a, e, "FUTURE", scope="TARGET")
        scope = self.scope([a["id"]], direction="OUT", relation_kinds=["IMPLEMENTS"], max_depth=1, exclude_ids=[c["id"]])
        snap = self.spaces.capture(scope["id"])["snapshot"]
        self.assertEqual({a["id"], b["id"]}, {m["artifact_id"] for m in snap["members"]})
        self.assertEqual([candidate["id"]], [edge["id"] for edge in snap["candidates"]])
        self.assertEqual([proposed["id"]], [edge["id"] for edge in snap["proposed_edges"]])
        self.assertTrue(any(edge["reason"] == "EXPLICIT_EXCLUSION" for edge in snap["boundary_edges"]))
        reason = next(m for m in snap["members"] if m["artifact_id"] == b["id"])["reasons"][0]
        self.assertEqual(ab["id"], reason["relation_id"])
        self.assertFalse(snap["coverage"]["global_complete"])

    def test_node_and_depth_limits_expose_boundary_no_global_complete(self):
        a, b, c = [self.artifact(name) for name in "abc"]
        self.edge(a, b); self.edge(b, c)
        scope = self.scope([a["id"]], max_nodes=1, max_depth=4)
        snapshot = self.spaces.capture(scope["id"])["snapshot"]
        self.assertEqual(1, len(snapshot["members"]))
        self.assertTrue(snapshot["coverage"]["truncated"])
        self.assertFalse(snapshot["coverage"]["complete_within_policy"])
        self.assertEqual("NODE_LIMIT", snapshot["boundary_edges"][0]["reason"])
        scope2 = self.scope([a["id"]], max_depth=1)
        snapshot2 = self.spaces.capture(scope2["id"])["snapshot"]
        self.assertTrue(any(e["reason"] == "DEPTH_LIMIT" for e in snapshot2["boundary_edges"]))

    def test_preview_has_no_effect_capture_checks_exact_preview_and_reuses_id(self):
        member = self.file(); scope = self.scope([member["id"]])
        before = self.registry.summary()["total"]
        preview = self.spaces.preview(scope["id"])["snapshot"]
        self.assertEqual(before, self.registry.summary()["total"])
        captured = self.spaces.capture(scope["id"], expected_digest=preview["digest"])["snapshot"]
        self.assertEqual(preview, captured)
        count = self.registry.summary()["total"]
        self.assertEqual(captured, self.spaces.capture(scope["id"])["snapshot"])
        self.assertEqual(count, self.registry.summary()["total"])
        (self.source / "src/main.py").write_bytes(b"different\r\n")
        with self.assertRaises(ConflictError):
            self.spaces.capture(scope["id"], expected_digest=preview["digest"])

    def test_exact_frozen_utf8_bom_crlf_survives_file_mutation_and_restart(self):
        content = "\ufeff# żółw 🦁\r\ndef hello():\r\n    return 'ą'\r\n"
        member = self.file(content=content); scope = self.scope([member["id"]])
        snapshot = self.spaces.capture(scope["id"])["snapshot"]
        old_id = snapshot["id"]
        (self.source / "src/main.py").write_bytes(b"changed\n")
        reopened = OperationalSpaces(self.workspace, self.source)
        read = reopened.snapshot_source(old_id, member["id"])
        self.assertTrue(read["historical"])
        self.assertEqual(content, read["read"]["text"])
        self.assertEqual("CRLF", read["read"]["newline_mode"])
        self.assertTrue(read["read"]["bom"])
        self.assertEqual(hashlib.sha256(content.encode("utf-8")).hexdigest(), read["read"]["sha256"])
        self.assertEqual(snapshot, reopened.snapshot(old_id)["snapshot"])
        newer = reopened.capture(scope["id"])["snapshot"]
        comparison = reopened.compare(old_id, newer["id"])["comparison"]
        self.assertEqual([], comparison["membership"]["added"])
        self.assertEqual(member["id"], comparison["content"]["changed"][0]["artifact_id"])

    def test_source_root_namespaces_and_duplicate_basename_are_distinct(self):
        first = self.file("a/same.py", "x = 1\n")
        second = self.file("b/same.py", "x = 1\n")
        other_root = Path(self.temp.name) / "other"; other_root.mkdir(); (other_root / "a").mkdir()
        (other_root / "a/same.py").write_bytes(b"x = 1\n")
        other = OperationalSpaces(self.workspace, other_root).index_sources(["a/same.py"])["items"][0]
        self.assertEqual(3, len({first["id"], second["id"], other["id"]}))
        snapshot = self.spaces.capture(self.scope([other["id"]])["id"])["snapshot"]
        self.assertEqual("EXTERNAL_PIN_ONLY", snapshot["members"][0]["source"]["status"])
        with self.assertRaises(ValueError):
            self.spaces.snapshot_source(snapshot["id"], other["id"])

    def test_reuse_only_explicit_root_and_path_identity_not_sha(self):
        target = self.source / "source.py"; target.write_text("x = 1\n", encoding="utf-8")
        existing = self.registry.put({"identity_ref": "owned:canonical", "name": "source", "kind": "file", "metadata": {"source_workspace": {"path": "source.py", "source_root": str(self.source)}}, "scope": "AS_IS"})["artifact"]
        count = self.registry.summary()["total"]
        indexed = self.spaces.index_sources(["source.py"])["items"][0]
        self.assertEqual(existing["id"], indexed["id"])
        self.assertEqual(count, self.registry.summary()["total"])

    def test_source_identity_survives_both_self_model_indexing_orders(self):
        first = self.file("src/first.py")
        self_model = SelfModel(self.workspace, self.source, self.registry)
        source_subject = self_model.subject({"kind": "SOURCE_FILE", "id": "src/first.py"})
        self.assertEqual(first["id"], source_subject["artifact"]["id"])
        second_path = self.source / "src/second.py"
        second_path.write_text("def second():\n    return 2\n", encoding="utf-8")
        second = self_model.subject({"kind": "SOURCE_FILE", "id": "src/second.py"})["artifact"]
        owner_before = deepcopy(second["metadata"]["self_model"])
        indexed = self.spaces.index_sources(["src/second.py"])["items"][0]
        self.assertEqual(second["id"], indexed["id"])
        self.assertEqual(owner_before, indexed["metadata"]["self_model"])
        self.assertEqual(second["id"], self_model.subject({"kind": "SOURCE_FILE", "id": "src/second.py"})["artifact"]["id"])

    def test_scene_reuses_canonical_id_and_exposes_snapshot_to_editor(self):
        member = self.file(); scope = self.scope([member["id"]])
        snapshot = self.spaces.capture(scope["id"])["snapshot"]
        count = self.registry.summary()["total"]
        one = self.spaces.project(snapshot["id"])["project"]
        two = self.spaces.project(snapshot["id"])["project"]
        self.assertEqual(one, two)
        self.assertEqual(count, self.registry.summary()["total"])
        self.assertEqual(member["id"], one["artifacts"][0]["id"])
        context = one["artifacts"][0]["metadata"]["functional_space"]
        self.assertEqual(snapshot["id"], context["snapshot_id"])
        self.assertEqual(member["id"], context["artifact_id"])
        self.assertEqual([], [i for i in validate_workspace(one) if i["severity"] == "error"])

    def test_compendium_distinguishes_tests_from_test_results_and_candidate_edges(self):
        test = self.file("tests/test_one.py"); code = self.file("src/one.py")
        self.edge(test, code, "VERIFIES", modality="DECLARED")
        snapshot = self.spaces.capture(self.scope([test["id"]])["id"])["snapshot"]
        compendium = self.spaces.compendium(snapshot["id"])["compendium"]
        self.assertTrue(any("uruchomienia" in item for item in compendium["limitations"]))
        tests = next(s for s in compendium["sections"] if s["key"] == "tests")
        self.assertEqual(test["id"], tests["items"][0]["artifact_id"])
        self.assertIn(snapshot["id"], compendium["markdown"])

    def test_deterministic_order_and_stale_scope_cas(self):
        a, b = self.artifact("a"), self.artifact("b"); self.edge(a, b)
        scope = self.scope([b["id"], a["id"]])
        one = self.spaces.preview(scope["id"])["snapshot"]
        changed = self.spaces.save({**scope, "seeds": list(reversed(scope["seeds"]))}, scope["revision"])["definition"]
        self.assertEqual(scope["revision"], changed["revision"])
        self.assertEqual(one["digest"], self.spaces.preview(scope["id"])["snapshot"]["digest"])
        self.spaces.save({**scope, "name": "Changed"}, scope["revision"])
        with self.assertRaises(ConflictError):
            self.spaces.capture(scope["id"], expected_revision=scope["revision"])

    def test_dispatch_rejects_unknown_arguments_and_source_boundary(self):
        with self.assertRaises(ValueError):
            self.spaces.dispatch("list", {"path": "x"})
        with self.assertRaises(ValueError):
            self.spaces.dispatch("save", {"definition": {"name": "x", "unexpected": True}})
        outside = self.spaces.index_sources(["../escape.py"])
        self.assertEqual([], outside["items"])
        self.assertEqual(1, len(outside["omissions"]))

    def test_frozen_source_byte_budget_and_relation_omissions_are_explicit(self):
        files = [self.file("src/" + name + ".py", "x = 1\n") for name in "abc"]
        scope = self.scope([f["id"] for f in files])
        with patch("lion_studio.operational_spaces.MAX_FROZEN_SOURCE_BYTES", 10):
            snapshot = self.spaces.capture(scope["id"])["snapshot"]
        frozen = [m for m in snapshot["members"] if m["source"]["status"] == "SOURCE_SNAPSHOT"]
        skipped = [m for m in snapshot["members"] if m["source"]["status"] == "SOURCE_BYTE_BUDGET"]
        self.assertEqual(1, len(frozen)); self.assertEqual(2, len(skipped))
        self.assertEqual(10, snapshot["coverage"]["source_byte_limit"])
        self.assertEqual(2, len(snapshot["coverage"]["source_unavailable"]))
        self.assertEqual("x = 1\n", self.spaces.snapshot_source(snapshot["id"], frozen[0]["artifact_id"])["read"]["text"])
        with self.assertRaises(ValueError):
            self.spaces.snapshot_source(snapshot["id"], skipped[0]["artifact_id"])
        for left in files:
            for right in files:
                if left != right:
                    self.edge(left, right)
        with patch("lion_studio.operational_spaces.MAX_SNAPSHOT_EDGES", 2):
            bounded = self.spaces.capture(scope["id"])["snapshot"]
        self.assertEqual(2, len(bounded["relations"]))
        self.assertEqual(4, bounded["coverage"]["omitted_edges"]["relations"])
        self.assertTrue(bounded["coverage"]["truncated"])
        self.assertFalse(bounded["coverage"]["global_complete"])

    def test_rootless_old_descriptor_cannot_borrow_active_source_root(self):
        self.file("same.py", "x = 1\n")
        old = self.registry.put({"identity_ref": "self-ui-source:same.py", "name": "same.py", "kind": "implementation_source", "payload": {"path": "same.py"}, "sources": [{"path": "same.py", "sha256": "a" * 64}]})["artifact"]
        snapshot = self.spaces.capture(self.scope([old["id"]])["id"])["snapshot"]
        source = snapshot["members"][0]["source"]
        self.assertEqual("UNRESOLVED_NAMESPACE", source["status"])
        self.assertEqual("a" * 64, source["sha256"])
        self.assertNotIn("content_ref", source)
        with self.assertRaises(ValueError):
            self.spaces.snapshot_source(snapshot["id"], old["id"])

    def test_bootstrap_real_files_repeat_idempotently_and_preserve_scope_edit(self):
        for path in ("src/lion_studio/communication_devices.py", "src/lion_studio/web/control-deck.js", "tests/test_communication_devices_r11.py", "docs/R11_API.md"):
            self.file(path, "# real fixture file: " + path + "\n")
        first = self.spaces.bootstrap_broker()
        count = self.registry.summary()["total"]
        second = self.spaces.bootstrap_broker()
        self.assertEqual(first["functionality"]["id"], second["functionality"]["id"])
        self.assertEqual(first["scope"]["id"], second["scope"]["id"])
        self.assertEqual(first["snapshot"]["id"], second["snapshot"]["id"])
        self.assertEqual(count, self.registry.summary()["total"])
        self.assertEqual(1, self.spaces.list()["total"])
        scope = second["scope"]
        self.spaces.save({**scope, "name": "Operator choice", "profile": {**scope["profile"], "max_depth": 0}}, scope["revision"])
        self.assertEqual("Operator choice", self.spaces.bootstrap_broker()["scope"]["name"])


if __name__ == "__main__":
    unittest.main()
