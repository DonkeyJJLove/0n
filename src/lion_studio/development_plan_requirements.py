"""Phase-specific plan obligations. This module grants no source-write authority.

Inputs block planning, outputs describe the candidate, verification gates its
acceptance. Free text never selects an executor or proves a predicate.
"""
from copy import deepcopy
from .store import ConflictError, digest

POLICY = 'STAGED_PLAN_REQUIREMENTS_V1'


def split_needs(run, plan, needs):
    blockers, outputs, verification, available = [], [], [], []
    from .development_plan_format import PLAN_CODEC_POLICY,plan_codec_contract
    from .development_source_resolution import enabled
    typed_inputs=(run.get('plan_codec_policy')==PLAN_CODEC_POLICY
        and run.get('plan_codec_contract')==plan_codec_contract()) or enabled(run)
    paths = {p['path'] for p in run['source_pins']}
    for need in needs:
        if typed_inputs and plan.get('worker_tasks'):
            from .development_source_resolution import resolve_pinned_input
            proof = resolve_pinned_input(run, plan, need)
            if proof is not None:
                available.append({'need_id':need['need_id'], 'requirement':deepcopy(need), 'proof':proof})
                continue
        if typed_inputs and plan.get('worker_tasks'):
            from .development_capabilities import resolve_named_input
            proof=resolve_named_input(run,plan,need)
            if proof is not None:
                available.append({'need_id':need['need_id'],'requirement':deepcopy(need),'proof':proof})
                continue
        from .development_capability_phases import verification_role
        if (need['kind'] == 'VERIFICATION' or verification_role(run,plan,need)) and plan.get('worker_tasks'):
            verification.append(deepcopy(need))
        elif need['kind'] == 'OUTPUT_ARTIFACT' and plan.get('worker_tasks'):
            # A new file still needs an executor. An unspecified destination is
            # retained as a proposal, never guessed from the reason or routed.
            if need.get('path') and need['path'] not in paths:
                blockers.append(deepcopy(need))
            else:
                outputs.append(deepcopy(need))
        else:
            blockers.append(deepcopy(need))
    run['plan_requirements'] = {'policy': POLICY, 'plan_digest': digest(plan),
        'before_worker': deepcopy(blockers), 'planned_outputs': outputs,
        'before_apply': verification, 'authority_effect': 'NONE',
        'qualification': 'PROPOSED_OUTPUTS_AND_PREDICATES;NOT_EXECUTION_OR_VERIFICATION_EVIDENCE'}
    if typed_inputs:run['plan_requirements']['available_inputs']=available
    return blockers


def bind_verifier(run, plan):
    if run.get('plan_requirements_policy') != POLICY:
        return
    from .development_verification import POLICY as BINDINGS, bind
    if run.get('verification_binding_policy') == BINDINGS:
        bind(run, plan)
        return
    selected = plan.get('verification_profile')
    run.pop('selected_behavior_contract', None)
    if selected is None:
        return
    from .development_behavior import CONTRACT
    allowed = run.get('planning_data', {}).get('available_behavior_contracts', [])
    matches = [c for c in allowed if c.get('policy') == selected and c == CONTRACT]
    if len(matches) != 1:
        raise ValueError('FLEET_VERIFICATION_PROFILE_UNAVAILABLE: ' + selected)
    path = matches[0]['path']
    if path not in {p for t in plan['worker_tasks'] for p in t['order']['source_refs']}:
        raise ValueError('FLEET_VERIFICATION_PROFILE_OUTSIDE_TASK_SCOPE')
    run['selected_behavior_contract'] = deepcopy(matches[0])


def verification_evidence(run, behavior):
    from .development_verification import POLICY as BINDINGS, evidence
    if run.get('verification_binding_policy') == BINDINGS:
        return evidence(run, behavior)
    requirements = run.get('plan_requirements') or {}
    rows = []
    selected = run.get('selected_behavior_contract') or run.get('planning_data', {}).get('trusted_behavior_contract') or {}
    for need in requirements.get('before_apply', []):
        status = 'UNAVAILABLE'
        # Only a named, selected, actually evaluated contract is an execution
        # witness. A general predicate or a model's PASS cannot stand in for it.
        if (need.get('capability') == selected.get('policy') and selected
                and behavior.get('policy') == selected['policy']
                and need.get('path', selected['path']) == selected['path']):
            status = behavior['status']
        rows.append({'need_id': need['need_id'], 'requirement': deepcopy(need),
            'status': status, 'evidence_digest': digest(behavior) if status in {'PASS', 'FAIL'} else None})
    return {'policy': POLICY, 'plan_digest': requirements.get('plan_digest'),
        'candidate_digest': digest(run.get('candidate_changes', [])), 'obligations': rows,
        'unresolved': [r['need_id'] for r in rows if r['status'] != 'PASS'],
        'qualification': 'NAMED_CONTRACT_CASES_ONLY;REVIEW_MUST_ALSO_CHECK_PREDICATE_SCOPE'}


def require_verification(run, behavior):
    if run.get('plan_requirements_policy') != POLICY:
        return
    plan = run.get('result') or {}
    requirements = run.get('plan_requirements') or {}
    if requirements.get('plan_digest') != digest(plan):
        raise ConflictError('FLEET_PLAN_REQUIREMENTS_CHANGED')
    # Recompute from the archived plan, including the absence of obligations.
    from .development_coordination import normalize_needs
    check = deepcopy(run)
    split_needs(check, plan, normalize_needs(plan.get('needs', []), run))
    bind_verifier(check, plan)
    if (check['plan_requirements'] != requirements
            or check.get('selected_behavior_contract') != run.get('selected_behavior_contract')
            or check.get('verification_bindings') != run.get('verification_bindings')):
        raise ConflictError('FLEET_PLAN_REQUIREMENTS_CHANGED')
    actual = verification_evidence(run, behavior)
    saved = run.get('review_package', {}).get('data', {}).get('plan_verification')
    if actual != saved or actual['unresolved']:
        raise ConflictError('FLEET_PLAN_VERIFICATION_REQUIRED')


def waiting_verification(run, review, evidence, behavior):
    """No new inference repairs the absence of a registered verifier."""
    from .development_verification import POLICY as BINDINGS
    if run.get('verification_binding_policy') == BINDINGS and (
            behavior.get('status') == 'FAIL' or any(
                row['status'] == 'FAIL' for row in evidence['obligations'])):
        return {}
    missing = [r['requirement'] for r in evidence['obligations']
               if r['status'] not in {'PASS', 'FAIL'}]
    if not missing and review['verdict'] != 'NEEDS_EVIDENCE' and behavior.get('status') != 'UNAVAILABLE':
        return {}
    from .development_coordination import classify_plan_needs
    raw = [{k: v for k, v in n.items() if k != 'need_id'} for n in missing]
    if not raw:
        reason = '; '.join(review.get('unverified') or behavior.get('findings') or [review['summary']])[:1200]
        raw = [{'kind': 'VERIFICATION', 'reason': reason, 'predicate': reason}]
    # The no-task projection makes these genuine blocking requirements; it
    # must not replace the candidate's archived plan obligations.
    projection = deepcopy(run)
    result = classify_plan_needs(projection, {'worker_tasks': [], 'needs': raw, 'unknowns': []})
    result.update(worker_stage='VERIFICATION_WAIT',
        reason='FLEET_VERIFICATION_REQUIRED: kandydat i recenzja zachowane; potrzebny wskazany dowód, nie ponowne źródła.')
    return result
