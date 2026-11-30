"""Read-only acquisition/delivery/work accounting, never a completion evaluator.

Acquiring bytes, placing bytes in a model input and verifying changed behavior
are different events. Ranges are unioned by exact retained source identity;
neither another call id nor another context wrapper creates more source bytes.
"""
from copy import deepcopy
import re

from .store import digest

POLICY = 'COGNITIVE_DELIVERY_AND_WORK_ACCOUNTING_V1'
WINDOWS = {'MEASURED_RETAINED_TOOL_WINDOW_V1','WINDOW_OF_RETAINED_VALUE'}


def _source(state, reference):
    """Resolve only an owner pointer to retained source content, no filenames."""
    from .problem_context import canonical_arguments, _parts
    if type(reference)is not str:return None
    try:
        parts=_parts(reference)
        direct=next((r for r in state.get('observations',[])if len(parts)>=2 and r.get('id')==parts[1]),None)
        # Most measured roots are already exact source pointers. Canonical
        # alias resolution can compare many historical content pages; doing
        # that for every polling metric would turn a read-only view quadratic
        # in large source bodies. Identity/range union handles duplicate pages.
        if not direct or direct.get('operation',{}).get('capability')!='source.read':
            reference=canonical_arguments(state,{'pointer':reference})['pointer'];parts=_parts(reference)
    except (ValueError,KeyError,TypeError):return None
    if len(parts)!=4 or parts[0]!='observations' or parts[2:]!=['result','content']:return None
    row=next((r for r in state.get('observations',[])if r.get('id')==parts[1]),None)
    if not row or row.get('operation',{}).get('capability')!='source.read':return None
    value=row.get('result',{})
    if (value.get('status')!='OBSERVED' or type(value.get('content'))is not str
            or type(value.get('path'))is not str or not value['path']
            or type(value.get('sha256'))is not str or not re.fullmatch('[a-f0-9]{64}',value['sha256'])):return None
    return row,value,reference


def _span(state, reference, offset, end, *, text=None):
    found=_source(state,reference)
    if not found:return None
    row,source,reference=found
    if (type(offset)is not int or type(end)is not int
            or not 0<=offset<=end<=len(source['content'])):return None
    if text is not None and source['content'][offset:end]!=text:return None
    base=source.get('start_offset',0)
    if type(base)is not int or base<0:return None
    identity={'source_root_binding':state.get('source_root_binding'),
        **{k:deepcopy(source[k])for k in('path','sha256','artifact_id','draft_sha256')if k in source}}
    return {'identity':digest(identity),'source':identity,'read':reference,
        'start':base+offset,'end':base+end,'characters':end-offset}


def delivery(state, data):
    """Describe exactly the literal source bytes in an already measured input.

    A named wrapper alone is insufficient: its retained result digest must
    match the owner. Schema/index navigation is deliberately not source text.
    """
    from .problem_context import child
    selected=data.get('latest_tool_result')
    if type(selected)is not dict or type(selected.get('result'))is not dict:return None
    owned_read=selected.get('read')
    if owned_read=='@delivery':
        from .problem_generation import work_reference_binding,REFERENCE_POLICY
        bound=work_reference_binding(state)
        if not bound or data.get('reference_policy')!=REFERENCE_POLICY or data.get('reference_binding_digest')!=digest(bound):return None
        owned_read=bound['refs'].get('@delivery')
    row=next((r for r in state.get('observations',[])if
        owned_read==child('/observations',r['id'])+'/result'),None)
    if (not row or selected.get('result_digest')!=digest(row['result'])
            or selected.get('capability')!=row['operation']['capability']):return None
    result=selected['result'];capability=selected['capability']
    if result.get('representation')=='JSON_TEXT'or row['result'].get('representation')=='JSON_TEXT':return None
    if result.get('basis_current')is False:return None
    if capability=='source.read':
        reference=owned_read+'/content';shown=result.get('content');offset=0
        original=row['result'].get('content');original_offset=0
    elif capability=='context.read':
        reference=row['result'].get('root_ref');shown=result.get('value')
        offset=(result.get('cursor')or{}).get('offset',(result.get('selection')or{}).get('offset',0))
        original=row['result'].get('value')
        original_offset=(row['result'].get('cursor')or{}).get('offset',(row['result'].get('selection')or{}).get('offset',0))
    else:return None
    original_reference=reference
    if type(original)is dict and original.get('projection')in WINDOWS and type(original.get('text'))is str:
        original_offset=original.get('offset',original_offset);original=original['text']
    if type(original)is not str or type(original_offset)is not int:return None
    if type(shown)is dict:
        if shown.get('projection')not in WINDOWS or type(shown.get('text'))is not str:return None
        reference=shown.get('read',reference);offset=shown.get('offset',offset);shown=shown['text']
    if type(shown)is not str or type(offset)is not int:return None
    original_source=_source(state,original_reference);shown_source=_source(state,reference)
    if not original_source or not shown_source or original_source[2]!=shown_source[2]:return None
    if not original_offset<=offset<=offset+len(shown)<=original_offset+len(original):return None
    if original[offset-original_offset:offset-original_offset+len(shown)]!=shown:return None
    span=_span(state,reference,offset,offset+len(shown),text=shown)
    if not span:return None
    from .problem_knowledge import current_source
    if not current_source(state,_source(state,reference)[1]):return None
    return {'policy':POLICY,'problem_id':state.get('id'),'source_spans':[span],
        'qualification':'LITERAL_INPUT_DELIVERY;NOT_COMPREHENSION_SOURCE_PROOF_OR_GOAL_PROGRESS'}


def _union(rows):
    grouped={}
    for row in rows:
        if type(row)is not dict or type(row.get('identity'))is not str:continue
        a,b=row.get('start'),row.get('end')
        if type(a)is not int or type(b)is not int or not 0<=a<=b:continue
        grouped.setdefault(row['identity'],[]).append((a,b))
    units=0
    for spans in grouped.values():
        merged=[]
        for a,b in sorted(spans):
            if merged and a<=merged[-1][1]:merged[-1][1]=max(merged[-1][1],b)
            else:merged.append([a,b])
        units+=sum(b-a for a,b in merged)
    return units,len(grouped)


def _legacy_delivery(state, call):
    # Prior releases retained this measured exact owner window even after
    # archiving their full prompt. It proves only those coordinates, not the
    # entire selected acquisition and not that the model understood them.
    window=call.get('transport_delivery')
    if type(window)is not dict or window.get('policy')!='MEASURED_RETAINED_TOOL_WINDOW_V1':return []
    if window.get('units')!='CHARACTERS':return []
    span=_span(state,window.get('read'),window.get('offset'),window.get('next_offset'))
    return [span]if span else[]


def view(state):
    acquired=[];delivered=[];acquisition_count=0;checks={'PASS':0,'FAIL':0};planning={'plans':0,'revisions':0,'assessments':0}
    for row in state.get('observations',[]):
        op=row.get('operation',{}).get('capability');result=row.get('result',{})
        if op in{'source.read','source.search','source.discover','context.read','capability.discover'}:acquisition_count+=1
        if op=='source.read'and type(result.get('content'))is str:
            span=_span(state,'/observations/'+row['id']+'/result/content',0,len(result['content']))
            if span:acquired.append(span)
        if op in{'goal.plan','goal.revise','goal.inspect'}:
            planning[{'goal.plan':'plans','goal.revise':'revisions','goal.inspect':'assessments'}[op]]+=1
        if (op=='source.check' and row.get('epistemic_class')in{'OBS','ANCH'}
                and str(row.get('observer','')).startswith('deterministic:')):
            status=(result.get('behavior')or{}).get('status')
            if status in checks:checks[status]+=1
    completed=0
    for call in state.get('calls',[]):
        if call.get('status')!='COMPLETED':continue
        completed+=1;record=call.get('context_delivery')
        if (type(record)is dict and record.get('policy')==POLICY
                and record.get('problem_id')==state.get('id')):
            # Revalidate coordinates against the retained identity rather than
            # counting an arbitrary future client-supplied numeric field.
            for row in record.get('source_spans',[]):
                if type(row)is not dict:continue
                found=_source(state,row.get('read'))
                if not found:continue
                base=found[1].get('start_offset',0)
                if any(type(x)is not int for x in (base,row.get('start'),row.get('end'))):continue
                span=_span(state,row['read'],row.get('start',-1)-base,row.get('end',-1)-base)
                if span and span['identity']==row.get('identity'):delivered.append(span)
        else:delivered.extend(_legacy_delivery(state,call))
    acquired_chars,acquired_roots=_union(acquired);delivered_chars,delivered_roots=_union(delivered)
    candidates=set()
    for artifact in state.get('artifacts',{}).values():
        if type(artifact)is dict and artifact.get('kind')=='SOURCE_CHANGES':
            for change in (artifact.get('value')or{}).get('changes',[]):
                if type(change)is dict and type(change.get('path'))is str:candidates.add(change['path'])
    return {'policy':POLICY,
        'acquisition':{'operations':acquisition_count,'source_characters':acquired_chars,'source_versions':acquired_roots},
        'model_delivery':{'completed_responses':completed,'source_characters':delivered_chars,'source_versions':delivered_roots,
            'coverage':'EXPLICIT_MEASURED_WINDOWS_ONLY;UNMEASURED_LEGACY_CALLS_UNKNOWN'},
        'planning_control':planning,'implementation':{'candidate_paths':len(candidates)},'behavior_checks':checks,
        'publication':{'state':state.get('source_effect','UNKNOWN'),'goal_verified':state.get('goal_verified')is True},
        'qualification':'SEPARATE_ACQUISITION_DELIVERY_CONTROL_AND_VERIFIED_EFFECT;COUNTS_DO_NOT_COMPLETE_GOAL'}
