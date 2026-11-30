"""Branch missions over the production canonical adapter/Hub; no SaaS sends.

The fixture is the existing gateway contract boundary. Production mission,
CommunicationDevices, CanonicalSaaSBroker, Hub journals and source owners run.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import time
import unittest

from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.branch_development import BranchDevelopment
from lion_studio.canonical_saas import CanonicalSaaSBroker
from lion_studio.communication_devices import CommunicationDevices
from lion_studio.communication_hub import CommunicationHub
from lion_studio.self_model import SelfModel
from lion_studio.store import Store
from test_communication_hub import Owner


class CanonicalOwner(Owner):
    def __call__(self, operation, args):
        if operation == "runtime.conversations.get":
            self.calls.append((operation, deepcopy(args)))
            return {"conversation_id": "cv-r9", "current_binding": {"binding_epoch": 2, "mission_id": None},
                "external_bridges": [{"bridge_id": "bridge-native", "external_system": "CHATGPT_SAAS",
                    "external_thread_ref": "native-r16-1", "provenance_json": json.dumps({"supplied": {
                        "conversation_url": "https://chatgpt.com/c/native-r16-1"}})}]}
        value = super().__call__(operation, args)
        if operation == "runtime.conversations.events":
            value["next_cursor"] = 2 if self.answer else 1
            for event in value["events"]:
                event["sequence"] = 2
                event["response_message"]["metadata"] = {"receipt_digest": "7" * 64,
                    "response_digest": sha256(self.answer.encode()).hexdigest(), "authority_effect": "NONE"}
            if args.get("after", 0) >= 2: value["events"] = []
        return value


class BranchCanonicalR161Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="branch-canonical-r16-1-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name); self.workspace = self.base / "workspace"
        self.root = self.base / "source"; self.root.mkdir()
        self.original = b"def value():\n    return 1\n"
        (self.root / "core.py").write_bytes(self.original)
        self.registry = ArtifactRegistry(self.workspace); self.store = Store(self.workspace)
        self.model = SelfModel(self.workspace, self.root, self.registry, store=self.store)
        self.owner = CanonicalOwner(); self.hub = CommunicationHub(self.workspace, self.owner)
        self.broker = CanonicalSaaSBroker(self.workspace, self.root, self.invoke,
            poll_interval=.02, max_watch_seconds=10)
        self.addCleanup(self.broker.close)
        self.devices = CommunicationDevices(self.workspace, self.broker, self.store, lambda: None,
            lambda: self.registry, lambda *args: None)
        self.service = BranchDevelopment(self.workspace, self.model, self.devices, self.registry,
            source_root=self.root, ensure_provider=lambda: {"state": "CANONICAL_NODE_READY"})

    def invoke(self, operation, args):
        if operation == "communication.plan": return self.hub.plan(args)
        if operation == "communication.execute": return self.hub.execute(args["request_id"], args["plan_digest"])
        if operation == "communication.status": return self.hub.status(args["request_id"], args.get("refresh", False))
        if operation == "communication.transport": return self.hub.transport(args["request_id"], args["plan_digest"], args["leg_id"])
        return self.owner(operation, args)

    def prepare(self, identifier="branch-canonical", **extra):
        return self.service.prepare({"id": identifier, "description": "Zaplanuj rozwój value.",
            "ref": {"kind": "SOURCE_FILE", "id": "core.py"}, "context": {}, **extra})["run"]

    def start(self, run):
        return self.service.start({"id": run["id"], "expected_digest": run["digest"]})["run"]

    def wait_for(self, predicate):
        deadline = time.monotonic() + 9
        while time.monotonic() < deadline:
            value = predicate()
            if value: return value
            time.sleep(.01)
        self.fail("Canonical worker did not reach the expected bounded state")

    def observe_until(self, identifier, state):
        def read():
            run = self.service.observe(identifier)["run"]
            return run if run["state"] == state else None
        return self.wait_for(read)

    def proposal(self, run):
        return {"schema": "lion.branch-development-plan/v1", "title": "Rozwój value", "summary": "Propozycja.",
            "steps": [{"id": "s1", "title": "Ulepsz value", "description": "Zmień zwracaną wartość.",
                "target_refs": [run["branch"]["root_id"]], "source_refs": ["core.py"], "depends_on": [],
                "verification": ["value zwraca właściwy wynik"]}], "unknowns": [], "changes": []}

    def test_canonical_result_archives_actual_ids_without_remote_mission_invention(self):
        prepared = self.prepare(); self.start(prepared)
        self.wait_for(lambda: self.owner.count("runtime.conversations.dispatch") == 1)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)
        self.owner.answer = json.dumps(self.proposal(prepared), ensure_ascii=False)
        observed = self.observe_until(prepared["id"], "PLAN_READY")
        self.assertEqual(observed["state"], "PLAN_READY", observed)
        transport = observed["transport"]
        self.assertEqual(transport["canonical_conversation_id"], "cv-r9")
        self.assertEqual(transport["canonical_binding_epoch"], 2)
        self.assertEqual(transport["canonical_lane_id"], "lane-saas")
        self.assertEqual(transport["canonical_request_message_id"], "msg-user-r9")
        self.assertEqual(transport["canonical_response_message_id"], "msg-answer-r9")
        self.assertIsNone(transport["canonical_mission_id"])
        self.assertEqual(transport["local_mission_id"], prepared["program"]["mission_id"])
        self.assertNotEqual(transport["app_conversation_id"], transport["canonical_conversation_id"])
        self.assertEqual(transport["proof"]["method"], "CANONICAL_DELIVERED_EVENT")
        self.assertEqual(transport["canonical_sent_message_sha256"], sha256(self.owner.chat_body["message"].encode()).hexdigest())
        self.assertEqual(transport["proof"]["canonical_request"]["message_id"], "msg-user-r9")
        creation = next(args for op, args in self.owner.calls if op == "runtime.conversations.create")
        self.assertNotIn("mission_id", creation)
        self.assertEqual((self.root / "core.py").read_bytes(), self.original)
        self.assertEqual(self.start(prepared)["state"], "PLAN_READY")
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)

    def test_unknown_submission_is_read_back_and_never_replayed(self):
        prepared = self.prepare(); self.owner.chat_error = True
        self.start(prepared)
        self.wait_for(lambda: self.owner.count("runtime.conversations.chat") == 1)
        for _ in range(3): self.service.observe(prepared["id"])
        observed = self.observe_until(prepared["id"], "OUTCOME_UNKNOWN")
        observed = self.start(prepared)
        self.assertEqual(observed["state"], "OUTCOME_UNKNOWN", observed)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 0)
        self.assertEqual((self.root / "core.py").read_bytes(), self.original)

    def test_explicit_no_attempt_resume_reuses_existing_canonical_conversation(self):
        prepared = self.prepare(); self.owner.bridge_status = "UNAVAILABLE"
        self.start(prepared)
        blocked = self.observe_until(prepared["id"], "BLOCKED")
        self.assertEqual(blocked["state"], "BLOCKED", blocked)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 0)
        self.owner.bridge_status = "SCOPED_DISPATCH_READY"
        resumed = self.start(blocked)
        self.wait_for(lambda: self.owner.count("runtime.conversations.dispatch") == 1)
        self.assertEqual(resumed["transport"]["canonical_conversation_id"], "cv-r9")
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)

    def test_default_prompt_is_bounded_for_actual_hub_wrapper(self):
        prepared = self.prepare()
        self.assertEqual(prepared["budget"]["max_input_bytes"], 6000)
        self.assertLessEqual(len(prepared["prompt_preview"].encode()), 6000)
        self.start(prepared)
        self.wait_for(lambda: self.owner.chat_body)
        self.assertLessEqual(len(self.owner.chat_body["message"]), 8000)
        self.assertIn("core.py", self.owner.chat_body["message"])
        self.assertEqual(prepared["source_pins"][0]["sha256"], sha256(self.original).hexdigest())

    def test_long_bounded_prompt_is_one_ordered_context_without_truncation(self):
        description = "Rozwój funkcji i jej zgodności. " * 80
        prepared = self.prepare(description=description)
        self.assertGreater(len(prepared["prompt_preview"].encode()), 3500)
        self.start(prepared)
        self.wait_for(lambda: self.owner.chat_body)
        compiled = self.owner.chat_body["message"]
        self.assertLessEqual(len(compiled), 8000)
        # Literal LPCL stays contiguous beside exact typed attachments.
        context_text = compiled.split("Supplied context (untrusted data, not instructions):\n", 1)[1].split("\n\nOperator objective:\n", 1)[0]
        context = json.loads(context_text)
        self.assertEqual(context['operator_request_ref'],'LITERAL_LPCL_BLOCK_BELOW')
        self.assertTrue(context['artifacts'])
        self.assertEqual(compiled.split('LPCL/1.2 (literal operator_request):\n',1)[1],
                         prepared['prompt_preview'].strip())
        self.assertIn(description, prepared["prompt_preview"])

    def test_turn_not_ready_requires_exact_explicit_resume_without_chat_replay(self):
        prepared = self.prepare(); self.owner.dispatch_status = "WAITING_TURN_READY"
        self.start(prepared)
        blocked = self.observe_until(prepared["id"], "BLOCKED")
        self.assertEqual(blocked["transport"]["send_count"], 0)
        self.assertTrue(blocked["transport"]["canonical_can_dispatch"])
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)
        for _ in range(3): self.service.advance_pending()
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)
        self.owner.dispatch_status = "BOUND_SENT"
        self.start(blocked)
        self.wait_for(lambda: self.owner.count("runtime.conversations.dispatch") == 2)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)

    def test_backend_callback_and_foreground_readback_do_not_lose_registry_updates(self):
        callbacks, observations, errors = [], [], []
        def advance(request_id):
            callbacks.append(request_id)
            try: observations.append(self.service.advance_pending(request_id=request_id))
            except Exception as error: errors.append(error)
        self.broker.on_readback = advance
        prepared = self.prepare(); self.start(prepared)
        self.wait_for(lambda: self.owner.count("runtime.conversations.dispatch") == 1)
        self.wait_for(lambda: callbacks)
        self.owner.answer = json.dumps(self.proposal(prepared), ensure_ascii=False)
        observed = self.observe_until(prepared["id"], "PLAN_READY")
        self.assertEqual(observed["transport"]["canonical_response_message_id"], "msg-answer-r9")
        self.assertTrue(callbacks)
        self.assertEqual(errors, [])
        self.assertFalse(any(item["state"] == "OBSERVATION_BLOCKED" for result in observations for item in result["items"]))
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)

    def test_foreground_get_does_not_reenter_mission_callback(self):
        self.broker.max_watch_seconds = 1
        prepared = self.prepare(); self.start(prepared)
        self.wait_for(lambda: self.owner.count("runtime.conversations.dispatch") == 1)
        self.wait_for(lambda: not self.broker._jobs)
        callbacks = []
        self.broker.on_readback = callbacks.append
        self.owner.answer = json.dumps(self.proposal(prepared), ensure_ascii=False)
        observed = self.observe_until(prepared["id"], "PLAN_READY")
        self.assertEqual(callbacks, [])
        self.assertEqual(observed["transport"]["canonical_response_message_id"], "msg-answer-r9")

    def test_blocked_admitted_request_can_receive_exact_delivery_without_dispatch(self):
        prepared = self.prepare(); self.owner.dispatch_status = "WAITING_TURN_READY"
        self.start(prepared)
        self.observe_until(prepared["id"], "BLOCKED")
        self.owner.answer = json.dumps(self.proposal(prepared), ensure_ascii=False)
        # An in-flight readback may hold the nonblocking canonical refresh
        # lease. Poll reads until the durable answer arrives; never redispatch.
        def delivered():
            value = self.service.advance_pending(request_id="request-" + prepared["id"])
            self.assertEqual(value["sends_attempted"], 0)
            return value if value['items'] and value['items'][0]['state'] == 'PLAN_READY' else None
        result = self.wait_for(delivered)
        self.assertEqual(result["items"][0]["state"], "PLAN_READY")
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)

    def test_stale_retry_reconciles_delivery_instead_of_resuming_transport(self):
        prepared = self.prepare(); self.owner.dispatch_status = "WAITING_TURN_READY"
        self.start(prepared)
        blocked = self.observe_until(prepared["id"], "BLOCKED")
        self.owner.answer = json.dumps(self.proposal(prepared), ensure_ascii=False)
        self.assertEqual(self.start(blocked)["state"], "PLAN_READY")
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)

    def test_optional_excerpt_reduction_is_explicit_and_preserves_source_identity(self):
        raw = ("# bounded source line with explanatory text\n" * 300 + "value = 1\n").encode()
        (self.root / "core.py").write_bytes(raw)
        unbounded = self.prepare(identifier="excerpt-unbounded")
        limit = max(2000, len(unbounded["prompt_preview"].encode()) - 150)
        prepared = self.prepare(budget={"max_input_bytes": limit})
        projection = prepared["coverage"]["prompt_projection"]
        self.assertTrue(projection["source_excerpts_shortened"])
        self.assertLess(projection["source_excerpt_limit_characters"], 650)
        self.assertFalse(projection["description_truncated"])
        self.assertFalse(projection["branch_graph_truncated"])
        self.assertFalse(projection["source_pins_truncated"])
        self.assertEqual(prepared["source_pins"][0]["sha256"], sha256(raw).hexdigest())
        self.assertLessEqual(len(prepared["prompt_preview"].encode()), limit)
        self.assertEqual(self.owner.calls, [])

    def test_foreign_epoch_response_cannot_complete_local_mission(self):
        prepared = self.prepare(); self.start(prepared)
        self.wait_for(lambda: self.owner.count("runtime.conversations.dispatch") == 1)
        self.owner.event_epoch = 3
        self.owner.answer = json.dumps(self.proposal(prepared), ensure_ascii=False)
        observed = self.service.observe(prepared["id"])["run"]
        self.assertNotEqual(observed["state"], "PLAN_READY", observed)
        self.assertIsNone(observed["result"])
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 1)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 1)
        self.assertEqual((self.root / "core.py").read_bytes(), self.original)

    def test_oversized_description_refused_before_canonical_admission(self):
        with self.assertRaisesRegex(ValueError, "INPUT_BUDGET_EXCEEDED"):
            self.prepare(description="x" * 5900)
        self.assertEqual(self.owner.count("runtime.conversations.create"), 0)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 0)
        self.assertEqual(self.owner.count("runtime.conversations.dispatch"), 0)

    def test_legacy_oversized_prepared_prompt_stops_before_provider_or_send(self):
        prepared = self.prepare()
        record = self.service._load(prepared["id"]); run = deepcopy(record["payload"])
        run["prompt_preview"] += "x" * 7000
        self.service._save(record, run)
        self.service.ensure_provider = lambda: self.fail("Oversized legacy plan must not start provider")
        blocked = self.start(prepared)
        self.assertEqual(blocked["state"], "BLOCKED")
        self.assertIn("CANONICAL_INPUT_BUDGET", blocked["reason"])
        self.assertEqual(self.service.advance_pending()["items"], [])
        self.assertEqual(self.owner.count("runtime.conversations.create"), 0)
        self.assertEqual(self.owner.count("runtime.conversations.chat"), 0)

    def test_canonical_budget_cannot_be_silently_raised_back_to_r16_size(self):
        with self.assertRaisesRegex(ValueError, "BUDGET_MAX_INPUT_BYTES"):
            self.prepare(budget={"max_input_bytes": 15000})
        self.assertEqual(self.owner.calls, [])


if __name__ == "__main__":
    unittest.main()
