"""Studio's adapter for the owner-bound browser capsule.

The gateway and local-model interpreters import the pinned runtime_bootstrap
and service_supervisor modules directly. Keep their import closure separate
from the controller that resolves the private browser source tree.
"""
from __future__ import annotations

from contextvars import ContextVar
from copy import deepcopy
import hashlib
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlsplit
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


# Runtime workers pin ServiceSupervisor's source. The controller owns the
# extra observation window for the four-service SaaS startup only.
COLD_START_OBSERVATION_SECONDS = 210
_startup_observation = ContextVar('studio_canonical_dependency_observation', default=None)


class StudioServiceSupervisor(ServiceSupervisor):
    def dispatch(self, operation, arguments):
        from .canonical_runtime import ORIGINS

        selected = arguments.get('service_ids') if isinstance(arguments, dict) else None
        if not (operation == 'ensure' and isinstance(selected, list)
                and all(isinstance(sid, str) for sid in selected) and set(selected) == ORIGINS.keys()):
            return super().dispatch(operation, arguments)
        with self.lock:
            token = _startup_observation.set({
                'deadline': time.monotonic() + COLD_START_OBSERVATION_SECONDS,
                'selected': tuple(selected), 'dependencies': set(), 'initial_checks': set(), 'finished': {},
            })
            try:
                return super().dispatch(operation, arguments)
            finally:
                _startup_observation.reset(token)

    def _config(self):
        if (self.workspace / pinned.PROFILE_NAME).exists():
            config = load_services(self.workspace, self.source_root)
            observation = _startup_observation.get()
            if observation is not None and config.get('configuration_kind') == 'OWNER_BOUND_RUNTIME_PROFILE':
                services = {row['id']: row for row in config['services']}
                order = self._order(services, observation['selected'])
                observation['dependencies'] = {dep for sid in order for dep in services[sid]['dependencies']}
            return config
        return super()._config()

    def _row(self, service):
        if service['id'] != 'ingress':
            return super()._row(service)
        # Status is a fresh owner observation. Keep credentials inside the same
        # HTTP request which supplies the typed proof consumed by supervision.
        row = {'id': service['id'], 'name': service['name'], 'health_url': service['health_url'],
               'dependencies': service['dependencies'], 'start_configured': bool(service.get('start')),
               'host_scope': 'LOCAL_LOOPBACK', 'observed_at': pinned._now(), 'connected': False}
        try:
            url = urlsplit(pinned._health_url(service['health_url']))
        except ValueError:
            return {**row, 'status': 'HEALTH_ORIGIN_INVALID'}
        headers = {'Accept': 'application/json'}
        if service.get('token_file'):
            path = Path(service['token_file'])
            try:
                if pinned._linked(path) or not path.is_file() or path.stat().st_size > 8192:
                    raise ValueError()
                token = path.read_text(encoding='utf-8-sig').strip()
                header = service.get('token_header', 'Authorization')
                if (header not in ('Authorization', 'X-Lion-Broker-Token', 'X-LION-Token') or not token
                        or not token.isascii() or any(ord(char) < 32 or ord(char) == 127 for char in token)):
                    raise ValueError()
                headers[header] = 'Bearer ' + token if header == 'Authorization' else token
            except (OSError, ValueError):
                return {**row, 'status': 'CREDENTIAL_UNAVAILABLE'}
        # HTTPConnection does not forward credentials through a proxy or redirect.
        client = HTTPConnection(url.hostname, url.port, timeout=service.get('health_timeout', .6))
        try:
            client.request('GET', url.path, headers=headers)
            response = client.getresponse()
            row['http_status'] = response.status
            if response.status != 200:
                status = {401: 'AUTH_REQUIRED', 403: 'AUTH_REQUIRED', 404: 'HEALTH_ROUTE_NOT_FOUND'}
                return {**row, 'status': status.get(response.status, 'HEALTH_HTTP_ERROR')}
            raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError()
            value = json.loads(raw.decode('utf-8-sig'))
            if not isinstance(value, dict):
                raise ValueError()
        except (OSError, HTTPException):
            return {**row, 'status': 'UNAVAILABLE'}
        except (ValueError, RecursionError):
            return {**row, 'status': 'HEALTH_RESPONSE_INVALID'}
        finally:
            client.close()
        if (value.get('ok') is not True or value.get('service') != 'lion-turn-ingress-node'
                or not all(type(value.get(k)) is int and value[k] >= 0 for k in ('seq', 'turns'))):
            return {**row, 'status': 'INGRESS_HEALTH_CONTRACT_MISMATCH'}
        if not all(type(value.get(k)) is type(v) and value[k] == v
                   for k, v in (service.get('health_equals') or {}).items()):
            return {**row, 'status': 'HEALTH_NOT_READY'}
        return {**row, 'status': 'READY', 'connected': True,
                'ingress_health': {key: value[key] for key in ('service', 'seq', 'turns')}}

    def _health(self, service):
        health = super()._health(service)
        observation = _startup_observation.get()
        sid = service['id']
        if observation is None or sid not in observation['dependencies']:
            return health
        # The supervisor makes its initial check inside BEGIN IMMEDIATE. The
        # next check follows COMMIT of the PID reservation (also on reuse).
        # Some services need this same database during their own startup.
        if sid not in observation['initial_checks']:
            observation['initial_checks'].add(sid)
            return health
        if health['connected']:
            return health
        if sid in observation['finished']:
            return {**health, 'startup_observation': observation['finished'][sid]}
        child = self.processes.get(sid)
        if child is None:
            return health  # A persisted PID alone does not establish ownership.
        while True:
            if self._closing.is_set():
                reason = 'SUPERVISOR_CLOSED'
            elif child.poll() is not None:
                reason = 'OWNED_DEPENDENCY_PROCESS_EXITED'
            elif health.get('status') not in ('UNAVAILABLE', 'HEALTH_NOT_READY') and not (
                    health.get('status') == 'HEALTH_HTTP_ERROR' and health.get('http_status') in (502, 503, 504)):
                reason = 'DEPENDENCY_HEALTH_REFUSED'
            else:
                remaining = observation['deadline'] - time.monotonic()
                if remaining > 0:
                    if not self._closing.wait(min(.5, remaining)):
                        health = super()._health(service)
                        if health['connected']:
                            return health
                    continue
                reason = 'DEPENDENCY_OBSERVATION_DEADLINE'
            observation['finished'][sid] = reason
            return {**health, 'startup_observation': reason}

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
