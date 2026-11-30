"""Build the reviewed R13 delta for an existing complete R11/R12 Studio.

The archive contains managed source changes, new tests and R13 evidence only.
Old installed documentation, receipts and reports remain in place. They are not
silently made mandatory on projects which never installed that historical release.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import zipfile

from package_studio import CODE_ROOTS, ROOT_FILES, permitted, release_version, sha

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "LION_R13_RC1/"
GENERATED = {"MANIFEST.json", "UPGRADE_MANIFEST.json", "REQUIRES_R13.json"}
SUPPORTED_VERSIONS = {"0.11.0", "0.11.1", "0.12.0rc1"}
# The uploaded frozen R11 project had this exact reviewed two-file source fix.
# Its historical release manifest deliberately retained the published R11 hash.
HOTFIX_MANIFEST = "26d7b1c99b9ab7d1622f26c6b70eaf7e3c5e2a4862c849533d6c6480376dba3f"
HOTFIX_BYTES = {
    "src/lion_studio/source_workspace.py": "b526c04bf976329eb12a7c0c1dc10672874c3a04a5cb4e3d0b6fd4baf9f0a4ad",
    "src/lion_studio/web/source-explorer.js": "c7b86f0a6b87b1e9d07e29ce1fe5a264192053728a88d5d68226a5dabae3dc4e",
}


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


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
    if relative.startswith("reports/"):
        return relative.startswith("reports/r13/")
    if relative.startswith("docs/"):
        return relative.startswith("docs/R13_")
    # Old launchers/builders/receipts are historical installed files. Do not
    # reship their hashes merely because a previous variant did not have them.
    if relative.startswith("APPLY_") or relative.startswith("REQUIRES_"):
        return relative in {"APPLY_R13.py", "REQUIRES_R13.json"}
    return relative.split("/")[0] in CODE_ROOTS or relative in ROOT_FILES or (
        "/" not in relative and relative.endswith(".py"))


def reviewed_tree(root):
    tree = read_tree(root)
    manifest = json.loads(tree.get("MANIFEST.json", b"{}"))
    if manifest.get("version") not in SUPPORTED_VERSIONS:
        raise ValueError("Reviewed source must be a complete R11/R11.1/R12 RC1 deployment")
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError("Missing complete deployment manifest")
    mismatches = {}
    for relative, fingerprint in files.items():
        if relative not in tree:
            raise ValueError("Incomplete reviewed deployment: " + relative)
        actual = sha(tree[relative])
        if actual != fingerprint:
            mismatches[relative] = actual
    if mismatches and not (sha(tree["MANIFEST.json"]) == HOTFIX_MANIFEST and mismatches == HOTFIX_BYTES):
        raise ValueError("Reviewed deployment payload mismatch: " + ", ".join(sorted(mismatches)))
    for required in ("pyproject.toml", "run_studio.py", "src/lion_studio/communication_devices.py"):
        if required not in files:
            raise ValueError("Incomplete Studio baseline: " + required)
    return tree, manifest


def line_hashes(raw):
    result = {sha(raw)}
    if b"\0" not in raw and b"\n" in raw:
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            return result
        normalized = raw.replace(b"\r\n", b"\n")
        result.update((sha(normalized), sha(normalized.replace(b"\n", b"\r\n"))))
    return result


def build_delta(root, baseline, reviewed, output, *, baseline_archive_sha256=None):
    root, baseline, output = Path(root).resolve(), Path(baseline).resolve(), Path(output).resolve()
    if output.is_relative_to(root) or output.is_relative_to(baseline):
        raise ValueError("Write ZIP outside source and baseline")
    if root == baseline or root.is_relative_to(baseline) or baseline.is_relative_to(root):
        raise ValueError("Baseline must be a separate frozen directory")
    version, label = release_version(root)
    if version != "0.13.0rc1":
        raise ValueError("R13 RC1 builder requires project version 0.13.0rc1")
    current = read_tree(root)
    before, baseline_manifest = reviewed_tree(baseline)
    ancestors = [before]
    manifests = [baseline_manifest]
    reviewed_sources = []
    for source in reviewed:
        source = Path(source).resolve()
        if source == root or source.is_relative_to(root) or root.is_relative_to(source):
            raise ValueError("Reviewed source must be frozen separately")
        ancestor, manifest = reviewed_tree(source)
        ancestors.append(ancestor)
        manifests.append(manifest)
        reviewed_sources.append({"directory": source.name, "manifest_sha256": sha(ancestor["MANIFEST.json"]),
                                 "version": manifest["version"]})
    # A single exact post-install manifest can describe all supported targets
    # if it tracks their common baseline plus the normalized shipped increment.
    # Extra old reports/receipts remain preserved, explicitly untracked by R13.
    common_managed = set.intersection(*(set(m["files"]) for m in manifests))
    for required in ("pyproject.toml", "run_studio.py", "src/lion_studio/communication_devices.py"):
        if required not in common_managed:
            raise ValueError("Missing common existing-runtime prerequisite: " + required)
    changed = {relative: raw for relative, raw in current.items() if selected(relative) and
               any(tree.get(relative) != raw for tree in ancestors)}
    for required in ("APPLY_R13.py", "install_upgrade.py"):
        if required not in current:
            raise ValueError("Missing package bootstrap: " + required)
        changed[required] = current[required]
    # This delivery is intentionally inspectable source. Retained compressed
    # baseline assets may stay installed, but a new binary requires a separate
    # explicit packaging design rather than silently entering this ZIP.
    for relative, raw in changed.items():
        if Path(relative).suffix.casefold() in {".exe", ".dll", ".pyd", ".so", ".dylib", ".sys", ".node", ".zip", ".gz", ".7z"} or b"\0" in raw:
            raise ValueError("Binary payload is outside this source-only release: " + relative)
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Non-UTF8 payload is outside this source-only release: " + relative) from exc
    # Non-shipped tracked paths must already have identical bytes in every
    # supported deployment. Do not accept arbitrary preimages for omitted files.
    deployment = {}
    requirements = {}
    for relative in sorted(common_managed):
        if relative in GENERATED:
            continue
        raw = current.get(relative, before[relative])
        if relative not in changed:
            if any(tree[relative] != raw for tree in ancestors):
                raise ValueError("Unshipped managed path differs between variants: " + relative)
            deployment[relative] = sha(raw)
            requirements[relative] = [sha(raw)]
        else:
            accepted = {sha(changed[relative])}
            for tree in ancestors:
                if relative in tree:
                    accepted.update(line_hashes(tree[relative]))
            requirements[relative] = sorted(accepted)
    requirement = {"schema": "lion.studio.existing-runtime/v1", "requires": "COMPLETE_R11_OR_R12",
        "scope": "All common managed baseline files; omitted paths require exact deployed bytes. Newer optional files are normalized only through reviewed source preimages or absence.",
        "files": requirements}
    changed["REQUIRES_R13.json"] = encoded(requirement)
    deployment.update({relative: sha(raw) for relative, raw in changed.items()})
    deployment.pop("MANIFEST.json", None)
    deployment.pop("UPGRADE_MANIFEST.json", None)
    payload_names = sorted([*changed, "MANIFEST.json"])
    historical = sorted(set.union(*(set(m["files"]) for m in manifests)) - set(deployment) - GENERATED)
    manifest = {"schema": "lion.polyhedral.studio.release/v2", "version": version,
        "distribution_profile": "DELTA_FOR_EXISTING_R11_R12", "files": deployment,
        "payload_files": payload_names, "payload_scope": "Reviewed source changes and new R13 evidence only; no deletion or private workspace migration.",
        "baseline_archive_sha256": baseline_archive_sha256,
        "baseline_manifest_sha256": sha(before["MANIFEST.json"]), "baseline_actual_bytes": True,
        "reviewed_ancestors": reviewed_sources,
        "omitted_unchanged_managed_files": sorted(set(deployment) - set(changed)),
        "preserved_historical_untracked_files": historical}
    changed["MANIFEST.json"] = encoded(manifest)
    managed = {relative: sha(raw) for relative, raw in sorted(changed.items())}
    previous = {}
    for relative in managed:
        accepted = set()
        for tree in ancestors:
            if relative in tree:
                accepted.update(line_hashes(tree[relative]))
        previous[relative] = sorted(accepted)
    upgrade = {"schema": "lion.studio.upgrade/v1", "version": version, "to": "R13 RC1",
        "from": ["R11", "R11_SOURCE_HISTORY_FIX_1", "R11.1", "R12 RC1", "R12 RC1 + deck layout R12.1"],
        "distribution_profile": "DELTA_FOR_EXISTING_R11_R12", "files": managed,
        "requires": {"path": "REQUIRES_R13.json", "sha256": managed["REQUIRES_R13.json"]},
        "r1_base": {relative: sha(before[relative]) for relative in managed if relative in before},
        "reviewed_previous_hashes": previous,
        "preserve": [".git", ".idea", ".venv", "workspace", "results", "uv.lock", ".lion-upgrade-backups", "all unlisted files"],
        "data_migration": "SOURCE_ONLY; additive backward-compatible feature data remains in workspace. Code rollback never restores the whole workspace.",
        "deletions": [], "entrypoint": "APPLY_R13.py"}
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
    return {"status": "PACKAGED", "version": version, "release": "R13 RC1", "path": str(output),
        "sha256": sha(output.read_bytes()), "bytes": output.stat().st_size, "payload_files": len(changed),
        "managed_deployment_files": len(deployment), "distribution_profile": "DELTA_FOR_EXISTING_R11_R12"}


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
