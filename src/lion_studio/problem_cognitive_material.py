"""Literal material for finite second perspectives, never goal evidence.

No plan prose, receipt identity, provider opinion, clock or failed patch is a
new material input. A fresh observed source range, actual candidate value or
current bound behavioral observation can justify reassessment within the
unchanged program budget. This module selects no operation and invokes none.
"""
from copy import deepcopy
from .store import digest


def basis(state):
    from .problem_worker import source_context_windows
    from .problem_kernel import observation_fact_digest,observation_current
    groups={}
    for unit in source_context_windows(state):
        if unit['end_offset']>unit['start_offset']:
            groups.setdefault((unit['path'],unit['sha256']),[]).append(
                (unit['start_offset'],unit['end_offset']))
    sources=[]
    for (path,pin),ranges in sorted(groups.items()):
        merged=[]
        for lo,hi in sorted(ranges):
            if merged and lo<=merged[-1][1]:merged[-1][1]=max(merged[-1][1],hi)
            else:merged.append([lo,hi])
        sources.append({'path':path,'sha256':pin,'ranges':merged})
    checks=set()
    for observed in state.get('observations',[]):
        operation=observed['operation'];result=observed['result']
        if (operation.get('capability')!='source.check'
                or observed.get('observer')!='deterministic:source.check'
                or observed.get('epistemic_class') not in {'OBS','ANCH'}):continue
        artifact=state.get('artifacts',{}).get(result.get('artifact_id'))
        if artifact is None or result.get('artifact_digest')!=digest(artifact):continue
        behavior=result.get('behavior') or {}
        if (not observation_current(state,observed)
                or observed.get('fact_digest')!=observation_fact_digest(observed)
                or behavior.get('status') not in {'PASS','FAIL'}
                or not behavior.get('cases')):continue
        semantic={key:deepcopy(behavior[key]) for key in
            ('status','cases','baseline_failures','specification','schema','contract','policy',
             'provider_digest','candidate_digest','source_pins_digest','qualification') if key in behavior}
        checks.add(digest({'artifact':digest(artifact),'behavior':semantic}))
    return digest({'sources':sources,'artifacts':state.get('artifacts',{}),'checks':sorted(checks)})
