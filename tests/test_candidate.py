from __future__ import annotations
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from lion_polyhedral.model import Artifact, Endpoint, Link, Mosaic, Registry, Invalid, canonical, compose, port
from lion_polyhedral.demo import fixture, impact_fixture
from lion_polyhedral.protocol import OfflineReducer, delta_message
from lion_polyhedral.evidence import EvidenceArchive


def pair(schema="schema:job:v1", capacity=1):
    a = Artifact.create("a", "r1", "producer", face_ports={"output": [port("p", "out", schema, "contract:flow:v1", capacity)]})
    b = Artifact.create("b", "r1", "consumer", face_ports={"input": [port("p", "in", "schema:job:v1", "contract:flow:v1", capacity)]})
    x, y = Endpoint("a", "r1", "output", "p"), Endpoint("b", "r1", "input", "p")
    return a, b, Link("l", x, y, (x,y))


class ArtifactTests(unittest.TestCase):
    def test_display_change_preserves_semantics_and_stable_addresses(self):
        a, _, _ = pair()
        changed = a.with_display(position=[4,5,6], rotation=[0,90,180], display_scale=100)
        self.assertEqual(a.semantic_digest, changed.semantic_digest)
        self.assertEqual(a.get_port("output", "p"), changed.get_port("output", "p"))

    def test_semantic_capacity_changes_digest_and_cannot_reuse_revision(self):
        a, _, _ = pair()
        data = a.semantic
        data["faces"]["output"]["ports"][0]["capacity"] = 3
        changed = Artifact(canonical(data))
        self.assertNotEqual(a.semantic_digest, changed.semantic_digest)
        reg = Registry([a])
        with self.assertRaisesRegex(Invalid, "immutable revision"):
            reg.add(changed)

    def test_caller_cannot_mutate_nested_semantics(self):
        a, _, _ = pair()
        view = a.semantic
        view["faces"]["output"]["ports"].clear()
        self.assertEqual(len(a.semantic["faces"]["output"]["ports"]), 1)

    def test_unknown_shape_or_face_rejected(self):
        a, _, _ = pair()
        data = a.semantic
        data["faces"]["output"]["shape"] = "square"
        with self.assertRaises(Invalid):
            Artifact(canonical(data))

    def test_inactive_face_cannot_have_ports(self):
        a, _, _ = pair()
        data = a.semantic
        data["faces"]["output"]["active"] = False
        with self.assertRaises(Invalid):
            Artifact(canonical(data))

    def test_digest_tamper_rejected(self):
        a, _, _ = pair()
        data = a.to_dict()
        data["semantic"]["contract_ref"] = "tampered"
        with self.assertRaisesRegex(Invalid, "digest mismatch"):
            Artifact.from_dict(data)

    def test_unresolved_child_rejected(self):
        a = Artifact.create("parent", "r1", "application", children=[dict(artifact_id="missing", revision="r1", semantic_digest="0"*64)])
        with self.assertRaisesRegex(Invalid, "unresolved"):
            Registry([a]).validate()

    def test_containment_cycle_rejected_before_untrusted_digest(self):
        # Malformed cyclic claims cannot be constructed as a valid content hash DAG.
        a = Artifact.create("a", "r1", "application", children=[dict(artifact_id="b", revision="r1", semantic_digest="0"*64)])
        b = Artifact.create("b", "r1", "application", children=[dict(artifact_id="a", revision="r1", semantic_digest="0"*64)])
        with self.assertRaisesRegex(Invalid, "containment cycle"):
            Registry([a,b]).validate()


class ConnectionTests(unittest.TestCase):
    def test_accepted_pair_and_duplicate_link_are_idempotent(self):
        a,b,link = pair()
        reg = Registry([a,b]); reg.connect(link); reg.connect(link)
        self.assertEqual(len(reg.links), 1)

    def test_one_sided_handshake_rejected(self):
        a,b,link = pair()
        bad = Link("l", link.source, link.target, (link.source,))
        with self.assertRaisesRegex(Invalid, "both distinct"):
            Registry([a,b]).connect(bad)

    def test_schema_mismatch_rejected(self):
        a,b,link = pair(schema="wrong-schema")
        with self.assertRaisesRegex(Invalid, "schema/contract"):
            Registry([a,b]).connect(link)

    def test_direction_reversed_rejected(self):
        a,b,link = pair()
        bad = Link("l", link.target, link.source, link.accepted_by)
        with self.assertRaisesRegex(Invalid, "direction"):
            Registry([a,b]).connect(bad)

    def test_relation_role_and_link_contract_rejected(self):
        a,b,link = pair()
        for bad in (Link("l", link.source, link.target, link.accepted_by, "evidence"),
                    Link("l", link.source, link.target, link.accepted_by, "dataflow", "wrong-contract")):
            with self.subTest(bad=bad), self.assertRaises(Invalid):
                Registry([a,b]).connect(bad)

    def test_capacity_cannot_be_bypassed_by_second_link_id(self):
        a,b,link = pair()
        reg = Registry([a,b]); reg.connect(link)
        with self.assertRaisesRegex(Invalid, "capacity"):
            reg.connect(Link("l2", link.source, link.target, link.accepted_by))

    def test_new_container_cannot_invalidate_existing_route(self):
        a,b,link = pair()
        reg = Registry([a,b]); reg.connect(link)
        parent = Artifact.create("parent", "r1", "component", children=[a.ref])
        with self.assertRaisesRegex(Invalid, "boundary bypass"):
            reg.add(parent)
        self.assertNotIn(("parent","r1"),reg.artifacts)
        reg.validate()
        self.assertEqual(len(reg.links),1)

    def test_validate_rechecks_routes_after_untrusted_topology_mutation(self):
        a,b,link = pair()
        reg = Registry([a,b]); reg.connect(link)
        parent = Artifact.create("parent", "r1", "component", children=[a.ref])
        # Deliberately bypass the API to emulate a modified/untrusted snapshot.
        reg.artifacts[("parent","r1")] = parent
        with self.assertRaisesRegex(Invalid, "boundary bypass"):
            reg.validate()

    def test_nested_boundary_is_used_and_external_bypass_rejected(self):
        mosaic, artifacts = fixture()
        reg = Registry(artifacts.values())
        x,y = Endpoint("broker", "r1", "output", "dispatch"), Endpoint("worker", "r1", "input", "job")
        with self.assertRaisesRegex(Invalid, "boundary bypass"):
            reg.connect(Link("bypass", x,y,(x,y)))
        self.assertEqual(len(mosaic.decompose()["links"]), 1)

    def test_boundary_alias_cannot_relabel_data_as_evidence(self):
        child = Artifact.create("child", "r1", "worker", face_ports={"input": [port("p", "in", "s", "contract:flow:v1", role="data")]})
        parent = Artifact.create("parent", "r1", "component", children=[child.ref],
            face_ports={"input": [port("p", "in", "s", "contract:flow:v1", role="evidence")]},
            exposed_ports=[dict(face="input", port="p", child_endpoint=Endpoint("child", "r1", "input", "p").to_dict())])
        with self.assertRaisesRegex(Invalid, "boundary contract incompatibility"):
            Registry([child,parent]).validate()

    def test_two_public_aliases_share_child_capacity(self):
        child = Artifact.create("child", "r1", "worker", face_ports={"input": [port("p", "in", "s", "contract:flow:v1")]})
        inner = Endpoint("child", "r1", "input", "p")
        parent = Artifact.create("parent", "r1", "component", children=[child.ref],
            face_ports={"input": [port("p1", "in", "s", "contract:flow:v1"), port("p2", "in", "s", "contract:flow:v1")]},
            exposed_ports=[dict(face="input", port=p, child_endpoint=inner.to_dict()) for p in ("p1", "p2")])
        sender = Artifact.create("sender", "r1", "broker", face_ports={"output": [port("p", "out", "s", "contract:flow:v1", 2)]})
        reg = Registry([child,parent,sender]); source=Endpoint("sender", "r1", "output", "p")
        for index,p in enumerate(("p1", "p2")):
            target=Endpoint("parent", "r1", "input", p)
            link=Link(str(index),source,target,(source,target))
            if index == 0:
                reg.connect(link)
            else:
                with self.assertRaisesRegex(Invalid, "capacity"):
                    reg.connect(link)

    def test_roundtrip_preserves_nested_structure_links_and_digests(self):
        mosaic, _ = fixture()
        replay = Mosaic.from_dict(json.loads(json.dumps(mosaic.decompose())))
        self.assertEqual(mosaic.digest, replay.digest)
        self.assertEqual(mosaic.decompose(), replay.decompose())

    def test_nested_aliases_share_intermediate_capacity(self):
        leaf = Artifact.create("leaf", "r1", "worker", face_ports={"input": [port("p", "in", "s", "contract:flow:v1", 2)]})
        middle = Artifact.create("middle", "r1", "component", children=[leaf.ref],
            face_ports={"input": [port("p", "in", "s", "contract:flow:v1", 1)]},
            exposed_ports=[dict(face="input", port="p", child_endpoint=Endpoint("leaf", "r1", "input", "p").to_dict())])
        outer = Artifact.create("outer", "r1", "component", children=[middle.ref],
            face_ports={"input": [port(p, "in", "s", "contract:flow:v1") for p in ("p1", "p2")]},
            exposed_ports=[dict(face="input", port=p, child_endpoint=Endpoint("middle", "r1", "input", "p").to_dict()) for p in ("p1", "p2")])
        sender = Artifact.create("sender", "r1", "broker", face_ports={"output": [port("p", "out", "s", "contract:flow:v1", 2)]})
        source = Endpoint("sender", "r1", "output", "p")
        reg = Registry([leaf,middle,outer,sender])
        first,second = Endpoint("outer", "r1", "input", "p1"), Endpoint("outer", "r1", "input", "p2")
        reg.connect(Link("l1",source,first,(source,first)))
        with self.assertRaisesRegex(Invalid, "capacity"):
            reg.connect(Link("l2",source,second,(source,second)))


class ReducerTests(unittest.TestCase):
    def setUp(self):
        self.a = Artifact.create("assumption", "r1", "assumption")
        self.context = dict(shared_context_digest=sha256(b"source").hexdigest(), projection_digest=sha256(b"projection").hexdigest())
        self.reducer = OfflineReducer(self.a, {"ctx":self.context})
        self.message = delta_message("m1",self.a,"r2",dict(contract_ref="c2"),"ctx",**self.context)

    def test_duplicate_does_not_apply_twice(self):
        self.assertEqual(self.reducer.apply(self.message)["status"], "candidate_applied_offline")
        self.assertEqual(self.reducer.apply(self.message)["status"], "duplicate")
        self.assertEqual(len(self.reducer.history), 2)
        self.assertEqual(self.reducer.history[0].revision,"r1")

    def test_same_id_different_content_is_collision(self):
        self.reducer.apply(self.message)
        bad = deepcopy(self.message); bad["next_revision"]="r3"
        with self.assertRaisesRegex(Invalid, "collision"):
            self.reducer.apply(bad)

    def test_stale_base_causes_conflict_without_mutation(self):
        self.reducer.apply(self.message)
        stale=deepcopy(self.message); stale["message_id"]="m2"; stale["next_revision"]="r3"
        self.assertEqual(self.reducer.apply(stale)["status"],"conflict")
        self.assertEqual(self.reducer.current.revision,"r2")

    def test_missing_context_can_resume_with_exact_same_message(self):
        self.reducer.contexts.clear()
        self.assertEqual(self.reducer.apply(self.message)["status"],"needs_context")
        self.assertEqual(self.reducer.current.revision,"r1")
        self.reducer.contexts["ctx"] = self.context
        self.assertEqual(self.reducer.apply(self.message)["status"],"candidate_applied_offline")

    def test_authority_mutation_is_rejected(self):
        bad=delta_message("evil",self.a,"r2",dict(authority="admin"),"ctx",**self.context)
        with self.assertRaisesRegex(Invalid, "authority"):
            self.reducer.apply(bad)
        self.assertEqual(self.reducer.current.revision,"r1")

    def test_wrong_payload_digest_rejected(self):
        self.message["payload_bytes_sha256"]="0"*64
        with self.assertRaisesRegex(Invalid, "payload byte digest"):
            self.reducer.apply(self.message)

    def test_projection_is_not_interchangeable_with_shared_context(self):
        self.message["context"]["projection_digest"] = self.context["shared_context_digest"]
        self.assertEqual(self.reducer.apply(self.message)["status"],"needs_context")


class EvidenceAndEvolutionTests(unittest.TestCase):
    def test_archive_detects_payload_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"archive.jsonl"; archive=EvidenceArchive(path)
            archive.append(dict(event="one")); archive.append(dict(event="two"))
            self.assertEqual(archive.verify()["records"],2)
            records=path.read_text().splitlines(); record=json.loads(records[0]); record["payload"]["event"]="forged"; records[0]=json.dumps(record)
            path.write_text("\n".join(records)+"\n")
            with self.assertRaisesRegex(Invalid,"chain mismatch"):
                archive.verify()
            with self.assertRaises(Invalid):
                archive.append(dict(event="three"))

    def test_truncation_detection_requires_external_head(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"archive.jsonl"; archive=EvidenceArchive(path)
            archive.append(dict(event="one")); head=archive.append(dict(event="two"))["record_sha256"]
            path.write_text(path.read_text().splitlines()[0]+"\n")
            self.assertEqual(archive.verify()["records"],1)
            with self.assertRaisesRegex(Invalid,"anchored head"):
                archive.verify(head)

    def test_knowledge_cycle_terminates_and_history_is_preserved(self):
        graph=impact_fixture(); event=graph.impact("assumption","semantic change")
        self.assertEqual(len(event["affected"]),6)
        self.assertTrue(all(n["status"]=="needs_revalidation" for n in graph.nodes.values()))
        self.assertTrue(all(n["status"]=="valid" for n in graph.history[0]["previous_state"].values()))
        self.assertEqual(graph.nodes["evidence"]["ref"],"fixture:evidence:r1")

    def test_execution_cycle_rejected_without_altering_graph(self):
        graph=impact_fixture(); before=set(graph.edges)
        with self.assertRaisesRegex(Invalid,"execution dependency cycle"):
            graph.add_edge("tests","code","execution")
        self.assertEqual(before,graph.edges)


if __name__ == "__main__":
    unittest.main()
