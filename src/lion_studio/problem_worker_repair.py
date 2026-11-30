"""Finite repair affordances from current owner receipts; no execution policy.

A rejected/truncated patch is not an implementation or fresh goal evidence.
Offer bounded existing input and a less fragile output port for the next
explicit worker proposal. Do not retry a call, choose a provider, reset a
budget or change the parent work. The source owner revalidates every capture.
"""
from copy import deepcopy
from .store import digest


def failure(state, work):
    from .problem_generation import enabled
    from .problem_kernel import observation_current, observation_fact_digest
    if not enabled(state) or not work:return None
    for row in reversed(state.get('observations', [])):
        op=row.get('operation', {});args=op.get('arguments', {})
        if (op.get('capability')!='source.worker'
                or args.get('obligation_id')!=work.get('id')
                or args.get('artifact_id')!=work.get('artifact_id')
                or op.get('work_obligation_digest')!=digest(work)
                or not row.get('observer', '').startswith('deterministic:')
                or not observation_current(state, row)
                or row.get('fact_digest')!=observation_fact_digest(row)):continue
        # A newer accepted delivery/need replaces the previous error. Never
        # search past it for a convenient historical failure.
        result=row.get('result', {});reason=str(result.get('reason', ''))
        if (result.get('status') not in {'FAILED','REJECTED','TRUNCATED','INPUT_BUDGET'}
                or not (reason.startswith(('PROBLEM_LITERAL_', 'PROBLEM_SPAN_', 'PROBLEM_UNIT_'))
                    or reason=='RUNTIME_MODEL_OUTPUT_TRUNCATED' or 'INPUT_BUDGET' in reason)):
            return None
        return row
    return None


def choices(state, work):
    """At most two real current windows, never name-based code guesses."""
    failed=failure(state, work)
    if failed is None:return []
    from .problem_worker import source_context_windows
    from .problem_spans import SPAN_CHARACTERS
    diagnostic=failed['result'].get('binding_diagnostic') or {}
    target=diagnostic.get('match_start_offset')
    preferred=diagnostic.get('path')
    units=[u for u in source_context_windows(state) if u['path'] in work['paths']]
    units.sort(key=lambda u:(u['path']!=preferred,
        not (type(target) is int and u['start_offset']<=target<u['end_offset'])))
    result=[];seen=set()
    for unit in units:
        if unit['path'] in seen or unit['end_offset']<=unit['start_offset']:continue
        start=unit['start_offset'];end=unit['end_offset']
        local=(target-start if unit['path']==preferred and type(target) is int and start<=target<end else 0)
        offset=(local//SPAN_CHARACTERS)*SPAN_CHARACTERS
        selected=deepcopy(unit['selection'])
        selected.update(offset=selected['offset']+offset,limit=min(SPAN_CHARACTERS,end-start-offset))
        result.append(selected);seen.add(unit['path'])
        if len(result)==2:break
    return result


def view(state, work):
    failed=failure(state, work)
    if failed is None:return None
    from .problem_spans import UNIT_POLICY, SPAN_CHARACTERS, NEW_CHARACTERS
    from .problem_context import child
    return {'protocol':UNIT_POLICY,'unit_chars':SPAN_CHARACTERS,'replacement_chars':NEW_CHARACTERS,
        'failure_read':child('/observations',failed['id'])+'/result',
        'sources':choices(state,work),
        'next':'CHOOSE_BOUNDED_TASK_AND_NEEDED_CODE_REFS;NEW_UNIT_PROPOSAL;NOT_GOAL_PROOF'}


def compact(state, supplied):
    """Factor only the exact owner repair/table/receipt duplicates in-place.

    An explicitly selected tool result stays literal elsewhere. The full
    diagnostic remains at its bound owner read; this display is not evidence.
    """
    from .problem_generation import work_reference_binding
    bound=work_reference_binding(state)
    if not bound:return
    work=next((r for r in (state.get('goal_agenda') or {}).get('obligations',[])
        if r.get('id')==bound['work_id']),None)
    owned=view(state,work);shown=supplied.get('worker_repair')
    if not owned or digest(shown)!=digest(owned):return
    table=supplied.get('coordinate_table') or {};columns=table.get('columns',[]);choices=[]
    for row in table.get('rows',[]):
        values=dict(zip(columns,row));position=values.pop('path_index',None)
        if type(position) is not int or not 0<=position<len(table.get('paths',[])):return
        choices.append({'path':table['paths'][position],**{k:v for k,v in values.items() if v is not None}})
    if not all(choice in choices for choice in owned['sources']):return
    ref=owned['failure_read'];alias=('@action_result' if bound['refs'].get('@action_result')==ref else ref)
    supplied['worker_repair']={key:deepcopy(owned[key]) for key in ('protocol','unit_chars','replacement_chars')}
    supplied['worker_repair'].update(sources_from='coordinate_table',failure_read=alias)
    from .problem_decision import feedback as decision_feedback
    rejected=supplied.get('decision_feedback')
    if type(rejected) is dict and rejected==decision_feedback(state):
        # The reason/status and original rejected decision stay addressable.
        # The duplicate owner-summary wrapper is not selected source input.
        supplied['decision_feedback']={key:deepcopy(rejected[key]) for key in
            ('diagnostic','proposal_read') if key in rejected}
    attempt=supplied.get('work_attempt') or {};receipt=attempt.get('result')
    if (bound['refs'].get('@last_worker')==ref and attempt.get('read')=='@last_worker'
            and type(receipt) is dict and 'binding_diagnostic' in receipt):
        failed=failure(state,work)['result']
        if all(receipt.get(key)==failed.get(key) for key in ('status','reason','binding_diagnostic')):
            from .problem_coordination_feedback import action_feedback
            expected=action_feedback(state,work);shown_feedback=supplied.get('action_feedback') or {}
            if (expected and bound['refs'].get('@action_result')==ref
                    and shown_feedback.get('capability')=='source.worker'
                    and shown_feedback.get('summary')==expected.get('summary')
                    and shown_feedback.get('result_read')=='@action_result'):
                attempt.pop('result');attempt['result_from']='DATA.action_feedback.summary'
                attempt['binding_diagnostic_read']=alias+'/binding_diagnostic'
            else:
                receipt.pop('binding_diagnostic');receipt['binding_diagnostic_read']=alias+'/binding_diagnostic'
