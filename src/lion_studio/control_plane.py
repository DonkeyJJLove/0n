"""Studio views of knowledge, canonical LPCL compilation and independent brokers.

This module composes adapters; it is not the ai_platform authority or scheduler.
"""
from __future__ import annotations

from .workspace_db import database_path, connect_workspace

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .store import ConflictError, canonical, digest, now


class ProgramStore:
    """Preserve exact authored UTF-8 source and each compilation result."""

    def __init__(self, workspace):
        self.path = database_path(workspace)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS programs (id TEXT, revision INTEGER, name TEXT, document TEXT, PRIMARY KEY(id,revision))")

    @contextmanager
    def connect(self):
        with connect_workspace(self.path.parent) as db:
            yield db

    def list(self):
        with self.connect() as db:
            rows = db.execute("SELECT document FROM programs p WHERE revision=(SELECT MAX(revision) FROM programs q WHERE q.id=p.id) ORDER BY rowid DESC LIMIT 200").fetchall()
        return [{k: v for k, v in json.loads(row[0]).items() if k not in {"source", "compilation"}} for row in rows]

    def get(self, identifier, revision=None):
        with self.connect() as db:
            row = db.execute("SELECT document FROM programs WHERE id=? AND (? IS NULL OR revision=?) ORDER BY revision DESC LIMIT 1", (identifier, revision, revision)).fetchone()
        if row is None:
            raise KeyError("Nie ma takiego programu LPCL")
        return json.loads(row[0])

    def save(self, document, expected_revision):
        from .lpcl import compile_program
        if not isinstance(document, dict) or not isinstance(document.get("source"), str):
            raise ValueError("Program wymaga dokładnego source")
        name = document.get("name", "Program LPCL")
        if not isinstance(name, str) or not 1 <= len(name) <= 240:
            raise ValueError("Nazwa programu: 1–240 znaków")
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 0:
            raise ValueError("Oczekiwana rewizja musi być nieujemną liczbą całkowitą")
        identifier = document.get("id") or str(uuid4())
        if not isinstance(identifier, str) or len(identifier) > 180:
            raise ValueError("Niepoprawne ID programu")
        compilation = compile_program(document["source"])
        result = {"schema": "lion.studio.lpcl-program/v1", "id": identifier, "name": name,
                  "revision": expected_revision + 1, "source": document["source"],
                  "source_digest": compilation["source_digest"], "compilation": compilation,
                  "updated_at": now(), "authority_effect": "NONE", "runtime_effect": "NONE"}
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT MAX(revision) FROM programs WHERE id=?", (identifier,)).fetchone()[0] or 0
            if current != expected_revision:
                raise ConflictError("Program LPCL zmienił rewizję; odczytaj bieżący zapis")
            db.execute("INSERT INTO programs VALUES(?,?,?,?)", (identifier, result["revision"], name, canonical(result)))
        return result


from .diagnostics import traced, recorder


class ControlPlane:
    def __init__(self, workspace, routing=None):
        from .knowledge import KnowledgeStore
        from .routing_broker import RoutingBroker
        self.workspace = Path(workspace)
        self.knowledge = KnowledgeStore(workspace)
        self.programs = ProgramStore(workspace)
        self.routing = routing or RoutingBroker(workspace)

    @traced('broker')
    def dispatch(self, operation, arguments, project=None, semantic9d=None):
        recorder(self.workspace).record('broker','DISPATCH',operation=operation)
        routed = self.routing.dispatch({"operation": operation, "arguments": arguments,
                                      **({"project": project} if project is not None else {}),
                                      **({"semantic9d": semantic9d} if semantic9d is not None else {})})
        # A delivered provider result may report COMPENSATED or INVALID. Preserve
        # that material receipt for the panel; a routing refusal has no result.
        if routed.get("status") != "COMPLETED" and routed.get("result") is None:
            if routed.get("error", {}).get("code") == "CONFLICT":
                raise ConflictError(routed.get("error", {}).get("message", "Nieaktualny pin") + " [run=" + str(routed.get("id")) + "]")
            error=routed.get('error',{})
            if error.get('local_capacity'):
                from .local_model_capacity import LocalContextCapacityError
                raise LocalContextCapacityError(error['local_capacity'])
            raise ValueError(routed.get("error", {}).get("message", "Broker odmówił wywołania") + " [run=" + str(routed.get("id")) + "]")
        return routed

    def get(self, path, query, server):
        first = lambda key, default=None: query.get(key, [default])[0]
        revision = int(first("revision")) if first("revision") else None
        if path.startswith("/api/communication/"):
            operation = {"/api/communication/catalog": "catalog", "/api/communication/profiles": "profiles",
                         "/api/communication/runs": "list", "/api/communication/run": "status"}.get(path)
            if operation is None:
                raise KeyError("Nieobsługiwany odczyt komunikacji")
            arguments = {"request_id": first("request_id"), "refresh": first("refresh") == "1"} if operation == "status" else {"limit": int(first("limit", 50))} if operation == "list" else {}
            routed = self.dispatch("communication." + operation, arguments)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path == "/api/runtime/browser/session/status":
            routed = self.dispatch("runtime.browser.session.status", {})
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        artifact_operations = {"/api/artifacts/readings": "artifact.readings", "/api/artifacts/reading": "artifact.reading",
                               "/api/artifacts/history": "artifact.history"}
        if path in artifact_operations:
            arguments = {key: first(key) for key in ("reading_id", "identity_ref") if first(key) is not None}
            if first("limit") is not None:
                arguments["limit"] = int(first("limit"))
            routed = self.dispatch(artifact_operations[path], arguments)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        runtime_operations = {"/api/runtime/status": "runtime.status", "/api/runtime/snapshot": "runtime.snapshot",
                              "/api/runtime/lpcl/template": "runtime.lpcl.template"}
        if path == "/api/runtime/conversations" or path.startswith("/api/runtime/conversations/"):
            operation = "list" if path == "/api/runtime/conversations" else path.rsplit("/", 1)[1]
            if operation not in {"list", "get", "messages", "events", "pending", "browser-status", "dispatch-candidates"}:
                raise KeyError("Nieobsługiwany odczyt rozmowy")
            arguments = {key: first(key) for key in ("conversation_id", "mission_id", "consumer_id") if first(key) is not None}
            for key in ("limit", "after"):
                if first(key) is not None:
                    arguments[key] = int(first(key))
            routed = self.dispatch("runtime.conversations." + operation, arguments)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path == "/api/services/status":
            routed = self.dispatch("services.status", {})
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path == "/api/runtime/saas/turn":
            routed = self.dispatch("runtime.saas.turn", {"turn_id": first("turn_id")})
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path == "/api/runtime/saas/turns":
            routed = self.dispatch("runtime.saas.turns", {})
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path in runtime_operations:
            arguments = {"mission_id": first("mission_id")} if path == "/api/runtime/snapshot" else {"refresh": first("refresh") == "1"} if path == "/api/runtime/status" else {}
            routed = self.dispatch(runtime_operations[path], arguments)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path == "/api/knowledge/descriptions":
            target = json.loads(first("target_ref")) if first("target_ref") else None
            return self.knowledge.list(query=first("q", ""), target_ref=target,
                                       limit=int(first("limit", 100)), offset=int(first("offset", 0)))
        if path == "/api/knowledge/description":
            return self.knowledge.get(first("id"), revision)
        if path == "/api/knowledge/history":
            return {"items": self.knowledge.history(first("id"))}
        if path == "/api/knowledge/algorithms":
            return self.knowledge.list_algorithms(query=first("q", ""))
        if path == "/api/knowledge/algorithm":
            return self.knowledge.get_algorithm(first("id"), revision)
        if path == "/api/knowledge/algorithm-history":
            return {"items": self.knowledge.algorithm_history(first("id"))}
        if path == "/api/lpcl/default":
            from .lpcl import default_program
            return {"source": default_program()}
        if path == "/api/lpcl/programs":
            return {"items": self.programs.list()}
        if path == "/api/lpcl/program":
            return self.programs.get(first("id"), revision)
        if path == "/api/broker/bindings":
            return {"items": self.dispatch("code.bindings", {})["result"]}
        if path == "/api/broker/plans":
            return {"items": self.dispatch("code.plans", {})["result"]}
        if path == "/api/broker/plan":
            return self.dispatch("code.plan", {"plan_id": first("id")})["result"]
        if path == "/api/broker/runs":
            return {"items": self.dispatch("code.runs", {})["result"]}
        if path == "/api/broker/run":
            return self.dispatch("code.run", {"run_id": first("id")})["result"]
        if path == "/api/broker/read":
            return self.dispatch("code.read", {"binding_id": first("binding_id"), "path": first("path")})["result"]
        if path == "/api/core/commands":
            project_id = first("project_id")
            project = server.store.get(project_id) if project_id else None
            return self.routing.capabilities(project)
        if path == "/api/core/runs":
            return {"items": self.routing.list_runs()}
        if path == "/api/core/run":
            return self.routing.get_run(first("id"))
        if path == "/api/control/status":
            return {"schema": "lion.studio.control-status/v1", "routing": self.routing.status(),
                    "code_provider": self.dispatch("code.status", {})["result"], "databases": [
                        {"name": p.name, "bytes": p.stat().st_size} for p in sorted(self.workspace.glob("*.sqlite3"))],
                    "canonical_runtime": "CHECK_RUNTIME_STATUS", "authority_owner": "ai_platform",
                    "geometry_profile": "truncated-octahedron-14",
                    "compiler": "SOURCE_PINNED_CANONICAL_LPCL_1_2",
                    "catalog_index": server.catalogs.status()}
        raise KeyError("Nie ma takiej operacji pokładu sterowania")

    def post(self, path, body):
        communication_operations = {"/api/communication/profiles": "profile.save", "/api/communication/plan": "plan",
                                    "/api/communication/execute": "execute", "/api/communication/transport": "transport"}
        if path in communication_operations:
            routed = self.dispatch("communication." + communication_operations[path], body)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path == "/api/runtime/browser/session/open":
            routed = self.dispatch("runtime.browser.session.open", body)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path in {"/api/runtime/conversations/create", "/api/runtime/conversations/chat", "/api/runtime/conversations/cursor", "/api/runtime/conversations/dispatch", "/api/runtime/conversations/close-waiting", "/api/runtime/conversations/read-waiting"}:
            routed = self.dispatch("runtime.conversations." + path.rsplit("/", 1)[1], body)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path in {"/api/services/check", "/api/services/start", "/api/services/ensure"}:
            routed = self.dispatch("services." + path.rsplit("/", 1)[1], body)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path in {"/api/core/object/actions", "/api/core/object/plan"}:
            routed = self.dispatch("core.object." + path.rsplit("/", 1)[1], body)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path in {"/api/runtime/saas/prepare", "/api/runtime/saas/complete"}:
            routed = self.dispatch("runtime.saas." + path.rsplit("/", 1)[1], body)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        artifact_operations = {"/api/artifacts/observe": "artifact.observe", "/api/artifacts/project": "artifact.project",
                               "/api/artifacts/reconcile": "artifact.reconcile", "/api/artifacts/process/compile": "artifact.process.compile",
                               "/api/artifacts/evolve": "artifact.evolve", "/api/artifacts/self/read": "studio.self.read"}
        if path in artifact_operations:
            routed = self.dispatch(artifact_operations[path], body)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        runtime_operations = {"/api/runtime/configure": "runtime.configure", "/api/runtime/lpcl/validate": "runtime.lpcl.validate",
                              "/api/runtime/lpcl/submit": "runtime.lpcl.register", "/api/runtime/models/invoke": "runtime.model.invoke",
                              "/api/runtime/fleet/project": "runtime.fleet.project", "/api/runtime/artifacts": "runtime.artifact.create"}
        if path in runtime_operations:
            routed = self.dispatch(runtime_operations[path], body)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path == "/api/knowledge/descriptions":
            return self.knowledge.save(body["document"], body.get("expected_revision", 0))
        if path == "/api/knowledge/algorithms":
            return self.knowledge.save_algorithm(body["document"], body.get("expected_revision", 0))
        if path == "/api/knowledge/algorithms/simulate":
            routed = self.dispatch("algorithm.simulate", {"config": body["config"], "project": body["project"], "iterations": body.get("iterations")}, body["project"], body.get("semantic9d"))
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path == "/api/lpcl/compile":
            from .lpcl import compile_program
            return compile_program(body["source"])
        if path == "/api/lpcl/programs":
            return self.programs.save(body["document"], body.get("expected_revision", 0))
        if path == "/api/broker/bindings":
            return self.dispatch("code.binding.create", body)["result"]
        if path == "/api/broker/plans":
            routed = self.dispatch("code.propose", body)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path in {"/api/broker/simulate", "/api/broker/execute"}:
            routed = self.dispatch("code." + path.rsplit("/", 1)[1], body)
            return {**routed["result"], "routing_receipt": routed["receipt"]}
        if path == "/api/core/dispatch":
            return self.routing.dispatch(body)
        if path == "/api/core/pipeline":
            return self.routing.pipeline(body)
        if path == "/api/core/commands":
            return self.routing.capabilities(body.get("project"))
        raise KeyError("Nie ma takiej operacji pokładu sterowania")
