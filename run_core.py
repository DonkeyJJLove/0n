"""Structured CoreAPI CLI. Supply JSON on stdin; no shell syntax is interpreted."""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from lion_studio.routing_broker import MAX_BODY, RoutingBroker, RemoteRoutingBroker


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="LION CoreAPI structured CLI")
    parser.add_argument("command", choices=("list", "describe", "invoke", "pipeline", "status", "runs"))
    parser.add_argument("--workspace", default=str(Path(__file__).resolve().parent / "workspace"))
    parser.add_argument("--broker-url")
    parser.add_argument("--broker-token-file")
    args = parser.parse_args()
    try:
        if bool(args.broker_url) != bool(args.broker_token_file):
            raise ValueError("Supply both --broker-url and --broker-token-file")
        broker = RemoteRoutingBroker(args.broker_url, args.broker_token_file) if args.broker_url else RoutingBroker(args.workspace)
        body = {}
        if args.command in ("list", "describe", "invoke", "pipeline"):
            raw = sys.stdin.read(MAX_BODY + 1)
            if len(raw.encode("utf-8")) > MAX_BODY:
                raise ValueError("CORE_INPUT_LIMIT")
            body = json.loads(raw) if raw.strip() else {}
            if not isinstance(body, dict):
                raise ValueError("CORE_INPUT_OBJECT_REQUIRED")
        if args.command in ("list", "describe"):
            result = broker.capabilities(body.get("project"))
            if args.command == "describe":
                commands = result.get("registry", {}).get("commands", [])
                result = next((item for item in commands if item["id"] == body.get("operation")), None)
                if result is None:
                    raise ValueError("CORE_COMMAND_UNKNOWN")
        elif args.command == "invoke":
            result = broker.dispatch(body)
        elif args.command == "pipeline":
            result = broker.pipeline(body)
        elif args.command == "runs":
            result = broker.list_runs()
        else:
            result = broker.status()
        sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        return 1 if isinstance(result, dict) and result.get("status") == "FAILED" else 0
    except (ValueError, OSError, TypeError, KeyError) as exc:
        sys.stdout.write(json.dumps({"status": "FAILED", "error": str(exc)}, ensure_ascii=False) + "\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
