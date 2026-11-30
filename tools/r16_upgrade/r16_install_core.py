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
    if any(part in {"", ".", ".."} or part.endswith((".", " ")) or re.search(r'[\\:<>"|?*\x00-\x1f]', part)
           or re.fullmatch(r'(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?', part) for part in parts):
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
        # Exclusive creation prevents following a linked temporary destination.
        with source.open('rb') as input_stream, temp.open('xb') as output_stream:
            shutil.copyfileobj(input_stream, output_stream)
            output_stream.flush()
            os.fsync(output_stream.fileno())
        shutil.copystat(source, temp)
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


def restore_items(target, backup, items):
    errors = []
    for item in reversed(items):
        try:
            dest = safe_path(target, item["path"])
            current = sha(dest) if dest.is_file() else None
            if (dest.exists() and not dest.is_file()) or current != item["written"]:
                raise ValueError("Plik zmienił się od zapisu instalatora; zachowano lokalne zmiany")
            if item["before"] is not None:
                original = safe_path(backup / "files", item["path"])
                if sha(original) != item["before"]:
                    raise ValueError("Niezgodna kopia")
                atomic_copy(original, dest)
                if sha(dest) != item["before"]:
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


def install(target, apply=False, manifest=None, source_files=None):
    target = Path(target).absolute()
    reject_links(target, Path(target.anchor))
    if target.resolve() == ROOT.resolve():
        raise ValueError("Rozpakuj aktualizację obok projektu, nie do niego")
    if manifest is None:
        manifest = json.loads((ROOT / "UPGRADE_MANIFEST.json").read_text(encoding="utf-8"))
    source_files = source_files or {}
    if not isinstance(source_files, dict) or set(source_files) - set(manifest.get("files", {})):
        raise ValueError("Nieprawidłowe mapowanie źródeł pakietu")
    validate_requirements(target, manifest)
    base = manifest.get("r1_base", {})
    base_variants = manifest.get("r1_base_line_ending_variants", {})
    previous = manifest.get("reviewed_previous_hashes", {})
    if not isinstance(manifest.get("files"), dict):
        raise ValueError("Nieprawidłowy manifest: files musi być mapą ścieżek i SHA256")
    folded = [name.casefold() for name in manifest['files']]
    if len(set(folded)) != len(folded):
        raise ValueError("Kolizja wielkości liter ścieżek pakietu")
    planned = []
    conflicts = []
    for relative, expected in manifest["files"].items():
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ValueError(f"Nieprawidłowy SHA256: {relative}")
        source = safe_path(ROOT, source_files.get(relative, relative))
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
        journal = {"schema": "lion.studio.restore/v2", "target": str(target), "created_at": stamp, "files": planned, "completed": False}
        for item in planned:
            if item["before"] is not None:
                original = safe_path(target, item["path"])
                if sha(original) != item["before"]:
                    raise ValueError(f"Plik zmienił się przed wykonaniem kopii: {item['path']}")
                saved = safe_path(backup / "files", item["path"])
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(original, saved)
                if sha(saved) != item["before"]:
                    raise ValueError(f"Niezgodna kopia: {item['path']}")
        log = backup / "restore.json"
        write_journal(log, journal)
        applied = []
        try:
            for item in planned:
                dest = safe_path(target, item["path"])
                current = sha(dest) if dest.is_file() else None
                if current != item["before"]:
                    raise ValueError(f"Plik zmienił się podczas instalacji: {item['path']}")
                written = atomic_copy(safe_path(ROOT, source_files.get(item["path"], item["path"])), dest)
                applied.append({**item, "written": written})
                if written != item["after"] or sha(dest) != item["after"]:
                    raise ValueError(f"Błąd weryfikacji zapisu: {item['path']}")
                journal['written_paths'] = [entry['path'] for entry in applied]
                write_journal(log, journal)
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


def rollback(backup, apply=False):
    backup = Path(backup).absolute()
    reject_links(backup, backup.parent.parent)
    reject_links(backup / 'restore.json', backup)
    journal = json.loads((backup / "restore.json").read_text(encoding="utf-8"))
    target = Path(journal["target"]).absolute()
    reject_links(target, Path(target.anchor))
    if backup.parent.parent.resolve() != target.resolve() or backup.parent.name != ".lion-upgrade-backups":
        raise ValueError("Kopia nie należy do wskazanego projektu")
    if apply:
        with mutation_lock(target):
            return _rollback_checked(backup, target, apply=True)
    return _rollback_checked(backup, target, apply=False)


def _rollback_checked(backup, target, apply=False):
    reject_links(backup / 'restore.json', backup)
    journal = json.loads((backup / "restore.json").read_text(encoding="utf-8"))
    items = journal["files"]
    if journal.get('schema') != 'lion.studio.restore/v2' or not isinstance(items, list):
        raise ValueError('Nieprawidłowy dziennik przywracania')
    seen = set()
    for item in items:
        safe_path(target, item['path'])
        if item['path'].casefold() in seen or not re.fullmatch(r'[0-9a-f]{64}', item['after']):
            raise ValueError('Nieprawidłowy wpis dziennika przywracania')
        if item['before'] is not None and not re.fullmatch(r'[0-9a-f]{64}', item['before']):
            raise ValueError('Nieprawidłowy SHA kopii')
        seen.add(item['path'].casefold())
    pending = []
    recoverable = not journal.get("completed", False) or journal.get("rollback_in_progress", False)
    for item in items:
        dest = safe_path(target, item["path"])
        current = sha(dest) if dest.is_file() else None
        if dest.exists() and not dest.is_file():
            raise ValueError(f"Ścieżka nie jest plikiem: {item['path']}")
        if item["before"] is not None and sha(safe_path(backup / "files", item["path"])) != item["before"]:
            raise ValueError(f"Niezgodna kopia: {item['path']}")
        if current == item["before"]:
            continue
        if current != item["after"]:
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
        recovery = backup / ("rollback-recovery-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        recovery.mkdir(exist_ok=False)
        recovery_items = []
        for item in pending:
            current = safe_path(target, item["path"])
            saved = safe_path(recovery / "files", item["path"])
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(current, saved)
            if sha(saved) != item["after"]:
                raise ValueError(f"Plik zmienił się przed rollback: {item['path']}")
        journal["rollback_in_progress"] = True
        write_journal(backup / "restore.json", journal)
        try:
            for item in pending:
                dest = safe_path(target, item["path"])
                if sha(dest) != item["after"]:
                    raise ValueError(f"Plik zmienił się podczas rollback: {item['path']}")
                if item["before"] is not None:
                    written = atomic_copy(safe_path(backup / "files", item["path"]), dest)
                else:
                    dest.unlink()
                    written = None
                recovery_items.append({"path": item["path"], "before": item["after"], "written": written})
                if written != item["before"] or (item["before"] is not None and sha(dest) != item["before"]):
                    raise ValueError(f"Niezgodny zapis rollback: {item['path']}")
            journal.update(rolled_back=True, rollback_in_progress=False)
            write_journal(backup / "restore.json", journal)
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
    args = parser.parse_args()
    try:
        rollback(args.rollback, args.apply) if args.rollback else install(args.target, args.apply)
    except (ValueError, OSError) as exc:
        print(f"PRZERWANO: {exc}", file=sys.stderr)
        sys.exit(1)
