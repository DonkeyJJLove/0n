"""Transport/cognitive completion stages from existing owner observations.

No readiness, name, heartbeat or timeout proves model reasoning or an answer.
This view is small enough to retain with the exact call, not another owner.
"""
import re


def response_observation(owner):
    """Bounded diagnostic metadata; never an answer or a liveness claim."""
    out={}
    status=owner.get('turn_status')
    if isinstance(status,str)and re.fullmatch(r'[A-Z][A-Z_0-9]{0,47}',status):
        out['turn_status']=status
    stamp=owner.get('turn_observed_at')
    if type(stamp)is int and 0<=stamp<=8640000000000000:
        out['turn_observed_at']=stamp
    session=owner.get('session_observation')
    if (isinstance(session,dict)and session.get('schema')=='lion.exact-response-session-observation/v1'
            and session.get('request_id')==owner.get('request_id')
            and session.get('qualification')=='UI_HEURISTIC_NOT_MODEL_LIVENESS_OR_COMPLETION'
            and type(session.get('observed_at'))is int and 0<=session['observed_at']<=8640000000000000
            and type(session.get('native_thread_matches'))is bool
            and session.get('generation_observed')in {'IDLE','GENERATING','UNKNOWN'}):
        out['session_observation']={k:session[k]for k in ('schema','request_id','observed_at',
            'native_thread_matches','generation_observed','qualification')}
        if session['native_thread_matches']is not True:
            out['session_observation']['generation_observed']='UNKNOWN'
    return out


def view(exchange,owner=None):
    leg=exchange.get('canonical_leg')or{};relay=leg.get('response_relay')or{}
    request=exchange.get('canonical_request_id')
    selected=isinstance(request,str)and bool(request)and relay.get('request_id')==request
    status=relay.get('status')if selected else None
    observed=owner if owner is not None else exchange.get('waiting_readback_owner')
    owner_selected=(isinstance(observed,dict)and isinstance(request,str)and bool(request)
        and observed.get('request_id')==request
        and observed.get('schema')=='lion.canonical-saas-read-wait-result/v1')
    if owner_selected:status=observed.get('state')
    stage=('ANSWER_DELIVERED'if exchange.get('state')=='DELIVERED'else
        'WAITING_COGNITIVE_COMPLETION'if status=='WAITING_TURN_COMPLETION'else
        'WAITING_RESPONSE_RELAY'if status in {'RESPONDED','WAITING_EXISTING_CLAIM','CLAIM_OUTCOME_UNKNOWN','RESPONSE_OUTCOME_UNKNOWN'}else
        'RESPONSE_STATE_UNKNOWN'if status in {'READBACK_UNKNOWN','TERMINAL_NO_RESPONSE'}else
        'SENT_WAITING_EXACT_RESPONSE'if type(exchange.get('send_count'))is int and exchange['send_count']==1 else
        'ADMISSION_OR_SEND_UNCONFIRMED')
    return {'schema':'lion.problem-provider-progress/v1','stage':stage,
        'exchange_id':exchange.get('id'),'canonical_request_id':exchange.get('canonical_request_id'),
        'canonical_status':leg.get('status'),'owner_status':status,
        'send_count':exchange.get('send_count'),
        **(response_observation(observed)if owner_selected else {}),
        'qualification':'EXACT_OWNER_STATE_PROJECTION;NOT_REASONING_HEARTBEAT_OR_GOAL_PROGRESS'}


def experience(run):
    """Bounded historic observation, never a current availability claim."""
    calls=run.get('calls',[])
    carrier=((run.get('history_carriers')or{}).get('fields')or{}).get('calls')or{}
    rows=[]
    for provider in ('SAAS','LOCAL'):
        selected=[c for c in calls if c.get('provider')==provider]
        abandoned=[c for c in selected if ((c.get('transport_retirement')or{}).get('owner_closure')or{}).get('state')=='ABANDONED_NO_RESPONSE']
        rows.append({'provider':provider,'observed_calls':len(selected),
            'completed_answers':sum(c.get('status')=='COMPLETED'for c in selected),
            'retired_with_answer_receipt':sum(((c.get('transport_retirement')or{}).get('owner_closure')or{}).get('state')=='RECONCILED'for c in selected),
            'unresolved_outcomes':sum(c.get('status')in {'IN_PROGRESS','ADMISSION_PENDING','OUTCOME_UNKNOWN','WAITING_TRANSPORT'}
                and not (c.get('transport_retirement')or{}).get('closed')for c in selected),
            'operator_retired_without_answer':len(abandoned)})
    return {'mission_id':run.get('id'),'rows':rows,
        'coverage':'RETAINED_TAIL_ONLY'if carrier else'COMPLETE_RETAINED_CALLS',
        'retained_calls':len(calls),'total_calls':carrier.get('count',len(calls)),
        'qualification':'HISTORICAL_TRANSPORT_AND_ANSWER_COUNTS;NOT_REASONING_QUALITY_OR_CURRENT_PROVIDER_CAPABILITY'}
