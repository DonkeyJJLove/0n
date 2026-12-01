"""OS-held profile lock, stale legacy-marker recovery and exact rollback."""
from contextlib import contextmanager
from pathlib import Path
import ctypes as c,json,os,re,tempfile,time


def process_state(pid):
    if os.name!='nt':
        try:os.kill(pid,0);return {'running':True}
        except ProcessLookupError:return {'running':False}
        except PermissionError:raise ValueError('MODEL_LOCK_PID_UNOBSERVABLE')
    from ctypes import wintypes as w
    k=c.WinDLL('kernel32',use_last_error=True)
    k.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];k.OpenProcess.restype=w.HANDLE
    k.CloseHandle.argtypes=[w.HANDLE];k.GetExitCodeProcess.argtypes=[w.HANDLE,c.POINTER(w.DWORD)]
    k.GetProcessTimes.argtypes=[w.HANDLE,*([c.POINTER(c.c_ulonglong)]*4)]
    h=k.OpenProcess(0x1000,False,pid)
    if not h:
        if c.get_last_error()==87:return {'running':False}
        raise ValueError('MODEL_LOCK_PID_UNOBSERVABLE: '+str(c.get_last_error()))
    try:
        code=w.DWORD()
        if not k.GetExitCodeProcess(h,c.byref(code)):raise OSError(c.get_last_error())
        if code.value!=259:return {'running':False}
        values=[c.c_ulonglong()for _ in range(4)]
        if not k.GetProcessTimes(h,*[c.byref(v)for v in values]):raise OSError(c.get_last_error())
        return {'running':True,'start_ticks':str(values[0].value+504911232000000000)}
    finally:k.CloseHandle(h)


def stale_marker(raw):
    if len(raw)>16384:raise ValueError('MODEL_LOCK_INVALID_MARKER')
    try:
        text=raw.decode('utf8');value={'pid':int(text)}if text.isdecimal()else json.loads(text)
        pid=value['pid']
        if type(pid)is not int or not 1<=pid<=0xffffffff:raise ValueError()
    except (ValueError,UnicodeError,KeyError,TypeError):raise ValueError('MODEL_LOCK_INVALID_MARKER')
    state=process_state(pid)
    if state['running']and (not value.get('start_ticks')or value['start_ticks']==state.get('start_ticks')):
        raise ValueError('MODEL_MIGRATION_STILL_RUNNING: pid='+str(pid))
    return {'previous_marker':value,'process_observation':state,'reclaimed_at':time.time()}


@contextmanager
def profile_lock(path,backup,atomic):
    """Keep an exclusive OS handle for the entire transaction.

    Windows deletes the new marker when its last handle closes, including
    forced process termination. A legacy PID marker is recovered only after
    the OS proves absence/exit (or a distinct recorded process birth).
    """
    path=Path(path);backup=Path(backup)
    if os.name=='nt':
        from ctypes import wintypes as w
        k=c.WinDLL('kernel32',use_last_error=True)
        k.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,c.c_void_p,w.DWORD,w.DWORD,w.HANDLE];k.CreateFileW.restype=w.HANDLE
        k.CloseHandle.argtypes=[w.HANDLE];k.GetFileSizeEx.argtypes=[w.HANDLE,c.POINTER(c.c_longlong)]
        k.ReadFile.argtypes=[w.HANDLE,c.c_void_p,w.DWORD,c.POINTER(w.DWORD),c.c_void_p]
        k.WriteFile.argtypes=k.ReadFile.argtypes
        k.SetFilePointerEx.argtypes=[w.HANDLE,c.c_longlong,c.c_void_p,w.DWORD]
        k.SetEndOfFile.argtypes=[w.HANDLE];k.FlushFileBuffers.argtypes=[w.HANDLE]
        k.SetFileInformationByHandle.argtypes=[w.HANDLE,c.c_int,c.c_void_p,w.DWORD]
        flags=0x00200000;access=0x80000000|0x40000000|0x10000
        h=k.CreateFileW(str(path),access,0,None,1,flags|0x04000000,None)
        existing=False
        if h==c.c_void_p(-1).value:
            error=c.get_last_error()
            if error not in (80,183):raise ValueError('MODEL_PROFILE_LOCK_HELD_OR_UNAVAILABLE: '+str(error))
            existing=True;h=k.CreateFileW(str(path),access,0,None,3,flags,None)
            if h==c.c_void_p(-1).value:raise ValueError('MODEL_PROFILE_LOCK_HELD_OR_UNAVAILABLE: '+str(c.get_last_error()))
        recovered=None
        try:
            if existing:
                size=c.c_longlong()
                if not k.GetFileSizeEx(h,c.byref(size))or not 1<=size.value<=16384:raise ValueError('MODEL_LOCK_INVALID_MARKER')
                raw=c.create_string_buffer(size.value);count=w.DWORD()
                if not k.ReadFile(h,raw,len(raw),c.byref(count),None)or count.value!=size.value:raise ValueError('MODEL_LOCK_READ_FAILED')
                recovered=stale_marker(raw.raw)
                atomic(backup/'lock.recovered.json',json.dumps(recovered,indent=2).encode())
                atomic(backup/'lock.before',raw.raw)
                delete=c.c_ubyte(1)
                if not k.SetFileInformationByHandle(h,4,c.byref(delete),1):raise OSError(c.get_last_error())
            record={'schema':'lion.model-profile-lock/v1','pid':os.getpid(),**process_state(os.getpid())}
            raw=json.dumps(record).encode();count=w.DWORD()
            if not k.SetFilePointerEx(h,0,None,0)or not k.SetEndOfFile(h):raise OSError(c.get_last_error())
            if not k.WriteFile(h,raw,len(raw),c.byref(count),None)or count.value!=len(raw):raise OSError(c.get_last_error())
            if not k.FlushFileBuffers(h):raise OSError(c.get_last_error())
            yield recovered
        finally:k.CloseHandle(h)
    else:
        import fcntl
        fd=os.open(path,os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600);owned=False
        try:
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise ValueError('MODEL_PROFILE_LOCK_HELD_OR_UNAVAILABLE')
            raw=os.read(fd,16385);recovered=stale_marker(raw)if raw else None
            if recovered:
                atomic(backup/'lock.recovered.json',json.dumps(recovered).encode());atomic(backup/'lock.before',raw)
            os.lseek(fd,0,0);os.ftruncate(fd,0);os.write(fd,json.dumps({'pid':os.getpid()}).encode());os.fsync(fd);owned=True
            yield recovered
        finally:
            if owned:path.unlink(missing_ok=True)
            os.close(fd)


def profile_path(legacy, path):
    legacy.reject_links(path)
    if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
        raise ValueError('MODEL_PROFILE_LINK_REFUSED')
    return path


def object_path(legacy, backup, digest):
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError('MODEL_PROFILE_INVALID_SHA256')
    return profile_path(legacy, backup.parent / 'objects' / 'sha256' / digest[:2] / digest[2:])


def remember_preimage(legacy, backup, raw):
    digest = legacy.sha(raw)
    path = object_path(legacy, backup, digest)
    if not path.exists():
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                stream.close()
                temporary.unlink(missing_ok=True)
                raise
        try:
            # Publication is atomic. Concurrent profiles writing this digest
            # have identical verified bytes and leave one retained object.
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    if legacy.sha(path.read_bytes()) != digest:
        raise ValueError('MODEL_PROFILE_OBJECT_READBACK_FAILED')
    return digest


def read_preimage(legacy, backup, receipt):
    if Path(receipt['target']).absolute() != legacy.SUPERVISOR.absolute():
        raise ValueError('MODEL_PROFILE_RESTORE_TARGET_CHANGED')
    if 'schema' not in receipt:
        source = profile_path(legacy, backup / 'supervisor.before')
    elif receipt['schema'] == 'lion.model-profile-restore/v2' and receipt.get('object_sha256') == receipt['before_sha256']:
        source = object_path(legacy, backup, receipt['object_sha256'])
    else:
        raise ValueError('MODEL_PROFILE_UNSUPPORTED_RECEIPT')
    raw = source.read_bytes()
    if legacy.sha(raw) != receipt['before_sha256']:
        raise ValueError('MODEL_PROFILE_OBJECT_READBACK_FAILED')
    return raw


def restore_source(legacy, backup, apply=False):
    """Restore only the owner file. Runtime/endpoint readiness needs a separate observation."""
    backup = profile_path(legacy, Path(backup).absolute())
    receipt_path = profile_path(legacy, backup / 'restore.json')
    source = profile_path(legacy, legacy.SUPERVISOR)
    def restore():
        receipt = json.loads(receipt_path.read_bytes())
        raw = read_preimage(legacy, backup, receipt)
        current = source.read_bytes()
        if current == raw:
            status = 'SOURCE_ALREADY_RESTORED'
        elif legacy.sha(current) != receipt['after_sha256']:
            raise ValueError('MODEL_CONCURRENT_SOURCE_CHANGE')
        elif apply:
            legacy.atomic_write(source, raw)
            if source.read_bytes() != raw:
                raise RuntimeError('MODEL_SOURCE_ROLLBACK_FAILED')
            status = 'SOURCE_RESTORED'
        else:
            status = 'SOURCE_RESTORE_PLANNED'
        return {'status': status, 'source_sha256': legacy.sha(source.read_bytes()), 'runtime_state': 'UNCONFIRMED'}
    if not apply:
        return restore()
    lock = profile_path(legacy, source.with_name(source.name + '.r16_7_9.lock'))
    with profile_lock(lock, backup, legacy.atomic_write):
        result = restore()
        legacy.atomic_write(backup / 'source-restore-result.json', json.dumps(result, indent=2).encode())
        return result


def source_transaction(legacy,before,after,backup,action,progress):
    path=legacy.SUPERVISOR;backup=Path(backup);legacy.reject_links(path);legacy.reject_links(backup)
    lock=path.with_name(path.name+'.r16_7_9.lock');legacy.reject_links(lock)
    backup.mkdir(mode=0o700,parents=True,exist_ok=False)
    progress('ACQUIRE_PROFILE_LOCK')
    with profile_lock(lock,backup,legacy.atomic_write)as recovered:
        preimage=path.read_bytes()
        if preimage not in (before,after):raise ValueError('MODEL_SUPERVISOR_SOURCE_CHANGED')
        digest = remember_preimage(legacy, backup, preimage)
        receipt = {'schema': 'lion.model-profile-restore/v2', 'target': str(path), 'before_sha256': digest,
                   'after_sha256': legacy.sha(after), 'object_sha256': digest,
                   'runtime_rollback': 'EXPLICIT_RECONCILIATION;NO_BLIND_RESTART', 'recovered_legacy_lock': recovered}
        legacy.atomic_write(backup/'restore.json', json.dumps(receipt, indent=2).encode())
        stored = json.loads((backup/'restore.json').read_bytes())
        if stored != receipt or read_preimage(legacy, backup, stored) != preimage:
            raise ValueError('MODEL_PROFILE_RECEIPT_READBACK_FAILED')
        changed=preimage!=after
        wrote_source = False
        try:
            if path.read_bytes() != preimage:raise ValueError('MODEL_CONCURRENT_SOURCE_CHANGE')
            if changed:
                legacy.atomic_write(path,after)
                wrote_source = True
            if path.read_bytes()!=after:raise ValueError('MODEL_SOURCE_READBACK_FAILED')
            progress('SUPERVISOR_SOURCE_READY')
            result=action();legacy.atomic_write(backup/'result.json',json.dumps(result,indent=2).encode())
            return result
        except BaseException as exc:
            failure = {'error_type':type(exc).__name__, 'reason':str(exc),
                       'runtime_state':'UNCONFIRMED;NO_BLIND_RESTART'}
            try:
                if wrote_source:
                    if path.read_bytes() != after:
                        raise RuntimeError('MODEL_CONCURRENT_SOURCE_CHANGE; preserve backup') from exc
                    legacy.atomic_write(path,preimage)
                    if path.read_bytes() != preimage:
                        raise RuntimeError('MODEL_SOURCE_ROLLBACK_FAILED') from exc
            finally:
                # A failed log volume must not prevent restoration of the owner file.
                legacy.atomic_write(backup/'failure.json', json.dumps(failure,indent=2).encode())
            raise
