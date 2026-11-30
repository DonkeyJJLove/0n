"""Bounded supervision of explicitly configured local Python services.

Configuration is a local workspace file; neither an object nor an HTTP request
can supply a command. Health is observed before and after one start attempt.
There is no restart loop, shell or remote host power control. Local children
created here have a lifetime pipe; EOF closes only their private process tree.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Event, RLock
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

from .workspace_db import connect_workspace
from .health_predicate import valid_health_predicate

SCHEMA = "lion.studio-service-supervisor/v1"
CONFIG_SCHEMA = "lion.studio-services/v1"
ID = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
DEFAULTS = (
    ("routing_broker", "Broker deterministyczny Studio", "http://127.0.0.1:18866/health"),
    ("mission_control", "Mission Control LION", "http://127.0.0.1:8766/health"),
    ("gateway", "Gateway / LPCL LION", "http://127.0.0.1:8780/health"),
    ("local_model", "Lokalny serwer modeli", "http://127.0.0.1:8772/health"),
)


def now():
    return datetime.now(timezone.utc).isoformat()


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ServiceSupervisor:
    def __init__(self, workspace, source_root):
        self.workspace = Path(workspace).resolve()
        self.source_root = Path(source_root).resolve()
        self.config_path = self.workspace / "services.json"
        self.lock = RLock()
        self.processes = {}
        self._lease_lock = RLock()
        self._owned_wsl_leases = []
        self._owned_python_leases = []
        self._closing = Event()
        with connect_workspace(self.workspace) as db:
            db.execute("CREATE TABLE IF NOT EXISTS service_supervisor_processes (service_id TEXT PRIMARY KEY,pid INTEGER NOT NULL,started_at TEXT NOT NULL,configuration_digest TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS service_supervisor_events (id TEXT PRIMARY KEY,created_at TEXT NOT NULL,service_id TEXT NOT NULL,operation TEXT NOT NULL,document TEXT NOT NULL)")

    def _config(self):
        runtime_path = self.workspace / "runtime-services.json"
        if runtime_path.exists():
            from .runtime_bootstrap import load_runtime_profile
            from .local_model_service import extend_watch_only_local_model
            return extend_watch_only_local_model(
                load_runtime_profile(self.workspace, self.source_root), self.workspace, self.source_root)
        if not self.config_path.exists():
            return {"schema": CONFIG_SCHEMA, "configured": False, "services": [
                {"id": sid, "name": name, "health_url": url, "dependencies": []} for sid, name, url in DEFAULTS]}
        if self.config_path.is_symlink() or not self.config_path.is_file() or self.config_path.stat().st_size > 65536:
            raise ValueError("SERVICES_CONFIGURATION_INVALID_FILE")
        value = json.loads(self.config_path.read_text(encoding="utf-8-sig"), parse_constant=lambda x: (_ for _ in ()).throw(ValueError("SERVICES_NONFINITE_JSON")))
        if not isinstance(value, dict) or set(value) != {"schema", "services"} or value["schema"] != CONFIG_SCHEMA:
            raise ValueError("SERVICES_CONFIGURATION_SCHEMA")
        if not isinstance(value["services"], list) or not 1 <= len(value["services"]) <= 32:
            raise ValueError("SERVICES_CONFIGURATION_LIMIT")
        services = []
        identifiers = set()
        for item in value["services"]:
            if not isinstance(item, dict) or set(item) - {"id", "name", "health_url", "health_equals", "token_file", "token_header", "dependencies", "start", "startup_timeout"}:
                raise ValueError("SERVICES_CONFIGURATION_FIELDS")
            sid = item.get("id")
            if not isinstance(sid, str) or not ID.fullmatch(sid) or sid in identifiers:
                raise ValueError("SERVICES_ID_INVALID_OR_DUPLICATE")
            identifiers.add(sid)
            name = item.get("name", sid)
            if not isinstance(name, str) or not 1 <= len(name) <= 160:
                raise ValueError("SERVICES_NAME_INVALID")
            if not isinstance(item.get("health_url"), str) or len(item["health_url"]) > 300:
                raise ValueError("SERVICES_HEALTH_URL_INVALID")
            parsed = urlsplit(item["health_url"])
            try:
                valid_host = ipaddress.ip_address(parsed.hostname).is_loopback
                valid_port = parsed.port is not None and 1 <= parsed.port <= 65535
            except (ValueError, TypeError):
                valid_host = valid_port = False
            if parsed.scheme != "http" or not valid_host or not valid_port or parsed.username or parsed.password or parsed.query or parsed.fragment or not parsed.path.startswith("/"):
                raise ValueError("SERVICES_HEALTH_REQUIRES_LITERAL_LOOPBACK_HTTP")
            deps = item.get("dependencies", [])
            if not isinstance(deps, list) or len(deps) > 31 or any(not isinstance(x, str) or not ID.fullmatch(x) for x in deps) or len(set(deps)) != len(deps):
                raise ValueError("SERVICES_DEPENDENCIES_INVALID")
            timeout = item.get("startup_timeout", 3)
            if type(timeout) not in (int, float) or not 0.2 <= timeout <= 5:
                raise ValueError("SERVICES_STARTUP_TIMEOUT_0_2_TO_5")
            equal = item.get("health_equals")
            if not valid_health_predicate(equal):
                raise ValueError("SERVICES_HEALTH_PREDICATE_INVALID")
            header = item.get("token_header", "Authorization")
            if header not in ("Authorization", "X-Lion-Broker-Token"):
                raise ValueError("SERVICES_TOKEN_HEADER_INVALID")
            row = {**item, "id": sid, "name": name, "dependencies": deps, "startup_timeout": timeout}
            if item.get("token_file") is not None:
                row["token_file"] = str(self._path(item["token_file"], roots=(self.workspace, self.source_root)))
            start = item.get("start")
            if start is not None:
                if not isinstance(start, dict) or set(start) - {"script", "arguments", "cwd"} or "script" not in start:
                    raise ValueError("SERVICES_START_CONTRACT_INVALID")
                script = self._path(start["script"], roots=(self.source_root,))
                if script.suffix != ".py" or not script.is_file():
                    raise ValueError("SERVICES_SCRIPT_REQUIRES_EXISTING_PROJECT_PYTHON_FILE")
                cwd = self._path(start.get("cwd", "${source_root}"), roots=(self.source_root,))
                if not cwd.is_dir():
                    raise ValueError("SERVICES_CWD_INVALID")
                args = start.get("arguments", [])
                if not isinstance(args, list) or len(args) > 32 or any(not isinstance(x, str) or len(x) > 2048 or any(c in x for c in "\0\r\n") for x in args):
                    raise ValueError("SERVICES_ARGUMENTS_INVALID")
                row["start"] = {"script": str(script), "cwd": str(cwd), "arguments": [self._expand(x) for x in args]}
            services.append(row)
        by_id = {s["id"]: s for s in services}
        for row in services:
            if any(d not in by_id or d == row["id"] for d in row["dependencies"]):
                raise ValueError("SERVICES_DEPENDENCY_UNKNOWN_OR_SELF")
        self._order(by_id, list(by_id))
        return {"schema": CONFIG_SCHEMA, "configured": True, "services": services}

    def _expand(self, value):
        return value.replace("${source_root}", str(self.source_root)).replace("${workspace}", str(self.workspace))

    def _path(self, value, roots):
        if not isinstance(value, str) or not value or len(value) > 2048 or any(c in value for c in "\0\r\n"):
            raise ValueError("SERVICES_PATH_INVALID")
        raw = Path(self._expand(value))
        path = raw if raw.is_absolute() else self.source_root / raw
        resolved = path.resolve()
        if not any(resolved.is_relative_to(root) for root in roots):
            raise ValueError("SERVICES_PATH_OUTSIDE_OWNED_ROOT")
        # Reject symlinks in every existing component, not just the leaf.
        for current in (path, *path.parents):
            if current.is_symlink() or getattr(current, "is_junction", lambda: False)():
                raise ValueError("SERVICES_LINKED_PATH")
            if current in roots:
                break
        return resolved

    @staticmethod
    def _order(by_id, selected):
        visiting, done, result = set(), set(), []
        def visit(sid):
            if sid in visiting:
                raise ValueError("SERVICES_DEPENDENCY_CYCLE")
            if sid in done:
                return
            if sid not in by_id:
                raise ValueError("SERVICES_UNKNOWN_ID:" + str(sid))
            visiting.add(sid)
            for dep in by_id[sid]["dependencies"]:
                visit(dep)
            visiting.remove(sid); done.add(sid); result.append(sid)
        for sid in selected:
            visit(sid)
        return result

    def _health(self, service):
        headers = {"Accept": "application/json"}
        if service.get("token_file"):
            file = Path(service["token_file"])
            try:
                if not file.is_file() or file.is_symlink() or file.stat().st_size > 8192:
                    raise ValueError()
                token = file.read_text(encoding="utf-8-sig").strip()
                if not token or any(c in token for c in "\r\n\0"):
                    raise ValueError()
                header = service.get("token_header", "Authorization")
                headers[header] = ("Bearer " if header == "Authorization" else "") + token
            except (OSError, ValueError):
                return {"connected": False, "status": "CREDENTIAL_UNAVAILABLE", "observed_at": now()}
        try:
            opener = build_opener(ProxyHandler({}), _NoRedirect())
            with opener.open(Request(service["health_url"], headers=headers), timeout=service.get("health_timeout", 0.6)) as response:
                raw = response.read(65537)
                if len(raw) > 65536:
                    raise ValueError()
                value = json.loads(raw.decode("utf-8-sig"))
            equal = service.get("health_equals")
            healthy = isinstance(value, dict) and (all(value.get(k) == v for k, v in equal.items()) if equal else value.get("status") in ("ok", "OK", "ready", "READY", "CONNECTED") or value.get("ok") is True or value.get("schema") == "lion.routing-broker-status/v1")
            return {"connected": healthy, "status": "READY" if healthy else "HEALTH_NOT_READY", "observed_at": now()}
        except HTTPError as exc:
            exc.close()
            return {"connected": False, "status": "AUTH_REQUIRED" if exc.code in (401, 403) else "HEALTH_ROUTE_NOT_FOUND" if exc.code == 404 else "HEALTH_HTTP_ERROR", "http_status": exc.code, "observed_at": now()}
        except (ValueError, UnicodeError, RecursionError):
            return {"connected": False, "status": "HEALTH_RESPONSE_INVALID", "observed_at": now()}
        except (TimeoutError, URLError, OSError):
            # No upstream body, URL, command arguments or credentials enter UI.
            return {"connected": False, "status": "UNAVAILABLE", "observed_at": now()}

    def _row(self, service):
        return {"id": service["id"], "name": service["name"], "health_url": service["health_url"],
                "dependencies": service["dependencies"], "start_configured": bool(service.get("start")),
                "host_scope": "LOCAL_LOOPBACK", **self._health(service)}

    def status(self):
        from .runtime_bootstrap import RuntimeOwnerMismatch, bootstrap_status
        try:
            config = self._config()
        except RuntimeOwnerMismatch:
            return {"schema": SCHEMA, "status": "OWNER_MISMATCH", "configured": True, "services": [], "events": [],
                    "configuration_file": str(self.workspace / "runtime-services.json"), "automatic_restart": False,
                    "instructions": "Uruchom Studio jako użytkownik Windows przypisany do profilu runtime; SYSTEM nie zastępuje jego DPAPI ani WSL.",
                    "runtime_bootstrap": bootstrap_status(self.workspace), "host_control": "OWNER_BOUND_LOCAL_ONLY"}
        with ThreadPoolExecutor(max_workers=8) as pool:
            services = list(pool.map(self._row, config["services"]))
        with connect_workspace(self.workspace) as db:
            events = [json.loads(r[0]) for r in db.execute("SELECT document FROM service_supervisor_events ORDER BY rowid DESC LIMIT 30")]
        return {"schema": SCHEMA, "status": "READY" if all(s["connected"] for s in services) else "PARTIAL" if any(s["connected"] for s in services) else "UNAVAILABLE", "configured": config["configured"], "services": services, "events": events,
                "configuration_file": config.get("configuration_file", str(self.config_path)), "example_file": "configs/services.example.json", "observed_at": now(),
                "instructions": "Skopiuj configs/services.example.json do workspace/services.json i wpisz istniejące skrypty usług. Sprawdzenie nigdy nie uruchamia procesu. Start jest jawną operacją.",
                "host_control": "UNCONFIGURED_REMOTE_ADAPTER_REQUIRED", "automatic_restart": False,
                "runtime_profile": {key: config[key] for key in ("profile_id", "owner_identity", "runtime_enabled", "autostart", "profile_digest") if key in config},
                "runtime_bootstrap": bootstrap_status(self.workspace)}

    def _event(self, db, sid, operation, result):
        from .diagnostics import recorder
        recorder(self.workspace).record('service','SERVICE_RESULT',stage=sid,operation=operation,status=result.get('status'),pid=result.get('pid'),error_code=result.get('diagnostic'))
        item = {"id": uuid4().hex, "created_at": now(), "service_id": sid, "operation": operation, **result}
        db.execute("INSERT INTO service_supervisor_events VALUES(?,?,?,?,?)", (item["id"], item["created_at"], sid, operation, _json(item)))
        return item

    @staticmethod
    def _alive(pid):
        if os.name == "nt":
            # On Windows, zero is CTRL_C_EVENT, not a passive POSIX liveness
            # probe. An observation must never signal a persisted (possibly reused)
            # PID. An access-denied/unknown observation preserves the existing
            # reservation instead of permitting a duplicate start.
            import ctypes
            from ctypes import wintypes as w
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
            kernel.OpenProcess.restype = w.HANDLE
            kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
            kernel.WaitForSingleObject.restype = w.DWORD
            kernel.CloseHandle.argtypes = [w.HANDLE]
            kernel.CloseHandle.restype = w.BOOL
            handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
            if not handle:
                return ctypes.get_last_error() != 87  # only INVALID_PARAMETER proves absent
            try:
                return kernel.WaitForSingleObject(handle, 0) != 0  # signalled means exited
            finally:
                kernel.CloseHandle(handle)
        try:
            os.kill(pid, 0)
            return True
        except PermissionError:
            return True
        except OSError:
            return False

    def _launch(self, start):
        if self._closing.is_set():
            raise ValueError("SERVICES_SUPERVISOR_CLOSED")
        stdin = subprocess.DEVNULL
        if start.get("kind") == "external_python":
            from .runtime_bootstrap import verify_start
            verify_start(start)
            from .browser_source_capsule import PYTHON_FLAGS
            flags = PYTHON_FLAGS if start.get("browser_source_capsule") else ()
            command, cwd = [start["interpreter"], *flags, start["script"], *start["arguments"]], start["cwd"]
        elif start.get("kind") == "wsl_distro":
            from .runtime_bootstrap import wsl_command
            command, cwd = wsl_command(start["distribution"]), str(self.source_root)
            stdin = subprocess.PIPE
        else:
            command, cwd = [sys.executable, start["script"], *start["arguments"]], start["cwd"]
        if start.get("kind") != "wsl_distro":
            # Ownership begins before the configured interpreter can create a
            # venv redirector, gateway or Electron child. The guardian watches
            # EOF even when PyCharm kills Studio without running its finally.
            guardian = Path(__file__).with_name("owned_runtime.py")
            guard_flags = ("-I", "-S", "-B") if start.get("browser_source_capsule") else ()
            command = [sys.executable, *guard_flags, "-u", str(guardian), "--", *command]
            stdin = subprocess.PIPE
        with self._lease_lock:
            if self._closing.is_set():
                raise ValueError("SERVICES_SUPERVISOR_CLOSED")
            process = subprocess.Popen(command, cwd=cwd, stdin=stdin, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                shell=False, close_fds=True, start_new_session=os.name != "nt",
                creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == "nt" else 0)
            if start.get("kind") == "wsl_distro":
                self._owned_wsl_leases.append(process)
            else:
                self._owned_python_leases.append(process)
            return process

    def close_owned_leases(self):
        """Close our lifetime pipes; preserve external services and WSL units."""
        self._closing.set()
        with self._lease_lock:
            children = list(self._owned_python_leases)
            for process in [*children, *self._owned_wsl_leases]:
                try:
                    if process.stdin:
                        process.stdin.close()
                except (OSError, ValueError):
                    pass
            self._owned_wsl_leases.clear()
            self._owned_python_leases.clear()
        # All pipes are closed first. One total deadline keeps shutdown
        # bounded even when several owned services are unresponsive.
        deadline = time.monotonic() + 4
        for process in children:
            try:
                process.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                # Never turn a persisted PID, health result or timeout into
                # permission to kill a process outside our guardian/job.
                pass
            from .diagnostics import recorder
            recorder(self.workspace).record('service', 'OWNED_RUNTIME_CLOSED',
                stage='local_python', pid=process.pid,
                status='EXITED' if process.poll() is not None else 'STOP_PENDING')

    def dispatch(self, operation, arguments):
        if not isinstance(arguments, dict) or set(arguments) - {"service_ids"}:
            raise ValueError("SERVICES_ARGUMENTS_ONLY_SERVICE_IDS")
        if operation in ("status", "check"):
            return self.status()
        if operation not in ("start", "ensure"):
            raise ValueError("SERVICES_OPERATION_UNKNOWN")
        config = self._config(); by_id = {s["id"]: s for s in config["services"]}
        if config.get("runtime_enabled") is False:
            return {"schema": SCHEMA, "status": "DISABLED", "items": [], "automatic_restart": False, "host_control": "OWNER_BOUND_LOCAL_ONLY"}
        selected = arguments.get("service_ids")
        if not isinstance(selected, list) or not 1 <= len(selected) <= 8 or any(not isinstance(s, str) for s in selected) or len(set(selected)) != len(selected):
            raise ValueError("SERVICES_EXPLICIT_SELECTION_1_TO_8_REQUIRED")
        order = self._order(by_id, selected)
        if len(order) > 8:
            raise ValueError("SERVICES_START_MAX_8_WITH_DEPENDENCIES")
        results = []; ready = {}
        import hashlib
        config_digest = hashlib.sha256(_json(config).encode()).hexdigest()
        # DB write lock also prevents a second Studio process from starting duplicates.
        with self.lock, connect_workspace(self.workspace) as db:
            for sid in order:
                db.execute("BEGIN IMMEDIATE")
                service = by_id[sid]; health = self._health(service)
                if self._closing.is_set():
                    result = {"status": "SUPERVISOR_CLOSED", "pid": None}
                elif health["connected"]:
                    result = {"status": "ALREADY_READY", "pid": None}
                    # Even an already healthy distro needs a lease owned by
                    # this Studio: a previous shell's temporary hold may end.
                    if service.get("start", {}).get("kind") == "wsl_distro":
                        proc = self.processes.get(sid)
                        if proc is None or proc.poll() is not None:
                            try:
                                proc = self._launch(service["start"])
                                self.processes[sid] = proc
                                db.execute("INSERT OR REPLACE INTO service_supervisor_processes VALUES(?,?,?,?)", (sid, proc.pid, now(), config_digest))
                                result = {"status": "LEASE_ACQUIRED_READY", "pid": proc.pid}
                            except (OSError, ValueError) as error:
                                result = {"status": "START_FAILED", "diagnostic": str(error).split(":", 1)[0] if isinstance(error, ValueError) else "START_OS_ERROR"}
                elif any(not ready.get(dep) for dep in service["dependencies"]):
                    result = {"status": "DEPENDENCY_NOT_READY", "dependencies": service["dependencies"]}
                elif not service.get("start"):
                    result = {"status": "MISSING_START_CONFIGURATION", "guidance": "Uzupełnij start.script i start.arguments w workspace/services.json; żądanie HTTP nie przyjmuje polecenia."}
                elif service["start"].get("require_prepared_file") and not Path(service["start"]["require_prepared_file"]).is_file():
                    result = {"status": "START_PREREQUISITE_MISSING", "guidance": "Przygotuj przypiętą kopię transportu przeglądarki; nie uruchomiono procesu."}
                else:
                    previous = db.execute("SELECT pid FROM service_supervisor_processes WHERE service_id=?", (sid,)).fetchone()
                    proc = self.processes.get(sid)
                    alive = proc.poll() is None if proc else service["start"].get("kind") != "wsl_distro" and previous is not None and self._alive(previous[0])
                    if alive:
                        # The child may need this same workspace DB during boot.
                        # Its durable PID reservation prevents a duplicate while
                        # the writer lock is released for readiness acquisition.
                        db.commit()
                        deadline = time.monotonic() + service["startup_timeout"]
                        while time.monotonic() < deadline and not self._closing.is_set():
                            health = self._health(service)
                            if health["connected"]:
                                break
                            time.sleep(min(0.1, max(0, deadline - time.monotonic())))
                        result = {"status": "ALREADY_READY" if health["connected"] else "RUNNING_NOT_READY", "pid": proc.pid if proc else previous[0], "guidance": "Zachowano istniejący proces; nie uruchomiono duplikatu."}
                    else:
                        start = service["start"]
                        try:
                            proc = self._launch(start)
                            self.processes[sid] = proc
                            db.execute("INSERT OR REPLACE INTO service_supervisor_processes VALUES(?,?,?,?)", (sid, proc.pid, now(), config_digest))
                            db.commit()
                            deadline = time.monotonic() + service["startup_timeout"]
                            while time.monotonic() < deadline and not self._closing.is_set() and proc.poll() is None:
                                health = self._health(service)
                                if health["connected"]:
                                    break
                                time.sleep(min(0.1, max(0, deadline - time.monotonic())))
                            result = {"status": "STARTED_READY" if health["connected"] else "PROCESS_EXITED" if proc.poll() is not None else "STARTED_NOT_READY", "pid": proc.pid}
                        except (OSError, ValueError) as error:
                            result = {"status": "START_FAILED", "diagnostic": str(error).split(":", 1)[0] if isinstance(error, ValueError) else "START_OS_ERROR"}
                result = {"service_id": sid, **result, "health": health, "effect": "PROCESS_START" if result["status"].startswith("STARTED") or result["status"] in ("PROCESS_EXITED", "LEASE_ACQUIRED_READY") else "NONE"}
                ready[sid] = health["connected"] and result["status"] not in ("START_FAILED", "SUPERVISOR_CLOSED")
                results.append(self._event(db, sid, operation, result))
                db.commit()
        return {"schema": SCHEMA, "status": "READY" if all(ready.get(s) for s in order) else "INCOMPLETE", "items": results, "automatic_restart": False, "host_control": "LOCAL_ONLY"}
