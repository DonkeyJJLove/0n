"""Explicit recovery of one retired development run; no new mission authority."""
from copy import deepcopy
import re
import sqlite3
from .store import ConflictError,digest,now
from .runtime_bridge import DISPATCH_PINS
from hashlib import sha256

RETIRED={'TIMED_OUT','CANCELLED','REJECTED','WORKER_FAILED'}
SCAN_LIMIT=10000
READ_ERRORS=(RuntimeError,ValueError,OSError,KeyError,TypeError,sqlite3.Error)


def _owned(owner,run):
    if run.get('source_root_binding')!=digest(str(owner.root)):
        raise ConflictError('DEVELOPMENT_RECOVERY_SOURCE_ROOT_MISMATCH')


def _unavailable(reason='BROWSER_READBACK_UNAVAILABLE'):
    return {'schema':'lion.development-recovery/v1','items':[],
        'status':'UNAVAILABLE','reason':reason,'external_send_count':0}


def _eligible(ex,blocker):
    leg=ex.get('canonical_leg') or {};pins=leg.get('dispatch_pins') or {};transport=leg.get('transport') or {}
    if not isinstance(pins,dict) or not set(DISPATCH_PINS)<=set(pins):return False
    if set(pins)-set(DISPATCH_PINS)-{'synchronization_checkpoint_digest'}:return False
    if any(type(blocker.get(key)) is not type(pins[key]) or blocker.get(key)!=pins[key] for key in DISPATCH_PINS):return False
    if any(type(pins[key]) is not int or pins[key]<1 for key in DISPATCH_PINS if key=='binding_epoch'):return False
    if any(not isinstance(pins[key],str) or not pins[key] for key in DISPATCH_PINS if key!='binding_epoch'):return False
    if (blocker.get('synchronization_checkpoint_digest') or None)!=(pins.get('synchronization_checkpoint_digest') or None):return False
    pin=transport.get('dispatch_digest')
    return bool(isinstance(pin,str) and re.fullmatch(r'[a-f0-9]{64}',pin)
        and blocker.get('dispatch_digest')==pin and blocker.get('recovery_eligible') is True
        and pins['request_id']==ex.get('canonical_request_id')
        and type(ex.get('send_count')) is int and ex['send_count']==1
        and type(transport.get('external_send_count')) is int and transport['external_send_count']==1)


def recovery_status(owner):
    try:
        status=owner.invoke('runtime.conversations.browser-status',{})
    except READ_ERRORS:
        # This is an observation. In particular, losing the status endpoint
        # after a durable exact closure must not turn that closure into a
        # missing acknowledgment or prompt a second owner effect.
        return _unavailable()
    status=status.get('result',status) if isinstance(status,dict) else None
    if not isinstance(status,dict) or status.get('status')!='SCOPED_DISPATCH_READY':
        return _unavailable(status.get('error','BROWSER_READBACK_UNAVAILABLE') if isinstance(status,dict) else 'BROWSER_READBACK_UNAVAILABLE')
    blockers=status.get('blockers',[])
    if not isinstance(blockers,list) or len(blockers)>16:raise ValueError('DEVELOPMENT_RECOVERY_BLOCKER_CONTRACT')
    indexed={b['request_id']:b for b in blockers if isinstance(b,dict) and isinstance(b.get('request_id'),str)}
    items=[];matched=set();scanned=0;offset=0;scan_truncated=False;read_failures=0
    # Only existing retired runs from this source root are actionable. Never
    # retire a request from another app, conversation or still-active mission.
    while indexed and scanned<SCAN_LIMIT:
        try:page=owner.registry.query(kind='BRANCH_DEVELOPMENT_REQUEST',limit=100,offset=offset)
        except READ_ERRORS:return _unavailable('DEVELOPMENT_RECOVERY_HISTORY_UNAVAILABLE')
        for entry in page['items']:
            scanned+=1
            try:
                # These are local historical documents. Do not refresh a SaaS
                # exchange or let a foreign source root abort the entire scan.
                record=owner.registry.get(entry['id'])['artifact'];run=record['payload']
                if run.get('state') not in RETIRED or run.get('source_root_binding')!=digest(str(owner.root)):continue
                active=run.get('fleet_active_transport') or run.get('review_transport') or run.get('transport') or {}
                if not active.get('request_id'):continue
                ex=owner.devices.broker._raw(active['request_id'])
                blocker=indexed.get(ex.get('canonical_request_id'))
                if not blocker:continue
                eligible=_eligible(ex,blocker);matched.add(ex['canonical_request_id'])
                item={'run_id':run['id'],'revision':record['revision'],'description':run['description'],
                    'state':run['state'],'exchange_id':ex['id'],'canonical_request_id':ex['canonical_request_id'],
                    'can_read_waiting':True,
                    'can_close_waiting':eligible,'reason':blocker.get('recovery_refusal_code') or ('RETIRED_RUN_WAITING_FOR_EXACT_RESPONSE' if eligible else 'EXACT_READBACK_REQUIRED'),
                    'dispatch_state':blocker.get('state'),'sequence_index':(run.get('sequence') or {}).get('index'),
                    'external_send_count':ex.get('send_count')}
                previous=run.get('waiting_readback')
                if (isinstance(previous,dict) and previous.get('run_id')==run['id'] and previous.get('exchange_id')==ex['id']
                        and previous.get('canonical_request_id')==ex['canonical_request_id']
                        and previous.get('exact_identity')==(ex.get('canonical_leg') or {}).get('dispatch_pins')):
                    item['last_readback']={key:deepcopy(previous[key]) for key in ('state','answer_observed','closed','reason','observed_at')
                        if key in previous and (type(previous[key])is bool if key in {'answer_observed','closed'} else isinstance(previous[key],str) and len(previous[key])<=1000)}
                    item['last_readback']['qualification']='LAST_STORED_OBSERVATION;NOT_FRESH_OWNER_EVIDENCE'
                items.append(item)
            except READ_ERRORS:read_failures+=1
        if matched==set(indexed) or not page.get('has_more') or not page['items']:break
        offset+=len(page['items'])
        if scanned>=SCAN_LIMIT:scan_truncated=True
    return {'schema':'lion.development-recovery/v1','status':'OBSERVED','items':items,
        'blocker_count':status.get('blocker_count',status.get('unresolved_count')),
        'unmatched_blocker_count':len(set(indexed)-matched),'records_scanned':scanned,
        'scan_truncated':scan_truncated,'blockers_truncated':status.get('blockers_truncated') is True,
        'historical_read_failures':read_failures,
        'qualification':'EXACT_EXISTING_RETIRED_RUNS_ONLY;NO_RESUME_OR_SEND','external_send_count':0}


def read_waiting(owner,body):
    """Explicit exact owner readback, isolated from the current draft/mission.

    Only an already completed old response may be handed between its owners.
    A pending cognitive turn stays pending; this function never completes it.
    """
    if type(body)is not dict or set(body)!={'id','expected_revision','expected_canonical_request_id'}:
        raise ValueError('DEVELOPMENT_READ_WAIT_FIELDS')
    with owner.lock:
        record=owner._load(body['id']);run=deepcopy(record['payload']);_owned(owner,run)
        if type(body['expected_revision'])is not int or body['expected_revision']!=record['revision']:
            raise ConflictError('DEVELOPMENT_STALE_REVISION')
        if run['state'] not in RETIRED:raise ConflictError('DEVELOPMENT_READ_WAIT_RETIRED_RUN_REQUIRED')
        active=run.get('fleet_active_transport') or run.get('review_transport') or run.get('transport') or {}
        if not active.get('request_id'):raise ValueError('DEVELOPMENT_READ_WAIT_EXCHANGE_REQUIRED')
        raw=owner.devices.broker._raw(active['request_id'])
        pins=deepcopy((raw.get('canonical_leg') or {}).get('dispatch_pins') or {})
        if (raw.get('id')!=active['request_id'] or raw.get('canonical_request_id')!=body['expected_canonical_request_id']
                or pins.get('request_id')!=body['expected_canonical_request_id']
                or not set(DISPATCH_PINS)<=set(pins) or set(pins)-set(DISPATCH_PINS)-{'synchronization_checkpoint_digest'}):
            raise ConflictError('DEVELOPMENT_READ_WAIT_EXACT_IDENTITY_REQUIRED')
        readback={'run_id':run['id'],'exchange_id':raw['id'],'canonical_request_id':raw['canonical_request_id'],
            'exact_identity':pins,'state':'READBACK_UNAVAILABLE','answer_observed':False,'closed':False,
            'observed_at':now(),
            'reason':'EXACT_OWNER_READBACK_REQUIRED','external_send_count':0,'authority_effect':'NONE',
            'qualification':'ARCHIVAL_EXACT_OLD_REQUEST_ONLY;NO_RETIRED_MISSION_RESUME_OR_NEW_SEND'}
        try:
            result=owner.devices.broker.read_waiting(raw['id'],raw['canonical_request_id'])
            ex=result['exchange'];observed=result['owner_readback']
            if (ex.get('id')!=raw['id'] or ex.get('canonical_request_id')!=raw['canonical_request_id']
                    or (ex.get('canonical_leg') or {}).get('dispatch_pins')!=pins):
                raise ValueError('DEVELOPMENT_READ_WAIT_READBACK_IDENTITY_CHANGED')
            readback['owner_readback']=deepcopy(observed);readback['closed']=observed.get('closed') is True
            proof=ex.get('proof') or {};response_ref=proof.get('canonical_response_ref') or {};response=ex.get('response')
            answer=(ex.get('state')=='DELIVERED' and isinstance(response,str) and bool(response.strip())
                and ex.get('response_digest')==sha256(response.encode('utf-8')).hexdigest()
                and observed.get('state')=='RESPONDED' and observed.get('response_digest')==ex.get('response_digest')
                and proof.get('method')=='CANONICAL_DELIVERED_EVENT' and response_ref.get('provider')=='SAAS'
                and response_ref.get('conversation_id')==pins['conversation_id']
                and response_ref.get('message_id')==ex.get('canonical_response_message_id')
                and bool(response_ref.get('event_id')))
            if answer:
                readback.update(state='ANSWER_OBSERVED',answer_observed=True,response=response,
                    response_digest=ex['response_digest'],reason='EXACT_CANONICAL_ANSWER_OBSERVED')
            elif observed.get('state')=='TERMINAL_NO_RESPONSE' and observed.get('closed') is True:
                readback.update(state='TERMINAL_NO_RESPONSE',reason='EXACT_OWNER_TERMINAL_NO_RESPONSE')
            elif observed.get('state')=='WAITING_TURN_COMPLETION':
                readback.update(state='WAITING_TURN_COMPLETION',reason='EXACT_OLD_TURN_STILL_PENDING')
            elif observed.get('state') in {'RESPONDED','TERMINAL_NO_RESPONSE'}:
                readback.update(state='WAITING_OWNER_DELIVERY',reason='EXACT_GATEWAY_DELIVERY_NOT_YET_OBSERVED')
            else:readback.update(state='READBACK_UNKNOWN',reason=observed.get('error') or observed.get('owner_status') or observed.get('state') or 'EXACT_OWNER_READBACK_UNKNOWN')
            if result.get('projection_error'):readback['projection_error']=result['projection_error']
        except READ_ERRORS as error:
            readback.update(state='READBACK_UNAVAILABLE',reason=str(error)[:1000] or 'EXACT_OWNER_READBACK_UNAVAILABLE')
        run['waiting_readback']=deepcopy(readback)
        saved=record;annotation={'status':'PENDING','reason':'DEVELOPMENT_RECOVERY_ANNOTATION_FAILED'}
        try:
            saved=owner.registry.put({'id':record['id'],'payload':run},record['revision'])['artifact']
            annotation={'status':'SAVED'}
        except Exception:
            try:
                observed=owner.registry.get(record['id'])['artifact'];_owned(owner,observed['payload'])
                if observed['id']==record['id'] and observed['payload'].get('waiting_readback')==readback:
                    saved=observed;annotation={'status':'CONFIRMED_BY_READBACK'}
            except Exception:pass
        diagnostics=[]
        try:
            owner.observations.event(run['id'],['read-wait',raw['canonical_request_id'],readback['state']],
                'RECOVERY','Odczytano odpowiedź poprzedniego żądania' if readback['answer_observed'] else 'Odczytano stan poprzedniego żądania',
                data={'state':readback['state'],'answer_observed':readback['answer_observed'],'external_send_count':0})
        except Exception:diagnostics.append('DEVELOPMENT_RECOVERY_EVENT_UNAVAILABLE')
        try:projected=owner._result(saved)['run']
        except Exception:
            projected={**deepcopy(saved['payload']),'id':saved['id'],'revision':saved['revision']}
            diagnostics.append('DEVELOPMENT_RECOVERY_PROJECTION_UNAVAILABLE')
        try:recovery=recovery_status(owner)
        except Exception:recovery=_unavailable('DEVELOPMENT_RECOVERY_STATUS_UNAVAILABLE')
        return {'schema':'lion.development-read-waiting/v1','readback':readback,'run':projected,
            'annotation':annotation,'diagnostics':diagnostics,'recovery':recovery,'external_send_count':0}


def close_waiting(owner,body):
    if type(body) is not dict or set(body)!={'id','expected_revision','expected_canonical_request_id'}:
        raise ValueError('DEVELOPMENT_CLOSE_WAIT_FIELDS')
    with owner.lock:
        record=owner._load(body['id']);run=deepcopy(record['payload']);_owned(owner,run)
        if type(body['expected_revision']) is not int or body['expected_revision']!=record['revision']:
            raise ConflictError('DEVELOPMENT_STALE_REVISION')
        if run['state'] not in RETIRED:raise ConflictError('DEVELOPMENT_CLOSE_WAIT_RETIRED_RUN_REQUIRED')
        active=run.get('fleet_active_transport') or run.get('review_transport') or run.get('transport') or {}
        if not active.get('request_id'):raise ValueError('DEVELOPMENT_CLOSE_WAIT_EXCHANGE_REQUIRED')
        result=owner.devices.broker.close_waiting(active['request_id'],body['expected_canonical_request_id'])
        # A broker cancellation is not a model response, a rollback of the
        # browser send, or permission to run another program.
        run['waiting_closure']=deepcopy(result)
        saved=record;annotation={'status':'PENDING','reason':'DEVELOPMENT_RECOVERY_ANNOTATION_FAILED'}
        try:
            # This is an annotation of an already retired run. Avoid _save's
            # timing/snapshot side effects and retain its original end time.
            saved=owner.registry.put({'id':record['id'],'payload':run},record['revision'])['artifact']
            annotation={'status':'SAVED'}
        except Exception:
            # Registry.put may commit before its final readback fails. Observe
            # that exact proof; never invent the next revision or repeat cancel.
            try:
                observed=owner.registry.get(record['id'])['artifact']
                _owned(owner,observed['payload'])
                if observed['id']==record['id'] and observed['payload'].get('waiting_closure')==result:
                    saved=observed;annotation={'status':'CONFIRMED_BY_READBACK'}
            except Exception:pass
        diagnostics=[]
        try:
            owner.observations.event(run['id'],['close-wait',result.get('request_id'),result.get('state')],
                'RECOVERY','Zakończono oczekiwanie bez odpowiedzi' if result.get('state')=='ABANDONED_NO_RESPONSE' else 'Odczytano stan poprzedniego żądania',
                data={'state':result.get('state'),'closed':result.get('closed'),'external_send_count':0})
        except Exception:diagnostics.append('DEVELOPMENT_RECOVERY_EVENT_UNAVAILABLE')
        try:projected=owner._result(saved)['run']
        except Exception:
            projected={**deepcopy(saved['payload']),'id':saved['id'],'revision':saved['revision']}
            if saved.get('digest'):projected['artifact_digest']=saved['digest']
            diagnostics.append('DEVELOPMENT_RECOVERY_PROJECTION_UNAVAILABLE')
        try:recovery=recovery_status(owner)
        except Exception:recovery=_unavailable('DEVELOPMENT_RECOVERY_STATUS_UNAVAILABLE')
        return {'schema':'lion.development-close-wait/v1','closed':result.get('closed') is True,
            'retirement':deepcopy(result),'run':projected,'annotation':annotation,
            'diagnostics':diagnostics,'recovery':recovery,'external_send_count':0}
