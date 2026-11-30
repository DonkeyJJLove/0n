"""Read-only causal journal; delivery, validation and effects stay distinct."""
from copy import deepcopy

SCHEMA='lion.problem-journal/v1'
BAD={'FAILED','REJECTED','REJECTED_PROPOSAL','TRUNCATED','INVALID_FINAL','PROVIDER_UNAVAILABLE'}


def project(run):
    calls={row['id']:row for row in run.get('calls',[])}
    rows=[];retained=set()
    for event in run.get('events',[]):
        row=deepcopy(event)
        row['id']=run['id']+':event:'+str(event['seq'])
        row['problem_id']=run['id']
        row['phase']=('MODEL_RESPONSE' if event['kind']=='OBSERVATION' else
            'MODEL_REQUEST' if event['kind']=='COGNITION' else
            'VALIDATION' if event['kind']=='DECISION' else event['kind'])
        row['level']='ERROR' if event.get('status') in BAD else 'INFO'
        call=calls.get(event.get('call_id'),{})
        for key in ('provider','role','purpose','archive_ref','prompt_sha256','context_digest'):
            if key in call:row.setdefault(key,deepcopy(call[key]))
        if row.get('observation_ref'):retained.add(row['observation_ref'])
        rows.append(row)
    # Old releases persisted rejected proposals as observations but omitted
    # their UI event. Show the original fact, with no invented call relation.
    for observation in run.get('observations',[]):
        if observation['id'] in retained or observation['operation']['capability']!='decision_contract':continue
        result=observation['result']
        if result.get('status')!='REJECTED_PROPOSAL':continue
        rows.append({'id':observation['id'],'at':observation['observed_at'],
            'problem_id':run['id'],'kind':'DECISION','phase':'VALIDATION','level':'ERROR',
            'message':'Walidator odrzucił propozycję modelu','status':result['status'],
            'reason':deepcopy(result.get('reason')),'observation_ref':observation['id'],
            'correlation':'NOT_RECORDED_IN_HISTORICAL_EVENT',
            'qualification':'PROJECTION_OF_RETAINED_OWNER_OBSERVATION;NO_REPLAY_OR_STATE_CHANGE'})
    rows.sort(key=lambda row:(row.get('at',''),row.get('seq',0),row['id']))
    counts={'model_responses':sum(c.get('status')=='COMPLETED' for c in calls.values()),
        'rejected_proposals':sum(o['operation']['capability']=='decision_contract' and
            o['result'].get('status')=='REJECTED_PROPOSAL' for o in run.get('observations',[])),
        'worker_proposals':sum(o['operation']['capability']=='source.worker' and
            o['result'].get('status')=='PROPOSED' for o in run.get('observations',[])),
        'published':run.get('source_effect')=='APPLIED_AND_READBACK_RECONCILED'}
    return {'schema':SCHEMA,'problem_id':run['id'],'events':rows,'counts':counts,
        'qualification':'DURABLE_EVENT_AND_OBSERVATION_VIEW;MODEL_RESPONSE_IS_NOT_VALIDATION_OR_EFFECT'}
