"""Last SaaS view of ordinary source coordination, before exact admission.

Selected tool input and operator meaning stay literal. Repeated automatic
working copies and complete catalog variants become explicit owner reads.
The model still chooses its next action; this view executes none.
"""
from copy import deepcopy

from . import problem_agenda,problem_context,problem_recovery,problem_reconnaissance
from .store import digest

INSTRUCTION=(
    'FULL goal+criteria. Read indexed work meanings before action. Resolve failed work with smaller captured ranges. '
    'Read original_delta before relative changes. PROPOSED is availability. Schemas: capability.discover; code: source.worker. '
    'problem.finish requests separate review and publication after the required checks.')


def packet(state,supplied,allowed_ids):
    from .problem_solving import capability_registration
    value={'goal':state['goal'],'reference_frame':{'criteria':deepcopy(state['criteria'])},
        'input_context':{'operator_context':deepcopy(state.get('context',{}).get('operator_context',{})),
            'selection':deepcopy(state.get('context',{}).get('selection')),'read':'/input_context'},
        'focus_ids':list(state['nodes']),
        'budget_remaining':deepcopy(supplied.get('budget_remaining',{}))}
    if type(allowed_ids) is not list:raise ValueError('PROBLEM_EXECUTION_VIEW_ROLE_SCOPE_REQUIRED')
    allowed=deepcopy(allowed_ids)
    registration=capability_registration(state,allowed)
    value['capability_registration']={'phase':registration['phase'],
        'role_scope_read':'/problem/role_scopes/'+digest(allowed)}
    value['retained_inputs']={'plan':'/problem/goal_agenda','observations':'/observations',
        'source_workspace':'/problem/source_workspace','repair':'/problem/recovery'}
    rows=problem_agenda.view(state)['obligations']
    columns=['id','kind','status','artifact_id','paths','depends_on']
    value['goal_agenda']={'columns':columns,
        'rows':[[deepcopy(row.get(key)) for key in columns] for row in rows if row['kind']=='IMPLEMENTATION'],
        'indexed_other_obligations':sum(row['kind']!='IMPLEMENTATION' for row in rows),
        'meanings_read':'/problem/goal_agenda/obligations',
        'qualification':'WORK_SCOPE_INDEX;NOT_COMPLETION'}
    pending=[]
    for index,row in enumerate(rows):
        if row['kind']!='IMPLEMENTATION':continue
        attempt=problem_reconnaissance.last_work_attempt(state,row)
        if attempt and problem_reconnaissance.work_attempt_blocked(state,row):
            pending.append({'obligation_id':row['id'],
                'status':attempt['status'],'reason':attempt.get('reason'),'needs':attempt.get('needs',[]),
                'attempt_read':attempt['read'],
                'read':'/problem/goal_agenda/obligations/'+str(index)})
    if pending:value['unresolved_work']=pending
    key=(state.get('source_workflow') or {}).get('artifact_id')
    if key:
        artifact=state['artifacts'].get(key,{})
        value['source_workspace']={'artifact_id':key,
            'read':problem_context.child('/artifacts',key),
            'original_delta_read':'/problem/source_workspace/original_delta'}
    entries={row['id']:row for row in state['catalog']}
    names=['source.worker','source.read','source.search','context.read','capability.discover','problem.defer']
    value['interfaces']={name:problem_recovery.compact_schema(entries[name]['input_schema'])
        for name in names if name in allowed}
    if 'problem.finish' in allowed and problem_agenda.closure(state)['ready']:
        value['interfaces']['problem.finish']=problem_recovery.compact_schema(entries['problem.finish']['input_schema'])
    if 'source.worker' in value['interfaces']:
        port=value['interfaces']['source.worker']
        for name in ('role','context_refs'):port.pop(name,None)
        port['sources*']={'type':'array','items':{'path*':'relative FILE path',
            'selection':'CURRENT_FILE or exact returned source.read range'},'minItems':1,'maxItems':4}
    if 'source.read' in value['interfaces']:
        value['interfaces']['source.read']={'path*':'relative FILE path','artifact_id':'string for draft',
            'offset':'integer>=0','limit*':'integer 1..1500 for SaaS'}
    delivery=problem_reconnaissance.latest_delivery(state)
    if delivery is not None:
        from .problem_prompt_view import selected_delivery
        projected=selected_delivery(state,delivery['observation_ref'])
        if projected is not None:
            delivery={key:deepcopy(projected[key]) for key in ('capability','read','result')}
        value['latest_tool_result']=delivery
    elif state.get('observations'):
        row=state['observations'][-1]
        value['latest_observation']={'capability':row['operation']['capability'],
            **{key:deepcopy(row['result'][key]) for key in ('status','reason','needs','changed_paths') if key in row['result']},
            'read':problem_context.child('/observations',row['id'])+'/result',
            'qualification':'STATUS_AND_SCOPE_ONLY;FULL_RESULT_INDEXED'}
    value['projection_qualification']='LITERAL_OPERATOR_AND_SELECTED_INPUT;OTHER_HISTORY_INDEXED'
    return value
