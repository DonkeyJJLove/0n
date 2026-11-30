"""Independent, allowlisted routing boundary for deterministic and model providers.

The same broker can be hosted by Studio or run as a separate loopback service.
Routing receipts prove this broker called a named provider; they do not promote
simulation output or a model proposal into observations of production effects.
"""
from __future__ import annotations

from .workspace_db import database_path, connect_workspace
from .functional_operations import R15_OPERATIONS, observe_source_change

from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import secrets
import sqlite3
from threading import RLock
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen, build_opener, ProxyHandler, HTTPRedirectHandler
from uuid import uuid4

from .core_api import compile_registry, digest, resolve_command
from .model import _json_issues, _typed, validate_workspace, simulate_workspace
from .store import ConflictError
from .source_workspace import SourceConflict
from .temporal import analyze_schedule
from .evolution import simulate_process

SEMANTIC_AXES = tuple("TSREIFAPD")
MAX_BODY = 16 * 1024 * 1024
MAX_STEPS = 50
UNSUCCESSFUL_OUTCOMES = frozenset({"INVALID", "FAILED", "ERROR", "CONFLICT", "RECOVERY_REQUIRED", "COMPENSATED",
                                  "REJECTED", "BLOCKED", "UNKNOWN", "STEP_LIMIT", "TIMEOUT", "STALE", "UNSUPPORTED", "INCOMPLETE", "NO_FINAL_TEXT", "SUBMISSION_UNCONFIRMED", "DISPATCH_UNCONFIRMED", "WAITING_TURN_READY", "PARTIAL_OR_FAILED"})
LOCAL_MODEL_UNSUCCESSFUL = frozenset({'TRUNCATED', 'INVALID_FINAL', 'OUTCOME_UNKNOWN', 'IN_PROGRESS', 'NOT_FOUND'})


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _checked(value):
    if _json_issues(value):
        raise ValueError("BROKER_JSON_INVALID")
    if len(_json(value).encode("utf-8")) > MAX_BODY:
        raise ValueError("BROKER_SIZE_LIMIT")
    return value


def semantic_frame(value=None):
    if value is None:
        value = {"axes": {key: None for key in SEMANTIC_AXES}}
    if isinstance(value, dict) and set(value) == set(SEMANTIC_AXES):
        value = {"schema": "lion.hmk9d-semantic-payload/v1", "spec_ref": "chunk-chunk:HMK9D_GLITCHLAB_V1@0.1.0", "status": "DECLARED", "axes": value}
    if not isinstance(value, dict) or not isinstance(value.get("axes"), dict) or set(value["axes"]) != set(SEMANTIC_AXES):
        raise ValueError("BROKER_9D_AXES: expected T,S,R,E,I,F,A,P,D as a separate semantic payload")
    if value.get("schema", "lion.hmk9d-semantic-payload/v1") != "lion.hmk9d-semantic-payload/v1":
        raise ValueError("BROKER_9D_SCHEMA: this is a Studio semantic projection, not CommunicationEnvelope")
    for field in ("authority_effect", "execution_effect"):
        if value.get(field, "NONE") != "NONE":
            raise ValueError("BROKER_9D_CANNOT_AUTHORIZE_EFFECTS")
    if value.get("qualification", "CANDIDATE_SEMANTIC_PROJECTION") != "CANDIDATE_SEMANTIC_PROJECTION":
        raise ValueError("BROKER_9D_CANDIDATE_ONLY")
    if value.get("status", "DECLARED") not in ("DECLARED", "CANDIDATE"):
        raise ValueError("BROKER_9D_NOT_OBSERVATION")
    _checked(value)
    return {"schema": "lion.hmk9d-semantic-payload/v1", "spec_ref": "chunk-chunk:HMK9D_GLITCHLAB_V1@0.1.0",
            "status": "DECLARED", "qualification": "CANDIDATE_SEMANTIC_PROJECTION", "authority_effect": "NONE",
            "execution_effect": "NONE", "axes": deepcopy(value["axes"])}


class RoutingBroker:
    """Provider registry plus durable routing journal, independent of any GUI."""

    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.path = database_path(workspace)
        self.lock = RLock()
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS routing_runs (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, status TEXT NOT NULL, request_json TEXT NOT NULL, record_json TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS routing_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO routing_meta VALUES ('broker_id',?)", ("broker-" + str(uuid4()),))
            self.broker_id = db.execute("SELECT value FROM routing_meta WHERE key='broker_id'").fetchone()[0]
        self.providers = {}
        self._runtime_owner = None
        self._artifact_owner = None
        self._supervisor_owner = None
        self._source_owner = None
        self._documentation_owner = None
        self._communication_owner = None
        self._functional_spaces_owner = None
        self.source_root = Path(__file__).resolve().parents[2]
        self.register_provider("model.validate", self._validate, contract_ref="lion.studio.model/validate-v2")
        self.register_provider("model.simulate", lambda a: simulate_workspace(a["project"], a.get("request", {key: value for key, value in a.items() if key != "project"})), contract_ref="lion.studio.model/simulate-v2")
        self.register_provider("temporal.analyze", lambda a: analyze_schedule(a["project"], a.get("request", {key: value for key, value in a.items() if key != "project"})), contract_ref="lion.studio.temporal/v1")
        self.register_provider("evolution.simulate", lambda a: simulate_process(a["process"], a.get("generations", 3), a.get("assumptions")), contract_ref="lion.evolution-process/v1")
        self.register_provider("algorithm.simulate", self._algorithm, contract_ref="lion.algorithm-simulation/v1")
        self.register_provider("lpcl.compile", self._lpcl_compile, contract_ref="lion.studio-lpcl-compilation/v1")
        self.register_provider("architecture.compare", self._compare, contract_ref="lion.variant-comparison/v1")
        self.register_provider("model.mock", lambda a: {"status": "MOCK_ONLY", "proposal": deepcopy(a.get("input")),
                              "model_observed": False, "authority_effect": "NONE"}, kind="model", contract_ref="lion.mock-model/v1")
        self.providers["model.mock"]["simulation_only"] = True
        for operation in ("propose", "simulate", "execute"):
            self.register_provider("code." + operation, lambda a, op=operation: self._code(op, a),
                                   effects="CODE_CHANGE" if operation == "execute" else "NONE",
                                   contract_ref="lion.studio-code-plan/v1")
        for operation in ("binding.create", "bindings", "binding", "plans", "plan", "runs", "run", "status", "read"):
            self.register_provider("code." + operation, lambda a, op=operation: self._code(op, a), contract_ref="lion.studio-code-plan/v1")
        for operation in ("status", "binding", "snapshot", "configure", "lpcl.template", "lpcl.validate", "lpcl.register", "model.invoke", "model.readback", "fleet.project", "artifact.create", "saas.turns", "saas.turn", "saas.prepare", "saas.complete", "conversations.list", "conversations.get", "conversations.messages", "conversations.events", "conversations.pending", "conversations.create", "conversations.chat", "conversations.cursor", "conversations.browser-status", "conversations.dispatch-candidates", "conversations.dispatch", "conversations.close-waiting", "conversations.read-waiting", "browser.session.status", "browser.session.open"):
            self.register_provider("runtime." + operation, lambda a, op=operation: self._runtime(op, a),
                                   kind="model" if operation == "model.invoke" else "deterministic",
                                   effects="RUNTIME_REGISTRATION" if operation == "lpcl.register" else "EXTERNAL_SEND_ATTEMPT" if operation == "conversations.dispatch" else "SERVICE_START" if operation == "browser.session.open" else "DATABASE_CHANGE" if operation in ("saas.prepare", "saas.complete", "conversations.create", "conversations.chat", "conversations.cursor", "conversations.close-waiting", "conversations.read-waiting") else "NONE",
                                   contract_ref="lion.runtime-model-proposal/v1" if operation == "model.invoke" else "lion.studio-runtime-bridge/v1")
            self.providers["runtime." + operation]["connection_required"] = operation not in ("configure", "binding", "lpcl.template", "artifact.create", "model.readback") and not operation.startswith("saas.") and operation != "conversations.pending"
        for operation in ("catalog", "profiles", "profile.save", "plan", "execute", "transport", "status", "list"):
            self.register_provider("communication." + operation, lambda a, op=operation: self._communication(op, a),
                                   effects="EXTERNAL_SEND_ATTEMPT" if operation in ("execute", "transport") else "DATABASE_CHANGE" if operation in ("plan", "profile.save") else "NONE",
                                   contract_ref="lion.studio-communication-plan/v1")
        for operation in ("observe", "project", "reconcile", "process.compile", "evolve", "readings", "reading", "history"):
            self.register_provider("artifact." + operation, lambda a, op=operation: self._artifact(op, a),
                                   contract_ref="lion.artifact-factory/v1")
        self.register_provider("studio.self.read", lambda a: self._artifact("self.read", a),
                               contract_ref="lion.self-reading/v1")
        self.register_provider("studio.spawn.prepare", self._spawn, effects="CODE_CHANGE",
                               contract_ref="lion.studio-spawn/v1")
        for operation in ("status", "check", "start", "ensure"):
            self.register_provider("services." + operation, lambda a, op=operation: self._services(op, a),
                                   effects="SERVICE_START" if operation in ("start", "ensure") else "NONE",
                                   contract_ref="lion.studio-service-supervisor/v1")
        for operation in ("info", "roots", "list", "read", "analyze", "plans", "receipts", "plan", "execute", "restore"):
            self.register_provider("source." + operation, lambda a, op=operation: self._source(op, a),
                                   effects="SOURCE_CHANGE" if operation in ("execute", "restore") else "NONE",
                                   contract_ref="lion.studio-source-workspace/v1")
        for operation in ("status", "list", "link", "audit", "history", "materialize-plan", "reconcile-plan"):
            self.register_provider("documentation." + operation, lambda a, op=operation: self._documentation(op, a),
                                   effects="DATABASE_CHANGE" if operation == "link" else "NONE",
                                   contract_ref="lion.studio-documentation-model/v1")
        functional_descriptions = {
            "list": "Przestrzenie funkcjonalności: zapisane definicje zakresu",
            "get": "Odczytaj wersję definicji funkcjonalności",
            "save": "Zapisz definicję zakresu przez kontrolę rewizji",
            "preview": "Wyjaśnij wybór artefaktów i granice zakresu",
            "capture": "Zamroź dokładne wersje zakresu funkcjonalności",
            "snapshots": "Historia niezmiennych migawek funkcjonalności",
            "snapshot": "Odczytaj przypiętą migawkę i sprawdź digest",
            "snapshot-source": "Odczytaj źródło przypięte do migawki",
            "compare": "Porównaj artefakty, relacje i dowody dwóch migawek",
            "compendium": "Kompendium kodu, dokumentacji i kontraktów funkcji",
            "project": "Zwizualizuj tę samą tożsamość w zakresie funkcji",
            "memberships": "Wyjaśnij przynależność artefaktu do funkcjonalności",
            "index-sources": "Zarejestruj jawne pliki źródeł względem przypiętego korzenia",
            "bootstrap-broker": "Utwórz pierwszy jawny zakres funkcjonalności Brokera",
            "changes.plan": "Przygotuj zależne plany zmian plików przypiętej funkcjonalności",
            "changes.get": "Odczytaj pakiet planów i pokwitowań zmian",
            "changes.list": "Historia pakietów zmian funkcjonalności",
            "changes.execute": "Wykonaj przypięte plany z preflight i pokwitowaniami",
            "changes.restore": "Przywróć preobrazy planów przy kontroli postobrazów",
            "changes.reconcile": "Odtwórz stan pakietu po przerwanym wykonaniu",
        }
        functional_descriptions.update({key: value["description"] for key, value in R15_OPERATIONS.items()})
        for operation, description in functional_descriptions.items():
            name = "core.functional_spaces." + operation
            self.register_provider(name, lambda a, op=operation: self._functional_spaces(op, a),
                                   effects=R15_OPERATIONS[operation]["effect"] if operation in R15_OPERATIONS else "DATABASE_CHANGE" if operation in ("save", "capture", "bootstrap-broker", "index-sources", "changes.plan") else "SOURCE_CHANGE" if operation in ("changes.execute", "changes.restore", "changes.reconcile") else "NONE",
                                   contract_ref="lion.operational-spaces/v1")
            self.providers[name]["description"] = description
        self.register_provider("core.object.actions", self._object_actions, contract_ref="lion.studio-object-actions/v1")
        self.register_provider("core.object.plan", self._object_plan, contract_ref="lion.studio-object-actions/v1")
        contracts = {
            "model.validate": (["project"], {}), "model.simulate": (["project"], {"max_steps": 20}),
            "temporal.analyze": (["project"], {"duration_overrides": {}}),
            "evolution.simulate": (["process"], {"generations": 3, "assumptions": {}}),
            "algorithm.simulate": (["config", "project"], {}), "model.mock": ([], {"input": "MOCK_ONLY"}),
            "lpcl.compile": (["source"], {}),
            "core.object.actions": (["project"], {}),
            "core.object.plan": (["project", "command_id", "registry_digest"], {}),
            "services.start": (["service_ids"], {}), "services.ensure": (["service_ids"], {}),
            "runtime.saas.turn": (["turn_id"], {}), "runtime.saas.prepare": (["message"], {}),
            "runtime.saas.complete": (["turn_id", "request_digest", "response"], {}),
            "architecture.compare": (["variants", "criteria"], {}),
            "code.propose": (["binding_id", "expected_generation", "intent", "changes"], {}),
            "code.simulate": (["plan_id", "plan_digest"], {}),
            "code.execute": (["plan_id", "plan_digest", "expected_generation"], {}),
            "code.binding.create": ([], {"binding_id": "candidate"}), "code.binding": (["binding_id"], {}),
            "code.plan": (["plan_id"], {}), "code.run": (["run_id"], {}),
            "code.read": (["binding_id", "path"], {}),
            "runtime.configure": (["config"], {}),
            "runtime.lpcl.validate": (["source"], {}),
            "runtime.lpcl.register": (["source", "source_digest"], {}),
            "runtime.model.invoke": (["message"], {"output_language": "pl"}),
            "runtime.model.readback": (["invocation_id", "invocation_context_digest", "runtime_binding_digest"], {}),
            "runtime.conversations.get": (["conversation_id"], {}), "runtime.conversations.messages": (["conversation_id"], {}),
            "runtime.conversations.events": (["conversation_id", "consumer_id"], {"limit": 100}),
            "runtime.conversations.create": (["title", "idempotency_key"], {}),
            "runtime.conversations.chat": (["conversation_id", "message", "route", "client_request_id"], {"output_language": "auto"}),
            "runtime.conversations.cursor": (["conversation_id", "consumer_id", "last_sequence"], {}),
            "runtime.conversations.dispatch-candidates": (["conversation_id"], {}),
            "runtime.conversations.dispatch": (["schema", "request_id", "conversation_id", "request_message_id", "binding_epoch", "lane_id", "context_digest", "shared_context_digest", "projection_digest", "expires_at"], {}),
            "runtime.conversations.close-waiting": (["schema", "request_id", "conversation_id", "request_message_id", "binding_epoch", "lane_id", "context_digest", "shared_context_digest", "projection_digest", "dispatch_digest", "expires_at"], {}),
            "runtime.conversations.read-waiting": (["schema", "request_id", "conversation_id", "request_message_id", "binding_epoch", "lane_id", "context_digest", "shared_context_digest", "projection_digest", "dispatch_digest", "expires_at"], {}),
            "runtime.browser.session.open": (["target"], {}),
            "communication.plan": (["request_id", "message", "legs"], {}),
            "communication.execute": (["request_id", "plan_digest"], {}),
            "communication.transport": (["request_id", "plan_digest", "leg_id"], {}),
            "communication.status": (["request_id"], {"refresh": False}),

            "runtime.fleet.project": (["project"], {}),
            "runtime.artifact.create": (["project", "kind"], {}),
            "artifact.observe": (["value", "identity_ref"], {"kind": "json_value"}),
            "artifact.project": (["readings"], {}),
            "artifact.reconcile": (["previous", "current"], {}),
            "artifact.process.compile": (["project"], {}),
            "artifact.evolve": (["criteria"], {"generation_limit": 1, "readback_mode": "provided"}),
            "artifact.reading": ([], {}), "artifact.history": (["identity_ref"], {}),
            "studio.self.read": ([], {"source_mode": "filesystem", "max_files": 2000}),
            "studio.spawn.prepare": (["binding_id"], {"max_files": 128, "max_bytes": 4194304,
                                                     "max_file_bytes": 1048576}),
        }
        contracts.update({
            "core.functional_spaces.list": ([], {}),
            "core.functional_spaces.get": (["id"], {}),
            "core.functional_spaces.save": (["definition"], {"expected_revision": 0}),
            "core.functional_spaces.index-sources": (["paths"], {}),
            "core.functional_spaces.compare": (["before_id", "after_id"], {}),
            "core.functional_spaces.preview": (["scope_id"], {}),
            "core.functional_spaces.capture": (["scope_id"], {}),
            "core.functional_spaces.snapshot": (["snapshot_id"], {}),
            "core.functional_spaces.snapshot-source": (["snapshot_id", "artifact_id"], {}),
            "core.functional_spaces.compendium": (["snapshot_id"], {}),
            "core.functional_spaces.project": (["snapshot_id"], {}),
            "core.functional_spaces.memberships": (["artifact_id"], {}),
            "core.functional_spaces.changes.plan": (["snapshot_id", "changes"], {}),
            "core.functional_spaces.changes.get": (["id"], {}),
            "core.functional_spaces.changes.execute": (["id", "expected_revision"], {}),
            "core.functional_spaces.changes.restore": (["id", "expected_revision"], {}),
            "core.functional_spaces.changes.reconcile": (["id", "expected_revision"], {}),
        })
        contracts.update({"core.functional_spaces." + key: (value["required"], value["defaults"])
                          for key, value in R15_OPERATIONS.items()})
        for provider_ref, provider in self.providers.items():
            required, defaults = contracts.get(provider_ref, ([], {}))
            provider["arguments_contract"] = {"required": required, "defaults": defaults, "format": "JSON_OBJECT"}

    @contextmanager
    def _connect(self):
        with connect_workspace(self.path.parent) as db:
            yield db

    @staticmethod
    def _validate(arguments):
        issues = validate_workspace(arguments["project"])
        valid = not any(i.get("severity") == "error" for i in issues)
        return {"issues": issues, "valid": valid, "status": "VALID" if valid else "INVALID"}

    @staticmethod
    def _compare(arguments):
        from .variants import compare_variants
        return compare_variants(arguments.get("base_project", arguments.get("project")),
                                arguments["variants"], arguments["criteria"], arguments.get("expected_criteria_digest"))

    @staticmethod
    def _algorithm(arguments):
        from .knowledge import simulate_algorithm
        return simulate_algorithm(arguments["config"], arguments["project"], arguments.get("iterations"))

    @staticmethod
    def _lpcl_compile(arguments):
        from .lpcl import compile_program
        return json.loads(_json(compile_program(arguments["source"])))

    def _code(self, operation, arguments):
        from .studio_broker import StudioBroker
        owner = StudioBroker(self.workspace)
        if operation == "binding.create":
            return owner.create_binding(arguments)
        if operation == "bindings":
            return owner.list_bindings()
        if operation == "binding":
            return owner.get_binding(arguments["binding_id"])
        if operation == "plans":
            return owner.list_plans(arguments.get("limit", 50))
        if operation == "plan":
            return owner.get_plan(arguments["plan_id"])
        if operation == "runs":
            return owner.list_runs(arguments.get("limit", 50))
        if operation == "run":
            return owner.get_run(arguments["run_id"])
        if operation == "status":
            return owner.status()
        if operation == "read":
            return owner.read_file(arguments["binding_id"], arguments["path"])
        if operation == "propose":
            return owner.propose(arguments)
        if operation == "simulate":
            return owner.simulate(arguments["plan_id"], arguments.get("digest", arguments.get("plan_digest")))
        return owner.execute(arguments["plan_id"], arguments.get("digest", arguments.get("plan_digest")), arguments["expected_generation"])

    def set_source_root(self, source_root):
        """Host-owned source binding; HTTP input cannot change this root."""
        root = Path(source_root).resolve()
        if not root.is_dir():
            raise ValueError("BROKER_SOURCE_ROOT_INVALID")
        with self.lock:
            if self._source_owner is not None or self._supervisor_owner is not None or self._documentation_owner is not None or self._functional_spaces_owner is not None:
                if root != self.source_root:
                    raise ValueError("BROKER_SOURCE_ROOT_ALREADY_BOUND")
            self.source_root = root
        return self

    def _functional_spaces(self, operation, arguments):
        from .operational_spaces import OperationalSpaces
        with self.lock:
            if self._functional_spaces_owner is None:
                self._functional_spaces_owner = OperationalSpaces(self.workspace, self.source_root)
            owner = self._functional_spaces_owner
        return owner.dispatch(operation, arguments)

    def _documentation(self, operation, arguments):
        from .documentation_model import DocumentationModel
        with self.lock:
            if self._documentation_owner is None:
                self._documentation_owner = DocumentationModel(self.workspace, self.source_root)
            owner = self._documentation_owner
        return owner.dispatch(operation, arguments)

    def _source(self, operation, arguments):
        from .source_workspace import SourceWorkspace
        with self.lock:
            if self._source_owner is None:
                self._source_owner = SourceWorkspace(self.workspace, self.source_root)
            owner = self._source_owner
        result = owner.dispatch(operation, arguments)
        if operation in {"execute", "restore"} and result.get("status") in {"APPLIED", "RESTORED"}:
            result = {**result, "compatibility": observe_source_change(self.workspace, self.source_root, result)}
        return result

    def _services(self, operation, arguments):
        from .studio_runtime_owner import StudioServiceSupervisor
        with self.lock:
            if self._supervisor_owner is None:
                self._supervisor_owner = StudioServiceSupervisor(self.workspace, self.source_root)
            owner = self._supervisor_owner
        return owner.dispatch(operation, arguments)

    def _object_actions(self, arguments):
        if not isinstance(arguments, dict) or set(arguments) - {"project", "artifact_id", "relation_id"}:
            raise ValueError("OBJECT_ACTION_FIELDS")
        project = arguments.get("project")
        registry = compile_registry(project, self.providers)
        artifact_id, relation_id = arguments.get("artifact_id"), arguments.get("relation_id")
        if bool(artifact_id) == bool(relation_id):
            raise ValueError("OBJECT_ACTION_REQUIRES_ONE_OBJECT_ID")
        if artifact_id:
            found = any(x.get("id") == artifact_id for x in project["artifacts"])
        else:
            found = any(x.get("id") == relation_id for x in project["relations"])
        if not found:
            raise ValueError("OBJECT_ACTION_UNKNOWN_OBJECT")
        actions = []
        for command in registry["commands"]:
            if not (artifact_id and command.get("artifact_id") == artifact_id or relation_id and command.get("relation_id") == relation_id):
                continue
            provider = self.providers.get(command.get("provider_ref"), {})
            incoming = [r["id"] for r in project["relations"] if command.get("kind") == "port" and r.get("kind") in ("dataflow", "exposes") and r.get("target") == {"artifact_id": command.get("artifact_id"), "tile_id": command.get("tile_id"), "port_id": command.get("port_id")}]
            actions.append({**command, "command_id": command["id"], "label": "Opisz obiekt" if command.get("operation") == "core.describe" else command.get("description") or command["id"],
                            "effects": provider.get("effects", "NONE"), "connection": "PROVIDER_SPECIFIC" if provider.get("connection_required") else "LOCAL",
                            "incoming_relation_ids": incoming, "arguments_contract": provider.get("arguments_contract", {}),
                            "reason": command.get("binding_status", "LOCAL_DESCRIPTION")})
        for operation, label, defaults in (
            ("model.validate", "Sprawdź strukturę projektu", {}),
            ("model.simulate", "Symuluj przepływ lokalnie", {"request": {"max_steps": 20}}),
            ("temporal.analyze", "Analizuj harmonogram lokalnie", {}),
            ("artifact.process.compile", "Skompiluj procesy modelu", {}),
        ):
            actions.append({"id": "local:" + operation, "command_id": "local:" + operation, "label": label,
                            "kind": "local_analysis", "provider_ref": operation, "callable": operation in self.providers,
                            "effects": "NONE", "connection": "LOCAL", "reason": "AVAILABLE_OFFLINE",
                            "argument_defaults": defaults, "scope": "CURRENT_PROJECT_WITH_SELECTED_OBJECT_CONTEXT"})
        return {"schema": "lion.studio-object-actions/v1", "status": "AVAILABLE", "project_id": project["project_id"],
                "registry_digest": registry["digest"], "object_ref": {"artifact_id": artifact_id} if artifact_id else {"relation_id": relation_id},
                "items": actions, "local_compiler_available": True, "runtime_admission": "CHECK_SELECTED_PROVIDER"}

    def _object_plan(self, arguments):
        if not isinstance(arguments, dict) or set(arguments) - {"project", "artifact_id", "relation_id", "command_id", "registry_digest", "arguments", "relation_context_id"}:
            raise ValueError("OBJECT_PLAN_FIELDS")
        project = arguments.get("project")
        catalogue = self._object_actions({k: arguments[k] for k in ("project", "artifact_id", "relation_id") if k in arguments})
        if arguments.get("registry_digest") != catalogue["registry_digest"]:
            raise ValueError("CORE_REGISTRY_STALE")
        action = next((a for a in catalogue["items"] if a["command_id"] == arguments.get("command_id")), None)
        if action is None or not action["callable"]:
            raise ValueError("OBJECT_ACTION_NOT_CALLABLE")
        provided = arguments.get("arguments", {})
        if not isinstance(provided, dict):
            raise ValueError("OBJECT_ACTION_ARGUMENTS_OBJECT")
        args = {**deepcopy(action.get("argument_defaults", {})), **provided}
        if action["kind"] == "local_analysis":
            args["project"] = deepcopy(project)
            request = {"operation": action["provider_ref"], "arguments": args}
        else:
            request = {"operation": action["id"], "arguments": args, "project": deepcopy(project), "registry_digest": catalogue["registry_digest"]}
            if action.get("revision") is not None:
                request["revision"] = action["revision"]
            if arguments.get("relation_context_id"):
                request["relation_id"] = arguments["relation_context_id"]
            resolve_command(project, action["id"], self.providers, registry_digest=catalogue["registry_digest"], revision=action.get("revision"), relation_id=arguments.get("relation_context_id"))
        from .lpcl import compile_program, default_program
        # One observation phase: compilation records an intent. CoreAPI dispatch
        # remains an independent explicit action with its exact pinned request.
        source = (default_program().split("PHASE_1=", 1)[0] + "END\n").replace("MISSION_CLASS=HYBRID_FLEET_MISSION", "MISSION_CLASS=LOGICAL_FLEET_MISSION")
        source = source.replace("LOCAL_FLEET_ROLES=\nBUILDER\nVERIFIER\nROLE_SEPARATION=\nBUILDER!=VERIFIER\n", "ROLE_SEPARATION=\n")
        pin = digest({"request": request, "object_ref": catalogue["object_ref"]})
        source = source.replace("studio_mosaic_candidate", "object_" + pin[:20]).replace("studio:authored-candidate", "studio:object-action:" + pin)
        source = source.replace("Zaprojektować i zweryfikować jedną ograniczoną generację artefaktu.", "Przygotować przypięty zamiar akcji CoreAPI dla wybranego obiektu.")
        source = "# CORE_API_REQUEST_SHA256=" + digest(request) + "\n# EXECUTION=EXPLICIT_CORE_DISPATCH_REQUIRED\n" + source
        compilation = json.loads(_json(compile_program(source)))
        result = {"schema": "lion.studio-object-action-plan/v1", "status": "PREPARED", "object_ref": catalogue["object_ref"],
                  "action": action, "registry_digest": catalogue["registry_digest"], "source": source, "compilation": compilation,
                  "execution_request": request, "request_digest": digest(request), "authority_effect": "NONE", "runtime_effect": "NONE",
                  "execution": "EXPLICIT_CORE_DISPATCH_REQUIRED", "lpcl_scope": "OBSERVATION_INTENT_NOT_PROVIDER_EXECUTION"}
        result["plan_digest"] = digest(result)
        return result

    def _runtime(self, operation, arguments):
        """Runtime integration belongs to the independent broker, including CLI use."""
        from .runtime_bridge import RuntimeBridge
        with self.lock:
            if self._runtime_owner is None:
                self._runtime_owner = RuntimeBridge(self.workspace)
            owner = self._runtime_owner
        arguments = deepcopy(arguments)
        expected = arguments.pop("_expected_runtime_binding_digest", None)
        if operation == 'model.readback':
            # Historical evidence remains readable after a configuration edit;
            # its explicit recorded binding is checked by the journal owner.
            if expected is not None and expected != arguments.get('runtime_binding_digest'):
                raise ValueError('RUNTIME_LOCAL_INVOCATION_IDENTITY_MISMATCH')
            return self._runtime_call(owner, operation, arguments)
        if expected is None:
            # Existing host adapters keep their original interface. A finite
            # R9 communication plan always supplies the stronger binding pin.
            return self._runtime_call(owner, operation, arguments)
        if not callable(getattr(owner, "bound_configuration", None)):
            raise ValueError("RUNTIME_BOUND_CONFIGURATION_NOT_SUPPORTED")
        with owner.bound_configuration(expected):
            return self._runtime_call(owner, operation, arguments)

    def _runtime_call(self, owner, operation, arguments):
        if operation == "binding":
            return owner.binding()
        if operation == "status":
            return owner.status(refresh=True) if arguments.get("refresh") is True else owner.status()
        if operation.startswith("saas."):
            return owner.saas(operation.split(".", 1)[1], arguments)
        if operation.startswith("browser.session."):
            return owner.browser_session(operation.rsplit(".", 1)[1], arguments)
        if operation.startswith("conversations."):
            if operation.split(".", 1)[1] in ("browser-status", "dispatch-candidates", "dispatch", "close-waiting", "read-waiting"):
                return owner.conversation_browser(operation.split(".", 1)[1], arguments)
            return owner.conversations(operation.split(".", 1)[1], arguments)
        if operation == "snapshot":
            return owner.snapshot(arguments.get("mission_id"))
        if operation == "configure":
            return owner.configure(arguments["config"])
        if operation == "lpcl.template":
            return owner.panel_template()
        if operation == "lpcl.validate":
            return owner.validate_lpcl(arguments)
        if operation == "lpcl.register":
            return owner.register_lpcl(arguments)
        if operation == "model.invoke":
            # Geometric input ports carry their object as `request`; direct
            # administrative calls use the same typed request at the top level.
            return owner.invoke_model(arguments.get("request", arguments))
        if operation == 'model.readback':
            return owner.model_readback(arguments)
        if operation == "fleet.project":
            from .fleet import project_runtime_fleet
            return project_runtime_fleet(arguments["project"], owner.snapshot(arguments.get("mission_id")))
        if operation == "artifact.create":
            from .fleet import add_runtime_artifact
            return add_runtime_artifact(arguments["project"], arguments["kind"], name=arguments.get("name"),
                                        provider_ref=arguments.get("provider_ref"), parent_id=arguments.get("parent_id"))
        raise ValueError("RUNTIME_OPERATION_UNKNOWN")

    def _communication(self, operation, arguments):
        from .communication_hub import CommunicationHub
        with self.lock:
            if self._communication_owner is None:
                def invoke(provider_ref, provider_arguments):
                    routed = self.dispatch({"operation": provider_ref, "arguments": provider_arguments})
                    if routed.get("result") is None:
                        raise ValueError(routed.get("error", {}).get("message", "COMMUNICATION_PROVIDER_REFUSED"))
                    return {**routed["result"], "routing_receipt": routed.get("receipt")}
                self._communication_owner = CommunicationHub(self.workspace, invoke=invoke)
            owner = self._communication_owner
        if operation == "catalog":
            return owner.catalog()
        if operation == "profiles":
            return owner.profiles()
        if operation == "profile.save":
            return owner.save_profile(arguments)
        if operation == "plan":
            return owner.plan(arguments)
        if operation == "execute":
            return owner.execute(arguments.get("request_id"), arguments.get("plan_digest"))
        if operation == "transport":
            return owner.transport(arguments.get("request_id"), arguments.get("plan_digest"), arguments.get("leg_id"))
        if operation == "status":
            return owner.status(arguments.get("request_id"), refresh=arguments.get("refresh", False))
        if operation == "list":
            return owner.list_runs(arguments.get("limit", 50))
        raise ValueError("COMMUNICATION_OPERATION_UNKNOWN")

    def _spawn(self, arguments):
        from .spawn import prepare_candidate
        from .studio_broker import StudioBroker
        return prepare_candidate(arguments, source_root=self.source_root, broker=StudioBroker(self.workspace))

    def _artifact(self, operation, arguments):
        from .artifact_service import ArtifactService
        with self.lock:
            if self._artifact_owner is None:
                self._artifact_owner = ArtifactService(self.workspace)
            owner = self._artifact_owner
        return owner.dispatch(operation, arguments)

    def register_provider(self, provider_ref, callback, *, kind="deterministic", effects="NONE", contract_ref=""):
        """Host integration only; JSON requests cannot register functions or URLs."""
        if not isinstance(provider_ref, str) or not provider_ref or not callable(callback):
            raise ValueError("BROKER_PROVIDER_INVALID")
        if kind not in ("deterministic", "model") or effects not in ("NONE", "CODE_CHANGE", "RUNTIME_REGISTRATION", "SOURCE_CHANGE", "SERVICE_START", "DATABASE_CHANGE", "EXTERNAL_SEND_ATTEMPT"):
            raise ValueError("BROKER_PROVIDER_CONTRACT_INVALID")
        if kind == "model" and effects != "NONE":
            raise ValueError("BROKER_MODEL_OUTPUT_IS_NOT_EFFECT_AUTHORITY")
        with self.lock:
            if provider_ref in self.providers:
                raise ValueError("BROKER_PROVIDER_ALREADY_REGISTERED")
            self.providers[provider_ref] = {"callback": callback, "provider_ref": provider_ref,
                                            "kind": kind, "effects": effects, "contract_ref": contract_ref}

    def status(self):
        with self._connect() as db:
            counts = dict(db.execute("SELECT status,COUNT(*) FROM routing_runs GROUP BY status"))
        return {"schema": "lion.routing-broker-status/v1", "broker_id": self.broker_id,
                "address": "local://" + self.broker_id, "transport": "IN_PROCESS_ADAPTER", "independent_service_available": True,
                "provider_count": len(self.providers), "runs": counts,
                "external_model": "BOUND" if any(p["kind"] == "model" and not p.get("simulation_only") and not p.get("connection_required") for p in self.providers.values()) else "CHECK_RUNTIME_STATUS",
                "runtime_adapter": "AVAILABLE_REQUIRES_LIVE_CHECK", "production_federation": "CHECK_RUNTIME_STATUS"}

    def capabilities(self, project=None):
        with self.lock:
            providers = [{key: value for key, value in provider.items() if key != "callback"}
                         for _, provider in sorted(self.providers.items())]
        result = {"schema": "lion.routing-capabilities/v1", "broker": self.status(), "providers": providers,
                  "max_pipeline_steps": MAX_STEPS, "semantic_axes": list(SEMANTIC_AXES),
                  "shell_commands": False, "dynamic_imports": False, "local_service_start": "EXPLICIT_CONFIGURED_PYTHON_SCRIPT_ONLY", "source_changes": "PINNED_SOURCE_WORKSPACE_PLANS"}
        if project is not None:
            result["registry"] = compile_registry(project, self.providers)
        return result

    def _begin(self, request):
        run_id = str(uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        record = {"id": run_id, "schema": "lion.routing-run/v1", "status": "STARTED", "created_at": created_at,
                  "broker_id": self.broker_id, "request_digest": digest(request), "result": None,
                  "receipt": None, "semantic9d": semantic_frame(request.get("semantic9d"))}
        with self._connect() as db:
            db.execute("INSERT INTO routing_runs VALUES (?,?,?,?,?)", (run_id, created_at, "STARTED", _json(request), _json(record)))
        return record

    def _finish(self, record, *, result=None, error=None, provider=None):
        record["result"] = deepcopy(result)
        outcome = result.get("status", "RETURNED") if isinstance(result, dict) else "RETURNED"
        delivered = error is None
        local_outcome = (provider and provider.get('provider_ref') in {'runtime.model.invoke', 'runtime.model.readback'}
                         and outcome in LOCAL_MODEL_UNSUCCESSFUL)
        if not error and (outcome in UNSUCCESSFUL_OUTCOMES or local_outcome):
            error = {"code": "PROVIDER_OUTCOME_NOT_SUCCESS", "message": str(outcome)}
        record["status"] = "FAILED" if error else "COMPLETED"
        record["provider_outcome"] = outcome if delivered else "NOT_RETURNED"
        if error:
            record["error"] = error
        receipt = {"schema": "lion.routing-receipt/v1", "run_id": record["id"], "broker_id": self.broker_id,
                   "status": record["status"], "provider_ref": provider.get("provider_ref") if provider else None,
                   "routing_status": "DELIVERED" if delivered else "REFUSED_OR_FAILED",
                   "provider_outcome": record["provider_outcome"],
                   "provider_kind": provider.get("kind") if provider else None, "effects": provider.get("effects") if provider else "NONE",
                   "request_digest": record["request_digest"], "result_digest": digest(result),
                   "semantic_digest": digest(record["semantic9d"]), "completed_at": datetime.now(timezone.utc).isoformat(),
                   "scope": "LOCAL_BROKER_ROUTING", "production_observed": False}
        with self.lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT value FROM routing_meta WHERE key='receipt_head'").fetchone()
            receipt["previous_digest"] = previous[0] if previous else None
            receipt["digest"] = digest(receipt)
            record["receipt"] = receipt
            db.execute("INSERT OR REPLACE INTO routing_meta VALUES ('receipt_head',?)", (receipt["digest"],))
            db.execute("UPDATE routing_runs SET status=?,record_json=? WHERE id=?", (record["status"], _json(record), record["id"]))
        return deepcopy(record)

    def dispatch(self, request):
        _checked(request)
        if not isinstance(request, dict):
            raise ValueError("BROKER_REQUEST_OBJECT_REQUIRED")
        record = self._begin(request)
        provider = None
        try:
            operation = request.get("operation")
            arguments = deepcopy(request.get("arguments", {}))
            if not isinstance(arguments, dict):
                raise ValueError("BROKER_ARGUMENTS_OBJECT_REQUIRED")
            if request.get("project") is not None and (operation in ("model.validate", "model.simulate", "temporal.analyze", "algorithm.simulate")
                    or isinstance(operation, str) and operation.startswith(("artifact/", "relation/", "process/"))):
                arguments.setdefault("project", deepcopy(request["project"]))
            if isinstance(operation, str) and operation.startswith(("artifact/", "relation/", "process/")):
                project = arguments.get("project")
                command = resolve_command(project, operation, self.providers, registry_digest=request.get("registry_digest"),
                                          revision=request.get("revision"), relation_id=request.get("relation_id"))
                if command.get("operation") == "core.describe":
                    return self._finish(record, result=command)
                operation = command["provider_ref"]
                defaults = deepcopy(command.get("argument_defaults", {}))
                defaults.update(arguments)
                arguments = defaults
                if command["kind"] == "port":
                    argument_key = command.get("input_argument", "input")
                    value = arguments.get(argument_key)
                    if command["type"] == "object" and argument_key not in arguments:
                        value = arguments
                    if value is None or not _typed(value, command["type"]):
                        raise ValueError("CORE_PORT_INPUT_TYPE_MISMATCH")
                    bound_contract = command.get("contract_ref")
                    if not bound_contract or bound_contract != self.providers[operation]["contract_ref"]:
                        raise ValueError("CORE_PROVIDER_CONTRACT_MISMATCH")
            with self.lock:
                provider = self.providers.get(operation)
            if provider is None:
                raise ValueError("BROKER_PROVIDER_NOT_BOUND: " + str(operation))
            result = provider["callback"](arguments)
            _checked(result)
            return self._finish(record, result=result, provider=provider)
        except (ConflictError, ValueError, TypeError, KeyError, ImportError, OSError, OverflowError) as exc:
            error={"code": "CONFLICT" if isinstance(exc, (ConflictError, SourceConflict)) else "ROUTING_REFUSED", "message": str(exc)[:2000]}
            from .local_model_capacity import LocalContextCapacityError
            if isinstance(exc,LocalContextCapacityError):error['local_capacity']=deepcopy(exc.local_capacity)
            return self._finish(record,error=error,provider=provider)
        except Exception as exc:
            # A provider failure is durable without exposing source paths or a traceback.
            return self._finish(record, error={"code": "PROVIDER_FAILED", "message": type(exc).__name__}, provider=provider)

    def pipeline(self, request):
        _checked(request)
        steps = request.get("steps") if isinstance(request, dict) else None
        if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
            raise ValueError("BROKER_PIPELINE_LIMIT: expected 1..50 steps")
        ids = set()
        for step in steps:
            if not isinstance(step, dict) or not isinstance(step.get("id"), str) or not step["id"] or step["id"] in ids:
                raise ValueError("BROKER_PIPELINE_STEP_ID")
            if not isinstance(step.get("arguments", {}), dict) or not isinstance(step.get("bindings", []), list):
                raise ValueError("BROKER_PIPELINE_ARGUMENTS")
            dependencies = step.get("depends_on", [])
            if not isinstance(dependencies, list) or any(not isinstance(item, str) or item not in ids for item in dependencies):
                raise ValueError("BROKER_PIPELINE_ORDER: dependencies must reference an earlier step")
            for binding in step.get("bindings", []):
                if not isinstance(binding, dict) or binding.get("step_id") not in dependencies or not isinstance(binding.get("argument"), str) or not isinstance(binding.get("pointer", ""), str):
                    raise ValueError("BROKER_PIPELINE_BINDING")
            ids.add(step["id"])
        record = self._begin(request)
        results, records = {}, []
        for step in steps:
            arguments = deepcopy(step.get("arguments", {}))
            try:
                for binding in step.get("bindings", []):
                    value = results[binding["step_id"]]["result"]
                    pointer = binding.get("pointer", "")
                    if pointer and not pointer.startswith("/"):
                        raise ValueError("BROKER_PIPELINE_JSON_POINTER")
                    for part in pointer.split("/")[1:] if pointer else []:
                        key = part.replace("~1", "/").replace("~0", "~")
                        value = value[int(key)] if isinstance(value, list) else value[key]
                    arguments[binding["argument"]] = deepcopy(value)
                item = self.dispatch({**{key: deepcopy(value) for key, value in step.items() if key not in ("id", "bindings", "depends_on", "arguments")},
                                      "arguments": arguments, "project": request.get("project"), "semantic9d": request.get("semantic9d")})
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                return self._finish(record, result={"steps": records}, error={"code": "PIPELINE_BINDING_FAILED", "message": str(exc)[:2000]})
            results[step["id"]] = item
            records.append({"step_id": step["id"], **item})
            candidate = {"steps": records, "outputs": {key: value["result"] for key, value in results.items()}}
            if len(_json(candidate).encode("utf-8")) > MAX_BODY - 65536:
                references = [{"step_id": entry["step_id"], "id": entry["id"], "status": entry["status"], "receipt": entry["receipt"]} for entry in records]
                return self._finish(record, result={"steps": references, "results_omitted": True, "detail": "Each child run remains available by id"},
                                    error={"code": "PIPELINE_RESULT_LIMIT", "message": "Aggregate result exceeds 16 MiB; later steps were not invoked"})
            if item["status"] != "COMPLETED":
                return self._finish(record, result={"steps": records}, error={"code": "PIPELINE_STEP_FAILED", "message": step["id"]})
        return self._finish(record, result={"steps": records, "outputs": {key: value["result"] for key, value in results.items()}})

    def list_runs(self, limit=50):
        limit = max(1, min(500, int(limit)))
        with self._connect() as db:
            rows = db.execute("SELECT record_json FROM routing_runs ORDER BY created_at DESC,id DESC LIMIT ?", (limit,)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def get_run(self, run_id):
        with self._connect() as db:
            row = db.execute("SELECT record_json FROM routing_runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise ValueError("BROKER_RUN_NOT_FOUND")
        return json.loads(row[0])


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("BROKER_REDIRECT_REFUSED")


class RemoteRoutingBroker:
    """Loopback-only adapter. The token is read from a file, never placed in URLs."""

    def __init__(self, url, token_file):
        parsed = urlparse(url)
        try:
            local = ipaddress.ip_address(parsed.hostname or "").is_loopback
        except ValueError:
            local = False
        if parsed.scheme != "http" or not local or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            raise ValueError("BROKER_URL_MUST_BE_LOOPBACK_HTTP")
        self.url = url.rstrip("/")
        self.token = Path(token_file).read_text(encoding="utf-8").strip()
        if len(self.token) < 32 or not self.token.isascii():
            raise ValueError("BROKER_TOKEN_INVALID")
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())

    def _request(self, path, body=None):
        request = Request(self.url + path, None if body is None else _json(_checked(body)).encode("utf-8"),
                          headers={"X-Lion-Broker-Token": self.token, "Content-Type": "application/json"})
        # One bounded browser attempt may consume its 120-second budget;
        # leave room for pinned preflight/readback at the remote boundary.
        with self.opener.open(request, timeout=180) as response:
            raw = response.read(MAX_BODY + 1)
        if len(raw) > MAX_BODY:
            raise ValueError("BROKER_RESPONSE_LIMIT")
        return json.loads(raw)

    def status(self):
        return self._request("/health")

    def capabilities(self, project=None):
        return self._request("/capabilities", {"project": project})

    def dispatch(self, request):
        return self._request("/dispatch", request)

    def pipeline(self, request):
        return self._request("/pipeline", request)

    def list_runs(self, limit=50):
        return self._request("/runs?limit=" + str(int(limit)))

    def get_run(self, run_id):
        from urllib.parse import quote
        return self._request("/runs?id=" + quote(str(run_id), safe=""))


def create_broker_server(workspace, port=18866, token_file=None):
    broker = RoutingBroker(workspace)
    token_path = Path(token_file) if token_file else Path(workspace) / "broker.token"
    token_path.parent.mkdir(parents=True, exist_ok=True)
    if token_path.exists():
        token = token_path.read_text(encoding="utf-8").strip()
    else:
        token = secrets.token_urlsafe(48)
        fd = os.open(token_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(token)
    if len(token) < 32 or not token.isascii():
        raise ValueError("BROKER_TOKEN_INVALID")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, value, status=200):
            raw = _json(value).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def allowed(self):
            host = self.headers.get("Host", "")
            expected = "127.0.0.1:" + str(self.server.server_port)
            return host == expected and not self.headers.get("Origin") and secrets.compare_digest(self.headers.get("X-Lion-Broker-Token", ""), token)

        def do_GET(self):
            if not self.allowed():
                return self.send({"error": "BROKER_AUTH_REQUIRED"}, 403)
            path = urlparse(self.path)
            query = parse_qs(path.query)
            try:
                if path.path == "/health":
                    return self.send({**broker.status(), "transport": "INDEPENDENT_LOOPBACK_HTTP", "address": "http://127.0.0.1:" + str(self.server.server_port)})
                if path.path == "/runs":
                    return self.send(broker.get_run(query["id"][0]) if "id" in query else broker.list_runs(query.get("limit", [50])[0]))
                return self.send({"error": "NOT_FOUND"}, 404)
            except (ValueError, TypeError) as exc:
                return self.send({"error": str(exc)}, 400)

        def do_POST(self):
            if not self.allowed():
                return self.send({"error": "BROKER_AUTH_REQUIRED"}, 403)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= MAX_BODY:
                    raise ValueError("BROKER_BODY_LIMIT")
                body = json.loads(self.rfile.read(size))
                _checked(body)
                if not isinstance(body, dict):
                    raise ValueError("BROKER_REQUEST_OBJECT_REQUIRED")
                if self.path == "/capabilities":
                    return self.send(broker.capabilities(body.get("project")))
                if self.path == "/dispatch":
                    return self.send(broker.dispatch(body))
                if self.path == "/pipeline":
                    return self.send(broker.pipeline(body))
                return self.send({"error": "NOT_FOUND"}, 404)
            except (ValueError, TypeError, KeyError) as exc:
                return self.send({"error": str(exc)}, 400)

    server = ThreadingHTTPServer(("127.0.0.1", int(port)), Handler)
    server.daemon_threads = True
    server.broker, server.token_file = broker, token_path
    return server
