"""Lifetime guardian for one Studio-created local Python service.

The supervisor is the sole writer of stdin. EOF also arrives if Studio is
forcibly stopped. A private Windows job owns this guardian and its descendants;
on POSIX the supervisor gives it a private session/process group. No PID from
the workspace database, port lookup or process-name search is a stop target.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading


def windows_job():
    """Assign ourselves before creating any service child (including venvs)."""
    import ctypes
    from ctypes import wintypes as w

    class Basic(ctypes.Structure):
        _fields_ = [('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64),
                    ('flags', w.DWORD), ('minimum', ctypes.c_size_t),
                    ('maximum', ctypes.c_size_t), ('active_limit', w.DWORD),
                    ('affinity', ctypes.c_size_t), ('priority', w.DWORD),
                    ('scheduling', w.DWORD)]

    class Counters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in
                    ('read_operations', 'write_operations', 'other_operations',
                     'read_bytes', 'write_bytes', 'other_bytes')]

    class Extended(ctypes.Structure):
        _fields_ = [('basic', Basic), ('io', Counters),
                    ('process_memory', ctypes.c_size_t), ('job_memory', ctypes.c_size_t),
                    ('peak_process_memory', ctypes.c_size_t), ('peak_job_memory', ctypes.c_size_t)]

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    kernel.SetInformationJobObject.restype = w.BOOL
    kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    kernel.AssignProcessToJobObject.restype = w.BOOL
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.CloseHandle.restype = w.BOOL
    job = kernel.CreateJobObjectW(None, None)  # unnamed and non-inheritable
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = Extended()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            or not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        raise ctypes.WinError(error)
    # Closing the last handle also terminates this guardian. A hard kill of
    # the guardian closes that handle in the kernel, with the same result.
    return lambda: kernel.CloseHandle(job)


def run(command):
    if not command or any('\0' in arg for arg in command):
        raise ValueError('OWNED_RUNTIME_COMMAND_REQUIRED')
    close_job = windows_job() if os.name == 'nt' else None
    if os.name != 'nt' and os.getsid(0) != os.getpid():
        raise ValueError('OWNED_RUNTIME_PRIVATE_SESSION_REQUIRED')
    stopped = threading.Event()
    if os.name != 'nt':
        signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    process = None
    try:
        # No service inherits the lifetime pipe. The supervisor remains its
        # sole writer even when the configured venv launches another Python.
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, close_fds=True,
                                   shell=False, env={**os.environ, 'LION_OWNED_RUNTIME':'1'},
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)

        def watch_parent():
            try:
                while sys.stdin.buffer.read(1):
                    pass
            finally:
                stopped.set()

        threading.Thread(target=watch_parent, name='studio-lifetime', daemon=True).start()
        while process.poll() is None and not stopped.wait(.1):
            pass
        return process.poll() or 0
    finally:
        if close_job is not None:
            close_job()
        else:
            # Includes grandchildren and any orphan left by an exited wrapper.
            # This guardian is the leader of the freshly created session.
            os.killpg(os.getpgrp(), signal.SIGTERM)
            if process is not None:
                try:
                    process.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    pass
            # A child may ignore TERM, or its wrapper may exit before it.
            # KILL also ends this guardian; the parent observes its exit.
            os.killpg(os.getpgrp(), signal.SIGKILL)


if __name__ == '__main__':
    arguments = sys.argv[1:]
    if not arguments or arguments[0] != '--':
        raise SystemExit('OWNED_RUNTIME_SEPARATOR_REQUIRED')
    raise SystemExit(run(arguments[1:]))
