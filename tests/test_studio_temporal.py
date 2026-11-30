"""Behavioral tests: declared constraints, uncertainty and pure scenarios."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from lion_studio.model import normalize_workspace
from lion_studio.temporal import analyze_schedule, validate_timing


def task(identity, duration=1, unit="s", **timing):
    return {"id": identity, "name": identity, "metadata": {
        "timing": {"duration": duration, "unit": unit, **timing}}}


def dependency(identity, source, target, kind="FS", lag=0, unit="s", **extra):
    return {"id": identity, "kind": "related_to", "source": {"artifact_id": source},
            "target": {"artifact_id": target}, "source_revision": 1, "target_revision": 1,
            "metadata": {"timing": {"kind": kind, "lag": lag, "unit": unit}}, **extra}


def project(artifacts=None, relations=None):
    return normalize_workspace({"project_id": "temporal-test", "artifacts": artifacts or [], "relations": relations or []})


def tasks(result):
    return {task["artifact_id"]: task for task in result["tasks"]}


def edges(result):
    return {edge["relation_id"]: edge for edge in result["relations"]}


class TemporalScheduleTests(unittest.TestCase):
    def test_parallel_branches_join_and_scenario_changes_critical_driver(self):
        p = project([task("prepare", 2), task("fast", 3), task("slow", 8), task("join", 1, deadline=12)],
                    [dependency("pf", "prepare", "fast"), dependency("ps", "prepare", "slow"),
                     dependency("fj", "fast", "join"), dependency("sj", "slow", "join")])
        base = analyze_schedule(p)
        self.assertEqual(base["status"], "COMPLETE")
        self.assertEqual(base["makespan"], 11)
        self.assertEqual(tasks(base)["join"]["start"], 10)
        self.assertEqual(tasks(base)["join"]["waiting"], 10)
        self.assertEqual(tasks(base)["join"]["drivers"], ["sj"])
        self.assertFalse(tasks(base)["join"]["deadline_missed"])
        changed = analyze_schedule(p, {"duration_overrides": {"fast": {"value": 12, "unit": "s"}}})
        self.assertEqual(changed["makespan"], 15)
        self.assertEqual(tasks(changed)["join"]["drivers"], ["fj"])
        self.assertTrue(tasks(changed)["join"]["deadline_missed"])

    def test_all_four_precedence_equations_with_explicit_units(self):
        # A starts at 120 s and finishes at 240 s. B lasts 90 s.
        # lag=30 s therefore FS=270, SS=150, FF=180, SF=60.
        for kind, start in (("FS", 270), ("SS", 150), ("FF", 180), ("SF", 60)):
            with self.subTest(kind=kind):
                p = project([task("a", 2, "min", release=2), task("b", 90000, "ms")],
                            [dependency("ab", "a", "b", kind, lag=.5, unit="min")])
                result = analyze_schedule(p)
                self.assertEqual(result["status"], "COMPLETE")
                self.assertEqual(tasks(result)["b"]["start"], start)
                self.assertEqual(tasks(result)["b"]["finish"], start + 90)
                self.assertEqual(edges(result)["ab"]["lag_seconds"], 30)

    def test_negative_lead_release_clamp_zero_duration_and_deadline_equality(self):
        p = project([task("a", 4), task("b", 0, release=3, deadline=3), task("c", 2)],
                    [dependency("ab", "a", "b", lag=-100), dependency("ac", "a", "c", "FF", lag=-100)])
        result = analyze_schedule(p)
        self.assertEqual(tasks(result)["b"]["start"], 3)
        self.assertEqual(tasks(result)["b"]["waiting"], 0)
        self.assertEqual(tasks(result)["b"]["drivers"], [])
        self.assertFalse(tasks(result)["b"]["deadline_missed"])
        self.assertEqual(tasks(result)["c"]["start"], 0)
        self.assertIsNone(tasks(result)["c"]["deadline_missed"])

    def test_tied_relations_are_both_drivers_in_deterministic_order(self):
        p = project([task("z", 3), task("a", 3), task("b", 1)],
                    [dependency("zb", "z", "b"), dependency("ab", "a", "b")])
        result = analyze_schedule(p)
        self.assertEqual(tasks(result)["b"]["drivers"], ["ab", "zb"])
        p["artifacts"].reverse()
        p["relations"].reverse()
        self.assertEqual(result, analyze_schedule(p))

    def test_unknown_duration_keeps_start_for_ss_but_not_finish_for_fs(self):
        p = project([task("a", None, release=2), task("ss", 3), task("fs", 3), task("sf", 1)],
                    [dependency("ss", "a", "ss", "SS", lag=4), dependency("fs", "a", "fs"),
                     dependency("sf", "a", "sf", "SF", lag=4)])
        result = analyze_schedule(p)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertIsNone(result["makespan"])
        self.assertEqual(tasks(result)["a"]["start"], 2)
        self.assertIsNone(tasks(result)["a"]["finish"])
        self.assertEqual(tasks(result)["ss"]["finish"], 9)
        self.assertEqual(tasks(result)["sf"]["finish"], 6)
        self.assertEqual(tasks(result)["fs"]["status"], "UNKNOWN")
        self.assertEqual(edges(result)["fs"]["reason"], "UNKNOWN_REQUIRED_TIME")

    def test_explicit_unknown_release_or_lag_never_becomes_zero(self):
        for a_extra, lag, reason in (({"release": None}, 0, "UNKNOWN_REQUIRED_TIME"),
                                     ({}, None, "UNKNOWN_LAG")):
            with self.subTest(reason=reason):
                result = analyze_schedule(project([task("a", 2, **a_extra), task("b", 1)],
                                                   [dependency("ab", "a", "b", lag=lag)]))
                self.assertEqual(tasks(result)["b"]["status"], "UNKNOWN")
                self.assertIsNone(tasks(result)["b"]["start"])
                self.assertEqual(edges(result)["ab"]["reason"], reason)

    def test_missing_timing_endpoint_is_unknown_and_unrelated_node_is_omitted(self):
        result = analyze_schedule(project([{"id": "unknown"}, task("b", 1), {"id": "irrelevant"}],
                                           [dependency("ab", "unknown", "b")]))
        self.assertEqual(set(tasks(result)), {"unknown", "b"})
        self.assertIn("MISSING_TIMING", tasks(result)["unknown"]["reasons"])
        self.assertEqual(tasks(result)["b"]["status"], "UNKNOWN")

    def test_gate_false_and_unknown_preserve_required_dependency(self):
        for state, status in ((False, "BLOCKED"), (None, "UNKNOWN"), (True, "SCHEDULED")):
            with self.subTest(state=state):
                result = analyze_schedule(project([task("a", 2), task("b", 1), task("c", 1)],
                    [dependency("ab", "a", "b", gate={"op": "literal", "value": state}),
                     dependency("bc", "b", "c")]))
                self.assertEqual(tasks(result)["b"]["status"], status)
                self.assertEqual(tasks(result)["c"]["status"], status)
                if state is not True:
                    self.assertIsNone(tasks(result)["b"]["start"])
                    self.assertEqual(edges(result)["ab"]["reason"], "GATE_FALSE" if state is False else "GATE_UNKNOWN")

    def test_gate_uses_declared_parameters_and_not_duration_override(self):
        a = task("a", 2)
        a["parameters"] = {"observed": {"type": "number", "unit": "s", "value": 2}}
        gate = {"op": "gte", "left": {"artifact_id": "a", "parameter": "observed"},
                "right": {"type": "number", "unit": "s", "value": 5}}
        result = analyze_schedule(project([a, task("b", 1)], [dependency("ab", "a", "b", gate=gate)]),
                                  {"duration_overrides": {"a": {"value": 8, "unit": "s"}}})
        self.assertEqual(tasks(result)["a"]["finish"], 8)
        self.assertEqual(tasks(result)["b"]["status"], "BLOCKED")

    def test_stale_or_missing_pins_block_instead_of_using_unverified_times(self):
        for revision in (None, True, 0, 2):
            with self.subTest(revision=revision):
                result = analyze_schedule(project([task("a", 2), task("b", 1)],
                    [dependency("ab", "a", "b", source_revision=revision)]))
                self.assertEqual(tasks(result)["b"]["status"], "BLOCKED")
                self.assertEqual(edges(result)["ab"]["reason"], "STALE_REVISION")

    def test_scc_cycles_only_and_their_descendants_blocked(self):
        p = project([task(x, 1) for x in "abcdef"],
                    [dependency("ab", "a", "b"), dependency("ba", "b", "a"),
                     dependency("bc", "b", "c"), dependency("cd", "c", "d"),
                     dependency("ee", "e", "e")])
        result = analyze_schedule(p)
        self.assertEqual({k: v["status"] for k, v in tasks(result).items()},
                         {"a": "CYCLE", "b": "CYCLE", "c": "BLOCKED", "d": "BLOCKED", "e": "CYCLE", "f": "SCHEDULED"})
        self.assertEqual(edges(result)["bc"]["reason"], "PREDECESSOR_CYCLE")
        self.assertIsNone(result["makespan"])

    def test_semantic_cycles_and_containment_do_not_create_temporal_edges(self):
        a, b = task("a", 2), task("b", 3)
        b["parent_id"] = "a"
        ab, ba = dependency("ab", "a", "b"), dependency("ba", "b", "a")
        del ab["metadata"]["timing"]
        del ba["metadata"]["timing"]
        result = analyze_schedule(project([a, b], [ab, ba]))
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(result["makespan"], 3)
        self.assertEqual(result["relations"], [])
        self.assertEqual(tasks(result)["b"]["start"], 0)

    def test_scenario_is_pure_including_null_override(self):
        p = project([task("a", 2, "min", source_ref="evidence:1"), task("b", 4)],
                    [dependency("ab", "a", "b")])
        request = {"duration_overrides": {"a": {"value": None, "unit": "s"}}}
        before, original = deepcopy(p), deepcopy(request)
        result = analyze_schedule(p, request)
        self.assertEqual(p, before)
        self.assertEqual(request, original)
        self.assertEqual(tasks(result)["a"]["status"], "UNKNOWN")
        self.assertEqual(result, analyze_schedule(p, request))
        result["scenario"]["duration_overrides"]["a"]["value"] = 42
        self.assertEqual(request, original)
        self.assertEqual(analyze_schedule(p)["makespan"], 124)

    def test_empty_and_null_timing_are_backward_compatible(self):
        p = project([{"id": "a", "metadata": {"timing": None}}])
        result = analyze_schedule(p)
        self.assertEqual(result["status"], "EMPTY")
        self.assertIsNone(result["makespan"])
        self.assertEqual(result["tasks"], [])

    def test_long_dag_is_bounded_without_recursion_and_cumulative_correct(self):
        p = project([task(str(i), 1) for i in range(500)],
                    [dependency(str(i), str(i - 1), str(i)) for i in range(1, 500)])
        result = analyze_schedule(p)
        self.assertEqual(result["makespan"], 500)
        self.assertEqual(tasks(result)["499"]["start"], 499)

    def test_arithmetic_overflow_diagnosed_without_nonfinite_output(self):
        for p in (project([task("a", 1e308, release=1e308)]),
                  project([task("a", 1e308), task("b", 1)], [dependency("ab", "a", "b", lag=1e308)])):
            with self.subTest(p=p):
                result = analyze_schedule(p)
                self.assertEqual(result["status"], "PARTIAL")
                self.assertIn("TIMING_OVERFLOW", {i["code"] for i in result["diagnostics"]})
                self.assertTrue(any(t["status"] == "BLOCKED" for t in result["tasks"]))
                json.dumps(result, allow_nan=False)

    def test_extreme_negative_lower_bound_is_nonbinding_not_overflow(self):
        # SF gives startB >= -2e308, weaker than startB >= 0. Every actual
        # scheduled instant is representable despite this intermediate bound.
        p = project([task("a", 0), task("b", 1e308)],
                    [dependency("ab", "a", "b", "SF", lag=-1e308)])
        result = analyze_schedule(p)
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(tasks(result)["b"]["start"], 0)
        self.assertEqual(tasks(result)["b"]["finish"], 1e308)
        self.assertEqual(tasks(result)["b"]["drivers"], [])
        self.assertFalse(any(i["code"] == "TIMING_OVERFLOW" for i in result["diagnostics"]))
        json.dumps(result, allow_nan=False)


class TemporalValidationTests(unittest.TestCase):
    def test_malformed_timing_fields_are_diagnosed_without_exceptions(self):
        values = (True, "3", [], {}, float("inf"), float("nan"), 10 ** 1000, -1)
        for field in ("duration", "release", "deadline", "unit", "description", "source_ref"):
            for value in values:
                if field in ("description", "source_ref") and isinstance(value, str):
                    continue
                p = project([task("a")])
                p["artifacts"][0]["metadata"]["timing"][field] = value
                with self.subTest(field=field, value_type=type(value).__name__):
                    self.assertTrue(validate_timing(p))
                    self.assertEqual(analyze_schedule(p)["status"], "INVALID")
        for value in ([], "bad", True, 3):
            p = project([task("a")])
            p["artifacts"][0]["metadata"]["timing"] = value
            self.assertIn("TIMING_TYPE", {i["code"] for i in validate_timing(p)})

    def test_lag_negative_allowed_but_bool_nan_huge_and_invalid_kinds_rejected(self):
        for field, values in (("lag", [True, "3", {}, 10 ** 1000, float("inf")]),
                              ("kind", [None, "fs", [], {}, 3]), ("unit", [None, "day", [], 3])):
            for value in values:
                p = project([task("a"), task("b")], [dependency("ab", "a", "b")])
                p["relations"][0]["metadata"]["timing"][field] = value
                with self.subTest(field=field, value_type=type(value).__name__):
                    self.assertTrue(validate_timing(p))
                    self.assertEqual(analyze_schedule(p)["status"], "INVALID")
        self.assertEqual(validate_timing(project([task("a"), task("b")], [dependency("ab", "a", "b", lag=-3)])), [])

    def test_conversion_overflow_is_invalid_at_validation(self):
        p = project([task("a", 1e308, "h")])
        self.assertIn("TIMING_OVERFLOW", {i["code"] for i in validate_timing(p)})
        self.assertEqual(analyze_schedule(p)["status"], "INVALID")

    def test_invalid_request_and_override_targets_values_units(self):
        p = project([task("a"), {"id": "no-timing"}])
        requests = [[], True, "bad", {"duration_overrides": None}, {"duration_overrides": []},
                    {"duration_overrides": {"missing": {"value": 2, "unit": "s"}}},
                    {"duration_overrides": {"no-timing": {"value": 2, "unit": "s"}}}]
        for override in (None, [], {"value": 3}, {"unit": "s"}, {"value": -1, "unit": "s"},
                         {"value": True, "unit": "s"}, {"value": 10 ** 1000, "unit": "s"},
                         {"value": 1e308, "unit": "h"}, {"value": 3, "unit": []}):
            requests.append({"duration_overrides": {"a": override}})
        for request in requests:
            with self.subTest(request_type=type(request).__name__):
                result = analyze_schedule(p, request)
                self.assertEqual(result["status"], "INVALID")
                self.assertTrue(result["diagnostics"])

    def test_defaults_unknown_duration_and_zero_release_and_lag(self):
        a = task("a")
        del a["metadata"]["timing"]["duration"]
        edge = dependency("ab", "a", "b", "SS")
        del edge["metadata"]["timing"]["lag"]
        result = analyze_schedule(project([a, task("b", 1)], [edge]))
        self.assertEqual(tasks(result)["a"]["start"], 0)
        self.assertIsNone(tasks(result)["a"]["duration"])
        self.assertEqual(tasks(result)["b"]["finish"], 1)

    def test_structural_invalidity_limits_and_cycles_in_json(self):
        for value in (None, [], "bad", True, {"artifacts": {}}, {"relations": "bad"}, {"artifacts": [True]}):
            self.assertTrue(validate_timing(value))
            self.assertEqual(analyze_schedule(value)["status"], "INVALID")
        self.assertTrue(validate_timing({"artifacts": [{}] * 501}))
        self.assertTrue(validate_timing({"relations": [{}] * 2001}))
        p = project([task("a")], [dependency("missing-target", "a", "missing")])
        self.assertIn("TIMING_ENDPOINT", {i["code"] for i in validate_timing(p)})
        recursive = {}
        recursive["loop"] = recursive
        self.assertEqual(analyze_schedule(recursive)["status"], "INVALID")

    def test_schema_is_valid_json_with_task_relation_and_scenario_definitions(self):
        schema = json.loads((Path(__file__).resolve().parents[1] / "specs" / "timing.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["$defs"]["relation"]["properties"]["kind"]["enum"], ["FS", "SS", "FF", "SF"])
        self.assertIn("scenario", schema["$defs"])


if __name__ == "__main__":
    unittest.main()
