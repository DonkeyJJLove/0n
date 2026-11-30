"""Measured role admission. Projection changes no selected source, goal or schema.

All attempts precede the one possible inference. Uncertain provider outcomes
never enter this controller. Audit metadata stays with the owner receipt.
"""
from copy import deepcopy
import json
from .store import digest
from .local_model_capacity import (capacity_budget,adaptive_capacity_budget,LocalContextCapacityError)

POLICY='MEASURED_ROLE_CONTEXT_V1'
FLOORS={'TIGER_NEXT_ACTION_V4':1024,'TIGER_NEXT_ACTION_V5':1024,
    'TIGER_PLAN_REVIEW_V1':1024,'TIGER_PLAN_REPAIR_V1':1536,'TIGER_PLAN_REPAIR_V2':1536,
    'TIGER_REVIEW_V1':1024,'TIGER_WORK_REVIEW_V1':1024,
    'SOURCE_WORKER_V4':2048,'SOURCE_WORKER_V5':2048,'SOURCE_WORKER_V6':2048,'SOURCE_WORKER_V7':2048}
INTAKE_INSTRUCTION=(
    'JSON {focus,reason,operation:{capability,arguments,role}}; one shown interface for FULL goal and criteria. '
    'Operator goal requests work; derive edits from it, never require an operator-written patch. '
    'Read selected code before design; indexes are not coverage. read/search FILE; discover DIRECTORY. '
    'Read indexed construction rules. goal.plan declares FUTURE source/data groups: source=changed/new files, '
    'data=requested non-file outputs. work.description: mechanism, producer/consumer and preserved behavior. '
    'evidence: observable candidate outcomes BEFORE host review/publication/readback. '
    'Group cooperating files if ownership is unresolved. No fabricated facts, completion, proof or authority.')



def role_projection(source,profile):
    """A bounded view of automatic metadata, never truncation of a read page."""
    from .cognitive_prompt import cognitive_prompt,prompt_data
    from ._vendor.lion_canonical.canonical_run import parse_canonical_run
    try:
        ast=parse_canonical_run(source);data=prompt_data(source)
        address=json.loads(ast.global_annotations['CONTEXT'][0])
        instruction=json.loads(ast.global_annotations['COGNITIVE_TASK'][0])
        goal=json.loads(ast.globals['PRIMARY_GOAL'][0])
    except (ValueError,KeyError,TypeError,AttributeError):return None
    if address.get('provider')!='LOCAL' or type(data)is not dict:return None
    value=deepcopy(data);removed={};instruction_policy='LITERAL_ROLE_INSTRUCTION'
    # Only the trusted intake role is reworded, with a named instruction policy.
    # Goal, frozen criteria and all user/operator data remain literal.
    intake=(profile in {'TIGER_NEXT_ACTION_V4','TIGER_NEXT_ACTION_V5'}
        and value.get('intake_navigation_policy')=='SCOPED_INTAKE_NAVIGATION_V1')
    if intake:
        instruction=INTAKE_INSTRUCTION
        if 'reconnaissance' in value:instruction+=' Compare acquired facts with the whole goal; preserve unknowns. Plan when future outcomes can be specified, otherwise acquire discriminating input.'
        instruction_policy='INTAKE_SEMANTIC_INSTRUCTION_V1'
        for key in ('intake_navigation_policy','intake_catalog_delivery','decision_protocol','generation_binding'):
            if key in value:removed[key]=value.pop(key)
        registration=value.get('capability_registration')
        if type(registration)is dict and type(value.get('interfaces'))is dict:
            removed['capability_registration']=value.pop('capability_registration')
            value['role_admission']='ONLY_SHOWN_INTERFACES;REGISTRATION_IS_NOT_AUTHORITY'
        context=value.get('input_context')
        if type(context)is dict and context.get('read')=='/input_context':
            policy=context.get('construction_contract')
            if (type(policy)is dict and policy.get('read')=='/input_context/construction_contract'
                    and 'INDEX_ONLY' in str(policy.get('delivery',''))):
                removed['input_context.construction_contract.index_metadata']=deepcopy(policy)
                policy.pop('digest',None)  # retained in owner/projection receipt, source pin stays literal
                policy['delivery']='UNREAD_POLICY;READ_BEFORE_DESIGN'
            selected=context.get('selected_subject')
            if type(selected)is dict:
                removed['input_context.selected_subject']=deepcopy(selected)
                context['selected_subject']={k:deepcopy(selected[k])for k in
                    ('identity','name','kind','function','boundary')if k in selected}
                context['selected_subject']['details_read']='/input_context/subject/core'
                context['selected_subject']['delivery']='CORE_PREVIEW;OTHER_FIELDS_UNREAD'
            binding=value.get('subject_binding')or{}
            if type(binding.get('ref'))is dict and context.get('selection')==binding['ref']:
                removed['input_context.selection']=context.pop('selection')
                context['selection_ref']='SAME_LITERAL_AT_DATA.subject_binding.ref'
    delivery=value.get('latest_tool_result')
    if type(delivery)is dict and delivery.get('capability')in {'source.read','source.search'}:
        # The exact owner read already contains the observation identity.
        # Keep the source SHA/range and code literal; duplicate wrapper hashes
        # remain in the original archived call and this projection's receipt.
        if type(delivery.get('read'))is str:
            for key in ('observation_ref','result_digest','qualification'):
                if key in delivery:removed['latest_tool_result.'+key]=delivery.pop(key)
            delivery['metadata_delivery']='OWNER_AT_read;SOURCE_CONTENT_LITERAL'
        result=delivery.get('result')
        nav=result.get('source_navigation')if type(result)is dict else None
        if type(nav)is dict and type(nav.get('read'))is str:
            removed['latest_tool_result.result.source_navigation']=deepcopy(nav)
            result['source_navigation']={'read':nav['read'],'delivery':'INDEX_ONLY;NOT_SOURCE_COVERAGE'}
    binding=value.get('subject_binding')
    if type(binding)is dict and type(binding.get('read'))is str:
        for key in ('materialization_digest','selection_digest'):
            if key in binding:removed['subject_binding.'+key]=binding.pop(key)
        # Both artifact refs (component and definition), revisions, origin and
        # their identity digests survive. Only whole-envelope audit pins move.
    if not removed and instruction_policy=='LITERAL_ROLE_INSTRUCTION':return None
    message,_=cognitive_prompt(instruction,value,mission_id=ast.globals['MISSION_ID'][0],
        call_id=address['call_id'],provider='LOCAL',recipient_kind=address['recipient_kind'],
        recipient_id=address['recipient_id'],scope=address.get('scope'),operator_goal=goal)
    if len(message.encode())>=len(source.encode()):return None
    return {'message':message,'receipt':{'policy':POLICY,'instruction_policy':instruction_policy,
        'original_source_digest':digest(source),'projected_source_digest':digest(message),
        'original_instruction_digest':digest(json.loads(ast.global_annotations['COGNITIVE_TASK'][0])),
        'projected_instruction_digest':digest(instruction),'metadata_digest':digest(removed),
        'indexed_fields':sorted(removed),'qualification':'LITERAL_GOAL_CRITERIA_OPERATOR_DATA_AND_SELECTED_SOURCE;SAME_TRUSTED_GRAMMAR;NO_AUTHORITY'}}


def minimum_output(profile,source):
    floor=FLOORS.get(profile,512)
    if profile in {'TIGER_NEXT_ACTION_V4','TIGER_NEXT_ACTION_V5'}:
        from .cognitive_prompt import prompt_data
        try:value=prompt_data(source)
        except (ValueError,KeyError,TypeError):return floor
        # A simple typed tool decision is not a construction/planning role.
        # Keep the legacy reserve for these small non-generative decisions.
        if type(value)is dict and not any(key in value for key in
                ('intake_navigation_policy','initial_plan_binding','generation_binding',
                 'reference_policy','work_focus','host_protocol')):
            return 512
    return floor


def admit(listing,model,messages,requested,request,*,profile,effort,response_format):
    """Finite, measured original/control/role views, then one generation or none."""
    attempts=[];views=[];current=deepcopy(messages)
    original=current[-1]['content'];floor=min(requested,minimum_output(profile,original));last_error=None
    for stage in ('ORIGINAL','GRAMMAR_CONTROL','ROLE_CONTEXT'):
        if stage!='ORIGINAL':
            if stage=='GRAMMAR_CONTROL':
                if profile not in {'TIGER_NEXT_ACTION_V4','TIGER_NEXT_ACTION_V5'}:continue
                from .problem_prompt_view import local_generation_projection
                projection=local_generation_projection(current[-1]['content'],response_format['json_schema']['schema'])
            else:projection=role_projection(current[-1]['content'],profile)
            if not projection:continue
            current[-1]={**current[-1],'content':projection['message']};views.append(projection['receipt'])
        try:
            if effort=='adaptive':
                tokens,capacity,selected_effort=adaptive_capacity_budget(listing,model,current,requested,request,
                    response_format=response_format,minimum_output=floor)
            else:
                tokens,capacity=capacity_budget(listing,model,current,requested,request,
                    reasoning_effort=effort,response_format=response_format,minimum_output=floor)
                selected_effort=effort
            attempts.append({'stage':stage,**capacity})
            capacity={**capacity,'role_capacity_policy':POLICY,'minimum_output_tokens':floor,
                'attempts':attempts,'projections':views,'original_source_digest':digest(original),
                'delivered_source_digest':digest(current[-1]['content'])}
            # Preserve the existing receipt field for archived UI/API clients.
            # The complete ordered measurements and later views remain above.
            if views and views[0].get('policy')=='GRAMMAR_CONTROL_VIEW_V1':
                capacity['input_projection']={**views[0],
                    'original_measurement_refusal':str(LocalContextCapacityError(attempts[0]))}
            return tokens,capacity,selected_effort,current
        except LocalContextCapacityError as exc:
            last_error=exc;attempts.append({'stage':stage,**exc.local_capacity})
    receipt={**last_error.local_capacity,'role_capacity_policy':POLICY,'profile':profile,
        'minimum_output_tokens':floor,'attempts':attempts,'projections':views,
        'original_source_digest':digest(original),'last_source_digest':digest(current[-1]['content'])}
    raise LocalContextCapacityError(receipt)
