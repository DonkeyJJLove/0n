"""Bounded Git inventory and immutable source catalogs. No project code is executed.

The catalog describes one resolved commit. The current checkout is recorded as a
separate observation and is never substituted for that commit's source bytes.
"""
from __future__ import annotations

import ast
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import threading
import time
import tokenize
from urllib.parse import quote, urlsplit


MAX_FILES = 20000
MAX_BLOB_BYTES = 1024 * 1024
MAX_SOURCE_BYTES = 32 * 1024 * 1024
MAX_NODES = 60000
GENERATED = {".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".mypy_cache",
             ".lion-upgrade-backups", "broker-worktrees",
             ".pytest_cache", ".ruff_cache", "vendor", "dist", "build", ".next", ".tox"}
_HASH = re.compile(r"^[0-9a-f]{40,64}$")
_GITHUB = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")


class GitError(ValueError):
    """A Git observation failed, timed out, or exceeded its output budget."""


def _text(value: bytes) -> str:
    return value.decode("utf-8", "backslashreplace")


def _env() -> dict[str, str]:
    # Ignore inherited -c settings, alternate indexes/object stores and prompting.
    result = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    result.update({"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0",
                   "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                   "GIT_NO_LAZY_FETCH": "1", "GCM_INTERACTIVE": "Never", "LC_ALL": "C"})
    return result


def _git(path: Path | None, args: list[str], *, timeout: float = 15,
         max_output: int = 8 * 1024 * 1024, input_bytes: bytes | None = None,
         owner_env: dict[str, str] | None = None) -> bytes:
    executable = shutil.which("git")
    if not executable:
        raise GitError("GIT_UNAVAILABLE: Git is not installed or is outside PATH")
    command = [executable, "--no-optional-locks", "-c", "core.hooksPath=" + os.devnull,
               "-c", "core.fsmonitor=false", "-c", "credential.helper=",
               "-c", "protocol.file.allow=never", "-c", "protocol.ext.allow=never"]
    if path is not None:
        command += ["-C", str(path)]
    command += args
    environment = _env()
    if owner_env:
        allowed = {'GIT_INDEX_FILE', 'GIT_AUTHOR_NAME', 'GIT_AUTHOR_EMAIL', 'GIT_COMMITTER_NAME', 'GIT_COMMITTER_EMAIL'}
        if set(owner_env) - allowed or any(type(v) is not str or '\0' in v for v in owner_env.values()):
            raise GitError('GIT_OWNER_ENV_INVALID')
        environment.update(owner_env)
    process = subprocess.Popen(command, stdin=subprocess.PIPE if input_bytes is not None else subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment, shell=False,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    chunks: list[list[bytes]] = [[], []]
    total = [0]
    lock = threading.Lock()
    exceeded = threading.Event()

    def drain(stream, index):
        while True:
            block = stream.read(65536)
            if not block:
                break
            with lock:
                remaining = max_output - total[0]
                if remaining > 0:
                    chunks[index].append(block[:remaining])
                total[0] += len(block)
                if total[0] > max_output:
                    exceeded.set()
            if exceeded.is_set():
                try:
                    process.kill()
                except OSError:
                    pass
        stream.close()

    readers = [threading.Thread(target=drain, args=(process.stdout, 0), daemon=True),
               threading.Thread(target=drain, args=(process.stderr, 1), daemon=True)]
    for reader in readers:
        reader.start()
    # Writing batch object IDs is bounded; a thread keeps the timeout effective.
    writer = None
    if input_bytes is not None:
        def feed():
            try:
                process.stdin.write(input_bytes)
                process.stdin.close()
            except (OSError, BrokenPipeError):
                pass
        writer = threading.Thread(target=feed, daemon=True)
        writer.start()
    try:
        code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        process.kill()
        process.wait(timeout=5)
        raise GitError("GIT_TIMEOUT: command exceeded its time budget") from exc
    finally:
        for reader in readers:
            reader.join(timeout=5)
        if writer:
            writer.join(timeout=5)
    if exceeded.is_set():
        raise GitError("GIT_OUTPUT_LIMIT: command exceeded its byte budget")
    if any(reader.is_alive() for reader in readers):
        raise GitError("GIT_PIPE_TIMEOUT: output did not close")
    output, error = b"".join(chunks[0]), b"".join(chunks[1])
    if code:
        message = _text(error).strip()[:1000]
        if "dubious ownership" in message.lower() or "safe.directory" in message.lower():
            raise GitError("GIT_OWNERSHIP_UNKNOWN: repository ownership was rejected; no Git settings changed")
        raise GitError("GIT_FAILED: " + (message or "exit code " + str(code)))
    return output


def _root(path: str) -> Path:
    if not isinstance(path, str) or not path or "\x00" in path:
        raise ValueError("Repository path must be a nonempty local directory")
    candidate = Path(path).expanduser().resolve()
    if not candidate.is_dir():
        raise ValueError("Repository directory does not exist")
    return candidate


def _linked_directory(path: Path) -> bool:
    """Path.is_junction is absent on Python 3.11; reparse points also fence it."""
    try:
        attributes = getattr(path.lstat(), "st_file_attributes", 0)
        return path.is_symlink() or bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    except OSError:
        return True


def _public_remote(value: str) -> str:
    """Strip URL credentials/query strings; never expose a token from config."""
    if value.startswith("git@github.com:"):
        return "https://github.com/" + value[len("git@github.com:"):].removesuffix(".git")
    try:
        parsed = urlsplit(value)
        if parsed.scheme and parsed.hostname:
            host = parsed.hostname
            if parsed.port:
                host += ":" + str(parsed.port)
            return parsed.scheme + "://" + host + parsed.path
    except ValueError:
        return "[invalid remote URL]"
    # Local paths can reveal workstation structure but are already within the
    # user's explicit repository inventory. Unrecognized credentials are hidden.
    if "@" in value or "?" in value or "#" in value:
        return "[non-public remote]"
    return value[:1000]


def _github(remotes: list[dict]) -> str | None:
    ordered = sorted(remotes, key=lambda item: item["name"] != "origin")
    for remote in ordered:
        match = _GITHUB.fullmatch(remote["url"])
        if match:
            return "https://github.com/" + match[1] + "/" + match[2].removesuffix(".git")
    return None


def inspect_repository(path: str) -> dict:
    """Inspect refs and dirty paths without changing refs, config or the index."""
    root = _root(path)
    result = {"path": str(root), "name": root.name, "status": "UNKNOWN", "branch": None,
              "head": None, "tree": None, "remotes": [], "branches": [],
              "worktree": {"status": "UNKNOWN", "dirty": None, "changes": []}, "diagnostics": [],
              "local_directory": {"status": "OBSERVED", "path": str(root)},
              "available_source_modes": ["git", "filesystem"] if (root / ".git").exists() else ["filesystem"],
              "default_source_mode": "git" if (root / ".git").exists() else "filesystem"}
    try:
        top = _text(_git(root, ["rev-parse", "--show-toplevel"])).strip()
        top_path = Path(top).resolve()
        if top_path != root:
            raise GitError("NOT_REPOSITORY_ROOT: select the Git worktree root")
        result["head"] = _text(_git(root, ["rev-parse", "--verify", "HEAD^{commit}"])).strip()
        result["tree"] = _text(_git(root, ["rev-parse", "--verify", "HEAD^{tree}"])).strip()
        refs = _git(root, ["for-each-ref", "--format=%(refname:short)%00%(objectname)%00%(HEAD)", "refs/heads", "refs/remotes"])
        for row in refs.splitlines():
            fields = row.split(b"\x00")
            if len(fields) == 3:
                name, commit, current = map(_text, fields)
                result["branches"].append({"name": name, "commit": commit, "current": current == "*"})
                if current == "*":
                    result["branch"] = name
        remote_rows = _git(root, ["remote", "-v"]).splitlines()
        seen = set()
        for row in remote_rows:
            parts = _text(row).split(None, 2)
            if len(parts) >= 2 and (parts[0], parts[1]) not in seen:
                seen.add((parts[0], parts[1]))
                result["remotes"].append({"name": parts[0], "url": _public_remote(parts[1])})
        result["github_url"] = _github(result["remotes"])
        changes = _git(root, ["status", "--porcelain=v1", "-z", "--untracked-files=normal"], max_output=2 * 1024 * 1024)
        records = changes.split(b"\x00")
        position = 0
        while position < len(records):
            record = records[position]
            position += 1
            if not record:
                continue
            code, filename = _text(record[:2]), _text(record[3:])
            change = {"code": code, "path": filename}
            if "R" in code or "C" in code:
                if position < len(records):
                    change["original_path"] = _text(records[position])
                    position += 1
            result["worktree"]["changes"].append(change)
        result["worktree"].update({"status": "OBSERVED", "dirty": bool(changes),
                                    "identity": "LOCAL_WORKTREE", "snapshot_substitution": False})
        result["status"] = "OBSERVED"
    except (GitError, OSError) as exc:
        result["diagnostics"].append(str(exc))
    return result


def discover_repositories(root: str) -> dict:
    """Find nested worktrees with a bounded walk; symlinks/junctions are skipped."""
    base = _root(root)
    repositories, diagnostics = [], []
    visited = 0
    started = time.monotonic()
    complete = True
    for current, directories, _ in os.walk(base, followlinks=False):
        visited += 1
        directory = Path(current)
        if visited > 20000 or time.monotonic() - started > 30 or len(repositories) >= 100:
            complete = False
            diagnostics.append("DISCOVERY_LIMIT: directory, time or repository limit reached")
            break
        depth = len(directory.relative_to(base).parts)
        if (directory / ".git").exists():
            repositories.append(inspect_repository(str(directory)))
        safe = []
        for name in directories:
            entry = directory / name
            if name.casefold() in GENERATED or _linked_directory(entry):
                continue
            if depth < 5:
                safe.append(name)
            else:
                complete = False
        directories[:] = sorted(safe, key=str.casefold)
    # Plain document/project folders are first-class sources as well. Keep this
    # separate from repositories so a folder is never mislabeled as Git.
    local_directories = []
    try:
        for entry in sorted(base.iterdir(), key=lambda value: (value.name.casefold(), value.name)):
            if (len(local_directories) >= 500 or not entry.is_dir() or _linked_directory(entry)
                    or _protected(entry.name) or (entry / ".git").exists()):
                continue
            local_directories.append({"path": str(entry), "name": entry.name,
                                      "status": "LOCAL_DIRECTORY", "default_source_mode": "filesystem"})
    except OSError as exc:
        complete = False
        diagnostics.append("LOCAL_DIRECTORY_DISCOVERY_FAILED: " + str(exc))
    return {"root": str(base), "repositories": repositories, "directories": local_directories,
            "status": "COMPLETE" if complete else "PARTIAL",
            "coverage": {"directories_visited": visited, "recursive": True, "max_depth": 5,
                         "complete": complete, "worktree_only": True}, "diagnostics": diagnostics}


def _protected(path: str) -> str | None:
    parts = PurePosixPath(path).parts
    # The active database is explored through its registry, not recursively
    # reread as source while its own WAL and candidate workspaces are changing.
    if parts and parts[0].casefold() == "workspace":
        return "WORKSPACE_DATA_USE_ARTIFACT_REGISTRY"
    for part in parts:
        low = part.casefold()
        if low in GENERATED:
            return "GENERATED_OR_VENDOR"
        if low.startswith(".env") or low in {".ssh", ".aws", ".azure", ".credentials", "credentials", "secrets", "tokens", "keys"}:
            return "PROTECTED_SOURCE"
    name = parts[-1].casefold() if parts else ""
    if (name.endswith((".pem", ".key", ".p12", ".pfx", ".keystore"))
            or name in {"id_rsa", "id_ed25519", "credentials.json", "credentials.yaml", "token.json", "tokens.json"}
            or re.search(r"(?:^|[._-])(?:secret|secrets|credential|credentials|token|tokens)(?:[._-]|$)", name)):
        return "PROTECTED_SOURCE"
    return None


def _source(repo_id, path, commit, tree, blob, local, github, *, start=None, end=None, digest=None):
    url = None
    if github:
        url = github + ("/blob/" if blob else "/tree/") + commit
        if path:
            url += "/" + quote(path, safe="/")
        if start is not None:
            url += "#L" + str(start)
            if end is not None and end != start:
                url += "-L" + str(end)
    return {"repo_id": repo_id, "path": path, "commit": commit, "tree": tree, "blob": blob,
            "sha256": digest, "line_start": start, "line_end": end, "url": url,
            "local_path": str(local / path) if path else str(local), "status": "OBSERVED",
            "identity": "IMMUTABLE_GIT_TREE", "local_path_is_snapshot": False}


def _empty_catalog(name: str, repo: dict) -> dict:
    unknown_id = "repo:unknown:" + hashlib.sha256(repo["path"].encode()).hexdigest()[:16]
    return {"schema": "lion.architecture/v1", "catalog_id": "git:unknown:" + unknown_id.rsplit(":", 1)[1],
            "name": name, "repositories": [{**repo, "id": unknown_id}], "layers": [{"id": "implementation", "name": "Implementacja Git", "rank": 0}],
            "nodes": [], "relations": [], "processes": [], "sources": [],
            "coverage": {"status": "UNKNOWN", "complete": False, "source_basis": "IMMUTABLE_GIT_TREE",
                         "worktree_separate": True, "diagnostics": list(repo.get("diagnostics", []))}}


def index_repository(path: str, ref: str = "HEAD", include_symbols: bool = True, max_files: int = 10000,
                     source_mode: str = "auto") -> dict:
    """Index a commit recursively, including Python symbols and static candidates."""
    if isinstance(max_files, bool) or not isinstance(max_files, int) or not 1 <= max_files <= MAX_FILES:
        raise ValueError("max_files must be an integer from 1 to " + str(MAX_FILES))
    if not isinstance(include_symbols, bool):
        raise ValueError("include_symbols must be a boolean")
    if not isinstance(ref, str) or not ref or len(ref) > 200 or ref.startswith("-") or any(ord(x) < 32 for x in ref):
        raise ValueError("Invalid Git reference")
    if source_mode not in {"auto", "git", "filesystem"}:
        raise ValueError("source_mode must be auto, git or filesystem")
    root = _root(path)
    # A document workspace is a valid architecture source without a .git root.
    # Ownership/ref failures of an actual Git root never silently change basis.
    if source_mode == "filesystem" or (source_mode == "auto" and not (root / ".git").exists()):
        from .source_inventory import index_directory
        return index_directory(str(root), include_symbols=include_symbols, max_files=max_files)
    observation = inspect_repository(str(root))
    catalog = _empty_catalog(root.name, observation)
    if observation["status"] != "OBSERVED":
        return catalog
    try:
        commit = _text(_git(root, ["rev-parse", "--verify", "--end-of-options", ref + "^{commit}"])).strip()
        tree = _text(_git(root, ["rev-parse", "--verify", commit + "^{tree}"])).strip()
        if not _HASH.fullmatch(commit) or not _HASH.fullmatch(tree):
            raise GitError("INVALID_GIT_OBJECT: unexpected commit or tree identity")
        listing = _git(root, ["ls-tree", "-r", "-t", "-l", "-z", commit], max_output=16 * 1024 * 1024)
    except GitError as exc:
        catalog["coverage"]["diagnostics"].append(str(exc))
        return catalog
    github = observation.get("github_url")
    identity = github or str(root)
    repo_id = "repo:" + hashlib.sha256(identity.encode()).hexdigest()[:20]
    snapshot = {**observation, "id": repo_id, "selected_ref": ref, "commit": commit, "tree": tree,
                "head": observation["head"], "source_basis": "IMMUTABLE_GIT_TREE"}
    catalog["repositories"] = [snapshot]
    catalog["catalog_id"] = "git:" + repo_id.split(":", 1)[1] + ":" + commit
    catalog["name"] = root.name + " @ " + ref
    records, all_files = [], 0
    for row in listing.split(b"\x00"):
        if not row:
            continue
        metadata, raw_path = row.split(b"\t", 1)
        mode, kind, object_id, size = metadata.split()
        filename = _text(raw_path)
        if kind != b"tree":
            all_files += 1
            if all_files > max_files:
                continue
        records.append({"path": filename, "mode": _text(mode), "kind": _text(kind), "oid": _text(object_id),
                        "size": int(size) if size.isdigit() else None, "protection": _protected(filename)})
    coverage = catalog["coverage"]
    coverage.update({"status": "COMPLETE" if all_files <= max_files else "PARTIAL", "complete": all_files <= max_files,
                     "tree_complete": all_files <= max_files,
                     "git_files_total": all_files, "files_indexed": min(all_files, max_files), "file_limit": max_files,
                     "python_files_parsed": 0, "python_parse_errors": [], "sources_read": 0,
                     "source_bytes_read": 0, "protected_sources": 0, "generated_sources": 0,
                     "content_omitted": [], "unresolved_imports": [], "symbols_requested": include_symbols,
                     "code_executed": False, "git_commit": commit, "git_tree": tree,
                     "relations_qualification": "STATIC_CANDIDATES_NOT_RUNTIME_PROOF"})
    if all_files > max_files:
        coverage["diagnostics"].append("FILE_LIMIT: catalog contains a bounded subset of the Git tree")
    root_id = repo_id + "@" + commit
    ids = {"": root_id}
    for record in records:
        ids[record["path"]] = root_id + ":" + hashlib.sha256(record["path"].encode()).hexdigest()[:20]
    root_source = _source(repo_id, "", commit, tree, None, root, github)
    catalog["nodes"].append({"id": root_id, "kind": "repository", "name": root.name, "parent_id": None,
                             "layer_ids": ["implementation"], "repository_id": repo_id, "source": root_source,
                             "semantic": {"role": "source_repository", "qualification": "OBSERVED_GIT_TREE"},
                             "metadata": {"selected_ref": ref}})
    catalog["sources"].append(root_source)
    eligible, budget = {}, 0
    for record in records:
        if record["kind"] != "blob" or record["mode"] == "120000":
            continue
        reason = record["protection"]
        if reason:
            coverage["protected_sources" if reason == "PROTECTED_SOURCE" else "generated_sources"] += 1
        elif record["size"] is None or record["size"] > MAX_BLOB_BYTES:
            reason = "BLOB_BYTE_LIMIT"
        elif budget + record["size"] > MAX_SOURCE_BYTES:
            reason = "TOTAL_SOURCE_BYTE_LIMIT"
        else:
            eligible[record["oid"]] = record["size"]
            budget += record["size"]
        record["omission"] = reason
        if reason:
            coverage["content_omitted"].append({"path": record["path"], "reason": reason})
    contents = {}
    if eligible:
        try:
            data = _git(root, ["cat-file", "--batch"], timeout=40,
                        max_output=MAX_SOURCE_BYTES + 4 * 1024 * 1024,
                        input_bytes=("\n".join(eligible) + "\n").encode("ascii"))
            offset = 0
            for object_id, expected in eligible.items():
                end = data.index(b"\n", offset)
                fields = data[offset:end].split()
                if len(fields) != 3 or fields[0].decode("ascii") != object_id or fields[1] != b"blob" or int(fields[2]) != expected:
                    raise GitError("BLOB_PROTOCOL_ERROR: Git returned unexpected object metadata")
                offset = end + 1
                contents[object_id] = data[offset:offset + expected]
                if len(contents[object_id]) != expected or data[offset + expected:offset + expected + 1] != b"\n":
                    raise GitError("BLOB_PROTOCOL_ERROR: truncated Git object")
                offset += expected + 1
        except (GitError, ValueError, IndexError) as exc:
            contents = {}
            coverage.update({"status": "PARTIAL", "complete": False})
            coverage["diagnostics"].append(str(exc))
    file_nodes, parsed, definitions = {}, {}, {}
    for record in records:
        filename = record["path"]
        is_directory = record["kind"] == "tree"
        content = contents.get(record["oid"]) if not record.get("omission") and record["mode"] != "120000" else None
        digest = hashlib.sha256(content).hexdigest() if content is not None else None
        source = _source(repo_id, filename, commit, tree, None if is_directory else record["oid"], root, github, digest=digest)
        node = {"id": ids[filename], "kind": "directory" if is_directory else "file", "name": PurePosixPath(filename).name,
                "parent_id": ids.get(str(PurePosixPath(filename).parent), root_id), "layer_ids": ["implementation"],
                "repository_id": repo_id, "source": source,
                "semantic": {"role": "source_directory" if is_directory else "source_file", "qualification": "OBSERVED_GIT_TREE"},
                "metadata": {"git_mode": record["mode"], "git_object_type": record["kind"], "bytes": record["size"],
                             "content_status": "READ" if content is not None else record.get("omission") or ("TREE" if is_directory else "NOT_READ"),
                             "symbol_analysis": "NOT_REQUESTED" if not include_symbols else "NOT_PYTHON"}}
        if node["parent_id"] == node["id"]:
            node["parent_id"] = root_id
        catalog["nodes"].append(node)
        if not is_directory:
            file_nodes[filename] = node
        if content is not None:
            coverage["sources_read"] += 1
            coverage["source_bytes_read"] += len(content)
        if not include_symbols or not filename.endswith(".py") or content is None:
            continue
        try:
            encoding, _ = tokenize.detect_encoding(io.BytesIO(content).readline)
            text = content.decode(encoding)
            syntax = ast.parse(text, filename=filename)
            parsed[filename] = syntax
            node["metadata"]["symbol_analysis"] = "PARSED_STATIC"
            node["metadata"]["encoding"] = encoding
            coverage["python_files_parsed"] += 1
        except (SyntaxError, UnicodeError, LookupError, ValueError, RecursionError) as exc:
            node["metadata"]["symbol_analysis"] = "UNKNOWN_PARSE_ERROR"
            coverage["python_parse_errors"].append({"path": filename, "error": type(exc).__name__, "line": getattr(exc, "lineno", None)})
            continue
        definitions[filename] = []

        def visit(body, parent_id, qualified="", parent_kind="file"):
            for item in body:
                if isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    if len(catalog["nodes"]) >= MAX_NODES:
                        coverage.update({"status": "PARTIAL", "complete": False})
                        return
                    qualname = qualified + "." + item.name if qualified else item.name
                    kind = "class" if isinstance(item, ast.ClassDef) else "method" if parent_kind == "class" else "function"
                    symbol_id = node["id"] + ":symbol:" + str(item.lineno) + ":" + qualname
                    symbol_source = {**source, "line_start": item.lineno, "line_end": getattr(item, "end_lineno", item.lineno)}
                    symbol_source["url"] = _source(repo_id, filename, commit, tree, record["oid"], root, github,
                                                    start=item.lineno, end=getattr(item, "end_lineno", item.lineno))["url"]
                    symbol = {"id": symbol_id, "kind": kind, "name": item.name, "parent_id": parent_id,
                              "layer_ids": ["implementation"], "repository_id": repo_id, "source": symbol_source,
                              "semantic": {"role": kind, "qualification": "OBSERVED_PYTHON_AST"},
                              "metadata": {"qualified_name": qualname, "async": isinstance(item, ast.AsyncFunctionDef)}}
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        symbol["metadata"]["parameters"] = [argument.arg for argument in item.args.posonlyargs + item.args.args + item.args.kwonlyargs]
                    catalog["nodes"].append(symbol)
                    definitions[filename].append((item, symbol))
                    visit(item.body, symbol_id, qualname, kind)
                else:
                    # Covers try/except, match/case and definitions under any
                    # statement without mistaking a child for a new container.
                    visit(list(ast.iter_child_nodes(item)), parent_id, qualified, parent_kind)
        try:
            visit(syntax.body, node["id"])
        except RecursionError:
            coverage["python_parse_errors"].append({"path": filename, "error": "SymbolRecursionLimit", "line": None})
    # A source tree proves that imports are written, not that Python resolves or
    # executes them that way. src/ is handled only as a static layout candidate.
    module_map = {}
    for filename, node in file_nodes.items():
        if filename.endswith(".py"):
            module = filename[:-3].replace("/", ".")
            if module.endswith(".__init__"):
                module = module[:-9]
            for alias in {module, module[4:] if module.startswith("src.") else module}:
                module_map.setdefault(alias, []).append(node)
    relation_ids = set()

    def relation(kind, source_node, target_node, source_ref, detail):
        identity = kind + "|" + source_node["id"] + "|" + target_node["id"] + "|" + str(source_ref.get("line_start"))
        relation_id = "gitrel:" + hashlib.sha256(identity.encode()).hexdigest()[:24]
        if relation_id not in relation_ids:
            relation_ids.add(relation_id)
            catalog["relations"].append({"id": relation_id, "kind": kind, "source": source_node["id"],
                                           "target": target_node["id"], "status": "INFERRED", "source_ref": source_ref,
                                           "semantic": {"qualification": "STATIC_CANDIDATE", "runtime_resolution": "UNKNOWN"},
                                           "metadata": detail})
    for filename, syntax in parsed.items():
        node = file_nodes[filename]
        module = filename[:-3].replace("/", ".")
        if module.startswith("src."):
            module = module[4:]
        package = module.split(".")[:-1]
        if filename.endswith("/__init__.py"):
            package = module.split(".")[:-1]
        for item in ast.walk(syntax):
            names = []
            if isinstance(item, ast.Import):
                names = [alias.name for alias in item.names]
            elif isinstance(item, ast.ImportFrom):
                if item.level > len(package) + 1:
                    names = ["." * item.level + (item.module or "")]
                else:
                    prefix = package[:len(package) - item.level + 1] if item.level else []
                    stem = ".".join(prefix + ([item.module] if item.module else []))
                    names = [stem] + [stem + "." + alias.name if stem else alias.name for alias in item.names]
            if not names:
                continue
            resolved = False
            for name in dict.fromkeys(names):
                candidates = module_map.get(name, [])
                if len(candidates) == 1:
                    target = candidates[0]
                    ref_source = {**node["source"], "line_start": item.lineno, "line_end": getattr(item, "end_lineno", item.lineno)}
                    ref_source["url"] = _source(repo_id, filename, commit, tree, node["source"]["blob"], root, github, start=item.lineno)["url"]
                    relation("imports", node, target, ref_source, {"module": name})
                    resolved = True
            if not resolved:
                coverage["unresolved_imports"].append({"path": filename, "line": item.lineno,
                                                        "modules": names, "status": "UNRESOLVED_OR_EXTERNAL"})
        # Identifier matches inside a file remain explicit candidates; ambiguous
        # names are left unresolved rather than fabricated as runtime calls.
        by_name = {}
        for item, symbol in definitions.get(filename, []):
            by_name.setdefault(item.name, []).append(symbol)
        symbol_owners = {id(item): symbol for item, symbol in definitions.get(filename, [])}
        stack = [(syntax, node)]
        while stack:
            item, owner = stack.pop()
            owner = symbol_owners.get(id(item), owner)
            stack.extend((child, owner) for child in ast.iter_child_nodes(item))
            if not isinstance(item, ast.Name) or not isinstance(item.ctx, ast.Load):
                continue
            matches = by_name.get(item.id, [])
            if len(matches) != 1:
                continue
            target = matches[0]
            if owner["id"] != target["id"]:
                ref_source = {**node["source"], "line_start": item.lineno, "line_end": item.lineno}
                ref_source["url"] = _source(repo_id, filename, commit, tree, node["source"]["blob"], root, github, start=item.lineno)["url"]
                relation("references", owner, target, ref_source, {"identifier": item.id, "resolution": "LEXICAL_NAME_CANDIDATE"})
    if include_symbols:
        from .source_inventory import index_git_documents
        index_git_documents(catalog, file_nodes, contents)
    if coverage["python_parse_errors"]:
        coverage["complete"] = False
        coverage["status"] = "PARTIAL"
    coverage["node_count"] = len(catalog["nodes"])
    coverage["relation_count"] = len(catalog["relations"])
    coverage["content_complete"] = not coverage["content_omitted"] and len(contents) == len(eligible)
    coverage["analysis_complete"] = include_symbols and coverage["complete"] and coverage["content_complete"]
    if coverage["content_omitted"]:
        coverage.update({"complete": False, "status": "PARTIAL"})
    return catalog


def clone_repository(url: str, destination: str, branch: str | None = None) -> dict:
    """Explicit public GitHub clone. No checkout, hooks or submodules are run."""
    if not isinstance(url, str) or len(url) > 500:
        raise ValueError("Clone requires a public https://github.com/owner/repository URL")
    match = _GITHUB.fullmatch(url)
    if not match or match[1] in {".", ".."} or match[2] in {".", ".."}:
        raise ValueError("Clone requires a public https://github.com/owner/repository URL without credentials or query")
    if not isinstance(destination, str) or not destination or "\x00" in destination:
        raise ValueError("Clone destination must be a new local directory")
    target = Path(destination).expanduser().absolute()
    if target.exists() or target.is_symlink():
        raise ValueError("Clone destination already exists; no files were changed")
    parent = target.parent.resolve()
    if not parent.is_dir():
        raise ValueError("Clone destination parent does not exist")
    target = parent / target.name
    if branch is not None:
        if not isinstance(branch, str) or not branch or len(branch) > 200 or branch.startswith("-") or any(ord(x) < 32 for x in branch):
            raise ValueError("Invalid clone branch")
        # check-ref-format rejects revision expressions and option-like values.
        _git(None, ["check-ref-format", "--branch", branch], max_output=4096)
    canonical = "https://github.com/" + match[1] + "/" + match[2].removesuffix(".git") + ".git"
    args = ["clone", "--no-checkout", "--no-recurse-submodules", "--config", "core.hooksPath=" + os.devnull]
    if branch:
        args += ["--branch", branch]
    args += ["--", canonical, str(target)]
    try:
        _git(None, args, timeout=120, max_output=2 * 1024 * 1024)
    except (GitError, OSError) as exc:
        # Never delete a directory after a failed clone: it may contain a partial
        # forensic copy or files created concurrently by the user.
        return {"status": "UNKNOWN", "path": str(target), "url": canonical,
                "diagnostics": [str(exc)], "checkout_performed": False, "submodules_fetched": False}
    result = inspect_repository(str(target))
    result.update({"url": canonical, "checkout_performed": False, "submodules_fetched": False,
                   "clone_status": "COMPLETE"})
    return result
