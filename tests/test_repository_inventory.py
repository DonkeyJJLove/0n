"""Regression cases for Git object inventory and the handbook source selection."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools/repository_inventory.py"
spec = importlib.util.spec_from_file_location("handbook_source_index", ROOT / "docs/podrecznik/generuj_indeks.py")
source_index = importlib.util.module_from_spec(spec)
spec.loader.exec_module(source_index)


@unittest.skipUnless(shutil.which("git"), "Git is required")
class RepositoryInventoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.git("init", "--quiet")
        self.git("config", "user.name", "Inventory test")
        self.git("config", "user.email", "test@localhost")
        self.git("config", "core.autocrlf", "false")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args])

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def commit(self):
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", "fixture")
        return self.git("rev-parse", "HEAD").decode().strip()

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), "--root", str(self.root), *map(str, args)],
                              capture_output=True, timeout=30)

    def test_hashes_come_from_named_revision_with_untracked_and_unstaged_files_present(self):
        name = "src/lion_studio/żółty plik.py"
        raw = b"def hello():\r\n    pass\r\n"
        self.write(name, raw)
        self.write("README.md", b"one")
        first = self.commit()
        self.write("README.md", b"two")
        self.commit()
        self.write(name, b"local modification")
        self.write("tools/private.json", b"not published")

        result = self.cli("--ref", first)
        self.assertEqual(result.returncode, 0, result.stderr)
        value = json.loads(result.stdout)
        self.assertEqual(value["commit"], first)
        self.assertEqual(value["tree"], self.git("rev-parse", first + "^{tree}").decode().strip())
        self.assertEqual(value["count"], 2)
        self.assertEqual(value["blob_bytes"], len(raw) + 3)
        rows = {r["path"]: r for r in value["files"]}
        self.assertEqual(set(rows), {name, "README.md"})
        self.assertEqual(rows[name]["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(rows[name]["git_oid"], self.git("rev-parse", first + ":" + name).decode().strip())
        report = self.write("result.json", result.stdout)
        self.assertEqual(self.cli("--ref", first, "--verify", report).returncode, 0)
        self.assertEqual(self.cli("--verify", report).returncode, 1)
        value["files"][0]["bytes"] += 1
        report.write_text(json.dumps(value), encoding="utf-8")
        self.assertEqual(self.cli("--ref", first, "--verify", report).returncode, 1)

    def test_archived_releases_pass_check_and_old_roots_can_still_be_reported(self):
        manifest = "RECOVERY_RELEASE_R16_9_1.json"
        self.write(manifest, b"{}")
        self.write("APPLY_R10.ps1", b"installer")
        self.write("orphan.tmp", b"unknown")
        self.write("workspace/local.log", b"local output")
        old = self.commit()
        status = self.cli("--check")
        self.assertEqual(status.returncode, 1)
        summary = json.loads(status.stdout)
        self.assertCountEqual(summary["loose_release_files"], [manifest, "APPLY_R10.ps1"])
        self.assertEqual(summary["unclassified"], ["orphan.tmp"])
        self.assertEqual(summary["local_state"], ["workspace/local.log"])
        self.git("rm", "-q", "--", manifest, "APPLY_R10.ps1", "orphan.tmp", "workspace/local.log")
        self.write("archive/releases/manifests/" + manifest, b"{}")
        self.write("archive/releases/installers/APPLY_R10.ps1", b"installer")
        self.commit()
        self.assertEqual(self.cli("--check").returncode, 0)
        self.assertEqual(self.cli("--ref", old, "--summary").returncode, 0)

    def test_symbolic_link_and_submodule_are_reported_without_accessing_their_targets(self):
        self.write("README.md", b"fixture")
        previous = self.commit()
        link = b"../../private/operator.txt"
        oid = subprocess.check_output(["git", "-C", str(self.root), "hash-object", "-w", "--stdin"],
                                      input=link).decode().strip()
        self.git("update-index", "--add", "--cacheinfo", "120000", oid, "docs/link")
        self.git("update-index", "--add", "--cacheinfo", "160000", previous, "tools/external")
        self.git("commit", "--quiet", "-m", "links")
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = {r["path"]: r for r in json.loads(result.stdout)["files"]}
        self.assertEqual(rows["docs/link"]["mode"], "120000")
        self.assertEqual(rows["docs/link"]["sha256"], hashlib.sha256(link).hexdigest())
        self.assertEqual(rows["tools/external"], {"path": "tools/external", "role": "tool", "mode": "160000",
                                                 "type": "commit", "git_oid": previous})

    def test_source_index_selects_git_paths_and_reads_their_current_bytes(self):
        self.write("src/lion_studio/example.py", b"def old(): pass\n")
        self.commit()
        self.write("src/lion_studio/example.py", b"def changed(): pass\n")
        self.write("src/lion_studio/data/secrets.json", b"local data")
        self.write("tools/new_tool.py", b"def added(): pass\n")
        self.git("add", "tools/new_tool.py")
        rows = {r["path"]: r for r in source_index.inventory(self.root)["files"]}
        self.assertEqual(set(rows), {"src/lion_studio/example.py", "tools/new_tool.py"})
        self.assertEqual(rows["src/lion_studio/example.py"]["module_functions"], ["changed"])
        self.assertEqual(rows["tools/new_tool.py"]["module_functions"], ["added"])


if __name__ == "__main__":
    unittest.main()
