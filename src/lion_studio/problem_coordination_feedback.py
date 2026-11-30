"""Owner operation feedback and input affordances, never a second controller.

An observation read cannot resolve a failed plan mutation or worker admission.
Keep that receipt visible independently of the selected literal input and the
older worker attempt. These pure views do not buy progress, invoke providers,
select a repair, expand editable scope or attest a completed goal.
"""
from copy import deepcopy


def revision_interface():
    """Describe the actual partial-replacement/addition port of agenda.revise."""
    return {'reason*':'string[1,1500]',
        'obligations*':'1..32 full EXISTING-ID replacements; other rows retained; same IDs/goal; fresh plan review',
        'additions':'optional NEW-ID rows; depends_on may use new/existing IDs',
        'schema_read':'/problem/catalog/goal.revise/input_schema'}


def action_feedback(state, work=None):
    """Latest unresolved owner failure; reads and unrelated work cannot hide it.

    A later non-failing attempt on the same capability and bound work replaces
    the earlier receipt. This is a projection of retained observations, not a
    second durable error store. The existing controller decides all actions.
    """
    from .problem_generation import enabled
    from .problem_kernel import observation_current, observation_fact_digest
    from .problem_context import child
    from .store import digest
    if not enabled(state):return None
    seen=set()
    informational={'context.read','source.read','source.search','source.discover',
        'capability.discover','verification.discover','decision_contract','reasoning_result',
        'cognitive_input_admission'}
    for row in reversed(state.get('observations',[])):
        op=row.get('operation',{});name=op.get('capability');args=op.get('arguments',{})
        if (not name or name in informational or not row.get('observer','').startswith('deterministic:')
                or not observation_current(state,row)
                or row.get('fact_digest')!=observation_fact_digest(row)):continue
        identifier=args.get('obligation_id')
        if identifier and work and identifier!=work.get('id'):continue
        if (identifier and work and op.get('work_obligation_digest') is not None
                and op['work_obligation_digest']!=digest(work)):continue
        key=(name,identifier,args.get('artifact_id'))
        if key in seen:continue
        seen.add(key);result=row.get('result',{})
        # A completed behavioral check with a negative result has its own
        # candidate/version binding and candidate_observation. It is not a
        # failed admission, nor an error that follows a repaired candidate.
        if result.get('status') not in {'FAILED','REJECTED','BLOCKED','TRUNCATED','INPUT_BUDGET'}:continue
        base=child('/observations',row['id'])
        summary={key:deepcopy(result[key]) for key in ('status','reason') if key in result}
        # Long owner diagnostics often repeat the already literal worker need.
        # Keep a genuine protocol code plus an explicit unread full receipt;
        # never clip free text or manufacture a shorter explanatory reason.
        reason=summary.get('reason')
        if type(reason) is str and len(reason)>180:
            import re
            code=reason.split(':',1)[0]
            if re.fullmatch(r'[A-Z][A-Z0-9_]{1,119}',code):
                summary['reason']=code
                summary['reason_delivery']='CODE_ONLY;FULL_REASON_AT_result_read'
        return {'capability':name,'summary':summary,
            'arguments_read':base+'/operation/arguments','result_read':base+'/result'}
    return None


def reference_reads(state, work):
    """Exact current search coordinates for explicit read-only input discovery.

    Opaque worker needs do not identify files. Offer a finite index of actual
    acquired companion matches, with no semantic guess from their names or
    the need text. The coordinator must choose the source read and then pass
    its literal result in context_refs. No plan addition is needed merely to
    deliver a read-only reference; the editable paths remain unchanged.
    """
    from .problem_worker import recipient_input_need
    from .problem_knowledge import current_source
    from .problem_kernel import observation_current, observation_fact_digest
    if not work or not recipient_input_need(state,work['id']):return None
    options=[];seen=set();limit=2
    for row in reversed(state.get('observations',[])):
        op=row.get('operation',{});result=row.get('result',{});path=result.get('path')
        if (op.get('capability')!='source.search' or result.get('status')!='OBSERVED'
                or not isinstance(path,str) or path in work.get('paths',[])
                or path.replace('\\','/').casefold()=='tests/fixtures/automatic_context_r16_7_5.html'
                or row.get('epistemic_class') not in {'OBS','ANCH'}
                or not row.get('observer','').startswith('deterministic:')
                or not observation_current(state,row)
                or row.get('fact_digest')!=observation_fact_digest(row)
                or not current_source(state,result)):continue
        for match in result.get('matches',[]):
            read=match.get('read') if type(match) is dict else None
            if (type(read) is not dict or read.get('path')!=path
                    or not {'start_line','end_line','offset','limit'}<=set(read)
                    or set(read)-{'path','start_line','end_line','offset','limit','artifact_id'}
                    or 'artifact_id' in read and type(read['artifact_id']) is not str
                    or any(type(read[key]) is not int for key in ('start_line','end_line','offset','limit'))
                    or not 1<=read['start_line']<=read['end_line']
                    or read['offset']<0 or not 1<=read['limit']<=10000):continue
            identity=tuple(sorted(read.items()))
            if identity in seen:continue
            seen.add(identity);options.append(deepcopy(read))
            if len(options)==limit:break
        if len(options)==limit:break
    if not options:return None
    return {'source_reads':options,'complete':False,
        'delivery':'READ_ONLY;READ_THEN_CONTEXT_REFS;NO_EDIT_SCOPE'}
