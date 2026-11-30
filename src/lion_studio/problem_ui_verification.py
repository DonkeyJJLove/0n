"""A finite declarative DOM observer over exact owner-bound UI bytes.

The trusted runner reuses the existing Electron engine in a temporary hidden
sandbox with no Node, credentials, project backend, generated evaluator or
network. The model supplies selectors, input data and predicates, never JS.
This is scoped UI evidence, not a generic script executor or goal authority.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path, PurePosixPath
import json
import os
import re
import subprocess
import sys
import tempfile

from .communication_contracts import validate
from .store import ConflictError, digest
from . import development_cad_verification as cad

POLICY = 'DECLARATIVE_UI_NATIVE_BROWSER_V1'
DATA = Path(__file__).with_name('data')
ASSETS = ('declarative-ui-main.cjs', 'declarative-ui-observer.js', 'declarative-ui-guardian.py', 'cad-verification-fixture.js', 'cad-geometry-contract.mjs', 'studio-communication-fixture.js')
OWNER_MODULES = ('problem_ui_verification.py','problem_verifiers.py','communication_contracts.py',
    'development_cad_verification.py','owned_runtime.py','store.py')
ENGINE = cad.ENGINE
ENGINE_SHA256 = cad.ENGINE_SHA256
EXCLUDED = 'tests/fixtures/automatic_context_r16_7_5.html'
MAX_FILES, MAX_FILE_BYTES, MAX_TOTAL_BYTES = 16, 524288, 1048576
PROPERTIES = ('visible', 'text', 'value', 'count', 'rect.x', 'rect.y', 'rect.width', 'rect.height', 'style', 'attribute')
OPS = ('equals', 'not_equals', 'contains', 'not_contains', 'gte', 'lte', 'delta_gte', 'abs_delta_gte', 'ratio_to_original_gte')
ACTIONS = ('click', 'drag', 'key', 'input', 'wait')
KEYS = ('Enter', 'Space', 'Escape', 'Tab', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End')
STUDIO_PATHS = ('src/lion_studio/web/communication-devices.js', 'src/lion_studio/web/communication-devices.css')


def configuration_schema():
    string = lambda n: {'type':'string','minLength':1,'maxLength':n}
    obj = lambda props, required=(): {'type':'object','properties':props,'required':list(required),'additionalProperties':False}
    # Conditional action/predicate fields are checked semantically by
    # specification(). The app's bounded schema vocabulary has no oneOf.
    action = obj({'action':{'type':'string','enum':list(ACTIONS)}, 'selector':string(200),
        'dx':{'type':'number','minimum':-2000,'maximum':2000}, 'dy':{'type':'number','minimum':-2000,'maximum':2000},
        'key':{'type':'string','enum':list(KEYS)}, 'value':{'type':'string','maxLength':1000},
        'ms':{'type':'integer','minimum':0,'maximum':500}}, ['action'])
    assertion = obj({'id':{**string(60),'description':'Alphanumeric, underscore or hyphen; unique within this case.'},'selector':string(200),
        'property':{'type':'string','enum':list(PROPERTIES)},'name':string(80),
        'op':{'type':'string','enum':list(OPS)}, 'value':{'type':'object','additionalProperties':True}},
        ['id','selector','property','op','value'])
    # Preserve primitive predicates without an invented union-type schema:
    # expected is a single-field object with exactly one typed field.
    assertion['properties']['value']=obj({'text':{'type':'string','maxLength':2000},
        'number':{'type':'number','minimum':-10000000,'maximum':10000000},'boolean':{'type':'boolean'}})
    # Case ids are owner-bound to goal-agenda EVIDENCE ids. Both sides must
    # accept exactly the same bounded identity, without a lossy translation.
    case=obj({'id':string(80),'actions':{'type':'array','maxItems':8,'items':action},
        'assertions':{'type':'array','maxItems':8,'items':assertion}},['id','actions','assertions'])
    return obj({'surface':obj({'kind':{'type':'string','enum':['HTML','CAD_CONTROLS','STUDIO_COMMUNICATION']},'entry':string(1000),
        'assets':{'type':'array','maxItems':MAX_FILES,'items':string(1000)},'ready_selector':string(200)},['kind']),
        'viewport':obj({'width':{'type':'integer','minimum':320,'maximum':1920},
            'height':{'type':'integer','minimum':200,'maximum':1200}},['width','height']),
        'cases':{'type':'array','maxItems':8,'items':case}},['surface','viewport','cases'])


def generation_schema(obligation_ids, source_paths=(), baseline_paths=None):
    """A typed generation view of the existing observer contract.

    The public owner still validates configuration_schema/specification. This
    view removes combinations which that same owner would necessarily reject;
    it supplies neither selectors, assertions nor observed outcomes.
    """
    value=configuration_schema(); props=value['properties']
    surface=props['surface']; sp=surface['properties']
    def variant(fields, required):
        return {'type':'object','properties':deepcopy(fields),'required':list(required),'additionalProperties':False}
    paths=sorted({p for p in source_paths if isinstance(p,str) and
        p.lower().endswith(('.html','.htm','.js','.mjs','.css','.json','.svg'))})
    html=variant({**sp,'kind':{'type':'string','enum':['HTML']}},['kind','entry','assets'])
    entries=[p for p in paths if p.lower().endswith(('.html','.htm'))]
    if paths:
        html['properties']['assets']['items']={'type':'string','enum':paths}
        if entries:html['properties']['entry']={'type':'string','enum':entries}
    html['properties']['assets']['minItems']=1
    cad_surface=variant({k:sp[k] for k in ('kind','ready_selector')},['kind'])
    cad_surface['properties']['kind']={'type':'string','enum':['CAD_CONTROLS']}
    surfaces=([html] if entries or not source_paths else [])+([cad_surface] if set(cad.PATHS)<=set(source_paths) or not source_paths else [])
    studio_surface=variant({k:sp[k] for k in ('kind','ready_selector')},['kind'])
    studio_surface['properties']['kind']={'type':'string','enum':['STUDIO_COMMUNICATION']}
    if STUDIO_PATHS[0] in source_paths or not source_paths:surfaces.append(studio_surface)
    props['surface']={'oneOf':surfaces}
    ratio_available=(baseline_paths is None or
        set(entries)<=set(baseline_paths) and (cad_surface not in surfaces or set(cad.PATHS)<=set(baseline_paths)))
    cases=props['cases']; cases['minItems']=1
    case=cases['items']; case['properties']['id']={'type':'string','enum':list(obligation_ids)}
    actions=case['properties']['actions']; base=actions['items']['properties']
    fields={'click':['selector'],'drag':['selector','dx','dy'],'key':['selector','key'],
        'input':['selector','value'],'wait':['ms']}
    actions['items']={'oneOf':[variant({'action':{'type':'string','enum':[kind]},
        **{key:base[key] for key in keys}},['action',*keys]) for kind,keys in fields.items()]}
    assertions=case['properties']['assertions']; assertions['minItems']=1
    base=assertions['items']['properties']; choices=[]
    base['id']['pattern']=r'^[A-Za-z0-9_-]{1,60}$'
    base['name']['pattern']=r'^[A-Za-z][A-Za-z0-9_-]{0,79}$'
    for properties,kind,ops,named in [
        (['visible'],'boolean',['equals','not_equals'],False),
        (['count','rect.x','rect.y','rect.width','rect.height'],'number',
            [o for o in OPS if o not in {'contains','not_contains'} and (o!='ratio_to_original_gte' or ratio_available)],False),
        (['text','value'],'text',['equals','not_equals','contains','not_contains'],False),
        (['style','attribute'],'text',['equals','not_equals','contains','not_contains'],True)]:
        expected=base['value']['properties'][kind]
        # Bounded observer strings are at most 1000 characters.
        if kind=='text':expected={**expected,'maxLength':1000}
        fields={'id':base['id'],'selector':base['selector'],
            'property':{'type':'string','enum':properties},'op':{'type':'string','enum':ops},
            'value':variant({kind:expected},[kind])}
        if named:fields['name']=base['name']
        choices.append(variant(fields,list(fields)))
    assertions['items']={'oneOf':choices}
    return value


CONTRACT = {'policy':POLICY,'scope':'Declared DOM observations and native input against exact pinned/candidate HTML/JS/CSS assets; no project backend or whole-application claim.',
    'surfaces':['HTML','CAD_CONTROLS','STUDIO_COMMUNICATION'],
    'studio_surface':{'required_source':STUDIO_PATHS[0],'optional_pinned_style':STUDIO_PATHS[1],
        'host':'Owner-fixed shell, empty read-only communication catalog; real production module. No scene selection or backend effects.',
        'entry_action':'Click #communication-devices-button to open the actual dialog; module initially mounted, dialog initially closed.',
        'scope':'Panel rendering, tabs, dialog and empty-catalog behavior only; no backend or generation integration proof.'},
    'actions':list(ACTIONS), 'properties':list(PROPERTIES),'predicates':list(OPS),
    'expected_value':'Exactly one of {text:string}, {number:finite number}, {boolean:boolean}.',
    'assertion_identity':'Each assertion.id must be distinct within its case and match [A-Za-z0-9_-]{1,60}; it is separate from case.id.',
    'property_semantics':{'text':'DOM textContent; use for displayed element text.',
        'value':'Native element.value; use for form/output values.',
        'attribute':'DOM getAttribute(name); name is an actual attribute identifier, never an assertion label.',
        'style':'Computed CSS getPropertyValue(name); name is an actual CSS property identifier.',
        'visible':'Boolean visibility of exactly one element; count observes the number of matching elements.',
        'rect':'Native element bounding rectangle; delta predicates compare before/after the declared events.'},
    'limits':{'files':MAX_FILES,'file_bytes':MAX_FILE_BYTES,'total_bytes':MAX_TOTAL_BYTES,'cases':8,
        'actions_per_case':8,'assertions_per_case':8,'total_actions':32,'total_assertions':32,'total_wait_ms':1000,'seconds':45},
    'engine':'Existing SHA-pinned Electron; hidden, temporary profile, sandbox/context isolation, no Node/preload; exact loopback assets, non-forwarding proxy, external DNS and non-proxied WebRTC UDP disabled.',
    'observation_world':'Trusted isolated JavaScript world; candidate cannot replace observer globals.',
    'lifetime':'Finite private Windows job (POSIX private session only in isolated qualification); parent EOF/deadline closes only owned descendants. Exact engine-exit receipt required.',
    'qualification':'SCOPED_DECLARATIVE_UI_OBSERVATION;FIXTURE_ENVIRONMENT;NOT_ARBITRARY_TEST_EXECUTION_OR_GENERAL_GOAL_PROOF'}


def _path(value, *, asset=True):
    if type(value) is not str or not value or len(value)>1000 or '\\' in value or '\0' in value:
        raise ValueError('UI_SCENARIO_PATH')
    # This check deliberately precedes filesystem metadata/access.
    if value.casefold()==EXCLUDED.casefold():raise ValueError('UI_SCENARIO_EXCLUDED_FIXTURE')
    parts=PurePosixPath(value).parts
    if value.startswith('/') or ':' in value or any(p in {'','..','.'} for p in value.split('/')) or not parts:
        raise ValueError('UI_SCENARIO_PATH')
    if asset and PurePosixPath(value).suffix.lower() not in {'.html','.htm','.js','.mjs','.css','.json','.svg'}:
        raise ValueError('UI_SCENARIO_ASSET_TYPE')
    return value


def specification(value):
    validate(value,configuration_schema(),'ui_scenario')
    if not value['cases']:raise ValueError('UI_SCENARIO_CASES_REQUIRED')
    surface=value['surface']
    if surface['kind']=='HTML':
        if not {'entry','assets'}<=set(surface):raise ValueError('UI_SCENARIO_HTML_ENTRY_AND_ASSETS_REQUIRED')
        entry=_path(surface['entry']);assets=[_path(p) for p in surface['assets']]
        if not entry.lower().endswith(('.html','.htm')) or entry not in assets:
            raise ValueError('UI_SCENARIO_HTML_ENTRY_REQUIRED')
        if len({p.casefold() for p in assets})!=len(assets):raise ValueError('UI_SCENARIO_DUPLICATE_ASSET')
    elif set(surface)-{'kind','ready_selector'}:raise ValueError('UI_SCENARIO_CAD_SCOPE_IS_OWNER_FIXED')
    ids=set();actions=0;wait=0;assertions=0
    for case_index,case in enumerate(value['cases']):
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}',case['id']) or case['id'] in ids:
            raise ValueError('UI_SCENARIO_CASE_ID')
        ids.add(case['id'])
        if not case['assertions']:raise ValueError('UI_SCENARIO_ASSERTIONS_REQUIRED')
        assertion_ids=set()
        for assertion_index,assertion in enumerate(case['assertions']):
            assertions+=1
            if assertion['id'] in assertion_ids:
                raise ValueError(f'UI_SCENARIO_ASSERTION_ID: cases/{case_index}/assertions/{assertion_index}/id; duplicate within case; choose a distinct assertion id')
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,60}',assertion['id']):
                raise ValueError(f'UI_SCENARIO_ASSERTION_ID: cases/{case_index}/assertions/{assertion_index}/id; expected [A-Za-z0-9_-]')
            assertion_ids.add(assertion['id'])
            expected=assertion['value']
            if len(expected)!=1:raise ValueError('UI_SCENARIO_EXPECTED_VALUE_ONE_TYPE')
            if assertion['property'] in {'style','attribute'}:
                if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,79}',assertion.get('name','')):
                    raise ValueError('UI_SCENARIO_PROPERTY_NAME')
            elif 'name' in assertion:raise ValueError('UI_SCENARIO_UNEXPECTED_PROPERTY_NAME')
            if assertion['op'] in {'gte','lte','delta_gte','abs_delta_gte','ratio_to_original_gte'} and 'number' not in expected:
                raise ValueError('UI_SCENARIO_NUMERIC_PREDICATE')
            if assertion['op'] in {'contains','not_contains'} and 'text' not in expected:raise ValueError('UI_SCENARIO_TEXT_PREDICATE')
        for action in case['actions']:
            kind=action['action'];required={'click':{'selector'},'drag':{'selector','dx','dy'},
                'key':{'selector','key'},'input':{'selector','value'},'wait':{'ms'}}[kind]
            if set(action)!={'action'}|required:raise ValueError('UI_SCENARIO_ACTION_FIELDS:'+kind)
            actions+=1;wait+=action.get('ms',0)
    if actions>32 or wait>1000 or assertions>32:raise ValueError('UI_SCENARIO_ACTION_BUDGET')
    return deepcopy(value)


def provider():
    if os.name!='nt' or not ENGINE.is_file():return None
    return {'id':POLICY,'kind':'BEHAVIOR','contract':deepcopy(CONTRACT),
        'engine_sha256':ENGINE_SHA256,'implementation_sha256':{
            **{n:sha256((DATA/n).read_bytes()).hexdigest() for n in ASSETS},
            **{n:sha256(Path(__file__).with_name(n).read_bytes()).hexdigest() for n in OWNER_MODULES}}}


def supports(run):
    names=set(run.get('source_baseline',{}))|{c['path'] for c in run.get('candidate_changes',[])}
    return provider() is not None and (set(cad.PATHS)<=names or STUDIO_PATHS[0] in names
        or any(n.lower().endswith(('.html','.htm')) for n in names))


def check_currentness():
    """A cache read observes the same engine identity without re-executing it."""
    if provider() is None:raise ValueError('UI_SCENARIO_ENGINE_UNAVAILABLE')
    if sha256(ENGINE.read_bytes()).hexdigest()!=ENGINE_SHA256:raise ConflictError('UI_SCENARIO_ENGINE_CHANGED')


def prepare_input(run,configuration):
    spec=specification(configuration)
    pins={r['path']:r['sha256'] for r in run['source_pins']};before=run['source_baseline'];after=deepcopy(before)
    seen=set()
    for change in run.get('candidate_changes',[]):
        p=_path(change['path'],asset=False);expected=change['expected_sha256']
        if p in seen:raise ValueError('UI_SCENARIO_DUPLICATE_CHANGE')
        seen.add(p)
        if expected is None:
            if p in before:raise ValueError('UI_SCENARIO_NEW_FILE_ALREADY_EXISTS')
        elif pins.get(p)!=expected:raise ValueError('UI_SCENARIO_CHANGE_PIN_MISMATCH')
        after[p]=change['content']
    if spec['surface']['kind']=='CAD_CONTROLS':selected=list(cad.PATHS)
    elif spec['surface']['kind']=='STUDIO_COMMUNICATION':
        selected=[STUDIO_PATHS[0]]+[p for p in STUDIO_PATHS[1:] if p in after]
    else:selected=spec['surface']['assets']
    for p in selected:
        _path(p)
        if p not in after or type(after[p]) is not str or '\0' in after[p]:raise ValueError('UI_SCENARIO_ASSET_NOT_BOUND:'+p)
        if p in before and (pins.get(p)!=sha256(before[p].encode()).hexdigest()):
            raise ValueError('UI_SCENARIO_SOURCE_PIN_MISMATCH')
    if (len(selected)>MAX_FILES or any(len(group[p].encode())>MAX_FILE_BYTES for group in (before,after) for p in selected if p in group)
            or any(sum(len(group[p].encode()) for p in selected if p in group)>MAX_TOTAL_BYTES for group in (before,after))):
        raise ValueError('UI_SCENARIO_FILE_BUDGET')
    baseline={p:before[p] for p in selected if p in before}
    candidate={p:after[p] for p in selected}
    if any(a['op']=='ratio_to_original_gte' for c in spec['cases'] for a in c['assertions']):
        if (spec['surface']['kind']=='HTML' and spec['surface']['entry'] not in baseline
                or spec['surface']['kind']=='CAD_CONTROLS' and not set(cad.PATHS)<=set(baseline)
                or spec['surface']['kind']=='STUDIO_COMMUNICATION' and STUDIO_PATHS[0] not in baseline):
            raise ValueError('UI_SCENARIO_ORIGINAL_NOT_AVAILABLE')
    payload={'schema':'lion.declarative-ui-input/v1','baseline':baseline,'candidate':candidate,'specification':spec}
    return payload


def _validate_observed(observed,payload,request):
    ids=[c['id'] for c in payload['specification']['cases']]
    if (type(observed) is not dict or observed.get('schema')!='lion.declarative-ui-result/v1'
            or observed.get('request_digest')!=request or observed.get('status') not in {'PASS','FAIL'}
            or type(observed.get('cases')) is not list or len(observed['cases'])!=len(ids)
            or [c.get('case') for c in observed['cases']]!=ids
            or any(c.get('status') not in {'PASS','FAIL'} for c in observed['cases'])
            or observed['status']!=('FAIL' if any(c['status']=='FAIL' for c in observed['cases']) else 'PASS')
            or observed.get('network_policy')!='EXACT_LOOPBACK_ASSETS;NON_FORWARDING_PROXY;NO_EXTERNAL_DNS;NO_NON_PROXIED_UDP'
            or any(observed.get(k) is not v for k,v in {'renderer_hidden':True,'sandbox':True,
                'temporary_profile':True,'external_network_allowed':False,'isolated_observer':True}.items())):
        raise ValueError('UI_SCENARIO_BROWSER_RESULT_INVALID')
    for case,spec in zip(observed['cases'],payload['specification']['cases']):
        if ('measurement_status' in case and case['measurement_status'] not in {'NONE','PARTIAL','COMPLETE'}
                or case['status']=='PASS' and case.get('measurement_status','COMPLETE')!='COMPLETE'):
            raise ValueError('UI_SCENARIO_CASE_MEASUREMENT_INVALID')
        if case['status']=='PASS' and (type(case.get('assertions')) is not list
                or len(case['assertions'])!=len(spec['assertions'])
                or [x.get('id') for x in case['assertions']]!=[x['id'] for x in spec['assertions']]
                or any(x.get('status')!='PASS' for x in case['assertions'])):
            raise ValueError('UI_SCENARIO_CASE_ASSERTIONS_INVALID')
    return observed


class OwnedProcessError(ValueError):
    def __init__(self,reason,receipt=None):
        super().__init__(reason)
        self.receipt=receipt


def _execute(stage,request):
    """One finite existing-owner lifetime scope; no process-name/PID search."""
    command=[sys.executable,'-I','-B',str(stage/'declarative-ui-guardian.py'),str(ENGINE),str(stage/ASSETS[0])]
    env={k:v for k,v in os.environ.items() if k.upper() not in {'NODE_OPTIONS','NODE_PATH','ELECTRON_RUN_AS_NODE','ELECTRON_ENABLE_LOGGING'}}
    flags={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {'start_new_session':True}
    process=subprocess.Popen(command,cwd=stage,env=env,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,close_fds=True,shell=False,**flags)
    try:
        try:process.wait(timeout=45)
        except subprocess.TimeoutExpired:
            process.stdin.close()
            try:process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                # This exact guardian is owned by this call. Windows job
                # handles close on death and terminate its descendants.
                process.kill();process.wait(timeout=2)
            raise ValueError('UI_SCENARIO_OWNED_PROCESS_DEADLINE')
    finally:
        if process.stdin and not process.stdin.closed:process.stdin.close()
    receipt_path=stage/'process_exit.json'
    if not receipt_path.is_file() or receipt_path.stat().st_size>131072:raise OwnedProcessError('UI_SCENARIO_ENGINE_EXIT_UNKNOWN')
    receipt=json.loads(receipt_path.read_text('utf-8'))
    if (receipt.get('schema')!='lion.bounded-ui-process/v1' or receipt.get('request_digest')!=request
            or receipt.get('private_lifetime_scope') is not True or receipt.get('stop_reason')!='COMPLETED'
            or type(receipt.get('engine_exit_code')) is not int or receipt['engine_exit_code']!=0
            or receipt.get('scope_kind')!=('WINDOWS_PRIVATE_JOB' if os.name=='nt' else 'POSIX_PRIVATE_SESSION')):
        raise OwnedProcessError('UI_SCENARIO_ENGINE_EXIT_NOT_CONFIRMED:'+str(receipt.get('stop_reason'))+';code='+str(receipt.get('engine_exit_code')),receipt)
    return receipt


def verify(run,configuration):
    payload=prepare_input(run,configuration)
    actual=provider();base={'policy':POLICY,'candidate_digest':digest(run['candidate_changes']),
        'source_pins_digest':digest(run['source_pins']),'scenario_digest':digest(payload['specification']),
        'contract':deepcopy(CONTRACT),'qualification':CONTRACT['qualification']}
    if actual is None:return {**base,'status':'UNAVAILABLE','cases':[],'findings':['UI_SCENARIO_ENGINE_UNAVAILABLE']}
    check_currentness()
    request=digest({'input':payload,'provider':actual,'candidate_digest':base['candidate_digest'],'source_pins':run['source_pins']})
    payload['request_digest']=request
    process_scope=None
    browser_error=None
    runner_trace=None
    value=None
    try:
        with tempfile.TemporaryDirectory(prefix='lion-ui-scenario-') as directory:
            stage=Path(directory)
            for name in ASSETS:(stage/name).write_bytes((DATA/name).read_bytes())
            (stage/'owned_runtime.py').write_bytes(Path(__file__).with_name('owned_runtime.py').read_bytes())
            (stage/'input.json').write_text(json.dumps(payload,ensure_ascii=True),encoding='utf-8')
            try:process_scope=_execute(stage,request)
            except OwnedProcessError as error:
                process_scope=error.receipt
                diagnostic=stage/'result.json'
                if diagnostic.is_file() and diagnostic.stat().st_size<=196608:
                    try:browser_error=json.loads(diagnostic.read_text('utf-8'))
                    except (ValueError,OSError):pass
                raise
            finally:
                trace_path=stage/'trace.json'
                if trace_path.is_file() and trace_path.stat().st_size<=8192:
                    try:runner_trace=json.loads(trace_path.read_text('utf-8'))
                    except (ValueError,OSError):pass
            output=stage/'result.json'
            if not output.is_file() or output.stat().st_size>196608:
                raise ValueError('UI_SCENARIO_BROWSER_RESULT_MISSING_OR_OVERSIZE')
            observed=_validate_observed(json.loads(output.read_text('utf-8')),payload,request)
            value={**base,**observed,'request_digest':request,'provider_digest':digest(actual),
                'specification':payload['specification'],'process_scope':process_scope,
                'findings':[c['case']+': '+str(c.get('reason','predicate failed')) for c in observed['cases'] if c['status']=='FAIL']}
        return value
    except (OSError,ValueError,subprocess.TimeoutExpired) as error:
        # Chromium databases can remain briefly locked by Windows after the
        # private job has exited. Cleanup is a separate observed outcome: it
        # must not erase a validated browser verdict or pretend cleanup passed.
        if (value is not None and isinstance(error,OSError) and getattr(error,'winerror',None) in {32,33}
                and isinstance(process_scope,dict) and process_scope.get('request_digest')==request
                and process_scope.get('private_lifetime_scope') is True
                and process_scope.get('scope_kind')=='WINDOWS_PRIVATE_JOB'
                and process_scope.get('stop_reason')=='COMPLETED'
                and type(process_scope.get('engine_exit_code')) is int
                and process_scope['engine_exit_code']==0):
            return {**value,'workspace_cleanup':{'status':'DEFERRED','reason':'WINDOWS_FILE_LOCK',
                'directory':str(stage),'winerror':error.winerror}}
        return {**base,'status':'UNAVAILABLE','cases':[],'findings':[str(error)[:600]],
            **({'process_scope':process_scope} if process_scope else {}),
            **({'browser_diagnostic':browser_error} if browser_error else {}),
            **({'runner_trace':runner_trace} if runner_trace else {}),
            'request_digest':request,'provider_digest':digest(actual),'specification':payload['specification']}
