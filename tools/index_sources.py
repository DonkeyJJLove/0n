#!/usr/bin/env python3
"""Read-only local source inventory. It never imports or executes scanned files.

Writes only the explicitly requested JSON output. Local bytes do not prove any
Git commit, deployment, behavior, artifact identity, or semantic relationship.
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tempfile
from urllib.parse import urlsplit, unquote

SCHEMA = "lion.polyhedral.source-binding-candidates/v1"
EXTENSIONS = frozenset({".py", ".md", ".json", ".yaml", ".yml", ".toml"})
DEFAULT_MAX_BYTES = 16 * 1024 * 1024


def canonical_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def normalize_include(value):
    """Only lexical, root-relative includes; no '..', drive paths or backslashes."""
    if not isinstance(value, str) or not value or "\x00" in value or "\\" in value:
        raise ValueError("include must be a nonempty relative path using '/' separators")
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        raise ValueError("absolute includes are not permitted")
    parts = value.split("/")
    if ".." in parts:
        raise ValueError("parent traversal in include is not permitted")
    clean = "/".join(p for p in parts if p not in {"", "."})
    return clean or "."


def has_evidence_scope(path):
    parts = [part.casefold() for part in path.parts]
    return any(parts[i:i + 2] == ["lion", "evidence"] for i in range(len(parts) - 1))


def stat_metadata(value):
    return {"size_bytes": value.st_size, "mode": oct(stat.S_IMODE(value.st_mode)),
            "mtime_ns": value.st_mtime_ns}


class PythonInventory(ast.NodeVisitor):
    def __init__(self):
        self.parents = []
        self.definitions = []
        self.import_candidates = []

    def definition(self, node, kind):
        name = ".".join(self.parents + [node.name])
        self.definitions.append({"qualified_name": name, "kind": kind,
                                 "line": node.lineno, "end_line": getattr(node, "end_lineno", node.lineno),
                                 "identity_status": "SYMBOL_LOCATOR_NOT_LOGICAL_ID"})
        self.parents.append(node.name)
        self.generic_visit(node)
        self.parents.pop()

    def visit_ClassDef(self, node):
        self.definition(node, "class")

    def visit_FunctionDef(self, node):
        self.definition(node, "function")

    def visit_AsyncFunctionDef(self, node):
        self.definition(node, "async_function")

    def visit_Import(self, node):
        for alias in node.names:
            self.import_candidates.append({"kind": "import", "module": alias.name, "name": None,
                "alias": alias.asname, "relative_level": 0, "line": node.lineno,
                "resolution": "UNRESOLVED", "reason": "AST_DECLARATION_ONLY"})

    def visit_ImportFrom(self, node):
        for alias in node.names:
            self.import_candidates.append({"kind": "from", "module": node.module, "name": alias.name,
                "alias": alias.asname, "relative_level": node.level, "line": node.lineno,
                "resolution": "UNRESOLVED", "reason": "AST_DECLARATION_ONLY"})


def markdown_candidates(text, relative_path):
    """A conservative heuristic, not a complete CommonMark parser; no target IO."""
    matches = []
    # Inline and reference definition targets, including <angle-wrapped> paths.
    patterns = [r"!?\[[^\]\n]*\]\(\s*(<[^>\n]+>|[^\s)]+)",
                r"(?m)^\s{0,3}\[[^\]\n]+\]:\s*(<[^>\n]+>|\S+)"]
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            raw = match.group(1).strip("<>")
            try:
                target = urlsplit(raw)
            except ValueError:
                matches.append({"target": raw, "line": text.count("\n", 0, match.start()) + 1,
                                "resolution": "UNRESOLVED", "reason": "MALFORMED_TARGET"})
                continue
            if target.scheme or target.netloc or not target.path:
                continue
            decoded = unquote(target.path)
            parts = list(PurePosixPath(relative_path).parent.parts)
            if parts == ["."]:
                parts = []
            escaped = decoded.startswith("/") or "\\" in decoded or "\x00" in decoded
            for part in decoded.split("/"):
                if part in {"", "."}:
                    continue
                if part == "..":
                    if parts:
                        parts.pop()
                    else:
                        escaped = True
                else:
                    parts.append(part)
            matches.append({"target": raw, "line": text.count("\n", 0, match.start()) + 1,
                            "candidate_relative_path": None if escaped else "/".join(parts),
                            "fragment": target.fragment or None, "resolution": "UNRESOLVED",
                            "reason": "OUTSIDE_ROOT" if escaped else "HEURISTIC_LINK_NO_TARGET_READ"})
    return sorted(matches, key=lambda item: (item["line"], item["target"]))


def build_index(root, includes, *, source_ref=None, max_bytes=DEFAULT_MAX_BYTES, exclude_output=None):
    root = Path(root).absolute()
    if root.is_symlink():
        raise ValueError("root itself must not be a symlink")
    if not root.is_dir():
        raise ValueError("root must be an existing directory")
    # Root is the explicitly selected boundary; canonicalize its ancestors once.
    root = root.resolve(strict=True)
    if type(max_bytes) is not int or max_bytes < 1:
        raise ValueError("max_bytes must be positive")
    scopes = sorted(set(normalize_include(value) for value in includes))
    if not scopes:
        raise ValueError("at least one --include is required")
    excluded = Path(exclude_output).absolute().resolve(strict=False) if exclude_output else None
    entries, gaps, seen = [], [], set()
    ignored_extensions = 0

    def gap(path, code, **extra):
        item = {"relative_path": path, "code": code}
        item.update(extra)
        if item not in gaps:
            gaps.append(item)

    def relative(path):
        return path.relative_to(root).as_posix()

    def scan(path):
        nonlocal ignored_extensions
        rel = relative(path) or "."
        if rel in seen:
            return
        seen.add(rel)
        try:
            before = path.lstat()
        except OSError as exc:
            gap(rel, "MISSING" if isinstance(exc, FileNotFoundError) else "UNREADABLE", errno=exc.errno)
            return
        if stat.S_ISLNK(before.st_mode):
            gap(rel, "SYMLINK_SKIPPED")
            return
        if excluded is not None and path == excluded:
            gap(rel, "OUTPUT_EXCLUDED")
            return
        if stat.S_ISDIR(before.st_mode):
            try:
                children = sorted(path.iterdir(), key=lambda p: p.name.encode("utf-8", errors="surrogateescape"))
            except OSError as exc:
                gap(rel, "UNREADABLE_DIRECTORY", errno=exc.errno)
                return
            for child in children:
                scan(child)
            return
        if not stat.S_ISREG(before.st_mode):
            gap(rel, "NONREGULAR_FILE_SKIPPED")
            return
        evidence = has_evidence_scope(path)
        if not evidence and path.suffix.lower() not in EXTENSIONS:
            ignored_extensions += 1
            return
        if before.st_size > max_bytes:
            gap(rel, "OVERSIZED", size_bytes=before.st_size, limit_bytes=max_bytes)
            return
        try:
            flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(path, flags)
            with os.fdopen(fd, "rb") as handle:
                opened = os.fstat(handle.fileno())
                if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                    gap(rel, "CHANGED_DURING_READ")
                    return
                data = handle.read(max_bytes + 1)
                after = os.fstat(handle.fileno())
            final = path.lstat()
        except OSError as exc:
            gap(rel, "UNREADABLE", errno=exc.errno)
            return
        if len(data) > max_bytes:
            gap(rel, "OVERSIZED_DURING_READ", limit_bytes=max_bytes)
            return
        identity_before = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
        if any((item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns) != identity_before for item in (opened, after, final)) or stat.S_ISLNK(final.st_mode):
            gap(rel, "CHANGED_DURING_READ")
            return
        entry = {"relative_path": rel, "sha256": hashlib.sha256(data).hexdigest(),
                 "size_bytes": len(data), "stat": stat_metadata(after),
                 "scope": "EVIDENCE_BYTES" if evidence else "SOURCE_BYTES",
                 "binding_status": "SOURCE_BINDING_CANDIDATE_NOT_LOGICAL_ID",
                 "source_ref": source_ref or "UNVERIFIED",
                 "source_ref_verification": "USER_SUPPLIED_UNVERIFIED" if source_ref else "UNVERIFIED",
                 "definitions": [], "import_candidates": [], "markdown_file_link_candidates": []}
        if path.suffix.lower() == ".py":
            try:
                # ast.parse(bytes) honors Python source encoding cookies without execution.
                syntax = ast.parse(data, filename=rel)
                inventory = PythonInventory()
                inventory.visit(syntax)
                entry["definitions"] = inventory.definitions
                entry["import_candidates"] = inventory.import_candidates
                entry["analysis_status"] = "AST_PARSED_NOT_EXECUTED"
            except (SyntaxError, UnicodeError, ValueError) as exc:
                entry["analysis_status"] = "AST_PARSE_FAILED"
                gap(rel, "AST_PARSE_FAILED", error_type=type(exc).__name__, line=getattr(exc, "lineno", None))
        elif path.suffix.lower() == ".md":
            try:
                text = data.decode("utf-8-sig")
                entry["markdown_file_link_candidates"] = markdown_candidates(text, rel)
                entry["analysis_status"] = "MARKDOWN_HEURISTIC_NOT_SEMANTIC_ANALYSIS"
            except UnicodeError:
                entry["analysis_status"] = "TEXT_DECODE_FAILED"
                gap(rel, "UTF8_DECODE_FAILED")
        else:
            entry["analysis_status"] = "BYTES_ONLY"
        entries.append(entry)

    for scope in scopes:
        selected = root if scope == "." else root.joinpath(*scope.split("/"))
        # Detect symlinked ancestors before walking any selected descendant.
        blocked = False
        current = root
        for part in selected.relative_to(root).parts:
            current = current / part
            if current.is_symlink():
                gap(relative(current), "SYMLINK_SKIPPED", requested_scope=scope)
                blocked = True
                break
        if not blocked:
            scan(selected)
    entries.sort(key=lambda item: item["relative_path"].encode("utf-8"))
    gaps.sort(key=lambda item: canonical_bytes(item))
    # Content inventory identity deliberately excludes absolute locations, stat
    # timestamps, user claims, wall clock time and extracted semantic candidates.
    inventory = {"schema": SCHEMA, "includes": scopes, "max_bytes": max_bytes,
                 "entries": [{key: item[key] for key in ("relative_path", "sha256", "size_bytes", "scope")} for item in entries],
                 "gaps": gaps}
    return {"schema": SCHEMA, "status": "PARTIAL_LOCAL_READBACK_NOT_COMMIT_VERIFIED",
            "observed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "root_observed": str(root), "includes": scopes,
            "source_ref": source_ref or "UNVERIFIED",
            "source_ref_verification": "USER_SUPPLIED_UNVERIFIED" if source_ref else "UNVERIFIED",
            "inventory_digest": hashlib.sha256(b"LION/SOURCE-INVENTORY/1\0" + canonical_bytes(inventory)).hexdigest(),
            "inventory_digest_basis": inventory,
            "coverage": {"indexed_files": len(entries), "gap_count": len(gaps),
                         "ignored_unsupported_extensions": ignored_extensions,
                         "selected_scope_without_read_gaps": not gaps,
                         "repository_coverage": "NOT_ESTABLISHED"},
            "limits": {"max_bytes_per_file": max_bytes, "extensions": sorted(EXTENSIONS),
                       "all_extensions_in": "Explicitly included LION/evidence subtree",
                       "symlinks": "SKIPPED", "dynamic_calls": "NOT_ANALYZED",
                       "imports": "UNRESOLVED_AST_CANDIDATES", "markdown": "HEURISTIC_CANDIDATES",
                       "concurrent_changes": "BEST_EFFORT_DETECTION_NOT_ATOMIC_SNAPSHOT"},
            "entries": entries, "gaps": gaps,
            "authority_effect": "NONE", "runtime_claim": "NONE"}


def write_output(output, result):
    output = Path(output).absolute()
    if output.is_symlink():
        raise ValueError("output must not be a symlink")
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".source-index-", suffix=".json", dir=output.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
        os.replace(temporary, output)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="Existing root directory; source files are read only")
    parser.add_argument("--include", action="append", required=True, help="Repeatable root-relative file/directory; no '..' or symlinks")
    parser.add_argument("--output", required=True, help="JSON destination; place outside --root when possible")
    parser.add_argument("--source-ref", help="Unverified operator-supplied label, never proof of Git commit")
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES, help="Maximum bytes read per file (default 16 MiB)")
    args = parser.parse_args(argv)
    try:
        root = Path(args.root).absolute().resolve(strict=True)
        output = Path(args.output).absolute()
        # Never overwrite a preexisting input file under the source boundary.
        if output.exists() and output.resolve(strict=True).is_relative_to(root):
            raise ValueError("existing output inside root is protected; choose output outside root")
        result = build_index(args.root, args.include, source_ref=args.source_ref,
                             max_bytes=args.max_bytes, exclude_output=output)
        write_output(output, result)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({"output": str(output), "inventory_digest": result["inventory_digest"],
                      "indexed_files": len(result["entries"]), "gaps": len(result["gaps"]),
                      "status": result["status"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
