"""Bounded observations of registered source roots. Source bytes are never executed."""
from __future__ import annotations

from collections import Counter, deque
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path, PurePosixPath
import stat
import time

from .repositories import MAX_BLOB_BYTES, _protected
from .store import canonical

MAX_SOURCE_BYTES = 96 * 1024 * 1024
MAX_ENTRIES = 24000
MAX_SECONDS = 12
MAX_DEPTH = 64
BOUNDARY = {"PROTECTED_SOURCE", "WORKSPACE_DATA_USE_ARTIFACT_REGISTRY", "GENERATED_OR_VENDOR",
            "LINK_OR_REPARSE_POINT", "SPECIAL_FILE", "FILE_SIZE_POLICY", "GIT_IGNORED"}
POLICY = "registered-root-source-v1"

def valid_path(value, *, root=False):
    if not isinstance(value, str) or len(value) > 4096 or "\x00" in value or "\\" in value or ":" in value:
        raise ValueError("LIVE_INVALID_RELATIVE_PATH")
    if not value and root:
        return value
    if not value or any(part in {"", ".", ".."} for part in value.split("/")):
        raise ValueError("LIVE_INVALID_RELATIVE_PATH")
    return value


def _native(path):
    """Use Win32 extended length for already-absolute registered paths."""
    value = os.fspath(path)
    if os.name != "nt" or value.startswith("\\\\?\\"):
        return value
    if value.startswith("\\\\"):
        return "\\\\?\\UNC\\" + value[2:]
    return "\\\\?\\" + value


def _link(s):
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, "st_file_attributes", 0) & 0x400)


@contextmanager
def _parent(root, relative):
    # POSIX resolves every ancestor from an already-open directory descriptor.
    # Windows refuses existing reparse-point ancestors and checks the handle's identity.
    parts = PurePosixPath(valid_path(relative)).parts
    if os.name == "posix" and os.open in os.supports_dir_fd:
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open(root, flags)
        try:
            for part in parts[:-1]:
                new = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = new
            yield parts[-1], fd
        finally:
            os.close(fd)
    else:
        path = root
        for part in parts[:-1]:
            path /= part
            if _link(os.lstat(_native(path))):
                raise OSError("LINK_OR_REPARSE_POINT")
        yield _native(path / parts[-1]), None


def _stamp(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_mode)


def _matches_handle(path_stamp, handle_stamp, windows):
    # NTFS/Python 3.13 reports creation/change time differently for a path and
    # a CRT handle. Compare this field only within a single API; continue
    # comparing native identity, size, mtime and mode across the boundary.
    if windows:
        return path_stamp[:4] + path_stamp[5:] == handle_stamp[:4] + handle_stamp[5:]
    return path_stamp == handle_stamp


def read_bytes(root, relative, expected=None):
    if _protected(relative):
        raise OSError("PROTECTED_SOURCE")
    with _parent(root, relative) as (name, parent):
        metadata = os.stat(name, dir_fd=parent, follow_symlinks=False)
        if _link(metadata) or not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_BLOB_BYTES:
            raise OSError("OUTSIDE_READABLE_SOURCE")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(name, flags, dir_fd=parent), "rb") as stream:
            stamp = _stamp(metadata)
            handle_stamp = _stamp(os.fstat(stream.fileno()))
            if not _matches_handle(stamp, handle_stamp, os.name == "nt") or (expected is not None and stamp != expected):
                raise OSError("SOURCE_CHANGED_DURING_READ")
            data = stream.read(MAX_BLOB_BYTES + 1)
            if len(data) != metadata.st_size or _stamp(os.fstat(stream.fileno())) != handle_stamp:
                raise OSError("SOURCE_CHANGED_DURING_READ")
        if _stamp(os.stat(name, dir_fd=parent, follow_symlinks=False)) != stamp:
            raise OSError("SOURCE_CHANGED_DURING_READ")
        return data


def scan(root, *, max_files, prior=None, paths=None, workspace=None, members=None):
    """For signalled paths rescan just affected entries/subtrees, retaining immutable bytes."""
    incremental = prior is not None and paths is not None
    entries = dict(prior) if incremental else {}
    starts = set(paths) if incremental else {""}
    for path in tuple(starts):
        for ancestor in _prefixes(path):
            if ancestor not in entries:
                starts.add(ancestor)
                break
    pending = deque()
    for path in sorted(starts):
        if path:
            valid_path(path)
        if any(other != path and (not other or path.startswith(other + "/")) for other in starts):
            continue
        if path and (any(_protected("/".join(path.split("/")[:n])) for n in range(1, len(path.split("/"))))
                     or any(path.startswith(k + "/") and entries[k][0]["reason"] for k in _prefixes(path) if k in entries)):
            continue
        if incremental:
            for old in [old for old in entries if old == path or old.startswith(path + "/") or not path]:
                del entries[old]
        pending.append(path)
    errors = []
    read = 0
    visited = 0
    start = time.monotonic()
    files = sum(item[0]["kind"] == "file" for item in entries.values())
    budget = sum(len(item[1]) for item in entries.values() if item[1] is not None)
    while pending:
        path = pending.popleft()
        if len(entries) >= MAX_ENTRIES or files >= max_files or time.monotonic() - start > MAX_SECONDS:
            errors.append("SCAN_BUDGET")
            break
        candidate = root / path
        if path and workspace is not None and (candidate == workspace or workspace in candidate.parents):
            reason = "WORKSPACE_DATA_USE_ARTIFACT_REGISTRY"
        else:
            reason = _protected(path) if path else None
        if path and members is not None and path not in members:
            reason = reason or "GIT_IGNORED"
        try:
            if path:
                with _parent(root, path) as (name, parent):
                    s = os.stat(name, dir_fd=parent, follow_symlinks=False)
            else:
                s = os.lstat(_native(root))
        except FileNotFoundError:
            if not incremental or path not in starts:
                errors.append("ENTRY_DISAPPEARED:" + path)
            continue
        except (OSError,ValueError):
            errors.append("STAT_FAILED:" + path)
            continue
        stamp = _stamp(s)
        kind = "link" if _link(s) else "directory" if stat.S_ISDIR(s.st_mode) else "file"
        data = None
        value = None
        if kind == "link":
            reason = "LINK_OR_REPARSE_POINT"
        elif kind == "directory" and not reason:
            if path.count("/") >= MAX_DEPTH:
                errors.append("DEPTH_LIMIT:" + path)
                continue
            try:
                # The selected directory cannot point outside the registered root.
                # On POSIX enumerate a no-follow handle, including all ancestors.
                if os.name == "posix" and os.scandir in os.supports_fd:
                    if path:
                        with _parent(root, path) as (name, parent):
                            handle = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                    else:
                        handle = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                    try:
                        with os.scandir(handle) as items:
                            names = _names(items, MAX_ENTRIES - len(entries))
                    finally:
                        os.close(handle)
                else:
                    with os.scandir(_native(candidate)) as items:
                        names = _names(items, MAX_ENTRIES - len(entries))
                for name in sorted(names):
                    pending.append(path + "/" + name if path else name)
                visited += 1
            except (OSError, ValueError):
                errors.append("DIRECTORY_READ_FAILED:" + path)
        elif kind == "file":
            files += 1
            if not stat.S_ISREG(s.st_mode):
                reason = "SPECIAL_FILE"
            if s.st_size > MAX_BLOB_BYTES:
                reason = reason or "FILE_SIZE_POLICY"
            if not reason and budget + s.st_size > MAX_SOURCE_BYTES:
                reason = "TOTAL_BYTE_LIMIT"
                errors.append(reason + ":" + path)
            if not reason:
                try:
                    data = read_bytes(root, path, stamp)
                    value = hashlib.sha256(data).hexdigest()
                    budget += len(data)
                    read += len(data)
                except OSError:
                    reason = "FILE_READ_FAILED"
                    errors.append(reason + ":" + path)
        if path:
            # Excluded directory churn (WAL, Git indices) must not advance source evidence.
            fsid = [s.st_dev, s.st_ino] if not reason and s.st_ino else None
            entries[path] = ({"kind": kind, "sha256": value, "bytes": s.st_size if kind == "file" and not reason else 0,
                              "reason": reason, "identity": fsid}, data)
    coverage = {"complete": not errors, "diagnostics": errors[:40], "files_indexed": files,
                "only_failed_file_reads": bool(errors) and all(e.startswith("FILE_READ_FAILED:") for e in errors),
                "directories_visited": visited, "source_bytes_read": read,
                "excluded": sum(v[0]["reason"] in BOUNDARY for v in entries.values()),
                "atomic_snapshot": False, "file_limit": max_files, "max_source_bytes": MAX_SOURCE_BYTES,
                "file_bytes_limit": MAX_BLOB_BYTES, "time_limit_seconds": MAX_SECONDS, "exclusions": POLICY}
    return entries, coverage


def _names(items, remaining):
    names = []
    for item in items:
        if len(names) >= remaining:
            raise ValueError("DIRECTORY_ENTRY_LIMIT")
        names.append(item.name)
    return names


def _prefixes(path):
    parts = path.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts))]


def manifest(entries):
    return {path: row[0] for path, row in entries.items()}


def content_key(rows):
    # File identities are rename evidence. Replacing a file with byte-identical
    # contents at the same path does not alter its projected source.
    value = [[p, r["kind"], r["sha256"], r["reason"]] for p, r in sorted(rows.items())]
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def differences(old, new, complete=True):
    gone = set(old) - set(new)
    added = set(new) - set(old)
    result = []
    def add(kind, path, previous=None, reason=None, verified=False):
        result.append({"kind": kind, "path": path, "old_path": previous, "new_path": path,
                       "reason": reason, "identity_verified": verified,
                       "before_sha256": old.get(previous or path, {}).get("sha256"),
                       "after_sha256": new.get(path, {}).get("sha256")})
    def key(row):
        return tuple(row.get("identity") or ())
    left = Counter(key(row) for row in old.values() if key(row))
    right = Counter(key(row) for row in new.values() if key(row))
    source_by_id = {key(old[p]): p for p in gone if key(old[p]) and left[key(old[p])] == 1}
    from_sha = Counter(r["sha256"] for r in old.values() if r.get("sha256"))
    to_sha = Counter(r["sha256"] for r in new.values() if r.get("sha256"))
    gone_by_sha = {old[p]["sha256"]:p for p in gone if old[p].get("sha256") and from_sha[old[p]["sha256"]] == 1}
    for path in sorted(added):
        row = new[path]
        identity, sha = key(row), row["sha256"]
        previous = source_by_id.get(identity) if right[identity] == 1 else None
        if previous in gone and old[previous]["kind"] == row["kind"] and complete:
            # Inode reuse alone does not establish a rename+edit. The aligned hash
            # or explicit external rename proof is required for a resolved overlay.
            same = bool(sha and sha == old[previous].get("sha256"))
            add("RENAMED" if same else "AMBIGUOUS", path, previous,
                "FILE_ID_AND_BYTES" if same else "FILE_ID_WITH_CHANGED_CONTENT", same)
            gone.remove(previous)
        elif complete and sha and gone_by_sha.get(sha) in gone and to_sha[sha] == 1:
            previous = gone_by_sha[sha]
            add("RENAMED", path, previous, "UNIQUE_CONTENT_CANDIDATE", False)
            gone.remove(previous)
        else:
            add("AMBIGUOUS" if sha and from_sha[sha] and to_sha[sha] > 1 else "ADDED", path)
    for path in sorted(gone):
        add("DELETED" if complete else "UNCERTAIN", path)
    for path in sorted(set(old) & set(new)):
        if any(old[path].get(k) != new[path].get(k) for k in ("kind","sha256","reason")):
            add("UNCERTAIN" if new[path].get("reason") else "MODIFIED", path)
    return result
