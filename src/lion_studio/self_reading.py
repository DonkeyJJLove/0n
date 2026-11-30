"""Read the modeler's own source as a versioned, bounded artifact projection.

This adapter parses source bytes; it never imports the inspected Python project.
Git commits and current working files are separate read modes. Static calls are
candidate edges, without runtime, provider, capability or authority bindings.
"""
from __future__ import annotations

import ast
from collections import defaultdict
from copy import deepcopy
import hashlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tokenize

from .importers import describe_file_interface
from .repositories import MAX_BLOB_BYTES, _git, _linked_directory, _protected, _root, index_repository

SCHEMA = "lion.self-reading/v1"
DESCRIPTOR_SCHEMA = "lion.self-model-descriptor/v1"
DEFAULT_DESCRIPTOR = "configs/self-model.json"
MAX_CALLS = 10000
MAX_PROJECT_RELATIONS = 1800
_GIT_HASH = re.compile(r"^[a-f0-9]{40,64}$")
_AXES = ("T", "S", "R", "E", "I", "F", "A", "P", "D")


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _relative(value):
    if not isinstance(value, str) or not value or "\\" in value or "\0" in value:
        raise ValueError("Descriptor paths require nonempty portable relative paths")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} or ":" in part for part in path.parts):
        raise ValueError("Descriptor paths must stay inside the source root")
    if path.as_posix() != value:
        raise ValueError("Descriptor paths must be normalized")
    return value


def validate_descriptor(value):
    """Validate declarations, never load Python refs as plugin specifications."""
    if not isinstance(value, dict) or value.get("schema") != DESCRIPTOR_SCHEMA:
        raise ValueError("Unknown self-model descriptor schema")
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as error:
        raise ValueError("Descriptor must be finite JSON") from error
    if len(encoded) > 256 * 1024:
        raise ValueError("Descriptor exceeds 256 KiB")
    for key in ("system_id", "name"):
        text = value.get(key)
        if not isinstance(text, str) or not text.strip() or len(text) > 256 or any(ord(c) < 32 for c in text):
            raise ValueError("Descriptor requires bounded system_id and name")
    prefixes = value.get("source_paths", [])
    if not isinstance(prefixes, list) or len(prefixes) > 100:
        raise ValueError("source_paths requires at most 100 paths")
    for path in prefixes:
        _relative(path)
    for key in ("entrypoints", "adapters", "layers"):
        records = value.get(key, [])
        if not isinstance(records, list) or len(records) > 100:
            raise ValueError(key + " requires at most 100 declarations")
        for record in records:
            if not isinstance(record, dict):
                raise ValueError(key + " declarations must be objects")
            if key == "entrypoints":
                _relative(record.get("path"))
                symbol = record.get("symbol", "")
                if not isinstance(symbol, str) or len(symbol) > 256:
                    raise ValueError("Entrypoint symbol must be bounded text")
            else:
                if not isinstance(record.get("id"), str) or not record["id"] or len(record["id"]) > 100:
                    raise ValueError(key + " requires bounded IDs")
                paths = record.get("paths", [])
                if not isinstance(paths, list) or len(paths) > 100:
                    raise ValueError(key + " paths must be a bounded array")
                for path in paths:
                    _relative(path)
    axes = value.get("semantic_axes", {})
    if not isinstance(axes, dict) or any(key not in _AXES for key in axes):
        raise ValueError("semantic_axes only accepts T/S/R/E/I/F/A/P/D")
    return deepcopy(value)


def _source_bytes(root, record):
    """Re-read exact indexed bytes. A changed source becomes a diagnostic."""
    source = record.get("source", {})
    expected = source.get("sha256")
    relative = source.get("path", "")
    if not isinstance(expected, str) or len(expected) != 64 or not relative or _protected(relative):
        raise ValueError("SOURCE_NOT_CONTENT_PINNED")
    _relative(relative)
    if source.get("identity") == "IMMUTABLE_GIT_TREE":
        blob = source.get("blob")
        if not isinstance(blob, str) or not _GIT_HASH.fullmatch(blob):
            raise ValueError("SOURCE_GIT_BLOB_MISSING")
        payload = _git(root, ["cat-file", "blob", blob], max_output=MAX_BLOB_BYTES + 1)
    else:
        path = root
        for part in PurePosixPath(relative).parts:
            path /= part
            if _linked_directory(path):
                raise ValueError("SOURCE_LINK_NOT_READ")
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_BLOB_BYTES:
            raise ValueError("SOURCE_FILE_NOT_BOUNDED")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                raise ValueError("SOURCE_CHANGED_DURING_READ")
            payload = stream.read(MAX_BLOB_BYTES + 1)
        after = path.lstat()
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
            raise ValueError("SOURCE_CHANGED_DURING_READ")
    if len(payload) > MAX_BLOB_BYTES or hashlib.sha256(payload).hexdigest() != expected:
        raise ValueError("SOURCE_DIGEST_CHANGED")
    return payload


def _descriptor_outside_index(root, relative, catalog):
    """Pin a known descriptor even when a small inventory budget omitted it."""
    _relative(relative)
    if _protected(relative):
        raise ValueError("Descriptor path is protected")
    basis = catalog.get("coverage", {}).get("source_basis")
    repository = next(iter(catalog.get("repositories", [])), {})
    if basis == "IMMUTABLE_GIT_TREE":
        commit = repository.get("commit")
        if not isinstance(commit, str) or not _GIT_HASH.fullmatch(commit):
            return None
        try:
            blob = _git(root, ["rev-parse", "--verify", "--end-of-options", commit + ":" + relative], max_output=256).decode("ascii").strip()
        except ValueError:
            return None
        if not _GIT_HASH.fullmatch(blob):
            raise ValueError("Descriptor has an invalid Git blob pin")
        payload = _git(root, ["cat-file", "blob", blob], max_output=256 * 1024 + 1)
        source = {"path": relative, "commit": commit, "tree": repository.get("tree"), "blob": blob,
            "identity": "IMMUTABLE_GIT_TREE", "status": "OBSERVED_GIT_BLOB_OUTSIDE_INDEX_BUDGET"}
    else:
        path = root
        for part in PurePosixPath(relative).parts:
            path /= part
            try:
                path.lstat()
            except FileNotFoundError:
                return None
            if _linked_directory(path):
                raise ValueError("Descriptor link or reparse point is not read")
        try:
            before = path.lstat()
        except FileNotFoundError:
            return None
        if not stat.S_ISREG(before.st_mode) or before.st_size > 256 * 1024:
            raise ValueError("Descriptor must be a regular file up to 256 KiB")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                raise ValueError("Descriptor changed during read")
            payload = stream.read(256 * 1024 + 1)
        after = path.lstat()
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
            raise ValueError("Descriptor changed during read")
        source = {"path": relative, "commit": None, "tree": None, "blob": None,
            "identity": "LOCAL_FILESYSTEM_SNAPSHOT", "status": "OBSERVED_LOCAL_DESCRIPTOR_OUTSIDE_INDEX_BUDGET"}
    if len(payload) > 256 * 1024:
        raise ValueError("Descriptor exceeds 256 KiB")
    source["sha256"] = hashlib.sha256(payload).hexdigest()
    return payload, source


def _path(record):
    return record.get("source", {}).get("path", record.get("path", ""))


def _module(path):
    name = path.removeprefix("src/").removesuffix(".py").replace("/", ".")
    return name.removesuffix(".__init__")


def _import_names(syntax, path):
    aliases = {}
    module = _module(path)
    package = module.split(".") if path.endswith("/__init__.py") else module.split(".")[:-1]
    for item in ast.walk(syntax):
        if isinstance(item, ast.Import):
            for alias in item.names:
                aliases[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(".")[0]
        elif isinstance(item, ast.ImportFrom):
            if item.level > len(package) + 1:
                continue
            prefix = package[:len(package) - item.level + 1] if item.level else []
            stem = ".".join(prefix + ([item.module] if item.module else []))
            for alias in item.names:
                if alias.name != "*":
                    aliases[alias.asname or alias.name] = ".".join(filter(None, (stem, alias.name)))
    return aliases


def _call_name(node):
    names = []
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        return ".".join([node.id, *reversed(names)])
    return None


def _static_calls(parsed, files, symbols):
    """Lexical candidate resolution, explicitly not Python name binding proof."""
    lookups = defaultdict(list)
    by_file = defaultdict(dict)
    by_declaration = {}
    ambiguous = set()
    for symbol in symbols:
        qualified = symbol.get("metadata", {}).get("qualified_name")
        if qualified:
            lookups[_module(_path(symbol)) + "." + qualified].append(symbol)
            if qualified in by_file[_path(symbol)]:
                ambiguous.add((_path(symbol), qualified))
            by_file[_path(symbol)][qualified] = symbol
            by_declaration[(_path(symbol), qualified, symbol["source"].get("line_start"))] = symbol
    calls, unresolved, seen = [], 0, 0
    for relative in sorted(parsed):
        syntax = parsed[relative]
        file = files[relative]
        aliases = _import_names(syntax, relative)
        stack = [(syntax, file, "")]
        while stack:
            item, owner, scope = stack.pop()
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                scope = scope + "." + item.name if scope else item.name
                owner = by_declaration.get((relative, scope, item.lineno), owner)
            stack.extend((child, owner, scope) for child in reversed(list(ast.iter_child_nodes(item))))
            if not isinstance(item, ast.Call):
                continue
            seen += 1
            expression = _call_name(item.func)
            matches, basis = [], None
            if expression:
                head, _, tail = expression.partition(".")
                if head in aliases:
                    absolute = aliases[head] + ("." + tail if tail else "")
                    matches = lookups.get(absolute, [])
                    basis = "IMPORTED_NAME_CANDIDATE"
                elif head in {"self", "cls"} and tail and "." in scope:
                    qualified = scope.rsplit(".", 1)[0] + "." + tail
                    matches = [by_file[relative][qualified]] if qualified in by_file[relative] and (relative, qualified) not in ambiguous else []
                    basis = "ENCLOSING_CLASS_ATTRIBUTE_CANDIDATE"
                else:
                    parts = scope.split(".") if scope else []
                    while True:
                        qualified = ".".join([*parts, expression])
                        if qualified in by_file[relative] and (relative, qualified) not in ambiguous:
                            matches = [by_file[relative][qualified]]
                            break
                        if not parts:
                            break
                        parts.pop()
                    basis = "LEXICAL_NAME_CANDIDATE"
            if len(matches) != 1:
                unresolved += 1
                continue
            target = matches[0]
            if len(calls) >= MAX_CALLS:
                continue
            calls.append({"id": "self-call:" + _digest([owner["id"], target["id"], item.lineno, item.col_offset])[:32],
                "kind": "calls_candidate", "source": owner["id"], "target": target["id"],
                "qualification": "STATIC_CALL_CANDIDATE_BINDING_UNVERIFIED",
                "source_ref": {**file["source"], "line_start": item.lineno,
                    "line_end": getattr(item, "end_lineno", item.lineno)},
                "metadata": {"expression": expression, "resolution_basis": basis,
                    "column_offset": item.col_offset,
                    "runtime_observed": False, "name_shadowing_excluded": False,
                    "receiver_type_proven": False}})
    return calls, {"calls_seen": seen, "calls_resolved_as_candidates": len(calls),
        "calls_unresolved_or_external": unresolved, "call_limit": MAX_CALLS,
        "calls_truncated": seen - unresolved > len(calls)}


def _stable_source(source):
    return {key: deepcopy(value) for key, value in source.items()
        if key not in {"observed_at", "local_path", "local_path_is_snapshot"}
        and not (key == "sha256" and value is None)}


def _matches(path, prefixes):
    return not prefixes or any(path == prefix or path.startswith(prefix + "/") for prefix in prefixes)


def _add_signature_ports(artifact, signature):
    primitive = {"str": "string", "int": "integer", "float": "number", "bool": "boolean",
        "dict": "object", "list": "array"}
    parameters = signature.get("parameters", [])
    ports = [{"id": "arg:" + entry["name"], "name": entry["name"], "direction": "in",
        "type": primitive.get(entry.get("annotation"), "any"), "unit": "", "parameter": "",
        "schema_ref": "", "capacity": 0,
        "metadata": {"qualification": "STATIC_SIGNATURE_NOT_RUNTIME_CALLABILITY",
            "python_kind": entry.get("kind"), "annotation": entry.get("annotation"),
            "has_default": entry.get("has_default", False)}}
        for entry in parameters if entry.get("name") not in {"self", "cls"}]
    aid = artifact["id"]
    artifact["tiles"].extend([
        {"id": aid + ":python-input", "face": "input", "role": "static_python_signature",
            "label": "Parametry Python", "description": "Deklaracja AST; bez bindingu providera.", "ports": ports},
        {"id": aid + ":python-output", "face": "output", "role": "static_python_signature",
            "label": "Wynik Python", "description": "Adnotacja nie dowodzi rzeczywistego typu wyniku.",
            "ports": [{"id": "return", "name": "return", "direction": "out",
                "type": primitive.get(signature.get("return_annotation", signature.get("returns")), "any"), "unit": "", "parameter": "",
                "schema_ref": "", "capacity": 0}]},
    ])
    artifact["metadata"]["signature_contract"] = deepcopy(signature)
    artifact["metadata"]["port_qualification"] = "STATIC_SIGNATURE_NOT_RUNTIME_CALLABILITY"


def default_self_descriptor():
    """Return the bundled declaration template, without selecting source roots."""
    path = Path(__file__).with_name("data") / "self_model_descriptor.json"
    with path.open("rb") as stream:
        data = stream.read(256 * 1024 + 1)
    if len(data) > 256 * 1024:
        raise ValueError("Bundled descriptor exceeds 256 KiB")
    return validate_descriptor(json.loads(data.decode("utf-8-sig")))


def default_source_root():
    """Locate an editable source project, otherwise expose the installed package root.

    A wheel's ``site-packages`` must reach the explicit not-configured branch
    rather than accidentally selecting its parent Python environment directory.
    """
    package = Path(__file__).resolve().parent
    if package.parent.name == "src" and (package.parent.parent / "run_studio.py").is_file():
        return package.parent.parent
    return package.parent


def read_self_model(root, *, descriptor=None, source_mode="filesystem", ref="HEAD",
                    max_files=2000, max_artifacts=300, include_catalog=False):
    """Reconstruct source-bound artifacts using the same core as other objects.

    ``descriptor`` is a declaration dict or a relative file path. Without one,
    configs/self-model.json is read from the selected source basis if present.
    Full catalogs and the bounded scene projection have separate coverage.
    """
    from .artifact_core import observe_value, project_from_readings

    if isinstance(max_artifacts, bool) or not isinstance(max_artifacts, int) or not 1 <= max_artifacts <= 450:
        raise ValueError("max_artifacts requires an integer from 1 to 450")
    if not isinstance(include_catalog, bool):
        raise ValueError("include_catalog requires a boolean")
    if type(root) not in {str, type(Path("."))}:
        raise ValueError("root requires a path string or a native pathlib Path")
    source_root = _root(str(root))
    if descriptor is None and (source_root / "lion_studio" / "self_reading.py").is_file() and not (
            (source_root / "run_studio.py").is_file() or (source_root / DEFAULT_DESCRIPTOR).is_file()):
        # The default Path(__file__).parents[2] is site-packages in a wheel.
        # Installed dependencies are not the user's editable PyCharm project.
        config = default_self_descriptor()
        coverage = {"catalog": {"status": "UNKNOWN", "complete": False,
            "source_basis": "SOURCE_ROOT_NOT_CONFIGURED"}, "matching_nodes": 0,
            "project_artifacts": 0, "scene_complete": False,
            "missing_identity_semantics": "NOT_OBSERVED_NOT_DELETION_PROOF"}
        return {"schema": SCHEMA, "status": "SOURCE_ROOT_NOT_CONFIGURED", "effect": "READ_ONLY",
            "runtime_observed": False, "code_executed": False,
            "readings": [],
            "project": project_from_readings([], project_id="self-project:" + _digest(config["system_id"])[:32], name=config["name"]),
            "descriptor": config, "descriptor_source": {"identity": "PACKAGE_TEMPLATE_DECLARATION"},
            "descriptor_digest": _digest(config), "source_vector": [], "coverage": coverage,
            "composition_root": {"status": "SOURCE_ROOT_NOT_CONFIGURED", "entrypoints": [], "call_edges": [],
                "runtime_call_graph": False, "adapters": [], "adapter_imports_performed": False},
            "diagnostics": ["SOURCE_ROOT_NOT_CONFIGURED: wskaż katalog źródłowy Studio z run_studio.py lub configs/self-model.json; instalacja wheel nie wybiera projektu PyCharm."]}
    catalog = index_repository(str(source_root), ref=ref, include_symbols=True,
        max_files=max_files, source_mode=source_mode)
    nodes = catalog["nodes"]
    node_map = {entry["id"]: entry for entry in nodes}
    files = {_path(entry): entry for entry in nodes if entry["kind"] == "file"}
    diagnostics = []
    if isinstance(descriptor, dict):
        config = validate_descriptor(descriptor)
        descriptor_source = {"identity": "CALLER_DECLARATION", "sha256": _digest(config)}
    else:
        descriptor_name = _relative(descriptor) if descriptor is not None else DEFAULT_DESCRIPTOR
        record = files.get(descriptor_name)
        if record is not None:
            data = _source_bytes(source_root, record)
            descriptor_source = deepcopy(record["source"])
        else:
            extra = _descriptor_outside_index(source_root, descriptor_name, catalog)
            if extra is not None:
                data, descriptor_source = extra
                diagnostics.append("DESCRIPTOR_READ_OUTSIDE_GENERAL_INDEX_FILE_BUDGET")
            else:
                data = None
        if data is not None:
            try:
                config = validate_descriptor(json.loads(data.decode("utf-8-sig")))
            except (ValueError, UnicodeError) as error:
                raise ValueError("Invalid self-model descriptor: " + str(error)) from error
        elif descriptor is not None:
            raise ValueError("Descriptor absent from the selected indexed source")
        else:
            config = {"schema": DESCRIPTOR_SCHEMA, "system_id": "local:" + _digest(str(source_root))[:24],
                "name": source_root.name, "source_paths": [], "entrypoints": [], "layers": [], "adapters": []}
            descriptor_source = {"identity": "GENERATED_DEFAULT_DECLARATION", "sha256": _digest(config)}
            diagnostics.append("NO_VERSIONED_DESCRIPTOR: generic bounded source projection")
    prefixes = config.get("source_paths", [])
    eligible = [entry for entry in nodes if not _path(entry) or _matches(_path(entry), prefixes)]
    wanted = {entry["id"] for entry in eligible}
    # Keep source containment intact, including ancestors of a selected prefix.
    for entry in eligible:
        parent = entry.get("parent_id")
        while parent in node_map and parent not in wanted:
            wanted.add(parent)
            parent = node_map[parent].get("parent_id")
    eligible = [entry for entry in nodes if entry["id"] in wanted]
    entry_paths = {entry["path"] for entry in config.get("entrypoints", [])}
    eligible.sort(key=lambda entry: (
        0 if entry.get("parent_id") is None else 1 if entry["kind"] in {"directory", "repository"} else
        2 if _path(entry) in entry_paths else 3 if entry["kind"] == "file" else 4,
        _path(entry), entry.get("source", {}).get("line_start") or 0, entry["id"]))
    # A selected callable never loses its parent to a scene budget cutoff.
    selected, selected_ids = [], set()
    def include(entry):
        chain, current = [], entry
        while current and current["id"] not in selected_ids:
            chain.append(current)
            current = node_map.get(current.get("parent_id"))
        if len(selected) + len(chain) > max_artifacts:
            return
        for item in reversed(chain):
            selected.append(item)
            selected_ids.add(item["id"])
    for entry in eligible:
        include(entry)

    parsed, interfaces = {}, {}
    for relative, record in sorted(files.items()):
        if not relative.endswith(".py") or not _matches(relative, prefixes) or record["source"].get("sha256") is None:
            continue
        try:
            data = _source_bytes(source_root, record)
            encoding = tokenize.detect_encoding(io.BytesIO(data).readline)[0]
            parsed[relative] = ast.parse(data.decode(encoding), filename=relative)
            interfaces[relative] = describe_file_interface(relative, data)
        except (ValueError, OSError, UnicodeError, SyntaxError, LookupError, RecursionError) as error:
            diagnostics.append("STATIC_SOURCE_NOT_READ: " + relative + ": " + type(error).__name__)
    symbols = [entry for entry in eligible if entry["kind"] in {"function", "method", "class"}]
    calls, call_coverage = _static_calls(parsed, files, symbols)
    source_relations = [entry for entry in catalog["relations"]
        if entry["source"] in wanted and entry["target"] in wanted]
    relations = source_relations + calls
    identity_groups = defaultdict(list)
    for entry in eligible:
        key = "self:" + config["system_id"] + ":" + _path(entry) + "#" + (
            entry.get("metadata", {}).get("qualified_name") or entry["kind"])
        identity_groups[key].append(entry)
    identities = {}
    for key, group in identity_groups.items():
        group.sort(key=lambda entry: (entry.get("source", {}).get("line_start") or 0, entry["id"]))
        for index, entry in enumerate(group):
            if entry["id"] in selected_ids:
                identities[entry["id"]] = key + (":declaration:" + str(index + 1) if len(group) > 1 else "")
    readings, signatures = [], {}
    for entry in selected:
        relative = _path(entry)
        metadata = deepcopy(entry.get("metadata", {}))
        metadata.pop("mtime_ns", None)
        # Existing source indexes are bounded; do not duplicate document payloads.
        value_source = _stable_source(entry.get("source", {}))
        for field in ("snapshot_digest", "commit", "tree", "url"):
            value_source.pop(field, None)
        value = {"id": identities[entry["id"]], "name": entry["name"], "kind": entry["kind"], "path": relative,
            "source": value_source, "semantic": deepcopy(entry.get("semantic", {})),
            "metadata": metadata}
        parent_identity = identities.get(entry.get("parent_id"))
        context = {"name": config["name"] if entry.get("parent_id") is None else entry["name"],
            "description": "Źródłowy odczyt struktury; nie obserwacja wykonania.",
            "sources": [_stable_source(entry.get("source", {}))], "parent_identity_ref": parent_identity}
        if config.get("semantic_axes"):
            context["semantic_axes"] = deepcopy(config["semantic_axes"])
        reading = observe_value(value, identities[entry["id"]], kind="catalog_node", context=context)
        readings.append(reading)
        qualified = metadata.get("qualified_name")
        exports = interfaces.get(relative, {}).get("exports", [])
        signature = next((export.get("signature") for export in exports if export.get("qualified_name") == qualified), None)
        if signature:
            signatures[identities[entry["id"]]] = signature
    project = project_from_readings(readings, project_id="self-project:" + _digest(config["system_id"])[:32],
        name=config["name"] + " · stały odczyt")
    artifacts = {artifact["metadata"]["artifact_core"]["identity_ref"]: artifact for artifact in project["artifacts"]}
    for entry in selected:
        artifact = artifacts[identities[entry["id"]]]
        artifact["metadata"].update(self_source={"path": _path(entry), "kind": entry["kind"],
            "qualified_name": entry.get("metadata", {}).get("qualified_name"),
            "catalog_node_id": entry["id"],
            "identity_basis": "EXPLICIT_SYSTEM_ID_PATH_QUALIFIED_NAME_OR_KIND_WITH_REDECLARATION_ORDINAL",
            "redefinition_identity_stable_under_reordering": False},
            self_model_layer_ids=[layer["id"] for layer in config.get("layers", [])
                if layer.get("paths") and _matches(_path(entry), layer["paths"])])
        if entry.get("parent_id") is None:
            artifact["kind"] = "application"
    for identity, signature in signatures.items():
        _add_signature_ports(artifacts[identity], signature)
    source_to_artifact = {source_id: artifacts[identity]["id"] for source_id, identity in identities.items()}
    mapped_relations = []
    for relation in relations:
        if relation["source"] not in source_to_artifact or relation["target"] not in source_to_artifact:
            continue
        mapped_relations.append({"id": "self-relation:" + _digest([relation["kind"], identities[relation["source"]],
            identities[relation["target"]], relation.get("source_ref", {}).get("line_start"),
            relation.get("metadata", {}).get("column_offset")])[:32],
            "name": relation["kind"], "kind": relation["kind"],
            "source": {"artifact_id": source_to_artifact[relation["source"]]},
            "target": {"artifact_id": source_to_artifact[relation["target"]]},
            "source_revision": 1, "target_revision": 1,
            "sources": [_stable_source(relation.get("source_ref", {}))],
            "metadata": {**deepcopy(relation.get("metadata", {})), "runtime_observed": False,
                "qualification": relation.get("qualification", "STATIC_CANDIDATE"), "executable": False}})
    unique_relations = {entry["id"]: entry for entry in mapped_relations}
    project["relations"] = list(unique_relations.values())[:MAX_PROJECT_RELATIONS]
    project["relation_types"] += [{"id": kind, "label": kind, "description": "Statyczny kandydat relacji źródłowej."}
        for kind in sorted({entry["kind"] for entry in project["relations"]})
        if kind not in {entry["id"] for entry in project["relation_types"]}]
    siblings = defaultdict(list)
    for artifact in project["artifacts"]:
        siblings[artifact.get("parent_id")].append(artifact)
    for group in siblings.values():
        for index, artifact in enumerate(group):
            angle = 2 * math.pi * index / max(len(group), 1)
            radius = max(5.0, len(group) * 0.65)
            artifact["position"] = [round(radius * math.cos(angle), 4), round(radius * math.sin(angle), 4), 0] if len(group) > 1 else [0, 0, 0]
    root_artifact = next((entry for entry in project["artifacts"] if entry.get("parent_id") is None), None)
    entries = []
    for declaration in config.get("entrypoints", []):
        match = next((entry for entry in eligible if _path(entry) == declaration["path"] and
            (entry["kind"] == "file" if not declaration.get("symbol") else
             entry.get("metadata", {}).get("qualified_name") == declaration["symbol"])), None)
        entries.append({**deepcopy(declaration), "status": "SOURCE_OBSERVED" if match else "MISSING_OR_OMITTED",
            "catalog_node_id": match["id"] if match else None,
            "artifact_id": source_to_artifact.get(match["id"]) if match else None,
            "source": _stable_source(match["source"]) if match else None})
    source_vector = [{key: deepcopy(repo.get(key)) for key in ("id", "name", "source_basis", "commit", "tree",
        "head", "selected_ref", "snapshot_digest", "worktree")} for repo in catalog["repositories"]]
    coverage = {"catalog": deepcopy(catalog["coverage"]), "matching_nodes": len(eligible),
        "project_artifacts": len(selected), "omitted_from_scene": len(eligible) - len(selected),
        "scene_complete": len(eligible) == len(selected), "project_relation_limit": MAX_PROJECT_RELATIONS,
        "matching_relations": len(relations), "project_relations": len(project["relations"]),
        "omitted_relations_by_scene": len(relations) - len(mapped_relations),
        "omitted_relations_by_limit": len(unique_relations) - len(project["relations"]),
        "missing_identity_semantics": "NOT_OBSERVED_IN_THIS_BOUNDED_READING_NOT_DELETION_PROOF",
        "static_python_files_parsed": len(parsed), **call_coverage}
    project["metadata"].update(template="self_reading", self_reading={"schema": SCHEMA,
        "descriptor_digest": _digest(config), "catalog_id": catalog["catalog_id"],
        "source_mode": source_mode, "runtime_observed": False, "coverage": deepcopy(coverage)},
        source_vector=deepcopy(source_vector), initial_scope=root_artifact["id"] if root_artifact else None,
        initial_selection=root_artifact["id"] if root_artifact else None,
        architecture_layers=deepcopy(config.get("layers", [])))
    result = {"schema": SCHEMA, "status": "SOURCE_PROJECTION_READY" if selected else "SOURCE_UNAVAILABLE",
        "effect": "READ_ONLY", "runtime_observed": False, "code_executed": False,
        "readings": [reading.to_dict() for reading in readings],
        "project": project, "descriptor": config, "descriptor_source": descriptor_source,
        "descriptor_digest": _digest(config), "source_vector": source_vector,
        "composition_root": {"status": "STATIC_DECLARATION_AND_CANDIDATES", "entrypoints": entries,
            "call_edges": calls, "runtime_call_graph": False,
            "adapters": deepcopy(config.get("adapters", [])), "adapter_imports_performed": False},
        "coverage": coverage, "diagnostics": diagnostics}
    if include_catalog:
        result["catalog"] = catalog
    return result
