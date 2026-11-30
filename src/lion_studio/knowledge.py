"""Versioned descriptions and bounded deterministic model algorithms.

The SQLite index stores user assertions, not verified source or runtime truth.
Nine semantic coordinates describe context; they never grant authority. The
algorithm interpreter only transforms a copied design document, never files,
Python code, a running project, or the saved project revision.
"""
from __future__ import annotations

from .workspace_db import database_path, connect_workspace

import copy
import json
import math
import re
import sqlite3
import uuid
from contextlib import contextmanager, nullcontext
from pathlib import Path

from .store import ConflictError, IntegrityError, canonical, digest, now

DESCRIPTION_SCHEMA = "lion.artifact-description/v1"
ALGORITHM_SCHEMA = "lion.model-algorithm/v1"
RESULT_SCHEMA = "lion.model-algorithm-result/v1"
SEMANTIC_AXES = ("T", "S", "R", "E", "I", "F", "A", "P", "D")
EPISTEMIC_STATUSES = frozenset({"DECLARED", "HYPOTHESIS", "SOURCE_BOUND", "OBSERVED", "UNKNOWN"})
MAX_DOCUMENT_BYTES = 1024 * 1024
MAX_PROJECT_BYTES = 8 * 1024 * 1024
MAX_RULES, MAX_ITERATIONS = 100, 50
_ARRAY_FIELDS = ("inputs", "outputs", "preconditions", "postconditions", "invariants",
                 "hypotheses", "evidence_refs", "source_refs", "assumptions", "gaps")


def _json_bound(value, max_bytes=MAX_DOCUMENT_BYTES):
    stack, count = [(value, 0, frozenset())], 0
    while stack:
        item, depth, ancestors = stack.pop()
        count += 1
        if count > 60000 or depth > 20:
            raise ValueError("JSON przekracza limit głębokości lub liczby elementów")
        if isinstance(item, (dict, list)):
            if id(item) in ancestors:
                raise ValueError("JSON nie może zawierać cykli")
            ancestors = ancestors | {id(item)}
            if isinstance(item, dict):
                if any(not isinstance(key, str) or len(key) > 1000 for key in item):
                    raise ValueError("Klucze JSON muszą być krótkim tekstem")
                stack.extend((child, depth + 1, ancestors) for child in item.values())
            else:
                stack.extend((child, depth + 1, ancestors) for child in item)
        elif item is not None and type(item) not in (str, int, float, bool):
            raise ValueError("Wymagane wartości JSON")
        elif type(item) is float and not math.isfinite(item):
            raise ValueError("NaN i nieskończoność nie są dozwolone")
    try:
        encoded = canonical(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Nieprawidłowy dokument JSON") from exc
    if len(encoded.encode("utf-8")) > max_bytes:
        raise ValueError(f"Dokument przekracza limit {max_bytes} bajtów")


def _text(value, field, maximum=1000, required=False):
    if not isinstance(value, str) or "\0" in value or len(value) > maximum or (required and not value.strip()):
        raise ValueError(f"{field}: wymagany {'niepusty ' if required else ''}tekst, limit {maximum}")
    return value


def _integer(value, field, minimum=0, maximum=2**53 - 1):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{field}: wymagana liczba całkowita {minimum}..{maximum}")
    return value


def _number(value, field):
    try:
        valid = type(value) in (int, float) and math.isfinite(value)
    except (OverflowError, TypeError):
        valid = False
    if not valid:
        raise ValueError(f"{field}: wymagana skończona liczba")
    return value


def _target_ref(value):
    if not isinstance(value, dict):
        raise ValueError("target_ref musi być obiektem")
    allowed = {"project_id", "artifact_id", "relation_id", "project_revision", "catalog_id", "catalog_revision", "node_id"}
    if set(value) - allowed:
        raise ValueError("Nieznane pola target_ref")
    out = copy.deepcopy(value)
    _text(out.get("project_id"), "target_ref.project_id", 240, True)
    _integer(out.get("project_revision"), "target_ref.project_revision")
    if ("artifact_id" in out) == ("relation_id" in out):
        raise ValueError("target_ref wymaga dokładnie jednego artifact_id albo relation_id")
    _text(out.get("artifact_id", out.get("relation_id")), "target_ref.object_id", 500, True)
    catalog_fields = {"catalog_id", "catalog_revision", "node_id"}
    if catalog_fields & out.keys():
        if not catalog_fields <= out.keys():
            raise ValueError("Powiązanie katalogu wymaga catalog_id, catalog_revision i node_id")
        _text(out["catalog_id"], "target_ref.catalog_id", 240, True)
        _integer(out["catalog_revision"], "target_ref.catalog_revision", 1)
        _text(out["node_id"], "target_ref.node_id", 1000, True)
    return out


def _axes(value):
    if not isinstance(value, dict) or set(value) - set(SEMANTIC_AXES):
        raise ValueError("semantic_axes wymaga obiektu z osiami T,S,R,E,I,F,A,P,D")
    out = {axis: copy.deepcopy(value.get(axis)) for axis in SEMANTIC_AXES}
    _json_bound(out, 128 * 1024)
    return out


def _base(document, allowed, schema):
    if not isinstance(document, dict):
        raise ValueError("Dokument musi być obiektem")
    _json_bound(document)
    if set(document) - allowed:
        raise ValueError("Nieznane pola dokumentu: " + ", ".join(sorted(set(document) - allowed)))
    out = copy.deepcopy(document)
    if out.get("schema", schema) != schema:
        raise ValueError("Nieobsługiwany schemat")
    out["schema"] = schema
    for key in ("id", "created_at", "updated_at"):
        if key in out:
            _text(out[key], key, 240, True)
    if "revision" in out:
        _integer(out["revision"], "revision")
    metadata = out.setdefault("metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("metadata musi być obiektem")
    return out


def normalize_description(document):
    """Validate assertions and fill omitted descriptive fields without inventing facts."""
    allowed = {"schema", "id", "revision", "target_ref", "title", "summary", "purpose", "tags", "semantic_axes",
               "epistemic_status", "metadata", "created_at", "updated_at", *_ARRAY_FIELDS}
    out = _base(document, allowed, DESCRIPTION_SCHEMA)
    out["target_ref"] = _target_ref(out.get("target_ref"))
    _text(out.get("title"), "title", 240, True)
    for field in ("summary", "purpose"):
        _text(out.setdefault(field, ""), field, 32000)
    for field in _ARRAY_FIELDS:
        entries = out.setdefault(field, [])
        if not isinstance(entries, list) or len(entries) > 200:
            raise ValueError(f"{field}: wymagana tablica do 200 wpisów")
        for item in entries:
            if not isinstance(item, (str, dict)):
                raise ValueError(f"{field}: wpis musi być tekstem lub obiektem JSON")
            if isinstance(item, str):
                _text(item, field, 16000)
            else:
                _json_bound(item, 32000)
    tags = out.setdefault("tags", [])
    if not isinstance(tags, list) or len(tags) > 100:
        raise ValueError("tags: wymagana tablica do 100 etykiet")
    for tag in tags:
        _text(tag, "tags", 120, True)
    out["semantic_axes"] = _axes(out.get("semantic_axes", {}))
    status = out.setdefault("epistemic_status", "DECLARED")
    if not isinstance(status, str) or status not in EPISTEMIC_STATUSES:
        raise ValueError("Nieznany epistemic_status")
    _json_bound(out)
    return out


def _binding(value, field):
    if not isinstance(value, dict) or set(value) != {"artifact_id", "parameter"}:
        raise ValueError(f"{field}: wymagane artifact_id i parameter")
    _text(value["artifact_id"], field + ".artifact_id", 500, True)
    _text(value["parameter"], field + ".parameter", 240, True)
    return copy.deepcopy(value)


def normalize_algorithm(document):
    """Strict finite rule language. No expression evaluation or source execution."""
    allowed = {"schema", "id", "revision", "name", "description", "target_ref", "rules", "iterations",
               "semantic_axes", "metadata", "created_at", "updated_at"}
    out = _base(document, allowed, ALGORITHM_SCHEMA)
    _text(out.get("name"), "name", 240, True)
    _text(out.setdefault("description", ""), "description", 32000)
    if "target_ref" in out:
        out["target_ref"] = _target_ref(out["target_ref"])
    out["semantic_axes"] = _axes(out.get("semantic_axes", {}))
    _integer(out.setdefault("iterations", 1), "iterations", 1, MAX_ITERATIONS)
    rules = out.get("rules")
    if not isinstance(rules, list) or not 1 <= len(rules) <= MAX_RULES:
        raise ValueError("rules wymaga od 1 do 100 reguł")
    seen = set()
    for index, rule in enumerate(rules):
        path = f"rules[{index}]"
        allowed_rule = {"id", "enabled", "source", "target", "transform", "factor", "offset", "min", "max",
                        "threshold", "above", "below", "condition", "description", "unit_conversion"}
        if not isinstance(rule, dict) or set(rule) - allowed_rule:
            raise ValueError(path + ": nieznana struktura reguły")
        rule.setdefault("id", f"rule-{index + 1}")
        _text(rule["id"], path + ".id", 240, True)
        if rule["id"] in seen:
            raise ValueError("Identyfikatory reguł muszą być unikalne")
        seen.add(rule["id"])
        if type(rule.setdefault("enabled", True)) is not bool:
            raise ValueError(path + ".enabled musi być boolean")
        rule["source"] = _binding(rule.get("source"), path + ".source")
        rule["target"] = _binding(rule.get("target"), path + ".target")
        if rule.get("transform") not in ("scale", "offset", "clamp", "threshold"):
            raise ValueError(path + ": niedozwolony transform")
        transform_fields = {"scale": {"factor", "offset"}, "offset": {"offset"},
                            "clamp": {"min", "max"}, "threshold": {"threshold", "above", "below"}}
        numeric_fields = {"factor", "offset", "min", "max", "threshold", "above", "below"}
        if (rule.keys() & numeric_fields) - transform_fields[rule["transform"]]:
            raise ValueError(path + ": parametry nie odpowiadają wybranemu transform")
        if "unit_conversion" in rule:
            conversion = rule["unit_conversion"]
            if rule["transform"] != "scale" or not isinstance(conversion, dict) or set(conversion) != {"from", "to"}:
                raise ValueError(path + ": konwersja wymaga scale i jednostek from/to")
            for unit_key in ("from", "to"):
                _text(conversion[unit_key], path + ".unit_conversion." + unit_key, 240)
        if "description" in rule:
            _text(rule["description"], path + ".description", 16000)
        for key in ("factor", "offset", "min", "max", "threshold", "above", "below"):
            if key in rule:
                _number(rule[key], path + "." + key)
        if rule["transform"] == "scale":
            rule.setdefault("factor", 1)
            rule.setdefault("offset", 0)
        elif rule["transform"] == "offset":
            rule.setdefault("offset", 0)
        elif rule["transform"] == "clamp":
            if "min" not in rule or "max" not in rule or rule["min"] > rule["max"]:
                raise ValueError(path + ": clamp wymaga min <= max")
        else:
            if "threshold" not in rule:
                raise ValueError(path + ": threshold wymaga progu threshold")
            rule.setdefault("above", 1)
            rule.setdefault("below", 0)
        condition = rule.setdefault("condition", {"op": "always"})
        if not isinstance(condition, dict) or set(condition) - {"op", "value"}:
            raise ValueError(path + ": nieprawidłowy condition")
        op = condition.get("op")
        if op not in ("always", "known", "gt", "gte", "lt", "lte", "eq", "ne"):
            raise ValueError(path + ": niedozwolony operator condition")
        if op not in ("always", "known"):
            _number(condition.get("value"), path + ".condition.value")
        elif "value" in condition:
            raise ValueError(path + ": always/known nie przyjmuje value")
    _json_bound(out)
    return out


class KnowledgeStore:
    """Fast indexed heads, immutable version snapshots, atomic optimistic writes."""
    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.path = database_path(workspace)
        self.fts = False
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS knowledge_records (
                    kind TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
                    project_id TEXT NOT NULL, object_id TEXT NOT NULL, object_kind TEXT NOT NULL,
                    catalog_id TEXT NOT NULL, node_id TEXT NOT NULL,
                    title TEXT NOT NULL, search_text TEXT NOT NULL, updated_at TEXT NOT NULL,
                    document TEXT NOT NULL, document_digest TEXT NOT NULL,
                    PRIMARY KEY(kind,id));
                CREATE INDEX IF NOT EXISTS knowledge_target ON knowledge_records(kind,project_id,object_kind,object_id);
                CREATE INDEX IF NOT EXISTS knowledge_catalog ON knowledge_records(kind,catalog_id,node_id);
                CREATE INDEX IF NOT EXISTS knowledge_updated ON knowledge_records(kind,updated_at DESC);
                CREATE TABLE IF NOT EXISTS knowledge_revisions (
                    kind TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
                    document TEXT NOT NULL, document_digest TEXT NOT NULL,
                    PRIMARY KEY(kind,id,revision));
            """)
            try:
                had_index = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='knowledge_search'").fetchone() is not None
                db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_search USING fts5(kind UNINDEXED, id UNINDEXED, body, tokenize='unicode61 remove_diacritics 2')")
                if not had_index:
                    db.execute("INSERT INTO knowledge_search(kind,id,body) SELECT kind,id,search_text FROM knowledge_records")
                self.fts = True
            except sqlite3.OperationalError:
                self.fts = False

    @contextmanager
    def connect(self):
        with connect_workspace(self.path.parent) as db:
            yield db

    def _save(self, kind, document, expected_revision, _db=None):
        _integer(expected_revision, "expected_revision")
        normalizer = normalize_description if kind == "description" else normalize_algorithm
        out = normalizer(document)
        record_id = out.setdefault("id", str(uuid.uuid4()))
        # A composed writer may own the workspace transaction. This keeps a
        # Help process epoch and its published KnowledgeStore head atomic.
        with (nullcontext(_db) if _db is not None else self.connect()) as db:
            if _db is None:
                db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT revision,document,document_digest FROM knowledge_records WHERE kind=? AND id=?", (kind, record_id)).fetchone()
            current = row["revision"] if row else 0
            previous = self._decode(row) if row else None
            if current != expected_revision:
                raise ConflictError(f"Opis lub algorytm ma rewizję {current}; oczekiwano {expected_revision}")
            stamp = now()
            out["revision"] = current + 1
            out["created_at"] = previous["created_at"] if previous else stamp
            out["updated_at"] = stamp
            encoded = canonical(out)
            fingerprint = digest(out)
            target = out.get("target_ref", {})
            title = out.get("title", out.get("name", ""))
            search_text = canonical({key: value for key, value in out.items() if key not in {"id", "created_at", "updated_at", "revision"}}).casefold()
            values = (kind, record_id, current + 1, target.get("project_id", ""), target.get("artifact_id", target.get("relation_id", "")),
                      "artifact" if "artifact_id" in target else "relation" if "relation_id" in target else "",
                      target.get("catalog_id", ""), target.get("node_id", ""), title, search_text, stamp, encoded, fingerprint)
            db.execute("INSERT INTO knowledge_records VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(kind,id) DO UPDATE SET revision=excluded.revision,project_id=excluded.project_id,object_id=excluded.object_id,object_kind=excluded.object_kind,catalog_id=excluded.catalog_id,node_id=excluded.node_id,title=excluded.title,search_text=excluded.search_text,updated_at=excluded.updated_at,document=excluded.document,document_digest=excluded.document_digest", values)
            db.execute("INSERT INTO knowledge_revisions VALUES(?,?,?,?,?)", (kind, record_id, current + 1, encoded, fingerprint))
            if self.fts:
                db.execute("DELETE FROM knowledge_search WHERE kind=? AND id=?", (kind, record_id))
                db.execute("INSERT INTO knowledge_search(kind,id,body) VALUES(?,?,?)", (kind, record_id, search_text))
        return out

    def save(self, document, expected_revision=0, _db=None):
        return self._save("description", document, expected_revision, _db=_db)

    def save_algorithm(self, document, expected_revision=0):
        return self._save("algorithm", document, expected_revision)

    @staticmethod
    def _decode(row):
        document = json.loads(row["document"])
        if digest(document) != row["document_digest"]:
            raise IntegrityError("Niespójny skrót opisu lub algorytmu")
        return document

    def _get(self, kind, record_id, revision=None):
        _text(record_id, "id", 240, True)
        with self.connect() as db:
            if revision is None:
                row = db.execute("SELECT document,document_digest FROM knowledge_records WHERE kind=? AND id=?", (kind, record_id)).fetchone()
            else:
                _integer(revision, "revision", 1)
                row = db.execute("SELECT document,document_digest FROM knowledge_revisions WHERE kind=? AND id=? AND revision=?", (kind, record_id, revision)).fetchone()
        if row is None:
            raise KeyError("Opis lub algorytm nie istnieje")
        return self._decode(row)

    def get(self, record_id, revision=None):
        return self._get("description", record_id, revision)

    def get_algorithm(self, record_id, revision=None):
        return self._get("algorithm", record_id, revision)

    def _history(self, kind, record_id):
        self._get(kind, record_id)
        with self.connect() as db:
            rows = db.execute("SELECT document,document_digest FROM knowledge_revisions WHERE kind=? AND id=? ORDER BY revision", (kind, record_id)).fetchall()
        return [self._decode(row) for row in rows]

    def history(self, record_id):
        return self._history("description", record_id)

    def algorithm_history(self, record_id):
        return self._history("algorithm", record_id)

    def _list(self, kind, query="", target_ref=None, limit=100, offset=0):
        _text(query, "query", 500)
        _integer(limit, "limit", 1, 200)
        _integer(offset, "offset", 0, 1000000)
        clauses, params = ["r.kind=?"], [kind]
        if target_ref is not None:
            if not isinstance(target_ref, dict) or set(target_ref) - {"project_id", "artifact_id", "relation_id", "catalog_id", "node_id"}:
                raise ValueError("Nieprawidłowy filtr target_ref")
            if "artifact_id" in target_ref and "relation_id" in target_ref:
                raise ValueError("Filtr wskazuje artefakt albo relację")
            for key, value in target_ref.items():
                _text(value, "target_ref." + key, 1000, True)
                column = "object_id" if key in ("artifact_id", "relation_id") else key
                clauses.append("r." + column + "=?")
                params.append(value)
                if key in ("artifact_id", "relation_id"):
                    clauses.append("r.object_kind=?")
                    params.append("artifact" if key == "artifact_id" else "relation")
        tokens = re.findall(r"\w+", query, flags=re.UNICODE)
        if len(tokens) > 20:
            raise ValueError("Zapytanie przekracza 20 słów")
        if query.strip() and not tokens:
            return {"items": [], "total": 0, "limit": limit, "offset": offset, "search_mode": "fts5" if self.fts else "like"}
        if tokens:
            if self.fts:
                clauses.append("r.id IN (SELECT id FROM knowledge_search WHERE kind=? AND knowledge_search MATCH ?)")
                params.extend((kind, " AND ".join('"' + token.replace('"', '""') + '"' for token in tokens)))
            else:
                for token in tokens:
                    clauses.append("LOWER(r.search_text) LIKE ? ESCAPE '\\'")
                    params.append("%" + token.casefold().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        where = " AND ".join(clauses)
        with self.connect() as db:
            total = db.execute("SELECT COUNT(*) FROM knowledge_records r WHERE " + where, params).fetchone()[0]
            rows = db.execute("SELECT document,document_digest FROM knowledge_records r WHERE " + where + " ORDER BY r.updated_at DESC,r.id LIMIT ? OFFSET ?", params + [limit, offset]).fetchall()
        return {"items": [self._decode(row) for row in rows], "total": total, "limit": limit, "offset": offset,
                "search_mode": "fts5" if self.fts else "like"}

    def list(self, query="", target_ref=None, limit=100, offset=0):
        return self._list("description", query, target_ref, limit, offset)

    def list_algorithms(self, query="", target_ref=None, limit=100, offset=0):
        return self._list("algorithm", query, target_ref, limit, offset)


def _read_parameter(nodes, binding):
    node = nodes.get(binding["artifact_id"])
    if node is None:
        return None, "UNKNOWN", "MISSING_ARTIFACT"
    parameter = node.get("parameters", {}).get(binding["parameter"])
    if not isinstance(parameter, dict):
        return None, "UNKNOWN", "MISSING_PARAMETER"
    if parameter.get("type") not in ("number", "integer"):
        return parameter, "BLOCKED", "NON_NUMERIC_PARAMETER"
    value = parameter.get("value")
    if value is None:
        return parameter, "UNKNOWN", "UNKNOWN_VALUE"
    try:
        _number(value, "parameter.value")
    except ValueError:
        return parameter, "BLOCKED", "NON_NUMERIC_VALUE"
    if parameter["type"] == "integer" and type(value) is not int:
        return parameter, "BLOCKED", "INVALID_INTEGER_VALUE"
    return parameter, "KNOWN", ""


def _condition(condition, value):
    op = condition["op"]
    if op == "always":
        return True
    if op == "known":
        return value is not None
    if value is None:
        return None
    other = condition["value"]
    return {"gt": lambda: value > other, "gte": lambda: value >= other,
            "lt": lambda: value < other, "lte": lambda: value <= other,
            "eq": lambda: value == other, "ne": lambda: value != other}[op]()


def _transform(rule, value):
    if value is None:
        return None
    op = rule["transform"]
    if op == "scale":
        return value * rule["factor"] + rule["offset"]
    if op == "offset":
        return value + rule["offset"]
    if op == "clamp":
        return max(rule["min"], min(rule["max"], value))
    return rule["above"] if value >= rule["threshold"] else rule["below"]


def simulate_algorithm(config, project, iterations=None):
    """Synchronous deterministic simulation; conflicting writes never choose a winner.

    Every rule in one iteration reads the same state. UNKNOWN inputs propagate
    null, false conditions skip a rule, and incompatible or missing targets are
    blocked. More iterations are requested explicitly; no convergence is claimed.
    """
    normalized = normalize_algorithm(config)
    count = normalized["iterations"] if iterations is None else _integer(iterations, "iterations", 1, MAX_ITERATIONS)
    if not isinstance(project, dict):
        raise ValueError("project musi być obiektem")
    _json_bound(project, MAX_PROJECT_BYTES)
    artifacts = project.get("artifacts")
    if not isinstance(artifacts, list) or len(artifacts) > 500:
        raise ValueError("project.artifacts wymaga tablicy do 500 artefaktów")
    ids = set()
    for node in artifacts:
        if not isinstance(node, dict):
            raise ValueError("Artefakt musi być obiektem")
        aid = _text(node.get("id"), "artifact.id", 500, True)
        if aid in ids or not isinstance(node.get("parameters", {}), dict):
            raise ValueError("Powtórzony id lub nieprawidłowe parametry artefaktu")
        ids.add(aid)
    candidate = copy.deepcopy(project)
    effective = copy.deepcopy(normalized)
    effective["iterations"] = count
    result = {"schema": RESULT_SCHEMA, "qualification": "SIMULATION_ONLY", "runtime_effect": "NONE",
              "authority_effect": "NONE", "status": "COMPLETE", "iterations": count,
              "input_digest": digest(project), "config_digest": digest(effective), "trace": []}
    target = normalized.get("target_ref")
    if target and (target["project_id"] != project.get("project_id") or target["project_revision"] != project.get("revision")):
        result["status"] = "BLOCKED"
        result["trace"].append({"iteration": 0, "status": "BLOCKED", "reason": "STALE_PROJECT_PIN"})
        result.update(candidate=candidate, output_digest=digest(candidate), changed_parameters=0)
        return result
    saw_unknown, saw_blocked, saw_conflict = False, False, False
    changed = set()
    for iteration in range(1, count + 1):
        nodes = {node["id"]: node for node in candidate["artifacts"]}
        writes = {}
        for rule in normalized["rules"]:
            entry = {"iteration": iteration, "rule_id": rule["id"], "source": copy.deepcopy(rule["source"]),
                     "target": copy.deepcopy(rule["target"]), "transform": rule["transform"]}
            result["trace"].append(entry)
            if not rule["enabled"]:
                entry.update(status="SKIPPED", reason="DISABLED")
                continue
            source, source_status, source_reason = _read_parameter(nodes, rule["source"])
            destination, destination_status, destination_reason = _read_parameter(nodes, rule["target"])
            if source_status == "BLOCKED" or destination_status == "BLOCKED" or destination is None:
                saw_blocked = True
                entry.update(status="BLOCKED", reason=source_reason if source_status == "BLOCKED" else destination_reason)
                continue
            if source is not None:
                source_unit, target_unit = source.get("unit"), destination.get("unit")
                conversion = rule.get("unit_conversion")
                if ((source_unit is not None and not isinstance(source_unit, str)) or
                        (target_unit is not None and not isinstance(target_unit, str))):
                    saw_blocked = True
                    entry.update(status="BLOCKED", reason="INVALID_UNIT")
                    continue
                if conversion is not None and (conversion["from"] != source_unit or conversion["to"] != target_unit):
                    saw_blocked = True
                    entry.update(status="BLOCKED", reason="UNIT_CONVERSION_MISMATCH")
                    continue
                if source_unit != target_unit and conversion is None:
                    saw_blocked = True
                    entry.update(status="BLOCKED", reason="UNIT_CONVERSION_REQUIRED")
                    continue
            value = source.get("value") if source else None
            entry["input"] = value
            condition = _condition(rule["condition"], value)
            if condition is False:
                entry.update(status="SKIPPED", reason="CONDITION_FALSE")
                continue
            try:
                output = _transform(rule, value) if condition is True else None
                if output is not None:
                    _number(output, "output")
                    if destination["type"] == "integer" and type(output) is not int:
                        raise ValueError("Integer target requires integer output")
            except (ValueError, OverflowError):
                saw_blocked = True
                entry.update(status="BLOCKED", reason="OUTPUT_TYPE_OR_RANGE")
                continue
            entry.update(status="UNKNOWN" if output is None else "APPLIED", output=output)
            if output is None:
                saw_unknown = True
                entry["reason"] = source_reason or "UNKNOWN_CONDITION"
            key = (rule["target"]["artifact_id"], rule["target"]["parameter"])
            writes.setdefault(key, []).append((output, entry))
        for key, attempts in writes.items():
            values = {canonical(value) for value, _ in attempts}
            if len(values) != 1:
                saw_conflict = True
                for _, entry in attempts:
                    entry.update(status="CONFLICT", reason="MULTIPLE_WRITERS")
                continue
            destination = nodes[key[0]]["parameters"][key[1]]
            value = attempts[0][0]
            if destination.get("value") != value:
                changed.add(key)
                destination["value"] = value
                destination["origin"] = "ALGORITHM_SIMULATION"
    result["status"] = "CONFLICT" if saw_conflict else "BLOCKED" if saw_blocked else "UNKNOWN" if saw_unknown else "COMPLETE"
    result.update(candidate=candidate, output_digest=digest(candidate), changed_parameters=len(changed))
    return result
