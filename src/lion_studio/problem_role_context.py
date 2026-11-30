"""Index duplicate owner documentation, preserving literal operator input.

The indexed contract remains at the existing context.read address. This is
not a source attachment, a summary of code, an authority grant or proof.
"""
from copy import deepcopy
from .store import digest


def indexed_owner_context(context):
    value = deepcopy(context)
    contract = value.get('construction_contract')
    if isinstance(contract, dict) and contract.get('source_pin'):
        value['construction_contract'] = {
            'read': '/input_context/construction_contract',
            'digest': digest(contract),
            'source_pin': deepcopy(contract['source_pin']),
            'delivery': 'UNREAD_OWNER_DOCUMENTATION;READ_BEFORE_RELYING_ON_RULES_OR_MODULES'}
    return value


def planned_source_basis(state):
    """Separate future model paths from already observed source addresses."""
    from .problem_agenda import known_source_paths
    known = set(known_source_paths(state))
    paths = sorted({path for row in (state.get('goal_agenda') or {}).get('obligations', [])
                    for path in row.get('paths', [])})
    return {'columns':['path','known_address','content_acquired'],
            'rows':[[path,path in known,bool(state.get('source_pins', {}).get(path))] for path in paths],
            'qualification':'PLAN_DECLARATION_IS_NOT_SOURCE_EVIDENCE;FALSE_MEANS_UNOBSERVED_NOT_MISSING'}
