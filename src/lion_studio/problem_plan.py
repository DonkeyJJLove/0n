"""Initial model result groups lowered to the existing canonical goal agenda.

This is a representation compiler, not an agenda, scheduler or authority.
Evidence belongs to its enclosing result; models never invent an evidence
container or executable obligation identity. No source is accessed here.
"""
from copy import deepcopy
import re

from . import problem_agenda, problem_workspace
from .store import canonical, digest

POLICY = 'INITIAL_GOAL_PLAN_GROUPS_V1'
LIMIT = problem_agenda.LIMIT
MAX_BYTES = 96000
MAX_GROUPS = LIMIT // 2
MAX_CHILDREN = 8
IDENTIFIER = r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}$'


class PlanCompilationError(ValueError):
    def __init__(self, code, path='arguments', **details):
        self.diagnostic = {'schema': 'lion.initial-goal-plan-diagnostic/v1',
            'code': code, 'field_path': path, 'authority_effect': 'NONE',
            'automatic_retry': False, **details}
        super().__init__(code + ': ' + path)


def _fail(code, path='arguments', **details):
    raise PlanCompilationError(code, path, **details)


def _literal_id(value):
    return type(value) is str and 1 <= len(value) <= 100 and bool(value.strip()) and '\0' not in value


def _subject(path):
    if type(path) is not str or not path.startswith('/') or len(path) < 2:
        return None
    raw = path[1:].split('/')[0]
    if re.search(r'~(?![01])', raw):
        return None
    return raw.replace('~1', '/').replace('~0', '~')


def bind(state):
    """Freeze this initial planning representation against its current owner.

    Read-only observations may grow without altering this representation.
    Goal, scope, output contracts, existing artifacts or agenda changes make
    an older binding stale. The caller still owns exact call correlation.
    """
    if not problem_agenda.enabled(state):
        _fail('PROBLEM_PLAN_POLICY_REQUIRED', 'acceptance_policy')
    if not problem_agenda.view(state)['planning_required']:
        _fail('PROBLEM_PLAN_INITIAL_ONLY', 'goal_agenda')
    protocols = problem_workspace.output_protocols(state)
    data_ids = protocols['data_output_ids']
    source_ids = protocols['source_changes_output_ids']
    if set(data_ids) & set(source_ids):
        _fail('PROBLEM_PLAN_FROZEN_OUTPUT_PROTOCOL_CONFLICT', 'criteria')
    if len(source_ids) > 1:
        _fail('PROBLEM_PLAN_MULTIPLE_FROZEN_SOURCE_OUTPUTS', 'criteria')
    workflow = (state.get('source_workflow') or {}).get('artifact_id')
    explicit = state.get('context', {}).get('operator_context', {}).get('artifact_id')
    if workflow is not None and not _literal_id(workflow):
        _fail('PROBLEM_PLAN_BOUND_SOURCE_ID', 'source_workflow.artifact_id')
    if source_ids and workflow and source_ids[0] != workflow:
        _fail('PROBLEM_PLAN_BOUND_SOURCE_OUTPUT_MISMATCH', 'source_workflow.artifact_id')
    source_id = (source_ids[0] if source_ids else workflow or
                 (explicit if _literal_id(explicit) and explicit not in data_ids else 'implementation'))
    if not _literal_id(source_id) or any(not _literal_id(key) for key in data_ids):
        _fail('PROBLEM_PLAN_FROZEN_OUTPUT_ID', 'criteria')
    if workflow in data_ids:
        _fail('PROBLEM_PLAN_SOURCE_DATA_COLLISION', 'source_workflow.artifact_id')
    criteria = {}
    for row in state.get('criteria', []):
        subject = _subject((row.get('check') or {}).get('path'))
        if subject is not None:
            criteria.setdefault(subject, []).append(row['id'])
    value = {'policy': POLICY, 'problem_id': state['id'],
        'goal_digest': digest(state['goal']), 'criteria_digest': digest(state.get('criteria', [])),
        'catalog_digest': digest(state.get('catalog', [])),
        'declared_catalog_digest': state.get('catalog_digest'),
        'context_digest': digest(state.get('context', {})),
        'source_root_digest': digest(state.get('source_root_binding')),
        'agenda_digest': digest(state.get('goal_agenda')), 'planning_required': True,
        'artifact_inventory_digest': digest(state.get('artifacts', {})),
        'source_artifact_id': source_id,
        'source_id_is_reserved': bool(source_ids or workflow),
        'source_enabled': state.get('delivery_mode')=='SOURCE_CHANGE' or not (data_ids and not source_ids),
        'data_artifact_ids': list(data_ids),
        'criterion_ids_by_artifact': criteria, 'max_canonical_rows': LIMIT,
        'qualification': 'INITIAL_REPRESENTATION_ONLY;NO_EVIDENCE_OR_AUTHORITY'}
    if state.get('delivery_mode'):value['delivery_mode']=state['delivery_mode']
    value['binding_digest'] = digest(value)
    return value


def _object(properties, required=None):
    return {'type': 'object', 'properties': properties,
        'required': list(properties) if required is None else list(required), 'additionalProperties': False}


def _array(items, minimum=0, maximum=MAX_CHILDREN):
    return {'type': 'array', 'items': items, 'minItems': minimum, 'maxItems': maximum}


def _text(maximum):
    return {'type': 'string', 'minLength': 1, 'maxLength': maximum}


def _evidence_schema(criterion_ids):
    properties = {'description': _text(1200)}
    if criterion_ids:
        properties['criterion_ids'] = _array({'type': 'string', 'enum': list(criterion_ids)}, 1, 32)
    return _object(properties, ['description'])


def empty_data_default(binding):
    """Source-only delivery can omit an unused independent data-output list."""
    return binding.get('delivery_mode') == 'SOURCE_CHANGE' and not binding['data_artifact_ids']


def port_view(state):
    """The active initial model grammar, distinct from the public owner port."""
    if not problem_agenda.enabled(state) or state.get('goal_agenda') is not None:
        return None
    from .problem_recovery import compact_schema
    try:
        binding = bind(state)
    except PlanCompilationError as exc:
        return {'status':'UNAVAILABLE','diagnostic':deepcopy(exc.diagnostic),'authority_effect':'NONE'}
    return {'binding_digest':binding['binding_digest'], 'schema':compact_schema(schema(binding)),
        'qualification':'INITIAL_MODEL_GROUPS;PUBLIC_CATALOG_IS_DIFFERENT_OWNER_ARGUMENTS;NO_AUTHORITY'}


def schema(binding):
    """Bounded provider grammar; it is not the public goal.plan port."""
    if type(binding) is not dict or binding.get('policy') != POLICY:
        _fail('PROBLEM_PLAN_BINDING_REQUIRED', 'binding')
    source_id = binding['source_artifact_id']
    criteria = binding['criterion_ids_by_artifact']
    work = _object({'description': _text(1200), 'paths': _array(
        {**_text(1000), 'pattern': r'^[^/\\:][^\\:]*$'}, 1, 8)})
    source = _object({'work': _array(work, 1),
        'evidence': _array(_evidence_schema(criteria.get(source_id, [])), 1)})
    choices = []
    frozen_data = binding['data_artifact_ids']
    subjects = frozen_data or [None]
    for subject in subjects:
        identifier = {'type': 'string', 'enum': [subject]} if subject is not None else {**_text(100), 'pattern': IDENTIFIER}
        choices.append(_object({'artifact_id': identifier,
            'work': _array(_object({'description': _text(1200)}), 1),
            'evidence': _array(_evidence_schema(criteria.get(subject, []) if subject is not None else
                sorted({key for identifiers in criteria.values() for key in identifiers})), 1)}))
    data_item = choices[0] if len(choices) == 1 else {'oneOf': choices}
    data_only = _object({'source': {'type': 'null'}, 'data': _array(data_item, 1, MAX_GROUPS)})
    if not binding['source_enabled']:
        return data_only
    source_result=_object({'source':source,'data':_array(data_item,0,MAX_GROUPS-1)},
        ['source'] if empty_data_default(binding) else None)
    return source_result if binding.get('delivery_mode')=='SOURCE_CHANGE' else {'oneOf':[source_result,data_only]}


def _keys(value, required, optional, path):
    if type(value) is not dict:
        _fail('PROBLEM_PLAN_OBJECT_REQUIRED', path)
    if any(type(key) is not str for key in value):
        _fail('PROBLEM_PLAN_FIELD_NAME', path)
    if set(required) - value.keys():
        _fail('PROBLEM_PLAN_FIELD_REQUIRED', path, missing_fields=sorted(set(required) - value.keys()))
    if set(value) - set(required) - set(optional):
        _fail('PROBLEM_PLAN_EXTRA_FIELDS', path, unexpected_fields=sorted(set(value) - set(required) - set(optional)))


def _items(value, path, minimum=1, maximum=MAX_CHILDREN):
    if type(value) is not list or not minimum <= len(value) <= maximum:
        _fail('PROBLEM_PLAN_ARRAY_BOUNDS', path, minimum=minimum, maximum=maximum)
    return value


def _description(value, path):
    if type(value) is not str or not value.strip() or len(value) > 1200 or '\0' in value:
        _fail('PROBLEM_PLAN_DESCRIPTION', path)
    return value


def _row_id(subject, representation, role, index):
    return 'plan:' + digest([subject, representation])[:32] + ':' + role + ':' + str(index)


def compile(state, arguments, binding):
    """Return canonical arguments and an INFER receipt without mutating state.

    The returned rows are independently checked by the existing goal.plan
    reducer on a copy. Normal owner admission/adoption remains necessary.
    """
    try:
        current_binding = bind(state)
    except PlanCompilationError:
        _fail('PROBLEM_PLAN_STALE_BINDING', 'binding')
    if type(binding) is not dict or binding != current_binding:
        _fail('PROBLEM_PLAN_STALE_BINDING', 'binding')
    try:
        raw = canonical(arguments)
    except (TypeError, ValueError, RecursionError):
        _fail('PROBLEM_PLAN_JSON_REQUIRED')
    if len(raw.encode('utf-8')) > MAX_BYTES:
        _fail('PROBLEM_PLAN_INPUT_BUDGET')
    defaulted = empty_data_default(binding) and 'data' not in arguments
    _keys(arguments, ['source'] if empty_data_default(binding) else ['source','data'],
        ['data'] if empty_data_default(binding) else [], 'arguments')
    source, data = arguments['source'], arguments.get('data', [])
    _items(data, 'data', 0, MAX_GROUPS - 1 if source is not None else MAX_GROUPS)
    if source is None and binding.get('delivery_mode')=='SOURCE_CHANGE':
        _fail('PROBLEM_PLAN_SOURCE_RESULT_REQUIRED','source')
    if source is None and not data:
        _fail('PROBLEM_PLAN_RESULT_REQUIRED')
    if source is not None and not binding['source_enabled']:
        _fail('PROBLEM_PLAN_SOURCE_PORT_UNAVAILABLE', 'source')
    rows, subjects = [], set()

    def group(value, subject, representation, location):
        _keys(value, ['work', 'evidence'], [], location)
        work = _items(value['work'], location + '.work')
        evidence = _items(value['evidence'], location + '.evidence')
        parent_ids = []
        for index, item in enumerate(work):
            here = location + '.work/' + str(index)
            _keys(item, ['description', 'paths'] if representation == 'SOURCE_CHANGES' else ['description'], [], here)
            row = {'id': _row_id(subject, representation, 'work', index), 'kind': 'IMPLEMENTATION',
                'artifact_id': subject, 'description': _description(item['description'], here + '.description')}
            if representation == 'SOURCE_CHANGES':
                paths = _items(item['paths'], here + '.paths', 1, 8)
                if any(type(path) is not str for path in paths):
                    _fail('PROBLEM_PLAN_SOURCE_PATH', here + '.paths')
                if len(set(paths)) != len(paths):
                    _fail('PROBLEM_PLAN_DUPLICATE_PATH', here + '.paths')
                try:
                    problem_agenda._paths(paths)
                except ValueError as exc:
                    _fail('PROBLEM_PLAN_SOURCE_PATH', here + '.paths', owner_reason=str(exc))
                row['paths'] = deepcopy(paths)
            rows.append(row); parent_ids.append(row['id'])
        allowed = binding['criterion_ids_by_artifact'].get(subject, [])
        for index, item in enumerate(evidence):
            here = location + '.evidence/' + str(index)
            _keys(item, ['description'], ['criterion_ids'], here)
            row = {'id': _row_id(subject, representation, 'evidence', index), 'kind': 'EVIDENCE',
                'artifact_id': subject, 'description': _description(item['description'], here + '.description'),
                'depends_on': list(parent_ids)}
            if 'criterion_ids' in item:
                identifiers = _items(item['criterion_ids'], here + '.criterion_ids', 1, 32)
                if any(type(key) is not str for key in identifiers) or len(set(identifiers)) != len(identifiers):
                    _fail('PROBLEM_PLAN_CRITERION_REFERENCES', here + '.criterion_ids')
                if not set(identifiers) <= set(allowed):
                    _fail('PROBLEM_PLAN_FOREIGN_CRITERION', here + '.criterion_ids')
                row['criterion_ids'] = list(identifiers)
            rows.append(row)

    if source is not None:
        source_id = binding['source_artifact_id']
        subjects.add(source_id)
        group(source, source_id, 'SOURCE_CHANGES', 'source')
    for index, item in enumerate(data):
        location = 'data/' + str(index)
        _keys(item, ['artifact_id', 'work', 'evidence'], [], location)
        subject = item['artifact_id']
        frozen = binding['data_artifact_ids']
        if (not _literal_id(subject) or (subject not in frozen if frozen else re.fullmatch(IDENTIFIER, subject) is None)):
            _fail('PROBLEM_PLAN_DATA_OUTPUT_ID', location + '.artifact_id')
        if subject in subjects:
            _fail('PROBLEM_PLAN_DUPLICATE_OUTPUT', location + '.artifact_id')
        if binding['source_id_is_reserved'] and subject == binding['source_artifact_id']:
            _fail('PROBLEM_PLAN_SOURCE_DATA_COLLISION', location + '.artifact_id')
        subjects.add(subject)
        group({key: item[key] for key in ('work', 'evidence')}, subject, 'DATA', location)
    if len(rows) > LIMIT:
        _fail('PROBLEM_PLAN_CANONICAL_ROW_BUDGET', canonical_rows=len(rows), maximum=LIMIT)
    if len({row['id'] for row in rows}) != len(rows):
        _fail('PROBLEM_PLAN_CANONICAL_ID_COLLISION')
    canonical_arguments = {'obligations': rows}
    # Reuse the actual owner gates without adopting the proposal or creating
    # observations. This compiler cannot mark any requirement satisfied.
    problem_agenda.plan(deepcopy(state), canonical_arguments)
    receipt = {'schema': 'lion.initial-goal-plan-compilation/v1', 'policy': POLICY,
        'binding_digest': binding['binding_digest'], 'raw_packet_digest': digest(arguments),
        'canonical_arguments_digest': digest(canonical_arguments),
        'canonical_obligation_ids': [row['id'] for row in rows],
        'result_artifact_ids': sorted(subjects), 'epistemic_class': 'INFER',
        'authority_effect': 'NONE', 'execution_effect': 'NONE', 'goal_verified': False,
        'qualification': 'REPRESENTATION_LOWERING_ONLY;NORMAL_GOAL_PLAN_ADMISSION_AND_EVIDENCE_REQUIRED'}
    if defaulted:receipt['defaults_applied']={'data':[]}
    return canonical_arguments, receipt
