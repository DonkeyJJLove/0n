#!/usr/bin/env python3
"""Prepare the R16.2 hidden real Electron renderer; never launch or send."""
from __future__ import annotations
import argparse
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import socket
import stat
import tempfile

import sys
# A direct script invocation also works from a source checkout.
_location = Path(__file__).resolve()
for _project in (_location.parent, _location.parents[2]):
    _source = _project / "src"
    if (_source / "lion_studio" / "deployment_bindings.py").is_file():
        if str(_source) not in sys.path:
            sys.path.insert(0, str(_source))
        break
from lion_studio.deployment_bindings import binding

HERE = Path(__file__).resolve().parent
EXPECTED_SOURCE = (Path.home() / 'AppData/Local/LION/desktop/release-pr432-9fb08233-r1/browser_broker')
EXPECTED_WORKSPACE = HERE.parents[1] / 'workspace'
EXPECTED_SID = binding("owner_sid")
PIN_SHA = 'bdf65c9fd8b592383a4d34943ebfcd9b2ce69e52fc4397ac1ef72c2f30bedcd3'
ELECTRON_SHA = 'bf0fe749904ca9f713ccfb2427c519fa39d0bbd0337ba411ba08785802e8d548'
SCHEMA = 'lion.scoped-browser-preparation/v1'
PREDECESSOR_PROFILE = '4edce1d875b1832a0417352fcf3e8a78379818e1b04bdba21f3a37073d773597'
PREDECESSOR_MAIN = 'db26c5f8bc4ed04f2d540638bf007df40e3a0aa0cc42c96bf777302122eb1f97'
PREDECESSOR_R9_PROFILE = '1eb15d6c84ff2584752e9f0e18ce4d25882d61d1cb874ca880ee39ab2c68e3da'
PREDECESSOR_R9_MAIN = '80ba734e06da97bd745c123911479eaf71772624b68b100cf6019e01e6084162'
PREDECESSOR_R9_3_PROFILE = '3129ee0961274a1c3cbb647804a2c71a7ab01e9003ea162c7fa01e379a1e2868'
PREDECESSOR_R9_3_MAIN = '3e9193911d51c4fb24de2dd63ce409b2c35d7bb4ec3b2d198a7466a8f1ce4d0f'
TURN_LOOKUP_REVISION = 'EXACT_REQUEST_TURN_RESOLUTION_V1'
BACKGROUND_REVISION = 'HIDDEN_SAAS_DIAGNOSTICS_V1'
PROFILE_PIN_SHA = '1ee668e8cce1deabe2ec07f1d10ad05ee73820042edf914e09d005e26e4b36dd'


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def current_identity():
    if os.name != 'nt':
        return {'kind': 'POSIX_UID', 'id': str(os.getuid())}
    from ctypes import wintypes
    advapi = ctypes.WinDLL('advapi32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    class SID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_ = [('Sid', ctypes.c_void_p), ('Attributes', wintypes.DWORD)]
    class TOKEN_USER(ctypes.Structure):
        _fields_ = [('User', SID_AND_ATTRIBUTES)]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_uint, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    token, required, string = wintypes.HANDLE(), wintypes.DWORD(), ctypes.c_void_p()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 8, ctypes.byref(token)):
        raise ValueError('BROWSER_CURRENT_TOKEN_UNAVAILABLE')
    try:
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(required))
        if not 1 <= required.value <= 65536:
            raise ValueError('BROWSER_CURRENT_TOKEN_INVALID')
        buffer = ctypes.create_string_buffer(required.value)
        if not advapi.GetTokenInformation(token, 1, buffer, required, ctypes.byref(required)):
            raise ValueError('BROWSER_CURRENT_TOKEN_UNAVAILABLE')
        sid = ctypes.cast(buffer, ctypes.POINTER(TOKEN_USER)).contents.User.Sid
        if not advapi.ConvertSidToStringSidW(sid, ctypes.byref(string)):
            raise ValueError('BROWSER_CURRENT_SID_UNAVAILABLE')
        try:
            return {'kind': 'WINDOWS_SID', 'id': ctypes.wstring_at(string)}
        finally:
            kernel.LocalFree(string)
    finally:
        kernel.CloseHandle(token)


def owner_guard():
    if not EXPECTED_SID or socket.gethostname().casefold() != binding("windows_hostname", required=True).casefold() or current_identity() != {'kind': 'WINDOWS_SID', 'id': EXPECTED_SID}:
        raise ValueError('BROWSER_OWNER_OR_HOST_MISMATCH: use the configured Windows host and browser owner session')


def no_links(path):
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('BROWSER_LINKED_PATH')
    return path.resolve()


def workspace_path(value):
    path = no_links(Path(value).absolute())
    if path != no_links(EXPECTED_WORKSPACE.absolute()):
        raise ValueError('BROWSER_WORKSPACE_NOT_THE_BOUND_0N_PROJECT')
    return path


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError('BROWSER_PATCH_CONTEXT_MISMATCH')
    return text.replace(before, after, 1)


def patch_sources(files):
    linux_host = binding("linux_host", required=True)
    hostname = binding("windows_hostname", required=True)
    result = dict(files)
    main = files['src/main.cjs'].decode('utf-8')
    main = replace_once(main, "win=new BaseWindow({width:1500,height:960,title:'LION Broker — sesja SaaS',show:true});", "win=new BaseWindow({width:1500,height:960,title:'LION Broker — sesja SaaS',show:false});")
    main = replace_once(main, "const saas=new WebContentsView({webPreferences:webPreferences('persist:lion-saas-r19')});", "const saas=new WebContentsView({webPreferences:{...webPreferences('persist:lion-saas-r19'),backgroundThrottling:false}});")
    main = replace_once(main, "app.on('second-instance',()=>{if(win&&!win.isDestroyed()){win.show();win.focus()}});", "app.on('second-instance',()=>{/* Visibility requires explicit operator session control. */});")
    main = replace_once(main, "win.on('closed',()=>app.quit());", "win.on('close',event=>{if(!closing){event.preventDefault();win.hide()}});win.on('closed',()=>{if(!closing)app.quit()});")
    main = replace_once(main, 'let win,views=[],store,canonicalConsumer,server,timer;let closing=false;',
        'let win,loginWindow,sessionControl,views=[],store,canonicalConsumer,server,timer;let closing=false;')
    main = replace_once(main, '  for(const view of views)if(!view.webContents.isDestroyed())view.webContents.close();',
        '  try{loginWindow?.destroy()}catch{};\n  for(const view of views)if(!view.webContents.isDestroyed())view.webContents.close();')
    main = replace_once(main, '  const browser=new EmbeddedBrowser(saas.webContents,PROJECT);', '''  let loginAttached=false;
  const loginLayout=()=>{if(loginAttached&&loginWindow&&!loginWindow.isDestroyed()){const b=loginWindow.getContentBounds();saas.setBounds({x:0,y:0,width:b.width,height:b.height})}};
  const hideLogin=()=>{sessionControl?.record('LOGIN_WINDOW_HIDDEN',{login_window_visible:false});if(loginWindow&&!loginWindow.isDestroyed())loginWindow.hide();if(loginAttached){loginWindow.contentView.removeChildView(saas);win.contentView.addChildView(saas);loginAttached=false;layout()}};
  const presentLogin=()=>{
   if(!loginWindow||loginWindow.isDestroyed()){
    loginWindow=new BaseWindow({width:960,height:820,title:'ChatGPT SaaS — logowanie',show:false});
    loginWindow.on('resize',loginLayout);
    loginWindow.on('close',event=>{if(!closing){event.preventDefault();hideLogin()}});
   }
   if(!loginAttached){win.contentView.removeChildView(saas);loginWindow.contentView.addChildView(saas);loginAttached=true}
   loginLayout();loginWindow.show();loginWindow.focus();
  };
  win.on('show',()=>{sessionControl?.record('PANEL_SHOW_BLOCKED',{panel_visible:true});win.hide()});
  const browser=new EmbeddedBrowser(saas.webContents,PROJECT);''')
    main = replace_once(main, 'server=createHttp({store,token,status}).listen', 'server=createHttp({store,token,status,canonicalConsumer,ingressToken,source,sessionControl}).listen')
    main = replace_once(main, "  const browser=new EmbeddedBrowser(saas.webContents,PROJECT);", "  const browser=new EmbeddedBrowser(saas.webContents,PROJECT);")
    main = replace_once(main, "  canonicalConsumer.stop('RECOVERY_OPERATOR_RESUME_REQUIRED');", "  canonicalConsumer.stop('RECOVERY_OPERATOR_RESUME_REQUIRED');\n  sessionControl=require('./session-control.cjs').createSessionControl({browser,contents:saas.webContents,window:win,selectSaaS:()=>selectRightTab('saas'),projectUrl:PROJECT,consumer:canonicalConsumer});")
    main = replace_once(main, 'projectUrl:PROJECT,consumer:canonicalConsumer});',
        'projectUrl:PROJECT,consumer:canonicalConsumer,presentLogin,hideLogin,debugFile:process.env.LION_STUDIO_DEBUG_FILE||null,loginVisible:()=>!!loginWindow&&!loginWindow.isDestroyed()&&loginWindow.isVisible()});')
    main = replace_once(main, "   saas.setBounds(activeRightTab==='saas'?R:HR);", "   if(!loginWindow?.isVisible())saas.setBounds(activeRightTab==='saas'?R:HR);")
    main = replace_once(main, "    {label:'Przejdź do ChatGPT SaaS',click:()=>selectRightTab('saas')}", "    {label:'Pokaż sesję SaaS (bez nawigacji)',click:()=>{selectRightTab('saas');win.show();win.focus()}},\n    {label:'Otwórz projekt SaaS (bez wysyłania)',click:()=>sessionControl.open({target:'project'}).catch(e=>showInfo('Sesja SaaS',e.message))},\n    {label:'Zaloguj do ChatGPT (operator)',click:()=>sessionControl.open({target:'login'}).catch(e=>showInfo('Sesja SaaS',e.message))},\n    {label:'Stan sesji SaaS (obserwacja UI)',click:async()=>showInfo('Sesja SaaS',JSON.stringify(await sessionControl.observe(),null,2))}")
    main = replace_once(main, "click:()=>{selectRightTab('saas');win.show();win.focus()}", 'click:()=>presentLogin()')
    main = replace_once(main, "root:path.resolve(__dirname,'..','..','..','..')", "root:process.env.LION_RUNTIME_DATA_ROOT||path.resolve(__dirname,'..','..','..','..')")
    main = replace_once(main, "const source={host:", "const source={background_revision:'" + BACKGROUND_REVISION + "',turn_lookup_revision:'" + TURN_LOOKUP_REVISION + "',host:")
    main = replace_once(main, "  const mediatorKey=process.env.LION_MEDIATOR_KEY_FILE?fs.readFileSync(process.env.LION_MEDIATOR_KEY_FILE,'utf8').trim():null;", "  const mediatorHeaders=require('./owner-secret.cjs').createMediatorHeaders({python:process.env.LION_STUDIO_PYTHON,helper:path.join(__dirname,'owner-secret.py')});")
    main = replace_once(main, "request(MC,mediatorKey?{'X-LION-Mediator-Key':mediatorKey}:{},route,method,body)", "request(MC,method==='POST'?mediatorHeaders():{},route,method,body)")
    main = replace_once(main, "mediator_credential_present:!!mediatorKey", "mediator_credential_present:fs.existsSync(process.env.LION_STUDIO_MEDIATOR_DPAPI_FILE||'')")
    main = replace_once(main, "signal:AbortSignal.timeout(5000)", "signal:AbortSignal.timeout(route.endsWith('/respond')?30000:route.endsWith('/claim')?10000:5000)")
    main = replace_once(main, "  canonicalConsumer.stop('RECOVERY_OPERATOR_RESUME_REQUIRED');", "  canonicalConsumer.exactMediatorReady=()=>{mediatorHeaders();return true};\n  canonicalConsumer.stop('RECOVERY_OPERATOR_RESUME_REQUIRED');")
    main = replace_once(main, "try{await canonicalConsumer?.tick()}finally", "try{try{await canonicalConsumer?.reconcileExactResponsesOnly({limit:4})}catch{canonicalConsumer.lastError='EXACT_RESPONSE_RELAY_CHECK_FAILED'}await canonicalConsumer?.tick()}finally")
    start, end = main.index('  const safeResume=async()=>{'), main.index('  const knownRepos=', main.index('  const safeResume=async()=>{'))
    main = main[:start] + "  const safeResume=async()=>{await showInfo('Scoped SaaS bridge','Ten profil pozostaje wstrzymany. Studio może zlecić wyłącznie jedno dokładnie przypięte żądanie; automatyczne opróżnianie kolejki jest wyłączone.');};\n" + main[end:]
    main = replace_once(main, "label:'Wznów relay po rozliczeniu turnów'", "label:'Pojedyncze żądania SaaS ze Studio'")
    result['src/main.cjs'] = main.encode('utf-8')
    consumer = files['src/canonical-conversation-consumer.cjs'].decode('utf-8')
    # A USER message freezes its own context. A new native bridge belongs to
    # the current conversation binding, whose context digest can differ.
    consumer = replace_once(consumer, '   context_snapshot_digest:candidate.context_digest,', '   context_snapshot_digest:candidate.binding_context_digest,')
    consumer = replace_once(consumer, f"  'Target host: {hostname}.',", f"  'Target host: Linux {hostname}. Use SentinelX host_id {linux_host}; the Windows {hostname} host is a different agent.',")
    consumer = replace_once(consumer, f"  '1. Call SentinelX sentinel_exec on {hostname} with command exactly:',", f"  '1. Call SentinelX sentinel_exec with host_id {linux_host} and command exactly:',")
    consumer = replace_once(consumer, f"  '3. Call SentinelX sentinel_exec on {hostname} again with command:',", f"  '3. Call SentinelX sentinel_exec with host_id {linux_host} again and command:',")
    consumer = replace_once(consumer, '\nmodule.exports={\n CanonicalConversationSaaSConsumer,', "\nrequire('./scoped-dispatch.cjs').installScopedDispatch(CanonicalConversationSaaSConsumer);\nmodule.exports={\n CanonicalConversationSaaSConsumer,")
    for state in ('PROVISIONING', 'DISPATCHING'):
        before = "()=>this.dispatchMap[rid]?.state==='" + state + "'"
        after = "()=>this.dispatchMap[rid]?.state==='" + state + "'&&(!this.exactDispatchDeadline||this.now()<this.exactDispatchDeadline)"
        consumer = replace_once(consumer, before, after)
    result['src/canonical-conversation-consumer.cjs'] = consumer.encode('utf-8')
    result['src/http.cjs'] = (HERE / 'scoped-http-r16_5.cjs').read_bytes()
    for name in ('scoped-dispatch.cjs', 'session-control.cjs', 'startup-preflight.cjs',
                 'exact-turn-lookup.cjs', 'exact-relay.cjs', 'owner-secret.cjs', 'owner-secret.py'):
        result['src/' + name] = (HERE / ('session-control-r16_5.cjs' if name == 'session-control.cjs' else name)).read_bytes()
    private_helper = HERE.parents[1] / "configs" / "browser-owner-helper.local.py"
    if private_helper.is_file():
        helper_bytes = no_links(private_helper).read_bytes()
        if sha(helper_bytes) != "cb01ddfd07919d387bd5e1393089d5721a72da39e21f4e15d14ae1f31fd278fd":
            raise ValueError("BROWSER_PRIVATE_HELPER_HASH_MISMATCH")
        result["src/owner-secret.py"] = helper_bytes
    return result


def desired(workspace):
    source = no_links(EXPECTED_SOURCE.absolute())
    pin_bytes = (HERE / 'installed_source_pins.json').read_bytes()
    if sha(pin_bytes) != PIN_SHA:
        raise ValueError('BROWSER_SOURCE_PIN_MANIFEST_CHANGED')
    pins = json.loads(pin_bytes)
    if pins['file_count'] != 38 or len(pins['files']) != 38:
        raise ValueError('BROWSER_SOURCE_PIN_COUNT')
    files, total = {}, 0
    for item in pins['files']:
        name = item['path']
        rel = PurePosixPath(name)
        if rel.is_absolute() or any(p in ('', '.', '..', 'node_modules', '.git') for p in name.split('/')) or '\\' in name or ':' in name:
            raise ValueError('BROWSER_SOURCE_PIN_PATH')
        file = no_links(source.joinpath(*rel.parts))
        if not file.is_file() or file.stat().st_size > 1024 * 1024:
            raise ValueError('BROWSER_SOURCE_FILE_MISSING_OR_TOO_LARGE: ' + name)
        data = file.read_bytes(); total += len(data)
        if sha(data) != item['sha256'] or len(data) != item['bytes']:
            raise ValueError('BROWSER_ORIGINAL_SOURCE_DRIFT: ' + name)
        if total > 4 * 1024 * 1024:
            raise ValueError('BROWSER_SOURCE_TOTAL_LIMIT')
        files[name] = data
    patched = patch_sources(files)
    hashes = {name: sha(data) for name, data in sorted(patched.items())}
    profile = sha(canonical({'schema': SCHEMA, 'source_pin_sha256': PIN_SHA, 'files': hashes, 'electron_sha256': ELECTRON_SHA}).encode())
    profile_pin = no_links(HERE / 'scoped_profile_r16_5.json')
    if not profile_pin.is_file() or profile_pin.stat().st_size > 16384:
        raise ValueError('BROWSER_PROFILE_PIN_REQUIRED')
    pin_bytes = profile_pin.read_bytes()
    if sha(pin_bytes) != PROFILE_PIN_SHA:
        raise ValueError('BROWSER_PROFILE_PIN_CHANGED')
    expected = json.loads(pin_bytes)
    if (expected.get('schema') != 'lion.scoped-browser-profile/v1'
            or expected.get('background_revision') != BACKGROUND_REVISION
            or expected.get('profile_digest') != profile or expected.get('files') != hashes
            or expected.get('source_pin_sha256') != PIN_SHA or expected.get('electron_sha256') != ELECTRON_SHA
            or expected.get('file_count') != len(hashes) or expected.get('main_sha256') != hashes['src/main.cjs']):
        raise ValueError('BROWSER_PROFILE_OUTPUT_DRIFT')
    target = workspace / 'runtime' / 'browser_bridge' / profile[:24] / 'browser_broker'
    receipt = {'schema': SCHEMA, 'profile_digest': profile, 'source_root': str(source), 'source_pin_sha256': PIN_SHA,
               'copy_root': str(target), 'files': hashes, 'file_count': len(hashes), 'bytes': sum(map(len, patched.values())),
               'main_sha256': hashes['src/main.cjs'], 'electron_sha256': ELECTRON_SHA,
               'background_revision': BACKGROUND_REVISION, 'startup_visibility': 'HIDDEN', 'saas_background_throttling': False,
               'scope': 'PAUSED_EXACT_ONE_REQUEST_ONLY', 'automatic_queue_dispatch': False, 'launch_performed': False,
               'credentials_read': False, 'source_original_modified': False, 'authority_effect': 'NONE'}
    return target, patched, receipt


def verify_copy(target, files):
    no_links(target)
    actual = {p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file()}
    if actual != set(files):
        raise ValueError('BROWSER_PREPARED_COPY_FILE_SET_CHANGED')
    for name, digest in files.items():
        file = no_links(target / name)
        if sha(file.read_bytes()) != digest:
            raise ValueError('BROWSER_PREPARED_COPY_DRIFT: ' + name)


def predecessor(pointer, expected, workspace):
    """Recognize the exact published predecessor; preserve unknown local state."""
    if not pointer.exists():
        return None
    if not pointer.is_file() or pointer.stat().st_size > 32768:
        raise ValueError('BROWSER_PREPARED_POINTER_CONFLICT')
    value = json.loads(pointer.read_text(encoding='utf-8'))
    if value == expected:
        return None
    known = {
        '62cb532656d7edc6a0c60797a06382a4483782fbc9ad916982597e9a3e8b3198': ('377105451be72db61bf7063bf95d7e55376657394daf725579dd001285f7fa9a',45,'R16_4'),
        '69699cf7e22e672ad34fde73ae638db4b9bb8c8aa3b1d0ef4cb2a5e8ec310f25': ('45c2efed36898ef63061361852054cf58c0674ec992dada64c8f2ca704a512fe', 45, 'R16_2'),
        PREDECESSOR_PROFILE: (PREDECESSOR_MAIN, 39, 'R8_2'),
        PREDECESSOR_R9_PROFILE: (PREDECESSOR_R9_MAIN, 41, 'R9'),
        PREDECESSOR_R9_3_PROFILE: (PREDECESSOR_R9_3_MAIN, 45, 'R9_3_R16_1'),
    }
    legacy = known.get(value.get('profile_digest'))
    if legacy is None:
        raise ValueError('BROWSER_PREPARED_POINTER_CONFLICT')
    old_main, old_count, _ = legacy
    if (value.get('schema') != SCHEMA
            or value.get('main_sha256') != old_main or value.get('source_pin_sha256') != PIN_SHA
            or value.get('source_root') != str(no_links(EXPECTED_SOURCE.absolute()))
            or value.get('electron_sha256') != ELECTRON_SHA or value.get('file_count') != old_count
            or value.get('automatic_queue_dispatch') is not False):
        raise ValueError('BROWSER_PREPARED_POINTER_CONFLICT')
    files = value.get('files')
    if not isinstance(files, dict) or len(files) != old_count or files.get('src/main.cjs') != old_main:
        raise ValueError('BROWSER_PREPARED_POINTER_CONFLICT')
    digest = sha(canonical({'schema': SCHEMA, 'source_pin_sha256': PIN_SHA, 'files': files, 'electron_sha256': ELECTRON_SHA}).encode())
    target = workspace / 'runtime' / 'browser_bridge' / digest[:24] / 'browser_broker'
    if digest != value['profile_digest'] or value.get('copy_root') != str(target):
        raise ValueError('BROWSER_PREPARED_POINTER_CONFLICT')
    verify_copy(target, files)
    return value


def control_port_open():
    connection = socket.socket()
    try:
        connection.settimeout(.4)
        return connection.connect_ex(('127.0.0.1', 8794)) == 0
    finally:
        connection.close()


def prepare(workspace, apply=False):
    owner_guard()
    workspace = workspace_path(workspace)
    target, files, receipt = desired(workspace)
    pointer = no_links(workspace / 'runtime' / 'browser_bridge' / 'prepared.json')
    previous = predecessor(pointer, receipt, workspace)
    if previous and control_port_open():
        raise ValueError('BROWSER_PREVIOUS_BRIDGE_STILL_RUNNING_CLOSE_OWN_WINDOW')
    if target.exists():
        verify_copy(target, receipt['files'])
        if pointer.is_file() and previous is None:
            return {**receipt, 'status': 'ALREADY_PREPARED', 'mode': 'APPLY' if apply else 'PLAN'}
    if not apply:
        previous_label = 'R16_4' if previous and previous['profile_digest'] == '62cb532656d7edc6a0c60797a06382a4483782fbc9ad916982597e9a3e8b3198' else 'R16_2' if previous and previous['profile_digest'] == '69699cf7e22e672ad34fde73ae638db4b9bb8c8aa3b1d0ef4cb2a5e8ec310f25' else 'R9_3_R16_1' if previous and previous['profile_digest'] == PREDECESSOR_R9_3_PROFILE else 'R9' if previous and previous['profile_digest'] == PREDECESSOR_R9_PROFILE else 'R8_2'
        return {**receipt, 'status': 'UPDATE_PREPARED_FROM_' + previous_label if previous else 'PLANNED', 'mode': 'PLAN',
                **({'previous_profile_digest': previous['profile_digest'], 'previous_copy_preserved': True} if previous else {})}
    parent = target.parent
    parent.parent.mkdir(parents=True, exist_ok=True)
    no_links(parent.parent)
    staged = Path(tempfile.mkdtemp(prefix='.prepare-', dir=parent.parent))
    pointer_staged = None
    try:
        staged_copy = staged / 'browser_broker'
        for name, data in files.items():
            file = staged_copy / name
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open('xb') as handle:
                handle.write(data); handle.flush(); os.fsync(handle.fileno())
        verify_copy(staged_copy, receipt['files'])
        if parent.exists():
            verify_copy(target, receipt['files'])
        else:
            staged.rename(parent)
        if previous:
            # Compare again immediately before the only replace. The old immutable
            # copy remains available; changed/unknown pointers are never adopted.
            if json.loads(pointer.read_text(encoding='utf-8')) != previous:
                raise ValueError('BROWSER_PREPARED_POINTER_CONFLICT')
            verify_copy(Path(previous['copy_root']), previous['files'])
            descriptor, temporary = tempfile.mkstemp(prefix='.prepared-', suffix='.json', dir=pointer.parent)
            pointer_staged = Path(temporary)
            with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
                handle.write(canonical(receipt) + '\n'); handle.flush(); os.fsync(handle.fileno())
            if json.loads(pointer.read_text(encoding='utf-8')) != previous:
                raise ValueError('BROWSER_PREPARED_POINTER_CONFLICT')
            os.replace(pointer_staged, pointer)
        elif pointer.exists():
            if json.loads(pointer.read_text(encoding='utf-8')) != receipt:
                raise ValueError('BROWSER_PREPARED_POINTER_CONFLICT')
        else:
            with pointer.open('x', encoding='utf-8') as handle:
                handle.write(canonical(receipt) + '\n'); handle.flush(); os.fsync(handle.fileno())
        previous_label = 'R16_4' if previous and previous['profile_digest'] == '62cb532656d7edc6a0c60797a06382a4483782fbc9ad916982597e9a3e8b3198' else 'R16_2' if previous and previous['profile_digest'] == '69699cf7e22e672ad34fde73ae638db4b9bb8c8aa3b1d0ef4cb2a5e8ec310f25' else 'R9_3_R16_1' if previous and previous['profile_digest'] == PREDECESSOR_R9_3_PROFILE else 'R9' if previous and previous['profile_digest'] == PREDECESSOR_R9_PROFILE else 'R8_2'
        return {**receipt, 'status': 'UPDATED_PREPARED_FROM_' + previous_label if previous else 'PREPARED', 'mode': 'APPLY',
                **({'previous_profile_digest': previous['profile_digest'], 'previous_copy_preserved': True} if previous else {})}
    finally:
        if staged.exists():
            shutil.rmtree(staged)
        if pointer_staged and pointer_staged.exists():
            pointer_staged.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    try:
        result = prepare(args.workspace, args.apply)
    except (ValueError, OSError, KeyError) as error:
        print(canonical({'schema': SCHEMA, 'status': 'BLOCKED', 'error': str(error), 'launch_performed': False, 'credentials_read': False}))
        return 2
    print(canonical(result))
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
