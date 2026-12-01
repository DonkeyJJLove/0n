"""Plan or apply reviewed Studio files, preserving local data and exact backups.

Run from an unpacked release outside the project:
  python install_upgrade.py --target "." --apply
Without --apply this command is read-only. Local edits cause a conflict.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_TARGET = str(Path.home() / "PycharmProjects/0!n")
PROTECTED = {".idea", ".venv", ".git", "workspace", "results", "uv.lock", ".lion-upgrade-backups", ".0n-migration.json"}
PROTECTED_PREFIXES = ("docs/legacy-lion",)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def is_link(path):
    """Also reject Windows junctions on Python 3.11 (before Path.is_junction)."""
    try:
        attrs = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(attrs.st_mode) or bool(getattr(attrs, "st_file_attributes", 0) & 0x400)


def reject_links(path, root):
    for parent in [path, *path.parents]:
        if is_link(parent):
            raise ValueError(f"Dowiązanie w ścieżce: {parent}")
        if parent == root:
            break


def safe_path(root, relative):
    if not isinstance(relative, str) or not relative:
        raise ValueError("Pusta lub nieprawidłowa ścieżka manifestu")
    parts = relative.split("/")
    if any(part in {"", ".", ".."} or part.endswith((".", " ")) or re.search(r'[\\:<>"|?*]', part) for part in parts):
        raise ValueError(f"Niebezpieczna ścieżka manifestu: {relative}")
    lower = relative.casefold()
    if (parts[0].casefold() in PROTECTED or any(lower == prefix or lower.startswith(prefix + "/") for prefix in PROTECTED_PREFIXES)
            or re.search(r"\.pre-r\d[^/]*\.local\.md$", lower)):
        raise ValueError(f"Chroniona ścieżka: {relative}")
    candidate = root.joinpath(*parts)
    reject_links(candidate, root)
    if not candidate.resolve().is_relative_to(root.resolve()):
        raise ValueError("Ścieżka poza katalogiem docelowym")
    return candidate


def atomic_copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".lion-install-tmp")
    if temp.exists() or is_link(temp):
        raise ValueError(f"Istnieje plik tymczasowy: {temp}")
    try:
        shutil.copy2(source, temp)
        written = sha(temp)
        os.replace(temp, target)
        return written
    finally:
        if temp.exists():
            temp.unlink()


def write_journal(path, journal):
    temp = path.with_name(path.name + ".tmp")
    if temp.exists() or is_link(temp):
        raise ValueError(f"Istnieje plik tymczasowy dziennika: {temp}")
    try:
        with temp.open("x", encoding="utf-8") as stream:
            json.dump(journal, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def git(target, *args):
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    environment.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0")
    return subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull,
         "--literal-pathspecs", "-C", str(target), *args],
        capture_output=True, check=True, env=environment, timeout=20,
    ).stdout


def git_path(target, option):
    output = git(target, "rev-parse", "--path-format=absolute", option)
    return Path(os.fsdecode(output.rstrip(b"\r\n"))).resolve()


def git_preimage(target, item):
    """Pin only an ordinary, clean, committed file that we can reconstruct exactly."""
    path = item["path"]
    try:
        if git_path(target, "--show-toplevel") != target.resolve():
            return None
        commit = git(target, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
        meta = git(target, "ls-tree", "-z", commit, "--", path).partition(b"\t")[0].split()
        if len(meta) != 3 or meta[0] not in {b"100644", b"100755"} or meta[1] != b"blob":
            return None
        index = git(target, "ls-files", "-z", "--stage", "--", path).partition(b"\t")[0].split()
        if index != [meta[0], meta[2], b"0"]:
            return None
        # Never execute a custom clean/smudge program to qualify restore material.
        attrs = git(target, "check-attr", "-z", "filter", "working-tree-encoding", "ident", "--", path)
        if any(value not in {b"unspecified", b"unset"} for value in attrs.split(b"\0")[2::3]):
            return None
        git(target, "diff-files", "--quiet", "--no-ext-diff", "--no-textconv", "--", path)
        blob = meta[2].decode("ascii")
        raw = git(target, "cat-file", "blob", blob)
        encoding = "raw"
        if hashlib.sha256(raw).hexdigest() != item["before"]:
            if hashlib.sha256(raw.replace(b"\n", b"\r\n")).hexdigest() != item["before"]:
                return None
            encoding = "lf-to-crlf"
        ref = "refs/lion/restore/" + commit
        try:
            git(target, "update-ref", ref, commit, "0" * len(commit))
        except subprocess.CalledProcessError:
            pass  # Another linked worktree may have already pinned this commit.
        if git(target, "rev-parse", "--verify", ref).decode().strip() != commit:
            return None
        return {"kind": "git", "ref": ref, "commit": commit, "oid": blob, "git_mode": meta[0].decode(),
                "encoding": encoding}
    except (OSError, subprocess.SubprocessError):
        return None  # The exact private preimage must be verified before proceeding.


def capture(target, directory, item):
    source = safe_path(target, item["path"])
    item["before_mode"] = stat.S_IMODE(source.stat().st_mode)
    reference = git_preimage(target, item)
    if reference:
        item["preimage"] = reference
        return
    saved = safe_path(directory / "files", item["path"])
    saved.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, saved)
    if sha(saved) != item["before"] or stat.S_IMODE(saved.stat().st_mode) != item["before_mode"]:
        raise ValueError(f"Niezgodna kopia: {item['path']}")
    item["preimage"] = {"kind": "local"}


def original_content(target, directory, item):
    """Validate the receipt and return exact bytes or a validated legacy/local file."""
    reference = item.get("preimage", {"kind": "local"})
    if reference["kind"] == "local":
        source = safe_path(directory / "files", item["path"])
        if sha(source) == item["before"] and (item.get("before_mode") is None
                or stat.S_IMODE(source.stat().st_mode) == item["before_mode"]):
            return source
    elif reference["kind"] == "git":
        commit, oid = reference["commit"], reference["oid"]
        if (not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", commit) or len(oid) != len(commit)
                or not re.fullmatch(r"[a-f0-9]+", oid) or reference["ref"] != "refs/lion/restore/" + commit):
            raise ValueError("Nieprawidłowa referencja przywracania Git")
        try:
            pinned = git(target, "rev-parse", "--verify", reference["ref"]).decode().strip()
            tree = git(target, "ls-tree", "-z", commit, "--", item["path"]).partition(b"\t")[0].split()
            if pinned == commit and tree == [reference["git_mode"].encode(), b"blob", oid.encode()]:
                raw = git(target, "cat-file", "blob", oid)
                if reference["encoding"] == "lf-to-crlf":
                    raw = raw.replace(b"\n", b"\r\n")
                elif reference["encoding"] != "raw":
                    raise ValueError("Nieznany format przedobrazu Git")
                if hashlib.sha256(raw).hexdigest() == item["before"] and 0 <= item["before_mode"] <= 0o7777:
                    return raw
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(f"Brak potwierdzonego przedobrazu Git: {item['path']}") from exc
    raise ValueError(f"Niezgodna kopia: {item['path']}")


def restore_original(target, directory, item, destination):
    original = original_content(target, directory, item)
    if isinstance(original, Path):
        return atomic_copy(original, destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, filename = tempfile.mkstemp(dir=destination.parent)
    temporary = Path(filename)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(original)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.chmod(item["before_mode"])
        os.replace(temporary, destination)
        return sha(destination)
    finally:
        temporary.unlink(missing_ok=True)


def matches(path, item, stage):
    if not path.is_file():
        return not path.exists() and item[stage] is None
    mode = item.get(stage + "_mode")
    return sha(path) == item[stage] and (mode is None or stat.S_IMODE(path.stat().st_mode) == mode)


def restore_items(target, backup, items):
    errors = []
    for item in reversed(items):
        try:
            dest = safe_path(target, item["path"])
            if not matches(dest, item, "written"):
                raise ValueError("Plik zmienił się od zapisu instalatora; zachowano lokalne zmiany")
            if item["before"] is not None:
                restore_original(target, backup, item, dest)
                if not matches(dest, item, "before"):
                    raise ValueError("Niezgodny zapis przywracania")
            elif dest.exists():
                dest.unlink()
        except Exception as exc:
            errors.append(f"{item['path']}: {exc}")
    return errors


@contextmanager
def mutation_lock(target):
    backup_root = target / ".lion-upgrade-backups"
    reject_links(backup_root, target)
    backup_root.mkdir(exist_ok=True)
    lock = backup_root / ".install.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise ValueError(f"Istnieje blokada instalatora: {lock}. Sprawdź poprzedni proces i jego log.") from exc
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump({"pid": os.getpid(), "created_at": datetime.now(timezone.utc).isoformat()}, stream)
    try:
        yield backup_root
    finally:
        lock.unlink()


def validate_requirements(target, manifest):
    """Qualify a delta's complete existing runtime before any managed write."""
    requirement = manifest.get("requires")
    if requirement is None:
        return
    if not isinstance(requirement, dict) or set(requirement) != {"path", "sha256"}:
        raise ValueError("Nieprawidłowy kontrakt wymagań aktualizacji")
    source = safe_path(ROOT, requirement["path"])
    if not source.is_file() or sha(source) != requirement["sha256"]:
        raise ValueError("Niezgodna integralność wymagań pakietu")
    document = json.loads(source.read_text(encoding="utf-8"))
    if document.get("schema") != "lion.studio.existing-runtime/v1" or not isinstance(document.get("files"), dict) or not document["files"]:
        raise ValueError("Nieprawidłowy kontrakt kompletności R11")
    if not target.is_dir():
        raise ValueError("Wymagana istniejąca kompletna instalacja R11; delta nie jest samodzielnym instalatorem")
    if ROOT.resolve().is_relative_to(target.resolve()) or target.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError("Rozpakuj aktualizację poza projektem docelowym")
    mismatches = []
    for relative, accepted in document["files"].items():
        if not isinstance(accepted, list) or not accepted or any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value) for value in accepted):
            raise ValueError("Nieprawidłowy SHA256 wymagań: " + relative)
        candidate = safe_path(target, relative)
        if not candidate.is_file() or sha(candidate) not in accepted:
            mismatches.append(relative)
    if mismatches:
        raise ValueError("Wymagana kompletna instalacja R11/R11.1 bez nieznanych zmian. Niczego nie zapisano. Niezgodności: " + ", ".join(mismatches))


def install(target, apply=False):
    target = Path(target).absolute()
    reject_links(target, target)
    if target.resolve() == ROOT.resolve():
        raise ValueError("Rozpakuj aktualizację obok projektu, nie do niego")
    manifest = json.loads((ROOT / "UPGRADE_MANIFEST.json").read_text(encoding="utf-8"))
    validate_requirements(target, manifest)
    base = manifest.get("r1_base", {})
    base_variants = manifest.get("r1_base_line_ending_variants", {})
    previous = manifest.get("reviewed_previous_hashes", {})
    if not isinstance(manifest.get("files"), dict):
        raise ValueError("Nieprawidłowy manifest: files musi być mapą ścieżek i SHA256")
    planned = []
    conflicts = []
    for relative, expected in manifest["files"].items():
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ValueError(f"Nieprawidłowy SHA256: {relative}")
        source = safe_path(ROOT, relative)
        destination = safe_path(target, relative)
        if not source.is_file() or sha(source) != expected:
            raise ValueError(f"Niezgodna integralność pakietu: {relative}")
        current = sha(destination) if destination.is_file() else None
        if destination.exists() and not destination.is_file():
            conflicts.append(relative)
        elif current == expected:
            continue
        elif current is not None and current not in [base.get(relative), *base_variants.get(relative, []), *previous.get(relative, [])]:
            conflicts.append(relative)
        planned.append({"path": relative, "before": current, "after": expected})
    plan = {"target": str(target), "files_to_write": len(planned), "conflicts": conflicts,
            "preserved": sorted(PROTECTED) + list(PROTECTED_PREFIXES) + ["*.pre-R*.local.md", "unlisted user files"],
            "mode": "APPLY" if apply else "PLAN", "release": manifest.get("to"), "changes": planned}
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    if conflicts:
        raise ValueError("Lokalnie zmienione pliki wymagają scalenia. Niczego nie nadpisano. Szczegóły powyżej.")
    if not apply or not planned:
        return plan
    target.mkdir(parents=True, exist_ok=True)
    with mutation_lock(target) as backup_root:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = backup_root / stamp
        backup.mkdir(exist_ok=False)
        journal = {"schema": "lion.studio.restore/v3", "target": str(target), "created_at": stamp, "files": planned, "completed": False}
        for item in planned:
            item["after_mode"] = stat.S_IMODE(safe_path(ROOT, item["path"]).stat().st_mode)
            if item["before"] is not None:
                original = safe_path(target, item["path"])
                if sha(original) != item["before"]:
                    raise ValueError(f"Plik zmienił się przed wykonaniem kopii: {item['path']}")
                capture(target, backup, item)
        log = backup / "restore.json"
        write_journal(log, journal)
        applied = []
        try:
            for item in planned:
                dest = safe_path(target, item["path"])
                if not matches(dest, item, "before"):
                    raise ValueError(f"Plik zmienił się podczas instalacji: {item['path']}")
                written = atomic_copy(safe_path(ROOT, item["path"]), dest)
                applied.append({**item, "written": written, "written_mode": stat.S_IMODE(dest.stat().st_mode)})
                if written != item["after"] or not matches(dest, item, "after"):
                    raise ValueError(f"Błąd weryfikacji zapisu: {item['path']}")
            journal["completed"] = True
            write_journal(log, journal)
        except Exception as exc:
            errors = restore_items(target, backup, applied)
            journal.update(completed=False, rolled_back=not errors, rollback_errors=errors, error=str(exc))
            try:
                write_journal(log, journal)
            except OSError:
                pass
            if errors:
                raise OSError(f"Instalacja przerwana; przywracanie niepełne. Sprawdź {log}: {'; '.join(errors)}") from exc
            raise
        print(f"Zaktualizowano. Kopia: {backup}\nUruchom: {target / 'run_studio.py'}")
        return {**plan, "backup": str(backup)}


def rollback(backup, apply=False, restore_into=None):
    backup = Path(backup).absolute()
    reject_links(backup / "restore.json", backup.parent.parent)
    journal = json.loads((backup / "restore.json").read_text(encoding="utf-8"))
    owner = Path(journal["target"]).absolute()
    if backup.parent.parent.resolve() != owner.resolve() or backup.parent.name != ".lion-upgrade-backups":
        raise ValueError("Kopia nie należy do wskazanego projektu")
    target = owner if restore_into is None else Path(restore_into).absolute()
    state = backup
    if target.resolve() != owner.resolve():
        reject_links(target, target)
        try:
            if any(git_path(root, "--show-toplevel") != root.resolve() for root in (owner, target)):
                raise ValueError("Cel nie jest korzeniem worktree")
            if git_path(owner, "--git-common-dir") != git_path(target, "--git-common-dir"):
                raise ValueError("Worktree należy do innego repozytorium")
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("Nie można potwierdzić wspólnego repozytorium worktree") from exc
        identity = hashlib.sha256(os.fsencode(str(backup.resolve()))).hexdigest()
        state = target / ".lion-upgrade-backups" / ("linked-" + identity)
        reject_links(state / "restore.json", target)
    if apply:
        with mutation_lock(target):
            state.mkdir(exist_ok=True)
            return _rollback_checked(backup, state, target, journal, apply=True)
    return _rollback_checked(backup, state, target, journal, apply=False)


def _rollback_checked(backup, state, target, source_journal, apply=False):
    state_file = state / ("restore.json" if state == backup else "linked-state.json")
    reject_links(state_file, target)
    if state_file.exists():
        journal = json.loads(state_file.read_text(encoding="utf-8"))
        if journal["files"] != source_journal["files"]:
            raise ValueError("Zmieniono zakres manifestu przywracania")
    else:
        journal = {**source_journal, "target": str(target), "restore_source": str(backup),
                   "rollback_in_progress": False}
    items = journal["files"]
    pending = []
    recoverable = not journal.get("completed", False) or journal.get("rollback_in_progress", False)
    for item in items:
        dest = safe_path(target, item["path"])
        if dest.exists() and not dest.is_file():
            raise ValueError(f"Ścieżka nie jest plikiem: {item['path']}")
        if item["before"] is not None:
            original_content(target, backup, item)
        if matches(dest, item, "before"):
            continue
        if not matches(dest, item, "after"):
            raise ValueError(f"Plik zmienił się po aktualizacji: {item['path']}; przerwano rollback")
        pending.append(item)
    if not pending:
        print("Rollback: stan sprzed aktualizacji już przywrócony. Plików do zmiany: 0")
        return {"files_to_write": 0, "target": str(target)}
    if len(pending) != len(items) and not recoverable:
        raise ValueError("Mieszany stan po zakończonej aktualizacji; przerwano rollback, aby zachować lokalne zmiany")
    print(f"Rollback {len(pending)} plików do {target}. Apply={apply}")
    if apply:
        # Preserve upgraded bytes too, so a failed rollback can be compensated.
        recovery = state / ("rollback-recovery-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        recovery.mkdir(exist_ok=False)
        recovery_items = []
        recovery_by_path = {}
        for item in pending:
            current = safe_path(target, item["path"])
            entry = {"path": item["path"], "before": item["after"], "after": item["before"]}
            capture(target, recovery, entry)
            recovery_by_path[item["path"]] = entry
            if not matches(current, item, "after"):
                raise ValueError(f"Plik zmienił się przed rollback: {item['path']}")
        write_journal(recovery / "compensation.json",
                      {"schema": "lion.studio.rollback-compensation/v1", "target": str(target),
                       "source": str(backup), "files": list(recovery_by_path.values())})
        journal["rollback_in_progress"] = True
        write_journal(state_file, journal)
        try:
            for item in pending:
                dest = safe_path(target, item["path"])
                if not matches(dest, item, "after"):
                    raise ValueError(f"Plik zmienił się podczas rollback: {item['path']}")
                if item["before"] is not None:
                    written = restore_original(target, backup, item, dest)
                else:
                    dest.unlink()
                    written = None
                entry = recovery_by_path[item["path"]]
                entry.update(written=written, written_mode=stat.S_IMODE(dest.stat().st_mode) if dest.exists() else None)
                recovery_items.append(entry)
                if written != item["before"] or not matches(dest, item, "before"):
                    raise ValueError(f"Niezgodny zapis rollback: {item['path']}")
            journal.update(rolled_back=True, rollback_in_progress=False)
            write_journal(state_file, journal)
        except Exception as exc:
            errors = restore_items(target, recovery, recovery_items)
            if errors:
                raise OSError(f"Rollback przerwany i przywracanie niepełne. Kopia: {recovery}; {'; '.join(errors)}") from exc
            raise
    return {"files_to_write": len(pending), "target": str(target)}


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default=DEFAULT_TARGET)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--rollback", type=Path)
    parser.add_argument("--restore-into", type=Path, help="Odtwórz ten sam manifest w innym worktree tego repozytorium")
    args = parser.parse_args()
    try:
        if args.restore_into and not args.rollback:
            raise ValueError("--restore-into wymaga --rollback")
        rollback(args.rollback, args.apply, args.restore_into) if args.rollback else install(args.target, args.apply)
    except (ValueError, OSError) as exc:
        print(f"PRZERWANO: {exc}", file=sys.stderr)
        sys.exit(1)
