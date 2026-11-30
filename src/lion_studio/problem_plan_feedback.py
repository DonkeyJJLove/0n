"""Current amendment failures from existing owner receipts; no retry/store.

Rejected execution is different from a rejected JSON carrier. Both must be
visible to the next planner. Reading a schema/renaming a duty does not supply
the source bytes missing from a file-change plan.
"""
from .store import digest


def source_basis(state, observations=None):
    from .problem_knowledge import current_source, _merge
    from .problem_kernel import observation_current, observation_fact_digest
    windows={};searches=set()
    for row in state.get('observations',[]) if observations is None else observations:
        op=row.get('operation',{});result=row.get('result',{})
        if (op.get('capability') not in {'source.read','source.search'} or result.get('status')!='OBSERVED'
                or not row.get('observer','').startswith('deterministic:')
                or row.get('epistemic_class') not in {'OBS','ANCH'} or not observation_current(state,row)
                or row.get('fact_digest')!=observation_fact_digest(row) or not current_source(state,result)):continue
        key=digest({k:result[k] for k in ('path','sha256','artifact_id','draft_sha256') if k in result})
        for page in ([result] if op['capability']=='source.read' else result.get('matches',[])):
            text=page.get('content');start=page.get('start_offset')
            if type(text) is not str or not text:continue
            if type(start) is int and start>=0:
                windows[key],_=_merge(windows.get(key,[]),start,start+len(text))
            else:searches.add(digest([key,text]))
    return digest({'windows':windows,'old_literal_search_windows':sorted(searches),
        'candidate':state.get('artifacts',{})})


def failures(state):
    from .problem_kernel import observation_current,observation_fact_digest
    agenda=state.get('goal_agenda') or {};current=agenda.get('plan_digest')
    calls={r['id']:r for r in state.get('calls',[])}
    reserved={r.get('operation',{}).get('id'):r.get('model_call_id') for r in state.get('briefs',[])
        if r.get('origin')=='BOUND_PLAN_REVISION_PROTOCOL'}
    for call in calls.values():
        identifier=call.get('plan_revision_compilation',{}).get('operation_id')
        if identifier:reserved[identifier]=call['id']
    result=[];observations=state.get('observations',[])
    for index,row in enumerate(observations):
        op=row.get('operation',{});out=row.get('result',{})
        if (op.get('capability')!='goal.revise' or op.get('origin')!='BOUND_PLAN_REVISION_PROTOCOL'
                or out.get('status') not in {'FAILED','REJECTED'}
                or not row.get('observer','').startswith('deterministic:')
                or not observation_current(state,row) or row.get('fact_digest')!=observation_fact_digest(row)):continue
        call=calls.get(reserved.get(op.get('id')),{});bound=call.get('plan_revision_contract',{})
        if (bound.get('plan_digest')!=current or bound.get('goal_digest')!=digest(state['goal'])
                or bound.get('criteria_digest')!=digest(state.get('criteria',[]))):continue
        from .problem_context import child
        base=child('/observations',row['id'])
        result.append({'plan_digest':current,'call_id':call['id'],'reason':out.get('reason',''),
            'result_read':base+'/result','arguments_read':base+'/operation/arguments',
            'source_acquisition_basis':bound.get('source_acquisition_basis') or source_basis(state,observations[:index]),
            'qualification':'REJECTED_AMENDMENT_EXECUTION;CURRENT_OWNER_RECEIPT;NO_PLAN_ADOPTED_OR_GOAL_PROOF'})
    return result


def latest(state):
    rows=failures(state)
    return rows[-1] if rows else None


def needs_source(state):
    if state.get('delivery_mode')!='SOURCE_CHANGE':return False
    basis=source_basis(state)
    return len([r for r in failures(state) if r['source_acquisition_basis']==basis])>=2
