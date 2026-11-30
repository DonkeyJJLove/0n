"""A published R8.2 archive name must preserve its reviewed byte identity."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("studio_packaging_r9", ROOT / "tools/package_studio.py")
packaging = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(packaging)


class PackagingR9IdentityTests(unittest.TestCase):
    def test_r8_2_published_identity_is_exact_and_automatically_checked(self):
        self.assertEqual(packaging.REVIEWED_RELEASE_ARCHIVES["LION_POLYHEDRAL_STUDIO_R8_2.zip"],
                         "9cd277d17fcf6917027ccc8a05357e1eb6c983a98e0312d84a8fef4a7e6bf8b2")
        with tempfile.TemporaryDirectory() as temp:
            baseline = Path(temp) / "LION_POLYHEDRAL_STUDIO_R8_2.zip"
            with zipfile.ZipFile(baseline, "w") as archive:
                archive.writestr(packaging.PREFIX + "README.md", "unreviewed replacement")
            with self.assertRaisesRegex(ValueError, "archive hash mismatch"):
                packaging.read_reviewed(baseline)

    def test_explicit_argument_cannot_replace_a_published_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            baseline = Path(temp) / "LION_POLYHEDRAL_STUDIO_R8_2.zip"
            baseline.write_bytes(b"replacement")
            with self.assertRaisesRegex(ValueError, "published release identity"):
                packaging.read_reviewed(baseline, packaging.sha(baseline.read_bytes()))

    def test_r9_label_uses_existing_versioned_packager(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "pyproject.toml").write_text('[project]\nversion="0.9.0"\n', encoding="utf-8")
            self.assertEqual(packaging.release_version(root), ("0.9.0", "R9"))


if __name__ == "__main__":
    unittest.main()
