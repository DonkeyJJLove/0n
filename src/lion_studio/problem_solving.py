"""Adaptive problem missions over existing HelpMission, model and source owners.

The mission binds a goal, scope, adapters and finite global budget. A changing
agenda is data inside that binding, not a succession of unrelated LPCL starts.
Every model attempt is journaled before dispatch; uncertain outcomes have an
exact readback path. Reading a view never starts a mission or a model call.
"""
from copy import deepcopy
import difflib
from hashlib import sha256
import json
import re
import statistics
from pathlib import Path
from threading import Thread, Event
import time
from uuid import uuid4

from . import problem_kernel as kernel
from .problem_tools import ProblemTools, catalog, path, PURE
from .cognitive_prompt import cognitive_prompt
from .help_mission import HelpMission, HelpPhase, _compile_program
from .source_workspace import SourceMandateRequired
from .store import ConflictError, canonical, digest, now
from .problem_semantics import build as semantic_projection
from . import problem_context
from . import problem_worker
from . import problem_review
from . import problem_recovery
from . import problem_workspace
from . import problem_spans
from . import problem_agenda
from . import problem_plan
from . import problem_generation
from . import problem_reconnaissance
from . import problem_retention

KIND = 'PROBLEM_SOLVING_REQUEST'
PHASES = (
    HelpPhase('BIND_CONTEXT', 'Bind problem, adapters and resource envelope', 'OBSERVE',
              'STUDIO_MODEL_READ', 'NONE', 'TIGER_CONTEXT_BOUND=PASS', 'OBSERVER'),
    HelpPhase('TIGER_SOLVE', 'Adapt hypotheses, agenda and operations from observed results', 'COGNITIVE',
              'STUDIO_TIGER_PROBLEM_LOOP', 'NONE', 'TIGER_LOOP_RESULT_OBSERVED=PASS', 'COORDINATOR'),
    HelpPhase('VERIFY_RESULT', 'Reconcile the retained result and exact available checks', 'VERIFY',
              'STUDIO_CANDIDATE_VERIFY', 'NONE', 'TIGER_RESULT_RECONCILED=PASS', 'VERIFIER'),
    HelpPhase('PUBLISH_RESULT', 'Publish the reviewed artifact or current source plans', 'MUTATE',
              'STUDIO_SOURCE_PLAN_APPLY', 'BOUNDED_LOCAL', 'TIGER_PUBLISHED_RESULT_READBACK=PASS', 'PUBLISHER'),
)

REASONING_INSTRUCTION = (
    'Return one JSON decision brief: focus, core {actor,relation,object,order,threshold_or_void,unknown}, '
    'distinct hypothesis and counter_hypothesis, falsifier, operation {capability,arguments,role}. '
    'Select one registered operation for the FULL operator goal and frozen criteria. '
    'Use current owner subjects and exact interfaces; *=required, lists=enums or bounds. '
    'goal.plan declares implementation and evidence needs; goal.revise explicitly corrects mistaken assumptions. '
    'File work shares one artifact_id; use source.worker with bounded inputs. '
    'CURRENT_FILE is only a bounded whole-file request; otherwise use literal observed ranges or source.search/read. '
    'Views do not whitelist paths. Follow read/next_read and reuse retained results. '
    'Unknown API: capability.discover{id}. Runtime evidence must come from an actual registered checker, never invented JSON state. '
    'Proposals/syntax/names/hashes grant no behavior proof or write authority. '
    'Revise after counterexamples; retain candidates and missing obligations. '
    'Only owner checks, independent review and publication/readback can close the goal. '
    'Keep the same global budget; do not replay an uncertain send or effect.'
)


INITIAL_PLAN_ACTIONS = ['goal.plan','source.discover','source.read','source.search','context.read','capability.discover','problem.defer']
PLAN_REVIEW_POLICY='MODEL_PLAN_REVIEW_V1'
PLAN_REVIEW_ACTIONS=['goal.inspect','goal.revise','goal.plan','context.read','source.discover','source.read','source.search','problem.defer']


def model_plan_review_required(state):
    """An inferred plan assessment is a control prerequisite, never proof."""
    from .problem_analysis import enabled as analysis_enabled
    if analysis_enabled(state):
        # This plan is the frozen report product contract. The actual report
        # still requires observed validation and separate cognitive critique.
        return False
    if state.get('planning_review_policy')!=PLAN_REVIEW_POLICY or not problem_agenda.enabled(state):return False
    current=problem_agenda.view(state)
    if current['planning_required']:return False
    record=state.get('model_plan_reviews',{}).get(current['plan_digest'])
    if type(record) is dict:
        from .problem_plan_review import execution_obstacles
        obstacles=execution_obstacles(state)
        if obstacles and record.get('execution_obstacles_digest')!=digest(obstacles):return True
    return not (type(record) is dict and record.get('plan_digest')==current['plan_digest']
        and record.get('epistemic_class')=='INFER' and record.get('authority_effect')=='NONE'
        and record.get('execution_effect')=='NONE'
        and record.get('verdict','LEGACY_UNCLASSIFIED') in {'ACCEPT','LEGACY_UNCLASSIFIED'})


def capability_registration(state, allowed_ids=None):
    """Separate registered ports from this cognitive role's admission gates.

    A bounded catalog observation can hide its schema list. Registration is
    still an exact owner fact; a planning role's smaller grammar is neither
    absence of the worker nor permission to skip its prerequisites.
    """
    registered=[row['id'] for row in state['catalog']]
    planning=problem_agenda.enabled(state) and problem_agenda.view(state)['planning_required']
    reviewing=model_plan_review_required(state)
    phase='INITIAL_PLAN_REQUIRED' if planning else 'MODEL_PLAN_REVIEW_REQUIRED' if reviewing else 'EXECUTION'
    protocols=problem_workspace.output_protocols(state)
    source_enabled=state.get('delivery_mode')=='SOURCE_CHANGE' or not (protocols['data_output_ids'] and not protocols['source_changes_output_ids'])
    admission=('SOURCE_OUTPUT_NOT_ADMITTED' if not source_enabled else 'PLAN_REQUIRED' if planning
        else 'PLAN_REVIEW_REQUIRED' if reviewing else 'OWNER_BOUND_INPUTS_REQUIRED')
    if allowed_ids is None:
        allowed_ids=INITIAL_PLAN_ACTIONS if planning else PLAN_REVIEW_ACTIONS if reviewing else [
            identifier for identifier in registered if identifier!='source.edit']
    return {'registered_ids':registered,'current_role_allowed_ids':list(allowed_ids),'phase':phase,
        'construction':{'capability':'source.worker','registered':'source.worker' in registered,
            'source_enabled':source_enabled,'current_admission':admission,
            'requires':['SOURCE plan + exact-plan review; bound inputs; provider, pins, budget gates'],
            'new_file_paths':'SAFE_RELATIVE_DESTINATIONS_MAY_BE_DECLARED_BEFORE_EXISTING'},
        'contracts':{'capability':'capability.discover','argument':'id'},
        'qualification':'REGISTRATION_IS_NOT_ROLE_ADMISSION_OR_AUTHORITY'}


def registered_capability_defer_error(state, arguments):
    """A bare assertion cannot turn a known port into a missing capability.

    Other missing inputs, explicit observed boundaries and unknown ports stay
    literal model needs. This guard supplies no plan, retry, effect or proof.
    """
    if state.get('planning_review_policy')!=PLAN_REVIEW_POLICY:return None
    missing=arguments.get('missing')
    if type(missing) is not dict or set(missing)!={'capability'}:return None
    identifier=missing['capability']
    if type(identifier) is not str or not any(row['id']==identifier for row in state['catalog']):return None
    phase=capability_registration(state)['phase']
    return ('PROBLEM_REGISTERED_CAPABILITY_REQUIRES_ADMISSION: '+identifier+'; phase='+phase+
        '; registration is not current role admission; use the actual prerequisites or name the observed boundary')


INITIAL_PLAN_GUIDE = (
    ' INITIAL PLAN: goal.plan describes required results, never completed work. '
    'File creation, edits and documentation changes belong to source={work:[{description,paths}],evidence:[{description}]}, '
    'including files that do not exist yet. source=null ONLY when no files must change. '
    'data=[{artifact_id,work:[{description}],evidence:[{description}]}] is for actual non-file JSON/text results; '
    'a PLAN describing a requested file is not that file. source and data cannot both be empty. '
    'Each evidence describes observable acceptance AFTER the work, not a prerequisite or a claim of success. '
    'The owner derives source identity and links evidence to its parent. Read only unknown source details before planning; '
    'once enough source is known, declare goal.plan instead of rereading it.')

INITIAL_ROLE_INSTRUCTION = (
    'Return JSON matching decision_port; omit required marker *. Use FULL goal+frozen criteria. '
    'Inspect actual code. goal.plan: source=changed/new files; data=non-file results; '
    'source=null only with data. Evidence=post-construction end states. '
    'Only requested results; reads are inputs. '
    'No proposal/read/plan is proof or authority.')


def initial_plan_input(run, instruction, data, provider):
    """Same pure representation before transport measurement and admission."""
    if not problem_agenda.enabled(run) or not problem_agenda.view(run)['planning_required']:
        return instruction,data,None
    binding=problem_plan.bind(run)
    data=(problem_reconnaissance.planning_projection(run,data)
        if run.get('planning_review_policy')==PLAN_REVIEW_POLICY else deepcopy(data))
    if provider=='LOCAL':data['initial_plan_binding']=deepcopy(binding)
    else:
        data.pop('initial_plan_binding',None)
        data['initial_plan_binding_digest']=binding['binding_digest']
    data['allowed_action_ids']=list(INITIAL_PLAN_ACTIONS)
    data['initial_source_reads']=initial_source_reads(run)
    if data['initial_source_reads']==[]:data['allowed_action_ids'].remove('source.read')
    data['initial_source_directories']=initial_source_directories(run)
    if data['initial_source_directories']==[]:data['allowed_action_ids'].remove('source.discover')
    data.setdefault('interfaces',{})['goal.plan']=problem_recovery.compact_schema(problem_plan.schema(binding))
    if run.get('planning_review_policy')==PLAN_REVIEW_POLICY:
        instruction=INITIAL_ROLE_INSTRUCTION
        if provider == 'LOCAL':
            instruction = instruction.replace('matching decision_port',
                'brief {focus,core:{actor,relation,object,order,threshold_or_void,unknown},'
                'hypothesis,counter_hypothesis,falsifier,operation:{capability,arguments,role}}')
            instruction += (' Each source.work item implements actual changed behavior or file content, not just a path declaration. '
                'A requested new file belongs to source, never a second data mirror. Use data only for additional requested non-file outputs. '
                'For non-file computations prefer registered deterministic data tools; do not invent a source program as an extra deliverable. '
                'Evidence describes the required result after construction, not the current absence of a future file.')
        if (data.get('reconnaissance') or {}).get('review_due'):
            instruction+=problem_reconnaissance.INSTRUCTION
    elif not instruction.endswith(INITIAL_PLAN_GUIDE):instruction+=INITIAL_PLAN_GUIDE
    return instruction,data,binding


def initial_source_reads(run, *, paths=None):
    """Unacquired originals and exact owner pagination, never goal progress.

    Completed source text remains available through context.read. Discovery can add
    paths outside the initial view; this projection is not a source whitelist.
    """
    from .problem_knowledge import current_source
    known=set(problem_agenda.known_source_paths(run));pages={};refresh=set()
    for observation in run.get('observations',[]):
        operation=observation['operation'];result=observation['result']
        if operation['capability']=='source.discover' and result.get('status')=='OBSERVED':
            known.update(row['path'] for row in result.get('items',[]) if row.get('kind')=='file' and not row.get('readonly')
                and problem_agenda._valid_source_path(row.get('path')))
        if operation['capability']!='source.read' or operation['arguments'].get('artifact_id'):continue
        selected=result.get('path')
        if result.get('status')=='STALE_INPUT' and selected:refresh.add(selected)
        if (result.get('status')!='OBSERVED' or result.get('artifact_id')
                or not current_source(run,result)):continue
        known.add(selected);refresh.discard(selected);pages.setdefault(selected,[]).append(result)
    # The bounded frontier is selected AFTER work scope, not before it. A
    # large alphabetically earlier discovery (e.g. reports/) must never evict
    # the exact known file whose next page the worker needs.
    preferred=set(run.get('source_pins',{}))
    preferred.update(row.get('path') for row in run.get('context',{}).get('source_index',[]))
    for work in (run.get('goal_agenda') or {}).get('obligations',[]):
        preferred.update(work.get('paths',[]))
        if work.get('kind')=='SOURCE':preferred.add(work.get('target'))
    if paths is not None:known.intersection_update(paths)
    choices=[]
    for selected in sorted(known,key=lambda name:(name not in preferred,name)):
        if selected in refresh:
            choices.append({'path':selected,'refresh':True});continue
        observed=pages.get(selected,[])
        if not observed:
            choices.append({'path':selected});continue
        coverage=0
        for page in sorted(observed,key=lambda row:row.get('start_offset',0)):
            start,end=page.get('start_offset'),page.get('end_offset')
            if type(start) is int and type(end) is int and start<=coverage:
                coverage=max(coverage,end)
        latest=max(observed,key=lambda row:row.get('end_offset',0))
        if any(row.get('file_complete') is True for row in observed):continue
        if type(latest.get('file_characters')) is int and coverage>=latest['file_characters']:continue
        frontier=[page for page in observed if page.get('end_offset')==coverage
            and type(page.get('next_read')) is dict]
        if frontier:choices.append(deepcopy(frontier[-1]['next_read']))
        else:choices.append({'path':selected})
    if run.get('planning_review_policy')==PLAN_REVIEW_POLICY:
        choices=[{**choice,'limit':min(choice.get('limit',4000),4000)} for choice in choices]
    return choices[:64]


def discovered_capability_ids(run):
    """Reuse registered-tool facts only while their owner basis is current."""
    basis=digest({'catalog_digest':run.get('catalog_digest'),'goal_agenda':run.get('goal_agenda')})
    known=set()
    for observation in run.get('observations',[]):
        operation=observation['operation'];result=observation['result']
        if (operation['capability']!='capability.discover' or result.get('status')!='FOUND'
                or result.get('discovery_basis')!=basis):continue
        identifier=result.get('requested_id',operation['arguments'].get('id',''))
        if type(identifier) is not str:continue
        known.add(identifier)
        if identifier=='':known.update(row['id'] for row in result.get('capabilities',[]) if type(row.get('id')) is str)
    return sorted(known)


def initial_source_directories(run):
    """Finite directory acquisition; query prose cannot become a file edit."""
    directories={''};listings={}
    files=[row.get('path') for row in run.get('context',{}).get('source_index',[])]
    files.extend(run.get('source_pins',{}))
    for selected in files:
        if not problem_agenda._valid_source_path(selected):continue
        parts=selected.split('/')
        directories.update('/'.join(parts[:index]) for index in range(1,len(parts)))
    for observation in run.get('observations',[]):
        operation=observation['operation'];result=observation['result']
        if operation['capability']!='source.discover' or result.get('status')!='OBSERVED':continue
        for row in result.get('items',[]):
            if row.get('kind')=='directory' and not row.get('readonly') and problem_agenda._valid_source_path(row.get('path')):
                directories.add(row['path'])
        if operation['arguments'].get('q'):continue
        folder=operation['arguments'].get('path','')
        offset=result.get('offset');total=result.get('total')
        if type(offset) is int and type(total) is int and 0<=offset<=total:
            listings.setdefault(folder,[]).append((offset,offset+len(result.get('items',[])),total))
    choices=[]
    for folder in sorted(directories):
        if folder.casefold() in {'tests','tests/fixtures'} or folder.casefold().startswith('tests/fixtures/'):continue
        pages=listings.get(folder,[])
        if not pages:
            choices.append({'path':folder});continue
        coverage=0
        for start,end,total in sorted(pages):
            if start<=coverage:coverage=max(coverage,end)
        if coverage<pages[-1][2]:choices.append({'path':folder,'offset':coverage})
    return choices[:64]


def artifact_value_types(run):
    """Observed JSON shapes constrain representation, never expected truth."""
    from .communication_contracts import pointer
    values=run.get('artifacts',{});found={}
    def kind(value):
        return {type(None):'null',bool:'boolean',int:'integer',float:'number',str:'string',
            list:'array',dict:'object'}.get(type(value))
    def visit(value,ref,depth):
        if len(found)>=128 or depth>8 or len(ref)>1000:return
        selected=kind(value)
        if selected is None:return
        found.setdefault(ref,selected)
        children=value.items() if type(value) is dict else enumerate(value) if type(value) is list else ()
        for key,item in children:
            visit(item,problem_context.child(ref,str(key)),depth+1)
            if len(found)>=128:break
    # Frozen and declared checks remain reachable even in a larger candidate.
    checks=[row.get('check') for row in run.get('criteria',[])]
    checks.extend(row.get('check') for row in (run.get('goal_agenda') or {}).get('obligations',[]))
    for check in checks:
        if type(check) is not dict or type(check.get('path')) is not str:continue
        try:value=pointer(values,check['path'])
        except (ValueError,TypeError,KeyError,IndexError):continue
        if kind(value):found[check['path']]=kind(value)
    for key,value in sorted(values.items()):visit(value,problem_context.child('',key),0)
    return found


def compile_problem(generation):
    return _compile_program(generation, PHASES, 'ADAPTIVE_TIGER_PROBLEM', program_options={
        'budget_ceiling': kernel.BUDGET_BOUNDS['max_seconds'][1], 'title': '0n adaptive Tiger problem solving',
        'goal': 'Resolve the exact operator goal bound by the immutable problem input digest',
        'description': 'One bounded adaptive agenda; model roles and next operations are selected at runtime. '
            'Registered operations only. Model proposals never become evidence or authority by assertion. '
            'Unknown calls require exact readback. Original goal, resource scope and global budgets remain fixed. '
            'Source publication requires exact candidate checks, a distinct cognitive reviewer and existing source-owner admission/readback.',
        'logical_roles': ('COORDINATOR', 'RESEARCHER', 'BUILDER', 'CRITIC'),
        'local_roles': ('OBSERVER', 'VERIFIER', 'PUBLISHER'), 'role_separation': 'BUILDER!=CRITIC',
        'domain': 'STUDIO_PROBLEM_SOLVING', 'resource_prefix': 'problem:', 'write_prefix': 'source-workspace:',
        'operator_event': 'EXPLICIT_PROBLEM_START',
        'currentness': ('PROBLEM_INPUT_DIGEST', 'PROBLEM_ADAPTER_CONTRACT', 'LOCAL_RUNTIME_BINDING', 'SOURCE_OWNER_PINS'),
        'evidence': ('PROBLEM_DECISION_BRIEFS', 'MODEL_ATTEMPT_JOURNAL', 'OPERATION_OBSERVATIONS', 'SOURCE_OWNER_RECEIPTS')})


def unwrap(value):
    if type(value) is dict and value.get('schema') == 'lion.routing-run/v1':
        value = value.get('result') or {'status': 'OUTCOME_UNKNOWN', 'reason': value.get('error')}
    elif type(value) is dict and 'status' not in value and type(value.get('result')) is dict:
        value = value['result']
    return value


def adapter_digest():
    base = Path(__file__).parent
    files = ('problem_kernel.py', 'problem_tools.py', 'problem_solving.py', 'problem_provider_availability.py', 'problem_check_configuration.py', 'problem_context.py', 'problem_worker.py', 'problem_review.py', 'problem_review_content.py', 'problem_host_protocol.py',
        'workspace_contracts.py','data/workspace_contracts.json','artifact_analysis.py','data/analysis_profiles.json','problem_analysis.py','problem_delivery.py','problem_selection.py','problem_retention.py','problem_perception.py', 'development_git.py', 'development_history.py', 'problem_ranges.py', 'problem_recovery.py', 'problem_workspace.py', 'problem_spans.py', 'problem_agenda.py', 'problem_knowledge.py', 'problem_plan.py', 'problem_reconnaissance.py', 'problem_intake.py', 'problem_decision.py', 'problem_deferral_view.py', 'problem_execution_view.py', 'problem_input_view.py', 'problem_input_limits.py', 'problem_prompt_view.py', 'problem_source_navigation.py', 'problem_cognitive_material.py', 'problem_verification_view.py', 'problem_plan_review.py', 'problem_plan_revision.py', 'problem_declared_work.py', 'problem_generation.py', 'problem_work_review.py',
             'source_patch_contract.py', 'source_anchor_encoding.py',
        'problem_semantics.py', 'problem_journal.py', 'problem_verifiers.py', 'problem_python_verification.py', 'problem_python_modules.py', 'problem_ui_verification.py', 'runtime_bridge.py', 'local_model_capacity.py', 'local_cognitive_capacity.py', 'source_workspace.py', 'help_mission.py', 'cognitive_prompt.py','canonical_saas.py','communication_hub.py',
             'development_behavior.py', 'development_behavior_legacy.py', 'development_cad_verification.py',
        'problem_role_context.py', 'problem_saas_context.py', 'problem_saas_roles.py', 'problem_cognitive_workspace.py', 'problem_cognitive_progress.py', 'problem_plan_knowledge.py', 'problem_plan_acquisition.py', 'problem_coordination_feedback.py', 'problem_provider_strategy.py','problem_transport_wait.py','problem_control_progress.py','problem_component_context.py', 'data/cad-verification-main.cjs', 'data/cad-verification-fixture.js',
        'data/declarative-ui-main.cjs','data/declarative-ui-observer.js','data/declarative-ui-guardian.py','owned_runtime.py',
             '_vendor/lion_canonical/mission_intent.py', '_vendor/lion_canonical/query_plan.py',
             '_vendor/lion_canonical/rag_context_envelope.py', '_vendor/lion_canonical/semantic_scaffold.py')
    files+=('problem_construction_context.py','problem_context_json.py','problem_worker_handoff.py','problem_worker_repair.py','problem_plan_feedback.py','problem_retirement.py','problem_provider_progress.py',
        'source_structure.py','data/source-structure-js.cjs','_vendor/acorn/acorn.cjs','_vendor/acorn/LICENSE','_vendor/acorn/PROVENANCE.json')
    files+=('problem_plan_context.py','problem_resource_input.py','resource_transport.py','source_resources.py',
        'problem_control.py','problem_logics.py')
    return digest({'catalog': catalog(), 'source_sha256': {
        name: sha256((base / name).read_bytes()).hexdigest() for name in files}})


def program_input_digest(run):
    return digest({**{key: run[key] for key in ('goal', 'context_digest', 'budget', 'criteria',
        'adapter_contract_digest', 'local_runtime_binding', 'publish_sources', 'source_root_binding',
        'reference', 'coordinator', 'semantic_intent_digest')}, 'review_provider': run.get('review_provider', 'AUTO'),
        'acceptance_policy':run.get('acceptance_policy','LEGACY_PROPOSAL_V1'),
        **({'planning_review_policy':run['planning_review_policy']} if 'planning_review_policy' in run else {}),
        **({'coordination_policy':run['coordination_policy']} if 'coordination_policy' in run else {}),
        **{key:run[key] for key in ('perception_policy','version_control','delivery_mode','retention_policy','selection_policy','analysis_contract') if key in run},
        **({key:run[key] for key in ('work_dispatch_policy','default_worker_provider')} if 'work_dispatch_policy' in run else {})})


def saas_request(run, call):
    value={'request_id': call['id'], 'conversation_id': run['conversation']['id'],
        'route': 'SAAS', 'role': 'MODEL', 'message': call['prompt'], 'artifacts': [],
        'source': {'communication': {'mission_id': run['program']['mission_id'],
            'stage': 'TIGER_' + call['purpose'], 'problem_id': run['id'],
            'call_context_digest': call['context_digest'], 'role': call['role']}}}
    resource = call.get('cognitive_resource_input')
    if resource is not None:
        from .resource_transport import bootstrap, validate_binding
        validate_binding(resource, run, call)
        value['message'] = bootstrap(resource)
        value['source']['communication']['cognitive_resource_input'] = deepcopy(resource)
        return value
    from .problem_generation import enabled
    if enabled(run) and call['prompt'].startswith('RUN=cognitive-'):
        from .cognitive_prompt import wire_metadata,PROPOSAL_LAYOUT
        layout=call.get('cognitive_wire_layout')
        if layout not in {None,PROPOSAL_LAYOUT}:raise ValueError('COGNITIVE_WIRE_LAYOUT_INVALID')
        value['source']['communication']['cognitive_wire']=wire_metadata(call['prompt'],proposal=layout==PROPOSAL_LAYOUT)
    return value


def saas_preflight(run, call):
    from .canonical_saas import CanonicalSaaSBroker
    from .communication_hub import compile_cognitive_message, SAAS_COMPILED_PROMPT_CHARACTERS, normalize_request_envelope
    request = saas_request(run, call)
    identity = {**request, 'binding_epoch': run['conversation']['binding_epoch']}
    adapter = CanonicalSaaSBroker.__new__(CanonicalSaaSBroker)
    body = adapter._canonical_body(call['id'], identity, {}, run['conversation'])
    message = compile_cognitive_message(body['source'], body['context'], body['message'])
    from .cognitive_prompt import PROPOSAL_LAYOUT,proposal_projection
    input_characters=(len(request['message']) if call.get('cognitive_resource_input') is not None else
        len(canonical(proposal_projection(call['prompt'])))
        if call.get('cognitive_wire_layout')==PROPOSAL_LAYOUT else len(call['prompt']))
    envelope_validation='NOT_CHECKED_OVER_SIZE_BUDGET'
    if input_characters<=8000 and len(message)<=SAAS_COMPILED_PROMPT_CHARACTERS:
        # The message field has its own API limit, separate from the final
        # compiled prompt. Validate the owner's exact common envelope before
        # admitting any model call; never discover this through repeated POSTs.
        normalize_request_envelope(body)
        envelope_validation='PASS_PURE_OWNER_INPUT_VALIDATION'
    return {'characters': len(message), 'limit': SAAS_COMPILED_PROMPT_CHARACTERS,
            'compiled_sha256': sha256(message.encode('utf-8')).hexdigest(),
            'api_envelope_validation':envelope_validation,
            **({'input_characters':input_characters}if call.get('cognitive_wire_layout')==PROPOSAL_LAYOUT or call.get('cognitive_resource_input') else {}),
            **({'data_channel':'SENTINEL_READ_IMMUTABLE_FILES',
                'resource_id':call['cognitive_resource_input']['resource_id'],
                'resource_input_characters':len(call['prompt']),
                'model_delivery':'NOT_OBSERVED'} if call.get('cognitive_resource_input') else {}),
            'qualification': 'EXACT_EXISTING_HUB_RENDER;NO_ADMISSION_OR_SEND'}


def saas_cognitive_preflight(run,call):
    """Measure the same finite transport choice for every role and page.

    A source/context window must be fitted against the representation that
    will actually be sent. Trying the smaller host-profile view only after
    paging would refuse pages that fit, or strand the next role. The selected
    layout is returned explicitly and pinned in the eventual call record.
    """
    preview=saas_preflight(run,call)
    if call.get('cognitive_resource_input') is not None:
        return preview
    if (problem_generation.enabled(run) and (len(call['prompt'])>8000 or preview['characters']>preview['limit'])
            and not call.get('cognitive_wire_layout')):
        from .cognitive_prompt import PROPOSAL_LAYOUT
        measured=saas_preflight(run,{**call,'cognitive_wire_layout':PROPOSAL_LAYOUT})
        if measured['characters']<preview['characters']:
            return {**measured,'semantic_projection':{'layout':PROPOSAL_LAYOUT,
                'before_characters':preview['characters'],'characters':measured['characters'],
                'source_sha256':sha256(call['prompt'].encode('utf-8')).hexdigest(),
                'qualification':'EXACT_HOST_PROFILE_INDEXED;COGNITIVE_INPUTS_LITERAL;NOT_PROGRESS_OR_AUTHORITY',
                'external_send_count':0}}
    return preview


def cognitive_input_characters(source,preview):
    """Keep the input ceiling on what the cognitive recipient receives.

    An indexed, inert host profile is not model input. The full API envelope
    is independently normalized and the final7000-character bound remains
    mandatory. Legacy and LOCAL carriers retain their original accounting.
    """
    return (preview or {}).get('input_characters',len(source))


def model_projection(state):
    value = kernel.projection(state, recent=4)
    from .problem_delivery import view as delivery_view
    if delivery_view(state):value['delivery_contract']=delivery_view(state)
    from .problem_selection import perception as selected_perception
    if selected_perception(state):value['bound_subject']=selected_perception(state)
    from .problem_perception import view as perception_view
    perception=perception_view(state)
    if perception:value['perceptual_context']=perception
    # Keep the full schema in the frozen local catalog. Supply its compact
    # interface; exact schemas can be read with capability.discover.
    value['capabilities'] = [{'id': c['id'], 'purpose': c['description'],
        'required': c['input_schema'].get('required', [])} for c in state['catalog'] if c['id'] != 'source.edit']
    value['repair_frame'] = problem_recovery.frame(state)
    if problem_agenda.enabled(state):
        frame=value['repair_frame']
        # One inventory, not two copies of the same file identities plus their
        # provenance hashes. Exact owner records stay at the canonical root.
        value['repair_frame']={'read':'/problem/recovery',
            'pinned_ranges':frame['pinned_ranges'],'source_inventory':[
                {k:deepcopy(row[k]) for k in ('path','total_lines','file_characters','next_read','basis') if k in row}
                for row in frame['source_inventory']],
            'unresolved_obstacles':frame['unresolved_obstacles'][:2],
            'range_policy':frame['range_policy']}
    value['interfaces'] = problem_recovery.interface(state)
    value['source_workspace'] = problem_workspace.view(state)
    value['goal_agenda'] = agenda_projection(state)
    value['acceptance_policy'] = state.get('acceptance_policy','LEGACY_PROPOSAL_V1')
    value['review_feedback'] = problem_workspace.feedback(state)
    value['review_provider'] = state.get('review_provider', 'AUTO')
    value['focus_ids'] = list(state['nodes'])
    value['required_outputs'] = problem_workspace.outputs(state)
    value['finish_artifact_ids'] = problem_workspace.finish_ids(state)
    last = state['observations'][-1] if state['observations'] else None
    if last and last['result'].get('status') in {'FAILED', 'REJECTED_PROPOSAL'}:
        selected = next((c for c in state['catalog'] if c['id'] == last['operation'].get('capability')), None)
        if selected and selected['id'] != 'source.edit': value['repair_interface'] = deepcopy(selected)
    value['context_index'] = problem_context.input_keys(state)
    value['criteria_status'] = kernel.criteria_status(state)
    if problem_agenda.enabled(state) and not problem_agenda.closure(state)['ready']:
        value['finish_artifact_ids'] = []
    value['working_artifacts'] = {key: problem_context.window(artifact,
        problem_context.child('/artifacts', key), 1100) for key, artifact in list(state['artifacts'].items())[-3:]}
    if (state.get('source_workflow') or {}).get('artifact_id'):
        # Keep the current draft literal and prominent. Old disk reads and
        # pre-edit hypotheses remain addressable, but must not masquerade as
        # the current working copy or teach the coordinator to repeat an edit.
        key = state['source_workflow']['artifact_id']
        value['working_artifacts'][key] = {'kind': 'SOURCE_CHANGES', 'read': problem_context.child('/artifacts', key),
            'digest': digest(state['artifacts'][key]), 'current_content': 'source_workspace.current_files'}
    value['provider_observations'] = deepcopy(state.get('known_provider_refusals', {}))
    if state.get('cognitive_handoffs'):
        value['strategy_feedback'] = deepcopy(state['cognitive_handoffs'][-1])
    value['input_context'] = problem_context.input_view(state)
    value['navigation'] = deepcopy(problem_context.NAVIGATION)
    reconnaissance=problem_reconnaissance.view(state)
    if reconnaissance is not None:value['reconnaissance']=reconnaissance
    value['nodes'] = value['nodes'][:12]
    value['other_node_ids'] = list(state['nodes'])[12:]
    # A malformed response is retained in the archive, but repeating its full
    # shape in the next prompt teaches the same encoding error to the model.
    # Retain the decision summary and exact diagnostic instead.
    if value['last_brief']:
        previous = value['last_brief']
        if 'value' in previous:
            value['last_brief'] = {key: deepcopy(previous['value'][key]) for key in (
                'focus', 'hypothesis', 'counter_hypothesis', 'falsifier','reason') if key in previous['value']}
            value['last_brief']['assessment'] = deepcopy(previous.get('assessment'))
        else:
            value['last_brief'] = {'step': previous['step'], 'diagnostic': deepcopy(previous['diagnostic']),
                                  'raw_response': 'RETAINED_IN_EXACT_MODEL_CALL_ARCHIVE'}
    semantic = state.get('semantic_cloud')
    if semantic:
        value['semantic_context'] = {'mission_intent_digest': semantic['mission_intent']['intent_digest'],
            'query_plan_digest': semantic['query_plan']['plan_digest'],
            'rag_context_digest': semantic['rag_context']['context_digest'],
            'input_cutoff': semantic['rag_context']['input_cutoff'],
            'scaffold_digest': semantic['scaffold']['scaffold_digest'],
            'qualification': 'CANONICAL_REPRESENTATION;NO_TRUTH_OR_AUTHORITY_PROMOTION'}
    # Old large results remain reachable by their exact observation reference.
    # Never silently truncate a mandatory goal or an operation argument.
    value['recent_observations'] = [problem_context.observation(row, 2000) for row in state['observations'][-4:]]
    pure = [row for row in state['observations'] if row['operation']['capability'] in PURE
            and row['epistemic_class'] in {'OBS','ANCH'} and row['result'].get('status') == 'OBSERVED']
    if pure:
        value['reusable_results'] = [{'capability': row['operation']['capability'],
            'arguments': problem_context.window(row['operation']['arguments'],
                problem_context.child('/observations',row['id'])+'/operation/arguments',500),
            'result': problem_context.window(row['result'], problem_context.child('/observations',row['id'])+'/result',800),
            'read': problem_context.child('/observations',row['id'])+'/result',
            'next': 'REUSE_OBSERVED_RESULT_TO_BUILD_REQUESTED_DATA_ARTIFACT;DO_NOT_RECALCULATE'} for row in pure[-3:]]
    workspace = value['source_workspace']
    if workspace and workspace.get('artifact_id'):
        changed = {c['path'] for c in state['artifacts'][workspace['artifact_id']]['value']['changes']}
        for row in value['recent_observations']:
            if row['capability'] == 'source.read' and row['result'].get('path') in changed and not row['result'].get('artifact_id'):
                row['result'] = {'path': row['result']['path'], 'basis': 'ORIGINAL_DISK;CURRENT_CONTENT=source_workspace.current_files',
                                 'read': row['read']}
        value['last_brief'] = {'read': '/problem/briefs', 'qualification': 'HISTORICAL_HYPOTHESIS;REASSESS_AGAINST_CURRENT_DRAFT'}
        # The coordinator decides what is missing. Literal editing inputs go
        # to the worker; repeated full schemas, drafts and old tool deliveries
        # otherwise consume the small model's entire context.
        value['recent_observations'] = [problem_context.observation(row, 1000) for row in state['observations'][-2:]]
        for row in value['recent_observations']:
            if row['capability']=='source.read' and row['result'].get('path') in changed and not row['result'].get('artifact_id'):
                row['result']={'path':row['result']['path'],'basis':'ORIGINAL;CURRENT=source_workspace.current_files','read':row['read']}
        value['interfaces'] = {name:problem_recovery.compact_interface(name,entry['input_schema']) for name,entry in value['interfaces'].items()}
        value.pop('repair_interface',None)
        value['semantic_context']={'read':'/semantic','qualification':'EXACT_CANONICAL_CONTEXT_RETAINED'}
        value['capabilities']=[{'id':c['id'],'required':c['input_schema'].get('required',[])} for c in state['catalog'] if c['id']!='source.edit']
        if state.get('planning_review_policy') == PLAN_REVIEW_POLICY:
            # The coordinator selects the next operation. Literal code is
            # acquired by its selected worker from the same exact owner;
            # copying four drafts plus their complete delta here consumed
            # the small coordinator's context after repeated repairs.
            source = state['artifacts'][key]
            workspace = value['source_workspace']
            workspace['current_files'] = [{
                'path': change['path'],
                'read': problem_context.child('/artifacts', key) + '/value/changes/' + str(index) + '/content',
                'characters': len(change['content']),
                'basis': 'CURRENT_WORKING_DRAFT;EXACT_CONTENT_READ_AVAILABLE'}
                for index, change in enumerate(source['value']['changes'])]
            workspace['original_delta'] = problem_context.window(
                state['source_workflow'].get('original_delta', []), '/problem/source_workspace/original_delta', 800)
            workspace['last_delivery'] = problem_context.window(
                state['source_workflow'].get('last_delivery'), '/problem/source_workspace/last_delivery', 800)
            value['projection_policy'] = 'INDEXED_COORDINATOR_WORKING_SET;EXACT_SOURCE_AND_DELTA_RETAINED'
    return value


def agenda_projection(state):
    """Stable plan inventory; full original meanings remain addressable."""
    full=problem_agenda.view(state)
    result={k:deepcopy(v) for k,v in full.items() if k!='obligations'}
    result['obligations']=[]
    for index,row in enumerate(full['obligations']):
        ref='/problem/goal_agenda/obligations/'+str(index)
        entry={k:deepcopy(row[k]) for k in ('id','kind','status','artifact_id','criterion_ids','missing','next','obligation_revision') if k in row}
        for field in ('paths','target','depends_on'):
            if field in row:entry[field]=problem_context.window(row[field],ref+'/'+field,400)
        entry['description']=problem_context.window(row['description'],ref+'/description',450)
        if row.get('check'):entry['check']=problem_context.window(row['check'],ref+'/check',1000)
        if row.get('evidence'):entry['evidence']=deepcopy(row['evidence'][-2:])
        coverage=row.get('source_coverage')
        if coverage and row['status'] in {'UNKNOWN','BLOCKED','FAIL','READY_TO_IMPLEMENT','NEEDS_INPUT','NEEDS_REPAIR'}:
            # Derived coverage has no invented context root. The complete
            # required path list stays at the exact original plan pointer.
            options=[];original_paths=row.get('paths',[])
            for selected in coverage['uncovered_paths'][:2]:
                path_ref=ref+'/paths/'+str(original_paths.index(selected))
                options.append({'capability':'source.read','arguments':{'path':selected}}
                    if len(selected)<=160 else {'required_path_read':path_ref})
            entry['source_coverage']={'uncovered_count':len(coverage['uncovered_paths']),
                'read_options':options,'required_paths_read':ref+'/paths',
                'complete':len(coverage['uncovered_paths'])<=2,
                'candidate_path_count':len(coverage['candidate_paths']),
                'unchanged_path_count':len(coverage['unchanged_paths'])}
        entry['read']=ref
        result['obligations'].append(entry)
    return result


def compact_agenda(state, *, transport_minimum=False):
    """Bounded navigation of every obligation without copying its full plan."""
    full=agenda_projection(state)
    if not full.get('enabled'):return full
    rows=full['obligations'];unresolved=[row for row in rows if row['status'] in {'UNKNOWN','BLOCKED','FAIL','READY_TO_IMPLEMENT','NEEDS_INPUT','NEEDS_REPAIR'}]
    if transport_minimum:
        # Status, identity and a navigable meaning for EVERY retained duty.
        # Frozen operator predicates stay complete in reference_frame; their
        # repeated statuses/qualification prose are not another copy of intent.
        result={'revision':full.get('revision',0),'planning_required':full['planning_required'],
            'read':'/problem/goal_agenda',
            'obligation_index':[{'id':row['id'],'kind':row['kind'],'status':row['status'],'read':row['read']} for row in rows]}
        originals={row['id']:row for row in (state.get('goal_agenda') or {}).get('obligations',[])}
        for item,row in zip(result['obligation_index'],rows):
            if row['status'] not in {'UNKNOWN','BLOCKED','FAIL','READY_TO_IMPLEMENT','NEEDS_INPUT','NEEDS_REPAIR'}:continue
            original=originals[row['id']]
            # Show every unresolved meaning and output parent, not only the
            # first missing proof. The exact record stays at item.read; these
            # explicit previews remain bounded even for a full 32-row agenda.
            description=original['description']
            item.update(description_preview=description[:96],description_complete=len(description)<=96)
            if 'artifact_id' in original:item['artifact_id']=original['artifact_id']
            if 'target' in original:
                item.update(target_preview=original['target'][:96],target_complete=len(original['target'])<=96)
            if row.get('source_coverage'):item['source_coverage']=deepcopy(row['source_coverage'])
        if unresolved:
            row=unresolved[0]
            detail={key:deepcopy(row[key]) for key in ('id','artifact_id','paths','target','check','depends_on') if key in row}
            result['next_obligation']=problem_context.window(detail,row['read'],650)
        return result
    return {**{k:v for k,v in full.items() if k!='obligations'},
        'obligation_index':{row['id']:{'kind':row['kind'],'status':row['status']} for row in rows},
        'obligations':unresolved[:2],
        'read':'/problem/goal_agenda','projection':'BOUNDED_UNRESOLVED_WINDOWS;ALL_IDS_RETAINED_IN_INDEX;FULL_MEANINGS_READABLE'}


def transport_interfaces(state):
    """Supply the next registered API without assuming its spelling is known."""
    entries={row['id']:row for row in state['catalog']}
    names=['capability.discover','context.read']
    planning=problem_agenda.view(state)['planning_required']
    if planning:names.append('goal.plan')
    else:
        if problem_agenda.enabled(state) and any(row['status'] in {'UNKNOWN','BLOCKED','FAIL','READY_TO_IMPLEMENT','NEEDS_INPUT','NEEDS_REPAIR'}
                for row in problem_agenda.view(state)['obligations']):
            names.append('goal.revise')
        names.extend(problem_recovery.interface(state))
        if state.get('artifacts'):
            names.append('evidence.check')
            if any(a.get('kind')=='SOURCE_CHANGES' for a in state['artifacts'].values()):names.append('source.check')
        if problem_agenda.closure(state)['ready']:names.append('problem.finish')
    return {name:problem_recovery.compact_interface(name,entries[name]['input_schema'])
        for name in dict.fromkeys(names) if name in entries}


class ProblemModels:
    """Two distinct legs through existing owners; no browser UI automation."""
    def __init__(self, owner): self.owner = owner

    def _preparation_stage(self, run, call, phase):
        service = getattr(self.owner, '_problem_service', None)
        record = getattr(service, 'record_provider_preparation', None)
        if callable(record):
            record(run['id'], call['id'], phase)

    def gateway_observation(self):
        """Readiness for a NEW intent, never a readback of an existing send."""
        try: value = unwrap(self.owner.invoke('runtime.status', {'refresh':True}))
        except Exception: return None
        if type(value) is not dict or value.get('schema') != 'lion.studio-runtime-status/v1': return None
        services = value.get('services')
        if type(services) is not dict: return None
        gateway = services.get('gateway')
        if type(gateway) is not dict: return None
        if gateway.get('status') not in {'CONNECTED','UNAVAILABLE','DISABLED'}: return None
        return {'status':gateway['status'],'observed_at':gateway.get('observed_at'),
            'qualification':'HTTP_READINESS_ONLY;NOT_SAAS_SESSION_OR_SEND_PROOF'}

    def direction_provider(self, selected):
        # An application-owned starter may prepare the existing runtime at
        # submission. Standalone callers cannot silently start another owner.
        if selected != 'SAAS' or callable(self.owner.ensure_provider): return selected,None
        observed = self.gateway_observation()
        if observed and observed['status'] in {'UNAVAILABLE','DISABLED'}: return 'LOCAL',observed
        return selected,observed

    def synthesis_provider(self,current):
        """Second perspective before construction, with a read-only session check.

        An observed composer is readiness only. Normal exact admission/send
        checks remain mandatory; this never opens a login window or queue.
        """
        if current=='SAAS':return 'LOCAL',{'qualification':'ALTERNATE_COGNITIVE_PERSPECTIVE;NO_NEW_BUDGET_OR_PROOF'}
        try:value=unwrap(self.owner.invoke('runtime.browser.session.status',{}))
        except Exception as exc:value={'status':'UNKNOWN','error':type(exc).__name__}
        ready=type(value) is dict and value.get('transport_ready') is True
        return ('SAAS' if ready else 'LOCAL'),{
            'status':value.get('status') if type(value) is dict else 'UNKNOWN',
            'transport_ready_observed':ready,
            'qualification':'READ_ONLY_SESSION_HEURISTIC;NOT_AUTHENTICATION_DELIVERY_PROOF_OR_PERMANENT_AVAILABILITY'}

    def _admission_guard(self, run, call):
        current = self.owner.registry.get(run['id'])['artifact']['payload']
        service = getattr(self.owner, '_problem_service', None)
        if (current.get('active_call') != call['id'] or current['state'] in kernel.TERMINAL
                or time.time() > current['deadline_unix'] or service is not None and service.stop_event.is_set()):
            raise ConflictError('PROBLEM_CALL_RETIRED_BEFORE_ADMISSION')

    def start_blockage(self):
        """Read the existing owner only; no service start, intent or prompt."""
        from .problem_provider_availability import saas_start_blockage
        try: observed=unwrap(self.owner.invoke('runtime.conversations.browser-status',{}))
        except Exception:return None
        return saas_start_blockage(observed)

    def submit(self, run, call):
        owner = self.owner
        self._admission_guard(run, call)
        if call.get('cognitive_resource_input') is not None:
            from .problem_resource_input import verify_call
            try:
                verify_call(run, call, owner.registry.workspace)
            except (ValueError,OSError) as exc:
                return {'status':'REJECTED','reason':str(exc),'inference_count':0,
                    'external_send_count':0,
                    'qualification':'INPUT_FILE_READBACK_FAILED_BEFORE_PROVIDER_INVOCATION'}
        if call['provider'] == 'LOCAL':
            args = {'provider': 'local_model', 'message': call['prompt'], 'output_language': 'pl',
                    'max_tokens': call['max_tokens'], 'timeout_seconds': min(300, call['timeout_seconds']),
                    'reasoning_effort': call.get('reasoning_effort', 'adaptive' if call['purpose'] in {'REASON','REVIEW','REVIEW_CLARIFICATION'} else 'low'), 'response_format': 'json_object',
                    **({'instruction_profile': 'TIGER_NEXT_ACTION_V5' if call.get('decision_protocol') else 'TIGER_NEXT_ACTION_V4'} if call['purpose'] == 'REASON'
                       else {'instruction_profile':'TIGER_PLAN_REVIEW_V1'} if call['purpose']=='PLAN_REVIEW'
                       else {'instruction_profile':'TIGER_PLAN_REPAIR_V2'} if call['purpose']=='PLAN_REPAIR'
                       else {'instruction_profile': 'SOURCE_WORKER_V7'} if call['purpose'] == 'SOURCE_WORKER' and call.get('worker_span_policy')==problem_spans.UNIT_POLICY
                       else {'instruction_profile': 'SOURCE_WORKER_V6'} if call['purpose'] == 'SOURCE_WORKER' and call.get('worker_span_policy')==problem_spans.LITERAL_POLICY
                       else {'instruction_profile': 'SOURCE_WORKER_V5'} if call['purpose'] == 'SOURCE_WORKER' and call.get('worker_span_policy')==problem_spans.SINGLE_POLICY
                       else {'instruction_profile': 'SOURCE_WORKER_V4'} if call['purpose'] == 'SOURCE_WORKER'
                       else {'instruction_profile':'TIGER_WORK_REVIEW_V1'} if call.get('work_review_binding')
                       else {'instruction_profile': 'TIGER_REVIEW_V1'} if call['purpose'] in {'REVIEW', 'REVIEW_CLARIFICATION'} else {}),
                    '_expected_runtime_binding_digest': run['local_runtime_binding']['binding_digest'],
                    '_local_invocation_id': call['id'], '_local_invocation_context_digest': call['context_digest']}
            try:
                wake = getattr(owner, 'ensure_local_provider', None)
                if callable(wake): wake()
                self._admission_guard(run, call)
                value = unwrap(owner.invoke('runtime.model.invoke', args))
            except Exception as exc:
                # Exact owner absence after a refused LOCAL preflight is a
                # known no-inference result. HTTP/response uncertainty remains
                # unresolved and is never converted into a fresh attempt.
                observed = self.read(run, call)
                if observed.get('status') == 'NOT_FOUND':
                    return {'status': 'REJECTED', 'reason': str(exc)[:1500],
                            'receipt': observed.get('local_invocation'), 'inference_count': 0,
                            'qualification': 'EXACT_LOCAL_JOURNAL_ABSENCE_AFTER_ADMISSION_REFUSAL',
                            **({'local_capacity':deepcopy(exc.local_capacity)} if hasattr(exc,'local_capacity')else{})}
                return observed
            selected = value.get('local_invocation') or {}
            receipt = value.get('runtime_model_receipt') or {}
            response_hash=selected.get('response_bytes_sha256')
            payload_hash=receipt.get('request_payload_sha256')
            # A complete exact provider format refusal is a known final
            # outcome without attesting that model inference occurred. Keep
            # identity/hash/currentness checks separate from inference proof.
            known_format_rejection=(value.get('status')=='INVALID_FINAL'
                and value.get('reason')=='RUNTIME_MODEL_OUTPUT_FORMAT_REJECTED'
                and value.get('provider_reason')=='OUTPUT_FORMAT_REJECTED'
                and value.get('model_inference_observed') is False
                and value.get('execution_effect')=='NONE'
                and selected.get('status')=='INVALID_FINAL'
                and selected.get('provider_response_observed') is True
                and selected.get('http_status')==500 and selected.get('inference_attempt_count')==1
                and receipt.get('provider_error_class')=='OUTPUT_FORMAT_REJECTED'
                and receipt.get('provider_response_observed') is True
                and receipt.get('upstream_http_status')==500
                and receipt.get('model_inference_observed') is False
                and type(response_hash) is str and len(response_hash)==64
                and all(char in '0123456789abcdef' for char in response_hash)
                and receipt.get('response_bytes_sha256')==response_hash
                and type(payload_hash) is str and len(payload_hash)==64
                and all(char in '0123456789abcdef' for char in payload_hash))
            if (value.get('status') in {'COMPLETED', 'TRUNCATED', 'INVALID_FINAL', 'NO_FINAL_TEXT'}
                    and (selected.get('invocation_id') != call['id']
                    or selected.get('invocation_context_digest') != call['context_digest']
                    or selected.get('runtime_binding_digest') != run['local_runtime_binding']['binding_digest']
                    or selected.get('response_complete') is not True
                    or (receipt.get('model_inference_observed') is not True and not known_format_rejection))):
                return {'status': 'OUTCOME_UNKNOWN', 'reason': 'PROBLEM_LOCAL_EXACT_RECEIPT_REQUIRED'}
            return value
        broker = owner.devices.broker
        try:
            self._preparation_stage(run, call, 'PREPARING_CONNECTION')
            if callable(owner.ensure_provider): owner.ensure_provider()
            self._admission_guard(run, call)
            self._preparation_stage(run, call, 'READY_FOR_ADMISSION')
            readiness = self.gateway_observation()
            if readiness and readiness['status'] in {'UNAVAILABLE','DISABLED'}:
                # No broker plan/execute has been called for THIS identity.
                # A later outage after execute still requires exact readback.
                return {'status':'REJECTED','reason':'PROBLEM_SAAS_TRANSPORT_UNAVAILABLE_BEFORE_ADMISSION',
                    'receipt':{'request_id':call['id'],'state':'TRANSPORT_UNAVAILABLE','send_count':0},
                    'readiness':readiness,'inference_count':0,
                    'qualification':'NEW_INTENT_REFUSED_BEFORE_BROKER_ADMISSION;NO_SEND_OR_REPLAY'}
            if not run.get('conversation'): raise ValueError('PROBLEM_BOUND_CONVERSATION_REQUIRED')
            planned = broker.plan(saas_request(run, call))
        except Exception as exc:
            # These are preparation-only owners. This function has not called
            # execute for this exact request. Preserve any inert plan, report
            # a known refusal, and allow a different capability/role choice.
            refusal = {'status': 'REJECTED', 'reason': str(exc)[:1500], 'inference_count': 0,
                       'qualification': 'THIS_REQUEST_PREPARATION_FAILED_BEFORE_EXECUTE;NO_TRANSPORT_REPLAY'}
            if str(exc).startswith('CANONICAL_CONNECTION_TIMEOUT:') or str(exc) in {'CANONICAL_CONNECTION_BLOCKED: CANONICAL_COMPONENTS_UNAVAILABLE',
                    'CANONICAL_CONNECTION_BLOCKED: EXACT_UNRESOLVED_SEND_REQUIRES_READBACK',
                    'CANONICAL_CONNECTION_BLOCKED: CANONICAL_SESSION_NOT_OBSERVED'}:
                # Preparation has not executed this call. Bind that fact to
                # exact broker absence as well; a prior/uncertain intent must
                # be read back rather than retried through another provider.
                try:
                    self._admission_guard(run, call)
                    broker.get(call['id'])
                except KeyError as missing:
                    if missing.args != (call['id'],):
                        return {'status':'OUTCOME_UNKNOWN','reason':'PROBLEM_SAAS_PREPARATION_EXACT_ABSENCE_UNPROVEN'}
                    refusal['receipt'] = {'request_id':call['id'],'state':'FAILED','send_count':0,
                        'canonical_status':'PREPARATION_BLOCKED','canonical_request_id':None,
                        'preparation_refusal':{'schema':'lion.problem-saas-preparation-refusal/v1',
                            'request_id':call['id'],'invocation_context_digest':call['context_digest'],
                            'broker_state':'NOT_FOUND','execute_called':False,
                            'external_send_count':0,'authority_effect':'NONE'}}
                except Exception:
                    return {'status':'OUTCOME_UNKNOWN','reason':'PROBLEM_SAAS_PREPARATION_EXACT_ABSENCE_UNPROVEN'}
                else:
                    try:return self.read(run, call)
                    except Exception:
                        return {'status':'OUTCOME_UNKNOWN','reason':'PROBLEM_EXACT_RESPONSE_READBACK_UNAVAILABLE'}
            return refusal
        if planned.get('canonical_sent_message_sha256') != call['transport_preflight']['compiled_sha256']:
            raise ConflictError('PROBLEM_COMPILED_SAAS_PAYLOAD_CHANGED_NO_SEND')
        try: self._admission_guard(run, call)
        except ConflictError:
            broker.cancel_unsent(planned['id'], planned['projection_digest'])
            raise
        # The exact idempotent broker intent is retained before execution.
        broker.execute(planned['id'], planned['identity_digest'])
        return self.read(run, call)

    def read_exact(self,run,call):
        return self.read(run,call,exact_response_readback=True)

    def read(self, run, call, *, exact_response_readback=False):
        if call['provider'] == 'LOCAL':
            return unwrap(self.owner.invoke('runtime.model.readback', {
                'invocation_id': call['id'], 'invocation_context_digest': call['context_digest'],
                'runtime_binding_digest': run['local_runtime_binding']['binding_digest']}))
        broker=self.owner.devices.broker
        try: value = broker.get(call['id'])
        except KeyError:
            from .problem_transport_wait import response_pause
            paused=response_pause(run,call,{'id':call['id'],'state':'NOT_FOUND','send_count':None},time.time())
            return ({'status':'OUTCOME_UNKNOWN','reason':paused['reason'],'response_wait':paused}
                if paused else {'status':'NOT_FOUND'})
        except Exception:
            from .problem_transport_wait import response_pause
            paused=response_pause(run,call,{'id':call['id'],'state':'READBACK_UNAVAILABLE','send_count':None},time.time())
            if paused:return {'status':'OUTCOME_UNKNOWN','reason':paused['reason'],'response_wait':paused}
            old=(call.get('last_observation') or {}).get('transport_wait')
            if not old:raise
            waiting={**deepcopy(old),'reason':'EXACT_TRANSPORT_READBACK_UNAVAILABLE',
                'send_admission':'UNCONFIRMED_CURRENT_READBACK','external_send_count':None,
                'paused':True,'automatic_continuation':False,'can_resume':False,'token':None}
            return {'status':'WAITING_TRANSPORT','reason':waiting['reason'],'transport_wait':waiting}
        from .problem_generation import enabled as generation_enabled
        # A native transport-attempt receipt is not the cognitive answer. New
        # generation programs keep observing this SAME admitted send through
        # its existing response owner. No plan/execute/resume or new ID is
        # permitted here, including when observation itself is unavailable.
        from .problem_transport_wait import response_pause
        from .problem_provider_progress import view as provider_progress
        progress=provider_progress(value)
        paused=response_pause(run,call,value,time.time())
        owner_read=None
        # A final exact ingress-to-canonical read precedes the pause. Ordinary
        # QUEUED projections may outlive the response/claim which produced them.
        # Foreground readback can repeat this observation, never the question.
        previously_checked=((call.get('last_observation') or {}).get('response_wait') or {}).get('owner_readback')
        if ((exact_response_readback or paused and previously_checked is None)
                and value.get('state') in {'QUEUED','RECOVERY_REQUIRED','SEND_UNKNOWN'}
                and type(value.get('send_count')) is int and value['send_count']==1
                and value.get('id')==call['id'] and call.get('dispatch_started') is True
                and value.get('conversation_id')==(run.get('conversation') or {}).get('id')
                and value.get('canonical_request_id') and callable(getattr(broker,'read_waiting',None))):
            try:
                observed=broker.read_waiting(call['id'],value['canonical_request_id'])
                candidate=observed['exchange']
                owner=observed.get('owner_readback') or {}
                from .problem_retirement import PINS
                pins=(value.get('canonical_leg') or {}).get('dispatch_pins') or {}
                transport=(value.get('canonical_leg') or {}).get('transport') or {}
                if (candidate.get('id')!=call['id'] or candidate.get('canonical_request_id')!=value['canonical_request_id']
                        or candidate.get('conversation_id')!=value.get('conversation_id')
                        or candidate.get('canonical_sent_message_sha256')!=value.get('canonical_sent_message_sha256')
                        or owner.get('schema')!='lion.canonical-saas-read-wait-result/v1'
                        or owner.get('readback_revision')!='EXACT_ADMITTED_RESPONSE_READBACK_V1'
                        or not all(k in pins and type(owner.get(k))is type(pins[k])and owner[k]==pins[k]for k in PINS)
                        or owner.get('dispatch_digest')!=transport.get('dispatch_digest')
                        or type(owner.get('external_send_count'))is not int or owner['external_send_count']!=0
                        or type(owner.get('prior_external_send_count'))is not int or owner['prior_external_send_count']!=1
                        or owner.get('authority_effect')!='NONE' or owner.get('automatic_queue_dispatch')is not False):
                    raise ValueError('PROBLEM_EXACT_RESPONSE_BINDING_CHANGED')
                from .problem_provider_progress import response_observation
                owner_read={k:deepcopy(owner[k]) for k in ('state','owner_status','response_observed','closed','request_id') if k in owner}
                owner_read.update(response_observation(owner))
                value=candidate;progress=provider_progress(value,owner)
                if owner.get('state')=='RESPONDED' and owner.get('response_observed')is True and value.get('state')!='DELIVERED':
                    # The model answered, but the application's canonical
                    # answer projection still needs readback. Do not display
                    # the earlier WAITING_TURN_COMPLETION as a current fact.
                    progress.update(stage='WAITING_RESPONSE_RELAY',owner_status='RESPONDED')
                paused=response_pause(run,call,value,time.time())
            except Exception as error:
                owner_read={'state':'READBACK_UNAVAILABLE','error_type':type(error).__name__}
                # Only finite owner codes are safe diagnostic data. Arbitrary
                # exception text may contain credentials or complete inputs.
                code=str(error)
                if re.fullmatch(r'(?:EXACT|CANONICAL|PROBLEM|BROWSER)_[A-Z_0-9]{1,150}',code):
                    owner_read['error_code']=code
                if code=='EXACT_READ_REQUIRES_PAUSED_IDLE_CONSUMER':
                    owner_read['owner_state']='BUSY;EXACT_READ_NOT_ADMITTED;ANSWER_UNCONFIRMED'
        if paused:
            paused['owner_readback']=owner_read or previously_checked or {'state':'EXACT_OWNER_READBACK_UNAVAILABLE'}
            paused['provider_progress']=progress
            return {'status':'OUTCOME_UNKNOWN','reason':paused['reason'],'response_wait':paused,
                'receipt':{'request_id':call['id'],'state':value['state'],'send_count':1}}
        if (generation_enabled(run) and value['state'] in {'RECOVERY_REQUIRED','SEND_UNKNOWN'}
                and value.get('send_count')==1 and value.get('canonical_request_id')
                and call.get('dispatch_started') is True and callable(getattr(broker,'read_waiting',None))):
            try:
                observed=broker.read_waiting(call['id'],value['canonical_request_id'])
                value=observed['exchange']
                progress=provider_progress(value)
            except Exception as exc:
                return {'status':'OUTCOME_UNKNOWN','reason':'PROBLEM_EXACT_RESPONSE_READBACK_UNAVAILABLE',
                    'observation_error_type':type(exc).__name__,
                    'receipt':{'request_id':call['id'],'state':value['state'],'send_count':value.get('send_count')}}
        from .problem_transport_wait import inspect as inspect_wait
        waiting=inspect_wait(run,call,value,time.time())
        if waiting is not None:
            return {'status':'WAITING_TRANSPORT','reason':waiting['reason'],'transport_wait':waiting,
                'receipt':{'request_id':call['id'],'state':value['state'],
                    'send_count':waiting['external_send_count']}}
        if value['state'] == 'DELIVERED':
            return {'status': 'COMPLETED', 'answer': value['response'],
                    'receipt': {k: deepcopy(v) for k, v in value.items()
                                if k.startswith('canonical_') or k in {'id', 'identity_digest', 'response_digest', 'conversation_id', 'response_transport'}}}
        if value['state'] in {'FAILED', 'CANCELLED', 'WAITING_LOGIN', 'DRAFT_PRESENT'}:
            return {'status': 'REJECTED', 'reason': value.get('error') or value['state'],
                    'receipt': {'request_id': value['id'], 'state': value['state'], 'send_count': value.get('send_count'),
                        'canonical_status':value.get('canonical_status'),
                        'canonical_request_id':value.get('canonical_request_id'),
                        'pre_dispatch_refusal':deepcopy((value.get('canonical_leg') or {}).get('transport'))}}
        return {'status': 'IN_PROGRESS' if value['state'] not in {'RECOVERY_REQUIRED', 'SEND_UNKNOWN'} else 'OUTCOME_UNKNOWN',
                'reason': deepcopy(value.get('error')), 'provider_progress':progress,
                'receipt': {'request_id': value['id'], 'state': value['state'], 'send_count': value.get('send_count')}}


    def continue_transport(self,run,call,wait):
        # The driver explicitly selects this same unadmitted operation. A
        # foreground read alone never dispatches. Re-read all owner pins at
        # the boundary; a concurrent admission can only become readback.
        broker=self.owner.devices.broker
        self._admission_guard(run,call)
        value=broker.get(call['id'])
        from .problem_transport_wait import inspect as inspect_wait
        fresh=inspect_wait(run,call,value,time.time())
        if (fresh is None or fresh.get('can_resume') is not True
                or any(fresh.get(k)!=wait.get(k) for k in ('identity_digest','pins_digest','request_id'))):
            return self.read(run,call)
        self._admission_guard(run,call)
        try:broker.resume(call['id'],fresh['identity_digest'])
        except ValueError as exc:
            # The owner's prior observation job has not released its slot.
            # resume rejected before starting any new transport operation.
            if str(exc)!='CANONICAL_EXACT_OPERATION_STILL_ACTIVE':raise
        return self.read(run,call)


class ProblemSolving:
    def __init__(self, owner, *, models=None, tools=None, background=True, acceptance_policy='GOAL_OBLIGATIONS_V1'):
        self.o = owner; self.models = models or ProblemModels(owner)
        if acceptance_policy not in {'GOAL_OBLIGATIONS_V1','LEGACY_PROPOSAL_V1'}:
            raise ValueError('PROBLEM_ACCEPTANCE_POLICY')
        self.acceptance_policy = acceptance_policy
        self.tools = tools or ProblemTools(owner.source,owner=owner)
        self.background = background; self.jobs = set(); self.stop_event = Event()
        self.mission = HelpMission(owner.workspace, phases=PHASES, compiler=compile_problem,
                                   operator_event='EXPLICIT_PROBLEM_START', owner_prefix='studio-tiger')

    def record_provider_preparation(self, identifier, call_id, phase):
        """Durable pre-submission presentation for this exact active call."""
        if phase not in {'PREPARING_CONNECTION','READY_FOR_ADMISSION'}:
            raise ValueError('PROBLEM_PROVIDER_PREPARATION_PHASE')
        with self.o.lock:
            current = self._load(identifier)['payload']
            if current.get('active_call') != call_id or current['state'] in kernel.TERMINAL:
                raise ConflictError('PROBLEM_CALL_RETIRED_BEFORE_ADMISSION')
            stored = next(c for c in current['calls'] if c['id'] == call_id)
            if stored.get('provider') != 'SAAS' or stored.get('status') != 'ADMISSION_PENDING':
                raise ValueError('PROBLEM_PROVIDER_PREPARATION_CALL_SCOPE')
            if (stored.get('provider_preparation') or {}).get('phase') == phase:
                return
            stored['provider_preparation'] = {'phase':phase,'observed_at':now(),
                'external_send_count':0,'qualification':'PREPARATION_ONLY;NOT_ADMITTED_OR_SENT'}
            self._event(current, 'PROVIDER', 'Przygotowanie połączenia SaaS; pytanie nie zostało wysłane'
                if phase == 'PREPARING_CONNECTION' else 'Połączenie SaaS gotowe do dopuszczenia pytania',
                call_id=call_id, preparation_phase=phase, external_send_count=0)
            self._save(current)

    def _load(self, identifier):
        record = self.o.registry.get(identifier)['artifact']
        if record['kind'] != KIND or record['payload'].get('policy') != kernel.POLICY:
            raise ValueError('PROBLEM_RECORD_REQUIRED')
        if record['payload']['source_root_binding'] != digest(str(self.o.root)):
            raise ConflictError('PROBLEM_SOURCE_ROOT_CHANGED')
        from .problem_retention import hydrate
        record['payload']=hydrate(self.o.registry,record['payload'])
        return record

    def _save(self, run):
        from .development_git import finalization_view
        run['git_finalization']=finalization_view(run)
        if run['state'] in kernel.TERMINAL:
            marker = digest([run['state'], run.get('defer'), run.get('reason'), run.get('source_effect')])
            if run.get('terminal_event_digest') != marker:
                messages = {'DEFERRED': 'Misja zatrzymana · brak dalszego dopuszczalnego postępu',
                            'RESULT_READY': 'Zakończono misję · wynik i zakres sprawdzeń zachowane',
                            'TIMED_OUT': 'Misja zatrzymana · wyczerpano budżet czasu',
                            'CANCELLED': 'Misja zatrzymana przez operatora'}
                if run.get('defer', {}).get('reason') == 'PROVIDER_UNAVAILABLE':
                    messages['DEFERRED'] = 'Misja wstrzymana · wykonawca LOCAL niedostępny'
                if run.get('defer', {}).get('reason') == 'PROVIDER_CAPACITY_BLOCKED':
                    messages['DEFERRED'] = 'Misja wstrzymana · rejestr transportu SaaS wymaga archiwizacji'
                self._event(run, 'TERMINAL', messages[run['state']], state=run['state'],
                            reason=run.get('defer', {}).get('reason') or run.get('reason'),
                            step=run['step'], active_call=run.get('active_call'))
                run['terminal_event_digest'] = marker
        run['semantic_cloud'] = semantic_projection(run)
        # Large historical candidates and completed payloads have their own
        # immutable artifacts. The live agenda retains exact references rather
        # than growing a quadratic transcript inside every polling response.
        for version in run.get('artifact_versions', []):
            if 'value' in version:
                key = 'problem-version:' + digest([run['id'], version['id'], version['digest']])[:40]
                try: self.o.registry.get(key)
                except KeyError:
                    self.o.registry.put({'id': key, 'identity_ref': key, 'kind': 'PROBLEM_CANDIDATE_VERSION',
                        'name': 'Wersja kandydata · ' + version['id'], 'scope': 'CANDIDATE',
                        'payload': {'problem_id': run['id'], **deepcopy(version)}}, 0)
                version['archive_ref'] = key; version.pop('value')
        for call in run.get('calls', []):
            if call.get('completed_unix') and 'prompt' in call:
                key = 'problem-call:' + digest([run['id'], call['id']])[:40]
                try: self.o.registry.get(key)
                except KeyError:
                    self.o.registry.put({'id': key, 'identity_ref': key, 'kind': 'PROBLEM_MODEL_ATTEMPT',
                        'name': call['role'] + ' · ' + call['provider'], 'scope': 'CANDIDATE',
                        'payload': {'problem_id': run['id'], **deepcopy(call)}}, 0)
                call.update(archive_ref=key, prompt_sha256=sha256(call['prompt'].encode()).hexdigest())
                for field in ('prompt', 'result', 'last_observation', 'worker_binding'): call.pop(field, None)
        record = self._load(run['id']); run['updated_at'] = now()
        from .problem_retention import pack
        saved=self.o.registry.put({'id':run['id'],'payload':pack(self.o.registry,run)},record['revision'])['artifact']
        saved['payload']=deepcopy(run)
        return saved

    def view(self, record):
        run = deepcopy(record['payload'])
        from .development_git import finalization_view
        run['git_finalization']=finalization_view(run)
        from .problem_cognitive_progress import view as cognitive_progress
        run['cognitive_progress']=cognitive_progress(run)
        from .problem_selection import result_binding
        selected_result=result_binding(run)
        if selected_result:run['result_binding']=selected_result
        run.update(revision=record['revision'], digest=record['digest'])
        run['progress'] = self.mission.snapshot(run['id'])
        run['criteria_status'] = kernel.criteria_status(run)
        run['goal_agenda_view'] = problem_agenda.view(run)
        from .problem_journal import project as journal_projection
        run['journal']=journal_projection(run)
        exact_readback=self._automatic_readback(run)
        run['execution_status'] = {'active': run['state'] not in kernel.TERMINAL | {'PREPARED', 'OUTCOME_UNKNOWN', 'WAITING_META_SBOM'},
            'waiting_for_model': bool(run.get('active_call')) and run['state'] not in kernel.TERMINAL | {'OUTCOME_UNKNOWN'},
            'exact_readback_only':exact_readback,
            'unresolved_call': run.get('active_call') if run['state'] in kernel.TERMINAL | {'OUTCOME_UNKNOWN'} else None,
            'state': run['state'],
            'stop_reason': run.get('defer', {}).get('reason') or run.get('reason'),
            'last_obstacles': problem_recovery.frame(run)['unresolved_obstacles'],
            'qualification': 'READ_ONLY_DURABLE_STATE;NOT_A_PROCESS_HEARTBEAT'}
        active_call=next((call for call in run.get('calls',[]) if call['id']==run.get('active_call')),None)
        preparing = (run['state'] not in kernel.TERMINAL and active_call and
            (active_call.get('provider_preparation') or {}).get('phase') == 'PREPARING_CONNECTION')
        if preparing:
            run['execution_status'].update(waiting_for_model=False,presentation_state='PREPARING_PROVIDER',
                wait={'call_id':active_call['id'],'provider':active_call['provider'],'purpose':active_call['purpose'],
                    'external_send_count':0,'reason':'PREPARING_CONNECTION','qualification':'NO_QUESTION_SENT'})
        elif (run['state'] not in kernel.TERMINAL and active_call and active_call.get('dispatch_started') is True
                and active_call.get('status') in {'IN_PROGRESS','ADMISSION_PENDING','OUTCOME_UNKNOWN','NOT_FOUND'}):
            latest=active_call.get('last_observation') or {}
            run['execution_status']['presentation_state']='WAITING_EXTERNAL_RESPONSE'
            run['execution_status']['wait']={'call_id':active_call['id'],'provider':active_call['provider'],
                'purpose':active_call['purpose'],'started_unix':active_call.get('started_unix'),
                'elapsed_seconds':max(0,round(time.time()-active_call['started_unix'],3)) if active_call.get('started_unix') else None,
                'reason':latest.get('reason') or latest.get('status') or active_call['status'],
                'response_observation_seconds':active_call.get('response_observation_seconds',active_call.get('timeout_seconds')),
                'provider_progress':deepcopy(latest.get('provider_progress')),
                'qualification':'RETAINED_DISPATCH_ATTEMPT;EXACT_CALL_READBACK_REQUIRED;NOT_PROCESS_HEARTBEAT_OR_PROGRESS_PROOF'}
        from .problem_transport_wait import active as transport_wait
        pending_transport=transport_wait(run)
        if pending_transport and run['state'] not in kernel.TERMINAL:
            run['execution_status'].update(active=not pending_transport['paused'],waiting_for_model=False,
                presentation_state='WAITING_TRANSPORT',wait=deepcopy(pending_transport))
        response_wait=(active_call.get('last_observation') or {}).get('response_wait') if active_call else None
        if response_wait and run['state'] not in kernel.TERMINAL:
            run['execution_status'].update(active=False,waiting_for_model=False,exact_readback_only=False,
                presentation_state='RESPONSE_OBSERVATION_PAUSED',wait=deepcopy(response_wait))
        cohorts = {}
        for call in run['calls']:
            if call.get('status') == 'COMPLETED' and call.get('duration_seconds') is not None:
                cohorts.setdefault((call['provider'], call['purpose']), []).append(call['duration_seconds'])
        run['timing_reference'] = [{'provider': key[0], 'purpose': key[1], 'samples': len(values),
            'mean_seconds': round(statistics.mean(values), 3), 'median_seconds': round(statistics.median(values), 3),
            'qualification': 'THIS_MISSION_OBSERVATIONS;NOT_A_DEADLINE_OR_CALIBRATED_FORECAST'} for key, values in sorted(cohorts.items())]
        context_blocked = (run['state'] == 'OUTCOME_UNKNOWN' and not run.get('active_call')
            and not run.get('source_publication_plans') and run.get('reason') in {
                'PROBLEM_SEMANTIC_CONTEXT_CHANGED','PROBLEM_BOUND_INPUT_CHANGED','PROBLEM_ADAPTER_CONTRACT_CHANGED'})
        run['execution_status']['context_blocked_without_operation'] = context_blocked
        run['next_action'] = ('Misja wstrzymana przez kontrolę kontekstu. Brak wywołania do odczytu; po poprawce uruchom nową misję.' if context_blocked
                              else 'Trwa odczyt wyniku tej samej wysyłki; bez ponownego wysyłania.' if exact_readback
                              else 'Odczyt dokładnego wywołania; nie wysyłaj ponownie.' if run['state'] == 'OUTCOME_UNKNOWN'
                              else 'Jawnie uruchom przygotowany program.' if run['state'] == 'PREPARED'
                              else 'Pętla wybiera następne działanie na podstawie obserwacji.' if run['state'] not in kernel.TERMINAL
                              else run.get('defer', {}).get('reason', 'Odczytaj wynik i zakres jego sprawdzeń.'))
        if run['execution_status'].get('presentation_state')=='WAITING_EXTERNAL_RESPONSE':
            run['next_action']='Oczekiwanie na odpowiedź związanego wywołania; odczytaj ten sam identyfikator bez ponawiania wysyłki.'
        if response_wait and run['state'] not in kernel.TERMINAL:
            run['next_action']='Upłynął czas obserwacji odpowiedzi. Wynik wysyłki pozostaje nieustalony; odczytaj to samo wywołanie. Pytanie nie zostanie ponowione.'
        if pending_transport and run['state'] not in kernel.TERMINAL:
            if pending_transport.get('observation_only'):
                run['next_action']=('Upłynął czas obserwacji przekazania; odczytaj wynik tego samego wywołania.' if pending_transport['paused']
                    else 'Trwa przekazywanie żądania; obserwacja tego samego brokera bez ponownej wysyłki.')
            else:
                run['next_action']=('Transport wstrzymany; odczytaj połączenie, następnie wznów dokładne żądanie.' if pending_transport['paused']
                    else 'Oczekiwanie na zwolnienie tury; ograniczona kontynuacja tego samego niewysłanego żądania.')
        blockage=run.get('start_blockage')
        if run['state']=='PREPARED' and type(blockage)is dict and blockage.get('status')=='BLOCKED':
            run['execution_status'].update(active=False,waiting_for_model=False,
                presentation_state='START_BLOCKED',start_blockage=deepcopy(blockage))
            run['next_action']='Nie uruchomiono misji. Odczytaj wcześniejszą wysyłkę w Połączeniu SaaS / LOCAL, następnie ponownie wybierz Uruchom.'
        deadline=run.get('deadline_unix')
        if (run['state'] not in kernel.TERMINAL|{'PREPARED','FINISHING'}
                and not run.get('source_publication_plans') and type(deadline)in{int,float}
                and time.time()>deadline):
            run['execution_status'].update(active=False,waiting_for_model=False,
                presentation_state='EXECUTION_DEADLINE_EXPIRED',unresolved_call=run.get('active_call'),
                stop_reason='PROBLEM_GLOBAL_TIME_BUDGET_EXHAUSTED',deadline_unix=deadline)
            run['next_action']='Upłynął czas wykonania misji. Odczytaj zachowane wywołanie; jego odpowiedź nie wznowi wygasłej misji.'
        run['materialization'] = {
            'working_candidate': problem_workspace.view(run),
            'source_inputs': len(run.get('source_pins', {})),
            'worker_calls': len([c for c in run['calls'] if c['purpose'] == 'SOURCE_WORKER']),
            'source_candidates': [{'id': key, 'digest': digest(value),
                'paths': [r['path'] for r in value['value'].get('changes', [])]}
                for key, value in run['artifacts'].items() if value.get('kind') == 'SOURCE_CHANGES'],
            'checks': [{'capability': row['operation']['capability'], 'status': row['result'].get('status'),
                       'ref': row['id'], 'qualification': row['result'].get('qualification')}
                      for row in run['observations'] if row['operation']['capability'] in {'source.check', 'source.regression', 'evidence.check'}][-8:],
            'source_effect': run['source_effect'], 'goal_verified': run['goal_verified'],
            'qualification': 'OBSERVED_STAGES;NOT_A_SYNTHETIC_COMPLETION_PERCENTAGE'}
        if run.get('retention_policy')=='BOUNDED_ARCHIVE_V1':
            limits={'observations':24,'events':160,'briefs':16,'calls':64,'artifact_versions':16}
            run['history_projection']={'totals':{key:len(run.get(key,[])) for key in limits},
                'revision':record['revision'],'qualification':'BOUNDED_LIVE_WINDOW;EXACT_FULL_STATE_IN_HISTORY_SNAPSHOT'}
            if 'events' in run.get('journal',{}):run['journal']['events']=run['journal']['events'][-160:]
            for key,maximum in limits.items():
                if key in run:run[key]=run[key][-maximum:]
            if run.get('semantic_cloud'):
                cloud=run['semantic_cloud'];run['semantic_cloud']={key:cloud[key] for key in
                    ('owner','owner_head','mission_intent','query_plan','source_currentness','qualification') if key in cloud}
                run['semantic_cloud']['full_projection']='EXACT_HISTORY_SNAPSHOT_AT_REVISION_'+str(record['revision'])
        return {'schema': kernel.SCHEMA, 'run': run}

    def get(self, identifier): return self.view(self._load(identifier))

    def export_log(self, identifier):
        run=self._load(identifier)['payload']
        from .problem_journal import project
        return {'schema':'lion.problem-log-export/v1','problem_id':run['id'],'goal':run['goal'],'state':run['state'],
            'journal':project(run),'calls':[{k:deepcopy(c[k]) for k in
                ('id','provider','purpose','status','proposal_status','archive_ref','prompt_sha256','context_digest') if k in c}
                for c in run.get('calls',[])],
            'qualification':'COMPLETE_HYDRATED_HISTORY;READ_ONLY;NO_MODEL_OR_SOURCE_OPERATION'}


    def list(self, reference=None, limit=50):
        selected = self.o.registry.query(kind=KIND, limit=min(limit, 100))
        items = []
        for row in selected['items']:
            record = self._load(row['id']); run = record['payload']
            if reference is not None and run['reference'] != reference: continue
            items.append({'id': row['id'], 'goal': run['goal'], 'state': run['state'],
                          'created_at': run['created_at'], 'revision': record['revision']})
        items.sort(key=lambda row: row['created_at'], reverse=True)
        return {'items': items, 'has_more': selected['has_more']}

    def prepare(self, body):
        allowed = {'id', 'description', 'ref', 'context', 'budget', 'criteria', 'coordinator', 'review_provider', 'publish_sources', 'predecessor_id','acceptance_policy','planning_review_policy','coordination_policy','work_dispatch_policy','default_worker_provider','perception_policy','version_control','delivery_mode','retention_policy','selection_policy','selection','analysis','semantic_logic'}
        if type(body) is not dict or set(body) - allowed: raise ValueError('PROBLEM_PREPARE_FIELDS')
        identifier = body.get('id') or 'problem-' + uuid4().hex
        if type(identifier) is not str or not 1 <= len(identifier) <= 100 or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._' for c in identifier):
            raise ValueError('PROBLEM_ID')
        goal = kernel.text(body.get('description'), 'goal')
        body=deepcopy(body)
        product=None
        if 'delivery_mode' in body:
            from .problem_delivery import resolve_mode
            product=resolve_mode(body['delivery_mode'],goal)
            body['delivery_mode']=product['mode']
        if body.get('delivery_mode')=='ANALYSIS' and body.get('selection_policy')!='BOUND_ARTIFACT_V1':
            raise ValueError('ANALYSIS_CURRENT_BOUND_ARTIFACT_REQUIRED')
        if 'analysis' in body and body.get('delivery_mode')!='ANALYSIS':
            raise ValueError('ANALYSIS_OPTIONS_REQUIRE_ANALYSIS_RESULT')
        acceptance = body.get('acceptance_policy',self.acceptance_policy)
        if acceptance not in {'GOAL_OBLIGATIONS_V1','LEGACY_PROPOSAL_V1'}:
            raise ValueError('PROBLEM_ACCEPTANCE_POLICY')
        planning_review = body.get('planning_review_policy', 'NONE')
        if planning_review not in {'NONE', PLAN_REVIEW_POLICY}:
            raise ValueError('PROBLEM_PLANNING_REVIEW_POLICY')
        if planning_review == PLAN_REVIEW_POLICY and acceptance != 'GOAL_OBLIGATIONS_V1':
            raise ValueError('PROBLEM_PLANNING_REVIEW_REQUIRES_GOAL_AGENDA')
        from .problem_declared_work import POLICY as work_policy, MANUAL
        coordinator_assigned=(body.get('coordination_policy')==problem_generation.POLICY
            and body.get('coordinator','LOCAL')=='SAAS')
        dispatch=body.get('work_dispatch_policy',MANUAL if coordinator_assigned else
            work_policy if planning_review==PLAN_REVIEW_POLICY else MANUAL)
        if dispatch not in {work_policy,MANUAL}:raise ValueError('PROBLEM_WORK_DISPATCH_POLICY')
        if dispatch==work_policy and planning_review!=PLAN_REVIEW_POLICY:raise ValueError('PROBLEM_WORK_DISPATCH_REQUIRES_REVIEW')
        worker_provider=body.get('default_worker_provider','LOCAL')
        if worker_provider not in {'LOCAL','SAAS'}:raise ValueError('PROBLEM_WORKER_PROVIDER')
        provider = body.get('coordinator', 'LOCAL')
        if provider not in {'LOCAL', 'SAAS'}: raise ValueError('PROBLEM_COORDINATOR_PROVIDER')
        reviewer = body.get('review_provider', 'AUTO')
        if reviewer not in {'AUTO', 'LOCAL', 'SAAS'}: raise ValueError('PROBLEM_REVIEW_PROVIDER')
        context = {'selection': deepcopy(body.get('ref')), 'operator_context': deepcopy(body.get('context') or {})}
        from .problem_logics import bind as bind_logic
        context['semantic_process_logic']=bind_logic(body.get('semantic_logic','TIGER'))
        subject = None
        if body.get('selection_policy') and body.get('ref') is None:raise ValueError('PROBLEM_SELECTION_REQUIRED')
        if body.get('ref') is not None:
            if body.get('selection_policy'):
                from .problem_selection import resolve_subject
                subject,resolved_context=resolve_subject(self.o,body['ref'],body.get('context') or {},register=False)
                context['operator_context']=resolved_context
            else:
                subject = self.o.model.fresh_subject(body['ref'], body.get('context') or {})
            context['subject'] = {k: deepcopy(subject[k]) for k in ('ref', 'core', 'coverage', 'context_digest') if k in subject}
            if body.get('version_control') == 'GIT_REVIEW_V1' and subject.get('artifact', {}).get('id'):
                from .functional_catalog import FunctionalCatalog
                authored = FunctionalCatalog(self.o.workspace, self.o.root)._profile(subject['artifact'], verify_sources=False)
                if authored['revision']:
                    profile = self.o.registry.get(authored['id'])['artifact']
                    context['architecture_model'] = {'pin': {k: profile[k] for k in ('id','revision','digest')},
                        'model': deepcopy(authored), 'qualification': 'AUTHORED_PLAN;NOT_IMPLEMENTATION_OR_RUNTIME_PROOF'}

            context['source_index'] = [{'path': row['path'], 'sha256': row.get('sha256'),
                **({'bytes':row['bytes']} if type(row.get('bytes')) is int and row['bytes']>=0 else {})}
                                       for row in subject.get('sources', []) if row.get('path')]
        if 'selection_policy' in body or 'selection' in body:
            from .problem_selection import bind
            context['bound_subject'] = bind(body, subject)
            context['selection'] = deepcopy(context['bound_subject']['ref'])
        if product:context['product_resolution']=deepcopy(product)
        if body.get('delivery_mode')=='ANALYSIS':
            from .artifact_analysis import specification
            context['analysis_spec']=specification(body.get('analysis'))
        limits = kernel.budget(body.get('budget'))
        if body.get('delivery_mode')=='SOURCE_CHANGE' and any(row['path'].startswith('src/lion_studio/web/') for row in context.get('source_index',[])):
            selected='src/lion_studio/data/workspace_contracts.json'
            try:
                reading=self.o.source.read(selected);definition=json.loads(reading['text'])
                if definition.get('schema')=='lion.workspace-contracts/v1':
                    from .workspace_contracts import source_mounts
                    context['construction_contract']={'source_pin':{'path':selected,'sha256':reading['sha256']},
                        'modules':definition.get('reusable_modules',{}),'rules':definition['rules'],
                        'source_mounts':source_mounts(definition),
                        'qualification':'PINNED_TARGET_SOURCE_DEFINITION;READ_COMPONENTS_BEFORE_EDITING;NOT_PROOF'}
            except (ValueError,OSError):pass
        from .problem_component_context import snapshot as component_snapshot
        component_index=component_snapshot(self.o,body.get('coordination_policy'),context.get('selection'))
        if component_index is not None:context['ui_component_index']=component_index
        if body.get('coordination_policy')==problem_generation.POLICY:
            from .problem_resource_input import configuration as resource_configuration
            resource_policy=resource_configuration(self.o.root,self.o.registry.workspace)
            if resource_policy is not None:
                context['cognitive_resource_input']=resource_policy
            if body.get('delivery_mode')=='SOURCE_CHANGE':
                # A new, explicit source-construction product opts into its
                # versioned recipient view before intent/context are sealed.
                # Legacy untyped missions and old snapshots retain their port
                # and cursor representations; they never inherit this change.
                from .problem_construction_context import POLICY as construction_policy
                context['construction_context_policy']=construction_policy
                from .problem_plan_context import POLICY as repair_context_policy
                context['plan_repair_context_policy']=repair_context_policy
            from .problem_transport_wait import POLICY as transport_policy
            context['transport_continuation_policy']=transport_policy
            # The SaaS adapter already observes admitted requests for this
            # finite owner budget. Do not confuse LOCAL inference's 300s
            # timeout with the separate SaaS response observation window.
            watch=getattr(self.o.devices.broker,'max_watch_seconds',None)
            if type(watch) is int and 1<=watch<=600:
                from .problem_transport_wait import RESPONSE_POLICY, DISPATCH_CLOCK
                context['response_observation_policy']={'policy':RESPONSE_POLICY,
                    'max_seconds':watch,'owner':'CanonicalSaaSBroker.max_watch_seconds',
                    'clock_basis':DISPATCH_CLOCK,
                    'qualification':'FROZEN_FINITE_OBSERVATION_BUDGET;NO_REPLAY_OR_NEW_INFERENCE'}
        request = digest({**body, 'id': identifier, 'budget': limits, 'context': context, 'coordinator': provider})
        with self.o.lock:
            try: old = self._load(identifier)
            except KeyError: old = None
            if old:
                if old['payload']['request_digest'] != request: raise ConflictError('PROBLEM_ID_REUSED')
                return self.view(old)
            run = kernel.create(identifier, goal, context, catalog(analysis=body.get('delivery_mode')=='ANALYSIS'), limits=limits, criteria=body.get('criteria'))
            binding = unwrap(self.o.invoke('runtime.binding', {}))
            run.update(source_root_binding=digest(str(self.o.root)), reference=deepcopy(body.get('ref')),
                       local_runtime_binding={k: binding.get(k) for k in ('binding_digest', 'local_model_url')},
                       request_digest=request, coordinator=provider, review_provider=reviewer, publish_sources=body.get('publish_sources', True),
                       calls=[], active_call=None, created_at=now(), updated_at=now(), events=[], acceptance_policy=acceptance,
                       adapter_contract_digest=adapter_digest(), model_policy='ROLE_SELECTED_PER_INVOCATION;SHARED_ANCESTRY_EXPLICIT',
                       publication=None, source_pins={},
                       source_workflow={'policy': problem_workspace.POLICY, 'artifact_id': None})
            if context.get('construction_contract'):
                pin=context['construction_contract']['source_pin'];run['source_pins'][pin['path']]=pin['sha256']
            if context.get('bound_subject'):
                from .problem_selection import POLICY as selection_policy
                run['selection_policy']=selection_policy
                run['bound_subject']=deepcopy(context['bound_subject'])
                run['reference']=deepcopy(run['bound_subject']['ref'])
            run['mission_id'] = 'mission-tiger-' + digest([run['source_root_binding'], identifier])[:40]
            if 'planning_review_policy' in body:
                run['planning_review_policy'] = planning_review
            if 'coordination_policy' in body:
                from .problem_generation import POLICY as generation_policy
                if body['coordination_policy']!=generation_policy or planning_review!=PLAN_REVIEW_POLICY:
                    raise ValueError('PROBLEM_COORDINATION_POLICY')
                run['coordination_policy']=generation_policy
            run.update(work_dispatch_policy=dispatch,default_worker_provider=worker_provider)
            for key,allowed_values in [('perception_policy',{'SOURCE_BOUND_UI_V1'}),('version_control',{'GIT_REVIEW_V1'})]:
                if key in body:
                    if body[key] not in allowed_values:raise ValueError('PROBLEM_'+key.upper())
                    run[key]=body[key]
            if 'delivery_mode' in body:
                from .problem_delivery import MODES
                if body['delivery_mode'] not in MODES:raise ValueError('PROBLEM_DELIVERY_MODE')
                run['delivery_mode']=body['delivery_mode']
            if product:run['product_resolution']=deepcopy(product)
            if body.get('delivery_mode')=='ANALYSIS':
                from .problem_analysis import initialize
                if acceptance!='GOAL_OBLIGATIONS_V1':raise ValueError('ANALYSIS_GOAL_CONTRACT_REQUIRED')
                run['publish_sources']=False
                initialize(run)
            from .problem_retention import POLICY as retention_policy
            if 'retention_policy' in body and body['retention_policy']!=retention_policy:
                raise ValueError('PROBLEM_RETENTION_POLICY')
            if body.get('retention_policy') or limits['max_steps']>128 or limits['max_seconds']>14400:
                run['retention_policy']=retention_policy
            if type(run['publish_sources']) is not bool: raise ValueError('PROBLEM_PUBLISH_SOURCES_BOOLEAN')
            predecessor = body.get('predecessor_id')
            if predecessor:
                prior = self._load(predecessor)
                previous = prior['payload']
                # Preserve old episodes as observations of history, never as
                # current source state, authority or proof for a new candidate.
                from .problem_provider_progress import experience as provider_experience
                run['context']['experience'] = {'id': prior['id'], 'revision': prior['revision'], 'digest': prior['digest'],
                    'state': previous.get('state'), 'reason': previous.get('reason'),
                    'findings': deepcopy((previous.get('saas_review') or {}).get('findings', [])),
                    'defer': deepcopy(previous.get('defer')), 'obstacles': problem_recovery.frame(previous)['unresolved_obstacles'],
                    'provider_experience':provider_experience(previous),
                    'qualification': 'ARCHIVED_EXPERIENCE;REVALIDATE_BEFORE_USE'}
                run['context_digest'] = digest(run['context'])
            run['semantic_cloud'] = semantic_projection(run)
            run['semantic_intent_digest'] = run['semantic_cloud']['mission_intent']['intent_digest']
            run['program'] = self.mission.register({'id': identifier, 'mission_id': run['mission_id'], 'epoch': 1,
                'context_digest': run['context_digest'], 'criteria_digest': program_input_digest(run),
                'description': goal, 'reference': deepcopy(run['reference']),
                'budget': {'max_seconds': limits['max_seconds'], 'max_attempts': 1}})
            record = self.o.registry.put({'id': identifier, 'identity_ref': 'problem:' + identifier,
                'kind': KIND, 'name': 'Tygrys · ' + goal[:200], 'description': goal,
                'scope': 'CANDIDATE', 'payload': run}, 0)['artifact']
            return self.view(record)

    def _event(self, run, kind, message, **data):
        data={'problem_id':run['id'],'step':run['step'],'event_kind':kind,**data}
        if run.get('bound_subject'):
            data['subject_selection_digest']=run['bound_subject']['selection_digest']
        run['events'].append({'seq': len(run['events']) + 1, 'at': now(), 'kind': kind, 'message': message, **data})
        self.o.observations.event(run['id'], ['tiger', len(run['events'])], 'TIGER', message, data=data)

    def _current(self, run):
        if run['adapter_contract_digest'] != adapter_digest(): raise ConflictError('PROBLEM_ADAPTER_CONTRACT_CHANGED')
        if (run['context_digest'] != digest(run['context'])
                or run['program']['binding']['context_digest'] != run['context_digest']
                or run['program']['binding']['criteria_digest'] != program_input_digest(run)):
            raise ConflictError('PROBLEM_BOUND_INPUT_CHANGED')
        if run.get('semantic_cloud') != semantic_projection(run):
            raise ConflictError('PROBLEM_SEMANTIC_CONTEXT_CHANGED')
        from .problem_selection import check_current
        check_current(self.o,run)
        current = unwrap(self.o.invoke('runtime.binding', {}))
        if any(current.get(k) != v for k, v in run['local_runtime_binding'].items()):
            raise ConflictError('PROBLEM_RUNTIME_BINDING_CHANGED')

    def start(self, body):
        if type(body) is not dict or set(body) != {'id', 'expected_digest'}: raise ValueError('PROBLEM_START_FIELDS')
        # Observe outside the registry lock. Recheck the exact prepared
        # revision afterwards; a concurrent start cannot create two sessions.
        checker=getattr(self.models,'start_blockage',None)
        if callable(checker):
            with self.o.lock:
                preview=self._load(body['id']);candidate=preview['payload']
                inspect=(candidate['state']=='PREPARED' and candidate.get('coordinator')=='SAAS')
                if inspect:
                    if preview['digest']!=body['expected_digest']:raise ConflictError('PROBLEM_PREPARATION_CHANGED')
                    self._current(candidate)
            blockage=checker() if inspect else None
            if (type(blockage)is dict and blockage.get('schema')=='lion.problem-start-blockage/v1'
                    and blockage.get('status')=='BLOCKED'):
                with self.o.lock:
                    record=self._load(body['id']);run=deepcopy(record['payload'])
                    if record['digest']!=body['expected_digest'] or run['state']!='PREPARED':
                        raise ConflictError('PROBLEM_PREPARATION_CHANGED')
                    self._current(run)
                    if (run.get('start_blockage') or {}).get('basis_digest')==blockage['basis_digest']:
                        return self.view(record)
                    run['start_blockage']={**deepcopy(blockage),'observed_at':now()}
                    self._event(run,'PROVIDER','Nie uruchomiono misji · wcześniejsza wysyłka wymaga odczytu',
                        status='START_BLOCKED',reason=blockage['reason'],external_send_count=0)
                    return self.view(self._save(run))
        with self.o.lock:
            record = self._load(body['id']); run = deepcopy(record['payload'])
            if run['state'] != 'PREPARED':
                if run.get('activation_digest') == body['expected_digest']: return self.view(record)
                raise ConflictError('PROBLEM_ALREADY_STARTED')
            if record['digest'] != body['expected_digest']: raise ConflictError('PROBLEM_PREPARATION_CHANGED')
            self._current(run)
            if run.get('start_blockage'):
                run['previous_start_blockage']=run.pop('start_blockage')
            self.mission.activate(run['id'], 1, run['program']['canonical_source_digest'], 'EXPLICIT_PROBLEM_START')
            run.update(state='REASONING', activated_at=now(), deadline_unix=time.time() + run['budget']['max_seconds'],
                       activation_digest=record['digest'])
            # One conversation is an actual bound session container. It is not
            # advertised as a persisted SaaS account thread before delivery.
            run['conversation'] = self.o.devices.broker.conversation('Tygrys · ' + run['goal'][:120],
                binding={'mission_id': run['program']['mission_id'], 'binding_epoch': 1,
                         'context_digest': run['context_digest'], 'space_id': 'problem:' + run['id']})
            self._event(run, 'START', 'Uruchomiono adaptacyjną pętlę Tygrysa')
            self.mission.run_phase(run['id'], 'BIND_CONTEXT', lambda: self.o._passed({'context_digest': run['context_digest']}), 1)
            self.mission.run_phase(run['id'], 'TIGER_SOLVE', lambda: {'state': 'WAITING', 'evidence': {'complete': False},
                'result': {'policy': kernel.POLICY}, 'reason': 'ADAPTIVE_AGENDA_IN_PROGRESS'}, 1)
            self._save(run)
        self._launch(run['id'])
        return self.get(run['id'])

    def _launch(self, identifier):
        if not self.background: return
        with self.o.lock:
            if identifier in self.jobs: return
            self.jobs.add(identifier)
        Thread(target=self._work, args=(identifier,), daemon=True, name='tiger-' + identifier[:40]).start()

    def _work(self, identifier):
        try:
            exact_readback=False
            while not self.stop_event.is_set():
                result = self.advance(identifier,readback_only=exact_readback)['run']
                if result['state'] in kernel.TERMINAL or result['state'] == 'WAITING_META_SBOM': break
                from .problem_transport_wait import active as transport_wait
                if (transport_wait(result) or {}).get('paused'):break
                exact_readback=self._automatic_readback(result)
                if result['state']=='OUTCOME_UNKNOWN' and not exact_readback:break
                self.stop_event.wait(2.0 if result.get('active_call') else .01)
        except Exception as exc:
            with self.o.lock:
                record = self._load(identifier); run = deepcopy(record['payload'])
                if run['state'] not in kernel.TERMINAL:
                    run.update(state='OUTCOME_UNKNOWN', reason=str(exc)[:1500])
                    self._event(run, 'READBACK', 'Wynik wymaga dokładnego odczytu', reason=run['reason'])
                    self._save(run)
        finally:
            with self.o.lock: self.jobs.discard(identifier)

    @staticmethod
    def _automatic_readback(run):
        from .problem_generation import enabled
        return enabled(run) and run.get('state')=='OUTCOME_UNKNOWN' and any(
            call['id']==run.get('active_call') and call['provider']=='SAAS'
            and call.get('dispatch_started') is True
            and not ((call.get('last_observation') or {}).get('response_wait') or {}).get('paused')
            for call in run.get('calls',[]))

    def _cognitive_input(self, run, *, purpose, provider, instruction, data, representation_level=0):
        """Pure final prompt projection shared by sizing and admission."""
        data = deepcopy(data)
        if purpose=='REASON' and data.get('deferral_review_request'):
            from .problem_decision import deferral_review_control
            from .problem_deferral_view import packet, INSTRUCTION
            return INSTRUCTION,packet(run,data,deferral_review_control(run),provider),None
        if purpose=='ANALYSIS_REPORT':
            return instruction,data,None
        source_role_allowed=capability_registration(run,data.get('allowed_action_ids'))['current_role_allowed_ids']
        if purpose=='PLAN_REPAIR':
            from .problem_plan_revision import packet, bind, INSTRUCTION,GENERATION_INSTRUCTION,COMPACT_GENERATION_INSTRUCTION
            from .problem_generation import enabled as generation_enabled
            instruction=(COMPACT_GENERATION_INSTRUCTION if provider=='SAAS' and representation_level>=8
                else GENERATION_INSTRUCTION) if generation_enabled(run) else INSTRUCTION
            from .problem_plan_acquisition import required as acquire_required
            if acquire_required(run):
                from .problem_plan_revision import ACQUISITION_INSTRUCTION
                instruction=ACQUISITION_INSTRUCTION
            binding=bind(run)
            value=packet(run,data,binding,provider,representation_level)
            from .problem_plan_context import enabled as repair_context_enabled,packet as repair_context_packet,INSTRUCTION as repair_context_instruction
            if provider=='SAAS'and repair_context_enabled(run):
                value=repair_context_packet(run,value,binding)
                instruction=repair_context_instruction
            return instruction,value,None
        if purpose=='PLAN_REVIEW':
            from .problem_plan_review import packet, INSTRUCTION,GENERATION_INSTRUCTION,SAAS_GENERATION_INSTRUCTION
            from .problem_generation import enabled as generation_enabled
            value=packet(run,data,provider)
            task=(SAAS_GENERATION_INSTRUCTION if provider=='SAAS' else GENERATION_INSTRUCTION) if generation_enabled(run) else INSTRUCTION
            if value.get('execution_obstacles'):
                task+=' Reassess execution_obstacles: acquisition is input, baseline facts are not post-change evidence, a new file needs a consumer. Prior ACCEPT does not resolve negative feedback.'
            if provider=='SAAS' and generation_enabled(run) and representation_level>=8:
                from .problem_saas_roles import plan_review
                value=plan_review(run,value,representation_level)
            return task,value,None
        if (purpose=='REVIEW' and provider=='SAAS' and problem_generation.enabled(run)
                and data.get('worker_delivery') is not None and representation_level>=8):
            from .problem_saas_roles import work_review
            from .problem_work_review import READ_INSTRUCTION,SAAS_INSTRUCTION
            return SAAS_INSTRUCTION+READ_INSTRUCTION,work_review(run,data),None
        if (purpose=='REASON' and not any(data.get(k) for k in
                ('plan_review_focus','data_verification_focus','verification_focus','expected_artifact_ids'))):
            from .problem_input_view import focus as input_focus,packet as input_packet
            acquisition=input_focus(run)
            if acquisition is not None:
                instruction,data=input_packet(run,data,acquisition,provider,source_role_allowed)
                return instruction,data,None
        if (purpose=='REASON' and run.get('planning_review_policy')==PLAN_REVIEW_POLICY
                and problem_agenda.view(run)['planning_required']):
            from .problem_intake import packet, INSTRUCTION, SAAS_INSTRUCTION
            value=packet(run,data,provider,representation_level)
            if provider=='SAAS' and representation_level>=8 and problem_generation.enabled(run):
                from .problem_saas_context import reconnaissance
                value=reconnaissance(run,value)
            instruction=SAAS_INSTRUCTION if provider=='SAAS' else INSTRUCTION
            if problem_generation.enabled(run):
                from .problem_intake import GENERATION_INSTRUCTION, GENERATION_SAAS_INSTRUCTION
                instruction=GENERATION_SAAS_INSTRUCTION if provider=='SAAS' else GENERATION_INSTRUCTION
            if value.get('intake_prerequisite'):
                from .problem_intake import ACQUISITION_INSTRUCTION
                instruction=ACQUISITION_INSTRUCTION
            if (value.get('reconnaissance') or {}).get('review_due'):
                instruction+=problem_reconnaissance.INSTRUCTION
            from .problem_decision import packet as decision_packet
            instruction,value=decision_packet(instruction,value,list(run['nodes']))
            if provider=='SAAS' and representation_level>=11 and problem_generation.enabled(run):
                from .problem_saas_context import (intake, reconnaissance, compact_intake,
                    INSTRUCTION as intake_instruction, COMPACT_INSTRUCTION, SYNTHESIS_INSTRUCTION)
                value=intake(run,value,problem_plan.bind(run),index_paths=representation_level>=12)
                value=reconnaissance(run,value)
                if representation_level>=13:
                    value=compact_intake(run,value)
                    from .problem_construction_context import packet as construction_packet,INSTRUCTION as construction_instruction
                    value=construction_packet(run,value)
                instruction=COMPACT_INSTRUCTION if representation_level>=13 else intake_instruction
                if value.get('reference_policy')=='BOUND_CONSTRUCTION_READ_CONTEXT_V1':instruction=construction_instruction
                if (value.get('reconnaissance') or {}).get('review_due'):
                    instruction+=SYNTHESIS_INSTRUCTION
            return instruction,value,None if value.get('intake_prerequisite') else problem_plan.bind(run)
        if (purpose=='REASON' and data.get('plan_review_mode')=='REPAIR'
                and run.get('planning_review_policy')==PLAN_REVIEW_POLICY):
            from .problem_plan_review import repair_packet, REPAIR_INSTRUCTION
            return REPAIR_INSTRUCTION,repair_packet(run,data),None
        initial_plan_binding = None
        if purpose == 'REASON':
            instruction,data,initial_plan_binding=initial_plan_input(run,instruction,data,provider)
            if (provider=='LOCAL' and initial_plan_binding is None
                    and run.get('planning_review_policy')==PLAN_REVIEW_POLICY):
                data=problem_reconnaissance.reasoning_projection(run,data)
        if purpose=='REASON' and provider=='SAAS' and data.get('data_verification_focus'):
            from .problem_tools import data_verification_port
            port=data_verification_port(data['data_verification_focus'],artifact_value_types(run))
            data.setdefault('interfaces',{})['goal.revise']=port.pop('interface')
            data.update(port)
            entries={entry['id']:entry for entry in run['catalog']}
            for name in ('artifact.read','context.read','problem.defer'):
                if name in data.get('allowed_action_ids',[]):
                    data['interfaces'][name]=(problem_recovery.compact_interface(name,entries[name]['input_schema'])
                        if name=='context.read'else problem_recovery.compact_schema(entries[name]['input_schema']))
            # This bounded role already has its exact DATA argument contract.
            # General source-construction registration is duplicate automatic
            # metadata, not required input for designing this data predicate.
            # Keep every supplied literal, scope, interface and feedback; the
            # call's independent role binding/admission below is unchanged.
            from .problem_decision import packet as decision_packet,feedback as decision_feedback
            instruction,data=decision_packet(instruction,data,list(run['nodes']))
            rejected=decision_feedback(run)
            if rejected is not None:data['decision_feedback']=rejected
            return instruction,data,None
        if purpose == 'REASON' and provider == 'LOCAL':
            # A provider handoff may start from a compact SaaS projection.
            # Rebind generation constraints to the owner state, rather than
            # losing them when a view omits their display fields.
            data=deepcopy(data)
            if run.get('planning_review_policy')==PLAN_REVIEW_POLICY:
                data['read_delivery_policy']=problem_reconnaissance.POLICY
                data['source_directory_choices']=initial_source_directories(run)
                from .problem_generation import enabled as generation_enabled
                if generation_enabled(run):
                    from .problem_input_limits import LOCAL_SOURCE_PAGE_CHARACTERS
                    data['read_page_limit']=LOCAL_SOURCE_PAGE_CHARACTERS
                    # A SaaS sizing/handoff view may index these coordinates.
                    # Rebuild LOCAL's bounded selection grammar from current
                    # owner observations, never from that display omission.
                    data.setdefault('repair_frame',{})['pinned_ranges']=deepcopy(
                        problem_recovery.frame(run)['pinned_ranges'])
            if 'verification_focus' not in data:
                from .problem_generation import focus as generation_focus
                focus=None if generation_focus(run) else self._verification_focus(run)
                if focus:data['verification_focus']=focus
            if data.get('verification_focus'):
                from .problem_ui_verification import POLICY as ui_policy,CONTRACT as ui_contract
                if ui_policy in data['verification_focus']['providers']:
                    data['registered_checker_property_semantics']={ui_policy:deepcopy(ui_contract['property_semantics'])}
            known=set(problem_agenda.known_source_paths(run))
            data['known_source_paths']=sorted(known) if len(known)<=64 else None
            artifacts=run.get('artifacts',{});artifact_ids=sorted(artifacts)
            if (run.get('planning_review_policy')==PLAN_REVIEW_POLICY and
                    not data.get('plan_review_focus') and not data.get('verification_focus')):
                frontier=problem_reconnaissance.construction_frontier(run)
                if frontier:data['construction_frontier']=frontier
            source_ids=sorted(key for key,value in artifacts.items() if value.get('kind')=='SOURCE_CHANGES')
            obligations=(run.get('goal_agenda') or {}).get('obligations',[])
            implementation=[row for row in obligations if row['kind']=='IMPLEMENTATION']
            protocols=(problem_workspace.output_protocols(run) if problem_agenda.enabled(run)
                else {'data_output_ids':[],'source_changes_output_ids':[]})
            data_output_ids=set(protocols['data_output_ids'])
            data['source_destination_paths']=sorted({path for row in implementation
                if row.get('artifact_id') not in data_output_ids for path in row.get('paths',[])})
            data['worker_source_inventory']=[{k:deepcopy(row[k]) for k in ('path','file_characters') if k in row}
                for row in problem_recovery.frame(run)['source_inventory']]
            captured_paths={row['path'] for row in data['worker_source_inventory']}
            data['worker_source_inventory'].extend({'path':row['path'],'file_characters_upper_bound':row['bytes']}
                for row in run.get('context',{}).get('source_index',[]) if row.get('path') not in captured_paths
                and type(row.get('bytes')) is int and row['bytes']>=0)
            captured_paths.update(row['path'] for row in data['worker_source_inventory'])
            data['worker_source_inventory'].extend(row for row in problem_worker.discovered_inventory(run)
                if row['path'] not in captured_paths)
            data['worker_batch_limit']=4
            from .problem_generation import enabled as generation_enabled
            from .problem_generation import source_batch_limit
            duplicate_batch_seen=generation_enabled(run) and source_batch_limit(run)==1
            if duplicate_batch_seen:data['worker_batch_limit']=1
            for previous in reversed(run['observations']):
                if duplicate_batch_seen:break
                if previous['operation']['capability']!='source.worker':continue
                if previous['result'].get('status') in {'PROPOSED','NO_CHANGES_PROPOSED'}:break
                if str(previous['result'].get('reason','')).startswith('PROBLEM_WORKER_DUPLICATE_PATH'):
                    data['worker_batch_limit']=1;break
            planned_ids=sorted({row['artifact_id'] for row in implementation if row.get('artifact_id')})
            declared_ids={row['id'] for row in problem_workspace.outputs(run)}
            explicit=run['context'].get('operator_context',{}).get('artifact_id')
            if type(explicit) is str and 1<=len(explicit)<=100:declared_ids.add(explicit)
            source_planned={row['artifact_id'] for row in implementation if row.get('artifact_id') and
                (row.get('paths') or row['artifact_id'] in source_ids)}
            if run.get('planning_review_policy')==PLAN_REVIEW_POLICY:
                data['source_work_bindings']=[{'obligation_id':row['id'],'artifact_id':row['artifact_id'],
                    'paths':deepcopy(row['paths'])} for row in implementation if row.get('paths') and
                    row.get('artifact_id') not in data_output_ids and not problem_worker.input_need(run,row['id'])]
                data['worker_input_needs']={row['id']:need for row in implementation
                    if (need:=problem_worker.input_need(run,row['id']))}
                from .problem_generation import focus as generation_focus
                focused=generation_focus(run)
                if focused and not any(data.get(key) for key in ('verification_focus','plan_review_focus','expected_artifact_ids','data_verification_focus')):
                    from .problem_generation import work_choices
                    focused_ids={row['id'] for row in work_choices(run,focused)}
                    data['source_work_bindings']=[row for row in data['source_work_bindings']
                        if row['obligation_id'] in focused_ids]
            behavior_ids=[row['id'] for row in run['observations'] if
                row.get('epistemic_class') in {'OBS','ANCH'} and row.get('observer','').startswith('deterministic:')
                and row['operation']['capability']=='source.check'
                and row['result'].get('behavior',{}).get('status') in {'PASS','FAIL'}]
            shared=(run.get('source_workflow') or {}).get('artifact_id')
            worker_ids=(set(source_planned)|set(source_ids))-data_output_ids
            if shared in data_output_ids:shared=None
            if shared:worker_ids.add(shared)
            data_ids=sorted(set(planned_ids)-worker_ids)
            if type(data.get('expected_artifact_ids')) is list:
                data_ids=[key for key in data_ids if key in data['expected_artifact_ids']]
            data['operation_subjects']={'artifact_ids':artifact_ids,'source_artifact_ids':source_ids,
                'snapshot_paths':sorted(path for path,pin in run.get('source_pins',{}).items() if pin is not None),
                'behavior_observation_ids':behavior_ids,'implementation_ids':sorted(declared_ids),
                'data_output_ids':sorted(data_output_ids),
                'source_output_ids':protocols['source_changes_output_ids'],
                'criterion_ids':[row['id'] for row in run['criteria']],
                'worker_artifact_ids':[shared] if shared else sorted(worker_ids),
                'data_artifact_ids':data_ids if implementation else None,
                'artifact_value_types':artifact_value_types(run),
                'discovered_capability_ids':discovered_capability_ids(run),
                'data_verification_focus':deepcopy(data.get('data_verification_focus')),
                'plan_review_focus':deepcopy(data.get('plan_review_focus')),
                'data_kinds':sorted({'REPORT','DATA_RESULT','TEXT_RESULT','DOCUMENT','PLAN','ANALYSIS','GENERIC'}|
                    {value['kind'] for value in artifacts.values() if value.get('kind') and value['kind']!='SOURCE_CHANGES'})}
            unavailable=set()
            if not source_ids:unavailable.add('source.check')
            if not behavior_ids:unavailable.add('goal.evidence')
            if not artifact_ids:unavailable.update({'evidence.check','artifact.read'})
            if not any(pin is not None for pin in run.get('source_pins',{}).values()):unavailable.add('source.snapshot')
            if (shared in artifacts and artifacts[shared].get('kind')=='SOURCE_CHANGES'
                    and artifacts[shared].get('value',{}).get('changes')):
                unavailable.add('source.snapshot')
            if implementation and not data_ids:unavailable.add('artifact.propose')
            if run.get('planning_review_policy')==PLAN_REVIEW_POLICY and worker_ids and not data_ids:
                unavailable.update(PURE)
            if (run.get('planning_review_policy')==PLAN_REVIEW_POLICY and source_ids and not data_ids
                    and not run['criteria'] and not any(row.get('check') for row in obligations)):
                # No DATA predicate was declared. Source syntax/behavior have
                # their own checker; expanding JSON metadata predicates here
                # both obscures the actual work and consumes the small input.
                unavailable.add('evidence.check')
            if run.get('delivery_mode')!='ANALYSIS':unavailable.update({'artifact.analyze','analysis.validate'})
            planning=problem_agenda.enabled(run) and problem_agenda.view(run)['planning_required']
            if problem_agenda.enabled(run) and not worker_ids:unavailable.add('source.worker')
            if 'source_work_bindings' in data and not data['source_work_bindings']:
                unavailable.add('source.worker')
            if planning:
                data['allowed_action_ids']=[name for name in INITIAL_PLAN_ACTIONS
                    if not (name=='source.read' and data.get('initial_source_reads')==[])
                    and not (name=='source.discover' and data.get('initial_source_directories')==[])]
            else:
                allowed=data.get('allowed_action_ids',[c['id'] for c in run['catalog']])
                data['allowed_action_ids']=[name for name in allowed if name not in unavailable]
            admissible=set(data['allowed_action_ids'])
            entries={entry['id']:entry for entry in run['catalog']}
            if planning:
                data['capabilities']=[{'id':name,'required':entries[name]['input_schema'].get('required',[])}
                    for name in data['allowed_action_ids'] if name in entries]
            else:
                # Ordinary ids already name static registered contracts.
                # Composed ids keep their typed carrier for the runtime's
                # retained-recipe grammar; no complete schema is repeated.
                data['capabilities']=[{'id':name} if name.startswith('composed:') else name
                    for name in data['allowed_action_ids'] if name in entries]
            from .problem_tools import action_response_schema
            generation=action_response_schema(worker_code=True,workspace=data.get('source_workspace') or {},
                focus_ids=data.get('focus_ids'),finish_ids=data.get('finish_artifact_ids'),
                allowed_ids=data['allowed_action_ids'],strict_carrier=True,source_paths=data['known_source_paths'],
                operation_subjects=data['operation_subjects'],verification_focus=data.get('verification_focus'),
                initial_plan_binding=initial_plan_binding,initial_source_reads=data.get('initial_source_reads'),
                initial_source_directories=data.get('initial_source_directories'))
            generation=problem_worker.constrain_selection_grammar(generation,data)
            generation=problem_reconnaissance.constrain_read_grammar(generation,data)
            actual={row['properties']['capability']['enum'][0]:row['properties']['arguments']
                for row in generation['properties']['operation']['oneOf']}
            interfaces={}
            names=['capability.discover','context.read']
            if data.get('data_verification_focus'):names.append('goal.revise')
            if data.get('plan_review_focus'):names.extend(PLAN_REVIEW_ACTIONS)
            if planning:names.extend(['goal.plan','source.read','source.discover','source.search'])
            else:
                if problem_agenda.enabled(run) and any(row['status'] in {'UNKNOWN','BLOCKED','FAIL','READY_TO_IMPLEMENT','NEEDS_INPUT','NEEDS_REPAIR'}
                        for row in problem_agenda.view(run)['obligations']):
                    names.append('goal.revise')
                if worker_ids:
                    names.extend(['source.worker','source.read'])
                    if run.get('planning_review_policy')==PLAN_REVIEW_POLICY:names.append('source.search')
                names.extend(['artifact.propose','data.aggregate','data.select','text.transform'])
                if artifacts:names.extend(['artifact.read','evidence.check'])
                if data.get('verification_focus'):names.extend(['source.check','verification.discover'])
                latest=run['observations'][-1] if run['observations'] else None
                if latest and latest['result'].get('status') in {'FAIL','FAILED','REJECTED_PROPOSAL','REJECTED'}:
                    names.append(latest['operation']['capability'])
            for name in dict.fromkeys(names):
                if name in actual:
                    interfaces[name]=(problem_recovery.compact_interface(name,actual[name])
                        if name in {'context.read','source.worker'}else problem_recovery.compact_schema(actual[name]))
                    if name=='source.read' and planning:
                        interfaces[name]={'arguments':'copy one exact item from initial_source_reads; each item is an owner-selected bounded page'}
                    elif name=='source.discover' and planning:
                        interfaces[name]={'arguments':'copy one exact item from initial_source_directories'}
                    if name=='goal.plan' and initial_plan_binding is not None:
                        interfaces[name]=problem_recovery.compact_schema(actual[name])
                    elif name in {'goal.plan','goal.revise'}:
                        interfaces[name]['obligations*']['items']={'oneOf':[
                            problem_recovery.compact_schema(row) for row in actual[name]['properties']['obligations']['items']['oneOf']]}
                        if name=='goal.revise' and data.get('plan_review_focus'):
                            # The exact provider grammar retains every enum.
                            # Its readable variants share the same trusted ID
                            # list instead of repeating it for every row kind.
                            for row in interfaces[name]['obligations*']['items']['oneOf']:
                                row['id*']='one of plan_review_focus.obligation_ids'
                    elif name=='source.worker':
                        options=[option['properties']['arguments'] for option in generation['properties']['operation']['oneOf']
                            if option['properties']['capability']['enum']==['source.worker']]
                        readable=[]
                        for option in options:
                            item=problem_recovery.compact_interface('source.worker',option)
                            item['sources*']['items']={'oneOf':[problem_recovery.compact_schema(row)
                                for row in option['properties']['sources']['items']['oneOf']]}
                            readable.append(item)
                        interfaces[name]=readable[0] if len(readable)==1 else {'oneOf':readable}
                    elif name=='source.check' and data.get('registered_checkers') and data.get('verification_focus'):
                        options=[problem_recovery.compact_schema(option['properties']['arguments']) for option in
                            generation['properties']['operation']['oneOf']
                            if option['properties']['capability']['enum']==['source.check']]
                        interfaces[name]=options[0] if len(options)==1 else {'oneOf':options}
            data['interfaces']=interfaces
            if data.get('registered_checkers') and data.get('verification_focus'):
                for entry in data['registered_checkers']:
                    # Keep the typed field alternatives above, once. The
                    # registered contract still supplies purpose and meaning.
                    entry.pop('configuration',None)
                    meanings=(data.get('registered_checker_property_semantics') or {}).get(entry['id'])
                    if meanings==entry.get('contract',{}).get('property_semantics'):
                        entry.get('contract',{}).pop('property_semantics',None)
                data['contract_projection']='TYPED_CONFIGURATIONS_IN_INTERFACES;PROPERTY_SEMANTICS_IN_REGISTERED_CHECKER_PROPERTY_SEMANTICS;OWNER_CONTRACTS_UNCHANGED'
                if data.get('candidate') is not None and data.get('bound_source_assets'):
                    data['candidate']={'artifact_id':data.get('artifact_id'),'candidate_digest':data.get('candidate_digest'),
                        'read':problem_context.child('/artifacts',data['artifact_id']),
                        'qualification':'EXACT_SOURCE_WINDOWS_IN_BOUND_SOURCE_ASSETS;COMPLETE_ARTIFACT_RETAINED'}
            data.pop('repair_interface',None)
            if not planning:
                data['interface_lookup']={'capability':'capability.discover','argument':'id'}
                if 'goal_agenda' in data:data['goal_agenda']=compact_agenda(run,transport_minimum=True)
            data['operation_preconditions']='OWNER_SUBJECTS_ONLY;CATALOG_RETAINED;GENERATION_GRANTS_NO_AUTHORITY'
            data['execution_semantics']=(
                'source.worker proposes files; artifact.propose non-file JSON. Neither executes a write. '
                'File work needs paths, including new destinations. goal.revise corrects DATA/file errors, grants no authority. '
                'Use deterministic computation. capability.discover.id is a tool id, not an artifact or path.')
            data['interface_purposes']={name:entries[name]['description'] for name in interfaces if name in entries}
            if 'source.worker' in data['interface_purposes']:
                data['interface_purposes']['source.worker']='Propose bounded code edits on selected files for a work item; no source write or behavioral proof.'
            if run.get('reasoning_projection_level',0) or representation_level:
                data.pop('interface_purposes',None)  # Exact typed interfaces remain.
        if purpose=='REASON' and provider=='SAAS' and run.get('planning_review_policy')==PLAN_REVIEW_POLICY and data.get('plan_review_focus'):
            from .problem_prompt_view import plan_review_packet, PLAN_REVIEW_INSTRUCTION, CRITIC_INSTRUCTION
            data = plan_review_packet(run, data)
            instruction = CRITIC_INSTRUCTION if data.get('plan_review_mode') == 'CRITIC' else PLAN_REVIEW_INSTRUCTION
        if purpose=='REASON' and run.get('planning_review_policy')==PLAN_REVIEW_POLICY:
            data=deepcopy(data)
            data['capability_registration']=capability_registration(run,data.get('allowed_action_ids'))
            # The exact registered IDs, role IDs and typed interfaces above
            # replace this duplicate display inventory, not the owner catalog.
            data.pop('capabilities',None)
            if provider == 'SAAS' and (representation_level >= 6 or data.get('plan_review_focus')):
                registration = data['capability_registration']
                registration.pop('registered_ids', None)
                registration['registered_catalog'] = {'capability': 'capability.discover', 'arguments': {}}
                # These labels repeat the retained role/LPCL trust boundary.
                # Preserve every literal input and admission gate.
                registration.pop('qualification', None)
                registration['construction']['requires'] = ['SOURCE_PLAN', 'EXACT_PLAN_REVIEW', 'BOUND_INPUT_PROVIDER_PINS_BUDGET']
                registration['construction']['new_file_paths'] = 'SAFE_RELATIVE_DESTINATIONS'
                for indexed in ('input_context', 'retained_inputs'):
                    if type(data.get(indexed)) is dict:
                        data[indexed].pop('qualification', None)
                if representation_level >= 8 and initial_plan_binding is not None:
                    # Initial planning used to retain a second copy of its
                    # exact role IDs and discovery address while later phases
                    # removed them. This final view keeps the typed plan port,
                    # role scope, goal, criteria, selected input and binding.
                    data.pop('allowed_action_ids', None)
                    registration.pop('contracts', None)
                    registration.pop('registered_catalog', None)
                    registration['construction'].pop('new_file_paths', None)
                    registration['construction'].pop('requires', None)
                if (representation_level >= 8 and initial_plan_binding is None) or data.get('plan_review_mode') == 'CRITIC':
                    # The exact role ID list survives once in registration.
                    # Verification's typed projection consumes these exact
                    # allowed IDs below; an index cannot replace its control.
                    if not data.get('verification_focus'):data.pop('allowed_action_ids', None)
                    registration.pop('registered_catalog', None)
                    registration.pop('contracts', None)
                    registration['construction'].pop('new_file_paths', None)
                    registration['construction'].pop('requires', None)
                if representation_level >= 8 and initial_plan_binding is None and not data.get('plan_review_focus'):
                    scope = registration.pop('current_role_allowed_ids')
                    scope_digest = digest(scope)
                    registration['role_scope_read'] = '/problem/role_scopes/'+scope_digest
        if purpose == 'REASON' and provider == 'SAAS' and run.get('planning_review_policy') == PLAN_REVIEW_POLICY:
            from .problem_prompt_view import decision_port
            data['decision_port'] = decision_port(data.get('focus_ids') or list(run['nodes']))
            if data.get('plan_review_mode') == 'CRITIC' or representation_level >= 8 and initial_plan_binding is None:
                # Explanatory text types are sufficient in this view. The
                # actual decoder retains every length/type constraint.
                for key in ('hypothesis*','counter_hypothesis*','falsifier*'):
                    data['decision_port'][key] = 'string'
                data['decision_port']['core*'] = {key:'string' for key in data['decision_port']['core*']}
                if data.get('plan_review_mode') == 'CRITIC':
                    registration = data['capability_registration']
                    data['capability_registration'] = {key: registration[key] for key in ('phase','current_role_allowed_ids')}
                    data['capability_registration']['source_worker_registered'] = registration['construction']['registered']
                data.pop('focus_ids', None)
                data.pop('plan_review_mode', None)
        if purpose=='REASON' and provider=='LOCAL' and run.get('planning_review_policy')==PLAN_REVIEW_POLICY:
            delivery=problem_reconnaissance.latest_delivery(run)
            if delivery is not None:data={**data,'latest_tool_result':delivery}
        if data.get('verification_focus'):
            # Complete checker types and purpose remain in interfaces and
            # registered_checkers. A second catalog description is metadata,
            # not more source context. Exact contracts stay discoverable.
            data.pop('interface_purposes',None)
            data.get('capability_registration',{}).pop('registered_ids',None)
            from .problem_prompt_view import verification_packet
            data=verification_packet(run,data)
        if (purpose=='REASON' and provider=='SAAS' and representation_level>=8
                and run.get('planning_review_policy')==PLAN_REVIEW_POLICY
                and initial_plan_binding is None and (run.get('source_workflow') or {}).get('artifact_id')
                and not any(data.get(key) for key in ('plan_review_focus','data_verification_focus','verification_focus','expected_artifact_ids'))):
            from .problem_execution_view import packet as execution_packet, INSTRUCTION as execution_instruction
            data=execution_packet(run,data,source_role_allowed)
            instruction=execution_instruction
        if purpose=='REASON' and run.get('planning_review_policy')==PLAN_REVIEW_POLICY:
            from .problem_generation import focus as generation_focus,packet as generation_packet,INSTRUCTION as generation_instruction,SAAS_INSTRUCTION as generation_saas_instruction,SAAS_EVIDENCE_INSTRUCTION as generation_saas_evidence_instruction,SAAS_DIRECTION_INSTRUCTION
            focused=generation_focus(run)
            if focused and not any(data.get(key) for key in ('plan_review_focus','data_verification_focus','verification_focus','expected_artifact_ids')):
                data=generation_packet(run,data,provider,focused,representation_level)
                instruction=generation_saas_instruction if provider=='SAAS' else generation_instruction
                if provider=='SAAS' and focused.get('mode')=='EVIDENCE_REPAIR':instruction=generation_saas_evidence_instruction
                elif provider=='SAAS' and representation_level>=8:instruction=SAAS_DIRECTION_INSTRUCTION
            from .problem_decision import packet as decision_packet, feedback as decision_feedback
            instruction,data=decision_packet(instruction,data,list(run['nodes']))
            rejected=decision_feedback(run)
            if rejected is not None:data['decision_feedback']=rejected
            if provider=='SAAS' and representation_level>=8 and data.get('work_focus',{}).get('work'):
                from .problem_generation import reference_packet,REFERENCE_POLICY,REFERENCE_INSTRUCTION
                data=reference_packet(run,data)
                if data.get('reference_policy')==REFERENCE_POLICY:
                    instruction=REFERENCE_INSTRUCTION
                    if data.get('input_delivery'):
                        instruction+=' Deliver unseen input_delivery units through sources or read-only context_refs; keep edit scope.'
                    if representation_level>=9:
                        from .problem_source_navigation import compact_packet,INSTRUCTION as coordinate_instruction
                        data=compact_packet(run,data);instruction=coordinate_instruction
                    if representation_level>=10:
                        from .problem_source_navigation import transport_packet,TRANSPORT_INSTRUCTION
                        data=transport_packet(run,data);instruction=TRANSPORT_INSTRUCTION
        if (purpose=='REASON' and provider=='SAAS' and data.get('verification_focus')
                and problem_generation.enabled(run)):
            from .problem_verification_view import saas_packet,SAAS_INSTRUCTION
            data=saas_packet(run,data)
            if not data.get('verification_failure_focus') and not data['verification_focus'].get('diagnostic_only'):
                instruction=SAAS_INSTRUCTION
        if purpose=='REASON' and problem_generation.enabled(run):
            from .problem_source_navigation import indexed_object_context
            data=indexed_object_context(data)
        return instruction, data, initial_plan_binding

    def _new_call(self, run, *, purpose, provider, role, instruction, data, max_tokens=3072, allow_input_handoff=False, representation_level=0):
        if run['model_calls'] >= run['budget']['max_model_calls']:
            kernel.defer(run, 'MODEL_CALL_BUDGET_EXHAUSTED'); return None
        if (purpose=='REASON' and provider=='SAAS' and allow_input_handoff
                and 'SAAS' in run.get('known_provider_refusals',{})):
            if problem_generation.enabled(run) and run.get('coordinator')=='SAAS':
                return {'admission_failure':{'status':'PROVIDER_CONNECTION_BLOCKED','provider':'SAAS',
                    'reason':deepcopy(run['known_provider_refusals']['SAAS']),
                    'next':'REPAIR_SELECTED_SAAS_CONNECTION;NEW_EXPLICIT_MISSION','external_send_count':0}}
            provider='LOCAL';run['reasoning_provider']='LOCAL'
        self._current(run)
        original_instruction, original_data = instruction, deepcopy(data)
        role_allowed = capability_registration(run,data.get('allowed_action_ids'))['current_role_allowed_ids']
        plan_review_focus = deepcopy(data.get('plan_review_focus'))
        plan_review_allowed = [name for name in PLAN_REVIEW_ACTIONS
            if name in data.get('allowed_action_ids', PLAN_REVIEW_ACTIONS)]
        instruction, data, initial_plan_binding = self._cognitive_input(
            run, purpose=purpose, provider=provider, instruction=instruction, data=data,
            representation_level=representation_level)
        deferral_review_binding=None
        if purpose=='REASON' and original_data.get('deferral_review_request'):
            from .problem_decision import deferral_review_control,DEFER_REVIEW_INSTRUCTION
            deferral_review_binding=deferral_review_control(run)
            if not deferral_review_binding or provider!=deferral_review_binding['reviewer_provider']:
                raise ValueError('PROBLEM_DEFERRAL_REVIEW_PROVIDER_CHANGED')
            from .problem_deferral_view import POLICY as deferral_view_policy
            if data.get('deferral_review_policy')!=deferral_view_policy:
                data['deferral_proposal']={**deepcopy(run['deferral_review']['proposal']),
                    'binding':deferral_review_binding,'qualification':'INFER;NOT_EXECUTED_OR_PROVED'}
                instruction+=DEFER_REVIEW_INSTRUCTION
        role_allowed = (data.get('capability_registration') or {}).get(
            'current_role_allowed_ids',data.get('allowed_action_ids',role_allowed))
        # Every cognitive role, including a compact transport carrier, receives
        # the same frozen subject address. Exact materialization remains
        # navigable; representation limits cannot silently retarget a worker.
        from .cognitive_prompt import cognitive_prompt as actual_cognitive_prompt
        from .problem_saas_context import with_subject
        def cognitive_prompt(task,packet,**arguments):
            from .problem_control import correction as continuation_correction,inputs as continuation_inputs
            retained_inputs=continuation_inputs(run)
            if retained_inputs is not None:
                packet['continuation_inputs']=retained_inputs
                task+=' continuation_inputs indexes retained candidates and a historical model plan; read useful declarations before replanning, then revalidate and review the new plan.'
            operator_correction=continuation_correction(run)
            if operator_correction is not None:
                packet['operator_process_correction']=operator_correction
                task+=' Apply operator_process_correction as the operator instruction for this successor; preserve FULL goal and criteria.'
            cooperation=(purpose=='REASON' and problem_generation.enabled(run)
                    and run.get('coordinator')=='SAAS' and run.get('work_dispatch_policy')=='COORDINATOR_WORK_V1'
                    and 'source.worker' in packet.get('allowed_action_ids',[]))
            if cooperation:
                from .problem_provider_strategy import compact,INSTRUCTION as strategy_instruction,LIGHT_INSTRUCTION
                packet['provider_strategy']=compact(run,light=representation_level>=8)
                task+=LIGHT_INSTRUCTION if representation_level>=8 else strategy_instruction
            packet.update(with_subject(run,packet))
            rendered=actual_cognitive_prompt(task,packet,**arguments)
            if cooperation and provider=='SAAS' and representation_level>=8:
                measured=saas_cognitive_preflight(run,{'id':arguments['call_id'],'purpose':purpose,
                    'role':role,'prompt':rendered[0],
                    'context_digest':digest({'data':packet,'contract':rendered[1]})})
                if measured['characters']>measured['limit']:
                    # One finite pre-admission allocation: optional statistics
                    # become an explicit owner index before source is paged.
                    # Required inputs and their role grammar are unchanged.
                    packet['provider_strategy']=compact(run,index_only=True)
                    rendered=actual_cognitive_prompt(task,packet,**arguments)
            return rendered
        call_id = 'tiger-' + digest([run['id'], run['source_root_binding'], run['request_digest'], len(run['calls']) + 1, purpose])[:40]
        prompt, contract = cognitive_prompt(instruction, data, mission_id=run['program']['mission_id'], call_id=call_id,
            provider=provider, recipient_kind='LOGICAL_DRONE', recipient_id='role:' + digest(role)[:24],operator_goal=run['goal'])
        local_projection=None
        from .problem_input_limits import local_prompt_limit
        local_limit=local_prompt_limit(run)
        if (provider=='LOCAL' and purpose=='REASON' and len(prompt)>local_limit
                and (run.get('planning_review_policy')==PLAN_REVIEW_POLICY or run.get('retention_policy')==problem_retention.POLICY) and not plan_review_focus
                and initial_plan_binding is None and role in {'Koordynator problemu','Audytor kierunku'}):
            from .problem_prompt_view import bounded_local_packet
            original_characters=len(prompt);original_digest=digest(data)
            projected=bounded_local_packet(run,data)
            candidate,candidate_contract=cognitive_prompt(instruction,projected,
                mission_id=run['program']['mission_id'],call_id=call_id,provider=provider,
                recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(role)[:24],operator_goal=run['goal'])
            if len(candidate)<len(prompt):
                prompt,contract,data=candidate,candidate_contract,projected
                local_projection={'original_characters':original_characters,'characters':len(prompt),
                    'original_data_digest':original_digest,'projected_data_digest':digest(data),
                    'qualification':projected['projection_qualification'],'external_send_count':0}
        # Honest size preflight: there is no silent tail truncation of a goal,
        # code change or required evidence. The next model can narrow the task.
        limit = local_limit if provider == 'LOCAL' else 8000
        context_digest = digest({'data': data, 'contract': contract})
        from .problem_resource_input import enabled as resource_enabled,prepare as prepare_resource
        resource_prepared=None
        preview_call={'id':call_id,'purpose':purpose,'provider':provider,'role':role,
            'prompt':prompt,'prompt_contract':contract,'context_digest':context_digest}
        if provider=='SAAS' and resource_enabled(run):
            resource_prepared=prepare_resource(run,preview_call,self.o.registry.workspace)
            preview_call['cognitive_resource_input']=resource_prepared['descriptor']
        preview = saas_cognitive_preflight(run,preview_call) if provider == 'SAAS' else None
        if (purpose=='SOURCE_WORKER' and provider=='SAAS'
                and data.get('patch_protocol') in {problem_spans.LITERAL_POLICY,problem_spans.UNIT_POLICY}
                and (cognitive_input_characters(prompt,preview)>limit or preview['characters']>preview['limit'])):
            for projection,qualification in (
                    (problem_worker.literal_saas_packet,
                        'OWNER_ROUTING_DISPLAY_INDEXED;ALL_SELECTED_WORKER_INPUTS_LITERAL'),
                    (problem_worker.literal_saas_binding_packet,
                        'OWNER_BINDINGS_INDEXED;ALL_LITERAL_WORKER_INPUTS_UNCHANGED;STATIC_INDEX_UNREAD'),
                    (problem_worker.literal_saas_failure_history_packet,
                        'HISTORICAL_WORKER_FAILURES_INDEXED;LATEST_FAILURE_AND_SELECTED_INPUTS_LITERAL')):
                if cognitive_input_characters(prompt,preview)<=limit and preview['characters']<=preview['limit']:break
                projected=projection(data)
                candidate,candidate_contract=cognitive_prompt(instruction,projected,
                    mission_id=run['program']['mission_id'],call_id=call_id,provider=provider,
                    recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(role)[:24],operator_goal=run['goal'])
                if len(candidate)<len(prompt):
                    original_size=len(prompt);original_digest=digest(data);previous=local_projection
                    prompt,contract,data=candidate,candidate_contract,projected
                    context_digest=digest({'data':data,'contract':contract})
                    preview=saas_cognitive_preflight(run,{'id':call_id,'purpose':purpose,'role':role,
                        'prompt':prompt,'context_digest':context_digest})
                    local_projection={'original_characters':original_size,'characters':len(prompt),
                        'original_data_digest':original_digest,'projected_data_digest':digest(data),
                        'qualification':qualification,'external_send_count':0,
                        **({'previous_projection':previous} if previous else {})}
        if (purpose=='REVIEW' and provider=='SAAS' and data.get('candidate_changes') is not None
                and (cognitive_input_characters(prompt,preview)>limit or preview['characters']>preview['limit'])):
            projected=problem_review.compact_source_packet(run,data)
            task=problem_review.COMPACT_SAAS_INSTRUCTION
            if data.get('historical_model_test_resolutions'):
                task+=' Judge retained old FAILs and explicit old/new test revision scope; a generation change is not proof.'
            candidate,candidate_contract=cognitive_prompt(task,projected,
                mission_id=run['program']['mission_id'],call_id=call_id,provider=provider,
                recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(role)[:24],operator_goal=run['goal'])
            if len(candidate)<len(prompt):
                original_size=len(prompt);original_digest=digest(data)
                prompt,contract,data=candidate,candidate_contract,projected
                context_digest=digest({'data':data,'contract':contract})
                preview=saas_cognitive_preflight(run,{'id':call_id,'purpose':purpose,'role':role,
                    'prompt':prompt,'context_digest':context_digest})
                local_projection={'original_characters':original_size,'characters':len(prompt),
                    'original_data_digest':original_digest,'projected_data_digest':digest(data),
                    'qualification':projected['goal_agenda']['delivery'],'external_send_count':0}
        if (purpose=='REVIEW' and provider=='SAAS' and data.get('candidate_changes') is not None
                and (cognitive_input_characters(prompt,preview)>limit or preview['characters']>preview['limit'])):
            from .problem_generation import enabled as generation_enabled
            if generation_enabled(run):
                projected=problem_review.indexed_receipt_packet(run,data)
                task=problem_review.INDEXED_RECEIPT_INSTRUCTION
                if data.get('historical_model_test_resolutions'):
                    task+=' Judge retained old FAILs and explicit old/new test revisions; changing generation is not proof.'
                candidate,candidate_contract=cognitive_prompt(task,projected,
                    mission_id=run['program']['mission_id'],call_id=call_id,provider=provider,
                    recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(role)[:24],operator_goal=run['goal'])
                if len(candidate)<len(prompt):
                    original_size=len(prompt);original_digest=digest(data)
                    prompt,contract,data=candidate,candidate_contract,projected
                    context_digest=digest({'data':data,'contract':contract})
                    preview=saas_cognitive_preflight(run,{'id':call_id,'purpose':purpose,'role':role,
                        'prompt':prompt,'context_digest':context_digest})
                    local_projection={'original_characters':original_size,'characters':len(prompt),
                        'original_data_digest':original_digest,'projected_data_digest':digest(data),
                        'qualification':'OWNER_BINDING_METADATA_INDEXED;ALL_CASES_AND_SELECTED_SOURCE_LITERAL',
                        'external_send_count':0}
        if (purpose=='REVIEW' and provider=='SAAS' and data.get('candidate_changes') is not None
                and (cognitive_input_characters(prompt,preview)>limit or preview['characters']>preview['limit'])):
            from .problem_generation import enabled as generation_enabled
            if generation_enabled(run):
                projected=problem_review.shared_receipt_packet(data)
                task=problem_review.SHARED_RECEIPT_INSTRUCTION
                if data.get('historical_model_test_resolutions'):
                    task+=' Judge old FAILs and explicit old/new test revisions; changing generation is not proof.'
                candidate,candidate_contract=cognitive_prompt(task,projected,
                    mission_id=run['program']['mission_id'],call_id=call_id,provider=provider,
                    recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(role)[:24],operator_goal=run['goal'])
                if len(candidate)<len(prompt):
                    original_size=len(prompt);original_digest=digest(data)
                    prompt,contract,data=candidate,candidate_contract,projected
                    context_digest=digest({'data':data,'contract':contract})
                    preview=saas_cognitive_preflight(run,{'id':call_id,'purpose':purpose,'role':role,
                        'prompt':prompt,'context_digest':context_digest})
                    local_projection={'original_characters':original_size,'characters':len(prompt),
                        'original_data_digest':original_digest,'projected_data_digest':digest(data),
                        'qualification':'LOSSLESS_REPEATED_RECEIPT_SEMANTICS;DISTINCT_OWNER_OBSERVATIONS_RETAINED',
                        'external_send_count':0}
        if (purpose=='REVIEW' and provider=='SAAS' and data.get('candidate_changes') is not None
                and (cognitive_input_characters(prompt,preview)>limit or preview['characters']>preview['limit'])
                and problem_generation.enabled(run)):
            from .problem_review_content import packet as content_packet, INSTRUCTION as content_instruction
            projected=content_packet(run,data);task=content_instruction
            if data.get('historical_model_test_resolutions'):
                task+=' Assess old FAILs and explicit old/new test revisions; generation changes are not proof.'
            candidate,candidate_contract=cognitive_prompt(task,projected,
                mission_id=run['program']['mission_id'],call_id=call_id,provider=provider,
                recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(role)[:24],operator_goal=run['goal'])
            if len(candidate)<len(prompt):
                original_size=len(prompt);original_digest=digest(data)
                prompt,contract,data=candidate,candidate_contract,projected
                context_digest=digest({'data':data,'contract':contract})
                preview=saas_cognitive_preflight(run,{'id':call_id,'purpose':purpose,'role':role,
                    'prompt':prompt,'context_digest':context_digest})
                local_projection={'original_characters':original_size,'characters':len(prompt),
                    'original_data_digest':original_digest,'projected_data_digest':digest(data),
                    'qualification':'LITERAL_CODE_AND_WINDOWS;REVERSIBLE_SAMPLES;BINDING_METADATA_INDEXED',
                    'external_send_count':0}
        if (purpose=='REASON' and data.get('verification_focus')
                and (cognitive_input_characters(prompt,preview)>limit or preview and preview['characters']>preview['limit'])):
            from .problem_prompt_view import indexed_verification_history
            projected=indexed_verification_history(data)
            candidate,candidate_contract=cognitive_prompt(instruction,projected,
                mission_id=run['program']['mission_id'],call_id=call_id,provider=provider,
                recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(role)[:24],operator_goal=run['goal'])
            if len(candidate)<len(prompt):
                original_size=len(prompt);original_digest=digest(data)
                prompt,contract,data=candidate,candidate_contract,projected
                context_digest=digest({'data':data,'contract':contract})
                preview=saas_cognitive_preflight(run,{'id':call_id,'purpose':purpose,'role':role,
                    'prompt':prompt,'context_digest':context_digest}) if provider=='SAAS' else None
                local_projection={'original_characters':original_size,'characters':len(prompt),
                    'original_data_digest':original_digest,'projected_data_digest':digest(data),
                    'qualification':projected['verification_history_delivery'],'external_send_count':0}
        # One measured cognitive workspace across roles, before shrinking
        # useful owner data. A role change does not justify replaying every
        # historical inference as literal current input.
        cognitive_workspace=None
        if (provider=='SAAS' and problem_generation.enabled(run)
                and purpose in {'REASON','PLAN_REVIEW','PLAN_REPAIR','REVIEW'}
                and (cognitive_input_characters(prompt,preview)>limit or preview['characters']>preview['limit'])):
            from .problem_cognitive_workspace import prioritize_delivery,INTAKE_TASK,DIAGNOSTIC_TASK,INPUT_TASK
            from .problem_saas_context import POLICY as INTAKE_POLICY,COMPACT_POLICY
            projected=prioritize_delivery(run,data,purpose)
            task=INTAKE_TASK if (purpose=='REASON' and data.get('delivery')in{INTAKE_POLICY,COMPACT_POLICY}
                and not original_data.get('deferral_review_request'))else instruction
            if purpose=='REASON' and projected.get('cognitive_workspace_role')=='FAILED_CANDIDATE_DIAGNOSIS':
                task=DIAGNOSTIC_TASK
            elif purpose=='REASON' and projected.get('cognitive_workspace_role')=='INPUT_PREREQUISITE_ACQUISITION':
                task=INPUT_TASK
            if task==INTAKE_TASK and data.get('reconnaissance',{}).get('review_due'):
                task='RECONNAISSANCE SYNTHESIS: '+task
            if projected.get('reference_policy')=='BOUND_CONSTRUCTION_READ_CONTEXT_V1':
                from .problem_construction_context import INSTRUCTION as construction_instruction
                task=construction_instruction
            candidate,candidate_contract=cognitive_prompt(task,projected,
                mission_id=run['program']['mission_id'],call_id=call_id,provider=provider,
                recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(role)[:24],operator_goal=run['goal'])
            measured=saas_cognitive_preflight(run,{'id':call_id,'purpose':purpose,'role':role,
                'prompt':candidate,'context_digest':digest({'data':projected,'contract':candidate_contract})})
            if measured['characters']<preview['characters']:
                cognitive_workspace={'policy':'ROLE_COGNITIVE_WORKSPACE_V1','purpose':purpose,
                    'before_characters':preview['characters'],'characters':measured['characters'],
                    'original_data_digest':digest(data),'projected_data_digest':digest(projected),
                    'external_send_count':0,'qualification':'MEASURED_PROJECTION;NOT_GOAL_PROGRESS_OR_AUTHORITY'}
                data,prompt,contract,preview,instruction=projected,candidate,candidate_contract,measured,task
                context_digest=digest({'data':data,'contract':contract})
        transport_delivery = None
        if (provider == 'SAAS' and purpose == 'REASON' and problem_generation.enabled(run)
                and not original_data.get('deferral_review_request')
                and (representation_level >= 13 or
                    representation_level >= 8 and not problem_agenda.view(run)['planning_required'])
                and (cognitive_input_characters(prompt,preview) > limit or preview['characters'] > preview['limit'])):
            from .problem_saas_context import fit_tool_window, WINDOW_INSTRUCTION
            window_task = instruction + WINDOW_INSTRUCTION
            def measure_window(packet):
                candidate, candidate_contract = cognitive_prompt(window_task, packet,
                    mission_id=run['program']['mission_id'], call_id=call_id, provider=provider,
                    recipient_kind='LOGICAL_DRONE', recipient_id='role:' + digest(role)[:24],
                    operator_goal=run['goal'])
                measured = saas_cognitive_preflight(run, {'id':call_id, 'purpose':purpose, 'role':role,
                    'prompt':candidate, 'context_digest':digest({'data':packet,'contract':candidate_contract})})
                return candidate, candidate_contract, measured
            fitted = fit_tool_window(run, data, measure_window)
            if fitted is not None:
                original_size = len(prompt); original_digest = digest(data)
                data, (prompt, contract, preview), transport_delivery = fitted
                instruction = window_task
                context_digest = digest({'data':data, 'contract':contract})
                local_projection = {'original_characters':original_size, 'characters':len(prompt),
                    'original_data_digest':original_digest, 'projected_data_digest':digest(data),
                    'qualification':transport_delivery['policy'], 'external_send_count':0,
                    **({'previous_projection':local_projection} if local_projection else {})}
        if (provider=='SAAS' and purpose in {'PLAN_REVIEW','PLAN_REPAIR','REVIEW'}
                and problem_generation.enabled(run)
                and (cognitive_input_characters(prompt,preview)>limit or preview['characters']>preview['limit'])):
            from .problem_saas_context import fit_tool_window,WINDOW_INSTRUCTION
            from .problem_plan_context import enabled as repair_workspace_enabled
            window_task=instruction+(''if purpose=='PLAN_REPAIR'and repair_workspace_enabled(run)else WINDOW_INSTRUCTION)
            def measure_assessment_window(packet):
                candidate,candidate_contract=cognitive_prompt(window_task,packet,
                    mission_id=run['program']['mission_id'],call_id=call_id,provider=provider,
                    recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(role)[:24],operator_goal=run['goal'])
                measured=saas_cognitive_preflight(run,{'id':call_id,'purpose':purpose,'role':role,
                    'prompt':candidate,'context_digest':digest({'data':packet,'contract':candidate_contract})})
                return candidate,candidate_contract,measured
            fitted=fit_tool_window(run,data,measure_assessment_window)
            if fitted is not None:
                original_size=len(prompt);original_digest=digest(data)
                data,(prompt,contract,preview),transport_delivery=fitted
                instruction=window_task;context_digest=digest({'data':data,'contract':contract})
                local_projection={'original_characters':original_size,'characters':len(prompt),
                    'original_data_digest':original_digest,'projected_data_digest':digest(data),
                    'qualification':transport_delivery['policy'],'external_send_count':0}
        if (provider=='SAAS' and purpose=='REVIEW' and data.get('worker_delivery') is not None
                and problem_generation.enabled(run)
                and (cognitive_input_characters(prompt,preview)>limit or preview['characters']>preview['limit'])):
            from .problem_review_windows import fit as fit_review_windows,INSTRUCTION as review_window_instruction
            window_task=instruction+review_window_instruction
            def measure_review_window(packet):
                candidate,candidate_contract=cognitive_prompt(window_task,packet,
                    mission_id=run['program']['mission_id'],call_id=call_id,provider=provider,
                    recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(role)[:24],operator_goal=run['goal'])
                measured=saas_cognitive_preflight(run,{'id':call_id,'purpose':purpose,'role':role,
                    'prompt':candidate,'context_digest':digest({'data':packet,'contract':candidate_contract})})
                return candidate,candidate_contract,measured
            fitted=fit_review_windows(run,data,measure_review_window)
            if fitted is not None:
                original_size=len(prompt);original_digest=digest(data)
                data,(prompt,contract,preview),transport_delivery=fitted
                instruction=window_task;context_digest=digest({'data':data,'contract':contract})
                local_projection={'original_characters':original_size,'characters':len(prompt),
                    'original_data_digest':original_digest,'projected_data_digest':digest(data),
                    'qualification':transport_delivery['policy'],'external_send_count':0}
        semantic_wire=(preview or {}).get('semantic_projection')
        if semantic_wire:
            # The measured envelope remains exactly reproducible by the
            # ordinary dispatch preflight. Display-choice audit belongs to
            # the separate call transport_projection, not to that receipt.
            preview={key:value for key,value in preview.items()if key!='semantic_projection'}
        if cognitive_input_characters(prompt,preview) > limit or preview and preview['characters'] > preview['limit']:
            if (provider=='SAAS' and purpose=='REASON' and representation_level==12
                    and problem_generation.enabled(run) and problem_agenda.view(run)['planning_required']
                    and not original_data.get('deferral_review_request')):
                return self._new_call(run,purpose=purpose,provider=provider,role=role,
                    instruction=original_instruction,data=original_data,max_tokens=max_tokens,
                    allow_input_handoff=allow_input_handoff,representation_level=13)
            if (provider=='SAAS' and purpose=='REVIEW' and representation_level<8
                    and problem_generation.enabled(run) and original_data.get('worker_delivery') is not None):
                return self._new_call(run,purpose=purpose,provider=provider,role=role,
                    instruction=original_instruction,data=original_data,max_tokens=max_tokens,
                    allow_input_handoff=allow_input_handoff,representation_level=8)
            if (provider=='SAAS' and purpose=='PLAN_REVIEW' and representation_level<9
                    and problem_generation.enabled(run)):
                return self._new_call(run,purpose=purpose,provider=provider,role=role,
                    instruction=original_instruction,data=original_data,max_tokens=max_tokens,
                    allow_input_handoff=allow_input_handoff,representation_level=8 if representation_level<8 else 9)
            if (provider=='SAAS' and purpose=='REASON' and representation_level==11
                    and problem_generation.enabled(run) and problem_agenda.view(run)['planning_required']
                    and not original_data.get('deferral_review_request')):
                return self._new_call(run,purpose=purpose,provider=provider,role=role,
                    instruction=original_instruction,data=original_data,max_tokens=max_tokens,
                    allow_input_handoff=allow_input_handoff,representation_level=12)
            if (provider=='SAAS' and purpose=='REASON' and representation_level<11
                    and problem_generation.enabled(run) and problem_agenda.view(run)['planning_required']
                    and not original_data.get('deferral_review_request')):
                return self._new_call(run,purpose=purpose,provider=provider,role=role,
                    instruction=original_instruction,data=original_data,max_tokens=max_tokens,
                    allow_input_handoff=allow_input_handoff,representation_level=11)
            if (provider=='SAAS' and purpose=='PLAN_REPAIR' and representation_level==8
                    and run.get('coordination_policy')==problem_generation.POLICY):
                # One further pure, finite view if even the compact complete
                # plan cannot fit. No admission, retry or model call occurred.
                return self._new_call(run,purpose=purpose,provider=provider,role=role,
                    instruction=original_instruction,data=original_data,max_tokens=max_tokens,
                    allow_input_handoff=allow_input_handoff,representation_level=9)
            if (provider=='SAAS' and purpose=='REASON' and representation_level==8
                    and data.get('work_focus',{}).get('work') and problem_generation.enabled(run)):
                return self._new_call(run,purpose=purpose,provider=provider,role=role,
                    instruction=original_instruction,data=original_data,max_tokens=max_tokens,
                    allow_input_handoff=allow_input_handoff,representation_level=9)
            if (provider=='SAAS' and purpose=='REASON' and representation_level==9
                    and data.get('work_focus',{}).get('work') and problem_generation.enabled(run)):
                return self._new_call(run,purpose=purpose,provider=provider,role=role,
                    instruction=original_instruction,data=original_data,max_tokens=max_tokens,
                    allow_input_handoff=allow_input_handoff,representation_level=10)
            if (provider=='SAAS' and purpose in {'PLAN_REPAIR','REASON'} and representation_level<8
                    and run.get('planning_review_policy')==PLAN_REVIEW_POLICY):
                # A second pure representation of the same input, before any
                # admission. Previously this phase skipped finite indexing and
                # handed oversized repair/synthesis roles back to the same
                # failing LOCAL leg. Exhaust the finite registered view once.
                return self._new_call(run,purpose=purpose,provider=provider,role=role,
                    instruction=original_instruction,data=original_data,max_tokens=max_tokens,
                    allow_input_handoff=allow_input_handoff,representation_level=8)
            result = {'status': 'INPUT_BUDGET', 'provider': provider, 'actual_characters': cognitive_input_characters(prompt,preview),
                      'limit': limit, 'transport_preflight': preview,
                      'next': 'DECOMPOSE_OR_SELECT_SMALLER_REFERENCED_CONTEXT_OR_LOCAL_REVIEW'}
            kernel.observe(run, {'capability': 'cognitive_input_admission', 'arguments': {'purpose': purpose}}, result,
                           observer='deterministic:input_preflight')
            if (allow_input_handoff and provider == 'SAAS'
                    and not (problem_generation.enabled(run) and (purpose=='REASON'
                        or run.get('coordinator')=='SAAS' and purpose in {'PLAN_REVIEW','PLAN_REPAIR','REVIEW'}))):
                # Known pure preflight refusal: no SaaS intent was admitted.
                # The phase permits either cognitive location. Preserve every
                # required input and move this reasoning role, not the goal.
                run.setdefault('input_routing', []).append({'purpose': purpose, 'from': 'SAAS', 'to': 'LOCAL',
                    'reason': result, 'external_send_count': 0, 'epistemic_class': 'OBS'})
                self._event(run, 'ROUTING', 'Pełne wejście przekazano do LOCAL po odmowie limitu SaaS',
                    purpose=purpose,reason='SAAS_INPUT_BUDGET',transport_preflight=preview,
                    actual_characters=len(prompt),limit=limit,external_send_count=0)
                run['semantic_cloud'] = semantic_projection(run)
                return self._new_call(run, purpose=purpose, provider='LOCAL', role=role,
                    instruction=original_instruction, data=original_data, max_tokens=max_tokens)
            if provider=='SAAS' and problem_generation.enabled(run):
                result.update(routing_status='PROVIDER_INPUT_BLOCKED',
                    next='SELECT_BOUNDED_SOURCE_OR_CONTEXT_PAGES;NO_LOCAL_RETRY_OF_FAILED_SAAS_HANDOFF')
                self._event(run,'ROUTING','Wejście SaaS wymaga podziału; nie przekazano ponownie do LOCAL',
                    reason='SAAS_INPUT_BUDGET',purpose=purpose,actual_characters=len(prompt),
                    limit=limit,transport_preflight=preview,external_send_count=0)
            return {'admission_failure': result}
        call = {'id': call_id, 'purpose': purpose, 'provider': provider, 'role': role,
                'prompt': prompt, 'prompt_contract': contract, 'context_digest': context_digest,
                'transport_preflight': preview,
                'reasoning_effort':'adaptive' if purpose in {'REASON','REVIEW','REVIEW_CLARIFICATION','PLAN_REVIEW'} else 'low',
                'max_tokens': max_tokens, 'timeout_seconds': min(300, max(1, int(run['deadline_unix'] - time.time()))),
                'status': 'ADMISSION_PENDING', 'started_unix': time.time(), 'input_evidence_digest': kernel.evidence_digest(run)}
        if resource_enabled(run):
            from .resource_transport import materialize,validate_binding
            # LOCAL's exact tokenizer admission still runs in runtime_bridge.
            # Its shared file is a reproducible carrier, not a way around n_ctx.
            if resource_prepared is None:
                resource_prepared=prepare_resource(run,call,self.o.registry.workspace)
            validate_binding(resource_prepared['descriptor'],run,call,workspace=self.o.registry.workspace)
            call['cognitive_resource_input']=materialize(resource_prepared)
        observation=run.get('context',{}).get('response_observation_policy') or {}
        from .problem_transport_wait import RESPONSE_POLICY, DISPATCH_CLOCK
        if (provider=='SAAS' and observation.get('policy')==RESPONSE_POLICY
                and type(observation.get('max_seconds')) is int and 1<=observation['max_seconds']<=600):
            call['response_observation_seconds']=observation['max_seconds']
            if observation.get('clock_basis') == DISPATCH_CLOCK:
                call['response_observation_clock_basis'] = DISPATCH_CLOCK
        if semantic_wire:
            call['cognitive_wire_layout']=semantic_wire['layout']
            call['transport_projection']=semantic_wire
        if cognitive_workspace:call['cognitive_workspace']=cognitive_workspace
        from .problem_cognitive_progress import delivery as context_delivery
        delivered=context_delivery(run,data)
        if delivered is not None:
            if call.get('cognitive_resource_input') is not None and provider=='SAAS':
                call['resource_source_materialization']={**delivered,
                    'qualification':'SOURCE_IN_IMMUTABLE_INPUT_FILE;MODEL_READ_NOT_OBSERVED'}
            else:
                call['context_delivery']=delivered
        if data.get('decision_protocol'):
            call['decision_protocol']=data['decision_protocol']
            call['reasoning_effort']='low'
        if (provider=='LOCAL' and purpose=='SOURCE_WORKER' and problem_generation.enabled(run)):
            # Bounded code construction needs room to reason about literal
            # anchors and complete syntax. Keep the same model, context,
            # output ceiling, deadline and original global program budget.
            call['reasoning_effort']='medium'
        if deferral_review_binding:call['deferral_review_binding']=deepcopy(deferral_review_binding)
        if data.get('reference_policy'):
            from .problem_generation import work_reference_binding,REFERENCE_POLICY
            from .problem_construction_context import current_binding,POLICY as construction_policy
            bound=(current_binding(run,data) if data['reference_policy']==construction_policy else work_reference_binding(run))
            if (data['reference_policy']not in {REFERENCE_POLICY,construction_policy} or bound is None
                    or data.get('reference_binding_digest')!=digest(bound)):
                raise ValueError('PROBLEM_BOUND_WORK_REFERENCE_INPUT_CHANGED')
            call['operation_reference_binding']=bound
        if representation_level:call['representation_level']=representation_level
        if local_projection is not None:call['input_projection']=local_projection
        if transport_delivery is not None:call['transport_delivery']=transport_delivery
        if initial_plan_binding is not None:call['initial_plan_binding']=deepcopy(initial_plan_binding)
        if purpose=='REASON' and run.get('planning_review_policy')==PLAN_REVIEW_POLICY:
            call['role_contract']={'allowed_capabilities':list(role_allowed),'scope_digest':digest(role_allowed),
                'authority_effect':'NONE'}
        if purpose=='REASON' and (data.get('reconnaissance') or {}).get('review_due'):
            call['reconnaissance_contract']={'policy':problem_reconnaissance.POLICY,
                'owner_step':run['step'],'read_count':data['reconnaissance']['read_count'],
                'input_evidence_digest':kernel.evidence_digest(run),'authority_effect':'NONE'}
        if purpose in {'REASON','PLAN_REVIEW','PLAN_REPAIR'} and plan_review_focus:
            call['plan_review_contract']={'focus':plan_review_focus,
                'agenda_digest':digest(run.get('goal_agenda')),'allowed_capabilities':plan_review_allowed,
                'authority_effect':'NONE'}
        if purpose=='PLAN_REPAIR':
            from .problem_plan_revision import bind
            call['plan_revision_contract']=bind(run)
        if purpose=='REASON' and data.get('data_verification_focus'):
            focus=deepcopy(data['data_verification_focus'])
            call['data_design_contract']={'focus':focus,
                'candidate_digest':digest(run['artifacts'][focus['artifact_id']]),
                'agenda_digest':digest(run.get('goal_agenda')),
                'allowed_capabilities':['goal.revise','artifact.read','context.read','problem.defer'],
                'authority_effect':'NONE'}
        if purpose=='REASON' and original_data.get('expected_artifact_ids'):
            call['artifact_materialization_contract']={
                'artifact_ids':deepcopy(original_data['expected_artifact_ids']),
                'agenda_digest':digest(run.get('goal_agenda')),'authority_effect':'NONE'}
        call['input_refs'] = list(data.get('refs', {}))
        run['model_calls'] += 1; run['calls'].append(call); run['active_call'] = call['id']
        if call.get('cognitive_resource_input') is not None:
            self._event(run,'PROVIDER','Wejście modelu przygotowane w przypiętych plikach · '+provider,
                call_id=call_id,resource_id=call['cognitive_resource_input']['resource_id'],
                parts=len(call['cognitive_resource_input']['chunks']),
                input_characters=len(prompt),model_delivery='NOT_OBSERVED',external_send_count=0)
        if transport_delivery is not None:
            self._event(run, 'ROUTING', 'Porcja kontekstu dopasowana do wiadomości SaaS; dalszy ciąg zachowany',
                call_id=call_id, purpose=purpose, transport_delivery=transport_delivery,
                transport_preflight=preview, external_send_count=0)
        self._event(run, 'COGNITION', role + ' · ' + provider, call_id=call_id, purpose=purpose)
        return call

    def _reserve_reasoning(self, run, stored, answer):
        """Lower the initial carrier through the existing agenda owner.

        Raw provider output stays in the model-call archive. Compilation only
        resolves representation; ordinary reserve/operate gates still decide
        whether the canonical operation can be adopted or executed.
        """
        from functools import partial
        from .problem_decision import decode as typed_decode
        decode_answer=typed_decode if stored.get('decision_protocol') else kernel.decode
        if stored.get('operation_reference_binding'):
            from .problem_generation import lower_references
            try:
                raw=decode_answer(answer,default_focus='root' if len(run['nodes'])==1 else None,
                    allow_unresolved_semantics=True)
                answer,receipt=lower_references(run,stored,raw)
                stored['reference_compilation']=receipt
            except (ValueError,TypeError,KeyError,RecursionError) as exc:
                return kernel.reserve(run,answer,representation_error=str(exc)[:1500],decoder=decode_answer)
        from .problem_decision import reserve_with_deferral_review
        reserve_answer=partial(reserve_with_deferral_review,stored=stored,
            reserve=partial(kernel.reserve,decoder=decode_answer))
        if run.get('planning_review_policy')==PLAN_REVIEW_POLICY:
            try:
                brief=decode_answer(answer,default_focus='root' if len(run['nodes'])==1 else None,
                    allow_unresolved_semantics=True)
                operation=brief['operation']
                if (stored.get('role_contract') and not stored.get('plan_review_contract')
                        and not stored.get('data_design_contract')
                        and operation['capability'] not in stored['role_contract']['allowed_capabilities']):
                    raise ValueError('PROBLEM_ROLE_OPERATION_BLOCKED: '+operation['capability'])
                rejection=(registered_capability_defer_error(run,operation['arguments'])
                    if operation['capability']=='problem.defer' else None)
            except (ValueError,TypeError,KeyError,RecursionError,AttributeError) as exc:
                rejection=str(exc) if str(exc).startswith('PROBLEM_ROLE_OPERATION_BLOCKED:') else None
            if rejection:
                stored['registration_rejection']={'reason':rejection,'authority_effect':'NONE',
                    'capability_registration':capability_registration(run)}
                return reserve_answer(run,answer,representation_error=rejection)
        failure_binding=stored.get('verification_failure_binding')
        if failure_binding is not None:
            from .problem_prompt_view import plan_material_basis
            current_facts={row['id']:row for row in run['observations']}
            stale=(failure_binding['candidate_digest']!=digest(run['artifacts'].get(failure_binding['artifact_id']))
                or failure_binding['agenda_digest']!=digest(run.get('goal_agenda'))
                or failure_binding['source_pins_digest']!=digest(run['source_pins'])
                or failure_binding['material_input_digest']!=plan_material_basis(run))
            for key,fact in failure_binding['failed_facts'].items():
                row=current_facts.get(key,{})
                expected=kernel.observation_fact_digest(row)
                stale=(stale or not kernel.observation_current(run,row)
                    or row.get('fact_digest')!=fact or expected!=fact)
            if stale:
                return reserve_answer(run,answer,representation_error='PROBLEM_VERIFICATION_FAILURE_BASIS_CHANGED')
        review_contract=stored.get('plan_review_contract')
        if review_contract is not None:
            try:
                brief=decode_answer(answer,default_focus='root' if len(run['nodes'])==1 else None,
                    allow_unresolved_semantics=True)
                focus=review_contract['focus'];operation=brief['operation']
                if (review_contract['agenda_digest']!=digest(run.get('goal_agenda'))
                        or focus['plan_digest']!=run['goal_agenda']['plan_digest']):
                    raise ValueError('PROBLEM_PLAN_REVIEW_BASIS_CHANGED')
                if operation['capability'] not in review_contract['allowed_capabilities']:
                    raise ValueError('PROBLEM_PLAN_REVIEW_OPERATION_BLOCKED: '+operation['capability'])
                if operation['capability']=='goal.revise' and any(row.get('id') not in focus['obligation_ids']
                        for row in operation['arguments']['obligations']):
                    raise ValueError('PROBLEM_PLAN_REVIEW_REVISION_SCOPE')
                if operation['capability']=='goal.inspect' and operation['arguments'].get('plan_digest')!=focus['plan_digest']:
                    raise ValueError('PROBLEM_PLAN_REVIEW_BASIS_CHANGED')
                if (operation['capability']=='goal.inspect' and focus.get('verdict_required')
                        and operation['arguments'].get('verdict') not in {'ACCEPT','REVISE','NEEDS_INPUT'}):
                    raise ValueError('PROBLEM_PLAN_REVIEW_EXPLICIT_VERDICT_REQUIRED')
            except (ValueError,TypeError,KeyError,RecursionError,AttributeError) as exc:
                stored['plan_review_rejection']={'reason':str(exc)[:1500],'authority_effect':'NONE'}
                return reserve_answer(run,answer,representation_error=str(exc)[:1500])
        materialization=stored.get('artifact_materialization_contract')
        if materialization is not None:
            try:
                brief=decode_answer(answer,default_focus='root' if len(run['nodes'])==1 else None,
                    allow_unresolved_semantics=True)
                operation=brief['operation']
                if materialization['agenda_digest']!=digest(run.get('goal_agenda')):
                    raise ValueError('PROBLEM_DATA_BUILDER_BASIS_CHANGED')
                if operation['capability']=='artifact.propose':
                    # A missing/misspelled id is a port error, not evidence
                    # that a correctly selected sibling product is forbidden.
                    # Validate the actual registered owner contract first;
                    # never translate artifact_id or invent a missing kind.
                    from .communication_contracts import validate
                    entry=next(row for row in run['catalog'] if row['id']=='artifact.propose')
                    validate(operation['arguments'],entry['input_schema'],'artifact.propose.arguments')
                    if operation['arguments']['id'] not in materialization['artifact_ids']:
                        raise ValueError('PROBLEM_DATA_BUILDER_SUBJECT_BLOCKED: select a current expected_artifact_id; existing sibling results are outside this order')
            except (ValueError,TypeError,KeyError,RecursionError,AttributeError) as exc:
                stored['artifact_materialization_rejection']={'reason':str(exc)[:1500],'authority_effect':'NONE'}
                return reserve_answer(run,answer,representation_error=str(exc)[:1500])
        contract=stored.get('data_design_contract')
        if contract is not None:
            try:
                brief=decode_answer(answer,default_focus='root' if len(run['nodes'])==1 else None,
                    allow_unresolved_semantics=True)
                focus=contract['focus'];operation=brief['operation']
                if (contract['candidate_digest']!=digest(run['artifacts'].get(focus['artifact_id']))
                        or contract['agenda_digest']!=digest(run.get('goal_agenda'))):
                    raise ValueError('PROBLEM_DATA_DESIGN_BASIS_CHANGED')
                if operation['capability'] not in contract['allowed_capabilities']:
                    raise ValueError('PROBLEM_DATA_DESIGN_OPERATION_BLOCKED: '+operation['capability'])
                if operation['capability']=='goal.revise':
                    for row in operation['arguments']['obligations']:
                        if (row.get('kind')!='EVIDENCE' or row.get('id') not in focus['obligation_ids']
                                or row.get('artifact_id')!=focus['artifact_id'] or 'check' not in row
                                or set(row)-{'id','kind','description','artifact_id','check'}):
                            raise ValueError('PROBLEM_DATA_DESIGN_EVIDENCE_SCOPE')
                        check=row['check'];parts=check['path'].split('/')
                        if (len(parts)<2 or not check['path'].startswith('/')
                                or parts[1].replace('~1','/').replace('~0','~')!=focus['artifact_id']):
                            raise ValueError('PROBLEM_DATA_DESIGN_CHECK_SUBJECT')
            except (ValueError,TypeError,KeyError,RecursionError,AttributeError) as exc:
                stored['data_design_rejection']={'reason':str(exc)[:1500],'authority_effect':'NONE'}
                return reserve_answer(run,answer,representation_error=str(exc)[:1500])
        binding=stored.get('initial_plan_binding')
        if binding is None:return reserve_answer(run,answer)
        try:
            brief=decode_answer(answer,default_focus='root' if len(run['nodes'])==1 else None,
                allow_unresolved_semantics=True)
            operation=brief['operation'];arguments=operation['arguments']
            if operation['capability']!='goal.plan':
                return reserve_answer(run,answer)
            if not ({'source','data'} & set(arguments)):
                if not problem_generation.enabled(run):
                    return reserve_answer(run,answer)  # Existing explicit flat-port callers.
                raise ValueError('PROBLEM_PLAN_MODEL_PORT_REQUIRED: use source/data groups from '
                    '/problem/initial_plan_port/schema; public catalog obligations are owner-only for this bound call')
            canonical_arguments,receipt=problem_plan.compile(run,arguments,binding)
            effective=deepcopy(brief);effective['operation']['arguments']=canonical_arguments
            stored['plan_compilation']={'receipt':receipt,'canonical_brief':deepcopy(effective)}
        except (ValueError,TypeError,KeyError,RecursionError) as exc:
            stored['plan_compilation']={'status':'REJECTED_PROPOSAL','reason':str(exc)[:1500],
                'authority_effect':'NONE'}
            return reserve_answer(run,answer,representation_error=str(exc)[:1500])
        return reserve_answer(run,effective)

    def _verification_focus(self,run):
        """The owner checker interface remains typed after a role handoff."""
        if not problem_agenda.enabled(run):return None
        missing=[row for row in problem_agenda.view(run)['obligations'] if row['kind']=='EVIDENCE'
            and row['status'] in {'UNKNOWN','FAIL'} and row.get('artifact_id') in run['artifacts']
            and run['artifacts'][row['artifact_id']]['kind']=='SOURCE_CHANGES'
            and not row.get('check') and not row.get('criterion_ids') and not row.get('effective_criterion_ids')]
        if not missing:return None
        key=missing[0]['artifact_id'];artifact=run['artifacts'][key]
        if (run.get('planning_review_policy')==PLAN_REVIEW_POLICY
                and problem_reconnaissance.construction_missing(run,key,
                    evidence_ids=[row['id'] for row in missing if row['artifact_id']==key])):return None
        from .problem_verifiers import discover
        available=[row['id'] for row in discover(run,self.o.source,artifact_id=key) if row['available_for_current_pins']]
        if not available:return None
        return {'artifact_ids':[key],'obligation_ids':[row['id'] for row in missing if row['artifact_id']==key],
            'providers':available,'source_paths':sorted(set(run['source_pins'])|
                {row['path'] for row in artifact['value']['changes']}),
            'baseline_paths':sorted(path for path,pin in run['source_pins'].items() if pin is not None)}

    def _verification_call(self, run, *, diagnostic=False, failure_review=False):
        """Resolve a declared observation need through existing checker owners.

        The role designs a tool invocation, never its result. Its subject is
        the current candidate and missing EVIDENCE contract, independently of
        task vocabulary. Normal kernel reservation, checker binding, execution,
        review and publication remain the only path to an accepted result.
        """
        if not problem_agenda.enabled(run): return None
        from .problem_generation import enabled as generation_enabled
        if (diagnostic or failure_review) and not generation_enabled(run):return None
        if failure_review and run.get('pending') is not None:return None
        view=problem_agenda.view(run)
        missing=[row for row in view['obligations'] if row['kind']=='EVIDENCE'
            and row['status'] in ({'UNKNOWN','FAIL','BLOCKED'} if diagnostic else {'UNKNOWN','FAIL'}) and row.get('artifact_id') in run['artifacts']
            and run['artifacts'][row['artifact_id']]['kind']=='SOURCE_CHANGES'
            and not row.get('check') and not row.get('criterion_ids')
            and not row.get('effective_criterion_ids')]
        if not missing:return None
        key=missing[0]['artifact_id'];missing=[row for row in missing if row['artifact_id']==key]
        if generation_enabled(run):missing=missing[:1]
        incomplete=(run.get('planning_review_policy')==PLAN_REVIEW_POLICY
                and problem_reconnaissance.construction_missing(run,key,evidence_ids=[row['id'] for row in missing]))
        if diagnostic and not incomplete or not diagnostic and incomplete:return None
        artifact=run['artifacts'][key]
        from .problem_prompt_view import plan_material_basis
        from .problem_verification_view import selected_checker
        from .problem_tools import behavior_provider_ids
        design_input={'material_basis':plan_material_basis(run),
            'checker_read':selected_checker(run,behavior_provider_ids())}
        signature=digest([artifact,[(row['id'],row['obligation_revision']) for row in missing],
            *([design_input] if generation_enabled(run) else []),
            *(['DIAGNOSTIC_ONLY'] if diagnostic else [])])
        attempts=run.get('verification_design_attempts',{})
        if not failure_review and attempts.get(signature,0)>=3:return None
        from .problem_verifiers import discover,source_run,automatic_candidates
        # Registered dependencies are mechanical checker preparation, just
        # like worker capture. A missing pin must not masquerade as a missing
        # capability when that exact dependency is already in the bound scope.
        captured=False
        for provider in automatic_candidates(run):
            for selected in provider['paths']:
                if selected in run['source_pins']:continue
                read={'capability':'source.read','arguments':{'path':selected,'start_line':1,'end_line':1}}
                result=self.tools.run(run,read)
                kernel.observe(run,read,result,observer='deterministic:checker_input_capture')
                captured=True
        # The fixed module surface can use a style already selected by the
        # operator. Capture that declared dependency without expanding scope
        # or mistaking a JS-only module for a missing checker capability.
        from .problem_ui_verification import STUDIO_PATHS
        selected_inputs={r.get('path') for r in run.get('context',{}).get('source_index',[]) if type(r) is dict}
        if STUDIO_PATHS[0] in run.get('source_pins',{}):
            for selected in STUDIO_PATHS[1:]:
                if selected not in selected_inputs or selected in run['source_pins']:continue
                read={'capability':'source.read','arguments':{'path':selected,'start_line':1,'end_line':1}}
                result=self.tools.run(run,read)
                kernel.observe(run,read,result,observer='deterministic:checker_input_capture')
                captured=True
        if captured:run['semantic_cloud']=semantic_projection(run)
        registered=discover(run,self.o.source,artifact_id=key)
        available=[row for row in registered if row['available_for_current_pins']]
        if diagnostic and not available:return None
        # Metadata is an affordance, never an observation of the new behavior.
        # Complete candidate bytes remain at the canonical artifact read path.
        selected=[{'id':row['id'],'contract':deepcopy(row['contract']),
            'configuration':problem_recovery.compact_schema(row['configuration_schema'])} for row in available]
        ids=[row['id'] for row in missing]
        # A snapshot's changes=[] does not mean its current source is empty.
        # Give the designer actual owner-bound asset bytes, with explicit
        # windows and an executable read for anything outside the window.
        changes=[{**row,'expected_sha256':run['candidate_source_bases'][key][row['path']]}
            for row in artifact['value']['changes']]
        bound=source_run(run,self.o.source,changes)
        current_checks=[];current_bound_failure=False;failed_facts={}
        source_pins_digest=digest(bound['source_pins'])
        for observation in run['observations']:
            operation=observation['operation'];result=observation['result']
            if (operation['capability']!='source.check' or operation['arguments'].get('artifact_id')!=key
                    or observation.get('epistemic_class') not in {'OBS','ANCH'}
                    or not observation.get('observer','').startswith('deterministic:')):continue
            if result.get('artifact_id')!=key or result.get('artifact_digest')!=digest(artifact):continue
            if (not kernel.observation_current(run,observation)
                    or observation.get('fact_digest')!=kernel.observation_fact_digest(observation)):continue
            behavior=result.get('behavior') or {}
            if behavior.get('source_pins_digest')!=source_pins_digest:continue
            identifiers=operation['arguments'].get('obligation_ids')
            if (generation_enabled(run) and identifiers and result.get('status')=='FAIL'
                    and behavior.get('status')=='FAIL'):
                try:assignment=problem_agenda.behavior_binding(run,identifiers,key)
                except ValueError:assignment=None
                if assignment and operation.get('goal_evidence_binding')==assignment:
                    current_bound_failure=True
                    failed_facts[observation['id']]=observation['fact_digest']
            reference=problem_context.child('/observations',observation['id'])
            configuration=operation['arguments'].get('configuration') or {}
            current_checks.append({'observation_ref':observation['id'],'artifact_id':key,
                'candidate_digest':digest(artifact),'bound_source_pins_digest':source_pins_digest,
                'fact_digest':observation['fact_digest'],
                'obligation_ids':deepcopy(operation['arguments'].get('obligation_ids',[])),
                'binding_read':reference+'/operation/goal_evidence_binding'
                    if operation.get('goal_evidence_binding') else None,
                'configuration_digest':digest(configuration),
                'configuration':problem_context.window(configuration,reference+'/operation/arguments/configuration',2000),
                'configuration_read':reference+'/operation/arguments/configuration',
                'status':result.get('status'),'behavior_status':behavior.get('status'),
                'measurement_status':behavior.get('measurement_status','UNSPECIFIED'),
                'failure_details':{'reason':result.get('reason'),'error_type':result.get('error_type'),
                    'findings':problem_context.window(behavior.get('findings',[]),reference+'/result/behavior/findings',700),
                    'cases':problem_context.window(behavior.get('cases',[]),reference+'/result/behavior/cases',1000)},
                'result':problem_context.observation(observation,1600)['result'],
                'read':reference+'/result','operation_read':reference+'/operation',
                'qualification':'EXACT_CURRENT_CHECK_ATTEMPT;HISTORICAL_VERDICT_NOT_A_NEW_ACCEPTANCE_OR_EFFECT'})
        failure_binding=None
        if failure_review:
            if not current_bound_failure:return None
            from .problem_prompt_view import plan_material_basis
            failure_binding={'artifact_id':key,'candidate_digest':digest(artifact),
                'agenda_digest':digest(run.get('goal_agenda')),'source_pins_digest':digest(run['source_pins']),
                'failed_facts':failed_facts,'material_input_digest':plan_material_basis(run)}
            signature=digest(failure_binding)
            prior=run.get('verification_failure_reviews',[])
            if (any(row['signature']==signature for row in prior)
                    or sum(row['failed_facts']==failed_facts for row in prior)>=3):return None
        if generation_enabled(run) and not diagnostic and not failure_review and current_bound_failure:
            # An executed, currently bound counterexample is input to the
            # problem solver. Repeated checker design hid the work frontier
            # and expanded history until both model inputs were refused.
            # A changed candidate or an explicit requirement revision has a
            # different binding and may get its own fresh test design.
            return None
        current={**bound['source_baseline'],**{row['path']:row['content'] for row in changes}}
        paths=sorted(current); assets=[]
        # These are explicitly incomplete automatic previews, not a selected
        # source.read page. Keep exact selected pages unchanged separately.
        per_asset=max(200,min(800,1600//max(1,len(paths))))
        for path in paths[:16]:
            content=current[path]
            assets.append({'path':path,'sha256':sha256(content.encode()).hexdigest(),
                'characters':len(content),'content':content[:per_asset],'complete':len(content)<=per_asset,
                'read':{'capability':'source.read','arguments':{'path':path,'artifact_id':key}}})
        recent_checks=current_checks[-2:]
        if diagnostic and any(row['status'] in {'PASS','FAIL'} and row['behavior_status'] in {'PASS','FAIL'}
                for row in current_checks):return None
        last_failure=next((row for row in reversed(current_checks)
            if row['status']=='FAIL' or row['behavior_status']=='FAIL'),None)
        if last_failure and last_failure not in recent_checks:
            recent_checks=[last_failure,*recent_checks[-1:]]
        from .problem_generation import surface_view
        observed_ui=None
        for observation in reversed(run['observations']):
            result=observation['result']
            if (observation['operation']['capability']=='source.check'
                    and result.get('artifact_id')==key and result.get('artifact_digest')==digest(artifact)
                    and observation.get('epistemic_class') in {'OBS','ANCH'}
                    and observation.get('observer','').startswith('deterministic:')
                    and kernel.observation_current(run,observation)
                    and observation.get('fact_digest')==kernel.observation_fact_digest(observation)):
                reference=problem_context.child('/observations',observation['id'])+'/result/behavior/surface_observation'
                observed_ui=surface_view((result.get('behavior') or {}).get('surface_observation'),reference)
                if observed_ui:break
        data={'goal':run['goal'],'frozen_criteria':deepcopy(run['criteria']),
            'artifact_id':key,'candidate_digest':digest(artifact),
            'obligations':[{'id':row['id'],'description':row['description']} for row in missing],
            'registered_checkers':selected,
            'bound_source_assets':assets,
            'current_check_attempts':recent_checks,
            **({'observed_ui':observed_ui} if observed_ui else {}),
            'candidate':problem_context.window(artifact,problem_context.child('/artifacts',key),1800),
            'latest_observation':problem_context.observation(run['observations'][-1],600) if run['observations'] else None,
            'interfaces':{name:problem_recovery.compact_interface(name,next(c for c in run['catalog'] if c['id']==name)['input_schema'])
                for name in ('source.check','source.read','source.search','context.read','verification.discover','problem.defer')},
            'focus_ids':list(run['nodes']), 'finish_artifact_ids':[],
            'allowed_action_ids':['source.check','source.read','source.search','context.read','verification.discover','goal.revise','problem.defer'],
            'verification_focus':{'artifact_ids':[key],'obligation_ids':ids,'providers':[row['id'] for row in available],
                'source_paths':paths,'baseline_paths':sorted(bound['source_baseline']),
                **({'diagnostic_only':True} if diagnostic else {})},
            'budget_remaining':{'steps':run['budget']['max_steps']-run['step'],
                'calls':run['budget']['max_model_calls']-run['model_calls']}}
        if not available:
            data['unavailable_checkers']=[{'id':row['id'],
                'availability':deepcopy(row.get('availability',{'status':'UNAVAILABLE'})),
                **{field:deepcopy(row[field]) for field in ('candidate_artifact_id','candidate_changes_digest') if field in row}}
                for row in registered]
            data['allowed_action_ids'].remove('source.check')
            data['interfaces'].pop('source.check',None)
        if not available or any(row['status']=='FAIL' for row in missing):
            # A failed behavior can expose damaged implementation, not merely
            # a malformed test. Let the model delegate the same bounded worker
            # port, with the exact original/current distinction needed to
            # restore lost behavior. None of these views grants acceptance.
            data['allowed_action_ids'].append('source.worker')
            data['interfaces']['source.worker']=problem_recovery.compact_schema(
                next(c for c in run['catalog'] if c['id']=='source.worker')['input_schema'])
            workspace=problem_workspace.view(run) or {}
            data['source_workspace']={k:deepcopy(workspace[k]) for k in
                ('policy','artifact_id','candidate_digest','paths','candidate_read','comparison_basis','qualification')
                if k in workspace}
            data['source_workspace'].update(
                original_delta=problem_context.window((run.get('source_workflow') or {}).get('original_delta',[]),
                    '/problem/source_workspace/original_delta',1800),
                original_delta_read='/problem/source_workspace/original_delta')
            original_refs=[]
            for observation in reversed(run['observations']):
                operation=observation['operation'];result=observation['result']
                selected_path=result.get('path')
                if (operation['capability']!='source.read' or operation['arguments'].get('artifact_id')
                        or observation.get('epistemic_class') not in {'OBS','ANCH'}
                        or not observation.get('observer','').startswith('deterministic:')
                        or selected_path not in paths or not result.get('sha256')
                        or result['sha256']!=run['source_pins'].get(selected_path)
                        or type(result.get('content')) is not str):continue
                if (not kernel.observation_current(run,observation)
                        or observation.get('fact_digest')!=kernel.observation_fact_digest(observation)):continue
                reference=problem_context.child('/observations',observation['id'])+'/result'
                original_refs.append({'path':selected_path,'sha256':result['sha256'],
                    'read':reference,'worker_context_ref':reference+'/content',
                    'start_line':result.get('start_line'),'end_line':result.get('end_line'),
                    'next_read':deepcopy(result.get('next_read')),
                    'basis':'PINNED_ORIGINAL_WINDOW;NOT_CURRENT_CANDIDATE'})
                if len(original_refs)>=16:break
            data['original_source_refs']=original_refs
            data['original_source_reads']=[{'capability':'source.read','arguments':{'path':path}}
                for path in paths if run['source_pins'].get(path) is not None][:16]
        provider=self._review_location(run)
        instruction=('Return one JSON decision brief with focus, core, distinct hypothesis/counter_hypothesis, falsifier and operation. '
            'Design the missing observable test of the FULL goal on DATA.artifact_id. '
            'Use a registered checker and its exact configuration; source.check arguments are artifact_id, behavior_provider, '
            'configuration, obligation_ids. Native declarative case.id must equal its EVIDENCE obligation id; assertions and '
            'actions describe actual events and visible outcomes, never source-code strings as runtime proof. '
            'The owner will execute it and bind the real receipt. Never invent observations or another result artifact. '
            'Use actual selectors from bound_source_assets; complete=false requires source.read for missing source details. '
            'observed_ui, when present, is the actual initial DOM inventory; use its selectors or read its full table instead of guessing. '
            'Read candidate details with context.read if necessary. Available registered tests are not a missing capability. '
            'A malformed model plan can be corrected with goal.revise; unsupported behavior requires a concrete capability need. '
            'Inspect current_check_attempts: distinguish a mistaken test configuration/selector/property from an implementation counterexample. '
            'A failed check remains a counterexample. Do not weaken the full goal or treat syntax as behavior. '
            'If a model-derived EVIDENCE/test assumption is wrong, explicitly correct that existing obligation with goal.revise and a reason '
            'before selecting a corrected actual checker; preserve its ID and retained history. Genuine implementation failures require code repair, '
            'not an easier passing test. On FAIL, source.worker can repair the SAME artifact_id using current candidate ranges; '
            'compare source_workspace.original_delta with original_source_refs (original_source_reads fetch missing ORIGINAL bytes). '
            'Pass necessary exact original bytes/failure receipt refs in worker context_refs, and explicitly preserve the full goal and prior working behavior. '
            'Missing original structures in a draft may be regressions, not permission to discard their behavior. '
            'Neither a redesign nor a model opinion erases an observed failure or grants publication authority. '
            'Provider location and model statements grant no write authority.')
        if diagnostic:
            instruction=(
                'Probe the current working candidate against FULL PRIMARY_GOAL, even though implementation is incomplete. '
                'A negative observation guides further work; a positive probe does not close the goal. '
                'Choose source.check with artifact_id, behavior_provider and configuration; OMIT obligation_ids. '
                'Use the EVIDENCE ids as case.id to identify the question, without binding completion. '
                'Use observed_ui selectors when present; otherwise read exact source selectors. '
                'Propose actual events and observed state, not source-code strings. '
                'Do not require publication or completed implementation before this diagnostic. '
                'No probe grants authority or acceptance.')
        if not available:
            instruction=('Return one JSON decision brief with focus, core, distinct hypothesis/counter_hypothesis, falsifier and operation. '
                'Diagnose the exact unavailable_checkers scope against the FULL goal and current candidate; this owner support metadata is not a behavior FAIL or PASS. '
                'The registered checker cannot run on these inputs; source.check is not currently selectable. '
                'Use the exact availability reason, source.read/context.read and source_workspace.original_delta/original_source_refs as needed. '
                'The model may explicitly delegate source.worker on the SAME artifact_id to repair a genuine defect or choose an equivalent implementation '
                'within the complete goal. Do not strip required behavior merely to fit a checker. '
                'If the goal genuinely requires unsupported behavior, retain the candidate and name the concrete checker/input boundary or missing capability. '
                'goal.revise explicitly corrects mistaken model obligations; it never removes the frozen goal or operator criteria. '
                'A support diagnosis, code proposal or model opinion grants no proof, acceptance or write authority.')
        if failure_review:
            data['allowed_action_ids'].remove('source.check')
            data['interfaces'].pop('source.check',None)
            data['registered_checkers']=[]
            data['verification_failure_focus']={'observation_refs':list(failed_facts),
                'authority_effect':'NONE','required':'Classify code defect versus mistaken model test; keep failed receipts'}
            instruction=('Return JSON {focus,reason,operation:{capability,arguments,role}}. '
                'Diagnose the actual failed samples against FULL PRIMARY_GOAL and frozen criteria. '
                'measurement_status NONE/PARTIAL and measurement_errors identify an unresolved observation, not a measured code defect. '
                'Use the AFTER_ACTIONS observed_ui index and exact current source to distinguish a mistaken selector from a genuinely missing required element. '
                'A baseline_evaluation of BOTH_PASS does not distinguish the desired change; preservation checks may intentionally pass both. '
                'Compare target path/function, arguments, expected and observed values with the complete current code. '
                'A real implementation defect needs source.worker on the same artifact and declared work scope. '
                'A mistaken model-derived EVIDENCE/test assumption needs explicit goal.revise of the existing obligation '
                'with a concrete reason; preserve IDs, dependencies, every requested outcome and operator criteria. '
                'A revised plan needs fresh independent critique before a corrected actual check. '
                'Do not choose an easier test, ignore a real failure, invent PASS, or publish. '
                'Read missing exact details with source.read/context.read (keys=false for values); '
                'the failed receipt stays immutable. source.check is unavailable until the explicit repair changes its binding.')
        call=self._new_call(run,purpose='REASON',provider=provider,
            role=('Diagnosta nieudanego sprawdzenia' if failure_review else
                'Obserwator roboczego kandydata' if diagnostic else 'Projektant sprawdzeń'),
            instruction=instruction,data=data,max_tokens=3072,allow_input_handoff=True)
        if call and not call.get('admission_failure'):
            if failure_review:
                call['verification_failure_binding']=failure_binding
                run.setdefault('verification_failure_reviews',[]).append({
                    'signature':signature,'failed_facts':deepcopy(failed_facts),'call_id':call['id']})
            else:run.setdefault('verification_design_attempts',{})[signature]=attempts.get(signature,0)+1
        return call

    def _artifact_call(self, run):
        """Materialize retained owner observations into missing planned outputs.

        This cognitive role can propose a value, never recalculate a tool
        result, execute a check, promote a statement or publish source bytes.
        Every answer returns through the existing kernel operation contract.
        """
        if not problem_agenda.enabled(run) or run.get('pending') is not None:return None
        view=problem_agenda.view(run)
        missing=[row for row in view['obligations'] if row['kind']=='IMPLEMENTATION'
            and row['status']=='UNKNOWN' and not row.get('paths')
            and row.get('artifact_id') and row['artifact_id'] not in run['artifacts']]
        if not missing:return None
        observed=[row for row in run['observations'] if row.get('epistemic_class') in {'OBS','ANCH'}
            and row.get('observer','').startswith('deterministic:')
            and kernel.observation_current(run,row) and row.get('fact_digest')==kernel.observation_fact_digest(row)
            and row['operation']['capability'] in PURE and row['result'].get('status')=='OBSERVED']
        sources={}
        for key,artifact in run['artifacts'].items():
            if artifact.get('kind')!='SOURCE_CHANGES':continue
            changes=artifact.get('value',{}).get('changes',[])
            bases=(run.get('candidate_source_bases',{}).get(key) if changes else
                (run.get('baseline_candidates',{}).get(key) or {}).get('pins'))
            if type(bases) is not dict or not bases:continue
            if any(run.get('source_pins',{}).get(selected)!=pin
                    for selected,pin in bases.items()):continue
            if changes and {row['path'] for row in changes}!=set(bases):continue
            if not changes and (run.get('baseline_candidates',{}).get(key) or {}).get('artifact_digest')!=digest(artifact):continue
            sources[key]={'artifact_id':key,'candidate_digest':digest(artifact),'source_pins':deepcopy(bases),
                'read':problem_context.child('/artifacts',key),
                'qualification':'CURRENT_OWNER_CANDIDATE_BYTES;NOT_EXECUTION_ACCEPTANCE_OR_PUBLICATION_PROOF'}
        check_bindings=[]
        for row in run['observations']:
            result=row['result'];operation=row['operation'];key=result.get('artifact_id')
            if (row.get('epistemic_class') not in {'OBS','ANCH'}
                    or not row.get('observer','').startswith('deterministic:')
                    or operation['capability']!='source.check' or result.get('status') not in {'PASS','FAIL'}
                    or key not in sources or operation['arguments'].get('artifact_id')!=key
                    or result.get('artifact_digest')!=sources[key]['candidate_digest']):continue
            if (not kernel.observation_current(run,row)
                    or row.get('fact_digest')!=kernel.observation_fact_digest(row)):continue
            changes=run['artifacts'][key]['value'].get('changes',[])
            checked=result.get('changes',[])
            if not changes and result.get('baseline_pins')!=sources[key]['source_pins']:continue
            if (type(checked) is not list or len(checked)!=len(changes)
                    or any(observed.get('path')!=change['path'] or observed.get('content')!=change['content']
                        or observed.get('expected_sha256')!=sources[key]['source_pins'].get(change['path'])
                        for observed,change in zip(checked,changes))):continue
            configuration_digest=digest(operation['arguments'].get('configuration') or {})
            bindings=[bound for bound in (run.get('goal_agenda') or {}).get('behavior_bindings',[])
                if bound.get('observation_id')==row['id'] and bound.get('artifact_id')==key
                and bound.get('candidate_digest')==sources[key]['candidate_digest']
                and bound.get('configuration_digest')==configuration_digest
                and bound.get('result_digest')==digest(result.get('behavior'))]
            check_bindings.append({'observation_ref':row['id'],'artifact_id':key,
                'candidate_digest':sources[key]['candidate_digest'],'configuration_digest':configuration_digest,
                'result_digest':digest(result),'existing_evidence_bindings':deepcopy(bindings),
                'qualification':'EXACT_CURRENT_OWNER_CHECK_SCOPE;NO_ADDITIONAL_GOAL_PROOF'})
            observed.append(row)
        # A retained candidate (including an unchanged snapshot) is input,
        # not an observed non-file result. Only actual deterministic data or
        # check results activate the automatic materializer. Otherwise keep
        # the coordinator in charge of construction and any explicit report.
        # The public artifact.propose port remains available to that model.
        if not observed:return None
        # Equal tool facts remain one input generation even after unrelated
        # context reads or differently named wrappers. The global program's
        # existing model-call/step/time budgets remain the only authority.
        facts={row['fact_digest']:row for row in observed}
        signature=digest({'inputs':sorted(facts),
            'obligations':[(row['id'],row['artifact_id'],row['obligation_revision']) for row in missing],
            'artifacts':digest(run['artifacts'])})
        attempts=run.setdefault('artifact_materialization_attempts',{})
        if attempts.get(signature,0)>=3:return None
        retained=list(facts.values())
        identifiers=list(dict.fromkeys(row['artifact_id'] for row in missing))
        allowed=['artifact.propose','context.read','goal.revise','capability.discover','problem.defer']
        if run['artifacts']:allowed.append('artifact.read')
        data={'goal':run['goal'],'frozen_criteria':deepcopy(run['criteria']),
            'operator_context':problem_context.window(run['context'].get('operator_context',{}),'/input_context/operator_context',1600),
            'expected_artifact_ids':identifiers,
            'source_candidates':list(sources.values()),'current_source_checks':check_bindings,
            'obligations':[{key:deepcopy(row[key]) for key in ('id','description','artifact_id','depends_on','obligation_revision') if key in row}
                for row in missing],
            'retained_tool_results':[problem_context.observation(row,1400) for row in retained[-4:]],
            'tool_result_index':[{'ref':row['id'],'capability':row['operation']['capability'],
                'read':'/observations/'+row['id']+'/result'} for row in retained[-16:]],
            'retained_tool_result_count':len(retained),'other_results_read':'/observations',
            'focus_ids':list(run['nodes']),'finish_artifact_ids':[],'allowed_action_ids':allowed,
            'budget_remaining':{'steps':run['budget']['max_steps']-run['step'],
                'calls':run['budget']['max_model_calls']-run['model_calls']},
            'qualification':'RETAINED_OWNER_TOOL_RESULTS;VALUE_PROPOSAL_ONLY;NO_RECOMPUTATION_OR_ACCEPTANCE_PROOF'}
        # The facts which activated this report role are not necessarily the
        # response to its latest read. Keep that selected response literal,
        # including schema discovery and diagnostics, instead of silently
        # returning only the old check which first triggered materialization.
        from .problem_prompt_view import selected_delivery
        delivery=selected_delivery(run)
        if delivery is not None:data['latest_tool_result']=delivery
        entry=next(row for row in run['catalog'] if row['id']=='artifact.propose')
        data['interfaces']={'artifact.propose':deepcopy(entry['input_schema'])}
        instruction=('Return one concise JSON decision brief with focus, core, distinct hypothesis/counter_hypothesis, '
            'falsifier and operation. The owner retained actual tool results and current source candidate references. '
            'For legitimate DATA/report requirements use artifact.propose per interfaces: arguments id,kind,value; '
            'id must be one of expected_artifact_ids. artifact_id is not an argument of this port. '
            'Its value must contain the actual result in the shape required by the FULL goal and frozen_criteria. '
            'A source candidate is proposed code, not applied code or proof. Current checks retain only their exact observed scope. '
            'If a model-derived DATA requirement merely duplicates file work, explicitly correct its existing work/evidence records '
            'with goal.revise onto the shared SOURCE artifact and paths; preserve IDs and required evidence. Never silently drop an obligation. '
            'Reuse the observed values; do not call arithmetic, selection or transformation again, do not create source files, '
            'and do not claim verification or completion. Read exact tool_result_index references through context.read '
            'if a displayed value is a window. A mistaken derived output plan can be corrected with goal.revise. '
            'The normal owner will retain the proposal and independently check its declared conditions afterward.')
        provider=run.get('reasoning_provider',run['coordinator'])
        call=self._new_call(run,purpose='REASON',provider=provider,role='Budowniczy wyniku',
            instruction=instruction,data=data,max_tokens=3072,allow_input_handoff=True)
        if call and not call.get('admission_failure'):attempts[signature]=attempts.get(signature,0)+1
        return call

    def _data_verification_call(self,run):
        """A distinct cognitive test-design role for unbound DATA evidence.

        It can propose a revision of a declared check, never mutate the result,
        supply PASS or replace an actual deterministic observation.
        """
        if not problem_agenda.enabled(run) or run.get('pending') is not None:return None
        missing=[row for row in problem_agenda.view(run)['obligations'] if row['kind']=='EVIDENCE'
            and row['status'] in {'UNKNOWN','FAIL'} and row.get('artifact_id') in run.get('artifacts',{})
            and run['artifacts'][row['artifact_id']]['kind']!='SOURCE_CHANGES'
            and not row.get('check') and not row.get('criterion_ids') and not row.get('effective_criterion_ids')]
        if not missing:return None
        key=missing[0]['artifact_id'];missing=[row for row in missing if row['artifact_id']==key]
        signature=digest([run['artifacts'][key],[(row['id'],row['obligation_revision']) for row in missing]])
        attempts=run.setdefault('data_verification_design_attempts',{})
        if attempts.get(signature,0)>=3:return None
        facts=[problem_context.observation(row,1800) for row in run['observations']
            if row.get('observer','').startswith('deterministic:') and row.get('epistemic_class') in {'OBS','ANCH'}
            and kernel.observation_current(run,row) and row.get('fact_digest')==kernel.observation_fact_digest(row)
            and row['operation']['capability'] in PURE and row['result'].get('status')=='OBSERVED'][-4:]
        data={'goal':run['goal'],'frozen_criteria':deepcopy(run['criteria']),
            'candidate':problem_context.window(run['artifacts'][key],problem_context.child('/artifacts',key),2400),
            'deterministic_observations':facts,
            'obligations':[{'id':row['id'],'description':row['description']} for row in missing],
            'data_verification_focus':{'artifact_id':key,'obligation_ids':[row['id'] for row in missing]},
            'focus_ids':list(run['nodes']),'finish_artifact_ids':[],
            'allowed_action_ids':['goal.revise','artifact.read','context.read','problem.defer']}
        provider=self._review_location(run)
        from .problem_generation import enabled as generation_enabled
        previous=[call for call in run.get('calls',[]) if
            (call.get('data_design_contract') or {}).get('candidate_digest')==digest(run['artifacts'][key])
            and (call.get('data_design_contract') or {}).get('focus')==data['data_verification_focus']
            and call.get('status') in {'COMPLETED','REJECTED','FAILED'}]
        if generation_enabled(run) and previous:
            # Re-reading a complete candidate or refusing a typed proposal
            # did not supply a check. Reuse the existing perspective handoff
            # within the same three design attempts and global budgets.
            choose=getattr(self.models,'synthesis_provider',None)
            if callable(choose) and provider==previous[-1]['provider']:
                provider,readiness=choose(previous[-1]['provider'])
                data['design_perspective_observation']=readiness
            data['previous_design_attempt']={field:deepcopy(previous[-1][field]) for field in
                ('provider','status','proposal_status') if field in previous[-1]}
            data['previous_design_attempt']['remaining_gap']='NO_DECLARED_CHECK_ON_THIS_EXACT_CURRENT_CANDIDATE'
        instruction=('Return a typed decision proposing goal.revise for the existing EVIDENCE obligations. '
            'Design observable acceptance of FULL goal on the current DATA candidate, using actual deterministic facts. '
            'Keep each exact obligation id and artifact_id, add check={path,predicate:{op,value}} and give a reason. '
            'A numeric JSON pointer compares to a number, not an object containing that number. '
            'A retained PROPOSED candidate is valid input BEFORE publication: evidence.check has no CURRENT lifecycle-status prerequisite. '
            'Do not merely reread an already complete literal candidate instead of designing the missing check. '
            'Do not mutate the candidate to fit a mistaken test or merely copy its claim as truth. '
            'If actual facts contradict it, propose a discriminating check against those facts; its observed failure returns to the coordinator for repair. '
            'The owner executes declared checks afterwards. A test proposal is not PASS or write authority.')
        call=self._new_call(run,purpose='REASON',provider=provider,role='Projektant sprawdzeń danych',
            instruction=instruction,data=data,max_tokens=3072,allow_input_handoff=True)
        if call and not call.get('admission_failure'):attempts[signature]=attempts.get(signature,0)+1
        return call

    def _review_location(self,run):
        """AUTO uses the available review perspective; explicit choice wins.

        New generation programs can keep small LOCAL construction roles while
        exposing their model-derived plan/test design to the available SaaS
        perspective. This is a read-only route choice inside the old budget;
        normal size, provider admission, uncertainty and separate review gates
        still apply. Historical programs keep their original route policy.
        """
        policy=run.get('review_provider','AUTO')
        if policy!='AUTO':return policy
        current=run.get('reasoning_provider',run['coordinator'])
        from .problem_generation import enabled
        if not enabled(run):return current
        if 'SAAS' in run.get('known_provider_refusals',{}):return 'LOCAL'
        choose=getattr(self.models,'synthesis_provider',None)
        if callable(choose):
            selected,_=choose('LOCAL')
            return selected
        return current

    def _plan_review_call(self,run):
        """A separate model role examines representation before construction.

        Its assessment is INFER only. Every revision invalidates that exact
        plan assessment; the same mission and finite global budgets remain.
        """
        if not model_plan_review_required(run) or run.get('pending') is not None:return None
        plan_digest=run['goal_agenda']['plan_digest']
        previous=run.get('model_plan_reviews',{}).get(plan_digest)
        from .problem_prompt_view import plan_material_basis
        same_basis = (previous.get('material_input_digest') == plan_material_basis(run)
            if previous and 'material_input_digest' in previous
            else previous and previous.get('input_evidence_digest') == kernel.evidence_digest(run))
        repairing=bool(previous and previous.get('verdict') in {'REVISE','NEEDS_INPUT'} and
            same_basis)
        # A read made in order to repair this exact rejected plan is not a
        # plan amendment. Keep the repair role and its counterexample until
        # an explicit revision creates a new plan identity. Otherwise merely
        # reading the rejected rows silently reopened a fresh critique, which
        # could accept the unchanged plan while losing the earlier objection.
        from .problem_generation import enabled as generation_enabled
        if generation_enabled(run) and previous and previous.get('verdict') in {'REVISE','NEEDS_INPUT'}:
            repairing=True
        # Reuse the initial representation's owner-selected source identity.
        # A conversion from mistaken DATA groups must also be able to move
        # their evidence onto the same shared source candidate.
        initial=next((call['initial_plan_binding'] for call in reversed(run['calls'])
            if call.get('initial_plan_binding')),None)
        source_id=((run.get('source_workflow') or {}).get('artifact_id') or
            (initial['source_artifact_id'] if initial and initial.get('source_enabled') else None))
        if source_id is None:
            protocols=problem_workspace.output_protocols(run)
            if not protocols['data_output_ids'] or protocols['source_changes_output_ids']:
                source_id=(protocols['source_changes_output_ids'] or ['implementation'])[0]
        attempts=run.setdefault('model_plan_review_attempts_by_plan',{}).get(plan_digest,0)
        focus={'plan_digest':run['goal_agenda']['plan_digest'],
            'verdict_required':True,
            'source_artifact_id':source_id,
            'obligation_ids':[row['id'] for row in run['goal_agenda']['obligations']],
            'declarations':[{key:deepcopy(row[key]) for key in ('id','kind','artifact_id','check') if key in row}
                for row in run['goal_agenda']['obligations']]}
        declarations=[]
        for index,row in enumerate(run['goal_agenda']['obligations']):
            ref='/problem/goal_agenda/obligations/'+str(index)
            item={key:deepcopy(row[key]) for key in
                ('id','kind','artifact_id','paths','target','depends_on','check','criterion_ids') if key in row}
            item['read']=ref
            item['description']=(row['description'] if len(row['description'])<=200 else {
                'read':ref+'/description','characters':len(row['description'])})
            declarations.append(item)
        relevant={row['path'] for row in run.get('context',{}).get('source_index',[])
            if type(row) is dict and type(row.get('path')) is str}
        relevant.update(run.get('source_pins',{}))
        for row in run['goal_agenda']['obligations']:
            relevant.update(row.get('paths',[]))
            if row['kind']=='SOURCE' and row.get('target'):relevant.add(row['target'])
        reads=[read for read in initial_source_reads(run) if read['path'] in relevant]
        data={'goal':run['goal'],'frozen_criteria':deepcopy(run['criteria']),
            'plan_review_mode':'REPAIR' if repairing else 'CRITIC',
            'plan_review_focus':focus,'derived_plan':{'plan_digest':plan_digest,'obligation_index':declarations,
                'long_description_policy':'OBJECT_WITH_READ_IS_INDEX_ONLY;READ_BEFORE_SEMANTIC_ASSESSMENT',
                'qualification':'FUTURE_REQUIREMENTS;NOT_EXECUTION_STATUSES_OR_COMPLETED_PROOF'},
            'input_context':problem_context.input_view(run),
            'initial_source_reads':reads,'initial_source_directories':initial_source_directories(run),
            'source_read_scope':'SELECTED_INPUTS_AND_DECLARED_WORK;OTHER_DISCOVERY_RESULTS_RETAINED_AT_/observations;USE_SOURCE_SEARCH_OR_CONTEXT_READ_FOR_ADDITIONAL_SCOPE',
            'source_candidates':[{'id':key,'kind':value['kind'],'read':problem_context.child('/artifacts',key)}
                for key,value in run.get('artifacts',{}).items()],
            'previous_assessment':deepcopy(run.get('model_plan_reviews',{}).get(plan_digest)),
            'focus_ids':list(run['nodes']),'finish_artifact_ids':[],
            'allowed_action_ids':[name for name in PLAN_REVIEW_ACTIONS if not (repairing and name=='goal.inspect')],
            'budget_remaining':{'steps':run['budget']['max_steps']-run['step'],
                'calls':run['budget']['max_model_calls']-run['model_calls']}}
        instruction=('Review the complete operator goal and this MODEL-DERIVED plan before any construction. '
            'This is a separate assessment role, not the coordinator or builder. '
            'SOURCE means actual files, including requested NEW files, and requires shared source artifact_id plus paths. '
            'DATA means an actual non-file result; a description or mirror of code is not the requested file. '
            'DATA IMPLEMENTATION correctly has no paths. Retaining a computed value does not itself require a new source file. '
            'Independent reports are legitimate when required by the full goal. EVIDENCE describes observable acceptance AFTER work, '
            'Read-only acquisition is INPUT, not a source implementation result. Reject and revise a plan consisting only of reads '
            'when the goal asks for changed behavior or new files. Each requested end state needs actual construction and post-change acceptance. '
            'Current owner-pinned unchanged inputs can cover preservation scope '
            'without adding them to the change set; explicitly revise a mistaken model kind rather than rewriting an unchanged file. '
            'not absence before creation or a model promise. The initial source inventory never whitelists future output paths. '
            'If classification, scope or evidence is mistaken, use goal.revise with a reason and complete replacements of existing '
            'obligation IDs, including related evidence; preserve goal and frozen criteria. Keep paths for SOURCE implementation. '
            'For missing obligations use goal.plan to EXTEND the plan with new ids. '
            'Future evidence is naturally pending until construction; do not try to make evidence PASS here. '
            'Describe the required post-construction observation; executable checks are designed later on actual candidates. '
            'Never delete obligations, invent proof or effect authority. '
            'goal.inspect requires verdict=ACCEPT only for a consistent complete plan; '
            'verdict=REVISE or NEEDS_INPUT records a negative assessment and does not admit construction. '
            'Supply the exact plan_digest and a concrete assessment. '
            'Read indexed descriptions before assessing their meaning. '
            'This retains a model opinion only; it is never PASS or completion. Read exact context/source details only if needed.')
        provider=self._review_location(run)
        if repairing:
            instruction=('Repair the rejected MODEL-DERIVED plan using previous_assessment and the FULL operator goal. '
                'Choose goal.revise for complete replacements of the affected existing work and evidence IDs, '
                'or goal.plan to add genuinely missing obligations. Do not merely repeat the assessment. '
                'For file work use paths and the owner source_artifact_id in plan_review_focus for BOTH implementation '
                'and its evidence; keep independent DATA outputs only when requested. '
                'Read a concrete missing input if needed. A revision gets a separate exact-plan critique before any worker. '
                'Preserve the goal, frozen criteria, prior history and all required outcomes. No proof or write authority.')
        call=self._new_call(run,purpose='PLAN_REPAIR' if repairing else 'PLAN_REVIEW',provider=provider,
            role='Projektant korekty planu' if repairing else 'Recenzent planu',
            instruction=instruction,data=data,max_tokens=3072,allow_input_handoff=True)
        if call and not call.get('admission_failure'):
            run['model_plan_review_attempts_by_plan'][plan_digest]=attempts+1
            run['model_plan_review_attempts']=run.get('model_plan_review_attempts',0)+1
        return call

    def _work_review_call(self,run):
        from . import problem_work_review as review
        selected=review.pending(run)
        if selected is None:return None
        work,attempt=selected
        worker_id=next((value for value in reversed(attempt.get('ancestry',[]))
            if any(c['id']==value and c['purpose']=='SOURCE_WORKER' for c in run['calls'])),None)
        worker=next((c for c in run['calls'] if c['id']==worker_id),None)
        if worker is None:raise ValueError('PROBLEM_WORK_REVIEW_WORKER_ID_REQUIRED')
        full=worker
        if worker.get('archive_ref'):
            full=self.o.registry.get(worker['archive_ref'])['artifact']['payload']
        supplied=review.packet(run,work,attempt,full['worker_binding'])
        if problem_generation.enabled(run):supplied=review.current_packet(run,supplied)
        bound=review.binding(run,work,attempt)
        # This is a separate intermediate cognitive role on the admitted
        # coordinator location. review_provider still controls the independent
        # final whole-goal review; a small patch does not start that phase.
        provider=run.get('reasoning_provider',run['coordinator'])
        if provider=='SAAS':supplied=review.compact_packet(run,supplied)
        if provider=='SAAS':
            from .problem_prompt_view import selected_delivery
            delivery=selected_delivery(run)
            if delivery is not None:supplied['latest_tool_result']=delivery
        call=self._new_call(run,purpose='REVIEW',provider=provider,role='Recenzent zakresu pracy',
            instruction=review.INSTRUCTION,data=supplied,
            # A pure SaaS input refusal can route this same review to LOCAL.
            # Its finite output allowance must survive that actual routing.
            max_tokens=3072 if problem_generation.enabled(run) else 1536,
            allow_input_handoff=provider=='SAAS')
        if call and not call.get('admission_failure'):
            call['work_review_binding']=bound
        elif call and call.get('admission_failure'):
            reason=call['admission_failure']
            review.retain_failure(run,bound,reason,call_id='NO_MODEL_ADMISSION',provider=reason.get('provider') or provider)
            return None
        return call

    def _accept_work_review(self,run,value,call):
        from . import problem_work_review as review
        try:
            opinion=problem_review.decode_value(value['answer'])
            if call['provider']=='SAAS' and type(opinion) is dict and set(opinion)=={'read'}:
                review._current(run,call['work_review_binding'])
                from .problem_plan_review import schema as assessment_schema
                from .communication_contracts import validate
                validate(opinion,assessment_schema()['oneOf'][1],'work_review_read')
                operation={'capability':'context.read','arguments':deepcopy(opinion['read'])}
                bound=kernel.reserve_work_review_read(run,operation,call['id'])
                if bound:call['work_review_input_read']={'operation_id':bound['id'],'authority_effect':'NONE'}
                self._event(run,'WORK_REVIEW','Recenzent odczytuje brakujące dane kandydata',call_id=call['id'])
                return
            opinion=problem_review.decode(value['answer'])
            retained=review.retain(run,call['work_review_binding'],opinion,call_id=call['id'],provider=call['provider'])
        except ConflictError:raise
        except (ValueError,TypeError,KeyError) as exc:
            review.retain_failure(run,call['work_review_binding'],{'status':'REJECTED_PROPOSAL','reason':str(exc)},
                call_id=call['id'],provider=call['provider'])
            self._event(run,'WORK_REVIEW','Ocena zakresu wymaga poprawnego wyniku',call_id=call['id'],reason=str(exc))
            return
        kernel.observe(run,{'capability':'source.work_assessment','arguments':{
            'obligation_id':call['work_review_binding']['work_id']}},
            {'status':'WORK_CANDIDATE_REVIEWED','assessment':retained},observer='model:'+call['provider'],
            epistemic_class='INFER',ancestry=[call['id']])
        self._event(run,'WORK_REVIEW','Ocena zakresu propozycji · '+opinion['verdict'],
            call_id=call['id'],obligation_id=call['work_review_binding']['work_id'],
            verdict=opinion['verdict'],qualification=retained['qualification'])

    def _prepare_call(self, run):
        from .problem_analysis import enabled as analysis_enabled,call as analysis_call
        if analysis_enabled(run) and run.get('pending') is None:
            return analysis_call(self,run)
        if run.get('pending') is None and run.get('perception_policy') == 'SOURCE_BOUND_UI_V1':
            # Validate the previous bound state before any permitted acquisition.
            # Rebuilding a derived view must never conceal an input conflict.
            self._current(run)
            from .problem_perception import acquire as acquire_perception
            perception=acquire_perception(run,self.o.source)
            if perception is not None:
                kernel.observe(run,{'capability':'source.perception','arguments':{'policy':run['perception_policy']}},perception,observer='deterministic:source.perception')
                self._event(run,'PERCEPTION','Odczytano strukturę widoku na przypiętym źródle',status=perception['status'])
                # The next invocation checks this exact semantic projection.
                # Persist the new observation and rebuild through the same
                # owner before admission; no send or source effect occurred.
                self._save(run)
        from .problem_decision import deferral_review_control
        deferral=deferral_review_control(run)
        if deferral and run.get('pending') is None:
            if run['model_calls']>=run['budget']['max_model_calls']:
                kernel.defer(run,'MODEL_CALL_BUDGET_EXHAUSTED')
                return None
            refused=run.get('known_provider_refusals',{}).get(deferral['reviewer_provider'])
            if refused:
                self._close_deferral_review(run,'DEFERRAL_REVIEW_UNAVAILABLE',
                    {'provider':deferral['reviewer_provider'],'known_refusal':deepcopy(refused)})
                return None
            projected=model_projection(run)
            projected['deferral_review_request']=True
            return self._new_call(run,purpose='REASON',provider=deferral['reviewer_provider'],
                role='Recenzent odroczenia',instruction=REASONING_INSTRUCTION,
                data=projected,max_tokens=3072,allow_input_handoff=False)
        if model_plan_review_required(run):
            if run.get('pending') is None:return self._plan_review_call(run)
            if run['pending']['capability'] not in PLAN_REVIEW_ACTIONS:
                raise ValueError('PROBLEM_PLAN_REVIEW_REQUIRED')
        if run['pending'] and run['pending']['capability'] == 'source.worker':
            # Validate the retained state before any mechanical capture or
            # rebuilding of its derived semantic projection.
            self._current(run)
            operation = run['pending']; args = operation['arguments']
            if problem_agenda.enabled(run) and problem_agenda.view(run)['planning_required']:
                raise ValueError('PROBLEM_GOAL_PLAN_REQUIRED; declare the complete work and evidence obligations first')
            operation,input_delivery=problem_worker.bind_requested_input(run,operation)
            run['pending']=operation;args=operation['arguments']
            if input_delivery is not None:
                run.setdefault('source_input_bindings',[]).append(input_delivery)
            work=problem_worker.work_scope(run,operation)
            if work is not None:operation['work_obligation_digest']=digest(work)
            workflow = run.get('source_workflow')
            if workflow is not None:
                workflow['attempts_since_direction'] = workflow.get('attempts_since_direction', 0) + 1
            # Reading exact selected input is mechanical preparation for the
            # admitted worker, not another probabilistic reasoning round.
            # Existing pins are never refreshed or silently rebased here.
            for selection in args['sources']:
                selected = path(selection['path'])
                if selected not in run['source_pins']:
                    draft=run['artifacts'].get(args['artifact_id'],{})
                    if any(row['path']==selected for row in draft.get('value',{}).get('changes',[])):
                        continue  # Its original absence was bound at creation.
                    read = {'capability': 'source.read', 'arguments': problem_worker.read_arguments(selection)}
                    result = self.tools.run(run, read)
                    kernel.observe(run, read, result, observer='deterministic:worker_input_capture')
            run['semantic_cloud'] = semantic_projection(run)
            binding = problem_worker.capture(run, operation, self.o.source)
            from .problem_generation import enabled as generation_enabled
            literal=generation_enabled(run)
            from .problem_worker_repair import failure as worker_repair_failure
            units=literal and worker_repair_failure(run,work) is not None
            supplied=(problem_worker.unit_packet(problem_worker.task_data(run,operation,binding),binding['files']) if units else
                problem_worker.literal_packet(problem_worker.task_data(run,operation,binding),binding['files'])
                if literal else problem_worker.task_data(run,operation,binding,span_mode=True,single_span=True))
            from .problem_worker_handoff import provider_order,manifest as input_manifest
            choices=provider_order(args);preflights=[];call=None
            for position,provider in enumerate(choices):
                instruction=((problem_spans.UNIT_SAAS_INSTRUCTION if provider=='SAAS' else problem_spans.UNIT_INSTRUCTION) if units else
                    (problem_spans.LITERAL_SAAS_INSTRUCTION if provider=='SAAS' else problem_spans.LITERAL_INSTRUCTION)
                    if literal else problem_spans.SINGLE_INSTRUCTION)
                if supplied.get('unread_reference_inputs'):
                    instruction+=' Worker has no coordinator memory. If a needed reference is unread_reference_inputs, return its path in needs; do not invent its contents.'
                call=self._new_call(run,purpose='SOURCE_WORKER',provider=provider,
                    role=args.get('role','Worker kodu'),instruction=instruction,data=supplied,max_tokens=4096)
                failure=(call or{}).get('admission_failure')
                if failure and literal:
                    failure['input_budget']=problem_worker.input_budget_report(
                        supplied,failure.get('transport_preflight'),binding=binding)
                preflights.append({'provider':provider,'failure':deepcopy(failure),
                    'inference_count':0,'qualification':'PREPARATION_ONLY;RUNTIME_TOKEN_ADMISSION_STILL_REQUIRED'})
                if not failure or failure.get('status')!='INPUT_BUDGET':break
                if position+1<len(choices):
                    # _new_call has retained a known PURE input refusal. It
                    # changed the observation set, not the mission identity.
                    # Commit that owner observation before the explicitly
                    # permitted alternative checks currentness. Never do this
                    # for a dispatched/unknown result or an unavailable owner.
                    self._save(run)
            if len(preflights)>1:
                routing={'preferred':args['provider'],'explicit_fallbacks':deepcopy(args.get('provider_fallbacks',[])),
                    'selected':call.get('provider'),'input_digest':digest(supplied),'preflights':preflights,
                    'qualification':'EXPLICIT_ALTERNATIVE_AFTER_KNOWN_ZERO_INFERENCE_INPUT_REFUSAL;NO_RETRY_OF_UNKNOWN_SEND'}
                call['provider_routing']=routing
                self._event(run,'ROUTING','Zastosowano jawnie dopuszczonego wykonawcę workera po odmowie rozmiaru wejścia',
                    provider=call.get('provider'),preferred=args['provider'],external_send_count=0)
            if call and not call.get('admission_failure'):
                call['worker_span_policy']=(problem_spans.UNIT_POLICY if units else
                    problem_spans.LITERAL_POLICY if literal else problem_spans.SINGLE_POLICY)
                call['worker_binding'] = binding
                call['recipient_input_manifest']=input_manifest(run,work,binding)
                if binding.get('source_resource_snapshot'):
                    call['recipient_source_materialization']={
                        'snapshot_id':binding['source_resource_snapshot']['id'],
                        'candidate_digest':binding['artifact_digest'],
                        'call_id':call['id'],'provider':call['provider'],
                        'recipient_id':call['prompt_contract']['recipient_id'],
                        'input_sha256':sha256(call['prompt'].encode('utf-8')).hexdigest(),
                        'resource_id':(call.get('cognitive_resource_input')or{}).get('resource_id'),
                        'qualification':'EXACT_OWNER_SELECTED_INPUT_MATERIALIZED;PROVIDER_PROJECTION_AND_MODEL_READ_SEPARATE'}
                call['input_refs'] = [r['path'] for r in binding['files']]
            return call
        if run['pending'] and run['pending']['capability'] == 'cognition.delegate':
            args = run['pending']['arguments']; refs = {}
            for ref in args.get('refs', []):
                if ref in run['artifacts']: refs[ref] = deepcopy(run['artifacts'][ref])
                else:
                    row = next((r for r in run['observations'] if r['id'] == ref), None)
                    if row is None: raise ValueError('PROBLEM_DELEGATE_REFERENCE_UNKNOWN: ' + ref)
                    refs[ref] = deepcopy(row)
            return self._new_call(run, purpose='DELEGATE', provider=args['provider'], role=args['role'],
                instruction='Zrealizuj podzadanie DATA.task. Zwróć JSON {answer:tekst,unknowns:lista}. '
                    'Wynik jest propozycją; nie deklaruj wykonania narzędzi. Zachowaj źródła i niewiedzę.',
                data={'task': args['task'], 'refs': refs, 'shared_context_digest': run['context_digest']})
        work_review=self._work_review_call(run)
        if work_review is not None:return work_review
        if run['state'] in kernel.TERMINAL:return None
        # No checker preparation or failure-review role without an actual
        # assigned negative receipt. In particular, a worker input gap must
        # return to acquisition before any automatic diagnostic preparation.
        if problem_generation.enabled(run) and any(
                row['operation']['capability']=='source.check'
                and row['operation'].get('goal_evidence_binding')
                and row['result'].get('status')=='FAIL'
                and (row['result'].get('behavior') or {}).get('status')=='FAIL'
                for row in run['observations']):
            failed_verification=self._verification_call(run,failure_review=True)
            if failed_verification is not None:return failed_verification
        from .problem_input_view import focus as pending_input
        if (any(row['kind']=='IMPLEMENTATION' and row.get('paths')
                for row in (run.get('goal_agenda') or {}).get('obligations',[]))
                and pending_input(run) is not None):
            return self._new_call(run,purpose='REASON',provider=run.get('reasoning_provider',run['coordinator']),
                role='Koordynator wejścia',instruction=REASONING_INSTRUCTION,
                data=model_projection(run),max_tokens=3072,allow_input_handoff=True)
        data_verification=self._data_verification_call(run)
        if data_verification is not None:return data_verification
        from .problem_generation import focus as work_focus
        focused_work=work_focus(run)
        # Concrete intermediate-review feedback first returns to the code/input
        # coordinator, rather than letting a test designer hide that gap.
        # A critic is an opinion, not an observed defect. A finite existing
        # diagnostic may inspect a rejected candidate before another edit.
        # _verification_call deduplicates exact candidate/check material and
        # diagnostic_only cannot bind goal completion or bypass the critic.
        if not (focused_work and (focused_work.get('last_attempt') or {}).get('needs')):
            diagnostic=self._verification_call(run,diagnostic=True)
            if diagnostic is not None:return diagnostic
        verification=self._verification_call(run)
        if verification is not None:return verification
        artifact=self._artifact_call(run)
        if artifact is not None:return artifact
        projected = model_projection(run)
        if problem_agenda.enabled(run) and projected['goal_agenda']['planning_required']:
            projected['allowed_action_ids']=list(INITIAL_PLAN_ACTIONS)
        elif not any(pin is not None for pin in run.get('source_pins',{}).values()):
            # A source snapshot requires actual existing source pins. It is
            # not an artifact finalization command for data/report results.
            projected['allowed_action_ids']=[c['id'] for c in run['catalog'] if c['id']!='source.snapshot']
        level = run.get('reasoning_projection_level', 0)
        if level:
            for row in projected['recent_observations'][:-1] if level == 1 else projected['recent_observations']:
                row['result'] = {'retained_observation_ref': row['ref'], 'read': row['read'],
                                 'status': row.get('status'), 'projection': 'INDEX_ONLY;EXACT_CONTENT_READ_AVAILABLE'}
        instruction = (REASONING_INSTRUCTION if problem_agenda.enabled(run) else
            kernel.INSTRUCTION + problem_workspace.INSTRUCTION + problem_agenda.INSTRUCTION)
        coordinator = run.get('reasoning_provider', run['coordinator'])
        reconnaissance=projected.get('reconnaissance')
        workflow = run.get('source_workflow') or {}
        direction_check = workflow.get('attempts_since_direction', 0) >= 2
        if direction_check:
            from .problem_prompt_view import observed_provider
            actual = observed_provider(run,'SOURCE_WORKER',observed_provider(run,'REASON',coordinator))
            coordinator = 'SAAS' if actual == 'LOCAL' else 'LOCAL'
            if coordinator in run.get('known_provider_refusals',{}):coordinator=actual
            select_provider = getattr(self.models,'direction_provider',None)
            readiness = None
            if callable(select_provider):coordinator,readiness=select_provider(coordinator)
            workflow['attempts_since_direction'] = 0
            run['reasoning_provider'] = coordinator
            run.setdefault('progress_handoffs', []).append({'step':run['step'],'provider':coordinator,'readiness':readiness,
                'candidate_digest':digest(run['artifacts']), 'qualification':'COGNITIVE_DIRECTION_CHECK;NOT_NEW_EVIDENCE_OR_BUDGET'})
            self._event(run,'STRATEGY','Ocena kierunku pracy · druga perspektywa ' + coordinator,
                original_budget_unchanged=True)
            instruction += ('Sprawdź kierunek dotychczasowych prób wobec CAŁEGO celu i oryginału. '
                'Wyznacz brakujące podproblemy i wybierz jedno działanie, które je faktycznie posuwa. '
                'Nowe bajty nie dowodzą postępu ku celowi. Nie powtarzaj transformacji już wykonanej.')
        if reconnaissance and reconnaissance['review_due'] and not direction_check:
            select_provider=getattr(self.models,'synthesis_provider',None)
            from .problem_generation import enabled as generation_enabled
            keep_planning_route=(generation_enabled(run) and coordinator=='SAAS'
                and coordinator not in run.get('known_provider_refusals',{})
                and problem_agenda.view(run)['planning_required'])
            if callable(select_provider) and not keep_planning_route:
                coordinator,readiness=select_provider(coordinator)
                run['reasoning_provider']=coordinator
                run.setdefault('progress_handoffs',[]).append({'step':run['step'],'provider':coordinator,
                    'readiness':readiness,'qualification':'INTAKE_SYNTHESIS;NOT_RESOLUTION_EVIDENCE_OR_NEW_BUDGET'})
        role = ('Synteza rozpoznania' if reconnaissance and reconnaissance['review_due'] else
            'Audytor kierunku' if direction_check else 'Koordynator problemu')
        if coordinator == 'SAAS':
            reusable = projected.get('reusable_results')
            # The existing canonical Hub has a smaller *compiled* envelope.
            # Keep the goal, frozen acceptance predicates and available input;
            # replace working-set copies with explicit references, not chunks
            # that each need another inference just to acknowledge receipt.
            projected = {key: deepcopy(projected[key]) for key in (
                'goal', 'input_context', 'reference_frame', 'artifact_index', 'budget_remaining', 'navigation',
                'working_artifacts', 'provider_observations', 'criteria_status', 'repair_frame',
                'source_workspace', 'review_feedback', 'review_provider', 'required_outputs', 'finish_artifact_ids', 'goal_agenda','acceptance_policy')}
            projected['capabilities'] = {c['id']: c['input_schema'].get('required', []) for c in run['catalog'] if c['id'] != 'source.edit'}
            projected['interfaces'] = transport_interfaces(run)
            projected['focus_ids'] = list(run['nodes'])
            projected['context_digest'] = run['context_digest']
            projected['input_context']['operator_context']=problem_context.window(
                run['context'].get('operator_context',{}),'/input_context/operator_context',800)
            if reusable: projected['reusable_results'] = reusable
            projected['observations'] = [problem_context.observation(o, 900) for o in run['observations'][-1:]]
            projected['projection_policy'] = 'INDEXED_WORKING_SET;EXACT_SCHEMAS=capability.discover;HISTORY=context.read'
            instruction = ('Return JSON {focus,core:{actor,relation,object,order,threshold_or_void,unknown},'
                'hypothesis,counter_hypothesis,falsifier,operation:{capability,arguments,role}}. '
                'Choose one registered operation for FULL DATA.goal; focus from focus_ids; distinct hypotheses. '
                'interfaces: *=required, lists=enums/bounds. goal.plan first; goal.revise corrects mistaken plan assumptions. '
                'artifact_id=output, target=SOURCE/CAPABILITY; paths=source files only. '
                'EVIDENCE names its IMPLEMENTATION artifact; check.path must start /artifact_id/. '
                'Omit check for runtime events: the checker designer will bind real behavior after construction. '
                'Code via source.worker on source_workspace.artifact_id and exact known ranges; completion=CONTINUE|REVIEW. '
                'Compare relative goals to ORIGINAL; never repeat a completed edit. '
                'Observe each EVIDENCE via declared evidence.check or actual source.check behavior_provider/configuration/obligation_ids. '
                'Read root_ref/next_read and source_inventory; views do not remove retained inputs. '
                'Unknown interfaces: capability.discover. Proposals and syntax are not behavioral proof or authority.')
        if reconnaissance is not None:projected['reconnaissance']=reconnaissance
        # Finite, pure representation work happens BEFORE admission. An
        # eight-character envelope overflow must not trigger a provider call
        # or discard the second perspective. Mandatory intent and acceptance
        # predicates are never cut; indexed values remain exactly readable.
        if coordinator == 'SAAS':
            full_digest = digest(projected)
            for level in range(9):
                if level == 1:
                    projected['working_artifacts'] = {key: {'read': problem_context.child('/artifacts', key),
                        'kind': artifact.get('kind'), 'digest': digest(artifact)} for key, artifact in run['artifacts'].items()}
                    projected['observations'] = [problem_context.observation(o,1100) for o in run['observations'][-1:]]
                    if (projected.get('source_workspace') or {}).get('artifact_id'):
                        projected['source_workspace'] = {k: deepcopy(v) for k,v in projected['source_workspace'].items()
                            if k not in {'current_files', 'last_delivery'}}
                elif level == 2:
                    projected['input_context'] = {'read': '/input_context',
                        'selection': run['context'].get('selection'),
                        'operator_context':problem_context.window(run['context'].get('operator_context',{}),'/input_context/operator_context',800),
                        'source_index': [{'path': r['path']} for r in run['context'].get('source_index', [])[:4]]}
                    frame = projected['repair_frame']
                    projected['repair_frame'] = {'unresolved_obstacles': frame['unresolved_obstacles'][:1],
                        'pinned_ranges': frame['pinned_ranges'],
                        'source_inventory':frame.get('source_inventory',[]),
                        'range_policy':'VISIBLE_WINDOWS;ALL_CURRENT_SOURCE_PINS_REMAIN_READABLE',
                        'read': '/problem/recovery'}
                    projected['focus_ids'] = list(run['nodes'])[:1]
                elif level == 3:
                    projected['capabilities'] = list(projected['capabilities'])
                    projected['working_artifacts'] = {'read': '/artifacts'}
                    projected['provider_observations'] = {'read': '/problem/provider_observations'}
                elif level == 4:
                    full = projected
                    projected = {k:deepcopy(full[k]) for k in ('goal','focus_ids','interfaces','reference_frame','budget_remaining','review_feedback','required_outputs','finish_artifact_ids','goal_agenda','acceptance_policy')}
                    projected['capabilities'] = full['capabilities']
                    projected['input_context'] = {'read':'/input_context',
                        'operator_context':problem_context.window(run['context'].get('operator_context',{}),'/input_context/operator_context',800),
                        'source_index':[{'path':r['path']} for r in run['context'].get('source_index',[])[:8]]}
                    workspace = full.get('source_workspace') or {}
                    projected['source_workspace'] = {k:deepcopy(workspace[k]) for k in ('artifact_id','paths','comparison_basis') if k in workspace}
                    projected['source_workspace']['original_delta'] = problem_context.window(
                        (run.get('source_workflow') or {}).get('original_delta',[]),'/problem/source_workspace/original_delta',800)
                    projected['source_workspace']['last_delivery'] = deepcopy(workspace.get('last_delivery'))
                    projected['repair_frame'] = {'pinned_ranges':full['repair_frame'].get('pinned_ranges',[]),
                        'source_inventory':full['repair_frame'].get('source_inventory',[]),
                        'range_policy':'VISIBLE_WINDOWS;ALL_CURRENT_SOURCE_PINS_REMAIN_READABLE',
                        'unresolved_obstacles':full['repair_frame'].get('unresolved_obstacles',[])[:1], 'read':'/problem/recovery'}
                    if run['observations']:
                        latest = run['observations'][-1]
                        projected['latest_observation']=problem_context.observation(latest,1100)
                    else: projected['latest_observation']=None
                    projected['criteria_status'] = full['criteria_status']
                    projected['goal_agenda']=compact_agenda(run)
                    projected['projection_policy'] = 'COMPACT_REGISTERED_INTERFACES;ORIGINAL_INTENT_AND_FROZEN_CHECKS_COMPLETE;EXACT_HISTORY_READABLE'
                elif level == 5:
                    full = projected
                    projected = {k:deepcopy(full[k]) for k in ('goal','focus_ids','interfaces','reference_frame','criteria_status','finish_artifact_ids','goal_agenda','acceptance_policy')}
                    projected['capabilities'] = full['capabilities']
                    projected['input_context'] = full['input_context']
                    projected['review_feedback'] = problem_context.window(full['review_feedback'],'/problem/last_review',500) if full['review_feedback'] else None
                    source_view = full['source_workspace']
                    projected['source_workspace'] = {k:deepcopy(source_view[k]) for k in ('artifact_id','comparison_basis') if k in source_view}
                    projected['source_workspace']['original_delta'] = {'read':'/problem/source_workspace/original_delta'}
                    delivery = source_view.get('last_delivery') or {}
                    projected['source_workspace']['last_delivery'] = {k:deepcopy(delivery[k]) for k in ('status','needs') if k in delivery}
                    projected['repair_frame'] = {'pinned_ranges':[{'selection':r['selection']} for r in full['repair_frame'].get('pinned_ranges',[])],
                        'source_inventory':[{'path':r['path'],'total_lines':r['total_lines']} for r in full['repair_frame'].get('source_inventory',[])],
                        'range_policy':'VISIBLE_WINDOWS;ALL_CURRENT_SOURCE_PINS_REMAIN_READABLE',
                        'read':'/problem/recovery'}
                    projected['latest_observation'] = deepcopy(full.get('latest_observation'))
                    projected['budget_remaining'] = full['budget_remaining']
                    projected['projection_policy'] = 'INDEXED_HISTORY_AND_CRITIC;FULL_OPERATOR_GOAL_AND_FROZEN_PREDICATES;REGISTERED_INTERFACES_PRESENT'
                elif level == 6:
                    instruction=('Return JSON {focus,core:{actor,relation,object,order,threshold_or_void,unknown},'
                        'hypothesis,counter_hypothesis,falsifier,operation:{capability,arguments,role}}. '
                        'One action for full goal+frozen criteria; focus from focus_ids. '
                        'APIs: *=required; unknown=capability.discover{id}. '
                        'goal.plan first; goal.revise corrects assumptions. '
                        'source.worker: shared artifact_id, retained ranges, completion=CONTINUE|REVIEW. '
                        'Read refs; relative goals use ORIGINAL. '
                        'EVIDENCE: evidence.check or actual source.check with behavior_provider/configuration/obligation_ids. '
                        'Proposals/syntax grant no proof or authority.')
                    full=projected
                    projected={k:deepcopy(full[k]) for k in ('goal','focus_ids','reference_frame','criteria_status',
                        'finish_artifact_ids','acceptance_policy','budget_remaining','capabilities')}
                    projected['interfaces']=transport_interfaces(run)
                    projected['capabilities']={'visible':list(projected['interfaces']),
                        'catalog_lookup':{'capability':'capability.discover','arguments':{}}}
                    projected['criteria_status']={row['id']:row['status'] for row in full['criteria_status']}
                    projected['goal_agenda']=compact_agenda(run,transport_minimum=True)
                    # Preserve explicit operator data such as output identity,
                    # paths and numbers, even when the larger subject is indexed.
                    projected['input_context']={'read':'/input_context',
                        'operator_context':problem_context.window(run['context'].get('operator_context',{}),'/input_context/operator_context',800),
                        'source_index':[{'path':row['path']} for row in run['context'].get('source_index',[])]}
                    projected['latest_observation']=deepcopy(full.get('latest_observation'))
                    frame=full['repair_frame']
                    projected['repair_frame']={'read':'/problem/recovery'}
                    for key in ('pinned_ranges','source_inventory'):
                        if frame.get(key):projected['repair_frame'][key]=deepcopy(frame[key])
                    if run.get('last_review'):
                        projected['review_feedback']=problem_context.window(problem_workspace.feedback(run),'/problem/last_review',500)
                    workspace=full.get('source_workspace') or {}
                    if workspace.get('artifact_id'):
                        projected['source_workspace']={k:deepcopy(workspace[k]) for k in ('artifact_id','comparison_basis') if k in workspace}
                        projected['source_workspace']['read']='/problem/source_workspace'
                elif level==7:
                    # Interfaces already name every displayed operation; the
                    # complete catalog has its exact existing lookup. Remove
                    # duplicate labels, never goal/criteria/source selections.
                    projected.pop('capabilities',None)
                    projected.pop('projection_policy',None)
                    if projected.get('repair_frame'):projected['repair_frame'].pop('range_policy',None)
                elif level==8 and run.get('planning_review_policy')==PLAN_REVIEW_POLICY:
                    from .problem_prompt_view import indexed_packet
                    projected = indexed_packet(run, projected)
                    instruction = ('JSON matching decision_port; omit required marker *. One action for FULL goal+frozen criteria. '
                        'Read indexed meanings before using them. Unknown API: capability.discover{id}. '
                        'Build on current shared draft; a prior proposal is not completion. '
                        'Inputs, provider, pins and budget gates remain required. '
                        'Use actual checker observations for acceptance; no proposal/plan/syntax grants proof or authority.')
                measured_instruction, measured, _ = self._cognitive_input(
                    run, purpose='REASON', provider=coordinator, instruction=instruction,
                    data=projected, representation_level=level)
                from .problem_saas_context import with_subject
                measured=with_subject(run,measured)
                call_id = 'tiger-' + digest([run['id'], run['source_root_binding'], run['request_digest'], len(run['calls']) + 1, 'REASON'])[:40]
                prompt, contract = cognitive_prompt(measured_instruction, measured, mission_id=run['program']['mission_id'],
                    call_id=call_id, provider=coordinator, recipient_kind='LOGICAL_DRONE',
                    recipient_id='role:' + digest(role)[:24],operator_goal=run['goal'])
                preview = saas_preflight(run, {'id': call_id, 'purpose': 'REASON', 'role': role,
                    'prompt': prompt, 'context_digest': digest({'data': measured, 'contract': contract})})
                if len(prompt) <= 8000 and preview['characters'] <= preview['limit']:
                    run['reasoning_input_projection'] = {'level': level, 'full_view_digest': full_digest,
                        'projection_digest': digest(projected), 'compiled_characters': preview['characters'],
                        'qualification': 'FINITE_PRE_ADMISSION_INDEXING;EXACT_VALUES_RETAINED;NO_MODEL_SEND'}
                    break
        return self._new_call(run, purpose='REASON', provider=coordinator, role=role,
                              instruction=instruction, data=projected, allow_input_handoff=True,
                              representation_level=level if coordinator == 'SAAS' else 0)

    def _known_stall_handoff(self, run):
        """One bounded second perspective per acquired material after a stall.

        Never invoked for an unresolved provider call or a consumed budget.
        The initial coordinator and original program remain immutable.
        """
        reason = run.get('defer', {}).get('reason') if run['state'] == 'DEFERRED' else None
        if (reason not in {'NO_ADMISSIBLE_PROGRESS', 'OBSERVATIONS_DID_NOT_REDUCE_UNCERTAINTY'}
                or run.get('active_call') or run.get('pending')
                or run['step'] >= run['budget']['max_steps'] or run['model_calls'] >= run['budget']['max_model_calls']):
            return
        if time.time()>=run['deadline_unix']:return
        history=run.get('cognitive_handoffs',[])
        material=None
        if problem_generation.enabled(run):
            from .problem_cognitive_material import basis
            material=basis(run)
            # A legacy handoff did not capture this basis. Do not reinterpret
            # that archival control record as permission for another attempt.
            if any(row.get('material_basis') in (None,material) for row in history):return
        elif history:return
        from .problem_prompt_view import observed_provider
        previous = next((call['provider'] for call in reversed(run.get('calls',[]))
            if call.get('purpose') in {'REASON','PLAN_REVIEW','PLAN_REPAIR'}
            and call.get('dispatch_started') is True and call.get('status') in {'COMPLETED','TRUNCATED','NO_FINAL_TEXT'}
            and call.get('provider') in {'LOCAL','SAAS'}), run.get('reasoning_provider', run['coordinator']))
        selected = 'SAAS' if previous == 'LOCAL' else 'LOCAL'
        if selected in run.get('known_provider_refusals',{}):return
        retained={'from': previous, 'to': selected, 'cause': deepcopy(run['defer']),
                  'epistemic_class': 'INFER', 'independent_evidence': False}
        if material is not None:retained['material_basis']=material
        run.setdefault('cognitive_handoffs',[]).append(retained)
        from .problem_declared_work import MANUAL
        if problem_generation.enabled(run) and run.get('work_dispatch_policy')==MANUAL:
            # A second perspective is one bounded cognitive input, not a
            # replacement of the coordinator selected by this program. Keep
            # the exact alternate call until its outcome is known.
            run['bounded_stall_perspective']={
                'handoff_digest':digest(retained),'provider':selected,
                'return_provider':run['coordinator'],'material_basis':material,
                'status':'AWAITING_REASON','authority_effect':'NONE'}
        run.update(state='REASONING', stalls=0, reasoning_provider=selected)
        run.pop('defer', None)
        self._event(run, 'STRATEGY', 'Znana stagnacja · druga perspektywa ' + selected,
                    original_budget_unchanged=True)

    def _bind_stall_perspective(self,run,call):
        """Bind only the next alternate REASON call, never a worker/reviewer."""
        pending=run.get('bounded_stall_perspective')
        if (not pending or pending.get('status')!='AWAITING_REASON'
                or not call or call.get('purpose')!='REASON'
                or call.get('provider')!=pending.get('provider')
                or call.get('admission_failure')):return
        if not run.get('cognitive_handoffs') or digest(run['cognitive_handoffs'][-1])!=pending.get('handoff_digest'):
            raise ValueError('PROBLEM_STALL_PERSPECTIVE_BINDING_CHANGED')
        pending.update(status='BOUND_CALL',call_id=call['id'])
        call['bounded_stall_perspective']=deepcopy(pending)

    def _return_stall_perspective(self,run,call):
        """A known exact outcome restores coordination without buying progress.

        Called only after final model readback. Unknown and pending outcomes
        retain the alternate's exact call and must not create another send.
        The selected operation, including its own worker provider, is intact.
        """
        pending=run.get('bounded_stall_perspective')
        if (not pending or pending.get('status')!='BOUND_CALL'
                or pending.get('call_id')!=call.get('id')
                or pending!=call.get('bounded_stall_perspective')
                or call.get('purpose')!='REASON'
                or call.get('provider')!=pending.get('provider')
                or call.get('status') in {'ADMISSION_PENDING','IN_PROGRESS','NOT_FOUND','OUTCOME_UNKNOWN'}):return
        if pending.get('return_provider')!=run.get('coordinator'):
            raise ValueError('PROBLEM_STALL_COORDINATOR_BINDING_CHANGED')
        run['reasoning_provider']=pending['return_provider']
        run.pop('bounded_stall_perspective')
        self._event(run,'STRATEGY','Druga perspektywa odczytana · powrót do koordynatora '+run['coordinator'],
                    perspective_call_id=call['id'],perspective_status=call['status'],
                    original_budget_unchanged=True,authority_effect='NONE')

    def _settle_unsent_shutdown(self, run, call, refusal):
        """Close a stopped preparation only after reading its exact broker owner.

        Old Studio persisted this local refusal without the broker receipt when
        the stop event was set. Its text or the broker's absence alone cannot
        distinguish preparation from an uncertain send after a process crash.
        """
        reason = 'CANONICAL_CONNECTION_CANCELLED: Studio jest zamykane; nie utworzono żądania SaaS'
        # Match the entire retained legacy envelope, not text from a model,
        # a later transport failure, or a refusal of a different generation.
        if (type(call) is not dict or type(refusal) is not dict
                or refusal.get('status') != 'REJECTED' or refusal.get('reason') != reason
                or type(refusal.get('inference_count')) is not int or refusal['inference_count'] != 0
                or refusal.get('qualification') != 'THIS_REQUEST_PREPARATION_FAILED_BEFORE_EXECUTE;NO_TRANSPORT_REPLAY'
                or set(refusal) != {'status','reason','inference_count','qualification'}
                or call.get('provider') != 'SAAS' or call.get('status') != 'ADMISSION_PENDING'
                or call.get('dispatch_started') is not True or run.get('active_call') != call['id']
                or call.get('completed_unix') or call.get('result')
                or not isinstance(call.get('context_digest'), str) or not re.fullmatch('[0-9a-f]{64}', call['context_digest'])):
            return False
        # Reconstruct the stored context from the original LPCL, not the
        # active browser tab or the brief UI projection.
        from .cognitive_prompt import prompt_data
        contract = call.get('prompt_contract') or {}
        prompt = call.get('prompt')
        if (type(prompt) is not str or contract.get('provider') != 'SAAS'
                or sha256(prompt.encode('utf-8')).hexdigest() != contract.get('source_digest')):
            return False
        try:
            if digest({'data':prompt_data(prompt),'contract':contract}) != call['context_digest']:
                return False
        except (ValueError, KeyError, TypeError):
            return False
        descriptor = call.get('cognitive_resource_input')
        if descriptor is not None:
            from .resource_transport import validate_binding
            try:
                validate_binding(descriptor, run, call)
            except (ValueError, KeyError, TypeError):
                return False
        stage = call.get('provider_preparation') or {}
        if (stage.get('phase') != 'PREPARING_CONNECTION'
                or stage.get('qualification') != 'PREPARATION_ONLY;NOT_ADMITTED_OR_SENT'
                or type(stage.get('external_send_count')) is not int or stage['external_send_count'] != 0):
            return False
        try:
            self.o.devices.broker.get(call['id'])
        except KeyError as missing:
            if missing.args != (call['id'],):
                return 'READBACK_UNAVAILABLE'
        except Exception:
            return 'READBACK_UNAVAILABLE'
        else:
            return False
        receipt = {'request_id':call['id'], 'invocation_context_digest':call['context_digest'],
                   'broker_state':'NOT_FOUND', 'external_send_count':0,
                   'authority_effect':'NONE', 'qualification':'EXACT_PREPARATION_CANCELLATION_NO_EXECUTE'}
        ended = time.time()
        call.update(status='NOT_SUBMITTED', completed_unix=ended,
                    duration_seconds=round(ended-call['started_unix'],3),
                    result={'status':'NOT_SUBMITTED','refusal':deepcopy(refusal),'receipt':receipt},
                    outcome_summary={'status':'NOT_SUBMITTED','reason':'STUDIO_CLOSED_BEFORE_SAAS_ADMISSION',
                                     'receipt':receipt})
        run['active_call'] = None
        if run['state'] not in kernel.TERMINAL:
            if ended > run['deadline_unix']:
                run.update(state='TIMED_OUT', reason='PROBLEM_GLOBAL_TIME_BUDGET_EXHAUSTED')
            else:
                run.pop('reason', None)
                run.pop('blockage', None)
                kernel.defer(run, 'STUDIO_CLOSED_BEFORE_SAAS_ADMISSION', receipt)
        self._event(run, 'PROVIDER', 'Zamknięto Studio przed wysłaniem pytania do SaaS',
                    call_id=call['id'], status='NOT_SUBMITTED', external_send_count=0,
                    context_digest=call['context_digest'])
        return True

    def advance(self, identifier, *, readback_only=False, exact_response_readback=False):
        with self.o.lock:
            record = self._load(identifier); run = deepcopy(record['payload'])
            if run['state'] == 'OUTCOME_UNKNOWN' and run.get('active_call'):
                historical_call = next((row for row in run['calls'] if row['id'] == run['active_call']), None)
                if historical_call:
                    closed = self._settle_unsent_shutdown(run, historical_call, historical_call.get('last_observation'))
                    if closed is True:
                        return self.view(self._save(run))
                    if closed == 'READBACK_UNAVAILABLE':
                        return self.view(record)  # Keep the original refusal for the next exact read.
            if run['state'] == 'PREPARED' or run['state'] in kernel.TERMINAL: return self.view(record)
            if run['state'] == 'WAITING_META_SBOM':
                if time.time() > run['deadline_unix']:
                    run.update(state='TIMED_OUT', reason='PROBLEM_GLOBAL_TIME_BUDGET_EXHAUSTED')
                    return self.view(self._save(run))
                return self.view(record)
            if self._automatic_readback(run):readback_only=True
            if run['state'] == 'FINISHING' or run.get('source_publication_plans'):
                return self.view(self._reconcile_publication(run))
            if time.time() > run['deadline_unix']:
                run['state'] = 'TIMED_OUT'; run['reason'] = 'PROBLEM_GLOBAL_TIME_BUDGET_EXHAUSTED'
                self._event(run, 'BUDGET', 'Wyczerpano budżet misji; zachowano kandydatów i wywołania')
                return self.view(self._save(run))
            self.mission.guard_continuation(run['id'], 'TIGER_SOLVE')
            from .problem_analysis import next_operation as analysis_next
            if not readback_only and analysis_next(self,run):return self.view(self._save(run))
            call = next((c for c in run['calls'] if c['id'] == run.get('active_call')), None)
            if call is None:
                if readback_only: return self.view(record)
                if run['pending'] is None and run['step'] >= run['budget']['max_steps']:
                    kernel.defer(run, 'STEP_BUDGET_EXHAUSTED')
                    return self.view(self._save(run))
                if run['pending'] and run['pending']['capability'] not in {'cognition.delegate', 'source.worker'}:
                    return self._operate(run)
                if (run['pending'] is None and problem_agenda.enabled(run) and not model_plan_review_required(run)
                        and (run.get('deferral_review') or {}).get('status')!='REQUIRES_REVIEW'):
                    selected=problem_agenda.pending_declarative_checks(run)
                    if selected['operation'] is not None:
                        operation=kernel.reserve_declared_check(run,selected['operation'])
                        if operation is not None:
                            self._event(run,'EVIDENCE','Zadeklarowany warunek przekazano do sprawdzenia',
                                obligation_ids=selected['obligation_ids'],operation_id=operation['id'])
                        # Persist the exact cursor before normal tool execution;
                        # the next tick uses the same owner and settlement path.
                        return self.view(self._save(run))
                    from .problem_declared_work import next_operation
                    from .problem_work_review import pending as work_review_pending
                    from .problem_generation import focus as generation_focus
                    focused=generation_focus(run)
                    review_feedback_pending=bool(focused and focused.get('work_assessment'))
                    planned=None if work_review_pending(run) or review_feedback_pending else next_operation(run)
                    if planned is not None:
                        operation=kernel.reserve_declared_work(run,planned)
                        if operation is not None:self._event(run,'WORKER','Zadeklarowana praca przekazana workerowi',
                            obligation_id=operation['declared_obligation_id'],operation_id=operation['id'])
                        return self.view(self._save(run))
                try:
                    call = self._prepare_call(run)
                except (ValueError, KeyError, TypeError) as exc:
                    # Pure preparation refused before model admission. This
                    # is feedback to the agenda, never an unknown send.
                    failure = {'status': 'FAILED', 'reason': str(exc)[:1500],
                               'next': 'USE_EXACT_INPUT_POINTERS_OR_SMALLER_PINNED_RANGES'}
                    if run['pending']:
                        kernel.settle(run, run['pending']['id'], failure, observer='deterministic:call_preparation')
                    else: kernel.defer(run, 'COORDINATOR_INPUT_PREPARATION', failure)
                    self._known_stall_handoff(run)
                    return self.view(self._save(run))
                if call is None: return self.view(self._save(run))
                self._bind_stall_perspective(run,call)
                if call.get('admission_failure'):
                    if run['pending']:
                        kernel.settle(run, run['pending']['id'], call['admission_failure'], observer='deterministic:input_preflight')
                    else:
                        if (run.get('deferral_review') or {}).get('status')=='REQUIRES_REVIEW':
                            self._close_deferral_review(run,'DEFERRAL_REVIEW_INPUT_BUDGET',call['admission_failure'])
                        else:kernel.defer(run, call['admission_failure'].get('routing_status',call['admission_failure']['status']) if
                            call['admission_failure'].get('routing_status',call['admission_failure']['status']) in {'PROVIDER_INPUT_BLOCKED','PROVIDER_CONNECTION_BLOCKED'}
                            else 'COORDINATOR_INPUT_BUDGET', call['admission_failure'])
                    return self.view(self._save(run))
                call['dispatch_started'] = True
                self._save(run); submit = True
            else:
                submit = not readback_only and not call.get('dispatch_started')
                if submit:
                    call['dispatch_started'] = True
                    self._save(run)
            call = deepcopy(call)
        try:
            reader=(getattr(self.models,'read_exact',self.models.read) if exact_response_readback else self.models.read)
            value = self.models.submit(run, call) if submit else reader(run, call)
            from .problem_transport_wait import due as transport_due
            if not submit and not readback_only and transport_due(run,call,value,time.time()):
                with self.o.lock:
                    current=deepcopy(self._load(identifier)['payload'])
                    if current.get('active_call')!=call['id'] or current['state'] in kernel.TERMINAL:
                        return self.view(self._load(identifier))
                    self._current(current)
                    self.mission.guard_continuation(identifier,'TIGER_SOLVE')
                    selected=next(c for c in current['calls'] if c['id']==call['id'])
                    from .problem_transport_wait import continuation_claim
                    fresh_wait=continuation_claim(current,call,selected,value,time.time())
                    if fresh_wait is None:
                        return self.view(self._load(identifier))
                    cursor=selected['transport_continuation']
                    cursor.update(checks=cursor.get('checks',0)+1,next_check_unix=time.time()+5)
                    self._event(current,'PROVIDER','Ponowne sprawdzenie dopuszczenia tej samej niewysłanej tury',
                        call_id=call['id'],external_send_count=0)
                    cursor['uncertain']=True
                    # The fresh owner read, rather than the previous stored
                    # observation's optional shape, supplies this exact wait.
                    selected['last_observation']=deepcopy(value)
                    selected['last_observation']['transport_wait']['can_resume']=False
                    selected['last_observation']['transport_wait']['token']=None
                    self._save(current);run=current;call=deepcopy(selected)
                    # This local copy can inspect the pre-bound zero-attempt receipt.
                    call['transport_continuation']['uncertain']=False
                    value=self.models.continue_transport(run,call,fresh_wait)
                    selected['transport_continuation']['uncertain']=False
                    selected['last_observation']=deepcopy(value)
                    self._save(current)
        except Exception as exc:
            value = {'status': 'OUTCOME_UNKNOWN', 'reason': str(exc)[:1500]}
        with self.o.lock:
            latest = deepcopy(self._load(identifier)['payload'])
            stored = next(c for c in latest['calls'] if c['id'] == call['id'])
            closed = self._settle_unsent_shutdown(latest, stored, value)
            if closed is True:
                return self.view(self._save(latest))
            if closed == 'READBACK_UNAVAILABLE':
                stored['last_observation'] = deepcopy(value)
                if latest['state'] not in kernel.TERMINAL:
                    latest.update(state='OUTCOME_UNKNOWN', reason='PROBLEM_STUDIO_SHUTDOWN_EXACT_READBACK_REQUIRED')
                return self.view(self._save(latest))
            if self.stop_event.is_set() and latest['state'] not in kernel.TERMINAL:
                latest.update(state='OUTCOME_UNKNOWN', reason='PROBLEM_STUDIO_SHUTDOWN_EXACT_READBACK_REQUIRED')
                stored['last_observation'] = deepcopy(value)
                return self.view(self._save(latest))
            if latest['state'] in kernel.TERMINAL or latest.get('active_call') != call['id']:
                stored.setdefault('late_result', deepcopy(value)); self._save(latest)
                return self.get(identifier)
            status = value.get('status') if type(value) is dict else 'OUTCOME_UNKNOWN'
            previous_wait=(stored.get('last_observation') or {}).get('transport_wait')
            if stored.get('last_observation')==value and stored.get('status')==status and status in {
                    'IN_PROGRESS','ADMISSION_PENDING','WAITING_TRANSPORT','OUTCOME_UNKNOWN'}:
                return self.view(self._load(identifier))
            stored['last_observation'] = deepcopy(value)
            if status=='WAITING_TRANSPORT':
                wait=value['transport_wait'];stored['status']=status
                stored.setdefault('transport_continuation',{'checks':0,'next_check_unix':time.time()+5})
                if (previous_wait or {}).get('reason')!=wait['reason'] or (previous_wait or {}).get('paused')!=wait['paused']:
                    self._event(latest,'PROVIDER','Oczekiwanie na dopuszczenie transportu; brak odpowiedzi modelu',
                        call_id=call['id'],reason=wait['reason'],external_send_count=wait['external_send_count'],paused=wait['paused'])
                return self.view(self._save(latest))
            if status in {'IN_PROGRESS', 'ADMISSION_PENDING', 'NOT_FOUND'}:
                # A new ambiguous admission is never converted into another
                # request id or a fresh inference. The exact owner is read.
                stored['status'] = status
                if status == 'NOT_FOUND': latest.update(state='OUTCOME_UNKNOWN', reason='PROBLEM_EXACT_ADMISSION_NOT_FOUND')
                return self.view(self._save(latest))
            if status == 'OUTCOME_UNKNOWN':
                latest.update(state='OUTCOME_UNKNOWN', reason='PROBLEM_EXACT_MODEL_READBACK_REQUIRED')
                blockage = {'provider': call['provider'], 'call_id': call['id'],
                    'owner_reason': deepcopy(value.get('reason')), 'receipt': deepcopy(value.get('receipt'))}
                if blockage!=latest.get('blockage'):
                    self._event(latest, 'READBACK', 'Oczekiwanie na dokładny wynik transportu · ' + call['provider'], blockage=blockage)
                latest['blockage']=blockage
                stored['status'] = status; return self.view(self._save(latest))
            stored.update(status=status, completed_unix=time.time(), result=deepcopy(value))
            observations_before=len(latest['observations'])
            stored['outcome_summary']={key:deepcopy(value[key]) for key in
                ('status','reason','finish_reason','usage','local_capacity') if key in value}
            capacity=value.get('local_capacity')or(value.get('runtime_model_receipt')or{}).get('local_capacity')
            if type(capacity)is dict:stored['outcome_summary']['local_capacity']=deepcopy(capacity)
            stored['duration_seconds'] = round(stored['completed_unix'] - stored['started_unix'], 3)
            latest['active_call'] = None; latest['state'] = 'REASONING'
            self._return_stall_perspective(latest,stored)
            self._event(latest, 'OBSERVATION', 'Odczytano wynik · ' + call['role'], call_id=call['id'],
                        duration_seconds=stored['duration_seconds'], status=status,
                        **({'reason':value.get('reason')} if status != 'COMPLETED' else {}))
            if status != 'COMPLETED':
                if stored.get('deferral_review_binding'):
                    self._close_deferral_review(latest,'DEFERRAL_REVIEW_UNAVAILABLE',
                        {'call_id':call['id'],'provider':call['provider'],'outcome':deepcopy(value)})
                    return self.view(self._save(latest))
                from .problem_provider_availability import saas_pre_submission_absence
                scoped_absence=saas_pre_submission_absence(call,value)
                if scoped_absence:
                    latest.setdefault('known_provider_refusals',{})['SAAS']=scoped_absence
                from .problem_provider_availability import local_absence, local_context_capacity, saas_journal_capacity, saas_connection_blockage
                unavailable = local_context_capacity(latest, call, value) or local_absence(latest, call, value) or saas_journal_capacity(latest, call, value) or saas_connection_blockage(call,value)
                if (unavailable is None and scoped_absence and problem_generation.enabled(latest)
                        and latest.get('coordinator')=='SAAS'):
                    unavailable={**scoped_absence,'status':'PROVIDER_CONNECTION_BLOCKED','provider':'SAAS',
                        'next':'REPAIR_SELECTED_SAAS_CONNECTION;NEW_EXPLICIT_MISSION'}
                if unavailable is not None:
                    # Transport backpressure has no model answer to repair.
                    # Settle this exact call once; never burn new logical calls
                    # on the same full journal or replay an uncertain send.
                    if latest['pending']:
                        kernel.settle(latest, latest['pending']['id'], unavailable,
                                      observer='deterministic:provider_availability')
                    else:
                        kernel.observe(latest, {'capability':'reasoning_result','arguments':{}}, unavailable,
                                       observer='deterministic:provider_availability')
                        latest['step'] += 1
                    latest['provider_availability'] = unavailable
                    kernel.defer(latest, unavailable['status'], unavailable)
                    self._event(latest, 'PROVIDER',
                        'SaaS wstrzymany; sprawdź połączenie, sesję i poprzednie oczekiwania'
                        if unavailable['status']=='PROVIDER_CONNECTION_BLOCKED' else 'SaaS wstrzymany; pełny rejestr transportu, nie wysłano pytania'
                        if call['provider']=='SAAS' else 'Wejście przekracza kontekst LOCAL; nie wykonano inferencji' if unavailable['status']=='PROVIDER_CONTEXT_BLOCKED'
                        else 'Model LOCAL niedostępny; nie wykonano inferencji',
                        status=unavailable['status'], reason=unavailable['reason'],call_id=call['id'],
                        **({'local_capacity':deepcopy(unavailable['local_capacity'])}if unavailable.get('local_capacity')else{}),
                        **({'external_send_count':0} if call['provider']=='SAAS' else {'inference_count':0}))
                    return self.view(self._save(latest))
                if stored.get('work_review_binding'):
                    from .problem_work_review import retain_failure
                    retained=retain_failure(latest,stored['work_review_binding'],stored['outcome_summary'],
                        call_id=call['id'],provider=call['provider'])
                    kernel.observe(latest,{'capability':'source.work_assessment','arguments':{
                        'obligation_id':stored['work_review_binding']['work_id']}},
                        {'status':'WORK_REVIEW_UNAVAILABLE','assessment':retained},
                        observer='deterministic:work_review_transport',epistemic_class='OBS',ancestry=[call['id']])
                    return self.view(self._save(latest))
                failed_operation = deepcopy(latest['pending'])
                failure = {'status': status, 'reason': value.get('reason'),
                           'finish_reason': value.get('finish_reason'), 'receipt': value.get('runtime_model_receipt') or value.get('receipt'),
                           'next': 'SELECT_SMALLER_OPERATION_OR_DIFFERENT_CAPABILITY;NO_REPLAY'}
                if latest['pending']:
                    kernel.settle(latest, latest['pending']['id'], failure, observer='deterministic:model_result_validation')
                else:
                    kernel.observe(latest, {'capability': 'reasoning_result', 'arguments': {}}, failure,
                                   observer='deterministic:model_result_validation')
                    latest['step'] += 1
                    latest['stalls'] += 1
                    if status == 'TRUNCATED' or any(marker in str(value.get('reason', '')) for marker in ('INPUT_BUDGET', 'CONTEXT_BUDGET', 'CONTEXT_EXHAUSTED', 'CAPACITY')):
                        latest['reasoning_projection_level'] = min(2, latest.get('reasoning_projection_level', 0) + 1)
                    if latest['stalls'] >= latest['budget']['max_stalls']:
                        kernel.defer(latest, 'NO_ADMISSIBLE_PROGRESS', failure)
                    if latest['step'] >= latest['budget']['max_steps']: kernel.defer(latest, 'STEP_BUDGET_EXHAUSTED', failure)
                receipt = value.get('receipt') or {}
                if (scoped_absence or call['provider'] == 'SAAS' and status == 'REJECTED'
                        and receipt.get('state') in {'WAITING_LOGIN', 'DRAFT_PRESENT', 'TRANSPORT_UNAVAILABLE'} and receipt.get('send_count') == 0):
                    latest.setdefault('known_provider_refusals', {})['SAAS'] = deepcopy(scoped_absence) if scoped_absence else {
                        'state': 'TRANSPORT_UNAVAILABLE' if scoped_absence else receipt['state'], 'call_id': call['id'], 'reason': value.get('reason'),
                        'qualification': 'EXACT_KNOWN_REFUSAL;NOT_A_PERMANENT_AVAILABILITY_CLAIM'}
                    if call['purpose'] == 'REASON' and not latest.get('availability_fallback_used'):
                        latest.update(reasoning_provider='LOCAL', availability_fallback_used=True, stalls=0)
                        if latest['state'] == 'DEFERRED' and latest.get('defer', {}).get('reason') == 'NO_ADMISSIBLE_PROGRESS':
                            latest['state'] = 'REASONING'; latest.pop('defer', None)
                        self._event(latest, 'ROUTING', 'SaaS odmówił przed wysłaniem · dalsze rozważanie LOCAL')
                    elif (call['purpose'] in {'REVIEW', 'REVIEW_CLARIFICATION'} and failed_operation
                          and 'review_provider' not in failed_operation['arguments'] and latest.get('review_provider', 'AUTO') == 'AUTO'):
                        # Owner-selected critique may use another admitted
                        # location after a proven zero-send refusal. Explicit
                        # model/provider bindings and unknown sends stay intact.
                        self._submit_worker_candidate(latest, failed_operation['arguments']['artifact_id'])
            elif call['purpose']=='PLAN_REVIEW':
                from .problem_plan_review import compile_response
                try:
                    operation,receipt=compile_response(latest,stored,value.get('answer'))
                    bound=kernel.reserve_plan_assessment(latest,operation,call['id'])
                    if bound:stored['plan_assessment_compilation']={**receipt,'operation_id':bound['id']}
                except (ValueError,TypeError,KeyError) as exc:
                    kernel.reserve(latest,{},representation_error=str(exc)[:1500])
            elif call['purpose']=='PLAN_REPAIR':
                from .problem_plan_revision import compile_response,retain_rejection
                try:
                    operation,receipt=compile_response(latest,stored,value.get('answer'))
                    bound=kernel.reserve_plan_revision(latest,operation,call['id'])
                    if bound:stored['plan_revision_compilation']={**receipt,'operation_id':bound['id']}
                except (ValueError,TypeError,KeyError,RecursionError) as exc:
                    retain_rejection(latest,stored,value.get('answer'),exc)
                    kernel.reserve(latest,{},representation_error=str(exc)[:1500])
            elif call['purpose']=='ANALYSIS_REPORT':
                from .problem_analysis import accept as accept_analysis
                accept_analysis(self,latest,stored,value.get('answer'))
            elif call['purpose'] == 'REASON':
                self._reserve_reasoning(latest, stored, value.get('answer'))
            elif call['purpose']=='REVIEW' and stored.get('work_review_binding'):
                self._accept_work_review(latest,value,stored)
            elif call['purpose']=='REVIEW' and stored.get('data_review_binding'):
                self._accept_data_review(latest,value,stored)
            elif call['purpose'] in {'REVIEW', 'REVIEW_CLARIFICATION'}:
                self._accept_review(latest, value, call)
            elif call['purpose'] == 'SOURCE_WORKER':
                worker_operation = deepcopy(latest['pending'])
                try:
                    result = problem_worker.accept(latest, latest['pending'], stored['worker_binding'], value.get('answer'), self.tools,
                        policy=stored.get('worker_span_policy'))
                except (ValueError, TypeError, KeyError, SyntaxError) as exc:
                    result = {'status': 'FAILED', 'reason': str(exc)[:1500],
                        'next': 'REVISE_WORKER_TASK_OR_EXACT_RANGE;RETAINED_CANDIDATE_UNCHANGED', 'call_id': call['id']}
                    if getattr(exc,'diagnostic',None) is not None:
                        result['binding_diagnostic']=deepcopy(exc.diagnostic)
                kernel.settle(latest, latest['pending']['id'], result, observer='deterministic:worker_patch_binding',
                              epistemic_class='INFER' if result.get('status') == 'NO_CHANGES_PROPOSED' else 'OBS',
                              ancestry=[call['id'], latest['context_digest']])
                self._event(latest, 'WORKER', 'Propozycja workera · ' + result['status'],
                            call_id=call['id'], artifact_id=stored['worker_binding']['artifact_id'],
                            status=result['status'],reason=result.get('reason'),
                            observation_ref=latest['observations'][-1]['id'])
                if result.get('status') in {'PROPOSED', 'NO_CHANGES_PROPOSED'}:
                    problem_worker.retain_input_need(latest,worker_operation,result,call['id'])
                    completion = worker_operation['arguments'].get('completion', 'REVIEW')
                    if latest.get('source_workflow') is not None:
                        latest['source_workflow']['last_delivery'] = {
                            'call_id': call['id'], 'task': worker_operation['arguments']['task'],
                            'completion': completion, 'status': result['status'], 'needs': result.get('needs', []),
                            'candidate_digest': digest(latest['artifacts'].get(result.get('artifact_id'))),
                            'qualification': 'TASK_SCOPE_SELECTED_BY_COORDINATOR;NOT_GOAL_PROOF'}
                    reviewed = (latest.get('last_review') or {}).get('candidate_digest')
                    current_digest = digest(latest['artifacts'].get(result.get('artifact_id')))
                    inspect_no_change = (not result.get('needs') and result['status'] == 'NO_CHANGES_PROPOSED' and result.get('artifact_id')
                        and reviewed != current_digest)
                    from .problem_work_review import enabled as work_review_enabled
                    work_review_required=work_review_enabled(latest) and worker_operation['arguments'].get('obligation_id')
                    if not work_review_required and (completion == 'REVIEW' and not result.get('needs') or inspect_no_change):
                        if inspect_no_change:
                            self._event(latest, 'RECONCILE', 'Worker nie proponuje dalszych zmian · ocena zachowanej wersji',
                                        artifact_id=result['artifact_id'])
                        self._submit_worker_candidate(latest, result.get('artifact_id'))
                    else:
                        checks = [{**deepcopy(c['check']), 'criterion_id': c['id']} for c in latest['criteria'] if c.get('check')]
                        if checks:
                            operation = {'capability': 'evidence.check', 'arguments': {'checks': checks}}
                            evidence = self.tools.run(latest, operation)
                            kernel.observe(latest, operation, evidence, observer='deterministic:working_draft_checks')
                        if result.get('needs'):
                            self._event(latest,'WORKER_INPUT','Worker potrzebuje danych · zależność wymaga przekazania do wykonawcy',
                                artifact_id=result.get('artifact_id'),needs=deepcopy(result['needs']),
                                candidate_present=bool(result.get('artifact_id')))
                        elif result.get('artifact_id'):
                            self._event(latest, 'DRAFT', 'Wspólny szkic zachowany · dalsza implementacja przed oceną całości',
                                        artifact_id=result['artifact_id'])
                        else:
                            self._event(latest,'WORKER_INPUT','Worker nie zaproponował zmian · kandydat jeszcze nie powstał',
                                candidate_present=False)
            else:
                kernel.settle(latest, latest['pending']['id'], {'status': 'MODEL_PROPOSAL', 'answer': value.get('answer'),
                    'call_id': call['id']}, observer='model:' + call['provider'], epistemic_class='INFER', ancestry=[latest['context_digest']])
            rejections=[row for row in latest['observations'][observations_before:]
                if row['operation']['capability']=='decision_contract' and row['result'].get('status')=='REJECTED_PROPOSAL']
            for row in rejections:
                stored['proposal_status']='REJECTED_PROPOSAL'
                stored['proposal_reason']=row['result'].get('reason')
                self._event(latest,'DECISION','Walidator odrzucił propozycję modelu',
                    call_id=call['id'],status='REJECTED_PROPOSAL',reason=row['result'].get('reason'),
                    observation_ref=row['id'],archive_ref='problem-call:'+digest([latest['id'],call['id']])[:40])
            if rejections and stored.get('deferral_review_binding'):
                self._close_deferral_review(latest,'DEFERRAL_REVIEW_INVALID',
                    {'call_id':call['id'],'provider':call['provider'],
                        'rejection_observations':[row['id'] for row in rejections]})
                return self.view(self._save(latest))
            if stored.get('proposal_status')=='DEFERRAL_REVIEW_REQUIRED':
                self._event(latest,'DECISION','Model proponuje odroczenie · wymagana druga perspektywa',
                    call_id=call['id'],status='DEFERRAL_REVIEW_REQUIRED',
                    observation_ref=latest['deferral_review']['observation_ref'])
            if not rejections and latest.get('pending') and call['purpose'] in {'REASON','PLAN_REVIEW','PLAN_REPAIR'}:
                stored['proposal_status']='ACCEPTED_FOR_EXECUTION'
                self._event(latest,'DECISION','Propozycja zgodna z kontraktem · działanie oczekuje wykonania',
                    call_id=call['id'],status='ACCEPTED_FOR_EXECUTION',
                    operation_id=latest['pending']['id'],capability=latest['pending']['capability'])
            self._known_stall_handoff(latest)
            self._save(latest)
            return self.get(identifier)

    def _close_deferral_review(self, run, reason, detail):
        """Retain a failed peer assessment without confirming its stop proposal."""
        record=run['deferral_review']
        record['review_failure']={'reason':reason,'detail':deepcopy(detail),
            'qualification':'REVIEW_NOT_COMPLETED;NOT_CONFIRMED_DEFERRAL_OR_GOAL_PROOF',
            'authority_effect':'NONE'}
        kernel.defer(run,reason,record['review_failure'])
        self._event(run,'DECISION','Nie zakończono drugiej oceny odroczenia',
            status=reason,reason=reason,proposer_call_id=record['proposer_call_id'])

    def _submit_worker_candidate(self, run, artifact_id):
        """Contract-driven result lifecycle, independent of task vocabulary.

        Models choose/build candidates and critique the complete goal. The
        application owns the mechanical checks and result submission; a small
        coordinator need not invent an 'apply' operation or guess phase order.
        """
        recoverable_stall = (run['state'] == 'DEFERRED' and
                             run.get('defer', {}).get('reason') == 'OBSERVATIONS_DID_NOT_REDUCE_UNCERTAINTY')
        if artifact_id not in run['artifacts'] or run['state'] in kernel.TERMINAL and not recoverable_stall:
            return
        if problem_agenda.enabled(run) and not problem_agenda.closure(run)['ready']:
            return
        artifact = run['artifacts'][artifact_id]
        if artifact['kind'] != 'SOURCE_CHANGES': return
        signature = digest({'artifact': artifact, 'evidence': kernel.evidence_digest(run),
                            'provider_observations': run.get('known_provider_refusals', {})})
        if signature in run.get('submitted_candidates', []): return
        try:
            checked = self.tools.run(run, {'capability': 'source.check', 'arguments': {'artifact_id': artifact_id}})
            kernel.observe(run, {'capability': 'source.check', 'arguments': {'artifact_id': artifact_id}},
                           checked, observer='deterministic:result_protocol')
            if checked['status'] != 'PASS': return
            # Only already bound operator predicates are run automatically.
            # This never invents acceptance tests or treats model prose as proof.
            checks = [{**deepcopy(c['check']), 'criterion_id': c['id']} for c in run['criteria'] if c.get('check')]
            if checks:
                operation = {'capability': 'evidence.check', 'arguments': {'checks': checks}}
                evidence = self.tools.run(run, operation)
                kernel.observe(run, operation, evidence, observer='deterministic:result_protocol')
            if any(c['status'] != 'PASS' for c in kernel.criteria_status(run)):
                return
            if kernel.blocking_evidence(run, artifact_id): return
            signature = digest({'artifact': artifact, 'evidence': kernel.evidence_digest(run),
                                'provider_observations': run.get('known_provider_refusals', {})})
            if signature in run.get('submitted_candidates', []): return
            if recoverable_stall:
                run.update(state='REASONING', stalls=0); run.pop('defer', None)
            run.setdefault('submitted_candidates', []).append(signature)
            operation = kernel.submit_candidate(run, artifact_id)
            if operation:
                self._event(run, 'SUBMISSION', 'Kandydat workera przekazany do sprawdzeń, oceny i zapisu', artifact_id=artifact_id)
        except (ValueError, TypeError, KeyError, SyntaxError) as exc:
            kernel.observe(run, {'capability': 'result_protocol', 'arguments': {'artifact_id': artifact_id}},
                {'status': 'FAILED', 'reason': str(exc)[:1500], 'next': 'REPAIR_CANDIDATE_OR_SUPPLY_REQUIRED_EVIDENCE'},
                observer='deterministic:result_protocol')

    def _operate(self, run):
        operation = deepcopy(run['pending'])
        try:
            if operation['capability']=='problem.defer':
                rejection=registered_capability_defer_error(run,operation['arguments'])
                if rejection:raise ValueError(rejection)
            if model_plan_review_required(run) and operation['capability'] not in PLAN_REVIEW_ACTIONS:
                raise ValueError('PROBLEM_PLAN_REVIEW_REQUIRED')
            if problem_agenda.enabled(run) and operation['capability'] in {'goal.plan','goal.revise'}:
                from .problem_delivery import check_plan
                check_plan(run,operation)
                rows=operation['arguments']['obligations']
                if len({r['id'] for r in rows})!=len(rows):
                    raise ValueError('PROBLEM_OBLIGATION_DUPLICATE_ID: use a different unique id for each work or evidence obligation')
                current={r['id']:r for r in (run.get('goal_agenda') or {}).get('obligations',[])}
                current.update({r['id']:r for r in rows})
                current.update({r['id']:r for r in operation['arguments'].get('additions',[])})
                for item in operation['arguments'].get('supersedes',[]):current.pop(item['id'],None)
                kinds={r['kind'] for r in current.values()}
                if not {'IMPLEMENTATION','EVIDENCE'}<=kinds:
                    raise ValueError('PROBLEM_GOAL_OUTCOME_AND_EVIDENCE_REQUIRED: declare at least one IMPLEMENTATION artifact and one EVIDENCE obligation; SOURCE files and CAPABILITY adapters are support requirements')
            if (problem_agenda.view(run)['planning_required'] and operation['capability'] in
                    {'source.snapshot','source.edit','artifact.propose','source.worker','problem.finish'}):
                raise ValueError('PROBLEM_GOAL_PLAN_REQUIRED: describe the whole goal and required observations with goal.plan first')
            if operation['capability']=='source.check' and operation['arguments'].get('obligation_ids'):
                operation['goal_evidence_binding']=problem_agenda.behavior_binding(run,
                    operation['arguments']['obligation_ids'],operation['arguments']['artifact_id'])
                run['pending']['goal_evidence_binding']=deepcopy(operation['goal_evidence_binding'])
                self._save(run)
            if operation['capability'] == 'problem.finish':
                outcome=problem_agenda.closure(run)
                if outcome['enabled'] and not outcome['ready']:
                    kernel.settle(run,operation['id'],{'status':'NEEDS_EVIDENCE',
                        'reason':outcome['status'],'goal_agenda':agenda_projection(run),
                        'next':'COMPLETE_CURRENT_OBLIGATIONS_AND_BIND_OBSERVED_EVIDENCE;DO_NOT_RELOAD_KNOWN_SOURCES'},
                        observer='deterministic:goal_acceptance_gate')
                    return self.view(self._save(run))
                checks = [{**deepcopy(c['check']), 'criterion_id': c['id']} for c in run['criteria'] if c.get('check')]
                if checks and any(c['status'] != 'PASS' for c in kernel.criteria_status(run)):
                    check_operation = {'capability':'evidence.check','arguments':{'checks':checks}}
                    evidence = self.tools.run(run,check_operation)
                    kernel.observe(run,check_operation,evidence,observer='deterministic:acceptance_gate')
                missing = [c for c in kernel.criteria_status(run) if c['status'] != 'PASS']
                if missing:
                    kernel.settle(run, operation['id'], {'status': 'NEEDS_EVIDENCE', 'missing_criteria': missing,
                        'required_checks': run['criteria'], 'required_outputs':problem_workspace.outputs(run)}, observer='deterministic:acceptance_gate')
                    return self.view(self._save(run))
                blockers = kernel.blocking_evidence(run, operation['arguments']['artifact_id'])
                if blockers:
                    result = {'status': 'NEEDS_REPAIR_OR_DISCRIMINATING_EVIDENCE', 'blockers': blockers}
                    kernel.settle(run, operation['id'], result, observer='deterministic:acceptance_gate')
                    self._event(run, 'COUNTEREXAMPLE', 'Bieżący kandydat ma nierozstrzygnięty negatywny wynik sprawdzenia')
                    return self.view(self._save(run))
                artifact = run['artifacts'].get(operation['arguments']['artifact_id'])
                from .problem_delivery import check_finish
                check_finish(run,artifact)
                if artifact and artifact['kind'] == 'SOURCE_CHANGES' and (run['publish_sources'] or run.get('version_control') == 'GIT_REVIEW_V1'):
                    return self._prepare_review(run, operation)
                if artifact and artifact['kind']!='SOURCE_CHANGES' and (run.get('planning_review_policy')==PLAN_REVIEW_POLICY or run.get('delivery_mode')=='ANALYSIS'):
                    source_ids=[key for key,value in run['artifacts'].items() if value['kind']=='SOURCE_CHANGES']
                    if run['publish_sources'] and source_ids:
                        kernel.settle(run,operation['id'],{'status':'NEEDS_SOURCE_PUBLICATION',
                            'source_artifact_ids':source_ids,
                            'next':'FINISH_THE_SHARED_SOURCE_CANDIDATE;DATA_RESULTS_REMAIN_RETAINED'},
                            observer='deterministic:source_result_scope');return self.view(self._save(run))
                    return self._prepare_data_review(run,operation)
            result = self.tools.run(run, operation)
        except Exception as exc:
            result = {'status': 'FAILED', 'error_type': type(exc).__name__, 'reason': str(exc)[:1500], 'next': 'REVISE_HYPOTHESIS_OR_OPERATION'}
            from .problem_check_configuration import CheckConfigurationError
            if isinstance(exc,CheckConfigurationError):
                result.update(status='REJECTED_PROPOSAL',configuration_error=True,
                    configuration_diagnostic=deepcopy(exc.details),
                    next='REPAIR_CHECK_CONFIGURATION_OR_EXPLICITLY_REVISE_MISTAKEN_MODEL_OBLIGATION;NO_BEHAVIOR_EXECUTED',
                    qualification='CHECKER_CONFIGURATION_REFUSAL;NOT_BEHAVIOR_FAILURE_OR_PASS')
        if operation['capability']=='artifact.analyze' and result.get('status')!='OBSERVED':
            run['analysis_capture']=deepcopy(result)
        if operation['capability']=='analysis.validate' and result.get('status')!='PASS':
            run['analysis_validation_refusal']=deepcopy(result)
        if (operation['capability']=='goal.inspect' and result.get('status')=='MODEL_ASSESSMENT_RETAINED'
                and run.get('planning_review_policy')==PLAN_REVIEW_POLICY
                and operation['arguments'].get('plan_digest')==run['goal_agenda']['plan_digest']):
            # Completing the bounded control prerequisite is distinct from
            # acquiring evidence. Ordinary settlement stays INFER; every
            # global model-call/step/time budget remains unchanged.
            from .problem_control_progress import assessment as assessment_progress
            from .problem_prompt_view import plan_material_basis
            run['model_plan_reviews'][run['goal_agenda']['plan_digest']]['material_input_digest'] = plan_material_basis(run)
            from .problem_plan_acquisition import basis as acquisition_basis
            run['model_plan_reviews'][run['goal_agenda']['plan_digest']]['repair_acquisition_basis'] = acquisition_basis(run)
            from .problem_plan_review import execution_obstacles
            obstacles=execution_obstacles(run)
            run['model_plan_reviews'][run['goal_agenda']['plan_digest']]['execution_obstacles_digest']=digest(obstacles)
            result['control_progress_applied']=assessment_progress(run,operation['arguments']['plan_digest'],obstacles)
            if result['control_progress_applied']:run['stalls']=0
        if operation['capability']=='goal.revise':
            from .problem_control_progress import revision as revision_progress
            result['control_progress_applied']=revision_progress(run,result)
            if result['control_progress_applied']:run['stalls']=0
        from .problem_check_configuration import recovery_progress
        if result.get('configuration_error') is True:
            result['control_recovery_applied']=recovery_progress(run,operation,result)
        row = kernel.settle(run, operation['id'], result, observer='deterministic:' + operation['capability'],
            epistemic_class='INFER' if operation['capability'] in {'goal.plan','goal.revise','goal.inspect'} else 'OBS')
        if (operation['capability']=='source.check' and operation['arguments'].get('obligation_ids')
                and not result.get('configuration_error')):
            try:
                bound=problem_agenda.record_behavior(run,operation['arguments']['obligation_ids'],row['id'])
                self._event(run,'EVIDENCE','Odczyt testera powiązano z obowiązkami rezultatu',
                    observation_ref=row['id'],observed_status=bound['observed_status'])
            except (ValueError,KeyError,TypeError) as exc:
                kernel.observe(run,{'capability':'goal.evidence','arguments':{'observation_id':row['id']}},
                    {'status':'FAILED','reason':str(exc),'next':'SELECT_A_REAL_CURRENT_BEHAVIORAL_CHECK_FOR_THE_DECLARED_OBLIGATIONS'},
                    observer='deterministic:goal_evidence_binding')
        if result.get('status') == 'RESULT_READY':
            run.update(state='FINISHING', result=deepcopy(result), goal_verified=result['goal_verified'])
            self._complete(run)
        elif result.get('status') == 'DEFERRED': kernel.defer(run, result['reason'], result['missing'])
        self._submit_ready_results(run)
        self._known_stall_handoff(run)
        self._event(run, 'OPERATION', operation['role'] + ' · ' + operation['capability'],
                    status=result.get('status'), observation_ref=row['id'],
                    reason=result.get('reason'), error_type=result.get('error_type'))
        return self.view(self._save(run))

    def _submit_ready_results(self, run):
        """A complete declared bundle enters review without inventing work.

        The anchor is a compatibility address, never the whole result set.
        Every sibling's evidence and blockers must be current. The existing
        reviewer still receives all candidates and the complete operator goal;
        no model assessment, acceptance or source effect is manufactured here.
        """
        if run.get('pending') is not None or run['state'] in kernel.TERMINAL or not problem_agenda.enabled(run):
            return None
        outcome=problem_agenda.closure(run)
        identifiers=list(dict.fromkeys(row.get('artifact_id') for row in outcome['obligations']
            if row['kind']=='IMPLEMENTATION'))
        if not outcome['ready'] or not identifiers or any(key not in run['artifacts'] or
                kernel.blocking_evidence(run,key) for key in identifiers):return None
        sources=[key for key in identifiers if run['artifacts'][key]['kind']=='SOURCE_CHANGES']
        data=[key for key in identifiers if run['artifacts'][key]['kind']!='SOURCE_CHANGES']
        key=(sources[0] if run['publish_sources'] and sources else (data or sources)[0])
        if run['artifacts'][key]['kind']=='SOURCE_CHANGES':
            self._submit_worker_candidate(run,key)
        else:
            signature=digest({'artifacts':{identifier:digest(run['artifacts'][identifier]) for identifier in identifiers},
                'agenda':run['goal_agenda']['plan_digest'],'evidence':kernel.evidence_digest(run),
                'provider_observations':run.get('known_provider_refusals',{})})
            submitted=run.setdefault('submitted_data_bundles',[])
            if signature in submitted:return None
            operation=kernel.submit_candidate(run,key,source_only=False)
            if operation:submitted.append(signature)
        if run.get('pending'):
            self._event(run,'SUBMISSION','Wymagane obserwacje kompletne · ocena zestawu wyników',
                artifact_id=key,output_artifact_ids=identifiers)
        return run.get('pending')

    def _prepare_data_review(self,run,operation):
        """A model-derived DATA plan cannot close its own semantic scope.

        This separate critique is INFER, not behavioral proof. Every existing
        declared/frozen evidence gate remains in front of and after it.
        """
        key=operation['arguments']['artifact_id']
        binding={'artifact_id':key,'artifacts_digest':digest(run['artifacts']),
            'agenda_digest':digest(run.get('goal_agenda')),'goal_digest':digest(run['goal']),
            'criteria_digest':digest(run['criteria']),'authority_effect':'NONE'}
        policy=run.get('review_provider','AUTO')
        reviewer=policy if policy!='AUTO' else operation['arguments'].get('review_provider') or self._review_location(run)
        handoff=policy=='AUTO' and 'review_provider' not in operation['arguments']
        data={'goal':run['goal'],'frozen_criteria':deepcopy(run['criteria']),
            'goal_agenda':compact_agenda(run,transport_minimum=True),
            'candidates':{identifier:problem_context.window(value,problem_context.child('/artifacts',identifier),2400)
                for identifier,value in run['artifacts'].items()},
            'observed_checks':[problem_context.observation(row,1000) for row in run['observations']
                if row['operation']['capability'] in PURE|{'evidence.check','source.check'}
                and row['epistemic_class'] in {'OBS','ANCH'}][-4:],
            'input_context':problem_reconnaissance.planning_projection(run,{})['input_context'],
            'qualification':'MODEL_DERIVED_PLAN_IS_NOT_THE_OPERATOR_GOAL;NO_PROOF_FROM_REPRESENTATION'}
        if run.get('delivery_mode')=='ANALYSIS':
            from .problem_analysis import critique_packet
            data=critique_packet(self,run)
        instruction=('Review the actual FULL operator PRIMARY_GOAL against these retained candidates and observations. '
            'COGNITIVE_TASK and the output JSON format are this role protocol, never the operator result. '
            'The derived plan and its checks can be WRONG about what the operator asked for. '
            'A data object describing code or a future plan does not create or change requested files. '
            'A check of JSON kind, format, labels or self-declared success does not prove requested behavior. '
            'Assess the original requested result independently of these model-derived checks. '
            'Return only JSON {verdict:APPROVE|REJECT|NEEDS_EVIDENCE,summary:string,findings:[string],'
            'blocking_issues:[string],unverified:[string]}. APPROVE only if the actual full goal is satisfied '
            'and both blocking_issues/unverified are empty. Never supply proof or write authority.')
        if run.get('delivery_mode')=='ANALYSIS':
            instruction+=' This is a READ-ONLY analytical report, not a request to implement code. Judge usefulness and evidence-qualified roles for the actual artifact. Coverage gaps must be stated; static references are not execution and a model interpretation is not source truth.'
        call=self._new_call(run,purpose='REVIEW',provider=reviewer,role='Krytyk wyniku i celu',
            instruction=instruction,data=data,max_tokens=2048,allow_input_handoff=handoff)
        if call is None:return self.view(self._save(run))
        if call.get('admission_failure'):
            kernel.settle(run,operation['id'],call['admission_failure'],observer='deterministic:data_review_preflight')
        else:call['data_review_binding']=binding
        return self.view(self._save(run))

    def _accept_data_review(self,run,value,call):
        binding=call['data_review_binding'];key=binding['artifact_id']
        current={'artifact_id':key,'artifacts_digest':digest(run['artifacts']),
            'agenda_digest':digest(run.get('goal_agenda')),'goal_digest':digest(run['goal']),
            'criteria_digest':digest(run['criteria']),'authority_effect':'NONE'}
        if current!=binding:
            kernel.settle(run,run['pending']['id'],{'status':'STALE_CANDIDATE','reason':'PROBLEM_DATA_REVIEW_INPUT_CHANGED'},
                observer='deterministic:data_review_currentness');return
        try:review=problem_review.decode(value['answer'])
        except (ValueError,KeyError,TypeError) as exc:
            kernel.settle(run,run['pending']['id'],{'status':'REVIEW_FORMAT_REJECTED','reason':str(exc)},
                observer='deterministic:data_review_contract');return
        run['last_review']={'call_id':call['id'],'provider':call['provider'],'value':review,
            'candidate_digest':digest(run['artifacts'][key]),
            'qualification':'SEPARATE_COGNITIVE_GOAL_CRITIQUE;SHARED_ANCESTRY;NOT_BEHAVIORAL_PROOF'}
        if review['verdict']!='APPROVE' or review['blocking_issues'] or review['unverified']:
            kernel.settle(run,run['pending']['id'],{'status':'REVIEW_REQUIRES_WORK',**review},
                observer='model:'+call['provider'],epistemic_class='INFER',ancestry=[call['id']])
            self._event(run,'COUNTEREXAMPLE','Krytyk odrzucił wynik względem pierwotnego celu',verdict=review['verdict']);return
        outcome=problem_agenda.closure(run)
        if (outcome['enabled'] and not outcome['ready'] or
                any(c['status']!='PASS' for c in kernel.criteria_status(run)) or kernel.blocking_evidence(run,key)):
            kernel.settle(run,run['pending']['id'],{'status':'NEEDS_EVIDENCE','reason':'PROBLEM_DATA_REVIEW_EVIDENCE_CHANGED'},
                observer='deterministic:data_review_acceptance');return
        result=self.tools.run(run,{'capability':'problem.finish','arguments':run['pending']['arguments']})
        kernel.settle(run,run['pending']['id'],{'status':'REVIEWED_RESULT','review':run['last_review']},
            observer='model:'+call['provider'],epistemic_class='INFER',ancestry=[call['id']])
        run.update(state='FINISHING',result=result,goal_verified=result['goal_verified'])
        self._complete(run)

    def _prepare_review(self, run, operation):
        outcome=problem_agenda.closure(run)
        if outcome['enabled'] and not outcome['ready']:
            kernel.settle(run,operation['id'],{'status':'NEEDS_EVIDENCE','reason':outcome['status'],
                'goal_agenda':agenda_projection(run)},observer='deterministic:goal_acceptance_gate')
            return self.view(self._save(run))
        key = operation['arguments']['artifact_id']
        checked = self.tools.run(run, {'capability': 'source.check', 'arguments': {'artifact_id': key}})
        if checked['status'] != 'PASS':
            kernel.settle(run, operation['id'], checked, observer='deterministic:source.check')
            return self.view(self._save(run))
        from .problem_verifiers import automatic_candidates, regression
        automatic = []
        for provider in automatic_candidates(run):
            # Dependency reads are selected by the existing registered owner,
            # inside the component scope; models cannot inject test code here.
            for selected in provider['paths']:
                if selected not in run['source_pins']:
                    read={'capability':'source.read','arguments':{'path':selected,'start_line':1,'end_line':1}}
                    observed=self.tools.run(run,read)
                    kernel.observe(run,read,observed,observer='deterministic:checker_input_capture')
            self._event(run,'VERIFY','Sprawdzenie regresji komponentu · '+provider['id'])
            self._save(run)
            result = regression(run,self.o.source,checked['changes'],provider['id'])
            result.update(artifact_id=key,artifact_digest=digest(run['artifacts'][key]))
            observed = kernel.observe(run,{'capability':'source.regression','arguments':{'artifact_id':key,'provider':provider['id']}},
                result,observer='deterministic:registered_regression')
            automatic.append({'status':result['status'],'provider':provider['id'],
                'regressions':deepcopy(result['regressions']),
                'baseline_status':result['baseline'].get('status'),'candidate_status':result['candidate'].get('status'),
                'read':'/observations/'+observed['id']+'/result','qualification':result['qualification']})
            if result['status']=='FAIL':
                kernel.settle(run,operation['id'],{'status':'FAIL','reason':'REGISTERED_REGRESSION_FAILED',
                    'artifact_id':key,'artifact_digest':result['artifact_digest'],
                    'regressions':deepcopy(result['regressions']),'read':automatic[-1]['read']},
                    observer='deterministic:regression_gate')
                self._event(run,'COUNTEREXAMPLE','Tester komponentu wykrył regresję; szkic wraca do poprawy',
                    provider=provider['id'],cases=[c['case'] for c in result['regressions']])
                return self.view(self._save(run))
        run['semantic_cloud']=semantic_projection(run)
        diffs = []
        for change in checked['changes']:
            before = self.o.source.read(change['path'])['text'] if change['expected_sha256'] else ''
            diffs.append({'path': change['path'], 'before_sha256': change['expected_sha256'],
                'after_sha256': change['after_sha256'], 'diff': '\n'.join(difflib.unified_diff(before.splitlines(),
                    change['content'].splitlines(), fromfile=change['path'], tofile=change['path'], n=6, lineterm=''))})
        run['publication_candidate'] = {'artifact_id': key, 'artifact_digest': digest(run['artifacts'][key]),
            'checks': checked, 'diffs': diffs}
        if run.get('version_control') == 'GIT_REVIEW_V1' and checked['changes']:
            from .development_git import DevelopmentGit
            run['git_review'] = DevelopmentGit(self.o).stage(run, checked)
            self._event(run, 'GIT', 'Zapisano gałąź propozycji i lokalny przegląd zmian', review_id=run['git_review']['id'])
            self._save(run)
        behavior_rows = [row for row in run['observations']
            if row['operation']['capability'] == 'source.check' and row['epistemic_class'] in {'OBS', 'ANCH'}
            and row.get('observer','').startswith('deterministic:')
            and kernel.observation_current(run,row) and row.get('fact_digest')==kernel.observation_fact_digest(row)
            and row['result'].get('artifact_digest') == digest(run['artifacts'][key])
            and row['result'].get('behavior', {}).get('status') in {'PASS', 'FAIL'}]
        # Receipt interpretation belongs to its registered owner. The critic
        # needs the exact cases, assertions and scenario, not duplicate file
        # contents, fixed contract prose and process logs around every case.
        behavior=[]
        for row in behavior_rows:
            observed=row['result'];proof=observed['behavior']
            behavior.append({**{k:deepcopy(observed[k]) for k in ('status','artifact_id','artifact_digest')},
                'behavior':{k:deepcopy(proof[k]) for k in ('status','policy','provider','cases','specification',
                    'candidate_digest','source_pins_digest','scenario_digest','provider_digest','request_digest','qualification') if k in proof},
                'full_receipt_read':'/observations/'+row['id']+'/result'})
        policy = run.get('review_provider', 'AUTO')
        reviewer = policy if policy != 'AUTO' else operation['arguments'].get('review_provider') or ('SAAS' if run.get('reasoning_provider', run['coordinator']) == 'LOCAL' else 'LOCAL')
        can_handoff = policy == 'AUTO' and 'review_provider' not in operation['arguments']
        if can_handoff and reviewer in run.get('known_provider_refusals', {}):
            reviewer = 'LOCAL' if reviewer == 'SAAS' else 'SAAS'
        review_context=problem_context.input_view(run)
        review_context['operator_context']=deepcopy(run['context'].get('operator_context',{}))
        data = {'goal': run['goal'], 'candidate_digest': run['publication_candidate']['artifact_digest'],
                  'goal_agenda':agenda_projection(run),
                  'diffs': diffs, 'checks': [{k: c[k] for k in ('path', 'checker', 'operation')} for c in checked['changes']],
                  'behavior': (behavior or [checked['behavior']]) + automatic, 'criteria_status': kernel.criteria_status(run),
                  'input_context': review_context,
                  'source_context': [problem_context.observation(row, 2500) for row in [o for o in run['observations']
                      if o['operation']['capability'] == 'source.read' and o['epistemic_class'] in {'OBS', 'ANCH'}
                      and o.get('observer','').startswith('deterministic:')
                      and kernel.observation_current(run,o) and o.get('fact_digest')==kernel.observation_fact_digest(o)
                      and o['result'].get('sha256') is not None
                      and run['source_pins'].get(o['result'].get('path')) == o['result']['sha256']][-3:]]}
        # The verifier rechecks actual presence as well as hashes. A null pin
        # alone looked like an unverified assertion to the final critic,
        # which then requested publication before its pre-publication review.
        # Deliver the owner's current observation explicitly; publication
        # still revalidates it and reconciles its own readback afterwards.
        from .problem_verifiers import source_run
        basis = source_run(run, self.o.source, checked['changes'])
        data['source_basis'] = problem_review.source_basis(basis)
        data['evaluation_phase'] = problem_review.EVALUATION_PHASE
        resolutions=problem_agenda.historical_failure_resolutions(run,key)
        if resolutions:
            # Preserve the failed receipt itself above. The critic also needs
            # the explicit model correction and exact new checker generation,
            # rather than inferring that a later PASS erased a counterexample.
            data['historical_model_test_resolutions']=deepcopy(resolutions)
            for resolution in data['historical_model_test_resolutions']:
                for revision in resolution['revision_records']:
                    revision['reason']=problem_context.window(revision['reason'],revision['history_read']+'/reason',600)
        review_instruction=problem_review.SAAS_INSTRUCTION if reviewer=='SAAS' else problem_review.INSTRUCTION
        if resolutions:
            review_instruction+=(' Historical model-test resolutions retain old FAIL receipts. Independently assess the explicit revision reason, '
                'old/new checker scope and full goal; a generation change grants neither acceptance nor write authority.')
        if reviewer == 'SAAS':
            # Render the real Hub envelope before admission. A minified line
            # need not be copied twice as a unified diff and source context.
            # Keep every changed character and every bound acceptance result.
            call_id = 'tiger-' + digest([run['id'], run['source_root_binding'], run['request_digest'], len(run['calls']) + 1, 'REVIEW'])[:40]
            prompt, contract = cognitive_prompt(review_instruction, data, mission_id=run['program']['mission_id'],
                call_id=call_id, provider=reviewer, recipient_kind='LOGICAL_DRONE', recipient_id='role:' + digest('Krytyk kandydata')[:24],operator_goal=run['goal'])
            preview = saas_preflight(run, {'id': call_id, 'purpose': 'REVIEW', 'role': 'Krytyk kandydata',
                'prompt': prompt, 'context_digest': digest({'data': data, 'contract': contract})})
            if len(prompt) > 8000 or preview['characters'] > preview['limit']:
                compact = {k: deepcopy(data[k]) for k in ('goal', 'candidate_digest', 'checks', 'behavior', 'criteria_status','goal_agenda','source_basis','evaluation_phase')}
                if resolutions:compact['historical_model_test_resolutions']=deepcopy(data['historical_model_test_resolutions'])
                compact['candidate_changes'] = []
                for change in checked['changes']:
                    before = self.o.source.read(change['path'])['text'] if change['expected_sha256'] else ''
                    delta={'path': change['path'], 'before_sha256': change['expected_sha256'],
                        'after_sha256': change['after_sha256'], 'edits': problem_workspace.deltas(before, change['content'])}
                    whole={k:deepcopy(delta[k]) for k in ('path','before_sha256','after_sha256')}
                    whole.update(before=before,after=change['content'])
                    compact['candidate_changes'].append(whole if len(canonical(whole))<len(canonical(delta)) else delta)
                compact['source_context'] = [problem_context.observation(row, 700) for row in [o for o in run['observations']
                    if o['operation']['capability'] == 'source.read' and o.get('epistemic_class') in {'OBS','ANCH'}
                    and o.get('observer','').startswith('deterministic:')
                    and kernel.observation_current(run,o) and o.get('fact_digest')==kernel.observation_fact_digest(o)
                    and o['result'].get('sha256') is not None
                    and run['source_pins'].get(o['result'].get('path')) == o['result']['sha256']][-3:]]
                compact['input_context'] = deepcopy(review_context)
                compact['projection'] = {'policy': 'LOSSLESS_CODE_DELTAS;BOUNDED_UNCHANGED_CONTEXT;NO_GOAL_OR_CHECK_TRUNCATION',
                    'full_view_digest': digest(data), 'candidate_read': problem_context.child('/artifacts', key)}
                run['review_input_projection'] = {'full_view_digest': digest(data), 'projection_digest': digest(compact)}
                data = compact
        call = self._new_call(run, purpose='REVIEW', provider=reviewer, role='Krytyk kandydata', max_tokens=2048, allow_input_handoff=can_handoff,
            instruction=review_instruction, data=data)
        if call is None: return self.view(self._save(run))
        if call.get('admission_failure'):
            kernel.settle(run, operation['id'], call['admission_failure'], observer='deterministic:review_input_preflight')
            # An explicit reviewer cannot receive this literal packet. Code
            # edits cannot repair a transport refusal. Preserve the candidate
            # and the observed refusal instead of dispatching more workers.
            kernel.defer(run,'FINAL_REVIEW_INPUT_BUDGET',call['admission_failure'])
            return self.view(self._save(run))
        self._save(run)
        # Dispatch occurs at the next owner tick, using the durable exact call.
        return self.view(self._load(run['id']))

    def _accept_review(self, run, value, call):
        try:
            review = problem_review.decode(value['answer'])
        except problem_review.AmbiguousReview as exc:
            candidate = run['publication_candidate']['artifact_digest']
            attempts = run.setdefault('review_resolution_attempts', {})
            if attempts.get(candidate, 0) >= 1:
                kernel.settle(run, run['pending']['id'], {'status': 'REVIEW_FORMAT_REJECTED', 'reason': str(exc)},
                              observer='deterministic:review_contract'); return
            attempts[candidate] = attempts.get(candidate, 0) + 1
            run['semantic_cloud'] = semantic_projection(run)
            next_call = self._new_call(run, purpose='REVIEW_CLARIFICATION', provider=call['provider'],
                role='Doprecyzowanie recenzji', instruction=problem_review.INSTRUCTION +
                    ' DATA.previous_review to Twoja zachowana recenzja. Sklasyfikuj jej uwagi; nie żądaj ponownie tych samych źródeł.',
                data={'goal': run['goal'], 'candidate_digest': candidate, 'previous_review': value['answer'],
                    'ambiguity': str(exc)}, max_tokens=2048, allow_input_handoff=run.get('review_provider', 'AUTO') == 'AUTO'
                        and 'review_provider' not in run['pending']['arguments'])
            if next_call is None or next_call.get('admission_failure'):
                if run['pending']:
                    kernel.settle(run, run['pending']['id'], {'status': 'REVIEW_FORMAT_REJECTED', 'reason': str(exc)},
                                  observer='deterministic:review_contract')
            return
        except (ValueError, KeyError, TypeError) as exc:
            kernel.settle(run, run['pending']['id'], {'status': 'REVIEW_FORMAT_REJECTED', 'reason': str(exc)},
                          observer='deterministic:review_contract'); return
        if run.get('source_workflow') is not None:
            run['source_workflow']['attempts_since_direction'] = 0
        run['last_review'] = {'call_id': call['id'], 'provider': call['provider'], 'value': review,
                              'candidate_digest': run['publication_candidate']['artifact_digest'],
                              'qualification': 'SEPARATE_COGNITIVE_CRITIQUE;SHARED_SOURCE_ANCESTRY;NOT_BEHAVIORAL_PROOF'}
        if review['verdict'] != 'APPROVE' or review['blocking_issues'] or review['unverified']:
            kernel.settle(run, run['pending']['id'], {'status': 'REVIEW_REQUIRES_WORK', **review},
                          observer='model:' + call['provider'], epistemic_class='INFER', ancestry=[run['context_digest']])
            self._event(run, 'COUNTEREXAMPLE', 'Uwagi krytyka wróciły do pętli problemu', verdict=review['verdict'])
            return
        artifact_id = run['publication_candidate']['artifact_id']
        outcome=problem_agenda.closure(run)
        if outcome['enabled'] and not outcome['ready']:
            kernel.settle(run,run['pending']['id'],{'status':'NEEDS_EVIDENCE','reason':outcome['status']},
                          observer='deterministic:goal_acceptance_gate')
            return
        if digest(run['artifacts'][artifact_id]) != run['publication_candidate']['artifact_digest']:
            raise ConflictError('PROBLEM_REVIEWED_CANDIDATE_CHANGED')
        # Source bytes may change while a remote reviewer is answering. Keep
        # this known conflict inside the live agenda, before closing its phase.
        try:
            from .problem_verifiers import source_run
            source_run(run,self.o.source)
            current = self.tools.run(run, {'capability': 'source.check', 'arguments': {'artifact_id': artifact_id}})
            if current != run['publication_candidate']['checks']:
                raise ConflictError('PROBLEM_REVIEW_SOURCE_CHECKS_CHANGED')
        except Exception as exc:
            kernel.settle(run, run['pending']['id'], {'status': 'STALE_CANDIDATE', 'reason': str(exc),
                'next': 'READ_REFRESHED_INPUT_AND_BUILD_A_NEW_CANDIDATE'}, observer='deterministic:review_currentness')
            return
        result = self.tools.run(run, {'capability': 'problem.finish', 'arguments': run['pending']['arguments']})
        kernel.settle(run, run['pending']['id'], {'status': 'REVIEWED_RESULT', 'review': run['last_review']},
                      observer='model:' + call['provider'], epistemic_class='INFER', ancestry=[run['context_digest']])
        run.update(state='FINISHING', result=result, goal_verified=result['goal_verified'])
        self._complete(run)

    def _complete(self, run):
        outcome=problem_agenda.closure(run)
        if outcome['enabled'] and not outcome['ready']:
            raise ConflictError('PROBLEM_DECLARED_OUTCOME_NOT_OBSERVED')
        run['declared_outcome_verified']=bool(outcome['enabled'] and outcome['ready'])
        run['result']['declared_outcome_verified']=run['declared_outcome_verified']
        identifiers=list(dict.fromkeys(row.get('artifact_id') for row in outcome['obligations']
            if row['kind']=='IMPLEMENTATION')) if outcome['enabled'] else [run['result']['artifact_id']]
        run['result']['output_artifacts']=[{'artifact_id':key,'kind':run['artifacts'][key]['kind'],
            'artifact_digest':digest(run['artifacts'][key])} for key in identifiers if key in run['artifacts']]
        run['result']['verification_scope']=('OBSERVED_DECLARED_OBLIGATIONS;FROZEN_OPERATOR_CRITERIA_SEPARATE'
            if run['declared_outcome_verified'] else 'LEGACY_PROPOSAL;GOAL_PROOF_SEPARATE')
        for marker in ('defer', 'reason', 'blockage'): run.pop(marker, None)
        self._save(run)  # result and finalization intent survive phase commits
        self.mission.reconcile_phase(run['id'], 'TIGER_SOLVE', self.o._passed({
            'result': deepcopy(run['result']), 'observations_digest': digest(run['observations'])}), 1)
        self.mission.run_phase(run['id'], 'VERIFY_RESULT', lambda: self.o._passed({
            'artifact_digest': run['result']['artifact_digest'], 'criteria_status': kernel.criteria_status(run),
            'goal_verified': run['goal_verified'],'declared_outcome_verified':run['declared_outcome_verified'],
            'goal_agenda':outcome}), 1)
        def publish():
            if run.get('delivery_mode')=='ANALYSIS':
                from .problem_analysis import publish as publish_analysis
                return self.o._passed(publish_analysis(self,run))
            if (run.get('publication_candidate') and run.get('last_review', {}).get('value', {}).get('verdict') == 'APPROVE'
                    and run['last_review'].get('candidate_digest')==run['publication_candidate']['artifact_digest']):
                return self._publication_phase(run)
            return self.o._passed({'artifact_id': run['result']['artifact_id'],
                                   'artifact_digest': run['result']['artifact_digest'], 'source_effect': 'NONE'})
        result = self.mission.run_phase(run['id'], 'PUBLISH_RESULT', publish, 1)
        if result['state'] != 'PASS':
            return
        run['publication'] = deepcopy(result['result'])
        run['state'] = 'RESULT_READY'
        for marker in ('defer', 'reason', 'blockage'): run.pop(marker, None)
        run['nodes']['root']['state'] = 'VERIFIED' if run['goal_verified'] else 'RESULT_RETAINED'
        if run.get('declared_outcome_verified') and not run['goal_verified']:
            run['nodes']['root']['state']='OBSERVED_DECLARED_RESULT'

    def _reconcile_publication(self, run):
        """Read exact existing effects only; never repeat a source callback."""
        snapshot = self.mission.snapshot(run['id'])
        phases = {p['phase_id']: p.get('result') for p in snapshot['phases']}
        done = phases.get('PUBLISH_RESULT')
        if done and done.get('state') == 'PASS':
            run['publication'] = deepcopy(done['result']); run['source_effect'] = done['result'].get('source_effect', 'NONE')
            if run.get('delivery_mode')=='ANALYSIS' and done['result'].get('record'):
                run['analysis_report']=deepcopy(done['result']['record'])
                run.setdefault('result',{})['analysis_report']=deepcopy(done['result']['record'])
                run['analysis_stage']='RETAINED'
            if run['state'] in {'CANCELLED','TIMED_OUT'} or time.time()>run['deadline_unix']:
                # A completed effect remains observable after cancellation or
                # expiry, but readback cannot reactivate its retired program.
                if run['state']!='CANCELLED':run['state']='TIMED_OUT'
                run['publication']['terminal_reconciliation']={
                    'state':run['state'],'qualification':'RETAINED_PHASE_RESULT;NO_REPLAY;TERMINAL_PROGRAM_NOT_REACTIVATED'}
            else:run['state'] = 'RESULT_READY'
        else:
            plans = run.get('source_publication_plans') or []
            readbacks = [self.o.source.execution_readback(p['plan_id'], p['plan_digest']) for p in plans]
            run['publication_readback'] = readbacks
            complete = bool(readbacks) and all(r['current_matches_after'] and any(
                receipt['kind'] == 'EXECUTE' and receipt['status'] == 'APPLIED' and
                (not receipt.get('meta_sbom_digest') or receipt.get('meta_readback') == 'CONFIRMED') for receipt in r['receipts'])
                and not any(receipt['kind'] == 'RESTORE' for receipt in r['receipts']) for r in readbacks)
            if complete and run.get('version_control') == 'GIT_REVIEW_V1':
                from .development_git import DevelopmentGit
                value = DevelopmentGit(self.o).reconcile(run['git_review']['id']) if run.get('git_review') else {}
                complete = value.get('state') == 'MERGED'
                if complete: run['git_review'] = value
            if complete:
                value = {'source_effect': 'APPLIED_AND_READBACK_RECONCILED', 'readbacks': readbacks,
                         'goal_verified': run['goal_verified'], 'qualification': 'EXACT_PLAN_RECEIPTS_AND_CURRENT_POSTIMAGES;NO_REPLAY'}
                if time.time() <= run['deadline_unix'] and run['state'] not in {'TIMED_OUT', 'CANCELLED'}:
                    self.mission.reconcile_phase(run['id'], 'PUBLISH_RESULT', self.o._passed(value, source_owner_readback=True), 1)
                    run['state'] = 'RESULT_READY'
                elif run['state'] != 'CANCELLED':
                    run['state'] = 'TIMED_OUT'
                    value['qualification'] += ';EXPIRED_PROGRAM_NOT_REACTIVATED'
                run.update(publication=value, source_effect=value['source_effect'])
            elif run['state'] in {'CANCELLED', 'TIMED_OUT'} or time.time() > run['deadline_unix']:
                if run['state'] != 'CANCELLED': run['state'] = 'TIMED_OUT'
            elif (readbacks and all(r['current_matches_before'] and not r['runs'] and not r['receipts'] for r in readbacks)
                  and any(p.get('meta_sbom', {}).get('protected') for p in plans)
                  and run['state'] not in {'CANCELLED', 'TIMED_OUT'} and time.time() <= run['deadline_unix']):
                # A crash between durable owner plans and the phase checkpoint started no effect.
                decisions = self.o.source.publication_preflight(plans)
                waiting = self._wait_publication(run, decisions)
                self.mission.reconcile_phase(run['id'], 'PUBLISH_RESULT', waiting, 1)
            elif run.get('source_effect') == 'COMPENSATED' and all(r['current_matches_before'] for r in readbacks):
                kernel.defer(run, 'PUBLICATION_COMPENSATED', {'readbacks': readbacks, 'result_retained': True})
            else:
                run.update(state='OUTCOME_UNKNOWN', reason='PUBLICATION_EXACT_READBACK_INCOMPLETE_NO_REPLAY')
        if run['state'] == 'RESULT_READY':
            run.pop('source_publication_wait', None)
            run['nodes']['root']['state'] = ('VERIFIED' if run['goal_verified'] else
                'OBSERVED_DECLARED_RESULT' if run.get('declared_outcome_verified') else 'RESULT_RETAINED')
            for marker in ('defer', 'reason', 'blockage'): run.pop(marker, None)
        self._event(run, 'READBACK', 'Odczytano stan publikacji bez ponawiania zapisu', state=run['state'])
        return self._save(run)

    def _wait_publication(self, run, decisions):
        wait = {'reason': 'META_SBOM_OPERATOR_REVIEW', 'plans': decisions,
                'candidate_digest': run['publication_candidate']['artifact_digest']}
        run.update(state='WAITING_META_SBOM', reason=wait['reason'], source_publication_wait=wait)
        run['source_effect'] = 'PARTIALLY_APPLIED' if run.get('source_publication_receipts') else 'NONE'
        self._save(run)
        return {'state': 'WAITING', 'reason': wait['reason'], 'evidence': {'complete': False},
                'result': {'source_effect': run['source_effect'], 'operator_review': wait}}

    def _publication_phase(self, run):
        result = self._publish_sources(run)
        if result.get('state') == 'WAITING':
            return result
        return self.o._passed(result, source_owner_readback=True)

    def resume_publication(self, body):
        if type(body) is not dict or set(body) != {'id', 'expected_digest'}:
            raise ValueError('PROBLEM_RESUME_PUBLICATION_FIELDS')
        with self.o.lock:
            record = self._load(body['id'])
            run = deepcopy(record['payload'])
            if record['digest'] != body['expected_digest'] or run['state'] != 'WAITING_META_SBOM':
                raise ConflictError('PROBLEM_PUBLICATION_WAIT_CHANGED')
            if time.time() > run['deadline_unix']:
                run.update(state='TIMED_OUT', reason='PROBLEM_GLOBAL_TIME_BUDGET_EXHAUSTED')
                return self.view(self._save(run))
            phase = next(p for p in self.mission.snapshot(run['id'])['phases'] if p['phase_id'] == 'PUBLISH_RESULT')
            if phase.get('result') is None:
                # A process can die after saving the policy wait but before the mission
                # journal commits WAITING. Only reconcile the existing attempt.
                retained = {r['plan_id']: r for r in run.get('source_publication_receipts', [])}
                plans = run.get('source_publication_plans') or []
                if not plans or run['source_publication_wait']['candidate_digest'] != run['publication_candidate']['artifact_digest']:
                    raise ConflictError('PROBLEM_PUBLICATION_WAIT_BINDING_CHANGED')
                for ref in plans:
                    observed = self.o.source.execution_readback(ref['plan_id'], ref['plan_digest'])
                    receipt = retained.get(ref['plan_id'])
                    if receipt is None:
                        exact = observed['current_matches_before'] and not observed['runs'] and not observed['receipts']
                    else:
                        exact = (observed['current_matches_after'] and observed['receipts'] == [receipt]
                                 and len(observed['runs']) == 1 and observed['runs'][0]['status'] == 'APPLIED'
                                 and (not receipt.get('meta_sbom_digest') or receipt.get('meta_readback') == 'CONFIRMED'))
                    if not exact:
                        raise ConflictError('PROBLEM_PUBLICATION_WAIT_OUTCOME_REQUIRES_RECONCILIATION')
                self.mission.reconcile_phase(run['id'], 'PUBLISH_RESULT', {
                    'state': 'WAITING', 'reason': 'META_SBOM_OPERATOR_REVIEW', 'evidence': {'complete': False},
                    'result': {'source_effect': run['source_effect'], 'operator_review': run['source_publication_wait']}}, 1)
            self.mission.guard_continuation(run['id'], 'PUBLISH_RESULT')
            outcome = self._publication_phase(run)
            if outcome['state'] == 'PASS':
                self.mission.reconcile_phase(run['id'], 'PUBLISH_RESULT', outcome, 1)
                run.pop('source_publication_wait', None)
                return self.view(self._reconcile_publication(run))
            return self.view(self._load(run['id']))

    def _publish_sources(self, run):
        self._current(run)
        if problem_agenda.enabled(run) and not problem_agenda.closure(run)['ready']:
            raise ConflictError('PROBLEM_DECLARED_OUTCOME_NOT_OBSERVED')
        candidate = run['publication_candidate']; artifact = run['artifacts'][candidate['artifact_id']]
        if digest(artifact) != candidate['artifact_digest']: raise ConflictError('PROBLEM_PUBLICATION_CANDIDATE_CHANGED')
        if (run.get('last_review', {}).get('value', {}).get('verdict') != 'APPROVE' or
                run['last_review'].get('candidate_digest') != candidate['artifact_digest']):
            raise ConflictError('PROBLEM_PUBLICATION_REVIEW_CHANGED')
        # A later operator resume can follow an independently confirmed earlier step.
        # Source checks against old input bytes would reject those very postimages.
        retained_plans = run.get('source_publication_plans')
        if retained_plans and not run.get('source_publication_receipts'):
            # Record drift against the outstanding mandate before any higher-level checker can stop early.
            self.o.source.publication_preflight(retained_plans)
        checked = candidate['checks'] if run.get('source_publication_receipts') else self.tools.run(
            run, {'capability': 'source.check', 'arguments': {'artifact_id': candidate['artifact_id']}})
        if checked != candidate['checks']: raise ConflictError('PROBLEM_PUBLICATION_SOURCE_CHECKS_CHANGED')
        if any(c['status'] != 'PASS' for c in kernel.criteria_status(run)):
            raise ConflictError('PROBLEM_OPERATOR_CRITERIA_NOT_SATISFIED')
        if not checked['changes']:
            # Verification of an already satisfied goal is a real result with
            # zero source effect. Do not mint empty apply plans or receipts.
            readback=[]
            for selected,pin in checked.get('baseline_pins',{}).items():
                actual=self.o.source.read(selected)
                if actual['sha256']!=pin:raise ConflictError('PROBLEM_BASELINE_SNAPSHOT_STALE')
                readback.append({'path':selected,'sha256':pin})
            if not readback:raise ConflictError('PROBLEM_BASELINE_SNAPSHOT_MISSING')
            run['source_effect']='NONE'
            return {'source_effect':'NONE','receipts':[],'readback':readback,
                'goal_verified':run['goal_verified'],
                'qualification':'REVIEWED_EXISTING_STATE;EXACT_SOURCE_READBACK;ZERO_SOURCE_WRITES'}
        git_owner = None; git_review = None
        if run.get('version_control') == 'GIT_REVIEW_V1':
            from .development_git import DevelopmentGit
            git_owner = DevelopmentGit(self.o)
            git_review = git_owner.approve(run, checked)
            run['git_review'] = deepcopy(git_review); self._save(run)
            if not run['publish_sources']:
                return {'source_effect': 'BRANCH_RETAINED', 'git_review': deepcopy(git_review),
                    'qualification': 'APPROVED_LOCAL_REVIEW;NO_PHYSICAL_SOURCE_EFFECT'}
        # Prepare every owner plan before the first write. All pinned inputs
        # are current; files written earlier are not stale dependencies later.
        changed = {c['path'] for c in checked['changes']}
        dependencies = [{'path': p, 'sha256': pin} for p, pin in run.get('source_pins', {}).items() if p not in changed]
        plans = run.get('source_publication_plans')
        if not plans:
            origin = {'kind': 'PROBLEM_PUBLICATION', 'run_id': run['id'],
                      'mission_id': run['program']['mission_id'], 'binding_epoch': run['program']['epoch'],
                      'candidate_artifact_id': candidate['artifact_id'], 'candidate_digest': candidate['artifact_digest'],
                      'context_digest': run['context_digest']}
            for field in ('conversation_id', 'lane', 'provider_session_ref'):
                value = run.get(field) or run.get('context', {}).get(field) or run['program'].get('binding', {}).get(field)
                if isinstance(value, str) and value:
                    origin[field] = value
            plans = []
            creations = [{'path': c['path'], 'content': c['content']} for c in checked['changes'] if c['expected_sha256'] is None]
            if creations:
                plans.extend(self.o.source.plan_create_texts(creations, dependencies=dependencies, origin=origin))
            for change in checked['changes']:
                if change['expected_sha256'] is not None:
                    plans.append(self.o.source.plan('replace_text', change['path'], change['expected_sha256'],
                                                    content=change['content'], dependencies=dependencies, origin=origin))
            run['source_publication_plans'] = plans
            self._save(run)

        receipts = list(run.get('source_publication_receipts', []))
        completed = {r['plan_id'] for r in receipts}
        for receipt in receipts:
            observed = self.o.source.execution_readback(receipt['plan_id'], receipt['plan_digest'])
            if (not observed['current_matches_after'] or not any(r == receipt for r in observed['receipts'])
                    or any(r['kind'] == 'RESTORE' for r in observed['receipts'])):
                raise ConflictError('PROBLEM_PUBLICATION_PREVIOUS_RECEIPT_CHANGED')
        pending = [plan for plan in plans if plan['plan_id'] not in completed]
        decisions = self.o.source.publication_preflight(pending)
        if any(not row['allowed'] for row in decisions):
            return self._wait_publication(run, decisions)
        # After this marker a crash requires journal readback, never automatic replay.
        run.pop('source_publication_wait', None)
        run['state'] = 'FINISHING'
        self._save(run)
        try:
            for plan in pending:
                try:
                    receipt = self.o.source.execute(plan['plan_id'], plan['plan_digest'])
                except SourceMandateRequired:
                    remaining = [p for p in plans if p['plan_id'] not in {r['plan_id'] for r in receipts}]
                    return self._wait_publication(run, self.o.source.publication_preflight(remaining))
                receipts.append(receipt)
                run['source_publication_receipts'] = deepcopy(receipts)
                self._save(run)
                if receipt.get('meta_sbom_digest') and receipt.get('meta_readback') != 'CONFIRMED':
                    run.update(state='OUTCOME_UNKNOWN', reason='META_SBOM_SOURCE_READBACK_UNCONFIRMED',
                               source_effect='NEEDS_OPERATOR_READBACK')
                    self._save(run)
                    raise ConflictError('META_SBOM_SOURCE_READBACK_UNCONFIRMED')
            readback = []
            for change in checked['changes']:
                actual = self.o.source.read(change['path'])
                if actual['text'] != change['content']: raise ConflictError('PROBLEM_SOURCE_POSTIMAGE_MISMATCH')
                readback.append({'path': change['path'], 'sha256': actual['sha256']})
            run['source_effect'] = 'APPLIED_AND_READBACK_RECONCILED'
            result = {'source_effect': run['source_effect'], 'receipts': receipts, 'readback': readback,
                    'goal_verified': run['goal_verified'], 'qualification': 'REVIEWED_SOURCE_EFFECT;GOAL_PROOF_SEPARATE'}
            if git_owner is not None:
                run['git_review'] = git_owner.integrate(git_review, result)
                result['git_review'] = {k: run['git_review'][k] for k in ('id', 'state', 'branch', 'head', 'integration_commit')}
                self._event(run, 'GIT', 'Zastosowano sprawdzoną gałąź w źródłach; historia Git zachowana', review_id=git_review['id'])
                self._save(run)
            return result
        except BaseException:
            if run.get('source_effect') == 'NEEDS_OPERATOR_READBACK':
                raise
            if git_owner is not None:
                current_review = git_owner.reconcile(git_review['id'])
                if current_review.get('state') == 'MERGED':
                    run['git_review'] = current_review
                    # Git/source are committed. An interrupted projection save
                    # must be read back, never compensated as if nothing merged.
                    run['source_effect'] = 'APPLIED_AND_READBACK_RECONCILED'
                    self._save(run)
                    raise
            run['source_effect'] = 'COMPENSATION_PENDING'; self._save(run)
            restored = []
            for receipt in reversed(receipts):
                restored.append(self.o.source.restore(receipt['receipt_id'], receipt['receipt_digest']))
                run['source_compensation_receipts'] = deepcopy(restored); self._save(run)
            run['source_effect'] = 'COMPENSATED'; self._save(run)
            raise

    def readback(self, body):
        if type(body) is not dict or set(body) != {'id'}: raise ValueError('PROBLEM_READBACK_FIELDS')
        with self.o.lock:
            record = self._load(body['id']); historical = deepcopy(record['payload'])
            if historical['state'] in {'TIMED_OUT', 'CANCELLED'} and historical.get('source_publication_plans'):
                return self.view(self._reconcile_publication(historical))
            call = next((c for c in historical['calls'] if c['id'] == historical.get('active_call')), None)
            archive_only = historical['state'] in kernel.TERMINAL and call is not None
            if archive_only:
                closed = self._settle_unsent_shutdown(historical, call, call.get('last_observation'))
                if closed is True:
                    return self.view(self._save(historical))
                if closed == 'READBACK_UNAVAILABLE':
                    return self.view(record)
        if archive_only:
            # Historical observation is legal after the execution deadline.
            # It cannot reserve another action, reactivate or publish a result.
            value = getattr(self.models,'read_exact',self.models.read)(historical, deepcopy(call))
            with self.o.lock:
                current = deepcopy(self._load(body['id'])['payload'])
                stored = next(c for c in current['calls'] if c['id'] == call['id'])
                stored['last_observation'] = deepcopy(value)
                if value.get('status') not in {'IN_PROGRESS', 'OUTCOME_UNKNOWN', 'NOT_FOUND', 'ADMISSION_PENDING'}:
                    stored.update(status=value['status'], result=deepcopy(value), completed_unix=time.time(),
                        duration_seconds=round(time.time() - stored['started_unix'], 3),
                        late_result_disposition='HISTORICAL_ONLY;NO_RESERVATION_REACTIVATION_OR_EFFECT')
                    current['active_call'] = None
                self._event(current, 'READBACK', 'Zachowano odczyt historycznego wywołania bez wznowienia misji',
                            call_id=call['id'], status=value.get('status'))
                return self.view(self._save(current))
        result = self.advance(body['id'], readback_only=True,exact_response_readback=True)
        from .problem_transport_wait import active as transport_wait
        if not (transport_wait(result['run']) or {}).get('paused') and (result['run']['state'] not in kernel.TERMINAL | {'PREPARED', 'OUTCOME_UNKNOWN', 'WAITING_META_SBOM'}
                or self._automatic_readback(result['run'])): self._launch(body['id'])
        return result

    def resume_transport(self,body):
        if type(body)is not dict or set(body)!={'id','call_id','wait_token'}:
            raise ValueError('PROBLEM_TRANSPORT_RESUME_FIELDS')
        from .problem_transport_wait import active as transport_wait,enabled as transport_enabled
        with self.o.lock:
            record=self._load(body['id']);run=deepcopy(record['payload'])
            if (run['state'] in kernel.TERMINAL|{'PREPARED'} or run.get('active_call')!=body['call_id']
                    or not transport_enabled(run) or time.time()>=run['deadline_unix']):
                raise ConflictError('PROBLEM_TRANSPORT_RESUME_INACTIVE')
            wait=transport_wait(run)
            if not wait or wait.get('can_resume')is not True or wait.get('token')!=body['wait_token']:
                raise ConflictError('PROBLEM_TRANSPORT_WAIT_CHANGED_READ_AGAIN')
            self._current(run);self.mission.guard_continuation(run['id'],'TIGER_SOLVE')
            call=next(c for c in run['calls']if c['id']==body['call_id'])
            cursor=call.setdefault('transport_continuation',{})
            cursor.update(checks=cursor.get('checks',0)+1,next_check_unix=time.time()+5)
            self._event(run,'PROVIDER','Operator wznowił dopuszczenie dokładnej niewysłanej tury',call_id=call['id'])
            # Consume the displayed token before the boundary; duplicate clicks
            # cannot invoke transport twice. An uncertain exception stays readback-only.
            call['last_observation']['transport_wait']['can_resume']=False
            call['last_observation']['transport_wait']['token']=None
            cursor['uncertain']=True
            self._save(run)
            selected_call=deepcopy(call);selected_call['transport_continuation']['uncertain']=False
            try:
                value=self.models.continue_transport(run,selected_call,wait)
                cursor['uncertain']=False
            except Exception as exc:
                value={'status':'OUTCOME_UNKNOWN','reason':'PROBLEM_EXACT_TRANSPORT_CONTINUATION_READBACK_REQUIRED',
                    'observation_error_type':type(exc).__name__}
            call['last_observation']=deepcopy(value);call['status']=value.get('status','OUTCOME_UNKNOWN')
            if call['status']=='OUTCOME_UNKNOWN':run.update(state='OUTCOME_UNKNOWN',reason=value.get('reason'))
            elif call['status']=='WAITING_TRANSPORT':pass
            else:run.update(state='REASONING',reason=None)
            self._save(run)
        result=self.readback({'id':run['id']})
        return result

    def cancel(self, body):
        from . import problem_retirement as retirement
        if (type(body) is not dict or set(body)-{'id','expected_revision','close_waiting'}
                or not {'id','expected_revision'}<=set(body)
                or type(body.get('expected_revision')) is not int
                or type(body.get('close_waiting',False)) is not bool):
            raise ValueError('PROBLEM_CANCEL_FIELDS')
        close_waiting=body.get('close_waiting',False)
        with self.o.lock:
            record=self._load(body['id']);run=deepcopy(record['payload'])
            if record['revision']!=body['expected_revision']:raise ConflictError('PROBLEM_REVISION_CHANGED')
            if run['state'] in kernel.TERMINAL-{'CANCELLED'}:return self.view(record)
            if run['state']!='CANCELLED':
                # Fence execution durably before any network/readback. A broken
                # transport must never roll back the operator's cancellation.
                run['state']='CANCELLED'
                self._event(run,'CANCEL','Anulowano misję; wyniki i wywołania zachowano')
                self.mission.retire(run['id'],1)
                record=self._save(run)
            active=next((c for c in run['calls']if c['id']==run.get('active_call')),None)
            if active is None or active['provider']!='SAAS':return self.view(record)
            if (run.get('transport_retirement')or{}).get('closed')is True:return self.view(record)
            run['transport_retirement']=retirement.intent(run,active,close_waiting)
            self._save(run)
            historical=deepcopy(run);selected=deepcopy(active)
        # Existing broker owns exact unsent cancellation and admitted closure.
        # Never hold the registry lock across an external owner observation.
        try:outcome=retirement.resolve(self.o.devices.broker,historical,selected,close_waiting)
        except Exception as error:
            outcome={**retirement.intent(historical,selected,close_waiting),
                'reason':'EXACT_CLOSURE_OWNER_UNAVAILABLE','error_type':type(error).__name__}
        with self.o.lock:
            run=deepcopy(self._load(body['id'])['payload'])
            if run['state']!='CANCELLED':raise ConflictError('PROBLEM_RETIREMENT_STATE_CHANGED')
            if run.get('active_call')not in {None,selected['id']}:
                raise ConflictError('PROBLEM_RETIREMENT_CALL_CHANGED')
            if (run.get('transport_retirement')or{}).get('closed')is not True:
                run['transport_retirement']=deepcopy(outcome)
                stored=next(c for c in run['calls']if c['id']==selected['id'])
                stored['transport_retirement']=deepcopy(outcome)
                stored['late_result_disposition']='HISTORICAL_ONLY;NO_RESERVATION_REACTIVATION_OR_EFFECT'
                if outcome['closed']is True:run['active_call']=None
                self._event(run,'TRANSPORT_RETIREMENT',
                    'Zamknięto oczekiwanie anulowanej misji'if outcome['closed']else
                    'Misja anulowana; uzgodnienie oczekiwania wymaga dalszego odczytu',
                    call_id=selected['id'],status=outcome['status'],reason=outcome['reason'],external_send_count=0)
                record=self._save(run)
            else:record=self._load(body['id'])
            return self.view(record)

    def api(self, operation, body=None):
        if operation == 'control':
            from .problem_control import inspect
            return inspect(self,body['id'])
        if operation == 'resume':
            from .problem_control import resume
            return resume(self,body)
        if operation == 'continuation/prepare':
            from .problem_control import prepare
            return prepare(self,body)
        if operation == 'prepare': return self.prepare(body)
        if operation == 'start': return self.start(body)
        if operation == 'readback': return self.readback(body)
        if operation == 'resume-transport':return self.resume_transport(body)
        if operation == 'resume-publication':return self.resume_publication(body)
        if operation == 'cancel': return self.cancel(body)
        if operation == 'run': return self.get(body['id'])
        raise KeyError('PROBLEM_OPERATION_UNKNOWN')
