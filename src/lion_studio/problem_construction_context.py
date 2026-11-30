"""A bounded construction workspace over the existing mission owner.

Only generated intake addresses are factored. Code, goal, predicates, subject
versions and operator annotations stay literal. The latest accepted reasoning
is carried as revisable INFER, never converted into source facts or authority.
This module has no store, scheduler, provider, execution or source-write path.
"""
from copy import deepcopy

from .store import canonical, digest

POLICY = 'BOUND_CONSTRUCTION_READ_CONTEXT_V1'
INSTRUCTION = (
    'decision_port JSON; omit *. FULL goal/criteria. @delivery/@read_root/@following/@components: '
    'copy literally in context.read. Prior INFER revisable, not proof. Search structural owners; '
    'read one concrete unknown. A tail is optional if it cannot affect the work. '
    'Plan source changes and post-change falsifiers; preserve other behavior. '
    'goal.plan GROUP schema: /problem/initial_plan_port/schema; other schemas: '
    '/problem/catalog/<capability>/input_schema. Indexes UNREAD; no authority from plans.')


def binding(state):
    from .problem_generation import enabled
    from .problem_agenda import view
    from .problem_reconnaissance import latest_delivery
    if (not enabled(state) or state.get('context', {}).get('construction_context_policy') != POLICY
            or not view(state)['planning_required']):
        return None
    delivery = latest_delivery(state)
    if not delivery:
        return None
    refs = {'@delivery': delivery['read']}
    result = delivery.get('result', {})
    if delivery['capability'] == 'context.read':
        root = result.get('root_ref')
        if type(root) is str and root.startswith('/'):
            refs['@read_root'] = root
    following = delivery.get('following_read')
    if type(following) is dict and type(following.get('pointer')) is str:
        refs['@following'] = following['pointer']
    from .problem_component_context import SCHEMA
    if (state.get('context', {}).get('ui_component_index') or {}).get('schema') == SCHEMA:
        refs['@components'] = '/input_context/ui_component_index/components'
    return {'policy': POLICY, 'problem_id': state['id'],
        'source_root_binding': state.get('source_root_binding'),
        'request_digest': state.get('request_digest'), 'context_digest': state['context_digest'],
        'goal_digest': digest(state['goal']), 'criteria_digest': digest(state['criteria']),
        'source_pins_digest': digest(state.get('source_pins', {})),
        'delivery_digest': delivery['result_digest'], 'refs': refs, 'authority_effect': 'NONE'}


def current_binding(state, packet):
    """Validate a generated carrier before reading or shortening its addresses."""
    if packet.get('reference_policy') != POLICY:
        return None
    value = binding(state)
    if value is None or packet.get('reference_binding_digest') != digest(value):
        return None
    return value


def packet(state, supplied):
    """Use exact aliases and a literal previous conclusion on small intake roles."""
    value = deepcopy(supplied)
    bound = binding(state)
    if not bound:
        return value
    delivery = value.get('latest_tool_result')
    if (type(delivery) is not dict or delivery.get('read') != bound['refs']['@delivery']
            or delivery.get('result_digest') != bound['delivery_digest']):
        return value
    # The existing literal-delivery verifier checks source/currentness and
    # selection equality. Never modify the selected value or source bytes here.
    value['reference_policy'] = POLICY
    value['reference_binding_digest'] = digest(bound)
    from .problem_cognitive_workspace import _literal_source_delivery
    _literal_source_delivery(state, value)
    delivery = value['latest_tool_result']
    delivery['read'] = '@delivery'
    result = delivery.get('result', {})
    if result.get('root_ref') == bound['refs'].get('@read_root'):
        result['root_ref'] = '@read_root'
    following = delivery.get('following_read')
    if type(following) is dict and following.get('pointer') == bound['refs'].get('@following'):
        following['pointer'] = '@following'
    # Concise signatures describe the same owner ports, not executable schemas.
    # The full contracts remain available through the catalog/context owner.
    ports = value.get('interfaces', {})
    signatures = {
        'source.read': 'path*:relative FILE;limit*:1..10000 CHARACTERS;omit unknown line bounds (owner bounds to EOF/100 lines);start_line?:int>=1;end_line?:existing int>=start;offset?:int>=0 RELATIVE_TO_SELECTED_LINES;refresh?:bool;copy matches[].read',
        'source.search': 'path*:relative FILE;needle*:literal string[1,200];offset?:0..10000000;artifact_id?:string[1,100]',
        'context.read': 'pointer*:string[1,1000];offset?:0..1000000;limit?:0..10000;keys?:bool;representation?:VALUE|JSON_TEXT;expected_digest?:sha256',
    }
    for name, signature in signatures.items():
        if name in ports and len(canonical(ports[name])) > len(canonical(signature)):
            ports[name] = signature
    for index in range(len(state.get('briefs', [])) - 1, -1, -1):
        row = state['briefs'][index]
        reason = row.get('value', {}).get('reason')
        if ('rejected' not in row and type(reason) is str and reason.strip()
                and len(reason) <= 1200):
            value['prior_model_inference'] = {'read': '/problem/briefs/' + str(index) + '/value',
                'shown': {'reason': reason}, 'delivery': 'LITERAL_PREVIOUS_CONCLUSION;INFER_REASSESS;NOT_PROOF'}
            break
    return value


def lower(state, call, brief):
    """Resolve only a typed context pointer from this exact admitted frame."""
    from .cognitive_prompt import prompt_data
    from .problem_generation import pointer_reference
    bound = call.get('operation_reference_binding')
    data = prompt_data(call['prompt'])
    if type(bound) is not dict or bound != current_binding(state, data):
        raise ValueError('PROBLEM_CONSTRUCTION_READ_BINDING_CHANGED')
    result = deepcopy(brief)
    operation = result['operation']
    args = operation['arguments']
    if operation['capability'] == 'context.read' and 'pointer' in args:
        args['pointer'] = pointer_reference(args['pointer'], bound['refs'])
    # An alias cannot become an artifact ID, file path, source range or plan.
    # Ordinary argument and role validation still runs after this pure lowering.
    return result, {'policy': POLICY, 'binding_digest': digest(bound),
        'raw_decision_digest': digest(brief), 'canonical_decision_digest': digest(result),
        'authority_effect': 'NONE', 'qualification': 'EXACT_READ_POINTER_ONLY;NO_OPERATION_EXECUTED'}
