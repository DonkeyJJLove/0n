"""Static source reading -> navigable v2 artifacts; no filesystem or imports.

The model describes supplied, SHA-pinned UTF-8 bytes. Signature/default/decorator
expressions are data and are never evaluated. A lexical call candidate is not a
runtime call graph. Imported paths and other-file impact have no byte evidence
unless supplied independently, and therefore remain explicit candidates.
"""
from __future__ import annotations

import ast
from collections import Counter
from copy import deepcopy
import hashlib
import json
import math
from pathlib import PurePosixPath
import re

from .model import FACES, normalize_workspace

SCHEMA = "lion.source-model/v1"
QUALIFICATION = "STATIC_SOURCE_PROJECTION_NOT_RUNTIME_CALL_GRAPH"
MAX_BYTES, MAX_NODES, MAX_EDGES, MAX_DECLARATIONS = 1024 * 1024, 450, 2000, 180
MAX_TEXT = 12000


def _sha(value):
    return hashlib.sha256(value).hexdigest()


def _identifier(*parts):
    return "source-model:" + _sha(json.dumps(parts, ensure_ascii=False,
        separators=(",", ":")).encode("utf-8"))[:32]


def _path(value):
    return isinstance(value, str) and bool(value) and "\\" not in value and ":" not in value \
        and "\0" not in value and not value.startswith("/") \
        and all(part not in ("", ".", "..") for part in value.split("/"))


def _segment(text, item):
    return (ast.get_source_segment(text, item) or "")[:MAX_TEXT] if item is not None else None


def _annotation_type(annotation):
    if not annotation:
        return "any"
    base = annotation.split("[", 1)[0].strip()
    return {"int": "integer", "float": "number", "str": "string", "bool": "boolean",
            "list": "array", "List": "array", "dict": "object", "Dict": "object"}.get(base, "any")


def _literal(item, expected_type):
    # Preserve only an actual literal of the declared primitive type. A default
    # factory or expression is recorded in signature metadata, not evaluated.
    if not isinstance(item, ast.Constant):
        return None
    value = item.value
    if value is None or type(value) not in (str, int, float, bool):
        return None
    if type(value) is float and not math.isfinite(value):
        return None
    compatible = {"integer": type(value) is int, "number": type(value) in (int, float),
                  "string": type(value) is str, "boolean": type(value) is bool,
                  "any": True}.get(expected_type, False)
    return value if compatible else None


def _signature(text, item):
    if isinstance(item, ast.ClassDef):
        return None
    positional = list(item.args.posonlyargs) + list(item.args.args)
    defaults = [None] * (len(positional) - len(item.args.defaults)) + list(item.args.defaults)
    parameters, values = [], {}
    def add(argument, kind, default=None):
        annotation = _segment(text, argument.annotation)
        parameters.append({"name": argument.arg, "kind": kind, "annotation": annotation,
                           "default": _segment(text, default), "has_default": default is not None})
        typ = _annotation_type(annotation)
        values[argument.arg] = {"type": typ, "value": _literal(default, typ), "unit": "",
            "description": "Statyczna deklaracja parametru; null oznacza brak odczytanej wartości.",
            "origin": "SOURCE_LITERAL" if _literal(default, typ) is not None else "UNKNOWN",
            "annotation": annotation, "default_expression": _segment(text, default)}
    for index, (argument, default) in enumerate(zip(positional, defaults)):
        add(argument, "POSITIONAL_ONLY" if index < len(item.args.posonlyargs) else "POSITIONAL_OR_KEYWORD", default)
    if item.args.vararg:
        add(item.args.vararg, "VAR_POSITIONAL")
    for argument, default in zip(item.args.kwonlyargs, item.args.kw_defaults):
        add(argument, "KEYWORD_ONLY", default)
    if item.args.kwarg:
        add(item.args.kwarg, "VAR_KEYWORD")
    return {"async": isinstance(item, ast.AsyncFunctionDef), "parameters": parameters,
            "return_annotation": _segment(text, item.returns),
            "decorators": [_segment(text, dec) for dec in item.decorator_list],
            "type_parameters": [_segment(text, entry) for entry in getattr(item, "type_params", [])]}, values


def _definitions(tree, text):
    result, pending = [], [(tree, None, "", None)]
    while pending:
        item, parent, qualified, parent_kind = pending.pop()
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = qualified + "." + item.name if qualified else item.name
            kind = "class" if isinstance(item, ast.ClassDef) else "method" if parent_kind == "class" else "function"
            record = {"name": item.name, "qualified_name": name, "kind": kind,
                "line": item.lineno, "start_line": min([item.lineno] + [dec.lineno for dec in item.decorator_list]),
                "end_line": item.end_lineno, "node": item, "parent": parent,
                "signature": _signature(text, item) if not isinstance(item, ast.ClassDef) else (None, {}),
                "decorators": [_segment(text, dec) for dec in item.decorator_list]}
            result.append(record)
            parent, qualified, parent_kind = record, name, kind
        pending.extend((child, parent, qualified, parent_kind) for child in reversed(list(ast.iter_child_nodes(item))))
    return sorted(result, key=lambda row: (row["line"], row["qualified_name"]))


def _headings(text):
    result, stack, fence = [], [], None
    lines = text.splitlines()
    for line_number, line in enumerate(lines, 1):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            run = marker.group(1)
            if fence is None:
                fence = (run[0], len(run))
            elif run[0] == fence[0] and len(run) >= fence[1] and not line[marker.end():].strip():
                fence = None
            continue
        if fence:
            continue
        match = re.match(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if not match:
            continue
        level, name = len(match.group(1)), match.group(2)
        while stack and stack[-1]["level"] >= level:
            stack.pop()
        record = {"name": name, "qualified_name": " / ".join([entry["name"] for entry in stack] + [name]),
            "kind": "section", "level": level, "parent": stack[-1] if stack else None,
            "line": line_number, "start_line": line_number}
        result.append(record)
        stack.append(record)
    for index, record in enumerate(result):
        record["end_line"] = next((entry["line"] - 1 for entry in result[index + 1:]
                                    if entry["level"] <= record["level"]), len(lines))
    return result


def _nondeclaration_bindings(node):
    """Names that prevent promotion of a same-name declaration to a call target.

    Python binds a function-local assignment for its whole scope. Nested bodies
    are separate scopes. Imports are handled as namespace candidates elsewhere.
    A conservative unresolved result is preferable to inventing a global call.
    """
    names = set()
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        arguments = node.args
        names.update(arg.arg for arg in [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs])
        if arguments.vararg:
            names.add(arguments.vararg.arg)
        if arguments.kwarg:
            names.add(arguments.kwarg.arg)
    pending = list(getattr(node, "body", [])) if not isinstance(node, ast.Lambda) else [node.body]
    while pending:
        item = pending.pop()
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(item, ast.Name) and isinstance(item.ctx, ast.Store):
            names.add(item.id)
        if isinstance(item, ast.ExceptHandler) and isinstance(item.name, str):
            names.add(item.name)
        if isinstance(item, (ast.Global, ast.Nonlocal)):
            names.update(item.names)
        pending.extend(ast.iter_child_nodes(item))
    return names


def project_source_reading(reading, source_root, symbol=None):
    """Project one SourceWorkspace.analyze result; never open source_root.

    source_root is an identity namespace only. symbol is an exact
    {qualified_name, line} locator from this same reading. Fragment artifacts
    carry source_workspace.fragment=True, deletable=False: deleting a fragment
    must never fall back to deleting its containing file.
    """
    if not isinstance(reading, dict) or reading.get("kind", "file") != "file" \
            or not _path(reading.get("path")) or not isinstance(reading.get("text"), str):
        raise ValueError("Projekcja wymaga tekstowego odczytu pliku i względnej ścieżki POSIX.")
    if not isinstance(source_root, (str, PurePosixPath)) and not hasattr(source_root, "__fspath__"):
        raise ValueError("source_root musi identyfikować skonfigurowany katalog źródeł.")
    namespace = str(source_root)
    if not namespace or "\0" in namespace:
        raise ValueError("Brak przestrzeni tożsamości źródeł.")
    path, raw_text = reading["path"], reading["text"]
    data = raw_text.encode("utf-8")
    if len(data) > MAX_BYTES:
        raise ValueError("Projekcja przyjmuje do 1 MiB tekstu UTF-8.")
    digest = _sha(data)
    if reading.get("sha256") != digest:
        raise ValueError("SOURCE_READING_SHA256_MISMATCH")
    if symbol is not None and (not isinstance(symbol, dict) or not isinstance(symbol.get("qualified_name"), str)
                               or type(symbol.get("line")) is not int):
        raise ValueError("Symbol wymaga qualified_name oraz numeru line z tego odczytu.")
    text, lines = raw_text.lstrip("\ufeff"), raw_text.lstrip("\ufeff").splitlines()
    nodes, edges, omitted, diagnostics = [], [], Counter(), deepcopy(reading.get("diagnostics", []))
    by_id, edge_ids, call_targets = {}, set(), {}
    root_id = _identifier(namespace, path, "file")

    def source(line=None, end=None, *, relative=path, sha=digest, pointer=""):
        result = {"path": relative, "sha256": sha, "repo": "", "ref": "LOCAL_SOURCE_SHA256:" + sha if sha else "UNREAD_SOURCE_CANDIDATE",
                  "status": "SOURCE_SNAPSHOT" if sha else "STATIC_REFERENCE_CANDIDATE", "pointer": pointer}
        if line is not None:
            result.update(line_start=line, line_end=end or line)
        return result

    def add(identifier, name, kind, parent, description="", *, location=None, sources=None, fragment=False, **metadata):
        if identifier in by_id:
            return by_id[identifier]
        if len(nodes) >= MAX_NODES:
            omitted[kind] += 1
            return None
        location = deepcopy(location or {"path": path, "sha256": digest, "kind": kind})
        node = {"id": identifier, "name": str(name)[:500] or kind, "kind": kind,
            "revision": 1, "parent_id": parent, "position": [0, 0, 0], "size": 1,
            "description": description[:MAX_TEXT], "owner_ref": "", "parameters": {},
            "sources": deepcopy(sources if sources is not None else [source(location.get("line"), location.get("end_line"))]),
            "axes": {"evidence": "SOURCE_SNAPSHOT", "materialization": "SOURCE_DESCRIPTOR", "currentness": "PINNED_BYTES_ONLY",
                     "plane": "INF", "detail": "L2", "temporal": "PRESENT", "domain": "source-model"},
            "metadata": {"self_source": location, "source_workspace": {"schema": SCHEMA, "source_root": namespace,
                "path": location.get("path", path), "sha256": location.get("sha256", ""), "fragment": fragment,
                "deletable": not fragment and kind in ("file", "function", "method", "class", "section")},
                "qualification": QUALIFICATION, "runtime_observed": False, **metadata},
            "tiles": [{"id": identifier + ":" + face, "face": face, "role": "source_projection",
                "label": face, "description": "Statyczny opis; bez uprawnień wykonawczych.", "ports": []} for face in FACES]}
        nodes.append(node)
        by_id[identifier] = node
        return node

    def link(kind, origin, target, line=None, **metadata):
        if origin not in by_id or target not in by_id:
            omitted["relation_missing_node"] += 1
            return
        identifier = _identifier(kind, origin, target, line, metadata)
        if identifier in edge_ids:
            return
        if len(edges) >= MAX_EDGES:
            omitted["relations"] += 1
            return
        edge_ids.add(identifier)
        edges.append({"id": identifier, "name": kind, "kind": kind,
            "source": {"artifact_id": origin}, "target": {"artifact_id": target},
            "source_revision": 1, "target_revision": 1, "contract_ref": "", "description": "Statyczna relacja źródłowa; nie dowód wykonania.",
            "group_id": None, "polarity": "positive", "modality": "declared", "critical": False,
            "axes": {"evidence": "STATIC_CANDIDATE", "materialization": "SOURCE_DESCRIPTOR", "currentness": "PINNED_BYTES_ONLY"},
            "bindings": [], "gate": {"op": "literal", "value": False}, "sources": [source(line)],
            "metadata": {"qualification": "STATIC_CANDIDATE", "runtime_effect": "NONE", **metadata}})

    add(root_id, PurePosixPath(path).name, "file", None, "Źródłowy plik rozłożony statycznie na deklaracje, kontrakty i zależności.",
        location={"path": path, "sha256": digest, "kind": "file", "line": 1, "end_line": max(1, len(lines))})
    tree, declarations = None, []
    if path.casefold().endswith(".py"):
        try:
            tree = ast.parse(text, filename=path)
            declarations = _definitions(tree, text)
        except (SyntaxError, ValueError, RecursionError) as error:
            diagnostics.append({"kind": "PYTHON_STATIC_PARSE_FAILED", "error_type": type(error).__name__, "line": getattr(error, "lineno", None)})
    elif path.casefold().endswith((".md", ".markdown")):
        declarations = _headings(text)
    occurrence = Counter()
    for record in declarations:
        record["occurrence"] = occurrence[record["qualified_name"]]
        occurrence[record["qualified_name"]] += 1
    selected = None
    if symbol is not None:
        matches = [row for row in declarations if row["qualified_name"] == symbol["qualified_name"] and row["line"] == symbol["line"]]
        if len(matches) != 1:
            raise ValueError("SOURCE_SYMBOL_NOT_UNIQUELY_PRESENT_IN_PINNED_READING")
        selected = matches[0]
    # Prioritize the selected declaration and its ancestor chain before a large
    # file consumes the finite view. Each emitted parent is included first.
    priority = []
    def ancestors(record):
        if record.get("parent"):
            ancestors(record["parent"])
        if id(record) not in {id(item) for item in priority}:
            priority.append(record)
    if selected:
        ancestors(selected)
    for record in declarations:
        ancestors(record)
    retained = priority[:MAX_DECLARATIONS]
    omitted["declarations"] += max(0, len(priority) - len(retained))
    declaration_ids = {}
    for record in retained:
        # Location and SHA pin the version; identity survives insertion of a
        # comment above a uniquely qualified declaration. Repeated definitions
        # of the same qualified name are distinguished by source-order ordinal.
        identifier = _identifier(namespace, path, "symbol", record["qualified_name"], record["occurrence"])
        parent = declaration_ids.get(id(record.get("parent")), root_id)
        declaration_ids[id(record)] = identifier
        location = {"path": path, "sha256": digest, "kind": record["kind"],
            **{key: record[key] for key in ("qualified_name", "line", "start_line", "end_line")}}
        node = add(identifier, record["name"], record["kind"], parent,
            "Deklaracja leksykalna z przypiętego pliku; analiza nie wykonuje jej ciała.", location=location,
            qualified_name=record["qualified_name"], decorators=record.get("decorators", []),
            identity_basis={"path": path, "qualified_name": record["qualified_name"], "occurrence": record["occurrence"]},
            sources=[source(record["start_line"], record["end_line"], pointer="symbol:" + record["qualified_name"])])
        link("contains_declaration", parent, identifier, record["line"])
        if node and record["kind"] != "section":
            signature, parameters = record["signature"]
            node["metadata"]["signature"] = deepcopy(signature)
            node["parameters"] = deepcopy(parameters)
            for tile in node["tiles"]:
                if tile["face"] == "input":
                    tile["ports"] = [{"id": name, "name": name, "direction": "in", "type": param["type"],
                        "unit": "", "parameter": name, "capacity": 0} for name, param in parameters.items()]
                elif tile["face"] == "output" and signature:
                    tile["ports"] = [{"id": "return", "name": "return", "direction": "out", "type": _annotation_type(signature["return_annotation"]),
                                      "unit": "", "parameter": "", "capacity": 0}]
    selected_id = declaration_ids.get(id(selected)) if selected else None
    detail_order = ([selected] if selected else []) + [row for row in retained if row is not selected]
    for record in detail_order:
        parent = declaration_ids[id(record)]
        if record["kind"] != "section":
            signature, _ = record["signature"]
            contract = add(_identifier(parent, "signature"), "Kontrakt sygnatury · " + record["name"], "contract", parent,
                json.dumps(signature, ensure_ascii=False, indent=2) if signature else "Deklaracja klasy: " + ", ".join(_segment(text, base) or "" for base in record["node"].bases),
                fragment=True, signature=deepcopy(signature), executable_contract=False)
            if contract:
                link("describes", contract["id"], parent, record["line"], contract_kind="STATIC_SIGNATURE")
            doc = ast.get_docstring(record["node"], clean=False)
            if doc:
                document = add(_identifier(parent, "docstring"), "Dokumentacja · " + record["name"], "document", parent,
                    doc, fragment=True, documentation_kind="PYTHON_DOCSTRING")
                if document:
                    link("describes", document["id"], parent, record["line"])
            body = record["node"].body
            start = body[0].lineno if body else record["line"]
            excerpt = "\n".join(lines[start - 1:record["end_line"]])
            counts = Counter(type(item).__name__ for statement in body for item in ast.walk(statement))
            add(_identifier(parent, "body"), "Ciało · " + record["name"], "code_fragment", parent, excerpt,
                fragment=True, body_range={"line_start": start, "line_end": record["end_line"]},
                operation_counts=dict(sorted(counts.items())), text_truncated=len(excerpt) > MAX_TEXT)
        else:
            excerpt = "\n".join(lines[record["line"]:record["end_line"]])
            add(_identifier(parent, "section-body"), "Treść · " + record["name"], "document_fragment", parent,
                excerpt, fragment=True, text_truncated=len(excerpt) > MAX_TEXT)

    def owner_at(line):
        candidates = [row for row in retained if row["kind"] != "section" and row["line"] <= line <= row["end_line"]]
        return min(candidates, key=lambda row: (row["end_line"] - row["line"], -row["line"])) if candidates else None

    imports, calls, calls_total, imports_total = [], [], 0, 0
    if tree is not None:
        for item in ast.walk(tree):
            if isinstance(item, ast.Import):
                imports_total += len(item.names)
                imports.extend({"module": alias.name, "name": None, "alias": alias.asname, "line": item.lineno, "level": 0}
                               for alias in item.names[:max(0, 2048 - len(imports))])
            elif isinstance(item, ast.ImportFrom):
                imports_total += len(item.names)
                imports.extend({"module": item.module or "", "name": alias.name, "alias": alias.asname, "line": item.lineno, "level": item.level}
                               for alias in item.names[:max(0, 2048 - len(imports))])
            elif isinstance(item, ast.Call):
                calls_total += 1
                if len(calls) < 2048:
                    calls.append({"target": _segment(text, item.func) or "UNKNOWN", "line": item.lineno,
                                  "arguments": [_segment(text, arg) for arg in item.args[:128]],
                                  "keywords": [{"name": arg.arg, "expression": _segment(text, arg.value)} for arg in item.keywords[:128]],
                                  "argument_expressions_truncated": len(item.args) > 128 or len(item.keywords) > 128})
    imported = {}
    for item in sorted(imports, key=lambda row: (row["line"], row["module"], row["name"] or ""))[:250]:
        module, name = item["module"], item["name"]
        label = "." * item["level"] + module + ("." + name if name else "")
        identifier = _identifier(namespace, path, "import", label)
        parent_parts = list(PurePosixPath(path).parent.parts)
        prefix = parent_parts[:max(0, len(parent_parts) - item["level"] + 1)] if item["level"] else []
        candidate_parts = prefix + module.split(".") if module else prefix
        candidate = "/".join(candidate_parts) + ".py" if candidate_parts else None
        record = add(identifier, "Import · " + label, "namespace_reference", root_id,
            "Kandydat importu. Ścieżka i istnienie celu nie zostały odczytane przez tę projekcję.",
            fragment=True, import_declaration=deepcopy(item), candidate_path=candidate,
            resolution="UNRESOLVED_IMPORT_TARGET", sources=[source(item["line"])])
        if record:
            imported[item["alias"] or name or module.split(".")[0]] = record["id"]
            owner = owner_at(item["line"])
            link("imports", declaration_ids.get(id(owner), root_id), record["id"], item["line"])
    omitted["imports"] += max(0, imports_total - 250)

    # A call-site child preserves the supplied argument expressions separately
    # from the callee candidate and the enclosing function's input contract.
    calls.sort(key=lambda item: (0 if selected and selected["line"] <= item["line"] <= selected["end_line"] else 1,
                                 item["line"], item["target"]))
    bindings = {id(record): _nondeclaration_bindings(record["node"]) for record in retained if "node" in record}
    module_bindings = _nondeclaration_bindings(tree) if tree is not None else set()
    for index, call in enumerate(calls[:250]):
        owner = owner_at(call["line"])
        owner_id = declaration_ids.get(id(owner), root_id)
        call_id = _identifier(owner_id, "call-site", call["line"], index, call["target"])
        call_node = add(call_id, "Wywołanie · " + call["target"], "call_site", owner_id,
            "Statyczne miejsce wywołania; wybór obiektu runtime i efekty są nieznane.",
            fragment=True, call_expression=deepcopy(call))
        if not call_node:
            continue
        target = call["target"]
        bare = target.isidentifier()
        member = target.split(".", 1)[1] if target.startswith(("self.", "cls.")) and target.count(".") == 1 else None
        simple = target if bare else member
        candidates = []
        binding_blocked = False
        if simple:
            lineage, ancestor = [], owner
            while ancestor:
                lineage.append(ancestor)
                ancestor = ancestor.get("parent")
            if member:
                nearest_class = next((record for record in lineage if record["kind"] == "class"), None)
                scopes = [nearest_class["qualified_name"]] if nearest_class else []
            else:
                # A bare name inside a method does not resolve through its class
                # namespace. Function closures and then module scope do apply.
                scopes = [record["qualified_name"] for record in lineage if record["kind"] != "class"] + [""]
            for scope in scopes:
                scope_record = next((record for record in lineage if record["qualified_name"] == scope), None)
                if bare and simple in (bindings.get(id(scope_record), set()) if scope_record else module_bindings):
                    binding_blocked = True
                    break
                candidates = [record for record in retained if record["name"] == simple and
                    (record["qualified_name"].rsplit(".", 1)[0] if "." in record["qualified_name"] else "") == scope]
                if candidates:
                    break
        # Shadowing is not resolved into an invented exact call. A unique
        # lexical declaration is still a STATIC_CANDIDATE, never execution.
        if len(candidates) == 1:
            target_id = declaration_ids[id(candidates[0])]
            resolution = "UNIQUE_LEXICAL_DECLARATION_CANDIDATE"
        else:
            target_id = None if binding_blocked else imported.get(target.split(".", 1)[0])
            resolution = "PARAMETER_OR_LOCAL_BINDING_UNRESOLVED" if binding_blocked else "IMPORTED_NAMESPACE_CANDIDATE" if target_id else "UNRESOLVED_DYNAMIC_OR_EXTERNAL"
            if not target_id:
                target_id = call_targets.get(target)
                if not target_id:
                    target_id = _identifier(namespace, path, "unresolved-target", target)
                    target_node = add(target_id, "Cel · " + target, "namespace_reference", root_id,
                        "Nierozwiązany statyczny cel wywołania; brak dowodu o implementacji i runtime.",
                        fragment=True, resolution=resolution)
                    if target_node:
                        call_targets[target] = target_id
        link("contains_call", owner_id, call_id, call["line"])
        link("calls", call_id, target_id, call["line"], resolution=resolution, caller_artifact_id=owner_id)
        link("calls_candidate", owner_id, target_id, call["line"], resolution=resolution)
    omitted["calls"] += max(0, calls_total - 250)
    if tree is not None:
        module_doc = ast.get_docstring(tree, clean=False)
        if module_doc:
            document = add(_identifier(root_id, "module-docstring"), "Dokumentacja modułu", "document", root_id,
                module_doc, fragment=True, documentation_kind="PYTHON_DOCSTRING")
            if document:
                link("describes", document["id"], root_id, 1)
    if not declarations or tree is None and not path.casefold().endswith((".md", ".markdown")):
        add(_identifier(root_id, "content"), "Treść pliku", "document_fragment", root_id, text,
            fragment=True, parser="PYTHON_PARSE_FAILED" if path.endswith(".py") else "TEXT_ONLY_NO_LANGUAGE_PARSER",
            text_truncated=len(text) > MAX_TEXT)
    impact = reading.get("impact", {})
    impact = impact if isinstance(impact, dict) else {}
    items = impact.get("items", [])
    items = items if isinstance(items, list) else []
    for item in items[:200]:
        if not isinstance(item, dict) or not _path(item.get("path")):
            diagnostics.append({"kind": "INVALID_IMPACT_ITEM_IGNORED"})
            continue
        line = item.get("line") if type(item.get("line")) is int and item["line"] > 0 else None
        identifier = _identifier(namespace, "impact-file", item["path"])
        caller = add(identifier, item["path"], "file_reference", root_id,
            "Inny plik wskazany przez ograniczony skan wpływu; jego bajty nie są częścią tego odczytu.",
            location={"path": item["path"], "sha256": "", "kind": "file_reference", "line": line},
            sources=[source(line, relative=item["path"], sha="")], fragment=True,
            resolution="UNREAD_IMPACT_CANDIDATE")
        if caller:
            kind = "calls_to" if item.get("kind") == "CALL_CANDIDATE" else "imports" if item.get("kind") == "IMPORT_CANDIDATE" else "describes" if "DOCUMENT" in str(item.get("kind", "")) else "uses"
            edge_count = len(edges)
            link(kind, identifier, selected_id or root_id, line, impact_reference=item.get("reference", ""),
                 impact_qualification="STATIC_CANDIDATE", source_file=item["path"])
            if len(edges) > edge_count:
                edges[-1]["sources"] = [source(line, relative=item["path"], sha="")]
    omitted["impact"] += max(0, len(items) - 200)
    coverage = {"source_path": path, "source_sha256": digest, "source_bytes": len(data),
        "declarations_total": len(declarations), "declarations_in_view": len(retained),
        "calls_total": calls_total, "imports_total": imports_total, "nodes": len(nodes), "relations": len(edges),
        "limits": {"nodes": MAX_NODES, "relations": MAX_EDGES, "declarations": MAX_DECLARATIONS},
        "omitted": {key: value for key, value in sorted(omitted.items()) if value},
        "truncated": any(omitted.values()) or bool((impact.get("coverage") or {}).get("truncated")),
        "impact": deepcopy(impact.get("coverage", {})), "diagnostics": diagnostics,
        "source_root_opened": False, "source_code_executed": False,
        "call_graph_complete": False, "import_paths_verified": False}
    model = normalize_workspace({"schema": "lion.polyhedral.studio/v2",
        "project_id": _identifier(namespace, path, "project", {"qualified_name": selected["qualified_name"],
            "occurrence": selected["occurrence"]} if selected else None), "revision": 0,
        "name": path + (" · " + symbol["qualified_name"] if symbol else " · wnętrze źródła"),
        "artifacts": nodes, "relations": edges, "groups": [],
        "relation_types": [{"id": kind, "label": kind, "description": "Statyczna relacja źródłowa; bramka FALSE, bez wykonania."}
                           for kind in sorted({record["kind"] for record in edges})],
        "metadata": {"initial_scope": selected_id or root_id, "initial_selection": selected_id or root_id,
            "source_model": {"schema": SCHEMA, "source_root": namespace, "path": path,
                "sha256": digest, "symbol": deepcopy(symbol), "qualification": QUALIFICATION,
                "coverage": coverage, "runtime_effect": "NONE"}, "runtime_effect": "NONE", "authority_effect": "NONE"}})
    return {"project": model, "coverage": coverage, "qualification": QUALIFICATION}
