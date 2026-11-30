"""Lossless history carriers in ArtifactRegistry; no new store or scheduler.

Chunks are content-addressed and immutable. The reducer sees its original
complete state after exact hydration; only the persisted carrier is compacted.
"""
from copy import deepcopy
from .store import canonical,digest,IntegrityError

POLICY='BOUNDED_ARCHIVE_V1'
KIND='PROBLEM_HISTORY_CHUNK'
OBJECTS={'semantic_cloud','context','artifacts','source_workflow','knowledge_ledger'}
LISTS={'observations':32,'events':64,'briefs':16,'calls':32,'artifact_versions':16}


def pack(registry,run):
    if run.get('retention_policy')!=POLICY:return run
    result=deepcopy(run);carriers={}
    def retain(name,value):
        fingerprint=digest(value);key='problem-history:'+digest([run['id'],name,fingerprint])
        try:record=registry.get(key)['artifact']
        except KeyError:
            record=registry.put({'id':key,'identity_ref':key,'kind':KIND,'name':'Historia · '+name,
                'scope':'CANDIDATE','payload':{'problem_id':run['id'],'source_root_binding':run['source_root_binding'],
                'field':name,'content_digest':fingerprint,'value':value}},0)['artifact']
        if record['payload']['content_digest']!=fingerprint:raise IntegrityError('PROBLEM_HISTORY_DIGEST_COLLISION')
        return {'id':key,'digest':fingerprint,'record_digest':record['digest']}
    for name,tail_size in LISTS.items():
        values=result.get(name,[])
        if len(values)<=tail_size:continue
        older=values[:-tail_size];chunks=[];block=[];size=0
        # Stable blocks avoid copying all prior bytes on every new tick.
        for row in older:
            amount=len(canonical(row).encode())
            if block and (len(block)>=32 or size+amount>192000):
                chunks.append(retain(name,block));block=[];size=0
            block.append(row);size+=amount
        if block:chunks.append(retain(name,block))
        carriers[name]={'chunks':chunks,'count':len(values),'tail_count':tail_size}
        result[name]=values[-tail_size:]
    for name in sorted(OBJECTS):
        if name in result and len(canonical(result[name]).encode())>128000:
            carriers[name]={'value':retain(name,result.pop(name))}
    if carriers:result['history_carriers']={'policy':POLICY,'fields':carriers}
    return result


def hydrate(registry,run):
    marker=run.get('history_carriers')
    if not marker:return run
    if marker.get('policy')!=POLICY or run.get('retention_policy')!=POLICY:
        raise IntegrityError('PROBLEM_HISTORY_POLICY')
    result=deepcopy(run);result.pop('history_carriers')
    def reading(name,pin):
        record=registry.get(pin['id'])['artifact'];value=record['payload']
        if (record['kind']!=KIND or record['digest']!=pin['record_digest']
                or value.get('problem_id')!=run['id'] or value.get('source_root_binding')!=run['source_root_binding']
                or value.get('field')!=name or value.get('content_digest')!=pin['digest']
                or digest(value.get('value'))!=pin['digest']):
            raise IntegrityError('PROBLEM_HISTORY_PIN_CHANGED')
        return deepcopy(value['value'])
    for name,carrier in marker['fields'].items():
        if name in OBJECTS:result[name]=reading(name,carrier['value']);continue
        if name not in LISTS:raise IntegrityError('PROBLEM_HISTORY_FIELD')
        rows=[]
        for pin in carrier['chunks']:rows.extend(reading(name,pin))
        rows.extend(result.get(name,[]))
        if len(rows)!=carrier['count']:raise IntegrityError('PROBLEM_HISTORY_COUNT')
        result[name]=rows
    return result
