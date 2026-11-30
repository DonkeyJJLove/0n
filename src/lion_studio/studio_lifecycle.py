"""Local cooperative Studio lifecycle. Only the registered server may shut itself down."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
from time import monotonic, sleep, time

from .studio_process_identity import local_listeners, owns_listener, private_directory, process_identity

SCHEMA = "lion.studio-control/v1"
PUBLIC_FIELDS = ("state", "owner", "can_start", "can_stop", "can_open", "pid", "reason")
WAIT = 30


def _canonical(path):
    return os.path.normcase(str(Path(path).resolve()))


def _read(path):
    try:
        with path.open("rb") as stream:
            raw = stream.read(8193)
    except FileNotFoundError:
        return {}
    if len(raw) > 8192:
        raise ValueError("CONTROL_RECORD_OVERSIZE")
    result = json.loads(raw)
    if not isinstance(result, dict):
        raise ValueError("INVALID_CONTROL_RECORD")
    return result


def _write(path, value):
    temp = path.with_name("tmp-" + secrets.token_hex(12))
    try:
        with temp.open("x", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=True, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def _operation_lock(path):
    with path.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            # Locking beyond EOF is supported on Windows.
            stream.seek(0)
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise ValueError("CONTROL_OPERATION_IN_PROGRESS") from error
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ValueError("CONTROL_OPERATION_IN_PROGRESS") from error
            yield


def _view(state, reason, owner=None, pid=None, can_open=False, can_start=False, can_stop=False):
    return dict(state=state, reason=reason, owner=owner, pid=pid,
                can_open=can_open, can_start=can_start, can_stop=can_stop)


def _alive(pid, expected):
    try:
        return process_identity(pid) == expected
    except (ValueError, ProcessLookupError, FileNotFoundError, PermissionError):
        return False
    except OSError as error:
        if os.name == "nt" and getattr(error, "winerror", None) in (5, 87, 1168):
            return False
        raise


class Scope:
    def __init__(self, root, workspace, port):
        self.root = Path(root).resolve()
        self.workspace = Path(workspace).resolve()
        if not 1 <= port <= 65535:
            raise ValueError("INVALID_PORT")
        self.port = port
        self.me = process_identity(os.getpid())
        self.scope = dict(root=_canonical(self.root), workspace=_canonical(self.workspace), port=port,
                          principal=self.me["principal"], session=self.me["session"])
        self.key = sha256(json.dumps(self.scope, sort_keys=True).encode()).hexdigest()
        self.directory = private_directory(self.key[:36], self.me)

    def read(self, key):
        return _read(self.directory / (key + ".json"))

    def write(self, key, obj):
        _write(self.directory / (key + ".json"), obj)

    def active(self):
        record = self.read("active")
        if record.get("scope") != self.scope:
            return {}
        identity = record.get("identity", {})
        if (type(record.get("pid")) is not int or not 0 < record["pid"] <= 0xffffffff
                or not isinstance(identity, dict) or identity.get("principal") != self.me["principal"]
                or type(identity.get("birth")) is not int or identity["birth"] <= 0
                or identity.get("session") != self.me["session"]
                or not isinstance(record.get("generation"), str)
                or not re.fullmatch("[0-9a-f]{64}", record["generation"])):
            return {}
        return record

    def direct_instance(self, listeners=None):
        if listeners is None:
            listeners = local_listeners(self.port)
        record = self.active()
        if record and _alive(record["pid"], record["identity"]) and owns_listener(record["pid"], listeners):
            generation = record["generation"]
            if self.read("stop").get("generation") == generation:
                return {**_view("STOPPING", "COOPERATIVE_CLOSE_REQUESTED", "DIRECT", record["pid"]),
                        "generation": generation}
            return {**_view("RUNNING", "PROCESS_AND_SOCKET_VERIFIED", "DIRECT", record["pid"],
                            can_open=True, can_stop=True), "generation": generation}
        return None

    def request_cooperative_close(self, expected_pid, expected_generation):
        instance = self.direct_instance()
        if (not instance or not instance["can_stop"] or instance["pid"] != expected_pid
                or instance["generation"] != expected_generation):
            raise ValueError("INSTANCE_CHANGED_DURING_STOP")
        self.write("stop", {"generation": expected_generation})

    def inspect(self):
        task = None
        if os.name == "nt":
            from .windows_task_control import inspect_task
            task = inspect_task(self.root, self.workspace, self.port)
            if task and task["state"] != "STOPPED":
                return task
        listeners = local_listeners(self.port)
        direct = self.direct_instance(listeners)
        if direct:
            return direct
        record = self.active()
        if not listeners:
            # A dual-stack IPv6 listener can occupy IPv4 loopback without appearing in the IPv4 table.
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                probe.settimeout(0.25)
                if probe.connect_ex(("127.0.0.1", self.port)) != 0:
                    pending = self.read("launch")
                    if (pending.get("scope") == self.scope and time() < pending.get("until", 0)
                            and pending.get("id") != record.get("launch_id")
                            and _alive(pending.get("pid"), pending.get("identity"))):
                        return _view("STARTING", "LAUNCH_AWAITING_REGISTRATION", "DIRECT", pending["pid"])
                    return task or _view("STOPPED", "NO_LISTENER", can_start=True)
        return _view("OCCUPIED", "LISTENER_WITHOUT_VERIFIED_REGISTRATION")

    def launch(self):
        interpreter = self.root / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
        entry = self.root / "run_studio.py"
        if not interpreter.is_file() or not entry.is_file():
            raise ValueError("PROJECT_VENV_OR_ENTRY_MISSING")
        options = ({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
                   if os.name == "nt" else {"start_new_session": True})
        launch_id = secrets.token_hex(16)
        env = {**os.environ, "LION_STUDIO_CONTROL_LAUNCH_ID": launch_id}
        child = subprocess.Popen([str(interpreter), "-I", "-B", str(entry), "--port", str(self.port),
                                  "--workspace", str(self.workspace), "--no-browser"], cwd=self.root,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 env=env, **options)
        self.write("launch", dict(scope=self.scope, pid=child.pid, identity=process_identity(child.pid),
                                  until=time() + 120, id=launch_id))
        return child

    def instance_ref(self, state):
        generation = state.get("generation")
        if state.get("owner") and isinstance(generation, str) and generation:
            return sha256(json.dumps([self.key, state["owner"], generation]).encode()).hexdigest()
        return None

    def operate(self, action, *, expected_instance=None, wait=WAIT):
        if action == "status":
            return self.inspect(), True
        with _operation_lock(self.directory / "operation.lock"):
            state = self.inspect()
            if ((action == "start" and state["state"] == "RUNNING" and state["can_open"])
                    or (action == "stop" and state["state"] == "STOPPED")):
                return state, True
            if not state["can_" + action]:
                return state, False
            if action == "stop":
                current = self.instance_ref(state)
                if not expected_instance or not current or not secrets.compare_digest(expected_instance, current):
                    return {**state, "reason": "INSTANCE_CONFIRMATION_MISMATCH"}, False
            if action == "start":
                from .repository_sync import sync_configured
                sync_configured(self.workspace)
            child = None
            if state["owner"] == "SCHEDULED":
                from .windows_task_control import operate_task
                operate_task(self.root, self.workspace, self.port, action, state)
                after = self.inspect()
                return after, after["state"] == ("RUNNING" if action == "start" else "STOPPED")
            if action == "start":
                child = self.launch()
            else:
                # Only this registered application generation consumes the request.
                self.request_cooperative_close(state["pid"], state["generation"])
            end = monotonic() + wait
            while monotonic() < end:
                after = self.inspect()
                if action == "start" and after["state"] == "RUNNING":
                    return after, True
                if action == "stop" and after["state"] == "STOPPED":
                    if self.read("closed").get("generation") == state["generation"]:
                        return after, True
                if child is not None and child.poll() is not None and after["state"] != "RUNNING":
                    return _view("ERROR", "STUDIO_EXITED_BEFORE_REGISTRATION"), False
                if after["state"] == "RUNNING" and action == "stop" and after.get("generation") != state["generation"]:
                    return {**after, "reason": "INSTANCE_CHANGED_DURING_STOP"}, False
                sleep(.15)
            return {**self.inspect(), "reason": "CONTROL_READBACK_TIMED_OUT"}, False


class ControlRegistration:
    def __init__(self, scope, shutdown):
        self.scope = scope
        self.shutdown = shutdown
        self.generation = secrets.token_hex(32)
        self.done = threading.Event()
        scope.write("active", dict(scope=scope.scope, identity=scope.me, pid=os.getpid(),
                                   generation=self.generation, launch_id=os.environ.get("LION_STUDIO_CONTROL_LAUNCH_ID")))
        self.thread = threading.Thread(target=self._listen, name="studio-local-control", daemon=True)
        self.thread.start()

    def _listen(self):
        while not self.done.wait(.25):
            try:
                requested = self.scope.read("stop").get("generation") == self.generation
            except (ValueError, OSError):
                continue
            if requested:
                self.shutdown()
                return

    def close(self, *, completed):
        self.done.set()
        self.thread.join(timeout=1)
        if completed:
            self.scope.write("closed", {"generation": self.generation})


def register_desktop_shutdown(server):
    """Return the normal server close with a receipt only after owner cleanup succeeds."""
    try:
        scope = Scope(server.self_workspace.root, server.store.workspace, server.server_port)
        registration = ControlRegistration(scope, server.shutdown)
    except (OSError, ValueError) as error:
        server.diagnostics.exception("studio_control", error)
        return server.server_close

    def close():
        completed = False
        try:
            server.server_close()
            completed = True
        finally:
            try:
                registration.close(completed=completed)
            except (OSError, ValueError) as error:
                server.diagnostics.exception("studio_control", error)

    return close


def cli(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--expected-instance")
    parser.add_argument("action", choices=("status", "start", "stop"))
    args = parser.parse_args(argv)
    scope = None
    try:
        if os.name != "nt":
            raise ValueError("WINDOWS_DESKTOP_REQUIRED")
        if _canonical(args.root) != _canonical(Path(__file__).resolve().parents[2]):
            raise ValueError("CHECKOUT_ROOT_MISMATCH")
        scope = Scope(args.root, args.workspace, args.port)
        state, success = scope.operate(args.action, expected_instance=args.expected_instance)
    except (ValueError, OSError) as error:
        value = str(error)
        reason = value if len(value) <= 100 and value.replace("_", "").isalnum() and value.isupper() else "CONTROL_UNAVAILABLE"
        state, success = _view("ERROR", reason), False
    public = {key: state.get(key) for key in PUBLIC_FIELDS}
    public["instance_ref"] = scope.instance_ref(state) if scope is not None else None
    if public["can_stop"] and not public["instance_ref"]:
        public["can_stop"] = False
    print(json.dumps({**public, "schema": SCHEMA, "port": args.port, "action": args.action}, ensure_ascii=True))
    return 0 if success else 1
