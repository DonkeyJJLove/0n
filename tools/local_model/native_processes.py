import os
def processes():
    """Read native process identity without WMI, process control or secrets output."""
    if os.name != 'nt':
        return []
    import ctypes as c
    from ctypes import wintypes as w
    class Entry(c.Structure):
        _fields_ = [('size',w.DWORD),('usage',w.DWORD),('pid',w.DWORD),('heap',c.c_size_t),
                    ('module',w.DWORD),('threads',w.DWORD),('parent',w.DWORD),('priority',w.LONG),
                    ('flags',w.DWORD),('name',w.WCHAR*260)]
    class Unicode(c.Structure):
        _fields_ = [('length',w.USHORT),('maximum',w.USHORT),('buffer',c.c_void_p)]
    kernel=c.WinDLL('kernel32',use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes=[w.DWORD,w.DWORD];kernel.CreateToolhelp32Snapshot.restype=w.HANDLE
    kernel.Process32FirstW.argtypes=[w.HANDLE,c.POINTER(Entry)];kernel.Process32FirstW.restype=w.BOOL
    kernel.Process32NextW.argtypes=[w.HANDLE,c.POINTER(Entry)];kernel.Process32NextW.restype=w.BOOL
    kernel.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];kernel.OpenProcess.restype=w.HANDLE
    kernel.CloseHandle.argtypes=[w.HANDLE];kernel.CloseHandle.restype=w.BOOL
    kernel.QueryFullProcessImageNameW.argtypes=[w.HANDLE,w.DWORD,w.LPWSTR,c.POINTER(w.DWORD)]
    kernel.QueryFullProcessImageNameW.restype=w.BOOL
    query=c.WinDLL('ntdll').NtQueryInformationProcess
    query.argtypes=[w.HANDLE,w.ULONG,c.c_void_p,w.ULONG,c.POINTER(w.ULONG)];query.restype=w.LONG
    snapshot=kernel.CreateToolhelp32Snapshot(2,0)
    if snapshot==c.c_void_p(-1).value:
        raise ValueError('STUDIO_PROCESS_QUERY_FAILED: snapshot')
    result=[]
    try:
        entry=Entry();entry.size=c.sizeof(entry)
        present=kernel.Process32FirstW(snapshot,c.byref(entry))
        if not present:
            raise ValueError('STUDIO_PROCESS_QUERY_FAILED: first entry')
        while present:
            if entry.pid!=os.getpid() and entry.name.casefold() in {'llama-server.exe','powershell.exe','pwsh.exe'}:
                handle=kernel.OpenProcess(0x1000,False,entry.pid)
                if handle:
                    try:
                        image=c.create_unicode_buffer(32768);size=w.DWORD(len(image))
                        executable=image.value if kernel.QueryFullProcessImageNameW(handle,0,image,c.byref(size)) else ''
                        needed=w.ULONG();query(handle,60,None,0,c.byref(needed));command=''
                        if c.sizeof(Unicode)<=needed.value<=1024*1024:
                            buffer=c.create_string_buffer(needed.value)
                            if query(handle,60,buffer,len(buffer),c.byref(needed))>=0:
                                value=c.cast(buffer,c.POINTER(Unicode)).contents
                                lower=c.addressof(buffer);upper=lower+len(buffer)
                                if value.buffer and value.length%2==0 and lower<=value.buffer and value.buffer+value.length<=upper:
                                    command=c.wstring_at(value.buffer,value.length//2)
                        result.append({'pid':int(entry.pid),'executable':executable,'command_line':command})
                    finally:
                        kernel.CloseHandle(handle)
            present=kernel.Process32NextW(snapshot,c.byref(entry))
        if c.get_last_error()!=18:
            raise ValueError('STUDIO_PROCESS_QUERY_FAILED: enumeration')
    finally:
        kernel.CloseHandle(snapshot)
    return result

def process_identity(pid):
    """Owner token and birth time, observed on one native process handle."""
    import ctypes as c
    from ctypes import wintypes as w
    k=c.WinDLL('kernel32',use_last_error=True);a=c.WinDLL('advapi32',use_last_error=True)
    k.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];k.OpenProcess.restype=w.HANDLE
    k.CloseHandle.argtypes=[w.HANDLE];k.LocalFree.argtypes=[c.c_void_p]
    k.GetProcessTimes.argtypes=[w.HANDLE,*([c.POINTER(c.c_ulonglong)]*4)]
    a.OpenProcessToken.argtypes=[w.HANDLE,w.DWORD,c.POINTER(w.HANDLE)]
    a.GetTokenInformation.argtypes=[w.HANDLE,c.c_uint,c.c_void_p,w.DWORD,c.POINTER(w.DWORD)]
    a.ConvertSidToStringSidW.argtypes=[c.c_void_p,c.POINTER(c.c_void_p)]
    handle=k.OpenProcess(0x1000,False,pid)
    if not handle:raise ValueError('MODEL_PROCESS_IDENTITY_UNAVAILABLE')
    token=w.HANDLE();string=c.c_void_p()
    try:
        times=[c.c_ulonglong()for _ in range(4)]
        if not k.GetProcessTimes(handle,*[c.byref(x)for x in times]):raise OSError(c.get_last_error())
        if not a.OpenProcessToken(handle,8,c.byref(token)):raise OSError(c.get_last_error())
        needed=w.DWORD();a.GetTokenInformation(token,1,None,0,c.byref(needed))
        if not 1<=needed.value<=65536:raise ValueError('MODEL_TOKEN_UNAVAILABLE')
        buf=c.create_string_buffer(needed.value)
        if not a.GetTokenInformation(token,1,buf,len(buf),c.byref(needed)):raise OSError(c.get_last_error())
        sid=c.cast(buf,c.POINTER(c.c_void_p)).contents.value
        if not a.ConvertSidToStringSidW(sid,c.byref(string)):raise OSError(c.get_last_error())
        return {'owner_sid':c.wstring_at(string),'start_ticks':str(times[0].value+504911232000000000)}
    finally:
        if string:k.LocalFree(string)
        if token:k.CloseHandle(token)
        k.CloseHandle(handle)

def _tcp_rows(table_class):
    """IPv4 listener owner, with no CIM/WMI dependency."""
    import ctypes as c
    from ctypes import wintypes as w
    api=c.WinDLL('iphlpapi').GetExtendedTcpTable
    api.argtypes=[c.c_void_p,c.POINTER(w.DWORD),w.BOOL,w.ULONG,c.c_int,w.ULONG]
    size=w.DWORD();code=api(None,c.byref(size),False,2,table_class,0)
    if code not in (0,122) or not 4<=size.value<=16*1024*1024:raise ValueError('MODEL_LISTENER_QUERY_FAILED')
    for _ in range(3):
        buf=c.create_string_buffer(size.value);code=api(buf,c.byref(size),False,2,table_class,0)
        if code!=122:break
    if code:raise ValueError('MODEL_LISTENER_QUERY_FAILED')
    count=c.cast(buf,c.POINTER(w.DWORD)).contents.value
    if 4+count*24>len(buf):raise ValueError('MODEL_LISTENER_QUERY_INVALID')
    return [list(c.cast(c.byref(buf,4+i*24),c.POINTER(w.DWORD*6)).contents)for i in range(count)]

def listener_pids(port):
    # TCP_TABLE_OWNER_PID_LISTENER already restricts rows to listeners.
    import socket
    return sorted({row[5]for row in _tcp_rows(3)if socket.ntohs(row[2]&65535)==port})

def listener_pid(port):
    pids=listener_pids(port)
    if len(pids)>1:raise ValueError('MODEL_MULTIPLE_LISTENERS')
    return next(iter(pids),None)

def active_connections(port,pids):
    import socket
    return [row for row in _tcp_rows(4)if row[5]in pids and socket.ntohs(row[2]&65535)==port and row[4]]

