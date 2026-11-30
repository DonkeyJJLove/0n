"""Bounded deterministic JSON worker for the Studio R9 adapter contract.

Only explicit JSON input is analyzed. No source paths, shell, model, Docker API,
network fetches or authority decisions are capabilities of this process.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
from ipaddress import ip_address
import json
from math import isfinite
from pathlib import Path
import re
import sqlite3
import sys
from threading import BoundedSemaphore
from urllib.parse import parse_qs, unquote, urlsplit

SCHEMA = "lion.studio-worker-compute/v1"
HEALTH_SCHEMA = "lion.studio-worker-health/v1"
CAPABILITIES = ("json.digest", "json.inspect", "graph.analyze")
MAX_BODY = 100000
MAX_ARGUMENTS = 64000
MAX_OUTPUT = 250000
_IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,120}\Z")
_ADDRESS = re.compile(r"[A-Za-z0-9_.:@/-]{1,160}\Z")
_SHA = re.compile(r"[a-f0-9]{64}\Z")


class Refused(ValueError):
    def __init__(self, code, status=422):
        super().__init__(code)
        self.code, self.status = code, status


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def _identifier(value, field):
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise Refused("WORKER_INVALID_" + field.upper())
    return value


def _digest(value):
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise Refused("WORKER_INVALID_DIGEST")
    return value


def _address(value, field):
    # Same declared source address syntax as CommunicationHub._id. These are
    # identifiers, not filesystem paths; this worker never dereferences them.
    if not isinstance(value, str) or not _ADDRESS.fullmatch(value):
        raise Refused("WORKER_INVALID_" + field.upper())
    return value


def _pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise Refused("WORKER_DUPLICATE_JSON_KEY", 400)
        value[key] = item
    return value


def parse_json(raw):
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(Refused("WORKER_NONFINITE_JSON", 400)))
        # Bound recursion and item count before any compute or DB admission.
        inspect_json(value)
        canonical(value)
        return value
    except Refused:
        raise
    except (UnicodeError, ValueError, RecursionError, OverflowError):
        raise Refused("WORKER_INVALID_JSON", 400) from None


def inspect_json(value):
    counts = {name: 0 for name in ("object", "array", "string", "number", "boolean", "null")}
    stack, maximum_depth, visited = [(value, 0)], 0, 0
    while stack:
        item, depth = stack.pop()
        visited += 1
        if visited > 50000 or depth > 32:
            raise Refused("WORKER_JSON_COMPLEXITY_LIMIT")
        maximum_depth = max(maximum_depth, depth)
        if isinstance(item, dict):
            counts["object"] += 1
            stack.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            counts["array"] += 1
            stack.extend((child, depth + 1) for child in item)
        elif item is None:
            counts["null"] += 1
        elif type(item) is bool:
            counts["boolean"] += 1
        elif isinstance(item, str):
            counts["string"] += 1
        elif type(item) in (int, float):
            if type(item) is float and not isfinite(item):
                raise Refused("WORKER_NONFINITE_JSON", 400)
            counts["number"] += 1
        else:
            raise Refused("WORKER_JSON_TYPE")
    return {"counts": counts, "value_count": visited, "maximum_depth": maximum_depth,
            "canonical_utf8_bytes": len(canonical(value).encode("utf-8")), "sha256": digest(value)}


def analyze_graph(arguments):
    if set(arguments) != {"nodes", "edges"}:
        raise Refused("WORKER_GRAPH_FIELDS")
    nodes, edges = arguments["nodes"], arguments["edges"]
    if not isinstance(nodes, list) or not isinstance(edges, list) or len(nodes) > 1024 or len(edges) > 4096:
        raise Refused("WORKER_GRAPH_LIMIT")
    for node in nodes:
        _address(node, "graph_node")
    if len(set(nodes)) != len(nodes):
        raise Refused("WORKER_GRAPH_DUPLICATE_NODE")
    nodes = sorted(nodes)
    forward, reverse = {node: set() for node in nodes}, {node: set() for node in nodes}
    for edge in edges:
        if not isinstance(edge, dict) or set(edge) != {"source", "target"}:
            raise Refused("WORKER_GRAPH_EDGE_FIELDS")
        source, target = edge["source"], edge["target"]
        if not isinstance(source, str) or not isinstance(target, str) or source not in forward or target not in forward:
            raise Refused("WORKER_GRAPH_UNKNOWN_ENDPOINT")
        if target in forward[source]:
            raise Refused("WORKER_GRAPH_DUPLICATE_EDGE")
        forward[source].add(target)
        reverse[target].add(source)
    # Iterative Kosaraju; no recursion or graph package is required.
    visited, order = set(), []
    for node in nodes:
        if node in visited:
            continue
        stack = [(node, False)]
        while stack:
            item, finished = stack.pop()
            if finished:
                order.append(item)
            elif item not in visited:
                visited.add(item)
                stack.append((item, True))
                stack.extend((target, False) for target in sorted(forward[item], reverse=True) if target not in visited)
    visited, components = set(), []
    for node in reversed(order):
        if node in visited:
            continue
        stack, component = [node], []
        visited.add(node)
        while stack:
            item = stack.pop()
            component.append(item)
            for source in sorted(reverse[item], reverse=True):
                if source not in visited:
                    visited.add(source)
                    stack.append(source)
        components.append(sorted(component))
    components.sort()
    cyclic = any(len(component) > 1 or component[0] in forward[component[0]] for component in components)
    indegrees = {node: len(reverse[node]) for node in nodes}
    remaining, topological = dict(indegrees), []
    ready = sorted(node for node in nodes if not remaining[node])
    while ready:
        node = ready.pop(0)
        topological.append(node)
        for target in sorted(forward[node]):
            remaining[target] -= 1
            if remaining[target] == 0:
                ready.append(target)
                ready.sort()
    return {"node_count": len(nodes), "edge_count": len(edges), "directed": True,
            "acyclic": not cyclic, "strongly_connected_components": components,
            "topological_order": None if cyclic else topological,
            "degrees": [{"node": node, "in": indegrees[node], "out": len(forward[node])} for node in nodes],
            "qualification": "EXPLICIT_INPUT_GRAPH_ONLY_NO_SOURCE_DISCOVERY"}


def compute(payload):
    capability, arguments = payload["capability"], payload["arguments"]
    if capability in ("json.digest", "json.inspect"):
        if set(arguments) != {"value"}:
            raise Refused("WORKER_JSON_ARGUMENT_FIELDS")
        if capability == "json.digest":
            value = arguments["value"]
            return {"sha256": digest(value), "canonical_utf8_bytes": len(canonical(value).encode("utf-8")),
                    "algorithm": "SHA256_SORTED_COMPACT_UTF8_JSON"}
        return inspect_json(arguments["value"])
    if capability == "graph.analyze":
        return analyze_graph(arguments)
    raise Refused("WORKER_CAPABILITY_NOT_SUPPORTED")


class WorkerStore:
    def __init__(self, database, worker_ref="worker.json.local"):
        self.worker_ref = _identifier(worker_ref, "reference")
        self.database = Path(database).resolve()
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS worker_identity (id INTEGER PRIMARY KEY CHECK(id=1), worker_ref TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO worker_identity VALUES (1,?)", (self.worker_ref,))
            if db.execute("SELECT worker_ref FROM worker_identity WHERE id=1").fetchone()[0] != self.worker_ref:
                raise Refused("WORKER_DATABASE_IDENTITY_MISMATCH", 409)
            db.execute("CREATE TABLE IF NOT EXISTS worker_results (request_id TEXT PRIMARY KEY, task_digest TEXT NOT NULL, payload_digest TEXT NOT NULL, receipt TEXT NOT NULL)")

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.database, timeout=10)
        try:
            db.execute("PRAGMA synchronous=FULL")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def validate_task(self, task):
        if not isinstance(task, dict) or set(task) != {"schema", "request_id", "worker_ref", "payload", "payload_digest", "authority_effect", "execution_effect"}:
            raise Refused("WORKER_TASK_FIELDS")
        _identifier(task["request_id"], "request_id")
        if task["schema"] != SCHEMA or task["worker_ref"] != self.worker_ref:
            raise Refused("WORKER_TASK_IDENTITY")
        if task["authority_effect"] != "NONE" or task["execution_effect"] != "NONE":
            raise Refused("WORKER_NO_AUTHORITY_OR_EXECUTION_EFFECT")
        payload = task["payload"]
        if not isinstance(payload, dict) or set(payload) != {"source", "capability", "arguments", "context_digest"}:
            raise Refused("WORKER_PAYLOAD_FIELDS")
        source = payload["source"]
        if not isinstance(source, dict) or set(source) - {"artifact_id", "revision", "port"} or "artifact_id" not in source:
            raise Refused("WORKER_SOURCE_FIELDS")
        for field, value in source.items():
            _address(value, "source_" + field)
        _digest(payload["context_digest"])
        if payload["capability"] not in CAPABILITIES:
            raise Refused("WORKER_CAPABILITY_NOT_SUPPORTED")
        if not isinstance(payload["arguments"], dict) or len(canonical(payload["arguments"]).encode("utf-8")) > MAX_ARGUMENTS:
            raise Refused("WORKER_ARGUMENTS_LIMIT")
        inspect_json(task)
        if _digest(task["payload_digest"]) != digest(payload):
            raise Refused("WORKER_PAYLOAD_DIGEST_MISMATCH")
        if len(canonical(task).encode("utf-8")) > MAX_BODY:
            raise Refused("WORKER_TASK_SIZE")

    def submit(self, task):
        self.validate_task(task)
        fingerprint = digest(task)
        with self._connect() as db:
            # Receipt and computation are atomic. A crash before commit leaves no
            # claimed completion; adapter observation reports NOT_FOUND, not PASS.
            # Pure computation has no material effect and does not invoke tools.
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT task_digest,receipt FROM worker_results WHERE request_id=?", (task["request_id"],)).fetchone()
            if existing:
                if existing[0] != fingerprint:
                    raise Refused("WORKER_REQUEST_ID_CONFLICT", 409)
                return json.loads(existing[1])
            output = compute(task["payload"])
            receipt = {"schema": SCHEMA, "worker_ref": self.worker_ref, "request_id": task["request_id"],
                       "payload_digest": task["payload_digest"], "status": "COMPLETED",
                       "authority_effect": "NONE", "execution_effect": "NONE", "output": output,
                       "output_digest": digest(output), "task_digest": fingerprint,
                       "source": task["payload"]["source"], "context_digest": task["payload"]["context_digest"],
                       "qualification": "DETERMINISTIC_INPUT_ANALYSIS_NO_MATERIAL_EFFECT"}
            if len(canonical(receipt).encode("utf-8")) > MAX_OUTPUT:
                raise Refused("WORKER_OUTPUT_SIZE")
            db.execute("INSERT INTO worker_results VALUES (?,?,?,?)", (task["request_id"], fingerprint, task["payload_digest"], canonical(receipt)))
            return receipt

    def observe(self, request_id, payload_digest=None):
        _identifier(request_id, "request_id")
        if payload_digest is not None:
            _digest(payload_digest)
        with self._connect() as db:
            existing = db.execute("SELECT payload_digest,receipt FROM worker_results WHERE request_id=?", (request_id,)).fetchone()
        if existing:
            if payload_digest is not None and not hmac.compare_digest(existing[0], payload_digest):
                raise Refused("WORKER_OBSERVATION_DIGEST_MISMATCH", 409)
            return json.loads(existing[1])
        if payload_digest is None:
            raise Refused("WORKER_NOT_FOUND_CORRELATION_REQUIRED", 404)
        return {"schema": SCHEMA, "worker_ref": self.worker_ref, "request_id": request_id,
                "payload_digest": payload_digest, "status": "NOT_FOUND", "authority_effect": "NONE",
                "execution_effect": "NONE", "qualification": "NO_DURABLE_RECEIPT_NOT_COMPLETION"}


class WorkerHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = True
    request_queue_size = 16
    allow_reuse_address = False

    def __init__(self, address, store, *, token=None):
        self.store, self.token = store, token
        self._slots = BoundedSemaphore(16)
        super().__init__(address, WorkerHandler)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            request.close()
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


class WorkerHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def log_message(self, *_):
        pass  # No input, response, token or Authorization value in access logs.

    def _send(self, status, value):
        raw = canonical(value).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)
        self.close_connection = True

    def _guard(self, authenticate=True):
        if self.headers.get("Origin") is not None or self.headers.get_all("Host", []) and len(self.headers.get_all("Host")) != 1:
            raise Refused("WORKER_BROWSER_OR_HOST_REJECTED", 403)
        try:
            host = urlsplit("http://" + self.headers.get("Host", ""))
            ip = ip_address(host.hostname or "")
            if not (ip.is_loopback or ip.is_private) or host.username or host.password or host.path or host.query or host.fragment or host.port != self.server.server_port:
                raise ValueError()
        except ValueError:
            raise Refused("WORKER_HOST_REJECTED", 403) from None
        if authenticate and self.server.token is not None:
            value = self.headers.get("Authorization", "")
            if not hmac.compare_digest(value, "Bearer " + self.server.token):
                raise Refused("WORKER_AUTHENTICATION_REQUIRED", 401)

    def do_GET(self):
        try:
            path = urlsplit(self.path)
            if path.fragment:
                raise Refused("WORKER_ENDPOINT_NOT_FOUND", 404)
            self._guard(authenticate=path.path != "/health")
            if path.path == "/health" and not path.query:
                return self._send(200, {"schema": HEALTH_SCHEMA, "status": "ok", "worker_ref": self.server.store.worker_ref,
                                        "contract_ref": SCHEMA, "effect_ceiling": "NONE", "authority_effect": "NONE"})
            if path.path == "/v1/capabilities" and not path.query:
                return self._send(200, {"schema": SCHEMA, "worker_ref": self.server.store.worker_ref,
                                        "capabilities": list(CAPABILITIES), "effect_ceiling": "NONE",
                                        "authority_effect": "NONE", "execution_effect": "NONE",
                                        "submission": "/v1/artifact/compute", "durability": "SQLITE_ATOMIC_RESULT",
                                        "limits": {"body_bytes": MAX_BODY, "arguments_bytes": MAX_ARGUMENTS, "graph_nodes": 1024, "graph_edges": 4096}})
            prefix = "/v1/artifact/compute/"
            if path.path.startswith(prefix):
                query = parse_qs(path.query, keep_blank_values=True, strict_parsing=True)
                if set(query) - {"payload_digest"} or any(len(v) != 1 for v in query.values()):
                    raise Refused("WORKER_OBSERVATION_QUERY")
                return self._send(200, self.server.store.observe(unquote(path.path[len(prefix):], errors="strict"), query.get("payload_digest", [None])[0]))
            raise Refused("WORKER_ENDPOINT_NOT_FOUND", 404)
        except Refused as exc:
            self._send(exc.status, {"schema": SCHEMA, "status": "REFUSED", "code": exc.code, "authority_effect": "NONE", "execution_effect": "NONE"})
        except (ValueError, sqlite3.Error, OSError):
            self._send(503, {"schema": SCHEMA, "status": "UNAVAILABLE", "code": "WORKER_OBSERVATION_UNAVAILABLE"})

    def do_POST(self):
        try:
            self._guard()
            if self.path != "/v1/artifact/compute":
                raise Refused("WORKER_ENDPOINT_NOT_FOUND", 404)
            if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding") is not None:
                raise Refused("WORKER_JSON_CONTENT_LENGTH_REQUIRED", 400)
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) != 1 or not lengths[0].isdigit():
                raise Refused("WORKER_JSON_CONTENT_LENGTH_REQUIRED", 400)
            size = int(lengths[0])
            if not 1 <= size <= MAX_BODY:
                raise Refused("WORKER_BODY_SIZE", 413)
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise Refused("WORKER_INCOMPLETE_BODY", 400)
            result = self.server.store.submit(parse_json(raw))
            self._send(200, result)
        except Refused as exc:
            self._send(exc.status, {"schema": SCHEMA, "status": "REFUSED", "code": exc.code, "authority_effect": "NONE", "execution_effect": "NONE"})
        except (ValueError, sqlite3.Error, OSError):
            self._send(503, {"schema": SCHEMA, "status": "UNAVAILABLE", "code": "WORKER_COMPUTE_OUTCOME_UNCONFIRMED"})


def _load_token(path):
    if path is None:
        return None
    candidate = Path(path)
    if candidate.is_symlink() or not candidate.is_file() or candidate.stat().st_size > 4096:
        raise Refused("WORKER_TOKEN_FILE_INVALID")
    token = candidate.read_text(encoding="utf-8").strip()
    if not token or len(token) < 24 or "\n" in token or "\r" in token:
        raise Refused("WORKER_TOKEN_FILE_INVALID")
    return token


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Numeric bind address; container use 0.0.0.0 explicitly")
    parser.add_argument("--port", type=int, default=18991)
    parser.add_argument("--workspace", type=Path, default=Path("workspace/communication-worker"))
    parser.add_argument("--worker-ref", default="worker.json.local")
    parser.add_argument("--token-file", type=Path)
    args = parser.parse_args(argv)
    try:
        ip = ip_address(args.host)
        if ip.version != 4 or not (ip.is_loopback or ip.is_unspecified or ip.is_private) or not 1 <= args.port <= 65535:
            raise Refused("WORKER_BIND_ADDRESS_INVALID")
        token = _load_token(args.token_file)
        if not ip.is_loopback and token is None:
            raise Refused("WORKER_NONLOOPBACK_REQUIRES_TOKEN_FILE")
        store = WorkerStore(args.workspace / "worker.sqlite3", args.worker_ref)
        server = WorkerHTTPServer((args.host, args.port), store, token=token)
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(canonical({"status": "BLOCKED", "code": exc.code if isinstance(exc, Refused) else "WORKER_STARTUP_FAILED"}), file=sys.stderr)
        return 2
    print(canonical({"status": "LISTENING", "host": args.host, "port": server.server_port,
                     "worker_ref": store.worker_ref, "contract_ref": SCHEMA, "effect_ceiling": "NONE"}), flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
