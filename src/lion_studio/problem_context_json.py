"""Exact JSON text pages over existing owner values; no additional store."""
from .store import canonical,digest

REPRESENTATION='JSON_TEXT'


def read(state,arguments):
    from .communication_contracts import pointer
    from .problem_context import roots
    if arguments.get('keys'):raise ValueError('PROBLEM_JSON_TEXT_KEYS_CONFLICT')
    # This mode addresses the exact retained value, not the legacy alias
    # that recomposes a context.read page onto its original current root.
    reference=arguments['pointer'];value=pointer(roots(state),reference);pin=digest(value)
    if arguments.get('expected_digest',pin)!=pin:raise ValueError('PROBLEM_JSON_TEXT_ROOT_CHANGED')
    offset=arguments.get('offset',0);limit=arguments.get('limit',1000)
    if (type(offset)is not int or not 0<=offset<=1000000
            or type(limit)is not int or not 1<=limit<=10000):
        raise ValueError('PROBLEM_JSON_TEXT_WINDOW_BOUNDS')
    serialized=canonical(value);text=serialized[offset:offset+limit];end=offset+len(text)
    return {'status':'OBSERVED','value':text,'representation':REPRESENTATION,
        'root_ref':reference,'root_digest':pin,'context_digest':state['context_digest'],
        'cursor':{'offset':offset,'next_offset':end,'total':len(serialized),'complete':end>=len(serialized)},
        'qualification':'EXACT_CANONICAL_JSON_TEXT;FRAGMENTS_ARE_NOT_PARSED_VALUES_OR_PROOF'}
