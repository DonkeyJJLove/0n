"""Pinned documentation/source links and finite, reviewable transformation plans.

This module reads Python with AST; it never imports inspected source. Descriptions
continue to live in KnowledgeStore. This store owns only versioned source/doc
bindings and their observations. File changes are returned as SourceWorkspace
plan arguments and must pass that independent broker before materialization.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import keyword
import math
import re
import stat
from pathlib import Path, PurePosixPath

from .knowledge import KnowledgeStore, _json_bound
from .repositories import _git, GitError
from .source_workspace import PROTECTED as _PROTECTED, _secret
from .store import ConflictError, IntegrityError, canonical, digest, now
from .workspace_db import connect_workspace, database_path

INDEX_SCHEMA = "lion.documentation-index/v1"
FUNCTION_SCHEMA = "lion.function-spec/v1"
MAX_BYTES = 1024 * 1024
MAX_DOC_BYTES = 256 * 1024
MAX_LINKS = 5000
MAX_AST_NODES = 50000
_HASH = re.compile(r"^[0-9a-f]{64}$")


def _text(value, label, maximum=1000, required=False):
    if not isinstance(value, str) or "\0" in value or len(value) > maximum or (required and not value.strip()):
        raise ValueError(label + ": wymagany tekst")
    return value


def _integer(value, label, minimum=0, maximum=1000000):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(label + ": nieprawidłowa liczba całkowita")
    return value


def _identifier(value, label):
    _text(value, label, 120, True)
    if not value.isidentifier() or keyword.iskeyword(value):
        raise ValueError(label + ": wymagany identyfikator Python")
    return value


def _number(value, label):
    try:
        valid = type(value) in (int, float) and math.isfinite(value) and abs(value) <= 2**53
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError(label + ": wymagana skończona liczba do 2^53")
    return value


def _decode_json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Powtórzone pole JSON: " + key)
            result[key] = value
        return result
    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nieskończona liczba JSON")))
        _json_bound(value, MAX_DOC_BYTES)
        return value
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Nieprawidłowy dokument UTF-8 JSON") from exc


def normalize_function_spec(document):
    """A deliberately small materializable language; arbitrary prose stays prose."""
    allowed = {"schema", "name", "source_path", "symbol", "inputs", "output", "operation",
               "parameters", "summary", "observed_signature", "lineage", "knowledge_ref"}
    if not isinstance(document, dict) or set(document) - allowed or document.get("schema") != FUNCTION_SCHEMA:
        raise ValueError("Nieobsługiwany schemat funkcji lub nieznane pola")
    _json_bound(document, MAX_DOC_BYTES)
    out = copy.deepcopy(document)
    _identifier(out.get("name"), "name")
    _text(out.get("source_path"), "source_path", 500, True)
    if out.setdefault("symbol", out["name"]) != out["name"]:
        raise ValueError("Profil materializacji obsługuje tylko funkcję najwyższego poziomu o tej samej nazwie")
    _text(out.setdefault("summary", ""), "summary", 4000)
    inputs = out.get("inputs")
    if not isinstance(inputs, list) or not 1 <= len(inputs) <= 2:
        raise ValueError("inputs wymaga jednej lub dwóch deklaracji liczbowych")
    names = set()
    for item in inputs:
        if not isinstance(item, dict) or set(item) != {"name", "type"}:
            raise ValueError("Wejście wymaga name i type")
        name = _identifier(item["name"], "input.name")
        if name in names or item["type"] not in ("number", "integer"):
            raise ValueError("Powtórzone wejście lub nieobsługiwany typ")
        names.add(name)
    if not isinstance(out.get("output"), dict) or set(out["output"]) != {"type"} or out["output"]["type"] not in ("number", "integer"):
        raise ValueError("output wymaga typu number albo integer")
    op = out.get("operation")
    fields = {"identity": set(), "add": set(), "scale": {"factor"}, "affine": {"factor", "offset"}}
    if op not in fields or len(inputs) != (2 if op == "add" else 1):
        raise ValueError("Nieobsługiwana operacja lub liczba wejść")
    params = out.setdefault("parameters", {})
    if not isinstance(params, dict) or set(params) != fields[op]:
        raise ValueError("Parametry nie odpowiadają operacji")
    for key, value in params.items():
        _number(value, key)
    if out["output"]["type"] == "integer" and (any(item["type"] != "integer" for item in inputs) or
            any(type(value) is not int for value in params.values())):
        raise ValueError("Wyjście integer wymaga wejść i parametrów integer")
    lineage = out.setdefault("lineage", [])
    if not isinstance(lineage, list) or len(lineage) > 100 or any(not isinstance(v, dict) for v in lineage):
        raise ValueError("lineage wymaga do 100 obiektów")
    if "observed_signature" in out and not isinstance(out["observed_signature"], dict):
        raise ValueError("observed_signature wymaga obiektu obserwacji")
    if "knowledge_ref" in out:
        ref = out["knowledge_ref"]
        if not isinstance(ref, dict) or set(ref) != {"id", "revision"}:
            raise ValueError("knowledge_ref wymaga id i revision")
        _text(ref["id"], "knowledge_ref.id", 240, True)
        _integer(ref["revision"], "knowledge_ref.revision", 1)
    canonical(out)
    return out


def render_function(document):
    """Compile finite JSON into Python text. Never execute generated code."""
    doc = normalize_function_spec(document)
    types = {"number": "float", "integer": "int"}
    args = ", ".join(item["name"] + ": " + types[item["type"]] for item in doc["inputs"])
    names = [item["name"] for item in doc["inputs"]]
    op, params = doc["operation"], doc["parameters"]
    expression = names[0]
    if op == "add":
        expression += " + " + names[1]
    elif op in ("scale", "affine"):
        expression += " * " + repr(params["factor"])
        if op == "affine":
            expression += " + " + repr(params["offset"])
    lines = [f"def {doc['name']}({args}) -> {types[doc['output']['type']]}:"]
    if doc["summary"]:
        lines.append("    " + repr(doc["summary"]))
    lines.append("    return " + expression)
    code = "\n".join(lines) + "\n"
    ast.parse(code)
    return code


def _symbols(raw, path):
    if not path.endswith(".py"):
        return None
    try:
        tree = ast.parse(raw, filename=path)
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ValueError("Nie można odczytać AST Python: " + path) from exc
    if sum(1 for _ in ast.walk(tree)) > MAX_AST_NODES:
        raise ValueError("AST przekracza limit")
    result = {}
    def visit(body, prefix=""):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + node.name
                signature = {"symbol": name, "kind": "class" if isinstance(node, ast.ClassDef) else "function",
                             "async": isinstance(node, ast.AsyncFunctionDef), "line_start": node.lineno,
                             "line_end": node.end_lineno,
                             "decorators": [ast.unparse(value) for value in node.decorator_list]}
                if isinstance(node, ast.ClassDef):
                    signature["bases"] = [ast.unparse(base) for base in node.bases]
                else:
                    signature["arguments"] = ast.unparse(node.args)
                    signature["returns"] = ast.unparse(node.returns) if node.returns else None
                # Function bodies are intentionally excluded from semantic signature.
                semantic = {key: value for key, value in signature.items() if key not in ("line_start", "line_end")}
                signature["signature_sha256"] = digest(semantic)
                if name in result:
                    raise ValueError("Niejednoznaczny symbol Python: " + name)
                result[name] = signature
                visit(node.body, name + ".")
            else:
                for field in ("body", "orelse", "finalbody"):
                    children = getattr(node, field, None)
                    if isinstance(children, list):
                        visit(children, prefix)
                for handler in getattr(node, "handlers", []):
                    visit(handler.body, prefix)
    visit(tree.body)
    return result


class DocumentationModel:
    """One SQLite history of pinned links; Git files remain the normative docs."""
    def __init__(self, workspace, source_root):
        self.workspace = Path(workspace).resolve()
        self.source_root = Path(source_root).resolve()
        self.path = database_path(workspace)
        self.knowledge = KnowledgeStore(workspace)
        with connect_workspace(workspace) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS documentation_links (
                id TEXT NOT NULL, revision INTEGER NOT NULL, document TEXT NOT NULL,
                document_digest TEXT NOT NULL, PRIMARY KEY(id,revision))""")

    def _read(self, relative, *, documentation=False):
        _text(relative, "path", 500, True)
        p = PurePosixPath(relative)
        if p.is_absolute() or not p.parts or any(v in ("", ".", "..") for v in p.parts) or "\\" in relative or ":" in relative:
            raise ValueError("Wymagana względna ścieżka POSIX")
        if any(v in _PROTECTED or _secret(v) for v in p.parts):
            raise ValueError("Ścieżka obejmuje chronione dane")
        if documentation and (len(p.parts) < 3 or p.parts[:2] != ("docs", "model")):
            raise ValueError("Dokumentacja maszynowa musi znajdować się w docs/model")
        path = self.source_root
        for part in p.parts:
            path = path / part
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise ValueError("Dowiązania i reparse points nie są odczytywane")
        if not path.is_file() or path.stat().st_size > (MAX_DOC_BYTES if documentation else MAX_BYTES):
            raise ValueError("Nieprawidłowy plik lub przekroczony limit")
        with path.open("rb") as handle:
            raw = handle.read((MAX_DOC_BYTES if documentation else MAX_BYTES) + 1)
        if len(raw) > (MAX_DOC_BYTES if documentation else MAX_BYTES):
            raise ValueError("Plik zmienił rozmiar ponad limit")
        raw.decode("utf-8-sig")
        return raw, hashlib.sha256(raw).hexdigest()

    def _git_commit(self):
        try:
            top = _git(self.source_root, ["rev-parse", "--show-toplevel"], max_output=4096).decode().strip()
            if Path(top).resolve() != self.source_root:
                return {"status": "NOT_ROOT_REPOSITORY", "commit": None}
            commit = _git(self.source_root, ["rev-parse", "--verify", "HEAD^{commit}"], max_output=4096).decode().strip()
            return {"status": "OBSERVED_LOCAL", "commit": commit, "scope": "CHECKOUT_HEAD_NOT_FILE_CONTENT_PROOF"}
        except (GitError, OSError, UnicodeError):
            return {"status": "UNAVAILABLE", "commit": None}

    @staticmethod
    def _decode(row):
        value = json.loads(row["document"])
        if digest(value) != row["document_digest"]:
            raise IntegrityError("Niespójny skrót powiązania dokumentacji")
        return value

    def get(self, link_id, revision=None):
        _text(link_id, "id", 120, True)
        with connect_workspace(self.workspace) as db:
            if revision is None:
                row = db.execute("SELECT * FROM documentation_links WHERE id=? ORDER BY revision DESC LIMIT 1", (link_id,)).fetchone()
            else:
                _integer(revision, "revision", 1)
                row = db.execute("SELECT * FROM documentation_links WHERE id=? AND revision=?", (link_id, revision)).fetchone()
        if row is None:
            raise KeyError("Powiązanie dokumentacji nie istnieje")
        return self._decode(row)

    def list(self, query="", offset=0, limit=100):
        _text(query, "query", 300)
        _integer(offset, "offset")
        _integer(limit, "limit", 1, 200)
        with connect_workspace(self.workspace) as db:
            rows = db.execute("SELECT d.* FROM documentation_links d JOIN (SELECT id,MAX(revision) revision FROM documentation_links GROUP BY id) h ON d.id=h.id AND d.revision=h.revision ORDER BY d.id LIMIT ?", (MAX_LINKS + 1,)).fetchall()
        values = [self._decode(row) for row in rows]
        if query:
            values = [value for value in values if query.casefold() in canonical(value).casefold()]
        return {"items": values[offset:offset + limit], "total": len(values), "offset": offset,
                "limit": limit, "coverage": "BOUNDED_TO_5000_LINKS"}

    def link(self, arguments):
        allowed = {"id", "source_path", "doc_path", "symbol", "artifact_id", "contract_refs", "knowledge_ref", "expected_revision"}
        if not isinstance(arguments, dict) or set(arguments) - allowed:
            raise ValueError("Nieznane pola powiązania")
        source_path, doc_path = arguments.get("source_path"), arguments.get("doc_path")
        source, source_hash = self._read(source_path)
        document, doc_hash = self._read(doc_path, documentation=True)
        symbol = _text(arguments.get("symbol", ""), "symbol", 500)
        symbols = _symbols(source, source_path)
        if symbol and (symbols is None or symbol not in symbols):
            raise ValueError("Symbol nie istnieje w obsługiwanym AST")
        artifact = _text(arguments.get("artifact_id", ""), "artifact_id", 500)
        contracts = arguments.get("contract_refs", [])
        if not isinstance(contracts, list) or len(contracts) > 100:
            raise ValueError("contract_refs wymaga do 100 odnośników")
        for value in contracts:
            _text(value, "contract_ref", 1000, True)
        knowledge_ref = arguments.get("knowledge_ref")
        if knowledge_ref is not None:
            if not isinstance(knowledge_ref, dict) or set(knowledge_ref) != {"id", "revision"}:
                raise ValueError("knowledge_ref wymaga id i revision")
            known = self.knowledge.get(knowledge_ref["id"], knowledge_ref["revision"])
            knowledge_ref = {**knowledge_ref, "document_sha256": digest(known)}
        link_id = arguments.get("id") or "doc-link:" + digest([source_path, doc_path, symbol])[:32]
        _text(link_id, "id", 120, True)
        expected = _integer(arguments.get("expected_revision", 0), "expected_revision")
        out = {"schema": "lion.documentation-link/v1", "id": link_id, "revision": expected + 1,
               "source_path": source_path, "doc_path": doc_path, "symbol": symbol,
               "source_sha256": source_hash, "doc_sha256": doc_hash,
               "source_signature": symbols.get(symbol) if symbols and symbol else None,
               "profile": "PYTHON_AST" if symbols is not None else "UTF8_BYTES_ONLY",
               "artifact_id": artifact, "contract_refs": copy.deepcopy(contracts),
               "contract_qualification": "DECLARED_REFERENCES_NOT_VALIDATED",
               "knowledge_ref": knowledge_ref, "git": self._git_commit(), "observed_at": now(),
               "qualification": "PINNED_CORRESPONDENCE_NOT_SEMANTIC_EQUIVALENCE"}
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT MAX(revision) FROM documentation_links WHERE id=?", (link_id,)).fetchone()[0] or 0
            count = db.execute("SELECT COUNT(DISTINCT id) FROM documentation_links").fetchone()[0]
            if current != expected:
                raise ConflictError(f"Powiązanie ma rewizję {current}; oczekiwano {expected}")
            if not current and count >= MAX_LINKS:
                raise ValueError("Osiągnięto limit powiązań dokumentacji")
            db.execute("INSERT INTO documentation_links VALUES(?,?,?,?)", (link_id, current + 1, canonical(out), digest(out)))
        return {"status": "LINKED", "link": out, "runtime_effect": "NONE"}

    def history(self, id, offset=0, limit=100):
        self.get(id)
        _integer(offset, "offset")
        _integer(limit, "limit", 1, 200)
        with connect_workspace(self.workspace) as db:
            rows = db.execute("SELECT * FROM documentation_links WHERE id=? ORDER BY revision LIMIT ? OFFSET ?", (id, limit, offset)).fetchall()
            total = db.execute("SELECT COUNT(*) FROM documentation_links WHERE id=?", (id,)).fetchone()[0]
        return {"items": [self._decode(row) for row in rows], "total": total, "offset": offset, "limit": limit}

    def _audit_link(self, link):
        out = {"id": link["id"], "revision": link["revision"], "status": "CURRENT", "reasons": [], "pinned": link}
        for role in ("source", "doc"):
            try:
                raw, fingerprint = self._read(link[role + "_path"], documentation=role == "doc")
                out[role + "_sha256"] = fingerprint
                if fingerprint != link[role + "_sha256"]:
                    out["reasons"].append(role.upper() + "_BYTES_CHANGED")
                if role == "source" and link["symbol"]:
                    symbols = _symbols(raw, link["source_path"])
                    actual = symbols.get(link["symbol"]) if symbols else None
                    out["source_signature"] = actual
                    if actual is None:
                        out["reasons"].append("SYMBOL_MISSING")
                    elif actual["signature_sha256"] != link["source_signature"]["signature_sha256"]:
                        out["reasons"].append("SIGNATURE_CHANGED")
            except (OSError, ValueError, UnicodeError) as exc:
                out["reasons"].append(role.upper() + "_UNAVAILABLE")
                out[role + "_diagnostic"] = str(exc)[:500]
        if link.get("knowledge_ref"):
            ref = link["knowledge_ref"]
            try:
                pinned = self.knowledge.get(ref["id"], ref["revision"])
                if digest(pinned) != ref["document_sha256"]:
                    out["reasons"].append("KNOWLEDGE_PIN_MISMATCH")
                if self.knowledge.get(ref["id"])["revision"] != ref["revision"]:
                    out["reasons"].append("KNOWLEDGE_HEAD_CHANGED")
            except (KeyError, IntegrityError):
                out["reasons"].append("KNOWLEDGE_UNAVAILABLE")
        out["status"] = "DRIFT" if out["reasons"] else "CURRENT"
        out["qualification"] = "BYTE_AND_SIGNATURE_CHECK_NOT_BEHAVIORAL_PROOF"
        return out

    def audit(self, id=None, offset=0, limit=100):
        links = {"items": [self.get(id)], "total": 1, "offset": 0, "limit": 1} if id else self.list(offset=offset, limit=limit)
        return {**links, "items": [self._audit_link(link) for link in links["items"]], "runtime_effect": "NONE"}

    def status(self):
        index_path = "docs/model/architecture.index.json"
        try:
            raw, fingerprint = self._read(index_path, documentation=True)
            index = _decode_json(raw)
            if not isinstance(index, dict) or index.get("schema") != INDEX_SCHEMA or not isinstance(index.get("links"), list) or len(index["links"]) > 100:
                raise ValueError("Indeks wymaga schematu v1 i do 100 links")
            for entry in index["links"]:
                if not isinstance(entry, dict) or set(entry) - {"source_path", "doc_path", "symbol", "artifact_id", "contract_refs"}:
                    raise ValueError("Nieprawidłowy wpis indeksu")
                _text(entry.get("source_path"), "source_path", 500, True)
                _text(entry.get("doc_path"), "doc_path", 500, True)
            index_status = {"status": "READ", "path": index_path, "sha256": fingerprint, "index": index,
                            "automatic_import": False}
        except (OSError, ValueError, UnicodeError) as exc:
            index_status = {"status": "UNAVAILABLE", "path": index_path, "diagnostic": str(exc)[:500]}
        return {"schema": "lion.documentation-status/v1", "database": str(self.path), "canonical_directory": "docs/model",
                "index": index_status, "links": self.list(limit=1)["total"],
                "profiles": {"analysis": ["PYTHON_AST", "UTF8_BYTES_ONLY"], "materialization": ["identity", "add", "scale", "affine"]},
                "unsupported": ["ARBITRARY_PROSE_TO_CODE", "NON_PYTHON_SYMBOL_REWRITE", "AUTOMATIC_SEMANTIC_EQUIVALENCE"],
                "knowledge_owner": "KnowledgeStore", "file_writer": "SourceWorkspace through independent routing broker",
                "runtime_effect": "NONE"}

    @staticmethod
    def _pin(actual, expected, label):
        if expected is not None and (not isinstance(expected, str) or not _HASH.fullmatch(expected)):
            raise ValueError(label + ": wymagany SHA-256")
        if expected is not None and actual != expected:
            raise ConflictError(label + ": zmienione bajty")

    @staticmethod
    def _preview(kind, path, before_raw, content, pins, dependencies):
        return {"status": "PREVIEW", "operation": kind, "qualification": "PROPOSAL_NOT_EXECUTED",
                "runtime_effect": "NONE", "pins": pins,
                "source_plan_args": {"kind": "replace_text", "path": path,
                                     "expected_sha256": hashlib.sha256(before_raw).hexdigest(), "content": content,
                                     "dependencies": dependencies},
                "before_sha256": hashlib.sha256(before_raw).hexdigest(),
                "after_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                "code_executed": False, "requires_source_broker": True}

    def materialize_plan(self, doc_path, expected_doc_hash=None, expected_source_hash=None):
        raw, doc_hash = self._read(doc_path, documentation=True)
        self._pin(doc_hash, expected_doc_hash, "expected_doc_hash")
        spec = normalize_function_spec(_decode_json(raw))
        source_path = spec["source_path"]
        source_raw, source_hash = self._read(source_path)
        self._pin(source_hash, expected_source_hash, "expected_source_hash")
        symbols = _symbols(source_raw, source_path)
        symbol = symbols.get(spec["symbol"]) if symbols else None
        if symbol is None or symbol["kind"] != "function" or symbol["async"]:
            raise ValueError("Materializacja wymaga istniejącej synchronicznej funkcji Python")
        tree = ast.parse(source_raw)
        node = next((value for value in tree.body if isinstance(value, ast.FunctionDef) and value.name == spec["symbol"]), None)
        if node is None or node.decorator_list:
            raise ValueError("Profil nie zmienia funkcji zagnieżdżonych ani dekorowanych")
        text = source_raw.decode("utf-8-sig")
        newline = "\r\n" if "\r\n" in text else "\n"
        lines = text.splitlines(keepends=True)
        code = render_function(spec).replace("\n", newline)
        content = "".join(lines[:node.lineno - 1]) + code + "".join(lines[node.end_lineno:])
        if source_raw.startswith(b"\xef\xbb\xbf"):
            content = "\ufeff" + content
        ast.parse(content.encode("utf-8"))
        return {**self._preview("DOCUMENT_TO_CODE", source_path, source_raw, content,
                               {"doc_path": doc_path, "doc_sha256": doc_hash, "source_sha256": source_hash},
                               [{"path": doc_path, "sha256": doc_hash}]),
                "function_preview": code, "profile": "FINITE_NUMERIC_FUNCTION_V1",
                "limitations": ["ANNOTATIONS_ARE_NOT_RUNTIME_INPUT_VALIDATION", "NO_BEHAVIORAL_EQUIVALENCE_PROOF"]}

    def reconcile_plan(self, link_id, expected_revision=None):
        link = self.get(link_id)
        if expected_revision is not None and _integer(expected_revision, "expected_revision", 1) != link["revision"]:
            raise ConflictError("Powiązanie dokumentacji ma nowszą rewizję")
        if not link["symbol"]:
            raise ValueError("Rekonstrukcja sygnatury wymaga symbolu Python")
        source, source_hash = self._read(link["source_path"])
        symbols = _symbols(source, link["source_path"])
        signature = symbols.get(link["symbol"]) if symbols else None
        if signature is None:
            raise ValueError("Symbol nie istnieje; nie generuję zastępczej dokumentacji")
        raw, doc_hash = self._read(link["doc_path"], documentation=True)
        if doc_hash != link["doc_sha256"]:
            raise ConflictError("Dokument zmienił się od ostatniego powiązania; najpierw przypnij nową rewizję")
        document = _decode_json(raw)
        if not isinstance(document, dict) or document.get("schema") != FUNCTION_SCHEMA:
            raise ValueError("Rekonstrukcja wymaga lion.function-spec/v1; dowolna proza pozostaje niezmieniona")
        normalize_function_spec(document)
        if document.get("source_path") != link["source_path"] or document.get("symbol", document.get("name")) != link["symbol"]:
            raise ValueError("Specyfikacja nie wskazuje źródła z powiązania")
        lineage = document.setdefault("lineage", [])
        if not isinstance(lineage, list) or len(lineage) >= 100:
            raise ValueError("lineage wymaga tablicy poniżej 100 wpisów")
        document["observed_signature"] = signature
        lineage.append({"link_id": link_id, "link_revision": link["revision"], "source_sha256": source_hash,
                        "previous_doc_sha256": doc_hash, "observed_at": now(), "git": self._git_commit(),
                        "qualification": "SOURCE_OBSERVATION_NOT_BEHAVIORAL_SPECIFICATION"})
        content = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if len(content.encode("utf-8")) > MAX_DOC_BYTES:
            raise ValueError("Proponowany dokument przekracza limit")
        return {**self._preview("CODE_TO_DOCUMENT", link["doc_path"], raw, content,
                               {"link_id": link_id, "link_revision": link["revision"], "source_sha256": source_hash,
                                "doc_sha256": doc_hash}, [{"path": link["source_path"], "sha256": source_hash}]), "observation": signature,
                "semantic_specification_changed": False}

    def dispatch(self, operation, arguments=None):
        args = arguments or {}
        if not isinstance(args, dict):
            raise ValueError("arguments musi być obiektem")
        if operation == "status":
            if args:
                raise ValueError("status nie przyjmuje argumentów")
            return self.status()
        if operation == "link":
            return self.link(args)
        functions = {"list": (self.list, {"query", "offset", "limit"}),
                     "audit": (self.audit, {"id", "offset", "limit"}),
                     "history": (self.history, {"id", "offset", "limit"}),
                     "materialize-plan": (self.materialize_plan, {"doc_path", "expected_doc_hash", "expected_source_hash"}),
                     "reconcile-plan": (self.reconcile_plan, {"link_id", "expected_revision"})}
        if operation not in functions:
            raise ValueError("Nieznana operacja dokumentacji")
        function, allowed = functions[operation]
        if set(args) - allowed:
            raise ValueError("Nieznane argumenty operacji dokumentacji")
        try:
            return function(**args)
        except TypeError as exc:
            raise ValueError("Brakujące lub nieprawidłowe argumenty operacji dokumentacji") from exc
