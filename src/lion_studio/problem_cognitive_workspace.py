"""Allocate role context to the current question before historical inference.

This is a pure delivery view over existing owners, never a new memory owner.
Operator input, criteria, requested tool result and executable role grammar
remain literal. Repeated automatic metadata and past INFER have exact owner
addresses; indexing never pretends that a hash or pointer is knowledge.
The caller measures the final transport envelope before adopting this view.
"""
from copy import deepcopy
import re

from .store import canonical,digest

POLICY='CURRENT_ROLE_INPUT_BEFORE_BACKGROUND_INFERENCE_V1'
INTAKE_TASK=(
    'decision_port JSON; omit *. FULL goal/criteria. Inspect actual code of all named components; '
    'search owners/symbols, not whole-file paging. source=changed files; data=non-file products; '
    'reads=inputs; evidence=post-change falsifiers before review/publication. '
    'goal.plan uses GROUP /problem/initial_plan_port/schema; other schemas '
    '/problem/catalog/<capability>/input_schema. Indexes UNREAD; prior INFER revisable, not proof/authority. '
    'Synthesize facts against goal; plan or read one unknown.')
DIAGNOSTIC_TASK=(
    'decision_port JSON. FULL goal/criteria; pinned code; literal failed expected/observed samples. '
    'Code defect: source.worker SAME artifact/scope, preserve behavior. Wrong model test: '
    'goal.revise SAME IDs/dependencies/outcomes; independent critique then postimage recheck. '
    'Read missing data. No unchanged failedcheck retry, easier test, fake PASS or publication. '
    'NONE/PARTIAL measurement unresolved; indexes UNREAD.')
INPUT_TASK=(
    'decision_port JSON; FULL goal/criteria. Acquire input_focus or revise mistaken prerequisites. '
    'PINNED_ORIGINAL: omit artifact_id; CURRENT_CANDIDATE: input_source_artifact_ids; edits stale draft reads. '
    'interfaces bind paths/tool IDs/types. context.read keys=false gives values. UNREAD needs read. '
    'Inputs/listings/sizing refusals are not implementation/proof/authority. Host review/write follow construction.')


def _child(root,key):
    return root+'/'+str(key).replace('~','~0').replace('/','~1')


def _owner_context(state,value):
    """One owner context index for every cognitive role.

    Only recognized automatic views of this exact owner qualify. Unknown
    fields and a mismatching operator value remain literal. In particular a
    metadata budget never authorizes clipping the actual user context.
    """
    context=value.get('input_context')
    if type(context)is not dict or type(state.get('context'))is not dict:return
    from .problem_context import input_view
    from .problem_reconnaissance import planning_projection
    from .problem_saas_roles import input_context
    frames=[state.get('context',{}),input_view(state),planning_projection(state,{})['input_context']]
    aliases={'source_index_read':'/input_context/source_index','metadata_read':'/input_context',
        'read':'/input_context','operator_context':state.get('context',{}).get('operator_context',{})}
    supported={'operator_context','selection','source_index','source_index_read','subject','selected_subject',
        'architecture_model','construction_contract','context_digest','read','metadata_read','qualification','keys','projection'}
    if any(key not in supported for key in context):return
    for key,shown in context.items():
        if key=='qualification':
            known={'INDEX_ONLY;OPERATOR_CONTEXT_LITERAL;ARCHIVE_IS_NOT_MODEL_KNOWLEDGE'}
            known.update(f[key]for f in frames if type(f.get(key))is str)
            if type(shown)is not str or shown not in known:return
            continue
        expected=[frame[key]for frame in frames if key in frame]
        if key in aliases:expected.append(aliases[key])
        if not any(canonical(shown)==canonical(item)for item in expected):return
    projected=input_context(state,context)
    # The source selection is often the very same frozen subject already
    # bound in subject_binding. This factors an exact duplicate, not an
    # operator annotation or an historical/current version substitution.
    bound=state.get('bound_subject') or {};shown_subject=value.get('subject_binding') or {}
    if ('selection' in projected and bound.get('ref') is not None
            and canonical(projected['selection'])==canonical(bound['ref'])
            and canonical(shown_subject.get('ref'))==canonical(bound['ref'])):
        projected['selection']={'same_literal':'DATA.subject_binding.ref'}
    if ('selection' in context and bound.get('ref') is not None
            and canonical(context['selection'])==canonical(bound['ref'])
            and canonical(shown_subject.get('ref'))==canonical(bound['ref'])):
        factored=deepcopy(context);factored['selection']={'same_literal':'DATA.subject_binding.ref'}
        if len(canonical(factored))<len(canonical(projected)):projected=factored
    if len(canonical(projected))<len(canonical(context)):value['input_context']=projected


def _input_frontier(state,value):
    """Index future siblings, keeping the exact current prerequisite."""
    shown=value.get('input_focus')
    if (type(shown)is not dict or not state.get('catalog')
            or type(state.get('context'))is not dict):return
    from .problem_input_view import focus
    selected=focus(state)
    if selected is None or canonical(shown)!=canonical(selected):return
    value['cognitive_workspace_role']='INPUT_PREREQUISITE_ACQUISITION'
    others=shown.get('other_ready_inputs')
    if type(others)is list and others and shown.get('all_obligations_read')=='/problem/goal_agenda/obligations':
        shown.pop('other_ready_inputs')
        shown['other_ready_delivery']='UNREAD_AT_all_obligations_read'
    registration=value.get('capability_registration')
    if (type(registration)is dict and set(registration)=={'current_role_allowed_ids'}
            and canonical(registration['current_role_allowed_ids'])==canonical(value.get('allowed_action_ids'))):
        value.pop('capability_registration')
    focuses=value.get('focus_ids');port=(value.get('decision_port')or{}).get('focus*')or{}
    if type(focuses)is list and canonical(focuses)==canonical(port.get('enum')):value.pop('focus_ids')


def _owner_declarations(state,value):
    """Index exact automatic declarations, retaining literal UI locators.

    An explicit tool read stays elsewhere in latest_tool_result. Live
    perception status, unknown fields or any mismatching declaration stay
    literal. The full frozen subject/version remains in subject_binding.
    """
    from .problem_source_navigation import indexed_object_context
    contract=state.get('context',{}).get('construction_contract')
    shown=value.get('construction_contract')
    if type(contract)is dict and type(shown)is dict:
        expected=indexed_object_context({'construction_contract':contract},index_rules=True)['construction_contract']
        if canonical(shown)==canonical(expected):
            value['construction_contract']={'read':'/input_context/construction_contract',
                'rules_read':'/input_context/construction_contract/rules',
                'delivery':'COORDINATOR_UNREAD;WORKER_GETS_LITERAL_RULES;READ_RULES_BEFORE_RELYING'}
    from .problem_perception import view
    owned=view(state);shown=value.get('perceptual_context')
    if (type(owned)is not dict or type(shown)is not dict or 'status'in owned
            or owned.get('read')!='/input_context/bound_subject'):return
    expected=indexed_object_context({'perceptual_context':owned},index_rules=True)['perceptual_context']
    variants=[expected]
    reduced=deepcopy(expected)
    relations=reduced.get('relations')
    if type(relations)is dict and reduced.get('relations_read')==relations.get('read'):reduced.pop('relations_read',None)
    operator=value.get('input_context',{}).get('operator_context',{})
    if ('ui_element'in operator and canonical(reduced.get('ui_element'))==canonical(operator['ui_element'])):
        reduced['ui_element']={'same_literal':'DATA.input_context.operator_context.ui_element'}
    variants.append(reduced)
    if not any(canonical(shown)==canonical(item)for item in variants):return
    projected={'read':owned['read'],'basis':'SOURCE_DECLARED_LOCATORS;subject_binding.ref',
        'delivery':'RELATIONS_VERSIONS_AND_METADATA_UNREAD'}
    if type(owned.get('ui_locators'))is dict:projected['selectors']=deepcopy(owned['ui_locators'].get('selectors',[]))
    if len(canonical(projected))<len(canonical(shown)):value['perceptual_context']=projected


def _literal_source_delivery(state,value):
    """Use the same literal-page carrier across roles/provider handoffs."""
    delivery=value.get('latest_tool_result')
    if type(delivery)is not dict or delivery.get('capability')not in{'source.read','source.search','context.read'}:return
    from .problem_saas_context import source_delivery,source_delivery_owner
    if delivery['capability']in{'source.read','source.search'}:
        owned=deepcopy(delivery)
        if owned.get('read')=='@delivery':
            from .problem_generation import work_reference_binding,REFERENCE_POLICY
            from .problem_construction_context import current_binding,POLICY as construction_policy
            from .problem_plan_context import current_read_binding
            repair=current_read_binding(state,value)
            binding=repair or current_binding(state,value) or work_reference_binding(state)
            if (not binding or value.get('reference_policy')not in{REFERENCE_POLICY,construction_policy}
                    or value.get('reference_binding_digest')!=digest(binding))and not repair:return
            owned['read']=binding['refs'].get('@delivery')
        if source_delivery_owner(state,owned)is not None:
            projected=source_delivery(owned,state);projected['read']=delivery['read']
            value['latest_tool_result']=projected
        return
    from .problem_kernel import observation_fact_digest,observation_current
    owned_read=delivery.get('read')
    if owned_read=='@delivery':
        from .problem_generation import work_reference_binding,REFERENCE_POLICY
        from .problem_construction_context import current_binding,POLICY as construction_policy
        from .problem_plan_context import current_read_binding
        repair=current_read_binding(state,value)
        binding=repair or current_binding(state,value) or work_reference_binding(state)
        if (not binding or value.get('reference_policy')not in{REFERENCE_POLICY,construction_policy}
                or value.get('reference_binding_digest')!=digest(binding))and not repair:return
        owned_read=binding['refs'].get('@delivery')
    row=next((r for r in state.get('observations',[])
        if owned_read==_child('/observations',r['id'])+'/result'),None)
    if (row is None or row.get('operation',{}).get('capability')!=delivery['capability']
            or row.get('epistemic_class')not in{'OBS','ANCH'}
            or not row.get('observer','').startswith('deterministic:')
            or row.get('fact_digest')!=observation_fact_digest(row) or not observation_current(state,row)
            or delivery.get('result_digest')!=digest(row.get('result'))):return
    shown=delivery.get('result');owned=row['result']
    if type(shown)is dict and delivery.get('read')=='@delivery':
        shown=deepcopy(shown)
        if shown.get('root_ref')=='@read_root'and '@read_root'in binding['refs']:
            shown['root_ref']=binding['refs']['@read_root']
    field='value'
    if (type(shown)is not dict or field not in shown
            or any(key not in owned or canonical(item)!=canonical(owned[key])for key,item in shown.items())):return
    if shown.get('root_ref'):
        projected=deepcopy(delivery);projected['read']=owned_read
        projected['result']=deepcopy(shown)
        projected=source_delivery(projected,state);projected['read']=delivery['read']
        following=projected.get('following_read')
        if following:
            from .problem_saas_context import _wire_read
            following['pointer']=_wire_read(state,value,following['pointer'])
        projected.pop('qualification',None);projected.pop('observation_ref',None)
        for key in ('qualification','ordering','page_units'):projected['result'].pop(key,None)
        # Acquisition metadata is not a second literal selection. The exact
        # owner read/digest retain it; keep the value, read mode and cursor.
        # A requested 10000-field limit must not compete with its four-field
        # diagnostic, or make even a 64-character delivery window impossible.
        if delivery.get('read')=='@delivery':
            projected['result'].pop('context_digest',None)
            projected['result'].pop('selection',None)
            if (type(owned.get('value'))in{dict,list,str}
                    and owned.get('root_digest')==digest(owned['value'])
                    and (owned.get('cursor')or{}).get('complete')is True
                    and owned['cursor'].get('offset')==0):
                projected['result'].pop('cursor',None)
                projected['result'].pop('read_mode',None)
                projected['result']['value_complete']=True
            root=binding['refs'].get('@read_root')
            if projected['result'].get('root_ref')==root:
                projected['result']['root_ref']='@read_root'
        projected['delivery']='VALUE_AND_CURSOR_LITERAL;WRAPPER_METADATA_AT_READ'
        if len(canonical(projected))<len(canonical(delivery)):value['latest_tool_result']=projected


def _prior_inference(state,value):
    prior=value.get('prior_model_inference')
    if type(prior)is not dict or type(prior.get('shown'))is not dict or not prior['shown']:
        return
    match=re.fullmatch(r'/problem/briefs/(0|[1-9][0-9]*)/value',str(prior.get('read','')))
    if not match:return
    index=int(match.group(1));briefs=state.get('briefs',[])
    if not 0<=index<len(briefs):return
    row=briefs[index]
    if 'rejected'in row or type(row.get('value'))is not dict:return
    owned=row['value']
    if any(key not in{'hypothesis','counter_hypothesis','falsifier','reason'}
            or type(text)is not str or owned.get(key)!=text for key,text in prior['shown'].items()):
        return
    from .problem_construction_context import current_binding
    if (current_binding(state,value) is not None
            and prior.get('delivery')=='LITERAL_PREVIOUS_CONCLUSION;INFER_REASSESS;NOT_PROOF'
            and set(prior['shown'])=={'reason'} and len(prior['shown']['reason'])<=1200):
        return
    replacement={'read':prior['read'],'delivery':'BACKGROUND_INFER_UNREAD;NOT_PROOF'}
    if len(canonical(replacement))<len(canonical(prior)):
        value['prior_model_inference']=replacement


def _assessment(state,value):
    from .problem_plan_context import enabled as repair_enabled,POLICY as repair_policy
    if repair_enabled(state)and value.get('repair_input_context')==repair_policy:return
    previous=value.get('previous_assessment')
    if type(previous)is not dict or type(previous.get('assessment'))is not str:return
    text=previous['assessment']
    if len(text)<600:return
    plan=(state.get('goal_agenda')or{}).get('plan_digest')
    current=(state.get('model_plan_reviews')or{}).get(plan)
    if (type(current)is not dict or current.get('assessment')!=text
            or current.get('verdict')!=previous.get('verdict')):return
    # The registry assessment and this immutable observation must agree.
    # Never invent a navigable path to a projection or a model-supplied URI.
    observed=next((row for row in reversed(state.get('observations',[]))
        if row.get('observer')=='deterministic:goal.inspect'
        and row.get('operation',{}).get('capability')=='goal.inspect'
        and row.get('result',{}).get('plan_digest')==plan
        and row['result'].get('assessment')==text
        and row['result'].get('verdict')==previous.get('verdict')),None)
    if observed is None:return
    reference=_child('/observations',observed['id'])+'/result/assessment'
    previous['assessment']={'read':reference,'digest':digest(text),
        'characters':len(text),'delivery':'PRIOR_PLAN_ASSESSMENT_INFER_UNREAD;NOT_EVIDENCE'}


def _literal_table(rows):
    """Lossless field factoring; common values still occur literally once."""
    if not rows or any(type(row)is not dict for row in rows):return rows
    keys=list(rows[0])
    if any(set(row)!=set(keys) for row in rows):return rows
    common={key:deepcopy(rows[0][key]) for key in keys
        if all(canonical(row[key])==canonical(rows[0][key]) for row in rows)}
    columns=[key for key in keys if key not in common]
    projected={'common':common,'columns':columns,'rows':[
        [deepcopy(row[key]) for key in columns] for row in rows]}
    return projected if len(canonical(projected))<len(canonical(rows))else rows


def _diagnosis(state,value):
    """A current counterexample outranks duplicated receipt/index carriers.

    Check facts and source windows must bind to their actual current owner.
    Code, observed failure samples and predicates remain literal. Full receipt
    metadata and model-derived plan descriptions remain explicitly readable.
    """
    from . import problem_context,problem_kernel
    focus=value.get('verification_failure_focus')
    checks=value.get('current_check_attempts')
    key=value.get('artifact_id');artifact=state.get('artifacts',{}).get(key)
    if (type(focus)is not dict or type(checks)is not list or not checks
            or type(artifact)is not dict or not value.get('verification_focus')):return
    owners={row.get('id'):row for row in state.get('observations',[])}
    selected=[];failed=set()
    for shown in checks:
        owner=owners.get(shown.get('observation_ref'))
        if owner is None:return
        op=owner.get('operation',{});result=owner.get('result',{});behavior=result.get('behavior')or{}
        if (op.get('capability')!='source.check' or result.get('artifact_id')!=key
                or result.get('artifact_digest')!=digest(artifact)
                or owner.get('epistemic_class')not in{'OBS','ANCH'}
                or not owner.get('observer','').startswith('deterministic:')
                or owner.get('fact_digest')!=shown.get('fact_digest')
                or owner.get('fact_digest')!=problem_kernel.observation_fact_digest(owner)
                or not problem_kernel.observation_current(state,owner)):return
        ref=_child('/observations',owner['id'])
        details={'reason':result.get('reason'),'error_type':result.get('error_type'),
            'findings':problem_context.window(behavior.get('findings',[]),ref+'/result/behavior/findings',700),
            'cases':problem_context.window(behavior.get('cases',[]),ref+'/result/behavior/cases',1000)}
        if (canonical(shown.get('failure_details'))!=canonical(details) or shown.get('status')!=result.get('status')
                or shown.get('behavior_status')!=behavior.get('status')
                or shown.get('measurement_status')!=behavior.get('measurement_status','UNSPECIFIED')):return
        if result.get('status')=='FAIL' or behavior.get('status')=='FAIL':failed.add(owner['id'])
        details['cases']=_literal_table(details['cases'])if type(details['cases'])is list else details['cases']
        selected.append({'owner_read':ref,'status':shown['status'],
            'behavior_status':shown['behavior_status'],'measurement_status':shown['measurement_status'],
            'failure_details':details})
    required=set(focus.get('observation_refs',[]))
    if not required or not required<=failed:return
    value['current_check_attempts']=selected
    value['candidate_digest']=digest(artifact)
    value['verification_failure_focus']={'required':'KEEP_FAILED_RECEIPTS'}
    value['cognitive_workspace_role']='FAILED_CANDIDATE_DIAGNOSIS'
    value.pop('verification_projection',None)
    if 'verification_history_delivery'in value:
        value['verification_history_delivery']='FAILURES_LITERAL;OTHER_RECEIPT_METADATA_UNREAD'
    # Descriptions are model-generated plan interpretation, not the frozen
    # operator goal/criteria. The exact failed predicate above stays literal.
    agenda=(state.get('goal_agenda')or{}).get('obligations',[])
    for row in value.get('obligations',[]):
        if type(row.get('description'))is not str or len(row['description'])<400:continue
        index=next((i for i,owned in enumerate(agenda)
            if owned.get('id')==row.get('id') and owned.get('description')==row['description']),None)
        if index is not None:row['description']={'read':_child('/problem/goal_agenda/obligations',index)+'/description',
            'delivery':'MODEL_PLAN_INFER_UNREAD'}
    original=value.get('original_source_refs')
    if type(original)is list and original:
        originals=[];seen=set();valid=True
        for row in original:
            owner=next((o for o in owners.values()
                if _child('/observations',o.get('id'))+'/result'==row.get('read')),None)
            if owner is None:valid=False;break
            op=owner.get('operation',{});result=owner.get('result',{})
            if (op.get('capability')!='source.read' or op.get('arguments',{}).get('artifact_id')
                    or owner.get('epistemic_class')not in{'OBS','ANCH'}
                    or owner.get('observer')!='deterministic:source.read'
                    or result.get('path')!=row.get('path') or result.get('sha256')!=row.get('sha256')
                    or result.get('sha256')!=state.get('source_pins',{}).get(row.get('path'))
                    or type(result.get('content'))is not str
                    or owner.get('fact_digest')!=problem_kernel.observation_fact_digest(owner)
                    or not problem_kernel.observation_current(state,owner)):valid=False;break
            identity=digest({k:result.get(k)for k in('path','sha256','content','start_line','end_line','next_read','selection')})
            if identity in seen:continue
            seen.add(identity);originals.append({'path':row['path'],'read':row['read']})
        if valid:
            value['original_source_refs']={'columns':['path','read'],
                'rows':[[r[k]for k in('path','read')]for r in originals],
                'worker_content_pointer_suffix':'/content',
                'basis':'ORIGINAL_WINDOW;CONTENT_AND_METADATA_UNREAD'}
            # This automatic operation list repeats these same original paths.
            value.pop('original_source_reads',None)
    workspace=value.get('source_workspace')or{}
    if (workspace.get('artifact_id')==key and workspace.get('candidate_digest')==digest(artifact)
            and (state.get('source_workflow')or{}).get('artifact_id')==key):
        value['source_workspace']={'read':'/problem/source_workspace',
            'basis':'ORIGINAL_COMPARISON;NOT_PUBLISHED'}


def _shared_operation_feedback(state,value):
    """Render an identical current owner receipt once, preserving provider facts."""
    attempt=value.get('work_attempt');failure=value.get('action_feedback')
    if type(attempt) is not dict or type(failure) is not dict:return
    from .problem_generation import work_reference_binding,REFERENCE_POLICY,pointer_reference
    if value.get('reference_policy')!=REFERENCE_POLICY:return
    binding=work_reference_binding(state)
    if not binding or value.get('reference_binding_digest')!=digest(binding):return
    refs=binding['refs']
    try:
        same=pointer_reference(attempt.get('read'),refs)==pointer_reference(failure.get('result_read'),refs)
    except (ValueError,TypeError):return
    if (same and type(attempt.get('result')) is dict
            and canonical(attempt['result'])==canonical(failure.get('summary'))):
        attempt.pop('result');attempt['result_from']='DATA.action_feedback.summary'


def _worker_capacity_index(state,value):
    """Index only a verified automatic size diagnostic, never selected data."""
    attempt=value.get('work_attempt')
    if type(attempt)is not dict or type(attempt.get('result'))is not dict:return
    from .problem_generation import work_reference_binding,REFERENCE_POLICY,pointer_reference
    if value.get('reference_policy')!=REFERENCE_POLICY:return
    binding=work_reference_binding(state)
    if not binding or value.get('reference_binding_digest')!=digest(binding):return
    try:read=pointer_reference(attempt.get('read'),binding['refs'])
    except ValueError:return
    owner=next((r for r in state.get('observations',[])if read==_child('/observations',r['id'])+'/result'
        and r.get('operation',{}).get('capability')=='source.worker'),None)
    if owner is None or owner['result'].get('status')!='INPUT_BUDGET':return
    from .problem_kernel import observation_current,observation_fact_digest
    if (not owner.get('observer','').startswith('deterministic:')or not observation_current(state,owner)
            or owner.get('fact_digest')!=observation_fact_digest(owner)):return
    budget=attempt['result'].get('input_budget')
    if type(budget)is dict and canonical(budget)==canonical(owner['result'].get('input_budget')):
        from .problem_worker import TABLE_ENCODING
        root=attempt['read']if value.get('source_selection_encoding')==TABLE_ENCODING else read
        attempt['result']['input_budget']={'read':root+'/input_budget','delivery':'OWNER_DIAGNOSTIC_INDEX;NOT_EXECUTION'}
        wire=owner['result'].get('transport_preflight')or{}
        if (type(wire.get('characters'))is int and type(wire.get('limit'))is int
                and wire['characters']>wire['limit']>0):
            attempt['result']['input_budget']['wire']={key:wire[key]for key in ('characters','limit')}


def _work_meaning(state,value):
    """Index only the exact automatic parent-work prose, never selected data.

    The full task, goal, criteria and explicit latest read are unchanged.
    A worker receives its complete bound parent work separately. This is an
    owner address to unread meaning, not proof that this recipient knows it.
    """
    shown=value.get('work_focus',{}).get('work')
    if type(shown)is not dict or type(shown.get('description'))is not str:return
    from .problem_generation import work_reference_binding,REFERENCE_POLICY
    if value.get('reference_policy')!=REFERENCE_POLICY:return
    bound=work_reference_binding(state)
    if not bound or value.get('reference_binding_digest')!=digest(bound):return
    for index,work in enumerate((state.get('goal_agenda')or{}).get('obligations',[])):
        if work.get('id')!=bound['work_id']:continue
        expected={key:deepcopy(work[key])for key in shown if key in work}
        if shown.get('id')=='@work':expected['id']='@work'
        if shown.get('artifact_id')=='@artifact':expected['artifact_id']='@artifact'
        if type(shown.get('depends_on'))is dict:
            expected['depends_on']={'read':'@dependencies','count':len(work.get('depends_on',[])),
                'delivery':'UNREAD_OWNER_LINKS'}
        if canonical(shown)!=canonical(expected):return
        replacement={'read':'/problem/goal_agenda/obligations/'+str(index)+'/description',
            'delivery':'UNREAD_PARENT_MEANING;WORKER_RECEIVES_LITERAL'}
        if len(canonical(replacement))<len(canonical(shown['description'])):
            shown['description']=replacement
        return


def prioritize_delivery(state,supplied,purpose):
    """Return a candidate common role workspace; never mutate owner state.

    This function neither shortens selected source/context data nor chooses
    an action. It reserves capacity for that data by indexing verified past
    interpretation. Full historical meanings remain available to context.read.
    A role may read them when needed; their prior presence is not assumed
    knowledge. Unknown/mismatching bindings remain exactly as supplied.
    """
    value=deepcopy(supplied)
    if purpose=='PLAN_REPAIR':
        from .problem_plan_context import allocate_background
        value=allocate_background(state,value)
    _owner_context(state,value)
    _owner_declarations(state,value)
    _shared_operation_feedback(state,value)
    _worker_capacity_index(state,value)
    _work_meaning(state,value)
    _input_frontier(state,value)
    _literal_source_delivery(state,value)
    _prior_inference(state,value)
    if purpose in{'PLAN_REPAIR','PLAN_REVIEW','REVIEW'}:_assessment(state,value)
    if purpose=='REASON':_diagnosis(state,value)
    return value
