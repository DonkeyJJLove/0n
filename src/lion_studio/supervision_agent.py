"""Local diagnostic triage. The model may select observations to investigate.

The collector and adjudicator are deterministic. Only the triage role performs
inference. Outputs name a dashboard check; there is no execution callback.
"""
import json
import re

from .local_model_invocations import digest
from .runtime_bridge import RuntimeBridge
from .supervision import reported_model_name

# Dependencies constrain investigation order. They do not prove causation.
DEPENDENCIES = {
    'studio': (), 'local': (), 'gateway': (), 'missions': (), 'ingress': (),
    'broker': (), 'session': (), 'journal': (),
    'saas_bridge': ('broker', 'session', 'gateway', 'ingress'),
    'saas_e2e': ('saas_bridge', 'broker', 'session', 'gateway', 'ingress'),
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
}
_ROLES = ('COLLECTOR', 'LOCAL_TRIAGE', 'EVIDENCE_REVIEWER')
_HASH = re.compile('[a-f0-9]{64}')
_CODE = re.compile('[A-Z][A-Z_0-9]{0,80}')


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
    try:
        evidence['findings'] = _findings(result.get('answer'), allowed)
    except (ValueError, TypeError, RecursionError):
        return report('UNKNOWN', 'Odpowiedź modelu wykracza poza zarejestrowane obserwacje lub kontrole.')
    if not investigation:
        return report('PASS', 'LOCAL przeanalizował wyniki. Każda zaobserwowana próba przeszła.')
    first = evidence['findings'][0]['inspect_first']
    return report('PASS', 'Pierwsza kontrola wskazana przez LOCAL. ' + CHECKS[first])
