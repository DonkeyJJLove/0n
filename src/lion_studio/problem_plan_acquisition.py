"""A rejected-plan repair must eventually acquire discriminating input.

This is a control prerequisite, not semantic approval. One structural repair
can use existing facts. Rejected successive plans on the same acquired bytes
cannot buy unlimited prose revisions. No name, goal or file type is special.
"""
from .store import digest

POLICY = 'PLAN_REPAIR_MATERIAL_ACQUISITION_V1'


def basis(state):
    from .problem_knowledge import current_source, _merge
    from .problem_kernel import observation_current
    sources = {}; facts = set()
    for row in state.get('observations', []):
        if row.get('epistemic_class') not in {'OBS', 'ANCH'} or not observation_current(state, row): continue
        operation = row.get('operation', {}); result = row.get('result', {})
        capability = operation.get('capability')
        if capability in {'source.read', 'source.search'}:
            if result.get('status') != 'OBSERVED' or not current_source(state, result): continue
            key = digest({k: result[k] for k in ('path', 'sha256', 'artifact_id', 'draft_sha256') if k in result})
            windows = ([result] if capability == 'source.read' else result.get('matches', []))
            for window in windows:
                text = window.get('content')
                # Search windows retain their original range-relative offset.
                if capability == 'source.search':
                    # match_offset + literal prefix is not enough to recover
                    # the line start. Use the exact retained text identity;
                    # repeating a query/window yields the same unit.
                    if type(text) is str: facts.add(digest([key, text]))
                    continue
                start = window.get('start_offset', 0)
                if type(text) is str and type(start) is int and start >= 0:
                    sources[key], _ = _merge(sources.get(key, []), start, start + len(text))
        elif capability not in {'context.read', 'capability.discover', 'verification.discover',
                'decision_contract', 'goal.plan', 'goal.revise', 'goal.inspect'}:
            if result.get('status') not in {'FAILED', 'REJECTED_PROPOSAL'} and row.get('fact_digest'):
                facts.add(row['fact_digest'])
    # Literal operator/owner context is frozen at activation. Reading plan
    # schemas, row descriptions, aliases or our own history adds no new fact.
    inputs={key:value for key,value in (state.get('knowledge_ledger') or {}).get('roots',{}).items()
        if any(value.get('root_ref','')==root or value.get('root_ref','').startswith(root+'/')
            for root in ('/input_context','/reference','/artifacts'))}
    return digest({'context': state.get('context_digest'), 'sources': sources,'literal_inputs':inputs,
                   'facts': sorted(facts), 'artifacts': state.get('artifacts', {})})


def required(state):
    from .problem_generation import enabled
    if not enabled(state): return False
    current = (state.get('goal_agenda') or {}).get('plan_digest')
    reviews = state.get('model_plan_reviews', {})
    if (reviews.get(current) or {}).get('verdict') not in {'REVISE', 'NEEDS_INPUT'}: return False
    from .problem_plan_feedback import needs_source
    if needs_source(state):return True
    acquired = basis(state)
    return len({key for key, review in reviews.items()
        if review.get('verdict') in {'REVISE', 'NEEDS_INPUT'}
        and review.get('repair_acquisition_basis') == acquired}) >= 2
