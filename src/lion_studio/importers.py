"""Bounded source readback and in-memory candidate materialization for Studio.

Source refs are observations of local bytes, never proof of a Git commit,
logical identity, execution, or deployment. Imported Python is parsed, not run.
"""
from __future__ import annotations

import ast
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tokenize
import uuid

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TOTAL_BYTES = 50 * 1024 * 1024
MAX_ARTIFACTS = 500
MAX_RELATIONS = 2000
MAX_DIRECTORY_ENTRIES = 20_000
MAX_SYMBOLS_PER_FILE = 64
EXCLUDED_DIRECTORIES = frozenset({
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "cache", ".cache", ".tox", ".idea",
})
SOURCE_EXTENSIONS = frozenset({
    ".py", ".md", ".json", ".yaml", ".yml", ".toml", ".txt", ".js", ".cjs",
    ".mjs", ".jsx", ".ts", ".tsx", ".html", ".css", ".sql", ".ps1", ".sh",
})
FILE_TYPES = {
    ".py": ("text/x-python", "python"), ".md": ("text/markdown", "markdown"),
    ".json": ("application/json", "json"), ".yaml": ("application/yaml", "yaml"),
    ".yml": ("application/yaml", "yaml"), ".toml": ("application/toml", "toml"),
    ".txt": ("text/plain", "text"), ".js": ("text/javascript", "javascript"),
    ".cjs": ("text/javascript", "javascript"), ".mjs": ("text/javascript", "javascript"),
    ".jsx": ("text/jsx", "jsx"), ".ts": ("text/typescript", "typescript"),
    ".tsx": ("text/tsx", "tsx"), ".html": ("text/html", "html"),
    ".css": ("text/css", "css"), ".sql": ("application/sql", "sql"),
    ".ps1": ("text/plain", "powershell"), ".sh": ("text/x-shellscript", "shell"),
}


def _file_interface(path, data, sha256):
    suffix = Path(path).suffix.casefold()
    media_type, language = FILE_TYPES.get(suffix, ("application/octet-stream", None))
    encoding, source_text = None, None
    if suffix in FILE_TYPES:
        try:
            encoding = tokenize.detect_encoding(io.BytesIO(data).readline)[0] if suffix == ".py" else "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
            source_text = data.decode(encoding)
        except (LookupError, SyntaxError, UnicodeError):
            encoding = None
    return {"schema": "lion.file-interface/v1", "path": path, "sha256": sha256,
            "bytes": len(data), "media_type": media_type, "encoding": encoding,
            "language": language, "exports": [], "imports": [], "contract_refs": [],
            "effect": "READ_ONLY_SOURCE", "resolution": "STATIC_CANDIDATE",
            "analysis": "BYTES_ONLY", "media_type_basis": "EXTENSION_CANDIDATE",
            "export_semantics": "STATIC_DECLARATIONS_NOT_PUBLIC_API"}, source_text


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _artifact(artifact_id, name, kind, parent_id, sources, metadata, position=None):
    return {
        "id": artifact_id, "name": name, "kind": kind, "parent_id": parent_id,
        "revision": 1, "description": "Lokalny kandydat powiązania źródła; wykonanie nie zostało zaobserwowane.",
        "owner_ref": "", "position": position or [0, 0, 0], "size": 1,
        "axes": {"evidence": "SOURCE_SNAPSHOT", "materialization": "DESIGN",
                 "currentness": "UNVERIFIED", "plane": "SEM", "detail": "L1",
                 "temporal": "PRESENT", "domain": "local-source"},
        "sources": sources, "parameters": {}, "tiles": [], "metadata": metadata,
    }


def _source(relative_path, sha256, pointer=""):
    return {"path": relative_path, "repo": "", "ref": "UNVERIFIED_LOCAL_BYTES",
            "sha256": sha256, "status": "SOURCE_SNAPSHOT", "pointer": pointer}


def _relation(relation_id, kind, source_id, target_id, sources, metadata):
    return {"id": relation_id, "name": kind, "kind": kind,
            "source": {"artifact_id": source_id}, "target": {"artifact_id": target_id},
            "source_revision": 1, "target_revision": 1, "contract_ref": "",
            "description": "Kandydat ze statycznego odczytu źródła, bez dowodu wykonania.",
            "group_id": None, "polarity": "positive", "modality": "declared", "critical": False,
            "axes": {"evidence": "STATIC_CANDIDATE", "materialization": "DESIGN", "currentness": "UNVERIFIED"},
            "bindings": [], "gate": {"op": "all", "args": []}, "sources": sources, "metadata": metadata}


class _PythonReader(ast.NodeVisitor):
    def __init__(self, source_text):
        self.source_text = source_text
        self.stack = []
        self.definitions = []
        self.imports = []

    def _text(self, node):
        return ast.get_source_segment(self.source_text, node) if node is not None else None

    def _signature(self, node):
        if isinstance(node, ast.ClassDef):
            return None
        arguments = node.args
        parameters = []
        positional = list(arguments.posonlyargs) + list(arguments.args)
        defaults = [None] * (len(positional) - len(arguments.defaults)) + list(arguments.defaults)

        def parameter(argument, kind, default=None):
            parameters.append({"name": argument.arg, "kind": kind,
                               "annotation": self._text(argument.annotation),
                               "default": self._text(default), "has_default": default is not None})

        for index, (argument, default) in enumerate(zip(positional, defaults)):
            parameter(argument, "POSITIONAL_ONLY" if index < len(arguments.posonlyargs) else "POSITIONAL_OR_KEYWORD", default)
        if arguments.vararg:
            parameter(arguments.vararg, "VAR_POSITIONAL")
        for argument, default in zip(arguments.kwonlyargs, arguments.kw_defaults):
            parameter(argument, "KEYWORD_ONLY", default)
        if arguments.kwarg:
            parameter(arguments.kwarg, "VAR_KEYWORD")
        return {"async": isinstance(node, ast.AsyncFunctionDef), "parameters": parameters,
                "return_annotation": self._text(node.returns),
                "type_parameters": [self._text(item) for item in getattr(node, "type_params", [])],
                "decorators": [self._text(item) for item in node.decorator_list]}

    def _definition(self, node, kind):
        self.definitions.append({"name": node.name, "qualified_name": ".".join(self.stack + [node.name]),
                                 "kind": kind, "line": node.lineno,
                                 "end_line": getattr(node, "end_lineno", node.lineno),
                                 "scope": ".".join(self.stack), "signature": self._signature(node),
                                 "bases": [self._text(item) for item in node.bases] if isinstance(node, ast.ClassDef) else []})
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_ClassDef(self, node):
        self._definition(node, "class")

    def visit_FunctionDef(self, node):
        self._definition(node, "function")

    def visit_AsyncFunctionDef(self, node):
        self._definition(node, "async_function")

    def visit_Import(self, node):
        for item in node.names:
            self.imports.append({"module": item.name, "name": None, "alias": item.asname,
                                 "level": 0, "line": node.lineno, "kind": "import"})

    def visit_ImportFrom(self, node):
        for item in node.names:
            self.imports.append({"module": node.module or "", "name": item.name,
                                 "alias": item.asname, "level": node.level,
                                 "line": node.lineno, "kind": "from"})


def _portable_path(value):
    return (isinstance(value, str) and bool(value) and "\\" not in value and ":" not in value
            and "\x00" not in value and not any(part in ("", ".", "..") for part in value.split("/")))


def describe_file_interface(relative_path: str, data: bytes) -> dict:
    """Describe supplied bytes with the same parser used by source scanning.

    No files are opened. Symbol refs initially identify source locators, not
    workspace artifact IDs or stable logical interfaces. A caller may explicitly
    bind them to candidate artifact IDs while preserving path/hash/pointer.
    """
    if not _portable_path(relative_path):
        raise ValueError("relative_path must be a portable root-relative POSIX file path")
    if not isinstance(data, bytes) or len(data) > MAX_FILE_BYTES:
        raise ValueError("data must contain bounded source bytes")
    sha = hashlib.sha256(data).hexdigest()
    interface, source_text = _file_interface(relative_path, data, sha)
    interface.update(symbol_count=0, gaps=[])
    if Path(relative_path).suffix.casefold() != ".py":
        return interface
    try:
        reader = _PythonReader(source_text)
        reader.visit(ast.parse(data, filename=relative_path))
    except (SyntaxError, UnicodeError, ValueError, RecursionError) as exc:
        interface["analysis"] = "AST_PARSE_FAILED"
        interface["gaps"].append({"code": "AST_PARSE_FAILED", "line": getattr(exc, "lineno", None), "error_type": type(exc).__name__})
        return interface
    interface["analysis"] = "AST_PARSED_NOT_EXECUTED"
    interface["symbol_count"] = len(reader.definitions)
    for definition in reader.definitions[:MAX_SYMBOLS_PER_FILE]:
        pointer = "symbol:" + definition["qualified_name"] + ":" + str(definition["line"])
        symbol_ref = "symbol-locator-" + _digest({"path": relative_path, "sha256": sha, "pointer": pointer})
        interface["exports"].append({"symbol_ref": symbol_ref, "pointer": pointer, **definition,
                                     "classification": "DECLARATION_CANDIDATE"})
    if len(reader.definitions) > MAX_SYMBOLS_PER_FILE:
        interface["gaps"].append({"code": "SYMBOL_LIMIT", "omitted": len(reader.definitions) - MAX_SYMBOLS_PER_FILE})
    interface["imports"] = [{**item, "resolution": "UNRESOLVED_RUNTIME", "local_candidate_ids": [],
                              "reason": "NOT_RESOLVED_BY_FILE_PARSER"} for item in reader.imports]
    return interface


def validate_file_interfaces(project) -> list[dict]:
    """Validate optional descriptors and their in-document source bindings.

    This is a bounded-depth checker of the v1 core, not a general JSON Schema
    engine. It never opens paths, verifies bytes, evaluates source fragments,
    resolves imports, or promotes an observation to runtime/commit evidence.
    """
    issues = []

    def issue(code, path, message, severity="error"):
        issues.append({"severity": severity, "code": code, "path": path, "message": message})

    def required(value, fields, path):
        for field in fields:
            if field not in value:
                issue("FILE_INTERFACE_REQUIRED", path + "/" + field, "Brak wymaganego pola interfejsu pliku.")

    def text_field(value, field, path, nullable=False, empty=False):
        if field not in value:
            return
        entry = value[field]
        if entry is None and nullable:
            return
        if not isinstance(entry, str) or (not empty and not entry.strip()):
            issue("FILE_INTERFACE_TEXT", path + "/" + field, "Wymagany tekst" + (" lub null (UNKNOWN)." if nullable else "."))

    def integer_field(value, field, path, minimum=0):
        if field in value and (type(value[field]) is not int or value[field] < minimum):
            issue("FILE_INTERFACE_INTEGER", path + "/" + field, "Wymagana liczba całkowita >= " + str(minimum) + "; bool jest niedozwolony.")

    def enum_field(value, field, allowed, path):
        if field in value and value[field] not in allowed:
            issue("FILE_INTERFACE_ENUM", path + "/" + field, "Niedozwolona wartość pola interfejsu.")

    def hash_ok(value):
        return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)

    def text_array(value, field, path, nullable_items=False, empty=False):
        if field not in value:
            return
        entries = value[field]
        if not isinstance(entries, list):
            issue("FILE_INTERFACE_ARRAY", path + "/" + field, "Wymagana tablica.")
            return
        for i, entry in enumerate(entries):
            if entry is None and nullable_items:
                continue
            if not isinstance(entry, str) or (not empty and not entry.strip()):
                issue("FILE_INTERFACE_ARRAY_ITEM", path + "/" + field + "/" + str(i), "Niepoprawny tekst odniesienia lub fragmentu źródła.")

    def signature(value, path):
        if value is None:
            return
        if not isinstance(value, dict):
            issue("FILE_INTERFACE_SIGNATURE", path, "Sygnatura musi być obiektem lub null.")
            return
        required(value, ("async", "parameters", "return_annotation", "type_parameters", "decorators"), path)
        if "async" in value and type(value["async"]) is not bool:
            issue("FILE_INTERFACE_BOOLEAN", path + "/async", "Wymagany boolean.")
        text_field(value, "return_annotation", path, nullable=True, empty=True)
        for field in ("type_parameters", "decorators"):
            text_array(value, field, path, nullable_items=True, empty=True)
        parameters = value.get("parameters", [])
        if not isinstance(parameters, list):
            issue("FILE_INTERFACE_ARRAY", path + "/parameters", "Wymagana tablica parametrów.")
            return
        names = set()
        for i, parameter in enumerate(parameters):
            at = path + "/parameters/" + str(i)
            if not isinstance(parameter, dict):
                issue("FILE_INTERFACE_PARAMETER", at, "Parametr musi być obiektem.")
                continue
            required(parameter, ("name", "kind", "annotation", "default", "has_default"), at)
            text_field(parameter, "name", at)
            enum_field(parameter, "kind", ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD", "VAR_POSITIONAL", "KEYWORD_ONLY", "VAR_KEYWORD"), at)
            for field in ("annotation", "default"):
                text_field(parameter, field, at, nullable=True, empty=True)
            if "has_default" in parameter and type(parameter["has_default"]) is not bool:
                issue("FILE_INTERFACE_BOOLEAN", at + "/has_default", "Wymagany boolean.")
            elif parameter.get("has_default") is False and parameter.get("default") is not None:
                issue("FILE_INTERFACE_DEFAULT", at + "/default", "Brak wartości domyślnej wymaga default: null.")
            name = parameter.get("name")
            if isinstance(name, str):
                if name in names:
                    issue("FILE_INTERFACE_PARAMETER_DUPLICATE", at + "/name", "Nazwa parametru jest powtórzona.")
                names.add(name)

    if not isinstance(project, dict):
        return [{"severity": "error", "code": "FILE_INTERFACE_PROJECT", "path": "", "message": "Projekt musi być obiektem."}]
    artifacts = project.get("artifacts", [])
    if not isinstance(artifacts, list):
        return issues  # Workspace validation owns collection shape errors.
    for index, artifact in enumerate(artifacts):
        metadata = artifact.get("metadata") if isinstance(artifact, dict) else None
        if not isinstance(metadata, dict) or "file_interface" not in metadata:
            continue
        interface = metadata["file_interface"]
        path = f"/artifacts/{index}/metadata/file_interface"
        if not isinstance(interface, dict):
            issue("FILE_INTERFACE_TYPE", path, "Interfejs pliku musi być obiektem; dla braku opisu pomiń całe pole.")
            continue
        required(interface, ("schema", "path", "sha256", "bytes", "media_type", "encoding", "language", "exports", "imports", "contract_refs", "effect", "resolution"), path)
        for key, allowed in (("schema", ("lion.file-interface/v1",)), ("effect", ("READ_ONLY_SOURCE",)), ("resolution", ("STATIC_CANDIDATE",))):
            enum_field(interface, key, allowed, path)
        if "path" in interface and not _portable_path(interface["path"]):
            issue("FILE_INTERFACE_PATH", path + "/path", "Wymagana przenośna względna ścieżka POSIX, bez .., backslash i dysku.")
        if "sha256" in interface and not hash_ok(interface["sha256"]):
            issue("FILE_INTERFACE_SHA256", path + "/sha256", "SHA-256 wymaga 64 małych cyfr szesnastkowych.")
        integer_field(interface, "bytes", path)
        for field in ("media_type", "encoding", "language"):
            text_field(interface, field, path, nullable=True)
        text_array(interface, "contract_refs", path)
        enum_field(interface, "analysis", ("BYTES_ONLY", "AST_PARSED_NOT_EXECUTED", "AST_PARSE_FAILED"), path)
        integer_field(interface, "symbol_count", path)
        for field in ("exports", "imports"):
            records = interface.get(field, [])
            if not isinstance(records, list):
                issue("FILE_INTERFACE_ARRAY", path + "/" + field, "Wymagana tablica rekordów.")
                continue
            if field == "exports" and len(records) > MAX_SYMBOLS_PER_FILE:
                issue("FILE_INTERFACE_EXPORT_LIMIT", path + "/exports", "Przekroczono limit 64 kandydatów deklaracji.")
            for i, record in enumerate(records):
                at = path + "/" + field + "/" + str(i)
                if not isinstance(record, dict):
                    issue("FILE_INTERFACE_RECORD", at, "Rekord musi być obiektem.")
                    continue
                if field == "exports":
                    required(record, ("symbol_ref", "pointer", "name", "qualified_name", "kind", "line", "end_line", "scope", "signature", "bases", "classification"), at)
                    for key in ("symbol_ref", "pointer", "name", "qualified_name"):
                        text_field(record, key, at)
                    text_field(record, "scope", at, empty=True)
                    enum_field(record, "kind", ("class", "function", "async_function"), at)
                    enum_field(record, "classification", ("DECLARATION_CANDIDATE",), at)
                    integer_field(record, "line", at, 1)
                    integer_field(record, "end_line", at, 1)
                    if type(record.get("line")) is int and type(record.get("end_line")) is int and record["end_line"] < record["line"]:
                        issue("FILE_INTERFACE_LINE_RANGE", at + "/end_line", "Koniec deklaracji nie może poprzedzać początku.")
                    text_array(record, "bases", at, nullable_items=True, empty=True)
                    signature(record.get("signature"), at + "/signature")
                else:
                    required(record, ("module", "name", "alias", "level", "line", "kind", "resolution", "local_candidate_ids", "reason"), at)
                    text_field(record, "module", at, empty=True)
                    for key in ("name", "alias"):
                        text_field(record, key, at, nullable=True, empty=True)
                    integer_field(record, "level", at)
                    integer_field(record, "line", at, 1)
                    enum_field(record, "kind", ("import", "from"), at)
                    enum_field(record, "resolution", ("UNRESOLVED_RUNTIME",), at)
                    enum_field(record, "reason", ("LOCAL_STATIC_CANDIDATE", "AMBIGUOUS_OR_OUTSIDE_SCANNED_SCOPE", "NOT_RESOLVED_BY_FILE_PARSER"), at)
                    text_array(record, "local_candidate_ids", at)
                    if "file" in record and record["file"] != interface.get("path"):
                        issue("FILE_INTERFACE_IMPORT_PATH", at + "/file", "Źródło importu musi wskazywać ten sam opisany plik.")
                    if "source_sha256" in record and record["source_sha256"] != interface.get("sha256"):
                        issue("FILE_INTERFACE_IMPORT_SHA", at + "/source_sha256", "Import musi wskazywać tę samą rewizję bajtów pliku.")
                    for key in ("source_artifact_id", "source_module"):
                        text_field(record, key, at, empty=key == "source_module")
                    if "source_is_package" in record and type(record["source_is_package"]) is not bool:
                        issue("FILE_INTERFACE_BOOLEAN", at + "/source_is_package", "Wymagany boolean.")
        sources = artifact.get("sources", [])
        if isinstance(sources, list) and _portable_path(interface.get("path")):
            for i, source in enumerate(sources):
                if not isinstance(source, dict) or source.get("path") != interface["path"]:
                    continue
                source_sha = source.get("sha256")
                if source_sha not in (None, "") and source_sha != interface.get("sha256"):
                    issue("FILE_INTERFACE_SOURCE_SHA", path + "/sha256", "Opis i sources/" + str(i) + " wskazują różne SHA-256 tego samego pliku.")
                if "bytes" in source and source["bytes"] != interface.get("bytes"):
                    issue("FILE_INTERFACE_SOURCE_BYTES", path + "/bytes", "Opis i źródło wskazują różny rozmiar tego samego pliku.")
    return issues


def _inside(root, path):
    try:
        return path.resolve(strict=True).is_relative_to(root)
    except (OSError, ValueError, RuntimeError):
        return False


def _is_link(info):
    # Windows junctions/reparse points can escape without being a POSIX symlink.
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) &
                                            getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def _evidence_path(root, path):
    parts = [part.casefold() for part in path.relative_to(root).parts]
    if root.name.casefold() == "evidence" and root.parent.name.casefold() == "lion":
        return True
    return any(parts[i:i + 2] == ["lion", "evidence"] for i in range(len(parts) - 1))


def _read_file(root, path, info, remaining):
    """No-follow final open plus containment/readback checks; not an atomic snapshot."""
    if _is_link(info) or not _inside(root, path):
        return None, "SYMLINK_OR_ESCAPE_SKIPPED"
    # Recheck every parent, including explicitly selected descendants.
    current = root
    for component in path.relative_to(root).parts[:-1]:
        current = current / component
        if _is_link(current.lstat()):
            return None, "SYMLINK_OR_ESCAPE_SKIPPED"
    if info.st_size > MAX_FILE_BYTES:
        return None, "FILE_SIZE_LIMIT"
    if info.st_size > remaining:
        return None, "TOTAL_BYTES_LIMIT"
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or _is_link(opened):
            return None, "NONREGULAR_FILE_SKIPPED"
        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            return None, "CHANGED_DURING_READ"
        allowance = min(MAX_FILE_BYTES, remaining)
        data = stream.read(allowance)
        after = os.fstat(stream.fileno())
    final = path.lstat()
    if len(data) > allowance:
        return data, "FILE_OR_TOTAL_BYTES_LIMIT_DURING_READ"
    identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    if len(data) != info.st_size or any((x.st_dev, x.st_ino, x.st_size, x.st_mtime_ns) != identity for x in (opened, after, final)):
        return data, "CHANGED_DURING_READ"
    if _is_link(final) or not _inside(root, path):
        return data, "SYMLINK_OR_ESCAPE_SKIPPED"
    return data, None


def scan_sources(root: str, project: dict, limit=150) -> dict:
    """Return a copied candidate project and bounded read-only source report.

    `limit` counts source files, not generated symbols. Overall workspace limits
    also apply. Every import remains UNRESOLVED_RUNTIME even when a local static
    target candidate is found. No source module is imported or executed.
    """
    if not isinstance(root, str) or not root.strip() or "\x00" in root:
        raise ValueError("root must be a nonempty directory path")
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("limit must be an integer from 1 to 500")
    if not isinstance(project, dict):
        raise ValueError("project must be an object")
    result = deepcopy(project)
    for field in ("artifacts", "relations", "relation_types"):
        result.setdefault(field, [])
        if not isinstance(result[field], list):
            raise ValueError(field + " must be an array")
    if any(not isinstance(item, dict) or not isinstance(item.get("id"), str) for item in result["artifacts"] + result["relations"]):
        raise ValueError("artifacts and relations need object records with string IDs")
    if len(result["artifacts"]) > MAX_ARTIFACTS or len(result["relations"]) > MAX_RELATIONS:
        raise ValueError("project already exceeds workspace limits")
    selected = Path(root).expanduser().absolute()
    try:
        info = selected.lstat()
    except OSError as exc:
        raise ValueError("source root is unavailable") from exc
    if _is_link(info) or not stat.S_ISDIR(info.st_mode):
        raise ValueError("source root must be a real directory, not a symlink or junction")
    selected = selected.resolve(strict=True)
    scope_id = "scan-" + uuid.uuid5(uuid.NAMESPACE_URL, "lion:local-source-scope:" + str(selected)).hex
    namespace = uuid.UUID(scope_id[5:])
    existing_artifacts = {item["id"] for item in result["artifacts"]}
    existing_relations = {item["id"] for item in result["relations"]}
    report = {"status": "PARTIAL_LOCAL_READBACK_NOT_COMMIT_VERIFIED", "root": str(selected),
              "scope_artifact_id": scope_id, "observed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
              "files": [], "gaps": [], "unresolved_imports": [], "bytes_read": 0,
              "added_artifacts": 0, "added_relations": 0, "duplicate_candidates": 0,
              "source_files": 0, "scope_complete": False,
              "excluded_directories": 0, "ignored_extensions": 0,
              "limits": {"files": limit, "file_bytes": MAX_FILE_BYTES, "total_bytes": MAX_TOTAL_BYTES,
                         "artifacts": MAX_ARTIFACTS, "relations": MAX_RELATIONS,
                         "directory_entries": MAX_DIRECTORY_ENTRIES, "symbols_per_file": MAX_SYMBOLS_PER_FILE},
              "claims": {"source_ref_verified": False, "runtime_observed": False,
                         "code_executed": False, "logical_identity_inferred": False,
                         "snapshot_atomic": False, "dynamic_imports_analyzed": False}}

    def gap(path, code, **extra):
        report["gaps"].append({"path": path, "code": code, **extra})

    def add_artifact(value):
        if value["id"] in existing_artifacts:
            report["duplicate_candidates"] += 1
            return True
        if len(result["artifacts"]) >= MAX_ARTIFACTS:
            return False
        result["artifacts"].append(value)
        existing_artifacts.add(value["id"])
        report["added_artifacts"] += 1
        return True

    def add_relation(value):
        if value["id"] in existing_relations:
            return True
        if len(result["relations"]) >= MAX_RELATIONS:
            gap(value["id"], "RELATION_LIMIT")
            return False
        result["relations"].append(value)
        existing_relations.add(value["id"])
        report["added_relations"] += 1
        return True

    if not add_artifact(_artifact(scope_id, "Źródła: " + selected.name, "composition", None, [], {
        "source_scan": {"root": str(selected), "identity_status": "LOCAL_SOURCE_SCOPE_CANDIDATE",
                        "not_repository_commit_proof": True}, "hypotheses": [], "falsifiers": []
    })):
        gap(".", "ARTIFACT_LIMIT")
        report["inventory_digest"] = _digest([])
        return {"project": result, "report": report}

    # Bounded iterative traversal. Never descend into links or Windows junctions.
    candidates = []
    stack = [selected]
    entries_seen = 0
    halted = False
    while stack and not halted:
        directory = stack.pop()
        rel_dir = directory.relative_to(selected).as_posix()
        try:
            if _is_link(directory.lstat()) or not _inside(selected, directory):
                gap(rel_dir, "SYMLINK_OR_ESCAPE_SKIPPED")
                continue
            children = []
            with os.scandir(directory) as iterator:
                for item in iterator:
                    entries_seen += 1
                    if entries_seen > MAX_DIRECTORY_ENTRIES:
                        gap(rel_dir, "DIRECTORY_ENTRY_LIMIT")
                        halted = True
                        break
                    children.append(Path(item.path))
            children.sort(key=lambda p: (p.name.casefold(), p.name))
        except OSError as exc:
            gap(rel_dir, "UNREADABLE_DIRECTORY", errno=exc.errno)
            continue
        subdirs = []
        for path in children:
            relative = path.relative_to(selected).as_posix()
            if "\\" in relative or ":" in relative:
                gap(relative, "UNPORTABLE_PATH_SKIPPED")
                continue
            try:
                file_info = path.lstat()
            except OSError as exc:
                gap(relative, "UNREADABLE", errno=exc.errno)
                continue
            if _is_link(file_info):
                gap(relative, "SYMLINK_OR_ESCAPE_SKIPPED")
            elif stat.S_ISDIR(file_info.st_mode):
                if path.name.casefold() in EXCLUDED_DIRECTORIES:
                    report["excluded_directories"] += 1
                else:
                    subdirs.append(path)
            elif stat.S_ISREG(file_info.st_mode):
                if path.suffix.casefold() not in SOURCE_EXTENSIONS and not _evidence_path(selected, path):
                    report["ignored_extensions"] += 1
                    continue
                candidates.append((relative, path, file_info))
                if len(candidates) > limit:
                    gap(relative, "FILE_COUNT_LIMIT")
                    halted = True
                    break
            else:
                gap(relative, "NONREGULAR_FILE_SKIPPED")
        stack.extend(reversed(subdirs))
    candidates = sorted(candidates[:limit], key=lambda item: item[0])
    pending_imports = []
    local_modules = {}
    file_interfaces = {}
    for file_index, (relative, path, file_info) in enumerate(candidates):
        try:
            data, failure = _read_file(selected, path, file_info, MAX_TOTAL_BYTES - report["bytes_read"])
        except (OSError, RuntimeError) as exc:
            gap(relative, "UNREADABLE", errno=getattr(exc, "errno", None))
            continue
        if data is not None:
            report["bytes_read"] += len(data)
        if failure:
            gap(relative, failure, size=file_info.st_size)
            continue
        sha = hashlib.sha256(data).hexdigest()
        file_interface = describe_file_interface(relative, data)
        file_id = "file-" + uuid.uuid5(namespace, relative + "@" + sha).hex
        source = _source(relative, sha)
        source["bytes"] = len(data)
        role = "evidence" if _evidence_path(selected, path) else "code" if path.suffix.casefold() in {".py", ".js", ".cjs", ".mjs", ".ts", ".tsx", ".jsx", ".ps1", ".sh"} else "document"
        file_node = _artifact(file_id, path.name, role, scope_id, [source], {
            "source_scan": {"scope_id": scope_id, "relative_path": relative,
                            "size_bytes": len(data), "mtime_ns": file_info.st_mtime_ns,
                            "identity_status": "SOURCE_BINDING_CANDIDATE_NOT_LOGICAL_ID",
                            "source_ref_verification": "UNVERIFIED_LOCAL_BYTES"},
            "file_interface": file_interface, "hypotheses": [], "falsifiers": []
        }, [file_index % 6 * 3, 0, file_index // 6 * 3])
        if not add_artifact(file_node):
            gap(relative, "ARTIFACT_LIMIT")
            break
        # Upgrade a repeated source observation without replacing its authored
        # hypotheses, metadata, contract bindings, or logical identity choices.
        stored_node = next(item for item in result["artifacts"] if item["id"] == file_id)
        metadata = stored_node.setdefault("metadata", {})
        if isinstance(metadata, dict):
            previous = metadata.get("file_interface")
            if isinstance(previous, dict):
                file_interface = {**previous, **file_interface,
                                  "contract_refs": deepcopy(previous.get("contract_refs", []))}
            metadata["file_interface"] = file_interface
        file_interfaces[file_id] = file_interface
        entry = {"path": relative, "sha256": sha, "bytes": len(data), "artifact_id": file_id,
                 "status": "SOURCE_SNAPSHOT", "analysis": "BYTES_ONLY", "symbols": 0}
        report["files"].append(entry)
        if path.suffix.casefold() != ".py":
            continue
        module = relative[:-3].replace("/", ".")
        if module.endswith(".__init__"):
            module = module[:-9]
        elif module == "__init__":
            module = ""
        local_modules.setdefault(module, []).append(file_id)
        entry["analysis"] = file_interface["analysis"]
        for diagnostic in file_interface["gaps"]:
            gap(relative, **diagnostic)
        if file_interface["analysis"] == "AST_PARSE_FAILED":
            continue
        entry["symbols"] = file_interface["symbol_count"]
        definitions = file_interface["exports"]
        file_interface["exports"] = []
        for index, definition in enumerate(definitions):
            pointer = "symbol:" + definition["qualified_name"] + ":" + str(definition["line"])
            symbol_id = "symbol-" + uuid.uuid5(namespace, file_id + "#" + pointer).hex
            symbol = _artifact(symbol_id, definition["qualified_name"], "code", file_id,
                               [_source(relative, sha, pointer)], {
                                   "source_scan": {**definition, "scope_id": scope_id,
                                                   "identity_status": "SYMBOL_LOCATOR_NOT_LOGICAL_ID"},
                                   "hypotheses": [], "falsifiers": []}, [index % 5 * 2.5, 0, index // 5 * 2.5])
            if not add_artifact(symbol):
                gap(relative, "ARTIFACT_LIMIT_SYMBOLS", omitted_at_least=entry["symbols"] - index)
                break
            file_interface["exports"].append({
                **deepcopy(definition), "symbol_ref": symbol_id, "pointer": pointer,
                "classification": "DECLARATION_CANDIDATE"})
            add_relation(_relation("declares-" + uuid.uuid5(namespace, file_id + symbol_id).hex,
                                   "declares", file_id, symbol_id, [_source(relative, sha, pointer)],
                                   {"classification": "STATIC_CANDIDATE", "observed_behavior": False}))
        statements = file_interface["imports"]
        file_interface["imports"] = []
        for statement in statements:
            pending_imports.append({**statement, "file": relative, "source_artifact_id": file_id,
                                    "source_sha256": sha, "source_module": module,
                                    "source_is_package": path.name == "__init__.py"})
    for item in pending_imports:
        module = item["module"]
        if item["level"]:
            package = item["source_module"].split(".") if item["source_is_package"] else item["source_module"].split(".")[:-1]
            if item["level"] > len(package) + 1:
                candidates_for_import = []
            else:
                base = package[:len(package) - item["level"] + 1]
                suffix = module.split(".") if module else [item["name"]]
                candidates_for_import = local_modules.get(".".join(base + suffix), [])
        else:
            candidates_for_import = local_modules.get(module, [])
        evidence = {**item, "resolution": "UNRESOLVED_RUNTIME",
                    "local_candidate_ids": candidates_for_import,
                    "reason": "LOCAL_STATIC_CANDIDATE" if len(candidates_for_import) == 1 else "AMBIGUOUS_OR_OUTSIDE_SCANNED_SCOPE"}
        report["unresolved_imports"].append(evidence)
        file_interfaces[item["source_artifact_id"]]["imports"].append(deepcopy(evidence))
        if len(candidates_for_import) == 1:
            target = candidates_for_import[0]
            identifier = "imports-" + uuid.uuid5(namespace, item["source_artifact_id"] + target + str(item["line"]) + str(item["name"])).hex
            add_relation(_relation(identifier, "imports", item["source_artifact_id"], target,
                                   [_source(item["file"], item["source_sha256"], "line:" + str(item["line"]))],
                                   evidence))
    existing_types = {item.get("id") for item in result["relation_types"] if isinstance(item, dict)}
    for kind, label in (("declares", "Deklaruje symbol"), ("imports", "Kandydat importu")):
        if kind not in existing_types:
            result["relation_types"].append({"id": kind, "label": label,
                                            "description": "Relacja statyczna; bez dowodu wykonania."})
    report["inventory_digest"] = _digest([{key: item[key] for key in ("path", "sha256", "bytes")} for item in report["files"]])
    report["scope_complete"] = not report["gaps"]
    report["source_files"] = len(report["files"])
    return {"project": result, "report": report}


def materialize(project, artifact_ids=None) -> dict[str, str]:
    """Return candidate ZIP entries in memory. Never write files or run code.

    Paths depend only on hashed stable IDs. Unknown fields, hypotheses,
    falsifiers and provenance remain in JSON without becoming executable text.
    """
    if not isinstance(project, dict) or not isinstance(project.get("artifacts"), list):
        raise ValueError("project must contain an artifacts array")
    artifacts = project["artifacts"]
    if len(artifacts) > MAX_ARTIFACTS:
        raise ValueError("too many artifacts")
    if any(not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"] for item in artifacts):
        raise ValueError("every artifact requires a nonempty string ID")
    by_id = {item["id"]: item for item in artifacts}
    if len(by_id) != len(artifacts):
        raise ValueError("duplicate artifact IDs")
    if artifact_ids is None:
        selected_ids = set(by_id)
    elif isinstance(artifact_ids, (list, tuple)) and all(isinstance(item, str) for item in artifact_ids):
        selected_ids = set(artifact_ids)
        if not selected_ids <= set(by_id):
            raise ValueError("unknown selected artifact ID")
    else:
        raise ValueError("artifact_ids must be an array of IDs or null")
    selected = [deepcopy(by_id[item]) for item in sorted(selected_ids)]
    # Keep the full project context, including relationships outside the selected
    # slice, as metadata; selection does not silently destroy dependency evidence.
    context = deepcopy(project)
    outputs = {"project.snapshot.json": _json(context) + "\n"}
    manifest = {"schema": "lion.polyhedral.materialization-candidate/v1", "status": "SOURCE_CANDIDATE_NOT_DEPLOYED",
                "project_id": project.get("project_id"), "project_revision": project.get("revision"),
                "selected_artifact_ids": sorted(selected_ids), "runtime_effect": "NONE", "authority_effect": "NONE",
                "source_files_written": False, "candidate_paths": [], "artifact_paths": {}}
    for artifact in selected:
        token = hashlib.sha256(artifact["id"].encode("utf-8")).hexdigest()
        folder = "artifacts/" + token
        path = folder + "/descriptor.json"
        descriptor = {"schema": "lion.polyhedral.artifact-candidate/v1", "status": "DESIGN_EXPORT_NOT_RUNTIME_INSTANCE",
                      "artifact": artifact, "runtime_effect": "NONE", "authority_effect": "NONE",
                      "source_bindings_verification": "PRESERVED_AS_DECLARED_NOT_REVERIFIED"}
        outputs[path] = _json(descriptor) + "\n"
        outputs[folder + "/NOTES.md"] = (
            "# Kandydat artefaktu\n\n"
            "Opis jest eksportem projektu. Nie wykonano kodu, migracji źródeł ani wdrożenia.\n\n"
            "Identyfikator i nazwa zapisane jako dane JSON:\n\n```json\n" +
            _json({"id": artifact["id"], "name": artifact.get("name", "")}) + "\n```\n\n"
            "Pełne pola rozszerzeń, hipotezy, falsyfikatory i pochodzenie zachowano w descriptor.json. "
            "Przed implementacją agent powinien odczytać źródła i ownerów, sprawdzić zależności "
            "oraz przygotować sprawdzalną deltę i testy.\n"
        )
        if artifact.get("kind") in {"component", "broker", "factory", "code", "model", "application", "candidate"}:
            # All user-controlled data is encoded as a Python string literal;
            # there are no imports, calls, generated identifiers or code bodies.
            outputs[folder + "/candidate.py"] = (
                "# Inert candidate metadata. No imports, IO, or execution entrypoint.\n"
                "# Implement only after source/owner/dependency review.\n"
                "ARTIFACT_ID = " + repr(artifact["id"]) + "\n"
                "DESCRIPTOR_PATH = 'descriptor.json'\n"
                "MATERIALIZATION_STATE = 'DESIGN_EXPORT_NOT_RUNTIME_INSTANCE'\n"
            )
        manifest["artifact_paths"][artifact["id"]] = path
    outputs["README.md"] = (
        "# LION — pakiet kandydata\n\n"
        "Pakiet zawiera opis projektu i wybranych artefaktów, notatki oraz opcjonalne inertne szkielety Python. "
        "Nie zmienia źródeł, nie wykonuje kodu i nie dowodzi wdrożenia. "
        "project.snapshot.json zachowuje pełny kontekst, relacje, hipotezy i metadata. "
        "manifest.json wskazuje wybrany zakres; descriptor.json zachowuje pola artefaktu.\n"
    )
    manifest["candidate_paths"] = sorted(outputs)
    manifest["file_sha256"] = {name: hashlib.sha256(content.encode("utf-8")).hexdigest() for name, content in outputs.items()}
    outputs["manifest.json"] = _json(manifest) + "\n"
    return outputs
