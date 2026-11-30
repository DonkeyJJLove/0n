from __future__ import annotations

import ast
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lion_studio.importers import describe_file_interface, materialize, scan_sources, validate_file_interfaces


def blank():
    return {"schema": "lion.polyhedral.studio/v2", "project_id": "test-project", "name": "Źródła",
            "revision": 0, "frame": {"id": "frame", "version": "2", "assumptions": [], "metadata": {}},
            "artifacts": [], "relations": [], "relation_types": [], "groups": [],
            "metadata": {"hypotheses": [{"id": "h", "claim": "Badana możliwość", "falsifier": "Kontrprzykład"}]}}


def artifact(identifier="a", kind="component"):
    return {"id": identifier, "name": "Źródło / " + identifier, "kind": kind, "parent_id": None,
            "revision": 1, "position": [0, 0, 0], "size": 1, "parameters": {}, "tiles": [],
            "sources": [{"path": "LION/evidence/original.json", "sha256": "a" * 64, "status": "HISTORICAL"}],
            "metadata": {"hypotheses": [{"claim": "A", "alternatives": ["B"], "falsifier": "C"}],
                         "custom": {"nested": [1, None, False]}}}


class ImporterTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.root = self.base / "źródła projektu"
        self.root.mkdir()

    def put(self, name, content):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return target

    def source_snapshot(self):
        return {p.relative_to(self.root).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
                for p in self.root.rglob("*") if p.is_file() and not p.is_symlink()}

    def test_scan_preserves_project_sources_and_never_executes(self):
        self.put("pkg/__init__.py", "")
        self.put("pkg/a.py", "from . import b\nimport missing_external\nclass Klocek:\n    def metoda(self): pass\nraise RuntimeError('never execute')\n")
        self.put("pkg/b.py", "value = 3\n")
        self.put("LION/evidence/readback.bin", b"\x00\xffevidence")
        self.put("notes.md", "Założenie: źródło nie jest dowodem wykonania.\n")
        self.put(".git/ignored.py", "raise Exception()")
        self.put("node_modules/ignored.py", "raise Exception()")
        project = blank()
        original = deepcopy(project)
        before = self.source_snapshot()
        result = scan_sources(str(self.root), project)
        self.assertEqual(project, original)
        self.assertEqual(self.source_snapshot(), before)
        report = result["report"]
        self.assertFalse(report["claims"]["code_executed"])
        self.assertEqual(report["source_files"], 5)
        self.assertEqual(report["excluded_directories"], 2)
        self.assertEqual(result["project"]["metadata"], project["metadata"])
        self.assertTrue(any(a["kind"] == "evidence" for a in result["project"]["artifacts"]))
        self.assertTrue(any(a["name"] == "Klocek.metoda" for a in result["project"]["artifacts"]))
        imports = report["unresolved_imports"]
        self.assertEqual(len(imports), 2)
        self.assertTrue(all(x["resolution"] == "UNRESOLVED_RUNTIME" for x in imports))
        self.assertTrue(any(x["reason"] == "LOCAL_STATIC_CANDIDATE" for x in imports))
        self.assertTrue(any(x["reason"] == "AMBIGUOUS_OR_OUTSIDE_SCANNED_SCOPE" for x in imports))
        self.assertTrue(all(r["axes"]["evidence"] == "STATIC_CANDIDATE" for r in result["project"]["relations"]))
        self.assertTrue(all(a["axes"]["materialization"] == "DESIGN" for a in result["project"]["artifacts"]))

    def test_same_scan_deduplicates_candidates_without_mutating_input(self):
        self.put("a.py", "def task(): pass\n")
        first = scan_sources(str(self.root), blank())
        preserved = deepcopy(first["project"])
        second = scan_sources(str(self.root), first["project"])
        self.assertEqual(first["project"], preserved)
        self.assertEqual(second["report"]["added_artifacts"], 0)
        self.assertEqual(second["report"]["added_relations"], 0)
        self.assertEqual(first["report"]["inventory_digest"], second["report"]["inventory_digest"])

    def test_file_interface_exact_ast_signature_and_unresolved_refs(self):
        content = (
            "from absent import Thing as Alias\n"
            "@would_execute('decorator')\n"
            "async def run(a: 'Input', /, b: list[int] = make_default(), *args: str,\n"
            "              required: \"Gate\", optional: int = None, **kwargs: object) -> \"Result | None\":\n"
            "    raise RuntimeError('not executed')\n"
        )
        target = self.put("contract.py", content)
        self.put("LION/evidence/raw.bin", b"\x00\xff")
        before = self.source_snapshot()
        result = scan_sources(str(self.root), blank())
        node = next(a for a in result["project"]["artifacts"] if a["name"] == "contract.py")
        interface = node["metadata"]["file_interface"]
        self.assertEqual(interface["schema"], "lion.file-interface/v1")
        self.assertEqual(interface["path"], "contract.py")
        self.assertEqual(interface["sha256"], hashlib.sha256(target.read_bytes()).hexdigest())
        self.assertEqual(interface["bytes"], len(target.read_bytes()))
        self.assertEqual((interface["language"], interface["encoding"], interface["media_type"]), ("python", "utf-8", "text/x-python"))
        self.assertEqual((interface["effect"], interface["resolution"]), ("READ_ONLY_SOURCE", "STATIC_CANDIDATE"))
        self.assertEqual(interface["contract_refs"], [])
        signature = interface["exports"][0]["signature"]
        self.assertTrue(signature["async"])
        self.assertEqual(signature["decorators"], ["would_execute('decorator')"])
        self.assertEqual(signature["return_annotation"], '"Result | None"')
        arguments = signature["parameters"]
        self.assertEqual([(p["name"], p["kind"]) for p in arguments], [
            ("a", "POSITIONAL_ONLY"), ("b", "POSITIONAL_OR_KEYWORD"), ("args", "VAR_POSITIONAL"),
            ("required", "KEYWORD_ONLY"), ("optional", "KEYWORD_ONLY"), ("kwargs", "VAR_KEYWORD")])
        self.assertEqual(arguments[0]["annotation"], "'Input'")
        self.assertEqual(arguments[1]["default"], "make_default()")
        self.assertEqual(arguments[4]["default"], "None")
        self.assertTrue(arguments[4]["has_default"])
        self.assertFalse(arguments[3]["has_default"])
        self.assertEqual(interface["imports"][0]["resolution"], "UNRESOLVED_RUNTIME")
        self.assertEqual(interface["imports"][0]["alias"], "Alias")
        self.assertIn(interface["exports"][0]["symbol_ref"], {a["id"] for a in result["project"]["artifacts"]})
        binary = next(a["metadata"]["file_interface"] for a in result["project"]["artifacts"] if a["name"] == "raw.bin")
        self.assertIsNone(binary["encoding"])
        self.assertIsNone(binary["language"])
        self.assertEqual(binary["analysis"], "BYTES_ONLY")
        self.assertEqual(before, self.source_snapshot())

    def test_python_encoding_and_authored_contract_refs_survive_rescan(self):
        self.put("latin.py", "# coding: latin-1\ndef tache(nom: 'Texte' = 'café') -> str:\n    return nom\n".encode("latin-1"))
        first = scan_sources(str(self.root), blank())
        node = next(a for a in first["project"]["artifacts"] if a["name"] == "latin.py")
        interface = node["metadata"]["file_interface"]
        self.assertEqual(interface["encoding"], "iso-8859-1")
        self.assertEqual(interface["exports"][0]["signature"]["parameters"][0]["default"], "'café'")
        interface["contract_refs"] = ["contract:reviewed-binding"]
        node["metadata"]["hypotheses"] = [{"claim": "reviewed later", "falsifier": "a counterexample"}]
        original = deepcopy(first["project"])
        second = scan_sources(str(self.root), first["project"])
        rescanned = next(a for a in second["project"]["artifacts"] if a["id"] == node["id"])
        self.assertEqual(rescanned["metadata"]["file_interface"]["contract_refs"], ["contract:reviewed-binding"])
        self.assertEqual(rescanned["metadata"]["hypotheses"], node["metadata"]["hypotheses"])
        self.assertEqual(first["project"], original)

    def test_pure_file_interface_is_bounded_and_does_not_infer_identity_across_moves(self):
        data = b"def entry(value: int) -> int: return value\n"
        with patch("builtins.open", side_effect=AssertionError("no file IO")), patch("os.open", side_effect=AssertionError("no file IO")):
            first = describe_file_interface("pkg/source.py", data)
            moved = describe_file_interface("pkg/moved.py", data)
        self.assertEqual(first["sha256"], moved["sha256"])
        self.assertEqual(first["exports"][0]["signature"], moved["exports"][0]["signature"])
        self.assertNotEqual(first["exports"][0]["symbol_ref"], moved["exports"][0]["symbol_ref"])
        self.assertEqual(first["contract_refs"], [])
        for bad in ("../escape.py", "/absolute.py", "C:\\outside.py", "a/../outside.py", "a//b.py", "a\\b.py", "a/./b.py"):
            with self.subTest(path=bad), self.assertRaises(ValueError):
                describe_file_interface(bad, data)
        with patch("lion_studio.importers.MAX_FILE_BYTES", 1), self.assertRaises(ValueError):
            describe_file_interface("large.py", data)
        with self.assertRaises(ValueError):
            describe_file_interface("text.py", "not bytes")

    def test_manual_file_interface_json_is_validated_without_reading_paths(self):
        from lion_studio.model import validate_workspace
        from lion_studio.seeds import new_project
        self.put("contract.py", "import absent\ndef run(value: int = 1) -> int: return value\n")
        project = scan_sources(str(self.root), new_project("blank"))["project"]
        self.assertFalse([i for i in validate_workspace(project) if i["severity"] == "error"])
        self.assertEqual(validate_file_interfaces(project), [])
        file_id = next(a["id"] for a in project["artifacts"] if a["name"] == "contract.py")
        mutations = [
            (lambda x: x.update(schema="unrecognized/v9"), "FILE_INTERFACE_ENUM"),
            (lambda x: x.update(sha256="invalid"), "FILE_INTERFACE_SHA256"),
            (lambda x: x.update(sha256="b" * 64), "FILE_INTERFACE_SOURCE_SHA"),
            (lambda x: x.update(bytes=True), "FILE_INTERFACE_INTEGER"),
            (lambda x: x.update(bytes=-1), "FILE_INTERFACE_INTEGER"),
            (lambda x: x.update(bytes=x["bytes"] + 1), "FILE_INTERFACE_SOURCE_BYTES"),
            (lambda x: x.update(path="../outside.py"), "FILE_INTERFACE_PATH"),
            (lambda x: x.update(exports={}), "FILE_INTERFACE_ARRAY"),
            (lambda x: x.update(imports=[False]), "FILE_INTERFACE_RECORD"),
            (lambda x: x["exports"][0]["signature"]["parameters"][0].update(annotation=3), "FILE_INTERFACE_TEXT"),
            (lambda x: x["exports"][0]["signature"].update(parameters="call me"), "FILE_INTERFACE_ARRAY"),
            (lambda x: x["exports"][0].update(end_line=0), "FILE_INTERFACE_LINE_RANGE"),
            (lambda x: x["imports"][0].update(resolution="VERIFIED_RUNTIME"), "FILE_INTERFACE_ENUM"),
            (lambda x: x["imports"][0].update(source_sha256="c" * 64), "FILE_INTERFACE_IMPORT_SHA"),
            (lambda x: x.update(contract_refs=[3]), "FILE_INTERFACE_ARRAY_ITEM"),
        ]
        for mutate, expected in mutations:
            with self.subTest(code=expected):
                candidate = deepcopy(project)
                node = next(a for a in candidate["artifacts"] if a["id"] == file_id)
                mutate(node["metadata"]["file_interface"])
                json.dumps(candidate, allow_nan=False)  # Valid JSON is insufficient.
                before = deepcopy(candidate)
                with patch("builtins.open", side_effect=AssertionError("validator must not read files")), patch("os.open", side_effect=AssertionError("validator must not read files")):
                    issues = validate_workspace(candidate)
                self.assertIn(expected, {i["code"] for i in issues})
                self.assertEqual(candidate, before)
        missing = deepcopy(project)
        next(a for a in missing["artifacts"] if a["id"] == file_id)["metadata"]["file_interface"].pop("bytes")
        self.assertIn("FILE_INTERFACE_REQUIRED", {i["code"] for i in validate_file_interfaces(missing)})

    def test_file_interface_optional_fields_source_bytes_and_malformed_records(self):
        interface = describe_file_interface("a.py", b"def task(): pass\n")
        item = artifact()
        item["metadata"]["file_interface"] = interface
        item["sources"] = [{"path": "a.py", "sha256": interface["sha256"], "bytes": interface["bytes"]}]
        project = {"artifacts": [item]}
        self.assertEqual(validate_file_interfaces(project), [])
        item["sources"][0]["bytes"] += 1
        self.assertIn("FILE_INTERFACE_SOURCE_BYTES", {i["code"] for i in validate_file_interfaces(project)})
        for bad in (None, [], True, "bad", {"artifacts": [None, {"metadata": []}]}):
            self.assertIsInstance(validate_file_interfaces(bad), list)
        for bad in (None, [], False, "not a descriptor"):
            item["metadata"]["file_interface"] = bad
            self.assertIn("FILE_INTERFACE_TYPE", {i["code"] for i in validate_file_interfaces(project)})

    def test_symlink_directory_file_and_root_do_not_escape(self):
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "secret.py").write_text("outside_secret = 1\n")
        try:
            (self.root / "linked").symlink_to(outside, target_is_directory=True)
            (self.root / "linked.py").symlink_to(outside / "secret.py")
            shortcut = self.base / "shortcut"
            shortcut.symlink_to(self.root, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation not permitted on this platform")
        report = scan_sources(str(self.root), blank())["report"]
        self.assertEqual(report["files"], [])
        self.assertEqual(len([g for g in report["gaps"] if g["code"] == "SYMLINK_OR_ESCAPE_SKIPPED"]), 2)
        with self.assertRaises(ValueError):
            scan_sources(str(shortcut), blank())

    def test_file_total_count_and_workspace_limits_are_explicit(self):
        self.put("a.md", b"a" * 6)
        self.put("b.md", b"b" * 6)
        self.put("c.md", b"c" * 20)
        with patch("lion_studio.importers.MAX_FILE_BYTES", 10), patch("lion_studio.importers.MAX_TOTAL_BYTES", 10):
            report = scan_sources(str(self.root), blank())["report"]
        self.assertLessEqual(report["bytes_read"], 10)
        self.assertEqual({g["code"] for g in report["gaps"]}, {"TOTAL_BYTES_LIMIT", "FILE_SIZE_LIMIT"})
        report = scan_sources(str(self.root), blank(), limit=1)["report"]
        self.assertEqual(report["source_files"], 1)
        self.assertIn("FILE_COUNT_LIMIT", {g["code"] for g in report["gaps"]})
        project = blank()
        project["artifacts"] = [artifact("existing-" + str(i)) for i in range(500)]
        result = scan_sources(str(self.root), project)
        self.assertEqual(len(result["project"]["artifacts"]), 500)
        self.assertEqual(result["report"]["gaps"][0]["code"], "ARTIFACT_LIMIT")

    def test_invalid_syntax_and_unreadable_file_retain_gap(self):
        self.put("bad.py", "def broken(:\n")
        result = scan_sources(str(self.root), blank())
        self.assertEqual(result["report"]["files"][0]["analysis"], "AST_PARSE_FAILED")
        self.assertEqual(result["report"]["gaps"][0]["code"], "AST_PARSE_FAILED")
        with patch("lion_studio.importers.os.open", side_effect=PermissionError(13, "denied")):
            report = scan_sources(str(self.root), blank())["report"]
        self.assertEqual(report["files"], [])
        self.assertEqual(report["gaps"][0]["code"], "UNREADABLE")
        with self.assertRaises(ValueError):
            scan_sources(str(self.root / "missing"), blank())
        for bad in (0, True, 501, "150"):
            with self.subTest(limit=bad), self.assertRaises(ValueError):
                scan_sources(str(self.root), blank(), limit=bad)

    def test_materialization_paths_and_skeletons_treat_identifiers_as_data(self):
        attacks = ["../../outside", "C:\\Windows\\owned", "/tmp/owned", "x'\nraise RuntimeError('executed')\n#", "CON", "a/b"]
        project = blank()
        project["artifacts"] = [artifact(item) for item in attacks]
        original = deepcopy(project)
        before = set(self.base.rglob("*"))
        outputs = materialize(project)
        self.assertEqual(set(self.base.rglob("*")), before)
        self.assertEqual(project, original)
        for name, content in outputs.items():
            path = PurePosixPath(name)
            self.assertFalse(path.is_absolute())
            self.assertNotIn("..", path.parts)
            self.assertNotIn("\\", name)
            self.assertNotIn(":", name)
            self.assertIsInstance(content, str)
            if name.endswith(".py"):
                syntax = ast.parse(content)
                self.assertTrue(all(isinstance(n, ast.Assign) for n in syntax.body))
                self.assertFalse(any(isinstance(n, (ast.Call, ast.Import, ast.ImportFrom)) for n in ast.walk(syntax)))
        self.assertEqual(json.loads(outputs["project.snapshot.json"]), project)
        manifest = json.loads(outputs["manifest.json"])
        self.assertEqual(set(manifest["selected_artifact_ids"]), set(attacks))
        self.assertEqual(len(manifest["artifact_paths"]), len(attacks))
        for identity, path in manifest["artifact_paths"].items():
            descriptor = json.loads(outputs[path])
            self.assertEqual(descriptor["artifact"]["id"], identity)
            self.assertEqual(descriptor["artifact"]["metadata"], artifact(identity)["metadata"])
            self.assertEqual(descriptor["artifact"]["sources"], artifact(identity)["sources"])
        for name, expected in manifest["file_sha256"].items():
            self.assertEqual(hashlib.sha256(outputs[name].encode()).hexdigest(), expected)

    def test_materialization_selection_preserves_full_hypothesis_context(self):
        project = blank()
        project["artifacts"] = [artifact("selected"), artifact("context", "hypothesis")]
        project["relations"] = [{"id": "r", "source": {"artifact_id": "selected"},
                                 "target": {"artifact_id": "context"}, "modality": "possible",
                                 "polarity": "negative", "metadata": {"falsifier": "test"}}]
        outputs = materialize(project, ["selected"])
        self.assertEqual(json.loads(outputs["manifest.json"])["selected_artifact_ids"], ["selected"])
        snapshot = json.loads(outputs["project.snapshot.json"])
        self.assertEqual(snapshot["metadata"]["hypotheses"], project["metadata"]["hypotheses"])
        self.assertEqual(snapshot["relations"], project["relations"])
        self.assertEqual(len([p for p in outputs if p.endswith("descriptor.json")]), 1)
        with self.assertRaises(ValueError):
            materialize(project, ["unknown"])
        with self.assertRaises(ValueError):
            materialize(project, "selected")


if __name__ == "__main__":
    unittest.main()
