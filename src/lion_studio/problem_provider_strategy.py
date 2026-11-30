"""Observed per-mission provider experience, never a capability attestation.

The coordinator chooses a bounded worker explicitly. Transport location does
not imply trust, successful semantics, model capacity or source-write scope.
"""
from collections import Counter
from .store import digest
from .communication_hub import SAAS_COMPILED_PROMPT_CHARACTERS

INSTRUCTION=(' Choose source.worker provider and bounded task from provider_strategy and actual inputs. '
    'LOCAL suits explicit small edits/extraction with literal target+reference input; '
    'keep design, ambiguity and failure diagnosis with the coordinator. Supply context_refs for the reference, '
    'not just its filename. Repeated poor delivery needs a changed task/input/provider, not more identical calls. '
    'Latency is measured experience, not quality; approval is opinion, not proof. '
    'A pending or retired transport without an answer does not measure reasoning quality; '
    'prior provider_experience is historical, not current capability.')
LIGHT_INSTRUCTION=(' Supply context_refs for reference bytes; latency is not quality. Worker receives literal construction_contract.')


def view(state):
    rows=[]
    for provider in ('SAAS','LOCAL'):
        calls=[c for c in state.get('calls',[])if c.get('provider')==provider]
        elapsed=[c['duration_seconds']for c in calls if isinstance(c.get('duration_seconds'),(int,float))]
        opinions=[x for x in (state.get('source_workflow')or{}).get('work_assessments',{}).values()
                  if x.get('provider')==provider]
        rows.append({'provider':provider,'calls':len(calls),
            'purposes':dict(Counter(c['purpose']for c in calls)),
            'responses':dict(Counter(c.get('status','UNKNOWN')for c in calls)),
            'rejected_proposals':sum(c.get('proposal_status')in {'REJECTED_PROPOSAL','INVALID_FINAL'}for c in calls),
            'work_opinions':dict(Counter((x.get('value')or{}).get('verdict','UNAVAILABLE')for x in opinions)),
            'mean_response_seconds':round(sum(elapsed)/len(elapsed),2)if elapsed else None})
    return {'providers':rows,'historical_provider_experience':(state.get('context',{}).get('experience')or{}).get('provider_experience'),
        'local_runtime_binding':state.get('local_runtime_binding'),
        'known_provider_refusals':state.get('known_provider_refusals',{}),
        'saas_compiled_character_limit':SAAS_COMPILED_PROMPT_CHARACTERS,
        'capacity_policy':'LOCAL_CONTEXT_NOT_INFERRED_FROM_URL;OWNER_PREFLIGHT_DECIDES',
        'qualification':'OBSERVED_THIS_MISSION_ONLY;MODEL_OPINIONS_ARE_NOT_QUALITY_GROUND_TRUTH;NO_AUTHORITY'}


def compact(state,*,light=False,index_only=False):
    full=view(state)
    if index_only:
        return {'read':'/problem/provider_strategy','delivery':'HISTORY_COUNTS_UNREAD'}
    if light:
        return {'read':'/problem/provider_strategy','columns':['provider','answers','unknown','mean_s'],
            'rows':[[r['provider'],r['responses'].get('COMPLETED',0),
                sum(n for status,n in r['responses'].items() if status in {'OUTCOME_UNKNOWN','IN_PROGRESS','WAITING_TRANSPORT'}),
                r['mean_response_seconds']] for r in full['providers']],
            'qualification':'OBSERVED;NOT_CAPACITY_OR_QUALITY'}
    return {'read':'/problem/provider_strategy','experience_digest':digest(full),
        'columns':['provider','calls','mean_seconds','rejected_proposals','work_opinions'],
        'rows':[[r['provider'],r['calls'],r['mean_response_seconds'],r['rejected_proposals'],r['work_opinions']]
                for r in full['providers']],
        'qualification':'THIS_MISSION;LATENCY_NOT_QUALITY;OPINIONS_NOT_PROOF;CAPACITY_UNKNOWN_UNTIL_PREFLIGHT'}
