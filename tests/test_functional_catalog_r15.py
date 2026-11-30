"""Catalog ownership, exact source evidence and artifact-context regression."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lion_studio.functional_catalog import FunctionalCatalog
from lion_studio.knowledge import KnowledgeStore
from lion_studio.model import normalize_workspace
from lion_studio.operational_spaces import OperationalSpaces
from lion_studio.store import ConflictError, Store
from lion_studio.workspace_db import connect_workspace


class FunctionalCatalogR15Tests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "source"; self.root.mkdir()
        self.workspace = Path(self.temp.name) / "workspace"
        self.catalog = FunctionalCatalog(self.workspace, self.root)
        self.spaces = OperationalSpaces(self.workspace, self.root)
        self.registry = self.catalog.registry

    def file(self, path="src/pkg/core.py", text="def hello(value):\n    return value\n"):
        target = self.root / path; target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
        return self.spaces.index_sources([path])["items"][0]

    def artifact(self, name="Artifact", description=""):
        return self.registry.put({"name": name, "kind": "component", "description": description, "scope": "AS_IS"})["artifact"]

    def link(self, source, target, kind="IMPLEMENTS"):
        return self.registry.link({"source": source["id"], "target": target["id"], "kind": kind, "scope": "AS_IS"})["relation"]

    def snapshot(self, source):
        function = self.spaces.save({"name": "Test functionality", "kind": "FUNCTIONALITY"})["definition"]
        scope = self.spaces.save({"name": "Scope", "kind": "SCOPE", "functionality_id": function["id"], "seeds": [source["id"]]})["definition"]
        return self.spaces.capture(scope["id"])["snapshot"]

    def test_profile_durable_cas_and_search_without_mutating_identity_owner(self):
        artifact = self.artifact()
        before = self.registry.get(artifact["id"])["artifact"]
        saved = self.catalog.describe(artifact["id"], {"present": "Przekazuje komunikat", "purpose": "Broker połączeń", "future": "Obsługa nowej floty", "tags": ["misje"]}, expected_artifact_revision=1)
        self.assertEqual(1, saved["profile"]["revision"])
        self.assertEqual(before, self.registry.get(artifact["id"])["artifact"])
        reopened = FunctionalCatalog(self.workspace, self.root)
        self.assertEqual("Przekazuje komunikat", reopened.detail(artifact["id"])["profile"]["present"])
        self.assertEqual([artifact["id"]], [item["id"] for item in reopened.list(q="połączeń misje", described_only=True)["items"]])
        self.assertEqual(0, reopened.list(description_state="MISSING")["total"])
        with self.assertRaises(ConflictError):
            reopened.describe(artifact["id"], {"present": "Stale write"}, expected_revision=0)

    def test_profile_parallel_cas_one_winner_and_artifact_drift_is_explicit(self):
        artifact = self.artifact()
        def update(value):
            try:
                return self.catalog.describe(artifact["id"], {"present": value})["profile"]["revision"]
            except ConflictError:
                return "CONFLICT"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(update, ["First", "Second"]))
        self.assertEqual([1, "CONFLICT"], sorted(results, key=str))
        self.registry.put({**artifact, "name": "Updated"}, expected_revision=artifact["revision"])
        self.assertEqual("STALE_ARTIFACT_REVISION", self.catalog.detail(artifact["id"])["profile"]["currentness"])
        with self.assertRaises(ConflictError):
            self.catalog.describe(artifact["id"], {"present": "Current?"}, 1, expected_artifact_revision=1)

    def test_description_pins_actual_source_bytes_and_marks_stale_without_registry_edit(self):
        source = self.file()
        saved = self.catalog.describe(source["id"], {"present": "Zwraca argument"})["profile"]
        self.assertEqual(source["id"], saved["source_version_vector"][0]["artifact_id"])
        self.assertEqual("CURRENT", saved["currentness"])
        (self.root / "src/pkg/core.py").write_text("def hello(value):\n    return None\n", encoding="utf-8")
        result = self.catalog.detail(source["id"])
        self.assertEqual(source["revision"], result["artifact"]["revision"])
        self.assertEqual("STALE_SOURCE", result["profile"]["currentness"])
        self.assertNotEqual(result["profile"]["changed_sources"][0]["sha256"], result["profile"]["changed_sources"][0]["current_sha256"])

    def test_ui_description_pins_related_implementation_file(self):
        artifact = self.artifact("UI broker"); source = self.file()
        self.link(source, artifact)
        self.catalog.describe(artifact["id"], {"present": "Panel brokera"})
        (self.root / "src/pkg/core.py").unlink()
        profile = self.catalog.detail(artifact["id"])["profile"]
        self.assertEqual("STALE_SOURCE", profile["currentness"])
        self.assertIsNone(profile["changed_sources"][0]["current_sha256"])

    def test_structured_generation_validates_canonical_predecessor_and_acceptance(self):
        predecessor, artifact = self.artifact("Generation one"), self.artifact("Generation two")
        model = {"future": "Nowy kontrakt", "responsibilities": ["Routing"], "compatibility": ["Kontrakt v1"],
                 "generation": {"number": 2, "predecessor_id": predecessor["identity_ref"], "goal": "Przejście bez utraty powiązań", "acceptance_criteria": ["Dotychczasowe bindy są rozwiązywane"]}}
        profile = self.catalog.describe(artifact["id"], model)["profile"]
        self.assertEqual(predecessor["id"], profile["generation"]["predecessor_id"])
        self.assertEqual(2, profile["generation"]["number"])
        self.assertEqual(model["generation"]["acceptance_criteria"], profile["generation"]["acceptance_criteria"])
        self.assertEqual("TARGET", self.catalog.analyze(artifact["id"], perspective="TARGET")["perspective"])
        with self.assertRaises(ValueError):
            self.catalog.describe(artifact["id"], {"generation": {"number": True}}, 1)

    def test_selected_source_analysis_real_ast_and_static_import_candidates(self):
        source = self.file()
        caller = self.file("src/pkg/caller.py", "from pkg.core import hello\n\nanswer = hello(2)\n")
        self.file("src/other/core.py", "def different():\n    pass\n")
        result = self.catalog.analyze(source["id"])
        self.assertEqual("hello", result["source"]["symbols"][0]["name"])
        self.assertEqual("MATCHES_DECLARED_PIN", result["source"]["currentness"])
        candidates = [item for item in result["evidence"]["dependencies"] if item["basis"] == "PYTHON_IMPORT_DECLARATION"]
        self.assertEqual([caller["id"]], [item["artifact_id"] for item in candidates])
        self.assertTrue(all(item["qualification"] == "STATIC_CANDIDATE" and item["execution"] == "NOT_OBSERVED" for item in candidates))
        self.assertFalse(result["coverage"]["runtime_attested"])
        with connect_workspace(self.workspace) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='source_workspace_runs'").fetchone())

    def test_source_bytes_drift_detected_and_foreign_namespace_not_read(self):
        source = self.file()
        (self.root / "src/pkg/core.py").write_text("def evolved():\n    return 2\n", encoding="utf-8")
        result = self.catalog.analyze(source["id"])
        self.assertEqual("SOURCE_CHANGED", result["source"]["currentness"])
        self.assertEqual("evolved", result["source"]["symbols"][0]["name"])
        other = self.root.parent / "foreign"; other.mkdir()
        with patch.object(self.catalog.boundary, "_file", side_effect=AssertionError("must not read foreign source")):
            foreign = self.registry.put({"name": "Foreign", "kind": "implementation_source", "metadata": {"source_workspace": {"path": "src/pkg/core.py", "source_root": str(other)}}})["artifact"]
            self.assertEqual("EXTERNAL_PIN_ONLY", self.catalog.detail(foreign["id"])["source"]["status"])

    def test_registered_relations_keep_ui_identity_and_group_code_docs_tests(self):
        artifact = self.artifact("UI · Broker")
        code = self.file(); documentation = self.file("docs/broker.md", "# Broker\nOpis\n"); test = self.file("tests/test_core.py", "def test_x():\n    pass\n")
        for linked in [code, documentation, test]:
            self.link(linked, artifact)
        result = self.catalog.analyze(artifact["id"])
        self.assertEqual(artifact["id"], result["artifact"]["id"])
        self.assertIsNone(result["source"])
        self.assertEqual(1, len(result["evidence"]["code"]))
        self.assertEqual(1, len(result["evidence"]["documentation"]))
        self.assertEqual("NOT_OBSERVED", result["evidence"]["tests"][0]["execution"])
        self.assertEqual(3, result["relations"]["total"])
        self.assertTrue(all(item["other_artifact"]["name"] for item in result["relations"]["items"]))

    def test_historical_analysis_uses_frozen_bytes_even_after_live_source_change(self):
        source = self.file(text="def before():\n    return 1\n")
        snapshot = self.snapshot(source)
        (self.root / "src/pkg/core.py").write_text("def after():\n    return 2\n", encoding="utf-8")
        with patch.object(self.catalog.boundary, "_file", side_effect=AssertionError("must not substitute live source")):
            result = self.catalog.analyze(source["id"], snapshot_id=snapshot["id"], snapshot_digest=snapshot["digest"])
        self.assertEqual("before", result["source"]["symbols"][0]["name"])
        self.assertEqual("PINNED_SNAPSHOT", result["source"]["currentness"])
        self.assertEqual("PINNED_SNAPSHOT_ONLY", result["coverage"]["dependency_scan"]["scope"])
        with self.assertRaises(ConflictError):
            self.catalog.analyze(source["id"], snapshot_id=snapshot["id"], snapshot_digest="0" * 64)

    def test_historical_unfrozen_source_does_not_substitute_live_bytes(self):
        source = self.file()
        descriptor = source["metadata"]["source_workspace"]
        descriptor["source_root"] = str(self.root.parent / "historical-root")
        source = self.registry.put({**source, "metadata": {**source["metadata"], "source_workspace": descriptor}}, source["revision"])["artifact"]
        snapshot = self.snapshot(source)
        with patch.object(self.catalog.boundary, "_file", side_effect=AssertionError("must not substitute")):
            result = self.catalog.analyze(source["id"], snapshot_id=snapshot["id"], snapshot_digest=snapshot["digest"])
        self.assertEqual("PINNED_SNAPSHOT", result["source"]["currentness"])
        self.assertNotIn("symbols", result["source"])

    def test_persisted_project_scene_id_resolves_to_same_canonical_artifact(self):
        store = Store(self.workspace)
        project = store.create(normalize_workspace({"name": "Project", "artifacts": [{"id": "scene-object", "name": "Broker", "kind": "component"}], "relations": []}))
        result = self.catalog.resolve(project_id=project["project_id"], object_id="scene-object")
        self.assertNotEqual("scene-object", result["artifact_id"])
        again = self.catalog.resolve(project_id=project["project_id"], object_id="scene-object")
        self.assertEqual(result["artifact_id"], again["artifact_id"])
        self.assertEqual("Broker", self.catalog.analyze(result["artifact_id"])["artifact"]["name"])

    def test_unsaved_draft_analysis_preserves_current_node_and_relations_without_admission(self):
        store = Store(self.workspace)
        project = store.create(normalize_workspace({"name": "Project", "artifacts": [{"id": "one", "name": "Saved", "kind": "component"}, {"id": "two", "name": "Peer", "kind": "component"}], "relations": []}))
        canonical = self.catalog.resolve(project_id=project["project_id"], object_id="one")["artifact_id"]
        project["artifacts"][0]["name"] = "Current unsaved"
        project["artifacts"][0]["metadata"]["artifact_registry"] = {"artifact_id": canonical}
        project["relations"].append({"id": "new-edge", "kind": "depends_on", "source": {"artifact_id": "one"}, "target": {"artifact_id": "two"}})
        before = self.registry.summary()["total"]
        resolved = self.catalog.resolve(project_id=project["project_id"], object_id="one", project=project)
        self.assertEqual("CLIENT_DRAFT_NOT_PERSISTED", resolved["basis"])
        result = self.catalog.analyze(canonical, project=project)
        self.assertEqual("Current unsaved", result["artifact"]["name"])
        self.assertEqual("new-edge", result["relations"]["items"][0]["id"])
        self.assertTrue(result["context"]["readonly"])
        self.assertEqual("CLIENT_DRAFT_NOT_PERSISTED", result["context"]["currentness"])
        self.assertEqual(before, self.registry.summary()["total"])
        self.assertEqual("Saved", store.get(project["project_id"])["artifacts"][0]["name"])
        with self.assertRaises(ValueError):
            self.catalog.resolve(project_id="wrong-project", object_id="one", project=project)

    def test_draft_foreign_namespace_and_unresolved_source_do_not_borrow_host_root(self):
        self.file()
        project = normalize_workspace({"project_id": "draft", "name": "Draft", "artifacts": [{"id": "one", "name": "Foreign", "kind": "component", "metadata": {"source_workspace": {"path": "src/pkg/core.py", "source_root": str(self.root.parent / "foreign")}}}], "relations": []})
        with patch.object(self.catalog.boundary, "_file", side_effect=AssertionError("foreign source must not be read")):
            result = self.catalog.analyze("one", project=project)
        self.assertEqual("EXTERNAL_PIN_ONLY", result["source"]["status"])

    def test_explicit_source_resolve_reuses_canonical_owner_and_rejects_escape(self):
        source = self.file()
        result = self.catalog.resolve(path="src/pkg/core.py")
        self.assertEqual(source["id"], result["artifact_id"])
        with self.assertRaises(ValueError):
            self.catalog.resolve(path="../outside.py")
        with self.assertRaises(ValueError):
            self.catalog.resolve(artifact_id=source["id"], path="src/pkg/core.py")

    def test_existing_knowledge_descriptions_are_composed_without_new_store(self):
        artifact = self.artifact()
        knowledge = KnowledgeStore(self.workspace)
        saved = knowledge.save({"title": "Opis brokera", "summary": "Istniejąca wiedza", "target_ref": {"project_id": "existing-project", "project_revision": 1, "artifact_id": artifact["id"]}})
        result = self.catalog.detail(artifact["id"])
        self.assertEqual("KnowledgeStore", result["knowledge"]["owner"])
        self.assertEqual(saved["id"], result["knowledge"]["items"][0]["id"])

    def test_project_local_ids_do_not_mix_descriptions_across_projects(self):
        store = Store(self.workspace)
        first = store.create(normalize_workspace({"name": "First", "artifacts": [{"id": "same-id", "name": "First artifact", "kind": "component"}], "relations": []}))
        second = store.create(normalize_workspace({"name": "Second", "artifacts": [{"id": "same-id", "name": "Second artifact", "kind": "component"}], "relations": []}))
        canonical = self.catalog.resolve(project_id=first["project_id"], object_id="same-id")["artifact_id"]
        knowledge = KnowledgeStore(self.workspace)
        correct = knowledge.save({"title": "Correct", "target_ref": {"project_id": first["project_id"], "project_revision": 1, "artifact_id": "same-id"}})
        knowledge.save({"title": "Unrelated", "target_ref": {"project_id": second["project_id"], "project_revision": 1, "artifact_id": "same-id"}})
        result = self.catalog.detail(canonical)
        self.assertEqual([correct["id"]], [item["id"] for item in result["knowledge"]["items"]])

    def test_strict_dispatch_and_clear_unknown_artifact_error(self):
        artifact = self.artifact()
        for operation, args in [("catalog.analyze", {"artifact_id": artifact["id"], "source_root": "/tmp"}), ("catalog.list", {"limit": True}), ("catalog.list", {"q": []})]:
            with self.assertRaises(ValueError):
                self.catalog.dispatch(operation, args)
        with self.assertRaisesRegex(KeyError, "FUNCTIONAL_CATALOG_ARTIFACT_NOT_FOUND"):
            self.catalog.analyze("unregistered-scene-object")
        with self.assertRaises(ConflictError):
            self.catalog.analyze(artifact["id"], expected_revision=2)

    def test_source_path_metadata_does_not_count_as_functional_description(self):
        source = self.file()
        ui = self.artifact("UI role", description="Przygotowuje wątek misji")
        missing = self.catalog.list(description_state="MISSING")["items"]
        self.assertEqual([source["id"]], [item["id"] for item in missing])
        self.assertEqual("SOURCE_METADATA_ONLY", missing[0]["description_origin"])
        self.assertEqual([ui["id"]], [item["id"] for item in self.catalog.list(described_only=True)["items"]])
        self.catalog.describe(source["id"], {"present": "Udostępnia funkcję hello"})
        self.assertEqual(2, self.catalog.list(described_only=True)["total"])

    def test_source_read_budget_has_explicit_description_omissions(self):
        artifact = self.artifact()
        for name in ["a", "b", "c"]:
            source = self.file("src/" + name + ".py", "def hello():\n    return 'bounded'\n")
            self.link(source, artifact)
        with patch("lion_studio.functional_catalog.MAX_SCAN_BYTES", 45):
            result = self.catalog.analyze(artifact["id"])
            self.assertLessEqual(result["coverage"]["source_bytes_read"], 45)
            profile = self.catalog.describe(artifact["id"], {"present": "Ograniczona analiza"})["profile"]
        self.assertTrue(profile["source_omissions"])
        self.assertEqual("SOURCE_COVERAGE_INCOMPLETE", profile["currentness"])


if __name__ == "__main__":
    unittest.main()
