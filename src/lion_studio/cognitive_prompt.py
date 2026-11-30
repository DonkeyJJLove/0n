"""LPCL/1.2 cognitive projections; compilation never activates a process.

Provider and recipient are independent, closed dimensions. This representation
does not select a transport, fall back to SaaS, or grant a model tool authority.
"""
import json
from hashlib import sha256
from .lpcl import compile_program
from ._vendor.lion_canonical.canonical_run import parse_canonical_run
from .store import canonical, digest

LANGUAGE = 'LPCL/1.2'
WIRE_SCHEMA='lion.cognitive-lpcl-wire/v1'
PROPOSAL_LAYOUT='SEMANTIC_PROPOSAL_WITH_EXACT_LPCL_OWNER_V1'
PROPOSAL_SCHEMA='lion.cognitive-proposal-wire/v1'


def wire_metadata(source, *, typed_artifacts=None, proposal=False):
    """An explicit display layout, never an admission or provider action."""
    value={'schema':WIRE_SCHEMA,'layout':'LITERAL_OPERATOR_BLOCK_WITH_OWNER_METADATA_INDEX_IF_ATTACHMENT_FREE',
        'source_sha256':sha256(source.encode('utf-8')).hexdigest()}
    if proposal:
        if typed_artifacts is not None:raise ValueError('COGNITIVE_PROPOSAL_ATTACHMENTS_UNSUPPORTED')
        value.update(schema=PROPOSAL_SCHEMA,layout=PROPOSAL_LAYOUT)
    if typed_artifacts is not None:
        if type(typed_artifacts) is not list:raise ValueError('COGNITIVE_TYPED_ATTACHMENTS_REQUIRED')
        value.update(layout='LITERAL_OPERATOR_BLOCK_WITH_EXACT_TYPED_ATTACHMENTS_V1',
            artifacts_sha256=sha256(canonical(typed_artifacts).encode('utf-8')).hexdigest())
    return value


def validate_wire(source, metadata, *, typed_artifacts=None):
    """The transport must not substitute a different cognitive document."""
    proposal=type(metadata)is dict and metadata.get('layout')==PROPOSAL_LAYOUT
    if (type(source) is not str or not source.startswith('RUN=cognitive-')
            or proposal and typed_artifacts is not None
            or metadata!=wire_metadata(source,typed_artifacts=typed_artifacts,proposal=proposal)):
        raise ValueError('CANONICAL_COGNITIVE_WIRE_BINDING_MISMATCH')
    try:
        ast=parse_canonical_run(source)
        required={'PROCESS_LANGUAGE':('LPCL',),'LPCL_VERSION':('1.2',),
            'AUTHORITY_EFFECT':('NONE',),'RUNTIME_EFFECT':('NONE',)}
        if any(ast.globals.get(key)!=value for key,value in required.items()):raise ValueError('scope')
        compile_program(source);prompt_data(source)
        if proposal:proposal_projection(source)
    except (ValueError,TypeError,KeyError,AttributeError):
        raise ValueError('CANONICAL_COGNITIVE_WIRE_SOURCE_INVALID') from None


def proposal_projection(source):
    """Literal cognitive inputs from one exact generated, inert LPCL profile.

    This is a display, not another execution language or contract owner. The
    host still validates, pins and archives the full LPCL. Only that exact
    profile may index its repetitive host controls instead of displaying them
    to every reasoning role. A different phase, scope, annotation, retry or
    authority field cannot masquerade as this projection by updating a SHA.
    """
    ast=parse_canonical_run(source)
    goal=json.loads(ast.globals['PRIMARY_GOAL'][0])
    task=json.loads(ast.global_annotations['COGNITIVE_TASK'][0])
    address=json.loads(ast.global_annotations['CONTEXT'][0])
    data=prompt_data(source)
    expected,_=cognitive_prompt(task,data,mission_id=ast.globals['MISSION_ID'][0],
        call_id=address['call_id'],provider=address['provider'],
        recipient_kind=address['recipient_kind'],recipient_id=address['recipient_id'],
        scope=address.get('scope'),operator_goal=goal)
    if source!=expected:raise ValueError('COGNITIVE_PROPOSAL_PROFILE_MISMATCH')
    # Only an identical goal is factored. Every other value, including empty
    # values, unknown fields, source bytes and typed predicates, stays literal.
    if type(data)is dict and data.get('goal')==goal:
        data={key:value for key,value in data.items()if key!='goal'}
        references={'goal':'PRIMARY_GOAL'}
    else:references={}
    local_refs={}
    selected=data.get('subject_binding',{}).get('selected_artifact',{})if type(data)is dict else {}
    if type(selected)is dict:
        for field in ('name','description'):
            pointer='/subject_binding/selected_artifact/'+field
            # A materialized description can repeat the complete goal. This
            # is an exact local literal alias, not an unread owner reference;
            # it is resolved without a tool or semantic summarization. Never
            # factor source text, predicates or arbitrary operator fields.
            if selected.get(field)==goal and len(canonical(goal))>len(canonical({pointer:'PRIMARY_GOAL'}))+30:
                selected.pop(field);local_refs[pointer]='PRIMARY_GOAL'
    return {'schema':PROPOSAL_SCHEMA,'mission_id':ast.globals['MISSION_ID'][0],
        'context':address,'PRIMARY_GOAL':goal,'COGNITIVE_TASK':task,
        'DATA_GLOBAL_REFS':references,'DATA':data,
        **({'DATA_LITERAL_REFS':local_refs}if local_refs else {})}


def proposal_data(view):
    """Decode only exact local goal aliases; no URI or owner read is implied."""
    from copy import deepcopy
    data=deepcopy(view['DATA'])
    if view['DATA_GLOBAL_REFS']:
        if view['DATA_GLOBAL_REFS']!={'goal':'PRIMARY_GOAL'}:raise ValueError('COGNITIVE_PROPOSAL_LITERAL_ALIAS')
        data['goal']=view['PRIMARY_GOAL']
    for pointer,reference in view.get('DATA_LITERAL_REFS',{}).items():
        if pointer not in {'/subject_binding/selected_artifact/name','/subject_binding/selected_artifact/description'}or reference!='PRIMARY_GOAL':
            raise ValueError('COGNITIVE_PROPOSAL_LITERAL_ALIAS')
        data['subject_binding']['selected_artifact'][pointer.rsplit('/',1)[1]]=view['PRIMARY_GOAL']
    return data


def _line(value):
    # str.splitlines also recognizes NEL/LS/PS; JSON permits them unescaped.
    # Keep even those source characters inside one lexical LPCL value.
    return canonical(value).replace('\x85',r'\u0085').replace('\u2028',r'\u2028').replace('\u2029',r'\u2029')


def cognitive_prompt(instruction, data, *, mission_id, call_id, provider,
                     recipient_kind='MODEL', recipient_id='model', scope=None, operator_goal=None):
    if provider not in {'SAAS', 'LOCAL'} or recipient_kind not in {'MODEL', 'LOGICAL_DRONE'}:
        raise ValueError('COGNITIVE_PROMPT_ROUTE')
    if not isinstance(instruction, str) or not instruction or not isinstance(recipient_id, str) or not recipient_id:
        raise ValueError('COGNITIVE_PROMPT_INPUT')
    binding = {'mission_id': mission_id, 'call_id': call_id, 'provider': provider,
               'recipient_kind': recipient_kind, 'recipient_id': recipient_id,
               'scope': scope or [], 'data_digest': digest(data)}
    if operator_goal is not None:
        if type(operator_goal) is not str or not operator_goal.strip():
            raise ValueError('COGNITIVE_OPERATOR_GOAL_REQUIRED')
        binding.update(operator_goal_digest=digest(operator_goal),instruction_digest=digest(instruction))
    pin = digest(binding)
    # The goal is a full LPCL global, not a second potentially huge copy in
    # DATA. This explicit owner reference preserves the semantic data digest;
    # prompt_data resolves only this literal, pinned global, never a URI.
    projected=data
    refs={}
    if operator_goal is not None and type(data) is dict and data.get('goal')==operator_goal:
        projected={k:v for k,v in data.items() if k!='goal'}
        refs={'goal':'PRIMARY_GOAL'}
    # Mission identity and data SHA are already explicit LPCL globals below;
    # avoid repeating them inside another JSON string in the bounded Hub frame.
    address={k:v for k,v in binding.items() if k not in
        {'mission_id','data_digest','operator_goal_digest','instruction_digest'} and (k!='scope' or v)}
    # Every untrusted value is a single JSON line. Embedded END, PHASE, newlines
    # or key=value strings can never introduce LPCL fields or another phase.
    source = '\n'.join([
        'RUN=cognitive-' + pin[:24], 'PROCESS_LANGUAGE=LPCL', 'LPCL_VERSION=1.2',
        'MISSION_CLASS=LOGICAL_FLEET_MISSION', 'MISSION_ID=' + mission_id,
        'PRIMARY_GOAL=' + _line(operator_goal if operator_goal is not None else instruction),
        *(['COGNITIVE_TASK=' + _line(instruction)] if operator_goal is not None else []),
        'SCOPE_DOMAINS=STUDIO_COGNITIVE_PROPOSAL',
        'SCOPE_RESOURCES=context-sha256:' + digest(data), 'WIDENING_ALLOWED=FALSE',
        'LOGICAL_FLEET_ROLES=MODEL', 'TERMINATION=COMPLETE_ON_DONE',
        'AUTHORITY_EFFECT=NONE', 'RUNTIME_EFFECT=NONE', 'LINEAGE=binding-sha256:' + pin,
        'CONTEXT=' + _line(address),
        *(['DATA_GLOBAL_REFS=' + _line(refs)] if refs else []),
        'DATA=' + _line(projected),
        'PHASE_0=PROPOSE', 'TRANSITION_CLASS=INTERNAL', 'OPERATOR=RECONCILE', 'ROLE=MODEL',
        'EVIDENCE_REQUIREMENTS=INPUT_DIGEST', 'CURRENTNESS_REQUIREMENTS=INPUT_DIGEST',
        'AUTHORITY_REQUIREMENTS=', 'EXPECTED_POSTCONDITIONS=PROPOSAL_OBSERVED',
        'REPLAY_POLICY=RECONCILE_FIRST', 'IDEMPOTENCY_CLASS=PURE', 'RETRY_MAX_ATTEMPTS=0',
        'RETRY_ON_EXHAUSTED=HANDOFF', 'EXECUTION_CLASS=COGNITIVE',
        'CAPABILITY_CLASS=' + ('SAAS_DELEGATION' if provider == 'SAAS' else 'LOCAL_MODEL_INFERENCE'),
        'EFFECT_CEILING=NONE', 'BINDING_MODE=DYNAMIC', 'ON_MISSING_CAPABILITY=ESCALATE',
        'AUTO_RESUME=FALSE', 'VERIFY_BEFORE_MUTATE=TRUE', 'CURRENTNESS_CONTRACT=INPUT_DIGEST',
        'EVIDENCE_CONTRACT=INPUT_DIGEST', 'COMPLETION=PROPOSAL_OBSERVED=PASS', 'END', ''])
    compiled = compile_program(source)
    return source, {'language': LANGUAGE, 'source_digest': compiled['source_digest'],
        'process_ir_digest': compiled['process_ir_digest'], 'data_digest': digest(data),
        'binding_digest': pin, 'provider': provider, 'recipient_kind': recipient_kind,
        'recipient_id': recipient_id, 'authority_effect': 'NONE', 'activation': 'NOT_ACTIVATED',
        **({'operator_goal_digest':digest(operator_goal),'instruction_digest':digest(instruction)} if operator_goal is not None else {}),
        'phase_contract_digests': [c['contract_digest'] for c in compiled['phase_contracts']]}


def prompt_data(source):
    """Decode the owned projection for exact scope deduplication, not dispatch."""
    ast = parse_canonical_run(source)
    value=json.loads(ast.global_annotations['DATA'][0])
    references=ast.global_annotations.get('DATA_GLOBAL_REFS')
    if references:
        if json.loads(references[0])!={'goal':'PRIMARY_GOAL'} or type(value) is not dict or 'goal' in value:
            raise ValueError('COGNITIVE_DATA_GLOBAL_REFERENCE')
        goal=json.loads(ast.globals['PRIMARY_GOAL'][0])
        if type(goal) is not str:raise ValueError('COGNITIVE_DATA_GLOBAL_REFERENCE')
        value={**value,'goal':goal}
    return value
