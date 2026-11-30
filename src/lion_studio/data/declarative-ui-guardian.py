"""Fixed finite guardian for one verification, not a persistent runtime owner.

The only input pipe is lifetime: EOF ends this private job/session. Arguments
are supplied by the installed observer, never by a model or scenario field.
"""
from pathlib import Path
import json
import os
import signal
import subprocess
import sys
import threading
import time

# -I removes the script directory; this directory contains exact trusted
# owner bytes copied by the parent, never project/model Python modules.
sys.path.insert(0,str(Path(__file__).resolve().parent))
from owned_runtime import windows_job

stage=Path(__file__).resolve().parent
stopped=threading.Event()
close_job=None
process=None
receipt={'schema':'lion.bounded-ui-process/v1','request_digest':json.loads((stage/'input.json').read_text('utf-8'))['request_digest'],
    'private_lifetime_scope':True,'scope_kind':'WINDOWS_PRIVATE_JOB' if os.name=='nt' else 'POSIX_PRIVATE_SESSION',
    'deadline_seconds':43,'stop_reason':'GUARDIAN_ERROR','engine_exit_code':None}
diagnostics={'stdout':bytearray(),'stderr':bytearray()}
readers=[]
def capture(name,stream):
    try:
        while True:
            chunk=stream.read(4096)
            if not chunk:break
            diagnostics[name].extend(chunk[:max(0,8192-len(diagnostics[name]))])
    finally:stream.close()
try:
    if os.name=='nt':close_job=windows_job()
    else:
        if os.getsid(0)!=os.getpid():raise RuntimeError('OWNED_UI_PRIVATE_SESSION_REQUIRED')
        signal.signal(signal.SIGTERM,lambda *_:stopped.set())
    def lifetime():
        try:
            while sys.stdin.buffer.read(1):pass
        finally:stopped.set()
    threading.Thread(target=lifetime,daemon=True,name='ui-verification-lifetime').start()
    if len(sys.argv)!=3:raise ValueError('OWNED_UI_FIXED_ENGINE_AND_RUNNER_REQUIRED')
    process=subprocess.Popen(sys.argv[1:],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,close_fds=True,shell=False)
    for name,stream in (('stdout',process.stdout),('stderr',process.stderr)):
        thread=threading.Thread(target=capture,args=(name,stream),daemon=True,name='bounded-ui-'+name)
        thread.start();readers.append(thread)
    deadline=time.monotonic()+43
    while process.poll() is None and not stopped.wait(.05) and time.monotonic()<deadline:pass
    receipt['engine_exit_code']=process.poll()
    receipt['stop_reason']='COMPLETED' if process.poll() is not None else 'PARENT_EOF' if stopped.is_set() else 'DEADLINE'
except BaseException as error:
    receipt['error_type']=type(error).__name__
    receipt['reason']=str(error)[:500]
finally:
    for thread in readers:thread.join(timeout=.1)
    receipt['engine_diagnostics']={name:bytes(value).decode('utf-8','replace') for name,value in diagnostics.items()}
    (stage/'process_exit.json').write_text(json.dumps(receipt,ensure_ascii=True),encoding='utf-8')
    if close_job is not None:
        # Closing this private job also ends this guardian. The durable exit
        # receipt is written first; parent exit code is not an effect proof.
        close_job()
    elif os.name!='nt' and os.getsid(0)==os.getpid():
        os.killpg(os.getpgrp(),signal.SIGTERM)
        if process is not None:
            try:process.wait(timeout=.5)
            except subprocess.TimeoutExpired:pass
        os.killpg(os.getpgrp(),signal.SIGKILL)
