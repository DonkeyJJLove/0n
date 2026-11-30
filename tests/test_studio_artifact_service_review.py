"""Independent regression checks for reading continuity and broker evidence."""
from copy import deepcopy
import json
import tempfile
import unittest

from lion_studio.artifact_core import observe_value, default_profile
from lion_studio.artifact_service import ArtifactService, ReadingStore
from lion_studio.routing_broker import RoutingBroker
from lion_studio.store import digest


class ArtifactServiceReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ReadingStore(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_retry_after_lost_reply_is_unchanged_until_a_newer_head_exists(self):
        a = observe_value(1, "object:continuity")
        self.store.append(a)
        b = observe_value(2, a.identity_ref,
                          context={"expected_previous_reading_id": a.reading_id})
        self.assertEqual(self.store.append(b)["status"], "ACCEPTED")
        retry = self.store.append(b)
        self.assertEqual(retry["status"], "UNCHANGED")
        self.assertEqual(retry["current_reading_id"], b.reading_id)
        self.assertTrue(retry["deduplicated"])
        c = observe_value(3, a.identity_ref,
                          context={"expected_previous_reading_id": b.reading_id})
        self.assertEqual(self.store.append(c)["status"], "ACCEPTED")
        self.assertEqual(self.store.append(b)["status"], "STALE")
        self.assertEqual(ReadingStore(self.temp.name).get(identity_ref=a.identity_ref)["observation"], c.to_dict())

    def test_stale_content_preserves_actual_read_without_changing_accepted_history_head(self):
        accepted = observe_value({"v": 0, "enabled": False}, "object:pin")
        self.store.append(accepted)
        actual = observe_value({"v": 7, "enabled": False}, accepted.identity_ref,
                               context={"expected_content_digest": accepted.content_digest})
        receipt = self.store.append(actual)
        self.assertEqual(receipt["status"], "STALE")
        restarted = ReadingStore(self.temp.name)
        self.assertEqual(restarted.get(identity_ref=accepted.identity_ref)["observation"], accepted.to_dict())
        retained = restarted.get(reading_id=actual.reading_id)["observation"]
        self.assertEqual(retained["payload"], {"v": 7, "enabled": False})
        self.assertEqual(retained["diagnostics"][0]["code"], "CONTENT_PIN_MISMATCH")
        self.assertEqual([item["status"] for item in restarted.history(accepted.identity_ref)["items"]], ["STALE", "ACCEPTED"])

    def test_profile_version_change_keeps_object_and_content_but_preserves_both_interpretations(self):
        definition = default_profile().to_dict()
        first = observe_value({"value": 0}, "object:profile", profile=definition)
        definition["version"] = "2.0"
        second = observe_value({"value": 0}, first.identity_ref, profile=definition)
        self.assertEqual(first.content_digest, second.content_digest)
        self.assertNotEqual(first.reading_id, second.reading_id)
        self.store.append(first); self.store.append(second)
        restarted = ReadingStore(self.temp.name)
        self.assertEqual(restarted.get(reading_id=first.reading_id)["observation"]["profile"]["version"], "1.0")
        self.assertEqual(restarted.get(identity_ref=first.identity_ref)["observation"]["profile"]["version"], "2.0")

    def test_failed_observation_remains_in_durable_routing_evidence_without_promoting_a_head(self):
        broker = RoutingBroker(self.temp.name)
        failed = broker.dispatch({"operation": "artifact.observe", "arguments": {
            "value": {"claim": "unreadable by this adapter"}, "identity_ref": "object:unknown", "kind": "absent_adapter"}})
        self.assertEqual(failed["status"], "FAILED")
        self.assertEqual(failed["result"]["observation"]["status"], "UNSUPPORTED")
        self.assertEqual(failed["receipt"]["effects"], "NONE")
        restarted = RoutingBroker(self.temp.name)
        retained = restarted.get_run(failed["id"])
        with restarted._connect() as db:
            request_json = db.execute("SELECT request_json FROM routing_runs WHERE id=?", (failed["id"],)).fetchone()[0]
        self.assertEqual(json.loads(request_json)["arguments"]["value"], {"claim": "unreadable by this adapter"})
        self.assertEqual(retained["result"], failed["result"])
        receipt = deepcopy(retained["receipt"])
        receipt_digest = receipt.pop("digest")
        self.assertEqual(digest(receipt), receipt_digest)
        self.assertEqual(self.store.list()["items"], [])
        self.assertEqual(self.store.history("object:unknown")["items"], [])

    def test_invalid_batch_has_no_reading_effects_and_valid_batch_references_survive_restart(self):
        service = ArtifactService(self.temp.name)
        child = observe_value({"kind": "child"}, "object:child",
                              context={"parent_identity_ref": "object:parent"}).to_dict()
        with self.assertRaises(ValueError):
            service.dispatch("project", {"readings": [child]})
        self.assertEqual(self.store.list()["items"], [])
        self.assertEqual(self.store.history("object:child")["items"], [])
        parent = observe_value({"kind": "parent"}, "object:parent").to_dict()
        result = service.dispatch("project", {"readings": [child, parent]})
        self.assertIsNotNone(result["project"])
        restarted = ReadingStore(self.temp.name)
        for artifact in result["project"]["artifacts"]:
            reading_id = artifact["metadata"]["artifact_core"]["reading_id"]
            self.assertEqual(restarted.get(reading_id=reading_id)["observation"]["reading_id"], reading_id)

    def test_one_stale_input_refuses_batch_projection_and_reports_individual_ledger_results(self):
        service = ArtifactService(self.temp.name)
        a = observe_value(1, "object:existing")
        b = observe_value(2, a.identity_ref)
        self.store.append(a); self.store.append(b)
        stale = observe_value(999, a.identity_ref,
                              context={"expected_previous_reading_id": a.reading_id}).to_dict()
        fresh = observe_value(0, "object:new").to_dict()
        result = service.dispatch("project", {"readings": [fresh, stale]})
        self.assertEqual(result["status"], "STALE")
        self.assertIsNone(result["project"])
        self.assertEqual([row["status"] for row in result["ledger"]], ["ACCEPTED", "STALE"])
        self.assertEqual(self.store.get(identity_ref=a.identity_ref)["observation"], b.to_dict())
        self.assertEqual(self.store.get(reading_id=stale["reading_id"])["observation"], stale)
        self.assertEqual(result["runtime_effect"], "NONE")


if __name__ == "__main__":
    unittest.main()
