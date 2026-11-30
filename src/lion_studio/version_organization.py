"""Artifact revisions and locally observed Git commits are different graphs."""
from __future__ import annotations

import json
from pathlib import Path

from .model import FACES, AXES, normalize_workspace, validate_workspace
from .repositories import _git, _root, GitError
from .store import canonical, digest, now, IntegrityError
from .workspace_db import connect_workspace


class VersionOrganization:
    def __init__(self, workspace, source_root, registry):
        self.workspace = Path(workspace).resolve()
        self.root = Path(source_root).resolve()
        self.registry = registry
        with connect_workspace(self.workspace) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS workspace_git_observations(
                id TEXT PRIMARY KEY, root TEXT NOT NULL, observed_at TEXT NOT NULL,
                document TEXT NOT NULL, sha256 TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS workspace_git_root ON workspace_git_observations(root,observed_at)")

    @staticmethod
    def _limit(value):
        if type(value) is not int or not 1 <= value <= 500:
            raise ValueError("Graf wersji przyjmuje limit 1..500")
        return value

    def observe_git(self, limit=100):
        limit = self._limit(limit)
        report = {"schema": "lion.git-version-observation/v1", "root": str(self.root),
            "observed_at": now(), "refs": [], "commits": [], "head": None,
            "coverage": {"limit": limit, "truncated": False, "remote_fetched": False},
            "qualification": "LOCAL_GIT_VERSION_ORGANIZATION_NOT_DEPLOYMENT",
            "runtime_effect": "NONE", "checkout_changed": False}
        try:
            root = _root(str(self.root))
            observed_top = Path(_git(root, ["rev-parse", "--show-toplevel"], max_output=8192).decode("utf-8", "surrogateescape").strip()).resolve()
            if observed_top != root:
                raise GitError("NOT_REPOSITORY_ROOT: katalog Studio nie jest korzeniem tej historii Git")
            head = _git(root, ["rev-parse", "--verify", "HEAD"], max_output=8192).decode("ascii").strip()
            report["head"] = head
            raw_refs = _git(root, ["for-each-ref", "--count=501", "--format=%(refname)%00%(objectname)%00%(objecttype)%00%(*objectname)%00%(*objecttype)"], max_output=512 * 1024)
            refs = []
            for line in raw_refs.decode("utf-8", "replace").splitlines():
                fields = line.split("\0")
                if len(fields) != 5:
                    raise GitError("GIT_REFS_FORMAT: nie można odtworzyć referencji wersji")
                name, object_id, object_type, target_id, target_type = fields
                # Branches/lightweight tags point directly to a commit. An
                # annotated tag has its own object ID, which is not a commit.
                commit = object_id if object_type == "commit" else target_id if target_type == "commit" else None
                refs.append({"name": name, "object_id": object_id, "object_type": object_type,
                    "target_id": target_id or None, "target_type": target_type or None, "commit": commit,
                    "qualification": "COMMIT_RESOLVED" if commit else "TARGET_NOT_RESOLVED_TO_COMMIT"})
            report["refs"] = refs[:500]
            report["coverage"]["refs_truncated"] = len(refs) > 500
            raw = _git(root, ["log", "--all", "--date-order", "--format=%H%x00%P%x00%cI%x00%s", "-n", str(limit + 1)], max_output=4 * 1024 * 1024)
            commits = []
            for line in raw.decode("utf-8", "replace").splitlines():
                fields = line.split("\0", 3)
                if len(fields) != 4:
                    raise GitError("GIT_LOG_FORMAT: nie można odtworzyć grafu wersji")
                commits.append({"id": fields[0], "parents": fields[1].split(),
                    "committed_at": fields[2], "subject": fields[3][:1000]})
            report.update(status="OBSERVED", commits=commits[:limit])
            selected = {entry["id"] for entry in report["commits"]}
            report["coverage"].update(truncated=len(commits) > limit,
                parent_boundaries=sorted({parent for entry in report["commits"] for parent in entry["parents"] if parent not in selected}))
        except (GitError, ValueError, OSError, UnicodeError) as error:
            report.update(status="UNAVAILABLE", diagnostic=str(error)[:1000])
        identity = "git-observation:" + digest(report)
        report["observation_id"] = identity
        with connect_workspace(self.workspace) as db:
            db.execute("INSERT INTO workspace_git_observations VALUES(?,?,?,?,?)",
                       (identity, str(self.root), report["observed_at"], canonical(report), digest(report)))
        return report

    def latest(self):
        with connect_workspace(self.workspace) as db:
            row = db.execute("SELECT document,sha256 FROM workspace_git_observations WHERE root=? ORDER BY observed_at DESC,id DESC LIMIT 1", (str(self.root),)).fetchone()
        if row is None:
            return {"status": "NOT_OBSERVED", "root": str(self.root), "refs": [], "commits": [],
                "qualification": "LOCAL_GIT_VERSION_ORGANIZATION_NOT_DEPLOYMENT"}
        report = json.loads(row[0])
        if digest(report) != row[1]:
            raise IntegrityError("Niezgodny digest obserwacji grafu Git")
        return report

    def get(self, id, limit=100):
        limit = self._limit(limit)
        artifact = self.registry.get(id)["artifact"]
        return {"artifact": artifact, "versions": self.registry.history(id, limit=limit)["items"],
            "supersedes": artifact.get("supersedes", []), "git": self.latest(),
            "qualification": "ARTIFACT_REVISIONS_AND_GIT_COMMITS_ARE_DISTINCT_VERSION_GRAPHS"}

    def project(self, id, limit=100):
        limit = min(self._limit(limit), 449)
        selected = self.registry.get(id)["artifact"]
        git = self.latest()
        if git["status"] != "OBSERVED" or not git["commits"]:
            raise ValueError("Najpierw odczytaj dostępny lokalny graf Git")
        commits = git["commits"][:limit]
        root_id = "version-root:" + digest(str(self.root))[:24]
        records = [{"id": root_id, "name": "Git · organizacja wersji Studio", "kind": "version_organization",
            "revision": 1, "parent_id": None, "position": [0, 0, 0],
            "description": "Comity organizują wersje całego repozytorium, także dokumentów i definicji.",
            "metadata": {"git_observation": git["observation_id"]}}]
        ids = {c["id"]: "git-commit:" + c["id"] for c in commits}
        for index, commit in enumerate(commits):
            records.append({"id": ids[commit["id"]], "name": commit["id"][:10] + " · " + commit["subject"],
                "kind": "git_commit", "revision": 1, "parent_id": root_id,
                "position": [(index % 7) * 5, (index // 7) * 5, 0],
                "axes": {**AXES, "evidence": "GIT_COMMIT_READ", "currentness": "PINNED_COMMIT"},
                "tiles": [{"id": "face:" + face, "face": face, "role": face, "ports": []} for face in FACES],
                "metadata": {"git_commit": commit, "source_root": str(self.root), "observation_id": git["observation_id"]}})
        relations = []
        for commit in commits:
            for parent in commit["parents"]:
                if parent in ids:
                    relations.append({"id": "git-parent:" + commit["id"] + ":" + parent,
                        "kind": "git_parent", "name": "poprzednia wersja",
                        "source": {"artifact_id": ids[commit["id"]]}, "target": {"artifact_id": ids[parent]},
                        "source_revision": 1, "target_revision": 1,
                        "metadata": {"executable": False, "qualification": "OBSERVED_GIT_PARENT"}})
        project = normalize_workspace({"schema": "lion.polyhedral.studio/v2",
            "project_id": "git-version-view:" + digest([git["observation_id"], limit])[:24],
            "name": "Wersje Git · " + selected["name"], "artifacts": records, "relations": relations,
            "relation_types": [{"id": "git_parent", "label": "Rodzic commitu", "description": "Relacja wersji; nie przepływ runtime"}],
            "metadata": {"initial_scope": root_id, "initial_selection": root_id,
                "version_organization": {"artifact_id": selected["id"], "observation_id": git["observation_id"],
                    "root": str(self.root), "coverage": {**git["coverage"], "visible_commits": len(commits),
                        "omitted_from_observation": len(git["commits"]) - len(commits)}, "runtime_effect": "NONE",
                    "scope": "LOCAL_STUDIO_GIT_NOT_ARBITRARY_ARTIFACT_IMPLEMENTATION"}}})
        issues = validate_workspace(project)
        if any(issue["severity"] == "error" for issue in issues):
            raise ValueError("Graf wersji nie przeszedł walidacji modelu")
        return {"project": project, "qualification": "GIT_VERSION_VIEW_NOT_CODE_HIERARCHY", "runtime_effect": "NONE"}
