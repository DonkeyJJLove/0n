"""Fresh observations used by the Studio startup gate. Never accepts work from a probe."""
from datetime import datetime, timezone
from functools import partial
from hashlib import sha256
from http.client import HTTPConnection
import json
import re
from threading import Lock
from time import monotonic
from uuid import uuid4
from urllib.parse import urlsplit
from ipaddress import ip_address

from .canonical_runtime import BACKGROUND_REVISION, READBACK_REVISION
from .diagnostics import error_code
from .local_model_invocations import digest
from .runtime_bridge import RuntimeBridge
from .store import IntegrityError
from .supervision import reported_model_name


def result(passed, summary, **evidence):
    return {'status': 'PASS' if passed else 'FAIL', 'summary': summary, 'evidence': evidence}


def unknown(summary, **evidence):
    return {'status': 'UNKNOWN', 'summary': summary, 'evidence': evidence}


def code(value):
    return value if isinstance(value, str) and re.fullmatch(r'[A-Z][A-Z0-9_]{0,100}', value) else 'UNKNOWN'


def _studio(app):
    from .server import VERSION
    connection = HTTPConnection('127.0.0.1', app.server_port, timeout=3)
    try:
        connection.request('GET', '/api/health')
        response = connection.getresponse()
        raw = response.read(4097)
        data = json.loads(raw) if response.status == 200 and len(raw) <= 4096 else {}
        ok = isinstance(data, dict) and data.get('ok') is True and data.get('version') == VERSION and data.get('mode') == 'LOCAL_DESIGN'
        return result(ok, 'Odczyt tożsamości i wersji przez HTTP Studio.', http_status=response.status, version=VERSION if ok else None)
    finally:
        connection.close()


def _local(app):
    runtime = RuntimeBridge(app.store.workspace)
    marker = 'LION-' + uuid4().hex[:12]
    invocation = {'invocation_id': 'startup-local-' + uuid4().hex,
                  'invocation_context_digest': digest({'probe': 'studio.local.echo/v1', 'marker': marker}),
                  'runtime_binding_digest': runtime.binding()['binding_digest']}
    with runtime.bound_configuration(invocation['runtime_binding_digest']):
        runtime.invoke_model({'message': 'Odpowiedz wyłącznie tym ciągiem: ' + marker, 'provider': 'local_model',
            'output_language': 'pl', 'reasoning_effort': 'low', 'max_tokens': 192, 'timeout_seconds': 24,
            '_local_invocation_id': invocation['invocation_id'],
            '_local_invocation_context_digest': invocation['invocation_context_digest']})
    data = runtime.model_readback(invocation)
    receipt = data.get('local_invocation') or {}
    reported = data.get('model')
    matched = data.get('answer', '').strip() == marker
    ok = (matched and data.get('provider') == 'local_model' and data.get('status') == 'COMPLETED'
          and data.get('model_inference_observed') is True and receipt.get('http_status') == 200
          and receipt.get('response_complete') is True and receipt.get('provider_response_observed') is True
          and receipt.get('inference_attempt_count') == 1 and all(receipt.get(k) == v for k, v in invocation.items()))
    return result(ok, 'Inferencja LOCAL z jednorazową odpowiedzią i odczytem potwierdzenia z dziennika.',
                  invocation_id=invocation['invocation_id'], model=reported_model_name(reported),
                  challenge_matched=matched, provider_status=code(data.get('status')), http_status=receipt.get('http_status'))


def _service(app, sid):
    routed = app.control.dispatch('services.status', {})
    view = routed.get('result', routed)
    row = next((r for r in view.get('services', []) if r.get('id') == sid), {})
    return view.get('configured') is True and row.get('connected') is True, row


def _gateway(app):
    ok, row = _service(app, 'gateway')
    state = code(row.get('status'))
    if not ok:
        return result(False, 'Brak potwierdzenia skonfigurowanego kontraktu bramki.', health=state)
    runtime = RuntimeBridge(app.store.workspace)
    route = runtime._request('gateway', '/api/studio/transport', timeout=3)
    ok = (isinstance(route, dict) and route.get('schema') == 'lion.studio-canonical-transport/v1'
          and route.get('transport') == 'CHATGPT_SENTINELX_MCP' and route.get('automatic_queue_dispatch') is False)
    if not ok:
        return result(False, 'Bramka zwróciła niezgodny kontrakt transportu.', health=state)
    runtime.conversations('list', {'limit': 1})  # validates upstream response and row identities
    return result(True, 'Kontrakt bramki i odczyt listy rozmów przeszły sprawdzenie.', health=state)


def _missions(app):
    rows = RuntimeBridge(app.store.workspace)._request('mission_control', '/api/v3/missions/recent?view=all', timeout=4)
    items = rows.get('missions') if isinstance(rows, dict) else None
    ok = isinstance(items, list) and all(isinstance(item, dict) and isinstance(item.get('mission_id'), str)
                                         and item['mission_id'] for item in items)
    return result(ok, 'Odczyt rejestru misji przez API Mission Control.', records=len(items) if ok else None)


def _ingress(app):
    healthy, service = _service(app, 'ingress')
    if not healthy:
        return result(False, 'Usługa wejściowa nie potwierdziła gotowości.', health=code(service.get('status')))
    url = urlsplit(service.get('health_url', ''))
    if (url.scheme != 'http' or url.username or url.password or url.query or url.fragment
            or not url.hostname or not ip_address(url.hostname).is_loopback):
        return result(False, 'Profil nie wskazuje lokalnego adresu diagnostyki Ingress.', reason='INGRESS_HEALTH_ORIGIN')
    connection = HTTPConnection(url.hostname, url.port, timeout=3)
    try:
        connection.request('GET', url.path or '/')
        response = connection.getresponse()
        raw = response.read(8193)
        data = json.loads(raw) if response.status == 200 and len(raw) <= 8192 else {}
        ok = (isinstance(data, dict) and data.get('ok') is True and data.get('service') == 'lion-turn-ingress-node'
              and all(type(data.get(k)) is int and data[k] >= 0 for k in ('seq', 'turns')))
        return result(ok, 'Odczyt tożsamości Ingress i liczników zdarzeń oraz tur.',
                      http_status=response.status, sequence=data['seq'] if ok else None, turns=data['turns'] if ok else None)
    finally:
        connection.close()


def _broker(app):
    observation = RuntimeBridge(app.store.workspace).conversation_browser('browser-status', {})
    ok = (observation.get('status') == 'SCOPED_DISPATCH_READY' and observation.get('automatic_queue_dispatch') is False
          and observation.get('background_revision') == BACKGROUND_REVISION and observation.get('readback_revision') == READBACK_REVISION)
    return result(ok, 'Uwierzytelniony odczyt kontraktu brokera i rewizji obsługi odpowiedzi.',
                  broker_status=code(observation.get('status')), reason=code(observation.get('error')) if not ok else None)


def _session(app):
    observation = RuntimeBridge(app.store.workspace).browser_session('status', {})
    ok = observation.get('session_observed') == 'COMPOSER_OBSERVED' and observation.get('transport_ready') is True
    return result(ok, 'Bieżąca obserwacja edytora rozmowy przez właściciela sesji.',
                  observation=code(observation.get('session_observed')))


def _journal(app):
    projects = app.store.list_projects(include_archived=True)
    total_revisions = 0
    for project in projects:
        verified = app.store.verify(project['id'])
        if verified.get('valid') is not True:
            return result(False, 'Niespójna historia projektu.', reason='PROJECT_CHAIN_INVALID')
        total_revisions += verified['revisions']
    trace = 'startup-' + uuid4().hex
    app.diagnostics.record('supervision', 'JOURNAL_PROBE', trace_id=trace)
    rows = app.diagnostics.events(trace_id=trace, component='supervision', limit=1).get('items', [])
    matched = bool(rows and rows[0].get('trace_id') == trace and rows[0].get('event') == 'JOURNAL_PROBE')
    return result(matched, 'Weryfikacja historii projektów oraz zapis i ponowny odczyt zdarzenia.',
                  projects=len(projects), verified_revisions=total_revisions, event_read_back=matched)


def _saas_bridge(app):
    value = app.canonical_status()
    ok = value.get('status') == 'READY' and value.get('transport') == 'CHATGPT_SENTINELX_MCP'
    return result(ok, 'Gotowość całego lokalnego połączenia i sesji SaaS.',
                  phase=code(value.get('readiness_phase')), reason=code(value.get('cause_code') or value.get('reason')) if not ok else None)


def _delivered(row, plan, marker):
    proof = row.get('proof') or {}
    response = proof.get('canonical_response_ref') or {}
    pins = proof.get('dispatch_pins') or {}
    request = proof.get('canonical_request') or {}
    thread = (row.get('canonical_leg') or {}).get('saas_thread') or {}
    def same(*values):
        return isinstance(values[0], str) and bool(values[0]) and all(v == values[0] for v in values[1:])
    epoch = request.get('binding_epoch')
    return (row.get('id') == plan['id'] and row.get('conversation_id') == plan['conversation_id']
            and row.get('identity_digest') == plan['identity_digest'] and row.get('state') == 'DELIVERED'
            and row.get('canonical_readback_status') == 'OBSERVED'
            and type(row.get('send_count')) is int and row['send_count'] == 1 and row.get('route') == 'SAAS'
            and proof.get('method') == 'CANONICAL_DELIVERED_EVENT' and proof.get('response_transport') == 'CHATGPT_SENTINELX_MCP'
            and response.get('provider') == 'SAAS' and same(response.get('event_id'))
            and same(response.get('message_id'), row.get('canonical_response_message_id'))
            and same(response.get('conversation_id'), row.get('canonical_conversation_id'), pins.get('conversation_id'), thread.get('conversation_id'))
            and same(request.get('message_id'), row.get('canonical_request_message_id'), pins.get('request_message_id'), thread.get('request_message_id'))
            and same(pins.get('request_id'), row.get('canonical_request_id'), thread.get('request_id'))
            and same(request.get('lane_id'), pins.get('lane_id'), row.get('canonical_lane_id'))
            and same(request.get('context_digest'), pins.get('context_digest'), row.get('canonical_context_digest'))
            and same(request.get('correlation_id'), row.get('canonical_correlation_id'))
            and type(epoch) is int and epoch > 0 and type(pins.get('binding_epoch')) is int and epoch == pins['binding_epoch']
            and type(row.get('canonical_binding_epoch')) is int and epoch == row['canonical_binding_epoch']
            and thread.get('state') == 'BOUND_AND_SENT' and thread.get('source') == 'CANONICAL_USER_DISPATCH_EVIDENCE'
            and same(thread.get('external_thread_ref'), row.get('canonical_thread_ref'))
            and isinstance(row.get('response'), str) and row['response'].strip() == marker
            and row.get('response_digest') == sha256(row['response'].encode()).hexdigest())


SAAS_READBACK_WAIT_SECONDS = 180


class SaaSProbe:
    """One explicit, run-scoped send. Retesting a pending receipt never resends it."""
    def __init__(self, app):
        self.app = app
        self.lock = Lock()
        self.consent = None
        self.pending = None

    def authorize(self, run_id):
        with self.lock:
            self.consent = run_id

    def __call__(self):
        from .supervision import CURRENT_RUN_ID
        current = CURRENT_RUN_ID.get()
        with self.lock:
            armed = bool(current and self.consent == current)
            self.consent = None
        if self.pending and monotonic() - self.pending[2] >= 600:
            previous, _, started, created = self.pending
            self.pending = None
            if not armed:
                return unknown('Upłynęło 10 minut. Wyślij nową próbę, aby sprawdzić aktualną trasę.',
                               reason='CHALLENGE_EXPIRED', request_id=previous['id'], created_at=created,
                               age_seconds=int(monotonic() - started))
        if not self.pending and not armed:
            return unknown('Wybierz „Wyślij próbę SaaS i powtórz test” dla osobnej rozmowy diagnostycznej.',
                           reason='OPERATOR_DIAGNOSTIC_SEND_REQUIRED')
        try:
            if not self.pending:
                if _saas_bridge(self.app)['status'] != 'PASS':
                    return result(False, 'Połączenie SaaS wymaga uruchomienia przed wysłaniem próby.', reason='BRIDGE_NOT_READY')
                broker = self.app.holomosaic
                cv = broker.conversation('Diagnostyka Studio — próba połączenia')
                marker = 'LION-' + uuid4().hex[:16]
                plan = broker.plan({'request_id': 'startup-saas-' + uuid4().hex, 'conversation_id': cv['id'], 'route': 'SAAS',
                                    'message': 'Test połączenia. Odpowiedz wyłącznie tym ciągiem: ' + marker})
                if (plan.get('conversation_id') != cv['id'] or plan.get('canonical_conversation_id') is not None
                        or plan.get('canonical_mission_id') is not None or plan.get('state') != 'PLANNED'):
                    return result(False, 'Broker nie potwierdził odrębnej rozmowy diagnostycznej.', reason='PROBE_SCOPE_MISMATCH')
                self.pending = (plan, marker, monotonic(), datetime.now(timezone.utc).isoformat())
                if self.app._closing.is_set():
                    self.pending = None
                    return unknown('Zamykanie Studio przerwało próbę przed wysłaniem.', reason='STUDIO_CLOSED')
                broker.execute(plan['id'], plan['identity_digest'])
                armed = False
            plan, marker, started, created = self.pending
            broker = self.app.holomosaic
            deadline = monotonic() + SAAS_READBACK_WAIT_SECONDS
            while not self.app._closing.is_set():
                row = broker.get(plan['id'])
                state = code(row.get('state'))
                evidence = {'request_id': plan['id'], 'transport_state': state, 'created_at': created,
                            'age_seconds': int(monotonic() - started)}
                if monotonic() - started >= 600:
                    self.pending = None
                    return unknown('Upłynęło 10 minut. Wyślij nową próbę.', reason='CHALLENGE_EXPIRED', **evidence)
                if state == 'DELIVERED':
                    self.pending = None
                    matched = _delivered(row, plan, marker)
                    return result(matched, 'Sprawdzenie powiązania odpowiedzi SaaS, rozmowy i jednorazowego ciągu.', **evidence, challenge_matched=matched)
                if state in {'FAILED', 'CANCELLED', 'PLANNED'}:
                    self.pending = None
                    return result(False, 'Broker zakończył próbę bez potwierdzonej odpowiedzi.', **evidence)
                if row.get('canonical_can_dispatch') is True and row.get('send_count') == 0:
                    if not armed:
                        return unknown('Właściciel potwierdził brak wysłania. Wyślij próbę SaaS z panelu.', reason='EXACT_NO_ATTEMPT', **evidence)
                    # An earlier probe may have stopped before its only dispatch.
                    armed = False
                    broker.resume(plan['id'], plan['identity_digest'])
                if monotonic() >= deadline:
                    break
                self.app._closing.wait(.8)
            return unknown('Brak potwierdzenia odpowiedzi. Zwykłe ponowienie testu odczyta tę samą próbę.',
                           request_id=plan['id'], reason='AWAITING_EXACT_READBACK', created_at=created, age_seconds=int(monotonic() - started))
        except Exception as exc:
            return result(False, 'Nie udało się potwierdzić próby przez właściciela transportu.',
                          reason=error_code(exc), request_id=self.pending[0]['id'] if self.pending else None)


def _observe(app, probe):
    try:
        return probe(app)
    except IntegrityError:
        return result(False, 'Historia projektu jest niespójna.', reason='PROJECT_CHAIN_INVALID')
    except (ValueError, KeyError, OSError, TypeError) as exc:
        # Owner error messages can include response bodies. Only expose the code.
        reason = error_code(exc)
        return result(False, 'Właściciel komponentu nie potwierdził działania w tej próbie.', reason=reason)


def build_probes(app):
    """Use lazy owner lookup; a broken integration cannot prevent the others from reporting."""
    return {**{name: partial(_observe, app, probe) for name, probe in (
        ('studio', _studio), ('local', _local), ('gateway', _gateway), ('missions', _missions),
        ('ingress', _ingress), ('broker', _broker), ('session', _session), ('journal', _journal),
        ('saas_bridge', _saas_bridge))}, 'saas_e2e': SaaSProbe(app)}
