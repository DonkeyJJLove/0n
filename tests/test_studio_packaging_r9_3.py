"""R9.3 preserves published R9.2 ancestry and qualifies exact profile migrations."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


packaging = load("studio_packaging_r9_3", ROOT / "tools/package_studio.py")
installer = load("studio_installer_r9_3", ROOT / "install_upgrade.py")


class PackagingR93Tests(unittest.TestCase):
    def test_published_r9_2_archive_identity_cannot_be_replaced(self):
        expected = "618aad9fd0008bb0e2bd89c6473c9d5f03733d6995a37ab13b7c115859d5f4a9"
        self.assertEqual(packaging.REVIEWED_RELEASE_ARCHIVES["LION_POLYHEDRAL_STUDIO_R9_2.zip"], expected)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "LION_POLYHEDRAL_STUDIO_R9_2.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr(packaging.PREFIX + "README.md", "unreviewed replacement")
            with self.assertRaisesRegex(ValueError, "archive hash mismatch"):
                packaging.read_reviewed(path)
            with self.assertRaisesRegex(ValueError, "published release identity"):
                packaging.read_reviewed(path, packaging.sha(path.read_bytes()))

    def test_r9_3_label_uses_existing_versioned_packager(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "pyproject.toml").write_text('[project]\nversion="0.9.3"\n', encoding="utf-8")
            self.assertEqual(packaging.release_version(root), ("0.9.3", "R9.3"))

    def test_apply_qualifies_new_runtime_profile_and_exact_gateway_stop(self):
        script = (ROOT / "archive/releases/installers/APPLY_R9_3.ps1").read_text(encoding="ascii")
        self.assertIn("#requires -Version 5.1", script)
        self.assertIn("WindowsIdentity]::GetCurrent()", script)
        self.assertIn("LION_STUDIO_OWNER_SID", script)
        self.assertIn("runtime-services.moon-r9_3.json", script)
        self.assertNotIn("runtime-services.moon-r9_4.json", script)
        self.assertIn("--upgrade-known", script)
        self.assertIn("$ActiveStudio.Count -gt 0", script)
        self.assertIn("'ALREADY_PREPARED'", script)
        self.assertIn("'ALREADY_CONFIGURED'", script)
        self.assertIn("tools\\configure_browser_bridge.py", script)
        self.assertLess(script.index("04-bridge-configuration-preflight.json"), script.index("06-apply.log"))
        self.assertLess(script.index("08-browser-copy.json"), script.index("09-bridge-configuration.json"))
        self.assertIn("Uslugi nie byly uruchamiane przez Apply", script)
        stop_call = script.index("        Stop-OwnedStudioGateway -ProfilePath")
        self.assertLess(script.index("04-bridge-configuration-preflight.json"), stop_call)
        self.assertLess(stop_call, script.index("06-apply.log"))
        self.assertIn("GetOwnerSid", script)
        self.assertIn("CreationDate", script)
        self.assertIn("QueryFullProcessImageName", script)
        self.assertIn("GetProcessTimes(handle", script)
        self.assertIn("TerminateProcess(handle", script)
        self.assertNotIn("Stop-Process", script)
        self.assertNotIn("taskkill", script)
        self.assertIn("ALREADY_CURRENT_RUNNING", script)
        self.assertIn("Assert-GatewayRedirectorBinding", script)
        self.assertIn("DECLARED_BASE_CHILD", script)
        self.assertIn("$Fresh.ParentProcessId", script)
        self.assertIn("$Item.NativeImage", script)
        self.assertIn("ab3ed4824860a8a87ca8745475b3947ca0c7b2864ec41712c586f84c92d4daca", script)
        self.assertIn("8b4c0adb8d4f51d5dc8709f34543f78014ee142ae3c25ae480f34046aa5f986b", script)
        self.assertNotRegex(script, r"(?i)\$home\s*=")
        self.assertIn("'UPDATE_PREPARED_FROM_R9'", script)
        self.assertIn("'UPDATED_PREPARED_FROM_R9'", script)
        self.assertIn("$StudioWorkspace, '--upgrade-known') -LogName '04-bridge-configuration-preflight.json'", script)
        self.assertIn("$StudioWorkspace, '--upgrade-known', '--apply') -LogName '09-bridge-configuration.json'", script)


    def test_native_gateway_guard_is_unchanged_from_reviewed_r9_2_source(self):
        old = (ROOT / "archive/releases/installers/APPLY_R9_2.ps1").read_text(encoding="ascii")
        new = (ROOT / "archive/releases/installers/APPLY_R9_3.ps1").read_text(encoding="ascii")
        marker = "function Initialize-GatewayProcessGuard {"
        old_start, new_start = old.index(marker), new.index(marker)
        old_block = old[old_start:old.index("\ntry {", old_start)]
        new_block = new[new_start:new.index("\ntry {", new_start)]
        self.assertEqual(new_block, old_block)

    def test_r9_2_to_r9_3_keeps_older_ancestors_and_exact_rollback(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            root, target = folder / "package", folder / "target"
            root.mkdir()
            target.mkdir()
            old = {"pyproject.toml": b'[project]\nversion="0.9.2"\n',
                   "README.md": b"R9.2\n", "src/example.py": b"OLD = True\n"}
            old["MANIFEST.json"] = json.dumps({"files": {name: packaging.sha(raw) for name, raw in old.items()}}).encode()
            old["UPGRADE_MANIFEST.json"] = json.dumps({
                "to": "R9.2", "from": ["R1", "R8.2", "R9", "R9.1"],
                "r1_base": {"README.md": "a" * 64},
                "reviewed_previous_hashes": {"README.md": ["b" * 64]},
                "reviewed_baselines": {"previous.zip": "c" * 64}}).encode()
            baseline = folder / "fixture-r9.zip"
            with zipfile.ZipFile(baseline, "w") as archive:
                for name, raw in old.items():
                    archive.writestr(packaging.PREFIX + name, raw)
            for name, raw in old.items():
                for base in (root, target):
                    path = base / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(raw)
            (root / "pyproject.toml").write_text('[project]\nversion="0.9.3"\n', encoding="utf-8")
            (root / "README.md").write_bytes(b"R9.3\n")
            (root / "src/example.py").write_bytes(b"OLD = False\n")
            (root / "APPLY_R9_3.ps1").write_bytes(b"# fixture\n")
            for relative in ("workspace/studio.sqlite3", ".git/HEAD", ".idea/workspace.xml", "local-notes.txt"):
                path = target / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(("private:" + relative).encode())
            before = {p.relative_to(target).as_posix(): p.read_bytes() for p in target.rglob("*") if p.is_file()}
            packaging.build_release(root, baseline, [], manifest_only=True)
            upgrade = json.loads((root / "UPGRADE_MANIFEST.json").read_text())
            self.assertEqual(upgrade["to"], "R9.3")
            self.assertEqual(upgrade["from"], ["R1", "R8.2", "R9", "R9.1", "R9.2"])
            self.assertIn("b" * 64, upgrade["reviewed_previous_hashes"]["README.md"])
            self.assertEqual(upgrade["r1_base"]["README.md"], "a" * 64)
            self.assertEqual(upgrade["reviewed_baselines"]["previous.zip"], "c" * 64)
            original_root = installer.ROOT
            try:
                installer.ROOT = root
                with contextlib.redirect_stdout(io.StringIO()):
                    plan = installer.install(target)
                    self.assertGreater(plan["files_to_write"], 0)
                    self.assertEqual({p.relative_to(target).as_posix(): p.read_bytes() for p in target.rglob("*") if p.is_file()}, before)
                    applied = installer.install(target, apply=True)
                    journal = json.loads((Path(applied["backup"]) / "restore.json").read_text())
                    for item in journal["files"]:
                        if item["before"] is not None:
                            self.assertEqual((Path(applied["backup"]) / "files" / item["path"]).read_bytes(), before[item["path"]])
                    self.assertEqual(installer.install(target, apply=True)["files_to_write"], 0)
                    installer.rollback(applied["backup"], apply=True)
                    self.assertEqual(installer.rollback(applied["backup"], apply=True)["files_to_write"], 0)
                    actual = {p.relative_to(target).as_posix(): p.read_bytes() for p in target.rglob("*") if p.is_file() and ".lion-upgrade-backups" not in p.parts}
                    self.assertEqual(actual, before)
                    (target / "README.md").write_bytes(b"user edit\n")
                    with self.assertRaises(ValueError):
                        installer.install(target, apply=True)
                    self.assertEqual((target / "README.md").read_bytes(), b"user edit\n")
            finally:
                installer.ROOT = original_root


if __name__ == "__main__":
    unittest.main()
