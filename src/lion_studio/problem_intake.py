"""Read/plan role projection, independent of a construction worker's inventory.

The source owner remains the scope and path validator. Suggestions are not a
whitelist: listing another directory cannot remove the operator's sources from
the read grammar. Retained listings are indexes, never claims of code coverage.
"""
from copy import deepcopy

from . import problem_context, problem_plan, problem_reconnaissance, problem_recovery

POLICY = 'SCOPED_INTAKE_NAVIGATION_V1'
INSTRUCTION = (
    'Return JSON decision brief {focus,core:{actor,relation,object,order,threshold_or_void,unknown},'
    'hypothesis,counter_hypothesis,falsifier,operation:{capability,arguments,role}}. '
    'The operator goal is a work request: inspect and design the requested result. Missing edit text is not missing intent. ' 
    'Use the FULL goal and frozen criteria. selected_sources are the operator-selected implementation inputs; '
    'inspect relevant actual code before searching unrelated directories. Suggestions are not a whitelist. ' 
    'Read meaningful source pages: use limit=1500 for an initial source.read, not limit=1; a character is not code understanding. '
    "Partition source work by observed code ownership, not filenames; inspect declarations or keep cooperating files together when ownership is unresolved. "
    'source.read and source.search take a FILE path; source.discover lists a DIRECTORY and never reads code. '
    'Choose one bounded read/search answering a specific unknown, or goal.plan when future work and acceptance '
    'can be described. A plan is not completed work. source groups actual changed/new files; '
    'The typed goal.plan port is already registered; catalog enumeration is not a planning prerequisite. '
    'data groups only requested non-file outputs; evidence describes observable post-construction results. '
    'For source: work constructs candidate content, not host phases. Evidence tests that candidate BEFORE independent review and publication/readback. '
    'The host owns those phases; do not make candidate readiness depend on an already published file or a prior final review. '
    'Do not enumerate the whole project to acknowledge it. No proposal, read or model agreement grants proof or authority.')
SAAS_INSTRUCTION = 'JSON per decision_port; omit *. FULL goal+criteria fixed. Inspect selected_sources. goal.plan: source=changed files; data=requested non-file output; evidence=observable outcomes. read/search FILE; discover DIRECTORY. Code roles: read declarations or group files if unsure. Test candidate BEFORE host review/publication/readback; never depend on them. Proposals/reads: no proof/authority.'
ACQUISITION_INSTRUCTION = (
    'Return JSON per decision_port for the FULL goal and frozen criteria. This role acquires selected input before design. '
    'Choose one shown interface: source.read on a selected FILE with limit=1500, source.search on a selected FILE, '
    'or context.read for an exact retained subject/input address. Source paths are addresses, not claims that code was read. '
    'An unattempted file is not observed missing or inaccessible. When stop_admission requires an owner acquisition outcome, '
    'problem.defer is not admitted. An actual retained missing/stale/failed acquisition permits the shown recovery or '
    'deferral choice; it proves neither source content nor goal completion. Preserve exact subject/version and source pins. '
    'No code patch, invented source facts, execution, proof or authority.')

DESIGN_INSTRUCTION = (' In goal.plan work.description give a concrete solution sketch: changed producer/consumer, '
    'algorithm or event/state behavior, and existing behavior to preserve. Evidence must discriminate that solution '
    'from the current defect. A selected subcomponent may belong to a parent view: establish ownership in actual code '
    'before changing it. A sketch is a model proposal, never observed execution.')
GENERATION_INSTRUCTION = INSTRUCTION + DESIGN_INSTRUCTION
GENERATION_SAAS_INSTRUCTION = 'JSON per decision_port; FULL goal+criteria fixed. Read actual selected code. goal.plan source=changed/new files, data=non-file results. work.description=concrete mechanism+owner+preserved behavior; evidence=observable falsifier BEFORE publication. read/search FILE; discover DIRECTORY. Consumer names do not establish ownership. No proof/authority from sketches.'


def packet(state, supplied, provider, representation_level=0):
    from .problem_solving import INITIAL_PLAN_ACTIONS, capability_registration, initial_source_directories, discovered_capability_ids
    from .problem_decision import feedback
    binding = problem_plan.bind(state)
    base = problem_reconnaissance.planning_projection(state, supplied)
    value = {key: deepcopy(base[key]) for key in ('goal', 'input_context', 'budget_remaining') if key in base}
    value['reference_frame'] = {'criteria': deepcopy(state['criteria'])}
    from .problem_generation import enabled as generation_enabled
    if generation_enabled(state):
        from .problem_host_protocol import view as host_protocol
        value['host_protocol']=host_protocol(state)
    if generation_enabled(state):value['requested_product']=state.get('delivery_mode','SOURCE_CHANGE')
    value['focus_ids'] = list(state['nodes'])
    value['allowed_action_ids'] = list(INITIAL_PLAN_ACTIONS)
    value['intake_navigation_policy'] = POLICY
    value['read_delivery_policy'] = problem_reconnaissance.POLICY
    value['selected_sources'] = [dict(path=row['path']) for row in state.get('context', {}).get('source_index', [])
        if type(row) is dict and type(row.get('path')) is str]
    value['input_context'].pop('source_index', None)  # Same literal paths survive once in selected_sources.
    value['retained_inputs'] = {'context': '/input_context', 'observations': '/observations',
        'source_inventory': '/problem/recovery/source_inventory'}
    entries = {row['id']: row for row in state['catalog']}
    value['interfaces'] = {name: (problem_recovery.compact_interface(name,entries[name]['input_schema'])
        if name in {'context.read','source.worker'}else problem_recovery.compact_schema(entries[name]['input_schema']))
        for name in INITIAL_PLAN_ACTIONS if name != 'goal.plan'}
    from .problem_generation import enabled as generation_enabled
    from .problem_input_limits import LOCAL_SOURCE_PAGE_CHARACTERS
    # Intake acquires a literal bounded page, not an entire worker file.
    # Larger pages stay available through explicit public reads later.
    page_limit=1500 if generation_enabled(state) else 4000
    value['read_page_limit']=page_limit
    value['interfaces']['source.read'] = {'path*': 'existing relative FILE path',
        'offset': 'integer>=0', 'limit*': 'integer 1..'+str(page_limit), 'refresh': 'boolean'}
    value['interfaces']['goal.plan'] = problem_recovery.compact_schema(problem_plan.schema(binding))
    if generation_enabled(state):
        value['initial_model_port']={'read':'/problem/initial_plan_port/schema',
            'qualification':'source/data GROUPS;NOT_PUBLIC_OWNER_obligations'}
    if provider == 'LOCAL':
        from .problem_generation import enabled as generation_enabled
        if generation_enabled(state):value['operation_subjects']={'discovered_capability_ids':discovered_capability_ids(state)}
        value['initial_plan_binding'] = binding
        # A listing takes a known directory cursor, never a selected file.
        # File reads remain open to every safe project path (no 64-file cap).
        value['source_directory_choices'] = initial_source_directories(state)
    else:
        value['initial_plan_binding_digest'] = binding['binding_digest']
        value.pop('read_delivery_policy', None)
        value.pop('intake_navigation_policy', None)
        # Factor the two identical data-group declarations. This readable
        # representation preserves the same total-group rule and owner port.
        port = value['interfaces']['goal.plan']
        if 'oneOf' in port:
            source = port['oneOf'][0]['source*']
            data = port['oneOf'][1]['data*']
            value['interfaces']['goal.plan'] = {'source*': {'oneOf':[source,{'type':'null'}]}, 'data*': data,
                'group_rule': '1..16 groups total; source counts as one; source=null requires data>=1'}
            value['interfaces']['goal.plan']['data*']['count'][0] = 0
        from .problem_prompt_view import decision_port
        value['decision_port'] = decision_port(value['focus_ids'])
        for key in ('hypothesis*', 'counter_hypothesis*', 'falsifier*'):
            value['decision_port'][key] = 'string'
        value['decision_port']['core*'] = {key: 'string' for key in value['decision_port']['core*']}
    recon = problem_reconnaissance.view(state)
    if recon and (provider == 'LOCAL' or recon['read_count']):
        # Exact previous interpretation stays readable; it is INFER, not an
        # ever-growing second transcript inside every future prompt.
        value['reconnaissance'] = {key: deepcopy(recon[key]) for key in
            ('policy', 'read_count', 'reads_since_synthesis', 'review_due', 'cadence')}
        if recon['previous_synthesis']:
            value['reconnaissance']['previous_synthesis_read'] = '/problem/briefs'
    delivery = problem_reconnaissance.latest_delivery(state)
    if delivery is not None:
        value['latest_tool_result'] = delivery
    elif state.get('observations'):
        # Navigation needs the selected listing's actual paths, not only its
        # OBSERVED status. Metadata hashes/byte counts remain at the exact ref.
        row = next((item for item in reversed(state['observations']) if item['operation']['capability']
            not in {'cognitive_input_admission', 'reasoning_result', 'decision_contract'}), state['observations'][-1])
        if row['operation']['capability'] == 'source.discover':
            result = row['result']
            value['latest_listing'] = {key: deepcopy(result[key]) for key in
                ('status', 'path', 'offset', 'limit', 'total') if key in result}
            value['latest_listing']['paths'] = [[item.get('path'), item.get('kind'), item.get('readonly')]
                for item in result.get('items', [])]
            value['latest_listing']['read'] = problem_context.child('/observations', row['id']) + '/result'
            value['latest_listing']['qualification'] = 'PATH_INDEX_ONLY;FILE_CONTENT_NOT_READ'
        else:
            value['latest_observation'] = problem_context.observation(row, 650)
            if row['operation']['capability']=='capability.discover':
                # Registration and role admission are different facts. Do not
                # make a blocked tool's full execution schema the next input
                # prerequisite for describing a future plan.
                result=row['result']
                from .problem_generation import enabled as generation_enabled
                if generation_enabled(state) and result.get('current_admission')=='PLAN_REQUIRED':
                    value['latest_observation']={
                        'capability':'capability.discover',
                        'status':result.get('status'),'requested_id':result.get('requested_id'),
                        'current_admission':'PLAN_REQUIRED','next':'goal.plan',
                        'read':problem_context.child('/observations',row['id'])+'/result',
                        'qualification':'REGISTERED_BUT_NOT_ADMITTED;PLAN_FUTURE_OUTCOMES_USING_CURRENT_GOAL_PLAN_INTERFACE;DISCOVERY_DID_NOT_EXECUTE_WORK'}
    # Failed transport preflights do not replace the last actual source result.
    if not delivery and 'latest_listing' not in value:
        for row in reversed(state.get('observations', [])):
            if row['operation']['capability'] == 'source.discover':
                value['last_listing_read'] = problem_context.child('/observations', row['id']) + '/result'
                break
    from .problem_generation import source_inspection_required
    if source_inspection_required(state):
        value['allowed_action_ids'].remove('goal.plan')
        value['interfaces'].pop('goal.plan',None)
        # Exact selected text is already addressable. Directory enumeration
        # cannot discharge this prerequisite; restore it after acquisition or
        # an observed absence, rather than spending steps listing that path.
        if 'source.discover' in value['allowed_action_ids']:
            value['allowed_action_ids'].remove('source.discover')
            value['interfaces'].pop('source.discover',None)
        # This role already receives the exact admitted read interfaces.
        # Enumerating unrelated construction tools cannot acquire selected code.
        value['allowed_action_ids'].remove('capability.discover')
        value['interfaces'].pop('capability.discover',None)
        value.pop('initial_plan_binding',None)
        value.pop('source_directory_choices',None)
        value['intake_prerequisite']={
            'status':'CURRENT_SELECTED_SOURCE_CONTENT_REQUIRED',
            'next':'source.read or source.search on a selected text source; listing is not content',
            'qualification':'INTAKE_ONLY;ONE_BOUNDED_CURRENT_ACQUISITION;NOT_GOAL_EVIDENCE'}
        value.get('latest_observation',{}).pop('next',None)
        from .problem_generation import source_acquisition_unattempted
        if source_acquisition_unattempted(state):
            # Available addresses are not evidence of availability or absence.
            # Ask the source owner once before permitting an inferred stop;
            # no operation, source content or independent review is fabricated.
            value['allowed_action_ids'].remove('problem.defer')
            value['interfaces'].pop('problem.defer',None)
            value['intake_prerequisite']['stop_admission']='OWNER_ACQUISITION_OUTCOME_REQUIRED'
            value['intake_prerequisite']['qualification']='INTAKE_ONLY;UNATTEMPTED_SELECTED_INPUT_IS_NOT_OBSERVED_ABSENCE;NOT_GOAL_EVIDENCE'

    # This planning role receives every admitted interface verbatim. Catalog
    # enumeration adds neither source facts nor a new planning permission.
    # Keep the public discovery capability and later worker roles untouched.
    if generation_enabled(state) and 'capability.discover' in value['allowed_action_ids']:
        value['allowed_action_ids'].remove('capability.discover')
        value['interfaces'].pop('capability.discover', None)
    if provider=='LOCAL':value['intake_catalog_delivery'] = 'EXACT_ADMITTED_INTERFACES_ALREADY_DELIVERED;NO_ENUMERATION_PREREQUISITE'
    listing = value.get('latest_listing')
    if generation_enabled(state) and listing and len(listing['paths']) > 12:
        # This is an automatic index, never a selected code/context page.
        # The original result remains at its exact owner address.
        count = len(listing['paths'])
        listing['paths'] = listing['paths'][:12]
        listing['index_window'] = {'shown': 12, 'retained_count': count,
            'remaining_read': listing['read'] + '/items', 'offset': 12,
            'limit': 12, 'delivery': 'PARTIAL_PATH_INDEX;REMAINING_ITEMS_NOT_DELIVERED'}
    value['capability_registration'] = capability_registration(state, value['allowed_action_ids'])
    if provider == 'SAAS' and representation_level >= 6:
        registration = value['capability_registration']
        registration.pop('registered_ids', None)
        registration.pop('qualification', None)
        registration['registered_catalog'] = {'capability': 'capability.discover', 'arguments': {}}
        registration['construction'] = {key: registration['construction'][key]
            for key in ('registered', 'current_admission')}
    rejected = feedback(state)
    if rejected is not None:
        value['decision_feedback'] = rejected
    if provider == 'SAAS' and representation_level >= 8:
        from .problem_role_context import indexed_owner_context
        value['input_context'] = indexed_owner_context(value['input_context'])
        if 'selection' in value['input_context']:
            value['input_context'].pop('selection')
            value['input_context']['selection_read']='/input_context/selection'
        value.pop('reconnaissance',None) # Automatic cadence; no literal source or operator input.
        if 'latest_listing' in value:
            listing=value['latest_listing']
            value['latest_listing']={key:deepcopy(listing[key]) for key in ('status','path','offset','total','read') if key in listing}
            value['latest_listing']['delivery']='UNREAD_PATH_INDEX;READ_ITEMS_BEFORE_USING_PATHS'
        if ((value.get('latest_observation') or {}).get('capability')=='capability.discover'
                and value['latest_observation'].get('current_admission')!='PLAN_REQUIRED'):
            # Catalog windows can spend the entire budget indexing just one
            # authority flag. This is automatic metadata, not a selected
            # source/context page. Keep its exact observed status and read,
            # openly unread; registered contracts and role scope stay pinned.
            observed=value['latest_observation']
            value['latest_observation']={key:deepcopy(observed[key]) for key in
                ('ref','capability','read','status','epistemic_class') if key in observed}
            value['latest_observation']['delivery']='UNREAD_CATALOG_INDEX;READ_CONTRACT_BEFORE_SEMANTIC_USE'
        # The selected tool result stays literal. Interfaces not used in this
        # view remain discoverable through the same registered owner API.
        visible=(('source.read','source.search','context.read') if value.get('intake_prerequisite')
            else ('goal.plan','context.read'))
        if value.get('intake_prerequisite') and 'problem.defer' in value['interfaces']:
            visible=(*visible,'problem.defer')
        value['interfaces'] = {key: value['interfaces'][key] for key in visible}
        value['other_interfaces'] = ({'read':'/problem/catalog',
            'qualification':'PUBLIC_OWNER_CATALOG;goal.plan uses initial_model_port'} if generation_enabled(state)
            else {'capability':'capability.discover','arguments':{}})
        value['capability_registration'] = {key: value['capability_registration'][key]
            for key in ('phase', 'current_role_allowed_ids')}
        value.pop('allowed_action_ids', None)
        value.pop('initial_plan_binding_digest', None)
        if 'selected_subject' in value['input_context']:
            value['input_context'].pop('selected_subject')
            value['input_context']['selected_subject_read'] = '/input_context/subject'
        value['input_context'].pop('qualification', None)
        value['retained_inputs'] = {'context': '/input_context', 'observations': '/observations'}
    if generation_enabled(state):
        value['source_facts_policy']='Read actual component code; model paths/CSS/geometry are hypotheses. Resolve ownership by read/search, not invented filenames. source.work builds code; data=non-file result.'
    return value
