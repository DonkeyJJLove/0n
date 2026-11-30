"""Finite Help phases over the pinned canonical LION execution driver.

This is an application adapter, not a second scheduler. Every effect is invoked
by an explicit HelpService call. Merely compiling/registering never dispatches.
The panel surface is exported for inspection; it is not a supported remote
fleet-runtime declaration and is never silently registered at Mission Control.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from threading import RLock
from time import monotonic
from uuid import uuid4

from ._vendor.lion_canonical import execution_driver as driver
from ._vendor.lion_canonical.phase_execution_contract import (
    compile_panel_phase_contracts, preflight_execution_contracts,
)
from .lpcl import compile_program
from .workspace_db import connect_workspace

SOURCE_HEAD = "d367e47cf4f72e450cc212908b2cdfed14ceb805"
SOURCE_TREE = "b92133d258b6fbf2c7f1d16d992e08d2a3609a0c"
SCHEMA = "lion.studio-help-mission/v1"
_IDENTITY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,179}$")
_SHA = re.compile(r"^[0-9a-f]{64}$")
_LOCK_GUARD = RLock()
_LOCKS = {}


class HelpMissionError(ValueError):
    pass


def _canon(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _digest(value):
    return sha256(_canon(value).encode("utf-8")).hexdigest()


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _forward_only_clock():
    """Use monotonic progression without hiding a forward wall-clock jump.

    This instance's observed UTC never regresses. It is at least the current
    wall sample, so a fixed absolute deadline cannot be extended. A new
    instance starts at current UTC; stored activation/deadline values are
    never rebased, and an injected test/application clock stays unchanged.
    """
    origin = datetime.now(timezone.utc)
    tick = monotonic()
    latest = origin
    lock = RLock()

    def now():
        nonlocal latest
        with lock:
            elapsed = max(0.0, monotonic() - tick)
            latest = max(latest, datetime.now(timezone.utc), origin + timedelta(seconds=elapsed))
            return latest.isoformat().replace("+00:00", "Z")
    return now


def _identity(value, name):
    if type(value) is not str or not _IDENTITY.fullmatch(value):
        raise HelpMissionError("HELP_MISSION_" + name.upper() + "_INVALID")
    return value


def _sha(value, name):
    if type(value) is not str or not _SHA.fullmatch(value):
        raise HelpMissionError("HELP_MISSION_" + name.upper() + "_INVALID")
    return value


@dataclass(frozen=True)
class HelpPhase:
    phase_id: str
    title: str
    execution_class: str
    capability: str
    effect_ceiling: str
    completion: str
    role: str


PHASES = (
    HelpPhase("BIND_CONTEXT", "Bind exact object and source context", "OBSERVE", "STUDIO_HELP_CONTEXT_READ", "NONE", "HELP_CONTEXT_BOUND=PASS", "OBSERVER"),
    HelpPhase("SAAS_CANDIDATE", "Read one bound SaaS candidate", "COGNITIVE", "SAAS_DELEGATION", "NONE", "HELP_CANDIDATE_OBSERVED=PASS", "AUTHOR"),
    HelpPhase("CONFRONT_CANDIDATE", "Confront candidate against source evidence", "VERIFY", "STUDIO_HELP_CONFRONT", "NONE", "HELP_CONFRONTATION_PASS=PASS", "VERIFIER"),
    HelpPhase("PUBLISH_DESCRIPTION", "Publish one current knowledge revision", "MUTATE", "STUDIO_HELP_KNOWLEDGE_WRITE", "BOUNDED_LOCAL", "HELP_DESCRIPTION_READBACK=PASS", "PUBLISHER"),
)

BUILD_PHASES = (
    HelpPhase("READ_CURRENT_SOURCES", "Bind current application source baseline", "OBSERVE", "STUDIO_MODEL_READ", "NONE", "HELP_BUILD_SOURCE_BOUND=PASS", "OBSERVER"),
    HelpPhase("ANALYZE_HELP_DELTA", "Confront bounded capability design", "COGNITIVE", "SAAS_DELEGATION", "NONE", "HELP_BUILD_DESIGN_BOUND=PASS", "AUTHOR"),
    HelpPhase("IMPLEMENT_HELP_CANDIDATE", "Write isolated capability candidate", "MUTATE", "STUDIO_SANDBOX_FILE_WRITE", "BOUNDED_LOCAL", "HELP_BUILD_CANDIDATE_OBSERVED=PASS", "PUBLISHER"),
    HelpPhase("VERIFY_HELP_BEHAVIOR", "Independently verify candidate behavior", "VERIFY", "STUDIO_CANDIDATE_VERIFY", "NONE", "HELP_BUILD_TESTS_READBACK=PASS", "VERIFIER"),
    HelpPhase("PACKAGE_HELP_UPGRADE", "Package exact reviewed update candidate", "MUTATE", "STUDIO_SANDBOX_FILE_WRITE", "BOUNDED_LOCAL", "HELP_BUILD_PACKAGE_OBSERVED=PASS", "PUBLISHER"),
    HelpPhase("VERIFY_APPLY_ROLLBACK", "Verify scoped apply and rollback readiness", "VALIDATE", "STUDIO_CANDIDATE_VERIFY", "NONE", "HELP_BUILD_ROLLBACK_READBACK=PASS", "VERIFIER"),
)


def compile_help_program(generation):
    """Compile both real LPCL surfaces from the same immutable phase spec."""
    return _compile_program(generation, PHASES, "HELP_DESCRIPTION")


def compile_build_program(generation):
    """Prepare a finite construction mission; never infer that it was executed.

    This blueprint reuses capability declarations already present in the pinned
    Studio compiler. Empty-registry preflight is intentionally unbound. The
    independently executed implementation/test receipts are separate evidence,
    not a forged retrospective activation of this program.
    """
    result = _compile_program(generation, BUILD_PHASES, "HELP_CAPABILITY_BUILD")
    result["activation"] = "DECLARED_NOT_ACTIVATED"
    result["execution"] = "NOT_EXECUTED_BY_THIS_LPCL"
    result["deployment_boundary"] = "SEPARATE_EXACT_UPDATE_APPLY_BY_OPERATOR"
    return result


def _compile_program(generation, phases, program_kind, *, program_options=None):
    if type(generation) is not dict:
        raise HelpMissionError("HELP_MISSION_GENERATION_INVALID")
    identifier = _identity(generation.get("id"), "generation_id")
    mission_id = _identity(generation.get("mission_id"), "mission_id")
    execution_id = "help-run-" + sha256(identifier.encode("utf-8")).hexdigest()[:32]
    epoch = generation.get("epoch", 1)
    if type(epoch) is not int or not 1 <= epoch <= 1000000:
        raise HelpMissionError("HELP_MISSION_EPOCH_INVALID")
    context_digest = _sha(generation.get("context_digest"), "context_digest")
    criteria_digest = _sha(generation.get("criteria_digest"), "criteria_digest")
    budget = deepcopy(generation.get("budget"))
    if type(budget) is not dict:
        raise HelpMissionError("HELP_MISSION_BUDGET_INVALID")
    options = program_options or {}
    max_seconds = budget.get("max_seconds", 120)
    max_attempts = budget.get("max_attempts", 1)
    if type(max_seconds) is not int or not 1 <= max_seconds <= options.get('budget_ceiling', 600) or type(max_attempts) is not int or not 1 <= max_attempts <= 3:
        raise HelpMissionError("HELP_MISSION_BUDGET_INVALID")
    deadline_unix = generation.get("deadline_unix")
    deadline_at = generation.get("deadline_at", generation.get("deadline"))
    if deadline_unix is not None:
        if type(deadline_unix) not in {int, float} or not math.isfinite(deadline_unix) or deadline_unix <= 0 or deadline_at is not None:
            raise HelpMissionError("HELP_MISSION_DEADLINE_INVALID")
    elif deadline_at is not None:
        try:
            if type(deadline_at) is not str or len(deadline_at) > 64 or datetime.fromisoformat(deadline_at.replace("Z", "+00:00")).tzinfo is None:
                raise ValueError()
        except ValueError:
            raise HelpMissionError("HELP_MISSION_DEADLINE_INVALID") from None
    # Exact source bytes bind more than phase semantics: scope, criteria and
    # budget are frozen before the probabilistic candidate is requested.
    binding = {"id": identifier, "mission_id": mission_id, "epoch": epoch,
               "context_digest": context_digest, "criteria_digest": criteria_digest,
               "subject_ref": generation.get("reference", generation.get("ref", (generation.get("subject") or {}).get("ref") if type(generation.get("subject")) is dict else generation.get("subject"))), "budget": budget,
               "deadline_at": deadline_at, "deadline_unix": deadline_unix,
               "predecessor_id": generation.get("predecessor_id"),
               "program_kind": program_kind}
    binding_digest = _digest(binding)
    building = program_kind == "HELP_CAPABILITY_BUILD"
    options = program_options or {}
    currentness = ("STUDIO_SOURCE_SNAPSHOT_DIGEST", "STUDIO_CANDIDATE_BASE_DIGEST", "HELP_BUILD_EPOCH") if building else ("HELP_SUBJECT_REVISION", "HELP_CONTEXT_DIGEST", "HELP_BINDING_EPOCH")
    evidence = ("HELP_BUILD_CRITERIA_DIGEST", "HELP_BUILD_PHASE_RECEIPT_DIGEST") if building else ("HELP_CRITERIA_DIGEST", "HELP_SOURCE_PACKAGE_DIGEST")
    goal = "Build and verify one isolated contextual Help capability upgrade" if building else "Produce one source-bound versioned contextual Help artifact"
    currentness = options.get("currentness", currentness)
    evidence = options.get("evidence", evidence)
    goal = options.get("goal", goal)
    panel = [f"RUN={execution_id}", "PROJECT=LION_EVOLUSION", "MODE=AUTONOMOUS_EXECUTE",
             "CONTROL_LANGUAGE=LPCL/1.2", f"MISSION_ID={mission_id}",
             "MISSION_TITLE=" + options.get("title", "0n contextual Help"), "MISSION_OBJECTIVE=" + goal,
             "MISSION_DESCRIPTION=" + options.get("description", "Finite Studio Help adapter; no remote activation or fleet request."),
             "LOGICAL_DRONE_COUNT=" + str(len(options.get('logical_roles', ('AUTHOR',)))), "MATERIAL_DRONE_COUNT=0",
             "PROTOCOLS=LPCL,EVIDENCE,VALIDATION,RECEIPT,LINEAGE",
             f"HELP_BINDING_DIGEST={binding_digest}", f"HELP_EPOCH={epoch}"]
    canonical = [f"RUN={execution_id}", "PROJECT=LION_EVOLUSION", "PROCESS_LANGUAGE=LPCL", "LPCL_VERSION=1.2",
                 "MISSION_CLASS=HYBRID_FLEET_MISSION", f"MISSION_ID={mission_id}",
                 "PRIMARY_GOAL=", goal, "",
                 "SCOPE_DOMAINS=", options.get("domain", "STUDIO_HELP_IMPLEMENTATION" if building else "STUDIO_HELP"), "", "SCOPE_RESOURCES=", options.get("resource_prefix", "studio-update-candidate:" if building else "help:") + identifier, "",
                 "WIDENING_ALLOWED=FALSE", "LOGICAL_FLEET_ROLES=", *options.get('logical_roles', ('AUTHOR',)), "",
                 "LOCAL_FLEET_ROLES=", *options.get('local_roles', ('OBSERVER','VERIFIER','PUBLISHER')), "",
                 "ROLE_SEPARATION=", options.get('role_separation','AUTHOR!=VERIFIER'), "", "MAX_WIP=1", "TERMINATION=COMPLETE_ON_DONE",
                 "AUTHORITY_EFFECT=NONE", "RUNTIME_EFFECT=NONE", "LINEAGE=",
                 "binding-sha256:" + binding_digest, "context-sha256:" + context_digest,
                 "criteria-sha256:" + criteria_digest, "source-head:" + SOURCE_HEAD, "source-tree:" + SOURCE_TREE, ""]
    for ordinal, phase in enumerate(phases, 1):
        prefix = f"PHASE_{ordinal:02d}"
        panel.extend([f"{prefix}={phase.phase_id}|{phase.title}", f"{prefix}_EXECUTION_CLASS={phase.execution_class}",
                      f"{prefix}_CAPABILITY_CLASS={phase.capability}", f"{prefix}_EFFECT_CEILING={phase.effect_ceiling}",
                      f"{prefix}_BINDING_MODE=DYNAMIC", f"{prefix}_ON_MISSING_CAPABILITY=ESCALATE",
                      f"{prefix}_AUTO_RESUME=FALSE", f"{prefix}_VERIFY_BEFORE_MUTATE=TRUE",
                      f"{prefix}_CURRENTNESS={','.join(currentness)}", f"{prefix}_EVIDENCE={','.join(evidence)}",
                      f"{prefix}_COMPLETION_01={phase.completion}"])
        mutate = phase.execution_class == "MUTATE"
        canonical.extend([f"PHASE_{ordinal-1}={phase.phase_id}",
                          "TRANSITION_CLASS=" + ("ACTION_REQUIRED" if mutate else "INTERNAL"),
                          "OPERATOR=" + ("EMIT_ACTION_INTENT" if mutate else "VERIFY" if phase.execution_class == "VERIFY" else "RECONCILE"),
                          "ROLE=" + phase.role, "EVIDENCE_REQUIREMENTS=", *evidence, "",
                          "CURRENTNESS_REQUIREMENTS=", *currentness, "", "AUTHORITY_REQUIREMENTS=",
                          *([options.get("operator_event", "EXPLICIT_EXACT_BUILD_LPCL_LAUNCH" if building else "EXPLICIT_HELP_GENERATE")] if mutate else []), "", "EXPECTED_POSTCONDITIONS=", phase.completion.split("=")[0], "",
                          "REPLAY_POLICY=RECONCILE_FIRST", "IDEMPOTENCY_CLASS=" + ("IDEMPOTENT" if mutate else "PURE"),
                          "RETRY_MAX_ATTEMPTS=0", "RETRY_ON_EXHAUSTED=HANDOFF"])
        if mutate:
            canonical.extend(["WRITE_SCOPES=", options.get("write_prefix", "isolated-candidate:" if building else "knowledge:") + mission_id, ""])
        canonical.extend(["EXECUTION_CLASS=" + phase.execution_class, "CAPABILITY_CLASS=", phase.capability, "",
                          "EFFECT_CEILING=" + phase.effect_ceiling, "BINDING_MODE=DYNAMIC", "ON_MISSING_CAPABILITY=ESCALATE",
                          "AUTO_RESUME=FALSE", "VERIFY_BEFORE_MUTATE=TRUE", "CURRENTNESS_CONTRACT=", *currentness, "",
                          "EVIDENCE_CONTRACT=", *evidence, "", "COMPLETION=" + phase.completion, ""])
    canonical.append("END")
    panel_source = "\n".join(panel) + "\n"
    canonical_source = "\n".join(canonical) + "\n"
    # The canonical compiler retains immutable tuples inside FleetMissionIR.
    # Normalize trusted derived representations at this adapter's JSON boundary;
    # do not weaken RoutingBroker's strict validation of external inputs/results.
    compiled = json.loads(_canon(compile_program(canonical_source)))
    pairs = dict(line.split("=", 1) for line in panel_source.splitlines() if line)
    contracts = compile_panel_phase_contracts(pairs, mission_id, [{"id": p.phase_id} for p in phases], "LPCL/1.2")
    if [c.as_dict() for c in contracts] != compiled["phase_contracts"]:
        raise HelpMissionError("HELP_MISSION_DIALECT_CONTRACT_DRIFT")
    return {"schema": SCHEMA, "id": identifier, "mission_id": mission_id, "epoch": epoch, "execution_id": execution_id, "program_kind": program_kind,
            "binding": binding, "binding_digest": binding_digest,
            "canonical_source": canonical_source, "canonical_source_digest": compiled["source_digest"],
            "panel_source": panel_source, "panel_source_digest": sha256(panel_source.encode("utf-8")).hexdigest(),
            "phase_contracts": compiled["phase_contracts"], "compilation": compiled,
            "semantic_equivalence": "PASS", "preflight": preflight_execution_contracts(contracts, {}).as_dict(),
            "local_adapter": "PINNED_CANONICAL_DRIVER_EXPLICIT_CALLS_ONLY",
            "remote_runtime": {"registered": False, "activated": False, "status": "STUDIO_HELP_REMOTE_PROVIDER_NOT_REGISTERED",
                               "reason": "Current panel runtime selects M32 Docker or legacy M64; Studio Help does not declare or start that fleet."},
            "authority_effect": "NONE", "execution_effect": "NONE"}


class HelpMission:
    """Durable bounded adapter. Callbacks are trusted Python service handlers.

    No HTTP endpoint accepts a callback, a completion assertion or a raw effect.
    SaaS completion is reconciled from the existing device invocation readback.
    A restart keeps a started attempt and refuses replay; only readback may close it.
    """

    def __init__(self, workspace, *, now_fn=_now, phases=PHASES, compiler=compile_help_program,
                 operator_event="EXPLICIT_HELP_GENERATE", owner_prefix="studio-help"):
        # Trusted application adapters share the canonical cursor and journal.
        # HTTP cannot register phases, callbacks or completion assertions.
        self.phases = tuple(phases)
        if not self.phases or len({p.phase_id for p in self.phases}) != len(self.phases) or not callable(compiler):
            raise HelpMissionError("HELP_MISSION_PHASE_CONFIGURATION_INVALID")
        self.compiler = compiler
        self.operator_event = operator_event
        self.workspace = Path(workspace).resolve()
        self.now = _forward_only_clock() if now_fn is _now else now_fn
        self.owner_id = owner_prefix + ":" + uuid4().hex
        with _LOCK_GUARD:
            self.lock = _LOCKS.setdefault(str(self.workspace), RLock())
        with self.lock, connect_workspace(self.workspace) as db:
            db.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,schema_id TEXT NOT NULL,applied_at TEXT NOT NULL,source_head TEXT,source_tree TEXT,migration_digest TEXT NOT NULL,note TEXT)")
            driver.migrate(db, self.now, source_head=SOURCE_HEAD, source_tree=SOURCE_TREE)
            db.execute("CREATE TABLE IF NOT EXISTS studio_help_mission_programs(id TEXT PRIMARY KEY,mission_id TEXT NOT NULL,execution_id TEXT NOT NULL UNIQUE,epoch INTEGER NOT NULL,program_json TEXT NOT NULL,activated_at TEXT,operator_event TEXT,retired_at TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS studio_help_mission_phase_results(mission_id TEXT NOT NULL,phase_id TEXT NOT NULL,attempt_id TEXT NOT NULL,result_json TEXT NOT NULL,result_digest TEXT NOT NULL,PRIMARY KEY(mission_id,phase_id))")

    def register(self, generation):
        program = self.compiler(generation)
        with self.lock, connect_workspace(self.workspace) as db:
            old = db.execute("SELECT program_json FROM studio_help_mission_programs WHERE id=?", (program["id"],)).fetchone()
            if old:
                if json.loads(old[0])["binding_digest"] != program["binding_digest"]:
                    raise HelpMissionError("HELP_MISSION_REGISTRATION_CONFLICT")
            else:
                db.execute("INSERT INTO studio_help_mission_programs VALUES(?,?,?,?,?,NULL,NULL,NULL)", (program["id"], program["mission_id"], program["execution_id"], program["epoch"], _canon(program)))
                db.commit()
            # Repair a crash after the program commit but before driver creation.
            driver.ensure_driver(db, program["execution_id"], self.now)
        return program

    def _bound(self, db, identifier, expected_epoch):
        _identity(identifier, "generation_id")
        if type(expected_epoch) is not int or expected_epoch < 1:
            raise HelpMissionError("HELP_MISSION_EPOCH_INVALID")
        row = db.execute("SELECT * FROM studio_help_mission_programs WHERE id=?", (identifier,)).fetchone()
        if not row:
            raise HelpMissionError("HELP_MISSION_NOT_REGISTERED")
        if row["epoch"] != expected_epoch or row["retired_at"]:
            raise HelpMissionError("HELP_MISSION_EPOCH_RETIRED_OR_STALE")
        return row, json.loads(row["program_json"])

    def activate(self, identifier, expected_epoch, source_digest, operator_event):
        if operator_event != self.operator_event:
            raise HelpMissionError("HELP_MISSION_EXPLICIT_GENERATE_REQUIRED")
        with self.lock, connect_workspace(self.workspace) as db:
            row, program = self._bound(db, identifier, expected_epoch)
            if source_digest != program["canonical_source_digest"]:
                raise HelpMissionError("HELP_MISSION_SOURCE_DIGEST_MISMATCH")
            existing = driver.snapshot(db, program["execution_id"])
            if not row["activated_at"]:
                driver.activate(db, program["execution_id"], self.now, owner_id=self.owner_id, lease_seconds=600)
                db.execute("UPDATE studio_help_mission_programs SET activated_at=?,operator_event=? WHERE id=?", (self.now(), operator_event, identifier))
            elif existing["state"] not in {"ACTIVE", "WAITING", "COMPLETE"}:
                raise HelpMissionError("HELP_MISSION_STOPPED_REQUIRES_RECONCILIATION")
        return self.snapshot(identifier)

    def _guard(self, db, identifier, expected_epoch):
        row, program = self._bound(db, identifier, expected_epoch)
        if not row["activated_at"]:
            raise HelpMissionError("HELP_MISSION_NOT_ACTIVATED")
        elapsed = (datetime.fromisoformat(self.now().replace("Z", "+00:00")) - datetime.fromisoformat(row["activated_at"].replace("Z", "+00:00"))).total_seconds()
        deadline = program["binding"].get("deadline_at")
        deadline_unix = program["binding"].get("deadline_unix")
        if deadline_unix is not None:
            expired = datetime.fromisoformat(self.now().replace("Z", "+00:00")).timestamp() > deadline_unix
        elif deadline is not None:
            try:
                deadline_value = datetime.fromisoformat(deadline.replace("Z", "+00:00"))
                current_value = datetime.fromisoformat(self.now().replace("Z", "+00:00"))
                expired = current_value > deadline_value
            except (AttributeError, TypeError, ValueError):
                raise HelpMissionError("HELP_MISSION_DEADLINE_INVALID") from None
        else:
            expired = elapsed > program["binding"]["budget"].get("max_seconds", 120)
        if elapsed < 0 or expired:
            raise HelpMissionError("HELP_MISSION_TIME_BUDGET_EXHAUSTED")
        return program

    def _phase(self, phase_id):
        phase = next((p for p in self.phases if p.phase_id == phase_id), None)
        if phase is None:
            raise HelpMissionError("HELP_MISSION_PHASE_UNKNOWN")
        return phase

    def pulse(self, identifier, phase_id, expected_epoch=1):
        """Renew this exact owner's active phase lease; never extend its budget."""
        self._phase(phase_id)
        with self.lock, connect_workspace(self.workspace) as db:
            program = self._guard(db, identifier, expected_epoch)
            state = driver.snapshot(db, program['execution_id'])
            if state['state'] != 'ACTIVE' or state['lease_owner'] != self.owner_id:
                raise HelpMissionError('HELP_MISSION_PHASE_LEASE_CHANGED')
            driver.heartbeat(db, program['execution_id'], self.now, phase=phase_id,
                             owner_id=self.owner_id, lease_seconds=600)

    def guard_continuation(self, identifier, phase_id, expected_epoch=1):
        """Check an already admitted asynchronous phase without replaying it.

        Its trusted adapter may collect further bounded observations under the
        original contract. This does not activate a phase, renew a deadline,
        dispatch a callback or turn WAITING into successful completion.
        """
        self._phase(phase_id)
        with self.lock, connect_workspace(self.workspace) as db:
            program = self._guard(db, identifier, expected_epoch)
            result = self._result(db, program, phase_id)
            attempt = db.execute('SELECT attempt_id,state FROM mission_phase_attempts WHERE mission_id=? AND phase_id=? ORDER BY attempt_no DESC LIMIT 1',
                                 (program['execution_id'], phase_id)).fetchone()
            current = driver.snapshot(db, program['execution_id'])
            if (result is None or result.get('state') != 'WAITING' or attempt is None
                    or attempt['state'] not in {'RUNNING', 'WAITING'}
                    or current['state'] not in {'ACTIVE', 'WAITING'}):
                raise HelpMissionError('HELP_MISSION_CONTINUATION_NOT_ADMITTED')
            return {'phase_id': phase_id, 'attempt_id': attempt['attempt_id'],
                    'binding_digest': program['binding_digest'], 'replay_allowed': False}

    def _result(self, db, program, phase_id):
        row = db.execute("SELECT result_json FROM studio_help_mission_phase_results WHERE mission_id=? AND phase_id=?", (program["execution_id"], phase_id)).fetchone()
        return json.loads(row[0]) if row else None

    def _finish(self, db, program, phase_id, attempt_id, outcome):
        if type(outcome) is not dict or outcome.get("state") not in {"PASS", "WAITING", "BLOCKED", "FAIL"}:
            raise HelpMissionError("HELP_MISSION_HANDLER_RESULT_INVALID")
        evidence = outcome.get("evidence", {})
        if type(evidence) is not dict:
            raise HelpMissionError("HELP_MISSION_HANDLER_EVIDENCE_INVALID")
        state = outcome["state"]
        if state == "PASS" and evidence.get("complete") is not True:
            raise HelpMissionError("HELP_MISSION_COMPLETION_NOT_RECONCILED")
        raw = _canon(outcome)
        if len(raw.encode("utf-8")) > 131072:
            raise HelpMissionError("HELP_MISSION_HANDLER_RESULT_TOO_LARGE")
        # Fence a callback that returns after another process retired this epoch.
        # Take the SQLite writer fence before admitting its result journal.
        db.execute("BEGIN IMMEDIATE")
        _, current_program = self._bound(db, program["id"], program["epoch"])
        if current_program["binding_digest"] != program["binding_digest"]:
            raise HelpMissionError("HELP_MISSION_BINDING_SUBSTITUTED")
        # Journal trusted readback before canonical checkpoint commits. A retry
        # repairs those checkpoints from this journal without rerunning an effect.
        # Only WAITING can become a terminal result; stale callbacks cannot
        # downgrade an already reconciled PASS or overwrite a failed confrontation.
        db.execute("INSERT INTO studio_help_mission_phase_results VALUES(?,?,?,?,?) ON CONFLICT(mission_id,phase_id) DO UPDATE SET attempt_id=excluded.attempt_id,result_json=excluded.result_json,result_digest=excluded.result_digest WHERE studio_help_mission_phase_results.attempt_id=excluded.attempt_id AND json_extract(studio_help_mission_phase_results.result_json,'$.state')='WAITING'", (program["execution_id"], phase_id, attempt_id, raw, _digest(outcome)))
        db.commit()
        winner = db.execute("SELECT attempt_id,result_json FROM studio_help_mission_phase_results WHERE mission_id=? AND phase_id=?", (program["execution_id"], phase_id)).fetchone()
        attempt_id, outcome = winner["attempt_id"], json.loads(winner["result_json"])
        state, evidence = outcome["state"], outcome.get("evidence", {})
        current = driver.snapshot(db, program["execution_id"])
        if current["state"] == "COMPLETE":
            return deepcopy(outcome)
        # A checkpoint contains deterministic service evidence, never the model's
        # assertion that its own phase succeeded. Full lineage stays in HelpService.
        driver.finish_attempt(db, attempt_id, self.now, state=state, evidence=evidence, detail=outcome.get("reason", ""))
        driver.observe_gate(db, program["execution_id"], phase_id, self._phase(phase_id).completion.split("=")[0], state, evidence, self.now)
        if state == "PASS":
            if phase_id == self.phases[-1].phase_id:
                driver.transition(db, program["execution_id"], "COMPLETE", self.now)
            else:
                driver.wait_for_execution_binding(db, program["execution_id"], self.now,
                    blocking_gate="EXPLICIT_HELP_PHASE_STEP", waiting_reason="Next Help phase requires its explicit service call",
                    next_action="EXPLICIT_NEXT_HELP_PHASE")
        elif state == "WAITING":
            driver.wait_for_execution_binding(db, program["execution_id"], self.now,
                blocking_gate="HELP_READBACK_REQUIRED", waiting_reason=outcome.get("reason", "HELP_READBACK_REQUIRED"),
                next_action="RECONCILE_HELP_PHASE_NO_REPLAY")
        else:
            driver.transition(db, program["execution_id"], "BLOCKED" if state == "BLOCKED" else "FAILED", self.now, waiting_reason=outcome.get("reason", "HELP_READBACK_REQUIRED"), blocking_gate="HELP_PHASE_" + state, next_action="RECONCILE_HELP_PHASE_NO_REPLAY")
        return deepcopy(outcome)

    def run_phase(self, identifier, phase_id, callback, expected_epoch):
        self._phase(phase_id)
        if not callable(callback):
            raise HelpMissionError("HELP_MISSION_HANDLER_NOT_REGISTERED")
        with self.lock:
            with connect_workspace(self.workspace) as db:
                program = self._guard(db, identifier, expected_epoch)
                prior = self._result(db, program, phase_id)
                if prior:
                    if prior["state"] == "PASS":
                        journal = db.execute("SELECT attempt_id FROM studio_help_mission_phase_results WHERE mission_id=? AND phase_id=?", (program["execution_id"], phase_id)).fetchone()
                        self._finish(db, program, phase_id, journal["attempt_id"], prior)
                    return {**prior, "idempotent": True}
                for previous in self.phases[:next(i for i,p in enumerate(self.phases) if p.phase_id == phase_id)]:
                    previous_result = self._result(db, program, previous.phase_id)
                    if not previous_result or previous_result.get("state") != "PASS":
                        raise HelpMissionError("HELP_MISSION_PHASE_PREDECESSOR_INCOMPLETE")
                existing = db.execute("SELECT * FROM mission_phase_attempts WHERE mission_id=? AND phase_id=? ORDER BY attempt_no DESC LIMIT 1", (program["execution_id"], phase_id)).fetchone()
                if existing:
                    raise HelpMissionError("HELP_MISSION_UNKNOWN_OUTCOME_REQUIRES_READBACK_NO_REPLAY")
                current = driver.snapshot(db, program["execution_id"])
                if current["state"] == "WAITING":
                    driver.activate(db, program["execution_id"], self.now, owner_id=self.owner_id, lease_seconds=600)
                    current = driver.snapshot(db, program["execution_id"])
                if current["state"] != "ACTIVE":
                    raise HelpMissionError("HELP_MISSION_DRIVER_NOT_ACTIVE")
                if current["lease_owner"] != self.owner_id:
                    driver.activate(db, program["execution_id"], self.now, owner_id=self.owner_id, lease_seconds=600)
                driver.heartbeat(db, program["execution_id"], self.now, phase=phase_id, owner_id=self.owner_id, lease_seconds=600)
                attempt_id = driver.begin_attempt(db, program["execution_id"], phase_id, self.now, owner_id=self.owner_id,
                                                  preconditions={"binding_digest": program["binding_digest"], "epoch": expected_epoch})
        # Admission is durable before releasing the phase lock. Keep no
        # connection or owner lock across inference: cancellation must be able
        # to retire this epoch while a handler is in flight. The final guard
        # fences any late result; existing attempts prohibit effect replay.
        try:
            outcome = callback()
            with self.lock, connect_workspace(self.workspace) as db:
                self._guard(db, identifier, expected_epoch)
                return self._finish(db, program, phase_id, attempt_id, outcome)
        except BaseException:
            with self.lock, connect_workspace(self.workspace) as db:
                current = driver.snapshot(db, program["execution_id"])
                if current and current["state"] in {"ACTIVE", "WAITING"}:
                    driver.wait_for_execution_binding(db, program["execution_id"], self.now, waiting_reason="HELP_HANDLER_OUTCOME_UNKNOWN",
                                      blocking_gate="HELP_RECONCILIATION_REQUIRED", next_action="READBACK_NO_AUTOMATIC_RETRY")
            raise

    def reconcile_phase(self, identifier, phase_id, outcome, expected_epoch):
        self._phase(phase_id)
        with self.lock, connect_workspace(self.workspace) as db:
            program = self._guard(db, identifier, expected_epoch)
            prior = self._result(db, program, phase_id)
            if prior and prior["state"] == "PASS":
                journal = db.execute("SELECT attempt_id FROM studio_help_mission_phase_results WHERE mission_id=? AND phase_id=?", (program["execution_id"], phase_id)).fetchone()
                self._finish(db, program, phase_id, journal["attempt_id"], prior)
                return {**prior, "idempotent": True}
            attempt = db.execute("SELECT * FROM mission_phase_attempts WHERE mission_id=? AND phase_id=? ORDER BY attempt_no DESC LIMIT 1", (program["execution_id"], phase_id)).fetchone()
            # PASS may be durable before the service result journal if a process
            # dies between canonical driver commits. Owning-service readback can
            # repair that gap without repeating the effect.
            if not attempt or attempt["state"] not in {"RUNNING", "WAITING", "PASS"}:
                raise HelpMissionError("HELP_MISSION_NO_RECONCILABLE_ATTEMPT")
            current = driver.snapshot(db, program["execution_id"])
            if current["state"] == "WAITING":
                driver.transition(db, program["execution_id"], "ACTIVE", self.now, next_action="RECONCILE_HELP_READBACK")
            return self._finish(db, program, phase_id, attempt["attempt_id"], outcome)

    def retire(self, identifier, expected_epoch):
        with self.lock, connect_workspace(self.workspace) as db:
            row, program = self._bound(db, identifier, expected_epoch)
            db.execute("UPDATE studio_help_mission_programs SET retired_at=? WHERE id=?", (self.now(), identifier))
            current = driver.snapshot(db, program["execution_id"])
            if current and current["state"] != "COMPLETE":
                driver.transition(db, program["execution_id"], "STOPPED", self.now, next_action="HELP_EPOCH_RETIRED")
        return self.snapshot(identifier)

    def snapshot(self, identifier):
        _identity(identifier, "generation_id")
        with self.lock, connect_workspace(self.workspace) as db:
            row = db.execute("SELECT * FROM studio_help_mission_programs WHERE id=?", (identifier,)).fetchone()
            if not row:
                raise HelpMissionError("HELP_MISSION_NOT_REGISTERED")
            program = json.loads(row["program_json"])
            attempts = [dict(r) for r in db.execute("SELECT * FROM mission_phase_attempts WHERE mission_id=? ORDER BY rowid", (program["execution_id"],))]
            results = {r["phase_id"]: json.loads(r["result_json"]) for r in db.execute("SELECT phase_id,result_json FROM studio_help_mission_phase_results WHERE mission_id=?", (program["execution_id"],))}
            return {"schema": SCHEMA, "id": identifier, "mission_id": program["mission_id"], "execution_id": program["execution_id"], "epoch": row["epoch"],
                    "program": program, "driver": driver.snapshot(db, program["execution_id"]),
                    "phases": [{"phase_id": p.phase_id, "execution_class": p.execution_class, "result": results.get(p.phase_id)} for p in self.phases],
                    "attempts": attempts, "activated": row["activated_at"] is not None, "retired": row["retired_at"] is not None,
                    "operator_event": row["operator_event"], "remote_runtime": program["remote_runtime"]}
