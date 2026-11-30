"""Literal final-review content; automatic binding metadata stays indexed."""
from copy import deepcopy
from .store import canonical
from .problem_context import observation, child
from .problem_review import _case_table, _expand_case_table, EVALUATION_PHASE

INSTRUCTION=(
    'Assess FULL goal+frozen_criteria vs literal code/tests. '
    'JSON {verdict:APPROVE|REJECT|NEEDS_EVIDENCE,summary,findings:[],blocking_issues:[],unverified:[]}. '
    'APPROVE needs full coverage and empty blocking_issues/unverified. Positive findings are not defects. '
    'PASS/ids/syntax/comments alone are not adequacy; interactions need event-handler-state change. '
    'Tables=common+columns/rows; samples=exact configurations+observations. '
    'behavior_ref repeats a receipt; id tables rename only. '
    'lines=[start,end,total]; characters=[offset,length,range,complete]. content_ref points within DATA. '
    'Edits or before/after are literal. Indexes UNREAD; snapshots may be historical. Candidate unpublished.')


def packet(state, supplied):
    """Keep every selected source character, test input, result and predicate.

    Only exact owner-bound code can index its hashes. Unrecognized windows
    and receipts stay literal. No observation or review verdict is created.
    """
    value=deepcopy(supplied);bound=state.get('publication_candidate') or {}
    if not bound.get('artifact_digest') or value.get('candidate_digest')!=bound['artifact_digest']:return value
    context=value.get('input_context')
    if (type(context)is dict and 'operator_context'in context
            and canonical(context['operator_context'])==canonical(state.get('context',{}).get('operator_context',{}))):
        from .problem_saas_roles import input_context
        value['input_context']=input_context(state,context)
    if value.get('criteria_status')==[] and state.get('criteria')==[]:value.pop('criteria_status')
    if value.get('goal_agenda')=={'read':'/problem/goal_agenda',
            'delivery':'UNREAD_DERIVED_PLAN_INDEX;ASSESS_FULL_OPERATOR_GOAL_AND_ACTUAL_CANDIDATE'}:
        value['goal_agenda']['delivery']='UNREAD_DERIVED_PLAN_INDEX'
    changes={row['path']:row for row in (bound.get('checks') or {}).get('changes',[])}
    indexed=False
    for row in value.get('candidate_changes',[]):
        change=changes.get(row.get('path'))
        if (not change or row.get('before_sha256')!=change.get('expected_sha256')
                or row.get('after_sha256')!=change.get('after_sha256')):continue
        row.pop('before_sha256');row.pop('after_sha256');indexed=True
    if indexed:value['candidate_metadata_read']=child('/artifacts',bound['artifact_id'])
    windows=[];observations={row['id']:row for row in state.get('observations',[])}
    for row in value.get('source_context',[]):
        original=observations.get(row.get('ref'))
        if (not original or original['operation']['capability']!='source.read'
                or original['epistemic_class'] not in {'OBS','ANCH'} or observation(original,700)!=row):
            windows.append(row);continue
        source=row.get('result') or {};selection=source.get('selection')
        if (not all(k in source for k in ('path','content','start_line','end_line','total_lines','file_complete'))
                or type(selection) is not dict
                or set(selection)!={'offset','length','range_characters','range_complete'}):
            windows.append(row);continue
        window={'path':source['path'],'content':deepcopy(source['content']),
            'lines':[source[k] for k in ('start_line','end_line','total_lines')],
            'characters':[selection[k] for k in ('offset','length','range_characters','range_complete')],
            'file_complete':source['file_complete'],'metadata_read':row['read'],
            'snapshot':('CURRENT' if source.get('candidate_digest')==bound['artifact_digest'] else
                'HISTORICAL' if source.get('candidate_digest') else 'ORIGINAL')}
        if source.get('next_read') is not None:window['next_read']=deepcopy(source['next_read'])
        for index,change in enumerate(value.get('candidate_changes',[])):
            if (window['snapshot']=='CURRENT' and window['file_complete'] is True
                    and window['path']==change['path'] and 'after' in change
                    and window['content']==change['after']):
                window.pop('content');window['content_ref']='/candidate_changes/'+str(index)+'/after';break
        windows.append(window)
    value['source_context']=windows
    # The same literal table protocol also applies to repeated source
    # window metadata and present/absent source facts. All bytes, hashes,
    # coordinates and qualifications remain reconstructible.
    for parent,key in [(value,'source_context'),(value.get('source_basis')or{},'files')]:
        rows=parent.get(key)
        if type(rows)is list:
            table=_case_table(rows)
            if type(table)is dict:
                if canonical(_expand_case_table(table))!=canonical(rows):
                    raise ValueError('PROBLEM_REVIEW_SOURCE_TABLE_CHANGED')
                parent[key]=table
    for entry in value.get('behavior',[]):
        behavior=entry.get('behavior')
        if type(behavior) is not dict or 'artifact_digest' in entry or not entry.get('full_receipt_read'):continue
        joined=join_samples(behavior)
        if joined is not None and len(canonical(joined))<len(canonical(behavior)):
            if expand_samples(joined)!=literal_samples(behavior):raise ValueError('PROBLEM_REVIEW_SAMPLE_REPRESENTATION_CHANGED')
            entry['behavior']=joined
    if value.get('evaluation_phase')==EVALUATION_PHASE:
        value['evaluation_phase']=('UNPUBLISHED_CANDIDATE;OWNER_REVALIDATED_INPUTS;'
            'WRITE_AND_READBACK_MANDATORY_AFTER_REVIEW;REQUIRED_BEHAVIOR_AND_TEST_ADEQUACY_STILL_BLOCK;NO_WRITE_AUTHORITY')
    return value


def join_samples(behavior):
    """Join only positionally identical declared/observed sample identities."""
    result=deepcopy(behavior);cases=result.get('cases');spec=result.get('specification')
    if type(spec) is not dict:return None
    supplied=spec.get('cases')
    if type(cases) is dict:cases=_expand_case_table(cases)
    if type(supplied) is dict:supplied=_expand_case_table(supplied)
    if type(cases) is not list or type(supplied) is not list or not cases or len(cases)!=len(supplied):return None
    rows=[]
    for index,(observed,configuration) in enumerate(zip(cases,supplied)):
        if (type(observed) is not dict or type(configuration) is not dict
                or set(observed)!={'case','function','observed','path','predicate','sample_index','status'}
                or set(configuration)&{'observed','sample_index','status'}
                or observed['sample_index']!=index or observed['case']!=configuration.get('id')
                or any(k not in configuration or canonical(observed[k])!=canonical(configuration[k])
                    for k in ('path','function','predicate'))):return None
        rows.append({**deepcopy(configuration),**{k:deepcopy(observed[k]) for k in ('observed','sample_index','status')}})
    result.pop('cases');result['specification'].pop('cases');result['samples']=_case_table(rows)
    return result if expand_samples(result)==literal_samples(behavior) else None


def literal_samples(behavior):
    result=deepcopy(behavior)
    if type(result.get('cases')) is dict:result['cases']=_expand_case_table(result['cases'])
    spec=result.get('specification')
    if type(spec) is dict and type(spec.get('cases')) is dict:spec['cases']=_expand_case_table(spec['cases'])
    return result


def expand_samples(behavior):
    """Pure audit inverse, preserving failures and repeated obligation ids."""
    result=deepcopy(behavior)
    if 'samples' not in result:return result
    rows=result.pop('samples')
    if type(rows) is dict:rows=_expand_case_table(rows)
    cases=[];supplied=[]
    for row in rows:
        supplied.append({k:deepcopy(v) for k,v in row.items() if k not in {'observed','sample_index','status'}})
        cases.append({'case':row['id'],**{k:deepcopy(row[k]) for k in
            ('function','observed','path','predicate','sample_index','status')}})
    result['cases']=cases;result['specification']['cases']=supplied
    return result
