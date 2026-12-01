"""Local diagnostic triage. The model may select observations to investigate.

The collector and adjudicator are deterministic. Only the triage role performs
inference. Outputs name a dashboard check; there is no execution callback.
"""
import json
import re
import sqlite3

from .local_model_invocations import digest
from .runtime_bridge import RuntimeBridge
from .supervision import reported_model_name

# Dependencies constrain investigation order. They do not prove causation.
DEPENDENCIES = {
    'studio': (), 'local': (), 'gateway': (), 'missions': (), 'ingress': (),
    'broker': (), 'session': (), 'journal': (),
    'saas_bridge': ('broker', 'session', 'gateway', 'ingress'),
    'saas_e2e': ('saas_bridge', 'broker', 'session', 'gateway', 'ingress'),
    'project_sources': (),
}
CHECKS = {
    'studio': 'Sprawdź odpowiedź procesu Studio na próbę kontrolną.',
    'local': 'Sprawdź odpowiedź LOCAL i potwierdzenie wywołania w dzienniku modelu.',
    'gateway': 'Sprawdź odpowiedź Gateway na żądanie diagnostyczne.',
    'missions': 'Sprawdź dostępność i odpowiedź usługi misji.',
    'ingress': 'Sprawdź odpowiedź Ingress i wynik próby odbioru.',
    'broker': 'Odczytaj wynik próby brokera i stan jego połączeń.',
    'session': 'Sprawdź gotowość sesji na wskazanym profilu.',
    'journal': 'Sprawdź zapis i ponowny odczyt próbki w dzienniku.',
    'saas_bridge': 'Sprawdź dowód gotowości mostu SaaS.',
    'saas_e2e': 'Sprawdź powiązanie żądania SaaS z jego odpowiedzią końcową.',
    'project_sources': 'Otwórz diagnostykę zgodności projektu i sprawdź generację, zakres oraz przyczynę niepełnego odczytu.',
}
_ROLES = ('COLLECTOR', 'LOCAL_TRIAGE', 'EVIDENCE_REVIEWER')
_HASH = re.compile('[a-f0-9]{64}')
_CODE = re.compile('[A-Z][A-Z_0-9]{0,80}')
_LIVE_STATES = {'READY', 'PARTIAL', 'CHECKING', 'UNAVAILABLE', 'CONFLICT'}
_LIVE_CHANGES = ('ADDED', 'MODIFIED', 'DELETED', 'RENAMED', 'AMBIGUOUS', 'UNCERTAIN')
_SCAN_CODES = {'SCAN_BUDGET', 'ENTRY_DISAPPEARED', 'STAT_FAILED', 'DEPTH_LIMIT',
               'DIRECTORY_READ_FAILED', 'TOTAL_BYTE_LIMIT', 'FILE_READ_FAILED'}
_LIVE_REASONS = {'OBSERVATION_PENDING', 'NO_REGISTERED_FILESYSTEM_SOURCE', 'RECONCILING',
                 'OBSERVATION_UNSTABLE', 'INCOMPLETE_SOURCE_COVERAGE', 'SOURCE_CHANGED_BEFORE_PUBLICATION',
                 'OVERLAY_REVIEW_REQUIRED', 'LIVE_PUBLICATION_CONFLICT'}


def _project_observation(app):
    """Read the published self-project observation without initiating a scan or exporting paths."""
    live = getattr(app, 'live_workspace', None)
    if live is None:
        return None
    try:
        project_id = app.self_workspace.info()['available_self_project']
        row = live.peek(project_id) if project_id else {}
    except (OSError, sqlite3.Error, KeyError, ValueError):
        return {'state': 'UNAVAILABLE', 'reason': 'READ_FAILED'}
    if not isinstance(row, dict):
        row = {}
    state = row.get('status')
    generation = row.get('generation')
    scope = row.get('scope')
    fact = {'state': state if isinstance(state, str) and state in _LIVE_STATES else 'UNAVAILABLE'}
    if isinstance(scope, str) and scope:
        fact['scope_digest'] = digest(scope)
    if isinstance(row.get('reason'), str) and row['reason'] in _LIVE_REASONS:
        fact['reason'] = row['reason']
    if type(generation) is int and generation > 0 and 'scope_digest' in fact:
        fact['generation'] = generation
    elif fact['state'] == 'READY':
        fact.update(state='UNAVAILABLE', reason='MISSING_GENERATION')
    coverage = row.get('coverage')
    if isinstance(coverage, dict):
        if type(coverage.get('complete')) is bool:
            fact['complete'] = coverage['complete']
        for field in ('files_indexed', 'excluded'):
            if type(coverage.get(field)) is int and coverage[field] >= 0:
                fact[field] = coverage[field]
        diagnostics = coverage.get('diagnostics')
        if isinstance(diagnostics, list):
            codes = {entry.partition(':')[0] for entry in diagnostics[:40] if isinstance(entry, str)}
            fact['scan_codes'] = sorted(codes & _SCAN_CODES)
    counts = row.get('change_counts')
    if isinstance(counts, dict):
        fact['changes'] = {key: counts[key] for key in _LIVE_CHANGES
                           if type(counts.get(key)) is int and counts[key] > 0}
    return fact


def _observations(snapshot):
    """Keep local paths, snippets, session IDs, tokens and provider text out of prompts."""
    facts = {}
    for row in snapshot['components']:
        key = row['id']
        if key in DEPENDENCIES:
            status = row['status']
            facts[key] = {'status': status if status in ('PASS', 'FAIL', 'UNKNOWN') else 'UNKNOWN'}
            duration = row.get('duration_ms')
            if type(duration) is int and 0 <= duration <= 86_400_000:
                facts[key]['duration_ms'] = duration
    return facts


def _session_incidents(app):
    recorder = getattr(app, 'diagnostics', None)
    if recorder is None:
        return []
    from .supervision_activity import recent_activity
    activity = recent_activity(recorder)
    incidents = []
    for row in activity.get('incidents', [])[:12]:
        key = row.get('component_id')
        event = row.get('event')
        if key not in DEPENDENCIES or not isinstance(event, str) or not _CODE.fullmatch(event):
            continue
        code = row.get('code')
        incidents.append({'component': key, 'event': event,
                          'code': code if isinstance(code, str) and _CODE.fullmatch(code) else 'UNKNOWN'})
    return incidents


def _findings(answer, allowed):
    if not isinstance(answer, str) or len(answer) > 4000:
        raise ValueError('INVALID_RESPONSE')
    document = json.loads(answer)
    if type(document) is not dict or set(document) != {'findings'}:
        raise ValueError('INVALID_RESPONSE')
    findings = document['findings']
    if (type(findings) is not list or len(findings) > min(3, len(allowed))
            or bool(findings) != bool(allowed)):
        raise ValueError('INVALID_FINDINGS')
    reviewed = []
    observed = set()
    for item in findings:
        if type(item) is not dict or set(item) != {'component', 'inspect_first'}:
            raise ValueError('INVALID_FINDING')
        component, first = item['component'], item['inspect_first']
        if not isinstance(component, str) or component in observed or first not in allowed.get(component, ()):
            raise ValueError('UNSUPPORTED_FINDING')
        observed.add(component)
        reviewed.append({'component': component, 'inspect_first': first,
                         'hypothesis': 'COMPONENT_CHECK' if first == component else 'POSSIBLE_UPSTREAM_DEPENDENCY',
                         'next_check': CHECKS[first]})
    return reviewed


def analyze_local(app, snapshot):
    facts = _observations(snapshot)
    observation = _project_observation(app)
    if observation is not None:
        project_status = 'UNKNOWN'
        unresolved_identity = any(key in observation.get('changes', {}) for key in ('AMBIGUOUS', 'UNCERTAIN'))
        if observation['state'] == 'READY' and observation.get('complete') is True and not unresolved_identity:
            project_status = 'PASS'
        elif observation['state'] == 'CONFLICT':
            project_status = 'FAIL'
        facts['project_sources'] = {'status': project_status, **observation}
    unresolved = [key for key, fact in facts.items() if fact['status'] != 'PASS']
    incidents = _session_incidents(app)
    investigation = list(dict.fromkeys(unresolved + [row['component'] for row in incidents]))
    allowed = {key: [key] + [dep for dep in DEPENDENCIES[key] if dep in investigation]
               for key in investigation}
    context = digest({'protocol': 'lion.supervision-triage/v1', 'run_id': snapshot['run_id'],
                      'observations': facts, 'session_incidents': incidents, 'allowed': allowed})
    invocation = 'supervision-triage-' + context
    evidence = {'roles': list(_ROLES), 'unresolved': unresolved, 'session_incidents': incidents,
                'context_digest': context,
                'authority_effect': 'NONE', 'provider': 'LOCAL', 'inference_observed': False}
    if observation is not None:
        evidence['project_observation'] = observation
    def report(status, summary):
        return {'status': status, 'summary': summary, 'evidence': evidence}

    if facts.get('local', {}).get('status') != 'PASS':
        evidence['next_check'] = CHECKS['local']
        return report('UNKNOWN', 'Próba LOCAL nie potwierdziła gotowości modelu do analizy.')

    message = (
        'Review startup probe observations and recent runtime incidents independently. Select up to '
        'three components with a nonpassing probe or a recorded incident in '
        'investigation priority order. For each, choose one inspect_first value from the list for '
        'that component. It is an investigation hypothesis. A historical incident does not change '
        'a passing probe. If the allowed set is empty return an empty list. '
        'Return only JSON of the form {"findings":[{"component":"id","inspect_first":"id"}]}. '
        'Observations and allowed checks: ' + json.dumps({'observations': facts, 'session_incidents': incidents, 'allowed': allowed})
    )
    try:
        # The workspace owner validates literal loopback origins and authenticates
        # through its existing configuration. No SaaS route or service launcher.
        bridge = RuntimeBridge(app.store.workspace)
        binding = bridge.binding()
        evidence['invocation_id'] = invocation
        with bridge.bound_configuration(binding['binding_digest']):
            result = bridge.invoke_model({
                'provider': 'local_model', 'message': message, 'output_language': 'pl',
                'reasoning_effort': 'low', 'response_format': 'json_object',
                'max_tokens': 512, 'timeout_seconds': 20, '_local_invocation_id': invocation,
                '_local_invocation_context_digest': context})
    except (ValueError, RuntimeError, OSError) as exc:
        evidence['error_type'] = type(exc).__name__
        return report('UNKNOWN', 'Brak potwierdzonej odpowiedzi lokalnego agenta diagnostycznego.')

    attempt = result.get('local_invocation') or {}
    receipt = result.get('runtime_model_receipt') or {}
    response_hash = attempt.get('response_bytes_sha256')
    if (result.get('provider') != 'local_model' or attempt.get('http_status') != 200
            or attempt.get('invocation_id') != invocation or attempt.get('invocation_context_digest') != context
            or attempt.get('runtime_binding_digest') != binding['binding_digest']
            or receipt.get('endpoint') != binding['local_model_url'] + '/v1/chat/completions'
            or receipt.get('model_inference_observed') is not True
            or attempt.get('response_complete') is not True or attempt.get('inference_attempt_count') != 1
            or not isinstance(response_hash, str) or not _HASH.fullmatch(response_hash)
            or receipt.get('response_bytes_sha256') != response_hash):
        return report('UNKNOWN', 'Dziennik LOCAL nie potwierdził wywołania dla tej próby.')
    evidence.update(inference_observed=True, runtime_binding_digest=binding['binding_digest'],
                    response_bytes_sha256=response_hash, http_status=200)
    model = reported_model_name(receipt.get('upstream_model'))
    if model:
        evidence['reported_model'] = model
    if result.get('status') != 'COMPLETED':
        return report('UNKNOWN', 'Model lokalny odpowiedział bez kompletnego wyniku analizy.')
    if observation is not None:
        latest = _project_observation(app)
        evidence['project_readback'] = {'expected_digest': digest(observation),
                                        'observed_digest': digest(latest), 'matched': latest == observation}
        if latest != observation:
            return report('UNKNOWN', 'Stan projektu zmienił się podczas analizy LOCAL. Powtórz ocenę dla bieżącej obserwacji.')
    try:
        evidence['findings'] = _findings(result.get('answer'), allowed)
    except (ValueError, TypeError, RecursionError):
        return report('UNKNOWN', 'Odpowiedź modelu wykracza poza zarejestrowane obserwacje lub kontrole.')
    if not investigation:
        return report('PASS', 'LOCAL przeanalizował wyniki. Każda zaobserwowana próba przeszła.')
    first = evidence['findings'][0]['inspect_first']
    return report('PASS', 'Pierwsza kontrola wskazana przez LOCAL. ' + CHECKS[first])
