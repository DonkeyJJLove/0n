"""Finite larger inputs for the opt-in problem engine; token admission stays real.

Legacy model clients retain their existing transport ceiling. A named problem
profile permits more literal input, never more operations or write authority.
"""
from .development_input_limits import LOCAL_MODEL_TRANSPORT_CHARACTERS

LOCAL_PROMPT_CHARACTERS=60000
LOCAL_SOURCE_PAGE_CHARACTERS=8000
_LOCAL_PROFILES=frozenset({'TIGER_NEXT_ACTION_V4','TIGER_NEXT_ACTION_V5',
    'TIGER_PLAN_REVIEW_V1','TIGER_PLAN_REPAIR_V2','TIGER_REVIEW_V1',
    'TIGER_WORK_REVIEW_V1','SOURCE_WORKER_V4','SOURCE_WORKER_V5','SOURCE_WORKER_V6','SOURCE_WORKER_V7'})


def local_prompt_limit(state):
    from .problem_generation import enabled
    return LOCAL_PROMPT_CHARACTERS if enabled(state) else LOCAL_MODEL_TRANSPORT_CHARACTERS


def transport_limit(profile):
    return LOCAL_PROMPT_CHARACTERS if type(profile) is str and profile in _LOCAL_PROFILES else LOCAL_MODEL_TRANSPORT_CHARACTERS

