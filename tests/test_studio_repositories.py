from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lion_studio.repositories import (GitError, _git, clone_repository, discover_repositories,
                                      index_repository, inspect_repository)


@unittest.skipUnless(shutil.which("git"), "Git unavailable")
class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.repo = self.base / "example repo"
        self.repo.mkdir()
        self.git("init", "-b", "main")
        self.git("config", "user.email", "local-test@example.invalid")
        self.git("config", "user.name", "Local test")
        self.put("src/pkg/__init__.py", "from .model import Model\n")
        self.put("src/pkg/model.py", "class Model:\n    def run(self, value: int):\n        def nested():\n            return value\n        return nested()\n\ndef helper():\n    return Model()\n")
        self.put("src/pkg/consumer.py", "from . import model\nimport pkg.model\nimport missing_external\n\ndef work():\n    return model.Model()\n\nraise RuntimeError('SOURCE MUST NEVER EXECUTE')\n")
        self.put("README.md", "# Local Git test\n")
        self.git("add", ".")
        self.git("commit", "-m", "initial")
        self.initial = self.git("rev-parse", "HEAD").strip()
        self.git("remote", "add", "origin", "https://github.com/example/demo.git")

    def git(self, *args):
        result = subprocess.run([shutil.which("git"), "-C", str(self.repo), *args], check=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        return result.stdout.decode("utf-8")

    def put(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)

    def test_inspection_records_branch_and_separate_dirty_worktree(self):
        self.put("README.md", "# Changed locally\n")
        self.put("untracked.txt", "Not in the selected commit\n")
        result = inspect_repository(str(self.repo))
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["branch"], "main")
        self.assertEqual(result["head"], self.initial)
        self.assertTrue(result["worktree"]["dirty"])
        self.assertFalse(result["worktree"]["snapshot_substitution"])
        self.assertEqual({entry["path"] for entry in result["worktree"]["changes"]}, {"README.md", "untracked.txt"})
        self.assertEqual(result["github_url"], "https://github.com/example/demo")
        self.assertIn("main", [branch["name"] for branch in result["branches"]])

    def test_index_pins_git_bytes_instead_of_modified_checkout(self):
        original = (self.repo / "src/pkg/model.py").read_bytes()
        self.put("src/pkg/model.py", "raise Exception('dirty source')\n")
        before = self.git("status", "--porcelain=v1")
        result = index_repository(str(self.repo))
        source = next(node["source"] for node in result["nodes"] if node["source"]["path"] == "src/pkg/model.py" and node["kind"] == "file")
        self.assertEqual(source["commit"], self.initial)
        self.assertEqual(source["sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(source["identity"], "IMMUTABLE_GIT_TREE")
        self.assertFalse(source["local_path_is_snapshot"])
        self.assertEqual(result["repositories"][0]["worktree"]["identity"], "LOCAL_WORKTREE")
        self.assertEqual(before, self.git("status", "--porcelain=v1"))
        self.assertFalse(result["coverage"]["code_executed"])

    def test_branch_selection_never_switches_current_branch(self):
        self.git("checkout", "-b", "alternate")
        self.put("alternate.py", "def alternate(): return 7\n")
        self.git("add", ".")
        self.git("commit", "-m", "alternate")
        alternate = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "main")
        catalog = index_repository(str(self.repo), "alternate")
        self.assertEqual(catalog["repositories"][0]["commit"], alternate)
        self.assertEqual(catalog["repositories"][0]["head"], self.initial)
        self.assertTrue(any(node["name"] == "alternate.py" for node in catalog["nodes"]))
        self.assertFalse((self.repo / "alternate.py").exists())
        self.assertEqual(self.git("branch", "--show-current").strip(), "main")

    def test_recursive_hierarchy_symbols_and_immutable_urls(self):
        result = index_repository(str(self.repo))
        by_id = {node["id"]: node for node in result["nodes"]}
        names = {node["metadata"].get("qualified_name"): node for node in result["nodes"]}
        self.assertEqual(names["Model"]["kind"], "class")
        self.assertEqual(names["Model.run"]["kind"], "method")
        self.assertEqual(names["Model.run.nested"]["kind"], "function")
        nested = names["Model.run.nested"]
        self.assertEqual(by_id[nested["parent_id"]]["metadata"]["qualified_name"], "Model.run")
        self.assertEqual(nested["source"]["line_start"], 3)
        self.assertEqual(nested["source"]["line_end"], 4)
        self.assertEqual(nested["source"]["url"], f"https://github.com/example/demo/blob/{self.initial}/src/pkg/model.py#L3-L4")
        self.assertTrue(all(node["parent_id"] is None or node["parent_id"] in by_id for node in result["nodes"]))
        self.assertEqual(result["coverage"]["git_files_total"], 4)

    def test_static_imports_and_references_are_candidates(self):
        result = index_repository(str(self.repo))
        by_id = {node["id"]: node for node in result["nodes"]}
        imports = [relation for relation in result["relations"] if relation["kind"] == "imports"]
        self.assertTrue(any(by_id[relation["target"]]["source"]["path"] == "src/pkg/model.py" for relation in imports))
        references = [relation for relation in result["relations"] if relation["kind"] == "references"]
        self.assertTrue(any(by_id[relation["target"]]["name"] == "Model" for relation in references))
        self.assertTrue(all(relation["status"] == "INFERRED" and relation["semantic"]["runtime_resolution"] == "UNKNOWN" for relation in result["relations"]))
        self.assertTrue(any("missing_external" in unresolved["modules"] for unresolved in result["coverage"]["unresolved_imports"]))

    def test_protected_and_generated_files_remain_metadata_only(self):
        for name in (".env", "secrets/private.py", "keys/key.py", "node_modules/evil.py", "api_token.json", "private.pem"):
            self.put(name, "SECRET_MARKER_NOT_FOR_CATALOG\n")
        self.git("add", ".")
        self.git("commit", "-m", "metadata-only sources")
        catalog = index_repository(str(self.repo))
        nodes = [node for node in catalog["nodes"] if node["kind"] == "file" and node["name"] != "README.md" and not node["source"]["path"].startswith("src/")]
        self.assertEqual(len(nodes), 6)
        self.assertTrue(all(node["source"]["sha256"] is None for node in nodes))
        self.assertTrue(all(node["metadata"]["content_status"] in {"PROTECTED_SOURCE", "GENERATED_OR_VENDOR"} for node in nodes))
        self.assertNotIn("SECRET_MARKER_NOT_FOR_CATALOG", json.dumps(catalog))
        self.assertEqual(catalog["coverage"]["protected_sources"], 5)
        self.assertEqual(catalog["coverage"]["generated_sources"], 1)
        self.assertFalse(catalog["coverage"]["content_complete"])

    def test_source_budgets_and_file_subset_are_explicit(self):
        self.put("large.py", b"#" * (1024 * 1024 + 1))
        self.git("add", ".")
        self.git("commit", "-m", "large source")
        result = index_repository(str(self.repo))
        large = next(node for node in result["nodes"] if node["name"] == "large.py")
        self.assertEqual(large["metadata"]["content_status"], "BLOB_BYTE_LIMIT")
        limited = index_repository(str(self.repo), max_files=1)
        self.assertEqual(limited["coverage"]["status"], "PARTIAL")
        self.assertFalse(limited["coverage"]["complete"])
        self.assertEqual(sum(node["kind"] == "file" for node in limited["nodes"]), 1)
        self.assertEqual(limited["coverage"]["git_files_total"], 5)

    def test_parse_errors_are_unknown_not_executed(self):
        self.put("invalid.py", "def broken(:\n")
        self.git("add", ".")
        self.git("commit", "-m", "bad syntax")
        result = index_repository(str(self.repo))
        self.assertEqual(result["coverage"]["status"], "PARTIAL")
        self.assertEqual(result["coverage"]["python_parse_errors"][0]["path"], "invalid.py")

    def test_symbols_can_be_omitted_without_source_identity_change(self):
        first = index_repository(str(self.repo), include_symbols=True)
        second = index_repository(str(self.repo), include_symbols=False)
        self.assertEqual(first["catalog_id"], second["catalog_id"])
        self.assertTrue(all(node["kind"] in {"repository", "directory", "file"} for node in second["nodes"]))
        self.assertEqual(second["coverage"]["python_files_parsed"], 0)

    def test_git_documents_have_pinned_sections_and_document_link_candidates(self):
        self.put("README.md", "# Teza\n[Dowód](badania/dowod.md)\n## Założenie\n````\n# not a heading\n````\n")
        self.put("badania/dowod.md", "# Dowód\n")
        self.git("add", ".")
        self.git("commit", "-m", "document graph")
        commit = self.git("rev-parse", "HEAD").strip()
        self.put("README.md", "# Dirty heading\n")
        catalog = index_repository(str(self.repo), source_mode="git")
        self.assertEqual(catalog["coverage"]["document_sections"], 3)
        section = next(node for node in catalog["nodes"] if node["kind"] == "section" and node["name"] == "Założenie")
        self.assertEqual(section["source"]["commit"], commit)
        self.assertEqual(section["source"]["line_start"], 3)
        self.assertEqual(section["source"]["url"], f"https://github.com/example/demo/blob/{commit}/README.md#L3")
        self.assertFalse(any(node["name"] == "Dirty heading" for node in catalog["nodes"]))
        links = [relation for relation in catalog["relations"] if relation["kind"] == "document_link"]
        self.assertEqual(len(links), 1)
        self.assertFalse(links[0]["metadata"]["runtime_observed"])

    def test_missing_ref_reports_unknown_and_no_checkout_changes(self):
        before = self.git("status", "--porcelain=v1")
        result = index_repository(str(self.repo), "missing-ref")
        self.assertEqual(result["coverage"]["status"], "UNKNOWN")
        self.assertEqual(result["nodes"], [])
        self.assertTrue(result["coverage"]["diagnostics"])
        self.assertEqual(before, self.git("status", "--porcelain=v1"))

    def test_option_injection_and_invalid_limits_rejected(self):
        for ref in ("--help", "main\n--help", ""):
            with self.assertRaises(ValueError):
                index_repository(str(self.repo), ref)
        for limit in (True, 0, 20001, "5"):
            with self.assertRaises(ValueError):
                index_repository(str(self.repo), max_files=limit)

    def test_ownership_failure_is_unknown_without_config_mutation(self):
        with patch("lion_studio.repositories._git", side_effect=GitError("GIT_OWNERSHIP_UNKNOWN")) as command:
            result = inspect_repository(str(self.repo))
            self.assertEqual(result["status"], "UNKNOWN")
            self.assertIsNone(result["worktree"]["dirty"])
            self.assertEqual(command.call_count, 1)
            self.assertFalse(any("safe.directory" in str(call) for call in command.call_args_list))

    def test_remote_credentials_never_appear_in_inventory(self):
        self.git("remote", "set-url", "origin", "https://user:PRIVATE_TOKEN@github.com/example/demo.git?secret=PRIVATE_TOKEN")
        result = inspect_repository(str(self.repo))
        self.assertNotIn("PRIVATE_TOKEN", json.dumps(result))
        self.assertEqual(result["github_url"], "https://github.com/example/demo")

    def test_discovery_recurses_into_projects_and_prunes_vendor(self):
        vendor = self.base / "node_modules" / "nested"
        vendor.mkdir(parents=True)
        subprocess.run([shutil.which("git"), "init", str(vendor)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        result = discover_repositories(str(self.base))
        self.assertEqual(len(result["repositories"]), 1)
        self.assertEqual(result["repositories"][0]["path"], str(self.repo.resolve()))
        self.assertTrue(result["coverage"]["recursive"])

    def test_plain_directory_and_subdirectory_fail_explicitly(self):
        self.assertEqual(inspect_repository(str(self.base))["status"], "UNKNOWN")
        nested = inspect_repository(str(self.repo / "src"))
        self.assertEqual(nested["status"], "UNKNOWN")
        self.assertIn("NOT_REPOSITORY_ROOT", nested["diagnostics"][0])

    def test_command_byte_output_cap_is_enforced(self):
        with self.assertRaisesRegex(GitError, "GIT_OUTPUT_LIMIT"):
            _git(self.repo, ["--version"], max_output=1)

    def test_clone_rejects_nonpublic_urls_and_existing_destination(self):
        urls = ["file:///tmp/repository", "ssh://github.com/example/demo", "https://user:pass@github.com/example/demo",
                "https://github.com/example/demo?token=secret", "https://evil.invalid/example/demo",
                "--upload-pack=bad", "https://github.com/../demo", "https://github.com/example/.."]
        with patch("lion_studio.repositories._git") as command:
            for url in urls:
                with self.subTest(url=url), self.assertRaises(ValueError):
                    clone_repository(url, str(self.base / "new"))
            with self.assertRaises(ValueError):
                clone_repository("https://github.com/example/demo", str(self.repo))
            command.assert_not_called()

    def test_clone_is_explicit_no_checkout_or_submodule_execution(self):
        destination = self.base / "new repo"
        with patch("lion_studio.repositories._git", return_value=b"") as command, \
                patch("lion_studio.repositories.inspect_repository", return_value={"status": "OBSERVED"}):
            result = clone_repository("https://github.com/example/demo.git", str(destination), "feature/topic")
        calls = command.call_args_list
        self.assertEqual(calls[0].args[1], ["check-ref-format", "--branch", "feature/topic"])
        clone_args = calls[1].args[1]
        self.assertIn("--no-checkout", clone_args)
        self.assertIn("--no-recurse-submodules", clone_args)
        self.assertEqual(clone_args[-2], "https://github.com/example/demo.git")
        self.assertEqual(Path(clone_args[-1]), destination.resolve())
        self.assertFalse(result["checkout_performed"])
        self.assertFalse(result["submodules_fetched"])

    def test_clone_failure_leaves_partial_directory_for_review(self):
        destination = self.base / "partial"
        def failing(*args, **kwargs):
            destination.mkdir()
            (destination / "marker").write_text("keep", encoding="utf-8")
            raise GitError("GIT_TIMEOUT")
        with patch("lion_studio.repositories._git", side_effect=failing):
            result = clone_repository("https://github.com/example/demo", str(destination))
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual((destination / "marker").read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
