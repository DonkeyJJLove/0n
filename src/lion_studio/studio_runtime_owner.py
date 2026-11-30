"""Studio's adapter for the owner-bound browser capsule.

The gateway and local-model interpreters import the pinned runtime_bootstrap
and service_supervisor modules directly. Keep their import closure separate
from the controller that resolves the private browser source tree.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from . import browser_source_capsule as capsule
from . import runtime_bootstrap as pinned
from .local_model_service import extend_watch_only_local_model
from .service_supervisor import ServiceSupervisor


def validate_profile(value, workspace, source_root):
    workspace, source_root = Path(workspace).resolve(), Path(source_root).resolve()
    if not isinstance(value, dict) or not isinstance(value.get('services'), list):
        return pinned.validate_profile(value, workspace, source_root)
    if value.get('owner_identity') != pinned.current_identity():
        return pinned.validate_profile(value, workspace, source_root)
    browser = next((row for row in value['services']
                    if isinstance(row, dict) and row.get('id') == 'browser_bridge'), None)
    root = capsule.select(value, browser, workspace, source_root) if browser else None
    if root is None:
        return pinned.validate_profile(value, workspace, source_root)

    # select() admits the complete raw owner template and all seventeen files.
    # Keep the persisted profile digest bound to the original owner's input.
    projected = deepcopy(value)
    service = next(row for row in projected['services'] if row['id'] == 'browser_bridge')
    service['start'].update(allowed_root=str(root), script=str(root / capsule.LAUNCHER), cwd=str(root))
    result = pinned.validate_profile(projected, workspace, source_root)
    next(row for row in result['services'] if row['id'] == 'browser_bridge')['start']['browser_source_capsule'] = True
    result['profile_digest'] = hashlib.sha256(pinned._json(value).encode()).hexdigest()
    return result


def verify_start(start):
    if start.get('browser_source_capsule'):
        capsule.verify(Path(start['allowed_root']), start['source_manifest'])
        return {**pinned.verify_start(start), 'capsule_files': 17}
    return pinned.verify_start(start)


def load_runtime_profile(workspace, source_root):
    path = Path(workspace) / pinned.PROFILE_NAME
    if pinned._linked(path) or not path.is_file() or path.stat().st_size > 65536:
        raise pinned.RuntimeProfileError('RUNTIME_PROFILE_FILE_INVALID')
    if pinned._file_owner_identity(path) != pinned.current_identity():
        raise pinned.RuntimeOwnerMismatch('RUNTIME_PROFILE_FILE_OWNER_MISMATCH')
    def nonfinite(_):
        raise pinned.RuntimeProfileError('RUNTIME_NONFINITE_JSON')
    value = json.loads(path.read_text(encoding='utf-8-sig'), parse_constant=nonfinite)
    return validate_profile(value, workspace, source_root)


def load_services(workspace, source_root):
    profile = load_runtime_profile(workspace, source_root)
    return extend_watch_only_local_model(profile, workspace, source_root)


def local_autostart_requested(workspace, source_root):
    profile = load_runtime_profile(workspace, source_root)
    if not profile['runtime_enabled'] or not profile['autostart']['enabled']:
        return False
    return bool(extend_watch_only_local_model(profile, workspace, source_root).get('local_model_extension'))


class StudioServiceSupervisor(ServiceSupervisor):
    def _config(self):
        if (self.workspace / pinned.PROFILE_NAME).exists():
            return load_services(self.workspace, self.source_root)
        return super()._config()

    def _launch(self, start):
        if not start.get('browser_source_capsule'):
            return super()._launch(start)
        with self._lease_lock:
            if self._closing.is_set():
                raise ValueError('SERVICES_SUPERVISOR_CLOSED')
            verify_start(start)
            guardian = Path(__file__).with_name('owned_runtime.py')
            command = [sys.executable, '-I', '-S', '-B', '-u', str(guardian), '--',
                       start['interpreter'], *capsule.PYTHON_FLAGS, start['script'], *start['arguments']]
            flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == 'nt' else 0
            child = subprocess.Popen(command, cwd=start['cwd'], stdin=subprocess.PIPE,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, shell=False,
                                     close_fds=True, start_new_session=os.name != 'nt', creationflags=flags)
            self._owned_python_leases.append(child)
            return child


def configure_runtime(profile, workspace, source_root, *, replace_existing=False, upgrade_known=False, plan_only=False):
    """Prepare the installed owner profile or migrate an exact predecessor.

    A plan can verify the candidate release source root before its files are
    applied to the installed root. Stored paths retain their symbolic markers.
    It creates no workspace, database, configuration, backup or process.
    """
    profile = pinned._captured_profile(profile, workspace, source_root)
    validated = validate_profile(profile, workspace, source_root)
    if not any((row.get('start') or {}).get('browser_source_capsule') for row in validated['services']):
        return pinned.configure_runtime(profile, workspace, source_root, replace_existing=replace_existing,
                                        upgrade_known=upgrade_known, plan_only=plan_only)
    for row in validated["services"]:
        if row.get("start"):
            verify_start(row["start"])
    workspace = Path(workspace).resolve()
    destination = workspace / pinned.PROFILE_NAME
    if destination.exists() and pinned._linked(destination):
        raise pinned.RuntimeProfileError("RUNTIME_PROFILE_LINKED_DESTINATION")
    if destination.exists() and pinned._file_owner_identity(destination) != pinned.current_identity():
        raise pinned.RuntimeOwnerMismatch("RUNTIME_PROFILE_FILE_OWNER_MISMATCH")
    previous = None
    known_upgrade = False
    if destination.exists():
        if not destination.is_file() or destination.stat().st_size > 65536:
            raise pinned.RuntimeProfileError("RUNTIME_PROFILE_FILE_INVALID")
        previous = destination.read_bytes()
        existing = json.loads(previous.decode("utf-8-sig"))
        if pinned._json(existing) == pinned._json(profile):
            return {"status": "ALREADY_CONFIGURED", "path": str(destination), "profile_id": validated["profile_id"],
                    "profile_digest": validated["profile_digest"], "owner_identity": validated["owner_identity"],
                    "autostart": validated["autostart"], "runtime_effect": "NONE"}
        known_upgrade = upgrade_known and pinned._known_predecessor_matches(existing, workspace, source_root, profile)
        if not replace_existing and not known_upgrade:
            raise pinned.RuntimeProfileError("RUNTIME_PROFILE_ALREADY_EXISTS: Preserve the existing profile or explicitly replace it from the local CLI.")
    common = {"path": str(destination), "profile_id": validated["profile_id"],
              "profile_digest": validated["profile_digest"], "owner_identity": validated["owner_identity"],
              "autostart": validated["autostart"]}
    if plan_only:
        return {**common, "status": "UPGRADE_KNOWN_PLANNED" if known_upgrade else "PLANNED",
                "runtime_effect": "NONE", "read_only": True}
    workspace.mkdir(parents=True, exist_ok=True)
    backup = None
    if known_upgrade:
        backup = workspace / ('runtime-services.pre-r16_9_1.' + hashlib.sha256(previous).hexdigest() + '.json')
        if backup.exists():
            if pinned._linked(backup) or not backup.is_file() or backup.read_bytes() != previous:
                raise pinned.RuntimeProfileError("RUNTIME_PROFILE_BACKUP_CONFLICT")
        else:
            fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(previous)
                stream.flush()
                os.fsync(stream.fileno())
    temporary = workspace / (".runtime-services-" + uuid4().hex + ".tmp")
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(profile, ensure_ascii=False, indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        if previous is not None:
            if pinned._linked(destination) or pinned._file_owner_identity(destination) != pinned.current_identity() or destination.read_bytes() != previous:
                raise pinned.RuntimeProfileError("RUNTIME_PROFILE_CHANGED_DURING_CONFIGURATION")
            os.replace(temporary, destination)
        else:
            try:
                os.link(temporary, destination)
            except FileExistsError as error:
                raise pinned.RuntimeProfileError("RUNTIME_PROFILE_ALREADY_EXISTS") from error
    finally:
        temporary.unlink(missing_ok=True)
    return {**common, "status": "UPGRADED_KNOWN_PROFILE" if known_upgrade else "CONFIGURED",
            **({"backup": str(backup)} if backup else {}), "runtime_effect": "CONFIGURATION_ONLY"}


def run_bootstrap(workspace, source_root, dispatch):
    record = {"schema": pinned.STATE_SCHEMA, "id": uuid4().hex, "created_at": pinned._now(), "status": "STARTING",
              "automatic_restart": False, "attempt_budget": 1, "scope": "OWNER_BOUND_LOCAL_RUNTIME"}
    try:
        profile = load_runtime_profile(workspace, source_root)
        record.update(profile_id=profile["profile_id"], profile_digest=profile["profile_digest"], owner_identity=profile["owner_identity"])
        selected = profile["autostart"]["service_ids"]
        if not profile["runtime_enabled"] or not profile["autostart"]["enabled"] or not selected:
            record["status"] = "DISABLED"
        else:
            pinned._record(workspace, record)
            routed = dispatch("services.ensure", {"service_ids": selected})
            result = routed.get("result", routed)
            record.update(status="READY" if result.get("status") == "READY" else "INCOMPLETE",
                          result=result, routing_receipt=routed.get("receipt"))
    except pinned.RuntimeOwnerMismatch:
        record.update(status="OWNER_MISMATCH", diagnostic="Uruchom Studio jako użytkownik Windows przypisany do profilu; SYSTEM nie zastępuje DPAPI ani WSL tego użytkownika.")
    except Exception as error:
        record.update(status="BLOCKED", diagnostic=type(error).__name__ + ":" + str(error)[:500])
    record["completed_at"] = pinned._now()
    pinned._record(workspace, record)
    return record
