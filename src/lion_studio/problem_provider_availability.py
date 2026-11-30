"""Exact known pre-admission absence, distinct from a rejected model answer.

No liveness guess, provider HTTP error, timeout or missing ACK is sufficient.
The existing LOCAL owner must have closed its preflight with this invocation
absent from the exact journal and zero inference attempts.
"""
from copy import deepcopy
import re


def saas_start_blockage(observed):
    """A fresh owner send fence blocks activation, never cancels older work.

    Unknown availability still follows the existing explicit startup path.
    Only the typed paused canonical owner can attest its own queue fence.
    The projection grants no permission to dispatch, close or replay a row.
    """
    if (type(observed) is not dict
            or observed.get('schema')!='lion.canonical-saas-dispatch-status/v1'
            or observed.get('protocol')!='lion.canonical-saas-dispatch-once/v1'
            or observed.get('status')!='SCOPED_DISPATCH_READY'
            or observed.get('consumer_enabled') is not False
            or observed.get('automatic_queue_dispatch') is not False
            or type(observed.get('source_sha256')) is not str
            or not re.fullmatch('[0-9a-f]{64}',observed['source_sha256'])):
        return None
    count=observed.get('blocker_count',observed.get('unresolved_count'))
    if type(count) is not int or count<=0:
        return None
    from .store import digest
    fields={'request_id','conversation_id','request_message_id','binding_epoch','lane_id',
        'context_digest','shared_context_digest','projection_digest','dispatch_digest',
        'state','admission_state','recovery_eligible','recovery_revision','refusal_code'}
    rows=[]
    for row in observed.get('blockers',[])[:16] if type(observed.get('blockers')) is list else []:
        if type(row) is not dict:continue
        rows.append({key:deepcopy(value)for key,value in row.items()if key in fields and
            (type(value) is str and len(value)<=1024 or key=='binding_epoch' and type(value)is int and value>0
             or key=='recovery_eligible' and type(value)is bool)})
    basis={'source_sha256':observed['source_sha256'],'blocker_count':count,'blockers':rows}
    return {'schema':'lion.problem-start-blockage/v1','status':'BLOCKED',
        'reason':'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK','basis_digest':digest(basis),**basis,
        'new_model_calls':0,'external_send_count':0,'authority_effect':'NONE',
        'qualification':'OWNER_QUEUE_FENCE;NO_MISSION_ACTIVATION_OR_PROMPT;OLDER_WORK_NOT_CANCELLED'}


def saas_preparation_absence(call, value):
    """A structural preparation refusal plus exact owner journal absence.

    The raw preparation error says nothing about an existing request. Only
    the producer's closed, context-bound NOT_FOUND observation can constrain
    a later role choice. In particular the historical error string alone
    must never become proof of a missing send or permission for replay.
    """
    if (call.get('provider')!='SAAS' or value.get('status')!='REJECTED'
            or value.get('reason')!='CANONICAL_CONNECTION_BLOCKED: CANONICAL_COMPONENTS_UNAVAILABLE'
            or value.get('qualification')!='THIS_REQUEST_PREPARATION_FAILED_BEFORE_EXECUTE;NO_TRANSPORT_REPLAY'
            or type(value.get('inference_count')) is not int or value['inference_count']!=0
            or type(call.get('id')) is not str or not call['id']
            or type(call.get('context_digest')) is not str or not call['context_digest']):return None
    receipt=value.get('receipt')
    if (type(receipt) is not dict or receipt.get('request_id')!=call['id']
            or receipt.get('state')!='FAILED' or type(receipt.get('send_count')) is not int
            or receipt['send_count']!=0 or receipt.get('canonical_status')!='PREPARATION_BLOCKED'
            or 'canonical_request_id' not in receipt or receipt['canonical_request_id'] is not None):return None
    proof=receipt.get('preparation_refusal')
    if (type(proof) is not dict or proof.get('schema')!='lion.problem-saas-preparation-refusal/v1'
            or proof.get('request_id')!=call['id']
            or proof.get('invocation_context_digest')!=call['context_digest']
            or proof.get('broker_state')!='NOT_FOUND' or proof.get('execute_called') is not False
            or type(proof.get('external_send_count')) is not int or proof['external_send_count']!=0
            or proof.get('authority_effect')!='NONE'):return None
    return {'state':'TRANSPORT_UNAVAILABLE','call_id':call['id'],'reason':value['reason'],
        'receipt':deepcopy(receipt),'external_send_count':0,
        'qualification':'EXACT_PREPARATION_ABSENCE;NOT_A_MODEL_ANSWER_OR_PERMANENT_AVAILABILITY_CLAIM'}


def saas_pre_submission_absence(call, value):
    """The owned adapter has no scoped carrier; no intent was submitted.

    This exact closed refusal can constrain later choices. A timeout, an
    HTTP error, a canonical request id or an uncertain send cannot do so.
    It never authorizes replay of the failed operation on another provider.
    """
    preparation=saas_preparation_absence(call,value)
    if preparation is not None:return preparation
    if call.get('provider')!='SAAS' or value.get('status')!='REJECTED':return None
    reason=value.get('reason');receipt=value.get('receipt')
    if (type(reason) is not dict or reason.get('code')!='CANONICAL_SCOPED_SAAS_TRANSPORT_UNAVAILABLE'
            or reason.get('type')!='ValueError' or type(receipt) is not dict
            or receipt.get('request_id')!=call.get('id') or not call.get('id')
            or receipt.get('state')!='FAILED' or type(receipt.get('send_count')) is not int
            or receipt['send_count']!=0 or receipt.get('canonical_status')!='REJECTED_BEFORE_SUBMISSION'
            or receipt.get('canonical_request_id') is not None):return None
    return {'state':'TRANSPORT_UNAVAILABLE','call_id':call['id'],'reason':deepcopy(reason),
        'external_send_count':0,'qualification':'EXACT_PRE_SUBMISSION_ABSENCE;NOT_A_MODEL_ANSWER_OR_PERMANENT_AVAILABILITY_CLAIM'}


def saas_connection_blockage(call,value):
    """A known new-call absence does not close the older unresolved request."""
    reason=value.get('reason')
    if type(reason) is not str or not (reason.startswith('CANONICAL_CONNECTION_TIMEOUT:') or reason in {
        'CANONICAL_CONNECTION_BLOCKED: EXACT_UNRESOLVED_SEND_REQUIRES_READBACK',
        'CANONICAL_CONNECTION_BLOCKED: CANONICAL_SESSION_NOT_OBSERVED'}):return None
    proof=saas_preparation_absence(call,{**value,
        'reason':'CANONICAL_CONNECTION_BLOCKED: CANONICAL_COMPONENTS_UNAVAILABLE'})
    if proof is None:return None
    return {**proof,'status':'PROVIDER_CONNECTION_BLOCKED','provider':'SAAS','reason':reason,
        'next':'OPEN_SHARED_CONNECTION_VIEW;READ_EXACT_OLD_WAIT_OR_LOGIN;NEW_EXPLICIT_MISSION',
        'qualification':'EXACT_NEW_REQUEST_NOT_ADMITTED;OLDER_SEND_REMAINS_UNRESOLVED;NO_REPLAY'}


def saas_journal_capacity(run, call, value):
    """Only a bound, typed zero-send refusal proves journal backpressure.

    A timeout, a capacity word in free text, or an unknown send is insufficient.
    This is transport maintenance feedback, never a rejected model proposal.
    """
    if call.get('provider') != 'SAAS' or value.get('status') != 'REJECTED':
        return None
    receipt = value.get('receipt')
    if (type(receipt) is not dict or receipt.get('request_id') != call['id']
            or receipt.get('state') != 'FAILED' or type(receipt.get('send_count')) is not int
            or receipt['send_count'] != 0 or receipt.get('canonical_status') != 'PRE_DISPATCH_BLOCKED'):
        return None
    proof = receipt.get('pre_dispatch_refusal')
    if (type(proof) is not dict or proof.get('schema') != 'lion.studio-browser-dispatch-observation/v1'
            or proof.get('request_id') != receipt.get('canonical_request_id')
            or not isinstance(proof.get('request_id'), str) or not proof['request_id'].startswith('saas-')
            or proof.get('state') != 'PRE_DISPATCH_BLOCKED' or proof.get('attempt_admitted') is not False
            or type(proof.get('external_send_count')) is not int or proof['external_send_count'] != 0
            or proof.get('authority_effect') != 'NONE' or proof.get('reply_effect') != 'NO_SEND_ATTEMPT_ADMITTED'
            or proof.get('reason') not in {'EXACT_LEDGER_BUDGET_REQUIRES_OPERATOR','EXACT_RELAY_LEDGER_BUDGET'}):
        return None
    return {'status':'PROVIDER_CAPACITY_BLOCKED','provider':'SAAS','reason':proof['reason'],
        'call_id':call['id'],'receipt':deepcopy(receipt),'external_send_count':0,
        'next':'ARCHIVE_EXACT_CLOSED_TRANSPORT_HISTORY;PRESERVE_PENDING_TURNS_AND_CURRENT_CANDIDATE',
        'qualification':'EXACT_ZERO_SEND_CAPACITY_REFUSAL;NO_COGNITIVE_REPAIR_OR_AUTOMATIC_RESEND'}


def local_absence(run, call, value):
    if (call.get('provider') != 'LOCAL' or value.get('status') != 'REJECTED'
            or value.get('qualification') != 'EXACT_LOCAL_JOURNAL_ABSENCE_AFTER_ADMISSION_REFUSAL'
            or type(value.get('inference_count')) is not int or value['inference_count'] != 0
            or not str(value.get('reason', '')).startswith('RUNTIME_UNAVAILABLE:local_model')):
        return None
    receipt = value.get('receipt')
    if (type(receipt) is not dict or receipt.get('status') != 'NOT_FOUND'
            or type(receipt.get('inference_attempt_count')) is not int or receipt['inference_attempt_count'] != 0
            or receipt.get('provider_response_observed') is not False
            or receipt.get('invocation_id') != call['id']
            or receipt.get('invocation_context_digest') != call['context_digest']
            or receipt.get('runtime_binding_digest') != run['local_runtime_binding']['binding_digest']):
        return None
    return {'status':'PROVIDER_UNAVAILABLE', 'provider':'LOCAL', 'reason':value['reason'],
        'call_id':call['id'], 'receipt':deepcopy(receipt), 'inference_count':0,
        'next':'START_OR_REPAIR_CONFIGURED_LOCAL_SERVICE;NEW_EXPLICIT_MISSION_AFTER_READINESS',
        'qualification':'EXACT_OWNER_PREFLIGHT_ABSENCE;NO_MODEL_ANSWER_OR_UNCERTAIN_SEND;NO_REPLAY'}


def local_context_capacity(run, call, value):
    """A measured, exact no-inference refusal is not a bad model answer."""
    reason=str(value.get('reason',''))
    if not reason.startswith('RUNTIME_LOCAL_CONTEXT_EXHAUSTED:'):
        return None
    # Reuse the complete exact-owner absence proof, changing only the typed
    # known preflight reason for validation. Unknown outcomes stay unknown.
    proof=local_absence(run,call,{**value,'reason':'RUNTIME_UNAVAILABLE:local_model'})
    if proof is None:
        return None
    return {**proof,'status':'PROVIDER_CONTEXT_BLOCKED','reason':reason,
        **({'local_capacity':deepcopy(value['local_capacity'])}if type(value.get('local_capacity'))is dict else{}),
        'next':'INCREASE_CONFIGURED_MODEL_CONTEXT_OR_SELECT_SMALLER_INPUT;NEW_EXPLICIT_MISSION',
        'qualification':'EXACT_MEASURED_CONTEXT_REFUSAL;ZERO_INFERENCE;NO_AUTOMATIC_REPLAY'}
