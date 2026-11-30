"""Read-only diagnostic projection. Never opens login or sends a model request."""
from pathlib import Path
import json
from .diagnostics import error_code, safe_fields

def small_json(path):
    path=Path(path)
    if not path.is_file() or path.is_symlink() or path.stat().st_size>1024*1024: return {}
    try: return json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError,ValueError): return {}

def _supervision(server):
    """Project the current boot's receipt. Reading a debug report cannot acquire a new one."""
    admission = getattr(server, 'admission', None)
    if admission is None:
        return None
    run = admission.snapshot()
    rows = run['components']
    saas = next((item for item in rows if item['id'] == 'saas_e2e'), {})
    proof = saas.get('evidence', {})
    verified = bool(run.get('run_id') and saas.get('status') == 'PASS'
                    and proof.get('transport_state') == 'DELIVERED'
                    and proof.get('challenge_matched') is True and proof.get('request_id'))
    return {'run_id': run.get('run_id'), 'state': run['state'], 'error_code': run.get('error_code'),
            'started_at': run.get('started_at'), 'finished_at': run.get('finished_at'),
            'components': {item['id']: item['status'] for item in rows},
            'analysis_status': (run.get('analysis') or {}).get('status'),
            'saas_e2e': {'probe_status': saas.get('status', 'UNKNOWN'), 'challenge_verified': verified,
                         'request_id': proof.get('request_id'), 'transport_state': proof.get('transport_state'),
                         'source': 'CURRENT_SUPERVISION_PROBE_READBACK'},
            'detail_endpoint': '/api/supervision'}


def collect(server, version):
    from .canonical_runtime import BACKGROUND_REVISION, _template
    root=server.self_workspace.root; workspace=server.store.workspace
    runtime=small_json(workspace/'runtime-services.json')
    prepared=small_json(workspace/'runtime/browser_bridge/prepared.json')
    checkpoint=small_json(root/'CHECKPOINT.json')
    # Recover the final bounded renderer events even after its process exits.
    node_log=workspace/'diagnostics/browser-events.jsonl'
    try:
        if node_log.is_file() and not node_log.is_symlink() and node_log.stat().st_size<=300000:
            rows=[]
            for line in node_log.read_text(encoding='utf-8').splitlines()[-64:]:
                try: rows.append(json.loads(line))
                except ValueError: pass
            server.diagnostics.ingest_browser(rows)
    except OSError: pass
    try:
        template=_template(root)
        expected_main=next(r for r in template['services'] if r['id']=='browser_bridge')['health_equals']['source_sha256']
        expected_profile=template['profile_id']
    except (ValueError,OSError,KeyError,StopIteration):
        expected_main=None; expected_profile='UNKNOWN'
    try: observation=server.canonical_status()
    except Exception as error:
        server.diagnostics.exception('debug',error,operation='runtime_snapshot')
        observation={'status':'BLOCKED','reason':error_code(error)}
    browser=observation.get('browser',{}); session=observation.get('session',{})
    running_match=browser.get('source_sha256')==expected_main and expected_main is not None
    versions={'backend_loaded':version,'files_release':checkpoint.get('release','UNKNOWN'),
        'configured_profile':runtime.get('profile_id','MISSING'),'expected_profile':expected_profile,
        'prepared_main_sha256':prepared.get('main_sha256'),'running_main_sha256':browser.get('source_sha256'),
        'expected_main_sha256':expected_main,'prepared_profile_digest':prepared.get('profile_digest'),
        'running_matches_expected':running_match,'expected_background_revision':BACKGROUND_REVISION,
        'running_background_revision':browser.get('background_revision')}
    issues=[]
    if browser.get('source_sha256') and not running_match:
        issues.append({'code':'RUNNING_BROWSER_VERSION_MISMATCH','component':'browser',
            'action':'Zakończ stary broker tego projektu przez jego menu Zakończ; następnie Połącz w tle. X tylko ukrywa okno.'})
    if runtime.get('profile_id')!=expected_profile:
        issues.append({'code':'CONFIGURED_RUNTIME_VERSION_MISMATCH','component':'runtime',
            'action':'Po zamknięciu starego brokera użyj Połącz w tle. Dokładny znany profil zostanie przygotowany z kopią.'})
    for key,item in observation.get('components',{}).items():
        if not item.get('listening'): issues.append({'code':'SERVICE_NOT_LISTENING','component':key,
            'action':'Sprawdź etap uruchomienia i jego kod błędu w osi zdarzeń.'})
    if session.get('panel_visible') is True: issues.append({'code':'TECHNICAL_PANEL_VISIBLE','component':'browser','action':'Sprawdź zdarzenie PANEL_SHOW_BLOCKED i wersję procesu.'})
    if session.get('session_observed')!='COMPOSER_OBSERVED': issues.append({'code':'SESSION_NOT_OBSERVED','component':'session',
        'action':'Najpierw uruchom właściwy broker; logowanie jest potrzebne dopiero gdy sesja wymaga uwierzytelnienia.'})
    supervision = _supervision(server)
    verified = supervision is not None and supervision['saas_e2e']['challenge_verified']
    return {'schema':'lion.debug-report/v1','recorder':server.diagnostics.status(),'versions':versions,'issues':issues,
        'runtime':{'status':observation.get('status'),'reason':observation.get('reason'),
            'components':observation.get('components',{}),'browser':safe_fields(browser),
            'session':{k:session[k] for k in ('session_observed','surface','panel_visible','login_window_visible','navigation_in_progress') if k in session},
            'last_start':safe_fields(observation.get('last_start',{})),
            'startup':safe_fields(server._canonical_start_state), 'login':safe_fields(server._canonical_login_state)},
        'events':server.diagnostics.events(limit=500), 'supervision':supervision,
        'scope':('READ_ONLY_REPORT_WITH_SUPERVISION_RECEIPT' if verified
                 else 'LOCAL_OBSERVATION_NOT_ACCOUNT_OR_SAAS_ROUNDTRIP_PROOF'),
        'live_saas_roundtrip':'SCOPED_DELIVERY_VERIFIED' if verified else 'NOT_VERIFIED',
        'external_send_performed':False, 'external_send_scope':'THIS_REPORT_COLLECTION',
        'payloads_included':False}
