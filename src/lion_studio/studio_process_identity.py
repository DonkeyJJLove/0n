"""Verify the local Studio process and isolate its per-user control mailbox."""
from ctypes import wintypes
import ctypes as c
from functools import lru_cache
import os
from pathlib import Path
import socket
import stat
import sys
import tempfile

DWORD = c.c_uint32
PTR = c.c_void_p


@lru_cache(maxsize=None)
def _api(library, name, returns, args):
    fn = getattr(c.WinDLL(library, use_last_error=True), name)
    fn.restype = returns
    fn.argtypes = args
    return fn


def _win(library, name, returns, *args):
    return _api(library, name, returns, args)


def _ok(value):
    if not value:
        raise c.WinError(c.get_last_error())
    return value


def _close(handle):
    _win("kernel32", "CloseHandle", wintypes.BOOL, PTR)(handle)


def _free(pointer):
    _win("kernel32", "LocalFree", PTR, PTR)(pointer)


def _sid_string(pointer):
    output = c.c_wchar_p()
    _ok(_win("advapi32", "ConvertSidToStringSidW", wintypes.BOOL, PTR,
             c.POINTER(c.c_wchar_p))(pointer, c.byref(output)))
    try:
        return output.value
    finally:
        _free(c.cast(output, PTR))


def _win_identity(pid):
    process = _ok(_win("kernel32", "OpenProcess", PTR, DWORD, wintypes.BOOL, DWORD)(0x1000, False, pid))
    try:
        token = PTR()
        _ok(_win("advapi32", "OpenProcessToken", wintypes.BOOL, PTR, DWORD,
                 c.POINTER(PTR))(process, 8, c.byref(token)))
        try:
            length = DWORD()
            token_info = _win("advapi32", "GetTokenInformation", wintypes.BOOL, PTR, DWORD, PTR,
                              DWORD, c.POINTER(DWORD))
            token_info(token, 1, None, 0, c.byref(length))
            if not 0 < length.value < 65536:
                raise OSError("TOKEN_SIZE")
            data = c.create_string_buffer(length.value)
            _ok(token_info(token, 1, data, length, c.byref(length)))
            sid = _sid_string(c.cast(data, c.POINTER(PTR))[0])
        finally:
            _close(token)
        times = [wintypes.FILETIME() for _ in range(4)]
        _ok(_win("kernel32", "GetProcessTimes", wintypes.BOOL, PTR,
                 *[c.POINTER(wintypes.FILETIME)] * 4)(process, *(c.byref(t) for t in times)))
        session = DWORD()
        _ok(_win("kernel32", "ProcessIdToSessionId", wintypes.BOOL, DWORD, c.POINTER(DWORD))(pid, c.byref(session)))
        return {"principal": sid, "session": session.value,
                "birth": (times[0].dwHighDateTime << 32) + times[0].dwLowDateTime}
    finally:
        _close(process)


def process_identity(pid):
    if type(pid) is not int or not 0 < pid <= 0xffffffff:
        raise ValueError("INVALID_PID")
    if os.name == "nt":
        return _win_identity(pid)
    if not sys.platform.startswith("linux"):
        raise OSError("UNSUPPORTED_SYSTEM")
    proc = Path("/proc") / str(pid)
    fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    return {"principal": str(proc.stat().st_uid), "session": 0, "birth": int(fields[19])}


class SecurityAttributes(c.Structure):
    _fields_ = [("length", DWORD), ("descriptor", PTR), ("inherit", wintypes.BOOL)]


def _windows_directory(path, sid):
    descriptor = PTR()
    _ok(_win("advapi32", "ConvertStringSecurityDescriptorToSecurityDescriptorW", wintypes.BOOL,
             c.c_wchar_p, DWORD, c.POINTER(PTR), PTR)(
                 f"O:{sid}D:P(A;OICI;FA;;;{sid})", 1, c.byref(descriptor), None))
    try:
        attrs = SecurityAttributes(c.sizeof(SecurityAttributes), descriptor, False)
        created = _win("kernel32", "CreateDirectoryW", wintypes.BOOL,
                       c.c_wchar_p, c.POINTER(SecurityAttributes))(str(path), c.byref(attrs))
        if not created and c.get_last_error() != 183:
            raise c.WinError(c.get_last_error())
    finally:
        _free(descriptor)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("UNSAFE_CONTROL_DIRECTORY")
    # Verify the effective owner, protected non-null ACL and its sole inheritable full-control ACE.
    sd, owner, dacl = PTR(), PTR(), PTR()
    rc = _win("advapi32", "GetNamedSecurityInfoW", DWORD, c.c_wchar_p, DWORD, DWORD,
              c.POINTER(PTR), PTR, c.POINTER(PTR), PTR, c.POINTER(PTR))(
                  str(path), 1, 5, c.byref(owner), None, c.byref(dacl), None, c.byref(sd))
    if rc:
        raise c.WinError(rc)
    try:
        control, revision = c.c_ushort(), DWORD()
        _ok(_win("advapi32", "GetSecurityDescriptorControl", wintypes.BOOL, PTR,
                 c.POINTER(c.c_ushort), c.POINTER(DWORD))(sd, c.byref(control), c.byref(revision)))
        if not dacl or not control.value & 0x1000 or _sid_string(owner) != sid:
            raise OSError("UNSAFE_CONTROL_ACL")
        # ACL.AceCount resides at byte 4; ACCESS_ALLOWED_ACE.SidStart resides at byte 8.
        if c.c_ushort.from_address(dacl.value + 4).value != 1:
            raise OSError("UNSAFE_CONTROL_ACL")
        ace = PTR()
        _ok(_win("advapi32", "GetAce", wintypes.BOOL, PTR, DWORD, c.POINTER(PTR))(dacl, 0, c.byref(ace)))
        if (c.c_ubyte.from_address(ace.value).value != 0
                or c.c_ubyte.from_address(ace.value + 1).value != 3
                or DWORD.from_address(ace.value + 4).value != 0x1f01ff
                or _sid_string(ace.value + 8) != sid):
            raise OSError("UNSAFE_CONTROL_ACL")
    finally:
        _free(sd)


def private_directory(scope_key, identity):
    if os.name == "nt":
        folder = os.environ.get("LOCALAPPDATA")
        if not folder or not Path(folder).is_absolute():
            raise OSError("LOCALAPPDATA_UNAVAILABLE")
        path = Path(folder) / ("0n-studio-control-" + scope_key)
        _windows_directory(path, identity["principal"])
    else:
        path = Path(tempfile.gettempdir()) / ("0n-studio-control-" + scope_key)
        path.mkdir(mode=0o700, exist_ok=True)
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise OSError("UNSAFE_CONTROL_DIRECTORY")
    return path


def local_listeners(port):
    """Return loopback/wildcard listening sockets and their PID (Windows) or inode (Linux)."""
    if os.name == "nt":
        table = _win("iphlpapi", "GetExtendedTcpTable", DWORD, PTR, c.POINTER(DWORD),
                     wintypes.BOOL, DWORD, DWORD, DWORD)
        length = DWORD()
        table(None, c.byref(length), False, socket.AF_INET, 3, 0)
        for _ in range(3):
            if not 4 <= length.value <= 16 * 1024 * 1024:
                raise OSError("TCP_TABLE_SIZE")
            data = c.create_string_buffer(length.value)
            rc = table(data, c.byref(length), False, socket.AF_INET, 3, 0)
            if rc != 122:
                break
        if rc:
            raise c.WinError(rc)
        rows = DWORD.from_buffer(data).value
        if 4 + rows * 24 > length.value:
            raise OSError("TCP_TABLE_FORMAT")
        found = []
        for row in (DWORD * 6 * rows).from_buffer(data, 4):
            if row[0] == 2 and row[1] in (0, 0x0100007f) and socket.ntohs(row[2] & 0xffff) == port:
                found.append(("loopback" if row[1] else "wildcard", row[5]))
        return found
    matches = []
    for line in Path("/proc/net/tcp").read_text().splitlines()[1:]:
        fields = line.split()
        address, port_hex = fields[1].split(":")
        if fields[3] == "0A" and address in ("0100007F", "00000000") and int(port_hex, 16) == port:
            matches.append(("loopback" if address == "0100007F" else "wildcard", fields[9]))
    return matches


def owns_listener(pid, listeners):
    if len(listeners) != 1 or listeners[0][0] != "loopback":
        return False
    owner = listeners[0][1]
    if os.name == "nt":
        return pid == owner
    target = f"socket:[{owner}]"
    for fd in (Path("/proc") / str(pid) / "fd").iterdir():
        try:
            if os.readlink(fd) == target:
                return True
        except FileNotFoundError:
            continue
    return False
