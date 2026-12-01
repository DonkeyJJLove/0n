"""Checked process control and explicit successor preparation.

An expired program is immutable history. Continuing it creates a new prepared
program with revalidated inputs and retained, unverified candidate bytes.
Only the existing explicit start activates that successor.
"""
from copy import deepcopy
from pathlib import PurePosixPath
import time

from . import problem_kernel as kernel
from .store import ConflictError, digest, canonical

SCHEMA='lion.problem-control/v1'
CONTINUATION='EXPLICIT_REVALIDATED_PROBLEM_SUCCESSOR_V1'


def correction(run):
    value=run.get('continuation')
    if (type(value)is dict and value.get('policy')==CONTINUATION
            and value==(run.get('context',{}).get('operator_context',{}).get('process_continuation'))
            and value.get('correction')):
        return {'text':value['correction'],'predecessor_id':value['predecessor_id'],
            'qualification':'OPERATOR_SUCCESSOR_INSTRUCTION;ORIGINAL_GOAL_AND_CRITERIA_REMAIN_REQUIRED'}
    return None


def inputs(run):
    """Always-visible addresses; historical declarations are never proof."""
    value=run.get('continuation')
    if (type(value)is not dict or value.get('policy')!=CONTINUATION
            or value!=(run.get('context',{}).get('operator_context',{}).get('process_continuation'))):
        return None
    plan=value.get('historical_plan') or {}
    return {'predecessor_id':value['predecessor_id'],
        'historical_plan':{'read':'/input_context/operator_context/process_continuation/historical_plan',
            'row_count':len(plan.get('obligations',[])),
            'source_plan_digest':plan.get('source',{}).get('plan_digest'),
            'qualification':'UNREAD_HISTORICAL_MODEL_PROPOSAL;NOT_CURRENT_PLAN_OR_ACCEPTANCE'},
        'current_candidates':{'read':'/artifacts','count':len(run.get('artifacts',{})),
            'digest':digest(run.get('artifacts',{})),
            'qualification':'CURRENT_RETAINED_PROPOSALS;NOT_VERIFIED_OR_PUBLISHED'}}


def _path(value):
    if type(value) is not str:raise ValueError('PROBLEM_CONTINUATION_SOURCE_PATH')
    selected=PurePosixPath(value.replace('\\','/'))
    if (selected.is_absolute() or '..' in selected.parts or ':' in str(selected)
            or str(selected).casefold()=='tests/fixtures/automatic_context_r16_7_5.html'):
        raise ValueError('PROBLEM_CONTINUATION_SOURCE_PATH')
    return str(selected)


def _sources(owner,run):
    """Observe only already pinned files; no discovery or source write."""
    pins=deepcopy(run.get('source_pins',{}));failures=[]
    for bases in run.get('candidate_source_bases',{}).values():
        for name,pin in bases.items():
            if name in pins and pins[name]!=pin:
                failures.append({'reason':'CANDIDATE_BASE_CHANGED','path':name})
            pins[name]=pin
    for name,expected in pins.items():
        try:
            selected=_path(name)
            if expected is None:
                if owner.source._path(selected).exists():
                    failures.append({'reason':'SOURCE_CREATED_SINCE_CAPTURE','path':selected})
            else:
                actual=owner.source.read(selected)
                if actual.get('sha256')!=expected:
                    failures.append({'reason':'SOURCE_PIN_CHANGED','path':selected})
        except (ValueError,OSError,KeyError) as error:
            failures.append({'reason':'SOURCE_UNAVAILABLE','path':name,'error_type':type(error).__name__})
    return pins,failures


def _selection(owner,run):
    if run.get('selection_policy')!='BOUND_ARTIFACT_V1':return []
    from .problem_selection import check_current
    try:check_current(owner,run)
    except (ValueError,KeyError,OSError,ConflictError) as error:
        return [{'reason':'SELECTED_ARTIFACT_CHANGED','error_type':type(error).__name__}]
    return []


def inspect(service,identifier):
    """Read-only admissibility; a token binds this exact retained snapshot."""
    with service.o.lock:
        record=service._load(identifier);run=deepcopy(record['payload'])
        pins,blockers=_sources(service.o,run)
        blockers.extend(_selection(service.o,run))
        active=next((c for c in run.get('calls',[]) if c['id']==run.get('active_call')),None)
        if run.get('source_publication_plans') or run.get('source_effect','NONE')!='NONE':
            blockers.append({'reason':'PUBLICATION_RECONCILIATION_REQUIRED'})
        if active is not None:blockers.append({'reason':'EXACT_CALL_READBACK_REQUIRED','call_id':active['id']})
        pending=run.get('pending')
        entry=(next((item for item in run.get('catalog',[]) if item['id']==pending.get('capability')),None)
            if type(pending)is dict else None)
        known_pending=bool(entry and pending.get('id'))
        if known_pending:
            from .communication_contracts import validate
            try:validate(pending.get('arguments'),entry['input_schema'],'pending.arguments')
            except (ValueError,TypeError,KeyError):known_pending=False
        if pending is not None and (not known_pending or run['state']=='OUTCOME_UNKNOWN'):
            blockers.append({'reason':'PENDING_OPERATION_RECONCILIATION_REQUIRED',
                'operation_id':pending.get('id') if type(pending)is dict else None})
        expired=bool(run.get('deadline_unix') and time.time()>=run['deadline_unix'])
        exhausted=(run['step']>=run['budget']['max_steps'] or run['model_calls']>=run['budget']['max_model_calls'])
        stopped=run['state'] in kernel.TERMINAL|{'OUTCOME_UNKNOWN'} or expired or exhausted
        resume_current=False
        if (not blockers and not expired and not exhausted
                and (run['state']=='REASONING' or run['state']=='OPERATING' and known_pending)):
            try:
                service._current(run)
                service.mission.guard_continuation(run['id'],'TIGER_SOLVE')
                resume_current=True
            except (ValueError,KeyError,OSError,ConflictError):pass
        wait=(active.get('last_observation') or {}).get('transport_wait') if active else None
        resume_transport=bool(active and not expired and not exhausted and run['state'] not in kernel.TERMINAL
            and wait and wait.get('can_resume') is True and wait.get('external_send_count')==0
            and wait.get('token') and len(blockers)==1)
        if resume_transport:
            try:service._current(run)
            except (ValueError,KeyError,OSError,ConflictError):resume_transport=False
        can_continue=bool(stopped and not blockers and run['state']!='RESULT_READY')
        result={'schema':SCHEMA,'problem_id':run['id'],'revision':record['revision'],
            'state':run['state'],'expired':expired,'budget_exhausted':exhausted,
            'actions':{'readback':active is not None,'resume':resume_current or resume_transport,
                'continue':can_continue},
            'resume_kind':'EXACT_UNSENT_TRANSPORT' if resume_transport else 'SAME_PROGRAM' if resume_current else None,
            'blockers':blockers,'candidate_count':len(run.get('artifacts',{})),
            'source_pins_digest':digest(pins),'candidate_digest':digest(run.get('artifacts',{})),
            'status':'READBACK_REQUIRED' if active else 'CONTINUATION_AVAILABLE' if can_continue
                else 'RESUME_AVAILABLE' if resume_current else 'BLOCKED',
            'qualification':'OBSERVED_CURRENT_INPUTS;NO_SEND_REPLAY_ACTIVATION_OR_COMPLETION'}
        result['control_token']=digest({'record_digest':record['digest'],'view':result})
        return result


def _checked(service,body,allowed):
    if type(body)is not dict or set(body)-allowed or not {'id','expected_revision','control_token'}<=set(body):
        raise ValueError('PROBLEM_CONTROL_FIELDS')
    view=inspect(service,body['id'])
    if type(body['expected_revision'])is not int or view['revision']!=body['expected_revision'] or view['control_token']!=body['control_token']:
        raise ConflictError('PROBLEM_CONTROL_CHANGED')
    return view


def resume(service,body):
    with service.o.lock:
        view=_checked(service,body,{'id','expected_revision','control_token'})
        if not view['actions']['resume']:raise ConflictError('PROBLEM_RESUME_NOT_CURRENTLY_ADMISSIBLE')
        run=service._load(body['id'])['payload']
        if view['resume_kind']=='EXACT_UNSENT_TRANSPORT':
            call=next(c for c in run['calls'] if c['id']==run['active_call'])
            request={'id':run['id'],'call_id':call['id'],'wait_token':call['last_observation']['transport_wait']['token']}
        else:request=None
    if request:return service.resume_transport(request)
    service._launch(body['id'])
    return service.get(body['id'])


def prepare(service,body):
    with service.o.lock:
        control=_checked(service,body,{'id','expected_revision','control_token','correction','budget'})
        if not control['actions']['continue']:raise ConflictError('PROBLEM_CONTINUATION_NOT_CURRENTLY_ADMISSIBLE')
        prior=service._load(body['id']);old=deepcopy(prior['payload'])
        goal_pin=old.get('context',{}).get('goal_input')
        if goal_pin is None and len(old['goal']) == 6000:
            raise ConflictError('PROBLEM_LEGACY_GOAL_COMPLETENESS_UNKNOWN: prepare a new task with the complete operator goal')
        kernel.operator_goal(old['goal'],goal_pin)
        correction=body.get('correction','')
        if type(correction)is not str or len(correction)>4000 or '\0'in correction:
            raise ValueError('PROBLEM_CONTINUATION_CORRECTION')
        limits=kernel.budget(body.get('budget',old['budget']))
        if len(canonical(old['artifacts']).encode('utf-8'))>limits['max_artifact_bytes']:
            raise ValueError('PROBLEM_CONTINUATION_CANDIDATE_BUDGET')
        key=(old.get('source_workflow')or{}).get('artifact_id')
        delta=None
        if key and key in old['artifacts']:
            # Finish candidate-base reads before registering a new program.
            # A failed preflight must not leave a half-decorated successor.
            from .problem_workspace import record_original_delta
            scratch=deepcopy(old);record_original_delta(scratch,service.o.source)
            delta=deepcopy(scratch['source_workflow'].get('original_delta'))
        manifest={'policy':CONTINUATION,'predecessor_id':old['id'],'predecessor_revision':prior['revision'],
            'predecessor_digest':prior['digest'],'candidate_digest':digest(old['artifacts']),
            'source_pins_digest':control['source_pins_digest'],'correction':correction,
            'historical_pending_digest':digest(old.get('pending')),
            'qualification':'HISTORICAL_PROPOSALS_REVALIDATED_BYTES;CHECKS_AND_APPROVALS_NOT_INHERITED'}
        declaration_fields={'id','kind','description','artifact_id','paths','depends_on',
            'target','criterion_ids','check'}
        prior_plan=old.get('goal_agenda') or {}
        manifest['historical_plan']={'schema':'lion.historical-plan-proposal/v1',
            'source':{'problem_id':old['id'],'record_revision':prior['revision'],
                'record_digest':prior['digest'],'plan_digest':prior_plan.get('plan_digest')},
            'obligations':[{key:deepcopy(row[key]) for key in declaration_fields if key in row}
                for row in prior_plan.get('obligations',[])],
            'epistemic_class':'INFER','qualification':'HISTORICAL_PLAN_PROPOSAL;NOT_CURRENT_ACCEPTANCE;FRESH_REVIEW_REQUIRED'}
        context=deepcopy(old['context'].get('operator_context',{}));context.pop('process_continuation',None)
        context['process_continuation']=manifest
        identifier='problem-'+digest([manifest,limits])[:40]
        request={'id':identifier,'description':old['goal'],'context':context,'criteria':deepcopy(old['criteria']),
            'budget':limits,'coordinator':old['coordinator'],'review_provider':old.get('review_provider','AUTO'),
            'publish_sources':old['publish_sources'],'predecessor_id':old['id'],
            'acceptance_policy':old.get('acceptance_policy','GOAL_OBLIGATIONS_V1'),
            'semantic_logic':(old['context'].get('semantic_process_logic')or{}).get('id','TIGER')}
        if goal_pin is not None:request['goal_input']=deepcopy(goal_pin)
        for key in ('planning_review_policy','coordination_policy','work_dispatch_policy','default_worker_provider',
                    'perception_policy','version_control','delivery_mode','retention_policy'):
            if key in old:request[key]=deepcopy(old[key])
        if old.get('reference')is not None:request['ref']=deepcopy(old['reference'])
        if old.get('selection_policy')=='BOUND_ARTIFACT_V1':
            # The original object was checked above. A correction changes
            # operator context and therefore needs its own fresh selection
            # binding; the old context hash cannot authorize a new one.
            from .problem_selection import resolve_subject,from_subject
            previous=old['bound_subject']
            subject,_=resolve_subject(service.o,request['ref'],context,register=False)
            selected=from_subject(subject,previous['origin'])
            if any(selected['artifact'].get(key)!=previous['artifact'].get(key)
                   for key in ('id','revision','digest')):
                raise ConflictError('PROBLEM_CONTINUATION_SELECTED_OBJECT_CHANGED')
            request['selection_policy']=old['selection_policy']
            request['selection']={k:deepcopy(selected[k]) for k in ('origin','context_digest','selection_digest')}
        prepared=service.prepare(request)
        current=deepcopy(service._load(identifier)['payload'])
        if current.get('continuation')==manifest:return service.view(service._load(identifier))
        if current['state']!='PREPARED':raise ConflictError('PROBLEM_CONTINUATION_ALREADY_ACTIVATED')
        current['continuation']=manifest
        current['artifacts']=deepcopy(old['artifacts'])
        current['source_pins']=deepcopy(old.get('source_pins',{}))
        current['candidate_source_bases']=deepcopy(old.get('candidate_source_bases',{}))
        if old.get('baseline_candidates'):current['baseline_candidates']=deepcopy(old['baseline_candidates'])
        if key and key in current['artifacts']:
            from .problem_workspace import bind
            bind(current,key)
            if delta is not None:current['source_workflow']['original_delta']=delta
        service._event(current,'CONTINUATION','Przygotowano kontynuację z zachowanym kandydatem; wymagane osobne uruchomienie',
            predecessor_id=old['id'],candidate_count=len(current['artifacts']),authority_effect='NONE')
        return service.view(service._save(current))
