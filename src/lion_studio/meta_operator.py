"""Operator-only controls for Studio's guarded source processes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import secrets
import time

from .meta_sbom import MetaSbom
from .source_workspace import source_writer_lock
from .workspace_db import connect_workspace

ACTIONS = ("approve", "revoke", "pause", "resume", "enroll")
CODE_SECONDS = 300


class OperatorCodeRequired(ValueError):
    pass


def checked_command(action, digest, generation):
    if action not in ACTIONS or type(generation) is not int or generation < 0:
        raise ValueError("META_SBOM_COMMAND_OR_GENERATION_INVALID")
    if action in ("approve", "revoke"):
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("META_SBOM_DIGEST_REQUIRED")
    elif digest is not None:
        raise ValueError("META_SBOM_UNEXPECTED_DIGEST")


def _binding(workspace, root, action, digest, generation):
    identity = root.stat()
    fields = [str(workspace), str(root), identity.st_dev, identity.st_ino, action, digest, generation]
    return hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()


def _start_codes(db):
    db.execute("BEGIN IMMEDIATE")
    db.execute("""CREATE TABLE IF NOT EXISTS meta_sbom_operator_codes(
        code_hash TEXT PRIMARY KEY, binding TEXT NOT NULL, expires_at INTEGER NOT NULL)""")
    db.execute("DELETE FROM meta_sbom_operator_codes WHERE expires_at <= ?", (int(time.time()),))


def issue_web_code(workspace, root, action, digest, generation):
    checked_command(action, digest, generation)
    if action == "enroll":
        raise ValueError("META_SBOM_ENROLL_IN_LOCAL_CLI")
    workspace, root = Path(workspace).resolve(), Path(root).resolve(strict=True)
    with source_writer_lock(workspace, root):
        if MetaSbom(workspace, root).status()["generation"] != generation:
            raise ValueError("META_SBOM_STALE_GENERATION")
        code = secrets.token_urlsafe(32)
        code_hash = hashlib.sha256(code.encode("ascii")).hexdigest()
        expires_at = int(time.time()) + CODE_SECONDS
        with connect_workspace(workspace) as db:
            _start_codes(db)
            db.execute("INSERT INTO meta_sbom_operator_codes VALUES(?,?,?)",
                       (code_hash, _binding(workspace, root, action, digest, generation), expires_at))
    return code


def web_control(workspace, root, body, code):
    if not isinstance(body, dict) or set(body) - {"action", "digest", "expected_generation"}:
        raise ValueError("META_SBOM_CONTROL_FIELDS_INVALID")
    action, digest, generation = body.get("action"), body.get("digest"), body.get("expected_generation")
    checked_command(action, digest, generation)
    if action == "enroll" or not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", code):
        raise OperatorCodeRequired("META_SBOM_OPERATOR_CODE_REQUIRED")
    workspace, root = Path(workspace).resolve(), Path(root).resolve(strict=True)
    key = hashlib.sha256(code.encode("ascii")).hexdigest()
    with source_writer_lock(workspace, root):
        with connect_workspace(workspace) as db:
            _start_codes(db)
            removed = db.execute(
                "DELETE FROM meta_sbom_operator_codes WHERE code_hash=? AND binding=? AND expires_at>?",
                (key, _binding(workspace, root, action, digest, generation), int(time.time()))
            ).rowcount
        if removed != 1:
            raise OperatorCodeRequired("META_SBOM_OPERATOR_CODE_INVALID_OR_EXPIRED")
        return MetaSbom(workspace, root).control(action, digest=digest, expected_generation=generation)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Monitoruj i zatwierdzaj procesy zmiany źródeł Studio.")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Katalog źródłowy chroniony przez wykonawcę")
    parser.add_argument("--workspace", type=Path, help="Katalog danych Studio (domyślnie ROOT/workspace)")
    commands = parser.add_subparsers(dest="command", required=True)
    status = commands.add_parser("status")
    status.add_argument("--request-offset", type=int, default=0)
    status.add_argument("--event-offset", type=int, default=0)
    for name in (*ACTIONS, "web-code"):
        sub = commands.add_parser(name)
        if name == "web-code":
            sub.add_argument("action", choices=[a for a in ACTIONS if a != "enroll"])
        sub.add_argument("--generation", required=True, type=int)
        if name in ("approve", "revoke", "web-code"):
            sub.add_argument("--digest")
    args = parser.parse_args(argv)
    root = args.root.resolve(strict=True)
    workspace = (args.workspace or root / "workspace").resolve()
    if args.command == "status":
        result = MetaSbom(workspace, root).status(request_offset=args.request_offset, event_offset=args.event_offset)
    elif args.command == "web-code":
        print(issue_web_code(workspace, root, args.action, args.digest, args.generation))
        return 0
    else:
        digest = getattr(args, "digest", None)
        checked_command(args.command, digest, args.generation)
        with source_writer_lock(workspace, root):
            result = MetaSbom(workspace, root).control(args.command, digest=digest, expected_generation=args.generation)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0
