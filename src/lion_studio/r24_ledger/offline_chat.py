"""Offline R24 persistence from ai_platform. This adaptation selects original SQLite
functions and their constants, and repackages imports for Studio. External
provider dispatch is outside this module. See SOURCE.json and LICENSE.txt.
"""
from __future__ import annotations

from hashlib import sha256
import json
import re
import sqlite3
import time
import uuid
from typing import Any, Mapping

from .conversation_domain import ConversationConflict, ConversationDomainError, ConversationNotFound
from .cognitive_continuity import CognitiveContinuityContractError, validate_synchronization_checkpoint
from .attachment_projection import AttachmentProjectionError
from .attachment_ingestion import ingest_inline_attachments


ROUTES = frozenset({"LOCAL", "SAAS", "DUAL"})


_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,255}$")


_HEX64 = re.compile(r"^[0-9a-f]{64}$")


_NAMESPACE = uuid.UUID("cb90965e-f0b3-4c9d-bbec-825fe68eea0d")


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _digest(value: Any) -> str:
    return sha256(_canon(value).encode("utf-8")).hexdigest()


def _id(value: Any, name: str) -> str:
    value = str(value or "").strip()
    if _ID.fullmatch(value) is None:
        raise ConversationDomainError(name)
    return value


def _stable(prefix: str, *parts: str) -> str:
    return prefix + uuid.uuid5(_NAMESPACE, "|".join(parts)).hex


def _json(value: str) -> dict[str, Any]:
    try:
        parsed = json.loads(value or "{}")
    except Exception as error:
        raise ConversationConflict("message metadata invalid") from error
    return parsed if isinstance(parsed, dict) else {}


def _conversation(conn: sqlite3.Connection, conversation_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM conversations WHERE conversation_id=?",
        (conversation_id,),
    ).fetchone()
    if row is None:
        raise ConversationNotFound(conversation_id)
    return row


def _binding(conn: sqlite3.Connection, conversation_id: str) -> sqlite3.Row:
    row = conn.execute(
        """SELECT * FROM conversation_bindings
           WHERE conversation_id=? ORDER BY binding_epoch DESC LIMIT 1""",
        (conversation_id,),
    ).fetchone()
    if row is None:
        raise ConversationConflict("conversation binding missing")
    return row


def _canonical_history(conn: sqlite3.Connection, conversation_id: str) -> list[dict[str, str]]:
    rows = []
    for row in conn.execute(
        """SELECT role,content,metadata_json FROM conversation_messages
           WHERE conversation_id=? ORDER BY created_at,message_id""",
        (conversation_id,),
    ):
        meta = _json(row["metadata_json"])
        if not meta.get("canonical_context"):
            continue
        role = str(row["role"]).lower()
        if role not in {"user", "assistant"}:
            continue
        rows.append({"role": role, "content": str(row["content"])[:1400]})
    selected = []
    total = 0
    for item in reversed(rows[-8:]):
        size = len(item["content"])
        if total + size > 4200:
            break
        selected.append(item)
        total += size
    selected.reverse()
    return selected


def _next_sequence(conn: sqlite3.Connection, conversation_id: str, binding_epoch: int) -> int:
    return int(conn.execute(
        """SELECT COALESCE(MAX(sequence),0)+1 FROM conversation_delivery_events
           WHERE conversation_id=? AND binding_epoch=?""",
        (conversation_id, binding_epoch),
    ).fetchone()[0])


def _event(
    conn: sqlite3.Connection,
    *,
    event_id: str,
    conversation_id: str,
    binding_epoch: int,
    lane_id: str,
    message_id: str,
    participant_id: str | None,
    causation_id: str,
    correlation_id: str,
    context_digest: str,
    state: str,
    response_message_id: str | None,
    created_at: float,
) -> sqlite3.Row:
    existing = conn.execute(
        "SELECT * FROM conversation_delivery_events WHERE event_id=?",
        (event_id,),
    ).fetchone()
    if existing is not None:
        expected = (
            conversation_id, binding_epoch, lane_id, message_id, participant_id,
            causation_id, correlation_id, context_digest, state, response_message_id,
        )
        observed = (
            existing["conversation_id"], existing["binding_epoch"], existing["lane_id"],
            existing["message_id"], existing["participant_id"], existing["causation_id"],
            existing["correlation_id"], existing["context_digest"], existing["state"],
            existing["response_message_id"],
        )
        if observed != expected:
            raise ConversationConflict("delivery event identity conflict")
        return existing
    sequence = _next_sequence(conn, conversation_id, binding_epoch)
    conn.execute(
        """INSERT INTO conversation_delivery_events(
             event_id,conversation_id,binding_epoch,lane_id,message_id,participant_id,
             causation_id,correlation_id,context_digest,sequence,state,response_message_id,created_at
           ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            event_id, conversation_id, binding_epoch, lane_id, message_id, participant_id,
            causation_id, correlation_id, context_digest, sequence, state,
            response_message_id, created_at,
        ),
    )
    return conn.execute(
        "SELECT * FROM conversation_delivery_events WHERE event_id=?",
        (event_id,),
    ).fetchone()


def _request_rows(
    conn: sqlite3.Connection, conversation_id: str, correlation_id: str
) -> list[sqlite3.Row]:
    return list(conn.execute(
        """SELECT m.*,l.provider,l.provider_session_ref
           FROM conversation_messages m
           JOIN conversation_provider_lanes l
             ON l.conversation_id=m.conversation_id
            AND l.binding_epoch=m.binding_epoch
            AND l.lane_id=m.lane_id
           WHERE m.conversation_id=? AND m.correlation_id=? AND m.role='USER'
           ORDER BY CASE l.provider WHEN 'LOCAL' THEN 0 WHEN 'SAAS' THEN 1 ELSE 2 END,m.message_id""",
        (conversation_id, correlation_id),
    ))


def prepare_chat(
    conn: sqlite3.Connection,
    args: Mapping[str, Any],
    *,
    now: float | None = None,
) -> dict[str, Any]:
    if not isinstance(args, Mapping):
        raise ConversationDomainError("chat prepare schema")
    allowed = {"conversation_id", "message", "route", "client_request_id", "output_language", "shared_context_digest", "synchronization_checkpoint_digest", "synchronization_checkpoint", "attachments"}
    if set(args) - allowed:
        raise ConversationDomainError("chat prepare schema")
    conversation_id = _id(args.get("conversation_id"), "conversation_id")
    message = str(args.get("message") or "").strip()
    if not 1 <= len(message) <= 16000:
        raise ConversationDomainError("message")
    route = str(args.get("route") or "LOCAL").upper()
    if route not in ROUTES:
        raise ConversationDomainError("route")
    client_request_id = _id(args.get("client_request_id"), "client_request_id")
    output_language = str(args.get("output_language") or "auto")[:32]
    shared_context_digest = str(args.get("shared_context_digest") or "")
    if _HEX64.fullmatch(shared_context_digest) is None:
        raise ConversationDomainError("shared_context_digest")
    synchronization_checkpoint_digest = args.get("synchronization_checkpoint_digest")
    synchronization_checkpoint = args.get("synchronization_checkpoint")
    if synchronization_checkpoint_digest is not None:
        synchronization_checkpoint_digest = str(synchronization_checkpoint_digest)
        if _HEX64.fullmatch(synchronization_checkpoint_digest) is None:
            raise ConversationDomainError("synchronization_checkpoint_digest")
        if not isinstance(synchronization_checkpoint, Mapping):
            raise ConversationDomainError("synchronization_checkpoint")
        try:
            validate_synchronization_checkpoint(
                synchronization_checkpoint,
                mission_id=str(synchronization_checkpoint.get("mission_id") or ""),
                lpcl_digest=str(synchronization_checkpoint.get("lpcl_digest") or ""),
                source_head=str(synchronization_checkpoint.get("source_head") or ""),
                source_tree=str(synchronization_checkpoint.get("source_tree") or ""),
            )
        except CognitiveContinuityContractError as exc:
            raise ConversationDomainError("synchronization_checkpoint") from exc
        if synchronization_checkpoint.get("checkpoint_digest") != synchronization_checkpoint_digest:
            raise ConversationDomainError("synchronization checkpoint digest mismatch")
    elif synchronization_checkpoint is not None:
        raise ConversationDomainError("synchronization_checkpoint_digest required")
    conversation = _conversation(conn, conversation_id)
    if conversation["state"] == "FROZEN":
        raise ConversationConflict("frozen conversation cannot accept Model Chat")
    binding = _binding(conn, conversation_id)
    binding_epoch = int(binding["binding_epoch"])
    try:
        attachment_items = ingest_inline_attachments(
            args.get("attachments"), source_domain="PANEL", producer="LPCL_PANEL",
            mission_id=binding["mission_id"], conversation_id=conversation_id,
            assignment_id=None, generation=binding_epoch,
        )
    except AttachmentProjectionError as exc:
        raise ConversationDomainError("attachments: " + str(exc)) from exc
    attachment_manifest_digests = [
        item["manifest"]["manifest_digest"] for item in attachment_items
    ]
    correlation_id = _stable("corr-", conversation_id, str(binding_epoch), client_request_id)
    causation_id = _stable("cause-", conversation_id, str(binding_epoch), client_request_id)
    existing = _request_rows(conn, conversation_id, correlation_id)
    if existing:
        first_meta = _json(existing[0]["metadata_json"])
        if (
            first_meta.get("client_request_id") != client_request_id
            or first_meta.get("request_route") != route
            or first_meta.get("request_content_digest") != _digest(message)
            or first_meta.get("shared_context_digest") != shared_context_digest
            or first_meta.get("synchronization_checkpoint_digest") != synchronization_checkpoint_digest
            or first_meta.get("attachment_manifest_digests", []) != attachment_manifest_digests
        ):
            raise ConversationConflict("chat request idempotency conflict")
        history = first_meta.get("frozen_history")
        if not isinstance(history, list):
            raise ConversationConflict("frozen history missing")
        return {
            "conversation_id": conversation_id,
            "binding_epoch": binding_epoch,
            "mission_id": binding["mission_id"],
            "route": route,
            "client_request_id": client_request_id,
            "correlation_id": correlation_id,
            "causation_id": causation_id,
            "context_digest": existing[0]["context_digest"],
            "shared_context_digest": shared_context_digest,
            "synchronization_checkpoint_digest": synchronization_checkpoint_digest,
            "history": history,
            "message": message,
            "attachments": list(attachment_items),
            "attachment_manifest_digests": attachment_manifest_digests,
            "output_language": output_language,
            "legs": [
                {
                    "provider": row["provider"],
                    "lane_id": row["lane_id"],
                    "provider_session_ref": row["provider_session_ref"],
                    "message_id": row["message_id"],
                }
                for row in existing
            ],
            "idempotent_replay": True,
            "authority_effect": "NONE",
        }

    history = _canonical_history(conn, conversation_id)
    snapshot = {
        "shared_context_digest": shared_context_digest,
        "synchronization_checkpoint_digest": synchronization_checkpoint_digest,
        "conversation_id": conversation_id,
        "binding_epoch": binding_epoch,
        "history": history,
        "user": message,
        "attachment_manifest_digests": attachment_manifest_digests,
    }
    context_digest = _digest(snapshot)
    providers = ["LOCAL", "SAAS"] if route == "DUAL" else [route]
    t = float(time.time() if now is None else now)
    conn.execute("SAVEPOINT conversation_chat_prepare")
    try:
        legs = []
        for index, provider in enumerate(providers):
            suffix = correlation_id[-16:]
            lane_id = f"lane-{provider.lower()}-{suffix}"
            # Provider session identity is not invented at request preparation.
            # LOCAL uses a stateless HTTP request in the canonical runtime, while
            # SAAS obtains an attested broker binding only after a real response.
            provider_session_ref = None
            message_id = _stable("msg-user-", provider, conversation_id, correlation_id)
            conn.execute(
                """INSERT INTO conversation_provider_lanes(
                     conversation_id,binding_epoch,lane_id,provider,provider_session_ref,
                     state,context_digest,created_at,updated_at
                   ) VALUES(?,?,?,?,?,?,?,?,?)""",
                (
                    conversation_id, binding_epoch, lane_id, provider,
                    provider_session_ref, "ACTIVE", context_digest, t, t,
                ),
            )
            metadata = {
                "authority_effect": "NONE",
                "canonical_context": index == 0,
                "client_request_id": client_request_id,
                "request_route": route,
                "request_leg": provider,
                "request_content_digest": _digest(message),
                "shared_context_digest": shared_context_digest,
                "synchronization_checkpoint_digest": synchronization_checkpoint_digest,
                "synchronization_checkpoint": dict(synchronization_checkpoint) if isinstance(synchronization_checkpoint, Mapping) else None,
                "frozen_history": history,
                "attachment_manifests": [item["manifest"] for item in attachment_items],
                "attachment_manifest_digests": attachment_manifest_digests,
                "provider_session_ref": provider_session_ref,
            }
            conn.execute(
                """INSERT INTO conversation_messages(
                     message_id,conversation_id,binding_epoch,lane_id,role,content,
                     causation_id,correlation_id,context_digest,created_at,metadata_json
                   ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    message_id, conversation_id, binding_epoch, lane_id, "USER", message,
                    causation_id, correlation_id, context_digest, t, _canon(metadata),
                ),
            )
            event_id = _stable("evt-", "QUEUED", provider, conversation_id, correlation_id)
            _event(
                conn,
                event_id=event_id,
                conversation_id=conversation_id,
                binding_epoch=binding_epoch,
                lane_id=lane_id,
                message_id=message_id,
                participant_id=None,
                causation_id=causation_id,
                correlation_id=correlation_id,
                context_digest=context_digest,
                state="PERSISTED",
                response_message_id=None,
                created_at=t,
            )
            legs.append({
                "provider": provider,
                "lane_id": lane_id,
                "provider_session_ref": provider_session_ref,
                "message_id": message_id,
            })
        conn.execute("RELEASE SAVEPOINT conversation_chat_prepare")
    except BaseException:
        conn.execute("ROLLBACK TO SAVEPOINT conversation_chat_prepare")
        conn.execute("RELEASE SAVEPOINT conversation_chat_prepare")
        raise
    return {
        "conversation_id": conversation_id,
        "binding_epoch": binding_epoch,
        "mission_id": binding["mission_id"],
        "route": route,
        "client_request_id": client_request_id,
        "correlation_id": correlation_id,
        "causation_id": causation_id,
        "context_digest": context_digest,
        "shared_context_digest": shared_context_digest,
        "synchronization_checkpoint_digest": synchronization_checkpoint_digest,
        "history": history,
        "message": message,
        "attachments": list(attachment_items),
        "attachment_manifest_digests": attachment_manifest_digests,
        "output_language": output_language,
        "legs": legs,
        "idempotent_replay": False,
        "authority_effect": "NONE",
    }


def transcript(conn: sqlite3.Connection, conversation_id: str) -> dict[str, Any]:
    conversation_id = _id(conversation_id, "conversation_id")
    _conversation(conn, conversation_id)
    rows = []
    for row in conn.execute(
        """SELECT * FROM conversation_messages
           WHERE conversation_id=? ORDER BY created_at,message_id""",
        (conversation_id,),
    ):
        meta = _json(row["metadata_json"])
        if not meta.get("canonical_context"):
            continue
        item = dict(row)
        item["metadata"] = meta
        item.pop("metadata_json", None)
        rows.append(item)
    return {
        "conversation_id": conversation_id,
        "messages": rows,
        "authority_effect": "NONE",
    }


def delivery_events(
    conn: sqlite3.Connection,
    args: Mapping[str, Any],
) -> dict[str, Any]:
    conversation_id = _id(args.get("conversation_id"), "conversation_id")
    consumer_id = _id(args.get("consumer_id"), "consumer_id")
    limit = int(args.get("limit") or 100)
    if not 1 <= limit <= 500:
        raise ConversationDomainError("limit")
    binding = _binding(conn, conversation_id)
    binding_epoch = int(binding["binding_epoch"])
    supplied_after = args.get("after")
    if supplied_after is None:
        cursor = conn.execute(
            """SELECT last_sequence FROM conversation_delivery_cursors
               WHERE conversation_id=? AND binding_epoch=? AND consumer_id=?""",
            (conversation_id, binding_epoch, consumer_id),
        ).fetchone()
        after = int(cursor[0]) if cursor else 0
    else:
        after = int(supplied_after)
        if after < 0:
            raise ConversationDomainError("after")
    rows = []
    for event in conn.execute(
        """SELECT e.*,m.role AS response_role,m.content AS response_content,
                  m.metadata_json AS response_metadata_json
           FROM conversation_delivery_events e
           LEFT JOIN conversation_messages m ON m.message_id=e.response_message_id
           WHERE e.conversation_id=? AND e.binding_epoch=? AND e.sequence>?
           ORDER BY e.sequence,e.event_id LIMIT ?""",
        (conversation_id, binding_epoch, after, limit),
    ):
        item = dict(event)
        metadata_json = item.pop("response_metadata_json", None)
        if item.get("response_message_id"):
            item["response_message"] = {
                "message_id": item["response_message_id"],
                "role": item.pop("response_role"),
                "content": item.pop("response_content"),
                "metadata": _json(metadata_json or "{}"),
            }
        else:
            item.pop("response_role", None)
            item.pop("response_content", None)
            item["response_message"] = None
        rows.append(item)
    next_cursor = max([after] + [int(x["sequence"]) for x in rows])
    return {
        "conversation_id": conversation_id,
        "binding_epoch": binding_epoch,
        "consumer_id": consumer_id,
        "after": after,
        "events": rows,
        "next_cursor": next_cursor,
        "authority_effect": "NONE",
    }
