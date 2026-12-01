"""Publish real Studio receipts to a disposable product checkout and bare upstream."""
import os
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from lion_studio.development_git import LINEAR
from lion_studio.publish_review import ReviewPublication
from lion_studio.repositories import _git
import test_development_upgrade_r16_9_53 as reviewed_fixture


class ProductPublicationTests(TestCase):
    def setUp(self):
        fixture = reviewed_fixture.GitWorkflowTests("runTest")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.h = fixture
        self.git = fixture.git.git
        self.parent = fixture.git.commit(None, {"a.py": b"a=1\n"}, "Initial")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.git("update-ref", "HEAD", self.parent)
        self.upstream = fixture.folder / "remote.git"
        _git(None, ["init", "--bare", "-q", "--initial-branch=main", str(self.upstream)])
        self.git("remote", "add", "origin", str(self.upstream))
        self.git("-c", "protocol.file.allow=always", "push", "-u", "origin", "main")
        self.note = fixture.root / "note"
        self.note.write_bytes(b"staged other work\n")
        self.git("add", "--", "note")
        self.note.write_bytes(b"unstaged next work\n")

    def reviewed(self, linear=True):
        if linear:
            self.h.run["git_history_policy"] = LINEAR
        review, _ = self.h.apply()
        self.h.o.registry.put({"id": self.h.run["id"], "identity_ref":"problem:"+self.h.run["id"],
            "kind":"PROBLEM_SOLVING_REQUEST", "name":"Test mission", "payload":{
                "source_root_binding": self.h.git.binding, "publication_candidate":{
                    "artifact_digest": self.h.run["publication_candidate"]["artifact_digest"],
                    "checks": self.h.checked}}}, 0)
        self.owner = ReviewPublication(self.h.root, self.h.o.workspace, review["id"], "main")
        result = self.owner.run()
        return result["plan"], result["plan_digest"]

    def remote(self):
        return _git(self.upstream, ["rev-parse", "refs/heads/main"]).decode().strip()

    def test_exact_diff_same_parent_and_separate_push_with_independent_readback(self):
        plan, pin = self.reviewed()
        self.assertEqual(self.h.git.head(), self.parent)
        self.assertEqual(self.remote(), self.parent)
        with self.assertRaisesRegex(ValueError, "APPROVAL_DIGEST_CHANGED"):
            self.owner.run("wrong")
        local = self.owner.run(pin)
        self.assertEqual(local["local"], plan["commit"])
        self.assertEqual(self.remote(), self.parent)
        self.assertEqual(self.git("show", ":note"), b"staged other work\n")
        self.assertEqual(self.note.read_bytes(), b"unstaged next work\n")
        self.assertEqual(self.git("diff", "--cached", "--name-only").splitlines(), [b"note"])
        pushed = self.owner.run(pin, push=True)
        self.assertEqual(pushed["remote_tree"], plan["tree"])
        self.assertEqual(self.remote(), plan["commit"])
        self.assertEqual(pushed["remote_verified_paths"], ["a.py"])
        self.assertEqual(self.owner.run(pin, push=True)["local"], plan["commit"])
        self.assertEqual(self.git("rev-list", "--count", "main").strip(), b"2")

    def test_legacy_graph_publishes_only_one_diff_commit(self):
        plan, pin = self.reviewed(linear=False)
        self.owner.run(pin, push=True)
        self.assertEqual(self.git("show", "-s", "--format=%P", plan["commit"]).decode().strip(), self.parent)
        self.assertEqual(self.git("diff", "--name-only", self.parent, plan["commit"]).splitlines(), [b"a.py"])
        self.assertEqual(self.remote(), plan["commit"])

    def test_staged_user_change_source_and_parent_drift_block(self):
        plan, pin = self.reviewed()
        source = self.h.root / "a.py"
        source.write_bytes(b"independent staged bytes\n")
        self.git("add", "--", "a.py")
        source.write_bytes(b"a=2\n")
        with self.assertRaisesRegex(ValueError, "OPERATOR_INDEX_CHANGE"):
            self.owner.run(pin)
        self.assertEqual(self.git("show", ":a.py"), b"independent staged bytes\n")
        self.assertEqual(self.h.git.head(), self.parent)
        source.write_bytes(b"independent unstaged\n")
        with self.assertRaisesRegex(ValueError, "SOURCE_RECEIPT_CHANGED"):
            self.owner.run(pin)
        source.write_bytes(b"a=2\n")
        other = self.h.git.commit(self.parent, {"other": b"peer\n"}, "Other change")
        self.git("update-ref", "refs/heads/main", other, self.parent)
        with self.assertRaisesRegex(ValueError, "PARENT_CHANGED"):
            self.owner.run(pin)
        self.assertEqual(self.remote(), self.parent)

    def test_changed_tests_refuse_even_with_the_original_operator_digest(self):
        plan, pin = self.reviewed()
        record = self.h.o.registry.get(self.h.run["id"])["artifact"]
        payload = record["payload"]
        payload["publication_candidate"]["checks"]["status"] = "FAIL"
        self.h.o.registry.put({"id": self.h.run["id"], "payload": payload}, record["revision"])
        with self.assertRaisesRegex(ValueError, "TEST_RESULT_CHANGED"):
            self.owner.run(pin, push=True)
        self.assertEqual(self.h.git.head(), self.parent)
        self.assertEqual(self.remote(), self.parent)

    def test_resume_after_ref_advanced_before_index_replacement(self):
        plan, pin = self.reviewed()
        replace = os.replace
        def fail_index(src, dst):
            if Path(dst) == self.owner.gitdir / "index":
                raise OSError("simulated interruption")
            return replace(src, dst)
        with patch("lion_studio.publish_review.os.replace", side_effect=fail_index):
            with self.assertRaisesRegex(OSError, "interruption"):
                self.owner.run(pin)
        self.assertEqual(self.h.git.head(), plan["commit"])
        self.assertTrue((self.owner.gitdir / "index.lock").exists())
        self.owner.run(pin, push=True)
        self.assertFalse((self.owner.gitdir / "index.lock").exists())
        self.assertEqual(self.git("diff", "--cached", "--name-only").splitlines(), [b"note"])
        self.assertEqual(self.remote(), plan["commit"])

    def test_divergence_and_remote_write_denial_preserve_local_result(self):
        plan, pin = self.reviewed()
        peer = self.h.git.commit(self.parent, {"else": b"peer"}, "Remote only")
        self.git("-c", "protocol.file.allow=always", "push", "origin", peer+":refs/heads/main")
        with self.assertRaisesRegex(ValueError, "REMOTE_DIVERGED"):
            self.owner.run(pin, push=True)
        self.assertEqual(self.h.git.head(), plan["commit"])
        self.assertEqual(self.remote(), peer)
        _git(self.upstream, ["update-ref", "refs/heads/main", self.parent, peer])
        _git(self.upstream, ["worktree", "add", "-q", str(self.h.folder / "server-worktree"), "main"])
        with self.assertRaisesRegex(ValueError, "GIT_FAILED"):
            self.owner.run(pin, push=True)
        self.assertEqual(self.remote(), self.parent)
        self.assertEqual(self.git("show", ":note"), b"staged other work\n")


class MissionPublicationCliTests(TestCase):
    def test_completed_mission_normal_cli_plan_and_local_publication(self):
        import json
        import subprocess
        import sys
        import test_problem_loop_r16_9_24 as worker_fixture

        fixture = worker_fixture.ProblemLoopTests("runTest")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        source = fixture.root / "a.py"
        source.write_bytes(b"value = 1\n")
        _git(fixture.root, ["init", "--initial-branch=main", "-q"])
        _git(fixture.root, ["add", "a.py"])
        _git(fixture.root, ["-c","user.name=Test","-c","user.email=test@example.invalid","commit","-qm","Base"])
        parent = _git(fixture.root, ["rev-parse","HEAD"]).decode().strip()
        service = fixture.service([worker_fixture.brief("source.read", {"path":"a.py"}),
            worker_fixture.brief("source.edit", {"artifact_id":"code","path":"a.py","old_text":"value = 1","new_text":"value = 2"}),
            worker_fixture.brief("problem.finish", {"artifact_id":"code","summary":"Updated value"})])
        run = service.prepare({"id":"cli-source-release","description":"Set value to 2",
            "version_control":"GIT_REVIEW_V1","publish_sources":True})["run"]
        service.start({"id":run["id"], "expected_digest":run["digest"]})
        for _ in range(100):
            run = service.advance(run["id"])["run"]
            if run["state"] in {"RESULT_READY","DEFERRED","OUTCOME_UNKNOWN","TIMED_OUT"}:
                break
        self.assertEqual(run["state"],"RESULT_READY",run.get("reason"))
        command = [sys.executable, "-B", "-m", "lion_studio.publish_review", "--root", str(fixture.root),
                   "--workspace", str(fixture.workspace), "--branch", "main", "--review", run["git_review"]["id"]]
        env = {**os.environ,"PYTHONPATH":str(Path(__file__).resolve().parents[1]/"src")}
        plan = json.loads(subprocess.check_output(command, env=env))
        self.assertEqual(plan["plan"]["parent"], parent)
        local = json.loads(subprocess.check_output([*command, "--approve", plan["plan_digest"]], env=env))
        self.assertEqual(local["status"],"LOCAL_VERIFIED")
        self.assertEqual(_git(fixture.root, ["show","HEAD:a.py"]), b"value = 2\n")
