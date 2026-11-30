"""Finite native CAD layout checks over an immutable CAD candidate.

The existing pinned Electron runs an isolated, hidden, sandboxed fixture. It
never uses the SaaS profile. Only three pinned CAD assets are served inside the isolated renderer.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import os
import subprocess
import tempfile

from .deployment_bindings import electron_path
from .store import ConflictError, digest

POLICY = 'CAD_UI_NATIVE_BROWSER_V1'
CSS = 'src/lion_studio/web/scene-controls.css'
CONTROLS = 'src/lion_studio/web/scene-controls.js'
RENDERER = 'src/lion_studio/web/renderer.js'
PATHS = (CSS, CONTROLS, RENDERER)
ENGINE = electron_path()
ENGINE_SHA256 = 'bf0fe749904ca9f713ccfb2427c519fa39d0bbd0337ba411ba08785802e8d548'
DATA = Path(__file__).with_name('data')
ASSETS = ('cad-verification-main.cjs', 'cad-verification-fixture.js', 'declarative-ui-observer.js', 'cad-geometry-contract.mjs')
CASE_IDS = ('desktop_layout', 'collapsed', 'narrow_layout', 'short_hover_focus', 'control_hit_targets', 'viewport_picking',
    'camera_controls', 'orientation_cube', 'numeric_validation', 'undo_redo_callbacks',
    'transform_keyboard', 'snap', 'readonly', 'renderer_geometry_preserved', *('native_input_' + n for n in
        ('orbit', 'pan', 'move', 'rotate', 'scale', 'cancel', 'picking', 'wheel')))
CONTRACT = {'policy': POLICY, 'paths': list(PATHS),
    'scope': 'Native Chromium DOM/computed layout and production CanvasScene/controls for the three pinned CAD CSS/JavaScript assets. Fixed interaction cases, fixture model/undo owner; not the complete Studio backend or an arbitrary generated-test executor.',
    'cases': list(CASE_IDS), 'optional_case': 'desktop_width_ratio',
    'regression': 'Shared renderer geometry must match the pinned baseline; Navigator is separate.',
    'test_data': {'width_ratio': 'Optional finite number 0.25..8: EXACT candidate/original width ratio, tolerance .025. Omit this field (configuration {}) when no exact ratio is required. Do not infer a number from a qualitative goal. The internal CAD specification uses null for the omitted assertion.'},
    'engine': 'Existing SHA-pinned Electron; hidden renderer; sandbox/context isolation; no Node in renderer; temporary profile; loopback fixture only',
    'limits': {'max_file_bytes': 524288, 'max_seconds': 45},
    'qualification': 'NATIVE_LAYOUT_AND_SCOPED_INTERACTIONS;FIXTURE_MODEL_OWNER;NO_GENERAL_GOAL_CLAIM'}


def specification(value):
    if type(value) is not dict or set(value) != {'provider', 'width_ratio'} or value['provider'] != POLICY:
        raise ValueError('CAD_VERIFICATION_SPEC_FIELDS')
    ratio = value['width_ratio']
    if ratio is not None and (type(ratio) not in (int, float) or not .25 <= ratio <= 8):
        raise ValueError('CAD_VERIFICATION_WIDTH_RATIO')
    return deepcopy(value)


def provider():
    """Availability is a description; the renderer is started only in VERIFY."""
    if os.name != 'nt' or not ENGINE.is_file():
        return None
    implementation = {name: sha256((DATA / name).read_bytes()).hexdigest() for name in ASSETS}
    implementation['development_cad_verification.py'] = sha256(Path(__file__).read_bytes()).hexdigest()
    return {'id': POLICY, 'kind': 'BEHAVIOR', 'paths': list(PATHS),
        'scope': CONTRACT['scope'], 'contract': deepcopy(CONTRACT), 'engine_policy': POLICY,
        'implementation_sha256': implementation, 'engine_sha256': ENGINE_SHA256}


def available(pins, baseline):
    paths = {p['path']: p['sha256'] for p in pins}
    return all(path in paths and type(baseline.get(path)) is str
        and sha256(baseline[path].encode()).hexdigest() == paths[path] for path in PATHS) and provider() is not None


def extension(run, selection):
    """An explicit child program may bind a newly installed owner checker."""
    if type(selection) is not dict or set(selection) != {'provider_digest', 'need_ids', 'specification'}:
        raise ValueError('CAD_VERIFICATION_SELECTION_FIELDS')
    if not available(run.get('source_pins', []), run.get('source_baseline', {})):
        raise ValueError('CAD_VERIFICATION_PROVIDER_UNAVAILABLE_OR_MISSING_PINS')
    if any(c.get('path') not in PATHS for c in run.get('candidate_changes', [])):
        raise ValueError('CAD_VERIFICATION_CANDIDATE_OUTSIDE_CAD_SCOPE')
    spec = specification(selection['specification'])
    if selection['provider_digest'] != digest(provider()):
        raise ConflictError('CAD_VERIFICATION_PROVIDER_CHANGED')
    need_ids = selection['need_ids']
    if (type(need_ids) is not list or not need_ids or len(need_ids) > 32
            or any(type(n) is not str for n in need_ids) or len(set(need_ids)) != len(need_ids)):
        raise ValueError('CAD_VERIFICATION_NEED_IDS')
    known = {n['need_id'] for n in run.get('plan_requirements', {}).get('before_apply', [])}
    if not set(need_ids) <= known:
        raise ValueError('CAD_VERIFICATION_UNKNOWN_OBLIGATION')
    return {'policy': 'EXPLICIT_REGISTERED_CHECKER_SELECTION_V1', 'provider': provider(),
        'specification': spec, 'need_ids': sorted(need_ids), 'candidate_digest': digest(run['candidate_changes']),
        'source_pins_digest': digest(run['source_pins']), 'authority_effect': 'NONE',
        'qualification': 'OPERATOR_SELECTED_CASE_SCOPE;REVIEW_MUST_CHECK_PREDICATES'}


def preparation(fleet, run):
    """Offer a new checker program without executing or changing a mission."""
    if (run.get('state') != 'NEEDS_VERIFICATION' or not run.get('candidate_changes')
            or not run.get('change_bundle') or not run.get('result')
            or not available(run.get('source_pins', []), run.get('source_baseline', {}))
            or any(c['path'] not in PATHS for c in run['candidate_changes'])
            or run.get('verification_provider_extension') and
                run.get('review_package', {}).get('data', {}).get('behavior_evidence', {}).get('status') != 'UNAVAILABLE'):
        return None
    needs = deepcopy(run.get('plan_requirements', {}).get('before_apply', []))
    if not needs:
        return None
    record = fleet.o._load(run['id'])
    return {'provider': provider(), 'provider_digest': digest(provider()), 'obligations': needs,
        'prepare': {'parent_id': record['id'], 'expected_parent_revision': record['revision'],
            'expected_parent_digest': record['digest'], 'expected_candidate_digest': digest(run['candidate_changes'])},
        'maximum_local_invocations': 0, 'automatic_start': False,
        'qualification': CONTRACT['qualification']}


def failure_handoff(run):
    """Carry measured failures into a new proposal; never reuse them as proof."""
    package = run.get('review_package') or {}
    data = package.get('data') or {}
    observed = data.get('behavior_evidence') or {}
    if (run.get('state') != 'REJECTED' or run.get('source_effect', 'NONE') != 'NONE'
            or package.get('digest') != digest(data) or observed.get('policy') != POLICY
            or observed.get('status') != 'FAIL'
            or observed.get('candidate_digest') != digest(run.get('candidate_changes', []))):
        return None
    failed = [{'case': row['case'], 'reason': str(row.get('reason', 'failed'))[:600],
        'observed': deepcopy(row.get('observed'))} for row in observed.get('cases', []) if row.get('status') == 'FAIL'][:8]
    if not failed:
        return None
    obligations = sorted(row['need_id'] for row in data.get('plan_verification', {}).get('obligations', [])
        if row.get('status') == 'FAIL' and row.get('proof', {}).get('provider') == POLICY
        and row.get('proof', {}).get('observed', {}).get('owner_evidence_digest') == digest(observed))
    if not obligations:
        return None
    return {'policy': 'CAD_MEASURED_FAILURE_HANDOFF_V1', 'predecessor_id': run['id'],
        'candidate_digest': observed['candidate_digest'], 'evidence_digest': digest(observed),
        'source_pins_digest': digest(run['source_pins']), 'obligation_ids': obligations, 'failed_cases': failed,
        'qualification': 'ARCHIVED_FAILURES_FOR_NEW_PLANNING;RECHECK_PINS_AND_RUN_NEW_TESTS;NOT_CURRENT_PROOF_OR_WRITE_AUTHORITY'}


def verify(run):
    from .development_verification import _postimages
    files = _postimages(run)
    selected = run.get('verification_provider_extension')
    spec = specification(selected['specification'] if selected else
        {'provider': POLICY, 'width_ratio': None})
    actual_provider = provider()
    expected_provider = selected['provider'] if selected else actual_provider
    base = {'policy': POLICY, 'required': True, 'candidate_digest': digest(run['candidate_changes']),
        'contract': deepcopy(CONTRACT), 'qualification': CONTRACT['qualification']}
    if not actual_provider or actual_provider != expected_provider:
        raise ConflictError('CAD_VERIFICATION_IMPLEMENTATION_CHANGED')
    if not available(run['source_pins'], run['source_baseline']) or any(c['path'] not in PATHS for c in run['candidate_changes']):
        return {**base, 'status': 'UNAVAILABLE', 'cases': [], 'findings': ['CAD_PINNED_SCOPE_REQUIRED']}
    payload = {'schema': 'lion.cad-browser-input/v1', 'baseline': {p: run['source_baseline'][p] for p in PATHS},
        'candidate': {p: files[p] for p in PATHS}, 'specification': spec}
    if any(len(text.encode()) > 524288 for group in ('baseline', 'candidate') for text in payload[group].values()):
        return {**base, 'status': 'UNAVAILABLE', 'cases': [], 'findings': ['CAD_FILE_INPUT_BUDGET']}
    request = digest({'input': payload, 'provider': actual_provider,
        'candidate_digest': base['candidate_digest'], 'source_pins': run['source_pins']})
    saved = run.get('cad_verification_receipt')
    if saved:
        if saved.get('request_digest') != request or digest(saved.get('observation')) != saved.get('observation_digest'):
            raise ConflictError('CAD_VERIFICATION_RECEIPT_CHANGED')
        return deepcopy(saved['observation'])
    if sha256(ENGINE.read_bytes()).hexdigest() != ENGINE_SHA256:
        raise ConflictError('CAD_VERIFICATION_ENGINE_CHANGED')
    try:
        with tempfile.TemporaryDirectory(prefix='lion-cad-check-') as directory:
            stage = Path(directory)
            for name in ASSETS:
                (stage / name).write_bytes((DATA / name).read_bytes())
            (stage / 'input.json').write_text(json.dumps(payload, ensure_ascii=True), encoding='utf-8')
            env = {k: v for k, v in os.environ.items() if k.upper() not in
                {'NODE_OPTIONS', 'NODE_PATH', 'ELECTRON_RUN_AS_NODE', 'ELECTRON_ENABLE_LOGGING'}}
            result = subprocess.run([str(ENGINE), str(stage / ASSETS[0])], cwd=stage, env=env,
                capture_output=True, timeout=45, creationflags=subprocess.CREATE_NO_WINDOW)
            output = stage / 'result.json'
            if not output.is_file() or output.stat().st_size > 131072:
                raise ValueError('CAD_BROWSER_RESULT_MISSING_OR_OVERSIZE:' + str(result.returncode))
            observed = json.loads(output.read_text(encoding='utf-8'))
            expected_cases = set(CASE_IDS) | ({'desktop_width_ratio'} if spec['width_ratio'] is not None else set())
            if (result.returncode or observed.get('schema') != 'lion.cad-browser-result/v1'
                    or observed.get('status') not in {'PASS', 'FAIL'} or type(observed.get('cases')) is not list
                    or len(observed['cases']) != len(expected_cases)
                    or {c.get('case') for c in observed['cases']} != expected_cases
                    or any(c.get('status') not in {'PASS', 'FAIL'} for c in observed['cases'])
                    or observed['status'] != ('FAIL' if any(c['status'] == 'FAIL' for c in observed['cases']) else 'PASS')
                    or any(observed.get(k) is not v for k, v in {'renderer_hidden': True, 'sandbox': True,
                        'temporary_profile': True, 'external_network_allowed': False}.items())):
                raise ValueError('CAD_BROWSER_RESULT_INVALID')
            value = {**base, **observed, 'request_digest': request,
                'provider_digest': digest(actual_provider), 'specification': spec,
                'findings': [c['case'] + ': ' + str(c.get('reason', 'failed')) for c in observed['cases'] if c['status'] == 'FAIL']}
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        value = {**base, 'status': 'UNAVAILABLE', 'cases': [], 'findings': [str(error)[:600]],
            'request_digest': request, 'provider_digest': digest(actual_provider), 'specification': spec}
    run['cad_verification_receipt'] = {'request_digest': request, 'observation': deepcopy(value),
        'observation_digest': digest(value), 'qualification': 'OWNER_OBSERVATION_READBACK;NO_SECOND_BROWSER_EXECUTION'}
    return value
