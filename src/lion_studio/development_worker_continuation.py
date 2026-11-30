"""Explicit continuation of saved worker work, without source/plan replay.

The old request remains immutable during preparation and execution. Exact
readback is a separate observational operation and may append a new revision.
Only a fresh operator-activated program can spend the new finite worker budget.
"""
from copy import deepcopy
from hashlib import sha256
import json
import time

from .communication_devices import ref
from .development_review import REVIEW_SCHEMA
from .development_worker import WORKER_PHASES, worker_prompt, verify_edits
from .development_verification_continuation import _identity, _sha, _ensure_definition, _can_resume_unsent
from .help_mission import HelpPhase, _compile_program
from .local_model_invocations import LocalModelInvocations, digest as invocation_digest
from .store import ConflictError, digest, now

POLICY = 'SAVED_WORKER_CONTINUATION_V1'
REQUEST_FIELDS = {'id', 'parent_id', 'expected_parent_revision', 'expected_parent_digest', 'expected_tasks_digest'}
READ_FIELDS = {'id', 'expected_revision', 'expected_tasks_digest'}
STOPPED = {'WORKER_FAILED', 'OUTCOME_UNKNOWN', 'NEEDS_CAPABILITY'}
KNOWN_REJECTED = {'TRUNCATED', 'NO_FINAL_TEXT', 'INVALID_FINAL'}


def phases():
    return (HelpPhase('BIND_CONTEXT', 'Bind saved plan and unfinished worker tasks',
        'OBSERVE', 'STUDIO_MODEL_READ', 'NONE', 'SAVED_WORKER_CONTEXT_BOUND=PASS', 'OBSERVER'),
        WORKER_PHASES[0], WORKER_PHASES[1],
        HelpPhase('SAAS_REVIEW', 'Review the complete saved-plan implementation',
            'COGNITIVE', 'SAAS_DELEGATION', 'NONE', 'SAVED_WORKER_REVIEW_OBSERVED=PASS', 'REVIEWER'),
        *WORKER_PHASES[2:])


def compile_continuation_program(generation):
    ranges = generation.get('revision_source_policy') == 'VERIFIED_CANDIDATE_RANGES_V1'
    proposal_repair = (generation.get('worker_output_contract') or {}).get('proposal_repair', {}).get('policy') == 'KNOWN_ANCHOR_FEEDBACK_V1'
    return _compile_program(generation, phases(), 'SAVED_WORKER_CONTINUATION', program_options={
        'budget_ceiling':3600, 'logical_roles':('AUTHOR', 'REVIEWER'),
        'local_roles':('OBSERVER', 'VERIFIER', 'PUBLISHER'), 'role_separation':'AUTHOR!=REVIEWER',
        'title':'0n saved worker continuation',
        'goal':'Complete unfinished saved-plan tasks under an exact finite worker contract, review, apply and reconcile',
        'description':'A new explicitly activated program. No LOCAL outline, SaaS planning, source recollection, old deadline extension, completed-task reinference or unknown-attempt replay. Each unfinished task has at most four complete proposal frames and two distinct attempts per frame, 4096 output tokens and declared low reasoning per attempt. Only known rejected results allow the second attempt; unknown results require exact owner readback. Source mutation follows independent review and existing owner admission.' +
            (' VERIFIED_CANDIDATE_RANGES_V1 binds source-range coordinates to independently reconstructed archived candidate edits. Original source pins and the archived task contract stay fixed; this is not a source write or new source discovery.' if ranges else '') +
            (' KNOWN_ANCHOR_FEEDBACK_V1 permits the already bounded second attempt for a completed proposal rejected by exact anchor verification, using the unchanged verified draft and rejection evidence. Unknown outcomes remain readback only.' if proposal_repair else ''),
        'domain':'STUDIO_BRANCH_DEVELOPMENT', 'resource_prefix':'development:', 'write_prefix':'source-workspace:',
        'operator_event':'EXPLICIT_DEVELOPMENT_START',
        'currentness':('SAVED_PARENT_REVISION_DIGEST', 'SAVED_TASKS_AND_PLAN_DIGEST',
            'DEVELOPMENT_SOURCE_PINS', 'DEVELOPMENT_BINDING_EPOCH', 'LOCAL_RUNTIME_BINDING', 'FINITE_WORKER_OUTPUT_CONTRACT') +
            (('VERIFIED_CANDIDATE_RANGE_CONTEXT',) if ranges else ()) +
            (('KNOWN_ANCHOR_FEEDBACK_CONTRACT',) if proposal_repair else ()),
        'evidence':('EXACT_LOCAL_INVOCATION_READBACK', 'VALIDATED_CARRIED_PROPOSALS',
            'REGISTERED_VERIFICATION_EVIDENCE', 'SAAS_REVIEW_DIGEST', 'SOURCE_OWNER_RECEIPT')})


def enabled(run): return run.get('worker_continuation_policy') == POLICY


def tasks_digest(run): return digest(run.get('tasks', {}))


def _basis_digest(run, key, files):
    return digest({path:files[path] for path in run['tasks'][key]['spec']['order']['source_refs']})


def _failure(task):
    failure = task.get('failure') or {}
    return failure.get('worker_output') or failure.get('detail') or failure


def _runtime_current(fleet, run):
    value = fleet.o.invoke('runtime.binding', {}); value = value.get('result', value)
    bound = run.get('local_runtime_binding') or {}
    if not value.get('enabled') or any(value.get(k) != bound.get(k) for k in ('binding_digest', 'local_model_url')):
        raise ConflictError('WORKER_CONTINUATION_RUNTIME_BINDING_CHANGED')


def _parent_binding(record):
    run = record['payload']
    return {'id':record['id'], 'revision':record['revision'], 'artifact_digest':record['digest'],
        'tasks_digest':tasks_digest(run), 'plan_digest':digest(run['result']),
        'source_pins_digest':digest(run['source_pins']), 'source_baseline_digest':digest(run['source_baseline']),
        'description_digest':digest(run['description']), 'route_digest':digest(run['route']),
        'program_digest':run['program']['canonical_source_digest'],
        'runtime_binding_digest':digest(run['local_runtime_binding']),
        'readbacks_digest':digest(run.get('worker_readbacks', {})),
        'revision_basis_digest':digest({'candidate_round':run.get('candidate_round'),
            'candidate_history':run.get('candidate_history'), 'repair_feedback':run.get('repair_feedback')})}


def _seed(run):
    files = deepcopy(run['source_baseline'])
    if run.get('repair_policy') == 'FINITE_REVIEW_REPAIR_V2' and run.get('candidate_round') == 2:
        old = run['candidate_history'][-1]['candidate_changes']
        if digest(old) != run['repair_feedback']['candidate_digest']:
            raise ConflictError('WORKER_CONTINUATION_REVISION_BASIS_CHANGED')
        for change in old:
            if change['path'] not in files or sha256(files[change['path']].encode()).hexdigest() != change['expected_sha256']:
                raise ConflictError('WORKER_CONTINUATION_REVISION_SCOPE_CHANGED')
            files[change['path']] = change['content']
    return files


def _order_tasks(run):
    tasks = run.get('tasks') or {}; plan = {row['id']:row for row in run.get('result', {}).get('worker_tasks', [])}
    if not tasks or set(tasks) != set(plan): raise ConflictError('WORKER_CONTINUATION_TASK_PLAN_CHANGED')
    done = set(); ordered = []
    while len(done) < len(tasks):
        ready = [key for key, task in tasks.items() if key not in done and set(task['spec']['depends_on']) <= done]
        if not ready: raise ConflictError('WORKER_CONTINUATION_TASK_DAG_CHANGED')
        for key in ready:
            if tasks[key]['spec'] != plan[key]: raise ConflictError('WORKER_CONTINUATION_TASK_PLAN_CHANGED')
            ordered.append(key); done.add(key)
    return ordered


def _legacy_arguments(fleet, run, key, files):
    from .development_fleet import Overlay
    child, order = fleet.child_order(run, run['tasks'][key]['spec'], files)
    arguments = {'provider':'local_model', 'message':worker_prompt(Overlay(files), child, order),
        'output_language':'pl', 'max_tokens':child.get('model_output_tokens', 2048)}
    if 'worker_seconds' in child: arguments['timeout_seconds'] = child['worker_seconds']
    if child.get('model_reasoning_effort'): arguments['reasoning_effort'] = child['model_reasoning_effort']
    if child.get('model_output_format'): arguments['response_format'] = child['model_output_format']
    if child.get('model_output_contract') == 'OWNER_BOUND_PATCH_V2': arguments['instruction_profile'] = 'SOURCE_WORKER_V2'
    return arguments, child, order


def _legacy_terminal(fleet, run, key, files):
    failure = run['tasks'][key].get('failure') or {}
    reason = failure.get('reason') or run.get('reason', '')
    if not isinstance(reason, str) or not reason.startswith('DEVELOPMENT_LOCAL_TRUNCATED: '): return None
    try: details = json.loads(reason.split(': ', 1)[1])
    except (ValueError, TypeError): return None
    payload = details.get('request_payload_sha256')
    if not _sha(payload) or details.get('provider_status') != 'TRUNCATED': return None
    arguments, _, _ = _legacy_arguments(fleet, run, key, files)
    value = LocalModelInvocations.legacy_terminal(fleet.o.workspace, payload,
        invocation_digest(arguments), run['local_runtime_binding']['binding_digest'])
    if value is None: return None
    receipt = value.get('runtime_model_receipt') or {}
    if (value['status'] != 'TRUNCATED' or value.get('finish_reason') != 'length'
            or receipt.get('endpoint') != run['local_runtime_binding']['local_model_url'] + '/v1/chat/completions'):
        return None
    return value


def _legacy_complete(fleet, run, key, files):
    from .development_fleet import Overlay
    task = run['tasks'][key]; result = task.get('result') or {}; generated = result.get('generated') or {}
    arguments, child, order = _legacy_arguments(fleet, run, key, files)
    output = generated.get('output')
    receipt = generated.get('runtime_model_receipt') or {}
    if (not isinstance(output, dict) or generated.get('output_digest') != digest(output)
            or generated.get('prompt_sha256') != sha256(arguments['message'].encode()).hexdigest()
            or result.get('order') != order or generated.get('order_digest') != digest(order)
            or receipt.get('requested_recipient') != 'local_model' or receipt.get('model_inference_observed') is not True
            or receipt.get('endpoint') != run['local_runtime_binding']['local_model_url'] + '/v1/chat/completions'):
        raise ConflictError('WORKER_CONTINUATION_CARRIED_RESULT_CHANGED')
    anchors = []; changes = verify_edits(Overlay(files), child, order, output, anchor_receipts=anchors)
    return {**deepcopy(result), 'generated':deepcopy(generated), 'changes':changes, 'order':order,
        'logical_drone_id':task['spec']['drone_id']}


def _framed_projection(fleet, run, key, files, *, _lineage=()):
    from .development_worker_frames import revalidate_task
    partial = (run['tasks'][key].get('worker_carry') or {}).get('kind') == 'PARTIAL'
    seeded = seed_carried(fleet, run, key, files, _lineage=_lineage) if partial else dict(files)
    child, order = fleet.child_order(run, run['tasks'][key]['spec'], seeded)
    if partial:
        child['allow_noop_revision'] = True
        child['worker_carried_final_bytes'] = run['tasks'][key]['worker_carry']['accepted_final_bytes']
    projection = revalidate_task(fleet, run, key, seeded, child, order, allow_partial=True)
    if projection is None: return None
    current = {**seeded, **projection['files']}
    projection['files'] = {path:current[path] for path in order['source_refs']}
    projection['changes'] = [{'path':path, 'expected_sha256':sha256(files[path].encode()).hexdigest(), 'content':current[path]}
        for path in order['source_refs'] if files[path] != current[path]]
    if projection.get('result'):
        projection['result'] = fleet.compose_worker_result(run, key, files, seeded, projection['result'])
    return projection


def _inspect(fleet, run):
    """Read-only, bounded task proof projection in DAG order."""
    handoff = None
    if (run.get('state') == 'NEEDS_SOURCE' and run.get('worker_stage') == 'CONTEXT_PREFLIGHT'
            and run.get('candidate_round') == 2):
        from .development_revision_sources import validate_saved_revision_preflight
        handoff = validate_saved_revision_preflight(fleet, run)
    if (run.get('workflow') != 'lion.fleet-development/v1' or run.get('state') not in STOPPED and handoff is None
            or run.get('execution_mode') != 'IMPLEMENT' or not run.get('result')
            or run.get('change_bundle') or run.get('review_package') or run.get('source_effect') == 'SOURCE_CHANGED'):
        raise ConflictError('WORKER_CONTINUATION_STOPPED_TASKS_REQUIRED')
    files = _seed(run); proofs = {}; carried = {}; pending = []
    for key in _order_tasks(run):
        task = run['tasks'][key]
        if task.get('worker_output'):
            projection = _framed_projection(fleet, run, key, files)
            if projection is None: raise ConflictError('WORKER_CONTINUATION_FRAME_EVIDENCE_REQUIRED')
            if (handoff is not None and task.get('state') == 'WAITING_INPUT'
                    and projection.get('state') == 'READY' and not projection.get('frames')
                    and not (task['worker_output'].get('attempts')) and not projection.get('pending')):
                proofs[key] = {'status':'NOT_ADMITTED_INPUT_PREFLIGHT',
                    'owner':'VERIFIED_CANDIDATE_RANGES', 'proof_digest':handoff['proof_digest'],
                    'checkpoint_digest':projection['checkpoint_digest']}
                continue
            if projection.get('complete'):
                result = projection.get('result') or projection
                # A's complete projection can be the standard result directly.
                if not result.get('changes'): result = _framed_complete(fleet, run, key, files)
                carried[key] = {'kind':'COMPLETE', 'task_digest':digest(task), 'basis_digest':_basis_digest(run, key, files),
                    'result_digest':digest(result)}
                for change in result['changes']: files[change['path']] = change['content']
                proofs[key] = {'status':'COMPLETED', 'owner':'FRAME_CHECKPOINT', 'projection_digest':digest(projection)}
                continue
            active = projection.get('pending')
            state = projection.get('state') or {}
            known = state.get('status') if isinstance(state, dict) else state
            if active:
                pending.append(key)
                proofs[key] = {'status':'OUTCOME_UNKNOWN', 'owner':'EXACT_FRAME_READBACK', 'pending':deepcopy(active)}
                continue
            # Accepted partial frames plus a known terminal rejection can seed
            # a new program, but never inherit its invocation IDs or quota.
            detail = _failure(task)
            last = ((task.get('worker_output') or {}).get('attempts') or [{}])[-1]
            measured_status = (last.get('outcome') or {}).get('status')
            outcome = measured_status or detail.get('provider_status') or detail.get('status') or detail.get('outcome') or known
            if isinstance(outcome, dict): outcome = outcome.get('status')
            if detail.get('classification') == 'CAPACITY' or known == 'CAPACITY': outcome = 'CAPACITY'
            if known == 'READY' and last.get('state') == 'COMPLETED' and projection.get('frames'):
                outcome = 'COMPLETED_PARTIAL'
            rejection = last.get('failure') or {}
            if (known == 'REJECTED' and measured_status == 'COMPLETED'
                    and last.get('state') == 'KNOWN_REJECTED'
                    and rejection.get('classification') == 'KNOWN_REJECTED'
                    and rejection.get('outcome') == last.get('outcome')
                    and (last.get('outcome') or {}).get('finish_reason') == 'stop'):
                outcome = 'KNOWN_REJECTED_PROPOSAL'
            if outcome not in KNOWN_REJECTED | {'OUTPUT_LIMIT', 'CAPACITY', 'LIMIT', 'EXHAUSTED', 'REJECTED', 'COMPLETED_PARTIAL', 'KNOWN_REJECTED_PROPOSAL'}:
                raise ConflictError('WORKER_CONTINUATION_KNOWN_FRAME_OUTCOME_REQUIRED')
            if projection.get('changes'):
                carried[key] = {'kind':'PARTIAL', 'task_digest':digest(task), 'basis_digest':_basis_digest(run, key, files),
                    'checkpoint_digest':projection['checkpoint_digest'],
                    'postimages_digest':digest(projection.get('files', {})),
                    'source_requirements':deepcopy(projection.get('source_requirements', [])),
                    'accepted_final_bytes':_accepted_bytes(task)}
            proofs[key] = {'status':outcome, 'owner':'FRAME_CHECKPOINT', 'projection_digest':digest(projection)}
            continue
        if task.get('state') == 'PROPOSED':
            result = (revalidate_carried(fleet, run, key, files) if task.get('worker_carry') else
                _legacy_complete(fleet, run, key, files))
            carried[key] = {'kind':'COMPLETE', 'task_digest':digest(task), 'basis_digest':_basis_digest(run, key, files), 'result_digest':digest(result)}
            for change in result['changes']: files[change['path']] = change['content']
            proofs[key] = {'status':'COMPLETED', 'owner':'VALIDATED_NORMALIZED_PROPOSAL'}
        elif task.get('state') in {'QUEUED', 'ASSIGNED'}:
            proofs[key] = {'status':'NOT_ADMITTED', 'owner':'SAVED_TASK_DAG'}
        elif (task.get('state') == 'SKIPPED'
                and task.get('stopped_reason') == 'FLEET_ABORTED_AFTER_TASK_FAILURE'
                and not any(task.get(k) for k in ('admitted_at', 'admitted_unix', 'result', 'failure', 'local_invocation'))
                and any(proofs.get(dep, {}).get('status') != 'COMPLETED' for dep in task['spec']['depends_on'])):
            proofs[key] = {'status':'NOT_ADMITTED', 'owner':'SAVED_TASK_DAG_DEPENDENCY_STOP'}
        else:
            terminal = _legacy_terminal(fleet, run, key, files)
            if terminal is None:
                raise ConflictError('WORKER_CONTINUATION_EXACT_TERMINAL_RECEIPT_REQUIRED: ' + key)
            proofs[key] = {'status':terminal['status'], 'owner':'EXACT_LEGACY_ARGUMENTS_AND_PAYLOAD',
                'local_invocation':deepcopy(terminal['local_invocation']),
                'receipt':deepcopy(terminal['runtime_model_receipt']),
                'finish_reason':terminal.get('finish_reason'), 'usage':deepcopy(terminal.get('usage')),
                'final_text_characters':len(terminal.get('answer', '')), 'final_text_sha256':terminal.get('response_sha256')}
    if pending: return {'status':'WAITING_READBACK', 'proofs':proofs, 'carried':carried, 'pending':pending}
    if not any(p['status'] != 'COMPLETED' for p in proofs.values()) and not carried:
        raise ConflictError('WORKER_CONTINUATION_NO_SAVED_WORK')
    return {'status':'READY', 'proofs':proofs, 'carried':carried, 'pending':[],
        **({'revision_preflight_handoff':handoff} if handoff is not None else {})}


def _accepted_bytes(task):
    state = task.get('worker_output') or {}
    value = sum((frame.get('attempt') or {}).get('outcome', {}).get('final_bytes', 0) for frame in state.get('frames', []))
    value += (task.get('worker_carry') or {}).get('accepted_final_bytes', 0)
    return value if type(value) is int and 0 <= value <= 192000 else 0


def _framed_complete(fleet, run, key, files, *, _lineage=()):
    projection = _framed_projection(fleet, run, key, files, _lineage=_lineage)
    return projection.get('result') if projection and projection.get('complete') else None


def _carry_parent(fleet, run, key, files, kind):
    carry = run['tasks'][key].get('worker_carry') or {}
    if carry.get('kind') != kind: raise ConflictError('WORKER_CONTINUATION_CARRY_KIND')
    parent = fleet.o._load(run['worker_parent']['id'])
    if _parent_binding(parent) != run['worker_parent']: raise ConflictError('WORKER_CONTINUATION_PARENT_CHANGED')
    old = parent['payload']; task = old['tasks'][key]
    if digest(task) != carry['task_digest'] or _basis_digest(run, key, files) != carry['basis_digest']:
        raise ConflictError('WORKER_CONTINUATION_CARRY_BASIS_CHANGED')
    return old, carry


def revalidate_carried(fleet, run, key, files, *, _lineage=()):
    old, carry = _carry_parent(fleet, run, key, files, 'COMPLETE')
    if old['id'] in _lineage or len(_lineage) >= 16: raise ConflictError('WORKER_CONTINUATION_CARRY_LINEAGE_LIMIT')
    lineage=(*_lineage, old['id']); task=old['tasks'][key]
    result = (_framed_complete(fleet, old, key, files, _lineage=lineage) if task.get('worker_output') else
        revalidate_carried(fleet, old, key, files, _lineage=lineage) if task.get('worker_carry') else
        _legacy_complete(fleet, old, key, files))
    if result is None or digest(result) != carry['result_digest']:
        raise ConflictError('WORKER_CONTINUATION_CARRIED_RESULT_CHANGED')
    return result


def seed_carried(fleet, run, key, files, *, _lineage=()):
    old, carry = _carry_parent(fleet, run, key, files, 'PARTIAL')
    # Bound recursion follows immutable parent references only; each generation
    # has a distinct id and cannot revisit a parent already being reconstructed.
    if old['id'] in _lineage or len(_lineage) >= 16: raise ConflictError('WORKER_CONTINUATION_CARRY_LINEAGE_LIMIT')
    projection = _framed_projection(fleet, old, key, files, _lineage=(*_lineage, old['id']))
    if (projection is None or projection['checkpoint_digest'] != carry['checkpoint_digest']
            or digest(projection.get('files', {})) != carry['postimages_digest']):
        raise ConflictError('WORKER_CONTINUATION_PARTIAL_DRAFT_CHANGED')
    return {**files, **projection['files']}


def _criteria(run):
    return digest({'policy':POLICY, 'parent':run['worker_parent'], 'plan':run['result'],
        'description':run['description'], 'source_pins':run['source_pins'], 'source_baseline':run['source_baseline'],
        'route':run['route'], 'route_contract':run.get('route_contract'), 'local_runtime_binding':run['local_runtime_binding'],
        'archived_tasks':run['archived_tasks'], 'carry':run['worker_carry_bindings'],
        'task_source_requirements':run.get('task_source_requirements'), 'saved_evidence':run['worker_saved_evidence'],
        # Absent policy fields retain the byte-exact R16.9.8 criteria shape.
        # A new program binds all versioned fields that are actually present.
        **{key:deepcopy(run[key]) for key in ('revision_source_policy', 'revision_source_contract',
            'revision_source_context', 'worker_revision_preflight', 'source_input_contract', 'interpretation_contract', 'subject_profile', 'capability_phase_contract', 'worker_envelope_preview', 'input_negotiation_contract') if key in run},
        'worker_output_policy':run['worker_output_policy'], 'worker_output_contract':run['worker_output_contract'],
        'local_inference_contract':run['local_inference_contract'], 'budget':run['budget'],
        'repair_policy':run['repair_policy'], 'candidate_round':run.get('candidate_round'),
        'candidate_history':run.get('candidate_history'), 'repair_feedback':run.get('repair_feedback'),
        'revision_basis':run['worker_parent']['revision_basis_digest'],
        'saved_context':{key:deepcopy(run.get(key)) for key in ('branch', 'reference', 'context', 'subject_ref',
            'subject_context_digest', 'source_writable', 'source_root_binding', 'prompt_language', 'context_policy',
            'coordination_profile', 'planning_data', 'execution_capabilities', 'source_selection')},
        'plan_requirements':run['plan_requirements'], 'plan_requirements_policy':run['plan_requirements_policy'],
        'verification_binding_policy':run['verification_binding_policy'], 'verification_bindings':run['verification_bindings'],
        'selected_behavior_contract':run.get('selected_behavior_contract'), 'review_schema':REVIEW_SCHEMA})


def current(fleet, run):
    if not enabled(run): return
    if fleet.mission_for(run).snapshot(run['id'])['program'] != run['program']:
        raise ConflictError('WORKER_CONTINUATION_REGISTERED_PROGRAM_CHANGED')
    parent = fleet.o._load(run['worker_parent']['id'])
    if _parent_binding(parent) != run['worker_parent']: raise ConflictError('WORKER_CONTINUATION_PARENT_CHANGED')
    old = parent['payload']
    for key in ('result', 'description', 'source_pins', 'source_baseline', 'route', 'local_runtime_binding',
            'branch', 'reference', 'context', 'subject_ref', 'subject_context_digest', 'planning_data',
            'execution_capabilities', 'candidate_round', 'candidate_history', 'repair_feedback', 'source_input_contract', 'interpretation_contract', 'subject_profile', 'capability_phase_contract', 'worker_envelope_preview', 'input_negotiation_contract'):
        if run.get(key) != old.get(key): raise ConflictError('WORKER_CONTINUATION_SAVED_INPUT_CHANGED: ' + key)
    if _criteria(run) != run['program']['binding']['criteria_digest']:
        raise ConflictError('WORKER_CONTINUATION_PROGRAM_INPUT_CHANGED')
    _order_tasks(run)
    if set(run['tasks']) != set(run['archived_tasks']):
        raise ConflictError('WORKER_CONTINUATION_TASK_PLAN_CHANGED')
    for key, task in run['tasks'].items():
        if task.get('worker_carry') != run['worker_carry_bindings'].get(key):
            raise ConflictError('WORKER_CONTINUATION_CARRY_BINDING_CHANGED')
    if run.get('worker_revision_preflight'):
        from .development_revision_sources import validate_saved_revision_preflight
        observed = validate_saved_revision_preflight(fleet, old)
        if (observed['context'] != run.get('revision_source_context')
                or {'policy':observed['policy'], 'proof_digest':observed['proof_digest']} != run['worker_revision_preflight']):
            raise ConflictError('WORKER_CONTINUATION_REVISION_PREFLIGHT_CHANGED')
    _runtime_current(fleet, run)


def control(fleet, run):
    child = enabled(run); state = run.get('state')
    phase = str(run.get('worker_stage') or '')
    tasks = run.get('tasks') or {}
    recorded_work = any(bool((task.get('worker_output') or {}).get('attempts'))
        or bool((task.get('worker_output') or {}).get('frames'))
        or bool(task.get('failure')) or task.get('state') == 'PROPOSED' and bool(task.get('result'))
        for task in tasks.values())
    # A checkpoint is created before input rendering. READY with no admitted
    # attempts is not evidence of a provider call, output, or pending readback.
    if state == 'NEEDS_SOURCE' or phase == 'CONTEXT_PREFLIGHT' and not recorded_work:
        stage = 'NONE'
    elif state == 'NEEDS_VERIFICATION' or 'VERIFY' in phase or 'VERIFICATION' in phase:
        stage = 'VERIFY'
    elif state in {'CHANGES_APPLIED', 'COMPLETED', 'PLAN_READY', 'CANCELLED', 'REJECTED',
            'FAILED', 'TIMED_OUT', 'EXPIRED', 'DEFERRED', 'NEEDS_DECISION'}:
        stage = 'TERMINAL'
    elif (any(word in phase for word in ('APPLY', 'RECONCILE', 'WRITE'))
            or state in {'APPLY_QUEUED', 'APPLY_RUNNING'}
            or run.get('change_bundle') and (run.get('saas_review') or {}).get('verdict') == 'APPROVE'):
        stage = 'WRITE'
    elif state == 'REVIEW_PENDING' or 'REVIEW' in phase:
        stage = 'REVIEW'
    elif (state in {'WORKER_QUEUED', 'WORKER_RUNNING'}
            or child and state in {'PREPARED', 'ADMITTED'}
            or state in STOPPED and recorded_work):
        stage = 'WORKER'
    else:
        stage = 'NONE'
    actual_reason = run.get('reason') or (run.get('source_gap') or {}).get('code')
    handoff_ready = False
    if (state == 'NEEDS_SOURCE' and phase == 'CONTEXT_PREFLIGHT' and run.get('candidate_round') == 2
            and all(key in run for key in ('source_baseline', 'result', 'repair_feedback', 'candidate_history'))):
        from .development_revision_sources import validate_saved_revision_preflight
        try:
            validate_saved_revision_preflight(fleet, run)
            handoff_ready = True
            stage = 'WORKER'
        except (ValueError, KeyError, ConflictError):
            pass
    value = {'policy':POLICY, 'parent_id':run.get('worker_parent', {}).get('id'), 'child':child,
        'stage':stage, 'applicable':stage == 'WORKER', 'hint_applicable':stage == 'WORKER',
        'candidate_round':run.get('candidate_round', 1), 'attempt_count_scope':'CURRENT_CANDIDATE_ROUND',
        'can_prepare':False, 'can_start':child and state in {'PREPARED', 'ADMITTED'}, 'can_readback':False,
        'can_reconcile':child and state in {'OUTCOME_UNKNOWN', 'CHANGES_APPLIED'} and bool(run.get('change_bundle'))
            and (run.get('saas_review') or {}).get('verdict') == 'APPROVE',
        'no_source_reselection':state != 'NEEDS_SOURCE' and (child or stage == 'WORKER' and state in STOPPED),
        'contract':deepcopy(run.get('worker_output_contract') or run.get('local_inference_contract') or {}),
        'status':{'PREPARED':'READY', 'ADMITTED':'READY', 'WORKER_QUEUED':'RUNNING',
            'WORKER_RUNNING':'RUNNING', 'REVIEW_PENDING':'RUNNING', 'CHANGES_APPLIED':'COMPLETE',
            'NEEDS_VERIFICATION':'WAITING_EVIDENCE'}.get(state, 'BLOCKED') if stage != 'NONE' else 'NOT_APPLICABLE',
        'tasks':[], 'reason':actual_reason, 'failure_reason':actual_reason, 'authority_effect':'NONE',
        'next_step':''}
    if child and state == 'BLOCKED': value['can_start'] = _can_resume_unsent(fleet, run)
    for key, task in tasks.items():
        detail = _failure(task)
        output = task.get('worker_output') or {}
        latest = (output.get('attempts') or [{}])[-1]
        measured = deepcopy(latest.get('outcome') or {})
        measured.update(detail.get('outcome') if isinstance(detail.get('outcome'), dict) else {})
        framed = run.get('worker_output_policy') == 'FINITE_WORKER_FRAMES_V1'
        value['tasks'].append({'id':key, 'state':task.get('state'), 'candidate_round':run.get('candidate_round', 1),
            'outcome':measured.get('status') or detail.get('provider_status') or detail.get('status') or detail.get('inference_outcome'),
            'finish_reason':measured.get('finish_reason', detail.get('finish_reason')), 'usage':deepcopy(measured.get('usage', detail.get('usage'))),
            'local_capacity':deepcopy(measured.get('local_capacity', detail.get('local_capacity'))),
            'invocation_id':(measured.get('local_invocation') or detail.get('local_invocation') or {}).get('invocation_id'),
            'frames_complete':len(output.get('frames', [])), 'frame_limit':4 if framed else 1,
            'attempt_count':len(output.get('attempts', [])) if framed else None, 'attempt_limit':2 if framed else 1,
            'final_text_characters':measured.get('final_text_characters', detail.get('final_text_characters')),
            'final_text_sha256':measured.get('final_text_sha256', measured.get('response_sha256', detail.get('final_text_sha256'))),
            'source_write_count':0})
    if stage == 'WORKER':
        value['next_step'] = ('Uruchom przygotowany program bez ponownego planowania i bez powtarzania zakończonych workerów.'
            if value['can_start'] else 'Obserwuj postęp przygotowania propozycji i wskazane przyczyny zatrzymania.')
        if not value['reason'] and child: value['reason'] = 'EXACT_CHILD_PROGRAM'
    if value['can_start'] and stage == 'REVIEW':
        value.update(applicable=True, hint_applicable=True,
            next_step='Przywróć gotowość transportu i uruchom przygotowany program oceny zachowanego wyniku.')
    if value['can_reconcile'] and stage == 'WRITE':
        value.update(applicable=True, hint_applicable=True,
            next_step='Odczytaj potwierdzenia zapisu i stan źródeł przez właściciela zapisu.')
    if (stage == 'WORKER' and (state in STOPPED or handoff_ready) and tasks
            and not run.get('change_bundle') and not run.get('review_package')):
        try:
            observation = _inspect(fleet, run)
            value['status'] = observation['status'] if observation['status'] != 'READY' else 'OUTPUT_LIMIT'
            value['can_readback'] = bool(observation['pending'])
            value['can_prepare'] = not observation['pending']
            if value['can_prepare'] and any(proof.get('status') == 'KNOWN_REJECTED_PROPOSAL' for proof in observation['proofs'].values()):
                value['status'] = 'KNOWN_REJECTED'
            value['reason'] = 'KNOWN_SAVED_WORKER_OUTCOMES' if value['can_prepare'] else 'EXACT_PENDING_WORKER_READBACK_REQUIRED'
            for row in value['tasks']:
                proof = observation['proofs'].get(row['id'], {})
                for name in ('finish_reason', 'usage', 'final_text_characters', 'final_text_sha256'):
                    if name in proof: row[name] = deepcopy(proof[name])
                row['outcome'] = proof.get('status', row['outcome'])
                row['invocation_id'] = proof.get('local_invocation', {}).get('invocation_id', row['invocation_id'])
                if proof.get('local_invocation'): row['attempt_count'] = proof['local_invocation'].get('inference_attempt_count')
                if proof.get('receipt'): row['local_capacity'] = deepcopy(proof['receipt'].get('local_capacity'))
            record = fleet.o._load(run['id'])
            value['prepare'] = {'parent_id':run['id'], 'expected_parent_revision':record['revision'],
                'expected_parent_digest':record['digest'], 'expected_tasks_digest':tasks_digest(run)}
            value['readback'] = {'id':run['id'], 'expected_revision':record['revision'], 'expected_tasks_digest':tasks_digest(run)}
            value['next_step'] = ('Przygotuj osobny program kontynuacji zachowanego planu i sprawdź jego budżet.' if value['can_prepare'] else
                'Odczytaj dokładnie wskazane wywołanie. Model nie zostanie ponownie uruchomiony.')
            if observation.get('revision_preflight_handoff'):
                value.update(status='READY', reason=actual_reason,
                    continuation_reason='VERIFIED_CANDIDATE_PREFLIGHT_HANDOFF',
                    next_step='Przygotuj nowy program kontynuacji z zakresami sprawdzonymi względem zachowanego kandydata; następnie przejrzyj program i uruchom go osobno.')
        except (ValueError, KeyError, ConflictError) as error:
            value.update(status='BLOCKED', reason=str(error)[:1000],
                next_step='Sprawdź wskazaną przyczynę w diagnostyce zadania i uzupełnij brakujący dowód.')
    counts = [row['attempt_count'] for row in value['tasks']]
    value['current_attempt_count'] = sum(counts) if all(type(count) is int for count in counts) else None
    previous = [task for entry in run.get('candidate_history', []) for task in entry.get('tasks', {}).values()]
    value['prior_attempt_count'] = (sum(len(task['worker_output']['attempts']) for task in previous)
        if all(type((task.get('worker_output') or {}).get('attempts')) is list for task in previous) else None)
    return value


def prepare(fleet, body):
    if type(body) is not dict or set(body) != REQUEST_FIELDS: raise ValueError('WORKER_CONTINUATION_PREPARE_FIELDS')
    identifier = _identity(body['id']); _identity(body['parent_id'])
    if identifier == body['parent_id']: raise ValueError('WORKER_CONTINUATION_NEW_ID_REQUIRED')
    if (type(body['expected_parent_revision']) is not int or body['expected_parent_revision'] < 1
            or not _sha(body['expected_parent_digest']) or not _sha(body['expected_tasks_digest'])):
        raise ValueError('WORKER_CONTINUATION_PARENT_BINDINGS')
    o = fleet.o; request = digest(body)
    with o.lock:
        try: existing = o._load(identifier)
        except KeyError: existing = None
        if existing:
            if not enabled(existing['payload']) or existing['payload'].get('request_digest') != request:
                raise ConflictError('DEVELOPMENT_REQUEST_ID_REUSED')
            return o._result(existing)
        parent = o._load(body['parent_id']); old = parent['payload']
        if parent['revision'] != body['expected_parent_revision'] or parent['digest'] != body['expected_parent_digest']:
            raise ConflictError('WORKER_CONTINUATION_PARENT_REVISION_CHANGED')
        if tasks_digest(old) != body['expected_tasks_digest']: raise ConflictError('WORKER_CONTINUATION_TASKS_CHANGED')
        o._current(old); _runtime_current(fleet, old)
        observed = _inspect(fleet, old)
        if observed['pending']: raise ConflictError('WORKER_CONTINUATION_EXACT_READBACK_REQUIRED')
        retained = {'schema', 'workflow', 'route_mode', 'execution_mode', 'prompt_language', 'context_receipt_policy',
            'context_policy', 'context', 'description', 'reference', 'subject_ref', 'subject_context_digest',
            'selection_resolution', 'branch', 'source_pins', 'source_baseline', 'source_selection', 'coverage',
            'source_writable', 'source_root_binding', 'route', 'route_contract', 'coordination_profile',
            'planning_data', 'execution_capabilities', 'result', 'candidate_round', 'candidate_history', 'repair_feedback',
            'plan_requirements', 'plan_requirements_policy', 'verification_binding_policy', 'verification_bindings',
            'selected_behavior_contract', 'repair_policy', 'local_runtime_binding', 'task_source_requirements', 'worker_input_policy'}
        retained.update({'revision_source_policy', 'revision_source_contract', 'revision_source_context', 'source_input_contract', 'interpretation_contract', 'subject_profile', 'capability_phase_contract', 'worker_envelope_preview', 'input_negotiation_contract'})
        run = {key:deepcopy(value) for key, value in old.items() if key in retained}
        from .development_plan_requirements import POLICY as REQUIREMENTS, split_needs, bind_verifier
        from .development_coordination import normalize_needs
        from .development_verification import POLICY as BINDINGS
        from .development_worker_frames import POLICY as OUTPUT, contract
        run.update(plan_requirements_policy=REQUIREMENTS, verification_binding_policy=BINDINGS, repair_policy='FINITE_REVIEW_REPAIR_V2')
        blockers = split_needs(run, run['result'], normalize_needs(run['result'].get('needs', []), run))
        if blockers: raise ConflictError('WORKER_CONTINUATION_HAS_INPUT_NEEDS')
        bind_verifier(run, run['result'])
        limits = deepcopy(old['budget']); limits['max_seconds'] = min(3600, limits['max_seconds'])
        tasks = {}
        mapped_requirements = deepcopy(run.get('task_source_requirements') or {})
        for key, task in old['tasks'].items():
            item = {'spec':deepcopy(task['spec']), 'state':'QUEUED'}
            carry = observed['carried'].get(key)
            if carry:
                item['worker_carry'] = deepcopy(carry)
                if carry['kind'] == 'COMPLETE': item.update(state='PROPOSED', result=deepcopy(task.get('result')))
                elif not (run.get('revision_source_policy') or observed.get('revision_preflight_handoff')):
                    mapped_requirements[key] = deepcopy(carry['source_requirements'])
            tasks[key] = item
        run.update(id=identifier, state='PREPARED', worker_continuation_policy=POLICY,
            worker_parent=_parent_binding(parent), worker_prepare_request=deepcopy(body),
            worker_output_policy=OUTPUT, worker_output_contract=contract(proposal_repair=True),
            local_inference_contract={'max_output_tokens':4096, 'reasoning_effort':'low', 'revision_reasoning_effort':'low',
                'response_format':'json_object', 'output_contract':'OWNER_BOUND_PATCH_FRAMES_V3',
                'instruction_profile':'SOURCE_WORKER_V2', 'capacity_policy':'EXACT_LLAMA_CHAT_TOKENIZER_V1'},
            budget=limits, request_digest=request, created_at=now(), updated_at=now(), tasks=tasks,
            archived_tasks=deepcopy(old['tasks']), worker_carry_bindings=deepcopy(observed['carried']),
            task_source_requirements=mapped_requirements,
            worker_saved_evidence=deepcopy(observed['proofs']), logical_fleet=deepcopy(old['logical_fleet']),
            call_count=0, authority_effect='NONE', source_effect='NONE', proposal_only=True,
            round_limit=max(1, old.get('candidate_round', 1)), verification_contract='lion.fleet-source-review/v1')
        if observed.get('revision_preflight_handoff'):
            from .development_revision_sources import contract
            handoff = observed['revision_preflight_handoff']
            run.update(revision_source_policy=handoff['policy'], revision_source_contract=contract(),
                revision_source_context=deepcopy(handoff['context']),
                worker_revision_preflight={'policy':handoff['policy'], 'proof_digest':handoff['proof_digest']})
        for drone in run['logical_fleet']: drone['state'] = 'DECLARED'
        run['digest'] = digest(run)
        run['program'] = fleet.mission_for(run).register({'id':identifier, 'mission_id':'mission-' + identifier,
            'epoch':1, 'context_digest':digest({'branch':run['branch'], 'source_pins':run['source_pins']}),
            'criteria_digest':_criteria(run), 'reference':run['subject_ref'], 'budget':limits, 'predecessor_id':old['id'],
            'worker_output_contract':deepcopy(run['worker_output_contract']),
            **({'revision_source_policy':run['revision_source_policy']} if run.get('revision_source_policy') else {})})
        record = o.registry.put({'id':identifier, 'identity_ref':'branch-development:' + identifier,
            'kind':'BRANCH_DEVELOPMENT_REQUEST', 'name':'Kontynuacja LOCAL · ' + run['branch']['name'][:160],
            'scope':'CANDIDATE', 'payload':run}, 0)['artifact']
        return o._result(record)


def _bind(fleet, run):
    o = fleet.o; o._current(run)
    route = fleet.route_for(run); data = deepcopy(route['binding']['data'])
    data['scope'] = {**deepcopy(run['branch']['source']), 'kind':'MISSION', 'mission_id':run['program']['mission_id']}
    data['participants'] = [{key:d[key] for key in ('id', 'name', 'role')} for d in run['logical_fleet']]
    binding = _ensure_definition(o.devices, 'BINDING', 'bind-' + run['id'], 'Kontynuacja LOCAL · bind', data)
    function = _ensure_definition(o.devices, 'FUNCTION', 'function-' + run['id'], 'Kontynuacja LOCAL · wykonanie',
        {'binding':ref(binding), 'defaults':{}, 'deck':False})
    session = o.devices.create_session({'session_id':'session-' + run['id'], 'function':ref(function),
        'name':'Kontynuacja LOCAL · ' + run['branch']['name'][:110]})
    run['fleet_session'] = session
    run['worker_bound'] = {'session_digest':digest(session), 'parent_digest':digest(run['worker_parent'])}
    fleet.fleet_artifacts(run); fleet.save(run)
    return o._passed({'session_id':session['id']}, saved_worker_context_bound=True)


def start(fleet, record, run):
    o = fleet.o
    if run['state'] not in {'PREPARED', 'ADMITTED'}: return o._result(record)
    o._current(run)
    if run['state'] == 'PREPARED':
        run.update(state='ADMITTED', admitted_at=now(), deadline_unix=time.time() + run['budget']['max_seconds'],
            operator_activation={'event':'EXPLICIT_DEVELOPMENT_START', 'request_digest':run['digest'],
                'program_digest':run['program']['canonical_source_digest'], 'source_pins':deepcopy(run['source_pins']),
                'execution_mode':'IMPLEMENT', 'worker_continuation_policy':POLICY,
                'parent_digest':digest(run['worker_parent']), 'worker_output_contract_digest':digest(run['worker_output_contract'])})
        fleet.save(run)
    elif (run.get('operator_activation', {}).get('event') != 'EXPLICIT_DEVELOPMENT_START'
            or run['operator_activation'].get('request_digest') != run['digest']
            or run['operator_activation'].get('program_digest') != run['program']['canonical_source_digest']
            or run['operator_activation'].get('parent_digest') != digest(run['worker_parent'])):
        raise ConflictError('FLEET_ACTIVATION_CHANGED')
    if time.time() > run['deadline_unix']:
        run.update(state='TIMED_OUT', reason='FLEET_TIME_BUDGET_EXHAUSTED'); o._retire(run)
        return o._result(fleet.save(run))
    if run.get('review_package') and run.get('worker_review_intent'):
        # A known provider-readiness refusal occurs after the LOCAL proposal and
        # checks are durable. A same-program explicit start retries readiness,
        # not those completed phases or a previously admitted SaaS request.
        return begin_review(fleet, run)
    mission = fleet.mission_for(run)
    mission.activate(run['id'], 1, run['program']['canonical_source_digest'], 'EXPLICIT_DEVELOPMENT_START')
    snapshot = mission.snapshot(run['id'])
    attempted = any(a['phase_id'] == 'BIND_CONTEXT' for a in snapshot['attempts'])
    phase = next(p for p in snapshot['phases'] if p['phase_id'] == 'BIND_CONTEXT')
    if attempted and not phase['result']:
        marker = run.get('worker_bound') or {}
        session = o.devices.session((run.get('fleet_session') or {}).get('id')) if marker else None
        if not session or digest(session) != marker.get('session_digest') or marker.get('parent_digest') != digest(run['worker_parent']):
            raise ConflictError('WORKER_CONTINUATION_BIND_READBACK_REQUIRED_NO_REPLAY')
        mission.reconcile_phase(run['id'], 'BIND_CONTEXT', o._passed({'session_id':session['id']}, saved_worker_context_bound=True), 1)
    else:
        mission.run_phase(run['id'], 'BIND_CONTEXT', lambda:_bind(fleet, run), 1)
    # Provider readiness belongs to the later SaaS review. LOCAL can execute
    # without opening or preparing a SaaS session panel.
    run.update(state='WORKER_QUEUED', worker_stage='LOCAL_WORKER', reason=None)
    fleet.save(run); fleet.start_worker(run['id'])
    return o._result(o._load(run['id']))


def begin_review(fleet, run):
    o = fleet.o; o._current(run)
    intent = run.get('worker_review_intent') or {}; package = run.get('review_package') or {}
    instruction = intent.get('instruction')
    if (not enabled(run) or not isinstance(instruction, str)
            or intent.get('instruction_digest') != digest(instruction)
            or intent.get('program_digest') != run['program']['canonical_source_digest']
            or package.get('digest') != digest(package.get('data'))
            or intent.get('package_digest') != package.get('digest')
            or digest(fleet.sequence_calls(run, 'review', instruction, package['data'], REVIEW_SCHEMA)) != intent.get('calls_digest')
            or run.get('sequence') or run.get('fleet_active_transport')):
        raise ConflictError('WORKER_CONTINUATION_REVIEW_IDENTITY_CHANGED')
    if time.time() > run['deadline_unix']:
        run.update(state='TIMED_OUT', reason='FLEET_TIME_BUDGET_EXHAUSTED'); o._retire(run)
        return o._result(fleet.save(run))
    try:
        provider = o.ensure_provider() if o.ensure_provider else {}
    except Exception as error:
        run.update(state='ADMITTED', worker_stage='SAAS_REVIEW_READY', reason='WORKER_REVIEW_PROVIDER_BLOCKED: ' + str(error)[:800])
        return o._result(fleet.save(run))
    o._current(run)
    run['provider'] = provider; run['reason'] = None
    fleet.save(run)
    fleet.begin_sequence(run, 'review', instruction, package['data'], REVIEW_SCHEMA, 'SAAS_REVIEW')
    return o._result(o._load(run['id']))


def resume(fleet, record, run):
    intent = run.get('worker_review_intent') or {}; package = run.get('review_package') or {}; seq = run.get('sequence') or {}
    if not enabled(run) or run.get('state') != 'REVIEW_PENDING' or not intent: return fleet.o._result(record)
    activation = run.get('operator_activation') or {}
    if (activation.get('event') != 'EXPLICIT_DEVELOPMENT_START' or activation.get('request_digest') != run['digest']
            or activation.get('program_digest') != run['program']['canonical_source_digest']
            or activation.get('parent_digest') != digest(run['worker_parent'])
            or intent.get('program_digest') != run['program']['canonical_source_digest']
            or package.get('digest') != digest(package.get('data')) or intent.get('package_digest') != package.get('digest')
            or seq.get('kind') != 'review' or seq.get('phase') != 'SAAS_REVIEW'
            or seq.get('data_digest') != package['digest'] or digest(seq.get('calls')) != intent.get('calls_digest')
            or seq.get('index') != 0 or seq.get('receipts') != []):
        raise ConflictError('WORKER_CONTINUATION_REVIEW_IDENTITY_CHANGED')
    if seq.get('active') or seq.get('admission_pending') or run.get('fleet_active_transport'): return fleet.o._result(record)
    if any(a['phase_id'] == 'SAAS_REVIEW' for a in fleet.mission_for(run).snapshot(run['id'])['attempts']):
        raise ConflictError('WORKER_CONTINUATION_EXACT_REVIEW_READBACK_REQUIRED_NO_REPLAY')
    if time.time() > min(run['deadline_unix'], seq['deadline_unix']):
        run.update(state='TIMED_OUT', reason='FLEET_STAGE_TIME_BUDGET_EXHAUSTED'); fleet.o._retire(run)
        return fleet.o._result(fleet.save(run))
    fleet.o._current(run)
    fleet.mission_for(run).run_phase(run['id'], 'SAAS_REVIEW',
        lambda:(fleet.submit_call(run) or {'state':'WAITING', 'evidence':{'complete':False}, 'result':{'sequence':'review'}}), 1)
    return fleet.o._result(fleet.o._load(run['id']))


def readback(fleet, body):
    if type(body) is not dict or set(body) != READ_FIELDS: raise ValueError('WORKER_READBACK_FIELDS')
    _identity(body['id'])
    if type(body['expected_revision']) is not int or body['expected_revision'] < 1 or not _sha(body['expected_tasks_digest']):
        raise ValueError('WORKER_READBACK_BINDINGS')
    o = fleet.o
    with o.lock:
        record = o._load(body['id']); run = deepcopy(record['payload'])
        if body['expected_revision'] != record['revision'] or body['expected_tasks_digest'] != tasks_digest(run):
            raise ConflictError('WORKER_READBACK_STALE_BINDINGS')
        if run.get('state') not in STOPPED: raise ConflictError('WORKER_READBACK_STOPPED_TASK_REQUIRED')
        o._current(run); _runtime_current(fleet, run)
        from .development_worker_frames import inspect_readback, reconcile_readback
        files = _seed(run); observed = {}
        for key in _order_tasks(run):
            task = run['tasks'][key]
            if task.get('worker_output'):
                projection = _framed_projection(fleet, run, key, files)
                if projection and projection.get('pending'):
                    partial = (task.get('worker_carry') or {}).get('kind') == 'PARTIAL'
                    seeded = seed_carried(fleet, run, key, files) if partial else dict(files)
                    child, order = fleet.child_order(run, task['spec'], seeded)
                    if partial:
                        child['allow_noop_revision'] = True
                        child['worker_carried_final_bytes'] = task['worker_carry']['accepted_final_bytes']
                    value = inspect_readback(fleet, run, key, seeded, child, order)
                    projection = reconcile_readback(fleet, run, key, seeded, value, child, order)
                    observed[key] = {'status':value.get('status'), 'local_invocation':deepcopy(value.get('local_invocation')),
                        'response_sha256':value.get('response_sha256'), 'observed_at':now()}
                    run = deepcopy(o._load(run['id'])['payload'])
                if projection and projection.get('complete'):
                    result = _framed_complete(fleet, run, key, files)
                    for change in result['changes']: files[change['path']] = change['content']
            elif task.get('state') == 'PROPOSED':
                result = revalidate_carried(fleet, run, key, files) if task.get('worker_carry') else _legacy_complete(fleet, run, key, files)
                for change in result['changes']: files[change['path']] = change['content']
        if observed:
            run.setdefault('worker_readbacks', {}).update(observed)
            fleet.save(run)
        return o._result(o._load(run['id']))
