"""Small assessment port for a bound future plan, separate from construction.

The model supplies a verdict or a retained-context read, not another general
execution brief. Literal plan meanings and goal survive; the owner supplies
only the already-pinned operation address. This module performs no effect.
"""
from copy import deepcopy
import json

from .communication_contracts import validate
from .store import digest

INSTRUCTION = (
    'Assess FUTURE plan against FULL goal+frozen criteria, all meanings and dependencies. '
    'JSON {verdict:ACCEPT|REVISE|NEEDS_INPUT,assessment:string<=1500} or {read:{pointer,offset?,limit?}} '
    'or {source_read:{path,offset?,limit?}}; read only needed pages, normally limit<=1500. '
    'Source work constructs candidate content; reads/snapshots/reports do not implement file behavior. '
    'EVIDENCE tests that candidate BEFORE host independent review+publication/readback. '
    'Reject host phases as work, published effects as candidate prerequisites, or tests as extra DATA products. '
    'DATA is only requested non-file output. Future tests are pending, not failed; invent no thresholds. '
    'ACCEPT is opinion, never proof or authority.')
GENERATION_INSTRUCTION = "FULL goal/criteria+FUTURE plan meanings/dependencies. JSON {verdict:ACCEPT|REVISE|NEEDS_INPUT,assessment:string<=1500}|{read:{pointer,offset?,limit?}}|{source_read:{path,offset?,limit?}}. Read needed pages, usually limit<=1500. Code roles: read/group if unsure. IMPLEMENTATION.paths builds files; reads/reports/snapshots do not. SOURCE.target=pinned input; DATA=requested non-file, pathless IMPLEMENTATION; tests=EVIDENCE. Test candidate BEFORE host assembly/review/publication/readback. Reject unrequested host work, published prerequisites, producer's own unbuilt EVIDENCE dependency. artifact_id=shared result, not filename. Future tests pending; invent no thresholds. ACCEPT=opinion, no proof/authority."
SAAS_GENERATION_INSTRUCTION = ('Assess FULL goal/criteria and future plan. JSON {verdict:ACCEPT|REVISE|NEEDS_INPUT,assessment:string<=1500}|{read:{pointer,offset?,limit?}}|{source_read:{path,offset?,limit?}}. '
    'source_index is initial discovery, not a read whitelist: normal project-root source checks apply; write scope remains validated. '
    'Read needed pages, limit<=1500. IMPLEMENTATION.paths=changed/new code; acquisition is input, DATA=requested non-file; tests=EVIDENCE. '
    'Test candidate BEFORE host review/publication/readback; reject host work and unbuilt evidence prerequisites. Shared artifact_id, not filename. '
    'Pending tests are not failed; invent no thresholds. ACCEPT=opinion, no proof/authority.')

SYSTEM = ('You assess a future model-derived plan, not implemented code. You have no execution authority. '
    'Use the exact typed plan-assessment JSON requested by LPCL. Do not generate a replacement plan, '
    'general action brief or implementation. A plan describes future work and observable acceptance; '
    'do not demand completed tests or invented absolute measurements before that work exists. '
    'A DATA output is a requested non-file product. Testing an implementation is EVIDENCE on that implementation, '
    'not a separate DATA task to write a description of a test. Reject that misclassification explicitly.')


def execution_obstacles(state):
    """Exact execution feedback warrants one new plan interpretation.

    A previously accepted plan is not immune to execution feedback. These
    records are obstacles, not deterministic semantic verdicts about prose.
    No directory read can clear the work opinion or buy another assessment.
    """
    from .problem_generation import enabled, attempt
    if not enabled(state):return []
    current={digest(row):row for row in (state.get('goal_agenda') or {}).get('obligations',[])}
    result=[]
    for opinion in (state.get('source_workflow') or {}).get('work_assessments',{}).values():
        binding=opinion.get('binding',{});work=current.get(binding.get('work_digest'))
        if not work or opinion.get('approved_for_work_candidate') is not False:continue
        artifact=state.get('artifacts',{}).get(binding.get('artifact_id'))
        if binding.get('candidate_digest')!=digest(artifact):continue
        # In coordinator-assigned work, a negative delivery opinion returns
        # to that coordinator. It does not itself invalidate the future plan.
        # The coordinator can still explicitly propose goal.revise.
        from .problem_declared_work import MANUAL
        if state.get('work_dispatch_policy')==MANUAL:continue
        value=opinion.get('value',{})
        result.append({'work_id':work['id'],'work_digest':digest(work),
            'candidate_digest':binding.get('candidate_digest'),
            'opinion':{key:deepcopy(value[key]) for key in
                ('verdict','blocking_issues','unverified') if key in value},
            'qualification':'RETAINED_MODEL_WORK_OPINION;REASSESS_PLAN_CLASSIFICATION_AND_REQUIRED_INPUTS;NOT_PROOF'})
    # A read incorrectly declared as implementation can yield no edit and no
    # candidate. There is then nothing for the work critic to assess, so the
    # negative-opinion path above cannot expose that blocked plan. Retain the
    # exact owner-bound no-change attempt for a separate plan interpretation;
    # do not infer a corrected kind from prose or claim the work is complete.
    from .problem_kernel import observation_current
    for work in current.values():
        if work.get('kind')!='IMPLEMENTATION' or not work.get('paths'):continue
        if state.get('artifacts',{}).get(work.get('artifact_id')) is not None:continue
        observed=attempt(state,work)
        if not observed:continue
        value=observed['result'];operation=observed['operation']
        if (observed.get('observer')!='deterministic:worker_patch_binding'
                or observed.get('epistemic_class')!='INFER'
                or value.get('status')!='NO_CHANGES_PROPOSED'
                or value.get('artifact_id') is not None
                or value.get('artifact_digest')!=digest(None)
                or value.get('qualification')!='MODEL_NO_CHANGE_PROPOSAL;NOT_GOAL_OR_BEHAVIOR_VERIFICATION'
                or not observation_current(state,observed)):continue
        from .problem_declared_work import MANUAL
        if state.get('work_dispatch_policy')==MANUAL and value.get('needs'):
            # This is a recipient's missing input, not a rejected future
            # plan. The coordinating role must locate and explicitly bind
            # that input; opaque need text is never a guessed source path.
            # It can still choose goal.revise when the work is mistaken.
            continue
        fact={'operation':operation['capability'],'arguments':operation['arguments'],
            'result':value,'observer':observed['observer'],'ancestry':observed.get('ancestry',[])}
        if 'lineage' in observed:fact['lineage']=observed['lineage']
        if observed.get('fact_digest')!=digest(fact):continue
        from .problem_worker import recipient_input_need
        need=recipient_input_need(state,work['id'])
        if need and need.get('requested_paths'):
            # A bound concrete file request already has the existing owner
            # acquisition/delivery route. Do not preempt that useful input
            # work with another plan interpretation merely because its first
            # recipient had no candidate yet.
            continue
        # Observation/call ids are checked above but are not a new semantic
        # obstacle: an equivalent repeated attempt cannot buy another review.
        result.append({'work_id':work['id'],'work_digest':digest(work),'candidate_digest':digest(None),
            'worker_attempt':{'status':value['status'],'needs':deepcopy(value.get('needs',[]))},
            'qualification':'RETAINED_NO_CANDIDATE_WORKER_ATTEMPT;REASSESS_PLAN_CLASSIFICATION_AND_REQUIRED_INPUTS;NOT_PROOF'})
    return sorted(result,key=lambda row:(row['work_id'],digest(row)))


def schema():
    return {'oneOf':[
        {'type':'object','properties':{
            'verdict':{'type':'string','enum':['ACCEPT','REVISE','NEEDS_INPUT']},
            'assessment':{'type':'string','minLength':1,'maxLength':1500}},
            'required':['verdict','assessment'],'additionalProperties':False},
        {'type':'object','properties':{'read':{'type':'object','properties':{
            'pointer':{'type':'string','minLength':1,'maxLength':1000},
            'offset':{'type':'integer','minimum':0,'maximum':1000000},
            'limit':{'type':'integer','minimum':0,'maximum':10000}},
            'required':['pointer'],'additionalProperties':False}},
            'required':['read'],'additionalProperties':False},
        {'type':'object','properties':{'source_read':{'type':'object','properties':{
            'path':{'type':'string','minLength':1,'maxLength':1000},
            'offset':{'type':'integer','minimum':0,'maximum':10000000},
            'limit':{'type':'integer','minimum':1,'maximum':4000}},
            'required':['path'],'additionalProperties':False}},
            'required':['source_read'],'additionalProperties':False}]}


def packet(state, supplied, provider):
    from . import problem_prompt_view
    value=problem_prompt_view.plan_review_packet(state,supplied)
    value={key:deepcopy(value[key]) for key in ('goal','frozen_criteria','derived_plan','input_context')}
    from .problem_role_context import indexed_owner_context, planned_source_basis
    from .problem_generation import enabled as generation_enabled
    construction=state.get('context',{}).get('construction_contract')
    if provider=='SAAS' and generation_enabled(state) and isinstance(construction,dict) and construction.get('source_pin'):
        value['input_context']=indexed_owner_context(value['input_context'])
        for key in ('selected_subject','selection'):
            if key in value['input_context']:
                if key=='selected_subject' and isinstance(value['input_context'][key],dict) and 'composition' in value['input_context'][key]:continue
                value['input_context'].pop(key)
                value['input_context'][key+'_read']='/input_context/'+('subject' if key=='selected_subject' else key)
        value['input_context'].pop('qualification',None)
    basis=planned_source_basis(state)
    if generation_enabled(state) and any(not row[1] for row in basis['rows']):
        value['planned_source_basis']=basis
        value['source_facts_policy']='Plan/EVIDENCE prose is INFER, not code facts. Read actual component before endorsing filenames/CSS/geometry. New files need a consumer; acquisition is not implementation. ACCEPT is opinion.'
    obstacles=execution_obstacles(state)
    if obstacles:value['execution_obstacles']=obstacles
    from .problem_generation import enabled as generation_enabled
    if generation_enabled(state):
        from .problem_host_protocol import view as host_protocol
        value['host_protocol']=host_protocol(state)
    # The LPCL role states the complete assessment carrier once; duplicating
    # it in DATA costs transport capacity without adding an operator meaning.
    delivery=problem_prompt_view.selected_delivery(state)
    if delivery is not None:value['latest_tool_result']=delivery
    return value


def repair_packet(state, supplied):
    """Full meanings plus exact mutation addresses, without a second catalog.

    Kind is model-derived and therefore revisable. Keep all existing IDs
    allowed in every row-kind alternative; binding IDs to their rejected old
    kind would prevent the classification correction requested by the critic.
    """
    from .problem_prompt_view import plan_review_packet, decision_port, selected_delivery
    from .problem_recovery import compact_schema
    value=plan_review_packet(state,{**supplied,'plan_review_mode':'REPAIR'})
    original=state['goal_agenda']['obligations']
    columns=list(dict.fromkeys(key for row in original for key in row))
    value['derived_plan']={'columns':columns,
        'rows':[[deepcopy(row.get(key)) for key in columns] for row in original],
        'null_cells':'ABSENT_FIELDS'}
    focus=supplied['plan_review_focus']
    value['plan_review_focus']={key:deepcopy(focus[key]) for key in
        ('plan_digest','obligation_ids','source_artifact_id') if key in focus}
    previous=supplied.get('previous_assessment') or {}
    value['previous_assessment']={key:deepcopy(previous[key]) for key in ('verdict','assessment') if key in previous}
    allowed=supplied['allowed_action_ids'];entries={row['id']:row for row in state['catalog']}
    value['interfaces']={name:compact_schema(entries[name]['input_schema']) for name in
        ('goal.revise','goal.plan','context.read','capability.discover') if name in allowed}
    value['decision_port']=decision_port(supplied.get('focus_ids') or ['root'])
    value['retained_inputs']={'agenda':'/problem/goal_agenda','observations':'/observations'}
    value.pop('latest_observation',None)
    value.pop('latest_tool_result',None)
    delivery=selected_delivery(state)
    if delivery is not None:value['latest_tool_result']=delivery
    return value


REPAIR_INSTRUCTION=(
    'Return one JSON decision per decision_port; omit *. Repair previous_assessment against FULL goal and frozen criteria. '
    'goal.revise replaces ONLY affected existing rows with complete corrected records and a reason; do not regenerate unchanged rows. '
    'A rejected model kind is revisable: testing duties can become EVIDENCE on the actual implementation artifact. '
    'Use exact existing IDs, shared source_artifact_id and paths for file implementation. '
    'goal.plan only adds missing duties with new IDs. Do not erase duties, replace the operator goal, repeat a rejected assessment, '
    'invent completed tests or effect authority. Read concrete missing inputs via registered ports if needed.')


def compile_response(state, call, answer):
    binding=call['plan_review_contract']
    if (binding['agenda_digest']!=digest(state.get('goal_agenda'))
            or binding['focus']['plan_digest']!=state['goal_agenda']['plan_digest']):
        raise ValueError('PROBLEM_PLAN_REVIEW_BASIS_CHANGED')
    if call.get('plan_assessment_compilation'):
        raise ValueError('PROBLEM_PLAN_ASSESSMENT_ALREADY_COMPILED')
    if type(answer) is not str or len(answer.encode('utf-8'))>12000:
        raise ValueError('PROBLEM_PLAN_ASSESSMENT_RESPONSE_BUDGET')
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError('PROBLEM_PLAN_ASSESSMENT_DUPLICATE_KEY')
            result[key]=value
        return result
    try:
        value=json.loads(answer,object_pairs_hook=pairs,
            parse_constant=lambda _:(_ for _ in ()).throw(ValueError('PROBLEM_PLAN_ASSESSMENT_NONFINITE')))
    except RecursionError:
        raise ValueError('PROBLEM_PLAN_ASSESSMENT_DEPTH') from None
    # The general port validator deliberately has no JSON-Schema unions.
    # Select one trusted structural alternative, then enforce all its fields.
    branch=1 if type(value) is dict and 'read' in value else 2 if type(value) is dict and 'source_read' in value else 0
    validate(value,schema()['oneOf'][branch],'plan_assessment')
    if branch:
        key='read' if branch==1 else 'source_read'
        operation={'capability':'context.read' if branch==1 else 'source.read','arguments':deepcopy(value[key])}
        if branch==2:
            from .problem_tools import path
            path(operation['arguments']['path'])
            if operation['arguments']['path'].replace('\\','/').casefold()=='tests/fixtures/automatic_context_r16_7_5.html':
                raise ValueError('PROBLEM_EXCLUDED_HISTORICAL_FIXTURE')
    else:
        if not value['assessment'].strip():raise ValueError('PROBLEM_PLAN_ASSESSMENT_EMPTY')
        operation={'capability':'goal.inspect','arguments':{
            'plan_digest':binding['focus']['plan_digest'],
            'verdict':value['verdict'],'assessment':value['assessment']}}
    return operation,{'raw_response_digest':digest(value),'operation_digest':digest(operation),
        'agenda_digest':binding['agenda_digest'],'authority_effect':'NONE',
        'qualification':'MODEL_ASSESSMENT;OWNER_BOUND_ADDRESS;NOT_ACCEPTANCE_EVIDENCE_OR_EFFECT'}
