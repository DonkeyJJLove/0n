from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.help_mission import HelpMission, HelpMissionError, PHASES, compile_build_program, compile_help_program, driver
from lion_studio.workspace_db import connect_workspace


class HelpMissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)
        self.clock = datetime(2026, 10, 19, 14, 0, tzinfo=timezone.utc)
        self.mission = HelpMission(self.workspace, now_fn=lambda: self.clock.isoformat())
        self.generation = {"id": "help-generation-1", "mission_id": "help-mission-1", "epoch": 1,
                           "context_digest": "a" * 64, "criteria_digest": "b" * 64,
                           "reference": {"kind": "ui_component", "identity_ref": "studio:scene", "revision": 1},
                           "budget": {"max_seconds": 120, "max_attempts": 1, "max_tokens": 8000}}
        self.program = self.mission.register(self.generation)

    def activate(self):
        return self.mission.activate(self.generation["id"], 1, self.program["canonical_source_digest"], "EXPLICIT_HELP_GENERATE")

    @staticmethod
    def passed(value=None):
        return {"state": "PASS", "evidence": {"complete": True, "basis": "DETERMINISTIC_SERVICE_READBACK"}, "result": value}

    def phase(self, name, callback=None, mission=None):
        return (mission or self.mission).run_phase(self.generation["id"], name, callback or (lambda: self.passed()), 1)

    def test_both_dialects_bind_identical_real_contracts_and_exact_bytes(self):
        p = self.program
        self.assertEqual(p["semantic_equivalence"], "PASS")
        self.assertEqual(len(p["phase_contracts"]), 4)
        self.assertEqual(p["canonical_source_digest"], sha256(p["canonical_source"].encode()).hexdigest())
        self.assertEqual(p["panel_source_digest"], sha256(p["panel_source"].encode()).hexdigest())
        self.assertEqual(p["preflight"]["mission_readiness"], "WAITING_FOR_CAPABILITIES")
        self.assertFalse(p["remote_runtime"]["registered"])
        self.assertNotIn("MATERIAL_RUNTIME=DOCKER", p["panel_source"])
        changed = deepcopy(self.generation)
        changed["budget"]["max_attempts"] = 2
        self.assertNotEqual(p["canonical_source_digest"], compile_help_program(changed)["canonical_source_digest"])
        def strict_json(value):
            if type(value) is dict:
                self.assertTrue(all(type(k) is str for k in value))
                for item in value.values(): strict_json(item)
            elif type(value) is list:
                for item in value: strict_json(item)
            else:
                self.assertIn(type(value), {str, int, float, bool, type(None)})
        strict_json(p)
        self.assertEqual(p, json.loads(json.dumps(p)))

    def test_register_is_paused_and_source_substitution_never_launches(self):
        self.assertEqual(self.mission.snapshot(self.generation["id"])["driver"]["state"], "BOOTSTRAP_PAUSED")
        self.assertEqual(self.mission.snapshot(self.generation["id"])["attempts"], [])
        with self.assertRaisesRegex(HelpMissionError, "SOURCE_DIGEST_MISMATCH"):
            self.mission.activate(self.generation["id"], 1, self.generation["context_digest"], "EXPLICIT_HELP_GENERATE")
        with self.assertRaisesRegex(HelpMissionError, "EXPLICIT_GENERATE"):
            self.mission.activate(self.generation["id"], 1, self.program["canonical_source_digest"], "MODEL_OUTPUT")
        with self.assertRaisesRegex(HelpMissionError, "NOT_ACTIVATED"):
            self.phase("BIND_CONTEXT")

    def test_phase_order_completion_and_callback_idempotence(self):
        self.activate()
        calls = []
        with self.assertRaisesRegex(HelpMissionError, "PREDECESSOR"):
            self.phase("PUBLISH_DESCRIPTION", lambda: calls.append("wrong"))
        for p in PHASES:
            self.phase(p.phase_id, lambda p=p: (calls.append(p.phase_id) or self.passed(p.phase_id)))
        self.phase("SAAS_CANDIDATE", lambda: calls.append("duplicate-send"))
        snapshot = self.mission.snapshot(self.generation["id"])
        self.assertEqual(calls, [p.phase_id for p in PHASES])
        self.assertEqual(snapshot["driver"]["state"], "COMPLETE")
        self.assertEqual(len(snapshot["attempts"]), 4)
        self.assertIsNone(snapshot["driver"]["lease_owner"])

    def test_pending_saas_reconciles_after_restart_without_second_send(self):
        self.activate()
        self.phase("BIND_CONTEXT")
        calls = []
        pending = {"state": "WAITING", "evidence": {"invocation_id": "bound-invocation"}, "result": None}
        self.phase("SAAS_CANDIDATE", lambda: (calls.append("send") or pending))
        restarted = HelpMission(self.workspace, now_fn=lambda: self.clock.isoformat())
        result = self.phase("SAAS_CANDIDATE", lambda: calls.append("resend"), restarted)
        self.assertTrue(result["idempotent"])
        restarted.reconcile_phase(self.generation["id"], "SAAS_CANDIDATE", self.passed({"invocation_id": "bound-invocation"}), 1)
        self.phase("CONFRONT_CANDIDATE", mission=restarted)
        self.phase("PUBLISH_DESCRIPTION", mission=restarted)
        self.assertEqual(calls, ["send"])
        self.assertEqual(restarted.snapshot(self.generation["id"])["driver"]["state"], "COMPLETE")

    def test_unknown_effect_preserves_attempt_and_demands_readback(self):
        self.activate()
        self.phase("BIND_CONTEXT")
        calls = []
        def effect_then_disconnect():
            calls.append("effect")
            raise ConnectionError("lost after submit")
        with self.assertRaises(ConnectionError):
            self.phase("SAAS_CANDIDATE", effect_then_disconnect)
        restarted = HelpMission(self.workspace, now_fn=lambda: self.clock.isoformat())
        with self.assertRaisesRegex(HelpMissionError, "UNKNOWN_OUTCOME"):
            self.phase("SAAS_CANDIDATE", lambda: calls.append("unsafe-retry"), restarted)
        restarted.reconcile_phase(self.generation["id"], "SAAS_CANDIDATE", self.passed("observed-response"), 1)
        self.assertEqual(calls, ["effect"])
        self.assertEqual(len(restarted.snapshot(self.generation["id"])["attempts"]), 2)

    def test_no_callback_or_claim_of_pass_without_service_evidence(self):
        self.activate()
        with self.assertRaisesRegex(HelpMissionError, "HANDLER_NOT_REGISTERED"):
            self.phase("BIND_CONTEXT", "not a provider")
        with self.assertRaisesRegex(HelpMissionError, "COMPLETION_NOT_RECONCILED"):
            self.phase("BIND_CONTEXT", lambda: {"state": "PASS", "evidence": {"complete": "true"}})
        self.assertEqual(self.mission.snapshot(self.generation["id"])["driver"]["state"], "WAITING")

    def test_negative_confrontation_retains_counterexample_and_blocks_publish(self):
        self.activate()
        self.phase("BIND_CONTEXT")
        self.phase("SAAS_CANDIDATE")
        failed = {"state": "FAIL", "reason": "Descriptor is not execution evidence", "evidence": {"counterexample": "No invocation/receipt"}}
        self.phase("CONFRONT_CANDIDATE", lambda: failed)
        with self.assertRaisesRegex(HelpMissionError, "PREDECESSOR"):
            self.phase("PUBLISH_DESCRIPTION")
        snap = self.mission.snapshot(self.generation["id"])
        self.assertEqual(snap["phases"][2]["result"]["evidence"]["counterexample"], "No invocation/receipt")
        self.assertEqual(snap["driver"]["state"], "FAILED")

    def test_retired_epoch_and_time_budget_fence_late_readback(self):
        self.activate()
        self.phase("BIND_CONTEXT")
        self.mission.retire(self.generation["id"], 1)
        with self.assertRaisesRegex(HelpMissionError, "EPOCH_RETIRED_OR_STALE"):
            self.phase("SAAS_CANDIDATE")
        with self.assertRaisesRegex(HelpMissionError, "EPOCH_RETIRED_OR_STALE"):
            self.mission.reconcile_phase(self.generation["id"], "BIND_CONTEXT", self.passed(), 1)
        fresh = {**self.generation, "id": "help-fresh", "mission_id": "help-fresh-mission"}
        program = self.mission.register(fresh)
        self.mission.activate(fresh["id"], 1, program["canonical_source_digest"], "EXPLICIT_HELP_GENERATE")
        self.clock += timedelta(seconds=121)
        with self.assertRaisesRegex(HelpMissionError, "TIME_BUDGET"):
            self.mission.run_phase(fresh["id"], "BIND_CONTEXT", lambda: self.passed(), 1)

    def test_registration_crash_gap_repairs_driver_without_replacing_program(self):
        with connect_workspace(self.workspace) as db:
            db.execute("DELETE FROM mission_execution_drivers WHERE mission_id=?", (self.program["execution_id"],))
        restored = self.mission.register(self.generation)
        self.assertEqual(restored["binding_digest"], self.program["binding_digest"])
        self.assertEqual(self.mission.snapshot(self.generation["id"])["driver"]["state"], "BOOTSTRAP_PAUSED")
        changed = {**self.generation, "criteria_digest": "c" * 64}
        with self.assertRaisesRegex(HelpMissionError, "REGISTRATION_CONFLICT"):
            self.mission.register(changed)

    def test_crash_after_canonical_finish_closes_by_readback_without_replay(self):
        self.activate()
        self.phase("BIND_CONTEXT")
        original = driver.observe_gate
        with patch.object(driver, "observe_gate", side_effect=RuntimeError("crash after finish commit")):
            with self.assertRaisesRegex(RuntimeError, "crash after"):
                self.phase("SAAS_CANDIDATE", lambda: self.passed("effect already observed"))
        self.assertIsNotNone(original)
        restarted = HelpMission(self.workspace, now_fn=lambda: self.clock.isoformat())
        restarted.reconcile_phase(self.generation["id"], "SAAS_CANDIDATE", self.passed("independent same invocation readback"), 1)
        self.assertEqual(len(restarted.snapshot(self.generation["id"])["attempts"]), 2)

    def test_callback_can_use_separate_workspace_transaction(self):
        self.activate()
        def writer():
            with connect_workspace(self.workspace) as db:
                db.execute("CREATE TABLE deterministic_test(value TEXT)")
                db.execute("INSERT INTO deterministic_test VALUES('observed')")
            return self.passed()
        self.phase("BIND_CONTEXT", writer)
        with connect_workspace(self.workspace) as db:
            self.assertEqual(db.execute("SELECT value FROM deterministic_test").fetchone()[0], "observed")

    def test_malformed_binding_cannot_inject_source_or_change_epoch(self):
        for field, value in [("id", "bad\nPHASE_9=evil"), ("epoch", True), ("context_digest", "not-a-hash")]:
            with self.subTest(field=field), self.assertRaises(HelpMissionError):
                compile_help_program({**self.generation, field: value})

    def test_finite_build_blueprint_is_compiled_but_never_retrospectively_activated(self):
        result = compile_build_program({**self.generation, "id": "help-capability-build", "mission_id": "help-capability-build-mission"})
        self.assertEqual(result["semantic_equivalence"], "PASS")
        self.assertEqual(len(result["phase_contracts"]), 6)
        self.assertEqual(result["activation"], "DECLARED_NOT_ACTIVATED")
        self.assertEqual(result["execution"], "NOT_EXECUTED_BY_THIS_LPCL")
        self.assertEqual(result["preflight"]["bound_count"], 0)
        self.assertEqual(result["preflight"]["mission_readiness"], "WAITING_FOR_CAPABILITIES")
        self.assertNotIn("deployment", result["canonical_source"].lower())

    def test_same_logical_mission_has_distinct_fenced_generation_executions(self):
        self.activate()
        for phase in PHASES:
            self.phase(phase.phase_id)
        successor = {**self.generation, "id": "help-generation-2", "predecessor_id": self.generation["id"],
                     "deadline_unix": (self.clock + timedelta(seconds=120)).timestamp()}
        program = self.mission.register(successor)
        self.assertEqual(program["mission_id"], self.program["mission_id"])
        self.assertNotEqual(program["execution_id"], self.program["execution_id"])
        self.assertEqual(program["compilation"]["run_id"], program["execution_id"])
        self.assertTrue(all(p["mission_id"] == self.generation["mission_id"] for p in program["phase_contracts"]))
        with self.assertRaisesRegex(HelpMissionError, "NOT_ACTIVATED"):
            self.mission.run_phase(successor["id"], "BIND_CONTEXT", lambda: self.passed(), 1)
        self.mission.activate(successor["id"], 1, program["canonical_source_digest"], "EXPLICIT_HELP_GENERATE")
        self.mission.run_phase(successor["id"], "BIND_CONTEXT", lambda: self.passed(), 1)
        self.clock += timedelta(seconds=121)
        with self.assertRaisesRegex(HelpMissionError, "TIME_BUDGET"):
            self.mission.run_phase(successor["id"], "SAAS_CANDIDATE", lambda: self.passed(), 1)
        self.assertEqual(self.mission.snapshot(self.generation["id"])["driver"]["state"], "COMPLETE")
        self.assertEqual(len(self.mission.snapshot(self.generation["id"])["attempts"]), 4)

    def test_crash_after_result_journal_repairs_checkpoint_without_callback_replay(self):
        self.activate()
        calls = []
        with patch.object(driver, "finish_attempt", side_effect=RuntimeError("checkpoint unavailable")):
            with self.assertRaisesRegex(RuntimeError, "checkpoint unavailable"):
                self.phase("BIND_CONTEXT", lambda: (calls.append("read") or self.passed("observed")))
        restarted = HelpMission(self.workspace, now_fn=lambda: self.clock.isoformat())
        result = self.phase("BIND_CONTEXT", lambda: calls.append("replay"), restarted)
        self.assertTrue(result["idempotent"])
        self.assertEqual(calls, ["read"])
        self.assertEqual(restarted.snapshot(self.generation["id"])["attempts"][0]["state"], "PASS")

    def test_stale_waiting_callback_cannot_downgrade_successful_readback(self):
        self.activate()
        self.phase("BIND_CONTEXT")
        self.phase("SAAS_CANDIDATE", lambda: {"state": "WAITING", "evidence": {}, "result": None})
        self.mission.reconcile_phase(self.generation["id"], "SAAS_CANDIDATE", self.passed("responded"), 1)
        with connect_workspace(self.workspace) as db:
            attempt = db.execute("SELECT attempt_id FROM mission_phase_attempts WHERE mission_id=? AND phase_id='SAAS_CANDIDATE'", (self.program["execution_id"],)).fetchone()
            result = self.mission._finish(db, self.program, "SAAS_CANDIDATE", attempt[0], {"state": "WAITING", "evidence": {}, "result": None})
        self.assertEqual(result["state"], "PASS")
        self.assertEqual(self.mission.snapshot(self.generation["id"])["attempts"][1]["state"], "PASS")

    def test_callback_returning_after_retirement_cannot_revive_execution(self):
        self.activate()
        def late_callback():
            self.mission.retire(self.generation["id"], 1)
            return self.passed("late response")
        with self.assertRaisesRegex(HelpMissionError, "EPOCH_RETIRED_OR_STALE"):
            self.phase("BIND_CONTEXT", late_callback)
        snapshot = self.mission.snapshot(self.generation["id"])
        self.assertTrue(snapshot["retired"])
        self.assertEqual(snapshot["driver"]["state"], "STOPPED")
        self.assertIsNone(snapshot["phases"][0]["result"])


if __name__ == "__main__":
    unittest.main()
