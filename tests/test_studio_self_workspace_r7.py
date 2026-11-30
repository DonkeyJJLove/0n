"""R7 self-world, local Git versions and source-owned foundation regressions."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.catalog_store import CatalogStore
from lion_studio.foundations import ensure_foundations
from lion_studio.knowledge import simulate_algorithm
from lion_studio.model import normalize_workspace, validate_workspace
from lion_studio.self_reading import read_self_model
from lion_studio.self_workspace import SelfWorkspace
from lion_studio.store import IntegrityError, Store, digest
from lion_studio.version_organization import VersionOrganization
from lion_studio.workspace_db import connect_workspace, database_path


class SourceFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "source"
        self.root.mkdir()
        self.workspace = self.root / "workspace"
        self.descriptor = {"schema": "lion.self-model-descriptor/v1", "system_id": "fixture.r7.studio",
            "name": "Studio testowe", "source_paths": [],
            "entrypoints": [{"path": "run_studio.py"}, {"path": "src/demo.py", "symbol": "main"}],
            "layers": [], "adapters": []}
        self.put("configs/self-model.json", json.dumps(self.descriptor, ensure_ascii=False))
        self.put(".gitignore", "workspace/\nbroker-worktrees/\n.lion-upgrade-backups/\n")
        self.put("run_studio.py", "from src.demo import main\nif __name__ == '__main__':\n    main()\n")
        self.put("src/demo.py", "def main(value: int = dangerous_default()) -> bool:\n    return value > 0\n\nraise RuntimeError('SOURCE_MUST_NOT_EXECUTE')\n")
        self.put("docs/readme.md", "# Studio testowe\n\nŹródłowa deklaracja.\n")

    def put(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def source_snapshot(self):
        return {path.relative_to(self.root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in self.root.rglob("*") if path.is_file()
                and path.relative_to(self.root).parts[0] not in {"workspace", ".git", "broker-worktrees", ".lion-upgrade-backups"}}

    def git(self, *arguments):
        result = subprocess.run(["git", "-c", "core.hooksPath=" + str(self.root / "no-hooks"),
            "-C", str(self.root), *arguments], check=True, capture_output=True)
        return result.stdout.decode("utf-8").strip()

    def init_git(self):
        self.git("init", "--quiet")
        self.git("add", ".")
        self.git("-c", "user.name=R7 Fixture", "-c", "user.email=r7@example.invalid",
                 "commit", "--quiet", "-m", "Source definitions")
        return self.git("rev-parse", "HEAD")

    def saved_project(self, store, name="Własny zapis"):
        return store.create(normalize_workspace({"project_id": "requested", "name": name,
            "artifacts": [{"id": "manual", "name": "Ręczna deklaracja"}]}))

    @staticmethod
    def valid_project(project):
        return [item for item in validate_workspace(project) if item["severity"] == "error"]


class SelfWorkspaceR7Tests(SourceFixture):
    def test_initial_self_world_keeps_older_work_and_default_is_persistent(self):
        before = self.source_snapshot()
        store = Store(self.workspace)
        older = self.saved_project(store, "Projekt R6")
        manager = SelfWorkspace(store, self.root)
        info = manager.ensure()
        self_id = info["available_self_project"]
        self.assertNotEqual(self_id, older["project_id"])
        self.assertEqual(info["default_project_id"], self_id)
        self.assertEqual(store.get(older["project_id"]), older)
        self_project = store.get(self_id)
        self.assertEqual(self_project["metadata"]["self_spawn"]["runtime_effect"], "NONE")
        self.assertFalse(self_project["metadata"]["self_spawn"]["code_executed"])
        self.assertEqual(self.valid_project(self_project), [])
        manager.set_default(older["project_id"])
        reopened = SelfWorkspace(Store(self.workspace), self.root).ensure()
        self.assertEqual(reopened["default_project_id"], older["project_id"])
        self.assertEqual(reopened["available_self_project"], self_id)
        self.assertEqual(len(store.list_projects()), 2)
        self.assertEqual(self.source_snapshot(), before)
        self.assertEqual(database_path(self.workspace), Path(info["database"]))

    def test_preexisting_explicit_default_and_manually_edited_self_project_survive_reopen(self):
        store = Store(self.workspace)
        manual = self.saved_project(store)
        manager = SelfWorkspace(store, self.root)
        manager.set_default(manual["project_id"])
        info = manager.ensure()
        self_id = info["available_self_project"]
        self.assertEqual(info["default_project_id"], manual["project_id"])
        edited = store.get(self_id)
        edited["name"] = "Ręcznie opracowany świat"
        edited["metadata"]["operator_note"] = {"keep": True}
        edited["artifacts"][0]["description"] = "Nie nadpisuj ponownym samoodczytem"
        saved = store.save(edited, edited["revision"], reason="Manual self-world edit")
        SelfWorkspace(Store(self.workspace), self.root).ensure()
        self.assertEqual(store.get(self_id), saved)
        self.assertEqual(store.verify(self_id)["revisions"], 2)
        self.assertEqual(manager.default_project_id(), manual["project_id"])

    def test_refresh_is_preview_keeps_saved_design_and_old_source_snapshot(self):
        store = Store(self.workspace)
        manager = SelfWorkspace(store, self.root)
        info = manager.ensure()
        saved = store.get(info["available_self_project"])
        saved["name"] = "Operator zachowuje swój model"
        saved = store.save(saved, saved["revision"])
        first_pin = deepcopy(saved["metadata"]["self_spawn"])
        self.put("src/demo.py", "def main(value: int = 2) -> bool:\n    return value > 0\n")
        before = self.source_snapshot()
        project_count = len(store.list_projects())
        preview = manager.refresh({"source_mode": "filesystem", "max_artifacts": 80})
        self.assertEqual(preview["status"], "PREVIEW")
        self.assertFalse(preview["saved_design"])
        self.assertEqual(preview["qualification"], "SOURCE_READ_AND_CATALOG_SNAPSHOT_NOT_CODE_CHANGE")
        self.assertEqual(store.get(saved["project_id"]), saved)
        self.assertEqual(len(store.list_projects()), project_count)
        self.assertEqual(manager.default_project_id(), saved["project_id"])
        self.assertEqual(self.valid_project(preview["project"]), [])
        new_pin = preview["project"]["metadata"]["self_spawn"]
        self.assertNotEqual(first_pin["catalog_id"], new_pin["catalog_id"])
        catalogs = CatalogStore(self.workspace, seed=False)
        self.assertTrue(catalogs.get(first_pin["catalog_id"], first_pin["catalog_revision"])["nodes"])
        self.assertTrue(catalogs.get(new_pin["catalog_id"], new_pin["catalog_revision"])["nodes"])
        self.assertGreater(preview["reading_events"], 0)
        self.assertEqual(self.source_snapshot(), before)

    def test_large_static_call_graph_stays_in_pinned_catalog_and_scene_can_run_algorithm(self):
        self.descriptor["adapters"] = [{"id": "fixture.declared-reader", "paths": ["src/demo.py"],
            "python_ref": "never_import:reader", "binding": "DECLARATION_ONLY_NOT_IMPORTED"}]
        self.put("configs/self-model.json", json.dumps(self.descriptor))
        store = Store(self.workspace)
        manager = SelfWorkspace(store, self.root)
        before = self.source_snapshot()
        from lion_studio import self_reading
        real_read = self_reading.read_self_model
        expected_compositions = []

        def large_graph(*args, **kwargs):
            reading = real_read(*args, **kwargs)
            # Enough realistic nested records to exceed the algorithm's JSON
            # node budget if embedded in the scene, while remaining below 8 MiB.
            reading["composition_root"]["call_edges"] = [{
                "id": "fixture:call:" + str(index), "source": "fixture:caller", "target": "fixture:callee",
                "kind": "calls_candidate", "qualification": "STATIC_CALL_CANDIDATE_BINDING_UNVERIFIED",
                "source_ref": {"path": "src/demo.py", "commit": None, "tree": None, "blob": None,
                    "sha256": "0" * 64, "line_start": index + 1, "line_end": index + 1,
                    "pointer": "/calls/" + str(index)},
                "metadata": {"expression": "main", "runtime_observed": False, "binding_verified": False,
                    "name_shadowing_excluded": False, "receiver_type_proven": False,
                    "syntax": {"line": index + 1, "column": 0},
                    "analysis_notes": [{"assumption": "static only", "value": None},
                                       {"assumption": "no provider", "value": None}]}}
                for index in range(3000 + len(expected_compositions))]
            expected_compositions.append(deepcopy(reading["composition_root"]))
            return reading

        with patch.object(self_reading, "read_self_model", side_effect=large_graph):
            previews = [manager.refresh({"max_artifacts": 40}), manager.refresh({"max_artifacts": 40})]
        refs = []
        for preview, composition in zip(previews, expected_compositions):
            scene = preview["project"]
            summary = scene["metadata"]["self_reading"]["composition_root"]
            self.assertNotIn("call_edges", summary)
            self.assertEqual(summary["call_edge_count"], len(composition["call_edges"]))
            self.assertEqual(summary["entrypoints"], composition["entrypoints"])
            self.assertEqual(summary["adapters"], composition["adapters"])
            ref = summary["call_edges_ref"]
            refs.append(ref)
            self.assertEqual(ref["pointer"], "/metadata/self_reading_composition_root/call_edges")
            self.assertEqual(ref["sha256"], digest(composition["call_edges"]))
            self.assertEqual(ref["catalog_id"], scene["metadata"]["self_spawn"]["catalog_id"])
            self.assertEqual(ref["revision"], scene["metadata"]["self_spawn"]["catalog_revision"])
            pinned = CatalogStore(self.workspace, seed=False).get(ref["catalog_id"], ref["revision"])
            self.assertEqual(pinned["metadata"]["self_reading_composition_root"], composition)
            resolved = pinned
            for token in ref["pointer"].split("/")[1:]:
                resolved = resolved[token.replace("~1", "/").replace("~0", "~")]
            self.assertEqual(resolved, composition["call_edges"])
            self.assertEqual(digest(resolved), ref["sha256"])
            self.assertLess(len(json.dumps(scene).encode("utf-8")), 512 * 1024)
            self.assertGreater(len(json.dumps(composition).encode("utf-8")), 512 * 1024)
            self.assertEqual(self.valid_project(scene), [])
            target = scene["artifacts"][0]
            target["parameters"] = {"input": {"type": "number", "unit": "s", "value": 2},
                                    "output": {"type": "number", "unit": "s", "value": 0}}
            config = {"name": "Bounded scene calculation", "rules": [{
                "source": {"artifact_id": target["id"], "parameter": "input"},
                "target": {"artifact_id": target["id"], "parameter": "output"},
                "transform": "scale", "factor": 2}]}
            simulation = simulate_algorithm(config, scene)
            self.assertEqual(simulation["status"], "COMPLETE")
            self.assertEqual(simulation["candidate"]["artifacts"][0]["parameters"]["output"]["value"], 4)
            self.assertEqual(target["parameters"]["output"]["value"], 0)
            unbounded = deepcopy(scene)
            unbounded["metadata"]["self_reading"]["composition_root"] = composition
            with self.assertRaisesRegex(ValueError, "JSON przekracza limit"):
                simulate_algorithm(config, unbounded)
        # Same source snapshot, fresh composition metadata survives reindex;
        # both exact revisions remain resolvable after the second refresh.
        self.assertEqual(refs[0]["catalog_id"], refs[1]["catalog_id"])
        self.assertEqual(refs[1]["revision"], refs[0]["revision"] + 1)
        self.assertNotEqual(refs[0]["sha256"], refs[1]["sha256"])
        self.assertEqual(store.list_projects(), [])
        self.assertEqual(self.source_snapshot(), before)

    def test_active_workspace_bytes_do_not_change_source_pin_or_get_parsed(self):
        store = Store(self.workspace)
        manager = SelfWorkspace(store, self.root)
        first = manager.refresh()
        self.saved_project(store, "Zmieniona baza, nie źródła")
        database_only_refresh = manager.refresh()
        self.assertEqual(first["project"]["metadata"]["self_spawn"]["catalog_id"],
                         database_only_refresh["project"]["metadata"]["self_spawn"]["catalog_id"])
        self.put("workspace/should_never_be_source.py", "def forbidden_workspace_symbol() -> int:\n    return 999\n")
        self.put("workspace/studio.sqlite3-wal.fixture", "Unrelated changing workspace bytes")
        self.put("broker-worktrees/candidate.py", "def forbidden_candidate_symbol():\n    return 999\n")
        self.put(".lion-upgrade-backups/version/source.py", "def forbidden_backup_symbol():\n    return 999\n")
        second = manager.refresh()
        first_pin = first["project"]["metadata"]["self_spawn"]
        second_pin = second["project"]["metadata"]["self_spawn"]
        # New generated directory boundaries can affect the first inventory;
        # their changing contents never become source material on repeat reads.
        third = manager.refresh()
        third_pin = third["project"]["metadata"]["self_spawn"]
        self.assertEqual(second_pin["catalog_id"], third_pin["catalog_id"])
        self.assertEqual(second_pin["descriptor_digest"], first_pin["descriptor_digest"])
        catalog = CatalogStore(self.workspace, seed=False).get(third_pin["catalog_id"])
        self.assertFalse(any(node.get("path", "").startswith("workspace/") for node in catalog["nodes"]))
        self.assertFalse(any("forbidden_" in node["name"] for node in catalog["nodes"]))
        boundary = next(node for node in catalog["nodes"] if node.get("path") == "workspace")
        self.assertEqual(boundary["metadata"]["content_status"], "WORKSPACE_DATA_USE_ARTIFACT_REGISTRY")

    def test_no_editable_source_has_explicit_fallback_without_scan_or_replacement(self):
        installed = Path(self.temp.name) / "installed"
        installed.mkdir()
        (installed / "dependency.py").write_text("raise RuntimeError('DO_NOT_IMPORT')", encoding="utf-8")
        store = Store(self.workspace)
        manager = SelfWorkspace(store, installed)
        info = manager.ensure()
        project = store.get(info["available_self_project"])
        self.assertEqual(project["metadata"]["self_spawn"]["qualification"], "SOURCE_ROOT_NOT_CONFIGURED")
        self.assertEqual(self.valid_project(project), [])
        self.assertEqual(CatalogStore(self.workspace, seed=False).list_catalogs(), [])
        self.assertEqual(SelfWorkspace(store, installed).ensure()["available_self_project"], project["project_id"])

    def test_invalid_default_or_refresh_options_do_not_create_revisions(self):
        store = Store(self.workspace)
        manager = SelfWorkspace(store, self.root)
        info = manager.ensure()
        saved = store.get(info["available_self_project"])
        for options in ([], {"source_mode": "auto"}, {"max_files": True}, {"max_artifacts": 451},
                        {"ref": ""}, {"unknown": "ignored?"}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                manager.refresh(options)
        for value in (None, "", False):
            with self.subTest(value=value), self.assertRaises(ValueError):
                manager.set_default(value)
        with self.assertRaises(KeyError):
            manager.set_default("project:absent")
        self.assertEqual(store.get(saved["project_id"]), saved)
        self.assertEqual(manager.default_project_id(), saved["project_id"])

    @unittest.skipUnless(shutil.which("git"), "Git is required for read-only commit observations")
    def test_git_refresh_preserves_head_dirty_worktree_and_uses_committed_source(self):
        commit = self.init_git()
        committed_hash = hashlib.sha256((self.root / "src/demo.py").read_bytes()).hexdigest()
        store = Store(self.workspace)
        manager = SelfWorkspace(store, self.root)
        info = manager.ensure()
        saved = store.get(info["available_self_project"])
        self.put("src/demo.py", "def main(value: int = 5) -> bool:\n    return False\n")
        before, dirty = self.source_snapshot(), self.git("status", "--porcelain=v1")
        result = manager.refresh({"source_mode": "git", "ref": commit})
        self.assertEqual(self.git("rev-parse", "HEAD"), commit)
        self.assertEqual(self.git("status", "--porcelain=v1"), dirty)
        self.assertEqual(self.source_snapshot(), before)
        self.assertEqual(store.get(saved["project_id"]), saved)
        pin = result["project"]["metadata"]["self_spawn"]
        catalog = CatalogStore(self.workspace, seed=False).get(pin["catalog_id"])
        self.assertEqual(catalog["repositories"][0]["commit"], commit)
        file_node = next(node for node in catalog["nodes"] if node.get("path", node.get("source", {}).get("path")) == "src/demo.py" and node["kind"] == "file")
        self.assertEqual(file_node["source"]["sha256"], committed_hash)
        self.assertEqual(pin["ref"], commit)


class SelfReadingRegressionsR7Tests(SourceFixture):
    def test_absent_optional_descriptor_works_when_configs_directory_is_missing(self):
        plain = Path(self.temp.name) / "plain"
        plain.mkdir()
        (plain / "main.py").write_text("def identity(value: str) -> str:\n    return value\n", encoding="utf-8")
        result = read_self_model(plain, source_mode="filesystem")
        self.assertEqual(result["status"], "SOURCE_PROJECTION_READY")
        self.assertEqual(result["descriptor_source"]["identity"], "GENERATED_DEFAULT_DECLARATION")
        self.assertTrue(any(message.startswith("NO_VERSIONED_DESCRIPTOR") for message in result["diagnostics"]))
        self.assertEqual(self.valid_project(result["project"]), [])
        for exists in (False, True):
            if exists:
                (plain / "configs").mkdir()
            with self.subTest(configs_exists=exists), self.assertRaisesRegex(ValueError, "Descriptor absent"):
                read_self_model(plain, descriptor="configs/missing.json")

    def test_static_return_annotation_maps_primitive_types_without_evaluation(self):
        self.put("src/types.py", "def number() -> float:\n    return 1.5\n\ndef enabled() -> bool:\n    return True\n\ndef name() -> str:\n    return 'x'\n\ndef count() -> int:\n    return 1\n\ndef items() -> list:\n    return []\n\ndef mapping() -> dict:\n    return {}\n\ndef complex_result() -> CustomClass:\n    return missing()\n")
        result = read_self_model(self.root)
        artifacts = {node["metadata"]["self_source"]["qualified_name"]: node
                     for node in result["project"]["artifacts"]
                     if node["metadata"]["self_source"]["path"] == "src/types.py"
                     and node["metadata"]["self_source"]["qualified_name"]}
        for name, expected in (("number", "number"), ("enabled", "boolean"), ("name", "string"), ("count", "integer"), ("items", "array"), ("mapping", "object"), ("complex_result", "any")):
            with self.subTest(name=name):
                artifact = artifacts[name]
                port = next(port for tile in artifact["tiles"] for port in tile["ports"] if port["id"] == "return")
                self.assertEqual(port["type"], expected)
                self.assertEqual(port["direction"], "out")
                self.assertEqual(port["parameter"], "")
                self.assertNotIn("core_api", port.get("metadata", {}))
                self.assertEqual(artifact["metadata"]["port_qualification"], "STATIC_SIGNATURE_NOT_RUNTIME_CALLABILITY")
        self.assertFalse(result["code_executed"])
        self.assertEqual(self.valid_project(result["project"]), [])

    @unittest.skipUnless(shutil.which("git"), "Git is required for optional descriptor and protected source checks")
    def test_git_missing_descriptor_and_tracked_workspace_are_explicit_not_parsed(self):
        (self.root / "configs/self-model.json").unlink()
        self.put("workspace/opaque.py", "def forbidden_workspace_symbol():\n    return 1\n")
        self.init_git()
        self.git("add", "-f", "workspace/opaque.py")
        self.git("-c", "user.name=R7 Fixture", "-c", "user.email=r7@example.invalid", "commit", "--quiet", "-m", "Protected metadata fixture")
        result = read_self_model(self.root, source_mode="git", include_catalog=True)
        self.assertEqual(result["status"], "SOURCE_PROJECTION_READY")
        self.assertEqual(result["descriptor_source"]["identity"], "GENERATED_DEFAULT_DECLARATION")
        self.assertFalse(any(node["name"] == "forbidden_workspace_symbol" for node in result["catalog"]["nodes"]))
        omitted = {row["path"]: row["reason"] for row in result["catalog"]["coverage"]["content_omitted"]}
        self.assertEqual(omitted["workspace/opaque.py"], "WORKSPACE_DATA_USE_ARTIFACT_REGISTRY")


@unittest.skipUnless(shutil.which("git"), "Git is required for local version graphs")
class VersionOrganizationR7Tests(SourceFixture):
    def setUp(self):
        super().setUp()
        self.first = self.init_git()
        self.put("docs/readme.md", "# Druga wersja\n\nZmiana dokumentu.\n")
        self.git("add", "docs/readme.md")
        self.git("-c", "user.name=R7 Fixture", "-c", "user.email=r7@example.invalid", "commit", "--quiet", "-m", "Second local version")
        self.head = self.git("rev-parse", "HEAD")
        self.git("branch", "fixture-side", self.first)
        self.git("tag", "fixture-v1", self.first)
        self.registry = ArtifactRegistry(self.workspace)
        self.artifact = self.registry.put({"identity_ref": "fixture:definition", "name": "Definicja artefaktu",
            "kind": "definition", "payload": {"value": 1}}, 0)["artifact"]
        self.versions = VersionOrganization(self.workspace, self.root, self.registry)

    def test_observe_local_graph_does_not_checkout_fetch_or_change_dirty_files(self):
        self.put("src/demo.py", "# Uncommitted source stays untouched\n")
        before, dirty = self.source_snapshot(), self.git("status", "--porcelain=v1")
        observed = self.versions.observe_git(limit=1)
        self.assertEqual(observed["status"], "OBSERVED")
        self.assertEqual(observed["head"], self.head)
        self.assertEqual([row["id"] for row in observed["commits"]], [self.head])
        self.assertEqual(observed["coverage"]["parent_boundaries"], [self.first])
        self.assertTrue(observed["coverage"]["truncated"])
        self.assertFalse(observed["coverage"]["remote_fetched"])
        self.assertFalse(observed["checkout_changed"])
        self.assertEqual(observed["runtime_effect"], "NONE")
        refs = {row["name"] for row in observed["refs"]}
        self.assertIn("refs/heads/fixture-side", refs)
        self.assertIn("refs/tags/fixture-v1", refs)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.head)
        self.assertEqual(self.git("status", "--porcelain=v1"), dirty)
        self.assertEqual(self.source_snapshot(), before)
        reopened = VersionOrganization(self.workspace, self.root, ArtifactRegistry(self.workspace))
        self.assertEqual(reopened.latest(), observed)

    def test_projection_separates_git_parents_from_artifact_revision_history(self):
        second = self.registry.put({"id": self.artifact["id"], "name": "Ręczna druga rewizja", "payload": {"value": 2}}, 1)["artifact"]
        observed = self.versions.observe_git(limit=100)
        result = self.versions.get(self.artifact["id"])
        self.assertEqual([row["revision"] for row in result["versions"]], [2, 1])
        self.assertEqual(result["artifact"]["revision"], second["revision"])
        self.assertEqual(result["git"], observed)
        projected = self.versions.project(self.artifact["id"], limit=100)
        project = projected["project"]
        self.assertEqual(self.valid_project(project), [])
        commits = [node for node in project["artifacts"] if node["kind"] == "git_commit"]
        self.assertEqual({node["metadata"]["git_commit"]["id"] for node in commits}, {self.first, self.head})
        self.assertEqual(len(project["relations"]), 1)
        relation = project["relations"][0]
        self.assertEqual(relation["kind"], "git_parent")
        self.assertEqual(relation["source"]["artifact_id"], "git-commit:" + self.head)
        self.assertEqual(relation["target"]["artifact_id"], "git-commit:" + self.first)
        self.assertFalse(relation["metadata"]["executable"])
        self.assertNotIn(self.artifact["id"], {node["id"] for node in project["artifacts"]})
        self.assertEqual(projected["runtime_effect"], "NONE")
        smaller = self.versions.project(self.artifact["id"], limit=1)["project"]
        coverage = smaller["metadata"]["version_organization"]["coverage"]
        self.assertEqual(coverage["visible_commits"], 1)
        self.assertEqual(coverage["omitted_from_observation"], 1)
        self.assertEqual(smaller["relations"], [])
        self.assertEqual(self.git("rev-parse", "HEAD"), self.head)
        self.assertEqual(self.registry.get(self.artifact["id"])["artifact"], second)

    def test_missing_or_corrupt_observation_is_not_projected_as_valid(self):
        self.assertEqual(self.versions.latest()["status"], "NOT_OBSERVED")
        with self.assertRaises(ValueError):
            self.versions.project(self.artifact["id"])
        observed = self.versions.observe_git()
        with connect_workspace(self.workspace) as db:
            db.execute("UPDATE workspace_git_observations SET document=? WHERE id=?", (json.dumps({"status": "OBSERVED"}), observed["observation_id"]))
        for action in (self.versions.latest, lambda: self.versions.project(self.artifact["id"])):
            with self.assertRaises(IntegrityError):
                action()
        self.assertEqual(self.git("rev-parse", "HEAD"), self.head)

    def test_invalid_limits_do_not_record_observations(self):
        for value in (True, 0, 501, "2", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.versions.observe_git(value)
        self.assertEqual(self.versions.latest()["status"], "NOT_OBSERVED")

    def test_non_repository_records_unavailable_without_inventing_commits(self):
        plain = Path(self.temp.name) / "not-git"
        plain.mkdir()
        (plain / "document.txt").write_text("No repository", encoding="utf-8")
        versions = VersionOrganization(self.workspace, plain, self.registry)
        observed = versions.observe_git()
        self.assertEqual(observed["status"], "UNAVAILABLE")
        self.assertEqual(observed["commits"], [])
        self.assertEqual(versions.latest(), observed)
        self.assertEqual((plain / "document.txt").read_text(), "No repository")
        with self.assertRaises(ValueError):
            versions.project(self.artifact["id"])


class FoundationsR7Tests(SourceFixture):
    def setUp(self):
        super().setUp()
        self.registry = ArtifactRegistry(self.workspace)
        self.foundations = {"schema": "lion.studio-foundations/v1", "version": "fixture-7.0", "records": [
            {"identity_ref": "0n:application:studio", "name": "Aplikacja", "kind": "application", "description": "Źródłowa deklaracja",
             "payload": {"live_self_modification": False}, "path": "configs/self-model.json"},
            {"identity_ref": "0n:metaform:artifact", "name": "Metaforma", "kind": "metaform", "description": "Definicja",
             "payload": {"identity_is_not_digest": True}, "path": "src/demo.py"},
            {"identity_ref": "0n:process:self-evolution", "name": "Proces kandydujący", "kind": "process", "scope": "CANDIDATE",
             "description": "Bez samouruchomienia", "payload": {"generation_limit": 2}, "path": "configs/artifact-metaform.json"}],
            "relations": [{"source": "0n:metaform:artifact", "target": "0n:application:studio", "kind": "defines"},
                          {"source": "0n:process:self-evolution", "target": "0n:application:studio", "kind": "proposes_evolution_of"}]}
        self.write_definitions()

    def write_definitions(self):
        self.put("configs/artifact-metaform.json", json.dumps(self.foundations, ensure_ascii=False))

    def test_seeding_is_idempotent_with_source_pins_and_declarative_relations(self):
        before = self.source_snapshot()
        first = ensure_foundations(self.registry, self.root)
        second = ensure_foundations(ArtifactRegistry(self.workspace), self.root)
        self.assertEqual(first["created"], 3)
        self.assertEqual(second["created"], 0)
        self.assertEqual(first["artifacts"], second["artifacts"])
        self.assertEqual(self.registry.summary()["total"], 3)
        self.assertEqual(self.registry.summary()["relations"], 2)
        app_id = first["artifacts"]["0n:application:studio"]
        meta = self.registry.get("0n:metaform:artifact")["artifact"]
        self.assertEqual(meta["parent_id"], app_id)
        self.assertEqual(meta["sources"][0]["sha256"], hashlib.sha256((self.root / "src/demo.py").read_bytes()).hexdigest())
        self.assertFalse(meta["metadata"]["foundation"]["automatic_overwrite"])
        self.assertEqual(meta["modality"], "DECLARED")
        self.assertEqual(meta["qualifications"][0]["basis"], "DECLARED")
        self.assertEqual(self.registry.history(meta["id"])["total"], 1)
        for edge in self.foundations["relations"]:
            relation = self.registry.get_relation("foundation-relation:" + digest(edge)[:32])["relation"]
            self.assertFalse(relation["metadata"]["executable"])
            self.assertEqual(relation["scope"], "CANDIDATE" if edge["kind"] == "proposes_evolution_of" else "AS_IS")
        self.assertEqual(self.source_snapshot(), before)

    def test_existing_manual_record_is_not_replaced_even_on_first_seed(self):
        manual = self.registry.put({"identity_ref": "0n:metaform:artifact", "name": "Moja własna metaforma",
            "kind": "metaform", "description": "Ręczny właściciel", "payload": {"manual": True}}, 0)["artifact"]
        seeded = ensure_foundations(self.registry, self.root)
        self.assertEqual(seeded["created"], 2)
        self.assertEqual(self.registry.get(manual["id"])["artifact"], manual)
        self.assertEqual(self.registry.history(manual["id"])["total"], 1)

    def test_source_refresh_cannot_undo_manual_tombstone_or_relation_edit(self):
        ensure_foundations(self.registry, self.root)
        meta = self.registry.get("0n:metaform:artifact")["artifact"]
        manual = self.registry.put({"id": meta["id"], "name": "Własny wybór", "status": "TOMBSTONE"}, meta["revision"])["artifact"]
        edge = self.foundations["relations"][0]
        relation_id = "foundation-relation:" + digest(edge)[:32]
        relation = self.registry.get_relation(relation_id)["relation"]
        edited_relation = self.registry.link({"id": relation_id, "name": "Wycofana ręcznie", "status": "TOMBSTONE"}, relation["revision"])["relation"]
        self.foundations["version"] = "fixture-7.1"
        self.foundations["records"][1]["name"] = "Nowa nazwa w definicjach"
        self.foundations["records"][1]["payload"] = {"should_not_overwrite": True}
        self.write_definitions()
        result = ensure_foundations(ArtifactRegistry(self.workspace), self.root)
        self.assertEqual(result["created"], 0)
        self.assertEqual(self.registry.get(meta["id"])["artifact"], manual)
        self.assertEqual(self.registry.get_relation(relation_id)["relation"], {**edited_relation, "digest": digest(edited_relation), "present": True})
        self.assertEqual(self.registry.history(meta["id"])["total"], 2)
        self.assertEqual(self.registry.history(relation_id)["total"], 2)

    def test_missing_foundations_has_no_registry_or_source_effect(self):
        (self.root / "configs/artifact-metaform.json").unlink()
        before = self.source_snapshot()
        self.assertEqual(ensure_foundations(self.registry, self.root), {"status": "NO_SOURCE_DEFINITIONS", "created": 0})
        self.assertEqual(self.registry.summary()["total"], 0)
        self.assertEqual(self.source_snapshot(), before)


if __name__ == "__main__":
    unittest.main()
