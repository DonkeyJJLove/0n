"""Qualify the R13 delta against older and current complete installations."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import package_r13 as packaging


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class R13DeltaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.baseline, self.source, self.target, self.older = [self.folder / p for p in
            ("baseline", "source", "target", "older")]
        common = {
            "pyproject.toml": b'[project]\nversion="0.11.0"\n',
            "run_studio.py": b"# launcher\n",
            "src/lion_studio/server.py": b"VALUE = 11\r\n",
            "src/lion_studio/communication_devices.py": b"R11 = True\n",
            "src/lion_studio/web/broker.html": b"<html>unchanged historical standalone</html>\n",
            "APPLY_R11.ps1": b"# historical wrapper\n",
            "README.md": b"Before\n",
            "docs/R11_REFERENCE.md": b"Canonical reference\n",
            "reports/r11/validation.json": b'{"historical":true}\n',
            "install_upgrade.py": (ROOT / "install_upgrade.py").read_bytes(),
        }
        for name, raw in common.items():
            self.write(self.older / name, raw)
        self.publish_manifest(self.older, "0.11.0")
        shutil.copytree(self.older, self.baseline)
        self.write(self.baseline / "pyproject.toml", b'[project]\nversion="0.12.0rc1"\n')
        self.write(self.baseline / "src/lion_studio/server.py", b"VALUE = 12\n")
        self.write(self.baseline / "src/lion_studio/r12_feature.py", b"FEATURE = 12\n")
        self.write(self.baseline / "tests/test_r12.py", b"# current inherited test\n")
        self.write(self.baseline / "docs/R12_HISTORICAL.md", b"old release history\n")
        self.write(self.baseline / "reports/r12/validation.json", b'{"historical":12}\n')
        self.write(self.baseline / "R12_RECEIPT.json", b'{"previous":true}\n')
        self.write(self.baseline / "APPLY_R12_RC1.py", b"# previous entrypoint\n")
        self.publish_manifest(self.baseline, "0.12.0rc1")
        shutil.copytree(self.baseline, self.source)
        shutil.copytree(self.baseline, self.target)
        self.write(self.source / "pyproject.toml", b'[project]\nversion="0.13.0rc1"\n')
        self.write(self.source / "src/lion_studio/server.py", b"VALUE = 13\n")
        self.write(self.source / "src/lion_studio/self_model.py", b"SELF_MODEL = True\n")
        self.write(self.source / "README.md", b"R13 candidate\n")
        self.write(self.source / "docs/R13_TESTY.md", b"Current tests\n")
        self.write(self.source / "reports/r13/validation.json", b'{"offline":true}\n')
        launcher = Path("archive/releases/installers/APPLY_R13.py")
        self.write(self.source / launcher, (ROOT / launcher).read_bytes())
        self.private = {"workspace/operator.sqlite3": b"private workspace", ".venv/private": b"venv",
                        ".git/HEAD": b"operator git", "docs/operator-notes.md": b"operator notes"}
        for name, raw in self.private.items():
            self.write(self.source / name, raw)
            self.write(self.target / name, raw)
        self.output = self.folder / "R13.zip"
        self.build()
        self.package = self.folder / "package"
        with zipfile.ZipFile(self.output) as archive:
            archive.extractall(self.package)
        self.package /= packaging.PREFIX.rstrip("/")
        self.installer = load("r13_installer_test", self.package / "install_upgrade.py")
        with mock.patch.dict(sys.modules, {"install_upgrade": self.installer}):
            self.entry = load("r13_entry_test", self.package / "APPLY_R13.py")

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def write(path, raw):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    @staticmethod
    def snapshot(root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and ".lion-upgrade-backups" not in p.parts}

    def publish_manifest(self, root, version):
        self.write(root / "MANIFEST.json", packaging.encoded({
            "schema": "lion.polyhedral.studio.release/v2", "version": version,
            "files": {n: packaging.sha(raw) for n, raw in self.snapshot(root).items() if n != "MANIFEST.json"}}))

    def build(self, output=None):
        return packaging.build_delta(self.source, self.baseline, [self.older], output or self.output,
                                     baseline_archive_sha256="a" * 64)

    def call(self, target=None, apply=False):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.installer.install(target or self.target, apply=apply)

    def assert_manifest(self, target):
        manifest = json.loads((target / "MANIFEST.json").read_text())
        for name, fingerprint in manifest["files"].items():
            self.assertEqual(packaging.sha((target / name).read_bytes()), fingerprint, name)

    def test_plan_is_readonly_minimal_transparent_and_reproducible(self):
        before = self.snapshot(self.target)
        self.assertEqual(self.call()["mode"], "PLAN")
        self.assertEqual(before, self.snapshot(self.target))
        self.assertFalse((self.target / ".lion-upgrade-backups").exists())
        shipped = self.snapshot(self.package)
        for name in ("APPLY_R11.ps1", "APPLY_R12_RC1.py", "src/lion_studio/web/broker.html",
                     "docs/R12_HISTORICAL.md", "reports/r12/validation.json", "R12_RECEIPT.json"):
            self.assertNotIn(name, shipped)
        self.assertFalse(any(n.startswith(("workspace/", ".git/", ".venv/")) for n in shipped))
        self.assertFalse(any(n.endswith((".ps1", ".exe", ".dll")) for n in shipped))
        self.assertEqual(set(json.loads(shipped["MANIFEST.json"])["payload_files"]),
                         set(shipped) - {"UPGRADE_MANIFEST.json"})
        duplicate = self.folder / "duplicate.zip"
        self.build(duplicate)
        self.assertEqual(self.output.read_bytes(), duplicate.read_bytes())

    def test_apply_current_and_older_variants_exact_manifest_idempotence_rollback(self):
        for target in (self.target, self.older):
            with self.subTest(target=target.name):
                before = self.snapshot(target)
                result = self.call(target, apply=True)
                self.assert_manifest(target)
                self.assertEqual(self.call(target, apply=True)["files_to_write"], 0)
                journal = json.loads((Path(result["backup"]) / "restore.json").read_text())
                self.assertTrue(journal["completed"])
                for item in journal["files"]:
                    if item["before"] is not None:
                        self.assertEqual((Path(result["backup"]) / "files" / item["path"]).read_bytes(), before[item["path"]])
                with contextlib.redirect_stdout(io.StringIO()):
                    self.installer.rollback(Path(result["backup"]), apply=True)
                    self.assertEqual(self.installer.rollback(Path(result["backup"]), apply=True)["files_to_write"], 0)
                self.assertEqual(self.snapshot(target), before)
        for name, raw in self.private.items():
            self.assertEqual((self.target / name).read_bytes(), raw)

    def test_unknown_source_edit_refuses_without_writes(self):
        self.write(self.target / "src/lion_studio/server.py", b"operator edit\n")
        before = self.snapshot(self.target)
        with self.assertRaisesRegex(ValueError, "Niezgodności"):
            self.call(apply=True)
        self.assertEqual(self.snapshot(self.target), before)

    def test_unknown_optional_source_collision_refuses_without_writes(self):
        self.write(self.older / "src/lion_studio/r12_feature.py", b"operator-owned different file\n")
        before = self.snapshot(self.older)
        with self.assertRaisesRegex(ValueError, "Lokalnie zmienione"):
            self.call(self.older, apply=True)
        self.assertEqual(self.snapshot(self.older), before)

    def test_omitted_managed_drift_refuses_but_historical_extras_preserved(self):
        self.write(self.target / "docs/R12_HISTORICAL.md", b"operator historical note\n")
        self.call(apply=True)
        self.assertEqual((self.target / "docs/R12_HISTORICAL.md").read_bytes(), b"operator historical note\n")
        self.write(self.target / "docs/R11_REFERENCE.md", b"operator canonical change\n")
        before = self.snapshot(self.target)
        with self.assertRaisesRegex(ValueError, "Niezgodności"):
            self.call(apply=True)
        self.assertEqual(self.snapshot(self.target), before)

    def test_no_fresh_install_or_incomplete_r10(self):
        empty = self.folder / "empty"
        with self.assertRaisesRegex(ValueError, "istniejąca"):
            self.call(empty, apply=True)
        self.assertFalse(empty.exists())
        (self.target / "src/lion_studio/communication_devices.py").unlink()
        before = self.snapshot(self.target)
        with self.assertRaisesRegex(ValueError, "Niezgodności"):
            self.call(apply=True)
        self.assertEqual(self.snapshot(self.target), before)

    def test_tampered_payload_and_requirements_refused(self):
        before = self.snapshot(self.target)
        self.write(self.package / "src/lion_studio/self_model.py", b"tampered\n")
        with self.assertRaisesRegex(ValueError, "integralność pakietu"):
            self.call(apply=True)
        self.assertEqual(self.snapshot(self.target), before)
        self.write(self.package / "REQUIRES_R13.json", b"{}")
        with self.assertRaisesRegex(ValueError, "integralność wymagań"):
            self.call(apply=True)

    def test_shipped_crlf_normalizes_but_omitted_crlf_is_conflict(self):
        self.write(self.target / "src/lion_studio/server.py", b"VALUE = 12\r\n")
        self.call(apply=True)
        self.assertEqual((self.target / "src/lion_studio/server.py").read_bytes(), b"VALUE = 13\n")
        self.write(self.target / "docs/R11_REFERENCE.md", b"Canonical reference\r\n")
        with self.assertRaisesRegex(ValueError, "Niezgodności"):
            self.call(apply=True)

    def test_wrapper_guards_apply_and_rollback_and_leaves_plan_readonly(self):
        with mock.patch.object(self.entry, "check_runtime_stopped") as guard, contextlib.redirect_stdout(io.StringIO()):
            self.assertIsInstance(self.entry.main(["-Target", str(self.target)]), dict)
            guard.assert_not_called()
            result = self.entry.main(["-Target", str(self.target), "-Apply"])
            guard.assert_called_once_with(self.target)
            guard.reset_mock()
            self.entry.main(["-Target", str(self.target), "-RollbackBackup", result["backup"]])
            guard.assert_not_called()
            self.entry.main(["-Target", str(self.target), "-RollbackBackup", result["backup"], "-Apply"])
            guard.assert_called_once_with(self.target)

    def test_process_guard_refuses_before_install_and_rollback_writes(self):
        before = self.snapshot(self.target)
        with mock.patch.object(self.entry, "check_runtime_stopped", side_effect=ValueError("active 123 python.exe")), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.entry.main(["-Target", str(self.target), "-Apply"]), 1)
        self.assertEqual(self.snapshot(self.target), before)
        result = self.call(apply=True)
        after = self.snapshot(self.target)
        with mock.patch.object(self.entry, "check_runtime_stopped", side_effect=ValueError("active 123 python.exe")), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.entry.main(["-Target", str(self.target), "-RollbackBackup", result["backup"], "-Apply"]), 1)
        self.assertEqual(self.snapshot(self.target), after)

    def test_owner_and_active_process_checks_use_observation_only(self):
        bound_owner = mock.patch.object(self.entry, "OWNER_SID", "fixture-owner")
        bound_owner.start()
        self.addCleanup(bound_owner.stop)
        windows = SimpleNamespace(name="nt", environ={})
        responses = [
            ({"owner_sid": "S-1-5-18", "active": []}, "nie jako SYSTEM"),
            ({"owner_sid": self.entry.OWNER_SID, "active": [{"pid": 456, "name": "python.exe"}]}, "456 \\(python.exe\\)"),
        ]
        for state, message in responses:
            with mock.patch.object(self.entry, "os", windows), mock.patch.object(self.entry.subprocess, "run",
                    return_value=SimpleNamespace(returncode=0, stdout=json.dumps(state))) as run:
                with self.assertRaisesRegex(ValueError, message):
                    self.entry.check_runtime_stopped(self.target)
                command = " ".join(run.call_args.args[0])
                self.assertNotIn("Stop-Process", command)
                self.assertNotIn("EncodedCommand", command)

    @unittest.skipIf(sys.platform == "win32", "Linux /proc observation branch")
    def test_process_probe_covers_studio_broker_and_module_launchers(self):
        proc = self.folder / "fake-proc"
        pid = proc / "987654321"
        pid.mkdir(parents=True)
        self.write(pid / "comm", b"python\n")
        for launcher in ("run_studio.py", "run_broker.py", "-m lion_studio.server", "-m lion_studio.holomosaic"):
            with self.subTest(launcher=launcher):
                self.write(pid / "cmdline", (str(self.target / ".venv/bin/python") + "\0" + launcher).encode())
                with mock.patch.object(self.entry, "Path", side_effect=lambda value: proc if str(value) == "/proc" else Path(value)):
                    with self.assertRaisesRegex(ValueError, "987654321 \\(python\\)"):
                        self.entry.check_runtime_stopped(self.target)

    def test_rollback_refuses_later_operator_change_without_loss(self):
        result = self.call(apply=True)
        self.write(self.target / "src/lion_studio/self_model.py", b"later operator change\n")
        before = self.snapshot(self.target)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "zmienił się po aktualizacji"):
            self.installer.rollback(Path(result["backup"]), apply=True)
        self.assertEqual(self.snapshot(self.target), before)

    def test_unreviewed_baseline_or_nonshipped_variant_drift_refused(self):
        self.write(self.baseline / "src/lion_studio/server.py", b"unreviewed\n")
        with self.assertRaisesRegex(ValueError, "payload mismatch"):
            self.build()
        self.write(self.baseline / "src/lion_studio/server.py", b"VALUE = 12\n")
        self.write(self.older / "docs/R11_REFERENCE.md", b"reviewed but divergent reference\n")
        self.publish_manifest(self.older, "0.11.0")
        with self.assertRaisesRegex(ValueError, "Unshipped managed path differs"):
            self.build()

    def test_new_binary_and_non_utf8_payload_require_separate_review(self):
        for name, raw, message in (("tools/accidental.exe", b"plain executable placeholder", "Binary payload"),
                                   ("src/lion_studio/data/new.gz", b"\x1f\x8b\0", "Binary payload"),
                                   ("docs/R13_BAD.md", b"\xff", "Non-UTF8 payload")):
            with self.subTest(name=name):
                self.write(self.source / name, raw)
                with self.assertRaisesRegex(ValueError, message):
                    self.build()
                (self.source / name).unlink()


if __name__ == "__main__":
    unittest.main()
