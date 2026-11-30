"""Focused behavioral checks for the read-only inventory tool (stdlib only)."""
from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("index_sources", Path(__file__).with_name("index_sources.py"))
index_sources = importlib.util.module_from_spec(spec)
spec.loader.exec_module(index_sources)


class SourceIndexTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.root = self.base / "repo"
        self.root.mkdir()

    def tearDown(self):
        self.temporary.cleanup()

    def put(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else value.encode("utf-8"))
        return path

    def test_ast_evidence_links_and_no_execution(self):
        self.put("src/mod.py", "import os\nfrom .peer import answer\nclass Cell:\n    def run(self): pass\nraise RuntimeError('must never execute')\n")
        self.put("LION/evidence/run.bin", b"\x00\xffproof")
        self.put("README.md", "[module](src/mod.py)\n[escape](../../secret.md)\n[web](https://example.org)\n")
        self.put("ignored.bin", b"ignored")
        report = index_sources.build_index(self.root, ["."], source_ref="commit:unverified")
        entries = {item["relative_path"]: item for item in report["entries"]}
        self.assertEqual(set(entries), {"src/mod.py", "README.md", "LION/evidence/run.bin"})
        self.assertEqual([item["qualified_name"] for item in entries["src/mod.py"]["definitions"]], ["Cell", "Cell.run"])
        self.assertTrue(all(item["resolution"] == "UNRESOLVED" for item in entries["src/mod.py"]["import_candidates"]))
        self.assertEqual(entries["LION/evidence/run.bin"]["sha256"], hashlib.sha256(b"\x00\xffproof").hexdigest())
        self.assertEqual(entries["LION/evidence/run.bin"]["scope"], "EVIDENCE_BYTES")
        self.assertEqual(report["source_ref_verification"], "USER_SUPPLIED_UNVERIFIED")
        links = entries["README.md"]["markdown_file_link_candidates"]
        self.assertEqual(len(links), 2)
        self.assertEqual(links[1]["reason"], "OUTSIDE_ROOT")
        self.assertEqual(report["runtime_claim"], "NONE")

    def test_digest_relocatable_and_detects_byte_change(self):
        self.put("a.py", "x = 1\n")
        a = index_sources.build_index(self.root, ["."], source_ref="first")
        other = self.base / "other"
        other.mkdir()
        # Relocation preserves exact bytes; write_text would add CRLF on Windows.
        (other / "a.py").write_bytes((self.root / "a.py").read_bytes())
        b = index_sources.build_index(other, ["."], source_ref="second")
        self.assertEqual(a["inventory_digest"], b["inventory_digest"])
        (other / "a.py").write_bytes(b"x = 2\n")
        c = index_sources.build_index(other, ["."])
        self.assertNotEqual(a["inventory_digest"], c["inventory_digest"])

    def test_missing_oversized_and_syntax_gaps(self):
        self.put("large.json", "a" * 100)
        self.put("bad.py", "def broken(:\n")
        report = index_sources.build_index(self.root, ["missing", "large.json", "bad.py"], max_bytes=50)
        self.assertEqual({item["code"] for item in report["gaps"]}, {"MISSING", "OVERSIZED", "AST_PARSE_FAILED"})
        self.assertFalse(report["coverage"]["selected_scope_without_read_gaps"])
        self.assertEqual(len(report["entries"]), 1)  # Bad syntax still has actual bytes and hash.

    def test_unreadable_reported_without_claiming_complete_scope(self):
        self.put("unreadable.py", "x = 1")
        with patch.object(index_sources.os, "open", side_effect=PermissionError(13, "denied")):
            report = index_sources.build_index(self.root, ["."])
        self.assertEqual(report["gaps"][0]["code"], "UNREADABLE")
        self.assertEqual(report["entries"], [])

    def test_symlink_file_and_parent_are_not_followed(self):
        target = self.base / "outside"
        target.mkdir()
        (target / "secret.py").write_text("secret = True\n")
        try:
            (self.root / "shortcut").symlink_to(target, target_is_directory=True)
            (self.root / "linked.py").symlink_to(target / "secret.py")
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable on this platform")
        report = index_sources.build_index(self.root, ["shortcut/secret.py", "linked.py"])
        self.assertEqual(report["entries"], [])
        self.assertEqual({item["code"] for item in report["gaps"]}, {"SYMLINK_SKIPPED"})

    def test_escape_and_existing_input_output_rejected(self):
        self.put("a.py", "x = 1\n")
        for include in ("../outside", "/absolute", "C:/outside", "a/../../outside", "a\\..\\outside"):
            with self.subTest(include=include), self.assertRaises(ValueError):
                index_sources.build_index(self.root, [include])
        with self.assertRaises(SystemExit):
            index_sources.main(["--root", str(self.root), "--include", ".", "--output", str(self.root / "a.py")])
        self.assertEqual((self.root / "a.py").read_text(), "x = 1\n")


if __name__ == "__main__":
    unittest.main()
