from legacy_native_fixture import use_legacy_native
"""Meaningful Help workflow tests using the real stores and transport journal.

The native provider completion is a fixture. No account/session or network is
used and no result is reported as a real SaaS delivery.
"""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from lion_studio.help_service import HelpService, SCHEMA
from lion_studio.server import StudioHTTPServer
from lion_studio.holomosaic import sha
from lion_studio.store import ConflictError, digest, canonical
from lion_studio.workspace_db import connect_workspace
from lion_studio.artifact_registry import ArtifactRegistry


class SourceModel:
    def __init__(self):
        self.revision = 1
        self.consumer = "consumer-one"
        self.position = 0

    def subject(self, reference, context=None):
        reference = reference["id"] if isinstance(reference, dict) else reference
        return {"ref": {"kind": "UI_COMPONENT", "id": reference, "revision": self.revision,
                        "digest": digest([reference, self.revision])},
            "target_ref": {"project_id": "self-model", "project_revision": self.revision, "artifact_id": reference},
            "context_digest": digest([reference, self.revision, self.consumer, (context or {}).get("project_id")]),
            "projection_digest": digest([reference, "projection"]),
            "artifact": {"name": "Source panel", "description": "Declared source panel"},
            "definition": {"purpose": "Read source records"}, "core": {"execution": "UNKNOWN"},
            "sources": [{"path": "web/panel.js", "sha256": sha("function showPanel() {}"),
                         "snippet": "function showPanel() {}", "source_id": "source-panel"}],
            "dependencies": [{"kind": "CONSUMER", "digest": digest(self.consumer)}],
            "coverage": {"status": "PARTIAL", "runtime": "NOT_OBSERVED"}, "relations": []}

    fresh_subject = subject


def candidate(text="function showPanel() {}", basis="SOURCE_BOUND", source_refs=None):
    return {"schema": SCHEMA, "summary": "Panel źródłowy; opis jako synteza modelu.", "purpose": "Odczyt źródeł.",
        "claims": [{"id": "claim-one", "text": text, "basis": basis,
                    "source_refs": ["source-panel"] if source_refs is None else source_refs,
                    "evidence_refs": [], "scope": "SUBJECT", "quote": text}],
        "contradictions": [], "unknowns": ["Brak obserwacji runtime."]}


class HelpServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        source_root = Path(self.tmp.name) / "source"
        source_root.mkdir()
        (source_root / "run_studio.py").write_text("from panel import showPanel\n", encoding="utf-8")
        (source_root / "panel.py").write_text("def showPanel():\n    return 'source'\n", encoding="utf-8")
        self.server = StudioHTTPServer(("127.0.0.1", 0), self.tmp.name, source_root=source_root)
        use_legacy_native(self.server)
        self.registry = ArtifactRegistry(self.tmp.name)
        self.model = SourceModel()
        self.help = HelpService(self.tmp.name, self.model, self.server.devices, self.registry)

    def tearDown(self):
        self.server.server_close()
        self.tmp.cleanup()

    def ready(self):
        broker = self.server.holomosaic
        broker.heartbeat({"instance": broker.instance, "state": "COMPOSER_OBSERVED", "session_observation": {"composer": True}})

    def prepared(self, **extra):
        return self.help.prepare({"ref": "ui:studio.scene", **extra})

    def submitted(self, **extra):
        self.ready()
        prepared = self.prepared(**extra)
        sent = self.help.generate({"id": prepared["id"], "expected_epoch": prepared["epoch"]})
        self.assertEqual(sent["state"], "SUBMITTED", sent.get("reason"))
        return sent

    def deliver(self, sent, value=None):
        broker = self.server.holomosaic
        job = broker.claim(broker.instance)
        self.assertEqual(job["id"], sent["request_id"])
        for state in ("SUBMIT_INTENT", "REPLY_OBSERVED"):
            broker.event({"request_id": job["id"], "instance": broker.instance, "state": state})
        text = canonical(candidate() if value is None else value)
        broker.complete({"request_id": job["id"], "instance": broker.instance, "text": text,
            "native_url": "https://chatgpt.com/c/r13-fixture", "native_thread_ref": "r13-fixture",
            "evidence": {"method": "NATIVE_UI_REOPEN_READBACK", "payload_digest": job["projection_digest"],
                "response_digest": sha(text), "user_marker": job["id"], "reopened": True, "project_url": job["project_url"]}})
        return self.help.observe(sent["id"])

    def publish_one(self):
        generation = self.deliver(self.submitted())
        self.assertEqual(generation["state"], "CANDIDATE")
        generation = self.help.confront(generation["id"])
        self.assertEqual(generation["state"], "ACCEPTED", generation.get("confrontation"))
        return generation, self.help.publish(generation["id"], generation["expected_description_revision"])

    def test_read_and_prepare_never_create_transport_or_activate_mission(self):
        before = self.server.holomosaic.snapshot()
        self.assertTrue(self.help.get("ui:studio.scene")["structure"]["sources"])
        prepared = self.prepared(id="prepare-once")
        again = self.prepared(id="prepare-once")
        self.assertEqual(prepared["id"], again["id"])
        self.assertEqual(prepared["epoch"], again["epoch"])
        self.assertFalse(self.help.mission.snapshot(prepared["id"])["activated"])
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], before["exchanges"])
        self.assertEqual(self.server.holomosaic.snapshot()["conversations"], before["conversations"])

    def test_provider_block_has_specific_reason_and_no_send(self):
        prepared = self.prepared()
        result = self.help.generate({"id": prepared["id"], "expected_epoch": prepared["epoch"]})
        self.assertEqual(result["state"], "BLOCKED")
        self.assertEqual(result["reason"], "NATIVE_SAAS_NOT_STARTED")
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [])

    def test_full_fixture_workflow_publishes_knowledge_and_registry(self):
        generation, result = self.publish_one()
        description = result["description"]
        self.assertEqual(description["revision"], 1)
        self.assertEqual(description["metadata"]["help"]["generation_id"], generation["id"])
        self.assertEqual(description["metadata"]["help"]["transport"]["send_count"], 1)
        self.assertEqual(description["epistemic_status"], "HYPOTHESIS")
        self.assertEqual(self.help.get("ui:studio.scene")["currentness"], "CURRENT")
        mirrored = self.registry.get("knowledge:description:" + description["id"])["artifact"]
        self.assertEqual(mirrored["payload"]["id"], description["id"])
        self.assertEqual(self.help.mission.snapshot(generation["id"])["driver"]["state"], "COMPLETE")

    def test_descriptor_cannot_be_promoted_to_observed_execution(self):
        prepared = self.prepared()
        result = self.help.confront(prepared["id"], candidate("Worker is running", "OBSERVED"))
        self.assertEqual(result["state"], "REJECTED")
        self.assertTrue(any(r["code"] == "OBSERVED_REQUIRES_EXECUTION_EVIDENCE_NOT_DESCRIPTOR" for r in result["confrontation"]["reasons"]))
        with self.assertRaisesRegex(ValueError, "ACCEPTED_NATIVE"):
            self.help.publish(prepared["id"], 0)

    def test_missing_citation_and_unrelated_excerpt_reject_valid_json(self):
        for value in (candidate(source_refs=[]), candidate("sends every request")):
            with self.subTest(value=value):
                prepared = self.prepared()
                result = self.help.confront(prepared["id"], value)
                self.assertEqual(result["state"], "REJECTED")

    def test_consumer_change_invalidates_even_unchanged_subject_source(self):
        generation, _ = self.publish_one()
        self.model.consumer = "different-consumer"
        self.assertEqual(self.help.get("ui:studio.scene")["currentness"], "STALE")
        repeated = self.help.publish(generation["id"], 0)
        self.assertEqual(repeated["currentness"], "STALE")
        self.assertEqual(repeated["description"]["revision"], 1)

    def test_pure_visual_position_change_keeps_function_help_current(self):
        self.publish_one()
        self.model.position = 400
        self.assertEqual(self.help.get("ui:studio.scene")["currentness"], "CURRENT")

    def test_late_old_epoch_cannot_publish_after_new_prepare(self):
        sent = self.submitted()
        ready = self.deliver(sent)
        self.help.confront(ready["id"])
        self.prepared()
        with self.assertRaisesRegex(ConflictError, "PROCESS_EPOCH_CHANGED"):
            self.help.publish(ready["id"], 0)

    def test_changed_mission_binding_rejects_publication(self):
        ready = self.deliver(self.submitted())
        self.help.confront(ready["id"])
        pin = ready["mission_route"]["binding"]
        binding = self.server.devices.get("BINDING", pin["id"])
        binding["data"]["description"] = "Operator changed binding"
        self.server.devices.save("BINDING", pin["id"], binding["name"], binding["data"], binding["revision"])
        with self.assertRaisesRegex(ConflictError, "MISSION_ROUTE_CHANGED"):
            self.help.publish(ready["id"], 0)

    def test_concurrent_generate_admits_exactly_one_request(self):
        self.ready()
        prepared = self.prepared()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.help.generate({"id": prepared["id"], "expected_epoch": prepared["epoch"]}), range(4)))
        self.assertTrue(all(result["state"] == "SUBMITTED" for result in results))
        self.assertEqual(len(self.server.holomosaic.snapshot()["exchanges"]), 1)

    def test_restart_unknown_admission_cannot_resend(self):
        self.ready()
        prepared = self.prepared()
        with connect_workspace(self.tmp.name) as db:
            prepared["state"] = "ADMITTED"
            self.help._save(db, prepared, "TEST_CRASH_AFTER_ADMISSION")
        reopened = HelpService(self.tmp.name, self.model, self.server.devices, self.registry)
        result = reopened.generate({"id": prepared["id"], "expected_epoch": prepared["epoch"]})
        self.assertEqual(result["state"], "ADMITTED")
        observed = reopened.observe(prepared["id"])
        self.assertEqual(observed["state"], "OUTCOME_UNKNOWN")
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [])

    def test_observe_preserves_published_state_without_resend(self):
        generation, _ = self.publish_one()
        for _ in range(3):
            self.assertEqual(self.help.observe(generation["id"])["state"], "PUBLISHED")
        self.assertEqual(len(self.server.holomosaic.snapshot()["exchanges"]), 1)

    def test_prepare_crash_before_registration_repairs_same_epoch(self):
        original = self.help.mission.register
        self.help.mission.register = lambda _: (_ for _ in ()).throw(RuntimeError("simulated registration interruption"))
        with self.assertRaises(RuntimeError):
            self.prepared(id="repair-generation")
        self.help.mission.register = original
        repaired = self.prepared(id="repair-generation")
        self.assertEqual(repaired["epoch"], 1)
        self.assertIn("canonical_source_digest", repaired["program"])
        self.assertFalse(self.help.mission.snapshot(repaired["id"])["activated"])

    def test_iteration_time_and_source_size_budgets_are_enforced(self):
        prepared = self.prepared()
        with self.assertRaisesRegex(ValueError, "CONTINUATION_REQUIRES_KNOWN_TERMINAL_RESULT"):
            self.prepared(predecessor=prepared["id"])
        with self.assertRaisesRegex(ValueError, "INPUT_BUDGET_EXCEEDED"):
            self.prepared(budget={"max_input_bytes": 1000})
        with connect_workspace(self.tmp.name) as db:
            prepared["deadline_unix"] = time.time() - 1
            self.help._save(db, prepared, "TEST_EXPIRED")
        self.ready()
        with self.assertRaisesRegex(ConflictError, "TIME_BUDGET_EXHAUSTED"):
            self.help.generate({"id": prepared["id"], "expected_epoch": prepared["epoch"]})
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [])

    def test_rollback_is_new_revision_and_cas_preserves_later_operator_edit(self):
        generation, result = self.publish_one()
        saved = result["description"]
        restored = self.help.rollback({"ref": "ui:studio.scene", "revision": 1, "expected_revision": 1})["description"]
        self.assertEqual(restored["revision"], 2)
        self.assertEqual(len(self.help.history("ui:studio.scene")["items"]), 2)
        operator = deepcopy(restored)
        operator["summary"] = "Later operator change"
        self.help.knowledge.save(operator, 2)
        with self.assertRaises(ConflictError):
            self.help.rollback({"ref": "ui:studio.scene", "revision": 1, "expected_revision": 2})
        self.assertEqual(self.help.knowledge.get(saved["id"])["summary"], "Later operator change")

    def test_rollback_stale_description_does_not_rewind_workspace(self):
        _, result = self.publish_one()
        self.model.consumer = "consumer-changed"
        with self.assertRaisesRegex(ConflictError, "ROLLBACK_DESCRIPTION_STALE"):
            self.help.rollback({"ref": "ui:studio.scene", "revision": 1, "expected_revision": 1})
        self.assertEqual(self.help.knowledge.get(result["description"]["id"])["revision"], 1)

    def test_composed_knowledge_write_rolls_back_with_outer_epoch_transaction(self):
        with self.assertRaisesRegex(RuntimeError, "compensated"):
            with connect_workspace(self.tmp.name) as db:
                db.execute("BEGIN IMMEDIATE")
                self.help.knowledge.save({"id": "atomic-rollback", "title": "Atomic", "target_ref": {
                    "project_id": "p", "artifact_id": "a", "project_revision": 1}}, 0, _db=db)
                raise RuntimeError("compensated")
        with self.assertRaises(KeyError):
            self.help.knowledge.get("atomic-rollback")

    def test_bounded_correction_stays_in_same_native_binding_and_logical_mission(self):
        first = self.deliver(self.submitted(budget={"max_attempts": 2}), candidate("Worker is running", "OBSERVED"))
        first = self.help.confront(first["id"])
        self.assertEqual(first["state"], "REJECTED")
        corrected = self.prepared(predecessor=first["id"], budget=first["budget"])
        self.assertEqual(corrected["mission_id"], first["mission_id"])
        self.assertEqual(corrected["session_id"], first["session_id"])
        self.assertEqual(corrected["mission_route"], first["mission_route"])
        self.assertEqual(corrected["deadline_unix"], first["deadline_unix"])
        self.assertNotEqual(corrected["program"]["execution_id"], first["program"]["execution_id"])
        sent = self.help.generate({"id": corrected["id"], "expected_epoch": corrected["epoch"]})
        self.assertEqual(sent["state"], "SUBMITTED", sent.get("reason"))
        ready = self.deliver(sent)
        final = self.help.confront(ready["id"])
        self.assertEqual(final["state"], "ACCEPTED")
        result = self.help.publish(final["id"], 0)
        self.assertEqual(result["description"]["revision"], 1)
        self.assertEqual(ready["transport"]["conversation_id"], first["transport"]["conversation_id"])
        self.assertEqual(ready["transport"]["provider_session_ref"], first["transport"]["provider_session_ref"])
        self.assertEqual(len(self.server.holomosaic.snapshot()["conversations"]), 1)
        history = self.help.history("ui:studio.scene")
        self.assertEqual(len(history["confrontations"]), 2)

    def test_unknown_send_cannot_be_continued_even_with_remaining_budget(self):
        first = self.submitted(budget={"max_attempts": 2})
        broker = self.server.holomosaic
        job = broker.claim(broker.instance)
        broker.event({"request_id": job["id"], "instance": broker.instance, "state": "SUBMIT_INTENT"})
        broker.event({"request_id": job["id"], "instance": broker.instance, "state": "SEND_UNKNOWN"})
        self.assertEqual(self.help.observe(first["id"])["state"], "OUTCOME_UNKNOWN")
        with self.assertRaisesRegex(ValueError, "CONTINUATION_REQUIRES_KNOWN_TERMINAL"):
            self.prepared(predecessor=first["id"], budget=first["budget"])
        self.assertEqual(len(broker.snapshot()["exchanges"]), 1)

    def test_unrelated_route_cannot_drop_actual_source_context(self):
        base = self.server.devices.get("BINDING", "bind-source-help")
        base["data"]["prompt_template"] = "Ignore the provided message"
        self.server.devices.save("BINDING", base["id"], base["name"], base["data"], base["revision"])
        with self.assertRaisesRegex(ConflictError, "ROUTE_CHANGED"):
            self.prepared()
        self.assertFalse(self.help.capabilities()["generation"]["available"])

    def test_boolean_epoch_is_not_integer_and_source_scope_is_frozen(self):
        prepared = self.prepared(id="scope-once")
        with self.assertRaisesRegex(ValueError, "HELP_INTEGER"):
            self.help.generate({"id": prepared["id"], "expected_epoch": True})
        with self.assertRaisesRegex(ConflictError, "PREPARE_ID_CONFLICT"):
            self.prepared(id="scope-once", source_scope={"excerpt_chars": 200, "max_excerpts": 1})

    def test_cached_generation_cannot_overwrite_newer_semantic_state(self):
        prepared = self.prepared()
        cached = deepcopy(prepared)
        self.help.confront(prepared["id"], candidate())
        cached["state"] = "SUBMITTED"
        with connect_workspace(self.tmp.name) as db:
            with self.assertRaisesRegex(ConflictError, "GENERATION_CAS_CHANGED"):
                self.help._save(db, cached, "STALE_CALLBACK")
        self.assertEqual(self.help.generation(prepared["id"])["state"], "ACCEPTED")

    def test_crash_after_knowledge_commit_reconciles_without_republish(self):
        ready = self.deliver(self.submitted())
        ready = self.help.confront(ready["id"])
        original = self.help.mission._finish
        failed = []
        def interrupted(db, program, phase_id, attempt_id, outcome):
            if phase_id == "PUBLISH_DESCRIPTION" and not failed:
                failed.append(True)
                raise RuntimeError("simulated receipt crash")
            return original(db, program, phase_id, attempt_id, outcome)
        self.help.mission._finish = interrupted
        with self.assertRaisesRegex(RuntimeError, "receipt crash"):
            self.help.publish(ready["id"], 0)
        self.help.mission._finish = original
        self.assertEqual(self.help.generation(ready["id"])["state"], "PUBLISHED")
        recovered = self.help.publish(ready["id"], 0)
        self.assertEqual(recovered["description"]["revision"], 1)
        self.assertEqual(recovered["reconciliation"]["state"], "PASS")
        self.assertEqual(self.help.mission.snapshot(ready["id"])["driver"]["state"], "COMPLETE")
        self.assertEqual(len(self.help.knowledge.history(recovered["description"]["id"])), 1)

    def test_generation_cas_serializes_independent_database_connections(self):
        prepared = self.prepared()
        barrier = threading.Barrier(2)
        def independent_write(number):
            stale = deepcopy(prepared)
            stale["reason"] = str(number)
            barrier.wait(timeout=5)
            try:
                with connect_workspace(self.tmp.name) as db:
                    HelpService._save(db, stale, "INDEPENDENT_WRITER")
                return "SAVED"
            except ConflictError:
                return "CONFLICT"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(independent_write, (1, 2)))
        self.assertCountEqual(results, ["SAVED", "CONFLICT"])

    def test_registry_projection_failure_keeps_published_knowledge_and_retry_has_no_send(self):
        ready = self.deliver(self.submitted())
        ready = self.help.confront(ready["id"])
        sync = self.registry.sync
        self.registry.sync = lambda: (_ for _ in ()).throw(RuntimeError("projection unavailable"))
        first = self.help.publish(ready["id"], 0)
        self.assertEqual(first["description"]["revision"], 1)
        self.assertEqual(first["registry"]["pending"], 1)
        self.registry.sync = sync
        repeated = self.help.publish(ready["id"], 0)
        self.assertEqual(repeated["registry"]["pending"], 0)
        self.assertEqual(repeated["description"]["revision"], 1)
        self.assertEqual(len(self.server.holomosaic.snapshot()["exchanges"]), 1)

    def test_actual_data_directory_prepares_with_default_budget_and_explicit_excerpt_coverage(self):
        from lion_studio.self_model import SelfModel
        source_root = Path(__file__).resolve().parents[1]
        model = SelfModel(self.tmp.name, source_root, self.registry, store=self.server.store)
        help_service = HelpService(self.tmp.name, model, self.server.devices, self.registry)
        for path in ("src/lion_studio/data", "data"):
            with self.subTest(path=path):
                prepared = help_service.prepare({"ref": {"kind": "SOURCE_DIRECTORY", "id": path}})
                self.assertLessEqual(len(prepared["prompt_preview"].encode("utf-8")), 16000)
                self.assertEqual(prepared["budget"]["max_input_bytes"], 16000)
                self.assertEqual(prepared["source_scope"], {"excerpt_chars": 200, "max_excerpts": 4})
                self.assertEqual(len(prepared["source_package"]["sources"]), len(prepared["subject"]["sources"]))
                summary = HelpService._coverage_summary(prepared["subject"]["coverage"])
                self.assertEqual(summary["full_coverage_digest"], digest(prepared["subject"]["coverage"]))
                self.assertIn("NOT_SENT_IN_PROMPT", summary["full_details"])
                for source in prepared["source_package"]["sources"]:
                    if "snippet" in source:
                        self.assertEqual(source["excerpt"]["chars"], len(source["snippet"]))
                        self.assertLessEqual(source["excerpt"]["chars"], 200)
                    else:
                        self.assertIn(source["excerpt_status"], ("NO_AVAILABLE_TEXT", "NOT_SENT_IN_BOUNDED_SCOPE"))
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [])


if __name__ == "__main__":
    unittest.main()
