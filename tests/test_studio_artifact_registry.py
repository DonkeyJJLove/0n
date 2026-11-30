"""Registry identity, source-frame continuity and negative freshness controls."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from lion_studio.artifact_core import observe_value, project_from_readings
from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.artifact_service import ReadingStore
from lion_studio.catalog_store import CatalogStore
from lion_studio.knowledge import KnowledgeStore
from lion_studio.model import FACES, normalize_workspace, validate_workspace, simulate_workspace
from lion_studio.store import Store, ConflictError, IntegrityError, canonical
from lion_studio.workspace_db import connect_workspace, database_path


def catalog(cid="test:catalog", count=3):
    return {"schema": "lion.architecture/v1", "catalog_id": cid, "name": "Catalog",
            "repositories": [], "layers": [], "nodes": [
                {"id": f"n:{i:05}", "name": f"Node {i:05}", "kind": "function",
                 "parent_id": "n:00000" if i else None,
                 "source": {"path": f"src/n{i}.py", "commit": "a" * 40, "sha256": "b" * 64,
                            "line_start": 1, "line_end": 3},
                 "metadata": {"semantic_contract": {"return": "integer", "not_execution": True}}}
                for i in range(count)],
            "relations": [{"id": "r", "kind": "calls_candidate", "source": "n:00000", "target": "n:00001",
                           "qualification": "STATIC_CANDIDATE"}] if count > 1 else [],
            "processes": [], "sources": [], "coverage": {"runtime_observed": False}}


class ArtifactRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.registry = ArtifactRegistry(self.temp.name)

    def put(self, identity="test:a", **fields):
        return self.registry.put({"identity_ref": identity, "name": identity, "kind": "idea", **fields})["artifact"]

    def save_project(self, document):
        return Store(self.temp.name).create(normalize_workspace({"project_id": "unused", "name": "Scene", **document}))

    def test_shared_database_and_dispatch_contract(self):
        a = self.registry.dispatch("put", {"artifact": {"identity_ref": "shared:idea", "name": "Idea", "kind": "idea"}})["artifact"]
        self.assertEqual(self.registry.path, database_path(self.temp.name))
        self.assertEqual(self.registry.dispatch("summary")["total"], 1)
        self.assertEqual(self.registry.dispatch("query", {"kind": "idea"})["items"][0]["id"], a["id"])
        self.assertEqual(self.registry.dispatch("get", {"identity_ref": "shared:idea"})["artifact"]["id"], a["id"])
        self.assertEqual(self.registry.dispatch("history", {"id": a["id"]})["total"], 1)

    def test_optimistic_revision_history_and_organization(self):
        parent = self.put("parent", kind="application", scope="TARGET")
        child = self.put("child", parent_id=parent["id"], payload={"v": 0, "enabled": False})
        changed = self.registry.put({"id": child["id"], "name": "New name", "scope": "AS_IS"}, 1)["artifact"]
        self.assertEqual(changed["revision"], 2)
        self.assertEqual(changed["identity_ref"], child["identity_ref"])
        self.assertEqual(changed["payload"], {"v": 0, "enabled": False})
        self.assertEqual(self.registry.get(child["id"], 1)["artifact"]["name"], "child")
        self.assertEqual(self.registry.history(child["id"])["total"], 2)
        with self.assertRaises(ConflictError):
            self.registry.put({"id": child["id"], "name": "Stale"}, 1)
        with self.assertRaises(ValueError):
            self.registry.put({"id": parent["id"], "parent_id": child["id"]}, 1)
        with self.assertRaises(ValueError):
            self.registry.put({"id": child["id"], "identity_ref": "someone_else"}, 2)

    def test_concurrent_writers_one_wins(self):
        a = self.put()
        def write(name):
            try:
                self.registry.put({"id": a["id"], "name": name}, 1)
                return "saved"
            except ConflictError:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertCountEqual(list(executor.map(write, ["A", "B"])), ["saved", "conflict"])

    def test_scope_and_qualification_are_typed_not_runtime_authority(self):
        a = self.put(scope="AS_IS", modality="HYPOTHESIS", qualifications=[{"basis": "DECLARED", "status": "HYPOTHESIS", "note": "Unproved"}])
        self.assertEqual(self.registry.query(scope="TARGET")["total"], 0)
        self.assertEqual(self.registry.query(modality="HYPOTHESIS")["total"], 1)
        for change in ({"scope": "live"}, {"modality": "ALLOW"}, {"qualifications": [{"basis": "MAGIC", "status": "VERIFIED"}]}):
            with self.assertRaises(ValueError):
                self.registry.put({"id": a["id"], **change}, 1)
        self.assertEqual(self.registry.project(a["id"])["runtime_effect"], "NONE")

    def test_tombstone_supersession_and_explicit_restore(self):
        a = self.put()
        b = self.put("replacement", supersedes=[a["id"]], kind="contract")
        dead = self.registry.put({"id": a["id"], "status": "SUPERSEDED"}, 1)["artifact"]
        self.assertEqual(self.registry.query()["total"], 1)
        self.assertEqual(self.registry.query(include_deleted=True)["total"], 2)
        self.assertEqual(b["supersedes"], [a["id"]])
        self.assertEqual(b["lineage_pins"][0]["revision"], 1)
        self.assertEqual(b["lineage_pins"][0]["digest"], a["digest"])
        with self.assertRaises(ValueError):
            self.registry.project(a["id"])
        self.registry.sync()
        self.assertEqual(self.registry.get(a["id"])["artifact"]["status"], "SUPERSEDED")
        restored = self.registry.put({"id": a["id"], "status": "ACTIVE"}, dead["revision"])["artifact"]
        self.assertEqual(restored["revision"], 3)

    def test_pinned_analysis_stales_after_change_and_preserves_old_result(self):
        a = self.put(payload={"claim": "Unproved"})
        analysis = self.registry.analyze(a["id"], "structure", 1)["analysis"]
        self.registry.put({"id": a["id"], "payload": {"claim": "Changed"}}, 1)
        saved = self.registry.analyses(a["id"])["items"][0]
        self.assertEqual(saved["id"], analysis["id"])
        self.assertEqual(saved["freshness"], "STALE")
        self.assertEqual(saved["target_revision"], 1)
        self.assertEqual(saved["result"], analysis["result"])
        with self.assertRaises(ConflictError):
            self.registry.analyze(a["id"], "structure", 1)

    def test_new_relation_and_new_child_stale_existing_impact_analysis(self):
        a, b = self.put(), self.put("test:b")
        before = self.registry.analyze(a["id"], "impact")["analysis"]
        self.registry.link({"source": a["id"], "target": b["id"], "kind": "supports"})
        self.assertEqual(self.registry.analyses(a["id"])["items"][0]["freshness"], "STALE")
        after = self.registry.analyze(a["id"], "impact")["analysis"]
        self.put("test:child", parent_id=b["id"])
        self.assertEqual(self.registry.analyses(a["id"])["items"][0]["freshness"], "STALE")
        self.assertEqual(self.registry.get(a["id"])["artifact"]["revision"], 1)
        self.assertNotEqual(before["id"], after["id"])

    def test_relationship_version_pin_and_no_executable_projection(self):
        a, b = self.put(), self.put("test:b")
        relation = self.registry.link({"id": "relation:explicit", "source": a["id"], "target": b["id"], "kind": "dataflow", "qualifications": [{"basis": "DECLARED", "status": "DECLARED"}]})["relation"]
        with self.assertRaises(ConflictError):
            self.registry.link({**relation, "name": "Changed"}, 0)
        revised = self.registry.link({"id": relation["id"], "name": "Changed"}, 1)["relation"]
        self.assertEqual(revised["revision"], 2)
        self.assertEqual(self.registry.get(relation["id"])["relation"]["revision"], 2)
        self.assertEqual(self.registry.get(relation["id"], 1)["relation"]["revision"], 1)
        self.assertEqual(self.registry.history(relation["id"])["total"], 2)
        view = self.registry.project(a["id"])["project"]
        self.assertEqual(view["relations"][0]["kind"], "registry:dataflow")
        self.assertEqual(simulate_workspace(view)["status"], "NO_EXECUTABLE_RELATIONS")
        self.assertEqual([i for i in validate_workspace(view) if i["severity"] == "error"], [])
        self.assertTrue(all({t["face"] for t in n["tiles"]} == set(FACES) for n in view["artifacts"]))

    def test_bounded_projection_retains_complete_registry(self):
        root = self.put("root")
        for i in range(12):
            self.put("child:" + str(i), parent_id=root["id"])
        view = self.registry.project(root["id"], max_nodes=5)
        self.assertEqual(len(view["project"]["artifacts"]), 5)
        self.assertTrue(view["coverage"]["truncated"])
        self.assertEqual(self.registry.summary()["total"], 13)
        for bad in (True, 0, 451):
            with self.assertRaises(ValueError):
                self.registry.project(root["id"], max_nodes=bad)

    def test_catalog_all_items_full_payload_and_unchanged_fast_path(self):
        store = CatalogStore(self.temp.name, seed=False)
        store.save(catalog(count=1207))
        result = self.registry.sync()
        self.assertEqual(result["counts"]["catalog_nodes"], 1207)
        page = self.registry.query(kind="function", offset=1200, limit=10)
        self.assertEqual(page["total"], 1207)
        self.assertEqual(len(page["items"]), 7)
        last = self.registry.get("catalog:test:catalog:n:01206")["artifact"]
        self.assertEqual(last["payload"]["metadata"]["semantic_contract"]["return"], "integer")
        self.assertEqual(last["sources"][0]["commit"], "a" * 40)
        with patch.object(CatalogStore, "_read_record", side_effect=AssertionError("unchanged frames must not decode index nodes")):
            again = ArtifactRegistry(self.temp.name).sync()
        self.assertEqual(again["counts"]["unchanged_frames"], 1)
        self.assertEqual(self.registry.get(last["id"])["artifact"]["revision"], 1)

    def test_project_and_reading_are_multiple_projections_of_one_identity(self):
        reading = observe_value({"v": 1}, "shared:object")
        ReadingStore(self.temp.name).append(reading)
        project = project_from_readings([reading], project_id="unused")
        first = self.save_project(project)
        second = self.save_project(project)
        self.registry.sync()
        artifact = self.registry.get("shared:object")["artifact"]
        self.assertEqual(len(artifact["projections"]), 3)
        self.assertEqual(self.registry.query(q="shared:object", kind="observed_value")["total"], 1)
        moved = deepcopy(first); moved["artifacts"][0]["position"] = [100, 5, -3]
        Store(self.temp.name).save(moved, first["revision"])
        self.registry.sync()
        unchanged = self.registry.get(artifact["id"])["artifact"]
        self.assertEqual(unchanged["revision"], artifact["revision"])
        self.assertEqual(unchanged["payload"]["payload"], {"v": 1})

    def test_catalog_source_wins_over_named_view_and_same_local_ids_stay_scoped(self):
        store = CatalogStore(self.temp.name, seed=False); store.save(catalog("c:one", 1)); store.save(catalog("c:two", 1))
        self.save_project({"artifacts": [{"id": "n:00000", "name": "Cosmetic view label", "metadata": {"architecture_catalog_id": "c:one", "catalog_node_id": "n:00000"}}]})
        self.registry.sync()
        one = self.registry.get("catalog:c:one:n:00000")["artifact"]
        two = self.registry.get("catalog:c:two:n:00000")["artifact"]
        self.assertNotEqual(one["id"], two["id"])
        self.assertEqual(one["name"], "Node 00000")
        self.assertEqual(len(one["projections"]), 2)

    def test_sync_manual_ownership_source_pins_and_no_resurrection(self):
        store = CatalogStore(self.temp.name, seed=False); original = catalog(count=2); store.save(original)
        self.registry.sync(); a = self.registry.get("catalog:test:catalog:n:00001")["artifact"]
        manual = self.registry.put({"id": a["id"], "description": "Authored semantic edit"}, 1)["artifact"]
        analysis = self.registry.analyze(a["id"], "provenance")["analysis"]
        changed = deepcopy(original); changed["nodes"][1]["name"] = "Source changed"
        store.save(changed, 1); self.registry.sync()
        current = self.registry.get(a["id"])["artifact"]
        self.assertEqual(current["revision"], manual["revision"])
        self.assertEqual(current["name"], a["name"])
        self.assertEqual(current["projections"][0]["source_revision"], "2")
        history = self.registry.history(a["id"])
        self.assertEqual(history["source_history_total"], 2)
        self.assertEqual({entry["source_revision"] for entry in history["source_history"]}, {"1", "2"})
        self.assertTrue(analysis["member_pins"])
        self.assertEqual(self.registry.analyses(a["id"])["items"][0]["freshness"], "STALE")
        dead = self.registry.put({"id": a["id"], "status": "TOMBSTONE"}, manual["revision"])["artifact"]
        store.save(original, 2); self.registry.sync()
        self.assertEqual(self.registry.get(a["id"])["artifact"]["status"], "TOMBSTONE")
        self.assertTrue(all(m["suppressed"] for m in self.registry.get(a["id"])["artifact"]["projections"]))
        self.assertEqual(self.registry.get(a["id"])["artifact"]["revision"], dead["revision"])
        # Attaching the first source to a manual object changes its source frame
        # even though semantic ownership keeps its authored head unchanged.
        authored = self.registry.put({"identity_ref": "manual:later-source", "name": "Authored", "kind": "idea"})["artifact"]
        before_source = self.registry.analyze(authored["id"], "provenance")["analysis"]
        self.assertEqual(before_source["member_pins"], [])
        ReadingStore(self.temp.name).append(observe_value(3, "manual:later-source"))
        self.registry.sync()
        self.assertEqual(self.registry.get(authored["id"])["artifact"]["revision"], authored["revision"])
        self.assertEqual(self.registry.analyses(authored["id"])["items"][0]["freshness"], "STALE")

    def test_suppress_one_projection_and_removed_view_never_resurrects(self):
        r = observe_value(1, "shared:one"); p = self.save_project(project_from_readings([r], project_id="unused"))
        self.registry.sync(); a = self.registry.get("shared:one")["artifact"]
        member = a["projections"][0]["member_ref"]
        self.registry.suppress_projection(a["id"], member, 1)
        self.registry.sync()
        self.assertTrue(self.registry.get(a["id"])["artifact"]["projections"][0]["suppressed"])
        p["artifacts"] = []; Store(self.temp.name).save(p, 1); self.registry.sync()
        stale_member = self.registry.get(a["id"])["artifact"]["projections"][0]
        self.assertFalse(stale_member["present"])
        self.assertTrue(stale_member["suppressed"])
        self.assertEqual(self.registry.get(a["id"])["artifact"]["status"], "ACTIVE")

    def test_catalog_removal_deactivates_relations_preserves_object_and_history(self):
        store = CatalogStore(self.temp.name, seed=False); original = catalog(count=2); store.save(original)
        self.registry.sync(); a = self.registry.get("catalog:test:catalog:n:00000")["artifact"]
        self.assertEqual(len(self.registry.neighbors(a["id"])["items"]), 1)
        reduced = catalog(count=1); store.save(reduced, 1); self.registry.sync()
        self.assertEqual(self.registry.neighbors(a["id"])["items"], [])
        gone = self.registry.get("catalog:test:catalog:n:00001")["artifact"]
        self.assertEqual(gone["status"], "ACTIVE")
        self.assertFalse(gone["projections"][0]["present"])
        store.save(original, 2); self.registry.sync()
        self.assertEqual(len(self.registry.neighbors(a["id"])["items"]), 1)
        self.assertTrue(self.registry.get(gone["id"])["artifact"]["projections"][0]["present"])

    def test_catalog_corruption_rolls_back_entire_sync_frame(self):
        store = CatalogStore(self.temp.name, seed=False); first = catalog(count=3); store.save(first)
        self.registry.sync(); before = self.registry.summary(); changed = deepcopy(first)
        changed["nodes"][0]["name"] = "Should roll back"
        store.save(changed, 1)
        with connect_workspace(self.temp.name) as db:
            db.execute("UPDATE catalog_node_index SET document=? WHERE catalog_id=? AND revision=2 AND node_id=?", (b"LZ1\0corrupt", first["catalog_id"], "n:00002"))
        with self.assertRaises(IntegrityError):
            self.registry.sync()
        self.assertEqual(self.registry.get("catalog:test:catalog:n:00000")["artifact"]["name"], "Node 00000")
        self.assertEqual(self.registry.summary()["total"], before["total"])
        self.assertTrue(self.registry.get("catalog:test:catalog:n:00001")["artifact"]["projections"][0]["present"])

    def test_all_reading_heads_and_knowledge_not_capped_public_lists(self):
        reading_store = ReadingStore(self.temp.name)
        reading_store.append_many([observe_value(i, "head:" + str(i)) for i in range(205)])
        stale = observe_value(999, "head:0", context={"expected_previous_reading_id": "wrong"})
        reading_store.append(stale)
        knowledge = KnowledgeStore(self.temp.name)
        knowledge.save({"id": "shared", "title": "Hypothesis description", "epistemic_status": "HYPOTHESIS", "target_ref": {"project_id": "p", "artifact_id": "a", "project_revision": 1}})
        knowledge.save_algorithm({"id": "shared", "name": "Algorithm", "rules": [{"source": {"artifact_id": "a", "parameter": "v"}, "target": {"artifact_id": "b", "parameter": "v"}, "transform": "scale", "factor": 1}]})
        result = self.registry.sync()
        self.assertEqual(result["counts"]["readings"], 205)
        self.assertEqual(result["counts"]["knowledge"], 2)
        self.assertEqual(self.registry.get("head:0")["artifact"]["payload"]["payload"], 0)
        self.assertNotEqual(self.registry.get("knowledge:description:shared")["artifact"]["id"], self.registry.get("knowledge:algorithm:shared")["artifact"]["id"])

    def test_invalid_json_and_bounds_no_side_effects(self):
        for value in (float("nan"), object()):
            with self.assertRaises(ValueError):
                self.put(payload=value)
        for args in ({"limit": True}, {"limit": 501}, {"offset": -1}):
            with self.assertRaises(ValueError):
                self.registry.query(**args)
        self.assertEqual(self.registry.summary()["total"], 0)

    def typed(self, identity="typed:a"):
        return self.put(identity, kind="code", payload={
            "parameters": {"v": {"type": "integer", "value": 0, "unit": "count"}},
            "tiles": [{"id": "quantity", "face": "output", "description": "Semantic quantity contract", "metadata": {"core_api": {"provider_ref": "untrusted:tile"}},
                       "ports": [{"id": "value", "type": "integer", "direction": "out", "unit": "count", "parameter": "v", "schema_ref": "count/v1", "metadata": {"core_api": {"provider_ref": "untrusted:source"}}}]}]})

    def test_projection_preserves_typed_ports_but_never_activates_source_binding(self):
        a = self.typed()
        projected = self.registry.project(a["id"])["project"]["artifacts"][0]
        self.assertEqual(projected["parameters"]["v"]["value"], 0)
        tile = next(t for t in projected["tiles"] if t["id"] == "quantity")
        self.assertEqual(tile["description"], "Semantic quantity contract")
        self.assertNotIn("core_api", tile["metadata"])
        self.assertEqual(tile["metadata"]["registry_source_core_api"]["provider_ref"], "untrusted:tile")
        self.assertEqual(tile["ports"][0]["id"], "value")
        self.assertNotIn("core_api", tile["ports"][0]["metadata"])
        self.assertEqual(tile["ports"][0]["metadata"]["registry_source_core_api"]["provider_ref"], "untrusted:source")
        self.assertEqual({t["face"] for t in projected["tiles"]}, set(FACES))

    def test_merge_view_commits_semantics_and_separate_layout_history(self):
        a = self.typed(); view = self.registry.project(a["id"])["project"]
        original = deepcopy(view)
        view["artifacts"][0]["position"] = [8, 9, 10]
        view["artifacts"][0]["metadata"]["view_rotation"] = [0.2, 0.3, 0.4]
        geometry = self.registry.merge_view(view)
        self.assertEqual(geometry["changed_artifacts"], [])
        self.assertEqual(self.registry.get(a["id"])["artifact"]["revision"], 1)
        self.assertEqual(geometry["project"]["artifacts"][0]["position"], [8, 9, 10])
        self.assertEqual(geometry["project"]["artifacts"][0]["metadata"]["view_rotation"], [0.2, 0.3, 0.4])
        with self.assertRaises(ConflictError):
            self.registry.merge_view(original)
        edit = geometry["project"]
        edit["artifacts"][0]["name"] = "Reviewed component"
        edit["artifacts"][0]["parameters"]["v"]["value"] = 7
        merged = self.registry.dispatch("merge-view", {"project": edit})
        record = self.registry.get(a["id"])["artifact"]
        self.assertEqual(record["revision"], 2)
        self.assertEqual(record["authority"], "manual")
        self.assertEqual(record["scope"], a["scope"])
        self.assertEqual(record["sources"], a["sources"])
        self.assertEqual(merged["project"]["artifacts"][0]["parameters"]["v"]["value"], 7)
        self.assertEqual(merged["project"]["artifacts"][0]["position"], [8, 9, 10])
        self.assertEqual(merged["project"]["artifacts"][0]["metadata"]["view_rotation"], [0.2, 0.3, 0.4])
        self.assertEqual(self.registry.history(a["id"])["total"], 2)

    def test_one_stale_pin_aborts_entire_visual_merge(self):
        a, b = self.put(), self.put("second")
        self.registry.link({"source": a["id"], "target": b["id"], "kind": "related_to"})
        view = self.registry.project(a["id"])["project"]
        for node in view["artifacts"]:
            node["name"] = "Must roll back"
        self.registry.put({"id": b["id"], "description": "Concurrent edit"}, 1)
        with self.assertRaises(ConflictError):
            self.registry.merge_view(view)
        self.assertEqual(self.registry.get(a["id"])["artifact"]["revision"], 1)
        self.assertEqual(self.registry.get(a["id"])["artifact"]["name"], a["name"])
        with connect_workspace(self.temp.name) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM artifact_registry_views").fetchone()[0], 0)

    def test_visual_merge_rejects_unbound_membership_and_relation_rewiring(self):
        a, b = self.put(), self.put("second")
        self.registry.link({"source": a["id"], "target": b["id"], "kind": "related_to"})
        view = self.registry.project(a["id"])["project"]
        missing = deepcopy(view); missing["relations"] = []
        with self.assertRaises(ValueError):
            self.registry.merge_view(missing)
        unbound = deepcopy(view); unbound["artifacts"][0]["metadata"] = {}
        with self.assertRaises(ValueError):
            self.registry.merge_view(unbound)
        rewired = deepcopy(view); rewired["relations"][0]["target"] = rewired["relations"][0]["source"]
        with self.assertRaises(ValueError):
            self.registry.merge_view(rewired)
        self.assertEqual(self.registry.history(a["id"])["total"], 1)

    def test_visual_relation_name_description_edits_are_versioned(self):
        a, b = self.put(), self.put("second")
        relation = self.registry.link({"source": a["id"], "target": b["id"], "kind": "supports"})["relation"]
        view = self.registry.project(a["id"])["project"]
        view["relations"][0]["name"] = "Reviewed support"
        view["relations"][0]["description"] = "A declared argument, not proof"
        self.registry.merge_view(view)
        revised = self.registry.get(relation["id"])["relation"]
        self.assertEqual(revised["revision"], 2)
        self.assertEqual(revised["description"], "A declared argument, not proof")
        self.assertEqual(self.registry.get(relation["id"], 1)["relation"]["name"], "supports")

    def test_source_refresh_keeps_tile_description_semantic_and_stales_source_analysis(self):
        p = self.save_project({"artifacts": [{"id": "a", "name": "A", "tiles": [{"id": "contract", "face": "contract", "description": "Before", "ports": []}]}]})
        self.registry.sync(); identity = "studio:" + p["project_id"] + ":artifact:a"
        a = self.registry.get(identity)["artifact"]
        self.registry.analyze(a["id"], "provenance")
        p["artifacts"][0]["position"] = [2, 3, 4]
        p = Store(self.temp.name).save(p, 1); self.registry.sync()
        self.assertEqual(self.registry.get(a["id"])["artifact"]["revision"], 1)
        self.assertEqual(self.registry.analyses(a["id"])["items"][0]["freshness"], "STALE")
        p["artifacts"][0]["tiles"][0]["description"] = "Changed contract semantics"
        Store(self.temp.name).save(p, 2); self.registry.sync()
        self.assertEqual(self.registry.get(a["id"])["artifact"]["revision"], 2)

    def test_ambiguous_external_source_namespaces_refused_not_merged(self):
        store = CatalogStore(self.temp.name, seed=False)
        one = catalog("c:a", 1); one["nodes"][0]["id"] = "n"
        two = catalog("c", 1); two["nodes"][0]["id"] = "a:n"
        store.save(one); store.save(two)
        with self.assertRaisesRegex(IntegrityError, "SOURCE_IDENTITY_AMBIGUOUS"):
            self.registry.sync()
        self.assertEqual(self.registry.summary()["total"], 0)

    def test_corrupt_reading_head_refuses_sync_and_preserves_last_good_projection(self):
        store = ReadingStore(self.temp.name)
        first = observe_value(1, "reading:integrity"); store.append(first)
        self.registry.sync(); before = self.registry.get(first.identity_ref)["artifact"]
        second = observe_value(2, first.identity_ref); store.append(second)
        forged = second.to_dict(); forged["payload"] = 999
        with connect_workspace(self.temp.name) as db:
            db.execute("UPDATE readings SET document=? WHERE reading_id=?", (canonical(forged), second.reading_id))
        with self.assertRaises(ValueError):
            self.registry.sync()
        after = self.registry.get(first.identity_ref)["artifact"]
        self.assertEqual(after["revision"], before["revision"])
        self.assertEqual(after["payload"]["payload"], 1)
        self.assertEqual(after["projections"], before["projections"])


if __name__ == "__main__":
    unittest.main()
