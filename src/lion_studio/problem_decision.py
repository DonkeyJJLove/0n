"""A small typed model decision, without manufactured reasoning fields.

The model selects an operation. The existing kernel still owns the finite
cursor, argument validation, repetition, scope and settlement. Optional Tiger
annotations remain model hypotheses, never evidence or effect authority.
"""
from copy import deepcopy
import json

from .communication_contracts import validate

POLICY='BOUNDED_OPERATION_DECISION_V1'
INSTRUCTION=(
    'Return JSON {focus,reason,operation:{capability,arguments,role}}. '
    'One allowed action for FULL goal; short reason. '
    'Optional hypothesis/counter_hypothesis/falsifier are model annotations. ')
SYSTEM=(
    'Select one typed operation for the complete operator goal. Return the JSON requested by LPCL, '
    'with a short reason, literal focus and exact operation arguments. No general essay or source patch in reasoning. '
    'Use source.worker for code. problem.defer reports a concrete unresolved boundary, '
    'never a patch or implementation instructions disguised as missing input. Read available sources first. '
    'A plan, model agreement, source availability or proposal is not proof, completion or authority.')

DEFER_REVIEW_POLICY='BOUND_MODEL_DEFERRAL_REVIEW_V1'
DEFER_REVIEW_INSTRUCTION=(
    ' Assess the retained deferral proposal against the FULL goal and actual available inputs/interfaces. '
    'It is INFER, not an observed impossibility. Select one admissible alternative operation when it can resolve the gap; '
    'unread available source is not unavailable source. Otherwise select problem.defer with the concrete observed boundary. '
    'Do not invent proof, capabilities, code, authority, retries or budget. Independent assessment may still confirm deferral.')


def deferral_basis(state):
    from .store import digest
    from .problem_kernel import evidence_digest
    return digest({'id':state['id'],'step':state['step'],'goal':state['goal'],
        'criteria':state['criteria'],'context_digest':state['context_digest'],
        'catalog_digest':state['catalog_digest'],'agenda':state.get('goal_agenda'),
        'artifacts':state['artifacts'],'source_pins':state['source_pins'],
        'evidence_digest':evidence_digest(state)})


def deferral_review_control(state):
    """Only an owner-retained proposal on this exact current basis is reviewable."""
    from .problem_generation import enabled
    from .store import digest
    record=state.get('deferral_review')
    if not enabled(state) or not record or record.get('status')!='REQUIRES_REVIEW':return None
    if record.get('policy')!=DEFER_REVIEW_POLICY or record.get('basis_digest')!=deferral_basis(state):
        raise ValueError('PROBLEM_DEFERRAL_REVIEW_BASIS_CHANGED')
    proposer=next((call for call in state.get('calls',[]) if call['id']==record['proposer_call_id']),None)
    if (not proposer or proposer.get('purpose')!='REASON' or proposer.get('status')!='COMPLETED'
            or proposer.get('provider')!=record['proposer_provider']
            or digest(record['proposal'])!=record['proposal_digest']):
        raise ValueError('PROBLEM_DEFERRAL_REVIEW_PROPOSAL_CHANGED')
    return {'policy':DEFER_REVIEW_POLICY,'proposal_digest':record['proposal_digest'],
        'proposer_call_id':record['proposer_call_id'],'basis_digest':record['basis_digest'],
        'reviewer_provider':'SAAS' if record['proposer_provider']=='LOCAL' else 'LOCAL',
        'authority_effect':'NONE'}


def reserve_with_deferral_review(state, answer, *, stored, reserve, **kwargs):
    """A model's stop proposal receives a second perspective within the same budget.

    Kernel/role validation still reserves every operation; no source operation,
    new evidence, retry or acceptance is manufactured by the control handoff.
    """
    from . import problem_kernel as kernel
    from .problem_generation import enabled
    from .store import digest
    if not enabled(state):return reserve(state,answer,**kwargs)
    contract=stored.get('deferral_review_binding')
    if contract is not None:
        try:
            expected=deferral_review_control(state)
            owner_call=next((call for call in state.get('calls',[]) if call['id']==stored.get('id')),None)
            if (contract!=expected or stored.get('provider')!=expected['reviewer_provider']
                    or stored.get('status')!='COMPLETED' or stored.get('id')==expected['proposer_call_id']
                    or owner_call is not stored):
                raise ValueError('PROBLEM_DEFERRAL_REVIEW_CALL_CHANGED')
        except (ValueError,KeyError,TypeError) as exc:
            return reserve(state,answer,representation_error=str(exc)[:1500])
        # A reviewed stop is a distinct control decision, not a retry of the
        # unexecuted proposal. The kernel includes this exact review identity
        # only in problem.defer's action identity, never in evidence/progress.
        state['deferral_review']['review_call_id']=stored['id']
    operation=reserve(state,answer,**kwargs)
    if operation is None:return None
    if contract is not None:
        state['deferral_review'].update(status='CONFIRMED' if operation['capability']=='problem.defer' else 'REDIRECTED',
            selected_operation_id=operation['id'],selected_operation_digest=digest(operation))
        stored['deferral_review_outcome']={key:deepcopy(state['deferral_review'][key]) for key in
            ('status','proposal_digest','selected_operation_id','selected_operation_digest')}
        return operation
    if operation['capability']!='problem.defer':return operation
    if (stored.get('purpose')!='REASON' or stored.get('status')!='COMPLETED'
            or stored.get('provider') not in {'LOCAL','SAAS'}):
        # Direct API operations and older callers keep their existing owner path.
        return operation
    proposal=deepcopy(operation['arguments'])
    row=kernel.settle(state,operation['id'],{'status':'DEFERRAL_PROPOSAL_REQUIRES_REVIEW',
        'reason':proposal['reason'],'missing':deepcopy(proposal['missing']),
        'qualification':'MODEL_PROPOSAL;NOT_OBSERVED_IMPOSSIBILITY_OR_AUTHORITY'},
        observer='model:'+stored['provider'],epistemic_class='INFER',ancestry=[stored['id']])
    if state['state'] not in kernel.TERMINAL:
        prior=state.get('deferral_review')
        if prior:state.setdefault('deferral_review_history',[]).append(deepcopy(prior))
        state['deferral_review']={'policy':DEFER_REVIEW_POLICY,'status':'REQUIRES_REVIEW',
            'proposal':proposal,'proposal_digest':digest(proposal),'proposer_call_id':stored['id'],
            'proposer_provider':stored['provider'],'observation_ref':row['id'],
            'basis_digest':deferral_basis(state),'epistemic_class':'INFER','authority_effect':'NONE'}
        stored['proposal_status']='DEFERRAL_REVIEW_REQUIRED'
    return None


def feedback(state):
    """A rejected decision must remain visible beside the last tool payload."""
    from .problem_context import child
    for row in reversed(state.get('observations', [])):
        capability = row['operation']['capability']
        if capability == 'decision_contract':
            value = {'diagnostic': deepcopy(row['result']),
                'read': child('/observations', row['id']) + '/result',
                'qualification': 'REJECTED_DECISION;NO_OPERATION_EXECUTED'}
            for index in range(len(state.get('briefs', [])) - 1, -1, -1):
                if 'rejected' in state['briefs'][index]:
                    value['proposal_read'] = '/problem/briefs/' + str(index)
                    break
            return value
        if capability not in {'cognitive_input_admission', 'reasoning_result'}:
            break
    return None


def schema(generation):
    value=deepcopy(generation)
    value['properties']={key:value['properties'][key] for key in ('focus','operation')}
    value['properties']['reason']={'type':'string','minLength':1,'maxLength':1200}
    for name in ('hypothesis','counter_hypothesis','falsifier'):
        value['properties'][name]={'type':'string','minLength':1,'maxLength':600}
    value['required']=['focus','reason','operation']
    value['additionalProperties']=False
    return value


def packet(instruction, supplied, focus_ids):
    value=deepcopy(supplied)
    value['decision_protocol']=POLICY
    value['decision_port']={'focus*':{'type':'string','enum':list(focus_ids)},
        'reason*':'string[1,1200]',
        'operation*':{'capability*':'one allowed_action_id','arguments*':{'...':'exact interface fields'},'role*':'string[1,100]'}}
    planning = value.get('requested_product') == 'SOURCE_CHANGE' and 'selected_sources' in value
    if planning:
        value['decision_port'].update({name:'string[1,600]; optional INFER' for name in
            ('hypothesis','counter_hypothesis','falsifier')})
        instruction += ' Planning/synthesis: add useful hypothesis, counter_hypothesis and falsifier as INFER.'
    if instruction.startswith(INSTRUCTION):return instruction,value
    head,separator,tail=instruction.partition('. ')
    if separator and ('core' in head or 'decision_port' in head or head.startswith('Return JSON')):
        instruction=tail
    return INSTRUCTION+instruction,value


def decode(answer, *, default_focus=None, allow_unresolved_semantics=False):
    from . import problem_kernel
    if type(answer) is str:
        if len(answer.encode('utf-8'))>96000:raise ValueError('PROBLEM_DECISION_RESPONSE_BUDGET')
        def pairs(items):
            result={}
            for key,value in items:
                if key in result:raise ValueError('PROBLEM_DECISION_DUPLICATE_KEY')
                result[key]=value
            return result
        value=json.loads(answer,object_pairs_hook=pairs,
            parse_constant=lambda _:(_ for _ in ()).throw(ValueError('PROBLEM_DECISION_NONFINITE')))
    else:value=problem_kernel.strict_json(answer,96000)
    # Existing explicit API callers retain their fully validated old carrier.
    # The new generation grammar never requests these additional fields.
    if type(value) is dict and ('core' in value or 'decision_brief' in value):
        return problem_kernel.decode(value,default_focus=default_focus,
            allow_unresolved_semantics=allow_unresolved_semantics)
    carrier=schema(problem_kernel.response_schema())
    if type(value) is dict:
        if 'focus' not in value and default_focus is not None:value['focus']=default_focus
        if type(value.get('operation')) is dict:value['operation'].setdefault('role','Działanie wybrane przez model')
    validate(value,carrier,'operation_decision')
    if not value['reason'].strip():raise ValueError('PROBLEM_DECISION_EMPTY_REASON')
    return value
