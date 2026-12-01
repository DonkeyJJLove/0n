import tempfile
import unittest
from pathlib import Path

from lion_studio.architecture import project_view, validate_catalog
from lion_studio.live_overlay import apply_overlay, restore_view_groups
from lion_studio.model import normalize_workspace
from lion_studio.seeds import _artifact, _relation
from lion_studio.source_inventory import index_directory


class OperatorOverlayTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "example.py").write_text("value = 1")
        self.base = self.scan()
        self.project = project_view(self.base, depth=2)
        self.aid = self.file_id(self.base, "example.py")
        node = next(n for n in self.project["artifacts"] if n["id"] == self.aid)
        node.update(description="Ręczna adnotacja", position=[11, 12, 13])
        self.project["artifacts"].append(_artifact("contract", "Kontrakt", "contract", self.aid))
        rel = _relation("manual-link", "contract", self.aid, "related_to", "Obowiązuje")
        rel["group_id"] = "work"
        self.project["relations"].append(rel)
        self.project["groups"] = [{"id": "work", "name": "Robocza", "description": "",
                                  "artifact_ids": [self.aid, "contract"], "relation_ids": ["manual-link"]}]

    def scan(self):
        return index_directory(str(self.root), include_symbols=False)

    def file_id(self, catalog, rel):
        return next(n["id"] for n in catalog["nodes"] if n.get("path") == rel)

    def test_edit_moves_only_operator_fields_and_restores_groups(self):
        (self.root / "example.py").write_text("value = 2")
        fresh = self.scan()
        effective, conflicts = apply_overlay(self.project, self.base, fresh)
        self.assertEqual(conflicts, [])
        self.assertEqual(validate_catalog(effective), [])
        view = restore_view_groups(project_view(effective, depth=4), effective)
        file = next(n for n in view["artifacts"] if n["id"] == self.aid)
        self.assertEqual(file["description"], "Ręczna adnotacja")
        self.assertEqual(file["position"], [11, 12, 13])
        self.assertEqual(next(n["source"] for n in fresh["nodes"] if n["id"] == self.aid), file["metadata"]["source_binding"])
        self.assertEqual(len(view["groups"][0]["artifact_ids"]), 2)
        self.assertEqual(len(view["groups"][0]["relation_ids"]), 1)
        self.assertEqual(next(r for r in view["relations"] if r["name"] == "Obowiązuje")["group_id"], "work")
        self.assertFalse(any(n.get("design") for n in self.base["nodes"]))
        self.assertFalse(any(n.get("design") for n in fresh["nodes"]))

    def test_saving_bounded_view_preserves_offscreen_group_members_and_links(self):
        effective, conflicts = apply_overlay(self.project, self.base, self.scan())
        self.assertEqual(conflicts, [])
        bounded = restore_view_groups(project_view(effective, depth=0, max_nodes=1), effective)
        self.assertEqual(bounded["groups"][0]["artifact_ids"], [])
        self.assertEqual(bounded["groups"][0]["relation_ids"], [])
        again, conflicts = apply_overlay(bounded, effective, self.scan())
        self.assertEqual(conflicts, [])
        visible = restore_view_groups(project_view(again, depth=4), again)
        self.assertEqual(len(visible["groups"][0]["artifact_ids"]), 2)
        self.assertEqual(len(visible["groups"][0]["relation_ids"]), 1)
        self.assertEqual(next(r for r in visible["relations"] if r["name"] == "Obowiązuje")["group_id"], "work")

    def test_verified_move_checked_for_duplicate_bytes_and_lack_of_signal(self):
        before = self.root / "example.py"
        after = self.root / "Renamed.py"
        before.rename(after)
        changes = [{"old_path": before.name, "new_path": after.name, "identity_verified": True}]
        fresh = self.scan()
        _, pending = apply_overlay(self.project, self.base, fresh)
        self.assertIn("SOURCE_MISSING_OR_AMBIGUOUS", {c["reason"] for c in pending})
        effective, ok = apply_overlay(self.project, self.base, fresh, changes)
        self.assertEqual(ok, [])
        moved = next(n for n in effective["nodes"] if n.get("path") == after.name)
        self.assertEqual(moved["design"]["description"], "Ręczna adnotacja")
        (self.root / "duplicate").write_bytes(after.read_bytes())
        again, pending = apply_overlay(self.project, self.base, self.scan(), changes)
        self.assertIn("RELATION_ENDPOINT_UNRESOLVED", {c["reason"] for c in pending})
        self.assertFalse(any(n.get("design", {}).get("description") == "Ręczna adnotacja" for n in again["nodes"]))

    def test_link_replacing_regular_file_does_not_inherit_its_overlay(self):
        target = self.root / "example.py"
        target.unlink()
        (self.root / "another").write_text("value = 1")
        try:
            target.symlink_to(self.root / "another")
        except OSError as error:
            self.skipTest("symlink unavailable on this host: " + str(error))
        fresh, pending = apply_overlay(self.project, self.base, self.scan())
        self.assertIn("SOURCE_MISSING_OR_AMBIGUOUS", {c["reason"] for c in pending})
        self.assertFalse(any(n.get("design", {}).get("description") == "Ręczna adnotacja" for n in fresh["nodes"]))

    def test_partial_or_excluded_file_keeps_its_edits_pending(self):
        for reason in ("NOT_COVERED", "GIT_IGNORED", "PROTECTED_SOURCE", "TOTAL_BYTE_LIMIT", "FILE_SIZE_POLICY"):
            with self.subTest(reason=reason):
                raw = self.scan()
                file = next(n for n in raw["nodes"] if n["id"] == self.aid)
                file["source"].update(status="METADATA_ONLY", sha256=None)
                file["metadata"]["content_status"] = reason
                result, pending = apply_overlay(self.project, self.base, raw)
                self.assertIn("SOURCE_MISSING_OR_AMBIGUOUS", {c["reason"] for c in pending})
                observed = next(n for n in result["nodes"] if n["id"] == self.aid)
                self.assertNotIn("design", observed)

    def test_move_with_edit_and_delete_remain_pending(self):
        p = self.root / "example.py"
        p.rename(self.root / "new.py")
        (self.root / "new.py").write_text("value = 3")
        _, conflicts = apply_overlay(self.project, self.base, self.scan(), [
            {"old_path": "example.py", "new_path": "new.py", "identity_verified": True}])
        self.assertIn("SOURCE_MISSING_OR_AMBIGUOUS", {c["reason"] for c in conflicts})
        (self.root / "new.py").unlink()
        _, conflicts = apply_overlay(self.project, self.base, self.scan())
        self.assertIn("GROUP_MEMBER_UNRESOLVED", {c["reason"] for c in conflicts})
        self.assertTrue(all(c["project_id"] == self.project["project_id"] for c in conflicts))

    def test_missing_base_and_different_root_are_isolated(self):
        _, missing = apply_overlay(self.project, None, self.scan())
        self.assertEqual(missing[0]["reason"], "BASE_PIN_UNAVAILABLE")
        with tempfile.TemporaryDirectory() as second:
            (Path(second) / "example.py").write_text("value = 1")
            fresh = index_directory(second)
            _, conflicts = apply_overlay(self.project, self.base, fresh)
            self.assertEqual(conflicts[0]["reason"], "SOURCE_ROOT_CHANGED")

    def test_plain_design_preserves_manual_nodes_without_a_pin(self):
        plain = normalize_workspace({"project_id": "abc", "name": "Manual", "artifacts": [
            {"id": "n", "name": "Operator", "position": [4, 5, 6]}]})
        effective, pending = apply_overlay(plain, None, self.scan())
        self.assertEqual(pending, [])
        self.assertTrue(any(n.get("design", {}).get("position") == [4,5,6] for n in effective["nodes"]))
