"""Actual local-source indexing, source identity and navigable document graph."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.architecture import validate_catalog
from lion_studio.catalog_store import CatalogStore
from lion_studio.model import validate_workspace
from lion_studio.navigation import scope_view
from lion_studio.repositories import GitError, index_repository
from lion_studio.source_inventory import index_directory


class LocalSourceInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "writeups"
        self.root.mkdir()

    def put(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
        return path

    def test_document_folder_without_git_has_recursive_sections_links_and_python(self):
        document = self.put("artykuły/Teza.md", "# Teza\n[Dowód](../badania/dowód.md)\n## Założenie\nTreść\n")
        self.put("badania/dowód.md", "# Wynik\n```python\n# not a section\n```\n")
        self.put("tools/analyze.py", "class Analyzer:\n    def run(self, value: int):\n        return value\n\nraise RuntimeError('never execute')\n")
        catalog = index_repository(str(self.root))
        self.assertEqual(validate_catalog(catalog), [])
        by_id = {node["id"]: node for node in catalog["nodes"]}
        self.assertEqual(catalog["coverage"]["source_basis"], "LOCAL_FILESYSTEM_SNAPSHOT")
        self.assertEqual(catalog["coverage"]["document_sections"], 3)
        section = next(node for node in by_id.values() if node["name"] == "Założenie")
        self.assertEqual(by_id[section["parent_id"]]["name"], "Teza")
        method = next(node for node in by_id.values() if node["name"] == "run")
        self.assertEqual(method["kind"], "method")
        self.assertEqual(method["source"]["line_start"], 2)
        self.assertEqual(len([relation for relation in catalog["relations"] if relation["kind"] == "document_link"]), 1)
        source = next(node["source"] for node in by_id.values() if node["kind"] == "file" and node["name"] == "Teza.md")
        self.assertEqual(source["sha256"], hashlib.sha256(document.read_bytes()).hexdigest())
        self.assertIsNone(source["commit"])
        self.assertIsNone(source["url"])
        self.assertFalse(catalog["coverage"]["atomic_snapshot"])
        self.assertFalse(catalog["coverage"]["code_executed"])
        root = next(node for node in by_id.values() if node["parent_id"] is None)
        view = scope_view(catalog, root["id"])
        self.assertEqual(view["metadata"]["navigation"]["total_children"], 3)
        self.assertFalse([issue for issue in validate_workspace(view) if issue["severity"] == "error"])

    def test_snapshot_identity_changes_with_bytes_but_stable_source_ids_allow_comparison(self):
        self.put("report.md", "# First\n")
        first = index_directory(str(self.root))
        second = index_directory(str(self.root))
        self.assertEqual(first["catalog_id"], second["catalog_id"])
        self.put("report.md", "# Second\n")
        changed = index_directory(str(self.root))
        self.assertNotEqual(first["catalog_id"], changed["catalog_id"])
        self.assertEqual(first["nodes"][1]["id"], changed["nodes"][1]["id"])
        self.assertNotEqual(first["nodes"][1]["source"]["sha256"], changed["nodes"][1]["source"]["sha256"])

    def test_explicit_local_source_does_not_invoke_git_or_fabricate_ownership(self):
        (self.root / ".git").mkdir()
        self.put("local.md", "# Live worktree\n")
        with patch("lion_studio.repositories._git", side_effect=GitError("GIT_OWNERSHIP_UNKNOWN")) as git:
            refused = index_repository(str(self.root), source_mode="auto")
            self.assertEqual(refused["coverage"]["status"], "UNKNOWN")
            git.assert_called_once()
        with patch("lion_studio.repositories._git", side_effect=AssertionError("Git must not run")) as git:
            local = index_repository(str(self.root), source_mode="filesystem")
            git.assert_not_called()
        self.assertTrue(any(node["name"] == "local.md" for node in local["nodes"]))
        self.assertIsNone(local["repositories"][0]["commit"])

    def test_protected_generated_and_links_are_boundaries_without_content_or_traversal(self):
        self.put(".env", "SECRET_MARKER\n")
        self.put("node_modules/secret.md", "# SECRET_MARKER\n")
        self.put("secrets/private.md", "# SECRET_MARKER\n")
        self.put("visible.md", "# Visible\n")
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        (outside / "outside.md").write_text("# SECRET_MARKER", encoding="utf-8")
        try:
            (self.root / "linked").symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            pass
        catalog = index_directory(str(self.root))
        paths = {node.get("path") for node in catalog["nodes"]}
        self.assertNotIn("node_modules/secret.md", paths)
        self.assertNotIn("secrets/private.md", paths)
        self.assertNotIn("linked/outside.md", paths)
        self.assertNotIn("SECRET_MARKER", json.dumps(catalog))
        protected = next(node for node in catalog["nodes"] if node["name"] == ".env")
        self.assertIsNone(protected["source"]["sha256"])
        self.assertEqual(catalog["coverage"]["status"], "PARTIAL")

    def test_empty_directory_has_real_root_and_limits_are_reported(self):
        empty = index_directory(str(self.root))
        self.assertEqual(len(empty["nodes"]), 1)
        self.assertEqual(empty["coverage"]["files_indexed"], 0)
        self.assertEqual(scope_view(empty, empty["nodes"][0]["id"])["metadata"]["navigation"]["status"], "EMPTY_LEAF")
        self.put("a.md", "# A")
        self.put("b.md", "# B")
        limited = index_directory(str(self.root), max_files=1)
        self.assertEqual(limited["coverage"]["status"], "PARTIAL")
        self.assertEqual(limited["coverage"]["files_indexed"], 1)
        self.assertEqual(validate_catalog(limited), [])

    def test_breadth_first_budget_keeps_root_documents_and_sibling_module(self):
        self.put("README.md", "# Źródło\n")
        self.put("z_module/model.py", "def inspect():\n    return 1\n")
        for index in range(1000):
            self.put(f"a_badania/runs/run-0001/trace-{index:04}.json", "{}")
        catalog = index_directory(str(self.root), max_files=4)
        paths = {node["path"] for node in catalog["nodes"]}
        self.assertIn("README.md", paths)
        self.assertIn("z_module", paths)
        self.assertIn("z_module/model.py", paths)
        self.assertEqual(catalog["coverage"]["files_indexed"], 4)
        self.assertEqual(catalog["coverage"]["traversal"], "BREADTH_FIRST")
        self.assertEqual(catalog["coverage"]["status"], "PARTIAL")
        self.assertTrue(any("FILE_OR_NODE_LIMIT" in message for message in catalog["coverage"]["diagnostics"]))
        # Evidence is not excluded: a bounded prefix of runs remains represented.
        self.assertTrue(any(path.startswith("a_badania/runs/run-0001/trace-") for path in paths))

    def test_local_source_catalog_roundtrips_through_indexed_db_and_pinned_navigation(self):
        self.put("badania/hipotezy.md", "# Pytanie\n## Warunek\n")
        catalog = index_directory(str(self.root))
        storage = CatalogStore(Path(self.temp.name) / "workspace", seed=False)
        summary = storage.save(catalog)
        roots = storage.query(catalog["catalog_id"], parent_id="")
        root = roots["items"][0]
        directories = storage.query(catalog["catalog_id"], parent_id=root["id"])
        self.assertEqual(directories["items"][0]["name"], "badania")
        file = storage.query(catalog["catalog_id"], kind="file")["items"][0]
        document_view = scope_view(storage.get(catalog["catalog_id"], summary["revision"]), file["id"], mode="git")
        self.assertEqual(document_view["metadata"]["navigation"]["loaded_children"], 1)
        self.assertEqual(document_view["metadata"]["navigation"]["source_location"]["identity"], "LOCAL_FILESYSTEM_SNAPSHOT")


if __name__ == "__main__":
    unittest.main()
