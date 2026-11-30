"""Portable release selection must retain reviewed bytes and exclude local data."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("studio_packaging_r8_2", ROOT / "tools/package_studio.py")
packaging = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packaging)


class PackagingR82Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "source"
        self.root.mkdir()
        self.write("pyproject.toml", '[project]\nversion="0.8.2"\n')
        self.write("src/lion_studio/example.py", "VALUE = 2\n")
        self.write("README.md", "R8.2\n")
        self.old = {"pyproject.toml": b'[project]\nversion="0.8.1"\n',
                    "src/lion_studio/example.py": b"VALUE = 1\n", "README.md": b"R8.1\n"}
        previous = {"schema": "lion.polyhedral.studio.release/v2", "version": "0.8.1",
                    "files": {name: packaging.sha(raw) for name, raw in self.old.items()}}
        self.old["MANIFEST.json"] = json.dumps(previous).encode()
        self.old["UPGRADE_MANIFEST.json"] = json.dumps({
            "to": "R8.1", "from": ["R1", "R8"],
            "r1_base": {"README.md": "a" * 64},
            "reviewed_previous_hashes": {"README.md": ["b" * 64]},
            "reviewed_baselines": {"old.zip": "c" * 64},
            "preserve": ["workspace", ".git", "unlisted user files"]}).encode()
        self.baseline = Path(self.temp.name) / "R8_1.zip"
        self.write_zip(self.baseline, self.old)
        self.output = Path(self.temp.name) / "R8_2.zip"

    def tearDown(self):
        self.temp.cleanup()

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def write_zip(self, path, files):
        with zipfile.ZipFile(path, "w") as archive:
            for name, raw in files.items():
                archive.writestr(packaging.PREFIX + name, raw)

    def test_release_excludes_local_data_and_retains_reviewed_ancestry(self):
        for name in ("workspace/runtime-services.json", "workspace/private.sqlite3", ".git/config",
                     "docs/legacy-lion/private.md", "configs/project-location.json", "uv.lock",
                     "src/.env", "configs/secrets.json", "src/.lion-source-quarantine-private", "user-notes.md"):
            self.write(name, "private sentinel")
        self.write("tests/new_test.py", "# fixture\n")
        self.write("docker/communication-worker/Dockerfile", "FROM python:3.12-slim\n")
        self.write("configs/runtime-services.moon-r8_2.json", '{"schema":"reviewed-template"}\n')
        result = packaging.build_release(self.root, self.baseline, [], self.output,
                                         hashlib.sha256(self.baseline.read_bytes()).hexdigest())
        self.assertEqual(result["version"], "0.8.2")
        self.assertEqual(result["to"], "R8.2")
        with zipfile.ZipFile(self.output) as archive:
            files = {name[len(packaging.PREFIX):]: archive.read(name) for name in archive.namelist()}
        self.assertEqual(set(files), {"pyproject.toml", "README.md", "src/lion_studio/example.py", "tests/new_test.py",
                                      "docker/communication-worker/Dockerfile",
                                      "configs/runtime-services.moon-r8_2.json", "MANIFEST.json", "UPGRADE_MANIFEST.json"})
        manifest = json.loads(files["MANIFEST.json"])
        upgrade = json.loads(files["UPGRADE_MANIFEST.json"])
        for relative, fingerprint in upgrade["files"].items():
            self.assertEqual(packaging.sha(files[relative]), fingerprint)
        self.assertEqual(upgrade["from"], ["R1", "R8", "R8.1"])
        self.assertIn(packaging.sha(self.old["README.md"]), upgrade["reviewed_previous_hashes"]["README.md"])
        self.assertIn("b" * 64, upgrade["reviewed_previous_hashes"]["README.md"])
        self.assertEqual(upgrade["r1_base"]["README.md"], "a" * 64)
        self.assertEqual(upgrade["reviewed_baselines"]["old.zip"], "c" * 64)
        self.assertEqual(manifest["version"], "0.8.2")

    def test_wrong_reviewed_archive_pin_refuses_before_manifests(self):
        with self.assertRaisesRegex(ValueError, "archive hash mismatch"):
            packaging.build_release(self.root, self.baseline, [], self.output, "0" * 64)
        self.assertFalse((self.root / "MANIFEST.json").exists())
        self.assertFalse(self.output.exists())

    def test_manifest_only_freezes_hashes_without_zip(self):
        result = packaging.build_release(self.root, self.baseline, [], manifest_only=True)
        self.assertEqual(result["status"], "MANIFESTS_FROZEN")
        self.assertEqual(result["to"], "R8.2")
        self.assertTrue((self.root / "UPGRADE_MANIFEST.json").is_file())
        self.assertFalse(self.output.exists())

    def test_missing_retained_source_and_private_output_refuse(self):
        (self.root / "src/lion_studio/example.py").unlink()
        with self.assertRaisesRegex(ValueError, "Missing retained"):
            packaging.build_release(self.root, self.baseline, [], self.output)
        self.assertFalse((self.root / "MANIFEST.json").exists())
        with self.assertRaisesRegex(ValueError, "outside repository"):
            packaging.build_release(self.root, self.baseline, [], self.root / "release.zip")

    def test_tampered_baseline_manifest_is_not_accepted(self):
        changed = dict(self.old)
        changed["README.md"] = b"Changed without manifest update"
        self.write_zip(self.baseline, changed)
        with self.assertRaisesRegex(ValueError, "payload mismatch"):
            packaging.build_release(self.root, self.baseline, [], self.output)

    def test_legacy_baseline_without_upgrade_keeps_exact_and_line_ending_hashes(self):
        older = {name: raw for name, raw in self.old.items() if name != "UPGRADE_MANIFEST.json"}
        self.write_zip(self.baseline, older)
        packaging.build_release(self.root, self.baseline, [], manifest_only=True)
        upgrade = json.loads((self.root / "UPGRADE_MANIFEST.json").read_text())
        self.assertEqual(upgrade["r1_base"]["README.md"], packaging.sha(b"R8.1\n"))
        self.assertIn(packaging.sha(b"R8.1\r\n"), upgrade["r1_base_line_ending_variants"]["README.md"])


if __name__ == "__main__":
    unittest.main()
