"""Versioned reading rules: explicit JSON pointers, 14 roles and typed ports."""
from __future__ import annotations

from dataclasses import dataclass
import json

from ..model import FACES, PARAMETER_TYPES, DIRECTIONS
from .safety import canonical, digest, pointer, text, ReadingError

PROFILE_SCHEMA = "lion.reading-profile/v1"
GEOMETRY_PROFILE = "truncated-octahedron-14"
SEMANTIC_AXES = ("T", "S", "R", "E", "I", "F", "A", "P", "D")


@dataclass(frozen=True)
class ReadingProfile:
    """Immutable content; callers receive a fresh JSON tree with to_dict()."""

    _json: bytes

    @classmethod
    def from_dict(cls, data):
        raw = json.loads(canonical(data, max_bytes=128 * 1024))
        if type(raw) is not dict:
            raise ReadingError("PROFILE_SCHEMA", "A reading profile must be an object")
        allowed = {"schema", "id", "version", "geometry", "face_bindings", "parameter_bindings", "ports"}
        if set(raw) - allowed:
            raise ReadingError("PROFILE_FIELD", "Unknown profile fields must be versioned explicitly")
        if raw.get("schema") != PROFILE_SCHEMA or raw.get("geometry") != GEOMETRY_PROFILE:
            raise ReadingError("PROFILE_SCHEMA", "Unsupported reading schema or geometry profile")
        text(raw.get("id"), "profile.id", limit=512)
        text(raw.get("version"), "profile.version", limit=128)
        faces = raw.setdefault("face_bindings", {})
        parameters = raw.setdefault("parameter_bindings", {})
        ports = raw.setdefault("ports", [])
        if type(faces) is not dict or set(faces) - set(FACES):
            raise ReadingError("PROFILE_FACE", "Face bindings must use the existing 14 face IDs")
        for face, binding in faces.items():
            if type(binding) is not dict or set(binding) - {"pointer", "role"} or "pointer" not in binding:
                raise ReadingError("PROFILE_FACE", "A face binding requires pointer and optional role")
            pointer(None, binding["pointer"])
            if "role" in binding:
                text(binding["role"], "face role", limit=256)
        if type(parameters) is not dict or len(parameters) > 100:
            raise ReadingError("PROFILE_PARAMETER", "At most 100 parameter bindings are supported")
        for name, binding in parameters.items():
            text(name, "parameter name", limit=256)
            if type(binding) is not dict or set(binding) - {"pointer", "type", "unit", "schema_ref"}:
                raise ReadingError("PROFILE_PARAMETER", "Invalid parameter binding")
            if not {"pointer", "type", "unit"} <= set(binding):
                raise ReadingError("PROFILE_PARAMETER", "A parameter requires pointer, type and unit")
            pointer(None, binding["pointer"])
            if type(binding["type"]) is not str or binding["type"] not in PARAMETER_TYPES:
                raise ReadingError("PROFILE_PARAMETER", "Unsupported parameter type")
            if type(binding["unit"]) is not str or len(binding["unit"]) > 256:
                raise ReadingError("PROFILE_PARAMETER", "A parameter unit must be explicit text; empty means unspecified")
            if "schema_ref" in binding:
                text(binding["schema_ref"], "parameter schema_ref")
        if type(ports) is not list or len(ports) > 200:
            raise ReadingError("PROFILE_PORT", "At most 200 explicitly declared ports are supported")
        identities = set()
        for port in ports:
            if type(port) is not dict or set(port) - {"id", "face", "direction", "parameter", "schema_ref", "contract_ref"}:
                raise ReadingError("PROFILE_PORT", "Invalid port binding")
            text(port.get("id"), "port.id", limit=256)
            if type(port.get("face")) is not str or type(port.get("direction")) is not str or port.get("face") not in FACES or port.get("direction") not in DIRECTIONS:
                raise ReadingError("PROFILE_PORT", "A port requires a known face and direction")
            if type(port.get("parameter")) is not str or port.get("parameter") not in parameters:
                raise ReadingError("PROFILE_PORT", "A port must bind a profile parameter")
            pair = (port["face"], port["id"])
            if pair in identities:
                raise ReadingError("PROFILE_PORT", "Duplicate port on the same face")
            identities.add(pair)
            for field in ("schema_ref", "contract_ref"):
                if field in port:
                    text(port[field], field)
        return cls(canonical(raw, max_bytes=128 * 1024))

    def to_dict(self):
        return json.loads(self._json)

    @property
    def digest(self):
        return digest(self.to_dict())


def default_profile():
    return ReadingProfile.from_dict({"schema": PROFILE_SCHEMA, "id": "lion.reader.explicit-json",
                                     "version": "1.0", "geometry": GEOMETRY_PROFILE})


def coerce_profile(profile=None):
    if profile is None:
        return default_profile()
    # Revalidate even an explicitly constructed dataclass with malformed bytes.
    if type(profile) is ReadingProfile:
        return ReadingProfile.from_dict(profile.to_dict())
    return ReadingProfile.from_dict(profile)
