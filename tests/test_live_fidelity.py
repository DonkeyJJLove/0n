import unittest
from lion_studio.live_fidelity import measure_fidelity


def file(sha=None, reason=None):
    return {"kind":"file", "sha256":sha, "reason":reason}


class FidelityTests(unittest.TestCase):
    def test_population_and_byte_denominators(self):
        model = {"A":file("a"), "B":file("b"), "C":file("c")}
        disk = {"A":file("a"), "B":file("x"), "D":file("d"), ".env":file(reason="PROTECTED_SOURCE")}
        full = measure_fidelity(model,disk,{"complete":True})
        self.assertEqual((full["presence"]["ratio"],full["bytes"]["ratio"],full["coverage"]["ratio"]),(.5,.5,1))
        self.assertEqual((full["only_disk"],full["only_model"],full["excluded_entries"]),(1,1,1))
        disk["B"] = file(reason="FILE_READ_FAILED")
        partial = measure_fidelity(model,disk,{"complete":False})
        self.assertEqual((partial["unknown_presence"],partial["only_model"],partial["unverified_pairs"]),(1,0,1))
        self.assertEqual((partial["bytes"]["ratio"],partial["coverage"]["ratio"]),(1,.5))
        self.assertIsNone(measure_fidelity({}, {}, {"complete":True})["presence"]["ratio"])

    def test_static_relation_needs_current_proof_and_both_endpoints(self):
        model = {k:file(k) for k in ("a","b")}
        nodes = [{"id":k, "source":{"path":k,"sha256":k}} for k in model]
        edge = {"source":"a","target":"b","source_ref":{"path":"a","sha256":"a"}}
        catalog = {"nodes":nodes, "relations":[edge,{"source":"a","target":"b"}]}
        current = measure_fidelity(model, model, {"complete":True}, catalog)["relations"]
        self.assertEqual((current["current"],current["design_only"]),(1,1))
        changed = measure_fidelity(model, {"a":file("a"),"b":file("other")}, {"complete":True}, catalog)
        self.assertEqual(changed["relations"]["stale"],1)
