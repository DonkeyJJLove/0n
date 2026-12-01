"""Public inputs for the historical R14–R16.2 source-only delta builders."""
import importlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from zipfile import ZipFile


RELEASES = (
    ("r14_upgrade", "0.14.0rc1", "0.13.0rc1"),
    ("r15_upgrade", "0.15.0rc1", "0.14.0rc1"),
    ("r15_1_patch", "0.15.1rc1", "0.15.0rc1"),
    ("r15_2_patch", "0.15.2rc1", "0.15.1rc1"),
    ("r16_upgrade", "0.16.0rc1", "0.15.2rc1"),
    ("r16_1_upgrade", "0.16.1rc1", "0.16.0rc1"),
    ("r16_2_upgrade", "0.16.2rc1", "0.16.1rc1"),
)


class ReleaseSourceTests(unittest.TestCase):
    def exercise(self, module, version, previous, use_git):
        builder = importlib.import_module("tools.package_" + module)
        tag = module.rsplit("_", 1)[0]
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source, staging = folder / "source", folder / "staging"
            launcher = "APPLY_" + tag.upper() + ".py"
            baseline = {"version": previous, "files": {}}
            variants = [("fixture", builder.encoded(baseline), {})]
            ordinary = {
                "pyproject.toml": f'[project]\nversion="{version}"\n'.encode(),
                "src/module.py": b"observed = True\n",
                launcher: b"# Synthetic launcher bytes for packaging only\n",
                f"tools/{tag}_upgrade/{tag}_install_core.py": b"# Test helper\n",
                f"tools/{tag}_upgrade/{tag}_runtime_guard.py": b"# Test guard\n",
            }
            for name, raw in ordinary.items():
                builder.write(source / name, raw)
            if use_git:
                subprocess.run(["git", "init", "-q", str(source)], check=True)
                subprocess.run(["git", "-C", str(source), "add", "--", *ordinary], check=True)
                builder.write(source / "src/untracked.py", b"private-untracked-contents\n")
                # The product manual is copied outside the selected delta loop.
                builder.write(source / ("docs/" + tag.upper() + "_INSTALL_PL.md"), b"private-untracked-contents\n")
            builder.write(source / "workspace/session.txt", b"private-workspace-contents\n")
            builder.write(source / "configs/deployment-bindings.local.json", b'{"value":"secret binding"}\n')
            builder.write(source / "src/lion_studio/data/ai_platform_architecture.json.gz", b"private atlas")
            if use_git:
                # The distribution filter applies to known local bindings even if explicitly staged.
                subprocess.run(["git", "-C", str(source), "add", "-f", "configs/deployment-bindings.local.json"], check=True)
            output = folder / "product.zip"
            builder.build(source, staging, variants, output)
            with ZipFile(output) as package:
                files = {path.removeprefix(builder.PREFIX): package.read(path) for path in package.namelist()}
            self.assertEqual(files["src/module.py"], ordinary["src/module.py"])
            self.assertEqual(files[launcher], ordinary[launcher])
            self.assertNotIn("src/untracked.py", files)
            self.assertNotIn("configs/deployment-bindings.local.json", files)
            self.assertNotIn("src/lion_studio/data/ai_platform_architecture.json.gz", files)
            self.assertNotIn("workspace/session.txt", files)
            self.assertNotIn(b"private-untracked-contents", files["README.md"])
            module_path = source / "src/module.py"
            module_path.unlink()
            try:
                module_path.symlink_to(source / "workspace/session.txt")
            except OSError:
                pass  # Some Windows operators cannot create symlinks.
            else:
                with self.assertRaisesRegex(ValueError, "Linked package source"):
                    builder.build(source, folder / "linked-staging", variants, folder / "linked.zip")
                self.assertFalse((folder / "linked.zip").exists())
                module_path.unlink()
            module_path.write_bytes(ordinary["src/module.py"])
            if use_git:
                subprocess.run(["git", "-C", str(source), "rm", "--cached", "--", launcher],
                               stdout=subprocess.DEVNULL, check=True)
                stage2 = folder / "second-staging"
                with self.assertRaisesRegex(ValueError, "Missing or excluded release input"):
                    builder.build(source, stage2, variants, folder / "second.zip")
                self.assertFalse(stage2.exists())
                self.assertFalse((folder / "second.zip").exists())

    def test_build_from_git_and_flat_release(self):
        for module, version, previous in RELEASES:
            for use_git in (False, True):
                with self.subTest(module=module, git=use_git):
                    self.exercise(module, version, previous, use_git)
