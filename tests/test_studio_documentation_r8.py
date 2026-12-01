import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from lion_studio.documentation_model import DocumentationModel, normalize_function_spec, render_function
from lion_studio.store import ConflictError, IntegrityError, digest
from lion_studio.workspace_db import connect_workspace


def function_spec(**changes):
    result = {"schema": "lion.function-spec/v1", "name": "affine", "source_path": "src/example.py",
              "inputs": [{"name": "x", "type": "number"}], "output": {"type": "number"},
              "operation": "affine", "parameters": {"factor": 2, "offset": 1}, "summary": "Przesunięcie żółwia"}
    result.update(changes)
    return result


class DocumentationModelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "source"
        self.root.mkdir()
        (self.root / "src").mkdir()
        (self.root / "docs/model").mkdir(parents=True)
        self.source = self.root / "src/example.py"
        self.doc = self.root / "docs/model/affine.json"
        self.source.write_text('"""Unexecuted source."""\n\ndef affine(x: float) -> float:\n    return x\n\nSENTINEL = 7\n', encoding="utf-8")
        self.doc.write_text(json.dumps(function_spec(), ensure_ascii=False), encoding="utf-8")
        self.workspace = Path(self.temp.name) / "workspace"
        self.model = DocumentationModel(self.workspace, self.root)

    def tearDown(self):
        self.temp.cleanup()

    def link(self, **changes):
        args = {"source_path": "src/example.py", "doc_path": "docs/model/affine.json", "symbol": "affine"}
        args.update(changes)
        return self.model.dispatch("link", args)["link"]

    def test_status_consumes_real_index_and_never_imports_entries(self):
        index = {"schema": "lion.documentation-index/v1", "links": [{"source_path": "src/example.py", "doc_path": "docs/model/affine.json"}]}
        (self.root / "docs/model/architecture.index.json").write_text(json.dumps(index), encoding="utf-8")
        status = self.model.dispatch("status")
        self.assertEqual(status["index"]["status"], "READ")
        self.assertEqual(status["links"], 0)
        self.assertEqual(status["knowledge_owner"], "KnowledgeStore")
        self.assertTrue(self.model.path.samefile(self.model.knowledge.path))

    def test_checkout_index_entries_can_be_linked_and_audited(self):
        project = Path(__file__).resolve().parents[1]
        model = DocumentationModel(self.workspace, project)
        status = model.dispatch("status")
        self.assertEqual(status["index"]["status"], "READ")
        self.assertEqual(status["links"], 0)
        entries = status["index"]["index"]["links"]
        self.assertTrue(entries)
        for entry in entries:
            with self.subTest(source=entry["source_path"], document=entry["doc_path"]):
                link = model.dispatch("link", entry)["link"]
                result = model.dispatch("audit", {"id": link["id"]})
                self.assertEqual(result["items"][0]["status"], "CURRENT")

    def test_link_versions_history_search_and_optimistic_conflict(self):
        first = self.link(artifact_id="registry:żółw", contract_refs=["contract:temperature/v2"])
        self.source.write_text("def affine(x: float, y: int = 1) -> float:\n    return x + y\n", encoding="utf-8")
        with self.assertRaises(ConflictError):
            self.link(expected_revision=0)
        second = self.link(expected_revision=1)
        reopened = DocumentationModel(self.workspace, self.root)
        self.assertEqual(reopened.history(first["id"])["items"], [first, second])
        self.assertEqual(reopened.list(query="example.py")["total"], 1)
        self.assertEqual(reopened.list(offset=1)["items"], [])
        self.assertEqual(first["source_signature"]["arguments"], "x: float")

    def test_audit_distinguishes_byte_drift_from_signature_drift(self):
        link = self.link()
        self.source.write_text(self.source.read_text().replace("return x", "return x * 2"), encoding="utf-8")
        drift = self.model.audit(link["id"])["items"][0]
        self.assertEqual(drift["reasons"], ["SOURCE_BYTES_CHANGED"])
        self.source.write_text("def affine(x: int) -> int:\n    return x\n", encoding="utf-8")
        self.assertIn("SIGNATURE_CHANGED", self.model.audit(link["id"])["items"][0]["reasons"])
        self.assertEqual(self.model.history(link["id"])["items"], [link])

    def test_missing_symbol_or_file_is_reported_without_fabrication(self):
        link = self.link()
        self.source.write_text("def other():\n    pass\n", encoding="utf-8")
        self.assertIn("SYMBOL_MISSING", self.model.audit(link["id"])["items"][0]["reasons"])
        self.source.unlink()
        self.assertIn("SOURCE_UNAVAILABLE", self.model.audit(link["id"])["items"][0]["reasons"])
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.model.reconcile_plan(link["id"])

    def test_materialization_produces_pinned_fullfile_plan_without_writing_or_execution(self):
        before = self.source.read_bytes()
        preview = self.model.dispatch("materialize-plan", {"doc_path": "docs/model/affine.json"})
        args = preview["source_plan_args"]
        self.assertEqual(preview["status"], "PREVIEW")
        self.assertEqual(args["kind"], "replace_text")
        self.assertEqual(args["expected_sha256"], hashlib.sha256(before).hexdigest())
        self.assertEqual(args["dependencies"], [{"path": "docs/model/affine.json", "sha256": hashlib.sha256(self.doc.read_bytes()).hexdigest()}])
        self.assertIn("return x * 2 + 1", args["content"])
        self.assertIn("SENTINEL = 7", args["content"])
        self.assertEqual(self.source.read_bytes(), before)
        self.assertFalse(preview["code_executed"])

    def test_preview_rejects_stale_optional_pins(self):
        with self.assertRaises(ConflictError):
            self.model.materialize_plan("docs/model/affine.json", expected_doc_hash="0" * 64)
        with self.assertRaises(ValueError):
            self.model.materialize_plan("docs/model/affine.json", expected_source_hash="arbitrary")

    def test_reconcile_adds_only_observation_and_lineage_and_pins_both_files(self):
        link = self.link()
        old_doc = self.doc.read_bytes()
        self.source.write_text("def affine(x: int, y: int = 0) -> int:\n    return x + y\n", encoding="utf-8")
        preview = self.model.reconcile_plan(link["id"], expected_revision=1)
        candidate = json.loads(preview["source_plan_args"]["content"])
        self.assertEqual(candidate["operation"], "affine")
        self.assertEqual(candidate["inputs"], function_spec()["inputs"])
        self.assertEqual(candidate["observed_signature"]["arguments"], "x: int, y: int=0")
        self.assertEqual(len(candidate["lineage"]), 1)
        self.assertEqual(candidate["lineage"][0]["previous_doc_sha256"], hashlib.sha256(old_doc).hexdigest())
        self.assertEqual(preview["source_plan_args"]["dependencies"][0]["path"], "src/example.py")
        self.assertEqual(self.doc.read_bytes(), old_doc)
        self.assertFalse(preview["semantic_specification_changed"])

    def test_reconcile_blocks_document_edit_and_stale_link_revision(self):
        link = self.link()
        with self.assertRaises(ConflictError):
            self.model.reconcile_plan(link["id"], expected_revision=2)
        self.doc.write_text(self.doc.read_text() + "\n", encoding="utf-8")
        with self.assertRaises(ConflictError):
            self.model.reconcile_plan(link["id"])

    def test_source_analysis_never_imports_executable_module(self):
        marker = self.root / "executed"
        self.source.write_text(f"from pathlib import Path\nPath({str(marker)!r}).write_text('bad')\n\ndef affine(x):\n    return x\n", encoding="utf-8")
        self.link()
        self.assertFalse(marker.exists())

    def test_nested_symbols_can_be_observed_but_not_materialized(self):
        self.source.write_text("class A:\n    def affine(self, x):\n        return x\n", encoding="utf-8")
        link = self.link(symbol="A.affine")
        self.assertEqual(link["source_signature"]["symbol"], "A.affine")
        with self.assertRaises(ValueError):
            self.model.materialize_plan("docs/model/affine.json")

    def test_decorators_async_ambiguous_symbols_and_invalid_ast_are_rejected(self):
        for text in ("@decorator\ndef affine(x):\n    return x\n", "async def affine(x):\n    return x\n", "def affine(x):\n    return x\ndef affine(x):\n    return x\n", "def broken(:\n"):
            self.source.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                self.model.materialize_plan("docs/model/affine.json")

    def test_non_python_is_byte_profile_without_false_symbol_support(self):
        (self.root / "src/example.js").write_text("export const f = (x) => x;", encoding="utf-8")
        link = self.link(source_path="src/example.js", symbol="")
        self.assertEqual(link["profile"], "UTF8_BYTES_ONLY")
        self.assertIsNone(link["source_signature"])
        with self.assertRaises(ValueError):
            self.link(source_path="src/example.js", symbol="f")

    def test_paths_protected_data_symlinks_and_limits(self):
        for path in ("../outside.py", "/tmp/x.py", "src\\example.py", "C:/x.py", "workspace/secrets.txt"):
            with self.assertRaises(ValueError):
                self.link(source_path=path)
        with self.assertRaises(ValueError):
            self.link(doc_path="src/example.py")
        try:
            (self.root / "src/link.py").symlink_to(self.source)
        except OSError:
            pass
        else:
            with self.assertRaises(ValueError):
                self.link(source_path="src/link.py")
        self.source.write_bytes(b"x" * (1024 * 1024 + 1))
        with self.assertRaises(ValueError):
            self.link()

    def test_knowledge_is_referenced_by_existing_store_revision_not_duplicated(self):
        known = self.model.knowledge.save({"title": "Istniejący opis", "target_ref": {"project_id": "p", "artifact_id": "a", "project_revision": 1}})
        link = self.link(knowledge_ref={"id": known["id"], "revision": 1})
        self.assertEqual(link["knowledge_ref"]["document_sha256"], digest(known))
        self.assertEqual(self.model.knowledge.list()["total"], 1)
        with self.assertRaises(KeyError):
            self.link(knowledge_ref={"id": "missing", "revision": 1}, expected_revision=1)
        updated = copy.deepcopy(known)
        updated["title"] = "Nowa rewizja opisu"
        self.model.knowledge.save(updated, expected_revision=1)
        self.assertEqual(self.model.audit(link["id"])["items"][0]["reasons"], ["KNOWLEDGE_HEAD_CHANGED"])

    def test_tampered_history_is_not_returned_as_trusted(self):
        link = self.link()
        with connect_workspace(self.workspace) as db:
            db.execute("UPDATE documentation_links SET document_digest=?", ("0" * 64,))
        with self.assertRaises(IntegrityError):
            self.model.get(link["id"])

    def test_json_duplicates_and_nonfinite_parameters_are_rejected(self):
        self.doc.write_text('{"schema":"lion.function-spec/v1","schema":"lion.function-spec/v1"}', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.model.materialize_plan("docs/model/affine.json")
        for value in (float("nan"), float("inf"), True, "__import__('os')", 10**100):
            with self.assertRaises(ValueError):
                normalize_function_spec(function_spec(parameters={"factor": value, "offset": 1}))

    def test_finite_numeric_compiler_rejects_injected_identifiers_and_type_mismatch(self):
        for value in ("x; bad()", "for", "f(x)"):
            with self.assertRaises(ValueError):
                render_function(function_spec(name=value))
        with self.assertRaises(ValueError):
            render_function(function_spec(output={"type": "integer"}))
        with self.assertRaises(ValueError):
            render_function(function_spec(operation="eval"))
        with self.assertRaises(ValueError):
            render_function(function_spec(parameters={"factor": 2, "offset": 1, "extra": 3}))

    def test_finite_numeric_compiler_all_four_operations_and_no_input_mutation(self):
        for operation, inputs, params, expected in (
            ("identity", [{"name": "x", "type": "number"}], {}, "return x"),
            ("scale", [{"name": "x", "type": "number"}], {"factor": 3}, "return x * 3"),
            ("affine", [{"name": "x", "type": "number"}], {"factor": 2, "offset": 1}, "return x * 2 + 1"),
            ("add", [{"name": "x", "type": "number"}, {"name": "y", "type": "number"}], {}, "return x + y")):
            spec = function_spec(operation=operation, inputs=inputs, parameters=params)
            before = copy.deepcopy(spec)
            self.assertIn(expected, render_function(spec))
            self.assertEqual(spec, before)

    def test_generated_numeric_fixture_executes_the_declared_arithmetic(self):
        # Only trusted output of our finite compiler is executed in this test.
        # Inspected repository modules are never imported by DocumentationModel.
        cases = [(function_spec(operation="identity", parameters={}), (-3.5,), -3.5),
                 (function_spec(operation="scale", parameters={"factor": -2}), (3.5,), -7),
                 (function_spec(parameters={"factor": -2, "offset": 5}), (3.5,), -2),
                 (function_spec(operation="add", parameters={}, inputs=[{"name": "x", "type": "number"}, {"name": "y", "type": "number"}]), (3.5, -4), -0.5)]
        for specification, arguments, expected in cases:
            namespace = {}
            exec(compile(render_function(specification), "finite-numeric-fixture", "exec"), namespace)
            self.assertEqual(namespace["affine"](*arguments), expected)

    def test_ast_conditional_definition_and_decorator_observation(self):
        self.source.write_text("if enabled:\n    @contract(version=1)\n    def affine(x):\n        return x\n", encoding="utf-8")
        link = self.link()
        self.assertEqual(link["source_signature"]["decorators"], ["contract(version=1)"])
        self.source.write_text(self.source.read_text().replace("version=1", "version=2"), encoding="utf-8")
        self.assertIn("SIGNATURE_CHANGED", self.model.audit(link["id"])["items"][0]["reasons"])

    def test_dispatch_rejects_unknown_operations_and_arguments(self):
        with self.assertRaises(ValueError):
            self.model.dispatch("execute", {})
        with self.assertRaises(ValueError):
            self.model.dispatch("status", {"anything": 1})
        with self.assertRaises(ValueError):
            self.model.dispatch("materialize-plan", {"code": "bad"})

    def test_real_source_broker_materializes_readbacks_restores_and_reports_drift(self):
        from lion_studio.source_workspace import SourceWorkspace
        broker = SourceWorkspace(self.workspace, self.root)
        link = self.link()
        before = self.source.read_bytes()
        preview = self.model.materialize_plan("docs/model/affine.json")
        plan = broker.plan(**preview["source_plan_args"])
        receipt = broker.execute(plan["plan_id"], plan["plan_digest"])
        self.assertEqual(receipt["status"], "APPLIED")
        self.assertTrue(receipt["readback"]["verified"])
        self.assertIn(b"return x * 2 + 1", self.source.read_bytes())
        self.assertEqual(self.model.audit(link["id"])["items"][0]["reasons"], ["SOURCE_BYTES_CHANGED"])
        broker.restore(receipt["receipt_id"], receipt["receipt_digest"])
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(self.model.audit(link["id"])["items"][0]["status"], "CURRENT")

    def test_real_source_broker_rejects_doc_dependency_changed_after_plan(self):
        from lion_studio.source_workspace import SourceWorkspace, SourceConflict
        broker = SourceWorkspace(self.workspace, self.root)
        before = self.source.read_bytes()
        preview = self.model.materialize_plan("docs/model/affine.json")
        plan = broker.plan(**preview["source_plan_args"])
        self.doc.write_text(self.doc.read_text().replace('Przesunięcie', 'Zmiana'), encoding="utf-8")
        with self.assertRaises(SourceConflict):
            broker.execute(plan["plan_id"], plan["plan_digest"])
        self.assertEqual(self.source.read_bytes(), before)

    def test_real_source_broker_rejects_source_dependency_changed_before_doc_effect(self):
        from lion_studio.source_workspace import SourceWorkspace, SourceConflict
        broker = SourceWorkspace(self.workspace, self.root)
        link = self.link()
        before = self.doc.read_bytes()
        preview = self.model.reconcile_plan(link["id"])
        plan = broker.plan(**preview["source_plan_args"])
        self.source.write_text(self.source.read_text().replace("return x", "return x + 1"), encoding="utf-8")
        with self.assertRaises(SourceConflict):
            broker.execute(plan["plan_id"], plan["plan_digest"])
        self.assertEqual(self.doc.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
