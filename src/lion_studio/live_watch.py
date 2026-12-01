"""Nonblocking, bounded filesystem hints. A lost event requires a new inventory."""
import ctypes
import os
from pathlib import Path
import struct
import sys

from .repositories import _linked_directory, _protected


def _visible(path):
    if path == '.git' or path.startswith('.git/'):
        return path in {'.git', '.git/HEAD', '.git/index', '.git/packed-refs', '.git/refs', '.git/info', '.git/info/exclude'} or path.startswith('.git/refs/')
    return not _protected(path)


class _Inotify:
    event = struct.Struct('iIII')
    # modify, attrib, close_write, move, create, delete, delete_self, move_self
    mask = 0x00000fce

    def __init__(self, root):
        self.root = root
        self.lib = ctypes.CDLL(None, use_errno=True)
        self.fd = self.lib.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), 'inotify_init1')
        self.dirs = {}
        self.lost = False
        self._add_tree(root)

    def _add_tree(self, path):
        pending = [path]
        while pending:
            directory = pending.pop()
            if _linked_directory(directory):
                continue
            if len(self.dirs) >= 20000:
                self.lost = True
                return
            wd = self.lib.inotify_add_watch(self.fd, os.fsencode(directory), self.mask | 0x02000000)
            if wd < 0:
                self.lost = True
                continue
            self.dirs[wd] = directory
            try:
                with os.scandir(directory) as entries:
                    pending.extend(Path(e.path) for e in entries if e.is_dir(follow_symlinks=False)
                                   and _visible(Path(e.path).relative_to(self.root).as_posix()))
            except OSError:
                self.lost = True

    def read(self):
        paths = set()
        lost, self.lost = self.lost, False
        for _ in range(16):
            try:
                data = os.read(self.fd, 65536)
            except BlockingIOError:
                break
            pos = 0
            while pos < len(data):
                wd, mask, _, size = self.event.unpack_from(data, pos)
                pos += self.event.size
                name = os.fsdecode(data[pos:pos + size].partition(b'\0')[0])
                pos += size
                if mask & 0x4000:  # IN_Q_OVERFLOW
                    lost = True
                directory = self.dirs.get(wd)
                if directory is None:
                    continue
                if mask & 0x8000:  # IN_IGNORED
                    self.dirs.pop(wd, None)
                    continue
                path = directory / name
                rel = path.relative_to(self.root).as_posix()
                if not _visible(rel):
                    continue
                paths.add(rel)
                if mask & 0x40000000 and mask & (0x80 | 0x100):
                    self._add_tree(path)
                if mask & (0x400 | 0x800):
                    lost = True
        else:
            lost = True
        return paths, lost or self.lost

    def close(self):
        os.close(self.fd)


class _WindowsChanges:
    """One overlapped ReadDirectoryChangesW on the project, including descendants."""
    def __init__(self, root):
        from ctypes import wintypes as w
        class Overlapped(ctypes.Structure):
            _fields_ = [('internal', ctypes.c_size_t), ('internal_high', ctypes.c_size_t),
                        ('offset', w.DWORD), ('offset_high', w.DWORD), ('event', w.HANDLE)]
        self.api = ctypes.WinDLL('kernel32', use_last_error=True)
        def bind(name, result, *args):
            fn = getattr(self.api, name)
            fn.argtypes, fn.restype = args, result
            return fn
        handle, pointer, dword = w.HANDLE, ctypes.c_void_p, w.DWORD
        create = bind('CreateFileW', handle, w.LPCWSTR, dword, dword, pointer, dword, dword, handle)
        make_event = bind('CreateEventW', handle, pointer, w.BOOL, w.BOOL, w.LPCWSTR)
        self.reset = bind('ResetEvent', w.BOOL, handle)
        self.release = bind('CloseHandle', w.BOOL, handle)
        self.cancel = bind('CancelIoEx', w.BOOL, handle, pointer)
        self.result = bind('GetOverlappedResult', w.BOOL, handle, pointer, ctypes.POINTER(dword), w.BOOL)
        self.read_changes = bind('ReadDirectoryChangesW', w.BOOL, handle, pointer, dword, w.BOOL,
                                 dword, pointer, pointer, pointer)
        self.handle = create(str(root), 1, 7, None, 3, 0x42000000, None)
        if self.handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        self.overlap = Overlapped()
        self.buffer = ctypes.create_string_buffer(65536)
        self.count = dword()
        self.overlap.event = make_event(None, True, False, None)
        try:
            if not self.overlap.event:
                raise ctypes.WinError(ctypes.get_last_error())
            self._arm()
        except OSError:
            self.close()
            raise

    def _arm(self):
        self.reset(self.overlap.event)
        self.overlap.internal = self.overlap.internal_high = 0
        if not self.read_changes(self.handle, self.buffer, len(self.buffer), True, 0x1f,
                                 None, ctypes.byref(self.overlap), None):
            if ctypes.get_last_error() != 997:  # ERROR_IO_PENDING
                raise ctypes.WinError(ctypes.get_last_error())

    def read(self):
        if not self.result(self.handle, ctypes.byref(self.overlap), ctypes.byref(self.count), False):
            error = ctypes.get_last_error()
            if error == 996:  # ERROR_IO_INCOMPLETE
                return set(), False
            if error != 1022:  # ERROR_NOTIFY_ENUM_DIR
                raise ctypes.WinError(error)
            self._arm()
            return set(), True
        data = bytes(self.buffer[:self.count.value])
        self._arm()
        pos, paths = 0, set()
        while pos + 12 <= len(data):
            offset, _, size = struct.unpack_from('<III', data, pos)
            if size > len(data) - pos - 12 or size % 2:
                return paths, True
            name = data[pos+12:pos+12+size].decode('utf-16-le', 'surrogatepass').replace('\\', '/')
            if _visible(name):
                paths.add(name)
            if offset == 0:
                return paths, False
            if offset < 12 + size:
                return paths, True
            pos += offset
        return paths, True  # zero bytes = lost buffer

    def close(self):
        if self.overlap.event:
            self.cancel(self.handle, ctypes.byref(self.overlap))
            self.result(self.handle, ctypes.byref(self.overlap), ctypes.byref(self.count), True)
            self.release(self.overlap.event)
        self.release(self.handle)


class ProjectWatch:
    """One project-scoped event stream, polled and closed by its owning worker."""
    def __init__(self, root):
        self.paths = set()
        self._stream = None
        try:
            if sys.platform.startswith('linux'):
                self._stream = _Inotify(Path(root))
            elif os.name == 'nt':
                self._stream = _WindowsChanges(Path(root))
        except (AttributeError, OSError):
            pass

    @property
    def available(self):
        return self._stream is not None

    def poll(self):
        self.paths = set()
        if self._stream is None:
            return False, False
        try:
            self.paths, lost = self._stream.read()
            return bool(self.paths), lost
        except OSError:
            self.close()
            return False, True

    def close(self):
        if self._stream is not None:
            self._stream.close()
            self._stream = None
