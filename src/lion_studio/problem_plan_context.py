"""Current repair input before an automatic copy of the rejected plan.

Existing agenda/call/context owners retain meanings and bindings. This pure
view never approves a plan, executes, retries or chooses an operation.
"""
from copy import deepcopy

POLICY='PLAN_REPAIR_INPUT_WORKSPACE_V1'
INSTRUCTION=(
    'ROOT repair_port OR read/source_read/source_search. FULL goal/criteria/assessment. '
    '@delivery/@read_root/@following are bound context.read addresses. '
    'Read actual owners in the source root; selected_sources is not a read whitelist. '
    'Indexed rows/repair grammar UNREAD; read needed fields before amendment. ROOT reason<=400 is revisable INFER. '
    'DATA/REPORT=IMPLEMENTATION without paths, never kind DATA. '
    'Use next_read exactly; limits count text characters, list items or object fields. Omit unknown line bounds. '
    'Candidate tests precede review/publication; no authority.')

def enabled(state):
    from .problem_generation import enabled as generation
    return (generation(state) and state.get('delivery_mode')=='SOURCE_CHANGE'
        and state.get('context',{}).get('plan_repair_context_policy')==POLICY)

def lookup(state, *, index_only=False):
    if not enabled(state):return None
    from .problem_component_context import pointer,SCHEMA
    index=state.get('context',{}).get('ui_component_index')or{}
    if index.get('schema')!=SCHEMA:return None
    value=pointer(state);nearby=index.get('nearby')
    if index_only:
        value.pop('nearby_names',None);value.pop('qualification',None)
        value['delivery']='DECLARATIONS_UNREAD_AT_READ;ACTUAL_SOURCE_UNREAD'
        return value
    if type(nearby)is str and len(nearby)<=1200:
        value['nearby_names']=nearby
        value['qualification']='OWNER_NAMES_LITERAL;ACTUAL_SOURCE_UNREAD'
    return value

def allocate_background(state, supplied):
    """Reserve current read capacity before repeating automatic declarations.

    Only the exact frozen declaration projection qualifies. Operator text,
    current assessment and explicitly selected source/context stay literal.
    The renderer recognizes this owner index instead of re-inflating it.
    """
    value=deepcopy(supplied)
    if not enabled(state)or value.get('repair_input_context')!=POLICY:return value
    from .store import canonical
    shown=value.get('ui_component_lookup');owned=lookup(state)
    if (shown is not None and owned is not None
            and canonical(shown)not in{canonical(owned),canonical(lookup(state,index_only=True))}):
        return value
    if owned is not None and canonical(shown)==canonical(owned):
        value['ui_component_lookup']=lookup(state,index_only=True)
    from .problem_plan_revision import COMPACT_REPAIR_PORT,PORT_READ
    if value.get('repair_port')==COMPACT_REPAIR_PORT:
        value['repair_port']={'read':PORT_READ+'/compact_schema','delivery':'AMENDMENT_GRAMMAR_UNREAD'}
    return value

def read_binding(state):
    """An immutable owner-address frame, never an inferred file or edit scope."""
    if not enabled(state):return None
    from .problem_prompt_view import selected_delivery
    from .store import digest
    delivery=selected_delivery(state)
    if not delivery:return None
    root=delivery.get('read')
    if type(root)is not str or not root.startswith('/observations/'):return None
    refs={'@delivery':root};result=delivery.get('result')or{}
    if type(result.get('root_ref'))is str and result['root_ref'].startswith('/'):
        refs['@read_root']=result['root_ref']
    following=delivery.get('following_read')or{}
    if type(following.get('pointer'))is str and following['pointer'].startswith('/'):
        refs['@following']=following['pointer']
    return {'policy':POLICY,'problem_id':state['id'],'context_digest':state['context_digest'],
        'request_digest':state.get('request_digest'),'source_root_binding':state.get('source_root_binding'),
        'goal_digest':digest(state['goal']),'criteria_digest':digest(state.get('criteria',[])),
        'plan_digest':(state.get('goal_agenda')or{}).get('plan_digest'),
        'source_pins_digest':digest(state.get('source_pins',{})),
        'delivery_digest':delivery.get('result_digest'),'refs':refs,'authority_effect':'NONE'}

def current_read_binding(state, supplied):
    from .store import digest
    if supplied.get('repair_input_context')!=POLICY:return None
    bound=read_binding(state)
    if bound is None or supplied.get('repair_read_binding_digest')!=digest(bound):return None
    return bound

def read_view(state, supplied):
    value=deepcopy(supplied);bound=read_binding(state)
    if not bound:return value
    from .store import digest
    delivery=value.get('latest_tool_result')
    if (type(delivery)is not dict or delivery.get('read')!=bound['refs']['@delivery']
            or delivery.get('result_digest')!=bound['delivery_digest']):return value
    value['repair_read_binding_digest']=digest(bound)
    delivery['read']='@delivery'
    if '@read_root'in bound['refs']and delivery.get('result',{}).get('root_ref')==bound['refs']['@read_root']:
        delivery['result']['root_ref']='@read_root'
    return value

def read_notes(state,binding):
    """Retained public decision notes on the same goal, plan and assessment.

    Notes are revisable INFER, not acquired facts or acceptance evidence.
    Their count is bounded by the existing mission call budget; each note
    already passed the 400-character read port. Only a reference/count is
    added to the prompt, while the normal context reader pages this owner.
    """
    from .store import digest
    notes=[]
    for call in state.get('calls',[]):
        receipt=call.get('plan_revision_compilation') or {}
        previous=call.get('plan_revision_contract') or {}
        note=receipt.get('read_inference')
        if (call.get('purpose')=='PLAN_REPAIR' and call.get('status')=='COMPLETED'
                and previous.get('plan_digest')==binding['plan_digest']
                and previous.get('goal_digest')==digest(state['goal'])
                and previous.get('criteria_digest')==digest(state.get('criteria',[]))
                and previous.get('assessment_digest')==binding['assessment_digest']
                and previous.get('read_memory_policy')==POLICY
                and receipt.get('binding_digest')==previous.get('binding_digest')
                and type(note)is str and 1<=len(note)<=400):
            notes.append({'call_id':call['id'],'text':note,'epistemic_class':'INFER'})
    return notes

def packet(state,supplied,binding):
    value=deepcopy(supplied)
    if not enabled(state):return value
    value['repair_input_context']=POLICY
    review=(state.get('model_plan_reviews')or{}).get(binding['plan_digest'])or{}
    value['previous_assessment']={k:deepcopy(review[k])for k in ('verdict','assessment')if k in review}
    if value.get('latest_tool_result'):
        value['plan']={'read':'/problem/goal_agenda/obligations',
            'delivery':'PLAN_ROWS_UNREAD;READ_BEFORE_AMENDING'}
    if value.get('required_result')=='SOURCE_CHANGES needs IMPLEMENTATION with nonempty paths. Owner unknown: read/source_read/source_search BEFORE amending. SOURCE is input, not the requested result.':
        value['required_result']='SOURCE_CHANGES: IMPLEMENTATION.paths builds; SOURCE reads input; unknown owner: read/search.'
    contract=value.get('input_context',{}).get('construction_contract')
    if type(contract)is dict and contract.get('read')=='/input_context/construction_contract':
        from .store import digest
        owned=state.get('context',{}).get('construction_contract')
        if contract.get('digest')==digest(owned):
            value['input_context']['construction_contract']={'read':contract['read'],'delivery':'RULES_UNREAD'}
    from .problem_plan_revision import COMPACT_REPAIR_PORT
    value['repair_port']=COMPACT_REPAIR_PORT
    value['input_reads']=('read:{pointer*,offset?,limit?<=10000,keys?,representation?:VALUE|JSON_TEXT,expected_digest?};'
        'source_read:{path*,start_line?,end_line?,offset?,limit?<=4000};source_search:{path*,needle*,offset?}. '
        'Limits=text characters/list items/object fields; lines=1-based existing. Optional ROOT reason:string[1,400]=INFER.')
    if binding.get('input_acquisition'):value.pop('repair_port',None)
    notes=read_notes(state,binding)
    if notes:
        value['prior_read_inference']={'text':notes[-1]['text'],
            'history_read':'/problem/plan_revision_port/read_notes','count':len(notes),
            'qualification':'MODEL_INFER_REASSESS;NOT_PROOF'}
    return read_view(state,value)
