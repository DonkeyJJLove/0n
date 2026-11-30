"""Mechanical dispatch of model-declared work, never inferred completion.

The approved future plan supplies the task and scope. The admitted program
supplies routing. Exact owner metadata or a model-selected read supplies the
input carrier. Worker claims remain proposals requiring independent checks.
"""
from copy import deepcopy
from .store import digest
from . import problem_agenda, problem_worker, problem_recovery

POLICY='DECLARED_SOURCE_WORK_V1'
MANUAL='COORDINATOR_WORK_V1'


def next_operation(state):
    if state.get('work_dispatch_policy')!=POLICY:return None
    if state.get('pending') is not None:return None
    from .problem_solving import model_plan_review_required
    if model_plan_review_required(state):return None
    view=problem_agenda.view(state)
    if view['planning_required']:return None
    frame=problem_recovery.frame(state)
    inventory=[{key:deepcopy(row[key]) for key in ('path','file_characters') if key in row}
        for row in frame['source_inventory']]
    inventory.extend(problem_worker.discovered_inventory(state))
    inventory.extend({'path':row['path'],'file_characters_upper_bound':row['bytes']}
        for row in state.get('context',{}).get('source_index',[]) if type(row.get('bytes')) is int and row['bytes']>=0)
    existing=set(problem_agenda.known_source_paths(state))|{row['path'] for row in inventory}
    rows=(state.get('goal_agenda') or {}).get('obligations',[])
    working={'source_destination_paths':list(dict.fromkeys(path for row in rows for path in row.get('paths',[]))),
        'known_source_paths':sorted(existing),'worker_source_inventory':inventory,'repair_frame':frame,
        'read_delivery_policy':'READ_SYNTHESIS_CADENCE_V1'}
    options=problem_worker.selection_grammar(working)['oneOf']
    current=set()
    windows={}
    for option in options:
        props=option['properties']
        if 'selection' in props:current.update(props['path'].get('enum',[]))
        else:
            selection={key:value['enum'][0] for key,value in props.items()}
            windows[selection['path']]=selection
    statuses={row['id']:row['status'] for row in view['obligations']}
    for row in rows:
        if row['kind']!='IMPLEMENTATION' or not row.get('paths') or len(row['paths'])>4:continue
        if any(statuses.get(key) not in {'PROPOSED','PASS','OBSERVED'} for key in row.get('depends_on',[])):continue
        if problem_worker.input_need(state,row['id']):continue
        pin=digest(row)
        attempted=any(o['operation'].get('origin')=='BOUND_DECLARED_WORK_PROTOCOL'
            and o['operation'].get('declared_work_digest')==pin for o in state.get('observations',[]))
        if attempted:continue
        selections=[]
        for path in row['paths']:
            if path in current:selections.append({'path':path,'selection':'CURRENT_FILE'})
            elif path in windows:
                from .problem_generation import enabled
                # A first page of a large file is navigation, not a complete
                # input for the entire semantic implementation obligation.
                # The model chooses the next exact read/search or bounded
                # worker step; the owner never guesses a required code range.
                if enabled(state):
                    window=windows[path]
                    recent=next((o['result'] for o in reversed(state.get('observations',[]))
                        if o['operation']['capability'] in {'source.read','source.search'}
                        and o['result'].get('path')==path and o['result'].get('status')=='OBSERVED'),{})
                    if not recent.get('file_complete'):break
                selections.append(deepcopy(windows[path]))
            else:
                # The model already declared this input path. Capture one
                # bounded first page; later selection uses actual owner
                # coordinates. This is not whole-project pagination.
                read=any(o['operation']['capability'] in {'source.read','source.search'}
                    and o['operation']['arguments'].get('path')==path
                    for o in state.get('observations',[]))
                if not read:return {'capability':'source.read','arguments':{'path':path,'limit':4000},
                    'declared_obligation_id':row['id'],'declared_work_digest':pin,
                    'plan_digest':state['goal_agenda']['plan_digest']}
                break
        if len(selections)!=len(row['paths']):continue
        return {'capability':'source.worker','arguments':{
            'provider':state.get('default_worker_provider','LOCAL'),'artifact_id':row['artifact_id'],
            'obligation_id':row['id'],'task':row['description'],'sources':selections,'completion':'CONTINUE'},
            'declared_obligation_id':row['id'],'declared_work_digest':pin,'plan_digest':state['goal_agenda']['plan_digest']}
    return None
