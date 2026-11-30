"""Pinned owner launch plan for the existing ai_platform model supervisor.

Default invocation is read-only. -Apply changes one pinned supervisor and
restarts only its exact, idle model process. It never starts the full fleet.
"""
from __future__ import annotations
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen
from uuid import uuid4

# A direct script invocation also works from a source checkout.
_location = Path(__file__).resolve()
for _project in (_location.parent, _location.parents[2]):
    _source = _project / "src"
    if (_source / "lion_studio" / "deployment_bindings.py").is_file():
        if str(_source) not in sys.path:
            sys.path.insert(0, str(_source))
        break
from lion_studio.deployment_bindings import binding

OWNER_SID=binding("owner_sid")
SUPERVISOR=(Path.home() / 'PycharmProjects/ai_platform/tools/lion_control_plane_supervisor_windows.ps1')
MODEL_ROOT=(Path.home() / 'Documents/Codex/2026-09-10/napraw/outputs/moon-native')
MODEL_EXE=MODEL_ROOT/'runtime/llama-b10809-vulkan/llama-server.exe'
MODEL_DLL=MODEL_EXE.parent/'llama-server-impl.dll'
MODEL_FILE=MODEL_ROOT/'models/gpt-oss-20b-MXFP4.gguf'
BEFORE_SHA='c26d57ba89de11bd2c8b010bc91643012614483e74322d10624bae5803ba3447'
PINNED_ARTIFACTS={str(MODEL_EXE):'cb29f66008d4d73cce17cab2c2569ab318eb244b0b2ca2a15024b44d90dfcd3f',
    str(MODEL_DLL):'5db481a019e574d3bc99d8e32ed5005bbd56771ebec69883b37733fff6c48f3d',
    str(MODEL_FILE):'27cd6c432c7672cb812a92f611cf3ba7bbc35928262bb1e1253ff4ee6ae35901'}

def sha(raw):return hashlib.sha256(raw).hexdigest()
def file_sha(path):
    value=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for raw in iter(lambda:stream.read(1024*1024),b''):value.update(raw)
    return value.hexdigest()

def baseline():
    value=json.loads((Path(__file__).parent/'supervisor_before.json').read_text(encoding='utf-8'))
    raw=value['content'].encode('utf-8')
    if value['sha256']!=BEFORE_SHA or sha(raw)!=BEFORE_SHA:raise ValueError('LOCAL_MODEL_BASELINE_INTEGRITY')
    return raw

def patched_source(raw):
    if sha(raw)!=BEFORE_SHA:raise ValueError('LOCAL_MODEL_SUPERVISOR_SOURCE_CHANGED')
    text=raw.decode('utf-8')
    def replace(old,new):
        nonlocal text
        if text.count(old)!=1:raise ValueError('LOCAL_MODEL_PATCH_ANCHOR')
        text=text.replace(old,new,1)
    replace('    [switch]$Once,\r\n', '    [switch]$Once,\r\n    [switch]$ModelOnly,\r\n    [ValidateSet(4096,8192)][int]$ModelContextSize = 8192,\r\n    [ValidateSet(-1,0,256)][int]$ModelReasoningBudget = -1,\r\n')
    replace("'-c','4096'", "'-c',[string]$ModelContextSize")
    replace("'--reasoning-budget','0'", "'--reasoning-budget',[string]$ModelReasoningBudget,'--reasoning-effort','medium'")
    replace("        try { $null=Invoke-RestMethod -Uri ($ModelUrl + '/v1/models') -TimeoutSec 5 } catch { throw 'MODEL_8772_UNHEALTHY' }\r\n",
        "        $null=Read-ModelProfile $p\r\n")
    replace('function Ensure-Model {\r\n', """function Read-ModelProfile($Process) {
    $owner=Invoke-CimMethod -InputObject $Process -MethodName GetOwnerSid
    if ($owner.ReturnValue -ne 0 -or $owner.Sid -ne '__BOUND_OWNER_SID__') { throw 'MODEL_PROFILE_OWNER_REQUIRED' }
    $line=[string]$Process.CommandLine
    if ($line -notmatch ('(?:^|\\s)-c\\s+'+[regex]::Escape([string]$ModelContextSize)+'(?:\\s|$)') -or
        $line -notmatch ('(?:^|\\s)--reasoning-budget\\s+'+[regex]::Escape([string]$ModelReasoningBudget)+'(?:\\s|$)') -or
        $line -notmatch '(?:^|\\s)--reasoning-effort\\s+medium(?:\\s|$)') { throw 'MODEL_PROFILE_RESTART_REQUIRED' }
    $models=Invoke-RestMethod -Uri ($ModelUrl + '/v1/models') -TimeoutSec 5
    $matches=@($models.data | Where-Object { $_.id -eq $ModelFile -and [int]$_.meta.n_ctx -eq $ModelContextSize })
    if ($matches.Count -ne 1) { throw 'MODEL_PROFILE_READBACK_MISMATCH' }
    return [ordered]@{schema='lion.local-model-profile-observation/v1';pid=[int]$Process.ProcessId;
        model=$ModelFile;context_tokens=$ModelContextSize;reasoning_budget=$ModelReasoningBudget;reasoning_effort='medium';
        profile='R16_7_9_LOCAL';qualification='PROCESS_ARGUMENTS_AND_MODEL_ENDPOINT;NOT_INFERENCE_QUALITY'}
}
function Ensure-Model {
""".replace('\n','\r\n'))
    replace('    return [int]$proc.Id\r\n}\r\nfunction Current-MatProcesses',
        '    $null=Read-ModelProfile (Get-CimInstance Win32_Process -Filter (\'ProcessId=\'+$proc.Id))\r\n    return [int]$proc.Id\r\n}\r\nfunction Current-MatProcesses')
    replace('if ($Once) {\r\n', """# ModelOnly is a separate explicit owner action; no panel, WSL or material fleet.
if ($ModelOnly) {
    if ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne '__BOUND_OWNER_SID__') { throw 'MODEL_PROFILE_OWNER_REQUIRED' }
    $modelPid=Ensure-Model
    Read-ModelProfile (Get-CimInstance Win32_Process -Filter ('ProcessId='+$modelPid)) | ConvertTo-Json -Compress
    exit 0
}
if ($Once) {
""".replace('\n','\r\n'))
    return text.replace("__BOUND_OWNER_SID__", binding("owner_sid", required=True)).encode("utf-8")

def reject_links(path):
    path=Path(path).absolute()
    for current in [path,*path.parents]:
        if current.exists() and (current.is_symlink() or bool(getattr(current.lstat(),'st_file_attributes',0)&0x400)):
            raise ValueError('LOCAL_MODEL_LINK_REFUSED: '+str(current))

def atomic_write(path,raw):
    path=Path(path);temp=path.with_name(path.name+'.'+uuid4().hex+'.tmp')
    try:
        with temp.open('xb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
        os.replace(temp,path)
    finally:
        if temp.exists():temp.unlink()

def source_transaction(path,before,after,backup_dir,action):
    """Rollback the one file on failure; never overwrite concurrent user bytes."""
    path=Path(path);reject_links(path);backup_dir=Path(backup_dir);reject_links(backup_dir)
    lock=path.with_name(path.name+'.r16_7_9.lock')
    with lock.open('xb') as stream:stream.write(str(os.getpid()).encode());stream.flush();os.fsync(stream.fileno())
    changed=False
    try:
        if path.read_bytes() not in (before,after):raise ValueError('LOCAL_MODEL_SUPERVISOR_SOURCE_CHANGED')
        backup_dir.mkdir(parents=True,exist_ok=False)
        preimage=path.read_bytes()
        atomic_write(backup_dir/'supervisor.before',preimage)
        atomic_write(backup_dir/'restore.json',(json.dumps({'target':str(path),'before_sha256':sha(preimage),'after_sha256':sha(after),'runtime_rollback':'RECONCILE_EXPLICITLY;NO_AUTOMATIC_RESTART'},indent=2)+'\n').encode())
        if path.read_bytes()!=after:
            if path.read_bytes()!=before:raise ValueError('LOCAL_MODEL_SUPERVISOR_SOURCE_CHANGED')
            atomic_write(path,after);changed=True
        if path.read_bytes()!=after:raise ValueError('LOCAL_MODEL_WRITE_READBACK_FAILED')
        result=action()
        atomic_write(backup_dir/'result.json',(json.dumps(result,indent=2)+'\n').encode())
        return result
    except BaseException:
        if changed:
            if path.read_bytes()!=after:raise RuntimeError('LOCAL_MODEL_CONCURRENT_SOURCE_CHANGE; manual reconciliation required')
            atomic_write(path,before)
            if path.read_bytes()!=before:raise RuntimeError('LOCAL_MODEL_SOURCE_ROLLBACK_FAILED')
        raise
    finally:lock.unlink()

def powershell(script):
    if os.name!='nt':raise ValueError('LOCAL_MODEL_WINDOWS_OWNER_REQUIRED')
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=35)
    if result.returncode:raise ValueError('LOCAL_MODEL_OBSERVATION_FAILED: '+result.stderr[-500:])
    return json.loads(result.stdout.lstrip('\ufeff'))

def observe():
    return powershell(r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false)
$listeners=@(Get-NetTCPConnection -LocalPort 8772 -State Listen -ErrorAction SilentlyContinue)
$ids=@($listeners | Select-Object -ExpandProperty OwningProcess -Unique)
if($ids.Count -gt 1){throw 'MODEL_MULTIPLE_LISTENERS'}
$model=$null
if($ids.Count -eq 1){
 $p=Get-CimInstance Win32_Process -Filter ('ProcessId='+$ids[0]);$o=Invoke-CimMethod -InputObject $p -MethodName GetOwnerSid
 if($o.ReturnValue -ne 0){throw 'MODEL_OWNER_UNOBSERVED'}
 $native=Get-Process -Id $ids[0]
 $model=@{pid=[int]$p.ProcessId;exe=[string]$p.ExecutablePath;command_line=[string]$p.CommandLine;owner_sid=[string]$o.Sid;start_ticks=$native.StartTime.ToUniversalTime().Ticks.ToString()}
}
$supervisors=@(Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -and $_.CommandLine -match '(?:^|\s)-(?:File|f)\s+.*[\\/]lion_control_plane_supervisor_windows\.ps1' } | ForEach-Object {[int]$_.ProcessId})
@{owner_sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value;model=$model;supervisors=$supervisors} | ConvertTo-Json -Compress -Depth 5
""")

def windows_argv(line):
    if os.name!='nt':raise ValueError('LOCAL_MODEL_WINDOWS_OWNER_REQUIRED')
    count=ctypes.c_int();shell=ctypes.WinDLL('shell32',use_last_error=True);kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    shell.CommandLineToArgvW.argtypes=[ctypes.c_wchar_p,ctypes.POINTER(ctypes.c_int)];shell.CommandLineToArgvW.restype=ctypes.POINTER(ctypes.c_wchar_p)
    pointer=shell.CommandLineToArgvW(line,ctypes.byref(count))
    if not pointer:raise OSError(ctypes.get_last_error())
    try:return [pointer[i] for i in range(count.value)]
    finally:kernel.LocalFree(ctypes.cast(pointer,ctypes.c_void_p))

def expected_argv(reasoning):
    return [str(MODEL_EXE),'-m',str(MODEL_FILE),'--host','127.0.0.1','--port','8772','--device','Vulkan0','-ngl','99','-c',('4096' if reasoning==0 else '8192'),'-np','1','-n','384','--jinja','--reasoning-budget',str(reasoning)]+([] if reasoning==0 else ['--reasoning-effort','medium'])

def validate_state(state,argv):
    if not OWNER_SID or state.get('owner_sid')!=OWNER_SID:raise ValueError('LOCAL_MODEL_OWNER_REQUIRED: uruchom w skonfigurowanej sesji właściciela')
    if state.get('supervisors'):raise ValueError('LOCAL_MODEL_SUPERVISOR_RUNNING: zatrzymaj właściwy supervisor przed zmianą profilu')
    row=state.get('model')
    if row is None:return
    if row.get('owner_sid')!=OWNER_SID or str(row.get('exe','')).casefold()!=str(MODEL_EXE).casefold():raise ValueError('LOCAL_MODEL_FOREIGN_PROCESS')
    if not isinstance(row.get('pid'),int) or not str(row.get('start_ticks','')).isdecimal():raise ValueError('LOCAL_MODEL_PROCESS_IDENTITY_UNAVAILABLE')
    if argv not in [expected_argv(0),expected_argv(-1)]:raise ValueError('LOCAL_MODEL_COMMAND_LINE_MISMATCH')

def slots_idle():
    with urlopen('http://127.0.0.1:8772/slots',timeout=5) as response:value=json.load(response)
    if not isinstance(value,list) or not value or any(not isinstance(row,dict) or row.get('is_processing') is not False for row in value):
        raise ValueError('LOCAL_MODEL_BUSY_OR_IDLE_UNCONFIRMED')

def endpoint_profile(context):
    with urlopen('http://127.0.0.1:8772/v1/models',timeout=5) as response:value=json.load(response)
    rows=[row for row in value.get('data',[]) if isinstance(row,dict) and row.get('id')==str(MODEL_FILE)
        and row.get('owned_by')=='llamacpp' and row.get('meta',{}).get('n_ctx')==context] if isinstance(value,dict) else []
    if len(rows)!=1:raise ValueError('LOCAL_MODEL_ENDPOINT_PROFILE_MISMATCH')
    return {'model_id':rows[0]['id'],'context_tokens':context,'owned_by':'llamacpp'}

def prepare_plan(project_root):
    before=baseline();after=patched_source(before);reject_links(SUPERVISOR)
    current=SUPERVISOR.read_bytes()
    if current not in (before,after):raise ValueError('LOCAL_MODEL_SUPERVISOR_SOURCE_CHANGED')
    for name,wanted in PINNED_ARTIFACTS.items():
        reject_links(Path(name))
        if file_sha(name)!=wanted:raise ValueError('LOCAL_MODEL_ARTIFACT_CHANGED: '+name)
    state=observe();argv=windows_argv(state['model']['command_line']) if state.get('model') else None
    # PLAN is permitted in a read-only diagnostic session, but never marks a
    # SYSTEM session as authorized to restart the owner's model.
    eligibility={**state,'owner_sid':OWNER_SID}
    validate_state(eligibility,argv)
    endpoint=None
    if state.get('model'):
        slots_idle();endpoint=endpoint_profile(4096 if argv==expected_argv(0) else 8192)
    value={'schema':'lion.local-owner-upgrade-plan/v1','project_root':str(Path(project_root).absolute()),'supervisor':str(SUPERVISOR),
        'before_sha256':sha(current),'after_sha256':sha(after),'artifacts':PINNED_ARTIFACTS,
        'desired_profile':{'context_tokens':8192,'reasoning_budget':-1,'reasoning_effort':'medium','server_default_tokens':384},
        'observation':state,'endpoint_observation':endpoint,'can_apply':bool(OWNER_SID) and state['owner_sid']==OWNER_SID,
        'source_effect':'EXACT_SUPERVISOR_PATCH','runtime_effect':'EXACT_IDLE_MODEL_RESTART_ONLY',
        'not_in_scope':['material_fleet','panel','mission_control','browser','credentials'],
        'live_quality':'NOT_ATTESTED_BY_CONFIGURATION'}
    value['plan_digest']=sha(json.dumps(value,sort_keys=True,separators=(',',':')).encode())
    return value

def terminate_bound(row):
    """A kernel handle prevents PID reuse between identity check and stop."""
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes=[ctypes.c_ulong,ctypes.c_int,ctypes.c_ulong];kernel.OpenProcess.restype=ctypes.c_void_p
    kernel.CloseHandle.argtypes=[ctypes.c_void_p]
    kernel.GetProcessTimes.argtypes=[ctypes.c_void_p,*([ctypes.POINTER(ctypes.c_ulonglong)]*4)]
    kernel.QueryFullProcessImageNameW.argtypes=[ctypes.c_void_p,ctypes.c_ulong,ctypes.c_wchar_p,ctypes.POINTER(ctypes.c_ulong)]
    kernel.TerminateProcess.argtypes=[ctypes.c_void_p,ctypes.c_uint]
    kernel.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_ulong]
    handle=kernel.OpenProcess(0x1000|0x1|0x100000,False,row['pid'])
    if not handle:raise OSError(ctypes.get_last_error(),'LOCAL_MODEL_PROCESS_HANDLE')
    try:
        created,exited,system,user=(ctypes.c_ulonglong() for _ in range(4))
        if not kernel.GetProcessTimes(handle,ctypes.byref(created),ctypes.byref(exited),ctypes.byref(system),ctypes.byref(user)):raise OSError(ctypes.get_last_error())
        # FILETIME starts in 1601; DateTime.Ticks starts in year 1.
        if str(created.value+504911232000000000)!=row['start_ticks']:raise ValueError('LOCAL_MODEL_PROCESS_IDENTITY_CHANGED')
        size=ctypes.c_ulong(32768);path=ctypes.create_unicode_buffer(size.value)
        if not kernel.QueryFullProcessImageNameW(handle,0,path,ctypes.byref(size)) or path.value.casefold()!=str(MODEL_EXE).casefold():raise ValueError('LOCAL_MODEL_PROCESS_IDENTITY_CHANGED')
        if not kernel.TerminateProcess(handle,0):raise OSError(ctypes.get_last_error())
        if kernel.WaitForSingleObject(handle,15000)!=0:raise RuntimeError('LOCAL_MODEL_STOP_OUTCOME_UNKNOWN')
    finally:kernel.CloseHandle(handle)

def apply_plan(plan):
    project=Path(plan['project_root']);sys.path.insert(0,str(project/'tools/r16_2_upgrade'))
    from r16_6_1_runtime_guard import check_runtime_stopped
    check_runtime_stopped(project)
    fresh=prepare_plan(project)
    if fresh!=plan:raise ValueError('LOCAL_MODEL_PLAN_CHANGED: odczytaj nowy plan')
    state=fresh['observation'];argv=windows_argv(state['model']['command_line']) if state.get('model') else None
    validate_state(state,argv)
    before=baseline();after=patched_source(before)
    def action():
        observed=observe()
        if observed!=state:raise ValueError('LOCAL_MODEL_PROCESS_IDENTITY_CHANGED')
        if observed.get('model'):
            slots_idle()
            if argv!=expected_argv(-1):terminate_bound(observed['model'])
        result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',str(SUPERVISOR),'-ModelOnly'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=150)
        if result.returncode:raise RuntimeError('LOCAL_MODEL_START_FAILED_RUNTIME_RECONCILIATION_REQUIRED: '+result.stderr[-700:])
        final=observe();validate_state(final,windows_argv(final['model']['command_line']) if final.get('model') else None)
        if final.get('model') is None or windows_argv(final['model']['command_line'])!=expected_argv(-1):raise RuntimeError('LOCAL_MODEL_PROFILE_READBACK_FAILED')
        endpoint=endpoint_profile(8192)
        return {'status':'PROFILE_ALREADY_READY' if argv==expected_argv(-1) else 'MODEL_PROFILE_READY','source_sha256':sha(after),'model':final['model'],'endpoint':endpoint,'launcher_readback':result.stdout.strip(),
            'qualification':'OWNER_PROCESS_PROFILE_RECONCILED;NOT_INFERENCE_QUALITY'}
    backup=project/'.lion-upgrade-backups'/('local-model-r16_7_9-'+uuid4().hex)
    return source_transaction(SUPERVISOR,before,after,backup,action)

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('-Apply','--apply',action='store_true')
    parser.add_argument('-Target','--target',default=str(Path.home() / 'PycharmProjects/0!n'));args=parser.parse_args(argv)
    try:
        plan=prepare_plan(args.target)
        result=apply_plan(plan) if args.apply else plan
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    except (ValueError,OSError,RuntimeError,subprocess.SubprocessError) as error:
        print('PRZERWANO: '+str(error),file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
