from legacy_native_fixture import use_legacy_native
"""Independent actual loopback API tests for background development missions.

The authenticated browser worker boundary is controlled. These tests exercise
the production HTTP, broker, mission cursor, source owner and registry; they do
not attest to a live ChatGPT account or native Electron rendering.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lion_studio.holomosaic import sha
from lion_studio.server import StudioHTTPServer


class BackgroundMissionsHTTPR16Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lion-r16-http-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / "source"
        self.workspace = self.base / "workspace"
        self.source.mkdir()
        self.original = b'\xef\xbb\xbfdef value():\r\n    return 1\r\n'
        (self.source / "core.py").write_bytes(self.original)
        (self.source / "helper.py").write_text("def helper():\n    return 2\n", encoding="utf-8")
        (self.source / "outside.py").write_text("raise RuntimeError('SOURCE_MUST_NOT_EXECUTE')\n", encoding="utf-8")
        self.before = self.source_snapshot()
        self.open_server()
        self.addCleanup(self.close_server)

    def open_server(self):
        self.server = StudioHTTPServer(("127.0.0.1", 0), self.workspace, source_root=self.source)
        use_legacy_native(self.server)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)
        # A test worker heartbeat supplies an observable provider without
        # launching a native browser or contacting an external service.
        self.server.holomosaic.heartbeat({"instance": self.server.holomosaic.instance,
            "state": "COMPOSER_OBSERVED", "session_observation": {
                "composer": True, "empty": True, "busy": False}})

    def close_server(self):
        if getattr(self, "server", None) is not None:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=10)
            self.server = None

    def source_snapshot(self):
        return {p.relative_to(self.source).as_posix(): p.read_bytes()
                for p in self.source.rglob("*") if p.is_file()}

    def request(self, path, body=None, *, worker=False, auth=True):
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["X-Lion-Broker-Token" if worker else "X-Lion-Token"] = (
                self.server.holomosaic.worker_token if worker else self.server.token)
        request = Request(self.url + path,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None,
            headers=headers)
        try:
            response = urlopen(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def ok(self, path, body=None, **kwargs):
        code, value = self.request(path, body, **kwargs)
        self.assertEqual(code, 200, (path, value))
        return value

    def prepare(self, identifier="independent-core", **changes):
        body = {"id": identifier, "description": "Zaproponuj rozwój funkcji value wraz z weryfikacją.",
            "ref": {"kind": "SOURCE_FILE", "id": "core.py"}, "context": {}}
        body.update(changes)
        return self.ok("/api/development/prepare", body)["run"]

    def start(self, run):
        return self.ok("/api/development/start", {"id": run["id"], "expected_digest": run["digest"]})["run"]

    def get_run(self, identifier):
        return self.ok("/api/development/run?" + urlencode({"id": identifier}))["run"]

    def claim(self):
        return self.ok("/api/holomosaic/worker/claim", {
            "instance": self.server.holomosaic.instance}, worker=True)["job"]

    def worker_event(self, job, state, **fields):
        return self.ok("/api/holomosaic/worker/event", {"instance": self.server.holomosaic.instance,
            "request_id": job["id"], "state": state, **fields}, worker=True)

    def complete(self, job, candidate):
        native = "independent-" + job["id"]
        text = json.dumps(candidate, ensure_ascii=False)
        return self.ok("/api/holomosaic/worker/complete", {
            "instance": self.server.holomosaic.instance, "request_id": job["id"],
            "native_url": "https://chatgpt.com/c/" + native, "native_thread_ref": native,
            "text": text, "evidence": {"method": "NATIVE_UI_REOPEN_READBACK",
                "payload_digest": job["projection_digest"], "response_digest": sha(text),
                "user_marker": job["id"], "reopened": True, "project_url": job["project_url"]}}, worker=True)


    def candidate(self, run, changes=None):
        return {"schema": "lion.branch-development-plan/v1", "title": "Rozwój value",
            "summary": "Plan wybranej gałęzi, bez deklaracji wykonania.", "steps": [{
                "id": "step-value", "title": "Ulepsz value", "description": "Zmień wartość i sprawdź wynik.",
                "target_refs": [run["branch"]["root_id"]], "source_refs": ["core.py"],
                "depends_on": [], "verification": ["value() zwraca 2"]}],
            "unknowns": [], "changes": changes or []}

    def delivered(self, run, candidate=None):
        started = self.start(run)
        self.assertEqual(started["state"], "SUBMITTED", started)
        job = self.claim()
        self.assertIsNotNone(job)
        self.worker_event(job, "SUBMIT_INTENT")
        self.worker_event(job, "REPLY_OBSERVED", native_url="https://chatgpt.com/c/independent-" + job["id"], native_thread_ref="independent-" + job["id"])
        self.complete(job, candidate or self.candidate(run))
        return job

    def test_background_completion_archives_without_ui_poll_or_source_effect(self):
        prepared = self.prepare()
        self.assertEqual(prepared["state"], "PREPARED")
        self.assertEqual(prepared["source_pins"][0]["sha256"], hashlib.sha256(self.original).hexdigest())
        job = self.delivered(prepared)
        # Read the durable owner directly: completion callback, not GET, advanced phases.
        run = self.server.development.get(prepared["id"])["run"]
        self.assertEqual(run["state"], "PLAN_READY", run)
        self.assertEqual(run["transport"]["send_count"], 1)
        self.assertEqual(run["transport"]["mission_id"], prepared["program"]["mission_id"])
        self.assertEqual(run["transport"]["proof"]["evidence"]["method"], "NATIVE_UI_REOPEN_READBACK")
        self.assertEqual(self.server.holomosaic.get(job["id"])["state"], "DELIVERED")
        plan = self.server.development.registry.get(run["plan_artifact_ref"]["id"])["artifact"]
        self.assertEqual(plan["payload"]["proposal"], self.candidate(prepared))
        self.assertEqual(self.source_snapshot(), self.before)
        self.assertEqual(self.start(prepared)["state"], "PLAN_READY")
        self.assertIsNone(self.claim())

    def test_idempotent_prepare_start_and_reused_identity_rejected(self):
        prepared = self.prepare()
        self.assertEqual(self.prepare()["digest"], prepared["digest"])
        code, _ = self.request("/api/development/prepare", {"id": prepared["id"], "description": "inny cel", "ref": {"kind": "SOURCE_FILE", "id": "core.py"}})
        self.assertEqual(code, 409)
        code, _ = self.request("/api/development/start", {"id": prepared["id"], "expected_digest": "0" * 64})
        self.assertEqual(code, 409)
        started = self.start(prepared)
        self.assertEqual(self.start(prepared)["transport"], started["transport"])
        self.assertEqual(self.claim()["id"], started["transport"]["request_id"])
        self.assertIsNone(self.claim())

    def test_mutations_require_authentication_and_source_currentness(self):
        code, _ = self.request("/api/development/prepare", {"description": "x", "ref": {"kind": "SOURCE_FILE", "id": "core.py"}}, auth=False)
        self.assertEqual(code, 403)
        prepared = self.prepare()
        (self.source / "core.py").write_bytes(b"foreign = 1\n")
        code, _ = self.request("/api/development/start", {"id": prepared["id"], "expected_digest": prepared["digest"]})
        self.assertEqual(code, 409)
        self.assertIsNone(self.claim())

    def test_out_of_scope_plan_rejected_without_execution(self):
        prepared = self.prepare()
        candidate = self.candidate(prepared)
        candidate["steps"][0]["source_refs"] = ["outside.py"]
        self.delivered(prepared, candidate)
        run = self.get_run(prepared["id"])
        self.assertEqual(run["state"], "REJECTED")
        self.assertIn("OUTSIDE_SCOPE", run["reason"])
        self.assertEqual(self.source_snapshot(), self.before)

    def test_changed_source_rejects_late_proposal(self):
        prepared = self.prepare()
        started = self.start(prepared)
        job = self.claim()
        self.worker_event(job, "SUBMIT_INTENT")
        self.worker_event(job, "REPLY_OBSERVED", native_url="https://chatgpt.com/c/independent-" + job["id"], native_thread_ref="independent-" + job["id"])
        (self.source / "core.py").write_bytes(b"foreign = 9\n")
        self.complete(job, self.candidate(prepared))
        run = self.get_run(prepared["id"])
        self.assertEqual(run["state"], "REJECTED", run)
        self.assertIn("CHANGED", run["reason"])
        self.assertEqual((self.source / "core.py").read_bytes(), b"foreign = 9\n")

    def test_dependency_cycle_rejected(self):
        prepared = self.prepare()
        candidate = self.candidate(prepared)
        second = deepcopy(candidate["steps"][0]); second.update(id="step-two", depends_on=["step-value"])
        candidate["steps"][0]["depends_on"] = ["step-two"]
        candidate["steps"].append(second)
        self.delivered(prepared, candidate)
        self.assertIn("CYCLE", self.get_run(prepared["id"])["reason"])

    def test_explicit_unsent_retry_reuses_exact_conversation(self):
        prepared = self.prepare()
        started = self.start(prepared)
        job = self.claim()
        self.worker_event(job, "WAITING_LOGIN", error="LOGIN_REQUIRED")
        blocked = self.get_run(prepared["id"])
        self.assertEqual(blocked["state"], "BLOCKED", blocked)
        resumed = self.start(blocked)
        self.assertEqual(resumed["state"], "SUBMITTED")
        self.assertEqual(resumed["transport"]["conversation_id"], started["transport"]["conversation_id"])
        self.assertEqual(self.claim()["id"], job["id"])

    def test_uncertain_submit_restart_never_resends(self):
        prepared = self.prepare()
        self.start(prepared)
        job = self.claim()
        self.worker_event(job, "SUBMIT_INTENT")
        self.worker_event(job, "SEND_UNKNOWN", error="ACK_LOST")
        run = self.get_run(prepared["id"])
        self.assertEqual(run["state"], "OUTCOME_UNKNOWN")
        self.close_server(); self.open_server()
        self.server.development.advance_pending(request_id=job["id"])
        self.assertEqual(self.start(prepared)["state"], "OUTCOME_UNKNOWN")
        self.assertIsNone(self.claim())
        self.assertEqual(self.server.holomosaic.get(job["id"])["send_count"], 1)

    def test_cancel_queued_stops_claim_and_rejects_stale_revision(self):
        prepared = self.prepare()
        run = self.start(prepared)
        code, _ = self.request("/api/development/cancel", {"id": run["id"], "expected_revision": prepared["revision"]})
        self.assertEqual(code, 409)
        cancelled = self.ok("/api/development/cancel", {"id": run["id"], "expected_revision": run["revision"]})["run"]
        self.assertEqual(cancelled["state"], "CANCELLED")
        self.assertTrue(cancelled["cancellation"]["cancelled"])
        self.assertIsNone(self.claim())
        self.assertEqual(self.source_snapshot(), self.before)

    def test_source_change_bundle_uses_existing_owner_and_exact_restore(self):
        prepared = self.prepare()
        content = "\ufeffdef value():\r\n    return 2\r\n"
        candidate = self.candidate(prepared, [{"path": "core.py", "expected_sha256": prepared["source_pins"][0]["sha256"], "content": content}])
        self.delivered(prepared, candidate)
        run = self.get_run(prepared["id"])
        self.assertEqual(run["state"], "PLAN_READY", run)
        bundle = self.ok("/api/development/changes/prepare", {"id": run["id"], "expected_plan_digest": run["result_digest"]})["bundle"]
        self.assertEqual(bundle["status"], "PLANNED")
        self.assertEqual(self.source_snapshot(), self.before)
        done = self.ok("/api/functional-spaces/changes.execute", {"id": bundle["id"], "expected_revision": bundle["revision"]})["bundle"]
        self.assertEqual(done["status"], "APPLIED", done)
        self.assertEqual((self.source / "core.py").read_bytes(), content.encode("utf-8"))
        restored = self.ok("/api/functional-spaces/changes.restore", {"id": done["id"], "expected_revision": done["revision"]})["bundle"]
        self.assertEqual(restored["status"], "RESTORED", restored)
        self.assertEqual(self.source_snapshot(), self.before)

    def test_deadline_retires_mission_and_removes_unsent_queue_job(self):
        prepared = self.prepare()
        self.start(prepared)
        service = self.server.development
        record = service._load(prepared["id"])
        run = deepcopy(record["payload"]); run["deadline_unix"] = 0
        service._save(record, run)
        expired = self.ok("/api/development/observe", {"id": run["id"]})["run"]
        self.assertEqual(expired["state"], "TIMED_OUT")
        self.assertTrue(expired["cancellation"]["cancelled"])
        self.assertIsNone(self.claim())

    def test_provider_start_failure_is_visible_without_queue_admission(self):
        prepared = self.prepare()
        def unavailable():
            raise ValueError("PROFILE_IN_USE")
        self.server.development.ensure_provider = unavailable
        blocked = self.start(prepared)
        self.assertEqual(blocked["state"], "BLOCKED")
        self.assertEqual(blocked["reason"], "PROFILE_IN_USE")
        self.assertIsNone(blocked["transport"])
        self.assertIsNone(self.claim())
        self.server.development.ensure_provider = lambda: {"state": "COMPOSER_OBSERVED"}
        self.assertEqual(self.start(blocked)["state"], "SUBMITTED")

    def test_registry_branch_contains_descendants_and_boundary_relations(self):
        registry = self.server.development.registry
        root = registry.put({"id": "feature", "kind": "feature", "name": "Feature"}, 0)["artifact"]
        registry.put({"id": "feature-child", "parent_id": root["id"], "kind": "description", "name": "Child"}, 0)
        run = self.prepare(identifier="registry-branch", ref={"kind": "REGISTRY", "id": root["id"], "revision": root["revision"]})
        self.assertEqual({n["id"] for n in run["branch"]["nodes"]}, {"feature", "feature-child"})
        self.assertTrue(run["coverage"]["branch_complete_subtree"])
        registry.put({"id": "feature-child", "description": "new child"}, 1)
        code, _ = self.request("/api/development/start", {"id": run["id"], "expected_digest": run["digest"]})
        self.assertEqual(code, 409)
        self.assertIsNone(self.claim())

    def test_delivery_archive_recovers_after_server_restart_without_new_send(self):
        prepared = self.prepare()
        # Simulate the process dying after the broker commits its delivery,
        # before the downstream consumer receives that completion event.
        consumer = self.server.advance_development
        self.server.advance_development = lambda **kwargs: None
        job = self.delivered(prepared)
        self.assertEqual(self.server.development.get(prepared["id"])["run"]["state"], "SUBMITTED")
        self.close_server(); self.open_server()
        self.server.development.advance_pending()
        run = self.get_run(prepared["id"])
        self.assertEqual(run["state"], "PLAN_READY", run)
        self.assertEqual(run["transport"]["send_count"], 1)
        self.assertIsNone(self.claim())

    def test_archive_unknown_attempt_is_reconciled_after_exact_readback(self):
        prepared = self.prepare()
        service = self.server.development
        finish = service.mission._finish
        def lose_phase_journal(db, program, phase, attempt, outcome):
            if phase == "ARCHIVE_PLAN":
                raise OSError("injected crash after archive effect before phase journal")
            return finish(db, program, phase, attempt, outcome)
        with patch.object(service.mission, "_finish", side_effect=lose_phase_journal):
            job = self.delivered(prepared)
        interrupted = service.get(prepared["id"])["run"]
        self.assertEqual(interrupted["state"], "OUTCOME_UNKNOWN", interrupted)
        self.assertIsNotNone(service.registry.get(prepared["id"] + ":plan")["artifact"])
        self.close_server(); self.open_server()
        self.server.development.advance_pending(request_id=job["id"])
        recovered = self.get_run(prepared["id"])
        self.assertEqual(recovered["state"], "PLAN_READY", recovered)
        self.assertEqual(recovered["transport"]["send_count"], 1)
        self.assertIsNone(self.claim())
        self.assertEqual(self.source_snapshot(), self.before)

    def test_partial_local_archive_repairs_missing_records_without_new_send(self):
        prepared = self.prepare()
        service = self.server.development
        put = service.registry.put
        def fail_step(record, *args, **kwargs):
            if record.get("kind") == "BRANCH_DEVELOPMENT_STEP":
                raise OSError("injected partial local archive")
            return put(record, *args, **kwargs)
        with patch.object(service.registry, "put", side_effect=fail_step):
            job = self.delivered(prepared)
        self.assertEqual(service.get(prepared["id"])["run"]["state"], "OUTCOME_UNKNOWN")
        service.advance_pending(request_id=job["id"])
        recovered = self.get_run(prepared["id"])
        self.assertEqual(recovered["state"], "PLAN_READY", recovered)
        step = service.registry.get(prepared["id"] + ":plan:step:1")["artifact"]
        self.assertEqual(step["payload"]["plan_digest"], recovered["result_digest"])
        self.assertIsNone(self.claim())

    def test_expired_login_block_cannot_extend_canonical_mission_budget(self):
        prepared = self.prepare()
        self.start(prepared)
        job = self.claim()
        self.worker_event(job, "WAITING_LOGIN", error="LOGIN_REQUIRED")
        service = self.server.development
        record = service._load(prepared["id"])
        run = deepcopy(record["payload"]); run["deadline_unix"] = 0
        service._save(record, run)
        expired = self.start(prepared)
        self.assertEqual(expired["state"], "TIMED_OUT")
        self.assertTrue(expired["cancellation"]["cancelled"])
        self.assertIsNone(self.claim())

    def test_cancel_receipt_recovers_after_retirement_commit_before_registry_save(self):
        prepared = self.prepare()
        started = self.start(prepared)
        service = self.server.development
        with patch.object(service, "_save", side_effect=OSError("lost cancellation acknowledgement")):
            with self.assertRaises(OSError):
                service.cancel({"id": started["id"], "expected_revision": started["revision"]})
        self.assertTrue(service.mission.snapshot(started["id"])["retired"])
        recovered = self.ok("/api/development/observe", {"id": started["id"]})["run"]
        self.assertEqual(recovered["state"], "CANCELLED", recovered)
        self.assertIsNone(self.claim())

    def test_selected_history_is_not_hidden_by_other_branch_names(self):
        selected = self.prepare(identifier="selected-history")
        foreign = self.prepare(identifier="other-history", ref={"kind": "SOURCE_FILE", "id": "helper.py"})
        registry = self.server.development.registry
        original = registry.get(foreign["id"])["artifact"]
        for index in range(51):
            registry.put({"id": "history-filler-" + str(index), "kind": original["kind"], "name": "AAAA " + str(index),
                "payload": deepcopy(original["payload"])}, 0)
        value = self.ok("/api/development/runs?" + urlencode({"ref": json.dumps(selected["subject_ref"]), "limit": 50}))
        self.assertEqual([run["id"] for run in value["items"]], [selected["id"]])
        self.assertEqual(value["total"], 1)
        self.assertFalse(value["has_more"])

    def test_queued_mission_explains_login_without_admitting_another_send(self):
        prepared = self.prepare()
        started = self.start(prepared)
        self.ok("/api/holomosaic/worker/heartbeat", {"instance": self.server.holomosaic.instance,
            "state": "LOGIN_REQUIRED", "session_observation": {"composer": False}}, worker=True)
        run = self.get_run(prepared["id"])
        self.assertEqual(run["state"], "SUBMITTED")
        self.assertEqual(run["transport"]["state"], "QUEUED")
        self.assertEqual(run["transport"]["worker_state"], "LOGIN_REQUIRED")
        self.assertIn("Zaloguj", run["reason"])
        self.assertEqual(run["transport"]["send_count"], 0)
        self.assertEqual(self.start(prepared)["transport"]["request_id"], started["transport"]["request_id"])

    def test_background_readback_rotates_beyond_first_registry_page(self):
        first = self.start(self.prepare(identifier="page-first"))
        second = self.start(self.prepare(identifier="page-second"))
        service = self.server.development
        pages = {0: {"items": [{"id": first["id"]}], "total": 501, "has_more": True},
                 500: {"items": [{"id": second["id"]}], "total": 501, "has_more": False}}
        # Control the registry paging boundary, while observing real persisted
        # missions/invocations; recovery must not stay on the first page.
        with patch.object(service.registry, "query", side_effect=lambda **kwargs: pages[kwargs.get("offset", 0)]):
            one = service.advance_pending(limit=1)
            two = service.advance_pending(limit=1)
        self.assertEqual([run["id"] for run in one["items"]], [first["id"]])
        self.assertEqual([run["id"] for run in two["items"]], [second["id"]])
        self.assertEqual(one["sends_attempted"] + two["sends_attempted"], 0)
        self.assertEqual(self.server.holomosaic.get(first["transport"]["request_id"])["send_count"], 0)
        self.assertEqual(self.server.holomosaic.get(second["transport"]["request_id"])["send_count"], 0)

if __name__ == "__main__":
    unittest.main()
