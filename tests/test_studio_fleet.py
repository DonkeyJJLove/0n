"""Fleet geometry retains observed provenance without manufacturing authority."""
from copy import deepcopy
import hashlib
import json
import unittest

from lion_studio.core_api import compile_registry
from lion_studio.fleet import add_runtime_artifact, create_runtime_artifact, project_runtime_fleet
from lion_studio.model import FACES, validate_workspace
from lion_studio.seeds import new_project


def snapshot():
    return {"schema": "lion.studio-runtime-snapshot/v1", "status": "CONNECTED",
        "observed_at": "2026-10-16T10:20:00Z", "focus_mission_id": "M1",
        "services": {"mission_control": {"url": "http://127.0.0.1:8766", "status": "READY"},
                     "gateway": {"status": "READY", "state": {"material": {"rows": [
                         {"drone_id": "MAT01", "pid": 5500, "status": "READY", "live": True}]}}},
                     "local_model": {"url": "http://127.0.0.1:8000", "status": "READY"}},
        "missions": [{"mission_id": "M1", "name": "Evolution", "status": "ACTIVE"}],
        "mission": {"mission_id": "M1", "name": "Evolution", "status": "ACTIVE",
            "logical_count": 64, "worker_count": 32,
            "logical": [{"logical_id": "LD01", "role": "planner"},
                        {"logical_id": "LD02", "role": "verifier", "status": "WAITING"}],
            "workers": [{"pod_uid": "pod-uid-001", "pod_name": "worker-001", "logical_id": "LD01", "phase": "Running", "ready": True}]},
        "models": [{"id": "local/model-1", "object": "model"}],
        "source_refs": [{"service": "mission_control", "path": "/api/v3/missions/recent?view=all"},
                        {"service": "mission_control", "path": "/mission/M1/process-snapshot", "observed_at": "2026-10-16T10:20:00Z"},
                        {"service": "local_model", "path": "/v1/models", "observed_at": "2026-10-16T10:20:00Z"}],
        "authority_effect": "NONE"}


class FleetProjectionTests(unittest.TestCase):
    def setUp(self):
        self.project = new_project("blank")
        self.snapshot = snapshot()

    def test_observation_is_valid_immutable_and_count_does_not_create_workers(self):
        before_project, before_snapshot = deepcopy(self.project), deepcopy(self.snapshot)
        result = project_runtime_fleet(self.project, self.snapshot)
        self.assertEqual([], validate_workspace(result["project"]))
        self.assertEqual(self.project, before_project)
        self.assertEqual(self.snapshot, before_snapshot)
        counts = result["summary"]["counts"]
        self.assertEqual(1, counts["mission"])
        self.assertEqual(2, counts["logical_drone"])
        self.assertEqual(1, counts["worker"])
        self.assertNotIn("fleet", counts)
        self.assertEqual(1, counts["material_process"])
        self.assertEqual("NONE", result["summary"]["authority_effect"])
        nodes = {node["id"]: node for node in result["project"]["artifacts"]}
        logical = next(node for node in nodes.values() if node["kind"] == "logical_drone" and node["metadata"]["runtime_local_id"] == "LD01")
        self.assertEqual("UNKNOWN", logical["parameters"]["runtime_status"]["value"])
        material = next(node for node in nodes.values() if node["kind"] == "material_process")
        self.assertEqual("MAT01", material["metadata"]["source_id"])
        self.assertEqual("GATEWAY_MATERIAL_PROCESS_NOT_KUBERNETES_WORKER", material["metadata"]["runtime_class"])

    def test_empty_snapshot_reports_no_implicit_drones_workers_or_models(self):
        empty = {"schema": "lion.studio-runtime-snapshot/v1", "status": "NOT_CONFIGURED", "services": {}, "mission": None}
        result = project_runtime_fleet(self.project, empty)
        self.assertEqual({"root": 1}, result["summary"]["counts"])
        self.assertEqual([], result["project"]["relations"])
        self.assertEqual(1, result["summary"]["artifact_count"])

    def test_all_runtime_faces_and_ports_remain_inspectable_without_invoke_binding(self):
        result = project_runtime_fleet(self.project, self.snapshot)
        for node in result["project"]["artifacts"]:
            if not node["id"].startswith("runtime:"):
                continue
            self.assertEqual(list(FACES), [tile["face"] for tile in node["tiles"]])
            self.assertEqual("NONE", node["metadata"]["authority_effect"])
            self.assertEqual(set("TSREIFAPD"), set(node["metadata"]["semantic9d"]["axes"]))
        registry = compile_registry(result["project"], {"runtime.model.invoke": {"contract_ref": "lion.runtime-model-proposal/v1"}})
        ports = [command for command in registry["commands"] if command["kind"] == "port"]
        self.assertTrue(ports)
        self.assertTrue(all(not command["callable"] for command in ports))
        self.assertTrue(all(command["binding_status"] == "NOT_BOUND" for command in ports))

    def test_source_digest_scope_and_explicit_assignment_are_retained(self):
        result = project_runtime_fleet(self.project, self.snapshot)
        expected = hashlib.sha256(json.dumps(self.snapshot, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
        worker = next(node for node in result["project"]["artifacts"] if node["kind"] == "worker")
        self.assertEqual(expected, worker["sources"][0]["sha256"])
        self.assertEqual("NORMALIZED_RUNTIMEBRIDGE_SNAPSHOT", worker["sources"][0]["digest_scope"])
        self.assertEqual("$/mission/workers/0", worker["sources"][0]["pointer"])
        self.assertEqual("/mission/M1/process-snapshot", worker["sources"][0]["path"])
        nodes = {node["id"]: node for node in result["project"]["artifacts"]}
        assigned = [edge for edge in result["project"]["relations"]
                    if nodes[edge["source"]["artifact_id"]]["kind"] == "logical_drone"
                    and edge["target"]["artifact_id"] == worker["id"]]
        self.assertEqual(1, len(assigned))
        self.assertEqual("runtime_assignment", assigned[0]["kind"])
        self.assertIsNone(assigned[0]["gate"]["value"])
        self.assertFalse(assigned[0]["metadata"]["is_runtime_call"])
        self.assertEqual("NONE", assigned[0]["metadata"]["authority_effect"])

    def test_reprojection_is_idempotent_preserves_layout_and_updates_revisions(self):
        first = project_runtime_fleet(self.project, self.snapshot)["project"]
        worker = next(node for node in first["artifacts"] if node["kind"] == "worker")
        worker["position"] = [21, 22, 23]
        worker["size"] = 2.4
        repeated = project_runtime_fleet(first, self.snapshot)["project"]
        self.assertEqual(first, repeated)
        changed = deepcopy(self.snapshot)
        changed["mission"]["workers"][0]["phase"] = "Succeeded"
        updated = project_runtime_fleet(first, changed)["project"]
        after = next(node for node in updated["artifacts"] if node["id"] == worker["id"])
        self.assertEqual(worker["revision"] + 1, after["revision"])
        self.assertEqual([21, 22, 23], after["position"])
        self.assertEqual(2.4, after["size"])
        self.assertEqual("Succeeded", after["parameters"]["runtime_status"]["value"])
        self.assertEqual([], validate_workspace(updated))

    def test_missing_observation_keeps_manual_references_and_marks_stale(self):
        first = project_runtime_fleet(self.project, self.snapshot)["project"]
        worker = next(node for node in first["artifacts"] if node["kind"] == "worker")
        relation = next(edge for edge in first["relations"] if edge["target"]["artifact_id"] == worker["id"])
        first["groups"].append({"id": "my-focus", "name": "Work", "artifact_ids": [worker["id"]], "relation_ids": [relation["id"]]})
        changed = deepcopy(self.snapshot)
        changed["mission"]["workers"] = []
        result = project_runtime_fleet(first, changed)
        missing = next(node for node in result["project"]["artifacts"] if node["id"] == worker["id"])
        self.assertEqual("MISSING_IN_LATEST_OBSERVATION", missing["axes"]["currentness"])
        self.assertEqual("NOT_IN_LATEST_SNAPSHOT", missing["parameters"]["runtime_status"]["value"])
        self.assertEqual(0, result["summary"]["counts"].get("worker", 0))
        self.assertIn(worker["id"], result["summary"]["missing_ids"])
        self.assertIn(relation["id"], result["summary"]["missing_relation_ids"])
        self.assertEqual([], validate_workspace(result["project"]))
        self.assertEqual(result["project"], project_runtime_fleet(result["project"], changed)["project"])

    def test_reappearance_restores_same_identity_and_count(self):
        first = project_runtime_fleet(self.project, self.snapshot)["project"]
        worker = next(node for node in first["artifacts"] if node["kind"] == "worker")
        vanished = deepcopy(self.snapshot)
        vanished["mission"]["workers"] = []
        absent = project_runtime_fleet(first, vanished)["project"]
        returned = project_runtime_fleet(absent, self.snapshot)
        node = next(node for node in returned["project"]["artifacts"] if node["id"] == worker["id"])
        self.assertEqual("IN_LATEST_OBSERVATION", node["metadata"]["runtime_projection"]["status"])
        self.assertEqual(1, returned["summary"]["counts"]["worker"])
        self.assertNotIn(worker["id"], returned["summary"]["missing_ids"])

    def test_missing_source_identity_is_diagnostic_not_fabricated(self):
        self.snapshot["mission"]["workers"] = [{"ready": True, "phase": "Running"}]
        result = project_runtime_fleet(self.project, self.snapshot)
        self.assertNotIn("worker", result["summary"]["counts"])
        self.assertTrue(any(row["code"] == "ENTITY_ID_MISSING" for row in result["summary"]["diagnostics"]))

    def test_duplicate_summary_identity_does_not_duplicate_focused_mission(self):
        self.snapshot["missions"].append(deepcopy(self.snapshot["missions"][0]))
        result = project_runtime_fleet(self.project, self.snapshot)
        self.assertEqual(1, result["summary"]["counts"]["mission"])

    def test_namespace_collision_and_bad_shapes_are_clean_refusals(self):
        bad = deepcopy(self.project)
        bad["artifacts"][0]["id"] = "runtime:root"
        with self.assertRaisesRegex(ValueError, "NAMESPACE_COLLISION"):
            project_runtime_fleet(bad, self.snapshot)
        for field, value in (("services", []), ("missions", {}), ("mission", []), ("models", {})):
            invalid = deepcopy(self.snapshot)
            invalid[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                project_runtime_fleet(self.project, invalid)
        cycle = {}
        cycle["self"] = cycle
        with self.assertRaises(ValueError):
            project_runtime_fleet(self.project, cycle)

    def test_budget_is_atomic_and_input_is_not_changed(self):
        before = deepcopy(self.project)
        self.snapshot["mission"]["logical"] = [{"logical_id": "D" + str(i)} for i in range(401)]
        with self.assertRaisesRegex(ValueError, "ENTITY_LIMIT"):
            project_runtime_fleet(self.project, self.snapshot)
        self.assertEqual(before, self.project)


class OfflineFleetTemplateTests(unittest.TestCase):
    def test_templates_have_fourteen_roles_and_no_implicit_runtime(self):
        for kind in ("logical_drone", "worker"):
            node = create_runtime_artifact(kind)
            self.assertEqual(kind, node["kind"])
            self.assertEqual("DESIGNED_OFFLINE", node["metadata"]["runtime_status"])
            self.assertFalse(node["metadata"]["runtime_observed"])
            self.assertEqual("NONE", node["metadata"]["authority_effect"])
            self.assertEqual(14, len(node["tiles"]))
            self.assertEqual("NOT_BOUND", node["metadata"]["invocation_binding"])
            self.assertFalse(node["id"].startswith("runtime:"))

    def test_explicit_provider_contract_compiles_and_remains_not_bound_without_adapter(self):
        before = new_project("blank")
        result = add_runtime_artifact(before, "logical_drone", name="Analiza 0!n", parent_id="application",
            provider_ref="runtime.model.invoke")
        self.assertEqual(1, len(before["artifacts"]))
        self.assertEqual([], validate_workspace(result["project"]))
        providers = {"runtime.model.invoke": {"contract_ref": "lion.runtime-model-proposal/v1"}}
        registry = compile_registry(result["project"], providers)
        command = next(row for row in registry["commands"] if row.get("provider_ref"))
        self.assertTrue(command["callable"])
        self.assertEqual("lion.runtime-model-proposal/v1", command["contract_ref"])
        self.assertEqual("request", command["input_argument"])
        unbound = compile_registry(result["project"], {})
        self.assertFalse(next(row for row in unbound["commands"] if row.get("provider_ref"))["callable"])
        self.assertEqual("DESIGNED_OFFLINE", result["summary"]["status"])
        self.assertEqual("NONE", result["summary"]["runtime_effect"])

    def test_bad_templates_do_not_produce_partial_project(self):
        for kwargs in ({"kind": "shell"}, {"kind": "worker", "name": ""},
                       {"kind": "worker", "provider_ref": "os.system"},
                       {"kind": "worker", "provider_ref": []},
                       {"kind": "worker", "artifact_id": "runtime:worker:x"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                create_runtime_artifact(**kwargs)
        with self.assertRaises(ValueError):
            add_runtime_artifact(new_project("blank"), "worker", parent_id="missing")
        with self.assertRaises(ValueError):
            add_runtime_artifact(new_project("blank"), "worker", parent_id=[])


def source_catalog():
    return {"schema": "lion.architecture/v1", "catalog_id": "fleet-source-catalog", "revision": 5,
        "name": "Pinned checkout", "repositories": [{"id": "repo", "name": "Repo"}], "layers": [],
        "nodes": [{"id": identity, "name": identity, "kind": kind, "parent_id": parent,
                   "layer_ids": [], "repository_id": "repo", "source": {"repo_id": "repo", "path": path,
                       "commit": "a" * 40, "blob": "b" * 40, "status": "PINNED_SOURCE"},
                   "semantic": {"role": "Source declaration", "qualification": "STATIC_CANDIDATE"}}
                  for identity, kind, parent, path in (("repo", "repository", None, ""),
                    ("source", "directory", "repo", "src"), ("main", "file", "source", "src/main.py"))],
        "relations": [], "processes": [], "sources": [], "coverage": {"live_observation": False}}


class FleetCatalogOverlayTests(unittest.TestCase):
    def test_offline_drone_can_be_entered_saved_and_reopened_from_git_view(self):
        from lion_studio.architecture import validate_catalog
        from lion_studio.navigation import apply_draft, scope_view
        from lion_studio.seeds import _relation
        from lion_studio.view_edits import collect_draft, merge_view

        catalog = source_catalog()
        original = deepcopy(catalog)
        view = scope_view(catalog, "main", mode="git")
        first = add_runtime_artifact(view, "logical_drone", name="Planner", parent_id="main")
        drone_id = first["artifact"]["id"]
        second = add_runtime_artifact(first["project"], "worker", name="Inspector", parent_id=drone_id)
        worker_id = second["artifact"]["id"]
        view = second["project"]
        view["relations"].append(_relation("drone-design-contract", drone_id, worker_id,
            "requires", "Planner needs Inspector"))
        for identity in (drone_id, worker_id):
            node = next(node for node in view["artifacts"] if node["id"] == identity)
            self.assertEqual(identity, node["metadata"]["catalog_node_id"])
            self.assertEqual(catalog["catalog_id"], node["metadata"]["architecture_catalog_id"])
            self.assertTrue(node["metadata"]["manual_design"])
            self.assertEqual("child", node["metadata"]["navigation_role"])
        draft, _ = collect_draft(catalog, view)
        # This is the same collection and scope transition used by Enter in UI.
        inside = scope_view(catalog, drone_id, mode="design", draft=draft)
        self.assertIn(worker_id, {node["id"] for node in inside["artifacts"]})
        effective = apply_draft(catalog, draft)
        full = scope_view(effective, drone_id, mode="design")
        merged, _ = merge_view(effective, full)
        reopened = scope_view(merged, drone_id)
        restored = next(node for node in reopened["artifacts"] if node["id"] == worker_id)
        self.assertEqual("DESIGNED_OFFLINE", restored["metadata"]["runtime_status"])
        self.assertEqual(drone_id, restored["parent_id"])
        design_edge = next(row for row in merged["relations"] if row.get("design", {}).get("name") == "Planner needs Inspector")
        self.assertEqual(drone_id, design_edge["source"])
        self.assertEqual(worker_id, design_edge["target"])
        self.assertEqual([], validate_catalog(merged))
        self.assertEqual(original, catalog)
        for record in original["nodes"]:
            self.assertEqual(record["source"], next(row for row in merged["nodes"] if row["id"] == record["id"])["source"])

    def test_observed_fleet_survives_catalog_navigation_and_reprojection_without_duplicate_edges(self):
        from lion_studio.architecture import validate_catalog
        from lion_studio.navigation import apply_draft, scope_view
        from lion_studio.view_edits import collect_draft

        catalog = source_catalog()
        source_before = deepcopy(catalog["nodes"])
        initial = project_runtime_fleet(scope_view(catalog, "source", mode="git"), snapshot())["project"]
        draft, _ = collect_draft(catalog, initial)
        runtime_root = scope_view(catalog, "runtime:root", draft=draft)
        self.assertTrue(any(node["kind"] == "service" for node in runtime_root["artifacts"]))
        mission_id = next(node["id"] for node in initial["artifacts"] if node["kind"] == "mission")
        inside = scope_view(catalog, mission_id, draft=draft)
        self.assertEqual(1, len([node for node in inside["artifacts"] if node["kind"] == "worker"]))
        exact_before = next(edge for edge in inside["relations"] if edge["metadata"].get("runtime_projection"))
        repeated = project_runtime_fleet(inside, snapshot())["project"]
        exact_after = next(edge for edge in repeated["relations"] if edge["metadata"].get("runtime_projection", {}).get("stable_relation_key")
                           == exact_before["metadata"]["runtime_projection"]["stable_relation_key"])
        self.assertEqual(exact_before["id"], exact_after["id"])
        self.assertEqual(exact_before["metadata"]["catalog_relation_id"], exact_after["metadata"]["catalog_relation_id"])
        next_draft, _ = collect_draft(catalog, repeated, prior_draft=draft)
        effective = apply_draft(catalog, next_draft)
        relations = [edge for edge in effective["relations"] if edge.get("design", {}).get("metadata", {}).get("runtime_projection")]
        keys = [edge["design"]["metadata"]["runtime_projection"]["stable_relation_key"] for edge in relations]
        self.assertEqual(len(keys), len(set(keys)))
        reopened = scope_view(effective, mission_id)
        self.assertEqual(1, len([node for node in reopened["artifacts"] if node["kind"] == "worker"]))
        self.assertEqual([], validate_catalog(effective))
        for original in source_before:
            record = next(node for node in effective["nodes"] if node["id"] == original["id"])
            self.assertEqual(original["source"], record["source"])
