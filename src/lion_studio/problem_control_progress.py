"""Bounded phase transitions, separate from evidence and goal completion.

A completed critique and a valid correction of its rejected plan are control
work. Reworded opinions, directory reads and duplicate attempts cannot renew
these credits; all global budgets and independent completion gates remain.
"""
from .store import digest


def assessment(state, plan_digest, obstacles):
    assessed=state.setdefault('model_plan_review_control_progress',[])
    if plan_digest not in assessed:
        assessed.append(plan_digest)
        return True
    from .problem_generation import enabled
    if not enabled(state) or not obstacles:return False
    # A changed interpretation of an identical no-change response is not a
    # new phase. Address only the exact work/candidate, not opinion prose,
    # timestamps, call ids or read coverage.
    bound=sorted({digest({key:row.get(key) for key in
        ('work_id','work_digest','candidate_digest')}) for row in obstacles})
    key=digest({'plan_digest':plan_digest,'obstacles':bound})
    seen=state.setdefault('model_plan_obstacle_control_progress',[])
    if key in seen:return False
    seen.append(key)
    return True


def revision(state, result):
    from .problem_generation import enabled
    if not enabled(state) or result.get('status')!='PLAN_REVISED':return False
    agenda=state.get('goal_agenda') or {}
    history=agenda.get('revision_history') or []
    if (not history or result.get('plan_digest')!=agenda.get('plan_digest')
            or result.get('revision')!=agenda.get('revision')):return False
    prior=history[-1].get('prior_plan_digest')
    opinion=state.get('model_plan_reviews',{}).get(prior) or {}
    if (not prior or prior==agenda.get('plan_digest') or opinion.get('plan_digest')!=prior
            or opinion.get('verdict') not in {'REVISE','NEEDS_INPUT'}
            or opinion.get('epistemic_class')!='INFER'
            or opinion.get('authority_effect')!='NONE'
            or opinion.get('execution_effect')!='NONE'):return False
    seen=state.setdefault('model_plan_repair_control_progress',[])
    if prior in seen:return False
    seen.append(prior)
    return True
