import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from lion_studio.model import normalize_workspace
from lion_studio.project_definition import export_definition, import_definition
from lion_studio.store import ConflictError, Store, canonical


class DefinitionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(temp.name)
        self.doc = normalize_workspace({"project_id": "fixture", "name": "Projekt", "artifacts": [
            {"id": "b", "name": "Beta"}, {"id": "a", "name": "Alfa", "position": [2,3,4],
             "sources":[{"path": "/private/source"}], "metadata": {"secret": "PRIVATE_CANARY"}}],
            "relations":[{"id":"r","source":{"artifact_id":"a"},"target":{"artifact_id":"b"},
                          "source_revision":1,"target_revision":1}], "metadata": {"chat": "PRIVATE_CANARY"}})

    def test_roundtrip_stable_public_bytes_and_identity(self):
        first = export_definition(self.doc)
        raw = canonical(first)
        self.assertNotIn("PRIVATE_CANARY", raw)
        self.assertNotIn("/private/source", raw)
        saved = import_definition(self.store, first, 0)
        self.assertEqual(saved["status"], "CREATED")
        self.assertEqual(saved["project"]["project_id"], self.doc["project_id"])
        self.assertEqual(canonical(export_definition(saved["project"])), raw)
        self.assertEqual(import_definition(self.store, first, 1)["status"], "UNCHANGED")
        self.assertEqual(len(self.store.history("fixture")), 1)
        with self.assertRaises(ConflictError):
            import_definition(self.store, first, 0)
        src = deepcopy(self.doc)
        src["artifacts"].reverse()
        self.assertEqual(canonical(export_definition(src)), raw)

    def test_update_preserves_kept_local_fields_and_old_full_revision(self):
        self.store.save(self.doc, 0, create=True)
        changed = export_definition(self.doc)
        changed["project"]["artifacts"][0]["position"] = [5, 6, 7]
        updated = import_definition(self.store, changed, 1)
        self.assertEqual(updated["status"], "UPDATED")
        node = next(n for n in updated["project"]["artifacts"] if n["id"] == "a")
        self.assertEqual(node["metadata"]["secret"], "PRIVATE_CANARY")
        self.assertEqual(updated["project"]["metadata"]["chat"], "PRIVATE_CANARY")
        self.assertEqual(self.store.restore("fixture", 1, 2)["artifacts"], self.doc["artifacts"])

    def test_rejects_noncanonical_extension_and_host_path(self):
        exported = export_definition(self.doc)
        exported["project"]["metadata"] = {"credentials":"x"}
        with self.assertRaises(ValueError):
            import_definition(self.store, exported, 0)
        self.doc["name"] = r"C:\Users\private\local"
        with self.assertRaisesRegex(ValueError, "lokalną ścieżkę"):
            export_definition(self.doc)

    def test_nested_payload_cannot_hide_behind_allowed_string_field(self):
        self.doc["artifacts"][0]["description"] = {"private": "example"}
        with self.assertRaisesRegex(ValueError, "typ jawnego"):
            export_definition(self.doc)
        self.doc["artifacts"][0]["description"] = "Example"
        self.doc["artifacts"][0]["metadata"]["visibility"] = "PRIVATE"
        with self.assertRaisesRegex(ValueError, "prywatny"):
            export_definition(self.doc)

    def test_r1_definition_repeatable_in_clean_stores(self):
        legacy = json.loads((Path(__file__).resolve().parents[1] / "examples" / "mosaic_fixture.json").read_text())
        first = export_definition(legacy)
        self.assertEqual(first, export_definition(legacy))
        recovered = import_definition(self.store, first, 0)["project"]
        self.assertEqual(first, export_definition(recovered))
