"""Exact pre-send continuation, separate from an admitted answer readback.

Only newly activated programs bind this policy. The original call, native
request, conversation and input hashes stay fixed. The response owner still
admits the first send; neither a queue poll nor a model opinion can do so.
"""
from copy import deepcopy
import re
from .store import digest

POLICY = 'EXACT_UNADMITTED_TRANSPORT_V1'
INTERVAL = 5.0
RESPONSE_POLICY = 'OWNER_BOUNDED_RESPONSE_OBSERVATION_V1'
DISPATCH_CLOCK = 'EXACT_OWNER_DISPATCH_ADMISSION_V1'


def dispatch_observation_start(run, call, exchange, clock):
    """Exact admitted owner time, opt-in and never inferred from handoff.

    A broker intent or canonical admission is not the external dispatch. Old
    programs and incomplete/foreign/future owner observations keep the original
    call clock. This fact grants no retry, cancellation or extra global time.
    """
    from datetime import datetime
    import math
    policy = run.get('context', {}).get('response_observation_policy') or {}
    if (call.get('provider') != 'SAAS' or policy.get('policy') != RESPONSE_POLICY
            or policy.get('clock_basis') != DISPATCH_CLOCK
            or call.get('response_observation_clock_basis') != DISPATCH_CLOCK
            or type(policy.get('max_seconds')) is not int or not 1 <= policy['max_seconds'] <= 600
            or call.get('response_observation_seconds') != policy['max_seconds']
            or type(call.get('response_observation_seconds')) is not int
            or type(exchange) is not dict or call.get('dispatch_started') is not True
            or type(clock) not in {int, float} or not math.isfinite(clock)
            or type(call.get('started_unix')) not in {int, float}
            or not math.isfinite(call['started_unix'])):
        return None
    leg = exchange.get('canonical_leg') or {}
    pins = leg.get('dispatch_pins') or {}; transport = leg.get('transport') or {}
    wire = (call.get('transport_preflight') or {}).get('compiled_sha256')
    if (exchange.get('id') != call.get('id')
            or exchange.get('conversation_id') != (run.get('conversation') or {}).get('id')
            or type(exchange.get('send_count')) is not int or exchange['send_count'] != 1
            or not _hex(wire) or exchange.get('canonical_sent_message_sha256') != wire
            or not _hex(exchange.get('identity_digest')) or not _pins_valid(pins)
            or exchange.get('canonical_readback_status') != 'OBSERVED'
            or exchange.get('canonical_observation_error') or leg.get('observation_error')
            or exchange.get('canonical_request_id') != pins['request_id']
            or exchange.get('canonical_conversation_id') != pins['conversation_id']
            or leg.get('transport_attempt_admitted') is not True
            or transport.get('schema') != 'lion.canonical-saas-dispatch-once-result/v1'
            or transport.get('state') != 'SEND_COMMITTED' or transport.get('status') != 'SEND_COMMITTED'
            or transport.get('authority_effect') != 'NONE' or transport.get('automatic_queue_dispatch') is not False
            or transport.get('consumer_enabled') is not False
            or transport.get('reply_effect') != 'SEND_ATTEMPT_ONLY_NOT_MODEL_RESULT'
            or type(transport.get('external_send_count')) is not int or transport['external_send_count'] != 1
            or not _hex(transport.get('dispatch_digest'))
            or any(key not in transport or type(transport[key]) is not type(pins[key]) or transport[key] != pins[key]
                   for key in PINS)):
        return None
    timestamp = leg.get('dispatch_admitted_at')
    if type(timestamp) is not str or not 1 <= len(timestamp) <= 80:
        return None
    try:
        parsed = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        admitted = parsed.timestamp()
    except (ValueError, OverflowError, OSError):
        return None
    if not math.isfinite(admitted) or not call['started_unix'] <= admitted <= clock:
        return None
    return admitted


def response_deadline(run,call,exchange=None,clock=None):
    start=call.get('started_unix');seconds=call.get('timeout_seconds')
    import math
    if any(type(v) not in {int,float} or not math.isfinite(v) for v in (start,seconds)) or seconds<=0:return None
    policy=run.get('context',{}).get('response_observation_policy') or {}
    configured=policy.get('max_seconds')
    if (call.get('provider')=='SAAS' and policy.get('policy')==RESPONSE_POLICY
            and type(configured) is int and 1<=configured<=600
            and type(call.get('response_observation_seconds')) is int
            and call['response_observation_seconds']==configured):seconds=configured
    admitted = dispatch_observation_start(run, call, exchange, clock)
    if admitted is not None:
        start = admitted
    return min(run.get('deadline_unix',start+seconds),start+seconds)

PINS = ('request_id', 'conversation_id', 'request_message_id', 'binding_epoch',
        'lane_id', 'context_digest', 'shared_context_digest', 'projection_digest')
TRANSIENT = frozenset({'EXACT_BROWSER_GENERATING_NO_ATTEMPT_ADMITTED'})
ADMISSION_PHASES = frozenset({'ADMITTED', 'CONVERSATION_CREATE_SUBMITTING',
    'CANONICAL_SUBMITTING', 'CANONICAL_QUEUED', 'DISPATCH_ADMITTED', 'TRANSPORT_RECHECKING'})


def _hex(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def _pins_valid(pins):
    return (type(pins.get('binding_epoch')) is int and pins['binding_epoch'] >= 1
        and all(isinstance(pins.get(k), str) and 1 <= len(pins[k]) <= 192
                for k in ('request_id', 'conversation_id', 'request_message_id', 'lane_id'))
        and all(_hex(pins.get(k)) for k in ('context_digest', 'shared_context_digest', 'projection_digest')))


def enabled(run):
    return (run.get('context') or {}).get('transport_continuation_policy') == POLICY


def response_pause(run, call, exchange, clock):
    """Stop automatic observation after an admitted call's finite deadline.

    A timeout does not prove an absent response, cancel the remote turn or
    permit another send. A later exact DELIVERED read still takes precedence.
    """
    unavailable=exchange.get('state') in {'READBACK_UNAVAILABLE','NOT_FOUND'} and exchange.get('send_count') is None
    admitted=(type(exchange.get('send_count')) is int and exchange['send_count']==1
        and exchange.get('state') in {'QUEUED','CANONICAL_SUBMITTING','RECOVERY_REQUIRED','SEND_UNKNOWN'})
    if (not enabled(run) or call.get('provider')!='SAAS' or call.get('dispatch_started') is not True
            or exchange.get('id')!=call.get('id') or not (unavailable or admitted)): return None
    deadline=response_deadline(run,call,exchange,clock)
    if deadline is None:return None
    if clock<deadline:return None
    admitted_start = dispatch_observation_start(run, call, exchange, clock)
    return {'schema':'lion.problem-response-observation/v1','call_id':call['id'],
        'request_id':exchange.get('canonical_request_id'),
        'conversation_id':exchange.get('canonical_conversation_id'),
        'broker_identity_digest':exchange.get('identity_digest'),
        'reason':'EXACT_RESPONSE_OBSERVATION_TIMEOUT','deadline_unix':deadline,
        'paused':True,'external_send_count':1 if admitted else None,'automatic_continuation':False,
        **({'clock_basis':DISPATCH_CLOCK,'response_started_unix':admitted_start} if admitted_start is not None else {}),
        'qualification':('ADMITTED_SEND_OUTCOME_UNKNOWN' if admitted else 'DISPATCH_ATTEMPT_READBACK_UNAVAILABLE_SEND_COUNT_UNKNOWN')+
            ';NO_CANCEL_REPLAY_COMPLETION_OR_PROVIDER_FALLBACK'}


def inspect(run, call, exchange, clock):
    """Pure classification of an exact owner read, never a send or readiness claim."""
    if (call.get('provider') != 'SAAS' or exchange.get('id') != call.get('id')
            or exchange.get('state') not in {'QUEUED', 'CANONICAL_SUBMITTING'} or type(exchange.get('send_count')) is not int
            or exchange['send_count'] != 0):
        return None
    leg = exchange.get('canonical_leg') or {}
    transport = leg.get('transport') or {}
    proof = transport.get('turn_preparation') or {}
    pins = leg.get('dispatch_pins') or {}
    deadline = min(run.get('deadline_unix', clock),
                   call.get('started_unix', clock) + call.get('timeout_seconds', 300))
    # An asynchronous handoff has no native request ID or terminal refusal yet.
    # Keep observing the already executed broker intent; do NOT call resume,
    # plan or execute. Missing final pins at this stage are expected, not an
    # unavailable readback. The original call deadline bounds observation.
    phase = leg.get('status') or exchange.get('canonical_status')
    bound = (enabled(run) and call.get('dispatch_started') is True
        and not (call.get('transport_continuation') or {}).get('uncertain')
        and isinstance((run.get('conversation') or {}).get('id'), str)
        and exchange.get('conversation_id') == run['conversation']['id']
        and _hex(exchange.get('identity_digest'))
        and _hex(exchange.get('canonical_hub_plan_digest'))
        and isinstance(exchange.get('canonical_hub_request_id'), str)
        and bool(exchange['canonical_hub_request_id'])
        and _hex((call.get('transport_preflight') or {}).get('compiled_sha256'))
        and exchange.get('canonical_sent_message_sha256') == call['transport_preflight']['compiled_sha256'])
    handoff = (bound and not proof and not transport
        and not exchange.get('canonical_observation_error') and not leg.get('observation_error')
        and not leg.get('error') and not exchange.get('error')
        and ((exchange.get('canonical_readback_status') == 'OBSERVED' and phase in ADMISSION_PHASES)
            or (exchange['state'] == 'CANONICAL_SUBMITTING' and not leg and
                exchange.get('canonical_readback_status') is None)))
    if handoff:
        return {'schema':'lion.problem-transport-wait/v1', 'call_id':call['id'],
            'request_id':exchange.get('canonical_request_id'),
            'reason':'EXACT_ADMISSION_IN_PROGRESS' if clock < deadline else 'EXACT_ADMISSION_OBSERVATION_TIMEOUT',
            'owner_phase':phase or 'CANONICAL_SUBMITTING', 'send_admission':'ADMISSION_PENDING',
            'external_send_count':None, 'automatic_continuation':False,
            'observation_only':True, 'paused':clock >= deadline, 'can_resume':False,
            'deadline_unix':deadline,
            'qualification':'BOUND_BROKER_HANDOFF_OBSERVATION;NO_NEW_SEND_OR_NATIVE_ID_GUESS'}
    exact = (_pins_valid(pins) and _hex((call.get('transport_preflight') or {}).get('compiled_sha256'))
        and not (call.get('transport_continuation') or {}).get('uncertain')
        and exchange.get('canonical_readback_status') == 'OBSERVED'
        and not exchange.get('canonical_observation_error') and not leg.get('observation_error')
        and exchange.get('canonical_can_dispatch') is True and leg.get('can_dispatch') is True
        and leg.get('transport_attempt_admitted') is False and transport.get('attempt_admitted') is False
        and type(transport.get('external_send_count')) is int and transport['external_send_count'] == 0
        and proof.get('schema') == 'lion.canonical-saas-pre-dispatch-refusal/v1'
        and proof.get('stage') == 'EXACT_TURN_PREPARATION'
        and proof.get('turn_lookup_revision') in {'EXACT_REQUEST_TURN_RESOLUTION_V1', 'EXACT_REQUEST_TURN_RESOLUTION_V2'}
        and proof.get('attempt_admitted') is False
        and type(proof.get('external_send_count')) is int and proof['external_send_count'] == 0
        and proof.get('authority_effect') == 'NONE' and proof.get('automatic_queue_dispatch') is False
        and proof.get('reply_effect') == 'NO_SEND_ATTEMPT_ADMITTED'
        and proof.get('retry_policy') == 'EXPLICIT_RECHECK_SAME_REQUEST_ONLY'
        and all(key in pins and type(proof.get(key)) is type(pins[key]) and proof.get(key) == pins[key]
                and type(transport.get(key)) is type(pins[key]) and transport.get(key) == pins[key] for key in PINS)
        and exchange.get('canonical_request_id') == pins.get('request_id')
        and exchange.get('canonical_conversation_id') == pins.get('conversation_id')
        and exchange.get('conversation_id') == (run.get('conversation') or {}).get('id')
        and exchange.get('canonical_sent_message_sha256') == (call.get('transport_preflight') or {}).get('compiled_sha256')
        and _hex(exchange.get('identity_digest')))
    reason = proof.get('error') or transport.get('reason') or 'EXACT_TRANSPORT_NOT_ADMITTED'
    automatic = bool(exact and enabled(run) and reason in TRANSIENT and clock < deadline)
    wait = {'schema': 'lion.problem-transport-wait/v1', 'call_id': call['id'],
        'request_id': exchange.get('canonical_request_id'), 'reason': reason if exact else 'EXACT_TRANSPORT_READBACK_UNAVAILABLE',
        'owner_observation_error': deepcopy(exchange.get('canonical_observation_error')),
        'owner_phase':phase or exchange.get('state'),
        'send_admission': 'NOT_ADMITTED' if exact else 'UNCONFIRMED_CURRENT_READBACK',
        'external_send_count': 0 if exact else None, 'automatic_continuation': automatic,
        'paused': not automatic, 'deadline_unix': deadline,
        'can_resume': bool(exact and enabled(run) and clock < run.get('deadline_unix', 0)),
        'qualification': 'EXACT_OWNER_PRE_SEND_OBSERVATION;NOT_INFERENCE_OR_COMPLETION'}
    if exact:
        wait['identity_digest'] = exchange['identity_digest']
        wait['pins_digest'] = digest(pins)
        wait['token'] = digest([call['id'], exchange['identity_digest'], pins, reason,
                              (call.get('transport_continuation') or {}).get('checks', 0)])
    return wait


def active(run):
    call = next((c for c in run.get('calls', []) if c['id'] == run.get('active_call')), None)
    wait = (call.get('last_observation') or {}).get('transport_wait') if call else None
    return wait if isinstance(wait, dict) and wait.get('call_id') == call['id'] else None


def due(run, call, value, clock):
    wait = value.get('transport_wait') or {}
    cursor = call.get('transport_continuation') or {}
    return (enabled(run) and wait.get('automatic_continuation') is True
        and wait.get('call_id') == call['id'] and bool(cursor)
        and clock >= cursor.get('next_check_unix', clock + INTERVAL)
        and clock < wait.get('deadline_unix', 0))


def continuation_claim(run, observed_call, current_call, value, clock):
    """Bind a fresh zero-attempt observation to the unchanged owner cursor.

    A previous observation need not have a transport_wait: an asynchronous
    admission can first look pending/unknown and only later expose the exact
    pre-dispatch refusal. Never manufacture a wait from that earlier shape.
    Concurrent cursor changes and any retained admitted/uncertain send remain
    readback-only, even if an older observer reports zero attempts.
    """
    if not due(run, observed_call, value, clock):
        return None
    keys = ('id', 'provider', 'context_digest', 'dispatch_started', 'started_unix',
            'timeout_seconds', 'status', 'last_observation', 'transport_continuation')
    if (any(observed_call.get(key) != current_call.get(key) for key in keys)
            or (observed_call.get('transport_preflight') or {}).get('compiled_sha256')
               != (current_call.get('transport_preflight') or {}).get('compiled_sha256')):
        return None
    cursor = current_call.get('transport_continuation') or {}
    if cursor.get('uncertain') is True:
        return None
    previous = current_call.get('last_observation') or {}
    for receipt in (previous.get('receipt') or {}, previous.get('response_wait') or {},
                    previous.get('provider_progress') or {}):
        if (type(receipt.get('send_count')) is int and receipt['send_count'] >= 1
                or type(receipt.get('external_send_count')) is int and receipt['external_send_count'] >= 1):
            return None
    if previous.get('status') == 'COMPLETED':
        return None
    wait = value.get('transport_wait') or {}
    if (value.get('status') != 'WAITING_TRANSPORT' or current_call.get('provider') != 'SAAS'
            or wait.get('schema') != 'lion.problem-transport-wait/v1'
            or wait.get('send_admission') != 'NOT_ADMITTED'
            or type(wait.get('external_send_count')) is not int or wait['external_send_count'] != 0
            or wait.get('can_resume') is not True or wait.get('paused') is not False
            or wait.get('reason') not in TRANSIENT
            or not all(_hex(wait.get(key)) for key in ('identity_digest', 'pins_digest', 'token'))
            or not isinstance(wait.get('request_id'), str) or not wait['request_id']):
        return None
    old_wait = previous.get('transport_wait') or {}
    if any(old_wait.get(key) is not None and old_wait[key] != wait[key]
           for key in ('identity_digest', 'pins_digest', 'request_id')):
        return None
    return deepcopy(wait)
