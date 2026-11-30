"""Exact JSON values only: inspecting arbitrary Python objects is not a reader.

Do not replace exact type checks with isinstance, deepcopy, repr or getattr.
Those operations can execute user-defined Python methods before validation.
"""
from __future__ import annotations

import hashlib
import json
import math

MAX_BYTES = 1024 * 1024
MAX_NODES = 20000
MAX_DEPTH = 32


class ReadingError(ValueError):
    """A bounded, public diagnostic without a representation of unsafe data."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def canonical(value, *, max_bytes=MAX_BYTES, max_nodes=MAX_NODES, max_depth=MAX_DEPTH) -> bytes:
    """Validate a finite JSON tree, then produce deterministic UTF-8 bytes.

The byte budget also counts repeated references; acyclic aliases are allowed.
No canonical representation is claimed for arbitrary IEEE/platform languages.
This is the versioned Python Studio JSON encoding (sort_keys, no spaces).
"""
    nodes, used = 0, 0

    def visit(item, depth, ancestors):
        nonlocal nodes, used
        nodes += 1
        if nodes > max_nodes or depth > max_depth:
            raise ReadingError("INPUT_LIMIT", "JSON exceeds the depth or node budget")
        typ = type(item)
        if typ is dict or typ is list:
            identity = id(item)
            if identity in ancestors:
                raise ReadingError("CYCLIC_INPUT", "A JSON reading cannot contain object cycles")
            ancestors = ancestors | {identity}
            used += 2 + len(item)
            if typ is dict:
                for key, child in item.items():
                    if type(key) is not str:
                        raise ReadingError("JSON_KEY", "JSON object keys must be exact strings")
                    scalar(key)
                    visit(child, depth + 1, ancestors)
            else:
                for child in item:
                    visit(child, depth + 1, ancestors)
        elif item is None or typ in (str, int, float, bool):
            scalar(item)
        else:
            raise ReadingError("UNSUPPORTED_PYTHON_TYPE", "Unsupported Python instance; register a safe explicit reader")
        if used > max_bytes:
            raise ReadingError("INPUT_LIMIT", "JSON exceeds the byte budget")

    def scalar(item):
        nonlocal used
        if type(item) is float and not math.isfinite(item):
            raise ReadingError("NONFINITE_VALUE", "JSON numbers must be finite")
        if type(item) is int and item.bit_length() > 12000:
            raise ReadingError("INPUT_LIMIT", "Integer exceeds the decimal representation budget")
        if type(item) is str:
            if len(item) > max_bytes:
                raise ReadingError("INPUT_LIMIT", "String exceeds the byte budget")
            if "\0" in item:
                raise ReadingError("INVALID_TEXT", "NUL is not supported in reading text")
        try:
            encoded = json.dumps(item, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        except (UnicodeError, ValueError, OverflowError) as error:
            raise ReadingError("INVALID_JSON", "JSON scalar cannot be encoded as UTF-8") from error
        used += len(encoded)

    visit(value, 0, frozenset())
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")
    except (UnicodeError, ValueError, OverflowError) as error:
        raise ReadingError("INVALID_JSON", "JSON cannot be encoded as UTF-8") from error
    if len(encoded) > max_bytes:
        raise ReadingError("INPUT_LIMIT", "JSON exceeds the byte budget")
    return encoded


def json_copy(value):
    return json.loads(canonical(value))


def digest(value, *, max_bytes=MAX_BYTES, max_nodes=MAX_NODES, max_depth=MAX_DEPTH):
    return hashlib.sha256(canonical(value, max_bytes=max_bytes, max_nodes=max_nodes, max_depth=max_depth)).hexdigest()


def text(value, name, *, limit=4096):
    if type(value) is not str or not value.strip() or len(value) > limit or "\0" in value:
        raise ReadingError("INVALID_CONFIG", name + " requires nonempty bounded text")
    try:
        value.encode("utf-8")
    except UnicodeError as error:
        raise ReadingError("INVALID_CONFIG", name + " requires valid UTF-8") from error
    return value


def pointer(value, address):
    """Strict RFC 6901 pointers; no property traversal, coercion or '-' lookup."""
    if type(address) is not str or len(address) > 4096:
        raise ReadingError("PROFILE_POINTER", "A pointer must be bounded text")
    if address == "":
        return True, value
    if not address.startswith("/"):
        raise ReadingError("PROFILE_POINTER", "A JSON pointer must be empty or start with /")
    tokens = []
    for token in address[1:].split("/"):
        index = 0
        while index < len(token):
            if token[index] == "~":
                if index + 1 >= len(token) or token[index + 1] not in "01":
                    raise ReadingError("PROFILE_POINTER", "Only ~0 and ~1 escapes are supported")
                index += 1
            index += 1
        token = token.replace("~1", "/").replace("~0", "~")
        tokens.append(token)
    item = value
    for token in tokens:
        if type(item) is dict and token in item:
            item = item[token]
        elif type(item) is list and token.isascii() and token.isdecimal() and (token == "0" or not token.startswith("0")):
            if len(token) > 8 or int(token) >= len(item):
                return False, None
            item = item[int(token)]
        else:
            return False, None
    return True, item


def json_type(value):
    return {type(None): "any", bool: "boolean", int: "integer", float: "number",
            str: "string", list: "array", dict: "object"}.get(type(value))


def type_matches(value, expected):
    actual = json_type(value)
    return expected == "any" or actual == expected or (actual == "integer" and expected == "number")
