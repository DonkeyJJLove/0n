"""Build a transparent R12 test delta for an existing complete R11 project.

Only changed/new managed source is shipped. Historical installed files remain
in place; this builder never deletes them or includes private workspace data.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import zipfile

from package_studio import CODE_ROOTS, ROOT_FILES, permitted, release_version, sha

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "LION_R12_RC1/"
GENERATED = {"MANIFEST.json", "UPGRADE_MANIFEST.json", "REQUIRES_R11.json"}
BASELINE_ARCHIVE_SHA256 = "dd4191b90f6ab525bea3447842bf1f93030934b9f807541feaa989d3e796b54c"


def read_tree(root):
    root = Path(root).resolve()
    content = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if not permitted(relative):
            continue
        if path.is_symlink():
            raise ValueError("Linked package source: " + relative)
        if path.is_file():
            content[relative] = path.read_bytes()
    return content


def selected(relative):
    if not permitted(relative) or relative in GENERATED or relative.casefold().endswith(".ps1"):
        return False
    if relative.startswith("reports/") and not relative.startswith("reports/r12"):
        return False
    return relative.split("/")[0] in CODE_ROOTS or relative in ROOT_FILES or (
        "/" not in relative and relative.endswith(".py"))


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_delta(root, baseline, reviewed, output, *, baseline_archive_sha256=None):
    root, baseline, output = Path(root).resolve(), Path(baseline).resolve(), Path(output).resolve()
    if output.is_relative_to(root) or output.is_relative_to(baseline):
        raise ValueError("Write ZIP outside source and baseline")
    if root == baseline or root.is_relative_to(baseline) or baseline.is_relative_to(root):
        raise ValueError("Baseline must be a separate frozen input directory")
    version, label = release_version(root)
    current, before = read_tree(root), read_tree(baseline)
    if "MANIFEST.json" not in before or "pyproject.toml" not in before or "src/lion_studio/communication_devices.py" not in before:
        raise ValueError("Delta requires the complete frozen R11 baseline")
    baseline_manifest = json.loads(before["MANIFEST.json"])
    if not str(baseline_manifest.get("version", "")).startswith("0.11."):
        raise ValueError("Delta requires an R11 baseline manifest")
    inherited_files = baseline_manifest.get("files")
    if not isinstance(inherited_files, dict) or not inherited_files:
        raise ValueError("Missing baseline deployment manifest")
    missing = sorted(set(inherited_files) - before.keys())
    if missing:
        raise ValueError("Incomplete frozen baseline: " + ", ".join(missing))
    # The uploaded project contains a documented two-file hotfix while its old
    # release manifest intentionally stayed unchanged. Use actual frozen bytes.
    deployment = {relative: sha(before[relative]) for relative in inherited_files}
    changed = {relative: raw for relative, raw in current.items()
               if selected(relative) and before.get(relative) != raw}
    for required in ("APPLY_R12_RC1.py", "install_upgrade.py"):
        if required not in current:
            raise ValueError("Missing package entrypoint: " + required)
        # Bootstrap code must be available in the unpacked delta even if the
        # exact existing target already carries that implementation.
        changed[required] = current[required]
    ancestors = [before]
    reviewed_sources = []
    for source in reviewed:
        source = Path(source).resolve()
        ancestor = read_tree(source)
        manifest = json.loads(ancestor.get("MANIFEST.json", b"{}"))
        if not str(manifest.get("version", "")).startswith("0.11."):
            raise ValueError("Reviewed ancestor must be R11 or R11.1")
        for relative, fingerprint in manifest.get("files", {}).items():
            if relative not in ancestor or sha(ancestor[relative]) != fingerprint:
                raise ValueError("Reviewed ancestor payload mismatch: " + relative)
        ancestors.append(ancestor)
        reviewed_sources.append({"directory": source.name, "manifest_sha256": sha(ancestor["MANIFEST.json"])})
    # Normalize paths that differ in another supported R11 variant, even when
    # the uploaded hotfixed baseline already has the desired bytes. Otherwise
    # one deployment manifest would misdescribe a full R11.1 target.
    for relative, raw in current.items():
        if selected(relative) and any(relative in tree and tree[relative] != raw for tree in ancestors):
            changed[relative] = raw
    required_paths = sorted(set(inherited_files) | {relative for relative in before if
        relative.startswith("src/") or "/" not in relative and relative in
        {"pyproject.toml", "run_studio.py", "run_broker.py", "run_core.py", "run_demo.py"}})
    if "run_studio.py" not in required_paths:
        raise ValueError("Missing baseline Studio launcher")
    requirement_files = {}
    for relative in required_paths:
        # An omitted managed path must already have the exact bytes described
        # by the deployment manifest. Only shipped paths can be normalized.
        accepted = {sha(before[relative])}
        if relative in changed:
            accepted.update(sha(tree[relative]) for tree in ancestors if relative in tree)
            accepted.add(sha(changed[relative]))
            for tree in ancestors:
                raw = tree.get(relative, b"")
                if b"\0" not in raw and b"\n" in raw:
                    try:
                        raw.decode("utf-8")
                    except UnicodeDecodeError:
                        continue
                    normalized = raw.replace(b"\r\n", b"\n")
                    accepted.update((sha(normalized), sha(normalized.replace(b"\n", b"\r\n"))))
        requirement_files[relative] = sorted(accepted)
    requirement = {"schema": "lion.studio.existing-runtime/v1", "requires": "COMPLETE_R11_OR_R11_1",
        "scope": "All baseline managed files plus existing source and entrypoints; omitted paths require exact deployment bytes, shipped paths allow reviewed preimages and candidate postimages",
        "files": requirement_files}
    changed["REQUIRES_R11.json"] = encoded(requirement)
    deployment.update({relative: sha(raw) for relative, raw in changed.items()})
    deployment.pop("MANIFEST.json", None)
    deployment.pop("UPGRADE_MANIFEST.json", None)
    payload_names = sorted([*changed, "MANIFEST.json"])
    omitted = sorted(relative for relative in inherited_files if relative not in changed)
    manifest = {"schema": "lion.polyhedral.studio.release/v2", "version": version,
        "distribution_profile": "DELTA_FOR_EXISTING_R11", "files": deployment,
        "payload_files": payload_names,
        "payload_scope": "Changed/new files only. Unshipped installed managed files remain in place. No deletion or private-data migration.",
        "baseline_archive_sha256": baseline_archive_sha256,
        "baseline_manifest_sha256": sha(before["MANIFEST.json"]),
        "baseline_actual_bytes": True, "reviewed_ancestors": reviewed_sources,
        "omitted_unchanged_managed_files": omitted}
    changed["MANIFEST.json"] = encoded(manifest)
    managed = {relative: sha(raw) for relative, raw in sorted(changed.items())}
    reviewed_hashes = {}
    for relative in managed:
        accepted = {sha(tree[relative]) for tree in ancestors if relative in tree}
        if relative in requirement_files:
            accepted.update(requirement_files[relative])
        reviewed_hashes[relative] = sorted(accepted)
    upgrade = {"schema": "lion.studio.upgrade/v1", "version": version, "to": label,
        "from": ["R11", "R11.1", "R11_SOURCE_HISTORY_FIX_1"],
        "distribution_profile": "DELTA_FOR_EXISTING_R11", "files": managed,
        "requires": {"path": "REQUIRES_R11.json", "sha256": managed["REQUIRES_R11.json"]},
        "r1_base": {relative: sha(before[relative]) for relative in managed if relative in before},
        "reviewed_previous_hashes": reviewed_hashes,
        "preserve": [".git", ".idea", ".venv", "workspace", "results", "uv.lock", ".lion-upgrade-backups", "all unlisted files"],
        "data_migration": "NONE; code rollback only; workspace/database changes remain separate",
        "deletions": [], "entrypoint": "APPLY_R12_RC1.py"}
    changed["UPGRADE_MANIFEST.json"] = encoded(upgrade)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for relative, raw in sorted(changed.items()):
            if relative not in GENERATED and (root / relative).read_bytes() != raw:
                raise ValueError("Source changed during packaging: " + relative)
            info = zipfile.ZipInfo(PREFIX + relative, date_time=(2026, 10, 19, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, raw)
    return {"status": "PACKAGED", "version": version, "release": label, "path": str(output),
        "sha256": sha(output.read_bytes()), "bytes": output.stat().st_size,
        "payload_files": len(changed), "managed_deployment_files": len(deployment),
        "distribution_profile": "DELTA_FOR_EXISTING_R11"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--reviewed", type=Path, action="append", default=[])
    parser.add_argument("--baseline-archive-sha256")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(build_delta(ROOT, args.baseline, args.reviewed, args.output,
        baseline_archive_sha256=args.baseline_archive_sha256), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
