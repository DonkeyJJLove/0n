"""Finite read/synthesis cadence over the existing problem owner.

Acquisition is an owner fact, interpretation is a retained model proposal.
Neither implies a plan, acceptance evidence or permission to change files.
This module selects no domain solution and executes no operation.
"""
from copy import deepcopy

from . import problem_agenda, problem_context
from .store import digest

POLICY = 'READ_SYNTHESIS_CADENCE_V1'
READS = {'source.read', 'source.search', 'source.discover', 'context.read', 'capability.discover'}
INSTRUCTION = (
    ' RECONNAISSANCE SYNTHESIS: Compare the acquired facts with the FULL goal, not with the last reading action. '
    'Revise the hypothesis using what the literal source actually shows; do not copy an already tested unknown. '
    'Distinguish facts seen in latest_tool_result from archived pages merely indexed here. '
    'Choose goal.plan when the required results and their acceptance can be specified; the plan describes future work, '
    'not completed implementation. Otherwise choose a targeted source.search/read or context.read answering a concrete '
    'remaining question. Whole-project pagination and additional bytes are not themselves resolution. '
    'Preserve uncertainty; neither this synthesis nor a prior synthesis is behavioral proof or write authority.')


def view(state):
    if not problem_agenda.enabled(state) or not problem_agenda.view(state)['planning_required']:
        return None
    observations = state.get('observations', [])
    reads = [row for row in observations if row['operation']['capability'] in READS]
    previous = None
    for call in reversed(state.get('calls', [])):
        contract = call.get('reconnaissance_contract')
        if not contract or call.get('status') != 'COMPLETED':
            continue
        brief = next((b for b in state.get('briefs', [])
            if b.get('step') == contract['owner_step'] + 1 and 'value' in b), None)
        if brief is not None:
            previous = {'based_on_read_count': contract['read_count'],
                'call_ref': call['id'], 'epistemic_class': 'INFER',
                'brief': {key: deepcopy(brief['value'][key]) for key in
                    ('hypothesis', 'counter_hypothesis', 'falsifier', 'core','reason','operation')
                    if key in brief['value']},
                'qualification': 'MODEL_INTERPRETATION;NOT_SOURCE_FACT_OR_ACCEPTANCE_EVIDENCE'}
            break
    count = len(reads)
    since = count - (previous['based_on_read_count'] if previous else 0)
    cadence = max(1, state['budget']['max_stalls'])
    return {'policy': POLICY, 'read_count': count, 'reads_since_synthesis': since,
        'review_due': since >= cadence, 'cadence': cadence,
        'previous_synthesis': previous,
        'recent_acquisitions': [{'capability': row['operation']['capability'],
            'arguments': deepcopy(row['operation']['arguments']),
            'read': problem_context.child('/observations', row['id']) + '/result',
            'status': row['result'].get('status'),
            **{key: deepcopy(row['result'][key]) for key in
                ('path', 'start_line', 'end_line', 'next_read', 'file_complete') if key in row['result']}}
            for row in reads[-3:]],
        'qualification': 'ACQUISITION_IS_NOT_RESOLUTION;SAME_GLOBAL_BUDGET;NO_FORCED_PLAN_OR_EFFECT'}


def latest_delivery(state):
    """The selected bounded read is input, not just its first preview lines.

    Larger metadata/catalog objects retain an explicit navigable window.
    Source pages and context string pages keep their literal selected bytes.
    Old acquisitions remain addressable; this does not assert model knowledge.
    """
    if not state.get('observations'):
        return None
    row = next((r for r in reversed(state['observations']) if
        r['operation']['capability'] in {'source.read', 'source.search', 'context.read'}), None)
    if row is None:
        return None
    # A selected page belongs to the response to that read. Once a later
    # operation changes the work/phase, do not inject it into every future
    # role as if it were freshly requested current source. In particular a
    # worker may already have changed those original bytes. Retained reads
    # remain explicitly addressable; this makes no claim of model memory.
    after=state['observations'][state['observations'].index(row)+1:]
    if any(item['operation']['capability'] not in {
            'decision_contract','reasoning_result','cognitive_input_admission'} for item in after):
        return None
    ref = problem_context.child('/observations', row['id']) + '/result'
    result = deepcopy(row['result'])
    from .problem_generation import enabled,navigation_view
    if enabled(state) and result.get('source_navigation'):
        result['source_navigation']=navigation_view(result['source_navigation'],ref+'/source_navigation')
    from .store import canonical
    if len(canonical(result)) > 14000:
        result = problem_context.window(result, ref, 12000)
    delivery={'observation_ref': row['id'], 'capability': row['operation']['capability'],
        'read': ref, 'result_digest': digest(row['result']), 'result': result,
        'qualification': 'LITERAL_SELECTED_TOOL_INPUT;ARCHIVAL_COVERAGE_IS_NOT_MODEL_KNOWLEDGE_OR_PROOF'}
    # Navigation is part of the retained read's delivery even when the next
    # complete page fits without invoking the size-reduction view.
    from .problem_saas_context import _following_search_read
    following=_following_search_read(state,delivery)
    if following is not None:
        delivery['following_read']=following
        delivery['following_delivery']='SIBLING_MATCHES_UNREAD;OPTIONAL_NAVIGATION'
    return delivery


def subject_view(core):
    """One existing intake view: declared ownership, never runtime proof."""
    semantic={key:deepcopy(core[key]) for key in ('identity','name','kind','function','boundary',
        'composition','inputs','outputs') if key in core}
    roles={row['path']:row['role'] for row in core.get('sources',[])
        if type(row) is dict and type(row.get('path')) is str and type(row.get('role')) is str}
    from .store import canonical
    if roles and len(canonical(roles))<=300:semantic['source_roles']=roles
    elif roles:semantic['source_roles_read']='/input_context/subject/core/sources'
    if core.get('execution')=='UNKNOWN':semantic['execution']='UNKNOWN'
    return semantic


def planning_projection(state, supplied):
    """Reserve the small coordinator's input for intent and selected facts.

    Catalog schemas and repeated owner projections are navigable metadata,
    not another copy of the selected source page. No goal, frozen predicate
    or operator context is shortened. This same representation precedes the
    exact transport measurement and the eventual invocation.
    """
    kept = ('goal', 'reference_frame', 'budget_remaining', 'context_digest',
        'focus_ids', 'required_outputs', 'acceptance_policy', 'provider_observations',
        'reconnaissance', 'strategy_feedback','perceptual_context','delivery_contract','bound_subject')
    value = {key: deepcopy(supplied[key]) for key in kept if key in supplied}
    value['goal'] = state['goal']
    value['input_context'] = {
        'operator_context': deepcopy(state.get('context', {}).get('operator_context', {})),
        'selection': deepcopy(state.get('context', {}).get('selection')),
        'source_index': [{'path': row['path']} for row in state.get('context', {}).get('source_index', [])
            if type(row) is dict and type(row.get('path')) is str][:64],
        'read': '/input_context',
        'qualification': 'INDEX_ONLY;OPERATOR_CONTEXT_LITERAL;ARCHIVE_IS_NOT_MODEL_KNOWLEDGE'}
    if state.get('context',{}).get('architecture_model'):
        value['input_context']['architecture_model']=deepcopy(state['context']['architecture_model'])
    if state.get('context',{}).get('construction_contract'):
        value['input_context']['construction_contract']=deepcopy(state['context']['construction_contract'])
    core=(state.get('context',{}).get('subject') or {}).get('core') or {}
    from .problem_generation import enabled as generation_enabled
    semantic=(subject_view(core) if generation_enabled(state) and not supplied.get('plan_review_focus') else
        {key:deepcopy(core[key]) for key in ('identity','name','kind','function','boundary',
            'composition','inputs','outputs') if key in core})
    if semantic:value['input_context']['selected_subject']=semantic
    subject=(state.get('source_workflow') or {}).get('artifact_id')
    if subject:value['source_workspace']={'artifact_id':subject,'read':'/problem/source_workspace'}
    value['retained_inputs'] = {'observations': '/observations', 'artifacts': '/artifacts',
        'recovery': '/problem/recovery', 'knowledge': '/problem/knowledge',
        'qualification': 'INDEX_ONLY;NOT_DELIVERED_OR_PROOF'}
    latest_status = ([{'capability': row['operation']['capability'],
        'status': row['result'].get('status'), 'reason': row['result'].get('reason'),
        'read': problem_context.child('/observations', row['id']) + '/result'}
        for row in state.get('observations', [])[-1:]])
    if latest_status:value['latest_status']=latest_status
    if state.get('briefs'):
        value['hypothesis_history']={'read':'/problem/briefs',
            'qualification':'HISTORICAL_INFER;REASSESS_USING_FULL_GOAL_AND_SELECTED_FACTS'}
    return value


def reasoning_projection(state, supplied):
    """Keep execution-specific contracts; index duplicate display metadata."""
    value=deepcopy(supplied)
    for key in ('nodes','other_node_ids','semantic_context','context_index','capabilities','repair_interface'):
        value.pop(key,None)
    value['recent_observations']=[{
        'capability':row['operation']['capability'],'status':row['result'].get('status'),
        'read':problem_context.child('/observations',row['id'])+'/result'}
        for row in state.get('observations',[])[-3:]]
    value['input_context']=planning_projection(state,supplied)['input_context']
    if 'last_brief' in value:
        value['last_brief']={'read':'/problem/briefs',
            'qualification':'HISTORICAL_HYPOTHESIS;REASSESS_USING_CURRENT_FACTS_AND_FULL_GOAL'}
    frame=value.get('repair_frame')
    if frame:
        value['repair_frame']={key:deepcopy(frame[key]) for key in
            ('read','pinned_ranges','source_inventory','unresolved_obstacles','range_policy') if key in frame}
    return value


def construction_frontier(state):
    """Show declared file work separately from current candidate contents.

    A retained file is not an integration and an original disk read is not a
    draft read. These are structural owner facts, never a semantic verdict.
    """
    if not problem_agenda.enabled(state):return None
    rows=[]
    originals={p for p,pin in state.get('source_pins',{}).items() if pin is not None}
    originals.update(row['path'] for row in state.get('context',{}).get('source_index',[])
        if type(row) is dict and type(row.get('path')) is str)
    for observation in state.get('observations',[]):
        if observation['operation']['capability']=='source.discover':
            originals.update(row['path'] for row in observation['result'].get('items',[])
                if row.get('kind')=='file' and type(row.get('path')) is str)
    for index,row in enumerate(problem_agenda.view(state)['obligations']):
        if row['kind']!='IMPLEMENTATION' or not row.get('paths'):continue
        key=row['artifact_id'];artifact=state.get('artifacts',{}).get(key,{})
        drafts={c['path'] for c in artifact.get('value',{}).get('changes',[])}
        paths=[]
        for selected in row['paths']:
            item={'path':selected,'in_candidate':selected in drafts}
            if selected in drafts:
                item['read']={'path':selected,'artifact_id':key,'limit':4000}
            elif selected in originals:
                item['read']={'path':selected,'limit':4000}
            else:item['basis']='INTENDED_OUTPUT_NOT_OBSERVED_AS_EXISTING_INPUT'
            paths.append(item)
        description=row['description']
        attempt=last_work_attempt(state,row)
        rows.append({'obligation_id':row['id'],'artifact_id':key,'status':row['status'],
            'description':description if len(description)<=200 else {
                'read':'/problem/goal_agenda/obligations/'+str(index)+'/description',
                'characters':len(description),'qualification':'INDEX_ONLY;READ_BEFORE_SEMANTIC_USE'},'paths':paths,
            **({'last_worker_attempt':attempt} if attempt else {})})
    return {'work':rows,'qualification':'DECLARED_SCOPE_AND_CANDIDATE_MEMBERSHIP;NOT_SEMANTIC_COMPLETION',
        'instruction':'Select source.worker.sources for the files actually edited by its task. Read the needed existing input first when its exact range is unavailable. Keep earlier draft files on the same artifact; integration in another file requires selecting that other file. A rejected/failed last_worker_attempt is unresolved work even when status=PROPOSED reports source availability. Narrow that work to necessary captured files/ranges or revise its model-derived scope. Repeating another successful work item does not resolve this failure.'} if rows else None


def construction_missing(state, key, *, evidence_ids=()):
    """Block absent inputs, without making a check wait for its dependents.

    An explicit model DAG can put later work after an intermediate evidence
    obligation. Requiring that later work before designing the check creates
    a host-induced deadlock. Only those transitive dependents are excluded;
    unrelated missing work and every failed input attempt still block. This
    changes neither obligation status nor candidate closure/publication.
    """
    dependents=set(evidence_ids)
    if dependents:
        rows=(state.get('goal_agenda') or {}).get('obligations',[])
        if not dependents<=set(row['id'] for row in rows if row['kind']=='EVIDENCE' and row.get('artifact_id')==key):
            raise ValueError('PROBLEM_VERIFICATION_FRONTIER_EVIDENCE_REQUIRED')
        while True:
            expanded=dependents|{row['id'] for row in rows if set(row.get('depends_on',[]))&dependents}
            if expanded==dependents:break
            dependents=expanded
    return any(row['kind']=='IMPLEMENTATION' and row.get('artifact_id')==key
        and row['id'] not in dependents
        and row.get('paths') and (row['status']!='PROPOSED' or work_attempt_blocked(state,row))
        for row in problem_agenda.view(state)['obligations'])


def last_work_attempt(state, row):
    """An exact work refusal is not implementation availability or completion.

    The operation's owner marker is captured before the worker call. A later
    work revision cannot inherit either its negative or positive status.
    """
    declared=next((item for item in (state.get('goal_agenda') or {}).get('obligations', [])
        if item['id']==row['id']),None)
    if declared is None:return None
    pin=digest(declared)
    for observed in reversed(state.get('observations', [])):
        op=observed['operation'];args=op.get('arguments',{});result=observed['result']
        if (op['capability']!='source.worker' or args.get('obligation_id')!=row['id']
                or args.get('artifact_id')!=row.get('artifact_id')
                or op.get('work_obligation_digest')!=pin
                or not observed.get('observer','').startswith('deterministic:')):continue
        return {'status':result.get('status'),'reason':result.get('reason'),
            'needs':deepcopy(result.get('needs',[])),
            'selected_sources':deepcopy(args.get('sources',[])),
            'read':problem_context.child('/observations', observed['id'])+'/result',
            'qualification':'EXACT_WORK_ATTEMPT;SOURCE_AVAILABILITY_IS_NOT_IMPLEMENTATION_OR_GOAL_PROOF'}
    return None


def work_attempt_blocked(state, row):
    attempt=last_work_attempt(state,row)
    return bool(attempt and (attempt['status'] not in {'PROPOSED','NO_CHANGES_PROPOSED'} or attempt['needs']))


def constrain_read_grammar(schema, working_set):
    """A selected page fits the small cognitive role; public ports stay intact."""
    if working_set.get('read_delivery_policy')!=POLICY:
        return schema
    value=deepcopy(schema)
    retained=[]
    selected=working_set.get('input_focus') or {}
    prerequisite=selected.get('obligation') or {}
    for option in value['properties']['operation']['oneOf']:
        name=option['properties']['capability']['enum'][0]
        arguments=option['properties']['arguments']
        if name=='source.worker' and working_set.get('worker_provider_choices'):
            for variant in arguments.get('oneOf',[arguments]):
                variant['properties']['provider']={'type':'string','enum':list(working_set['worker_provider_choices'])}
        if prerequisite.get('kind')=='SOURCE' and name in {'source.read','source.search'}:
            from .problem_tools import path
            target=path(prerequisite['target'])
            candidates=working_set.get('input_source_artifact_ids',[])
            for variant in arguments.get('oneOf',[arguments]):
                variant['properties']['path']={'type':'string','enum':[target]}
                if selected.get('source_basis')=='CURRENT_CANDIDATE':
                    variant['properties']['artifact_id']={'type':'string','enum':list(candidates)}
                    if 'artifact_id' not in variant['required']:variant['required'].append('artifact_id')
            if selected.get('source_basis')=='CURRENT_CANDIDATE' and not candidates:continue
        elif prerequisite.get('kind')=='CAPABILITY' and name=='capability.discover':
            arguments['properties']['id']={'type':'string','enum':[prerequisite['target']]}
            arguments['required']=['id']
        if name=='source.check' and not working_set.get('verification_focus'):
            # Syntax checking accepts only the retained candidate identity.
            # Generated code in an unused configuration is not a write API.
            arguments=option['properties']['arguments']
            for key in ('configuration','behavior_provider','obligation_ids'):
                arguments['properties'].pop(key,None)
            arguments['required']=['artifact_id']
        if name=='source.discover' and working_set.get('source_directory_choices') is not None:
            choices=working_set['source_directory_choices']
            if not choices:continue
            from .problem_tools import _initial_argument_choices,catalog
            option['properties']['arguments']=_initial_argument_choices(catalog(),name,choices)
        retained.append(option)
        if ((working_set.get('input_focus') or {}).get('source_basis')=='PINNED_ORIGINAL'
                and name in {'source.read','source.search'}):
            # A stable original observation avoids invalidating this input
            # whenever another draft path changes. New-file reads keep the
            # current-candidate port because their original is absent.
            for variant in arguments.get('oneOf',[arguments]):
                variant.get('properties',{}).pop('artifact_id',None)
                variant['required']=[key for key in variant.get('required',[]) if key!='artifact_id']
        if name not in {'source.read','context.read'}:
            continue
        if 'oneOf' in arguments:
            continue  # Exact initial owner cursors already include this bound.
        page_limit=working_set.get('read_page_limit',4000)
        from .problem_input_limits import LOCAL_SOURCE_PAGE_CHARACTERS
        if page_limit not in {1500,4000,LOCAL_SOURCE_PAGE_CHARACTERS}:raise ValueError('PROBLEM_READ_PAGE_PROJECTION')
        arguments['properties']['limit']={'type':'integer','minimum':1,'maximum':page_limit}
        if 'limit' not in arguments['required']:arguments['required'].append('limit')
    value['properties']['operation']['oneOf']=retained
    return value
