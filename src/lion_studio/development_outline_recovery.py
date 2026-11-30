"""Finite LOCAL interpretation attempts over the existing phase and runtime owners.

A known rejected output permits the separately declared correction phase. An
unknown invocation permits exact journal readback only. Nothing here sends SaaS
requests, writes source, changes selected pins, or extends a deadline.
"""
from copy import deepcopy
from hashlib import sha256
from threading import Thread
from datetime import datetime
import json
import re
import time

from .development_outline import (RECOVERY_POLICY, SEMANTICS_POLICY, ATTEMPT_TOKENS, OutlineError,
    prepare_outline, prepare_attempt, invoke_outline)
from .diagnostics import background
from .store import ConflictError, digest, now
from .workspace_db import connect_workspace

PHASES=('LOCAL_OUTLINE','LOCAL_OUTLINE_REPAIR')


def enabled(run):return run.get('outline_recovery_policy')==RECOVERY_POLICY


def _legacy_reference(owner,run):
    if enabled(run) or run.get('state') not in {'OUTLINE_OUTCOME_UNKNOWN','OUTLINE_BLOCKED'}:return None
    reason=(run.get('outline_failure') or {}).get('runtime_reason','')
    match=re.search(r'\[run=([0-9a-f]{8}-[0-9a-f-]{27})\]',reason)
    if not match:return None
    identifier=match.group(1)
    with connect_workspace(owner.workspace) as db:
        row=db.execute('SELECT request_json,record_json FROM routing_runs WHERE id=?',(identifier,)).fetchone()
    if not row:return None
    request=json.loads(row[0]);record=json.loads(row[1]);arguments=request.get('arguments') or {}
    error=record.get('error') or {}
    if (request.get('operation')!='runtime.model.invoke' or arguments.get('provider')!='local_model'
            or record.get('id')!=identifier or record.get('request_digest')!=digest(request)
            or arguments.get('instruction_profile')!='LOCAL_TASK_OUTLINE_V1'
            or arguments.get('_expected_runtime_binding_digest')!=run.get('local_runtime_binding',{}).get('binding_digest')
            or sha256(str(arguments.get('message','')).encode()).hexdigest()!=run.get('outline_preflight',{}).get('prompt_sha256')
            or record.get('status')!='FAILED' or error.get('message','').split(':',1)[0]!='RUNTIME_MODEL_OUTPUT_TRUNCATED'):
        return None
    return {'invocation_id':'routing:'+identifier,'invocation_context_digest':run['outline_preflight']['prompt_sha256'],
        'routing_run_id':identifier,'reason':'RUNTIME_MODEL_OUTPUT_TRUNCATED',
        'qualification':'HISTORICAL_ROUTING_OWNER_ERROR;PARTIAL_TEXT_AND_USAGE_NOT_RECOVERED'}


def control(fleet,run):
    attempts=run.get('outline_attempts',[]);active=run.get('outline_attempt') or {}
    state=run.get('state');known=(active.get('outcome') or {}).get('failure',{}).get('known_output_rejected') is True
    classification={'PREPARED':'READY','LOCAL_OUTLINE_RUNNING':'RUNNING','OUTLINE_REPAIR_READY':'REPAIR_READY',
        'OUTLINE_READY':'VALID','OUTLINE_OUTCOME_UNKNOWN':'OUTCOME_UNKNOWN'}.get(state,'VALID' if run.get('outline_accepted') else
        'KNOWN_REJECTED' if known or run.get('outline_known_rejection') else 'PREFLIGHT_BLOCKED')
    maximum=2 if enabled(run) else 1
    read={'allowed':False};legacy=None
    if not enabled(run):
        try:legacy=_legacy_reference(fleet.o,run)
        except Exception:legacy=None
    if state=='OUTLINE_OUTCOME_UNKNOWN':
        if enabled(run) and active.get('id') and active.get('invocation_context_digest'):
            read={'allowed':True,'invocation_id':active['id'],'invocation_context_digest':active['invocation_context_digest']}
        elif not enabled(run):
            if legacy:read={'allowed':True,**legacy}
    def diagnostic(attempt):
        failure=(attempt.get('outcome') or {}).get('failure') or {}
        return {'reason':failure.get('reason'),'validation_reason':failure.get('validation_reason'),
            'validation_issues':deepcopy(failure.get('validation_issues',[])),
            'attempt_id':attempt.get('id'),'attempt_ordinal':attempt.get('ordinal'),
            'response_sha256':failure.get('response_sha256')}
    from .development_outline_format import upgrade_proof
    format_upgrade=upgrade_proof(run)
    from .development_task_interpretation import upgrade_proof as interpretation_upgrade_proof
    interpretation_upgrade=interpretation_upgrade_proof(run)
    from .development_capability_phases import upgrade_proof as capability_upgrade_proof
    capability_upgrade=capability_upgrade_proof(run)
    return {'diagnostic':diagnostic(active),'attempt_diagnostics':[diagnostic(item) for item in attempts],
        'policy':run.get('outline_recovery_policy',run.get('outline_policy')),
        'classification':classification,'attempt_count':len(attempts) if enabled(run) else int(bool(active)),
        'max_attempts':maximum,'remaining':max(0,maximum-len(attempts)) if enabled(run) else 0,
        'token_schedule':list(ATTEMPT_TOKENS) if enabled(run) else [2048],
        'maximum_total_output_tokens':sum(ATTEMPT_TOKENS) if enabled(run) else 2048,
        'reason':run.get('reason'),'progress':{'READY':'Zarys nie został jeszcze uruchomiony.',
            'RUNNING':'Trwa jedna dokładnie przypięta próba LOCAL.',
            'REPAIR_READY':'Odczytano odrzucony wynik. Pozostała jedna jawna korekta LOCAL.',
            'VALID':'Zarys przeszedł walidację i jest zachowany w bieżącym przebiegu.',
            'OUTCOME_UNKNOWN':'Brak rozstrzygającego odczytu tej próby; kolejna inferencja jest zablokowana.',
            'KNOWN_REJECTED':'Wynik LOCAL został odrzucony; nie stanowi propozycji zmian.',
            'PREFLIGHT_BLOCKED':'Warunki wykonania LOCAL nie są spełnione.'}[classification],
        'readback':read,'repair':{'allowed':enabled(run) and state=='OUTLINE_REPAIR_READY'},
        'successor':{'allowed':(state=='OUTLINE_BLOCKED' and bool(legacy or format_upgrade)) or bool(interpretation_upgrade) or bool(capability_upgrade),
            **({'capability_upgrade':capability_upgrade} if capability_upgrade else {}),
            **({'interpretation_upgrade':interpretation_upgrade} if interpretation_upgrade else {}),
            **({'format_upgrade':format_upgrade} if format_upgrade else {})},
        'authority_effect':'NONE','external_send_count':0}


def _attempt(fleet,run,ordinal):
    base=prepare_outline(run);current=time.time()
    remaining=int(min(run['deadline_unix'],run['outline_deadline_unix'])-current)
    if remaining<1:raise ValueError('LOCAL_OUTLINE_TIME_BUDGET_EXHAUSTED')
    attempt={'id':run['id']+'-local-outline-'+str(ordinal),'ordinal':ordinal,'phase_id':PHASES[ordinal-1],
        'max_tokens':ATTEMPT_TOKENS[ordinal-1],'timeout_seconds':min(300,remaining),
        'root_input_digest':base.get('input_digest'),'runtime_binding_digest':run.get('local_runtime_binding',{}).get('binding_digest'),
        'admitted_unix':current,'deadline_unix':run['outline_deadline_unix'],'state':'ADMITTED'}
    if ordinal==2:
        prior=run['outline_attempts'][0];outcome=prior.get('outcome') or {}
        if outcome.get('status')!='REJECTED' or outcome.get('repairable') is not True:
            raise ConflictError('LOCAL_OUTLINE_REPAIR_REQUIRES_KNOWN_REJECTED_RESULT')
        attempt.update(parent_digest=digest(prior),failure_reason=outcome['failure']['reason'])
        if run.get('outline_semantics_policy')==SEMANTICS_POLICY:
            attempt['feedback']={key:deepcopy(outcome['failure'][key]) for key in
                ('validation_reason','previous_output','response_sha256','finish_reason') if key in outcome['failure']}
        from .development_outline_format import enabled as formatted
        if formatted(run) and 'validation_issues' in outcome['failure']:
            attempt['feedback']['validation_issues']=deepcopy(outcome['failure']['validation_issues'])
    prepared=prepare_attempt(run,attempt)
    attempt.update(invocation_context_digest=prepared.get('attempt',{}).get('invocation_context_digest'),
        prompt_sha256=prepared.get('prompt_sha256'))
    return attempt,prepared


def _drone(run,state):
    for drone in run.get('logical_fleet',[]):
        if drone['id']=='drone:analyst':drone['state']=state


def start(fleet,record,run):
    owner=fleet.o;owner._current(run)
    first=run['state']=='PREPARED'
    if not first and run['state']!='OUTLINE_REPAIR_READY':return owner._result(record)
    if first:
        started=time.time()
        run.update(admitted_at=now(),deadline_unix=started+run['budget']['max_seconds'],
            outline_deadline_unix=min(started+min(300,run['budget']['worker_seconds']),started+run['budget']['max_seconds']),
            outline_attempts=[],operator_activation={'event':'EXPLICIT_DEVELOPMENT_START','request_digest':run['digest'],
                'program_digest':run['program']['canonical_source_digest'],'source_pins':deepcopy(run['source_pins']),
                'execution_mode':'IMPLEMENT','outline_recovery_policy':RECOVERY_POLICY,'maximum_local_outline_invocations':2,
                'output_token_schedule':list(ATTEMPT_TOKENS)})
    try:attempt,prepared=_attempt(fleet,run,1 if first else 2)
    except ValueError as error:
        run.update(state='OUTLINE_BLOCKED',reason=str(error),worker_stage='LOCAL_OUTLINE_BLOCKED');_drone(run,'BLOCKED')
        return owner._result(fleet.save(run))
    run['outline_attempts'].append(attempt);run['outline_attempt']=deepcopy(attempt)
    run.update(state='LOCAL_OUTLINE_RUNNING',worker_stage=attempt['phase_id'],reason=None)
    run.pop('ended_unix',None);_drone(run,'INFERENCE');fleet.save(run)
    if first:fleet.mission_for(run).activate(run['id'],1,run['program']['canonical_source_digest'],'EXPLICIT_DEVELOPMENT_START')
    _launch(fleet,run)
    return owner._result(owner._load(run['id']))


def _launch(fleet,run):
    fleet.fleet_artifacts(run);fleet.outline_jobs.add(run['id'])
    Thread(target=background(worker),args=(fleet,run['id']),daemon=True,name='outline-'+run['id'][-12:]).start()


def _record_outcome(fleet,run,attempt,outcome,*,from_readback=False):
    current=run['outline_attempt']
    if current['id']!=attempt['id']:raise ConflictError('LOCAL_OUTLINE_ATTEMPT_SUBSTITUTED')
    evidence=outcome.get('result') if outcome['status']=='VALID' else outcome.get('failure',{})
    observed=(evidence.get('local_invocation') or {}).get('response_observed_at') or (evidence.get('runtime_model_receipt') or {}).get('observed_at')
    if from_readback and outcome['status']!='OUTCOME_UNKNOWN' and not isinstance(observed,str):
        raise ConflictError('LOCAL_OUTLINE_RESPONSE_TIME_REQUIRED')
    try:completed=datetime.fromisoformat(observed.replace('Z','+00:00')).timestamp() if isinstance(observed,str) else time.time()
    except (ValueError,OverflowError):raise ConflictError('LOCAL_OUTLINE_RESPONSE_TIME_INVALID')
    current.update(state='FINISHED' if outcome['status']!='OUTCOME_UNKNOWN' else 'OUTCOME_UNKNOWN',
        completed_unix=completed,reconciled_unix=time.time(),outcome=deepcopy(outcome))
    run['outline_attempts'][current['ordinal']-1]=deepcopy(current)
    if outcome['status']=='VALID':
        run['task_outline']=deepcopy(outcome['result'])
        run['outline_readback']={'input_digest':outcome['result']['provenance']['input_digest'],
            'output_digest':outcome['result']['output_digest'],'completed_unix':current['completed_unix'],
            'runtime_binding_digest':run['local_runtime_binding']['binding_digest'],'attempt_id':current['id']}
    else:run['outline_failure']=deepcopy(outcome['failure'])
    fleet.save(run)


def _outcome(fleet,run,attempt,prepared,observed=None):
    try:
        value=invoke_outline(fleet.o.invoke,run,prepared,observed=observed)
        return {'status':'VALID','result':value}
    except Exception as error:
        failure=fleet.outline_error(error)
        known=failure.get('status')=='BLOCKED'
        return {'status':'REJECTED' if known else 'OUTCOME_UNKNOWN','failure':failure,
            'repairable':known and failure.get('known_output_rejected') is True and failure.get('repairable') is True}


def _phase_result(owner,attempt):
    outcome=attempt['outcome']
    if outcome['status']=='OUTCOME_UNKNOWN':raise OutlineError(outcome['failure'])
    if outcome['status']=='REJECTED' and outcome['failure'].get('known_output_rejected') is not True:
        return {'state':'BLOCKED','evidence':{'complete':True},'result':outcome['failure'],
            'reason':outcome['failure'].get('reason','LOCAL_OUTLINE_PREFLIGHT_BLOCKED')}
    return owner._passed({'attempt_id':attempt['id'],'disposition':outcome['status'],'outcome_digest':digest(outcome)},
        local_model_result_observed=True,no_source_effect=True)


def _stop(fleet,run,failure):
    known=failure.get('known_output_rejected') is True
    run.update(state='OUTLINE_BLOCKED',worker_stage='LOCAL_OUTLINE_BLOCKED',reason=failure.get('reason','LOCAL_OUTLINE_BLOCKED'),
        outline_known_rejection=known)
    run['needs']=deepcopy(failure.get('needs',[]));run['coordination']['needs']=deepcopy(run['needs']);_drone(run,'BLOCKED')
    fleet.fleet_artifacts(run);fleet.save(run)


def worker(fleet,identifier):
    owner=fleet.o
    try:
        while True:
            with owner.lock:
                run=deepcopy(owner._load(identifier)['payload'])
                if run['state']!='LOCAL_OUTLINE_RUNNING':return
                attempt=deepcopy(run['outline_attempt'])
            started=time.monotonic()
            owner.observations.begin(identifier,attempt['id'],'LOCAL_OUTLINE','LOCAL',attempt['runtime_binding_digest'],
                attempt['admitted_unix'],attempt['timeout_seconds'])
            def infer():
                with owner.lock:
                    latest=deepcopy(owner._load(identifier)['payload'])
                    if latest['state']!='LOCAL_OUTLINE_RUNNING' or latest['outline_attempt']['id']!=attempt['id']:
                        raise ConflictError('LOCAL_OUTLINE_RETIRED_OR_CANCELLED')
                    fleet.outline_current(latest);prepared=prepare_attempt(latest,attempt)
                    if time.time()>latest['outline_deadline_unix']:raise ConflictError('LOCAL_OUTLINE_TIME_BUDGET_EXHAUSTED')
                outcome=_outcome(fleet,latest,attempt,prepared)
                with owner.lock:
                    latest=deepcopy(owner._load(identifier)['payload'])
                    if (latest['state']!='LOCAL_OUTLINE_RUNNING' or latest['outline_attempt']['id']!=attempt['id']
                            or time.time()>min(latest['deadline_unix'],latest['outline_deadline_unix'])):
                        latest['outline_late_observation']={'attempt_id':attempt['id'],'outcome':outcome,'completed_unix':time.time(),
                            'qualification':'LATE_OR_RETIRED;NOT_ACCEPTED'};fleet.save(latest)
                        raise ConflictError('LOCAL_OUTLINE_LATE_RESULT_NOT_ACCEPTED')
                    fleet.outline_current(latest);_record_outcome(fleet,latest,attempt,outcome)
                    return _phase_result(owner,latest['outline_attempt'])
            try:fleet.mission_for(run).run_phase(identifier,attempt['phase_id'],infer,1)
            finally:
                owner.observations.finish(attempt['id'],'PROPOSED' if (owner._load(identifier)['payload'].get('outline_attempt',{}).get('outcome') or {}).get('status')=='VALID' else 'FAILED',elapsed=time.monotonic()-started)
            with owner.lock:
                latest=deepcopy(owner._load(identifier)['payload'])
                if latest['state']!='LOCAL_OUTLINE_RUNNING':return
                outcome=latest['outline_attempt']['outcome']
                if outcome['status']=='VALID':
                    _carry(fleet,latest);fleet.accept_outline_readback(latest);return
                if attempt['ordinal']==1 and outcome.get('repairable'):
                    try:next_attempt,prepared=_attempt(fleet,latest,2)
                    except ValueError as error:_stop(fleet,latest,{'reason':str(error)});return
                    latest['outline_attempts'].append(next_attempt);latest['outline_attempt']=deepcopy(next_attempt)
                    latest['worker_stage']=next_attempt['phase_id'];fleet.save(latest)
                    continue
                _stop(fleet,latest,outcome['failure']);return
    except Exception as error:
        with owner.lock:
            latest=deepcopy(owner._load(identifier)['payload'])
            if latest['state']=='LOCAL_OUTLINE_RUNNING':
                latest.update(state='OUTLINE_OUTCOME_UNKNOWN',worker_stage='LOCAL_OUTLINE_READBACK',
                    reason='LOCAL_OUTLINE_EXACT_READBACK_REQUIRED_NO_REPLAY: '+str(error)[:700]);_drone(latest,'OUTCOME_UNKNOWN')
                fleet.fleet_artifacts(latest);fleet.save(latest)
    finally:
        with owner.lock:fleet.outline_jobs.discard(identifier)


def _carry(fleet,run):
    if run['outline_attempt']['ordinal']==1:
        result=run['task_outline']
        outcome=fleet.o._passed({
            'carried_attempt_id':run['outline_attempt']['id'],'outline_digest':result['output_digest']},
            valid_outline_carried=True,no_new_inference=True)
        mission=fleet.mission_for(run);snapshot=mission.snapshot(run['id'])
        phase=next(p for p in snapshot['phases'] if p['phase_id']==PHASES[1])
        if phase.get('result'):
            if phase['result'].get('result')!=outcome['result']:raise ConflictError('LOCAL_OUTLINE_CARRY_READBACK_CHANGED')
            return
        if any(a['phase_id']==PHASES[1] for a in snapshot['attempts']):
            # This phase is a deterministic carry of the independently validated
            # first result. Its durable readback repairs a lost checkpoint; it
            # never authorizes a second inference or replays the phase callback.
            mission.reconcile_phase(run['id'],PHASES[1],outcome,1)
        else:mission.run_phase(run['id'],PHASES[1],lambda:outcome,1)


def read_result(fleet,run):
    fleet.outline_current(run)
    attempt=run.get('outline_attempt') or {};outcome=attempt.get('outcome') or {}
    if outcome.get('status')!='VALID' or run.get('task_outline')!=outcome.get('result'):
        raise ConflictError('LOCAL_OUTLINE_EXACT_READBACK_REQUIRED_NO_REPLAY')
    if (attempt.get('completed_unix',float('inf'))>min(run['deadline_unix'],run['outline_deadline_unix'])
            or run.get('outline_readback',{}).get('attempt_id')!=attempt['id']):
        raise ConflictError('LOCAL_OUTLINE_READBACK_DEADLINE_OR_IDENTITY')
    prepared=prepare_attempt(run,attempt)
    from .development_outline import validate_outline_result
    validate_outline_result(run,prepared,outcome['result'])
    fleet.mission_for(run).reconcile_phase(run['id'],attempt['phase_id'],_phase_result(fleet.o,attempt),1)
    _carry(fleet,run)
    return deepcopy(outcome['result'])


def observe(fleet,record,run):
    if run['state']=='LOCAL_OUTLINE_RUNNING' and run['id'] not in fleet.outline_jobs:
        run.update(state='OUTLINE_OUTCOME_UNKNOWN',worker_stage='LOCAL_OUTLINE_READBACK',reason='LOCAL_OUTLINE_EXACT_READBACK_REQUIRED_NO_REPLAY')
        _drone(run,'OUTCOME_UNKNOWN');fleet.fleet_artifacts(run);return fleet.o._result(fleet.save(run))
    if run['state']=='OUTLINE_OUTCOME_UNKNOWN' and run.get('task_outline'):
        try:fleet.accept_outline_readback(run)
        except Exception as error:
            reason='LOCAL_OUTLINE_READBACK_BLOCKED: '+str(error)[:700]
            if run.get('reason')!=reason:
                run['reason']=reason;fleet.save(run)
        return fleet.o._result(fleet.o._load(run['id']))
    return fleet.o._result(record)


def readback(fleet,body):
    owner=fleet.o
    if type(body)is not dict or set(body)!={'id','expected_revision','invocation_id','invocation_context_digest'}:
        raise ValueError('LOCAL_OUTLINE_READBACK_FIELDS')
    with owner.lock:
        record=owner._load(body['id']);run=deepcopy(record['payload']);permitted=control(fleet,run)['readback']
        if record['revision']!=body['expected_revision']:raise ConflictError('LOCAL_OUTLINE_READBACK_REVISION_CHANGED')
        if (not permitted['allowed'] or any(body[key]!=permitted[key] for key in ('invocation_id','invocation_context_digest'))):
            raise ConflictError('LOCAL_OUTLINE_READBACK_IDENTITY_CHANGED')
        if not enabled(run):
            proof=_legacy_reference(owner,run)
            if not proof:raise ConflictError('LOCAL_OUTLINE_HISTORICAL_PROOF_UNAVAILABLE')
            run.update(state='OUTLINE_BLOCKED',worker_stage='LOCAL_OUTLINE_BLOCKED',reason='LOCAL_OUTLINE_TRUNCATED',
                outline_known_rejection=True,outline_historical_readback=proof)
            _drone(run,'BLOCKED');fleet.fleet_artifacts(run);return owner._result(fleet.save(run))
        fleet.outline_current(run);attempt=deepcopy(run['outline_attempt'])
    try:
        observed=owner.invoke('runtime.model.readback',{'invocation_id':attempt['id'],
            'invocation_context_digest':attempt['invocation_context_digest'],'runtime_binding_digest':attempt['runtime_binding_digest']})
        prepared=prepare_attempt(run,attempt);outcome=_outcome(fleet,run,attempt,prepared,observed)
    except Exception as error:outcome={'status':'OUTCOME_UNKNOWN','failure':fleet.outline_error(error),'repairable':False}
    with owner.lock:
        latest=deepcopy(owner._load(run['id'])['payload'])
        if latest['state']!='OUTLINE_OUTCOME_UNKNOWN' or latest['outline_attempt']['id']!=attempt['id']:
            raise ConflictError('LOCAL_OUTLINE_READBACK_STATE_CHANGED')
        fleet.outline_current(latest)
        _record_outcome(fleet,latest,attempt,outcome,from_readback=True)
        if (outcome['status']!='OUTCOME_UNKNOWN' and (time.time()>latest['deadline_unix']
                or latest['outline_attempt']['completed_unix']>latest['outline_deadline_unix'])):
            _stop(fleet,latest,{'reason':'LOCAL_OUTLINE_RECOVERED_AFTER_BUDGET;KNOWN_RESULT_ARCHIVED',
                'known_output_rejected':outcome['status']=='REJECTED'})
            return owner._result(owner._load(latest['id']))
        if outcome['status']=='OUTCOME_UNKNOWN':return owner._result(owner._load(run['id']))
        fleet.mission_for(latest).reconcile_phase(run['id'],attempt['phase_id'],_phase_result(owner,latest['outline_attempt']),1)
        if outcome['status']=='VALID':_carry(fleet,latest);fleet.accept_outline_readback(latest)
        elif attempt['ordinal']==1 and outcome.get('repairable') and time.time()<latest['outline_deadline_unix']:
            latest.update(state='OUTLINE_REPAIR_READY',worker_stage='LOCAL_OUTLINE_REPAIR',reason=outcome['failure']['reason']);_drone(latest,'REPAIR_READY');fleet.save(latest)
        else:_stop(fleet,latest,outcome['failure'])
        return owner._result(owner._load(run['id']))
