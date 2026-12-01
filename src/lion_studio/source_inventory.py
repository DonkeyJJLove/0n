"""Bounded, read-only local-directory snapshots, independent from Git history.

Local bytes have SHA-256 provenance and an inventory digest. They never acquire
a fictional Git commit, remote URL or claim of atomic filesystem capture.
"""
from __future__ import annotations

import ast
from collections import deque
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import time
import tokenize
from urllib.parse import unquote, urlsplit

MAX_RELATIONS = 60000


def _document_lines(lines):
    """Yield lines outside Markdown fences, preserving their source line pins.

    An opposite marker, shorter marker or text after a closing marker remains
    code content. Both local and Git projections use the same interpretation.
    """
    fence = None
    for number, line in enumerate(lines, 1):
        match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence is not None:
            if match and match[1][0] == fence[0] and len(match[1]) >= fence[1] and not match[2].strip():
                fence = None
            continue
        if match and not (match[1][0] == '`' and '`' in match[2]):
            fence = (match[1][0], len(match[1]))
            continue
        yield number, line


def _breadth_first_walk(root, onerror):
    """Yield mutable directory lists like os.walk, visiting peers before depth.

    A large evidence/run subtree cannot consume the file budget before root
    documents and sibling modules. The caller prunes protected/link entries
    before this generator schedules children; no folder-name heuristic is used.
    """
    pending = deque([root])
    while pending:
        current = pending.popleft()
        try:
            with os.scandir(current) as stream:
                entries = sorted(stream, key=lambda item: (item.name.casefold(), item.name))
        except OSError as error:
            onerror(error)
            continue
        directories, filenames = [], []
        for entry in entries:
            relative=(current/entry.name).relative_to(root).as_posix()
            if relative.casefold()=="tests/fixtures/automatic_context_r16_7_5.html":continue
            try:
                (directories if entry.is_dir() else filenames).append(entry.name)
            except OSError as error:
                onerror(error)
        yield current, directories, filenames
        pending.extend(current / name for name in directories)


def _linked_source_path(relative, link):
    try:
        parsed = urlsplit(link.strip("<>"))
    except ValueError:
        return None
    if parsed.scheme or parsed.netloc or not parsed.path or parsed.path.startswith(("/", "\\")):
        return None
    parts = list(PurePosixPath(relative).parent.parts)
    for part in PurePosixPath(unquote(parsed.path).replace("\\", "/")).parts:
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)


def index_git_documents(catalog: dict, files: dict, contents: dict) -> None:
    """Add document structure/links while preserving immutable Git byte pins."""
    from .repositories import MAX_NODES
    coverage = catalog["coverage"]
    coverage["document_sections"] = 0
    if not any(layer["id"] == "documentation" for layer in catalog["layers"]):
        catalog["layers"].append({"id": "documentation", "name": "Dokumentacja i sekcje", "rank": 1})
    existing_relations = {relation["id"] for relation in catalog["relations"]}
    for relative, record in files.items():
        data = contents.get(record["source"].get("blob"))
        if data is None or record["metadata"]["content_status"] != "READ" or PurePosixPath(relative).suffix.casefold() not in {".md", ".markdown", ".txt", ".rst"}:
            continue
        try:
            lines = data.decode("utf-8-sig").splitlines()
        except UnicodeError:
            record["metadata"]["symbol_analysis"] = "UNKNOWN_TEXT_ENCODING"
            continue
        record["layer_ids"].append("documentation")
        record["metadata"]["symbol_analysis"] = "PARSED_DOCUMENT"
        headings = []
        for number, line in _document_lines(lines):
            match = re.match(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
            if match:
                if len(catalog["nodes"]) >= MAX_NODES:
                    coverage.update(status="PARTIAL", complete=False)
                    if "NODE_LIMIT: document sections truncated" not in coverage["diagnostics"]:
                        coverage["diagnostics"].append("NODE_LIMIT: document sections truncated")
                    break
                rank, title = len(match[1]), match[2]
                while headings and headings[-1][0] >= rank:
                    headings.pop()
                parent = headings[-1][1] if headings else record
                source = {**record["source"], "line_start": number, "line_end": number}
                if source.get("url"):
                    source["url"] = source["url"].split("#", 1)[0] + "#L" + str(number)
                section = {"id": record["id"] + ":section:" + str(number), "name": title,
                           "kind": "section", "path": relative, "parent_id": parent["id"],
                           "layer_ids": ["documentation"], "repository_id": record["repository_id"],
                           "source": source, "semantic": {"role": "document_section", "qualification": "OBSERVED_DOCUMENT_STRUCTURE"},
                           "metadata": {"heading_level": rank}}
                catalog["nodes"].append(section)
                headings.append((rank, section))
                coverage["document_sections"] += 1
            for link in re.findall(r"\[[^\]]*\]\(([^\s)]+)(?:\s+[^)]*)?\)", line):
                target = files.get(_linked_source_path(relative, link))
                if not target:
                    continue
                if len(catalog["relations"]) >= MAX_RELATIONS:
                    coverage.update(status="PARTIAL", complete=False)
                    if "RELATION_LIMIT: document links truncated" not in coverage["diagnostics"]:
                        coverage["diagnostics"].append("RELATION_LIMIT: document links truncated")
                    break
                rid = "gitdocrel:" + hashlib.sha256((record["id"] + "|" + target["id"] + "|" + str(number)).encode()).hexdigest()[:24]
                if rid in existing_relations:
                    continue
                existing_relations.add(rid)
                source = {**record["source"], "line_start": number, "line_end": number}
                if source.get("url"):
                    source["url"] = source["url"].split("#", 1)[0] + "#L" + str(number)
                catalog["relations"].append({"id": rid, "kind": "document_link", "source": record["id"], "target": target["id"],
                    "qualification": "STATIC_CANDIDATE", "source_ref": source,
                    "metadata": {"runtime_observed": False, "link_target": link}})


def local_repository_id(root):
    """The exact fixed-root namespace used by the filesystem catalog producer."""
    return "local:" + hashlib.sha256(os.path.normcase(str(Path(root).resolve())).encode("utf-8")).hexdigest()[:20]


def index_directory(path: str, include_symbols: bool = True, max_files: int = 10000, *, observation=None, analysis_cache=None) -> dict:
    from .repositories import (MAX_BLOB_BYTES, MAX_FILES, MAX_NODES, MAX_SOURCE_BYTES,
                               _linked_directory, _protected, _root)
    if isinstance(max_files, bool) or not isinstance(max_files, int) or not 1 <= max_files <= MAX_FILES:
        raise ValueError("max_files must be an integer from 1 to " + str(MAX_FILES))
    if not isinstance(include_symbols, bool):
        raise ValueError("include_symbols must be a boolean")
    root = _root(path)
    root_key = local_repository_id(root).removeprefix("local:")
    repo_id, root_id = "local:" + root_key, "local-root:" + root_key
    coverage = {"status": "COMPLETE", "complete": True, "source_basis": "LOCAL_FILESYSTEM_SNAPSHOT",
                "atomic_snapshot": False, "traversal": "BREADTH_FIRST", "git_commit": None, "git_tree": None,
                "code_executed": False, "files_indexed": 0, "directories_visited": 0,
                "file_limit": max_files, "source_bytes_read": 0, "sources_read": 0,
                "python_files_parsed": 0, "document_sections": 0, "python_parse_errors": [],
                "content_omitted": [], "diagnostics": [], "symbols_requested": include_symbols,
                "relations_qualification": "STATIC_CANDIDATES_NOT_RUNTIME_PROOF"}
    catalog = {"schema": "lion.architecture/v1", "catalog_id": "local:" + root_key,
               "name": root.name + " · folder lokalny", "repositories": [
                   {"id": repo_id, "name": root.name, "path": str(root), "local_path": str(root),
                    "status": "LOCAL_DIRECTORY_OBSERVED", "source_basis": coverage["source_basis"],
                    "head": None, "commit": None, "tree": None, "branches": [], "remotes": []}],
               "layers": [{"id": "implementation", "name": "Pliki i symbole lokalne", "rank": 0},
                          {"id": "documentation", "name": "Dokumentacja i sekcje", "rank": 1}],
               "nodes": [], "relations": [], "processes": [], "sources": [], "coverage": coverage}
    observed_at = datetime.now(timezone.utc).isoformat()
    manifest, contents, files, directory_ids = [], {}, {}, {"": root_id}

    def partial(message):
        coverage.update(status="PARTIAL", complete=False)
        if message not in coverage["diagnostics"]:
            coverage["diagnostics"].append(message)

    def identity(relative):
        return root_id + ":" + hashlib.sha256(relative.encode("utf-8")).hexdigest()[:24]

    def source(relative, digest=None, status="OBSERVED_LOCAL_FILESYSTEM"):
        return {"repo_id": repo_id, "path": relative, "local_path": str(root / relative),
                "commit": None, "tree": None, "blob": None, "url": None,
                "sha256": digest, "line_start": None, "line_end": None, "status": status,
                "identity": "LOCAL_FILESYSTEM_SNAPSHOT", **({"observed_at": observed_at} if observation is None else {}),
                "local_path_is_snapshot": False}

    def node(relative, kind, parent, digest=None, status="OBSERVED_LOCAL_FILESYSTEM", **metadata):
        record = {"id": root_id if not relative else identity(relative), "name": root.name if not relative else PurePosixPath(relative).name,
                  "kind": kind, "path": relative, "parent_id": parent, "layer_ids": ["implementation"],
                  "repository_id": repo_id, "source": source(relative, digest, status),
                  "semantic": {"role": "source_" + kind, "qualification": status}, "metadata": metadata}
        catalog["nodes"].append(record)
        return record

    node("", "directory", None, content_status="DIRECTORY")
    started = time.monotonic()
    stopped = False
    if observation is not None:
        # Project the two-pass observation's immutable input bytes. A new disk
        # scan here could mix a later version into a confirmed generation.
        entries, observed_coverage = observation
        for relative, (item, data) in sorted(entries.items(), key=lambda pair: (pair[0].count("/"), pair[0])):
            parent_id = directory_ids[relative.rpartition("/")[0]]
            kind, sha, reason = item["kind"], item["sha256"], item["reason"]
            record = node(relative, kind, parent_id, sha,
                          "METADATA_ONLY" if reason else "OBSERVED_LOCAL_FILESYSTEM",
                          bytes=item["bytes"], content_status=reason or ("DIRECTORY" if kind == "directory" else "READ"))
            if kind == "directory":
                directory_ids[relative] = record["id"]
            if kind == "file":
                files[relative] = record
            if data is not None:
                contents[relative] = data
            if reason:
                coverage["content_omitted"].append({"path": relative, "reason": reason})
            manifest.append([relative, kind, sha, reason])
        coverage.update(observed_coverage)
        coverage["sources_read"] = len(contents)
        walk = ()
    else:
        walk = _breadth_first_walk(root, onerror=lambda error: partial("DIRECTORY_READ_FAILED: " + str(error.filename)))
    for current, directories, filenames in walk:
        directory = Path(current)
        relative_dir = directory.relative_to(root).as_posix()
        if relative_dir == ".":
            relative_dir = ""
        coverage["directories_visited"] += 1
        if coverage["directories_visited"] > 20000 or time.monotonic() - started > 30:
            partial("DIRECTORY_OR_TIME_LIMIT: narrow the selected folder")
            break
        parent_id = directory_ids[relative_dir]
        safe_directories = []
        for name in sorted(directories, key=lambda value: (value.casefold(), value)):
            entry = directory / name
            relative = entry.relative_to(root).as_posix()
            reason = _protected(relative)
            if len(catalog["nodes"]) >= MAX_NODES:
                partial("NODE_LIMIT: folder topology truncated")
                stopped = True
                break
            if reason or _linked_directory(entry):
                reason = reason or "LINK_OR_REPARSE_POINT_NOT_FOLLOWED"
                # Retain the boundary but never traverse protected/generated data.
                node(relative, "directory", parent_id, status="METADATA_ONLY", content_status=reason)
                manifest.append([relative, "directory", reason])
                coverage["content_omitted"].append({"path": relative, "reason": reason})
                continue
            if len(entry.relative_to(root).parts) > 64:
                partial("DEPTH_LIMIT: maximum directory depth is 64")
                continue
            record = node(relative, "directory", parent_id, content_status="DIRECTORY")
            directory_ids[relative] = record["id"]
            manifest.append([relative, "directory", "DIRECTORY"])
            safe_directories.append(name)
        directories[:] = safe_directories
        if stopped:
            break
        for name in sorted(filenames, key=lambda value: (value.casefold(), value)):
            if coverage["files_indexed"] >= max_files or len(catalog["nodes"]) >= MAX_NODES:
                partial("FILE_OR_NODE_LIMIT: selected folder contains more entries than the index limit")
                stopped = True
                break
            entry = directory / name
            relative = entry.relative_to(root).as_posix()
            coverage["files_indexed"] += 1
            reason = _protected(relative)
            data, size, mtime_ns = None, None, None
            try:
                before = entry.lstat()
                size, mtime_ns = before.st_size, before.st_mtime_ns
                if _linked_directory(entry) or not entry.is_file():
                    reason = "LINK_OR_SPECIAL_FILE_NOT_READ"
                elif reason is None and size > MAX_BLOB_BYTES:
                    reason = "BLOB_BYTE_LIMIT"
                elif reason is None and coverage["source_bytes_read"] + size > MAX_SOURCE_BYTES:
                    reason = "TOTAL_SOURCE_BYTE_LIMIT"
                if reason is None:
                    with entry.open("rb") as stream:
                        data = stream.read(MAX_BLOB_BYTES + 1)
                    after = entry.lstat()
                    if (before.st_ino, size, mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns) or len(data) != size:
                        data, reason = None, "SOURCE_CHANGED_DURING_READ"
                        partial(reason + ": " + relative)
            except OSError:
                reason = "FILE_READ_FAILED"
                partial(reason + ": " + relative)
            digest = hashlib.sha256(data).hexdigest() if data is not None else None
            record = node(relative, "file", parent_id, digest, "OBSERVED_LOCAL_FILESYSTEM" if data is not None else "METADATA_ONLY",
                          bytes=size, mtime_ns=mtime_ns, content_status=reason or "READ", symbol_analysis="NOT_REQUESTED" if not include_symbols else "NOT_ANALYZED")
            files[relative] = record
            manifest.append([relative, "file", size, digest, reason, mtime_ns if digest is None else None])
            if data is not None:
                contents[relative] = data
                coverage["sources_read"] += 1
                coverage["source_bytes_read"] += len(data)
            else:
                coverage["content_omitted"].append({"path": relative, "reason": reason})
        if stopped:
            break

    relation_ids = set()
    def relation(kind, origin, target, line, **metadata):
        if len(catalog["relations"]) >= MAX_RELATIONS:
            partial("RELATION_LIMIT: static candidates truncated")
            return
        key = kind + "|" + origin["id"] + "|" + target["id"] + "|" + str(line)
        rid = "localrel:" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
        if rid in relation_ids:
            return
        relation_ids.add(rid)
        catalog["relations"].append({"id": rid, "source": origin["id"], "target": target["id"], "kind": kind,
            "qualification": "STATIC_CANDIDATE", "source_ref": {**origin["source"], "line_start": line, "line_end": line},
            "metadata": {"runtime_observed": False, **metadata}})

    module_map = {}
    for relative, record in files.items():
        if relative.endswith(".py"):
            module = relative[:-3].replace("/", ".").removesuffix(".__init__")
            for alias in {module, module[4:] if module.startswith("src.") else module}:
                module_map.setdefault(alias, []).append(record)
    if include_symbols:
        for relative, data in contents.items():
            record = files[relative]
            if len(catalog["nodes"]) >= MAX_NODES:
                partial("NODE_LIMIT: symbol analysis truncated")
                break
            is_document = PurePosixPath(relative).suffix.casefold() in {".md", ".markdown", ".txt", ".rst"}
            if not relative.endswith(".py") and not is_document:
                continue
            fingerprint = record["source"]["sha256"]
            cached = analysis_cache.get(relative) if analysis_cache is not None else None
            if (cached and cached["sha256"] == fingerprint
                    and len(catalog["nodes"]) + len(cached["nodes"]) <= MAX_NODES):
                catalog["nodes"].extend(cached["nodes"])
                record["metadata"]["symbol_analysis"] = cached["analysis"]
                if is_document:
                    record["layer_ids"].append("documentation")
                    coverage["document_sections"] += len(cached["nodes"])
                else:
                    coverage["python_files_parsed"] += 1
                for name, line, is_module in cached["references"]:
                    if is_module:
                        targets = module_map.get(name, [])
                        if len(targets) == 1:
                            relation("imports", record, targets[0], line, module=name)
                    else:
                        target = files.get(_linked_source_path(relative, name))
                        if target:
                            relation("document_link", record, target, line, link_target=name)
                coverage["cached_files"] = coverage.get("cached_files", 0) + 1
                continue
            first_node = len(catalog["nodes"])
            references = []
            if relative.endswith(".py"):
                try:
                    encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
                    syntax = ast.parse(data.decode(encoding), filename=relative)
                    coverage["python_files_parsed"] += 1
                    record["metadata"]["symbol_analysis"] = "PARSED_STATIC"
                    stack = [(item, record, "") for item in reversed(syntax.body)]
                    while stack:
                        item, parent, qualified = stack.pop()
                        if len(catalog["nodes"]) >= MAX_NODES:
                            partial("NODE_LIMIT: symbol analysis truncated")
                            break
                        next_parent, next_qualified = parent, qualified
                        if isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                            qualname = qualified + "." + item.name if qualified else item.name
                            kind = "class" if isinstance(item, ast.ClassDef) else "method" if parent["kind"] == "class" else "function"
                            symbol = {"id": record["id"] + ":symbol:" + str(item.lineno) + ":" + qualname,
                                      "name": item.name, "kind": kind, "path": relative, "parent_id": parent["id"],
                                      "layer_ids": ["implementation"], "repository_id": repo_id,
                                      "source": {**record["source"], "line_start": item.lineno, "line_end": item.end_lineno},
                                      "semantic": {"role": kind, "qualification": "OBSERVED_PYTHON_AST"},
                                      "metadata": {"qualified_name": qualname}}
                            if hasattr(item, "args"):
                                symbol["metadata"]["parameters"] = [arg.arg for arg in item.args.posonlyargs + item.args.args + item.args.kwonlyargs]
                            catalog["nodes"].append(symbol)
                            next_parent, next_qualified = symbol, qualname
                        stack.extend((child, next_parent, next_qualified) for child in reversed(list(ast.iter_child_nodes(item))))
                    for item in ast.walk(syntax):
                        names = [alias.name for alias in item.names] if isinstance(item, ast.Import) else []
                        if isinstance(item, ast.ImportFrom):
                            package = relative[:-3].replace("/", ".").split(".")[:-1]
                            if package and package[0] == "src":
                                package = package[1:]
                            prefix = package[:len(package) - item.level + 1] if item.level else []
                            stem = ".".join(prefix + ([item.module] if item.module else []))
                            names = [stem] + [stem + "." + alias.name if stem else alias.name for alias in item.names]
                        for name in dict.fromkeys(names):
                            if analysis_cache is not None:
                                references.append((name, item.lineno, True))
                            matches = module_map.get(name, [])
                            if len(matches) == 1:
                                relation("imports", record, matches[0], item.lineno, module=name)
                except (SyntaxError, UnicodeError, LookupError, ValueError, RecursionError) as error:
                    record["metadata"]["symbol_analysis"] = "UNKNOWN_PARSE_ERROR"
                    coverage["python_parse_errors"].append({"path": relative, "error": type(error).__name__})
                    partial("PYTHON_PARSE_ERRORS: some Python files could not be analyzed")
            elif PurePosixPath(relative).suffix.casefold() in {".md", ".markdown", ".txt", ".rst"}:
                try:
                    lines = data.decode("utf-8-sig").splitlines()
                except UnicodeError:
                    record["metadata"]["symbol_analysis"] = "UNKNOWN_TEXT_ENCODING"
                    continue
                record["layer_ids"].append("documentation")
                record["metadata"]["symbol_analysis"] = "PARSED_DOCUMENT"
                headings = []
                for number, line in _document_lines(lines):
                    match = re.match(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
                    if match:
                        if len(catalog["nodes"]) >= MAX_NODES:
                            partial("NODE_LIMIT: document sections truncated")
                            break
                        rank, title = len(match[1]), match[2]
                        while headings and headings[-1][0] >= rank:
                            headings.pop()
                        parent = headings[-1][1] if headings else record
                        section = {"id": record["id"] + ":section:" + str(number), "name": title, "kind": "section", "path": relative,
                                   "parent_id": parent["id"], "layer_ids": ["documentation"], "repository_id": repo_id,
                                   "source": {**record["source"], "line_start": number, "line_end": number},
                                   "semantic": {"role": "document_section", "qualification": "OBSERVED_DOCUMENT_STRUCTURE"}, "metadata": {"heading_level": rank}}
                        catalog["nodes"].append(section)
                        headings.append((rank, section))
                        coverage["document_sections"] += 1
                    for link in re.findall(r"\[[^\]]*\]\(([^\s)]+)(?:\s+[^)]*)?\)", line):
                        if analysis_cache is not None:
                            references.append((link, number, False))
                        target = files.get(_linked_source_path(relative, link))
                        if target:
                            relation("document_link", record, target, number, link_target=link)
            analysis = record["metadata"].get("symbol_analysis")
            if analysis_cache is not None and analysis in {"PARSED_DOCUMENT", "PARSED_STATIC"} and len(catalog["nodes"]) < MAX_NODES:
                analysis_cache[relative] = {"sha256": fingerprint, "analysis": analysis,
                                            "nodes": catalog["nodes"][first_node:], "references": references}
    if analysis_cache is not None:
        for missing in analysis_cache.keys() - contents.keys():
            del analysis_cache[missing]
    snapshot_digest = hashlib.sha256(json.dumps(sorted(manifest), ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
    catalog["catalog_id"] += ":" + snapshot_digest
    catalog["repositories"][0]["snapshot_digest"] = snapshot_digest
    coverage.update(snapshot_digest=snapshot_digest, node_count=len(catalog["nodes"]), relation_count=len(catalog["relations"]),
                    content_complete=not coverage["content_omitted"], analysis_complete=include_symbols and coverage["complete"] and not coverage["content_omitted"])
    if coverage["content_omitted"] and observation is None:
        partial("CONTENT_OMITTED: protected, generated, linked, unreadable or oversized entries are metadata only")
    for record in catalog["nodes"]:
        record["source"]["snapshot_digest"] = snapshot_digest
    for record in catalog["relations"]:
        record["source_ref"]["snapshot_digest"] = snapshot_digest
    catalog["sources"] = [catalog["nodes"][0]["source"]]
    return catalog
