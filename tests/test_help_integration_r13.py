from legacy_native_fixture import use_legacy_native
"""Independent HTTP acceptance of real self-model, stores and Help phases.

Native response delivery below is an explicit journal fixture. No real browser,
account, provider process or SaaS request is launched by these tests.
"""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lion_studio import seeds
from lion_studio.holomosaic import sha
from lion_studio.server import StudioHTTPServer
from lion_studio.store import canonical


class HelpHTTPIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "source"
        self.root.mkdir()
        self.put("producer.py", "def produce():\n    return 23\n")
        self.put("consumer.py", "def consume(value):\n    return value\n")
        self.server = StudioHTTPServer(("127.0.0.1", 0), Path(self.tmp.name) / "workspace", source_root=self.root)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.url = "http://127.0.0.1:" + str(self.server.server_port)

    def stop(self):
        self.server.shutdown()
        self.thread.join(timeout=10)
        self.server.server_close()

    def put(self, name, value):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value, encoding="utf-8")

    def api(self, path, body=None, query=None, headers=None):
        if query:
            path += "?" + urlencode({key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value for key, value in query.items()})
        auth = {"Content-Type": "application/json", "X-Lion-Token": self.server.token} if body is not None else {}
        auth.update(headers or {})
        request = Request(self.url + path, data=None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8"), headers=auth)
        with urlopen(request, timeout=8) as response:
            return json.loads(response.read())

    def project(self, identity="operator-one", name="Operator one"):
        project = seeds.new_project("blank")
        project.update(project_id=identity, name=name)
        subject = project["artifacts"][0]
        subject.update(name=name + " object", sources=[{"repo": "local:0n", "path": "producer.py"}])
        consumer = seeds._artifact("consumer", "Consumer", "component", sources=[{"repo": "local:0n", "path": "consumer.py"}])
        project["artifacts"].append(consumer)
        project["relations"].append(seeds._relation("outgoing", subject["id"], consumer["id"], "depends_on", "Consumer outside subtree"))
        return self.server.store.save(project, 0, create=True)

    @staticmethod
    def args(project, object_id="application"):
        return {"ref": {"kind": "ARTIFACT", "id": object_id, "project_id": project["project_id"]},
                "context": {"project_id": project["project_id"], "project_revision": project["revision"]}}

    def test_http_read_and_prepare_preserve_operator_model_and_never_send(self):
        project = self.project()
        before = deepcopy(project)
        args = self.args(project)
        subject = self.api("/api/help/subject", query=args)
        self.assertEqual(subject["subject"]["ref"]["id"], "application")
        self.assertEqual(subject["subject"]["ref"]["project_id"], project["project_id"])
        self.assertEqual(subject["subject"]["core"]["execution"], "UNKNOWN")
        prepared = self.api("/api/help/prepare", {"id": "http-read-only", **args})
        self.assertEqual(prepared["state"], "PREPARED")
        self.assertFalse(self.server.help_service.mission.snapshot(prepared["id"])["activated"])
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [])
        self.assertEqual(self.server.holomosaic.snapshot()["conversations"], [])
        self.assertEqual(self.server.store.get(project["project_id"]), before)

    def test_context_distinguishes_same_record_id_in_different_projects(self):
        first = self.project()
        second = self.project("operator-two", "Operator two")
        first_help = self.api("/api/help/subject", query=self.args(first))
        second_help = self.api("/api/help/subject", query=self.args(second))
        self.assertEqual(first_help["subject"]["artifact"]["name"], "Operator one object")
        self.assertEqual(second_help["subject"]["artifact"]["name"], "Operator two object")
        self.assertNotEqual(first_help["subject"]["identity_ref"], second_help["subject"]["identity_ref"])
        self.assertNotEqual(first_help["subject"]["context_digest"], second_help["subject"]["context_digest"])
        # The explicitly addressed pointer target wins over a different record
        # included in client context; no selected-object inference is allowed.
        target = self.api("/api/help/subject", query=self.args(first, "consumer"))
        self.assertEqual(target["subject"]["ref"]["id"], "consumer")
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [])

    def test_ui_instance_context_and_mount_epoch_do_not_conflate_projects(self):
        def report(project, epoch):
            return self.api("/api/self-model/instances", {"session_id": "integration-browser", "project_id": project,
                "mount_epoch": epoch, "instances": [{"component_id": "ui:studio.scene", "mount_id": "scene-slot", "mounted": True, "visible": True}]})["items"][0]
        first, second = report("first-project", "mount-one"), report("second-project", "mount-one")
        self.assertNotEqual(first["instance_id"], second["instance_id"])
        replacement = report("first-project", "mount-two")
        self.assertNotEqual(first["instance_id"], replacement["instance_id"])
        old = self.api("/api/self-model/subject", query={"ref": {"kind": "UI_INSTANCE", "id": first["instance_id"]}})
        other = self.api("/api/self-model/subject", query={"ref": {"kind": "UI_INSTANCE", "id": second["instance_id"]}})
        self.assertEqual(old["instances"][0]["currentness"], "UNMOUNTED")
        self.assertEqual(other["instances"][0]["currentness"], "REPORTED_FRESH")
        self.assertEqual(other["instances"][0]["execution"], "UNKNOWN")

    def test_protected_source_refs_and_secrets_are_excluded_from_help(self):
        sentinel = "PRIVATE_TEST_SENTINEL_SHOULD_NEVER_APPEAR"
        for name in ("credentials.json", "tokens.json", "api_keys.json", "server.key", ".env", "workspace/private.py"):
            self.put(name, json.dumps({"refresh_token": sentinel}))
        project = self.project()
        draft = deepcopy(project)
        draft["artifacts"][0]["sources"] = [{"repo": "local:0n", "path": name} for name in
            ("credentials.json", "tokens.json", "api_keys.json", "server.key", ".env", "workspace/private.py", "../outside.py")]
        args = self.args(project)
        args["context"]["project"] = draft
        result = self.api("/api/help/subject", query=args)
        self.assertNotIn(sentinel, canonical(result))
        self.assertEqual(result["subject"]["sources"], [{**source} for source in result["subject"]["sources"] if source.get("path") == "consumer.py"])
        self.assertGreaterEqual(len(result["subject"]["coverage"]["source_omissions"]), 7)

    def test_consumer_bytes_outside_containment_change_context_fingerprint(self):
        project = self.project()
        args = self.args(project)
        first = self.api("/api/help/subject", query=args)["subject"]
        self.put("consumer.py", "def consume(value):\n    return {'new': value}\n")
        changed = self.api("/api/help/subject", query=args)["subject"]
        self.assertEqual(first["ref"], changed["ref"], "Subject bytes and identity remained unchanged")
        self.assertNotEqual(first["context_digest"], changed["context_digest"])
        self.assertTrue(any(item["path"] == "consumer.py" for item in changed["sources"]))

    def test_mutating_http_routes_require_studio_token_and_same_origin(self):
        for headers in ({"X-Lion-Token": "wrong"}, {"Origin": "https://unrelated.invalid"}):
            with self.subTest(headers=headers):
                with self.assertRaises(HTTPError) as error:
                    self.api("/api/help/prepare", {"ref": "ui:studio.scene"}, headers=headers)
                self.assertEqual(error.exception.code, 403)
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [])

    def test_ten_scene_projections_reuse_identity_without_saving_projects(self):
        operator = self.project()
        before_projects = self.server.store.list_projects(include_archived=True)
        args = {"ref": "ui:studio.scene", "context": {"project_id": operator["project_id"]}}
        first = self.api("/api/self-model/project", query=args)
        first_ids = {row["id"] for row in first["project"]["artifacts"]}
        self.assertTrue(first["project"]["metadata"]["self_model"]["transient"])
        for _ in range(9):
            again = self.api("/api/self-model/project", query=args)
            self.assertEqual(again["project"]["project_id"], first["project"]["project_id"])
            self.assertEqual({row["id"] for row in again["project"]["artifacts"]}, first_ids)
            self.assertEqual(again["focus_id"], first["focus_id"])
        second = self.api("/api/self-model/project", query={"ref": "ui:studio.tree", "context": args["context"]})
        self.assertNotEqual(second["focus_id"], first["focus_id"])
        self.assertEqual(self.server.store.list_projects(include_archived=True), before_projects)
        self.assertEqual(self.server.store.get(operator["project_id"]), operator)
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [])

    def test_real_routing_provider_capabilities_dispatch_and_deferred_initialization(self):
        self.assertIsNone(self.server._help_service)
        self.assertIsNone(self.server._self_model)
        routing = self.server.control.routing
        providers = {item["provider_ref"]: item for item in routing.capabilities()["providers"]}
        expected = {"self_model.catalog": [], "self_model.subject": ["ref"], "self_model.project": ["ref"],
            "self_model.instances": ["session_id", "project_id", "mount_epoch", "instances"],
            "help.read": ["ref"], "help.history": ["ref"], "help.prepare": ["ref"],
            "help.generate": ["id", "expected_epoch"], "help.observe": ["id"], "help.confront": ["id"],
            "help.publish": ["id", "expected_revision"], "help.rollback": ["ref", "revision", "expected_revision"]}
        for key, required in expected.items():
            self.assertIn(key, providers)
            self.assertEqual(set(providers[key]["arguments_contract"]["required"]), set(required), key)
        self.assertIsNone(self.server._help_service, "A capability listing must not initialize a Help execution")
        self.assertIsNone(self.server._self_model)
        self.assertIsNone(self.server._holomosaic)
        catalog = routing.dispatch({"operation": "self_model.catalog", "arguments": {}})
        self.assertEqual(catalog["status"], "COMPLETED", catalog.get("error"))
        self.assertTrue(catalog["result"]["items"])
        self.assertIsNone(self.server._help_service)
        self.assertIsNone(self.server._holomosaic)
        project = self.project()
        args = self.args(project)
        read = routing.dispatch({"operation": "help.read", "arguments": args})
        self.assertEqual(read["status"], "COMPLETED", read.get("error"))
        self.assertEqual(read["result"]["subject"]["ref"]["project_id"], project["project_id"])
        self.assertEqual(read["receipt"]["provider_ref"], "help.read")
        prepared = routing.dispatch({"operation": "help.prepare", "arguments": {"id": "routed-help", **args}})
        self.assertEqual(prepared["status"], "COMPLETED", prepared.get("error"))
        self.assertEqual(prepared["result"]["state"], "PREPARED")
        self.assertFalse(self.server.help_service.mission.snapshot(prepared["result"]["id"])["activated"])
        invalid = routing.dispatch({"operation": "help.publish", "arguments": {"id": prepared["result"]["id"]}})
        self.assertEqual(invalid["status"], "FAILED")
        self.assertEqual(invalid["error"]["code"], "ROUTING_REFUSED")
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [])
        self.assertEqual(self.server.holomosaic.snapshot()["conversations"], [])

    def test_selected_source_file_and_data_directory_help_remain_bounded_and_private(self):
        self.put("data/public.json", '{"role": "declared fixture data"}\n')
        self.put("data/credentials.json", '{"refresh_token": "PRIVATE_SOURCE_HELP_SENTINEL"}\n')
        self.put("data/server.key", "PRIVATE_SOURCE_HELP_SENTINEL\n")
        self.put("data/child/info.md", "A safe child directory fixture.\n")
        file_args = {"ref": {"kind": "SOURCE_FILE", "id": "data/public.json"}}
        file_help = self.api("/api/help/subject", query=file_args)
        self.assertEqual(file_help["subject"]["ref"]["kind"], "SOURCE_FILE")
        self.assertTrue(any(source.get("path") == "data/public.json" for source in file_help["subject"]["sources"]))
        directory = self.api("/api/help/subject", query={"ref": {"kind": "SOURCE_DIRECTORY", "id": "data"}})
        self.assertEqual(directory["subject"]["ref"]["kind"], "SOURCE_DIRECTORY")
        self.assertNotIn("PRIVATE_SOURCE_HELP_SENTINEL", canonical(directory))
        self.assertTrue(directory["subject"]["coverage"], "Directory context reports its finite coverage")
        first_identity = file_help["subject"]["identity_ref"]
        self.put("data/public.json", '{"role": "changed fixture data"}\n')
        changed = self.api("/api/help/subject", query=file_args)
        self.assertEqual(changed["subject"]["identity_ref"], first_identity)
        self.assertNotEqual(changed["subject"]["context_digest"], file_help["subject"]["context_digest"])
        for path in ("data/credentials.json", "data/server.key", "../outside.json"):
            with self.subTest(path=path):
                with self.assertRaises(HTTPError) as error:
                    self.api("/api/help/subject", query={"ref": {"kind": "SOURCE_FILE", "id": path}})
                self.assertEqual(error.exception.code, 400)
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [])
        self.assertEqual(self.server.holomosaic.snapshot()["conversations"], [])

    def test_large_unsaved_draft_context_reads_use_post_without_persistence_or_send(self):
        project = self.project()
        draft = deepcopy(project)
        draft["metadata"]["operator_draft_note"] = "draft context " * 6000
        draft["artifacts"][0]["name"] = "Unsaved pointed object"
        args = self.args(project)
        args["context"]["project"] = draft
        self.assertGreater(len(json.dumps(args).encode("utf-8")), 65536)
        result = self.api("/api/help/subject", args)
        self.assertEqual(result["subject"]["artifact"]["name"], "Unsaved pointed object")
        self.assertEqual(result["subject"]["coverage"]["scope"], "CLIENT_DRAFT_NOT_PERSISTED")
        self.assertEqual(self.api("/api/help/history", args)["items"], [])
        projection = self.api("/api/self-model/project", args)
        self.assertTrue(projection["project"]["metadata"]["self_model"]["transient"])
        self.assertEqual(self.server.store.get(project["project_id"]), project)
        self.assertEqual(self.server.holomosaic.snapshot()["exchanges"], [])
        self.assertEqual(self.server.holomosaic.snapshot()["conversations"], [])

    def test_real_http_fixture_phases_publish_without_writer_deadlock(self):
        use_legacy_native(self.server)
        project = self.project()
        self.put("src/lion_studio/web/index.html", '<main id="canvas-wrap"><canvas id="scene"></canvas></main>\n')
        self.put("src/lion_studio/web/renderer.js", "// A bounded renderer source fixture, never executed.\n")
        # A real UI_COMPONENT subject owns derived registry records. Currentness
        # during publication must use its pure readback rather than open a second
        # writer transaction for those records.
        args = {"ref": {"kind": "UI_COMPONENT", "id": "ui:studio.scene"},
                "context": {"project_id": project["project_id"]}}
        broker = self.server.holomosaic
        broker.heartbeat({"instance": broker.instance, "state": "COMPOSER_OBSERVED", "session_observation": {"composer": True}})
        prepared = self.api("/api/help/prepare", {"id": "http-phase-cycle", **args})
        sent = self.api("/api/help/generate", {"id": prepared["id"], "expected_epoch": prepared["epoch"]})
        self.assertEqual(sent["state"], "SUBMITTED", sent.get("reason"))
        job = broker.claim(broker.instance)
        self.assertEqual(job["id"], sent["request_id"])
        source = next(source for source in prepared["subject"]["sources"] if source.get("snippet"))
        quote = source["snippet"].splitlines()[0]
        candidate = {"schema": "lion.context-help/v1", "summary": "Opis testowego obiektu jako synteza.", "purpose": "Niezależny odbiór HTTP.",
            "claims": [{"id": "pinned-excerpt", "text": quote, "quote": quote, "basis": "SOURCE_BOUND", "source_refs": [source["source_id"]], "evidence_refs": [], "scope": "SUBJECT"}],
            "contradictions": [], "unknowns": ["Brak rzeczywistego odbioru SaaS."]}
        for state in ("SUBMIT_INTENT", "REPLY_OBSERVED"):
            broker.event({"request_id": job["id"], "instance": broker.instance, "state": state})
        text = canonical(candidate)
        broker.complete({"request_id": job["id"], "instance": broker.instance, "text": text,
            "native_url": "https://chatgpt.com/c/r13-http-fixture", "native_thread_ref": "r13-http-fixture",
            "evidence": {"method": "NATIVE_UI_REOPEN_READBACK", "payload_digest": job["projection_digest"],
                "response_digest": sha(text), "user_marker": job["id"], "reopened": True, "project_url": job["project_url"]}})
        observed = self.api("/api/help/observe", {"id": prepared["id"]})
        self.assertEqual(observed["state"], "CANDIDATE")
        accepted = self.api("/api/help/confront", {"id": prepared["id"]})
        self.assertEqual(accepted["state"], "ACCEPTED", accepted.get("confrontation"))
        published = self.api("/api/help/publish", {"id": prepared["id"], "expected_revision": 0})
        self.assertEqual(published["description"]["revision"], 1)
        self.assertEqual(self.api("/api/help/subject", query=args)["currentness"], "CURRENT")
        for _ in range(2):
            self.assertEqual(self.api("/api/help/observe", {"id": prepared["id"]})["state"], "PUBLISHED")
        self.assertEqual(broker.get(job["id"])["send_count"], 1)
        self.assertEqual(self.server.help_service.mission.snapshot(prepared["id"])["driver"]["state"], "COMPLETE")
        self.assertEqual(self.server.store.get(project["project_id"]), project)


if __name__ == "__main__":
    unittest.main()
