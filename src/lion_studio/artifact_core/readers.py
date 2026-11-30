"""Deterministic observations over explicit, safely supplied JSON values.

Reading a document proves possession of its text, not the truth of a sentence.
An application may explicitly register a trusted host reader. JSON requests
cannot name imports, instantiate objects, execute source or register callbacks.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Protocol

from ..model import FACES
from .profiles import ReadingProfile, SEMANTIC_AXES, coerce_profile
from .safety import canonical, digest, json_type, pointer, text, ReadingError

READING_SCHEMA = "lion.artifact-reading/v1"
MAX_READING_BYTES = 4 * 1024 * 1024


class Reader(Protocol):
    """A trusted host adapter receives exact finite JSON, never arbitrary objects."""

    def __call__(self, value) -> dict: ...


def _json_reader(value):
    return {"value_type": json_type(value), "qualification": "VALUE_STRUCTURE_READ"}


def _document_reader(value):
    if type(value) is str:
        content, media_type = value, "text/plain"
    elif type(value) is dict and type(value.get("text")) is str:
        content, media_type = value["text"], value.get("media_type", "text/plain")
        if type(media_type) is not str:
            raise ReadingError("DOCUMENT_SHAPE", "Document media_type must be text")
    else:
        raise ReadingError("DOCUMENT_SHAPE", "Document reader requires text or a JSON object with text")
    encoded = content.encode("utf-8")
    return {"value_type": json_type(value), "media_type": media_type,
            "text_bytes": len(encoded), "text_sha256": hashlib.sha256(encoded).hexdigest(),
            "qualification": "DOCUMENT_TEXT_READ_NOT_CLAIM_VERIFICATION"}


def _catalog_reader(value):
    if type(value) is not dict:
        raise ReadingError("CATALOG_NODE_SHAPE", "Catalog reader requires an explicit node object")
    for key in ("id", "name", "kind"):
        text(value.get(key), "catalog node " + key)
    if "source" in value and type(value["source"]) is not dict:
        raise ReadingError("CATALOG_NODE_SHAPE", "Catalog node source must be an object")
    return {"value_type": "object", "name": value["name"], "object_kind": value["kind"],
            "catalog_node_id": value["id"], "qualification": "CATALOG_RECORD_READ",
            "referenced_sources": "NOT_REVALIDATED"}


class ReaderRegistry:
    """Explicit local registry. No import lookup, plugin probing or repr fallback."""

    def __init__(self):
        self._readers = {}
        for kind, callback in (("json_value", _json_reader), ("document", _document_reader),
                               ("catalog_node", _catalog_reader)):
            self.register(kind, reader_ref="lion.reader." + kind, version="1.0", read=callback)

    def register(self, kind, *, reader_ref, version, read: Reader):
        text(kind, "reader kind", limit=128)
        text(reader_ref, "reader_ref", limit=512)
        text(version, "reader version", limit=128)
        if not callable(read):
            raise ReadingError("READER_CONFIG", "Reader must be an explicitly supplied host callable")
        if kind in self._readers:
            raise ReadingError("READER_CONFIG", "Reader kind is already registered; use a new explicit kind/version")
        self._readers[kind] = (reader_ref, version, read)

    def describe(self):
        return [{"kind": kind, "id": item[0], "version": item[1]}
                for kind, item in sorted(self._readers.items())]

    def resolve(self, kind):
        return self._readers.get(kind)


def _context(value):
    result = json.loads(canonical({} if value is None else value, max_bytes=128 * 1024))
    allowed = {"name", "description", "sources", "schema_ref", "unit", "semantic_axes",
               "parent_identity_ref", "artifact_kind", "expected_previous_reading_id",
               "expected_content_digest", "annotations"}
    if type(result) is not dict or set(result) - allowed:
        raise ReadingError("CONTEXT_FIELD", "Reading context contains unsupported fields")
    for key in ("name", "schema_ref", "parent_identity_ref", "artifact_kind", "expected_previous_reading_id"):
        if key in result and result[key] is not None:
            text(result[key], "context." + key)
    for key in ("description", "unit"):
        if key in result and type(result[key]) is not str:
            raise ReadingError("CONTEXT_FIELD", "Context " + key + " must be explicit text")
    if "expected_content_digest" in result:
        value = result["expected_content_digest"]
        if type(value) is not str or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise ReadingError("CONTEXT_FIELD", "Expected content digest requires 64 lower-case hex characters")
    axes = result.get("semantic_axes", {})
    if type(axes) is not dict or set(axes) - set(SEMANTIC_AXES):
        raise ReadingError("CONTEXT_AXES", "Semantic axes must use the nine known axis IDs")
    sources = result.get("sources", [])
    if type(sources) is not list or len(sources) > 100:
        raise ReadingError("CONTEXT_SOURCES", "Sources must be a bounded list of source references")
    for source in sources:
        if type(source) is not dict:
            raise ReadingError("CONTEXT_SOURCES", "Each source reference must be an object")
        for key in ("path", "repo", "ref", "sha256", "status", "pointer"):
            if key in source and type(source[key]) is not str:
                raise ReadingError("CONTEXT_SOURCES", "Source reference fields must be text")
        source_digest = source.get("sha256")
        if source_digest and (len(source_digest) != 64 or any(c not in "0123456789abcdef" for c in source_digest)):
            raise ReadingError("CONTEXT_SOURCES", "Source SHA-256 must be lower-case hex")
    return result


def _finish(record):
    record["reading_id"] = "reading:" + digest(record, max_bytes=MAX_READING_BYTES, max_nodes=100000, max_depth=64)
    return Observation(canonical(record, max_bytes=MAX_READING_BYTES, max_nodes=100000, max_depth=64))


def _record_base(identity_ref, kind, profile, context, reader):
    definition = profile.to_dict()
    return {"schema": READING_SCHEMA, "identity_ref": identity_ref, "kind": kind,
            "reader": reader, "profile": {"id": definition["id"], "version": definition["version"],
                "digest": profile.digest, "definition": definition},
            "context": context, "faces": {face: {"status": "UNKNOWN", "value": None,
                "role": face, "pointer": None} for face in FACES},
            "semantic_axes": {axis: {"status": "DECLARED", "value": context["semantic_axes"][axis]}
                if axis in context.get("semantic_axes", {}) else {"status": "UNKNOWN", "value": None}
                for axis in SEMANTIC_AXES},
            "qualification": "OBSERVED_REPRESENTATION_NOT_SEMANTIC_TRUTH_OR_AUTHORITY"}


@dataclass(frozen=True)
class Observation:
    """Immutable encoded observation; to_dict() never exposes mutable internals."""

    _json: bytes

    def to_dict(self):
        return json.loads(self._json)

    @classmethod
    def from_dict(cls, value, *, registry=None):
        raw = json.loads(canonical(value, max_bytes=MAX_READING_BYTES, max_nodes=100000, max_depth=64))
        if type(raw) is not dict or raw.get("schema") != READING_SCHEMA:
            raise ReadingError("READING_SCHEMA", "Unsupported artifact reading schema")
        reading_id = raw.get("reading_id")
        unsigned = {key: item for key, item in raw.items() if key != "reading_id"}
        if type(reading_id) is not str or reading_id != "reading:" + digest(unsigned, max_bytes=MAX_READING_BYTES, max_nodes=100000, max_depth=64):
            raise ReadingError("READING_DIGEST", "Reading digest does not match its complete record")
        profile = raw.get("profile")
        if type(profile) is not dict or type(profile.get("definition")) is not dict:
            raise ReadingError("PROFILE_SCHEMA", "Reading must retain its exact versioned profile definition")
        if raw.get("status") == "READ":
            rebuilt = observe_value(raw.get("payload"), raw.get("identity_ref"), kind=raw.get("kind"),
                                    profile=profile["definition"], context=raw.get("context"), registry=registry)
        elif raw.get("status") == "UNSUPPORTED":
            # The refused Python value is deliberately not serialized. Validate
            # the restricted unknown receipt, without inventing a source value
            # or changing an unreadable object into a removed object.
            identity_ref = text(raw.get("identity_ref"), "identity_ref")
            kind = text(raw.get("kind"), "reader kind", limit=128)
            selected = coerce_profile(profile["definition"])
            declared = _context(raw.get("context"))
            readers = ReaderRegistry() if registry is None else registry
            if type(readers) is not ReaderRegistry:
                raise ReadingError("READER_CONFIG", "Registry must be an explicit ReaderRegistry")
            adapter = readers.resolve(kind)
            reader = {"id": adapter[0], "version": adapter[1]} if adapter else {"id": None, "version": None}
            diagnostics = raw.get("diagnostics")
            if type(diagnostics) is not list or len(diagnostics) != 1 or type(diagnostics[0]) is not dict or set(diagnostics[0]) != {"code", "message"}:
                raise ReadingError("READING_DERIVATION", "Unsupported reading requires one explicit diagnostic")
            text(diagnostics[0]["code"], "diagnostic code", limit=128)
            text(diagnostics[0]["message"], "diagnostic message")
            record = _record_base(identity_ref, kind, selected, declared, reader)
            record.update(status="UNSUPPORTED", content_digest=None, payload=None, facts={}, diagnostics=diagnostics)
            rebuilt = _finish(record)
        else:
            raise ReadingError("READING_STATUS", "Unsupported observation status")
        if canonical(rebuilt.to_dict(), max_bytes=MAX_READING_BYTES, max_nodes=100000, max_depth=64) != canonical(raw, max_bytes=MAX_READING_BYTES, max_nodes=100000, max_depth=64):
            raise ReadingError("READING_DERIVATION", "Reading facts, profile pins or metadata cannot be reproduced by this reader")
        return rebuilt

    @property
    def identity_ref(self): return self.to_dict()["identity_ref"]

    @property
    def reading_id(self): return self.to_dict()["reading_id"]

    @property
    def content_digest(self): return self.to_dict()["content_digest"]

    @property
    def status(self): return self.to_dict()["status"]


def observe_value(value, identity_ref, *, kind="json_value", profile=None, context=None, registry=None):
    """Read exact JSON without importing, instantiating or inspecting source objects.

identity_ref is a caller-owned stable identity, not a content hash or a locator.
Context (including source references and semantic axes) remains declared.
The operation is pure unless an integrator explicitly registers a host callback.
"""
    text(identity_ref, "identity_ref")
    text(kind, "reader kind", limit=128)
    selected = coerce_profile(profile)
    declared = _context(context)
    readers = ReaderRegistry() if registry is None else registry
    if type(readers) is not ReaderRegistry:
        raise ReadingError("READER_CONFIG", "Registry must be an explicit ReaderRegistry")
    adapter = readers.resolve(kind)
    reader = {"id": adapter[0], "version": adapter[1]} if adapter else {"id": None, "version": None}
    record = _record_base(identity_ref, kind, selected, declared, reader)
    try:
        # Validate before invoking any host adapter; Python subclasses are refused.
        payload = json.loads(canonical(value))
        if adapter is None:
            raise ReadingError("UNSUPPORTED_READER", "No explicit reader is registered for this kind")
        facts = json.loads(canonical(adapter[2](payload), max_bytes=128 * 1024))
        if type(facts) is not dict:
            raise ReadingError("READER_RESULT", "A host reader must return a bounded facts object")
    except ReadingError as error:
        record.update(status="UNSUPPORTED", content_digest=None, payload=None, facts={},
                      diagnostics=[{"code": error.code, "message": str(error)}])
        return _finish(record)
    # Hash what was read, before any adapter can alter its input copy.
    content = json.loads(canonical(value))
    record.update(status="READ", content_digest=digest(content), payload=content, facts=facts, diagnostics=[])
    expected = declared.get("expected_content_digest")
    if expected is not None and expected != record["content_digest"]:
        record["diagnostics"].append({"code": "CONTENT_PIN_MISMATCH", "message": "Read content differs from the explicit expected digest",
                                      "expected": expected, "actual": record["content_digest"]})
    record["faces"]["identity"].update(status="READ", value=identity_ref)
    record["faces"]["provenance"].update(status="READ", value={"reader": reader, "content_digest": record["content_digest"]})
    for face, binding in selected.to_dict()["face_bindings"].items():
        known, item = pointer(content, binding["pointer"])
        record["faces"][face] = {"status": "READ" if known else "UNKNOWN", "value": item if known else None,
                                 "role": binding.get("role", face), "pointer": binding["pointer"]}
    return _finish(record)
