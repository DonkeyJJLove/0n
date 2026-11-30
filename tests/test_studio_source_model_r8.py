from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.model import FACES, validate_workspace
from lion_studio.source_model import project_source_reading, QUALIFICATION
from lion_studio.source_workspace import SourceWorkspace
from lion_studio.structural_geometry import analyze_layout


def reading(path, text, **extra):
    return {"path": path, "text": text, "kind": "file",
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), **extra}


def symbols(model):
    return {record["metadata"]["self_source"]["qualified_name"]: record
            for record in model["artifacts"] if record["kind"] in ("class", "method", "function", "section")}


class SourceModelR8Tests(unittest.TestCase):
    def assertValid(self, model):
        self.assertEqual([issue for issue in validate_workspace(model) if issue["severity"] == "error"], [])
        self.assertTrue(all(relation["gate"] == {"op": "literal", "value": False} for relation in model["relations"]))
        self.assertTrue(all({tile["face"] for tile in record["tiles"]} == set(FACES) for record in model["artifacts"]))

    def test_real_two_file_reading_models_callers_imports_contract_body_and_typed_ports(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            root, workspace = folder / "source", folder / "workspace"
            root.mkdir()
            text = '''from utilities import scale

def helper(x: int) -> int:
    return x + 1

@contract("declared-only")
def main(value: int = 7, *, label: str = "a") -> int:
    """Public entry documentation."""
    return helper(scale(value))

class Engine:
    def run(self, value: int) -> int:
        return main(value)
'''
            (root / "core.py").write_text(text, encoding="utf-8")
            (root / "caller.py").write_text('from core import main\n\ndef launch():\n    return main(4)\n', encoding="utf-8")
            (root / "utilities.py").write_text('raise RuntimeError("MUST_NOT_IMPORT")\n\ndef scale(x):\n    return x * 2\n', encoding="utf-8")
            provider = SourceWorkspace(workspace, root)
            source = provider.analyze("core.py", {"qualified_name": "main", "line": 7})
            before = deepcopy(source)
            result = project_source_reading(source, root, {"qualified_name": "main", "line": 7})
            model, declarations = result["project"], symbols(result["project"])
            self.assertEqual(source, before)
            self.assertValid(model)
            self.assertEqual(result["qualification"], QUALIFICATION)
            main = declarations["main"]
            self.assertEqual(model["metadata"]["initial_scope"], main["id"])
            self.assertEqual(main["parameters"]["value"]["type"], "integer")
            self.assertEqual(main["parameters"]["value"]["value"], 7)
            self.assertEqual(main["parameters"]["label"]["value"], "a")
            self.assertEqual(main["metadata"]["signature"]["return_annotation"], "int")
            self.assertEqual(main["metadata"]["self_source"]["start_line"], 6)
            self.assertEqual(main["metadata"]["self_source"]["sha256"], source["sha256"])
            inputs = next(tile["ports"] for tile in main["tiles"] if tile["face"] == "input")
            self.assertEqual({port["id"] for port in inputs}, {"value", "label"})
            children = [record for record in model["artifacts"] if record["parent_id"] == main["id"]]
            self.assertTrue({"contract", "document", "code_fragment", "call_site"} <= {record["kind"] for record in children})
            self.assertEqual(declarations["Engine.run"]["parent_id"], declarations["Engine"]["id"])
            target = next(record for record in model["artifacts"] if record["metadata"].get("candidate_path") == "utilities.py")
            self.assertEqual(target["metadata"]["resolution"], "UNRESOLVED_IMPORT_TARGET")
            self.assertEqual(target["sources"][0]["path"], "core.py")
            self.assertEqual(target["sources"][0]["sha256"], source["sha256"])
            self.assertTrue(any(record["kind"] == "file_reference" and record["metadata"]["self_source"]["path"] == "caller.py" for record in model["artifacts"]))
            self.assertTrue(any(edge["kind"] == "calls_to" and edge["target"]["artifact_id"] == main["id"] for edge in model["relations"]))
            self.assertTrue(any(edge["kind"] == "calls" and edge["target"]["artifact_id"] == declarations["helper"]["id"] for edge in model["relations"]))
            geometric = analyze_layout(model, {"apply": True})
            self.assertEqual(geometric["project"]["project_id"], model["project_id"])
            self.assertValid(geometric["project"])

    def test_projection_never_opens_root_or_evaluates_default_decorator_and_body(self):
        text = '''@__import__("never_execute").decorate()
def operation(value: int = __import__("never_execute").produce()):
    """Documentation remains data."""
    return __import__("never_execute").perform(value)
'''
        source = reading("module.py", text)
        with patch("builtins.open", side_effect=AssertionError("Projection attempted IO")):
            result = project_source_reading(source, "/root-that-does-not-exist")
        operation = symbols(result["project"])["operation"]
        self.assertIsNone(operation["parameters"]["value"]["value"])
        self.assertIn('__import__("never_execute")', operation["parameters"]["value"]["default_expression"])
        self.assertFalse(result["coverage"]["source_root_opened"])
        self.assertFalse(result["coverage"]["source_code_executed"])
        self.assertValid(result["project"])

    def test_lexical_nested_function_calls_are_owned_by_the_deepest_definition(self):
        text = '''def outer(x):
    def inner(value):
        return value
    return inner(x)

def other():
    return unknown(1)
'''
        result = project_source_reading(reading("nested.py", text), "namespace")
        model, declarations = result["project"], symbols(result["project"])
        self.assertEqual(declarations["outer.inner"]["parent_id"], declarations["outer"]["id"])
        edge = next(record for record in model["relations"] if record["kind"] == "calls" and record["target"]["artifact_id"] == declarations["outer.inner"]["id"])
        self.assertEqual(edge["metadata"]["caller_artifact_id"], declarations["outer"]["id"])
        unresolved = [record for record in model["artifacts"] if record["metadata"].get("resolution") == "UNRESOLVED_DYNAMIC_OR_EXTERNAL"]
        self.assertTrue(any(record["name"] == "Cel · unknown" for record in unresolved))
        self.assertValid(model)

    def test_markdown_sections_retain_source_spans_parent_and_nonempty_content(self):
        text = '# Architecture\nOverview.\n\n## Contracts\nContract details.\n```python\n# not a heading\n```\n\n## Evolution\nChanges.\n'
        source = reading("docs/architecture.md", text)
        result = project_source_reading(source, "namespace", {"qualified_name": "Architecture / Contracts", "line": 4})
        model, declarations = result["project"], symbols(result["project"])
        self.assertEqual(set(declarations), {"Architecture", "Architecture / Contracts", "Architecture / Evolution"})
        selected = declarations["Architecture / Contracts"]
        self.assertEqual(selected["parent_id"], declarations["Architecture"]["id"])
        self.assertEqual(model["metadata"]["initial_scope"], selected["id"])
        children = [record for record in model["artifacts"] if record["parent_id"] == selected["id"]]
        self.assertTrue(any('Contract details.' in record["description"] for record in children))
        self.assertEqual(selected["metadata"]["self_source"]["sha256"], source["sha256"])
        self.assertValid(model)

    def test_empty_function_has_contract_and_body_while_nonparsed_text_has_content(self):
        result = project_source_reading(reading("empty.py", 'def nothing():\n    pass\n'), "namespace")
        function = symbols(result["project"])["nothing"]
        self.assertTrue(any(record["parent_id"] == function["id"] and record["kind"] == "contract" for record in result["project"]["artifacts"]))
        text = project_source_reading(reading("data.json", '{"answer":42}'), "namespace")
        self.assertTrue(any(record["kind"] == "document_fragment" and '42' in record["description"] for record in text["project"]["artifacts"]))
        broken = project_source_reading(reading("broken.py", 'def broken(:\n'), "namespace")
        self.assertTrue(broken["coverage"]["diagnostics"])
        self.assertEqual(len(broken["project"]["artifacts"]), 2)
        self.assertValid(broken["project"])

    def test_fragments_cannot_be_mistaken_for_deletable_files_or_exact_symbols(self):
        result = project_source_reading(reading("module.py", 'def main():\n    """Doc."""\n    return external()\n'), "namespace")
        model = result["project"]
        fragments = [record for record in model["artifacts"] if record["metadata"]["source_workspace"]["fragment"]]
        self.assertTrue(fragments)
        self.assertTrue(all(record["metadata"]["source_workspace"]["deletable"] is False for record in fragments))
        self.assertTrue(symbols(model)["main"]["metadata"]["source_workspace"]["deletable"])

    def test_source_pins_wrong_symbol_and_bad_relative_paths_fail_closed(self):
        source = reading("main.py", 'def operation():\n    pass\n')
        changed = deepcopy(source)
        changed["text"] += '# changed\n'
        with self.assertRaisesRegex(ValueError, "SHA256_MISMATCH"):
            project_source_reading(changed, "namespace")
        with self.assertRaisesRegex(ValueError, "SYMBOL_NOT_UNIQUELY"):
            project_source_reading(source, "namespace", {"qualified_name": "operation", "line": 3})
        for path in ("../main.py", "/main.py", "C:\\main.py", "a//main.py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                project_source_reading(reading(path, "pass\n"), "namespace")

    def test_parameter_and_local_assignment_shadow_global_declarations(self):
        text = 'def f():\n    return 1\n\ndef parameter(f):\n    return f()\n\ndef assigned():\n    f = factory()\n    return f()\n'
        model = project_source_reading(reading("shadow.py", text), "namespace")["project"]
        declared_f = symbols(model)["f"]["id"]
        calls = [edge for edge in model["relations"] if edge["kind"] == "calls"]
        self.assertFalse(any(edge["target"]["artifact_id"] == declared_f for edge in calls))
        self.assertEqual(sum(edge["metadata"]["resolution"] == "PARAMETER_OR_LOCAL_BINDING_UNRESOLVED" for edge in calls), 2)
        self.assertValid(model)

    def test_bare_method_name_skips_class_namespace_but_self_member_is_explicit_candidate(self):
        text = 'class C:\n    def g(self):\n        return 1\n    def f(self):\n        g()\n        return self.g()\n'
        model = project_source_reading(reading("class_scope.py", text), "namespace")["project"]
        declared_g = symbols(model)["C.g"]["id"]
        targets = [edge for edge in model["relations"] if edge["kind"] == "calls" and edge["target"]["artifact_id"] == declared_g]
        self.assertEqual(len(targets), 1)
        site = next(record for record in model["artifacts"] if record["id"] == targets[0]["source"]["artifact_id"])
        self.assertEqual(site["metadata"]["call_expression"]["target"], "self.g")
        self.assertTrue(any(edge["metadata"].get("resolution") == "UNRESOLVED_DYNAMIC_OR_EXTERNAL" for edge in model["relations"]))
        self.assertValid(model)

    def test_bounded_large_file_prioritizes_selected_late_symbol_and_reports_omissions(self):
        text = '\n'.join(f'def f{i}():\n    return external({i})\n' for i in range(250))
        line = next(index for index, content in enumerate(text.splitlines(), 1) if content.startswith('def f249('))
        result = project_source_reading(reading("many.py", text), "namespace", {"qualified_name": "f249", "line": line})
        model = result["project"]
        self.assertLessEqual(len(model["artifacts"]), 450)
        self.assertLessEqual(len(model["relations"]), 2000)
        self.assertTrue(result["coverage"]["truncated"])
        self.assertIn("f249", symbols(model))
        selected = symbols(model)["f249"]
        self.assertEqual(model["metadata"]["initial_scope"], selected["id"])
        self.assertTrue(any(record["parent_id"] == selected["id"] for record in model["artifacts"]))
        self.assertValid(model)

    def test_deterministic_identity_and_versioned_source_bytes_are_separate(self):
        first = project_source_reading(reading("module.py", 'def operation(x):\n    return x\n'), "namespace")
        repeat = project_source_reading(reading("module.py", 'def operation(x):\n    return x\n'), "namespace")
        changed = project_source_reading(reading("module.py", 'def operation(x):\n    return x + 1\n'), "namespace")
        self.assertEqual(first, repeat)
        self.assertEqual(first["project"]["project_id"], changed["project"]["project_id"])
        self.assertEqual(symbols(first["project"])["operation"]["id"], symbols(changed["project"])["operation"]["id"])
        self.assertNotEqual(first["coverage"]["source_sha256"], changed["coverage"]["source_sha256"])
        relocated = project_source_reading(reading("module.py", '# a comment\n\ndef operation(x):\n    return x\n'), "namespace")
        self.assertEqual(symbols(first["project"])["operation"]["id"], symbols(relocated["project"])["operation"]["id"])
        self.assertNotEqual(symbols(first["project"])["operation"]["metadata"]["self_source"]["line"],
                            symbols(relocated["project"])["operation"]["metadata"]["self_source"]["line"])
        json.dumps(changed, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
