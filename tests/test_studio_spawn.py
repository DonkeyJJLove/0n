"""A prepared source candidate is a real bounded file effect, never activation."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.spawn import MANIFEST_PATH, RUNTIME_EFFECT, prepare_candidate
from lion_studio.studio_broker import BrokerConflict, StudioBroker


class RecordingBroker(StudioBroker):
    def __init__(self, workspace):
        self.calls = []
        super().__init__(workspace)

    def create_binding(self, config=None):
        self.calls.append("binding.create")
        return super().create_binding(config)

    def propose(self, request):
        self.calls.append("propose")
        return super().propose(request)

    def execute(self, plan_id, plan_digest, expected_generation):
        self.calls.append("execute")
        return super().execute(plan_id, plan_digest, expected_generation)


class StudioSpawnTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "editable"
        self.root.mkdir()
        self.put("run_studio.py", "raise RuntimeError('SOURCE_MUST_NOT_EXECUTE')\n")
        self.put("pyproject.toml", '[project]\nname = "fixture-studio"\n')
        self.put("README.md", "Źródła kandydata\n")
        self.put("src/lion_studio/__init__.py", "")
        self.put("src/lion_studio/model.py", "VALUE = 7\n")
        self.put("src/lion_studio/web/app.js", "const value = 7;\n")
        self.put("configs/self-model.json", '{"schema":"fixture"}\n')
        self.put("specs/example.schema.json", '{"type":"object"}\n')
        self.put("src/lion_studio/data/catalog.json.gz", b"\x1f\x8b\x00binary")
        self.put("configs/token.json", '{"secret":"DO_NOT_COPY"}')
        self.put("workspace/private.txt", "DO_NOT_COPY")
        self.put("docs/legacy-lion/old.py", "DO_NOT_COPY")
        self.put("backups/old.py", "DO_NOT_COPY")
        self.put(".git/config", "DO_NOT_COPY")
        self.put("MANIFEST.json", '{"stale":true,"sha256":"wrong"}')
        self.owner = RecordingBroker(Path(self.temp.name) / "workspace")

    def put(self, path, content):
        destination = self.root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))

    def snapshot(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes()
                for path in self.root.rglob("*") if path.is_file()}

    def prepare(self, **arguments):
        return prepare_candidate({"binding_id": "candidate", **arguments}, source_root=self.root, broker=self.owner)

    def test_real_copy_uses_existing_broker_and_verifies_every_byte_without_source_or_runtime_effect(self):
        before = self.snapshot()
        with patch("subprocess.Popen", side_effect=AssertionError("no executor")), \
                patch("os.system", side_effect=AssertionError("no shell")):
            result = self.prepare()
        self.assertEqual(self.owner.calls, ["binding.create", "propose", "execute"])
        self.assertEqual(result["status"], "PREPARED")
        self.assertEqual(result["generation"], 1)
        self.assertEqual(result["runtime_effect"], RUNTIME_EFFECT)
        self.assertEqual(result["activation"], "NOT_REQUESTED")
        self.assertFalse(result["source_files_written"])
        self.assertFalse(result["code_generated"])
        self.assertEqual(before, self.snapshot())
        target = Path(result["path"])
        self.assertNotEqual(target, self.root)
        self.assertEqual(target.parent, self.owner.sandboxes)
        files = result["manifest"]["files"]
        self.assertEqual(len(files), result["file_count"])
        self.assertEqual(len(list(target.rglob("*.*"))), len(files) + 1)
        for item in files:
            actual = (target / item["path"]).read_bytes()
            self.assertEqual(actual, before[item["path"]])
            self.assertEqual(hashlib.sha256(actual).hexdigest(), item["sha256"])
            self.assertEqual(len(actual), item["bytes"])
        self.assertEqual(json.loads((target / MANIFEST_PATH).read_text()), result["manifest"])
        self.assertEqual(result["execution_receipt"]["readback"]["state"], "VERIFIED")
        self.assertTrue(all(item["match"] for item in result["readback"]["files"]))
        self.assertFalse(result["coverage"]["complete"])
        self.assertFalse(result["coverage"]["runnable_distribution_claimed"])
        self.assertFalse(result["manifest"]["published_manifest_used"])
        self.assertTrue(any(item["path"].endswith(".gz") for item in result["coverage"]["omitted"]))
        for forbidden in ("configs/token.json", "workspace/private.txt", "docs/legacy-lion/old.py", "MANIFEST.json"):
            self.assertFalse((target / forbidden).exists())

    def test_machine_files_are_excluded_from_new_candidates_and_retained_manifests(self):
        from lion_studio.spawn import _digest, _validate_manifest
        private_paths = (
            "configs/deployment-bindings.local.json", "configs/browser-owner-helper.local.py",
            "configs/project-location.json", "configs/routes.MOON-lab.json", "configs/operator.local.md",
            "src/lion_studio/data/ai_platform_architecture.json.gz",
        )
        for path in private_paths:
            self.put(path, "synthetic host fixture")
        result = self.prepare()
        manifest = result["manifest"]
        listed = {row["path"] for row in manifest["files"] + result["coverage"]["omitted"]}
        self.assertTrue(listed.isdisjoint(private_paths))
        target = Path(result["path"])
        for path in private_paths:
            self.assertFalse((target / path).exists())
        # A previous-version plan may still have its original, valid digest.
        # Revalidate its contents against the current file boundary on resume.
        files = [dict(manifest["files"][0], path=private_paths[0])]
        old = {**manifest, "files": files, "source_digest": _digest(files),
               "coverage": {**manifest["coverage"], "copied_file_count": len(files)}}
        old.pop("manifest_digest")
        old["manifest_digest"] = _digest(old)
        with self.assertRaisesRegex(ValueError, "SPAWN_MANIFEST_FILE_INVALID"):
            _validate_manifest(old, old["configuration"], self.root, old["request_digest"])

    def test_exact_retry_and_restart_do_not_create_another_plan_or_effect_or_refresh_source(self):
        first = self.prepare()
        plans, runs = self.owner.list_plans(), self.owner.list_runs()
        self.put("src/lion_studio/model.py", "VALUE = 99\n")
        source = self.snapshot()
        restarted = RecordingBroker(self.owner.workspace)
        retry = prepare_candidate({"binding_id": "candidate"}, source_root=self.root, broker=restarted)
        self.assertTrue(retry["idempotent_replay"])
        self.assertEqual(first["source_digest"], retry["source_digest"])
        self.assertEqual(restarted.calls, [])
        self.assertEqual(plans, restarted.list_plans())
        self.assertEqual(runs, restarted.list_runs())
        self.assertEqual((Path(retry["path"]) / "src/lion_studio/model.py").read_text(), "VALUE = 7\n")
        self.assertEqual(source, self.snapshot())

    def test_interruption_after_proposal_resumes_exact_plan_and_original_source_pin(self):
        with patch.object(self.owner, "execute", side_effect=RuntimeError("caller interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.prepare()
        plan = self.owner.list_plans()[0]
        self.put("src/lion_studio/model.py", "VALUE = 999\n")
        result = self.prepare()
        self.assertEqual(result["status"], "PREPARED")
        self.assertEqual(len(self.owner.list_plans()), 1)
        self.assertEqual(result["execution_receipt"]["plan_id"], plan["plan_id"])
        self.assertEqual((Path(result["path"]) / "src/lion_studio/model.py").read_text(), "VALUE = 7\n")

    def test_retry_retains_idempotency_after_more_than_two_hundred_unrelated_plans(self):
        initial = self.prepare()
        self.owner.create_binding({"binding_id": "unrelated"})
        for n in range(205):
            self.owner.propose({"binding_id": "unrelated", "expected_generation": 0,
                "intent": "unrelated proposal " + str(n),
                "changes": [{"path": "draft.txt", "before_sha256": None, "after_text": str(n)}]})
        before = len(self.owner.list_runs())
        retry = self.prepare()
        self.assertTrue(retry["idempotent_replay"])
        self.assertEqual(retry["source_digest"], initial["source_digest"])
        self.assertEqual(retry["generation"], 1)
        self.assertEqual(len(self.owner.list_runs()), before)

    def test_file_count_byte_and_per_file_limits_have_explicit_coverage(self):
        count = self.prepare(max_files=3)
        self.assertEqual(count["file_count"], 2)
        self.assertTrue(any(row["reason"] == "FILE_COUNT_LIMIT" for row in count["coverage"]["omitted"]))
        self.assertEqual(len(self.owner.get_plan(self.owner.list_plans()[0]["plan_id"])["changes"]), 3)
        small = prepare_candidate({"binding_id": "small", "max_file_bytes": 12}, source_root=self.root, broker=self.owner)
        self.assertTrue(any(row["reason"] == "FILE_BYTE_LIMIT" for row in small["coverage"]["omitted"]))
        for n in range(4):
            self.put(f"src/lion_studio/large{n}.py", "#" * 3000)
        bounded = prepare_candidate({"binding_id": "bounded", "max_bytes": 4096}, source_root=self.root, broker=self.owner)
        materialized = sum(item["bytes"] for item in bounded["manifest"]["files"])
        materialized += len((Path(bounded["path"]) / MANIFEST_PATH).read_bytes())
        self.assertLessEqual(materialized, 4096)
        self.assertTrue(any("BYTE" in row["reason"] for row in bounded["coverage"]["omitted"]))

    def test_invalid_arguments_and_arbitrary_source_or_callback_are_refused(self):
        for arguments in ({"binding_id": "../outside"}, {"binding_id": "CON"},
                {"binding_id": "x", "root": "/"}, {"binding_id": "x", "callback": lambda: None},
                {"binding_id": "x", "max_files": True}, {"binding_id": "x", "max_files": 129},
                {"binding_id": "x", "max_files": 1}, {"binding_id": "x", "max_bytes": 4095},
                {"binding_id": "x", "max_bytes": 4194305}, {"binding_id": "x", "max_file_bytes": 0}):
            with self.subTest(arguments=arguments), self.assertRaises((ValueError, TypeError)):
                prepare_candidate(arguments, source_root=self.root, broker=self.owner)
        self.assertEqual(self.owner.list_bindings(), [])

    def test_symlink_file_directory_and_source_root_are_refused_before_plan(self):
        outside = Path(self.temp.name) / "outside.py"
        outside.write_text("SECRET = 1\n")
        link = self.root / "src/lion_studio/linked.py"
        try:
            link.symlink_to(outside)
        except OSError:
            self.skipTest("symlinks unavailable")
        with self.assertRaisesRegex(ValueError, "LINK_REFUSED"):
            self.prepare()
        link.unlink()
        directory = self.root / "src/lion_studio/linked"
        directory.symlink_to(outside.parent, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "LINK_REFUSED"):
            self.prepare()
        directory.unlink()
        alias = Path(self.temp.name) / "source-link"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "SOURCE_ROOT"):
            prepare_candidate({"binding_id": "candidate"}, source_root=alias, broker=self.owner)
        self.assertEqual(self.owner.list_bindings(), [])
        self.assertEqual(outside.read_text(), "SECRET = 1\n")

    def test_candidate_edits_and_changed_request_never_get_overwritten(self):
        result = self.prepare()
        source = self.snapshot()
        with self.assertRaisesRegex(BrokerConflict, "ALREADY_EXISTS"):
            self.prepare(max_files=64)
        current = self.owner.read_file("candidate", "src/lion_studio/model.py")
        plan = self.owner.propose({"binding_id": "candidate", "expected_generation": 1,
            "intent": "Edit the prepared candidate using the existing Code API",
            "changes": [{"path": current["path"], "before_sha256": current["sha256"], "after_text": "VALUE = 8\n"}]})
        self.owner.execute(plan["plan_id"], plan["plan_digest"], 1)
        with self.assertRaisesRegex(BrokerConflict, "ALREADY_EDITED"):
            self.prepare()
        self.assertEqual((Path(result["path"]) / current["path"]).read_text(), "VALUE = 8\n")
        self.assertEqual(self.snapshot(), source)

    def test_manifest_and_file_tampering_are_detected_without_new_effect(self):
        result = self.prepare()
        target = Path(result["path"])
        original = (target / MANIFEST_PATH).read_text()
        manifest = json.loads(original)
        manifest["source_digest"] = "0" * 64
        (target / MANIFEST_PATH).write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "MANIFEST_DIGEST"):
            self.prepare()
        (target / MANIFEST_PATH).write_text(original)
        (target / "src/lion_studio/model.py").write_text("FOREIGN = True\n")
        with self.assertRaisesRegex(BrokerConflict, "READBACK_MISMATCH"):
            self.prepare()
        self.assertEqual(len(self.owner.list_runs()), 1)

    def test_concurrent_retry_materializes_one_generation(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.prepare(), range(2)))
        self.assertTrue(all(result["status"] == "PREPARED" for result in results))
        self.assertEqual(self.owner.get_binding("candidate")["generation"], 1)
        self.assertEqual(len(self.owner.list_plans()), 1)
        self.assertEqual(len(self.owner.list_runs()), 1)

    def test_unrelated_existing_binding_is_not_adopted(self):
        self.owner.create_binding({"binding_id": "candidate"})
        with self.assertRaisesRegex(BrokerConflict, "ALREADY_EXISTS"):
            self.prepare()
        self.assertEqual(self.owner.get_binding("candidate")["generation"], 0)
        self.assertEqual(self.owner.list_plans(), [])

    def test_workspace_in_editable_source_tree_is_refused(self):
        owner = StudioBroker(self.root / "src/lion_studio/workspace")
        with self.assertRaisesRegex(ValueError, "WORKSPACE_INSIDE_SOURCE"):
            prepare_candidate({"binding_id": "candidate"}, source_root=self.root, broker=owner)
        self.assertEqual(owner.list_bindings(), [])

    def test_default_root_snapshots_actual_studio_bytes_and_exposes_binary_resource_gap(self):
        actual_root = Path(__file__).resolve().parents[1]
        from lion_studio.spawn import _read_source
        observed = {}
        def capture(root, relative, maximum):
            data = _read_source(root, relative, maximum)
            observed[relative] = data
            return data
        with patch("lion_studio.spawn._read_source", side_effect=capture):
            result = prepare_candidate({"binding_id": "actual-studio"}, broker=self.owner)
        self.assertEqual(result["status"], "PREPARED")
        self.assertEqual(result["manifest"]["source_root"], str(actual_root))
        copied = {item["path"] for item in result["manifest"]["files"]}
        omissions = {item["path"]: item["reason"] for item in result["coverage"]["omitted"]}
        self.assertTrue(copied.isdisjoint(omissions))
        # A growing checkout can place this module beyond the default 128-file window.
        if "src/lion_studio/spawn.py" not in copied:
            self.assertEqual(omissions["src/lion_studio/spawn.py"], "FILE_COUNT_LIMIT")
            self.assertEqual(result["materialized_file_count"], 128)  # includes the generated manifest
        self.assertIn("src/lion_studio/__init__.py", copied)
        self.assertIn("run_studio.py", copied)
        self.assertNotIn("MANIFEST.json", copied)
        self.assertLessEqual(result["materialized_file_count"], 128)
        candidate = Path(result["path"])
        for item in result["manifest"]["files"]:
            # Another author may edit the live development checkout after our
            # bounded source read. Verify the bytes actually pinned, not a later
            # read of that concurrently changing tree.
            source_bytes = observed[item["path"]]
            self.assertEqual(source_bytes, (candidate / item["path"]).read_bytes())
            self.assertEqual(hashlib.sha256(source_bytes).hexdigest(), item["sha256"])
        self.assertEqual(omissions["src/lion_studio/data/ai_platform_architecture.public.json.gz"],
                         "BROKER_UTF8_EXTENSION_ONLY")

    def test_hardlinked_source_and_forged_manifest_pin_are_refused(self):
        import os
        original = self.root / "src/lion_studio/model.py"
        alias = self.root / "src/lion_studio/alias.py"
        try:
            os.link(original, alias)
        except OSError:
            self.skipTest("hard links unavailable")
        with self.assertRaisesRegex(ValueError, "NOT_REGULAR"):
            self.prepare()
        alias.unlink()
        result = self.prepare()
        candidate = Path(result["path"])
        manifest = result["manifest"]
        data = b"FORGED = True\n"
        (candidate / "src/lion_studio/model.py").write_bytes(data)
        row = next(item for item in manifest["files"] if item["path"] == "src/lion_studio/model.py")
        row.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        from lion_studio.spawn import _digest, _json
        manifest["source_digest"] = _digest(manifest["files"])
        manifest["manifest_digest"] = _digest({key: value for key, value in manifest.items() if key != "manifest_digest"})
        (candidate / MANIFEST_PATH).write_text(_json(manifest) + "\n")
        with self.assertRaisesRegex(BrokerConflict, "PINNED_PLAN_NOT_FOUND"):
            self.prepare()
        self.assertEqual(len(self.owner.list_runs()), 1)

    def test_failure_compensates_through_existing_broker_and_retry_does_not_replay_effect(self):
        before = self.snapshot()
        atomic = self.owner._atomic_write
        writes = []
        def fail_second(binding, path, content):
            writes.append(path)
            if len(writes) == 2:
                raise OSError("injected file failure")
            return atomic(binding, path, content)
        with patch.object(self.owner, "_atomic_write", side_effect=fail_second):
            result = self.prepare()
        self.assertEqual(result["status"], "COMPENSATED")
        self.assertEqual(self.owner.get_binding("candidate")["generation"], 0)
        self.assertFalse(any(path.is_file() for path in Path(result["path"]).rglob("*")))
        retry = self.prepare()
        self.assertEqual(retry["status"], "COMPENSATED")
        self.assertEqual(len(self.owner.list_runs()), 1)
        self.assertEqual(before, self.snapshot())

    def test_scan_limit_and_case_aliases_fail_before_creating_a_binding(self):
        with patch("lion_studio.spawn.MAX_SCAN_ENTRIES", 4):
            with self.assertRaisesRegex(ValueError, "SCAN_LIMIT"):
                self.prepare()
        self.assertEqual(self.owner.list_bindings(), [])
        self.put("src/lion_studio/MODEL.py", "ALIAS = 1\n")
        if len(list((self.root / "src/lion_studio").glob("*odel.py"))) != 1:
            self.skipTest("unexpected case matching semantics")
        with self.assertRaisesRegex(ValueError, "PATH_COLLISION"):
            self.prepare()
        self.assertEqual(self.owner.list_bindings(), [])


if __name__ == "__main__":
    unittest.main()
