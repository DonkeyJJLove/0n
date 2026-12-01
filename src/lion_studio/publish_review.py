"""Publish an integrated source review to the operator's checked-out product branch."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from types import SimpleNamespace
from urllib.parse import urlsplit

from .artifact_registry import ArtifactRegistry
from .development_git import DevelopmentGit, INTEGRATED_STATES, path_name
from .repositories import _git
from .source_workspace import SourceWorkspace, source_writer_lock
from .store import ConflictError, IntegrityError, digest, now


def require(condition, reason):
    if not condition:
        raise ValueError("PUBLICATION_" + reason)


def write_receipt(path, value):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, sort_keys=True, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def entry(git, commit, path):
    raw = git("--literal-pathspecs", "ls-tree", "-z", commit, "--", path)
    if not raw:
        return None
    mode, kind, oid = raw.partition(b"\t")[0].decode("ascii").split()
    require(kind == "blob" and mode in {"100644", "100755"}, "NONREGULAR_PATH")
    return {"mode": mode, "oid": oid, "sha256": sha256(git("cat-file", "blob", oid)).hexdigest()}


def checked_upstream(git, ref):
    raw = git("for-each-ref", "--format=%(upstream:remotename)%00%(upstream:remoteref)", ref).decode().strip()
    remote, _, target = raw.partition("\0")
    if target != ref or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]*", remote):
        return None
    fetch = git("remote", "get-url", "--all", remote).decode().splitlines()
    push = git("remote", "get-url", "--push", "--all", remote).decode().splitlines()
    require(len(fetch) == 1 and fetch == push, "UPSTREAM_TARGET_AMBIGUOUS")
    url = fetch[0]
    endpoint = urlsplit(url)
    local = Path(url).is_absolute() and Path(url).is_dir()
    https = endpoint.scheme == "https" and endpoint.hostname and not any(
        [endpoint.username, endpoint.password, endpoint.query, endpoint.fragment])
    require(local or https or bool(re.fullmatch(r"git@github\.com:[\w.-]+/[\w.-]+(?:\.git)?", url)), "UNSUPPORTED_UPSTREAM")
    return remote, url, local


class ReviewPublication:
    def __init__(self, root, workspace, review, branch):
        self.root = Path(root).resolve(strict=True)
        self.workspace = Path(workspace).resolve(strict=True)
        self.source = SourceWorkspace(self.workspace, self.root, recover=False)
        self.owner = DevelopmentGit(SimpleNamespace(root=self.root, workspace=self.workspace,
            source=self.source, registry=ArtifactRegistry(self.workspace)))
        require(not self.owner.private, "CHECKOUT_REQUIRED")
        self.owner.initialize()
        self.git = self.owner.git
        self.review = review
        self.git("check-ref-format", "--branch", branch)
        require(not branch.startswith(("lion/", "refs/", "-")), "PRODUCT_BRANCH_REQUIRED")
        self.ref = "refs/heads/" + branch
        self.gitdir = Path(os.fsdecode(self.git("rev-parse", "--absolute-git-dir").rstrip(b"\r\n")))

    def checkout(self):
        require(self.git("symbolic-ref", "HEAD").decode().strip() == self.ref, "CHECKED_OUT_BRANCH_CHANGED")
        pending = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer")
        require(not any((self.gitdir / name).exists() for name in pending), "GIT_OPERATION_IN_PROGRESS")

    def plan(self):
        self.checkout()
        record = self.owner.load(self.review)
        value = record["payload"]
        require(value["state"] in INTEGRATED_STATES and value["repository_head"], "INTEGRATED_REVIEW_REQUIRED")
        self.owner.graph_readback(value, value["integration_commit"])
        require(self.owner.ref(value["branch"]) == value["head"], "REVIEW_BRANCH_CHANGED")
        verdict = value["model_review"]
        require(verdict["candidate_digest"] == value["candidate_digest"] and verdict["value"]["verdict"] == "APPROVE"
                and value["checks_digest"], "TESTED_REVIEW_REQUIRED")
        mission = self.owner.o.registry.get(value["mission_id"])["artifact"]
        candidate = mission["payload"].get("publication_candidate") or {}
        checks = candidate.get("checks") or {}
        require(mission["kind"] == "PROBLEM_SOLVING_REQUEST"
                and mission["payload"].get("source_root_binding") == self.owner.binding
                and candidate.get("artifact_digest") == value["candidate_digest"]
                and checks.get("status") == "PASS" and digest(checks) == value["checks_digest"], "TEST_RESULT_CHANGED")
        parent, proposal = value["repository_head"], value["head"]
        require(self.git("rev-parse", parent+"^{tree}") == self.git("rev-parse", value["base"]+"^{tree}"),
                "BASE_CONTAINS_UNREVIEWED_CHANGES")
        witnessed = {}
        receipts = []
        for receipt in value["source_result"].get("receipts", []):
            args = receipt["plan_id"], receipt["plan_digest"]
            observed = self.source.execution_readback(*args)
            require(receipt in observed["receipts"] and receipt["kind"] == "EXECUTE" and receipt["status"] == "APPLIED"
                    and receipt["readback"]["verified"] and observed["current_matches_after"]
                    and not any(r["kind"] == "RESTORE" for r in observed["receipts"]), "SOURCE_RECEIPT_CHANGED")
            plan, _ = self.source._load_plan(*args)
            images = [{row["path"]: row["sha256"] for row in plan[key]["entries"] if row["kind"] == "file"}
                      for key in ("before", "after")]
            for name in images[0].keys() | images[1].keys():
                pins = images[0].get(name), images[1].get(name)
                if pins[0] != pins[1]:
                    require(name not in witnessed, "OVERLAPPING_RECEIPTS")
                    witnessed[name] = pins
            receipts.append(receipt["receipt_digest"])
        changes = {}
        for change in value["changes"]:
            path = path_name(change["path"])
            pins = change["expected_sha256"], change["after_sha256"]
            if pins[0] == pins[1]:
                continue
            before, after = entry(self.git, parent, path), entry(self.git, proposal, path)
            require(path not in changes and witnessed.get(path) == pins and after
                    and (before or {}).get("sha256") == pins[0] and after["sha256"] == pins[1], "PATH_EVIDENCE_CHANGED")
            if before:
                require(before["mode"] == after["mode"], "UNREVIEWED_MODE_CHANGE")
            self.owner._read(path, pins[1])
            disk_mode = self.source._path(path).stat().st_mode
            require(os.name == "nt" or bool(disk_mode & stat.S_IXUSR) == (after["mode"] == "100755"), "FILE_MODE_CHANGED")
            changes[path] = {"before": before, "after": after}
        paths = self.git("diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", parent, proposal).split(b"\0")
        require(set(changes) == set(witnessed) == {s.decode() for s in paths if s}, "DIFF_SCOPE_CHANGED")
        tree = self.git("rev-parse", proposal+"^{tree}").decode().strip()
        parents = self.git("show", "-s", "--format=%P", proposal).decode().split()
        raw_commit = None
        commit = proposal
        if not changes:
            commit = parent
        elif parents != [parent]:
            # Older mission graphs may have an extra checkpoint/merge with the identical base tree.
            timestamp = int(self.git("show", "-s", "--format=%ct", proposal))
            identity = f"LION Studio <studio@lion.invalid> {timestamp} +0000"
            raw_commit = (f"tree {tree}\nparent {parent}\nauthor {identity}\ncommitter {identity}\n\n"
                          f"Publish reviewed source difference {self.review}\n").encode()
            commit = self.git("hash-object", "-t", "commit", "--stdin", data=raw_commit).decode().strip()
        upstream = checked_upstream(self.git, self.ref)
        result = {"schema": "lion.product-publication/v1", "review": self.review,
                  "source_root_binding": self.owner.binding, "branch": self.ref, "parent": parent,
                  "tree": tree, "commit": commit, "review_head": proposal, "candidate": value["candidate_digest"],
                  "checks_digest": value["checks_digest"], "source_receipts": sorted(receipts), "changes": changes,
                  "upstream": {"remote": upstream[0], "endpoint_digest": digest(upstream[1])} if upstream else None}
        return result, raw_commit, upstream

    def apply_local(self, plan, raw_commit, directory, state):
        parent, commit = plan["parent"], plan["commit"]
        index = self.gitdir / "index"
        lock = self.gitdir / "index.lock"
        prepared = directory / "prepared-index"
        head = self.owner.ref(self.ref)
        require(head in (parent, commit), "PARENT_CHANGED_RETEST_REQUIRED")
        if state.get("local") == commit:
            require(head == commit, "LOCAL_REF_CHANGED")
            return
        owns_lock = lock.exists() and prepared.exists() and os.path.samefile(lock, prepared)
        require(not lock.exists() or owns_lock, "INDEX_LOCK_HELD")
        if head == parent and not owns_lock and parent != commit:
            if raw_commit is not None:
                actual = self.git("hash-object", "-t", "commit", "-w", "--stdin", data=raw_commit).decode().strip()
                require(actual == commit, "COMMIT_READBACK")
            previous = index.read_bytes()
            prepared.write_bytes(previous)
            prepared.chmod(stat.S_IMODE(index.stat().st_mode))
            env = {"GIT_INDEX_FILE": str(prepared)}
            for path, pair in plan["changes"].items():
                row = self.git("--literal-pathspecs", "ls-files", "-z", "--stage", "--", path, env=env)
                before = pair["before"]
                expected = f"{before['mode']} {before['oid']} 0\t{path}\0".encode() if before else b""
                require(row == expected, "OPERATOR_INDEX_CHANGE: "+path)
            self.git("read-tree", "-i", "-m", parent, commit, env=env)
            with prepared.open("r+b") as stream:
                os.fsync(stream.fileno())
            state.update(index_before=sha256(previous).hexdigest(), index_after=sha256(prepared.read_bytes()).hexdigest())
            write_receipt(directory/"receipt.json", state)
            # A hard link is also ownership evidence after termination. A Git/IDE lock is never removed.
            os.link(prepared, lock)
            owns_lock = True
        if owns_lock:
            try:
                require(sha256(index.read_bytes()).hexdigest() == state["index_before"], "INDEX_CHANGED_DURING_PREPARATION")
                require(sha256(prepared.read_bytes()).hexdigest() == state["index_after"], "PREPARED_INDEX_CHANGED")
                self.checkout()
                if head == parent:
                    for path, pair in plan["changes"].items():
                        self.owner._read(path, pair["after"]["sha256"])
                    self.git("update-ref", "--no-deref", self.ref, commit, parent)
                require(self.owner.ref(self.ref) == commit, "LOCAL_REF_READBACK")
                self.checkout()
                os.replace(lock, index)
            except Exception:
                if self.owner.ref(self.ref) == parent and os.path.exists(lock) and os.path.samefile(lock, prepared):
                    lock.unlink()
                raise
        # A previous invocation may have completed both atomic writes before recording their outcome.
        require(self.owner.ref(self.ref) == commit, "LOCAL_REF_READBACK")
        if plan["changes"]:
            require(state.get("index_after"), "MISSING_PREPARED_INTENT")
        prepared.unlink(missing_ok=True)
        state.update(local=commit, local_observed_at=now())
        write_receipt(directory/"receipt.json", state)

    def push(self, plan, upstream, directory, state):
        require(upstream, "MATCHING_UPSTREAM_REQUIRED")
        require(checked_upstream(self.git, self.ref) == upstream, "UPSTREAM_TARGET_CHANGED")
        _, endpoint, local = upstream
        options = ["-c", "protocol.file.allow=always"] if local else []
        if not local and endpoint.startswith("https://github.com/") and shutil.which("gh"):
            options += ["-c", "credential.helper=!gh auth git-credential"]
        elif not local and endpoint.startswith("https://") and os.name == "nt":
            options += ["-c", "credential.helper=manager"]
        def remote_head():
            row = self.git(*options, "ls-remote", "--refs", "--", endpoint, self.ref).decode().split()
            require(len(row) == 2 and row[1] == self.ref, "REMOTE_REF_MISSING")
            return row[0]
        commit = plan["commit"]
        remote = remote_head()
        require(remote in (plan["parent"], commit), "REMOTE_DIVERGED_RETEST_REQUIRED")
        if remote != commit:
            state.update(push_requested_at=now(), remote_before=remote)
            write_receipt(directory/"receipt.json", state)
            self.git(*options, "-c", "push.followTags=false", "push", "--porcelain", "--recurse-submodules=no",
                     "--", endpoint, commit+":"+self.ref)
        require(remote_head() == commit, "REMOTE_REF_READBACK")
        with tempfile.TemporaryDirectory(prefix="lion-review-readback-") as directory_name:
            root = Path(directory_name)
            _git(root, ["init", "--bare", "-q"])
            _git(root, [*options, "fetch", "--no-tags", "--no-recurse-submodules", "--depth=1",
                        "--", endpoint, self.ref], timeout=120)
            read = lambda *args: _git(root, list(args))
            require(read("rev-parse", "FETCH_HEAD").decode().strip() == commit
                    and read("rev-parse", "FETCH_HEAD^{tree}").decode().strip() == plan["tree"], "REMOTE_TREE_READBACK")
            for path, pair in plan["changes"].items():
                require(entry(read, commit, path) == pair["after"], "REMOTE_BLOB_READBACK")
        require(remote_head() == commit, "REMOTE_CHANGED_DURING_READBACK")
        state.update(remote=commit, remote_tree=plan["tree"], remote_verified_paths=sorted(plan["changes"]),
                     remote_observed_at=now())
        write_receipt(directory/"receipt.json", state)

    def run(self, approval=None, push=False):
        plan, raw_commit, upstream = self.plan()
        pin = digest(plan)
        directory = self.gitdir / "lion-publications" / pin
        ledger = directory / "receipt.json"
        current = self.owner.ref(self.ref)
        require(current == plan["parent"] or (current == plan["commit"] and ledger.exists()), "PARENT_CHANGED_RETEST_REQUIRED")
        if approval is None:
            require(not push, "EXPLICIT_OPERATOR_APPROVAL_REQUIRED")
            return {"status": "PLAN" if plan["changes"] else "NO_CHANGES", "plan_digest": pin, "plan": plan}
        require(approval == pin, "APPROVAL_DIGEST_CHANGED")
        with source_writer_lock(self.gitdir/"lion-publications", self.root):
            directory.mkdir(parents=True, mode=0o700, exist_ok=True)
            state = json.loads(ledger.read_bytes()) if ledger.exists() else {"plan_digest": pin, "plan": plan, "approved_at": now()}
            require(state.get("plan_digest") == pin and state.get("plan") == plan, "INTENT_CHANGED")
            write_receipt(ledger, state)
            stage = "LOCAL"
            try:
                repeated, raw_commit, upstream = self.plan()
                require(repeated == plan, "EVIDENCE_CHANGED_AFTER_APPROVAL")
                self.apply_local(plan, raw_commit, directory, state)
                if push:
                    stage = "PUSH_OR_READBACK"
                    self.push(plan, upstream, directory, state)
            except (OSError, ValueError, KeyError, ConflictError, IntegrityError) as exc:
                state["last_failure"] = {"at": now(), "stage": stage, "reason": str(exc)[:400]}
                write_receipt(ledger, state)
                raise
            finally:
                prepared = directory / "prepared-index"
                lock = self.gitdir / "index.lock"
                if prepared.exists() and not (lock.exists() and os.path.samefile(prepared, lock)):
                    prepared.unlink()
            return {"status": "REMOTE_VERIFIED" if push else "LOCAL_VERIFIED", "receipt": str(ledger), **state}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--review", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--approve", metavar="PLAN_DIGEST")
    parser.add_argument("--push", action="store_true")
    args = parser.parse_args(argv)
    owner = None
    try:
        owner = ReviewPublication(args.root, args.workspace, args.review, args.branch)
        result = owner.run(args.approve, args.push)
    except (OSError, ValueError, KeyError, ConflictError, IntegrityError) as exc:
        report = {"status": "BLOCKED", "reason": str(exc)}
        if owner and args.approve and re.fullmatch(r"[a-f0-9]{64}", args.approve):
            receipt = owner.gitdir / "lion-publications" / args.approve / "receipt.json"
            if receipt.exists():
                report["receipt"] = str(receipt)
                try:
                    state = json.loads(receipt.read_bytes())
                    if state.get("local") and args.push:
                        report.update(status="LOCAL_VERIFIED_REMOTE_UNCONFIRMED", local=state["local"])
                    elif state.get("index_after") and owner.owner.ref(owner.ref) == state["plan"]["commit"]:
                        report.update(status="RESUME_LOCAL_READBACK", local=state["plan"]["commit"])
                except (ValueError, KeyError, OSError):
                    pass
        print(json.dumps(report, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
