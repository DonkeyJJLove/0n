"""Studio's offline entry point for canonical R24 conversation data."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

from . import conversation_domain as domain
from . import conversation_schema as schema
from . import offline_chat

# SQLite's application_id marks databases created specifically by this utility.
APP_ID = int.from_bytes(b"0R24", "big")
WRITES = {"create", "append"}
VIEWS = {"get": domain.get_conversation, "lineage": domain.lineage,
         "lanes": domain.list_lanes, "bridges": domain.list_bridges,
         "messages": offline_chat.transcript}


def connect(path, mode):
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode,
                                 uri=True, timeout=12, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    if mode == "ro":
        connection.execute("PRAGMA query_only=ON")
    return connection


def ensure_dedicated(connection):
    marker = connection.execute("PRAGMA application_id").fetchone()[0]
    if marker != APP_ID:
        raise ValueError("Zapis wymaga osobnej bazy utworzonej poleceniem init.")


def initialize(path):
    if path.exists():
        with closing(connect(path, "ro")) as db:
            ensure_dedicated(db)
            return schema.verify_conversation_schema(db)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".studio-r24-",
                                    suffix=".sqlite3", delete=False) as temp:
        candidate = Path(temp.name)
    try:
        with closing(connect(candidate, "rw")) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(f"PRAGMA application_id={APP_ID}")
            schema.migrate_conversation_schema(db)
            db.commit()
        # Publish the fully created DB without replacing an existing object.
        try:
            os.link(candidate, path)
        except FileExistsError:
            pass
        with closing(connect(path, "ro")) as db:
            ensure_dedicated(db)
            return schema.verify_conversation_schema(db)
    finally:
        candidate.unlink(missing_ok=True)


def cli_parser():
    parser = argparse.ArgumentParser(description="Księga rozmów R24 w SQLite")
    parser.add_argument("--db", type=Path, required=True, help="Ścieżka do bazy SQLite")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Utwórz osobną bazę dla zapisów tego narzędzia")
    commands.add_parser("verify", help="Sprawdź kontrakt schematu i klucze obce")
    listings = commands.add_parser("list", help="Wyświetl rozmowy")
    listings.add_argument("--mission")
    listings.add_argument("--limit", type=int, default=100)
    for name in sorted(VIEWS):
        commands.add_parser(name).add_argument("conversation_id")
    events = commands.add_parser("events", help="Odczytaj zdarzenia od wybranej sekwencji")
    events.add_argument("conversation_id")
    events.add_argument("--after", type=int, default=0)
    events.add_argument("--limit", type=int, default=100)
    create = commands.add_parser("create", help="Utwórz lokalną rozmowę")
    create.add_argument("--key", required=True, help="Identyfikator operacji do powtórzeń")
    create.add_argument("--id", help="Opcjonalny identyfikator nowej rozmowy")
    create.add_argument("--title", required=True)
    create.add_argument("--mission")
    append = commands.add_parser("append", help="Zapisz wiadomość użytkownika i zdarzenie PERSISTED")
    append.add_argument("conversation_id")
    append.add_argument("--key", required=True, help="Identyfikator zapisu wiadomości")
    append.add_argument("--text", required=True)
    append.add_argument("--route", choices=["LOCAL", "SAAS", "DUAL"], default="LOCAL",
                        help="Oznaczenie ścieżki w lokalnym zapisie")
    context = append.add_mutually_exclusive_group(required=True)
    context.add_argument("--context-file", type=Path, help="Plik ze wspólnym kontekstem")
    context.add_argument("--context-sha256", help="Znany SHA-256 bajtów wspólnego kontekstu")
    return parser


def execute(args):
    path = args.db.absolute()
    command = args.command
    if command == "init":
        return initialize(path)
    if command in WRITES:
        # Resolve and confirm ownership on a read-only connection before opening
        # a write transaction, even when passed a foreign project database.
        with closing(connect(path, "ro")) as reader:
            ensure_dedicated(reader)
    with closing(connect(path, "rw" if command in WRITES else "ro")) as db:
        if command in WRITES:
            db.execute("BEGIN IMMEDIATE")
            ensure_dedicated(db)
        receipt = schema.verify_conversation_schema(db)
        if command == "verify":
            return receipt
        if command == "list":
            return domain.list_conversations(db, args.limit, args.mission)
        if command in VIEWS:
            return VIEWS[command](db, args.conversation_id)
        if command == "events":
            if not 1 <= args.limit <= 500 or args.after < 0:
                raise ValueError("Wymagane: 1 ≤ limit ≤ 500 oraz after ≥ 0.")
            return offline_chat.delivery_events(db, {
                "conversation_id": args.conversation_id, "consumer_id": "studio-r24-cli",
                "after": args.after, "limit": args.limit,
            })
        if command == "create":
            result = domain.create_conversation(db, {
                "conversation_id": args.id, "idempotency_key": args.key,
                "title": args.title, "mission_id": args.mission,
            })
        elif command == "append":
            context_digest = args.context_sha256
            if args.context_file is not None:
                digest = sha256()
                with args.context_file.open("rb") as context:
                    for block in iter(lambda: context.read(65536), b""):
                        digest.update(block)
                context_digest = digest.hexdigest()
            plan = offline_chat.prepare_chat(db, {
                "conversation_id": args.conversation_id, "client_request_id": args.key,
                "message": args.text, "route": args.route, "shared_context_digest": context_digest,
            })
            result = {k: plan[k] for k in (
                "conversation_id", "binding_epoch", "mission_id", "route", "client_request_id",
                "correlation_id", "causation_id", "context_digest", "shared_context_digest",
                "legs", "idempotent_replay", "authority_effect",
            )}
            result["delivery_state"] = "PERSISTED"
        else:
            raise ValueError("Nieznane polecenie")
        db.commit()
        return result


def main():
    args = cli_parser().parse_args()
    try:
        result = execute(args)
    except (OSError, sqlite3.Error, RuntimeError, ValueError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0
