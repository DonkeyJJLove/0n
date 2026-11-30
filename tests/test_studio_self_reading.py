"""Source-readback, stable identities and static composition without execution."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.model import simulate_workspace, validate_workspace
from lion_studio.self_reading import read_self_model, validate_descriptor


class SelfReadingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "modeler"
        self.root.mkdir()
        self.descriptor = {"schema": "lion.self-model-descriptor/v1", "system_id": "test.modeler",
            "name": "Modeler", "source_paths": ["run_studio.py", "src/studio", "configs/self-model.json"],
            "entrypoints": [{"path": "run_studio.py"}, {"path": "src/studio/server.py", "symbol": "main"}],
            "layers": [{"id": "presentation", "paths": ["src/studio/server.py"]}],
            "adapters": [{"id": "custom", "paths": ["src/studio/server.py"],
                "python_ref": "bad_module:raise_on_import", "binding": "DECLARATION_ONLY_NOT_IMPORTED"}]}
        self.put("configs/self-model.json", json.dumps(self.descriptor))
        self.put("run_studio.py", "from studio.server import main\nif __name__ == '__main__':\n    main()\n")
        self.put("src/studio/__init__.py", "raise RuntimeError('NEVER_IMPORT')\n")
        self.put("src/studio/server.py", "def normalize(value: int) -> int:\n    return value + 1\n\ndef main(argv=None):\n    return normalize(2)\n\nraise RuntimeError('NEVER_EXECUTE')\n")

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    @staticmethod
    def artifact(result, path, qualified=None, kind=None):
        return next(entry for entry in result["project"]["artifacts"]
            if entry["metadata"]["self_source"]["path"] == path
            and entry["metadata"]["self_source"]["qualified_name"] == qualified
            and (kind is None or entry["metadata"]["self_source"]["kind"] == kind))

    def read(self, **kwargs):
        return read_self_model(self.root, **kwargs)

    def test_real_source_projection_is_valid_and_never_executes_inspected_code(self):
        with patch("lion_studio.repositories._git", side_effect=AssertionError("filesystem must not invoke Git")):
            result = self.read(include_catalog=True)
        self.assertEqual(result["status"], "SOURCE_PROJECTION_READY")
        self.assertEqual(result["effect"], "READ_ONLY")
        self.assertFalse(result["code_executed"])
        self.assertFalse(result["runtime_observed"])
        self.assertEqual(validate_workspace(result["project"]), [])
        self.assertFalse(result["composition_root"]["adapter_imports_performed"])
        self.assertIsNone(result["source_vector"][0]["commit"])
        self.assertEqual(simulate_workspace(result["project"])["status"], "NO_EXECUTABLE_RELATIONS")
        self.assertTrue(all(len(entry["tiles"]) >= 14 for entry in result["project"]["artifacts"]))
        self.assertEqual(self.artifact(result, "", kind="directory")["kind"], "application")

    def test_repeat_read_is_stable_but_changed_bytes_create_new_reading_not_new_object(self):
        first, second = self.read(), self.read()
        before = self.artifact(first, "src/studio/server.py", "main")
        again = self.artifact(second, "src/studio/server.py", "main")
        self.assertEqual(before["id"], again["id"])
        self.assertEqual(before["metadata"]["artifact_core"], again["metadata"]["artifact_core"])
        old_unrelated = self.artifact(first, "run_studio.py")
        self.put("src/studio/server.py", "def main(argv=None):\n    return 999\n")
        changed = self.read()
        after = self.artifact(changed, "src/studio/server.py", "main")
        self.assertEqual(before["id"], after["id"])
        self.assertNotEqual(before["metadata"]["artifact_core"]["reading_id"], after["metadata"]["artifact_core"]["reading_id"])
        self.assertNotEqual(before["sources"][0]["sha256"], after["sources"][0]["sha256"])
        # Global snapshot epoch changes; unrelated source content remains equal.
        self.assertEqual(old_unrelated["metadata"]["artifact_core"]["content_digest"],
            self.artifact(changed, "run_studio.py")["metadata"]["artifact_core"]["content_digest"])

    def test_static_composition_recovers_bootstrap_import_and_main_call_with_source_pin(self):
        result = self.read()
        entries = result["composition_root"]["entrypoints"]
        self.assertTrue(all(entry["status"] == "SOURCE_OBSERVED" for entry in entries))
        self.assertTrue(all(entry["artifact_id"] for entry in entries))
        calls = result["composition_root"]["call_edges"]
        main_call = next(call for call in calls if call["metadata"]["expression"] == "main")
        self.assertEqual(main_call["source_ref"]["path"], "run_studio.py")
        self.assertEqual(main_call["source_ref"]["line_start"], 3)
        self.assertEqual(main_call["source_ref"]["sha256"], hashlib.sha256((self.root / "run_studio.py").read_bytes()).hexdigest())
        self.assertEqual(main_call["qualification"], "STATIC_CALL_CANDIDATE_BINDING_UNVERIFIED")
        self.assertFalse(main_call["metadata"]["name_shadowing_excluded"])
        self.assertFalse(result["composition_root"]["runtime_call_graph"])

    def test_python_signature_ports_describe_inputs_without_executability_or_evaluated_defaults(self):
        result = self.read()
        function = self.artifact(result, "src/studio/server.py", "normalize")
        port = next(port for tile in function["tiles"] for port in tile["ports"] if port["id"] == "arg:value")
        self.assertEqual(port["type"], "integer")
        self.assertEqual(port["parameter"], "")
        self.assertNotIn("core_api", port.get("metadata", {}))
        self.assertEqual(function["metadata"]["port_qualification"], "STATIC_SIGNATURE_NOT_RUNTIME_CALLABILITY")
        self.assertEqual(function["metadata"]["self_model_layer_ids"], ["presentation"])
        self.assertFalse(any(relation["kind"] == "dataflow" for relation in result["project"]["relations"]))

    def test_containment_and_small_scene_budget_preserve_parents_and_report_omissions(self):
        result = self.read(max_artifacts=4)
        identities = {entry["id"] for entry in result["project"]["artifacts"]}
        self.assertEqual(len(identities), 4)
        self.assertTrue(all(entry["parent_id"] is None or entry["parent_id"] in identities for entry in result["project"]["artifacts"]))
        self.assertFalse(result["coverage"]["scene_complete"])
        self.assertGreater(result["coverage"]["omitted_from_scene"], 0)
        self.assertEqual(validate_workspace(result["project"]), [])

    def test_tiny_file_budget_preserves_explicit_system_identity_from_descriptor(self):
        full = self.read()
        limited = self.read(max_files=1)
        self.assertEqual(full["descriptor"]["system_id"], limited["descriptor"]["system_id"])
        self.assertEqual(full["project"]["project_id"], limited["project"]["project_id"])
        self.assertEqual(self.artifact(full, "", kind="directory")["id"],
            self.artifact(limited, "", kind="directory")["id"])
        self.assertEqual(limited["descriptor_source"]["sha256"], hashlib.sha256((self.root / "configs/self-model.json").read_bytes()).hexdigest())
        self.assertEqual(len(limited["readings"]), len(limited["project"]["artifacts"]))
        self.assertIn("DESCRIPTOR_READ_OUTSIDE_GENERAL_INDEX_FILE_BUDGET", limited["diagnostics"])

    def test_duplicate_lexical_declarations_keep_separate_artifact_ids(self):
        self.put("src/studio/conditional.py", "if False:\n    def same():\n        return 1\nelse:\n    def same():\n        return 2\n")
        result = self.read()
        duplicates = [entry for entry in result["project"]["artifacts"]
            if entry["metadata"]["self_source"]["qualified_name"] == "same"]
        self.assertEqual(len(duplicates), 2)
        self.assertNotEqual(duplicates[0]["id"], duplicates[1]["id"])
        self.assertEqual(validate_workspace(result["project"]), [])

    def test_distinct_static_call_sites_on_one_line_keep_distinct_edges(self):
        self.put("src/studio/server.py", "def one():\n    return 1\n\ndef main():\n    one(); one()\n")
        result = self.read()
        calls = [relation for relation in result["project"]["relations"] if relation["kind"] == "calls_candidate"
            and relation["metadata"]["expression"] == "one"]
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0]["id"], calls[1]["id"])
        self.assertNotEqual(calls[0]["metadata"]["column_offset"], calls[1]["metadata"]["column_offset"])

    def test_installed_wheel_requires_an_explicit_source_root_without_scanning_dependencies(self):
        installed = Path(self.temp.name) / "site-packages"
        (installed / "lion_studio").mkdir(parents=True)
        (installed / "lion_studio" / "self_reading.py").write_text("# installed adapter", encoding="utf-8")
        with patch("lion_studio.self_reading.index_repository", side_effect=AssertionError("must not scan site-packages")):
            result = read_self_model(installed)
        self.assertEqual(result["status"], "SOURCE_ROOT_NOT_CONFIGURED")
        self.assertEqual(result["project"]["artifacts"], [])
        self.assertFalse(result["coverage"]["scene_complete"])
        self.assertTrue(result["diagnostics"])
        self.assertEqual(result["descriptor"]["system_id"], "lion.polyhedral.studio")

    def test_default_source_root_distinguishes_editable_project_and_wheel_layout(self):
        from lion_studio import self_reading
        editable_module = self.root / "src/lion_studio/self_reading.py"
        editable_module.parent.mkdir(parents=True, exist_ok=True)
        editable_module.write_text("# editable adapter", encoding="utf-8")
        with patch.object(self_reading, "__file__", str(editable_module)):
            self.assertEqual(self_reading.default_source_root(), self.root)

        installed = Path(self.temp.name) / "python/lib/site-packages"
        wheel_module = installed / "lion_studio/self_reading.py"
        wheel_module.parent.mkdir(parents=True)
        wheel_module.write_text("# installed adapter", encoding="utf-8")
        with patch.object(self_reading, "__file__", str(wheel_module)):
            selected = self_reading.default_source_root()
        self.assertEqual(selected, installed)
        with patch.object(self_reading, "index_repository", side_effect=AssertionError("wheel must not scan environment")):
            result = self_reading.read_self_model(selected)
        self.assertEqual(result["status"], "SOURCE_ROOT_NOT_CONFIGURED")
        self.assertEqual(result["readings"], [])

    def test_descriptor_template_matches_versioned_source_config(self):
        from lion_studio.self_reading import default_self_descriptor
        project = Path(__file__).resolve().parents[1]
        self.assertEqual(default_self_descriptor(), json.loads((project / "configs/self-model.json").read_text(encoding="utf-8")))

    def test_descriptor_is_bounded_declaration_and_cannot_reference_outside_root(self):
        for path in ("../outside.json", "/tmp/outside.json", "C:/outside.json", "a/../b", "a\\b"):
            changed = copy.deepcopy(self.descriptor)
            changed["source_paths"] = [path]
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_descriptor(changed)
        with self.assertRaises(ValueError):
            self.read(descriptor="missing.json")
        with self.assertRaises(ValueError):
            self.read(max_artifacts=True)
        self.assertEqual(self.read()["composition_root"]["adapters"][0]["python_ref"], "bad_module:raise_on_import")

    def test_changed_source_between_index_and_read_is_diagnostic_not_unpinned_reparse(self):
        from lion_studio import self_reading
        original = self_reading.index_repository
        def index_then_change(*args, **kwargs):
            catalog = original(*args, **kwargs)
            self.put("src/studio/server.py", "def foreign():\n    return 77\n")
            return catalog
        with patch.object(self_reading, "index_repository", side_effect=index_then_change):
            result = self.read()
        self.assertTrue(any("STATIC_SOURCE_NOT_READ: src/studio/server.py" in diagnostic for diagnostic in result["diagnostics"]))
        self.assertFalse(any(call["metadata"]["expression"] == "foreign" for call in result["composition_root"]["call_edges"]))

    @unittest.skipUnless(shutil.which("git"), "Git is required for immutable source-mode verification")
    def test_git_commit_and_working_files_are_separate_sources(self):
        def git(*args):
            result = subprocess.run(["git", "-c", "core.hooksPath=" + str(self.root / "no-hooks"),
                "-C", str(self.root), *args], capture_output=True, check=True)
            return result.stdout.decode("utf-8").strip()
        git("init", "--quiet")
        git("add", ".")
        git("-c", "user.name=Self Reader Test", "-c", "user.email=self-reader@example.invalid", "commit", "--quiet", "-m", "initial")
        commit = git("rev-parse", "HEAD")
        self.put("src/studio/server.py", "def main(argv=None):\n    return 111\n")
        immutable = self.read(source_mode="git")
        local = self.read(source_mode="filesystem")
        first = self.artifact(immutable, "src/studio/server.py", "main")
        current = self.artifact(local, "src/studio/server.py", "main")
        self.assertEqual(first["id"], current["id"])
        self.assertEqual(first["sources"][0]["commit"], commit)
        self.assertIsNone(current["sources"][0]["commit"])
        self.assertNotEqual(first["sources"][0]["sha256"], current["sources"][0]["sha256"])
        self.assertTrue(immutable["source_vector"][0]["worktree"]["dirty"])
        unavailable = self.read(source_mode="git", ref="absent-commit")
        self.assertEqual(unavailable["status"], "SOURCE_UNAVAILABLE")
        self.assertEqual(unavailable["project"]["artifacts"], [])


if __name__ == "__main__":
    unittest.main()
