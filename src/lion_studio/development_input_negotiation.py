"""Finite planner feedback and exact input negotiation in the existing owner.

Only newly bound programs opt in. A delivered, known plan can be corrected
once, in the same conversation and SAAS_PLAN phase, without replaying sources.
Required source spans, provider token admission and write gates remain intact.
"""
from copy import deepcopy
import re
import time

from .store import ConflictError, digest, now

POLICY = 'MEASURED_WORKER_INPUT_NEGOTIATION_V1'
_CONTRACT = {'policy': POLICY, 'schema': 'lion.worker-input-negotiation/v1',
    'initial_prompt_characters': 12000, 'transport_ceiling': 12000,
    'capacity': 'EXACT_RUNTIME_CHAT_TOKEN_ADMISSION;NO_MODEL_CONFIGURATION_CHANGE',
    'required_sources': 'PRESERVE_COMPLETE_DECLARED_SPANS_OR_REPLAN',
    'max_plan_corrections': 1, 'trigger': 'DELIVERED_PLAN_AND_KNOWN_INPUT_BUDGET_REJECTION_ONLY',
    'repair_scope': 'SAME_GOAL_PINS_ROLES_TASK_CEILING_AND_OVERALL_DEADLINE',
    'context': 'SAME_CONVERSATION;SEND_ONLY_PLAN_AND_MEASURED_FEEDBACK',
    'verification': 'PRESERVE_BEFORE_APPLY_OBLIGATIONS;NO_NEW_EXECUTORS',
    'unknown_send': 'EXACT_READBACK_ONLY;NO_CORRECTION_OR_RESEND', 'authority_effect': 'NONE'}


def contract(): return deepcopy(_CONTRACT)


def enabled(run):
    if 'input_negotiation_contract' not in run: return False
    if run['input_negotiation_contract'] != _CONTRACT:
        raise ConflictError('FLEET_INPUT_NEGOTIATION_CONTRACT_CHANGED')
    return True


def request_id(run, kind, index):
    attempt = run.get('planning_repair_attempt', 0) if kind == 'plan' else 0
    if type(attempt) is not int or attempt not in (0, 1):
        raise ConflictError('FLEET_INPUT_REPLAN_ATTEMPT_CHANGED')
    if attempt and not enabled(run): raise ConflictError('FLEET_INPUT_REPLAN_NOT_DECLARED')
    suffix = '-input-replan-1' if attempt else ''
    return 'request-' + run['id'] + '-fleet-' + kind + suffix + '-' + str(index)


def upgrade_proof(previous):
    if ('input_negotiation_contract' in previous or previous.get('state') != 'NEEDS_CAPABILITY'
            or previous.get('reason') != 'FLEET_WORKER_INPUT_BUDGET'): return None
    program = previous.get('program', {}).get('canonical_source_digest', '')
    measurements = previous.get('worker_input_preflight', {})
    if not re.fullmatch('[0-9a-f]{64}', program) or not any(
            x.get('reason') == 'FLEET_WORKER_INPUT_BUDGET' for x in measurements.values()): return None
    return {'predecessor_id': previous['id'], 'predecessor_program_digest': program,
        'plan_digest': digest(previous.get('result')), 'measurements_digest': digest(measurements),
        'successor_contract_digest': digest(_CONTRACT),
        'qualification': 'MEASURED_INPUT_AND_ONE_BOUND_PLAN_CORRECTION;NEW_EXPLICIT_START_REQUIRED'}


def assert_history(run):
    if not enabled(run): return
    attempt = run.get('planning_repair_attempt', 0)
    history = run.get('planning_repair_history', [])
    if type(attempt) is not int or attempt not in (0, 1) or len(history) != attempt:
        raise ConflictError('FLEET_INPUT_REPLAN_HISTORY_CHANGED')
    if history:
        entry = history[0]
        if (entry['proof_digest'] != digest({k:v for k,v in entry.items() if k != 'proof_digest'})
                or entry['source_pins_digest'] != digest(run['source_pins'])
                or entry['description_digest'] != digest(run['description'])
                or entry['program_digest'] != run['program']['canonical_source_digest']):
            raise ConflictError('FLEET_INPUT_REPLAN_PROOF_CHANGED')


def assert_obligations(run, plan):
    assert_history(run)
    if not enabled(run) or not run.get('planning_repair_history'): return
    from .development_capability_phases import verification_role
    original = run['planning_repair_history'][0]['rejected_plan']
    required = [n for n in original.get('needs', [])
        if n['kind'] == 'VERIFICATION' or verification_role(run, original, n)]
    present = {digest(n) for n in plan.get('needs', [])}
    if any(digest(n) not in present for n in required):
        raise ConflictError('FLEET_INPUT_REPLAN_VERIFICATION_OBLIGATION_REMOVED')


def start_correction(fleet, run, plan, error, exchange):
    """Prepare and durably admit one distinct correction, never repeat a send."""
    if not enabled(run) or error.detail.get('reason') != 'FLEET_WORKER_INPUT_BUDGET': return False
    assert_history(run)
    if run.get('planning_repair_attempt', 0): return False
    seq = run['sequence']
    if (seq['kind'] != 'plan' or seq['calls'][seq['index']]['kind'] != 'final'
            or exchange.get('state') != 'DELIVERED' or exchange.get('send_count') != 1
            or exchange['id'] != seq['active']['request_id']):
        raise ConflictError('FLEET_INPUT_REPLAN_EXACT_DELIVERED_RESULT_REQUIRED')
    if time.time() >= run['deadline_unix']: return False
    fleet.o._current(run)
    entry = {'attempt': 1, 'request_id': exchange['id'], 'response_digest': exchange['response_digest'],
        'rejected_plan': deepcopy(plan), 'raw_response': run['raw_response'],
        'plan_format': deepcopy(run['plan_format']), 'plan_proposal': deepcopy(run['plan_proposal']),
        'preflight': deepcopy(error.detail), 'source_pins_digest': digest(run['source_pins']),
        'description_digest': digest(run['description']), 'program_digest': run['program']['canonical_source_digest'],
        'context_digest': seq['data_digest'], 'context_receipts': deepcopy(seq['receipts']),
        'completed_at': now()}
    entry['proof_digest'] = digest(entry)
    # Render before committing the cursor. A render failure leaves the known
    # rejected plan intact, without a half-prepared continuation to replay.
    pending = deepcopy(run)
    pending.update(planning_repair_attempt=1, planning_repair_history=[entry])
    from .development_worker import intent_digest
    data = {'request_id':run['id'], 'description':run['description'],
        'intent_digest':intent_digest(run),
        'source_pins':deepcopy(run['source_pins']), 'rejected_plan':deepcopy(plan),
        'input_feedback':deepcopy(error.detail), 'limits':deepcopy(run['budget']),
        'local_input_contract':deepcopy(run['worker_input_contract']),
        'original_data_digest':seq['data_digest'], 'correction':{'attempt':1,'maximum':1,
            'required':'Preserve the complete goal and exact needs for verification. Split functional tasks and qualify smaller complete ranges. Do not resend sources or invent capabilities.'}}
    instruction = fleet.instruction_for(run)
    try:
        calls = fleet.sequence_calls(pending,'plan',instruction,data,fleet.schema_for(run))
    except ValueError as failure:
        run['input_correction_unavailable']={'reason':str(failure),'external_send_count':0}
        return False
    run.update(planning_repair_attempt=1, planning_repair_history=[entry])
    run['sequence'] = {'kind':'plan','phase':'SAAS_PLAN','calls':calls,'index':0,
        'data_digest':digest(data),'receipts':[],'started_unix':time.time(),
        'deadline_unix':run['deadline_unix'],'active':None,
        'admission_pending':{'request_id':request_id(run,'plan',0),'sequence_index':0,'call_digest':digest(calls[0])}}
    run.setdefault('sequence_counts',{})['plan_correction']=sum(c['kind']=='context' for c in calls)
    run.update(state='SUBMITTED',worker_stage='SAAS_PLAN',reason=None)
    fleet.o.observations.event(run['id'],['input-replan',1],'SAAS_PLAN',
        'Planista otrzymuje pomiary wejścia · korekta 1/1',
        data={'proof_digest':entry['proof_digest'],'failed_tasks':error.detail.get('failed_tasks',[]),
            'new_source_packets':0,'correction_context_packets':len(calls)-1})
    fleet.save(run)
    fleet.submit_call(run)
    return True
