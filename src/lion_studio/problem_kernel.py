"""Application-local, serializable control state for an adaptive problem loop.

This is a policy reducer called by the existing canonical mission owner. It
owns neither a scheduler nor model/transport/file authority. There are no task
names, source suffixes or model-locality rules in action selection. Providers
propose a next experiment; registered adapters observe it. Model deliberation
is an explicit decision brief, never private chain-of-thought or a proof.
"""
from copy import deepcopy
import json
from hashlib import sha256
import math
import re

from .communication_contracts import validate, pointer
from .store import canonical, digest, now

POLICY = 'ADAPTIVE_TIGER_PROBLEM_LOOP_V1'
SCHEMA = 'lion.studio-problem-state/v1'
TERMINAL = {'RESULT_READY', 'DEFERRED', 'CANCELLED', 'TIMED_OUT'}
CORE_FIELDS = ('actor', 'relation', 'object', 'order', 'threshold_or_void', 'unknown')
from .workspace_contracts import budget_bounds
BUDGET_BOUNDS = budget_bounds()


def text(value, label, maximum=6000):
    if type(value) is not str or not value.strip() or len(value) > maximum or '\0' in value:
        raise ValueError('PROBLEM_TEXT: ' + label)
    return value


GOAL_INPUT_SCHEMA = 'lion.operator-goal-input/v1'
GOAL_MAX_CHARACTERS = 65536
GOAL_MAX_BYTES = 131072


def goal_input(value):
    """Describe exact retained UTF-8 bytes, not a provider projection."""
    text(value, 'goal', GOAL_MAX_CHARACTERS)
    try:
        raw = value.encode('utf-8', errors='strict')
    except UnicodeError:
        raise ValueError('PROBLEM_GOAL_UTF8') from None
    if len(raw) > GOAL_MAX_BYTES:
        raise ValueError('PROBLEM_GOAL_BYTE_LIMIT')
    return {'schema': GOAL_INPUT_SCHEMA, 'encoding': 'UTF-8',
            'characters': len(value), 'bytes': len(raw),
            'sha256': sha256(raw).hexdigest()}


def operator_goal(value, pin=None):
    """A long goal requires explicit exact input, never a silently clipped preview."""
    if pin is None:
        text(value, 'goal')
        goal_input(value)
    else:
        expected = goal_input(value)
        if (type(pin) is not dict or set(pin) != set(expected)
                or type(pin.get('characters')) is not int
                or type(pin.get('bytes')) is not int or pin != expected):
            raise ValueError('PROBLEM_GOAL_INPUT_MISMATCH')
    return value


def strict_json(value, maximum=256000):
    raw = canonical(value)
    if len(raw.encode('utf-8')) > maximum:
        raise ValueError('PROBLEM_JSON_BUDGET')
    return json.loads(raw)


def budget(value=None):
    result = {'max_steps': 24, 'max_seconds': 3600, 'max_stalls': 3,
              'max_model_calls': 48, 'max_artifact_bytes': 192000}
    if value is not None:
        if type(value) is not dict or set(value) - set(result):
            raise ValueError('PROBLEM_BUDGET_FIELDS')
        result.update(value)
        if 'max_steps' in value and 'max_model_calls' not in value:
            result['max_model_calls'] = min(BUDGET_BOUNDS['max_model_calls'][1], result['max_steps'] * 2)
    for key, (lo, hi) in BUDGET_BOUNDS.items():
        if type(result[key]) is not int or not lo <= result[key] <= hi:
            raise ValueError('PROBLEM_BUDGET: ' + key)
    return result


def create(identifier, goal, context, capabilities, *, limits=None, criteria=None):
    text(identifier, 'id', 100); operator_goal(goal, context.get('goal_input'))
    criteria = strict_json(criteria or [])
    if type(criteria) is not list or len(criteria) > 32:
        raise ValueError('PROBLEM_CRITERIA')
    for item in criteria:
        if type(item) is not dict or not {'id', 'description'} <= set(item) or set(item) - {'id', 'description', 'check'}:
            raise ValueError('PROBLEM_CRITERION_FIELDS')
        text(item['id'], 'criterion.id', 100); text(item['description'], 'criterion.description', 1500)
        if 'check' in item and (type(item['check']) is not dict or set(item['check']) != {'path', 'predicate'}):
            raise ValueError('PROBLEM_CRITERION_CHECK')
    if len({x['id'] for x in criteria}) != len(criteria):
        raise ValueError('PROBLEM_DUPLICATE_CRITERION')
    catalog = strict_json(capabilities)
    if type(catalog) is not list or len({c['id'] for c in catalog}) != len(catalog):
        raise ValueError('PROBLEM_CAPABILITY_CATALOG')
    return {'schema': SCHEMA, 'policy': POLICY, 'id': identifier, 'goal': goal,
            'context': strict_json(context), 'context_digest': digest(context),
            'criteria': criteria, 'catalog': catalog, 'catalog_digest': digest(catalog),
            'budget': budget(limits), 'state': 'PREPARED', 'step': 0, 'stalls': 0,
            'nodes': {'root': {'id': 'root', 'parent': None, 'goal': goal, 'kind': 'GOAL', 'state': 'OPEN'}},
            'relations': [], 'briefs': [], 'observations': [], 'artifacts': {},
            'pending': None, 'seen_actions': [], 'progress_signatures': [],
            'model_calls': 0, 'result': None, 'authority_effect': 'NONE',
            'source_effect': 'NONE', 'goal_verified': False}


def response_schema():
    s = lambda maximum: {'type': 'string', 'minLength': 1, 'maxLength': maximum}
    # Descriptions are carriers, not executable fields. The complete response
    # has one byte budget in decode(); an arbitrary per-sentence limit must
    # never discard an otherwise admissible operation. Generation guidance
    # stays concise; all execution-bearing fields retain their strict limits.
    meaning = {'type': 'string', 'minLength': 1}
    return {'type': 'object', 'properties': {
        'focus': s(100),
        'core': {'type': 'object', 'properties': {k: deepcopy(meaning) for k in CORE_FIELDS},
                 'required': list(CORE_FIELDS), 'additionalProperties': True},
        'hypothesis': deepcopy(meaning), 'counter_hypothesis': deepcopy(meaning), 'falsifier': deepcopy(meaning),
        'experiment': {'type': 'object', 'properties': {
            'path': {'type': 'string', 'maxLength': 1000},
            'supports': {'type': 'object', 'additionalProperties': True},
            'refutes': {'type': 'object', 'additionalProperties': True}},
            'required': ['path', 'supports', 'refutes'], 'additionalProperties': False},
        'operation': {'type': 'object', 'properties': {
            'capability': s(160), 'role': s(100),
            'arguments': {'type': 'object', 'additionalProperties': True}},
            'required': ['capability', 'arguments', 'role'], 'additionalProperties': False},
        'subproblems': {'type': 'array', 'maxItems': 16, 'items': {
            'type': 'object', 'properties': {'id': s(100), 'goal': s(1500),
                'parent': s(100), 'kind': s(100)},
            'required': ['id', 'goal', 'parent', 'kind'], 'additionalProperties': True}},
        'notes': {'type': 'object', 'additionalProperties': True}},
        'required': ['focus', 'core', 'hypothesis', 'counter_hypothesis', 'falsifier', 'operation'],
        'additionalProperties': True}


def decode(answer, *, default_focus=None, allow_unresolved_semantics=False):
    """Extensible semantic annotations, strict execution-bearing operation.

    New explanatory fields never cause PORT_EXTRA and never become adapter
    arguments, evidence or permissions. Both raw and effective values survive.
    Duplicate JSON keys and partial/truncated JSON are always rejected.
    The GOAL owner may retain collapsed explanatory hypotheses as unresolved
    INFER metadata; public and legacy callers remain strict by default.
    """
    if type(answer) is str:
        raw = answer.strip()
        if raw.startswith('```') and raw.endswith('```'):
            raw = re.sub(r'^```(?:json)?\s*', '', raw, count=1)[:-3].strip()
        if len(raw.encode('utf-8')) > 96000:
            raise ValueError('PROBLEM_RESPONSE_BYTES')
        def pairs(items):
            out = {}
            for key, value in items:
                if key in out: raise ValueError('PROBLEM_DUPLICATE_JSON_KEY')
                out[key] = value
            return out
        value = json.loads(raw, object_pairs_hook=pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError('PROBLEM_NONFINITE_JSON')))
    else:
        value = strict_json(answer, 96000)
    projections = {}
    if (type(value) is dict and 'decision_brief' in value and type(value['decision_brief']) is dict
            and set(value) <= {'decision_brief', 'notes'}):
        projections['wrapper'] = {key: deepcopy(item) for key, item in value.items() if key != 'decision_brief'}
        value = deepcopy(value['decision_brief'])
    if type(value) is dict:
        if 'focus' not in value and default_focus is not None:
            value['focus'] = default_focus; projections['focus'] = 'UNIQUE_EXISTING_PROBLEM_FOCUS'
        focus = value.get('focus')
        if allow_unresolved_semantics and type(focus) is list and len(focus) == 1 and type(focus[0]) is str:
            # A single literal address has no selection ambiguity. Keep its
            # original carrier; normal length, membership and action gates
            # still validate it. Multiple or inferred addresses stay invalid.
            projections['focus_carrier'] = {'policy': 'SINGLE_LITERAL_FOCUS_V1', 'original': deepcopy(focus)}
            value['focus'] = focus[0]
        semantic = [('hypothesis', value), ('counter_hypothesis', value), ('falsifier', value)]
        if type(value.get('core')) is dict:
            semantic += [(key, value['core']) for key in CORE_FIELDS]
        for key, parent in semantic:
            if key in parent and type(parent[key]) is not str:
                original = deepcopy(parent[key])
                projections.setdefault('semantic_values', []).append({'field': key, 'value': original})
                parent[key] = 'UNKNOWN' if original is None else canonical(original)
        experiment = value.get('experiment')
        if experiment is not None:
            try: validate(experiment, response_schema()['properties']['experiment'], 'experiment')
            except (ValueError, TypeError):
                projections['unexecutable_experiment_annotation'] = deepcopy(value.pop('experiment'))
        if type(value.get('operation')) is dict:
            value['operation'].setdefault('role', 'Działanie wybrane przez model')
        if projections:
            supplied = value.get('semantic_projection')
            value['semantic_projection'] = {'policy': 'LOSSLESS_SEMANTIC_CARRIER_V1', 'projection': projections,
                                             'supplied_annotation': supplied, 'authority_effect': 'NONE'}
    validate(value, response_schema(), 'decision_brief')
    if value['hypothesis'].strip() == value['counter_hypothesis'].strip():
        if not allow_unresolved_semantics:
            raise ValueError('PROBLEM_COUNTER_HYPOTHESIS_COLLAPSED')
        # Preserve both literal model statements and any prior carrier. This
        # diagnostic changes no operation, observation, evidence or progress.
        value['semantic_projection'] = {
            'policy': 'UNRESOLVED_SEMANTIC_ANNOTATION_V1',
            'supplied_annotation': deepcopy(value.get('semantic_projection')),
            'metadata_diagnostics': [{'status': 'UNRESOLVED_SEMANTIC_ANNOTATION',
                'path': 'counter_hypothesis', 'reason': 'PROBLEM_COUNTER_HYPOTHESIS_COLLAPSED',
                'epistemic_class': 'INFER',
                'qualification': 'MODEL_ANNOTATION;NOT_OBSERVATION_EVIDENCE_PROGRESS_OR_AUTHORITY'}],
            'authority_effect': 'NONE'}
    return deepcopy(value)


def defer(state, reason, missing=None):
    state['state'] = 'DEFERRED'
    state['defer'] = {'reason': reason, 'missing': deepcopy(missing),
        'resume_state': {'id': state['id'], 'step': state['step'],
                         'evidence_digest': evidence_digest(state)},
        'next_legal_step': 'SUPPLY_NEW_EVIDENCE_CAPABILITY_OR_BUDGET_IN_A_BOUND_SUCCESSOR',
        'candidate_refs': sorted(state['artifacts'])}
    return state


def evidence_digest(state):
    # Receipt ids/timestamps and reworded model answers do not create progress.
    from .problem_knowledge import source_evidence_identity,current_source
    return digest(sorted({source_evidence_identity(row['operation'],row['result']) or row['fact_digest'] for row in state['observations']
                          if row['epistemic_class'] in {'OBS', 'ANCH'} and observation_current(state,row)
                          and row['operation'].get('capability') not in {'context.read', 'capability.discover', 'verification.discover', 'decision_contract'}
                          and (row['operation'].get('capability') not in {'source.read','source.search'} or current_source(state,row['result']))
                          and row['result'].get('status') not in {'FAILED', 'REJECTED_PROPOSAL'}}))


def action_signature(state, operation):
    # A different prose role or reading the same archived fact is not new
    # input. A changed artifact or actually new external observation is.
    arguments = deepcopy(operation['arguments'])
    context_read_basis={}
    if operation['capability'] == 'context.read':
        from .problem_context import canonical_arguments
        arguments=canonical_arguments(state,arguments)
        from .problem_generation import enabled as generation_enabled
        reference=arguments['pointer']
        if generation_enabled(state) and (reference=='/problem/goal_agenda'
                or reference.startswith('/problem/goal_agenda/')):
            # A corrected owner plan can change this exact read target while
            # leaving external evidence unchanged. Bind only that retained
            # target: fresh wrappers, prose and unrelated rows are not input.
            selected=pointer({'goal_agenda':state.get('goal_agenda')},reference[len('/problem'):])
            context_read_basis={'retained_plan_read_digest':digest(selected)}
    if operation['capability'] == 'problem.finish': arguments.pop('summary', None)
    if operation['capability'] == 'source.worker': arguments.pop('role', None)
    review_control={}
    if operation['capability']=='problem.defer':
        from .problem_generation import enabled as generation_enabled
        record=state.get('deferral_review') or {}
        if generation_enabled(state) and record.get('review_call_id'):
            review_control={'deferral_review':{key:record[key] for key in
                ('policy','proposal_digest','basis_digest','review_call_id')}}
    return digest({'capability': operation['capability'], 'arguments': arguments,**review_control,**context_read_basis,
                   'context_digest': state['context_digest'], 'evidence_digest': evidence_digest(state),
                   'artifacts_digest': digest(state['artifacts'])})


def observation_lineage(state):
    """Execution evidence belongs to one frozen mission and selected subject.

    Legacy records retain their original meaning. A new bound selection never
    adopts another mission's owner observation merely because candidate bytes
    and natural-language goals happen to match.
    """
    if state.get('selection_policy')!='BOUND_ARTIFACT_V1':return None
    selected=state.get('bound_subject') or {}
    values={'problem_id':state.get('id'),'mission_id':state.get('mission_id'),
        'context_digest':state.get('context_digest'),'subject_digest':selected.get('selection_digest')}
    if any(type(value) is not str or not value for value in values.values()):
        raise ValueError('PROBLEM_OBSERVATION_LINEAGE_REQUIRED')
    return values


def observation_fact_digest(row):
    """One canonical observation identity shared by all literal consumers.

    Bound mission lineage participates in the producer's fact identity. A
    consumer must also call observation_current before adopting it as current.
    Legacy facts keep their original, lineage-free digest.
    """
    operation=row.get('operation',{})
    fact={'operation':operation.get('capability'),'arguments':operation.get('arguments'),
        'result':row.get('result'),'observer':row.get('observer'),'ancestry':row.get('ancestry',[])}
    if 'lineage' in row:fact['lineage']=row['lineage']
    return digest(fact)


def observation_current(state, row):
    expected=observation_lineage(state)
    if expected is None:return True
    if row.get('lineage')!=expected:return False
    operation=row.get('operation',{})
    fact={'operation':operation.get('capability'),'arguments':operation.get('arguments'),
        'result':row.get('result'),'observer':row.get('observer'),'ancestry':row.get('ancestry',[]),
        'lineage':expected}
    return row.get('fact_digest')==digest(fact)


def observe(state, operation, result, *, observer, epistemic_class='OBS', ancestry=()):
    if epistemic_class not in {'OBS', 'ANCH', 'INFER', 'SIM'}:
        raise ValueError('PROBLEM_EPISTEMIC_CLASS')
    result = strict_json(result)
    payload = {'operation': deepcopy(operation), 'result': result,
               'observer': text(observer, 'observer', 256),
               'epistemic_class': epistemic_class, 'ancestry': list(ancestry), 'observed_at': now()}
    # A model answer is retained as INFER even when transported with a receipt.
    fact = {'operation': operation.get('capability'), 'arguments': operation.get('arguments'),
            'result': result, 'observer': observer, 'ancestry': list(ancestry)}
    lineage=observation_lineage(state)
    if lineage is not None:
        payload['lineage']=lineage;fact['lineage']=lineage
    payload['fact_digest'] = digest(fact)
    from .problem_knowledge import acquire, source_evidence_identity
    acquired=acquire(state,operation,result,epistemic_class=epistemic_class)
    if acquired is not None:payload['knowledge_acquisition']=acquired
    root=source_evidence_identity(operation,result)
    if root is not None:payload['evidence_root_digest']=root
    payload['id'] = 'observation:' + digest(payload)
    state['observations'].append(payload)
    return payload


def _subproblem_graph(nodes, rows):
    """Validate the optional proposed graph without adopting any of its batch."""
    additions = {}
    for row in rows:
        if row['id'] in additions or row['id'] == 'root':
            raise ValueError('PROBLEM_DUPLICATE_SUBPROBLEM')
        if row['id'] in nodes:
            old = nodes[row['id']]
            if any(old[k] != row[k] for k in ('goal', 'parent', 'kind')):
                raise ValueError('PROBLEM_SUBPROBLEM_ID_REUSED')
        additions[row['id']] = {**deepcopy(row), 'state': 'OPEN'}
    combined = {**nodes, **additions}
    if len(combined) > 128: raise ValueError('PROBLEM_NODE_BUDGET')
    for node in combined.values():
        cursor, seen = node['id'], set()
        while cursor is not None:
            if cursor not in combined or cursor in seen:
                raise ValueError('PROBLEM_DEPENDENCY_CYCLE_OR_MISSING_PARENT')
            seen.add(cursor); cursor = combined[cursor]['parent']
    return combined


def reserve(state, answer, *, representation_error=None, decoder=None):
    """Validate a proposal and return one operation for the existing owner."""
    if state['pending'] is not None:
        raise ValueError('PROBLEM_PENDING_OPERATION_REQUIRES_EXACT_READBACK')
    if state['state'] in TERMINAL:
        raise ValueError('PROBLEM_TERMINAL')
    if state['step'] >= state['budget']['max_steps']:
        defer(state, 'STEP_BUDGET_EXHAUSTED'); return None
    state['step'] += 1
    try:
        if representation_error is not None:
            raise ValueError(representation_error)
        brief = (decoder or decode)(answer, default_focus='root' if len(state['nodes']) == 1 else None,
                       allow_unresolved_semantics=state.get('acceptance_policy') == 'GOAL_OBLIGATIONS_V1')
        if brief['focus'] not in state['nodes']:
            raise ValueError('PROBLEM_UNKNOWN_FOCUS')
        try:
            combined = _subproblem_graph(state['nodes'], brief.get('subproblems', []))
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            if state.get('acceptance_policy') != 'GOAL_OBLIGATIONS_V1' or not brief.get('subproblems'):
                raise
            # Optional model hypotheses are not operation arguments. Preserve
            # the rejected graph and whole proposal, adopt none of its batch,
            # then apply every normal operation/focus/capability gate below.
            original = deepcopy(brief)
            brief['semantic_projection'] = {
                'policy': 'OPTIONAL_SUBPROBLEM_GRAPH_QUARANTINE_V1',
                'original_proposal': original,
                'supplied_annotation': deepcopy(original.get('semantic_projection')),
                'metadata_diagnostics': [{'status': 'UNADOPTED_OPTIONAL_METADATA',
                    'path': 'subproblems', 'reason': str(exc)[:1500],
                    'qualification': 'MODEL_GRAPH;NOT_OBSERVATION_EVIDENCE_PROGRESS_OR_AUTHORITY'}],
                'authority_effect': 'NONE'}
            combined = dict(state['nodes'])
        op = brief['operation']
        selected = next((c for c in state['catalog'] if c['id'] == op['capability']), None)
        if selected is None:
            # Missing capability is data for the next deliberation, not an
            # exception that discards the goal or invents an executor.
            key = 'capability:' + digest(op['capability'])[:24]
            state['nodes'].setdefault(key, {'id': key, 'parent': brief['focus'],
                'goal': 'Provide capability ' + op['capability'], 'kind': 'CAPABILITY', 'state': 'OPEN'})
            raise ValueError('PROBLEM_CAPABILITY_UNBOUND: ' + op['capability'])
        validate(op['arguments'], selected['input_schema'], 'operation.arguments')
        if state.get('source_workflow') is not None and op['capability'] == 'artifact.propose':
            changes = op['arguments']['value'].get('changes')
            if (type(changes) is list and changes and all(type(c) is dict and
                    type(c.get('path')) is str and type(c.get('content')) is str for c in changes)):
                raise ValueError('PROBLEM_COORDINATOR_SOURCE_REQUIRES_WORKER: source.worker owns implementation; '
                                 'select exact source ranges and a task instead of copying whole source files')
        state['nodes'] = combined
        signature = action_signature(state, op)
        if signature in state['seen_actions']:
            raise ValueError('PROBLEM_REPEATED_ACTION_WITHOUT_NEW_EVIDENCE')
        state['seen_actions'].append(signature)
        state['briefs'].append({'step': state['step'], 'value': brief,
                                'epistemic_class': 'INFER', 'input_evidence_digest': evidence_digest(state)})
        operation = {**deepcopy(op), 'id': state['id'] + ':step:' + str(state['step']),
                     'focus': brief['focus'], 'catalog_digest': state['catalog_digest'],
                     'input_evidence_digest': evidence_digest(state), 'signature': signature}
        state['pending'] = operation
        state['state'] = 'OPERATING'
        return operation
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        diagnostic = {'status': 'REJECTED_PROPOSAL', 'reason': str(exc)[:1500]}
        state['briefs'].append({'step': state['step'], 'rejected': strict_json(answer, 96000) if type(answer) is not str else answer[:96000],
                                'diagnostic': diagnostic, 'epistemic_class': 'INFER'})
        observe(state, {'capability': 'decision_contract', 'arguments': {}}, diagnostic,
                observer='deterministic:decision_contract')
        state['stalls'] += 1
        state['state'] = 'REASONING'
        if state['stalls'] >= state['budget']['max_stalls']:
            defer(state, 'NO_ADMISSIBLE_PROGRESS', diagnostic)
        return None


def settle(state, operation_id, result, *, observer, epistemic_class='OBS', ancestry=()):
    operation = state['pending']
    if operation is None or operation['id'] != operation_id:
        raise ValueError('PROBLEM_OPERATION_IDENTITY_CHANGED')
    before = evidence_digest(state)
    row = observe(state, operation, result, observer=observer,
                  epistemic_class=epistemic_class, ancestry=ancestry)
    state['seen_actions'].append(action_signature(state, operation))
    brief = next((b for b in reversed(state['briefs']) if b.get('step') == state['step'] and 'value' in b), None)
    experiment = brief['value'].get('experiment') if brief else None
    if experiment:
        assessment = 'UNKNOWN'
        if epistemic_class in {'OBS', 'ANCH'}:
            from .problem_tools import predicate
            try:
                actual = pointer(result, experiment['path'])
                supports = predicate(actual, experiment['supports'])
                refutes = predicate(actual, experiment['refutes'])
                assessment = ('CONTRADICTORY_TEST' if supports and refutes else 'SUPPORTED_IN_TEST_SCOPE'
                              if supports else 'FALSIFIED_IN_TEST_SCOPE' if refutes else 'INCONCLUSIVE')
            except (ValueError, TypeError, KeyError, SyntaxError): assessment = 'INVALID_TEST'
        brief['assessment'] = {'status': assessment, 'observation_ref': row['id'],
            'qualification': 'DECLARED_DISCRIMINATING_PREDICATES;NOT_CALIBRATED_TRUTH'}
    state['pending'] = None
    state['state'] = 'REASONING'
    # A literal new page/schema can teach a role without becoming new external
    # proof. Merely wrapping the same payload in a fresh observation cannot.
    acquired=(row.get('knowledge_acquisition') or {}).get('new_units',0)>0
    if (evidence_digest(state) == before and not acquired
            or operation['capability']=='source.discover' and not acquired):
        state['stalls'] += 1
    else:
        state['stalls'] = 0
    if state['stalls'] >= state['budget']['max_stalls']:
        defer(state, 'OBSERVATIONS_DID_NOT_REDUCE_UNCERTAINTY', row['id'])
    return row


def reserve_declared_check(state, operation):
    """Reserve an owner-selected declared predicate on the existing cursor.

    The agenda selects frozen declarations; this helper only binds the exact
    registered operation for the normal next owner tick. It neither executes
    a checker nor supplies an observation, PASS result or new authority.
    """
    if state['pending'] is not None or state['state'] in TERMINAL:
        raise ValueError('PROBLEM_DECLARED_CHECK_TRANSITION_STATE')
    if state['step'] >= state['budget']['max_steps']:
        defer(state, 'STEP_BUDGET_EXHAUSTED'); return None
    if type(operation) is not dict or set(operation)-{'capability','arguments','role','focus'}:
        raise ValueError('PROBLEM_DECLARED_CHECK_OPERATION_FIELDS')
    if operation.get('capability') != 'evidence.check':
        raise ValueError('PROBLEM_DECLARED_CHECK_CAPABILITY')
    focus=operation.get('focus','root')
    if type(focus) is not str or focus not in state['nodes']:
        raise ValueError('PROBLEM_UNKNOWN_FOCUS')
    role=text(operation.get('role','Dowód zadeklarowanego warunku'), 'declared_check.role',100)
    entry=next((c for c in state['catalog'] if c['id']=='evidence.check'),None)
    if entry is None:raise ValueError('PROBLEM_CAPABILITY_UNBOUND: evidence.check')
    arguments=deepcopy(operation.get('arguments'))
    validate(arguments,entry['input_schema'],'declared_check.arguments')
    state['step'] += 1
    origin='BOUND_DECLARED_EVIDENCE_PROTOCOL'
    bound={'capability':'evidence.check','arguments':arguments,'role':role,
        'id':state['id']+':step:'+str(state['step']),'focus':focus,'origin':origin,
        'catalog_digest':state['catalog_digest'],'input_evidence_digest':evidence_digest(state)}
    bound['signature']=action_signature(state,bound)
    state['briefs'].append({'step':state['step'],'origin':origin,'epistemic_class':'INFER',
        'operation':deepcopy(bound),'signature':bound['signature'],'catalog_digest':state['catalog_digest'],
        'input_evidence_digest':bound['input_evidence_digest'],
        'diagnostic':{'status':'DECLARED_EVIDENCE_CHECK_RESERVED',
            'qualification':'DECLARATION_ONLY;NOT_EXECUTED_OR_OBSERVED;NO_ACCEPTANCE_EVIDENCE_OR_AUTHORITY'}})
    state['pending']=bound;state['state']='OPERATING'
    return bound


def reserve_declared_work(state, operation):
    """Bind an already model-declared task on the ordinary finite cursor."""
    if state['pending'] is not None or state['state'] in TERMINAL:raise ValueError('PROBLEM_DECLARED_WORK_STATE')
    if state['step']>=state['budget']['max_steps']:
        defer(state,'STEP_BUDGET_EXHAUSTED');return None
    if operation['capability'] not in {'source.worker','source.read'}:raise ValueError('PROBLEM_DECLARED_WORK_CAPABILITY')
    identifier=operation.get('declared_obligation_id') or operation['arguments'].get('obligation_id')
    row=next(r for r in state['goal_agenda']['obligations'] if r['id']==identifier)
    if digest(row)!=operation['declared_work_digest'] or state['goal_agenda']['plan_digest']!=operation['plan_digest']:
        raise ValueError('PROBLEM_DECLARED_WORK_BASIS_CHANGED')
    if operation['capability']=='source.read' and operation['arguments']['path'] not in row['paths']:
        raise ValueError('PROBLEM_DECLARED_WORK_INPUT_SCOPE')
    entry=next(c for c in state['catalog'] if c['id']==operation['capability'])
    validate(operation['arguments'],entry['input_schema'],'declared_work.arguments')
    state['step']+=1
    bound={**deepcopy(operation),'role':'Worker zadeklarowanej pracy','id':state['id']+':step:'+str(state['step']),
        'focus':'root','origin':'BOUND_DECLARED_INPUT_PROTOCOL' if operation['capability']=='source.read' else 'BOUND_DECLARED_WORK_PROTOCOL','catalog_digest':state['catalog_digest'],
        'input_evidence_digest':evidence_digest(state)}
    bound['signature']=action_signature(state,bound)
    state['briefs'].append({'step':state['step'],'origin':bound['origin'],'epistemic_class':'INFER',
        'operation':deepcopy(bound),'signature':bound['signature'],
        'diagnostic':{'status':'DECLARED_WORK_RESERVED','qualification':'MODEL_DECLARED_TASK;NOT_EXECUTION_PROOF_OR_SOURCE_WRITE_AUTHORITY'}})
    state['pending']=bound;state['state']='OPERATING';return bound


def reserve_plan_assessment(state, operation, call_id):
    """Reserve a typed assessment on the normal owner cursor, without proof."""
    if state['pending'] is not None or state['state'] in TERMINAL:
        raise ValueError('PROBLEM_PLAN_ASSESSMENT_TRANSITION_STATE')
    if state['step'] >= state['budget']['max_steps']:
        defer(state,'STEP_BUDGET_EXHAUSTED');return None
    if operation.get('capability') not in {'goal.inspect','context.read','source.read'}:
        raise ValueError('PROBLEM_PLAN_ASSESSMENT_CAPABILITY')
    entry=next(row for row in state['catalog'] if row['id']==operation['capability'])
    arguments=deepcopy(operation['arguments']);validate(arguments,entry['input_schema'],'plan_assessment.arguments')
    state['step']+=1
    bound={'capability':operation['capability'],'arguments':arguments,'role':'Recenzent planu',
        'id':state['id']+':step:'+str(state['step']),'focus':'root','origin':'BOUND_PLAN_ASSESSMENT_PROTOCOL',
        'catalog_digest':state['catalog_digest'],'input_evidence_digest':evidence_digest(state)}
    bound['signature']=action_signature(state,bound)
    state['briefs'].append({'step':state['step'],'origin':bound['origin'],'epistemic_class':'INFER',
        'operation':deepcopy(bound),'model_call_id':call_id,'signature':bound['signature'],
        'diagnostic':{'status':'MODEL_PLAN_ASSESSMENT_RESERVED','authority_effect':'NONE'}})
    state['pending']=bound;state['state']='OPERATING'
    return bound


def reserve_work_review_read(state, operation, call_id):
    """An exact critic input request on the same finite owner cursor."""
    if state['pending'] is not None or state['state'] in TERMINAL:
        raise ValueError('PROBLEM_WORK_REVIEW_READ_STATE')
    if state['step']>=state['budget']['max_steps']:
        defer(state,'STEP_BUDGET_EXHAUSTED');return None
    if operation.get('capability')!='context.read':raise ValueError('PROBLEM_WORK_REVIEW_READ_CAPABILITY')
    entry=next(row for row in state['catalog']if row['id']=='context.read')
    arguments=deepcopy(operation['arguments']);validate(arguments,entry['input_schema'],'work_review_read.arguments')
    signature=action_signature(state,operation)
    if signature in state['seen_actions']:raise ValueError('PROBLEM_REPEATED_ACTION_WITHOUT_NEW_EVIDENCE')
    state['step']+=1
    bound={'capability':'context.read','arguments':arguments,'role':'Recenzent zakresu pracy',
        'id':state['id']+':step:'+str(state['step']),'focus':'root','origin':'BOUND_WORK_REVIEW_INPUT_PROTOCOL',
        'catalog_digest':state['catalog_digest'],'input_evidence_digest':evidence_digest(state),'signature':signature}
    state['briefs'].append({'step':state['step'],'origin':bound['origin'],'model_call_id':call_id,
        'operation':deepcopy(bound),'epistemic_class':'INFER','authority_effect':'NONE'})
    state['pending']=bound;state['state']='OPERATING';return bound


def reserve_plan_revision(state, operation, call_id):
    """Reserve a validated model amendment on the ordinary operation cursor."""
    if state['pending'] is not None or state['state'] in TERMINAL:
        raise ValueError('PROBLEM_PLAN_REVISION_TRANSITION_STATE')
    if state['step'] >= state['budget']['max_steps']:
        defer(state,'STEP_BUDGET_EXHAUSTED');return None
    if operation.get('capability') not in {'goal.revise','goal.plan','context.read','source.read','source.search'}:
        raise ValueError('PROBLEM_PLAN_REVISION_CAPABILITY')
    entry=next(row for row in state['catalog'] if row['id']==operation['capability'])
    arguments=deepcopy(operation['arguments']);validate(arguments,entry['input_schema'],'plan_revision.arguments')
    state['step']+=1
    bound={'capability':operation['capability'],'arguments':arguments,'role':'Projektant korekty planu',
        'id':state['id']+':step:'+str(state['step']),'focus':'root','origin':'BOUND_PLAN_REVISION_PROTOCOL',
        'catalog_digest':state['catalog_digest'],'input_evidence_digest':evidence_digest(state)}
    bound['signature']=action_signature(state,bound)
    state['briefs'].append({'step':state['step'],'origin':bound['origin'],'epistemic_class':'INFER',
        'operation':deepcopy(bound),'model_call_id':call_id,'signature':bound['signature'],
        'diagnostic':{'status':'MODEL_PLAN_REVISION_RESERVED','authority_effect':'NONE'}})
    state['pending']=bound;state['state']='OPERATING'
    return bound


def submit_candidate(state, artifact_id, *, source_only=True):
    """Reserve the existing result protocol, not a generated reasoning step.

    Called only by the admitted owner after a bound worker produces a source
    candidate. It grants no write authority and bypasses no completion gate.
    The next owner tick performs normal independent review/publication.
    """
    if state['pending'] is not None or state['state'] in TERMINAL:
        raise ValueError('PROBLEM_RESULT_TRANSITION_STATE')
    if state['step'] >= state['budget']['max_steps']:
        defer(state, 'STEP_BUDGET_EXHAUSTED'); return None
    artifact = state['artifacts'][artifact_id]
    if source_only and artifact['kind'] != 'SOURCE_CHANGES': raise ValueError('PROBLEM_SOURCE_ARTIFACT_KIND')
    args = {'artifact_id': artifact_id, 'summary': 'Obserwowany kandydat przekazany do oceny i rozliczenia'}
    entry = next(c for c in state['catalog'] if c['id'] == 'problem.finish')
    validate(args, entry['input_schema'], 'result_transition.arguments')
    state['step'] += 1
    operation = {'capability': 'problem.finish', 'arguments': args, 'role': 'Cykl życia wyniku',
                 'id': state['id'] + ':step:' + str(state['step']), 'focus': 'root',
                 'origin': 'BOUND_RESULT_PROTOCOL', 'catalog_digest': state['catalog_digest'],
                 'input_evidence_digest': evidence_digest(state)}
    operation['signature'] = action_signature(state, operation)
    state['briefs'].append({'step': state['step'], 'origin': 'BOUND_RESULT_PROTOCOL', 'epistemic_class': 'OBS',
        'diagnostic': {'status': 'CANDIDATE_SUBMITTED_FOR_REVIEW',
                       'reason': 'Worker result enters existing checks/review/publication gates'},
        'candidate_digest': digest(artifact)})
    state['pending'] = operation; state['state'] = 'OPERATING'
    return operation


def criteria_status(state):
    """Only exact owner observations can satisfy explicit acceptance criteria."""
    checked = {}
    for row in state['observations']:
        if row['epistemic_class'] not in {'OBS', 'ANCH'} or not observation_current(state,row): continue
        value = row['result']
        if row['operation'].get('capability') != 'evidence.check': continue
        scope = value.get('artifact_digests')
        current = (type(scope) is dict and bool(scope) and all(
            key in state['artifacts'] and digest(state['artifacts'][key]) == pin for key, pin in scope.items()))
        if value.get('status') == 'PASS' and current:
            for criterion in value.get('criterion_ids', []): checked[criterion] = row['id']
    return [{'id': c['id'], 'status': 'PASS' if c['id'] in checked else 'UNKNOWN',
             'evidence_ref': checked.get(c['id'])} for c in state['criteria']]


def blocking_evidence(state, artifact_id):
    from .problem_agenda import historical_failure_resolutions
    historical={row['observation_ref'] for row in historical_failure_resolutions(state,artifact_id)}
    blockers = []
    for row in state['observations']:
        if row['epistemic_class'] not in {'OBS', 'ANCH'} or not observation_current(state,row): continue
        value = row['result']
        if value.get('status') != 'FAIL' or row['id'] in historical: continue
        scope = value.get('artifact_digests') or ({value['artifact_id']: value['artifact_digest']}
                 if value.get('artifact_id') and value.get('artifact_digest') else {})
        if (artifact_id in scope and all(key in state['artifacts'] and digest(state['artifacts'][key]) == pin
                                        for key, pin in scope.items())):
            blockers.append({'observation_ref': row['id'], 'capability': row['operation']['capability'],
                             'result': deepcopy(value)})
    return blockers


def projection(state, *, recent=8):
    """A finite working set with explicit omissions, never the whole archive."""
    return {'goal': state['goal'], 'reference_frame': {'context_digest': state['context_digest'],
                'criteria': state['criteria'], 'source_of_goal': 'OPERATOR'},
            'nodes': deepcopy(list(state['nodes'].values())),
            'capabilities': deepcopy(state['catalog']),
            'recent_observations': deepcopy(state['observations'][-recent:]),
            'last_brief': deepcopy(state['briefs'][-1]) if state['briefs'] else None,
            'artifact_index': [{'id': k, 'kind': v.get('kind'), 'digest': digest(v),
                                'characters': len(canonical(v))} for k, v in state['artifacts'].items()],
            'budget_remaining': {'steps': state['budget']['max_steps'] - state['step'],
                                 'model_calls': state['budget']['max_model_calls'] - state['model_calls']},
            'evidence_digest': evidence_digest(state),
            'projection_policy': 'BOUNDED_INDEX;READ_REFERENCED_CONTENT_WITH_CONTEXT_OR_ARTIFACT_TOOLS',
            'omitted_observation_count': max(0, len(state['observations']) - recent),
            'authority_effect': 'NONE'}


INSTRUCTION = (
    'Rozwiązujesz zadanie operatora przez adaptacyjną pętlę Tygrysa. '
    'Zwróć jeden krótki JSON decision_brief, nie prywatny tok myśli. '
    'focus=id istniejącego PROBLEMU, nie id artefaktu. Nazwy i cele wyników wynikają z zadania operatora. '
    'core={actor,relation,object,order,threshold_or_void,unknown}; '
    'hypothesis, counter_hypothesis i falsifier to różne krótkie teksty. '
    'Opcjonalnie experiment={path,supports:{op,value},refutes:{op,value}} porównuje rzeczywisty wynik operacji '
    'z hipotezą i kontrhipotezą; wynik falsyfikacji zmienia dalszą strategię. '
    'operation={capability,arguments,role} wybiera DOKŁADNIE jedną zdolność z capabilities, '
    'z arguments zgodnym z jej input_schema. subproblems opcjonalnie [{id,goal,parent,kind}]. '
    'Dobierz rolę i kolejne działanie na podstawie obserwacji. Zmieniaj strategię po kontrprzykładzie. '
    'Korzystaj bezpośrednio z istniejącej operacji, jeśli pasuje. capability.compose jest tylko dla brakującej '
    'kompozycji czystych operacji data.aggregate, data.select i text.transform; nie tworzy workflow z zapisami. '
    'Nie zakładaj domeny, istnienia wyniku ani stałego podziału LOCAL/SaaS. '
    'Brak wiedzy pozyskaj, brak zdolności rozwiąż przez odkrycie/kompozycję albo jawny podproblem konstrukcji. '
    'Nie powtarzaj tego samego odczytu bez nowego powodu. Odczytaj potrzebne treści przez narzędzia zamiast żądać całego projektu. '
    'Używaj ścieżek input_context.source_index i dokładnych navigation/read pointers, nie zgaduj plików. '
    'Kod zlecaj source.worker (LOCAL/SAAS) na przypiętych zakresach z repair_frame.pinned_ranges według interfaces. '
    'Nie używaj source.edit jako koordynator i nie odtwarzaj całego pliku w decyzji. '
    'Po source.read użyj zwróconego next_read tylko gdy potrzebujesz dalszego zakresu. '
    'repair_frame.unresolved_obstacles zachowuje błędy nawet po udanym odczycie: usuń przyczynę lub zmień sposób pracy. '
    'aplikacja wiąże hashe i sprawdza kotwice, a wynik wymaga osobnych sprawdzeń i oceny. '
    'working_artifacts to aktualne treści kandydatów. PROPOSED oznacza zachowany szkic: oceń brakujące warunki, '
    'nie twórz ponownie tego samego wyniku i nie zlecaj zmiany już obecnej w szkicu. '
    'Wyniki modeli są INFER; faktów i wykonania nie deklaruj w tekście. '
    'artifact.propose tworzy wynik danych lub raportu, nie implementację źródeł. '
    'Nie wpisuj value.changes jako koordynator; implementację zleć source.worker. '
    'evidence.check sprawdza jawne predykaty na aktualnych bajtach kandydata, a nie zapis plików. '
    'problem.finish zachowuje wynik oraz osobny stan dowodów. problem.defer wymaga konkretnego brakującego wejścia. '
    'Pełny cel obowiązuje; wykonanie, dowód i dostępność są odrębne. '
    'Nie cytuj poprzedniego briefu. Zwróć kompletny JSON.')
