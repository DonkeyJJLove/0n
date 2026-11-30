"""Bounded, non-effectful bridge to the pinned upstream LPCL compiler.

This module compiles authored RUN/PHASE text. It neither registers a mission
nor dispatches a provider, grants authority, starts a runtime, or applies code.
The private compiler keeps its original semantic implementation and digests.
"""
from __future__ import annotations

from hashlib import sha256
from importlib.resources import files
import json
from typing import Any

from ._vendor.lion_canonical.canonical_run import (
    CanonicalRunError, compile_canonical_run, parse_canonical_run,
)
from ._vendor.lion_canonical.phase_execution_contract import (
    preflight_execution_contracts, required_cognitive_providers,
)

SCHEMA = "lion.studio-lpcl-compilation/v1"
COMPILER_COMMIT = "d367e47cf4f72e450cc212908b2cdfed14ceb805"
MAX_SOURCE_BYTES = 256 * 1024
MAX_PHASES = 200


class LPCLCompileError(ValueError):
    """The authored source cannot be exported as a bounded LPCL candidate."""


def compiler_provenance() -> dict[str, Any]:
    """Read the bundled source pin, per-file hashes, and license metadata."""
    return json.loads(files("lion_studio").joinpath("data/lpcl_compiler_provenance.json").read_text(encoding="utf-8"))


def compile_program(source: str) -> dict[str, Any]:
    """Compile exact UTF-8 source bytes to canonical IR and explicit contracts.

    Errors raise LPCLCompileError. Preflight uses an empty capability registry:
    its closure fields describe declarations, never an authority decision.
    Source digest retains comments and line endings; IR digest is semantic.
    """
    if type(source) is not str or not source or "\x00" in source:
        raise LPCLCompileError("LPCL source must be non-empty text without NUL.")
    try:
        raw = source.encode("utf-8", "strict")
    except UnicodeEncodeError as exc:
        raise LPCLCompileError("LPCL source must be valid UTF-8.") from exc
    if len(raw) > MAX_SOURCE_BYTES:
        raise LPCLCompileError(f"LPCL source exceeds {MAX_SOURCE_BYTES} bytes.")
    try:
        ast = parse_canonical_run(source)
        if len(ast.phases) > MAX_PHASES:
            raise LPCLCompileError(f"LPCL source exceeds {MAX_PHASES} phases.")
        for key in ("AUTHORITY_EFFECT", "RUNTIME_EFFECT", "EXECUTION_EFFECT", "EFFECT_PROVIDER_EFFECT"):
            values = ast.globals.get(key, ast.global_annotations.get(key))
            if values is not None and values != ("NONE",):
                raise LPCLCompileError(f"{key} must be NONE in a Studio compilation candidate.")
        if ast.globals.get("TERMINATION") != ("COMPLETE_ON_DONE",):
            raise LPCLCompileError("TERMINATION must be COMPLETE_ON_DONE.")
        if not ast.globals.get("LINEAGE"):
            raise LPCLCompileError("LINEAGE must identify the authored candidate source.")
        compiled = compile_canonical_run(source)
    except CanonicalRunError as exc:
        raise LPCLCompileError(str(exc)) from exc
    contracts = [contract.as_dict() for contract in compiled.phase_execution_contracts]
    surface_version = ast.globals["LPCL_VERSION"][0]
    warnings = [
        "Kompilacja nie rejestruje misji i nie uruchamia faz. Brak związania providera i runtime admission.",
        "Preflight używa pustego rejestru capability; pole authority_closure nie jest decyzją PDP.",
    ]
    if surface_version == "1.1":
        warnings.append("LPCL 1.1 zachowuje LEGACY_INFERRED_SAFE; kontrakty nie są jawnym kontraktem LPCL 1.2.")
    result = {
        "schema": SCHEMA,
        "status": "CANONICAL_COMPILED",
        "dialect": "LPCL/" + surface_version,
        "source": source,
        "source_digest": sha256(raw).hexdigest(),
        "source_bytes": len(raw),
        "run_id": ast.run_id,
        "mission_id": ast.globals["MISSION_ID"][0],
        "phase_count": len(ast.phases),
        "process_ir": compiled.process_ir.as_dict(),
        "process_ir_digest": compiled.process_ir.process_digest,
        "fleet_mission_ir": compiled.fleet_mission_ir.as_dict(),
        "fleet_mission_digest": compiled.fleet_mission_ir.digest(),
        "phase_contracts": contracts,
        "required_cognitive_providers": list(required_cognitive_providers(compiled.phase_execution_contracts)),
        "preflight": preflight_execution_contracts(compiled.phase_execution_contracts).as_dict(),
        "preflight_scope": "DECLARATIVE_EMPTY_CAPABILITY_REGISTRY",
        "runtime_binding": "UNBOUND",
        "authority_effect": "NONE",
        "runtime_effect": "NONE",
        "execution_effect": "NONE",
        "warnings": warnings,
        "compiler": {
            "repository": "DonkeyJJLove/ai_platform",
            "commit": COMPILER_COMMIT,
            "entrypoint": "cyber_lion.process_language.canonical_run.compile_canonical_run",
            "private_import_relocation_only": True,
            "license": "Apache-2.0",
            "provenance_ref": "lion_studio/data/lpcl_compiler_provenance.json",
        },
    }
    canonical = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    result["compilation_digest"] = sha256(b"LION/STUDIO-LPCL-COMPILATION/1\0" + canonical).hexdigest()
    return result


def default_program() -> str:
    """An actual LPCL 1.2 candidate, intentionally unbound to live providers."""
    return """# LION Polyhedral Studio — kandydat LPCL 1.2, bez uruchomienia runtime.
RUN=studio_mosaic_candidate
PROJECT=LION_POLYHEDRAL_STUDIO
PROCESS_LANGUAGE=LPCL
LPCL_VERSION=1.2
MISSION_CLASS=HYBRID_FLEET_MISSION
MISSION_ID=studio_mosaic_candidate
PRIMARY_GOAL=
Zaprojektować i zweryfikować jedną ograniczoną generację artefaktu.
SCOPE_DOMAINS=
STUDIO_SANDBOX
SCOPE_RESOURCES=
workspace/broker_sandbox
WIDENING_ALLOWED=FALSE
LOGICAL_FLEET_ROLES=
DESIGNER
LOCAL_FLEET_ROLES=
BUILDER
VERIFIER
ROLE_SEPARATION=
BUILDER!=VERIFIER
MAX_WIP=1
TERMINATION=COMPLETE_ON_DONE
LINEAGE=
studio:authored-candidate
AUTHORITY_EFFECT=NONE
RUNTIME_EFFECT=NONE
PRODUCTION_AUTHORITY=NONE
MERGE_AUTHORITY=NONE
DELETE_AUTHORITY=NONE
RUNTIME_AUTHORITY=NONE

PHASE_0=observe_model
TRANSITION_CLASS=INTERNAL
OPERATOR=OBSERVE
ROLE=DESIGNER
EVIDENCE_REQUIREMENTS=
SOURCE_DIGEST
CURRENTNESS_REQUIREMENTS=
MODEL_REVISION
AUTHORITY_REQUIREMENTS=
EXPECTED_POSTCONDITIONS=
MODEL_SNAPSHOT_BOUND
REPLAY_POLICY=IDEMPOTENT
IDEMPOTENCY_CLASS=PURE
RETRY_MAX_ATTEMPTS=0
RETRY_ON_EXHAUSTED=HANDOFF
EXECUTION_CLASS=OBSERVE
CAPABILITY_CLASS=
STUDIO_MODEL_READ
EFFECT_CEILING=NONE
BINDING_MODE=DYNAMIC
ON_MISSING_CAPABILITY=WAIT
AUTO_RESUME=FALSE
VERIFY_BEFORE_MUTATE=TRUE
CURRENTNESS_CONTRACT=
MODEL_REVISION
EVIDENCE_CONTRACT=
SOURCE_DIGEST
COMPLETION=SNAPSHOT=BOUND

PHASE_1=materialize_candidate
TRANSITION_CLASS=ACTION_REQUIRED
OPERATOR=EMIT_ACTION_INTENT
ROLE=BUILDER
EVIDENCE_REQUIREMENTS=
CHANGE_PLAN_DIGEST
CURRENTNESS_REQUIREMENTS=
SANDBOX_BASE_DIGEST
AUTHORITY_REQUIREMENTS=
EXACT_LOCAL_BROKER_ADMISSION
EXPECTED_POSTCONDITIONS=
CANDIDATE_BYTES_OBSERVED
REPLAY_POLICY=RECONCILE_FIRST
IDEMPOTENCY_CLASS=IDEMPOTENT
RETRY_MAX_ATTEMPTS=0
RETRY_ON_EXHAUSTED=HANDOFF
EXECUTION_CLASS=MUTATE
CAPABILITY_CLASS=
STUDIO_SANDBOX_FILE_WRITE
EFFECT_CEILING=BOUNDED_LOCAL
BINDING_MODE=DYNAMIC
ON_MISSING_CAPABILITY=WAIT
AUTO_RESUME=FALSE
VERIFY_BEFORE_MUTATE=TRUE
CURRENTNESS_CONTRACT=
SANDBOX_BASE_DIGEST
EVIDENCE_CONTRACT=
CHANGE_PLAN_DIGEST
COMPLETION=CANDIDATE=OBSERVED

PHASE_2=verify_candidate
TRANSITION_CLASS=INTERNAL
OPERATOR=VERIFY
ROLE=VERIFIER
EVIDENCE_REQUIREMENTS=
CANDIDATE_DIGEST
CURRENTNESS_REQUIREMENTS=
SANDBOX_BASE_DIGEST
AUTHORITY_REQUIREMENTS=
EXPECTED_POSTCONDITIONS=
VERIFICATION_RESULT_BOUND
REPLAY_POLICY=IDEMPOTENT
IDEMPOTENCY_CLASS=PURE
RETRY_MAX_ATTEMPTS=0
RETRY_ON_EXHAUSTED=HANDOFF
EXECUTION_CLASS=VERIFY
CAPABILITY_CLASS=
STUDIO_CANDIDATE_VERIFY
EFFECT_CEILING=NONE
BINDING_MODE=DYNAMIC
ON_MISSING_CAPABILITY=WAIT
AUTO_RESUME=FALSE
VERIFY_BEFORE_MUTATE=TRUE
CURRENTNESS_CONTRACT=
SANDBOX_BASE_DIGEST
EVIDENCE_CONTRACT=
CANDIDATE_DIGEST
COMPLETION=VERIFICATION=PASS
ON_FAIL=HANDOFF
ON_UNKNOWN=HANDOFF
END
"""
