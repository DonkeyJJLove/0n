"""Verify that a Studio wheel contains the same runtime resources as the checkout."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
from zipfile import BadZipFile, ZipFile

PRIVATE_NAMES = {"ai_platform_architecture.json.gz", "reviewed-preclick-incident.json",
                 "deployment-bindings.local.json", "browser-owner-helper.local.py"}


def check_wheel(wheel: Path, source: Path) -> tuple[int, list[str]]:
    package = source / "lion_studio"
    paths = [
        package / "_vendor" / "acorn" / name
        for name in ("acorn.cjs", "LICENSE", "PROVENANCE.json")
    ]
    paths.extend(package / "r24_ledger" / name for name in ("LICENSE.txt", "SOURCE.json"))
    for directory in (package / "data", package / "web"):
        paths.extend(path for path in directory.iterdir()
                     if path.is_file() and path.name.casefold() not in PRIVATE_NAMES)

    errors = []
    public_atlas = package / "data" / "ai_platform_architecture.public.json.gz"
    if not public_atlas.is_file():
        errors.append(f"Missing public atlas in source: {public_atlas.name}")
    private = (package / "data" / "ai_platform_architecture.json.gz",
               source.parent / "tools/browser_bridge/reviewed-preclick-incident.json",
               source.parent / "configs/deployment-bindings.local.json",
               source.parent / "configs/browser-owner-helper.local.py")
    private_hashes = {}
    for path in private:
        if path.is_file():
            private_hashes.setdefault(path.stat().st_size, set()).add(sha256(path.read_bytes()).digest())
    with ZipFile(wheel) as archive:
        counts = Counter(archive.namelist())
        for member in archive.infolist():
            if Path(member.filename.replace("\\", "/")).name.casefold() in PRIVATE_NAMES:
                errors.append(f"Private member: {member.filename}")
            elif member.file_size in private_hashes and sha256(archive.read(member)).digest() in private_hashes[member.file_size]:
                errors.append(f"Private contents: {member.filename}")
        for path in sorted(paths):
            member = path.relative_to(source).as_posix()
            if counts[member] != 1:
                errors.append(f"{member}: expected one copy, found {counts[member]}")
            elif archive.read(member) != path.read_bytes():
                errors.append(f"{member}: contents differ from the checkout")
    return len(paths), errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    args = parser.parse_args()
    try:
        checked, errors = check_wheel(args.wheel, Path(__file__).resolve().parents[1] / "src")
    except (OSError, BadZipFile) as exc:
        parser.exit(1, f"{exc}\n")
    if errors:
        parser.exit(1, "\n".join(errors) + "\n")
    print(f"Verified {checked} Studio package resources.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
