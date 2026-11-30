"""Start one pinned llama server in the supervisor's existing lifetime scope.

The host-owned configuration supplies paths and pins; requests supply no
command. Device discovery matches an exact device name rather than a stale
Vulkan ordinal. The supervisor's guardian owns the wrapper and server tree.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from uuid import uuid4

from .runtime_bootstrap import current_identity, _file_owner_identity, _path, _linked, RuntimeOwnerMismatch

SCHEMA = 'lion.owned-local-model/v1'


def read_policy(configuration, source_root, workspace):
    root, workspace = Path(source_root).resolve(), Path(workspace).resolve()
    path = _path(str(configuration), workspace, root, roots=(root,))
    if not path.is_file() or path.stat().st_size > 16384:
        raise ValueError('LOCAL_MODEL_CONFIGURATION_FILE')
    policy = json.loads(path.read_text(encoding='utf-8-sig'),
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError('LOCAL_MODEL_NONFINITE')))
    fields = {'schema','owner_identity','host_name','server_path','server_sha256','model_path','model_sha256',
              'device_name','port','context_tokens'}
    if type(policy) is not dict or set(policy) != fields or policy.get('schema') != SCHEMA:
        raise ValueError('LOCAL_MODEL_CONFIGURATION_SCHEMA')
    identity = current_identity()
    if policy['owner_identity'] != identity or _file_owner_identity(path) != identity:
        raise RuntimeOwnerMismatch('LOCAL_MODEL_OWNER_MISMATCH')
    if not isinstance(policy['host_name'], str) or policy['host_name'].casefold() != socket.gethostname().casefold():
        raise ValueError('LOCAL_MODEL_HOST_MISMATCH')
    if type(policy['port']) is not int or not 1024 <= policy['port'] <= 65535:
        raise ValueError('LOCAL_MODEL_PORT')
    if type(policy['context_tokens']) is not int or not 2048 <= policy['context_tokens'] <= 32768:
        raise ValueError('LOCAL_MODEL_CONTEXT')
    if not isinstance(policy['device_name'], str) or not 1 <= len(policy['device_name']) <= 160:
        raise ValueError('LOCAL_MODEL_DEVICE_NAME')
    for field in ('server_sha256','model_sha256'):
        if type(policy[field]) is not str or not re.fullmatch('[0-9a-f]{64}',policy[field]):
            raise ValueError('LOCAL_MODEL_PIN')
    for field in ('server_path','model_path'):
        value = _path(policy[field], workspace, root)
        if not value.is_file(): raise ValueError('LOCAL_MODEL_FILE_REQUIRED')
        policy[field] = str(value)
    if Path(policy['server_path']).name.casefold() not in {'llama-server.exe','llama-server'}:
        raise ValueError('LOCAL_MODEL_SERVER_NAME')
    if Path(policy['model_path']).suffix.casefold() != '.gguf':
        raise ValueError('LOCAL_MODEL_WEIGHTS_FORMAT')
    return policy


def file_digest(path, limit):
    path = Path(path)
    if path.stat().st_size > limit: raise ValueError('LOCAL_MODEL_FILE_LIMIT')
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(8*1024*1024), b''):h.update(block)
    return h.hexdigest()


def select_device(listing, name):
    choices = re.findall(r'^\s*(Vulkan\d+):\s*'+re.escape(name)+r'\s*\(', listing, re.MULTILINE)
    if len(choices) != 1: raise ValueError('LOCAL_MODEL_EXACT_DEVICE_UNAVAILABLE')
    return choices[0]


def command(policy, device):
    if not re.fullmatch(r'Vulkan\d+', device):raise ValueError('LOCAL_MODEL_DEVICE_ID')
    return [policy['server_path'], '-m', policy['model_path'], '--host','127.0.0.1',
        '--port',str(policy['port']), '--device',device, '-ngl','99', '-c',str(policy['context_tokens']),
        '-np','1','-n','384','--jinja','--reasoning-budget','-1','--reasoning-effort','medium']


def run(configuration, source_root, workspace):
    policy = read_policy(configuration, source_root, workspace)
    # Validate the complete lifetime guardian boundary before writing logs or
    # creating a child. Direct invocation is not an alternate process owner.
    if os.environ.get('LION_OWNED_RUNTIME') != '1':
        raise ValueError('LOCAL_MODEL_SUPERVISOR_LIFETIME_REQUIRED')
    output = Path(workspace).resolve() / 'runtime/local_model'
    for value in (output/'state.json',output/'server.stdout.log',output/'server.stderr.log',output,*output.parents):
        try:
            if _linked(value):raise ValueError('LOCAL_MODEL_LINKED_OUTPUT')
        except FileNotFoundError:pass
    output.mkdir(parents=True, exist_ok=True)
    state = {'schema':SCHEMA, 'status':'VERIFYING_FILES', 'observed_at':datetime.now(timezone.utc).isoformat(),
             'owner_identity':current_identity(), 'model_path':policy['model_path'], 'port':policy['port'],
             'model_inference_observed':False}
    def save(**fields):
        state.update(fields, observed_at=datetime.now(timezone.utc).isoformat())
        temporary = output/('state-'+uuid4().hex+'.tmp')
        try:
            with temporary.open('x',encoding='utf-8') as stream:
                json.dump(state, stream, ensure_ascii=False, sort_keys=True);stream.flush();os.fsync(stream.fileno())
            os.replace(temporary, output/'state.json')
        finally:temporary.unlink(missing_ok=True)
    process = None
    try:
        save()
        for path, pin, maximum in ((policy['server_path'],policy['server_sha256'],256*1024*1024),
                                   (policy['model_path'],policy['model_sha256'],64*1024**3)):
            if file_digest(path,maximum) != pin:raise ValueError('LOCAL_MODEL_FILE_PIN_CHANGED')
        listing = subprocess.run([policy['server_path'],'--list-devices'], cwd=Path(policy['server_path']).parent,
            capture_output=True, text=True, encoding='utf-8', errors='strict', timeout=15, shell=False,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        if listing.returncode:raise ValueError('LOCAL_MODEL_DEVICE_QUERY_FAILED')
        device = select_device(listing.stdout,policy['device_name'])
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', policy['port']))
        save(status='STARTING',device=device,model_sha256=policy['model_sha256'],server_sha256=policy['server_sha256'])
        with (output/'server.stdout.log').open('ab') as stdout, (output/'server.stderr.log').open('ab') as stderr:
            process = subprocess.Popen(command(policy,device),cwd=Path(policy['server_path']).parent,
                stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,shell=False,close_fds=True,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            save(status='PROCESS_STARTED',pid=process.pid,qualification='PROCESS_START_ONLY;READINESS_REQUIRES_SUPERVISOR_HEALTH;NOT_INFERENCE_PROOF')
            code = process.wait()
        save(status='PROCESS_EXITED',exit_code=code)
        return code
    except Exception as exc:
        save(status='START_FAILED',error_type=type(exc).__name__,reason=str(exc)[:500])
        raise
    finally:
        # Only this Popen object is ours. Never stop a PID from stored state or
        # the server found at the configured port. The guardian also handles
        # abrupt wrapper/Studio termination through its own process job.
        if process is not None and process.poll() is None:
            process.terminate()
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--configuration',type=Path,required=True)
    parser.add_argument('--workspace',type=Path,required=True)
    args=parser.parse_args(argv)
    return run(args.configuration,Path(__file__).resolve().parents[2],args.workspace)


if __name__=='__main__':raise SystemExit(main())
