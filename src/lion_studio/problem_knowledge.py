"""Owner-observed acquisition, distinct from evidence and goal completion.

The ledger records literal units returned by deterministic read adapters. A
new envelope id, pointer alias, observer label or timestamp cannot buy another
unit of progress. It grants no permissions and contains no model reasoning.
"""
from copy import deepcopy
from hashlib import sha256
from .store import digest

POLICY = 'CANONICAL_KNOWLEDGE_ACQUISITION_V1'
MAX_ROOTS = 512


def _metadata_pointer(state, reference):
    from .problem_context import _parts,canonical_arguments
    rows={r['id']:r for r in state.get('observations',[])};seen=set()
    for _ in range(128):
        if reference in seen:break
        seen.add(reference);parts=_parts(reference)
        row=rows.get(parts[1]) if len(parts)>=2 and parts[0]=='observations' else None
        if row is None:break
        if row['operation']['capability']=='context.read':
            target=row['result'].get('root_ref') or row['operation'].get('arguments',{}).get('pointer')
            if target:reference=target;continue
        reference=canonical_arguments(state,{'pointer':'/observations/'+row['id']+'/result'})['pointer']
        break
    return canonical_arguments(state,{'pointer':reference})['pointer']


def _merge(intervals, lo, hi):
    """Return a compact union and the newly acquired coordinate count."""
    before = sum(b-a for a,b in intervals)
    rows = sorted([*intervals, [lo,hi]])
    out = []
    for a,b in rows:
        if out and a <= out[-1][1]: out[-1][1] = max(out[-1][1],b)
        else: out.append([a,b])
    return out, sum(b-a for a,b in out)-before


def _delivery(state, operation, result):
    name = operation.get('capability')
    if result.get('status') not in {'OBSERVED','INDEXED','FOUND','NOT_FOUND'}: return None
    if name in {'source.read','source.search'} and not current_source(state,result):return None
    if name == 'context.read':
        if result.get('basis_current') is False:return None
        pointer = result.get('root_ref') or operation.get('arguments',{}).get('pointer')
        if not pointer: return None
        value=result.get('value')
        if type(value) in {str,list} and not value and (result.get('cursor') or {}).get('total',0)>0:return None
        # Reading the ledger/history changes that very ledger/history. Such
        # self-observation is available, but may teach its metadata only once,
        # never manufacture endless new acquisition from its own receipts.
        internal=('/problem' if pointer=='/problem' else None) or next((p for p in ('/observations','/semantic','/problem/knowledge','/problem/briefs',
            '/problem/recovery','/problem/nodes','/problem/provider_observations','/problem/goal_agenda')
            if pointer==p or p!='/observations' and pointer.startswith(p+'/')),None)
        if internal:
            key=digest(['OPERATIONAL_METADATA',internal])
            return key,internal,'VALUE',key
        if pointer.startswith('/observations/'):
            from .problem_context import _parts,canonical_arguments
            parts=_parts(pointer);row=next((r for r in state.get('observations',[]) if r['id']==parts[1]),None)
            if row is not None and (len(parts)<3 or parts[2]!='result'
                    or row['operation']['capability']=='context.read'):
                origin={'pointer':_metadata_pointer(state,pointer)}
                key=digest(['OBSERVATION_METADATA',origin])
                return key,origin['pointer'],'VALUE',key
        key = digest(['CONTEXT', pointer, result.get('root_digest',digest(value))])
        mode = result.get('read_mode','VALUE')
        if mode == 'KEYS':
            if not value and (result.get('cursor') or {}).get('total',0)>0:return None
            return key,pointer,'FIELDS', [r['key'] for r in value if type(r) is dict and 'key' in r]
        cursor = result.get('cursor') or {}
        if result.get('read_mode')=='OBJECT_FIELDS' and type(value) is dict and result.get('status')=='OBSERVED':
            if not value and cursor.get('total',0)>0:return None
            lo=cursor.get('offset',(result.get('selection') or {}).get('offset',0))
            return key,pointer,'RANGE',[lo,lo+len(value)]
        if type(value) in {str,list}:
            if not value and cursor.get('total',0)>0:return None
            lo = cursor.get('offset',(result.get('selection') or {}).get('offset',0))
            return key,pointer,'RANGE',[lo,lo+len(value)]
        if type(value) is dict and value.get('projection')=='WINDOW_OF_RETAINED_VALUE':
            if type(value.get('text')) is str:
                return key,pointer,'RANGE',[value['offset'],value['offset']+len(value['text'])]
            if type(value.get('items')) is list:
                return key,pointer,'RANGE',[value['offset'],value['offset']+len(value['items'])]
            if type(value.get('fields')) is dict:
                return key,pointer,'FIELDS',list(value['fields'])
            return key,pointer,'VALUE',digest(value)
        return key,pointer,'VALUE',digest(value)
    if name == 'capability.discover':
        key = digest(['CAPABILITY_SCHEMA',result.get('capabilities',[]),operation.get('arguments',{}).get('id')])
        return key,'/capabilities','VALUE',key
    if name == 'source.read' and type(result.get('content')) is str:
        key = digest(['SOURCE',result.get('path'),result.get('sha256'),result.get('artifact_id'),result.get('draft_sha256')])
        return key,result.get('path'),'RANGE',[result.get('start_offset',0),result.get('end_offset',len(result['content']))]
    if name == 'source.search':
        key = source_evidence_identity(operation,result)
        return key,result.get('path'),'VALUE',digest(result)
    if name == 'source.discover':
        # A listing is acquisition of entry identities, never source content.
        # Page sizes, offsets, query phrasing and receipt wrappers cannot
        # turn the same files into new knowledge. Changed file bytes can.
        folder=result.get('path',operation.get('arguments',{}).get('path',''))
        key=digest(['DIRECTORY',state.get('source_root_binding'),folder])
        units=[digest({k:row[k] for k in ('path','kind','sha256','readonly','reason') if k in row})
            for row in result.get('items',[]) if type(row) is dict and type(row.get('path')) is str]
        return key,folder,'FIELDS',units
    return None


def acquire(state, operation, result, *, epistemic_class):
    if epistemic_class not in {'OBS','ANCH'}: return None
    from .problem_plan_knowledge import deliveries
    plan=deliveries(state,operation,result)
    delivery=None if plan is not None else _delivery(state,operation,result)
    if plan is None and delivery is None:return None
    batch=plan['deltas']if plan is not None else[delivery]
    ledger = state.setdefault('knowledge_ledger',{'policy':POLICY,'roots':{},'acquired_units':0})
    total=0;capacity=False
    for key,reference,kind,units in batch:
        entry = ledger['roots'].get(key)
        if entry is None:
            if len(ledger['roots']) >= MAX_ROOTS:
                capacity=True;continue
            entry = {'root_ref':reference,'kind':kind,'ranges':[],'fields':[],'values':[]}
            ledger['roots'][key] = entry
        new=0
        if kind == 'RANGE':
            entry['ranges'],new = _merge(entry['ranges'],*units)
            if units[0]==units[1] and not entry['values']:
                entry['values'].append('EMPTY');new=1
        elif kind == 'FIELDS':
            old=set(entry['fields']);new=len(set(units)-old);entry['fields']=sorted(old|set(units))
            if not units and not entry['values']:entry['values'].append('EMPTY');new=1
        elif units not in entry['values']:
            entry['values'].append(units);new=1
        total+=new
    new=total
    ledger['acquired_units'] += new
    if plan is not None:key,reference,kind=plan['identity'],plan['reference'],'PLAN_INPUT'
    summary={'policy':POLICY,'root_ref':reference,'root_identity':key,'kind':kind,'new_units':new,
        'qualification':'LITERAL_READ_ACQUISITION;NOT_NEW_EXTERNAL_PROOF_OR_GOAL_COMPLETION'}
    if plan is not None:summary.update(plan_policy=plan['policy'],plan_digest=plan['plan_digest'])
    if capacity:summary['reason']='ACQUISITION_LEDGER_CAPACITY'
    ledger['last_acquisition']=deepcopy(summary)
    return summary


def source_evidence_identity(operation,result):
    """Stable identity for rereading the exact same observed source bytes."""
    if operation.get('capability')=='source.read' and result.get('status')=='OBSERVED':
        return digest({k:deepcopy(result[k]) for k in ('path','sha256','artifact_id','draft_sha256',
            'start_offset','end_offset','content') if k in result})
    if operation.get('capability')=='source.search' and result.get('status')=='OBSERVED':
        args=operation.get('arguments',{})
        return digest({'capability':'source.search','needle':args.get('needle'),'offset':args.get('offset',0),
            'basis':{k:deepcopy(result[k]) for k in ('path','sha256','artifact_id','draft_sha256','matches','next_offset','total_matches') if k in result}})
    if operation.get('capability')=='source.discover' and result.get('status')=='OBSERVED':
        return digest({'capability':'source.discover','path':result.get('path',operation.get('arguments',{}).get('path','')),
            'items':sorted((digest({k:row[k] for k in ('path','kind','sha256','readonly','reason') if k in row})
                for row in result.get('items',[]) if type(row) is dict),key=str)})
    return None


def current_source(state,result):
    """History stays readable; stale source/draft bytes are not current input."""
    selected=result.get('path');pins=state.get('source_pins',{})
    if selected in pins and pins[selected]!=result.get('sha256'):return False
    key=result.get('artifact_id')
    if key:
        artifact=state.get('artifacts',{}).get(key)
        if artifact is None:return False
        if result.get('candidate_digest') and digest(artifact)!=result['candidate_digest']:return False
        if result.get('draft_sha256'):
            change=next((c for c in artifact.get('value',{}).get('changes',[]) if c.get('path')==selected),None)
            current=sha256(change['content'].encode()).hexdigest() if change else result.get('sha256')
            if current!=result['draft_sha256']:return False
    return True


def view(state):
    ledger=state.get('knowledge_ledger') or {}
    return {'policy':POLICY,'root_count':len(ledger.get('roots',{})),
        'acquired_units':ledger.get('acquired_units',0),
        'last_acquisition':deepcopy(ledger.get('last_acquisition')),
        'read':'/problem/knowledge','qualification':'ACQUIRED_LITERAL_UNITS;NOT_ACCEPTANCE_EVIDENCE'}
