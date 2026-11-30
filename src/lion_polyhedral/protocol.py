"""Candidate payload only; no alteration of the existing CommunicationEnvelope."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from .model import Artifact, Invalid, canonical, digest, _exact, _text, _sha


def _has_authority_key(value) -> bool:
    if isinstance(value, dict):
        return any("authority" in k.lower() or _has_authority_key(v) for k, v in value.items())
    return isinstance(value, list) and any(_has_authority_key(v) for v in value)


def delta_message(message_id: str, artifact: Artifact, next_revision: str, changes: dict, context_ref: str, shared_context_digest: str, projection_digest: str) -> dict:
    """payload_bytes_sha256 binds UTF-8 canonical changes bytes in this demo."""
    return dict(schema="lion.polyhedral.message.candidate.v1", message_id=message_id, operation="propose_delta",
                artifact_id=artifact.artifact_id, base_revision=artifact.revision, next_revision=next_revision,
                context=dict(ref=context_ref, shared_context_digest=shared_context_digest, projection_digest=projection_digest),
                changes=deepcopy(changes), payload_bytes_sha256=sha256(canonical(changes).encode("utf-8")).hexdigest())


class OfflineReducer:
    """Updates a local candidate, never production state or authority.

    Cached terminal results are idempotent. needs_context can be retried after the
    exact context binding arrives. Message collision checks still apply to retries.
    Only contract_ref/faces/payload are mutable; topology needs full Mosaic validation.
    """
    def __init__(self, artifact: Artifact, contexts: dict[str, dict] | None = None):
        self.current = artifact
        self.contexts = deepcopy(contexts or {})
        self.seen: dict[str, str] = {}
        self.results: dict[str, dict] = {}
        self.history = [artifact]

    def apply(self, message: dict) -> dict:
        _exact(message, {"schema", "message_id", "operation", "artifact_id", "base_revision", "next_revision", "context", "changes", "payload_bytes_sha256"})
        _text(message["message_id"], "message id")
        mid, fingerprint = message["message_id"], digest(message)
        if mid in self.seen and self.seen[mid] != fingerprint:
            raise Invalid("message ID collision")
        if mid in self.results:
            return dict(status="duplicate", original=deepcopy(self.results[mid]))
        self.seen[mid] = fingerprint
        if message["schema"] != "lion.polyhedral.message.candidate.v1" or message["operation"] != "propose_delta":
            raise Invalid("unknown candidate operation")
        if _has_authority_key(message["changes"]):
            raise Invalid("semantic delta cannot mutate authority")
        changes = message["changes"]
        _exact(changes, set(), {"contract_ref", "faces", "payload"})
        _sha(message["payload_bytes_sha256"])
        if message["payload_bytes_sha256"] != sha256(canonical(changes).encode("utf-8")).hexdigest():
            raise Invalid("payload byte digest mismatch")
        context = message["context"]
        _exact(context, {"ref", "shared_context_digest", "projection_digest"})
        _text(context["ref"], "context ref")
        _sha(context["shared_context_digest"])
        _sha(context["projection_digest"])
        expected = {k: context[k] for k in ("shared_context_digest", "projection_digest")}
        if self.contexts.get(context["ref"]) != expected:
            return dict(status="needs_context", context=deepcopy(context))
        if message["artifact_id"] != self.current.artifact_id or message["base_revision"] != self.current.revision:
            result = dict(status="conflict", reason="stale_base_or_wrong_artifact", current=self.current.ref)
        else:
            _text(message["next_revision"], "next revision")
            if message["next_revision"] == message["base_revision"]:
                raise Invalid("a new specification requires a new revision")
            if any(a.revision == message["next_revision"] for a in self.history):
                raise Invalid("revision reuse")
            semantic = self.current.semantic
            semantic.update(deepcopy(changes))
            semantic["revision"] = message["next_revision"]
            candidate = Artifact(canonical(semantic), self.current._display_json)
            self.current = candidate
            self.history.append(candidate)
            result = dict(status="candidate_applied_offline", artifact=candidate.ref, effect="local_candidate_only")
        self.results[mid] = deepcopy(result)
        return result
