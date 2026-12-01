"""Build a managed Studio release, retaining reviewed predecessor byte hashes.

Run after review/tests; ZIP output must be outside the source tree. Only
--manifest-only writes generated manifests into a flat release input. Local
workspace, legacy user documents, host profiles, caches and credentials are
excluded. This tool never configures or starts runtime services.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "LION_POLYHEDRAL_ARTIFACT_R1/"
EXCLUDED = {"__pycache__", ".venv", "venv", ".idea", ".vscode", ".DS_Store", ".git", "workspace", "results", "node_modules",
            ".pytest_cache", ".mypy_cache", ".ruff_cache", ".lion-upgrade-backups", "broker-worktrees",
            "build", "dist", ".source-trash"}
CODE_ROOTS = {"src", "tests", "specs", "tools", "docs", "configs", "reports", "examples", "data", "docker"}
ROOT_FILES = {".gitignore", "README.md", "SOURCES.md", "CHECKPOINT.json", "SOURCE_COVERAGE.json",
              "STUDIO_CONTRACT.md", "TEMPORAL_CONTRACT.md", "pyproject.toml", "LICENSE", "LICENSE.txt"}
PRIVATE_FILES = {"uv.lock", ".0n-migration.json", "configs/project-location.json"}
# Local operator captures and bindings also stay out of packages from a tree
# transported without its Git metadata. Reviewed predecessor hashes are separate.
PRIVATE_SOURCE_FILES = {
    "src/lion_studio/data/ai_platform_architecture.json.gz",
    "tools/browser_bridge/reviewed-preclick-incident.json",
    "tools/r16_7_9_local_model/QUALIFICATION.json", "tools/r16_7_9_local_model/supervisor_before.json",
    "tools/saas_l7/VALIDATION.json",
    "configs/deployment-bindings.local.json", "configs/browser-owner-helper.local.py",
}
MANIFEST_NAMES = {"MANIFEST.json", "UPGRADE_MANIFEST.json"}
# Canonical published predecessor names are identities, not version hints.
# Renaming a modified archive to the familiar release name must not silently
# broaden accepted local-file ancestry when a caller omits --baseline-sha256.
REVIEWED_RELEASE_ARCHIVES = {
    "LION_POLYHEDRAL_STUDIO_R10.zip": "46e8f1b0b59380df3d308a237e5b14a2ac57d5c26e1b0f75069463c84ff26000",
    "LION_POLYHEDRAL_STUDIO_R9_3.zip": "516a414b4b0cddd7f93d89130984bd72506ec9c5d1b3ecff71a8edcc7af8ae95",
    "LION_POLYHEDRAL_STUDIO_R9_2.zip": "618aad9fd0008bb0e2bd89c6473c9d5f03733d6995a37ab13b7c115859d5f4a9",
    "LION_POLYHEDRAL_STUDIO_R9_1.zip": "1f80e63d58995b0297d031db2dbc13eb1bb90ae54a99c52b392134e5a715b64d",
    "LION_POLYHEDRAL_STUDIO_R8_2.zip": "9cd277d17fcf6917027ccc8a05357e1eb6c983a98e0312d84a8fef4a7e6bf8b2",
    "LION_POLYHEDRAL_STUDIO_R9.zip": "3d915500c7f791f1fde7480e425a4441c6588f87cc695f78629ea74599122430",
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def permitted(relative):
    parts = PurePosixPath(relative).parts
    return (bool(parts) and not PurePosixPath(relative).is_absolute() and ".." not in parts
            and not any(part in EXCLUDED or part.endswith(".egg-info") for part in parts)
            and not any(part.startswith((".lion-source-tmp-", ".lion-source-quarantine-")) for part in parts)
            and relative not in PRIVATE_FILES and not relative.startswith("docs/legacy-lion/")
            and ".pre-R" not in relative and "\\" not in relative and ":" not in relative
            and not relative.endswith((".pyc", ".pyo", ".sqlite", ".sqlite3", ".sqlite3-wal", ".sqlite3-shm", ".db", ".key", ".pem", ".pfx", ".p12"))
            and not any(part.casefold() in {".env", "credentials.json", "secrets.json", "tokens.json"} or part.casefold().startswith(".env.") for part in parts))


def linked(path):
    attrs = path.lstat()
    return stat.S_ISLNK(attrs.st_mode) or bool(getattr(attrs, "st_file_attributes", 0) & 0x400)


def unpacked_paths(root):
    for directory, children, names in os.walk(root, followlinks=False):
        folder = Path(directory)
        children[:] = [name for name in children if permitted((folder / name).relative_to(root).as_posix() + "/")
                       and not linked(folder / name)]
        for name in names:
            yield folder / name


def files(root):
    """Use the checkout index; an unpacked historical release may have no Git."""
    root = Path(root).resolve()
    git_dir = root / ".git"
    # Flat distributions may carry excluded marker files such as .git/HEAD.
    # An index, an object database, or a worktree pointer identifies a checkout.
    if git_dir.is_file() or git_dir.is_symlink() or (git_dir / "index").exists() or (git_dir / "objects").is_dir():
        env = os.environ.copy()
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"):
            env.pop(key, None)
        result = subprocess.run(["git", "-C", str(root), "ls-files", "--cached", "-z"],
                                check=True, stdout=subprocess.PIPE, env=env)
        paths = (root / os.fsdecode(name) for name in result.stdout.split(b"\0") if name)
    else:
        paths = unpacked_paths(root)
    for path in paths:
        relative = path.relative_to(root).as_posix()
        if not permitted(relative) or not path.is_file():
            continue
        current = path
        while current != root:
            if linked(current):
                raise ValueError("Linked package source: " + relative)
            current = current.parent
        yield path


def source_paths(root, archived_names=()):
    """Map reviewed bundle names to source files, including historical flat releases."""
    aliases = {}
    for name in archived_names:
        if re.fullmatch(r"APPLY_R[0-9_]+(?:RC[0-9]+)?\.(?:ps1|py)", name):
            aliases["archive/releases/installers/" + name] = name
        elif name not in MANIFEST_NAMES and re.fullmatch(r"[A-Z0-9_]+\.json", name):
            aliases["archive/releases/manifests/" + name] = name
    archived, flat = {}, {}
    for path in files(root):
        relative = path.relative_to(root).as_posix()
        if relative in aliases:
            archived[aliases[relative]] = path
        elif not relative.startswith("archive/") and relative not in PRIVATE_SOURCE_FILES:
            flat[relative] = path
    return {**archived, **flat}


def required_source(sources, name):
    if name not in sources:
        raise ValueError("Missing or excluded release input: " + name)
    return sources[name]


def read_reviewed(source, expected_sha256=None):
    """Return reviewed release bytes; never trust stale version labels alone."""
    source = Path(source).resolve()
    if source.is_file():
        recognized_pin = REVIEWED_RELEASE_ARCHIVES.get(source.name)
        if recognized_pin:
            if expected_sha256 is not None and expected_sha256 != recognized_pin:
                raise ValueError("Reviewed baseline archive pin differs from published release identity")
            expected_sha256 = recognized_pin
        raw = source.read_bytes()
        if expected_sha256 and sha(raw) != expected_sha256:
            raise ValueError("Reviewed baseline archive hash mismatch")
        output = {}
        with zipfile.ZipFile(source) as archive:
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                if not entry.filename.startswith(PREFIX):
                    raise ValueError("Unexpected reviewed ZIP root: " + entry.filename)
                relative = entry.filename[len(PREFIX):]
                if not permitted(relative) or relative in output:
                    raise ValueError("Unsafe or duplicate reviewed ZIP member: " + relative)
                output[relative] = archive.read(entry)
        archive_sha256 = sha(raw)
    elif source.is_dir():
        if expected_sha256:
            raise ValueError("Archive hash requires a ZIP baseline")
        output = {}
        for path in files(source):
            if path.is_symlink():
                raise ValueError("Linked reviewed source: " + str(path))
            output[path.relative_to(source).as_posix()] = path.read_bytes()
        archive_sha256 = None
    else:
        raise ValueError("Reviewed baseline does not exist")
    if "MANIFEST.json" in output:
        manifest = json.loads(output["MANIFEST.json"])
        for relative, fingerprint in manifest.get("files", {}).items():
            if relative not in output or sha(output[relative]) != fingerprint:
                raise ValueError("Reviewed baseline payload mismatch: " + relative)
    return output, archive_sha256


def release_version(root):
    version = tomllib.loads((Path(root) / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if not isinstance(version, str) or not re.fullmatch(r"0\.\d+(?:\.\d+)?(?:rc[1-9]\d*)?", version):
        raise ValueError("Unsupported Studio release version")
    parts = version.split(".")[1:]
    while len(parts) > 1 and parts[-1] == "0":
        parts.pop()
    return version, "R" + ".".join(parts)


def build_release(root, baseline, previous, output=None, baseline_sha256=None, *, manifest_only=False):
    root = Path(root).resolve()
    output = Path(output).resolve() if output is not None else None
    if output is None and not manifest_only:
        raise ValueError("ZIP output is required")
    if output is not None and output.is_relative_to(root):
        raise ValueError("Write ZIP outside repository")
    version, label = release_version(root)
    base, baseline_digest = read_reviewed(baseline, baseline_sha256)
    ancestors = [base]
    baseline_names = {}
    if baseline_digest:
        baseline_names[Path(baseline).name] = baseline_digest
    for path in previous:
        content, fingerprint = read_reviewed(path)
        ancestors.append(content)
        if fingerprint:
            baseline_names[Path(path).name] = fingerprint
    inherited = json.loads(base.get("UPGRADE_MANIFEST.json", b"{}"))
    retained = set(json.loads(base.get("MANIFEST.json", b'{"files":{}}')).get("files", {}))
    launcher = "APPLY_" + label.replace(".", "_")
    sources = source_paths(root, retained | {launcher + ".ps1", launcher + ".py"})
    selected = {}
    for relative, path in sources.items():
        if relative in MANIFEST_NAMES:
            continue
        if (relative in retained or relative.split("/")[0] in CODE_ROOTS or relative in ROOT_FILES
                or "/" not in relative and relative.endswith((".py", ".ps1"))):
            if manifest_only and path != root / relative:
                raise ValueError("Manifest-only needs a flat release tree; build and unpack the ZIP for archived sources")
            selected[relative] = path.read_bytes()
    missing = sorted(retained - selected.keys())
    if missing:
        raise ValueError("Missing retained reviewed payload: " + ", ".join(missing))
    payload = {relative: sha(raw) for relative, raw in sorted(selected.items())}
    manifest = {"schema": "lion.polyhedral.studio.release/v2", "version": version, "files": payload,
                "payload_scope": "Reviewed predecessor code/assets retained with current managed source; private workspace and host-owned data excluded"}
    manifest_raw = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    managed = {**payload, "MANIFEST.json": sha(manifest_raw)}
    reviewed = {relative: set(values) for relative, values in inherited.get("reviewed_previous_hashes", {}).items() if relative in managed}
    for ancestor in ancestors:
        older = json.loads(ancestor.get("UPGRADE_MANIFEST.json", b"{}"))
        for relative, values in older.get("reviewed_previous_hashes", {}).items():
            if relative in managed:
                reviewed.setdefault(relative, set()).update(values)
        for relative, raw in ancestor.items():
            if relative in managed:
                reviewed.setdefault(relative, set()).add(sha(raw))
    old_label = inherited.get("to")
    legacy_base = {name: sha(raw) for name, raw in base.items() if name in managed}
    legacy_variants = {}
    if "r1_base_line_ending_variants" not in inherited:
        for name, raw in base.items():
            if name not in managed or b"\0" in raw or b"\n" not in raw:
                continue
            try:
                raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            normalized = raw.replace(b"\r\n", b"\n")
            values = {sha(normalized), sha(normalized.replace(b"\n", b"\r\n"))} - {sha(raw)}
            if values:
                legacy_variants[name] = sorted(values)
    upgrade = {"schema": "lion.studio.upgrade/v1", "version": version, "to": label,
               "from": list(dict.fromkeys([*inherited.get("from", []), *([old_label] if old_label else [])])),
               "files": managed,
               "r1_base": {k: v for k, v in inherited.get("r1_base", legacy_base).items() if k in managed},
               "r1_base_line_ending_variants": {k: v for k, v in inherited.get("r1_base_line_ending_variants", legacy_variants).items() if k in managed},
               "reviewed_previous_hashes": {key: sorted(values) for key, values in sorted(reviewed.items())},
               "reviewed_baselines": {**inherited.get("reviewed_baselines", {}), **baseline_names},
               "preserve": inherited.get("preserve", [".git", ".idea", ".venv", "uv.lock", "workspace", "results", ".lion-upgrade-backups", "unlisted user files"]),
               "conflicts": "abort before managed-file writes; preserve local edits; reviewed manual merge required",
               "baseline_qualification": "Exact reviewed release bytes and inherited predecessor hashes; unknown local edits remain conflicts",
               "data_migration": "Installer rollback restores managed code only; workspace profiles, database changes and external runtime remain separate."}
    upgrade_raw = (json.dumps(upgrade, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    selected.update({"MANIFEST.json": manifest_raw, "UPGRADE_MANIFEST.json": upgrade_raw})
    if manifest_only:
        (root / "MANIFEST.json").write_bytes(manifest_raw)
        (root / "UPGRADE_MANIFEST.json").write_bytes(upgrade_raw)
        return {"status": "MANIFESTS_FROZEN", "version": version, "to": label,
                "files": len(selected), "managed_files": len(managed),
                "manifest_sha256": sha(manifest_raw), "upgrade_manifest_sha256": sha(upgrade_raw)}
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for relative, raw in sorted(selected.items()):
            if relative not in MANIFEST_NAMES and sources[relative].read_bytes() != raw:
                raise ValueError("Source changed during packaging: " + relative)
            archive.writestr(PREFIX + relative, raw)
    return {"status": "PACKAGED", "version": version, "to": label, "path": str(output),
            "bytes": output.stat().st_size, "sha256": sha(output.read_bytes()), "files": len(selected),
            "managed_files": len(managed)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--baseline-sha256", help="Exact reviewed archive SHA-256 (recommended for ZIP baselines)")
    parser.add_argument("--previous", action="append", type=Path, default=[])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--manifest-only", action="store_true", help="Freeze reviewed manifests without creating a ZIP")
    args = parser.parse_args()
    try:
        if not args.output and not args.manifest_only:
            parser.error("--output is required unless --manifest-only is selected")
        result = build_release(ROOT, args.baseline, args.previous, args.output, args.baseline_sha256,
                               manifest_only=args.manifest_only)
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        parser.exit(2, str(error) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
