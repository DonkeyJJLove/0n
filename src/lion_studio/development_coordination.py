"""Source-specific obligation and evidence continuity for Studio development.

This adapter owns no scheduler, model, filesystem writes or authority. The
existing BranchDevelopment registry owns these records. A successor is a new
program requiring a new explicit owner start; source bytes are provided by the
fixed-root SourceWorkspace. Novelty is a finite repetition guard, not proof of
completion or model comprehension. The four-part defer projection follows the
operational distinction in TIGER without claiming to implement its full theory.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import PurePosixPath
import re

from .store import ConflictError, digest

PROFILE = 'SOURCE_COORDINATION_V1'
SCHEMA = 'lion.development-coordination/v1'
MAX_GENERATIONS = 8
PLANNING_STRATEGIES = {'DEFAULT', 'DECOMPOSE_REQUIRED_CONTEXT'}
BUDGET_NEED = 'LOCAL_INPUT_BUDGET_OR_TASK_DECOMPOSITION'
KINDS = ('INPUT_FILE', 'READ_RANGE', 'CAPABILITY', 'VERIFICATION',
         'OUTPUT_ARTIFACT', 'INTENT_AMBIGUITY', 'UNCLASSIFIED')
NEED_STATES = {'NEEDS_SOURCE', 'NEEDS_CAPABILITY', 'NEEDS_VERIFICATION', 'NEEDS_DECISION', 'DEFERRED'}
SUCCESSOR_STATES = NEED_STATES | {'OUTLINE_BLOCKED', 'OUTLINE_OUTCOME_UNKNOWN', 'PLAN_READY', 'CHANGES_PREPARED', 'CANCELLED', 'REJECTED',
                                'TIMED_OUT', 'CHANGES_APPLIED', 'WORKER_FAILED'}
QUALIFICATION = 'SOURCE_PROJECTION_COORDINATION;NO_AUTHORITY_OR_COMPLETION_PROOF'


def need_schema():
    string = {'type': 'string', 'minLength': 1, 'maxLength': 1200}
    return {'type': 'array', 'maxItems': 32, 'items': {'type': 'object', 'properties': {
        'kind': {'type': 'string', 'enum': list(KINDS)}, 'reason': string,
        'path': {'type': 'string', 'minLength': 1, 'maxLength': 1000},
        'sha256': {'type': 'string', 'minLength': 64, 'maxLength': 64},
        'start_line': {'type': 'integer', 'minimum': 1, 'maximum': 10000000},
        'end_line': {'type': 'integer', 'minimum': 1, 'maximum': 10000000},
        'symbol': string, 'capability': string, 'predicate': string,
        'destination': {'type': 'string', 'enum': ['FILE', 'STDOUT', 'STDERR', 'UI', 'UNSPECIFIED']}},
        'required': ['kind', 'reason'], 'additionalProperties': False}}


def _path(value):
    if (type(value) is not str or not value or len(value) > 1000 or value != value.strip()
            or '\\' in value or ':' in value or value.startswith('/')
            or any(ord(c) < 32 or ord(c) == 127 for c in value)
            or any(p in {'', '.', '..'} for p in value.split('/')) or str(PurePosixPath(value)) != value):
        raise ValueError('COORDINATION_CANONICAL_RELATIVE_PATH')
    return value


def _hash(value):
    if type(value) is not str or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('COORDINATION_SHA256')
    return value


def _line_count(text):
    # Share physical CR/LF source coordinates with the source projection owner.
    from .development_sources import _source_lines
    return len(_source_lines(text))


def _ranges(values):
    if type(values) is not list or len(values) > 4096:
        raise ValueError('COORDINATION_RANGES')
    out = []
    for start, end in sorted(values):
        if type(start) is not int or type(end) is not int or not 1 <= start <= end <= 10000000:
            raise ValueError('COORDINATION_RANGE')
        if out and start <= out[-1][1] + 1:
            out[-1][1] = max(end, out[-1][1])
        else:
            out.append([start, end])
    return out


def normalize_needs(needs, run=None):
    """Validate typed obligations; prose stays explicitly unclassified."""
    from .communication_contracts import validate
    validate(needs, need_schema(), 'coordination.needs')
    if type(run) is list:
        run = {'source_pins': run}
    pins = {p['path']: p['sha256'] for p in (run or {}).get('source_pins', [])}
    baseline = (run or {}).get('source_baseline', {})
    result = {}
    for index, raw in enumerate(needs):
        item = deepcopy(raw); kind = item['kind']
        if 'path' in item:
            _path(item['path'])
        if 'sha256' in item:
            _hash(item['sha256'])
        if (kind in {'INPUT_FILE', 'READ_RANGE'} or item.get('destination') == 'FILE') and 'path' not in item:
            raise ValueError('COORDINATION_NEED_PATH: needs/' + str(index) + ' (' + kind + ') requires path')
        if item.get('destination') and kind != 'OUTPUT_ARTIFACT':
            raise ValueError('COORDINATION_OUTPUT_DESTINATION_KIND: needs/' + str(index))
        if item.get('destination') in {'STDOUT', 'STDERR', 'UI'} and 'path' in item:
            raise ValueError('COORDINATION_OUTPUT_DESTINATION_PATH_CONFLICT: needs/' + str(index))
        if kind == 'INPUT_FILE' and item['path'] in pins:
            # File identity is already available. Ask for its content, not for
            # another candidate selection containing the identical file.
            item['kind'] = kind = 'READ_RANGE'
            item.setdefault('start_line', 1)
            item.setdefault('end_line', _line_count(baseline.get(item['path'], '')))
        if kind == 'READ_RANGE':
            if ('start_line' in item) != ('end_line' in item):
                raise ValueError('COORDINATION_NEED_RANGE_PAIR')
            if 'start_line' in item:
                _ranges([[item['start_line'], item['end_line']]])
            elif not item.get('symbol'):
                raise ValueError('COORDINATION_NEED_RANGE_OR_SYMBOL')
            if item['path'] in pins:
                if item.get('sha256') and item['sha256'] != pins[item['path']]:
                    item['reason'] = 'SOURCE_CHANGED: ' + item['reason'][:1100]
                    if item.get('symbol'):
                        item.pop('start_line', None); item.pop('end_line', None)
                        item['sha256'] = pins[item['path']]
                    # Absolute lines alone are stale. Keep their old hash so
                    # the projector reports SOURCE_CHANGED rather than reading
                    # unrelated current lines as if they fulfilled this need.
                else:
                    item['sha256'] = pins[item['path']]
        if kind == 'CAPABILITY' and not item.get('capability'):
            raise ValueError('COORDINATION_NEED_CAPABILITY')
        if kind in {'INTENT_AMBIGUITY', 'UNCLASSIFIED', 'VERIFICATION'} and not item.get('predicate'):
            item['predicate'] = item['reason']
        semantic = {k: v for k, v in item.items() if k != 'reason'}
        item['need_id'] = digest(semantic)
        result[item['need_id']] = item
    return [result[key] for key in sorted(result)]


def _public_needs(needs):
    return [{k: v for k, v in n.items() if k != 'need_id'} for n in needs]


def planning_strategy(body):
    strategy = body.get('planning_strategy', 'DEFAULT')
    if type(strategy) is not str or strategy not in PLANNING_STRATEGIES:
        raise ValueError('COORDINATION_PLANNING_STRATEGY')
    return strategy


def precursor(owner, body):
    identifier = body.get('predecessor_id')
    if identifier is None:
        return None
    if type(identifier) is not str or not 1 <= len(identifier) <= 100 or identifier == body.get('id'):
        raise ValueError('COORDINATION_PREDECESSOR_ID')
    previous = deepcopy(owner._load(identifier)['payload'])
    if previous['state'] not in SUCCESSOR_STATES:
        raise ConflictError('COORDINATION_PREDECESSOR_NOT_TERMINAL')
    if previous.get('description', '').strip() != body.get('description', '').strip():
        raise ConflictError('COORDINATION_PREDECESSOR_GOAL_CHANGED')
    from .development_references import reference_identity
    def identity(ref):
        return reference_identity(getattr(owner, 'model', None), ref)
    if identity(previous.get('reference')) != identity(body.get('ref')):
        raise ConflictError('COORDINATION_PREDECESSOR_SUBJECT_CHANGED')
    return previous


def _legacy_needs(previous):
    existing = (previous.get('coordination', {}).get('needs') or previous.get('needs')
                or (previous.get('task_outline') or {}).get('normalized_needs'))
    if existing:
        return normalize_needs(_public_needs(existing), previous)
    plan = previous.get('result') or {}
    typed = plan.get('needs')
    if typed:
        return normalize_needs(typed, previous)
    unknowns = plan.get('unknowns') or previous.get('source_gap', {}).get('missing') or []
    return normalize_needs([{'kind': 'UNCLASSIFIED', 'reason': str(x)[:1200],
                             'predicate': str(x)[:1200]} for x in unknowns[:32]], previous)


def source_requirements(owner, body):
    previous = precursor(owner, body)
    if previous is None:
        return []
    requirements = _legacy_needs(previous)
    # These are requirements, not reusable coverage. Rebind to the actual bytes
    # captured for the new preview; changed content never inherits old ranges.
    for need in requirements:
        if need['kind'] == 'INPUT_FILE':
            try:
                current = owner.source.read(need['path'])
            except (ValueError, OSError):
                continue
            need.update(kind='READ_RANGE', start_line=1, end_line=_line_count(current['text']))
            need.setdefault('sha256', current['sha256'])
        if need['kind'] == 'READ_RANGE':
            try:
                current = owner.source.read(need['path'])
            except (ValueError, OSError):
                continue
            if need.get('sha256') and need['sha256'] != current['sha256']:
                need['reason'] = 'SOURCE_CHANGED: ' + need['reason'][:1100]
                if need.get('symbol'):
                    need.pop('start_line', None); need.pop('end_line', None)
                    need['sha256'] = current['sha256']
            else:
                need['sha256'] = current['sha256']
    return _public_needs([n for n in requirements if n['kind'] == 'READ_RANGE'])


def retained_selection(owner, body, seeds):
    previous = precursor(owner, body)
    explicit = body.get('source_selection')
    supplied = explicit if explicit is not None else seeds
    out = {p['path']: {'path': p['path'], 'sha256': p['sha256']} for p in supplied}
    if previous:
        retained = deepcopy(previous['source_pins'])
        if explicit is None:
            for need in _legacy_needs(previous):
                if need['kind'] in {'INPUT_FILE', 'READ_RANGE'} and need['path'] not in {p['path'] for p in retained}:
                    try:
                        current = owner.source.read(need['path'])
                    except (ValueError, OSError):
                        continue
                    if not current.get('readonly'):
                        retained.append({'path': need['path'], 'sha256': current['sha256']})
        for pin in retained:
            path = pin['path']
            if explicit is not None and path not in out:
                raise ConflictError('COORDINATION_REQUIRED_SOURCE_DROPPED: ' + path)
            if explicit is None:
                current = owner.source.read(path)
                if current.get('readonly'):
                    raise ConflictError('COORDINATION_REQUIRED_SOURCE_READONLY: ' + path)
                out[path] = {'path': path, 'sha256': current['sha256']}
    if len(out) > 16:
        raise ValueError('COORDINATION_SOURCE_SCOPE_BUDGET')
    return list(out.values())


def planning_coverage(files):
    """Coverage is exact supplied planning slices, never a model read claim."""
    rows = []
    for row in files:
        _path(row['path']); _hash(row['sha256'])
        part = row.get('context_window') or {}
        windows = row.get('context_windows')
        if windows is None:
            windows = part.get('ranges')
        if windows is None:
            windows = [part] if part.get('start_line') else []
        pairs = []
        for window in windows:
            if type(window) is dict:
                pairs.append([window['start_line'], window['end_line']])
            else:
                pairs.append(window)
        if not row.get('context_window') and 'content' in row:
            pairs = [[1, _line_count(row['content'])]]
        rows.append({'path': row['path'], 'sha256': row['sha256'], 'ranges': _ranges(pairs),
                     'projection_sha256': sha256(row.get('content', '').encode('utf-8')).hexdigest(),
                     'qualification': 'SUPPLIED_PLANNING_BYTES_NOT_MODEL_COMPREHENSION'})
    return sorted(rows, key=lambda x: x['path'])


def _semantic_needs(needs):
    # Reason wording and generated IDs cannot manufacture a new observation.
    return sorted([{k: v for k, v in n.items() if k not in {'reason', 'need_id'}} for n in needs], key=digest)


def relevant_capabilities(needs, registry):
    result = []
    for need in needs:
        name = need.get('capability')
        if not name:
            continue
        key = name.casefold()
        value = registry.get(key)
        known = key in registry and isinstance(value, (str, bool, int))
        files = [r for r in registry.get('files', []) if r['path'] == need.get('path')]
        matching = name in registry.get('registered_behavioral_runners', [])
        if not files and not need.get('path'):
            matching = matching or any(name == r.get('static_checker') or name == r.get('behavioral_runner')
                                       for r in registry.get('files', []))
        result.append({'capability': name, 'value': value if known else 'REGISTERED' if matching else 'UNREGISTERED',
                       'policy': registry.get('policy'),
                       'files': [{k: r[k] for k in ('path', 'replace_existing', 'static_checker', 'behavioral_runner') if k in r}
                                 for r in files]})
    return sorted(result, key=digest)


def _planning_capabilities(needs, capabilities, strategy, max_tasks):
    if any(n.get('capability') == BUDGET_NEED for n in needs):
        from .development_worker import worker_input_contract
        for row in capabilities:
            if row['capability'] == BUDGET_NEED:
                row['planning_constraints'] = {'strategy': strategy, 'max_tasks': max_tasks,
                    'local_input_contract': worker_input_contract(),
                    'qualification': 'NEW_PLANNING_CONSTRAINT_NOT_EXECUTOR_OR_COMPLETION_PROOF'}
    return capabilities


def _prior_preflight(previous):
    result = []
    for task, item in (previous or {}).get('worker_input_preflight', {}).items():
        result.append({'task_id': task, **{k: deepcopy(item[k]) for k in ('status', 'reason', 'metrics') if k in item}})
    return result[:8]


def evidence_fingerprint(goal, needs, pins, coverage, capability_evidence=None):
    """Ignore changes unrelated to a named unresolved obligation."""
    pinned = {p['path']: p['sha256'] for p in pins}
    by_path = {r['path']: r for r in coverage}
    relevant = {n['path'] for n in needs if 'path' in n}
    if not needs:
        relevant = set(pinned)
    evidence = []
    for path in sorted(relevant):
        row = by_path.get(path, {})
        current = pinned.get(path)
        evidence.append({'path': path, 'sha256': current,
                         'ranges': row.get('ranges', []) if row.get('sha256') == current else []})
    return digest({'goal': goal.strip(), 'needs': _semantic_needs(needs), 'evidence': evidence,
                   'capabilities': capability_evidence or []})


def _defer(reason, coordination, needs):
    return {'reason': reason, 'missing_artifact': deepcopy(needs) or 'NEW_REQUIRED_EVIDENCE',
            'resume_state': {k: deepcopy(coordination[k]) for k in ('lineage_root', 'generation', 'fingerprint')},
            'next_step': ('Rozstrzygnij wskazaną potrzebę albo dostarcz nowy wymagany zakres lub wykonawcę. '
                          'Nowy identyfikator misji ani dodatkowy niepowiązany plik nie zmienia dowodów. '
                          'Nowy cel przygotuj jako oddzielne zadanie bez poprzednika.')}


def _lineage_members(owner, root):
    found = []
    offset = 0
    while True:
        page = owner.registry.query(kind='BRANCH_DEVELOPMENT_REQUEST', limit=500, offset=offset)
        for row in page['items']:
            candidate = owner.registry.get(row['id'])['artifact']['payload']
            if candidate.get('coordination', {}).get('lineage_root') == root:
                found.append(candidate)
        if not page.get('has_more'):
            return found
        offset += 500


def prepare_coordination(owner, body, pins, planning_files, *, outline_input_contract=None, outline_format_contract=None, interpretation_contract=None, capability_phase_contract=None):
    strategy = planning_strategy(body)
    previous = precursor(owner, body)
    inherited = _legacy_needs(previous) if previous else []
    current_run = {'source_pins': pins, 'source_baseline': {
        p['path']: owner.source.read(p['path'])['text'] for p in pins}}
    needs = normalize_needs(_public_needs(inherited), current_run)
    coverage = planning_coverage(planning_files)
    root = previous.get('coordination', {}).get('lineage_root', previous['id']) if previous else body['id']
    members = _lineage_members(owner, root) if previous else []
    generation = max([m.get('coordination', {}).get('generation', 1) for m in members] +
                     ([previous.get('coordination', {}).get('generation', 1)] if previous else [0])) + 1
    fingerprints = []
    for member in members:
        c = member.get('coordination', {})
        fingerprints.extend(c.get('fingerprints', []))
        if c.get('fingerprint'):
            fingerprints.append(c['fingerprint'])
    if previous and previous.get('coordination', {}).get('fingerprint'):
        fingerprints.append(previous['coordination']['fingerprint'])
    # Legacy predecessors still get a real finite baseline; importing their
    # unknown prose does not silently turn it into a source-acquisition request.
    if previous and not previous.get('coordination'):
        fingerprints.append(evidence_fingerprint(previous['description'], inherited, previous['source_pins'],
                            planning_coverage(previous.get('planning_data', {}).get('source_package', []))))
    from .development_capabilities import capability_registry
    capabilities = _planning_capabilities(needs,
        relevant_capabilities(needs, capability_registry(pins, body['description'], current_run['source_baseline'])),
        strategy, (body.get('budget') or {}).get('max_tasks', 4))
    if previous:
        from .development_cad_verification import failure_handoff
        failure = failure_handoff(previous)
        if failure and set(failure['obligation_ids']) & {n['need_id'] for n in needs}:
            capabilities.append({'capability': 'CAD_VERIFICATION_EVIDENCE',
                'candidate_digest': failure['candidate_digest'], 'evidence_digest': failure['evidence_digest'],
                'obligation_ids': failure['obligation_ids'],
                'qualification': 'MEASURED_FAILURE_FOR_NEW_PROPOSAL;NOT_NEW_EXECUTOR_OR_PASS', 'authority_effect': 'NONE'})
    # A larger, owner-supplied character ceiling is new capability evidence,
    # not evidence that the prompt fits, a model ran, or permission was granted.
    if previous and outline_input_contract is not None:
        from .development_input_limits import outline_input_contract as current_contract
        if outline_input_contract != current_contract():
            raise ValueError('LOCAL_OUTLINE_INPUT_CONTRACT_CHANGED')
        measured = previous.get('outline_preflight') or {}
        old_limit = measured.get('metrics', {}).get('limit_characters')
        if (measured.get('status') == 'BLOCKED' and measured.get('reason') == 'LOCAL_OUTLINE_INPUT_BUDGET'
                and type(old_limit) is int and 0 < old_limit <= outline_input_contract['prompt_characters']):
            name = 'LOCAL_OUTLINE_INPUT_BUDGET_OR_CONTEXT_SELECTION'
            capabilities = [row for row in capabilities if row.get('capability') != name]
            # The evidence identity is stable across generations. Repeating the
            # same ceiling must not create another apparent capability upgrade.
            capabilities.append({'capability': name, 'value': outline_input_contract['prompt_characters'],
                'successor_contract': deepcopy(outline_input_contract),
                'qualification': 'LARGER_INPUT_CEILING_ONLY;EXACT_PROMPT_AND_PROVIDER_TOKENS_STILL_REQUIRE_ADMISSION',
                'authority_effect': 'NONE'})
    format_upgrade=None
    interpretation_upgrade=None
    capability_upgrade=None
    if previous and capability_phase_contract is not None:
        from .development_capability_phases import contract as phase_contract,upgrade_proof
        if capability_phase_contract!=phase_contract():raise ValueError('DEVELOPMENT_CAPABILITY_PHASE_CONTRACT_CHANGED')
        capability_upgrade=upgrade_proof(previous)
        if capability_upgrade:
            capabilities.append({'capability':'PHASED_CAPABILITY_REQUIREMENTS',**capability_upgrade})
    if previous and interpretation_contract is not None:
        from .development_task_interpretation import contract as interpretation_policy, upgrade_proof
        if interpretation_contract!=interpretation_policy():raise ValueError('DEVELOPMENT_INTERPRETATION_CONTRACT_CHANGED')
        interpretation_upgrade=upgrade_proof(previous)
        if interpretation_upgrade:
            capabilities.append({'capability':'CONTEXTUAL_TASK_INTERPRETATION',**interpretation_upgrade})
    if previous and outline_format_contract is not None:
        from .development_outline_format import contract as format_contract, upgrade_proof
        if outline_format_contract!=format_contract():raise ValueError('LOCAL_OUTLINE_FORMAT_CONTRACT_CHANGED')
        proof=upgrade_proof(previous)
        if proof:
            # Keep this evidence identity stable on repeated preparations so
            # it cannot manufacture an endless succession of format retries.
            format_upgrade=proof
            capabilities.append({'capability':'LOCAL_OUTLINE_FORMAT_CONTRACT',**proof})
    contract_upgrade=None
    if previous:
        from .development_outline_recovery import _legacy_reference
        from .development_outline import RECOVERY_POLICY,ATTEMPT_TOKENS,compact_outline_schema
        proof=_legacy_reference(owner,previous)
        prior_upgrade=any(m.get('coordination',{}).get('contract_upgrade',{}).get('predecessor_id')==previous['id'] for m in members)
        if proof and previous.get('outline_historical_readback')==proof and not prior_upgrade:
            contract_digest=digest({'policy':RECOVERY_POLICY,'phases':['LOCAL_OUTLINE','LOCAL_OUTLINE_REPAIR'],
                'output_token_schedule':ATTEMPT_TOKENS,'schema':compact_outline_schema()})
            contract_upgrade={'predecessor_id':previous['id'],'predecessor_policy':previous.get('outline_policy'),
                'predecessor_program_digest':previous.get('program',{}).get('canonical_source_digest'),
                'successor_policy':RECOVERY_POLICY,'successor_contract_digest':contract_digest,
                'routing_proof_digest':digest(proof),
                'qualification':'ONE_KNOWN_LEGACY_REJECTION_TO_NEW_DURABLE_OUTLINE_CONTRACT;NO_AUTHORITY_INHERITANCE'}
            capabilities.append({'capability':'LOCAL_OUTLINE_DURABLE_BOUNDED_RECOVERY',**contract_upgrade})
    fingerprint = evidence_fingerprint(body['description'], needs, pins, coverage, capabilities)
    coordination = {'schema': SCHEMA, 'profile': PROFILE, 'lineage_root': root,
                    'predecessor_id': previous['id'] if previous else None,
                    'generation': generation, 'generation_limit': MAX_GENERATIONS, 'planning_strategy': strategy,
                    'prior_preflight': _prior_preflight(previous),
                    'needs': needs, 'source_requirements': [n for n in needs if n['kind'] == 'READ_RANGE'],
                    'read_coverage': coverage, 'capability_evidence': capabilities, 'fingerprints': list(dict.fromkeys(fingerprints)),
                    'fingerprint': fingerprint, 'state': 'READY', 'qualification': QUALIFICATION,
                    'authority_effect': 'NONE', 'completion': 'UNOBSERVED'}
    if contract_upgrade:coordination['contract_upgrade']=contract_upgrade
    if format_upgrade:coordination['outline_format_upgrade']=format_upgrade
    if interpretation_upgrade:coordination['interpretation_upgrade']=interpretation_upgrade
    if fingerprint in fingerprints or generation > MAX_GENERATIONS:
        reason = 'NO_NEW_EVIDENCE' if fingerprint in fingerprints else 'GENERATION_BUDGET_EXHAUSTED'
        coordination.update(state='DEFERRED', defer=_defer(reason, coordination, needs))
    return coordination


def classify_plan_needs(run, plan):
    """Return durable blocking state for a non-executable planner result.

    An executable plan can carry verification obligations to its existing
    verifier. No-task plans require explicit recovery; unknown prose is never
    treated as authority to fetch arbitrary new sources.
    """
    from .development_plan_requirements import POLICY as STAGED, split_needs
    staged = run.get('plan_requirements_policy') == STAGED
    if plan.get('worker_tasks') and not plan.get('needs'):
        if staged: split_needs(run, plan, [])
        return {}
    raw = plan.get('needs') or [{'kind': 'UNCLASSIFIED', 'reason': text[:1200], 'predicate': text[:1200]}
                                for text in plan.get('unknowns', []) if text.strip()]
    if not raw:
        return {}
    try:
        needs = normalize_needs(raw, run)
    except ValueError as error:
        if not staged: raise
        run['plan_requirement_error'] = {'code': str(error), 'plan_digest': digest(plan),
            'requirements': deepcopy(raw), 'automatic_retry': False}
        needs = normalize_needs([{'kind': 'UNCLASSIFIED', 'reason': str(error)[:1200],
            'predicate': 'Uzupełnij wskazane pole wymagania; oryginalny plan zachowano.'}], run)
    if staged:
        needs = split_needs(run, plan, needs)
        if not needs: return {}
    from .development_capability_phases import verification_role
    kinds = {'VERIFICATION' if verification_role(run,plan,n) else n['kind'] for n in needs}
    if kinds & {'INTENT_AMBIGUITY', 'UNCLASSIFIED'}:
        state, action = 'NEEDS_DECISION', 'Rozstrzygnij znaczenie celu lub sklasyfikuj wskazany brak.'
    elif kinds & {'CAPABILITY', 'OUTPUT_ARTIFACT'}:
        state, action = 'NEEDS_CAPABILITY', 'Wskaż istniejący adapter wykonawczy lub zaplanuj budowę brakującej zdolności.'
    elif kinds & {'INPUT_FILE', 'READ_RANGE'}:
        state, action = 'NEEDS_SOURCE', 'Przygotuj następny zakres z zachowaniem wymaganych źródeł i wskazanych linii.'
    else:
        state, action = 'NEEDS_VERIFICATION', 'Wskaż zarejestrowany weryfikator i jego wynik; dodawanie plików nie jest wykonaniem testu.'
    coordination = deepcopy(run.get('coordination') or {'schema': SCHEMA, 'profile': PROFILE,
        'lineage_root': run['id'], 'generation': 1, 'generation_limit': MAX_GENERATIONS,
        'fingerprints': [], 'read_coverage': planning_coverage(run.get('planning_data', {}).get('source_package', []))})
    coordination['needs'] = needs
    coordination['source_requirements'] = [n for n in needs if n['kind'] == 'READ_RANGE']
    from .development_capabilities import capability_registry
    capabilities = _planning_capabilities(needs, relevant_capabilities(needs, run.get('execution_capabilities') or
        capability_registry(run['source_pins'], run['description'], run.get('source_baseline', {}))),
        run.get('planning_strategy', coordination.get('planning_strategy', 'DEFAULT')),
        run.get('budget', {}).get('max_tasks', 4))
    coordination['capability_evidence'] = capabilities
    coordination['fingerprint'] = evidence_fingerprint(run['description'], needs, run['source_pins'], coordination['read_coverage'], capabilities)
    coordination['state'] = 'WAITING_REQUIREMENT'
    defer = _defer('TYPED_REQUIREMENT_UNRESOLVED', coordination, needs)
    defer['next_step'] = action
    return {'state': state, 'reason': action, 'needs': needs, 'defer': defer, 'coordination': coordination,
            'source_gap': {'code': 'FLEET_TYPED_REQUIREMENTS', 'missing': needs,
                           'selected_paths': [p['path'] for p in run['source_pins']]}}
