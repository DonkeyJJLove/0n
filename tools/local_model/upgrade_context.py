"""Read-only plan by default; explicit owner action migrates one idle model.

No process is stopped by name. Pins, owner, exact argv, listener PID and birth
time must agree. No Studio, browser, broker or mission is started here.
"""
from pathlib import Path
import argparse,importlib.util,json,os,subprocess,sys,time
from uuid import uuid4
from urllib.request import build_opener,ProxyHandler
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(HERE))
from native_processes import processes,process_identity,listener_pids,active_connections
from profile_transaction import restore_source,source_transaction,stale_marker
from lion_studio.owned_local_model import select_device,command
from lion_studio.runtime_bootstrap import current_identity
spec=importlib.util.spec_from_file_location('legacy_model_profile',ROOT/'tools/r16_7_9_local_model/configure_local_worker.py')
legacy=importlib.util.module_from_spec(spec);spec.loader.exec_module(legacy)
BEFORE_SHA='590eac5b9ad458b607e45ddccfa0999ec5bacd5454c3e1d979e96f369120b97f'
CONTEXT=16384
PHASE='START';BACKUP=None


def progress(stage,**details):
    global PHASE
    PHASE=stage
    print(json.dumps({'status':'PROGRESS','stage':stage,**details}),flush=True)


def local_json(path):
    # These are fixed loopback reads. A proxy is neither needed nor allowed.
    opener=build_opener(ProxyHandler({}));last=None
    for attempt in range(2):
        try:
            with opener.open('http://127.0.0.1:8772'+path,timeout=5)as response:return json.load(response)
        except (TimeoutError,OSError)as exc:
            last=exc
            if attempt==0:progress(PHASE,read=path,observation='TRANSIENT_READ_FAILURE',attempt=1)
    raise ValueError('MODEL_LOOPBACK_READ_FAILED: '+path+'; '+type(last).__name__+': '+str(last))from last


def slots_idle():
    progress('READ_MODEL_SLOTS')
    value=local_json('/slots')
    if type(value)is not list or not value or any(type(row)is not dict or row.get('is_processing')is not False for row in value):
        raise ValueError('MODEL_BUSY_OR_IDLE_UNCONFIRMED')


def endpoint_profile(context):
    progress('READ_MODEL_PROFILE',expected_context=context)
    value=local_json('/v1/models')
    rows=[row for row in value.get('data',[])if type(row)is dict and row.get('id')==str(legacy.MODEL_FILE)
        and row.get('owned_by')=='llamacpp'and row.get('meta',{}).get('n_ctx')==context]if type(value)is dict else[]
    if len(rows)!=1:raise ValueError('MODEL_ENDPOINT_PROFILE_MISMATCH')
    return {'model_id':rows[0]['id'],'context_tokens':context,'owned_by':'llamacpp'}


def source_pair():
    before=legacy.patched_source(legacy.baseline())
    if legacy.sha(before)!=BEFORE_SHA:raise ValueError('MODEL_SUPERVISOR_PREIMAGE_PIN')
    text=before.decode('utf8')
    old='[ValidateSet(4096,8192)][int]$ModelContextSize = 8192'
    if text.count(old)!=1 or text.count("'--device','Vulkan0'")!=1:raise ValueError('MODEL_SUPERVISOR_PATCH_ANCHOR')
    text=text.replace(old,'[ValidateSet(4096,8192,16384)][int]$ModelContextSize = 16384')
    text=text.replace("'--device','Vulkan0'","'--device',(Select-LionModelDevice)")
    anchor='function Ensure-Model {\r\n'
    helper="""function Select-LionModelDevice {
    $listing = (& $ModelExe --list-devices 2>&1 | Out-String)
    if ($LASTEXITCODE -ne 0) { throw 'MODEL_DEVICE_QUERY_FAILED' }
    $found = [regex]::Matches($listing, '(?m)^\\s*(Vulkan\\d+):\\s*NVIDIA GeForce RTX 5090\\s*\\(')
    if ($found.Count -ne 1) { throw 'MODEL_EXACT_DEVICE_UNAVAILABLE' }
    return $found[0].Groups[1].Value
}
""".replace('\n','\r\n')
    if text.count(anchor)!=1:raise ValueError('MODEL_SUPERVISOR_PATCH_ANCHOR')
    return before,text.replace(anchor,helper+anchor).encode('utf8')


def allowed_argv(argv,device):
    # These are the two previously shipped exact profiles, plus the new one.
    return argv in [legacy.expected_argv(0),legacy.expected_argv(-1),command(policy(),device)]


def policy():
    value=json.loads((ROOT/'configs/local-model.moon-r16_9_46.json').read_bytes())
    value['context_tokens']=CONTEXT
    return value


def observe(device):
    progress('OBSERVE_OWNED_MODEL_PROCESSES')
    rows=processes();pids=listener_pids(8772)
    import socket
    with socket.socket()as probe:
        probe.settimeout(.3);reachable=probe.connect_ex(('127.0.0.1',8772))==0
    if reachable!=bool(pids):raise ValueError('MODEL_LISTENER_OBSERVATION_INCOMPLETE')
    supervisors=[]
    for row in rows:
        if Path(row.get('executable','')).name.casefold()in {'powershell.exe','pwsh.exe'}:
            line=row.get('command_line','')
            if not line:raise ValueError('MODEL_SUPERVISOR_OBSERVATION_INCOMPLETE')
            args=legacy.windows_argv(line)
            for i,arg in enumerate(args[:-1]):
                if arg.casefold()in {'-file','-f'} and Path(args[i+1]).name.casefold()=='lion_control_plane_supervisor_windows.ps1':
                    supervisors.append(row['pid'])
    if supervisors:raise ValueError('MODEL_SUPERVISOR_RUNNING: '+','.join(map(str,supervisors)))
    models=[];contexts=set()
    for pid in pids:
        row=next((r for r in rows if r['pid']==pid),None)
        if row is None:raise ValueError('MODEL_FOREIGN_LISTENER')
        row={**row,**process_identity(pid)}
        if row['owner_sid']!=legacy.OWNER_SID or row['executable'].casefold()!=str(legacy.MODEL_EXE).casefold():
            raise ValueError('MODEL_FOREIGN_PROCESS')
        if not allowed_argv(legacy.windows_argv(row['command_line']),device):raise ValueError('MODEL_COMMAND_LINE_CHANGED')
        argv=legacy.windows_argv(row['command_line']);ctx=int(argv[argv.index('-c')+1])
        contexts.add(ctx);models.append(row)
    if len(contexts)>1:raise ValueError('MODEL_MIXED_PROFILES_REQUIRE_RECONCILIATION')
    if models:
        slots_idle();endpoint=endpoint_profile(next(iter(contexts)))
        if active_connections(8772,pids):raise ValueError('MODEL_OPEN_CONNECTIONS; retry after current callers finish')
    else:endpoint=None
    return {'models':models,'endpoint':endpoint,'supervisors':supervisors}


def prepare(target):
    progress('VERIFY_SUPERVISOR_SOURCE')
    if os.name!='nt':raise ValueError('MODEL_WINDOWS_OWNER_REQUIRED')
    before,after=source_pair();legacy.reject_links(legacy.SUPERVISOR)
    source=legacy.SUPERVISOR.read_bytes()
    if source not in (before,after):raise ValueError('MODEL_SUPERVISOR_SOURCE_CHANGED')
    progress('OBSERVE_PROFILE_LOCK')
    lock=legacy.SUPERVISOR.with_name(legacy.SUPERVISOR.name+'.r16_7_9.lock');legacy.reject_links(lock)
    lock_observation={'status':'ABSENT'}
    if lock.exists():
        try:raw=lock.read_bytes()
        except PermissionError as exc:raise ValueError('MODEL_PROFILE_LOCK_HELD_OR_UNAVAILABLE')from exc
        lock_observation={'status':'STALE_RECOVERABLE','proof':stale_marker(raw)}
    file_versions={}
    for name,pin in legacy.PINNED_ARTIFACTS.items():
        progress('VERIFY_MODEL_FILE',file=Path(name).name)
        legacy.reject_links(Path(name))
        if legacy.file_sha(name)!=pin:raise ValueError('MODEL_ARTIFACT_CHANGED: '+name)
        stat=Path(name).stat();file_versions[name]=[stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns]
    p=policy()
    if (p.get('server_path')!=str(legacy.MODEL_EXE)or p.get('model_path')!=str(legacy.MODEL_FILE)
            or p.get('port')!=8772 or p.get('device_name')!='NVIDIA GeForce RTX 5090'):
        raise ValueError('MODEL_FIXED_PROFILE_CHANGED')
    progress('DISCOVER_GPU_DEVICE')
    listing=subprocess.run([p['server_path'],'--list-devices'],capture_output=True,text=True,encoding='utf8',timeout=30)
    if listing.returncode:raise ValueError('MODEL_DEVICE_QUERY_FAILED')
    device=select_device(listing.stdout,p['device_name']);state=observe(device)
    return {'schema':'lion.local-context-upgrade/v1','status':'PLAN','target':str(Path(target).absolute()),
        'can_apply':bool(legacy.OWNER_SID) and current_identity()=={'kind':'WINDOWS_SID','id':legacy.OWNER_SID},
        'before_sha256':legacy.sha(source),'after_sha256':legacy.sha(after),
        'verified_file_versions':file_versions,
        'profile_lock':lock_observation,
        'desired_profile':{'context_tokens':CONTEXT,'device':device,'model_id':str(legacy.MODEL_FILE)},
        'observation':state,'runtime_effect':'VERIFIED_OWNED_IDLE_LISTENERS_8772_REPLACED_BY_ONE_PROCESS',
        'qualification':'PROCESS_AND_ENDPOINT_MEASUREMENT;NOT_MISSION_COMPLETION'}


def apply(target,plan):
    global BACKUP
    # The Studio installer performs its native project-process check before
    # invoking us. This second port check also protects direct helper use.
    import socket
    if not plan['can_apply']:raise ValueError('MODEL_DEPLOYMENT_OWNER_REQUIRED')
    with socket.socket()as probe:
        probe.settimeout(.3)
        if probe.connect_ex(('127.0.0.1',18765))==0:raise ValueError('STOP_STUDIO_BEFORE_MODEL_UPGRADE')
    # Revalidate cheap current process/source conditions before effect. Large
    # immutable files were hashed in this invocation's plan, not a past run.
    progress('REVALIDATE_PLAN')
    if legacy.sha(legacy.SUPERVISOR.read_bytes())!=plan['before_sha256']:raise ValueError('MODEL_SUPERVISOR_SOURCE_CHANGED')
    for name,version in plan['verified_file_versions'].items():
        stat=Path(name).stat()
        if [stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns]!=version:raise ValueError('MODEL_ARTIFACT_CHANGED_AFTER_PLAN: '+name)
    before,after=source_pair();device=plan['desired_profile']['device'];state=plan['observation']
    backup=Path(target).parent/'0n-model-backups'/('R68-'+uuid4().hex)
    BACKUP=str(backup)
    expected=command(policy(),device)
    def migrate():
        if observe(device)!=state:raise ValueError('MODEL_PROCESS_IDENTITY_CHANGED')
        models=state['models']
        if len(models)==1 and legacy.windows_argv(models[0]['command_line'])==expected:
            return {'status':'ALREADY_READY','endpoint':endpoint_profile(CONTEXT),'backup':str(backup)}
        for row in models:
            progress('STOP_VERIFIED_OLD_MODEL',pid=row['pid'])
            legacy.terminate_bound(row)
        if listener_pids(8772):raise ValueError('MODEL_LISTENER_CHANGED_DURING_STOP')
        proc=None
        try:
            progress('START_MODEL_16K',device=device,backup=str(backup))
            with (backup/'model.stdout.log').open('ab')as out,(backup/'model.stderr.log').open('ab')as err:
                proc=subprocess.Popen(expected,cwd=legacy.MODEL_EXE.parent,stdin=subprocess.DEVNULL,
                    stdout=out,stderr=err,shell=False,creationflags=subprocess.CREATE_NO_WINDOW)
            deadline=time.monotonic()+180
            while time.monotonic()<deadline:
                if proc.poll()is not None:raise RuntimeError('MODEL_START_EXITED: '+str(proc.returncode))
                try:
                    endpoint=endpoint_profile(CONTEXT)
                    final=observe(device)
                    if len(final['models'])!=1 or final['models'][0]['pid']!=proc.pid:raise RuntimeError('MODEL_LISTENER_IDENTITY_CHANGED')
                    return {'status':'MODEL_CONTEXT_READY','context_tokens':CONTEXT,'device':device,
                        'endpoint':endpoint,'model':final['models'][0],'replaced_model_count':len(models),'backup':str(backup),
                        'qualification':'PINNED_OWNER_PROCESS_AND_ENDPOINT;NOT_MISSION_COMPLETION'}
                except (OSError,ValueError)as exc:
                    progress('WAIT_MODEL_READY',pid=proc.pid,reason=str(exc)[:300],remaining_seconds=max(0,int(deadline-time.monotonic())))
                    time.sleep(.5)
            raise RuntimeError('MODEL_READINESS_TIMEOUT')
        except BaseException:
            if proc is not None and proc.poll()is None:
                proc.terminate()
                try:proc.wait(timeout=10)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
            raise
    # Exact source rollback on failure, with no blind rollback model restart.
    # A failed replacement is reported as stopped/partial, never as success.
    return source_transaction(legacy,before,after,backup,migrate,progress)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--target',default=str(ROOT))
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--restore-source',type=Path,help='Recover the supervisor source from a local transaction receipt')
    args=parser.parse_args(argv)
    try:
        if args.restore_source:
            backup = args.restore_source.absolute()
            if backup.parent != Path(args.target).absolute().parent / '0n-model-backups':
                raise ValueError('MODEL_PROFILE_RESTORE_STORE_MISMATCH')
            if args.apply and (os.name != 'nt' or not legacy.OWNER_SID or
                    current_identity() != {'kind':'WINDOWS_SID','id':legacy.OWNER_SID}):
                raise ValueError('MODEL_DEPLOYMENT_OWNER_REQUIRED')
            result = restore_source(legacy, backup, args.apply)
        else:
            plan=prepare(args.target);result=apply(args.target,plan)if args.apply else plan
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    except Exception as exc:
        print(json.dumps({'status':'BLOCKED_OR_PARTIAL','stage':PHASE,'error_type':type(exc).__name__,
            'reason':str(exc),'backup':BACKUP,
            'next':'Preserve backup/logs; runtime rollback requires explicit reconciliation.'}));return 1


if __name__=='__main__':raise SystemExit(main())
