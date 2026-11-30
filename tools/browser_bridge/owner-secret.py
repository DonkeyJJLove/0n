"""Decode the existing owner-bound mediator secret for the private relay pipe.

The launcher verifies the Windows host and owner before starting Electron. This helper accepts no
path or secret arguments, writes no files and never reports credential values
on failure. Its stdout is captured only by the browser's backend process.
"""
from __future__ import annotations
import ctypes
import os
from pathlib import Path
import stat
import sys

MEDIATOR_FILE = (Path.home() / 'Documents/Codex/2026-09-13/r10-r2-unified/runtime/node-secure-mcp-relay/saas-mediator.dpapi')


def unprotect(raw):
    if os.name != 'nt' or not isinstance(raw, bytes) or not 1 <= len(raw) <= 32768:
        raise ValueError('EXACT_MEDIATOR_DPAPI_UNAVAILABLE')
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_byte))]
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    crypt.CryptUnprotectData.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    crypt.CryptUnprotectData.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    target = Blob()
    # UI_FORBIDDEN: a backend cannot open an account or credential dialog.
    if not crypt.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise ValueError('EXACT_MEDIATOR_DPAPI_UNAVAILABLE')
    try:
        if not 64 <= target.size <= 8192:
            raise ValueError('EXACT_MEDIATOR_SECRET_INVALID')
        value = ctypes.string_at(target.data, target.size).decode('utf-8').strip()
    finally:
        if target.data:
            ctypes.memset(target.data, 0, target.size)
            kernel.LocalFree(target.data)
    if not 64 <= len(value) <= 8192 or any(not 33 <= ord(char) <= 126 for char in value):
        raise ValueError('EXACT_MEDIATOR_SECRET_INVALID')
    return value


def main():
    try:
        if len(sys.argv) != 1:
            raise ValueError('EXACT_MEDIATOR_ARGUMENTS_REJECTED')
        metadata = MEDIATOR_FILE.lstat()
        if not stat.S_ISREG(metadata.st_mode) or getattr(metadata, 'st_file_attributes', 0) & 0x400:
            raise ValueError('EXACT_MEDIATOR_FILE_INVALID')
        if not 1 <= metadata.st_size <= 32768:
            raise ValueError('EXACT_MEDIATOR_FILE_INVALID')
        value = unprotect(MEDIATOR_FILE.read_bytes())
    except Exception:
        sys.stderr.write('EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE\n')
        return 2
    sys.stdout.write(value)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
