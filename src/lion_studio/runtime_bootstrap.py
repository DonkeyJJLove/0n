"""Owner-bound, locally configured runtime wake-up; no release discovery.

The profile is a host-owned file, never an HTTP request. A Windows token SID
must match before credentials or external service paths are opened. One bounded
background attempt runs through the independent broker; there is no watchdog,
latest-release guessing, shell command or cross-user DPAPI/WSL substitution.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import getpass
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import socket
import sys
import threading
from uuid import uuid4
from urllib.parse import urlsplit

from .workspace_db import connect_workspace
from .health_predicate import valid_health_predicate

SCHEMA = "lion.studio-runtime-services/v1"
STATE_SCHEMA = "lion.studio-runtime-bootstrap/v1"
PROFILE_NAME = "runtime-services.json"
ID = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
SHA = re.compile(r"^[0-9a-f]{64}$")
WSL_LEASE_CODE = "import sys; sys.stdin.buffer.read()"


class RuntimeProfileError(ValueError):
    pass


class RuntimeOwnerMismatch(RuntimeProfileError):
    pass


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _now():
    return datetime.now(timezone.utc).isoformat()


def current_identity():
    """Use the actual process token, not USERNAME or an impersonated env var."""
    if os.name != "nt":
        return {"kind": "POSIX_UID", "id": str(os.getuid())}
    import ctypes
    from ctypes import wintypes
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    class SID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]
    class TOKEN_USER(ctypes.Structure):
        _fields_ = [("User", SID_AND_ATTRIBUTES)]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_uint, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    token, required, string = wintypes.HANDLE(), wintypes.DWORD(), ctypes.c_void_p()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
        raise RuntimeProfileError("RUNTIME_CURRENT_TOKEN_UNAVAILABLE")
    try:
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(required))
        if not 1 <= required.value <= 65536:
            raise RuntimeProfileError("RUNTIME_CURRENT_TOKEN_INVALID")
        buffer = ctypes.create_string_buffer(required.value)
        if not advapi.GetTokenInformation(token, 1, buffer, required, ctypes.byref(required)):
            raise RuntimeProfileError("RUNTIME_CURRENT_TOKEN_UNAVAILABLE")
        sid = ctypes.cast(buffer, ctypes.POINTER(TOKEN_USER)).contents.User.Sid
        if not advapi.ConvertSidToStringSidW(sid, ctypes.byref(string)):
            raise RuntimeProfileError("RUNTIME_CURRENT_SID_UNAVAILABLE")
        try:
            return {"kind": "WINDOWS_SID", "id": ctypes.wstring_at(string)}
        finally:
            kernel.LocalFree(string)
    finally:
        kernel.CloseHandle(token)


def _linked(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _expand(value, workspace, source_root):
    if not isinstance(value, str) or not value or len(value) > 4096 or any(c in value for c in "\0\r\n"):
        raise RuntimeProfileError("RUNTIME_PATH_OR_ARGUMENT_INVALID")
    replacements = {"${workspace}": str(workspace), "${source_root}": str(source_root),
                    "${studio_python}": sys.executable, "${local_app_data}": os.environ.get("LOCALAPPDATA", "")}
    for marker, replacement in replacements.items():
        if marker in value:
            if not replacement:
                raise RuntimeProfileError("RUNTIME_REQUIRED_HOST_PATH_UNAVAILABLE")
            value = value.replace(marker, replacement)
    if "${" in value:
        raise RuntimeProfileError("RUNTIME_UNKNOWN_HOST_PLACEHOLDER")
    return value


def _path(value, workspace, source_root, *, roots=None, canonical_alias=False):
    path = Path(_expand(value, workspace, source_root))
    if not path.is_absolute():
        raise RuntimeProfileError("RUNTIME_PATH_MUST_BE_ABSOLUTE")
    # An interpreter alias is resolved once, then only the pinned canonical
    # executable is passed to Popen. Scripts/config roots reject aliases.
    checked = path.resolve(strict=True) if canonical_alias else path
    for entry in (checked, *checked.parents):
        if _linked(entry):
            raise RuntimeProfileError("RUNTIME_LINKED_PATH")
    resolved = checked.resolve(strict=True)
    if roots and not any(resolved.is_relative_to(root) for root in roots):
        raise RuntimeProfileError("RUNTIME_PATH_OUTSIDE_DECLARED_ROOT")
    return resolved


def _file_hash(path, limit):
    if not path.is_file() or path.stat().st_size > limit:
        raise RuntimeProfileError("RUNTIME_PINNED_FILE_INVALID")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _file_owner_identity(path):
    if os.name != "nt":
        return {"kind": "POSIX_UID", "id": str(path.stat().st_uid)}
    import ctypes
    from ctypes import wintypes
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.GetFileSecurityW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi.GetSecurityDescriptorOwner.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.BOOL)]
    advapi.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    required, owner, defaulted, string = wintypes.DWORD(), ctypes.c_void_p(), wintypes.BOOL(), ctypes.c_void_p()
    advapi.GetFileSecurityW(str(path), 1, None, 0, ctypes.byref(required))
    if not 1 <= required.value <= 65536:
        raise RuntimeProfileError("RUNTIME_FILE_OWNER_UNAVAILABLE")
    buffer = ctypes.create_string_buffer(required.value)
    if not advapi.GetFileSecurityW(str(path), 1, buffer, required, ctypes.byref(required)) or not advapi.GetSecurityDescriptorOwner(buffer, ctypes.byref(owner), ctypes.byref(defaulted)):
        raise RuntimeProfileError("RUNTIME_FILE_OWNER_UNAVAILABLE")
    if not advapi.ConvertSidToStringSidW(owner, ctypes.byref(string)):
        raise RuntimeProfileError("RUNTIME_FILE_OWNER_UNAVAILABLE")
    try:
        return {"kind": "WINDOWS_SID", "id": ctypes.wstring_at(string)}
    finally:
        kernel.LocalFree(string)


def verify_git_tree(root, expected):
    """Verify every tracked blob without filters, hooks, source imports or fetch.

    Git's normal Windows text checkout may have CRLF: the only accepted
    transformation is CRLF -> LF for NUL-free UTF-8 text. No custom Git clean
    filter is executed. Symlink/submodule modes fail closed.
    """
    from .repositories import _git
    root = Path(root)
    if not isinstance(expected, dict) or set(expected) != {"head", "tree"} \
            or any(not isinstance(expected.get(key), str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", expected[key]) for key in ("head", "tree")):
        raise RuntimeProfileError("RUNTIME_GIT_ATTESTATION_REQUIRED")
    top = Path(_git(root, ["rev-parse", "--show-toplevel"], max_output=16384).decode("utf-8").strip()).resolve()
    if top != root.resolve():
        raise RuntimeProfileError("RUNTIME_GIT_ROOT_CHANGED")
    for key, spec in (("head", "HEAD^{commit}"), ("tree", "HEAD^{tree}")):
        if _git(root, ["rev-parse", "--verify", spec], max_output=4096).decode("ascii").strip() != expected[key]:
            raise RuntimeProfileError("RUNTIME_GIT_" + key.upper() + "_CHANGED")
    records = _git(root, ["ls-tree", "-rz", "--full-tree", "HEAD"], timeout=20, max_output=8 * 1024 * 1024).split(b"\0")
    checked, byte_count, crlf = 0, 0, 0
    for record in records:
        if not record:
            continue
        checked += 1
        if checked > 20000:
            raise RuntimeProfileError("RUNTIME_GIT_FILE_LIMIT")
        header, relative = record.split(b"\t", 1)
        mode, kind, object_id = header.decode("ascii").split(" ")
        name = relative.decode("utf-8")
        if mode not in ("100644", "100755") or kind != "blob" or name.startswith("/") or "\\" in name or ":" in name or any(part in ("", ".", "..") for part in name.split("/")):
            raise RuntimeProfileError("RUNTIME_GIT_UNSUPPORTED_TRACKED_ENTRY")
        path = _path(str(root / name), root, root, roots=(root,))
        if not path.is_file() or path.stat().st_size > 64 * 1024 * 1024:
            raise RuntimeProfileError("RUNTIME_GIT_BLOB_FILE_LIMIT")
        data = path.read_bytes()
        byte_count += len(data)
        if byte_count > 512 * 1024 * 1024:
            raise RuntimeProfileError("RUNTIME_GIT_TOTAL_BYTES_LIMIT")
        def blob_digest(value):
            body = b"blob " + str(len(value)).encode() + b"\0" + value
            return (hashlib.sha1(body) if len(object_id) == 40 else hashlib.sha256(body)).hexdigest()
        if blob_digest(data) != object_id:
            normalized = data.replace(b"\r\n", b"\n")
            try:
                normalized.decode("utf-8")
                text = b"\0" not in normalized
            except UnicodeError:
                text = False
            if not text or blob_digest(normalized) != object_id:
                raise RuntimeProfileError("RUNTIME_GIT_TRACKED_BYTES_CHANGED")
            crlf += 1
    return {"status": "VERIFIED", "head": expected["head"], "tree": expected["tree"],
            "tracked_files": checked, "tracked_bytes": byte_count, "crlf_text_files": crlf,
            "scope": "TRACKED_GIT_FILES_ONLY", "untracked_files_attested": False,
            "environment_dependencies_attested": False}


def verify_start(start):
    if start.get("kind") != "external_python":
        return
    for key, file, limit in (("script_sha256", Path(start["script"]), 8 * 1024 * 1024),
                             ("interpreter_sha256", Path(start["interpreter"]), 128 * 1024 * 1024)):
        # Recheck path components as well as the preimage immediately before
        # launch. The child receives canonical paths, never profile aliases.
        _path(str(file), Path(start["allowed_root"]), Path(start["allowed_root"]))
        if _file_hash(file, limit) != start[key]:
            raise RuntimeProfileError("RUNTIME_FILE_PIN_CHANGED:" + key)
    if start.get("git"):
        return verify_git_tree(Path(start["allowed_root"]), start["git"])
    if start.get("browser_source_capsule"):
        from .browser_source_capsule import verify
        verify(Path(start["allowed_root"]), start["source_manifest"])
        return {"status": "VERIFIED", "source_manifest_files": len(start["source_manifest"]), "capsule_files": 17}
    for item in start.get("source_manifest", []):
        path = _path(str(Path(start["allowed_root"]) / item["path"]), Path(start["allowed_root"]), Path(start["allowed_root"]), roots=(Path(start["allowed_root"]),))
        if _file_hash(path, 8 * 1024 * 1024) != item["sha256"]:
            raise RuntimeProfileError("RUNTIME_IMPORT_MANIFEST_CHANGED")
    return {"status": "VERIFIED", "source_manifest_files": len(start["source_manifest"])}


def wsl_command(distribution):
    """Hold one exact current-user distro until the owning stdin pipe closes.

    Systemd units alone do not keep WSL alive. The fixed program performs no
    service, network or queue operations; EOF releases only this owned lease.
    """
    if os.name != "nt":
        raise RuntimeProfileError("RUNTIME_WSL_REQUIRES_WINDOWS")
    import ctypes
    import winreg
    registered = False
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Lxss") as key:
        for index in range(min(winreg.QueryInfoKey(key)[0], 128)):
            with winreg.OpenKey(key, winreg.EnumKey(key, index)) as entry:
                try:
                    name = winreg.QueryValueEx(entry, "DistributionName")[0]
                    version = winreg.QueryValueEx(entry, "Version")[0]
                except OSError:
                    continue
                if name == distribution and version == 2:
                    registered = True
                    break
    if not registered:
        raise RuntimeProfileError("RUNTIME_WSL_DISTRO_NOT_REGISTERED_FOR_CURRENT_USER")
    buffer = ctypes.create_unicode_buffer(32768)
    if not ctypes.WinDLL("kernel32", use_last_error=True).GetSystemDirectoryW(buffer, len(buffer)):
        raise RuntimeProfileError("RUNTIME_SYSTEM_DIRECTORY_UNAVAILABLE")
    executable = Path(buffer.value) / "wsl.exe"
    if not executable.is_file() or _linked(executable):
        raise RuntimeProfileError("RUNTIME_SYSTEM_WSL_UNAVAILABLE")
    return [str(executable), "-d", distribution, "--exec", "/usr/bin/python3", "-u", "-c", WSL_LEASE_CODE]


def _health_url(value):
    if not isinstance(value, str) or len(value) > 300:
        raise RuntimeProfileError("RUNTIME_HEALTH_URL_INVALID")
    parsed = urlsplit(value)
    try:
        valid = ipaddress.ip_address(parsed.hostname).is_loopback and parsed.port is not None and 1 <= parsed.port <= 65535
    except (ValueError, TypeError):
        valid = False
    if parsed.scheme != "http" or not valid or parsed.username or parsed.password or parsed.query or parsed.fragment or not parsed.path.startswith("/"):
        raise RuntimeProfileError("RUNTIME_HEALTH_REQUIRES_LITERAL_LOOPBACK_HTTP")
    return value


def validate_profile(value, workspace, source_root):
    workspace, source_root = Path(workspace).resolve(), Path(source_root).resolve()
    allowed = {"schema", "profile_id", "owner_identity", "host_name", "enabled", "autostart", "services", "attestation"}
    if not isinstance(value, dict) or set(value) - allowed or value.get("schema") != SCHEMA:
        raise RuntimeProfileError("RUNTIME_PROFILE_SCHEMA")
    identity = value.get("owner_identity")
    if not isinstance(identity, dict) or set(identity) != {"kind", "id"} or identity.get("kind") not in ("WINDOWS_SID", "POSIX_UID") \
            or not isinstance(identity.get("id"), str) or not identity["id"]:
        raise RuntimeProfileError("RUNTIME_PROFILE_OWNER_REQUIRED")
    actual = current_identity()
    if identity != actual:
        raise RuntimeOwnerMismatch("RUNTIME_OWNER_MISMATCH: Start Studio as the Windows user who owns this runtime profile; SYSTEM cannot substitute that user's DPAPI or WSL identity.")
    if value.get("host_name") is not None and (not isinstance(value["host_name"], str) or value["host_name"].casefold() != socket.gethostname().casefold()):
        raise RuntimeOwnerMismatch("RUNTIME_HOST_MISMATCH")
    profile_id = value.get("profile_id")
    if not isinstance(profile_id, str) or not ID.fullmatch(profile_id):
        raise RuntimeProfileError("RUNTIME_PROFILE_ID_INVALID")
    if type(value.get("enabled")) is not bool:
        raise RuntimeProfileError("RUNTIME_ENABLED_BOOLEAN_REQUIRED")
    auto = value.get("autostart")
    if not isinstance(auto, dict) or set(auto) != {"enabled", "service_ids"} or type(auto.get("enabled")) is not bool:
        raise RuntimeProfileError("RUNTIME_AUTOSTART_CONTRACT")
    selected = auto.get("service_ids")
    if not isinstance(selected, list) or len(selected) > 8 or any(not isinstance(sid, str) or not ID.fullmatch(sid) for sid in selected) or len(set(selected)) != len(selected):
        raise RuntimeProfileError("RUNTIME_AUTOSTART_IDS_0_TO_8")
    records = value.get("services")
    if not isinstance(records, list) or not 1 <= len(records) <= 8:
        raise RuntimeProfileError("RUNTIME_SERVICES_1_TO_8")
    services, identifiers = [], set()
    for item in records:
        fields = {"id", "name", "health_url", "health_equals", "health_timeout", "token_file", "token_header", "credential_root", "dependencies", "start", "startup_timeout"}
        if not isinstance(item, dict) or set(item) - fields or not isinstance(item.get("id"), str) or not ID.fullmatch(item["id"]) or item["id"] in identifiers:
            raise RuntimeProfileError("RUNTIME_SERVICE_FIELDS_OR_ID")
        identifiers.add(item["id"])
        name = item.get("name", item["id"])
        if not isinstance(name, str) or not 1 <= len(name) <= 160:
            raise RuntimeProfileError("RUNTIME_SERVICE_NAME_INVALID")
        timeout = item.get("startup_timeout", 5)
        if type(timeout) not in (int, float) or not .2 <= timeout <= 90:
            raise RuntimeProfileError("RUNTIME_STARTUP_TIMEOUT_0_2_TO_90")
        deps = item.get("dependencies", [])
        if not isinstance(deps, list) or len(deps) > 7 or any(not isinstance(dep, str) or not ID.fullmatch(dep) for dep in deps) or len(set(deps)) != len(deps):
            raise RuntimeProfileError("RUNTIME_DEPENDENCIES_INVALID")
        row = {**item, "name": name, "health_url": _health_url(item.get("health_url")), "startup_timeout": timeout, "dependencies": deps}
        health_timeout = item.get("health_timeout", 2)
        if type(health_timeout) not in (int, float) or not .2 <= health_timeout <= 5:
            raise RuntimeProfileError("RUNTIME_HEALTH_TIMEOUT_0_2_TO_5")
        row["health_timeout"] = health_timeout
        equal = item.get("health_equals")
        if not valid_health_predicate(equal):
            raise RuntimeProfileError("RUNTIME_HEALTH_PREDICATE_INVALID")
        header = item.get("token_header", "Authorization")
        if header not in ("Authorization", "X-Lion-Broker-Token", "X-LION-Token"):
            raise RuntimeProfileError("RUNTIME_TOKEN_HEADER_INVALID")
        token_roots = [workspace, source_root]
        if item.get("credential_root"):
            credential_root = _path(item["credential_root"], workspace, source_root)
            if not credential_root.is_dir():
                raise RuntimeProfileError("RUNTIME_CREDENTIAL_ROOT_NOT_DIRECTORY")
            token_roots.append(credential_root)
        start = item.get("start")
        if start is not None:
            if not isinstance(start, dict):
                raise RuntimeProfileError("RUNTIME_TYPED_START_REQUIRED")
            kind = start.get("kind")
            if kind == "external_python":
                if set(start) - {"kind", "allowed_root", "script", "script_sha256", "interpreter", "interpreter_sha256", "cwd", "arguments", "git", "source_manifest", "require_prepared_file"}:
                    raise RuntimeProfileError("RUNTIME_PYTHON_START_FIELDS")
                from .browser_source_capsule import LAUNCHER, select
                capsule = select(value, item, workspace, source_root)
                allowed_root = capsule or _path(start.get("allowed_root"), workspace, source_root)
                if not allowed_root.is_dir():
                    raise RuntimeProfileError("RUNTIME_ALLOWED_ROOT_NOT_DIRECTORY")
                token_roots.append(allowed_root)
                if capsule:
                    script, cwd = capsule / LAUNCHER, capsule
                else:
                    script = _path(start.get("script"), workspace, source_root, roots=(allowed_root,))
                    cwd = _path(start.get("cwd", str(allowed_root)), workspace, source_root, roots=(allowed_root,))
                interpreter = _path(start.get("interpreter", "${studio_python}"), workspace, source_root, canonical_alias=True)
                if script.suffix.casefold() != ".py" or not cwd.is_dir() or not interpreter.is_file() or not re.fullmatch(r"python(?:\d+(?:\.\d+)*)?(?:\.exe)?", interpreter.name, re.I):
                    raise RuntimeProfileError("RUNTIME_PYTHON_PATH_CONTRACT")
                for key, file, limit in (("script_sha256", script, 8 * 1024 * 1024), ("interpreter_sha256", interpreter, 128 * 1024 * 1024)):
                    if not isinstance(start.get(key), str) or not SHA.fullmatch(start[key]) or _file_hash(file, limit) != start[key]:
                        raise RuntimeProfileError("RUNTIME_FILE_PIN_CHANGED:" + key)
                arguments = start.get("arguments", [])
                if not isinstance(arguments, list) or len(arguments) > 64 or any(not isinstance(arg, str) or len(arg) > 4096 or any(char in arg for char in "\0\r\n") for arg in arguments):
                    raise RuntimeProfileError("RUNTIME_ARGUMENTS_INVALID")
                row["start"] = {"kind": kind, "allowed_root": str(allowed_root), "script": str(script), "cwd": str(cwd),
                    "script_sha256": start["script_sha256"], "interpreter": str(interpreter), "interpreter_sha256": start["interpreter_sha256"],
                    "arguments": [_expand(arg, workspace, source_root) if arg else "" for arg in arguments]}
                if capsule:
                    row["start"]["browser_source_capsule"] = True
                git, manifest = start.get("git"), start.get("source_manifest")
                if bool(git) == bool(manifest):
                    raise RuntimeProfileError("RUNTIME_EXTERNAL_REQUIRES_GIT_OR_IMPORT_MANIFEST")
                if git:
                    if not isinstance(git, dict) or set(git) != {"head", "tree"} or any(not isinstance(git.get(key), str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", git[key]) for key in ("head", "tree")):
                        raise RuntimeProfileError("RUNTIME_GIT_ATTESTATION_REQUIRED")
                    row["start"]["git"] = git
                else:
                    if not isinstance(manifest, list) or not 1 <= len(manifest) <= 256 or any(not isinstance(entry, dict) or set(entry) != {"path", "sha256"} or not isinstance(entry["path"], str) or entry["path"].startswith("/") or "\\" in entry["path"] or ":" in entry["path"] or any(part in ("", ".", "..") for part in entry["path"].split("/")) or not isinstance(entry["sha256"], str) or not SHA.fullmatch(entry["sha256"]) for entry in manifest):
                        raise RuntimeProfileError("RUNTIME_IMPORT_MANIFEST_INVALID")
                    relative_script = script.relative_to(allowed_root).as_posix()
                    if not any(entry["path"] == relative_script and entry["sha256"] == start["script_sha256"] for entry in manifest):
                        raise RuntimeProfileError("RUNTIME_IMPORT_MANIFEST_SCRIPT_REQUIRED")
                    row["start"]["source_manifest"] = manifest
                if start.get("require_prepared_file"):
                    prepared = Path(_expand(start["require_prepared_file"], workspace, source_root))
                    if not prepared.is_absolute() or not prepared.resolve().is_relative_to(workspace):
                        raise RuntimeProfileError("RUNTIME_PREPARED_FILE_OUTSIDE_WORKSPACE")
                    row["start"]["require_prepared_file"] = str(prepared)
            elif kind == "wsl_distro":
                if set(start) != {"kind", "distribution"} or not isinstance(start.get("distribution"), str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", start["distribution"]):
                    raise RuntimeProfileError("RUNTIME_WSL_DISTRIBUTION_CONTRACT")
                row["start"] = {"kind": kind, "distribution": start["distribution"]}
            else:
                raise RuntimeProfileError("RUNTIME_UNKNOWN_START_KIND")
        if item.get("token_file"):
            row["token_file"] = str(_path(item["token_file"], workspace, source_root, roots=tuple(token_roots)))
        services.append(row)
    from .service_supervisor import ServiceSupervisor
    by_id = {item["id"]: item for item in services}
    for item in services:
        if any(dep not in by_id or dep == item["id"] for dep in item["dependencies"]):
            raise RuntimeProfileError("RUNTIME_DEPENDENCY_UNKNOWN_OR_SELF")
    order = ServiceSupervisor._order(by_id, selected)
    if len(order) > 8:
        raise RuntimeProfileError("RUNTIME_AUTOSTART_MAX_8_WITH_DEPENDENCIES")
    # Validate cycles even when auto-start is disabled or no IDs are selected.
    ServiceSupervisor._order(by_id, list(by_id))
    return {"schema": "lion.studio-services/v1", "configured": True, "configuration_kind": "OWNER_BOUND_RUNTIME_PROFILE",
        "configuration_file": str(workspace / PROFILE_NAME), "profile_id": profile_id, "owner_identity": actual,
        "runtime_enabled": value["enabled"], "autostart": auto, "services": services,
        "profile_digest": hashlib.sha256(_json(value).encode()).hexdigest()}


def load_runtime_profile(workspace, source_root):
    file = Path(workspace) / PROFILE_NAME
    if _linked(file) or not file.is_file() or file.stat().st_size > 65536:
        raise RuntimeProfileError("RUNTIME_PROFILE_FILE_INVALID")
    if _file_owner_identity(file) != current_identity():
        raise RuntimeOwnerMismatch("RUNTIME_PROFILE_FILE_OWNER_MISMATCH")
    value = json.loads(file.read_text(encoding="utf-8-sig"), parse_constant=lambda _: (_ for _ in ()).throw(RuntimeProfileError("RUNTIME_NONFINITE_JSON")))
    return validate_profile(value, workspace, source_root)


def _captured_profile(profile, workspace, source_root):
    profile = json.loads(_json(profile))
    if profile.get("owner_identity") != current_identity():
        raise RuntimeOwnerMismatch("RUNTIME_OWNER_MISMATCH")
    if profile.get("host_name") is not None and (not isinstance(profile["host_name"], str) or profile["host_name"].casefold() != socket.gethostname().casefold()):
        raise RuntimeOwnerMismatch("RUNTIME_HOST_MISMATCH")
    for row in profile.get("services", []):
        start = row.get("start") if isinstance(row, dict) else None
        if isinstance(start, dict) and start.get("kind") == "external_python" and start.get("interpreter_sha256") == "CAPTURE_AT_CONFIGURE":
            interpreter = _path(start.get("interpreter", "${studio_python}"), Path(workspace).resolve(), Path(source_root).resolve(), canonical_alias=False)
            if _file_owner_identity(interpreter) != current_identity():
                raise RuntimeOwnerMismatch("RUNTIME_INTERPRETER_OWNER_MISMATCH")
            start["interpreter_sha256"] = _file_hash(interpreter, 128 * 1024 * 1024)
    return profile


KNOWN_PREDECESSOR = ("configs/runtime-services.moon-r8_2.json",
    "4634b3b7874e094adbfc66c90936116ee649f0b1f0ec897f4bec0efe872ca4db")
KNOWN_ADDITIONAL_PREDECESSORS = (("configs/runtime-services.moon-r9.json",
    "8343e5d7053a58585322a28b75c2f8876776687bafd69de5c941b115f4d27c07"),
    ("configs/runtime-services.moon-r9_2.json",
    "1d9c45e26c500365215f469d297aae8212c3a54c7d10a1ec5c9b6747492fa17a"))
KNOWN_R16_1_PREDECESSOR = ("configs/runtime-services.moon-r9_3.json",
    "17bf91e2a0af9f57c718dee6ca2ae2492cff200ead79dbc1af807d5884f37bb2")
KNOWN_R16_2_PREDECESSOR = ("configs/runtime-services.moon-r16_1.json",
    "10b998168c4b6374cec978bc660dfa1fdee95db607cfe18041d8e40f808ae888")
KNOWN_R16_4_PREDECESSOR = ("configs/runtime-services.moon-r16_2.json",
    "badcb2175b67b0bc8ff81c55d32167efe7ec55d9b3dbf1de9ee6680665a3e46a")

KNOWN_R16_5_PREDECESSOR = ("configs/runtime-services.moon-r16_4.json",
    "b3c65b2937410b9ad7bbeea66fc7a830253ff9014bf6ffff7d81fb13ab83d4e5")

KNOWN_R16_5_1_PREDECESSOR = ("configs/runtime-services.moon-r16_5.json",
    "87286d6cfff9b3927b91c249b0006228a54ad67f694ed0689a863c97e6aa8e75")


KNOWN_R16_6_PREDECESSOR = ("configs/runtime-services.moon-r16_5_1.json",
    "3a2ed04fa2687c34c6a89d1231e109e27726c3dd328d92c5d640753f33e42448")


KNOWN_R16_6_3_PREDECESSOR = ("configs/runtime-services.moon-r16_6.json",
    "4f8936da877554652604a4f851f00febd5309b05709d60a48fe31c91d53adf73")


KNOWN_R16_6_4_PREDECESSOR = ("configs/runtime-services.moon-r16_6_3.json",
    "f4a540d7fd5399318d5b0be5696f1b24c76daeb499cc22119fbe8fe8909d73d9")


KNOWN_R16_7_PREDECESSOR = ("configs/runtime-services.moon-r16_6_4.json",
    "198b2f7ddbc0ea6a9e3927eb90684a739d08ef7559ed2fa2d7a5081e0f8a4f3c")


KNOWN_R16_7_3_PREDECESSOR = ("configs/runtime-services.moon-r16_7.json",
    "c8d89e35b7aa27b9a22d44907bcb450c62e0902e9e366d62ffcead5175041d08")


KNOWN_R16_8_2_PREDECESSOR = ("configs/runtime-services.moon-r16_7_8.pre-r16_8_2.json",
    "eef55bbad91b5c8fc0a9ee19baf4fdeaee28ff978bda2e56fb59ef6e36869e04")


KNOWN_R16_9_1_PREDECESSOR = ("configs/runtime-services.moon-r16_7_8.pre-r16_9_1.json",
    "4ab0d0b79c93347f938449494e05bca06d2538ee5bb8ae31d72a76c5ecfdd521")


KNOWN_R16_9_20_PREDECESSOR = ("configs/runtime-services.moon-r16_7_8.pre-r16_9_20.json",
    '7c2ca06aede92ec909aae17974f23652f21919969a16d116c4029730bc6ff56f')

KNOWN_R16_9_21_PREDECESSOR = ("configs/runtime-services.moon-r16_7_8.pre-r16_9_21.json",
    '87cf7740d1b1f4cefc28e3aeebd5af6abdc7694ae6921c55297f5353b272ce43')

KNOWN_R16_9_50_PREDECESSOR = ("configs/runtime-services.moon-r16_7_8.pre-r16_9_50.json",
    'a6f6e6bd3c263b22244c6f8bebf95bdacacb6f8532103cf30d08dfd6246fc1d8')

KNOWN_R16_9_53_PREDECESSOR = ("configs/runtime-services.moon-r16_7_8.pre-r16_9_53.json",
    'd4c5510848e8f5c3764f11a91623a7713306b71c644eeac51940f3508da4227c')


KNOWN_R74_PREDECESSOR = ('configs/runtime-services.moon-r16_7_8.pre-r74.json',
    '58274c0d260347684d5dc11a600384b428220e9bb437130aee19d01a83280953')

KNOWN_R114_PREDECESSOR = ('configs/runtime-services.moon-r16_7_8.pre-r114.json',
    '51a0b945954687fbb2a7a0e1ab961fd8c99599c832faafc4675c3ed5f1a23a0a')

def _known_predecessor_matches(existing, workspace, source_root, target_profile):
    # Each old template remains an immutable release artifact. Only the real
    # owner's interpreter capture may differ; custom local settings are not a
    # known predecessor. Keep KNOWN_PREDECESSOR as an independent legacy pin.
    attestation = target_profile.get("attestation")
    release = attestation.get("studio_release") if isinstance(attestation, dict) else None
    saas_target = release in ("R16.1", "R16.2", "R16.4", "R16.5", "R16.5.1", "R16.6", "R16.6.3", "R16.6.4", "R16.7", "R16.7.3", "R16.7.7", "R16.7.8", "R16.8.2", "R16.9.1")
    # R16.1 restores the established R9 Node transport. Older host layouts are
    # not silently inferred; the immutable R9.x profiles are its only anchors.
    predecessors = (*KNOWN_ADDITIONAL_PREDECESSORS, KNOWN_R16_1_PREDECESSOR) if saas_target else (KNOWN_PREDECESSOR, *KNOWN_ADDITIONAL_PREDECESSORS)
    if release in ("R16.2", "R16.4", "R16.5", "R16.5.1", "R16.6", "R16.6.3", "R16.6.4", "R16.7", "R16.7.3", "R16.7.7", "R16.7.8", "R16.8.2", "R16.9.1"):
        predecessors = (*predecessors, KNOWN_R16_2_PREDECESSOR)
    if release in ("R16.4", "R16.5", "R16.5.1", "R16.6", "R16.6.3", "R16.6.4", "R16.7", "R16.7.3", "R16.7.7", "R16.7.8", "R16.8.2", "R16.9.1"):
        predecessors = (*predecessors, KNOWN_R16_4_PREDECESSOR)
    if release in ("R16.5", "R16.5.1", "R16.6", "R16.6.3", "R16.6.4", "R16.7", "R16.7.3", "R16.7.7", "R16.7.8", "R16.8.2", "R16.9.1"):
        predecessors = (*predecessors, KNOWN_R16_5_PREDECESSOR)
    if release in ("R16.5.1", "R16.6", "R16.6.3", "R16.6.4", "R16.7", "R16.7.3", "R16.7.7", "R16.7.8", "R16.8.2", "R16.9.1"):
        predecessors = (*predecessors, KNOWN_R16_5_1_PREDECESSOR)
    if release in ("R16.6", "R16.6.3", "R16.6.4", "R16.7", "R16.7.3", "R16.7.7", "R16.7.8", "R16.8.2", "R16.9.1"):
        predecessors = (*predecessors, KNOWN_R16_6_PREDECESSOR)
    if release in ("R16.6.3", "R16.6.4", "R16.7", "R16.7.3", "R16.7.7", "R16.7.8", "R16.8.2", "R16.9.1"):
        predecessors = (*predecessors, KNOWN_R16_6_3_PREDECESSOR)
    if release in ("R16.6.4", "R16.7", "R16.7.3", "R16.7.7", "R16.7.8", "R16.8.2", "R16.9.1"):
        predecessors = (*predecessors, KNOWN_R16_6_4_PREDECESSOR)
    if release in ("R16.7", "R16.7.3", "R16.7.7", "R16.7.8", "R16.8.2", "R16.9.1"):
        predecessors = (*predecessors, KNOWN_R16_7_PREDECESSOR)
    if release in ("R16.7.3", "R16.7.7", "R16.7.8", "R16.8.2", "R16.9.1"):
        predecessors = (*predecessors, KNOWN_R16_7_3_PREDECESSOR)
    if release in ("R16.7.7", "R16.7.8", "R16.8.2", "R16.9.1"):
        predecessors = (*predecessors, ("configs/runtime-services.moon-r16_7_3.json", "61ef2ccda31764a80cd1fc647a90924237a3830bcfab3ee2590caa7f31e400f6"))
    if release in ("R16.7.8", "R16.8.2", "R16.9.1"):
        predecessors = (*predecessors, ("configs/runtime-services.moon-r16_7_7.json", "8d2878b61ab0de7661c7f34bb7842c068672fb44d6358eec94d82e90363b92d6"))
    if release in ("R16.8.2", "R16.9.1"):
        predecessors = (*predecessors, KNOWN_R16_8_2_PREDECESSOR)
    if release == "R16.9.1":
        predecessors = (*predecessors, KNOWN_R16_9_1_PREDECESSOR, KNOWN_R16_9_20_PREDECESSOR,
            KNOWN_R16_9_21_PREDECESSOR, KNOWN_R16_9_50_PREDECESSOR, KNOWN_R16_9_53_PREDECESSOR, KNOWN_R74_PREDECESSOR,
            KNOWN_R114_PREDECESSOR)
    for relative, expected in predecessors:
        path = Path(source_root) / relative
        if not path.is_file() or _linked(path) or _file_hash(path, 65536) != expected:
            continue
        candidate = _captured_profile(json.loads(path.read_text(encoding="utf-8-sig")), workspace, source_root)
        if _json(candidate) == _json(existing):
            return True
    return False


def configure_runtime(profile, workspace, source_root, *, replace_existing=False, upgrade_known=False, plan_only=False):
    """CLI-only configuration with a read-only plan and exact release migration.

    A plan can verify the candidate release source root before its files are
    applied to the installed root. Stored paths retain their symbolic markers.
    It creates no workspace, database, configuration, backup or process.
    """
    profile = _captured_profile(profile, workspace, source_root)
    validated = validate_profile(profile, workspace, source_root)
    for row in validated["services"]:
        if row.get("start"):
            verify_start(row["start"])
    workspace = Path(workspace).resolve()
    destination = workspace / PROFILE_NAME
    if destination.exists() and _linked(destination):
        raise RuntimeProfileError("RUNTIME_PROFILE_LINKED_DESTINATION")
    if destination.exists() and _file_owner_identity(destination) != current_identity():
        raise RuntimeOwnerMismatch("RUNTIME_PROFILE_FILE_OWNER_MISMATCH")
    previous = None
    known_upgrade = False
    if destination.exists():
        if not destination.is_file() or destination.stat().st_size > 65536:
            raise RuntimeProfileError("RUNTIME_PROFILE_FILE_INVALID")
        previous = destination.read_bytes()
        existing = json.loads(previous.decode("utf-8-sig"))
        if _json(existing) == _json(profile):
            return {"status": "ALREADY_CONFIGURED", "path": str(destination), "profile_id": validated["profile_id"],
                    "profile_digest": validated["profile_digest"], "owner_identity": validated["owner_identity"],
                    "autostart": validated["autostart"], "runtime_effect": "NONE"}
        known_upgrade = upgrade_known and _known_predecessor_matches(existing, workspace, source_root, profile)
        if not replace_existing and not known_upgrade:
            raise RuntimeProfileError("RUNTIME_PROFILE_ALREADY_EXISTS: Preserve the existing profile or explicitly replace it from the local CLI.")
    common = {"path": str(destination), "profile_id": validated["profile_id"],
              "profile_digest": validated["profile_digest"], "owner_identity": validated["owner_identity"],
              "autostart": validated["autostart"]}
    if plan_only:
        return {**common, "status": "UPGRADE_KNOWN_PLANNED" if known_upgrade else "PLANNED",
                "runtime_effect": "NONE", "read_only": True}
    workspace.mkdir(parents=True, exist_ok=True)
    backup = None
    if known_upgrade:
        attestation = profile.get("attestation")
        release = attestation.get("studio_release") if isinstance(attestation, dict) else None
        backup_release = "r16_9_1" if release == "R16.9.1" else "r16_8_2" if release == "R16.8.2" else "r16_7_8" if release == "R16.7.8" else "r16_7_7" if release == "R16.7.7" else "r16_7_3" if release == "R16.7.3" else "r16_7" if release == "R16.7" else "r16_6_4" if release == "R16.6.4" else "r16_6_3" if release == "R16.6.3" else "r16_6" if release == "R16.6" else "r16_5_1" if release == "R16.5.1" else "r16_5" if release == "R16.5" else "r16_4" if release == "R16.4" else "r16_2" if release == "R16.2" else "r16_1" if release == "R16.1" else "r9_3" if release == "R9.3" else "r9_2" if release == "R9.2" else "r9"
        backup = workspace / ("runtime-services.pre-" + backup_release + "." + hashlib.sha256(previous).hexdigest() + ".json")
        if backup.exists():
            if _linked(backup) or not backup.is_file() or backup.read_bytes() != previous:
                raise RuntimeProfileError("RUNTIME_PROFILE_BACKUP_CONFLICT")
        else:
            fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(previous); stream.flush(); os.fsync(stream.fileno())
    temporary = workspace / (".runtime-services-" + uuid4().hex + ".tmp")
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(profile, ensure_ascii=False, indent=2) + "\n")
            stream.flush(); os.fsync(stream.fileno())
        if previous is not None:
            if _linked(destination) or _file_owner_identity(destination) != current_identity() or destination.read_bytes() != previous:
                raise RuntimeProfileError("RUNTIME_PROFILE_CHANGED_DURING_CONFIGURATION")
            os.replace(temporary, destination)
        else:
            try:
                os.link(temporary, destination)
            except FileExistsError as error:
                raise RuntimeProfileError("RUNTIME_PROFILE_ALREADY_EXISTS") from error
    finally:
        temporary.unlink(missing_ok=True)
    return {**common, "status": "UPGRADED_KNOWN_PROFILE" if known_upgrade else "CONFIGURED",
            **({"backup": str(backup)} if backup else {}), "runtime_effect": "CONFIGURATION_ONLY"}


def _record(workspace, record):
    with connect_workspace(workspace) as db:
        db.execute("CREATE TABLE IF NOT EXISTS runtime_bootstrap_runs (id TEXT PRIMARY KEY,created_at TEXT NOT NULL,document TEXT NOT NULL)")
        db.execute("INSERT OR REPLACE INTO runtime_bootstrap_runs VALUES(?,?,?)", (record["id"], record["created_at"], _json(record)))


def bootstrap_status(workspace):
    with connect_workspace(workspace) as db:
        db.execute("CREATE TABLE IF NOT EXISTS runtime_bootstrap_runs (id TEXT PRIMARY KEY,created_at TEXT NOT NULL,document TEXT NOT NULL)")
        row = db.execute("SELECT document FROM runtime_bootstrap_runs ORDER BY created_at DESC LIMIT 1").fetchone()
    return json.loads(row[0]) if row else {"schema": STATE_SCHEMA, "status": "NOT_ATTEMPTED", "automatic_restart": False}


def run_bootstrap(workspace, source_root, dispatch):
    record = {"schema": STATE_SCHEMA, "id": uuid4().hex, "created_at": _now(), "status": "STARTING",
              "automatic_restart": False, "attempt_budget": 1, "scope": "OWNER_BOUND_LOCAL_RUNTIME"}
    try:
        profile = load_runtime_profile(workspace, source_root)
        record.update(profile_id=profile["profile_id"], profile_digest=profile["profile_digest"], owner_identity=profile["owner_identity"])
        selected = profile["autostart"]["service_ids"]
        if not profile["runtime_enabled"] or not profile["autostart"]["enabled"] or not selected:
            record["status"] = "DISABLED"
        else:
            _record(workspace, record)
            routed = dispatch("services.ensure", {"service_ids": selected})
            result = routed.get("result", routed)
            record.update(status="READY" if result.get("status") == "READY" else "INCOMPLETE",
                          result=result, routing_receipt=routed.get("receipt"))
    except RuntimeOwnerMismatch:
        record.update(status="OWNER_MISMATCH", diagnostic="Uruchom Studio jako użytkownik Windows przypisany do profilu; SYSTEM nie zastępuje DPAPI ani WSL tego użytkownika.")
    except Exception as error:
        record.update(status="BLOCKED", diagnostic=type(error).__name__ + ":" + str(error)[:500])
    record["completed_at"] = _now()
    _record(workspace, record)
    return record


def start_runtime_bootstrap(server):
    """Return immediately; only a present explicit profile permits one attempt."""
    workspace, source_root = server.store.workspace, server.self_workspace.root
    if not (Path(workspace) / PROFILE_NAME).exists():
        return None
    thread = threading.Thread(target=run_bootstrap,
        args=(workspace, source_root, lambda operation, arguments: server.control.dispatch(operation, arguments)),
        name="lion-runtime-bootstrap", daemon=True)
    thread.start()
    return thread


def main(argv=None):
    parser = argparse.ArgumentParser(description="Configure one explicitly verified owner-bound Studio runtime profile")
    parser.add_argument("command", choices=["configure", "plan", "validate", "identity"])
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--replace-existing", action="store_true", help="Explicitly replace a different local profile; installers must not set this flag")
    parser.add_argument("--upgrade-known", action="store_true", help="Migrate only pinned exact predecessor profiles; custom settings remain conflicts")
    arguments = parser.parse_args(argv)
    if arguments.command == "identity":
        print(_json({"owner_identity": current_identity(), "display_user": getpass.getuser()})); return 0
    if not arguments.workspace or not arguments.source_root or not arguments.profile:
        parser.error("--workspace, --source-root and --profile are required")
    if arguments.profile.stat().st_size > 65536 or _linked(arguments.profile):
        parser.error("Profile must be a regular file up to 64 KiB")
    profile = json.loads(arguments.profile.read_text(encoding="utf-8-sig"))
    result = configure_runtime(profile, arguments.workspace, arguments.source_root, replace_existing=arguments.replace_existing, upgrade_known=arguments.upgrade_known, plan_only=arguments.command == "plan") if arguments.command in ("configure", "plan") else validate_profile(profile, arguments.workspace, arguments.source_root)
    print(_json({key: result[key] for key in ("status", "path", "profile_id", "profile_digest", "owner_identity", "autostart", "runtime_effect", "backup", "read_only") if key in result}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
