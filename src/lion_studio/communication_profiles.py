"""Immutable prompt profiles are cognitive roles, never material workers."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import re

from .workspace_db import connect_workspace


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()


BUILTINS = (
    {"id": "drone.architect", "revision": 1, "title": "Dron architekt", "purpose": "DRONE",
     "instructions": "Analyze the supplied artifact, its contracts and dependencies. Separate observed source facts from hypotheses. Propose a bounded architectural change, its consumer, validation and rollback. Return a proposal only; never claim changes were executed."},
    {"id": "drone.verifier", "revision": 1, "title": "Dron weryfikator", "purpose": "DRONE",
     "instructions": "Independently challenge the supplied claim. Identify source scope, missing evidence and a concrete counterexample or falsification test. Preserve uncertainty and provenance. Model agreement is not independent execution evidence. Return a proposal only."},
    {"id": "lpcl.proposer", "revision": 1, "title": "Projektant propozycji LPCL", "purpose": "LPCL",
     "instructions": "Draft an LPCL program proposal from the supplied objective and exact parser/template context. If the actual dialect or capability binding is missing, report the missing inputs; do not invent phase enums or execution contracts. Specify bounded phases, owner, inputs, outputs, effect ceiling, completion, recovery and tests. Generated LPCL is unvalidated proposal text. Do not register, activate, execute or grant authority."},
)


def validate_profile(body):
    if not isinstance(body, dict) or set(body) != {"id", "revision", "title", "purpose", "instructions"}:
        raise ValueError("COMMUNICATION_PROFILE_FIELDS")
    if not isinstance(body["id"], str) or not re.fullmatch(r"[a-z][a-z0-9_.-]{2,79}", body["id"]):
        raise ValueError("COMMUNICATION_PROFILE_ID")
    if type(body["revision"]) is not int or not 1 <= body["revision"] <= 1000000:
        raise ValueError("COMMUNICATION_PROFILE_REVISION")
    if body["purpose"] not in ("DRONE", "LPCL"):
        raise ValueError("COMMUNICATION_PROFILE_PURPOSE")
    for field, maximum in (("title", 160), ("instructions", 2400)):
        if not isinstance(body[field], str) or not body[field].strip() or len(body[field]) > maximum or "\0" in body[field]:
            raise ValueError("COMMUNICATION_PROFILE_" + field.upper())
    value = deepcopy(body)
    value.update(profile_ref=body["id"] + "@" + str(body["revision"]), prompt_digest=digest(body),
                 qualification="PROMPT_PROFILE_NOT_RUNTIME_WORKER", authority_effect="NONE")
    return value


class PromptProfiles:
    def __init__(self, workspace):
        self.workspace = workspace
        with connect_workspace(workspace) as db:
            db.execute("CREATE TABLE IF NOT EXISTS communication_profiles (profile_ref TEXT PRIMARY KEY, digest TEXT NOT NULL, document TEXT NOT NULL)")
        for value in BUILTINS:
            self.save(value)

    def save(self, body):
        value = validate_profile(body)
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT digest FROM communication_profiles WHERE profile_ref=?", (value["profile_ref"],)).fetchone()
            if previous and previous[0] != value["prompt_digest"]:
                raise ValueError("COMMUNICATION_PROFILE_IMMUTABLE_REVISION")
            db.execute("INSERT OR IGNORE INTO communication_profiles VALUES(?,?,?)", (value["profile_ref"], value["prompt_digest"], canonical(value)))
        return deepcopy(value)

    def get(self, reference):
        if not isinstance(reference, str):
            raise ValueError("COMMUNICATION_PROFILE_REFERENCE")
        with connect_workspace(self.workspace) as db:
            row = db.execute("SELECT document,digest FROM communication_profiles WHERE profile_ref=?", (reference,)).fetchone()
        if row is None:
            raise ValueError("COMMUNICATION_PROFILE_NOT_FOUND")
        value = json.loads(row[0])
        raw = {key: value[key] for key in ("id", "revision", "title", "purpose", "instructions")}
        if validate_profile(raw)["prompt_digest"] != row[1]:
            raise ValueError("COMMUNICATION_PROFILE_DIGEST_MISMATCH")
        return value

    def list(self):
        with connect_workspace(self.workspace) as db:
            refs = [row[0] for row in db.execute("SELECT profile_ref FROM communication_profiles ORDER BY profile_ref")]
        return [self.get(reference) for reference in refs]
