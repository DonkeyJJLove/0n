"""Bounded views for existing assessment roles; no provider or effect owner.

Index automatic owner metadata and repeated postimages, never operator input.
All omitted material retains an exact context address and remains unread.
"""
from copy import deepcopy
from .store import digest


def assessment_delivery(state, supplied, purpose):
    """An intake tail is not a read requested by a later assessment role."""
    from .problem_context import child
    value=deepcopy(supplied);delivery=value.get('latest_tool_result')
    if type(delivery) is not dict:return value
    row=next((r for r in state.get('observations',[])
        if delivery.get('read')==child('/observations',r['id'])+'/result'
        and delivery.get('result_digest')==digest(r['result'])),None)
    if row is None:return value
    origin={'PLAN_REVIEW':'BOUND_PLAN_ASSESSMENT_PROTOCOL','PLAN_REPAIR':'BOUND_PLAN_REVISION_PROTOCOL'}[purpose]
    if row['operation'].get('origin')==origin:return value
    reference=row['result'].get('root_ref')or row['operation'].get('arguments',{}).get('pointer','')
    if (row['operation'].get('capability')!='context.read'
            or not reference.startswith(('/problem/initial_plan_port','/problem/catalog/'))):
        return value  # Literal source, operator input and unknown payloads survive.
    value.pop('latest_tool_result')
    value['earlier_input_index']={'read':delivery['read'],'digest':delivery['result_digest'],
        'delivery':'UNREAD_EARLIER_ROLE_INPUT;ASSESSOR_MAY_REQUEST_IT;NOT_CURRENT_ROLE_DELIVERY'}
    return value


def input_context(state, supplied):
    value={'operator_context':deepcopy(state.get('context',{}).get('operator_context',{})),
           'read':'/input_context','delivery':'OWNER_INDEX_UNREAD;OPERATOR_CONTEXT_LITERAL'}
    contract=state.get('context',{}).get('construction_contract')
    if isinstance(contract,dict):
        value['construction_contract']={'read':'/input_context/construction_contract',
            'digest':digest(contract),'delivery':'UNREAD_OWNER_RULES'}
    # Other fields are owner projections. The call separately carries the
    # immutable subject_binding. No client/operator field is clipped here.
    if supplied.get('architecture_model') is not None:
        value['architecture_model_read']='/input_context/architecture_model'
    return value


def plan_review(state, supplied, level=0):
    value=assessment_delivery(state,supplied,'PLAN_REVIEW')
    value['input_context']=input_context(state,value.get('input_context',{}))
    if 'host_protocol' in value:
        value['host_protocol']={'read':'/problem/host_protocol','delivery':'UNREAD_OWNER_PROCEDURE'}
    if level>=9:
        table=value['derived_plan'];columns=table['columns']
        # Retain all structural edges, file scopes and predicates. Model
        # descriptions alone may be explicitly indexed at this finite level.
        if 'description' in columns:
            at=columns.index('description')
            table['columns']=[key for key in columns if key!='description']
            table['rows']=[[cell for i,cell in enumerate(row)if i!=at]for row in table['rows']]
            table['meanings_read']='/problem/goal_agenda/obligations'
            table['meaning_index']='row list index; descriptions UNREAD; read before assessing'
    return value


def work_review(state, supplied):
    """Factor exact repeated windows, preserving every changed coordinate."""
    value=deepcopy(supplied)
    historical=value.get('historical_input_index')
    if isinstance(historical,dict):
        value['historical_input_index']={key:deepcopy(historical[key])for key in
            ('original_delta_read','worker_receipt_read')if key in historical}
        value['historical_input_index']['delivery']='UNREAD_PREIMAGE_METADATA;NOT_CURRENT_SOURCE'
        value.pop('selected_inputs',None)
    workflow=value.get('candidate_state')
    if isinstance(workflow,dict):
        value['candidate_state']={key:deepcopy(workflow[key])for key in
            ('retained_changed_paths','publication','behavior_verification')if key in workflow}
    value.pop('qualification',None)
    value.get('worker_delivery',{}).pop('qualification',None)
    positions={row['id']:i for i,row in enumerate((state.get('goal_agenda')or{}).get('obligations',[]))}
    for row in value.get('other_declared_work',[]):
        if row.get('id')in positions and 'description'in row:
            row.pop('description')
            row['description_read']='/problem/goal_agenda/obligations/'+str(positions[row['id']])+'/description'
    groups={}
    for row in value.pop('current_candidate_windows',[]):
        key=(row['path'],row['sha256'],row['content_read'])
        group=groups.setdefault(key,{'path':row['path'],'sha256':row['sha256'],
            'read':row['content_read'],'changed_regions':[],'windows':[],
            'delivery':'CURRENT_POSTIMAGE_WINDOWS;OTHER_BYTES_UNREAD;NOT_BEHAVIOR_PROOF'})
        group['changed_regions'].append([row['changed_start'],row['changed_end']])
        if 'content' in row:
            window={k:deepcopy(row[k])for k in ('start_offset','end_offset','content','complete_file')}
            if window not in group['windows']:group['windows'].append(window)
    # Two edits on one minified line often produced nearly identical 1200
    # character windows. Union exact overlaps rather than sending the same
    # postimage twice. Disagreement is retained, never silently reconciled.
    for group in groups.values():
        merged=[]
        for window in sorted(group['windows'],key=lambda row:row['start_offset']):
            if merged and window['start_offset']<=merged[-1]['end_offset']:
                prior=merged[-1];at=window['start_offset']-prior['start_offset']
                overlap=min(prior['end_offset'],window['end_offset'])-window['start_offset']
                if prior['content'][at:at+overlap]==window['content'][:overlap]:
                    if window['end_offset']>prior['end_offset']:
                        prior['content']+=window['content'][overlap:]
                        prior['end_offset']=window['end_offset']
                    prior['complete_file']=prior['complete_file']or window['complete_file']
                    continue
            merged.append(deepcopy(window))
        group['windows']=merged
    if groups:value['current_candidate_windows']=list(groups.values())
    # The full-file index and window index name the same current postimage.
    # Keep its exact path/hash/read once, with the original file length.
    retained=[]
    for source in value.get('current_candidate_sources',[]):
        group=next((g for g in groups.values()if g['path']==source.get('path')
            and g['read']==source.get('content_read')and g['sha256']==source.get('sha256')),None)
        if (group is not None and source.get('complete')is False and 'content'not in source
                and set(source)<= {'path','characters','sha256','content_read','complete','basis'}):
            group['file_characters']=source['characters']
        else:retained.append(source)
    if groups and not retained:value.pop('current_candidate_sources',None)
    elif 'current_candidate_sources'in value:value['current_candidate_sources']=retained
    historical=value.get('historical_input_index')or{}
    if historical.get('worker_receipt_read')==value.get('worker_delivery',{}).get('receipt_read'):
        historical.pop('worker_receipt_read',None)
    from .problem_review_windows import prefer_requested_read
    return prefer_requested_read(state,value)
