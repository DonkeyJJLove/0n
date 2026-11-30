"""Catalog scale, source binding, partial coverage and lossless view boundaries."""
from copy import deepcopy
import gzip
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from lion_studio.architecture import (SCHEMA, bundled_catalog, catalog_summary, load_catalog,
                                     node_detail, project_view, query_catalog, validate_catalog)
from lion_studio.model import validate_workspace


def tiny_catalog():
    return {"schema": SCHEMA, "catalog_id": "test", "name": "Test", "revision": 0,
        "repositories": [{"id": "repo", "name": "Repo"}],
        "layers": [{"id": "implementation", "name": "Implementation"}],
        "nodes": [{"id": identity, "name": identity, "kind": kind, "path": path, "parent_id": parent,
            "repository_id": "repo", "layer_ids": ["implementation"],
            "source": {"repo_id": "repo", "path": path, "status": "UNKNOWN"},
            "semantic": {"role": "source role", "qualification": "UNKNOWN"}, "metadata": {}}
            for identity, kind, path, parent in [("r", "repository", "", None), ("d", "directory", "src", "r"),
                ("f", "file", "src/a.py", "d"), ("c", "class", "src/a.py", "f"), ("m", "method", "src/a.py", "c")]],
        "relations": [{"id": "edge", "source": "f", "target": "m", "kind": "CALLS", "qualification": "STATIC_CANDIDATE"}],
        "processes": [], "sources": [], "coverage": {"live_observation": False}}


def historical_snapshot(test):
    return unittest.skipUnless(
        Path(__file__).resolve().parents[1].joinpath("src/lion_studio/data/ai_platform_architecture.json.gz").is_file(),
        "requires the optional historical atlas",
    )(test)


class ArchitectureCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = bundled_catalog()

    @historical_snapshot
    def test_bundled_source_scope_is_complete_for_supplied_payload_and_qualified(self):
        catalog = self.bundle
        self.assertEqual(validate_catalog(catalog), [])
        summary = catalog_summary(catalog)
        self.assertEqual(summary["node_count"], 20760)
        self.assertEqual(summary["relation_count"], 15470)
        self.assertEqual(summary["kinds"]["file"], 2238)
        self.assertEqual(sum(summary["kinds"][k] for k in ("class", "method", "function")), 15082)
        self.assertEqual(summary["kinds"]["directory"], 177)
        self.assertEqual(summary["kinds"]["section"], 2495)
        self.assertFalse(summary["coverage"]["live_observation"])
        self.assertFalse(summary["coverage"]["complete_dynamic_dependency_closure"])
        self.assertEqual(summary["coverage"]["files_by_repository"], {"ai_platform": 2203, "polyhedral": 35})
        self.assertEqual(summary["coverage"]["missing_relation_endpoints"], [])

    def test_all_source_relations_resolve_without_inventing_runtime_calls(self):
        identities = {n["id"] for n in self.bundle["nodes"]}
        for relation in self.bundle["relations"]:
            self.assertIn(relation["source"], identities)
            self.assertIn(relation["target"], identities)
            self.assertFalse(relation["metadata"]["runtime_observed"])

    @historical_snapshot
    def test_git_links_are_pinned_and_local_only_files_have_no_fake_commit(self):
        pinned = next(n for n in self.bundle["nodes"] if n["kind"] == "file" and n["source"].get("commit"))
        source = pinned["source"]
        self.assertIn("/blob/" + source["commit"] + "/", source["url"])
        self.assertEqual(len(source["commit"]), 40)
        local = [n for n in self.bundle["nodes"] if n["kind"] == "file" and n["source"]["status"] == "LOCAL_SNAPSHOT_UNVERIFIED"]
        self.assertTrue(local)
        self.assertTrue(all(n["source"]["commit"] is None and n["source"]["url"] is None for n in local))

    @historical_snapshot
    def test_missing_federation_coverage_is_unknown_not_a_false_local_absence(self):
        missing = [r for r in self.bundle["repositories"] if r["status"] == "NOT_IN_SUPPLIED_ATLAS"]
        self.assertEqual(len(missing), 9)
        self.assertTrue(all(r["local_presence"] == "UNKNOWN" for r in missing))
        self.assertEqual(query_catalog(self.bundle, parent_id="repo:swarm")["total"], 0)

    @historical_snapshot
    def test_protected_assets_have_metadata_without_hashes_or_content(self):
        protected = [n for n in self.bundle["nodes"] if n.get("source", {}).get("status") == "PROTECTED_METADATA_ONLY"]
        self.assertEqual(len(protected), 6)
        self.assertTrue(all(n["source"].get("sha256") is None for n in protected))
        for node in protected:
            self.assertEqual(node_detail(self.bundle, node["id"])["children_count"], 0)
            self.assertNotIn("statement", node)

    @historical_snapshot
    def test_native_symbols_have_exact_line_bindings_and_real_lexical_parents(self):
        nodes = {n["id"]: n for n in self.bundle["nodes"]}
        method = next(n for n in nodes.values() if n["kind"] == "method" and nodes[n["parent_id"]]["kind"] == "class" and n["source"].get("url"))
        parent = nodes[method["parent_id"]]
        self.assertGreaterEqual(method["source"]["line_start"], parent["source"]["line_start"])
        self.assertLessEqual(method["source"]["line_end"], parent["source"]["line_end"])
        self.assertIn("#L" + str(method["source"]["line_start"]), method["source"]["url"])
        self.assertEqual(method["metadata"]["signature_contract"]["default_values"], "OMITTED")

    def test_source_signatures_project_typed_candidate_ports_without_fabricated_values(self):
        symbol = next(n for n in self.bundle["nodes"] if n["kind"] == "function" and
                      n["metadata"].get("signature_contract", {}).get("parameters"))
        view = project_view(self.bundle, symbol["id"], depth=0)
        artifact = next(n for n in view["artifacts"] if n["id"] == symbol["id"])
        self.assertEqual(artifact["parameters"], {})
        self.assertEqual(artifact["metadata"]["port_qualification"], "STATIC_SIGNATURE_CANDIDATES_NO_VALUES_OR_RUNTIME_BINDING")
        inputs = next(t for t in artifact["tiles"] if t["face"] == "input")
        self.assertTrue(inputs["ports"])
        self.assertTrue(all(not p["parameter"] for p in inputs["ports"]))
        self.assertFalse([i for i in validate_workspace(view) if i["severity"] == "error"])

    def test_indexer_relation_qualification_and_provenance_survive_3d_projection(self):
        catalog = tiny_catalog()
        relation = catalog["relations"][0]
        relation.pop("qualification")
        relation.update(semantic={"qualification": "STATIC_CANDIDATE"}, source_ref={"path": "src/a.py", "line_start": 3})
        view = project_view(catalog, "r", depth=20)
        self.assertEqual(view["relations"][0]["metadata"]["qualification"], "STATIC_CANDIDATE")
        self.assertEqual(view["relations"][0]["metadata"]["source_evidence"], relation["source_ref"])

    def test_snapshot_reader_copy_isolation(self):
        other = bundled_catalog()
        other["nodes"][0]["name"] = "mutated"
        self.assertNotEqual(other["nodes"][0]["name"], self.bundle["nodes"][0]["name"])

    def test_paginated_query_deterministically_filters_without_losing_records(self):
        first = query_catalog(self.bundle, kind="method", layer="implementation", limit=7)
        second = query_catalog(self.bundle, kind="method", layer="implementation", offset=7, limit=7)
        self.assertEqual(len(first["items"]), 7)
        self.assertTrue(first["has_more"])
        self.assertEqual(first["total"], second["total"])
        self.assertFalse({n["id"] for n in first["items"]} & {n["id"] for n in second["items"]})
        target = "src/lion_polyhedral" if self.bundle["catalog_id"] == "0n-public-geometry-v1" else "cyber_lion/contracts"
        result = query_catalog(self.bundle, query=target, kind="file", limit=500)
        self.assertTrue(result["total"])
        self.assertTrue(all(target in n["path"].lower() for n in result["items"]))

    def test_parent_query_and_detail_ancestry_and_relation_paging(self):
        catalog = tiny_catalog()
        self.assertEqual([n["id"] for n in query_catalog(catalog, parent_id="")["items"]], ["r"])
        self.assertEqual([n["id"] for n in query_catalog(catalog, parent_id="d")["items"]], ["f"])
        detail = node_detail(catalog, "m", limit=1)
        self.assertEqual([n["id"] for n in detail["ancestors"]], ["r", "d", "f", "c"])
        self.assertEqual(detail["incoming_total"], 1)
        self.assertEqual(detail["incoming"][0]["id"], "edge")
        with self.assertRaises(ValueError):
            node_detail(catalog, "missing")

    def test_view_keeps_source_catalog_complete_and_explicitly_reports_omission(self):
        catalog = tiny_catalog()
        before = deepcopy(catalog)
        project = project_view(catalog, "r", depth=20, max_nodes=3)
        self.assertEqual(catalog, before)
        self.assertEqual(len(project["artifacts"]), 3)
        self.assertTrue(project["metadata"]["catalog_view"]["truncated"])
        self.assertEqual(project["metadata"]["catalog_view"]["omitted_nodes"], 2)
        self.assertTrue(project["metadata"]["catalog_view"]["catalog_preserved"])
        self.assertEqual([i for i in validate_workspace(project) if i["severity"] == "error"], [])

    def test_selected_symbol_view_keeps_ancestry_and_roundtrip_ids(self):
        project = project_view(tiny_catalog(), "m", depth=0)
        self.assertEqual({n["id"] for n in project["artifacts"]}, {"r", "d", "f", "c", "m"})
        self.assertTrue(all(n["metadata"]["catalog_node_id"] == n["id"] for n in project["artifacts"]))
        self.assertEqual(project["relations"][0]["metadata"]["catalog_relation_id"], "edge")
        self.assertEqual(project["relations"][0]["kind"], "source:CALLS")
        self.assertEqual(project["metadata"]["initial_scope"], "c")
        container_view = project_view(tiny_catalog(), "f", depth=1)
        self.assertEqual(container_view["metadata"]["initial_scope"], "f")

    @historical_snapshot
    def test_real_full_catalog_projection_honors_renderer_and_relation_limits(self):
        project = project_view(self.bundle, "repo:ai_platform", depth=20, max_nodes=450)
        self.assertEqual(len(project["artifacts"]), 450)
        self.assertLessEqual(len(project["relations"]), 2000)
        self.assertTrue(project["metadata"]["catalog_view"]["truncated"])
        errors = [i for i in validate_workspace(project) if i["severity"] == "error"]
        self.assertEqual(errors, [])

    def test_design_overlay_is_replayed_without_overwriting_source_claim(self):
        catalog = tiny_catalog()
        catalog["nodes"][2]["design"] = {"name": "My source", "description": "Reviewed responsibility", "position": [2, 3, 4], "size": 2}
        project = project_view(catalog, "f", depth=1)
        artifact = next(n for n in project["artifacts"] if n["id"] == "f")
        self.assertEqual(artifact["name"], "My source")
        self.assertEqual(artifact["position"], [2, 3, 4])
        self.assertEqual(catalog["nodes"][2]["name"], "f")
        self.assertEqual(artifact["sources"][0]["path"], "src/a.py")

    def test_relation_design_replays_catalog_ids_and_port_addresses(self):
        from lion_studio.seeds import _port, _tile
        catalog = tiny_catalog()
        nodes = {n["id"]: n for n in catalog["nodes"]}
        nodes["m"]["design"] = {"tiles": [_tile("m", "output", "Out", ports=[_port("value", "out", "any")])]}
        nodes["f"]["design"] = {"tiles": [_tile("f", "input", "In", ports=[_port("value", "in", "any")])]}
        catalog["relations"][0]["design"] = {
            "kind": "source:CALLS", "source": "m", "target": "f", "name": "Reversed design",
            "source_endpoint": {"artifact_id": "m", "tile_id": "m:output", "port_id": "value"},
            "target_endpoint": {"artifact_id": "f", "tile_id": "f:input", "port_id": "value"}}
        self.assertEqual(validate_catalog(catalog), [])
        projected = project_view(catalog, "r", depth=20)
        edge = projected["relations"][0]
        self.assertEqual(edge["source"], {"artifact_id": "m", "tile_id": "m:output", "port_id": "value"})
        self.assertEqual(edge["target"], {"artifact_id": "f", "tile_id": "f:input", "port_id": "value"})
        self.assertEqual(catalog["relations"][0]["source"], "f")
        self.assertFalse([i for i in validate_workspace(projected) if i["severity"] == "error"])

    def test_design_relation_appears_when_new_endpoints_are_in_selected_scope(self):
        catalog = tiny_catalog()
        catalog["relations"][0]["design"] = {"source": "r", "target": "d"}
        view = project_view(catalog, "r", depth=1)
        self.assertEqual(len(view["relations"]), 1)
        self.assertEqual(view["relations"][0]["source"]["artifact_id"], "r")
        self.assertEqual(view["relations"][0]["target"]["artifact_id"], "d")

    def test_design_parent_validation_checks_global_cycles_and_dangling_parent(self):
        catalog = tiny_catalog()
        catalog["nodes"][1]["design"] = {"parent_id": "m"}
        self.assertIn("CATALOG_DESIGN_CYCLE", {i["code"] for i in validate_catalog(catalog)})
        self.assertEqual(catalog["nodes"][1]["parent_id"], "r")
        catalog["nodes"][1]["design"]["parent_id"] = "ghost"
        self.assertIn("CATALOG_DESIGN_PARENT", {i["code"] for i in validate_catalog(catalog)})

    def test_design_endpoints_reject_dangling_or_conflicting_port_addresses(self):
        catalog = tiny_catalog()
        catalog["relations"][0]["design"] = {"source": "r", "target": "ghost"}
        self.assertIn("CATALOG_DESIGN_ENDPOINT", {i["code"] for i in validate_catalog(catalog)})
        catalog["relations"][0]["design"] = {"source": "r", "source_endpoint": {"artifact_id": "f"}}
        self.assertIn("CATALOG_DESIGN_ENDPOINT", {i["code"] for i in validate_catalog(catalog)})

    def test_validation_rejects_dangling_edges_cycles_and_invented_layers(self):
        catalog = tiny_catalog()
        catalog["nodes"][0]["parent_id"] = "m"
        catalog["nodes"][1]["layer_ids"] = ["missing"]
        catalog["relations"][0]["target"] = "ghost"
        codes = {i["code"] for i in validate_catalog(catalog)}
        self.assertTrue({"CATALOG_CYCLE", "CATALOG_LAYER", "CATALOG_ENDPOINT"} <= codes)

    def test_deep_parent_chain_validation_is_iterative(self):
        catalog = tiny_catalog()
        catalog["nodes"] = [{"id": str(i), "name": str(i), "kind": "directory", "parent_id": str(i - 1) if i else None,
            "layer_ids": [], "source": {}} for i in range(5000)]
        catalog["relations"] = []
        self.assertEqual(validate_catalog(catalog), [])

    def test_query_and_view_reject_ambiguous_boolean_and_unbounded_inputs(self):
        for kwargs in ({"limit": True}, {"limit": 501}, {"offset": -1}, {"query": None}):
            with self.assertRaises(ValueError):
                query_catalog(tiny_catalog(), **kwargs)
        with self.assertRaises(ValueError):
            project_view(tiny_catalog(), depth=21)
        with self.assertRaises(ValueError):
            project_view(tiny_catalog(), max_nodes=501)

    def test_untrusted_malformed_mappings_and_unhashable_ids_return_issues(self):
        for key, value in (("parent_id", []), ("repository_id", {}), ("semantic", []), ("metadata", []),
                           ("design", []), ("source", []), ("layer_ids", [[]]), ("path", [])):
            with self.subTest(key=key):
                catalog = tiny_catalog()
                catalog["nodes"][0][key] = value
                self.assertTrue(validate_catalog(catalog))
        catalog = tiny_catalog()
        catalog["relations"][0]["source"] = []
        self.assertIn("CATALOG_ENDPOINT", {i["code"] for i in validate_catalog(catalog)})

    def test_portable_json_and_gzip_roundtrip(self):
        catalog = tiny_catalog()
        with tempfile.TemporaryDirectory() as temp:
            for filename, data in (("catalog.json", json.dumps(catalog).encode()),
                                   ("catalog.json.gz", gzip.compress(json.dumps(catalog).encode()))):
                path = Path(temp) / filename
                path.write_bytes(data)
                self.assertEqual(load_catalog(path), catalog)

    def test_builder_omits_secret_defaults_and_never_executes_expression(self):
        script = Path(__file__).resolve().parents[1] / "tools" / "build_atlas_catalog.py"
        spec = importlib.util.spec_from_file_location("catalog_builder", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        raw = "send(token='PRIVATE_SECRET_SENTINEL', callback=__import__('os').system('never'), *, retries:int=3)"
        contract = module.signature_contract(raw, "FUNCTION")
        serialized = json.dumps(contract)
        self.assertNotIn("PRIVATE_SECRET_SENTINEL", serialized)
        self.assertNotIn("__import__", serialized)
        self.assertEqual([p["name"] for p in contract["parameters"]], ["token", "callback", "retries"])
        self.assertTrue(all(p["has_default"] for p in contract["parameters"]))


if __name__ == "__main__":
    unittest.main()
