"""Expose a ready input prerequisite before construction or verification.

The model chooses the read or a plan revision. This view neither performs a
read nor changes a prerequisite, plan assessment, evidence or effect budget.
"""
from copy import deepcopy

from . import problem_agenda as agenda,problem_context,problem_recovery

INSTRUCTION=(
    'JSON per decision_port for FULL goal+criteria. SOURCE: PINNED_ORIGINAL means omit artifact_id; '
    'CURRENT_CANDIDATE means read the new draft. Draft reads can become stale after edits. '
    'SOURCE path is input_focus.obligation.target; its read/search contracts are already delivered. '
    'CAPABILITY.target is a tool id. context.read keys=false gives values. Acquire input or revise mistaken prerequisites. '
    'Old sizing failures do not refuse a new operation. Reads/listings are not implementation or proof. '
    'Host review/write follow construction; no authority.')


def focus(state):
    from .problem_generation import enabled,focus as work_focus
    from .problem_solving import model_plan_review_required
    if not enabled(state) or not state.get('goal_agenda'):return None
    work=work_focus(state)
    reported_needs=(work or {}).get('last_attempt',{}).get('needs',[])
    if (work is not None and work.get('mode')!='EVIDENCE_REPAIR'
            and not (work.get('status') in {'NEEDS_INPUT','READY_TO_IMPLEMENT'} and reported_needs)):
        return None
    if model_plan_review_required(state):return None
    rows=agenda.view(state)['obligations']
    ready=[row for row in rows if row['kind'] in {'SOURCE','CAPABILITY'}
        and row['status'] not in {'OBSERVED','AVAILABLE','BLOCKED'}]
    if work is not None:
        # Already proposed work can still have an unobserved input ancestor.
        # A diagnostic or repeated edit cannot fulfil that original read.
        # Independent optional inputs do not pre-empt ready construction.
        raw={row['id']:row for row in state['goal_agenda']['obligations']}
        subject=work.get('artifact_id') or work['work']['artifact_id']
        pending=[row['id'] for row in rows if row.get('artifact_id')==subject
            and row['kind'] in {'IMPLEMENTATION','EVIDENCE'}]
        ancestors=set()
        while pending:
            key=pending.pop()
            if key in ancestors:continue
            ancestors.add(key);pending.extend(raw[key].get('depends_on',[]))
        ready=[row for row in ready if row['id'] in ancestors
            and (work.get('mode')=='EVIDENCE_REPAIR' or row['target'] in reported_needs)]
    if not ready:return None
    chosen=ready[0]
    raw=next(row for row in state['goal_agenda']['obligations'] if row['id']==chosen['id'])
    return {'obligation':deepcopy(raw),'status':chosen['status'],
        **({'source_basis':'CURRENT_CANDIDATE' if raw['target'] in state.get('source_pins',{})
            and state['source_pins'][raw['target']] is None else 'PINNED_ORIGINAL'} if raw['kind']=='SOURCE' else {}),
        'other_ready_inputs':[{'id':r['id'],'kind':r['kind'],'target':r['target']} for r in ready[1:9]],
        'other_ready_count':len(ready)-1,'all_obligations_read':'/problem/goal_agenda/obligations'}


def packet(state,supplied,selected,provider,allowed_ids):
    from .problem_input_limits import LOCAL_SOURCE_PAGE_CHARACTERS
    from .problem_prompt_view import selected_delivery
    from .problem_reconnaissance import planning_projection,POLICY
    from .problem_decision import packet as decision_packet
    names=['source.read','source.search','context.read','capability.discover','goal.revise','problem.defer']
    entries={r['id']:r for r in state['catalog']}
    allowed=[n for n in names if n in allowed_ids and n in entries]
    kind=selected['obligation']['kind'];target=selected['obligation']['target']
    if kind=='SOURCE' and 'source.read' in allowed:
        allowed=[n for n in allowed if n!='capability.discover']
    elif kind=='CAPABILITY':
        allowed=[n for n in allowed if n not in {'source.read','source.search'}]
    value={'goal':state['goal'],'frozen_criteria':deepcopy(state['criteria']),
        'input_context':planning_projection(state,supplied)['input_context'],
        'input_focus':deepcopy(selected),'focus_ids':list(state['nodes']),
        'allowed_action_ids':allowed,
        'read_delivery_policy':POLICY,
        'read_page_limit':1500 if provider=='SAAS' else LOCAL_SOURCE_PAGE_CHARACTERS,
        'capability_registration':{'current_role_allowed_ids':allowed},
        'budget_remaining':deepcopy(supplied.get('budget_remaining',{})),
        'interfaces':{n:problem_recovery.compact_interface(n,entries[n]['input_schema']) for n in allowed},
        'retained_inputs':{'plan':'/problem/goal_agenda','observations':'/observations','diagnostics':'/problem/recovery'}}
    if provider=='SAAS':
        context=value['input_context']
        context.pop('qualification',None)
        context.pop('source_index',None)
        context['source_index_read']='/input_context/source_index'
        if 'goal.revise' in value['interfaces']:
            value['interfaces']['goal.revise']={'reason*':'string',
                'obligations*':'complete corrected existing rows; retain IDs and FULL goal; read /problem/goal_agenda/obligations'}
    if 'source.read' in value['interfaces']:
        value['interfaces']['source.read']={'path*':'relative FILE path',
            'offset':'integer>=0','limit*':'integer 1..1500' if provider=='SAAS' else 'integer 1..'+str(LOCAL_SOURCE_PAGE_CHARACTERS),
            'refresh':'boolean'}
    if kind=='SOURCE':
        for name in ('source.read','source.search'):
            if name in value['interfaces']:value['interfaces'][name]['path*']={'enum':[target]}
    elif kind=='CAPABILITY' and 'capability.discover' in value['interfaces']:
        value['interfaces']['capability.discover']={'id*':{'enum':[target]}}
    if selected.get('source_basis')=='CURRENT_CANDIDATE' and 'source.read' in value['interfaces']:
        candidates=[key for key,item in state.get('artifacts',{}).items()
            if item.get('kind')=='SOURCE_CHANGES' and
            any(change['path']==target for change in item.get('value',{}).get('changes',[]))]
        value['input_source_artifact_ids']=candidates
        for name in ('source.read','source.search'):
            if name in value['interfaces']:
                value['interfaces'][name].pop('artifact_id',None)
                value['interfaces'][name]['artifact_id*']={'enum':candidates}
    elif selected.get('source_basis')=='PINNED_ORIGINAL':
        for name in ('source.read','source.search'):
            value.get('interfaces',{}).get(name,{}).pop('artifact_id',None)
    delivery=selected_delivery(state)
    if delivery is not None:value['latest_tool_result']=delivery
    elif state.get('observations'):
        row=state['observations'][-1]
        value['latest_outcome']={'capability':row['operation']['capability'],
            **{k:deepcopy(row['result'][k]) for k in ('status','reason','error_type') if k in row['result']},
            'read':problem_context.child('/observations',row['id'])+'/result'}
    return decision_packet(INSTRUCTION,value,list(state['nodes']))
