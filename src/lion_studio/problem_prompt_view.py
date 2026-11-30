"""Typed cognitive carriers and navigable views, never execution contracts.

The public decoder and tool owners remain the validators. A small transport
packet may index retained state, but cannot shorten operator intent, supply a
model decision, claim an unread value was delivered, or create new authority.
"""
from copy import deepcopy

from . import problem_context, problem_kernel, problem_recovery
from .store import digest


def decision_port(focus_ids):
    """Project the actual required decoder fields, including their types.

    Listing field names alone let an unconstrained provider put a paragraph
    in focus, turn core into text, or invent action_id. Derive the carrier
    from the same owner schema instead of maintaining another example.
    """
    schema = problem_kernel.response_schema()
    schema['properties'] = {name: schema['properties'][name] for name in schema['required']}
    schema['properties']['focus'] = {'type': 'string', 'enum': list(focus_ids)}
    schema['additionalProperties'] = False
    schema['properties']['core']['additionalProperties'] = False
    port = problem_recovery.compact_schema(schema)
    # An enum shorthand ["root"] was read as an output array by a real SaaS
    # call. A typed enum is distinct from the value the model must produce.
    port['focus*'] = {'type': 'string', 'enum': list(focus_ids)}
    return port


PLAN_REVIEW_INSTRUCTION = (
    'Return JSON matching decision_port; omit *. Review FULL goal+frozen_criteria against derived_plan rows/columns. '
    'SOURCE=changed/new files; DATA/REPORT=non-file outputs, represented as kind IMPLEMENTATION without paths; DATA is not a kind. Evidence=observable end states after construction; '
    'reads/plans are not implementation or proof. Read indexed meanings first. '
    'goal.inspect needs exact plan_digest, assessment, verdict ACCEPT|REVISE|NEEDS_INPUT. '
    'Correct existing IDs via goal.revise; add missing duties via goal.plan. Repair prior negative assessment. '
    'No effect authority.')

CRITIC_INSTRUCTION = (
    'Return JSON per decision_port (omit *). Assess FULL goal+frozen_criteria and derived_plan; '
    'row edges are not API IDs. Future duties are not failed tests. Never claim proof/effect.')


def plan_review_packet(state, supplied):
    """Lossless table of the exact model plan, without duplicate bindings.

    The complete owner scope remains pinned on the call separately. IDs and
    all displayed declaration values survive once in a column-labelled table.
    Indexed long descriptions remain explicitly unread, exactly as before.
    """
    from . import problem_reconnaissance
    value = {key: deepcopy(supplied[key]) for key in (
        'goal', 'frozen_criteria', 'focus_ids', 'allowed_action_ids',
        'budget_remaining', 'previous_assessment', 'plan_review_mode') if key in supplied}
    original = supplied['derived_plan']
    columns = list(dict.fromkeys(key for row in original['obligation_index'] for key in row))
    value['derived_plan'] = {key: deepcopy(original[key]) for key in original if key != 'obligation_index'}
    value['derived_plan'].update(columns=columns,
        rows=[[deepcopy(row.get(key)) for key in columns] for row in original['obligation_index']],
        null_cells='ABSENT_FIELDS;DO_NOT_COPY_AS_NULL_ARGUMENTS')
    if supplied.get('plan_review_mode') == 'CRITIC':
        # The critic needs every meaning and relation, not repeated UUIDs.
        # Canonical mutation addresses stay pinned on the call and can be read
        # explicitly. Numeric edges belong to this display, never API args.
        declarations = original['obligation_index']
        declarations=deepcopy(declarations)
        for index,row in enumerate(declarations):
            literal=state['goal_agenda']['obligations'][index]['description']
            if len(literal)<=1000:
                row['description']=literal
                row.pop('read',None)
        positions = {row['id']: index for index,row in enumerate(declarations)}
        columns = list(dict.fromkeys(key for row in declarations for key in row
            if key not in {'id','depends_on'}))
        value['derived_plan'] = {'columns':columns,
            'rows':[[deepcopy(row.get(key)) for key in columns] for row in declarations],
            'dependencies':{str(index):[positions[target] if target in positions else {'owner_id':target}
                for target in row['depends_on']] for index,row in enumerate(declarations) if 'depends_on' in row},
            'null_cells':'ABSENT_FIELDS;DO_NOT_COPY_AS_NULL_ARGUMENTS',
            'owner_ids_read':'/problem/goal_agenda/obligations'}
    value['plan_review_focus'] = {'plan_digest': supplied['plan_review_focus']['plan_digest']}
    value['input_context'] = problem_reconnaissance.planning_projection(state, supplied)['input_context']
    entries = {entry['id']: entry for entry in state['catalog']}
    names = ['capability.discover', 'context.read', 'goal.inspect']
    allowed = set(supplied['allowed_action_ids'])
    value['interfaces'] = {name: problem_recovery.compact_interface(name,entries[name]['input_schema'])
        for name in names if name in entries and (name in allowed or name == 'capability.discover')}
    value['retained_inputs'] = {'agenda': '/problem/goal_agenda',
        'observations': '/observations', 'artifacts': '/artifacts'}
    if supplied.get('plan_review_mode') == 'CRITIC':
        value.pop('retained_inputs', None)
        if value.get('previous_assessment') is None:
            value.pop('previous_assessment', None)
        # This role cannot use the discovery port directly. A full retained
        # plan is navigable through context.read without another catalog copy.
        value['interfaces'].pop('capability.discover', None)
        context = value['input_context']
        if context.get('selection') == (context.get('selected_subject') or {}).get('identity'):
            context.pop('selection', None)  # Same literal subject identity survives once.
    if state.get('observations'):
        row = state['observations'][-1]
        if row['operation']['capability'] not in {'goal.plan','goal.revise','goal.inspect',
                'cognitive_input_admission','reasoning_result','decision_contract'}:
            value['latest_observation'] = problem_context.observation(row, 600)
        delivery = problem_reconnaissance.latest_delivery(state)
        if delivery and delivery['observation_ref'] == row['id']:
            value['latest_tool_result'] = delivery
    return value


def plan_material_basis(state):
    """Control errors and opinions are not new inputs for re-review.

    The owner acquisition ledger deduplicates exact source/context units and
    aliases. A changed plan has a separate review identity. New actual inputs
    may justify reassessment; another timeout, format refusal or opinion may
    not silently turn a repair role back into a critic.
    """
    return digest({'context_digest':state.get('context_digest'),
        'source_pins':state.get('source_pins',{}),
        'artifacts':{key:digest(value) for key,value in state.get('artifacts',{}).items()},
        'acquired_roots':(state.get('knowledge_ledger') or {}).get('roots',{})})


def indexed_packet(state, supplied):
    """Last size representation of current facts, with explicit exact reads.

    The coordinator can choose any admitted action. Long plan/history values
    are openly indexed, not silently delivered as shortened semantic facts.
    A just-selected literal source/context page is retained in full, so an
    indispensable oversized page still receives honest input admission.
    """
    from . import problem_agenda, problem_reconnaissance
    value = {key: deepcopy(supplied[key]) for key in (
        'goal', 'focus_ids', 'reference_frame', 'budget_remaining',
        'delivery_contract','bound_subject','perceptual_context','acceptance_policy', 'criteria_status', 'finish_artifact_ids') if key in supplied}
    value['input_context'] = problem_reconnaissance.planning_projection(state, supplied)['input_context']
    value['retained_inputs'] = {'observations': '/observations', 'artifacts': '/artifacts'}
    full = problem_agenda.view(state)
    value['goal_agenda'] = {'read': '/problem/goal_agenda',
        'planning_required': full['planning_required'], 'revision': full.get('revision', 0),
        'counts': full.get('counts', {}),
        'obligations_read': '/problem/goal_agenda/obligations',
        'qualification': 'INDEX_ONLY;READ_OBLIGATIONS_BEFORE_SEMANTIC_USE'}
    if state.get('observations'):
        row = state['observations'][-1]
        delivery = selected_delivery(state)
        if delivery is not None:
            value['latest_tool_result'] = delivery
        else:
            value['latest_observation'] = problem_context.observation(row, 650)
    frame = problem_recovery.frame(state)
    value['repair_frame'] = {'read': '/problem/recovery'}
    if frame.get('unresolved_obstacles'):
        value['repair_frame']['last_obstacle'] = deepcopy(frame['unresolved_obstacles'][0])
    workflow = state.get('source_workflow') or {}
    if workflow.get('artifact_id'):
        value['source_workspace'] = {'artifact_id': workflow['artifact_id'],
            'read': '/problem/source_workspace',
            'last_delivery': {key: deepcopy(workflow.get('last_delivery', {}).get(key))
                for key in ('status', 'completion', 'needs')}}
        from .problem_worker import input_need
        blocked = {identifier: {'needs':need['needs']} for identifier in workflow.get('input_needs',{})
            if (need:=input_need(state,identifier))}
        if blocked:
            value['source_workspace']['blocked_work'] = blocked
    entries = {entry['id']: entry for entry in state['catalog']}
    names = ['capability.discover', 'context.read']
    names.append('source.read')
    if problem_agenda.closure(state)['ready']:
        names.append('problem.finish')
    value['interfaces'] = {name: problem_recovery.compact_interface(name,entries[name]['input_schema'])
        for name in names if name in entries}
    if 'source.read' in value['interfaces']:
        value['interfaces']['source.read'] = {'path*':'string','start_line':'integer>=1',
            'end_line':'integer>=1','offset':'integer>=0','limit':'integer 1..10000','artifact_id':'string'}
        value['read_page_guidance'] = 'SaaS: select limit<=1500; bytes stay literal. Full API=capability.discover.'
    # Registration is an owner fact; a missing display interface is neither
    # an unavailable capability nor permission to bypass its actual owner.
    value['allowed_action_ids'] = deepcopy(supplied.get('allowed_action_ids',
        [name for name in entries if name != 'source.edit']))
    return value


def bounded_local_packet(state, supplied):
    """Navigate large retained history before admission, without slicing inputs.

    Literal goal/operator context/frozen predicates and the selected source
    page survive. Large working copies/archives are explicitly unread indexes.
    Keep exact grammar controls and selection coordinates so this view cannot
    accidentally widen a worker, artifact or action scope.
    """
    value=indexed_packet(state,supplied)
    controls=('operation_subjects','initial_plan_binding','worker_source_inventory',
        'source_work_bindings','known_source_paths','source_destination_paths','worker_batch_limit',
        'read_delivery_policy','source_directory_choices','initial_source_reads','initial_source_directories',
        'plan_review_focus','data_verification_focus','verification_focus','expected_artifact_ids',
        'decision_protocol','decision_port','construction_frontier','reconnaissance','delivery_contract')
    for key in controls:
        if key in supplied:value[key]=deepcopy(supplied[key])
    if supplied.get('latest_tool_result') is not None:value['latest_tool_result']=deepcopy(supplied['latest_tool_result'])
    frame=supplied.get('repair_frame') or {}
    if frame.get('pinned_ranges'):value['repair_frame']['pinned_ranges']=deepcopy(frame['pinned_ranges'])
    value['projection_qualification']='LITERAL_SELECTED_INPUT_RETAINED;OTHER_ARCHIVES_INDEXED_AND_UNREAD;NO_INFERENCE_OR_EFFECT'
    return value


def observed_provider(state, purpose=None, fallback=None):
    """Actual completed invocation, never preferred or zero-send location."""
    for call in reversed(state.get('calls',[])):
        if (call.get('dispatch_started') is True and call.get('status') in
                {'COMPLETED','TRUNCATED','NO_FINAL_TEXT'} and
                (purpose is None or call.get('purpose')==purpose) and call.get('provider') in {'LOCAL','SAAS'}):
            return call['provider']
    return fallback


def verification_packet(state, supplied):
    """Factor role metadata without changing goal, selected input or grammar.

    Asset previews are automatic, explicitly incomplete views. They can be
    indexed; an actual tool-selected literal page cannot. Binding fields used
    by the trusted generation grammar remain byte-for-byte equivalent.
    """
    value=deepcopy(supplied);allowed=set(value['allowed_action_ids'])
    if 'source.worker' not in allowed:
        for key in ('worker_source_inventory','worker_batch_limit','worker_input_needs',
                'source_work_bindings','source_destination_paths'):
            value.pop(key,None)
    for row in value.get('bound_source_assets',[]):
        if type(row.get('content')) is str and row.get('complete') is False:
            row.pop('content',None);row.pop('complete',None)
            row['delivery']='INDEX_ONLY;USE_READ_FOR_LITERAL_SOURCE'
            # The automatic whole-file routing recipe repeats this row's
            # path and the already-bound current artifact. Keep the exact
            # lookup semantics once; ranged/custom reads remain untouched.
            if (value.get('artifact_id') and row.get('read')=={'capability':'source.read',
                    'arguments':{'path':row.get('path'),'artifact_id':value['artifact_id']}}):
                for key in ('read','sha256','characters'):row.pop(key,None)
                row['delivery']='INDEX_ONLY;source.read(path,artifact_id)'
    delivery=value.get('latest_tool_result');latest=value.get('latest_observation')
    if delivery and latest:
        reference=delivery.get('observation_ref')
        if reference and latest.get('read')==problem_context.child('/observations',reference)+'/result':
            value['latest_observation']={'read':latest['read'],'delivery':'LITERAL_RESULT_AT_latest_tool_result'}
    registration=value.get('capability_registration')
    if registration:value['capability_registration']={key:deepcopy(registration[key]) for key in
        ('phase','current_role_allowed_ids') if key in registration}
    subjects=value.get('operation_subjects',{})
    if 'goal.evidence' not in allowed:subjects.pop('behavior_observation_ids',None)
    if 'source.snapshot' not in allowed:subjects.pop('snapshot_paths',None)
    if 'artifact.propose' not in allowed:
        for key in ('data_artifact_ids','data_kinds'):subjects.pop(key,None)
    if not allowed&{'evidence.check','goal.revise'}:subjects.pop('artifact_value_types',None)
    # The readable schema repeats long closed enums for each checker and
    # condition. Their exact values survive once in verification_focus, and
    # the actual LOCAL grammar is still derived from that complete binding.
    focus=value['verification_focus']
    aliases={name:focus.get(name,[]) for name in ('obligation_ids','source_paths','artifact_ids')}
    def factor(node):
        if type(node) is list:
            for name,items in aliases.items():
                if items and node==items and len(str(node))>80:
                    return 'string enum: verification_focus.'+name
            return [factor(item) for item in node]
        if type(node) is dict:return {key:factor(item) for key,item in node.items()}
        return node
    value['interfaces']=factor(value.get('interfaces',{}))
    # The current and baseline path scopes often are the same literal list.
    # Deliver it once with an explicit equality relation; the trusted owner
    # binding and generation schema were built from the unchanged original.
    from .store import canonical
    paths=focus.get('source_paths');baseline=focus.get('baseline_paths')
    if (type(paths)is list and all(type(path)is str for path in paths)
            and canonical(paths)==canonical(baseline) and len(canonical(paths))>80):
        focus.pop('baseline_paths')
        focus['baseline_paths_same_as_source_paths']=True
    value['verification_projection']='SAME_GENERATION_BINDINGS;INDEXED_AUTOMATIC_PREVIEWS;SELECTED_LITERAL_UNCHANGED'
    return value


def indexed_verification_history(supplied):
    """Alternate view of automatic diagnostics, with exact owner reads.

    Used only after pure size refusal. Generation controls, goal, criteria,
    checker failures and explicitly selected pages remain unchanged. Larger
    retained configurations/deltas are not claimed to have been delivered.
    """
    value=deepcopy(supplied)
    for row in value.get('current_check_attempts',[]):
        if row.get('read') and 'result' in row:
            row['result']={'read':row['read'],'delivery':'INDEX_ONLY;READ_BEFORE_SEMANTIC_USE'}
        if row.get('configuration_read') and 'configuration' in row:
            row['configuration']={'read':row['configuration_read'],
                'delivery':'INDEX_ONLY;READ_BEFORE_REUSING_CONFIGURATION'}
    workspace=value.get('source_workspace') or {}
    if workspace.get('original_delta_read') and 'original_delta' in workspace:
        workspace['original_delta']={'read':workspace['original_delta_read'],
            'delivery':'INDEX_ONLY;READ_BEFORE_REPAIRING_PRIOR_BEHAVIOR'}
    value['verification_history_delivery']='AUTOMATIC_HISTORY_INDEXED;FAILURES_AND_SELECTED_LITERAL_INPUTS_RETAINED'
    return value


def selected_delivery(state, observation_ref=None):
    """Literal selected bytes/values, compact metadata and complete API types.

    Source page content, match content, context values and cursors are never
    sliced here. Omitted source metadata stays at its exact owner reference;
    the worker still captures and validates all current pins independently.
    """
    if not state.get('observations'):
        return None
    row = (next((item for item in state['observations'] if item['id']==observation_ref),None)
        if observation_ref is not None else state['observations'][-1])
    if observation_ref is None:
        from .problem_generation import enabled
        if enabled(state):
            # A pure sizing refusal is not a replacement for the input that
            # was just read. Re-rendering the other provider after recording
            # that refusal must preserve the same selected literal delivery.
            for candidate in reversed(state['observations']):
                if (candidate['operation']['capability']=='cognitive_input_admission'
                        and candidate['result'].get('status')=='INPUT_BUDGET'):
                    continue
                row=candidate;break
    if row is None:return None
    name, result = row['operation']['capability'], row['result']
    if name not in {'source.read', 'source.search', 'context.read', 'capability.discover'}:
        return None
    selected = deepcopy(result)
    if name in {'source.read', 'source.search'} and result.get('status') == 'OBSERVED':
        from .problem_knowledge import current_source
        if not current_source(state, result):
            return None
        selected = {key: deepcopy(result[key]) for key in (
            'status', 'path', 'sha256', 'artifact_id', 'candidate_digest', 'draft_sha256',
            'content', 'matches', 'case_variants', 'needle', 'scope', 'selection', 'start_line', 'end_line',
            'start_offset', 'end_offset', 'next_read', 'next_offset', 'file_complete') if key in result}
    elif name == 'capability.discover' and result.get('capabilities'):
        selected = {'status': result['status'], 'capabilities': [
            {'id': item['id'], 'description': item.get('description'),
             'input': problem_recovery.compact_schema(item['input_schema'])}
            for item in result['capabilities']]}
    delivery={'capability': name, 'observation_ref': row['id'],
        'read': problem_context.child('/observations', row['id']) + '/result',
        'result_digest': digest(result), 'result': selected,
        'qualification': 'SELECTED_INPUT;METADATA_PROJECTED;NOT_ACCEPTANCE_PROOF'}
    from .problem_saas_context import _following_search_read
    following=_following_search_read(state,delivery)
    if following is not None:
        delivery['following_read']=following
        delivery['following_delivery']='SIBLING_MATCHES_UNREAD;OPTIONAL_NAVIGATION'
    return delivery


def indexed_navigation_delivery(delivery):
    """Index owner wrapper metadata, never the selected value or cursor."""
    value=deepcopy(delivery)
    result=value.get('result') or {}
    if (value.get('capability')!='context.read' or result.get('status')!='INDEXED'
            or type(result.get('value')) is not dict
            or result['value'].get('projection')!='WINDOW_OF_RETAINED_VALUE'):
        return value
    return {'read':value['read'],'capability':'context.read',
        **({'result_digest':value['result_digest']}if 'result_digest'in value else{}),
        'result':{key:deepcopy(result[key]) for key in (
            'status','value','cursor','root_ref','read_mode','ordering','page_units',
            'basis_current','source_basis') if key in result},
        'metadata_delivery':'OWNER_METADATA_AT_READ;VALUE_AND_CURSOR_LITERAL'}


def local_generation_projection(source, response_schema):
    """Remove duplicated grammar-control metadata after measured exhaustion.

    The complete trusted response grammar is built from the ORIGINAL LPCL
    first and remains unchanged in the provider request. Literal goal, code,
    selected input, plan meanings and frozen predicates are not shortened.
    This pure alternate view grants no authority and performs no inference.
    """
    from .cognitive_prompt import cognitive_prompt, prompt_data
    from ._vendor.lion_canonical.canonical_run import parse_canonical_run
    import json
    try:
        ast = parse_canonical_run(source)
        instruction = json.loads(ast.global_annotations['COGNITIVE_TASK'][0])
        goal = json.loads(ast.globals['PRIMARY_GOAL'][0])
        address = json.loads(ast.global_annotations['CONTEXT'][0])
        data = prompt_data(source)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if type(address) is not dict or address.get('provider') != 'LOCAL' or type(data) is not dict:
        return None
    controls = ('operation_subjects', 'initial_plan_binding', 'worker_source_inventory',
        'source_work_bindings', 'known_source_paths', 'source_destination_paths',
        'worker_batch_limit', 'read_delivery_policy', 'source_directory_choices',
        'interface_purposes', 'operation_preconditions', 'execution_semantics',
        'decision_port', 'allowed_action_ids')
    removed = {key: deepcopy(data[key]) for key in controls if key in data}
    if not removed:
        return None
    projected = {key: deepcopy(value) for key,value in data.items() if key not in removed}
    registration=projected.get('capability_registration')
    if type(registration) is dict and 'registered_ids' in registration:
        removed['capability_registration.registered_ids']=registration.pop('registered_ids')
        registration['registered_ids_delivery']='INDEX_ONLY;USE_capability.discover_FOR_EXACT_CONTRACTS'
    context=projected.get('input_context')
    if type(context) is dict and context.get('selection') is not None and context['selection']==(context.get('selected_subject') or {}).get('identity'):
        removed['input_context.selection']=context.pop('selection')
        context['selection_delivery']='SAME_LITERAL_AT_input_context.selected_subject.identity'
    # Automatic architecture is retained by the context owner, not an
    # explicitly selected tool page. Read it in bounded context.read windows
    # before design; duplicating all workspace rules here starved code reads.
    contract=(context or {}).get('construction_contract') if type(context) is dict else None
    indexed_contract=False
    if type(contract) is dict and type(contract.get('modules')) is dict and context.get('read')=='/input_context':
        removed['input_context.construction_contract']=deepcopy(contract)
        context['construction_contract']={'read':'/input_context/construction_contract',
            'digest':digest(contract),'source_pin':deepcopy(contract.get('source_pin')),
            'delivery':'INDEX_ONLY;READ_PINNED_RULES_BEFORE_DESIGN_OR_EDIT;NOT_DELIVERED_POLICY_KNOWLEDGE'}
        indexed_contract=True
    binding = {'policy': 'GRAMMAR_CONTROL_VIEW_V1', 'full_data_digest': digest(data),
        'response_schema_digest': digest(response_schema), 'control_metadata_digest': digest(removed)}
    # Digests bind the durable receipt, not the model's semantic work.
    # Repeating three random SHA values consumed scarce context tokens.
    projected['generation_binding'] = {'policy':binding['policy'],
        'response_schema':'UNCHANGED_PROVIDER_RESPONSE_FORMAT',
        'metadata':'EXACT_DIGESTS_IN_OWNER_PROJECTION_RECEIPT'}
    message, contract = cognitive_prompt(instruction, projected,
        mission_id=ast.globals['MISSION_ID'][0], call_id=address['call_id'], provider='LOCAL',
        recipient_kind=address['recipient_kind'], recipient_id=address['recipient_id'],
        scope=address.get('scope'), operator_goal=goal)
    if len(message.encode('utf-8')) >= len(source.encode('utf-8')):
        return None
    return {'message': message, 'receipt': {**binding,
        'original_source_digest': digest(source), 'projected_source_digest': digest(message),
        'projected_data_digest': contract['data_digest'], 'removed_fields': sorted(removed),
        'qualification': ('SAME_TRUSTED_GRAMMAR;SELECTED_LITERAL_INPUTS_RETAINED;AUTOMATIC_POLICY_INDEX_UNREAD;NO_INFERENCE_OR_EFFECT' if indexed_contract else
            'SAME_TRUSTED_GRAMMAR;LITERAL_SEMANTIC_INPUTS_RETAINED;NO_INFERENCE_OR_EFFECT')}}
