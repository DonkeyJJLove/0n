from hashlib import sha1, sha256
from pathlib import Path
import unittest

from lion_studio.lpcl import (
    LPCLCompileError, MAX_SOURCE_BYTES, compile_program,
    compiler_provenance, default_program,
)


class CanonicalLPCLTests(unittest.TestCase):
    def test_default_compiles_real_ir_and_declared_phase_contracts(self):
        result = compile_program(default_program())
        self.assertEqual(result["status"], "CANONICAL_COMPILED")
        self.assertEqual(result["dialect"], "LPCL/1.2")
        self.assertEqual(result["phase_count"], 3)
        self.assertEqual(result["process_ir"]["initial_state"], "PHASE_0")
        self.assertEqual(len(result["phase_contracts"]), 3)
        self.assertTrue(all(x["contract_source"] == "DECLARED" for x in result["phase_contracts"]))
        self.assertEqual(result["phase_contracts"][1]["execution_class"], "MUTATE")
        self.assertEqual(result["phase_contracts"][1]["effect_ceiling"], "BOUNDED_LOCAL")
        self.assertEqual(result["fleet_mission_ir"]["fleet_class"], "HYBRID")
        self.assertEqual(result["preflight"]["mission_readiness"], "WAITING_FOR_CAPABILITIES")
        self.assertEqual(result["runtime_binding"], "UNBOUND")
        for field in ("authority_effect", "runtime_effect", "execution_effect"):
            self.assertEqual(result[field], "NONE")

    def test_authored_bytes_and_semantic_ir_have_distinct_digests(self):
        source = default_program()
        base = compile_program(source)
        commented = compile_program("# dodatkowy komentarz\n" + source)
        windows = compile_program(source.replace("\n", "\r\n"))
        self.assertEqual(base["source_digest"], sha256(source.encode("utf-8")).hexdigest())
        self.assertNotEqual(base["source_digest"], commented["source_digest"])
        self.assertNotEqual(base["source_digest"], windows["source_digest"])
        self.assertEqual(base["process_ir_digest"], commented["process_ir_digest"])
        self.assertEqual(base["process_ir_digest"], windows["process_ir_digest"])
        self.assertEqual(base, compile_program(source))

    def test_missing_explicit_contract_rejected_by_canonical_compiler(self):
        with self.assertRaisesRegex(LPCLCompileError, "COMPLETION"):
            compile_program(default_program().replace("COMPLETION=CANDIDATE=OBSERVED\n", ""))

    def test_unknown_control_field_and_noncontiguous_phase_rejected(self):
        for source in (
            default_program().replace("REPLAY_POLICY=IDEMPOTENT", "REPLAY_POLICY_TYPO=IDEMPOTENT", 1),
            default_program().replace("PHASE_1=", "PHASE_5="),
        ):
            with self.assertRaises(LPCLCompileError):
                compile_program(source)

    def test_role_and_action_contract_rules_are_enforced(self):
        for source in (
            default_program().replace("ROLE=BUILDER", "ROLE=DESIGNER"),
            default_program().replace("OPERATOR=EMIT_ACTION_INTENT", "OPERATOR=OBSERVE"),
            default_program().replace("RETRY_MAX_ATTEMPTS=0", "RETRY_MAX_ATTEMPTS=101", 1),
        ):
            with self.assertRaises(LPCLCompileError):
                compile_program(source)

    def test_effect_claims_and_unbounded_input_rejected(self):
        invalid = [None, "", "RUN=bad\x00", "#" * (MAX_SOURCE_BYTES + 1), "\ud800"]
        invalid.append(default_program().replace("RUNTIME_EFFECT=NONE", "RUNTIME_EFFECT=ACTIVE"))
        invalid.append(default_program().replace("AUTHORITY_EFFECT=NONE", "AUTHORITY_EFFECT=ALLOW"))
        invalid.append(default_program().replace("TERMINATION=COMPLETE_ON_DONE", "TERMINATION=FOREVER"))
        invalid.append(default_program().replace("LINEAGE=\nstudio:authored-candidate", "LINEAGE="))
        for source in invalid:
            with self.subTest(source=repr(source)[:90]), self.assertRaises(LPCLCompileError):
                compile_program(source)

    def test_legacy_11_remains_safe_and_is_identified(self):
        result = compile_program(default_program().replace("LPCL_VERSION=1.2", "LPCL_VERSION=1.1"))
        self.assertEqual(result["dialect"], "LPCL/1.1")
        self.assertTrue(all(x["contract_source"] == "LEGACY_INFERRED_SAFE" for x in result["phase_contracts"]))
        self.assertTrue(all(x["effect_ceiling"] == "NONE" for x in result["phase_contracts"]))
        self.assertTrue(any("LEGACY_INFERRED_SAFE" in x for x in result["warnings"]))

    def test_vendor_content_matches_source_provenance(self):
        provenance = compiler_provenance()
        self.assertEqual(provenance["commit"], "d367e47cf4f72e450cc212908b2cdfed14ceb805")
        vendor = Path(__file__).resolve().parents[1] / "src/lion_studio/_vendor/lion_canonical"
        for record in provenance["files"]:
            content = (vendor / record["filename"]).read_bytes()
            self.assertEqual(sha256(content).hexdigest(), record["vendored_sha256"])
            if record["modified"]:
                content = content.split(b"\n", 2)[2]
                content = content.replace(b"from .process_ir import", b"from cyber_lion.contracts.process_ir import")
                content = content.replace(b"from .phase_execution_contract import", b"from cyber_lion.contracts.phase_execution_contract import")
                content = content.replace(b"from .fleet_mission import", b"from cyber_lion.process_language.fleet_mission import")
            self.assertEqual(sha256(content).hexdigest(), record["upstream_sha256"])
            git_blob = sha1(b"blob " + str(len(content)).encode("ascii") + b"\0" + content).hexdigest()
            self.assertEqual(git_blob, record["upstream_blob_sha1"])


if __name__ == "__main__":
    unittest.main()
