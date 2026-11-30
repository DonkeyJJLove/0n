"""Prepare the existing owner-bound Node runtime; never create a new sender.

This is a composition of the release's existing preparation/configuration
owners. Its three local configuration effects are independently journalled by
those owners; it does not claim that they form a cross-file transaction.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import socket
from threading import RLock

from . import runtime_bootstrap
from . import studio_runtime_owner
from .deployment_bindings import binding

SCHEMA = "lion.canonical-runtime-preparation/v1"
TEMPLATE = "configs/runtime-services.moon-headless-r3.json"
TEMPLATE_SHA256 = 'a28db76b8f3103a4efb012d102970e11705492f73a735395da6b361cb6d95c0d'
LINUX_SENTINELX_HOST = binding('linux_host')
BACKGROUND_REVISION = 'HIDDEN_SAAS_COUPLED_LEDGER_ARCHIVE_V1'
READBACK_REVISION = "EXACT_ADMITTED_RESPONSE_READBACK_V1"
ORIGINS = {"mission_control": ("127.0.0.1", 8766), "ingress": ("127.0.0.1", 8791),
           "gateway": ("127.0.0.1", 8780), "browser_bridge": ("127.0.0.1", 8794)}
_GUARD = RLock()
_LOCKS = {}
_HELPERS = {}


def _workspace_lock(workspace):
    with _GUARD:
        return _LOCKS.setdefault(str(workspace), RLock())


def _browser_configuration(source_root):
    """Load this source release's existing helper without changing sys.path."""
    key = str(source_root)
    with _GUARD:
        if key not in _HELPERS:
            path = source_root / "tools/configure_browser_bridge_r16_5_1.py"
            spec = importlib.util.spec_from_file_location(
                "lion_canonical_browser_configuration_" + hashlib.sha256(key.encode()).hexdigest()[:20], path)
            if spec is None or spec.loader is None:
                raise ValueError("BROWSER_CONFIGURATION_HELPER_UNAVAILABLE")
            helper = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(helper)
            _HELPERS[key] = helper
        return _HELPERS[key]


def _template(source_root):
    path = source_root / TEMPLATE
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 65536:
        raise ValueError("RUNTIME_TEMPLATE_UNAVAILABLE")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != TEMPLATE_SHA256:
        raise ValueError("RUNTIME_TEMPLATE_PIN_CHANGED")
    value = json.loads(raw.decode("utf-8"))
    if value.get("profile_id") != "moon-pr456-r16_9_1" or value.get("attestation", {}).get("studio_release") != "R16.9.1":
        raise ValueError("RUNTIME_TEMPLATE_CONTRACT_CHANGED")
    return value


def _error(error):
    code = str(error).split(":", 1)[0]
    if not re.fullmatch(r"(?:BROWSER|RUNTIME)_[A-Z0-9_]{1,110}", code):
        code = "RUNTIME_PREPARATION_FAILED"
    if "OWNER" in code or "HOST_MISMATCH" in code:
        action = "Uruchom Studio jako przypisany właściciel Windows na MOON; konto SYSTEM nie zastępuje jego sesji."
    elif "ALREADY_EXISTS" in code or "CONFLICT" in code:
        action = "Zachowano własną lub zmienioną konfigurację. Uzgodnij ją przed ponownym uruchomieniem połączenia."
    elif "STILL_RUNNING" in code or "PORT_ALREADY" in code:
        action = "Zamknij poprzednie okno brokera tego projektu, następnie ponów przygotowanie."
    elif "TOKEN" in code or "CREDENTIAL" in code:
        action = "Sprawdź istniejące lokalne pliki poświadczeń usług; nie podawaj ich treści w interfejsie."
    else:
        action = "Sprawdź wskazany etap i instalację przypiętych komponentów Node. Nie uruchomiono zastępczego transportu."
    return code, action


def _summary(step, value):
    return {"step": step, **{key: value[key] for key in
        ("status", "profile_id", "profile_digest", "profile_sha256", "main_sha256", "preparation_status") if key in value}}


def canonical_autostart_requested(workspace, source_root):
    """Read owner intent before migrating pins; do not validate stale executables.

    Only an exact current/released predecessor may enter preparation. All path,
    service and executable checks still run in preparation before any launch.
    """
    workspace, source_root = Path(workspace).resolve(), Path(source_root).resolve()
    file = workspace / runtime_bootstrap.PROFILE_NAME
    if runtime_bootstrap._linked(file) or not file.is_file() or file.stat().st_size > 65536:
        raise runtime_bootstrap.RuntimeProfileError("RUNTIME_PROFILE_FILE_INVALID")
    identity = runtime_bootstrap.current_identity()
    if runtime_bootstrap._file_owner_identity(file) != identity:
        raise runtime_bootstrap.RuntimeOwnerMismatch("RUNTIME_PROFILE_FILE_OWNER_MISMATCH")
    value = json.loads(file.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict) or not isinstance(value.get("autostart"), dict):
        raise runtime_bootstrap.RuntimeProfileError("RUNTIME_PROFILE_FILE_INVALID")
    if value.get("owner_identity") != identity:
        raise runtime_bootstrap.RuntimeOwnerMismatch("RUNTIME_OWNER_MISMATCH")
    if value.get("enabled") is False or value.get("autostart", {}).get("enabled") is False:
        return False
    target = runtime_bootstrap._captured_profile(_template(source_root), workspace, source_root)
    if (runtime_bootstrap._json(value) != runtime_bootstrap._json(target)
            and not runtime_bootstrap._known_predecessor_matches(value, workspace, source_root, target)):
        raise runtime_bootstrap.RuntimeProfileError("RUNTIME_AUTOSTART_EXACT_PROFILE_REQUIRED")
    return value.get("enabled") is True and value.get("autostart", {}).get("enabled") is True


def prepare_existing_stack(workspace, source_root, *, apply=False):
    """Plan first, then explicitly migrate only exact recognized predecessors.

    The function starts no service, opens no login profile and sends no prompt.
    Callers must start the already configured services through their existing
    supervisor after a PREPARED/ALREADY_PREPARED result.
    """
    if type(apply) is not bool:
        raise ValueError("RUNTIME_PREPARATION_APPLY_BOOLEAN")
    workspace, source_root = Path(workspace).resolve(), Path(source_root).resolve()
    result = {"schema": SCHEMA, "status": "BLOCKED", "ready_to_start": False,
              "steps": [], "applied_steps": [], "launch_performed": False,
              "automatic_queue_dispatch": False, "external_send_count": 0,
              "live_saas_roundtrip": "NOT_VERIFIED", "authority_effect": "NONE"}
    with _workspace_lock(workspace):
        stage = "runtime_template"
        try:
            profile = _template(source_root)
            # Never silently invent a new host profile just because a new UI is
            # opened. An existing exact profile is the host/owner scope anchor.
            if not (workspace / runtime_bootstrap.PROFILE_NAME).is_file():
                raise ValueError("RUNTIME_EXISTING_PROFILE_REQUIRED")
            stage = "runtime_configuration_plan"
            runtime_plan = studio_runtime_owner.configure_runtime(profile, workspace, source_root,
                upgrade_known=True, plan_only=True)
            result["steps"].append(_summary(stage, runtime_plan))
            stage = "browser_configuration_plan"
            from functools import partial
            from . import browser_source_capsule
            browser = next((row for row in profile.get('services', []) if row.get('id') == 'browser_bridge'), {})
            capsule = browser_source_capsule.select(profile, browser, workspace, source_root)
            if capsule:
                invoke = partial(browser_source_capsule.run_helper, capsule, browser['start']['source_manifest'])
                configure = partial(invoke, browser_source_capsule.CONFIGURE)
                prepare = partial(invoke, browser_source_capsule.BUILDER)
            else:
                helper = _browser_configuration(source_root)
                configure, prepare = helper.configure, helper.preparation.prepare
            browser_plan = configure(workspace, apply=False, upgrade_known=True)
            result["steps"].append(_summary(stage, browser_plan))
            if not apply:
                result["status"] = "PLANNED"
                return result
            if runtime_plan["status"] == "ALREADY_CONFIGURED" and browser_plan["status"] == "ALREADY_CONFIGURED" and browser_plan.get("preparation_ready") is True:
                result.update(status="ALREADY_PREPARED", ready_to_start=True)
                return result
            # Every owner preflight has succeeded before the first mutation.
            stage = "browser_preparation"
            prepared = prepare(workspace, apply=True)
            result["applied_steps"].append(_summary(stage, prepared))
            stage = "browser_configuration"
            configured = configure(workspace, apply=True, upgrade_known=True)
            result["applied_steps"].append(_summary(stage, configured))
            stage = "runtime_configuration"
            configured = studio_runtime_owner.configure_runtime(profile, workspace, source_root,
                upgrade_known=True, plan_only=False)
            result["applied_steps"].append(_summary(stage, configured))
            result.update(status="PREPARED", ready_to_start=True)
        except (ValueError, OSError, KeyError) as error:
            code, action = _error(error)
            result.update(status="PARTIAL_BLOCKED" if result["applied_steps"] else "BLOCKED",
                          stage=stage, error=code, action=action)
    return result


def _listening(host, port):
    connection = socket.socket()
    try:
        connection.settimeout(.35)
        return connection.connect_ex((host, port)) == 0
    except OSError:
        return False
    finally:
        connection.close()


def connection_phase(observation):
    """Readiness classification, never authentication or permission to send."""
    if observation.get('status') == 'READY':
        return 'READY'
    reason = observation.get('reason')
    session = observation.get('session') or {}
    if reason == 'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK':
        return 'EXACT_READBACK_REQUIRED'
    if reason == 'CANONICAL_SESSION_NOT_OBSERVED':
        if session.get('session_observed') == 'WORK_MODE_FORBIDDEN':
            return 'BLOCKED'
        if session.get('surface') in {'LOGIN','AUTH_PROVIDER'}:
            return 'LOGIN_REQUIRED'
        # A negative composer observation on a loading/project page is not
        # an observed login wall. Poll within the existing startup deadline.
        return 'SESSION_STARTING'
    return 'SERVICES_STARTING' if observation.get('status') == 'STARTING' else 'BLOCKED'


def observe_existing_stack(workspace, source_root=None, *, invoke=None, runtime=None):
    """Read bounded existing endpoints; TCP presence is not SaaS readiness."""
    from .runtime_bridge import RuntimeBridge
    workspace = Path(workspace).resolve()
    components = {key: {"origin": "http://%s:%d" % address, "listening": _listening(*address)}
                  for key, address in ORIGINS.items()}
    credential = "NOT_CONFIGURED"
    path = workspace / "browser_bridge.json"
    try:
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= 16384:
            config = json.loads(path.read_text(encoding="utf-8"))
            token = Path(config.get("token_file", ""))
            if token.is_absolute():
                credential = "PRESENT" if token.is_file() and not token.is_symlink() and 1 <= token.stat().st_size <= 8192 else "MISSING"
    except (OSError, ValueError, TypeError):
        credential = "CONFIGURATION_INVALID"
    browser, session = {"status": "UNAVAILABLE"}, {"session_observed": "NOT_OBSERVED"}
    if components["browser_bridge"]["listening"]:
        try:
            owner = runtime or (None if invoke else RuntimeBridge(workspace))
            def call(operation):
                if invoke:
                    value = invoke(operation, {})
                    return value.get("result", value) if isinstance(value, dict) else {}
                return owner.conversation_browser("browser-status", {}) if operation == "runtime.conversations.browser-status" else owner.browser_session("status", {})
            raw = call("runtime.conversations.browser-status")
            browser = {key: raw[key] for key in ("status", "error", "schema", "protocol", "source_sha256",
                "consumer_enabled", "automatic_queue_dispatch", "unresolved_count", "blocker_count", "blockers_truncated", "recovery_revision", "readback_revision", "turn_lookup_revision", "background_revision") if key in raw}
            blockers = raw.get("blockers")
            if isinstance(blockers, list):
                fields = {"request_id", "conversation_id", "request_message_id", "binding_epoch", "lane_id",
                    "context_digest", "shared_context_digest", "projection_digest", "synchronization_checkpoint_digest",
                    "dispatch_digest", "state", "admission_state", "recovery_revision", "refusal_code"}
                browser["blockers"] = [{key: value for key, value in item.items() if key in fields
                    and isinstance(value, str) and len(value) <= 1024
                    or key == "binding_epoch" and type(value) is int and 1 <= value <= 10**12
                    or key == "recovery_eligible" and type(value) is bool}
                    for item in blockers[:16] if isinstance(item, dict)]
            raw = call("runtime.browser.session.status")
            from .diagnostics import recorder
            recorder(workspace).ingest_browser(raw.get("debug_events", []))
            session = {key: raw[key] for key in ("status", "error", "session_observed", "surface", "transport_ready",
                "session_attestation", "canonical_binding", "navigation_in_progress", "panel_visible", "login_window_visible", "presentation_revision") if key in raw}
        except (OSError, ValueError, KeyError, TypeError) as error:
            browser = {"status": "UNAVAILABLE", "error": _error(error)[0]}
    missing = [key for key, value in components.items() if not value["listening"]]
    background_ready = browser.get("background_revision") == BACKGROUND_REVISION
    readback_ready = browser.get("readback_revision") == READBACK_REVISION
    # The new bridge counts ledger admissions as well as uncertain sends.
    # Diagnostic unresolved_count must not override its actual blocker count.
    blocker_count = browser.get("blocker_count", browser.get("unresolved_count", 0))
    blocker_status_valid = type(blocker_count) is int and blocker_count >= 0
    send_gate_blocked = not blocker_status_valid or blocker_count > 0
    ready = not send_gate_blocked and not missing and browser.get("status") == "SCOPED_DISPATCH_READY" and background_ready and readback_ready and session.get("session_observed") == "COMPOSER_OBSERVED"
    reason = "CANONICAL_COMPONENTS_UNAVAILABLE" if missing else "CANONICAL_NODE_TRANSPORT_NOT_READY" if browser.get("status") != "SCOPED_DISPATCH_READY" else "CANONICAL_BACKGROUND_PROFILE_REQUIRED" if not background_ready else "CANONICAL_EXACT_READBACK_PROFILE_REQUIRED" if not readback_ready else "EXACT_UNRESOLVED_SEND_REQUIRES_READBACK" if send_gate_blocked else "CANONICAL_SESSION_NOT_OBSERVED" if not ready else None
    cause = browser.get('error') or session.get('error')
    cause = cause if not ready and isinstance(cause, str) and re.fullmatch(r'[A-Z][A-Z_0-9]{0,127}', cause) else None
    result = {"schema": "lion.canonical-runtime-observation/v1", "status": "READY" if ready else "BLOCKED",
            "reason": reason, "cause_code": cause, "missing_components": missing, "transport": "CHATGPT_SENTINELX_MCP", "components": components,
            "browser": browser, "session": session,
            "credentials": {"existing_ingress_control_file": credential, "values_returned": False},
            "mcp_return_transport": {"transport": "CHATGPT_SENTINELX_MCP", "host_id": LINUX_SENTINELX_HOST,
                "host_role": "LINUX_MOON_DISTINCT_FROM_WINDOWS_MOON", "online": "UNKNOWN",
                "qualification": "DEPLOYMENT_PREREQUISITE_NOT_ATTESTED_BY_LOCAL_PORTS"},
            "qualification": "LOCAL_NODE_AND_COMPOSER_OBSERVATION_NOT_NATIVE_E2E",
            "live_saas_roundtrip": "NOT_VERIFIED", "external_send_count": 0, "authority_effect": "NONE"}
    result['readiness_phase'] = connection_phase(result)
    return result
