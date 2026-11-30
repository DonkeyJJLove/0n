"""Operator retirement through the existing exact transport owner.

Closing a wait does not undo a send, produce an answer or cancel remote
generation. Unknown handoffs remain pending; history and original pins stay.
"""
from copy import deepcopy
import re
from .store import digest

SCHEMA='lion.problem-transport-retirement/v1'
PINS=('request_id','conversation_id','request_message_id','binding_epoch','lane_id',
      'context_digest','shared_context_digest','projection_digest')


def intent(run,call,close_waiting):
    return {'schema':SCHEMA,'mission_id':run['id'],'call_id':call['id'],
        'selection_digest':digest([run['source_root_binding'],run['id'],call['id'],
            call.get('context_digest'),run.get('conversation')]),
        'close_waiting_requested':close_waiting,'status':'PENDING','closed':False,
        'reason':'EXACT_OWNER_READBACK_REQUIRED','new_saas_sends':0,
        'provider_execution_cancelled':'NOT_ASSERTED',
        'qualification':'OPERATOR_RETIREMENT;NOT_MODEL_ANSWER_OR_GOAL_PROOF'}


def resolve(broker,run,call,close_waiting):
    value=intent(run,call,close_waiting)
    def pending(reason):return {**value,'reason':reason}
    def closed(reason,**proof):return {**value,'status':'CLOSED','closed':True,'reason':reason,**proof}
    try:ex=broker.get(call['id'])
    except KeyError as error:
        if error.args==(call['id'],)and call.get('dispatch_started')is not True:
            return closed('EXACT_BROKER_ABSENCE_BEFORE_DISPATCH',prior_send_count=0)
        return pending('EXACT_BROKER_ABSENCE_AFTER_DISPATCH_UNKNOWN')
    if (ex.get('id')!=call['id']or ex.get('conversation_id')!=(run.get('conversation')or{}).get('id')):
        return pending('EXACT_RETIREMENT_EXCHANGE_BINDING_MISMATCH')
    pin=(call.get('transport_preflight')or{}).get('compiled_sha256')
    if pin is not None and ex.get('canonical_sent_message_sha256')!=pin:
        return pending('EXACT_RETIREMENT_PAYLOAD_BINDING_MISMATCH')
    sends=ex.get('send_count');value.update(exchange_id=ex['id'],prior_send_count=sends,
        canonical_request_id=ex.get('canonical_request_id'))
    if ex.get('state')in {'PLANNED','CANCELLED'}and type(sends)is int and sends==0:
        result=broker.cancel_unsent(ex['id'],ex['projection_digest'])
        current=result.get('exchange')or{}
        if (result.get('cancelled')is True and current.get('id')==ex['id']
                and current.get('state')=='CANCELLED'and type(current.get('send_count'))is int
                and current['send_count']==0):
            return closed('EXACT_UNSENT_REQUEST_CANCELLED',owner_cancellation=deepcopy(result))
        return pending('EXACT_UNSENT_CANCELLATION_NOT_CONFIRMED')
    if not close_waiting:return pending('ADMITTED_WAIT_REQUIRES_EXPLICIT_OPERATOR_CLOSURE')
    leg=ex.get('canonical_leg')or{};pins=leg.get('dispatch_pins')or{};transport=leg.get('transport')or{}
    if (type(sends)is not int or sends!=1 or pins.get('request_id')!=ex.get('canonical_request_id')
            or any(key not in pins for key in PINS)or type(pins.get('binding_epoch'))is not int
            or type(transport.get('external_send_count'))is not int or transport['external_send_count']!=1
            or not re.fullmatch('[a-f0-9]{64}',str(transport.get('dispatch_digest','')))):
        return pending('EXACT_ADMITTED_SEND_REQUIRED_NO_GUESS_OR_REPLAY')
    method=getattr(broker,'close_waiting',None)
    if not callable(method):return pending('EXACT_CLOSURE_OWNER_UNAVAILABLE')
    def valid(result):
        return not (result.get('schema')!='lion.canonical-saas-close-wait-result/v1'
            or any(type(result.get(k))is not type(pins[k])or result[k]!=pins[k]for k in PINS)
            or result.get('dispatch_digest')!=transport['dispatch_digest']
            or type(result.get('external_send_count'))is not int or result['external_send_count']!=0
            or type(result.get('prior_external_send_count'))is not int or result['prior_external_send_count']!=1
            or result.get('authority_effect')!='NONE'or result.get('automatic_queue_dispatch')is not False)
    result=method(ex['id'],ex['canonical_request_id'])
    if not valid(result):
        return pending('EXACT_CLOSURE_OWNER_PROOF_MISMATCH')
    if (result.get('closed')is False and result.get('state')=='WAITING_CANONICAL_TERMINAL_READBACK'
            and callable(getattr(broker,'read_waiting',None))):
        # The operator already requested closure. The canonical terminal event
        # may arrive just after its first receipt. One exact observation may
        # finish that same intent; never poll forever or infer closure from READY.
        try:observed=broker.read_waiting(ex['id'],ex['canonical_request_id'])
        except Exception as error:
            value['owner_closure']=deepcopy(result)
            return {**value,'reason':'WAITING_CANONICAL_TERMINAL_READBACK',
                'terminal_readback':{'state':'READBACK_UNAVAILABLE','error_type':type(error).__name__}}
        owner=observed.get('owner_readback')or{}
        value['terminal_readback']={k:deepcopy(owner[k]) for k in
            ('state','closed','response_observed','request_id')if k in owner}
        if (owner.get('schema')=='lion.canonical-saas-read-wait-result/v1'
                and owner.get('closed')is True and owner.get('state')in {'TERMINAL_NO_RESPONSE','RESPONDED'}
                and all(type(owner.get(k))is type(pins[k])and owner[k]==pins[k]for k in PINS)
                and owner.get('dispatch_digest')==transport['dispatch_digest']
                and type(owner.get('external_send_count'))is int and owner['external_send_count']==0
                and type(owner.get('prior_external_send_count'))is int and owner['prior_external_send_count']==1
                and owner.get('authority_effect')=='NONE'and owner.get('automatic_queue_dispatch')is False):
            result=method(ex['id'],ex['canonical_request_id'])
            if not valid(result):return pending('EXACT_CLOSURE_OWNER_PROOF_MISMATCH')
    value['owner_closure']=deepcopy(result)
    if (result.get('closed')is True and result.get('state')in {'ABANDONED_NO_RESPONSE','RECONCILED'}):
        return closed('EXACT_ADMITTED_WAIT_CLOSED',owner_closure=deepcopy(result))
    return pending('WAITING_CANONICAL_TERMINAL_READBACK')
