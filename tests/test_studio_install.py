import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location("lion_upgrade_installer", Path(__file__).resolve().parents[1] / "install_upgrade.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.package = Path(self.temp.name) / "package"
        self.target = Path(self.temp.name) / "existing"
        self.package.mkdir(); self.target.mkdir()
        self.original_root = installer.ROOT
        installer.ROOT = self.package
        (self.package / "main.py").write_text("new", encoding="utf-8")
        (self.package / "added.py").write_text("added", encoding="utf-8")
        (self.target / "main.py").write_text("old", encoding="utf-8")
        (self.target / "workspace").mkdir()
        (self.target / "workspace/project.json").write_text("user data", encoding="utf-8")
        self.manifest = {"files": {"main.py": installer.sha(self.package / "main.py"), "added.py": installer.sha(self.package / "added.py")},
                         "r1_base": {"main.py": installer.sha(self.target / "main.py")}}
        self.write_manifest()

    def write_manifest(self):
        (self.package / "UPGRADE_MANIFEST.json").write_text(json.dumps(self.manifest), encoding="utf-8")

    def tearDown(self):
        installer.ROOT = self.original_root
        self.temp.cleanup()

    def call(self, *args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return installer.install(*args, **kwargs)

    def test_plan_is_readonly_and_apply_has_verified_rollback(self):
        self.call(self.target)
        self.assertEqual((self.target / "main.py").read_text(), "old")
        result = self.call(self.target, apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "new")
        self.assertEqual((self.target / "workspace/project.json").read_text(), "user data")
        with contextlib.redirect_stdout(io.StringIO()):
            installer.rollback(result["backup"], apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "old")
        self.assertFalse((self.target / "added.py").exists())

    def test_local_edits_abort_before_any_write(self):
        (self.target / "main.py").write_text("user edit")
        with self.assertRaises(ValueError):
            self.call(self.target, apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "user edit")
        self.assertFalse((self.target / "added.py").exists())

    def test_reviewed_previous_release_and_rollback(self):
        (self.target / "main.py").write_bytes(b"reviewed R2")
        self.manifest["reviewed_previous_hashes"] = {"main.py": [installer.sha(self.target / "main.py")]}
        self.write_manifest()
        result = self.call(self.target, apply=True)
        with contextlib.redirect_stdout(io.StringIO()):
            installer.rollback(result["backup"], apply=True)
        self.assertEqual((self.target / "main.py").read_bytes(), b"reviewed R2")
        (self.target / "main.py").write_bytes(b"local changes to R2")
        with self.assertRaises(ValueError):
            self.call(self.target, apply=True)

    def test_corrupted_package_aborts(self):
        (self.package / "added.py").write_text("corrupt")
        with self.assertRaises(ValueError):
            self.call(self.target, apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "old")

    def test_reviewed_crlf_variant_restores_original_bytes(self):
        original = b"old\r\nline\r\n"
        (self.target / "main.py").write_bytes(original)
        self.manifest["r1_base"]["main.py"] = hashlib.sha256(b"old\nline\n").hexdigest()
        self.manifest["r1_base_line_ending_variants"] = {"main.py": [hashlib.sha256(original).hexdigest()]}
        self.write_manifest()
        result = self.call(self.target, apply=True)
        with contextlib.redirect_stdout(io.StringIO()):
            installer.rollback(result["backup"], apply=True)
        self.assertEqual((self.target / "main.py").read_bytes(), original)
        (self.target / "main.py").write_bytes(b"changed\r\nline\r\n")
        with self.assertRaises(ValueError):
            self.call(self.target, apply=True)

    def test_protected_and_traversal_paths_rejected(self):
        for path in ("../out.py", "workspace/project.json", "C:/outside.py", "a\\..\\out", "uv.lock"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                installer.safe_path(self.target, path)

    def test_rollback_refuses_new_user_edits(self):
        result = self.call(self.target, apply=True)
        (self.target / "main.py").write_text("post-upgrade user edit")
        with self.assertRaises(ValueError):
            installer.rollback(result["backup"], apply=True)
        self.assertEqual((self.target / "added.py").read_text(), "added")

    def test_symlink_destination_rejected(self):
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        try:
            (self.target / "linked").symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        with self.assertRaises(ValueError):
            installer.safe_path(self.target, "linked/anything.py")


    def test_plan_lists_exact_changes_without_creating_backup(self):
        result = self.call(self.target)
        self.assertEqual(result["changes"][0], {"path": "main.py", "before": installer.sha(self.target / "main.py"), "after": installer.sha(self.package / "main.py")})
        self.assertFalse((self.target / ".lion-upgrade-backups").exists())

    def test_repeat_apply_and_repeat_rollback_are_noops(self):
        result = self.call(self.target, apply=True)
        backups = sorted((self.target / ".lion-upgrade-backups").iterdir())
        repeat = self.call(self.target, apply=True)
        self.assertEqual(repeat["files_to_write"], 0)
        self.assertNotIn("backup", repeat)
        self.assertEqual(sorted((self.target / ".lion-upgrade-backups").iterdir()), backups)
        with contextlib.redirect_stdout(io.StringIO()):
            installer.rollback(result["backup"], apply=True)
            repeat_rollback = installer.rollback(result["backup"], apply=True)
        self.assertEqual(repeat_rollback["files_to_write"], 0)

    def test_private_files_and_unlisted_new_documentation_survive(self):
        paths = (".git/HEAD", ".idea/workspace.xml", "docs/new-research.md", "docs/legacy-lion/input.md", ".0n-migration.json", "README.pre-R4.local.md", ".lion-upgrade-backups/older/restore.json")
        before = {}
        for relative in paths:
            path = self.target / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(("private:" + relative).encode())
            before[relative] = path.read_bytes()
        result = self.call(self.target, apply=True)
        self.assertEqual({name: (self.target / name).read_bytes() for name in paths}, before)
        with contextlib.redirect_stdout(io.StringIO()):
            installer.rollback(result["backup"], apply=True)
        self.assertEqual({name: (self.target / name).read_bytes() for name in paths}, before)

    def test_protected_legacy_migration_and_windows_case_variants(self):
        for relative in (".GIT/HEAD", "Workspace/user.db", "docs/legacy-lion/source.md", "DOCS/LEGACY-LION/source.md", ".0n-migration.json", "README.pre-R4.local.md", "docs/PROMPT.pre-R6.local.md", "a//b", "a/./b", "folder./file"):
            with self.subTest(relative=relative), self.assertRaises(ValueError):
                installer.safe_path(self.target, relative)

    def test_copy_failure_restores_applied_files_and_releases_lock(self):
        real_copy = installer.atomic_copy
        def fail_new(source, target):
            if source == self.package / "added.py":
                raise OSError("injected write failure")
            return real_copy(source, target)
        with mock.patch.object(installer, "atomic_copy", side_effect=fail_new):
            with self.assertRaisesRegex(OSError, "injected write failure"):
                self.call(self.target, apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "old")
        self.assertFalse((self.target / "added.py").exists())
        self.assertFalse((self.target / ".lion-upgrade-backups/.install.lock").exists())
        journals = list((self.target / ".lion-upgrade-backups").glob("*/restore.json"))
        self.assertTrue(json.loads(journals[0].read_text())["rolled_back"])

    def test_commit_journal_failure_restores_all_applied_files(self):
        real_journal = installer.write_journal
        def fail_commit(path, journal):
            if journal["completed"]:
                raise OSError("injected journal failure")
            return real_journal(path, journal)
        with mock.patch.object(installer, "write_journal", side_effect=fail_commit):
            with self.assertRaisesRegex(OSError, "injected journal failure"):
                self.call(self.target, apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "old")
        self.assertFalse((self.target / "added.py").exists())

    def test_rollback_failure_compensates_and_can_retry(self):
        (self.target / "added.py").write_text("previous added")
        self.manifest["r1_base"]["added.py"] = installer.sha(self.target / "added.py")
        self.write_manifest()
        result = self.call(self.target, apply=True)
        real_copy = installer.atomic_copy
        def fail_restore(source, target):
            if source == Path(result["backup"]) / "files/added.py":
                raise OSError("injected rollback failure")
            return real_copy(source, target)
        with mock.patch.object(installer, "atomic_copy", side_effect=fail_restore):
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(OSError, "injected rollback failure"):
                installer.rollback(result["backup"], apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "new")
        self.assertEqual((self.target / "added.py").read_text(), "added")
        with contextlib.redirect_stdout(io.StringIO()):
            installer.rollback(result["backup"], apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "old")
        self.assertEqual((self.target / "added.py").read_text(), "previous added")

    def test_existing_install_lock_prevents_writes(self):
        lock = self.target / ".lion-upgrade-backups/.install.lock"
        lock.parent.mkdir()
        lock.write_bytes(b"other installer")
        with self.assertRaisesRegex(ValueError, "blokada"):
            self.call(self.target, apply=True)
        self.assertEqual(lock.read_bytes(), b"other installer")
        self.assertEqual((self.target / "main.py").read_text(), "old")

    def test_linked_backup_directory_is_rejected(self):
        outside = Path(self.temp.name) / "outside-backups"
        outside.mkdir()
        try:
            (self.target / ".lion-upgrade-backups").symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        with self.assertRaises(ValueError):
            self.call(self.target, apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "old")
        self.assertEqual(list(outside.iterdir()), [])

    def test_changed_package_during_copy_is_detected_and_restored(self):
        real_copy = installer.atomic_copy
        def tamper_source(source, target):
            if source == self.package / "added.py":
                source.write_text("changed after plan")
            return real_copy(source, target)
        with mock.patch.object(installer, "atomic_copy", side_effect=tamper_source):
            with self.assertRaisesRegex(ValueError, "weryfikacji zapisu"):
                self.call(self.target, apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "old")
        self.assertFalse((self.target / "added.py").exists())


    def test_interrupted_apply_can_restore_mixed_before_after_state(self):
        real_copy = installer.atomic_copy
        def interrupt_second(source, target):
            if source == self.package / "added.py":
                raise KeyboardInterrupt()
            return real_copy(source, target)
        with mock.patch.object(installer, "atomic_copy", side_effect=interrupt_second):
            with self.assertRaises(KeyboardInterrupt):
                self.call(self.target, apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "new")
        self.assertFalse((self.target / "added.py").exists())
        backup = next((self.target / ".lion-upgrade-backups").glob("*/restore.json")).parent
        with contextlib.redirect_stdout(io.StringIO()):
            result = installer.rollback(backup, apply=True)
        self.assertEqual(result["files_to_write"], 1)
        self.assertEqual((self.target / "main.py").read_text(), "old")

    def test_interrupted_rollback_can_resume(self):
        (self.target / "added.py").write_text("previous added")
        self.manifest["r1_base"]["added.py"] = installer.sha(self.target / "added.py")
        self.write_manifest()
        result = self.call(self.target, apply=True)
        real_copy = installer.atomic_copy
        def interrupt_second(source, target):
            if source == Path(result["backup"]) / "files/added.py":
                raise KeyboardInterrupt()
            return real_copy(source, target)
        with mock.patch.object(installer, "atomic_copy", side_effect=interrupt_second):
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
                installer.rollback(result["backup"], apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "old")
        self.assertEqual((self.target / "added.py").read_text(), "added")
        with contextlib.redirect_stdout(io.StringIO()):
            resumed = installer.rollback(result["backup"], apply=True)
        self.assertEqual(resumed["files_to_write"], 1)
        self.assertEqual((self.target / "added.py").read_text(), "previous added")

    def test_failure_compensation_preserves_concurrent_user_edit(self):
        real_copy = installer.atomic_copy
        def edit_then_fail(source, target):
            if source == self.package / "added.py":
                (self.target / "main.py").write_text("user concurrent edit")
                raise OSError("injected failure")
            return real_copy(source, target)
        with mock.patch.object(installer, "atomic_copy", side_effect=edit_then_fail):
            with self.assertRaisesRegex(OSError, "przywracanie niepełne"):
                self.call(self.target, apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "user concurrent edit")
        self.assertFalse((self.target / "added.py").exists())
        journal = json.loads(next((self.target / ".lion-upgrade-backups").glob("*/restore.json")).read_text())
        self.assertFalse(journal["rolled_back"])
        self.assertTrue(journal["rollback_errors"])

    def test_rollback_respects_install_lock(self):
        result = self.call(self.target, apply=True)
        lock = self.target / ".lion-upgrade-backups/.install.lock"
        lock.write_bytes(b"other installer")
        with self.assertRaisesRegex(ValueError, "blokada"):
            installer.rollback(result["backup"], apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "new")
        self.assertEqual(lock.read_bytes(), b"other installer")

    def test_rollback_verifies_bytes_and_compensates_late_backup_tamper(self):
        result = self.call(self.target, apply=True)
        real_copy = installer.atomic_copy
        def corrupt_backup(source, target):
            if source == Path(result["backup"]) / "files/main.py":
                source.write_text("corrupted backup after validation")
            return real_copy(source, target)
        with mock.patch.object(installer, "atomic_copy", side_effect=corrupt_backup):
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "Niezgodny zapis rollback"):
                installer.rollback(result["backup"], apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "new")
        journal = json.loads((Path(result["backup"]) / "restore.json").read_text())
        self.assertFalse(journal.get("rolled_back", False))

    def test_completed_install_mixed_local_edits_are_not_crash_recovery(self):
        result = self.call(self.target, apply=True)
        (self.target / "main.py").write_text("old")
        with self.assertRaisesRegex(ValueError, "Mieszany stan"):
            installer.rollback(result["backup"], apply=True)
        self.assertEqual((self.target / "main.py").read_text(), "old")
        self.assertEqual((self.target / "added.py").read_text(), "added")


if __name__ == "__main__":
    unittest.main()
