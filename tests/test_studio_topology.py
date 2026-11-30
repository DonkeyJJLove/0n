from copy import deepcopy
import unittest

from lion_studio.topology import topology_summary, validate_topology


def node(identifier, rank=None, frame="design", level_id=None):
    return {"id": identifier, "position": [0, 0, 0], "parent_id": None,
            "axes": {"detail": "L1"}, "metadata": {"topology": {
                "level": {"id": level_id or "level-" + str(rank), "rank": rank, "frame_ref": frame}
            }} if rank is not None else {}}


def edge(identifier="r", source="a", target="b", topology=None):
    return {"id": identifier, "source": {"artifact_id": source}, "target": {"artifact_id": target},
            "metadata": {"topology": topology} if topology is not None else {}}


def workspace():
    return {"artifacts": [node("a", 4), node("b", 1)], "relations": [edge()]}


class TopologyTests(unittest.TestCase):
    def test_direction_same_frame_and_unknown_measurements(self):
        project = workspace()
        project["artifacts"] += [node("c", 4), node("d", 4, "other-frame"), node("e")]
        project["relations"] = [edge("upper"), edge("lower", "b", "a"), edge("same", "a", "c"),
                                edge("other", "a", "d"), edge("missing", "a", "e")]
        summaries = topology_summary(project)["relationships"]
        self.assertEqual([r["level_relation"] for r in summaries], ["upper", "lower", "same", "incomparable", "incomparable"])
        self.assertEqual(summaries[3]["comparison_basis"], "DIFFERENT_FRAMES")
        self.assertTrue(all(r[k]["status"] == "UNKNOWN" for r in summaries for k in ("distance", "strength", "dynamics")))
        self.assertEqual(validate_topology(project), [])

    def test_layout_parent_and_detail_do_not_supply_levels_or_physical_distance(self):
        project = workspace()
        before = deepcopy(project)
        summary = topology_summary(project)
        self.assertEqual(project, before)
        project["artifacts"][0]["position"] = [12345, -999, 300]
        project["artifacts"][0]["size"] = 100
        project["artifacts"][0]["parent_id"] = "b"
        project["artifacts"][0]["axes"]["detail"] = "L6"
        self.assertEqual(topology_summary(project), summary)
        project["artifacts"][0]["metadata"] = {}
        self.assertEqual(topology_summary(project)["relationships"][0]["level_relation"], "incomparable")
        self.assertFalse(summary["display_coordinates_used"])

    def test_peer_defines_direction_and_uncomparable_warnings(self):
        project = workspace()
        project["relations"] = [edge("good", topology={"level_relation": "defines"}),
                                edge("peer", topology={"level_relation": "peer"}),
                                edge("wrong", "b", "a", {"level_relation": "defines"}),
                                edge("unknown", "a", "absent", {"level_relation": "refines"})]
        issues = validate_topology(project)
        self.assertEqual({i["code"] for i in issues}, {"TOPOLOGY_PEER_RANK", "TOPOLOGY_DEFINES_DIRECTION", "TOPOLOGY_LEVELS_INCOMPARABLE"})
        self.assertTrue(all(i["severity"] == "warning" for i in issues))
        self.assertTrue(all(not i["path"].startswith("/relations/0/") for i in issues))

    def test_explicit_zero_is_declared_but_missing_context_and_null_are_unknown(self):
        topology = {"distance": {"metric": "dependency-hops", "value": 0, "unit": "hop",
                                 "method": "declared path length", "source_ref": "evidence:1"},
                    "strength": {"value": 0, "unit": "normalized", "meaning": "coupling weight", "source_ref": "hypothesis:1"},
                    "dynamics": {"mode": "continuous", "law": "__import__('os').remove('never')", "time_unit": "s"}}
        project = workspace()
        project["relations"][0]["metadata"]["topology"] = topology
        original = deepcopy(project)
        result = topology_summary(project)["relationships"][0]
        self.assertEqual(validate_topology(project), [])
        self.assertTrue(all(result[k]["status"] == "DECLARED" for k in ("distance", "strength", "dynamics")))
        self.assertEqual(project, original)
        result["dynamics"]["declaration"]["law"] = "changed summary only"
        self.assertEqual(project, original)
        topology["distance"]["value"] = None
        del topology["strength"]["source_ref"]
        topology["dynamics"]["time_unit"] = None
        unknown = topology_summary(project)["relationships"][0]
        self.assertTrue(all(unknown[k]["status"] == "UNKNOWN" for k in ("distance", "strength", "dynamics")))
        self.assertEqual({i["code"] for i in validate_topology(project)}, {"TOPOLOGY_MEASUREMENT_CONTEXT", "TOPOLOGY_DYNAMICS_CONTEXT"})

    def test_numeric_types_finite_ranges_and_explicit_units(self):
        for bad in (True, "1", float("nan"), float("inf"), -1):
            with self.subTest(value=bad):
                project = workspace()
                project["relations"][0]["metadata"]["topology"] = {"distance": {"value": bad}}
                self.assertTrue(any(i["severity"] == "error" for i in validate_topology(project)))
                self.assertEqual(topology_summary(project)["relationships"][0]["distance"]["status"], "UNKNOWN")
        for unit, value, valid in (("normalized", 1.1, False), ("probability", 2, False), ("newton", 200, True)):
            project = workspace()
            project["relations"][0]["metadata"]["topology"] = {"strength": {"value": value, "unit": unit, "meaning": "declared scale", "source_ref": "evidence:1"}}
            self.assertEqual(not any(i["severity"] == "error" for i in validate_topology(project)), valid)
        for bad_rank in (True, 1.0, float("inf"), "L2"):
            project = workspace()
            project["artifacts"][0]["metadata"]["topology"]["level"]["rank"] = bad_rank
            self.assertIn("TOPOLOGY_LEVEL_RANK", {i["code"] for i in validate_topology(project)})
            self.assertEqual(topology_summary(project)["relationships"][0]["level_relation"], "incomparable")

    def test_malformed_optional_data_never_raises_and_duplicate_ids_not_chosen(self):
        for malformed in (None, [], True, 1, "bad", {"artifacts": None, "relations": False}):
            self.assertIsInstance(validate_topology(malformed), list)
            self.assertIsInstance(topology_summary(malformed), dict)
        for malformed in (False, [], 1, "bad", {"level": []}):
            project = workspace()
            project["artifacts"][0]["metadata"]["topology"] = malformed
            self.assertTrue(validate_topology(project))
        project = workspace()
        project["relations"][0]["metadata"]["topology"] = {"level_relation": [],
            "distance": {"value": [], "metric": []}, "strength": {"value": 1, "unit": []},
            "dynamics": {"mode": [], "law": False, "time_unit": {}}}
        self.assertGreaterEqual(len(validate_topology(project)), 6)
        self.assertEqual(topology_summary(project)["relationships"][0]["strength"]["status"], "UNKNOWN")
        project = workspace()
        project["artifacts"].append(node("a", 100))
        self.assertEqual(topology_summary(project)["relationships"][0]["level_relation"], "incomparable")


if __name__ == "__main__":
    unittest.main()
