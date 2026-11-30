"""Operate one explicitly bound interactive Windows Task Scheduler registration."""
from __future__ import annotations

import ctypes
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import time

_BINDING = Path('runtime/studio-owner-r111/tray-task.json')
_STATUS = _BINDING.with_name('status.json')
_DIGEST = re.compile(r'[a-f0-9]{64}')

# The command is constant. Paths and task identifiers are read as JSON data on
# stdin. Scheduler RunEx selects the tray session. Shutdown uses Studio IPC.
_POWERSHELL = r'''
$ErrorActionPreference='Stop'
[Console]::InputEncoding=New-Object Text.UTF8Encoding($false)
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$q=[Console]::In.ReadToEnd() | ConvertFrom-Json
function HashText([string]$value){
 $h=[Security.Cryptography.SHA256]::Create()
 try{return [BitConverter]::ToString($h.ComputeHash([Text.Encoding]::UTF8.GetBytes($value))).Replace('-','').ToLowerInvariant()}finally{$h.Dispose()}
}
function Born([int]$number){
 $p=Get-Process -Id $number -ErrorAction SilentlyContinue
 if($null -eq $p){return ''}
 try {return 'win-filetime:'+$p.StartTime.ToUniversalTime().ToFileTimeUtc().ToString()}finally{$p.Dispose()}
}
function Proc([int]$number){
 $p=Get-CimInstance Win32_Process -Filter ('ProcessId='+$number)
 if($null -eq $p){return $null}
 $who=Invoke-CimMethod -InputObject $p -MethodName GetOwnerSid
 if($who.ReturnValue -ne 0){throw 'OWNER_UNKNOWN'}
 return [ordered]@{pid=[int]$p.ProcessId;parent=[int]$p.ParentProcessId;session=[int]$p.SessionId;owner=$who.Sid;exe=$p.ExecutablePath;command=$p.CommandLine;birth=(Born $number)}
}
try {
 $svc=New-Object -ComObject 'Schedule.Service';$svc.Connect()
 $folder=$svc.GetFolder($q.folder);$task=$folder.GetTask($q.name)
 $def=$task.Definition;$principal=$def.Principal
 $sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
 $account=[string]$principal.UserId
 if($account -notmatch '^S-1-'){$account=(New-Object Security.Principal.NTAccount($account)).Translate([Security.Principal.SecurityIdentifier]).Value}
 $session=[Diagnostics.Process]::GetCurrentProcess().SessionId
 $actions=@($def.Actions | ForEach-Object {[ordered]@{kind=[int]$_.Type;exe=$_.Path;args=$_.Arguments;cwd=$_.WorkingDirectory}})
 $running=$task.GetInstances(0)
 $instances=@(for($i=1;$i -le $running.Count;$i++){$running.Item($i)})
 $instanceRows=@($instances | ForEach-Object {[ordered]@{id=[string]$_.InstanceGuid;engine=[int]$_.EnginePID;path=[string]$_.Path}})
 $port=[int]$q.port
 $ports=@(Get-CimInstance -Namespace root/StandardCimv2 -ClassName MSFT_NetTCPConnection -Filter ('State=2 AND LocalPort='+$port) | ForEach-Object {[ordered]@{address=$_.LocalAddress;pid=[int]$_.OwningProcess}})
 $chain=@();$ownerBirth='';$childBirth='';$schedulerPid=0;$schedulerBirth=''
 $fileProof=@(foreach($name in @($q.binding,$q.exe,$q.script)) { (Get-FileHash -LiteralPath $name -Algorithm SHA256).Hash.ToLowerInvariant() })
 $recordData=$null
 if(Test-Path -LiteralPath $q.record -PathType Leaf){
   if((Get-Item -LiteralPath $q.record).Length -gt 32768){throw 'OWNER_RECORD_INVALID'}
   $r=Get-Content -Raw -Encoding UTF8 -LiteralPath $q.record|ConvertFrom-Json
   $recordData=[ordered]@{schema=$r.schema;state=$r.state;owner_pid=$r.owner_pid;owner_generation=$r.owner_generation;child_pid=$r.child_pid;child_generation=$r.child_generation;command=$r.command}
 }
 if($recordData.owner_pid -and $recordData.child_pid){
   $ownerBirth=Born ([int]$recordData.owner_pid);$childBirth=Born ([int]$recordData.child_pid)
   if([int]$task.State -eq 4 -and $instanceRows.Count -le 1 -and $ports.Count -eq 1 -and $ports[0].address -eq '127.0.0.1'){
     $scheduler=Get-CimInstance Win32_Service -Filter "Name='Schedule'"
     if($scheduler.State -eq 'Running'){
       $schedulerPid=[int]$scheduler.ProcessId
       $serviceProcess=Get-CimInstance Win32_Process -Filter ('ProcessId='+$schedulerPid)
       if($serviceProcess.SessionId -eq 0 -and $null -ne $serviceProcess.CreationDate){
         # WMI's microsecond precision is sufficient only as an upper bound
         # for the ancestor. Both application generations still use FILETIME.
         $upper=$serviceProcess.CreationDate.ToUniversalTime().ToFileTimeUtc()+9
         $schedulerBirth='win-filetime:'+$upper.ToString()
       }
     }
     $cursor=$ports[0].pid;$seen=@{}
     for($i=0;$i -lt 16 -and $cursor -gt 0 -and -not $seen.ContainsKey($cursor);$i++){
       $seen[$cursor]=$true;$p=Proc $cursor;if($null -eq $p){break};$chain+=@($p)
       if($p.owner -ne $sid -or $p.session -ne $session -or $cursor -eq [int]$recordData.owner_pid){break}
       $cursor=$p.parent
     }
   }
 }
 $state=[ordered]@{task=[string]$task.Path;state=[int]$task.State;enabled=[bool]$task.Enabled;xml=(HashText $task.Xml);restart=[int]$def.Settings.RestartCount;triggers=@($def.Triggers | ForEach-Object {[int]$_.Type});
    file_proof=$fileProof;record=$recordData;scheduler_pid=$schedulerPid;scheduler_birth=$schedulerBirth;actions=$actions;principal=$account;sid=$sid;logon=[int]$principal.LogonType;level=[int]$principal.RunLevel;multiple=[int]$def.Settings.MultipleInstances;
    session=$session;instances=$instanceRows;ports=$ports;chain=$chain;owner_birth=$ownerBirth;child_birth=$childBirth}
 $stamp=HashText (ConvertTo-Json -InputObject $state -Compress -Depth 10)
 if($q.action -ne 'inspect'){
   if($q.stamp -cne $stamp){throw 'SCHEDULED_GENERATION_CHANGED'}
   if($q.action -eq 'start' -and $task.State -eq 3 -and !$ports.Count -and !$instances.Count){
     $null=$task.RunEx($null,4,$session,$null)
   }else{throw 'SCHEDULED_GENERATION_CHANGED'}
 }
 [ordered]@{ok=$true;stamp=$stamp;snapshot=$state} | ConvertTo-Json -Depth 12 -Compress
} catch {
 $e=$_.Exception;while($e.InnerException){$e=$e.InnerException};$code=if(($e.HResult -band 0xffff) -eq 5){'SCHEDULED_PERMISSION_DENIED'}else{'SCHEDULED_STATE_UNAVAILABLE'}
 [ordered]@{ok=$false;reason=$code}|ConvertTo-Json -Compress
}
'''


def _view(state, reason='', *, can_start=False, can_stop=False, can_open=False, pid=None, **internal):
    return dict(state=state, owner='SCHEDULED', reason=reason, can_start=can_start, can_stop=can_stop,
                can_open=can_open, pid=pid, **internal)


def _path(path):
    from .runtime_bootstrap import _path as checked
    if not path.is_absolute():
        raise ValueError('SCHEDULED_PATH_INVALID')
    return checked(str(path), path, path)


def _digest(path):
    with _path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def _bounded(path):
    if not _path(path).is_file() or path.stat().st_size > 32768:
        raise ValueError('SCHEDULED_RECORD_INVALID')
    return json.loads(path.read_bytes().decode('utf-8-sig'))


def _binding(workspace):
    from .runtime_bootstrap import _file_owner_identity, current_identity
    file=workspace/_BINDING
    if _file_owner_identity(_path(file)) != current_identity():
        raise ValueError('SCHEDULED_BINDING_OWNER_MISMATCH')
    value=_bounded(file)
    fields={'schema','task_path','interpreter','interpreter_sha256','supervisor_sha256','registration_sha256','port'}
    if not isinstance(value,dict) or set(value)!=fields or value['schema']!='lion.studio-tray-scheduled-owner/v1':
        raise ValueError('SCHEDULED_BINDING_INVALID')
    name=value['task_path']
    if not isinstance(name,str) or not name.startswith('\\') or len(name)>250 or any(
            part in ('','.','..') or re.search(r'[\x00-\x1f/:*?"<>|]',part) for part in name[1:].split('\\')):
        raise ValueError('SCHEDULED_BINDING_INVALID')
    if type(value['port']) is not int or not 1<=value['port']<=65535 or any(
            not isinstance(value[k],str) or not _DIGEST.fullmatch(value[k]) for k in fields if k.endswith('sha256')):
        raise ValueError('SCHEDULED_BINDING_INVALID')
    return value


def _native(request):
    buf=ctypes.create_unicode_buffer(32768)
    length=ctypes.windll.kernel32.GetSystemDirectoryW(buf,len(buf))
    if not 0<length<len(buf):
        raise OSError('SCHEDULED_NATIVE_UNAVAILABLE')
    exe=Path(buf.value)/'WindowsPowerShell/v1.0/powershell.exe'
    proc=subprocess.run([str(exe),'-NoLogo','-NoProfile','-NonInteractive','-Command',_POWERSHELL],
                        input=json.dumps(request).encode('ascii'),capture_output=True,timeout=15,
                        creationflags=subprocess.CREATE_NO_WINDOW,shell=False)
    if proc.returncode or len(proc.stdout)>256*1024:
        raise OSError('SCHEDULED_NATIVE_UNAVAILABLE')
    result=json.loads(proc.stdout.decode('utf-8-sig'))
    if result.get('ok') is not True:
        raise OSError('SCHEDULED_PERMISSION_DENIED' if result.get('reason')=='SCHEDULED_PERMISSION_DENIED' else 'SCHEDULED_STATE_UNAVAILABLE')
    return result


def _argv(text):
    from ctypes import wintypes as w
    count=ctypes.c_int();fn=ctypes.windll.shell32.CommandLineToArgvW
    fn.argtypes=[w.LPCWSTR,ctypes.POINTER(ctypes.c_int)];fn.restype=ctypes.POINTER(w.LPWSTR)
    free=ctypes.windll.kernel32.LocalFree;free.argtypes=[w.HLOCAL];free.restype=w.HLOCAL
    ptr=fn(text,ctypes.byref(count))
    if not ptr:raise ValueError('SCHEDULED_COMMAND_INVALID')
    try:return list(ptr[:count.value])
    finally:free(ptr)


def _http_matches(root,workspace,port):
    connection=http.client.HTTPConnection('127.0.0.1',port,timeout=2)
    try:
        connection.request('GET','/api/registry/workspace')
        response=connection.getresponse();raw=response.read(65537)
        if response.status!=200 or len(raw)>65536:return False
        data=json.loads(raw)
        return (data.get('schema')=='lion.studio-workspace/v1' and Path(data['root'])==root
                and Path(data['database'])==workspace/'studio.sqlite3')
    except (KeyError,TypeError,ValueError,OSError,http.client.HTTPException):return False
    finally:connection.close()


def _generation(*values):
    return hashlib.sha256(json.dumps(values,separators=(',',':'),ensure_ascii=True).encode('ascii')).hexdigest()


def _valid_birth(value):
    match=re.fullmatch(r'win-filetime:([1-9][0-9]{0,19})',value or '')
    return int(match.group(1)) if match else 0


def _classify(cfg, request, reply, root, workspace, *, parse=_argv, serve=_http_matches):
    s=reply['snapshot']; port=cfg['port']; action=s['actions'][0] if len(s['actions'])==1 else {}
    exe=Path(cfg['interpreter']);script=Path(request['script']);childexe=root/'.venv/Scripts/python.exe'
    if (s['task']!=cfg['task_path'] or s['xml']!=cfg['registration_sha256'] or not s['enabled']
            or s['file_proof']!=[request['binding_sha'],cfg['interpreter_sha256'],cfg['supervisor_sha256']]
            or s['restart']!=0 or s['triggers']!=[9] or s['logon']!=3 or s['level']!=0 or s['multiple']!=2 or s['session']<=0 or s['principal']!=s['sid']
            or action.get('kind')!=0 or Path(action['exe'])!=exe or Path(action['cwd'])!=root
            or parse('owner '+action['args'])!=['owner','-B',str(script),'--target',str(root)]):
        return _view('UNVERIFIED','SCHEDULED_REGISTRATION_MISMATCH')
    record=s['record'] or {}; own=record.get('owner_pid');child=record.get('child_pid')
    owner_live=bool(_valid_birth(record.get('owner_generation')) and record['owner_generation']==s['owner_birth'])
    child_live=bool(_valid_birth(record.get('child_generation')) and record['child_generation']==s['child_birth'])
    base=[s['task'],s['xml'],s['sid'],s['session'],str(root),str(workspace),port]
    if s['state']==3 and not s['instances'] and not owner_live and not child_live:
        return _view('STOPPED','PORT_OCCUPIED' if s['ports'] else '',can_start=not s['ports'],generation=_generation(*base,'stopped'))
    if s['state']==2 or (s['state']==4 and not s['ports']):
        return _view('STARTING','SCHEDULED_WAITING_FOR_LISTENER')
    if s['state']!=4 or len(s['instances'])>1 or len(s['ports'])!=1 or s['ports'][0]['address']!='127.0.0.1':
        return _view('UNVERIFIED','SCHEDULED_INSTANCE_UNPROVEN')
    chain=s['chain'];ids=[row['pid'] for row in chain];births=[_valid_birth(row['birth']) for row in chain]
    command=[str(childexe),'-B','-u',str(root/'run_studio.py'),'--no-browser']
    if (record.get('schema')!='lion.studio-process-owner/v2' or record.get('state')!='RUNNING'
            or not owner_live or not child_live or own==child or record.get('command')!=command
            or not ids or ids[0]!=s['ports'][0]['pid'] or ids[-1]!=own or child not in ids[:-1]
            or chain[-1]['birth']!=s['owner_birth'] or chain[ids.index(child)]['birth']!=s['child_birth']
            or len(set(ids))!=len(ids) or not all(births) or any(a<b for a,b in zip(births,births[1:]))
            or any(row['session']!=s['session'] or row['owner']!=s['sid'] for row in chain)
            or any(row['parent']!=parent['pid'] for row,parent in zip(chain,chain[1:]))):
        return _view('UNVERIFIED','SCHEDULED_PROCESS_BINDING_MISMATCH')
    supervisor=chain[-1];studio=chain[ids.index(child)];listener=chain[0]
    scheduler_birth=_valid_birth(s['scheduler_birth'])
    if (not scheduler_birth or supervisor['parent']!=s['scheduler_pid'] or scheduler_birth>=births[-1]
            or Path(supervisor['exe'])!=exe or parse(supervisor['command'])!=[str(exe),'-B',str(script),'--target',str(root)]
            or Path(studio['exe'])!=childexe or parse(studio['command'])!=command
            or Path(listener['exe']).name.lower()!='python.exe' or parse(listener['command'])[1:]!=command[1:]
            or s['instances'] and (s['instances'][0]['path']!=s['task'] or s['instances'][0]['engine'] not in (own,s['scheduler_pid']))):
        return _view('UNVERIFIED','SCHEDULED_PROCESS_BINDING_MISMATCH')
    if not serve(root,workspace,port):return _view('UNVERIFIED','SCHEDULED_HTTP_IDENTITY_MISMATCH')
    gen=_generation(*base,own,record['owner_generation'],child,record['child_generation'],ids[0],births[0])
    return _view('RUNNING','SCHEDULED_COOPERATIVE_STOP_UNAVAILABLE',can_open=True,pid=ids[0],generation=gen,
                 processes=list(zip(ids,births)))


def _inspect(root,workspace,port):
    if os.name!='nt' or not os.path.lexists(workspace/_BINDING):
        return None,None,None
    try:
        cfg=_binding(workspace)
        if port!=cfg['port'] or workspace!=root/'workspace':return None,None,None
        _path(root);_path(workspace)
        if os.path.lexists(workspace/_STATUS):_path(workspace/_STATUS)
        exe=_path(Path(cfg['interpreter']))
        if exe.name.casefold()!='pythonw.exe':raise ValueError('SCHEDULED_INTERPRETER_INVALID')
        script=_path(Path(os.environ['LOCALAPPDATA'])/'LION/studio-owner/r111/studio_owner.py')
        folder,_,name=cfg['task_path'].rpartition('\\')
        request={'action':'inspect','folder':folder or '\\','name':name,'port':port,'exe':str(exe),'script':str(script),
                 'binding':str(workspace/_BINDING),'binding_sha':_digest(workspace/_BINDING),'record':str(workspace/_STATUS)}
        reply=_native(request)
        view=_classify(cfg,request,reply,root,workspace)
        if view['state']=='RUNNING':
            view=_bind_direct(view,_scope(root,workspace,port).direct_instance())
        return view,request,reply['stamp']
    except (OSError,ValueError,TypeError,KeyError,IndexError,subprocess.TimeoutExpired) as error:
        reason='SCHEDULED_PERMISSION_DENIED' if str(error)=='SCHEDULED_PERMISSION_DENIED' else 'SCHEDULED_STATE_UNAVAILABLE'
        return _view('UNVERIFIED',reason),None,None


def _scope(root,workspace,port):
    from .studio_lifecycle import Scope
    return Scope(root,workspace,port)


def _bind_direct(view,direct):
    if not direct or direct['pid']!=view['pid'] or not direct.get('generation'):
        return view
    generation=_generation(view['generation'],direct['generation'])
    if direct['state']=='STOPPING':
        return {**view,'state':'STOPPING','can_open':False,'reason':'COOPERATIVE_CLOSE_REQUESTED','generation':generation}
    if direct['state']!='RUNNING' or not direct['can_stop']:
        return view
    return {**view,'reason':'SCHEDULED_AND_STUDIO_INSTANCE_VERIFIED','can_stop':True,
            'generation':generation,'studio_generation':direct['generation']}


def _old_processes_gone(processes):
    from .studio_process_identity import process_identity
    for pid,birth in processes:
        try:
            if process_identity(pid)['birth']==birth:return False
        except (FileNotFoundError,ProcessLookupError):
            continue
        except OSError as error:
            if getattr(error,'winerror',None) not in (87,1168):return False
    return True


def inspect_task(root,workspace,port):
    return _inspect(Path(root),Path(workspace),port)[0]


def operate_task(root,workspace,port,action,expected):
    """Recheck the registration/generation and observe the effect before returning."""
    if action not in ('start','stop') or not isinstance(expected,dict):raise ValueError('SCHEDULED_INVALID_ACTION')
    root,workspace=Path(root),Path(workspace)
    fresh,request,stamp=_inspect(root,workspace,port)
    if (not fresh or not fresh.get('can_'+action) or not expected.get('generation') or fresh['generation']!=expected['generation']
            or not expected.get('can_'+action) or expected.get('owner')!='SCHEDULED'):
        raise ValueError('SCHEDULED_TARGET_CHANGED')
    if action=='start':
        try:_native({**request,'action':'start','stamp':stamp})
        except subprocess.TimeoutExpired as error:raise OSError('SCHEDULED_START_OUTCOME_UNKNOWN') from error
    else:
        # The bound supervisor exits cleanly when Studio exits with code zero.
        # Only a server with this exact generation can consume the cooperative request.
        scope=_scope(root,workspace,port)
        scope.request_cooperative_close(fresh['pid'],fresh['studio_generation'])
    deadline=time.monotonic()+35
    while time.monotonic()<deadline:
        current=inspect_task(root,workspace,port) or {}
        if action=='start' and current.get('state')=='RUNNING' and current.get('can_open'):return
        if action=='stop':
            if current.get('state')=='RUNNING' and current.get('generation')!=fresh['generation']:
                raise ValueError('SCHEDULED_INSTANCE_CHANGED_DURING_STOP')
            if (current.get('state')=='STOPPED' and current.get('can_start')
                    and scope.read('closed').get('generation')==fresh['studio_generation']
                    and _old_processes_gone(fresh['processes'])):return
        time.sleep(.4)
    raise ValueError('SCHEDULED_EFFECT_NOT_CONFIRMED')
