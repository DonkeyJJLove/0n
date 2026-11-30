"""Bind exact named verification capabilities to bounded, registered checks.

A model's requirement selects an available checker, never a command or new
executor. Checks observe an immutable in-memory candidate; only the existing
source owner can authorize writes after a separately bound SaaS review.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import PurePosixPath
import ast
import json
import os
import shutil
import subprocess

from .store import ConflictError, digest

POLICY = 'EXPLICIT_VERIFICATION_BINDINGS_V1'
SCHEMA = 'lion.verification-bindings/v1'
STATIC = {'PYTHON_AST_PARSE': {'.py'}, 'JSON_PARSE': {'.json'},
          'NODE_SYNTAX_CHECK': {'.js', '.mjs', '.cjs'}}
MAX_BYTES = 512 * 1024


def catalog(run):
    """Describe actual owner-advertised providers, without executing a check."""
    from .development_behavior import CONTRACT
    pins = {p['path']: p['sha256'] for p in run.get('source_pins', [])}
    capabilities = run.get('execution_capabilities') or {}
    available = run.get('planning_data', {}).get('available_behavior_contracts', [])
    providers = []
    for name, suffixes in STATIC.items():
        paths = sorted({row['path'] for row in capabilities.get('files', [])
            if row.get('static_checker') == name and row.get('path') in pins
            and row.get('sha256') == pins[row['path']]
            and PurePosixPath(row['path']).suffix.lower() in suffixes})
        if paths:
            providers.append({'id': name, 'kind': 'STATIC', 'paths': paths,
                'scope': 'Parse the complete candidate bytes only; no behavior or goal claim.',
                'engine_policy': 'FIXED_STATIC_CHECKERS_V1'})
    matches = [c for c in available if c == CONTRACT]
    if len(matches) == 1 and CONTRACT['path'] in pins:
        providers.append({'id': CONTRACT['policy'], 'kind': 'BEHAVIOR',
            'paths': [CONTRACT['path']], 'scope': CONTRACT['scope'],
            'contract': deepcopy(CONTRACT), 'engine_policy': CONTRACT['policy']})
    from .development_cad_verification import provider as cad_provider, CONTRACT as CAD_CONTRACT
    extension = run.get('verification_provider_extension')
    cad = cad_provider()
    if extension:
        if (extension.get('provider') != cad or extension.get('candidate_digest') != digest(run.get('candidate_changes', []))
                or extension.get('source_pins_digest') != digest(run.get('source_pins', []))):
            raise ConflictError('FLEET_VERIFICATION_EXTENSION_CHANGED')
    if cad and (extension or CAD_CONTRACT in available) and set(cad['paths']) <= set(pins):
        providers.append(cad)
    return {'schema': 'lion.verification-catalog/v1', 'policy': POLICY,
        'providers': sorted(providers, key=lambda item: item['id']),
        'source_pins_digest': digest(run.get('source_pins', [])),
        'capability_registry_digest': digest(capabilities), 'behavior_catalog_digest': digest(available),
        'authority_effect': 'NONE', 'qualification': 'OWNER_REGISTERED_CHECKERS;NOT_CHECK_EXECUTION'}


def _worker_paths(run, plan):
    paths = {path for task in plan.get('worker_tasks', [])
        for path in task.get('order', {}).get('source_refs', [])}
    if paths - {p['path'] for p in run.get('source_pins', [])}:
        raise ValueError('FLEET_VERIFICATION_TASK_SCOPE')
    return paths


def _binding(need, providers, task_paths, default_provider=None, explicit_provider=None):
    name = explicit_provider or need.get('capability') or default_provider; provider = providers.get(name)
    paths = []
    reason = 'PROVIDER_NOT_NAMED' if not name else 'PROVIDER_UNAVAILABLE'
    if provider:
        paths = sorted(set(provider['paths']) & task_paths)
        if need.get('path'):
            paths = [need['path']] if need['path'] in paths else []
        reason = None if paths else 'PROVIDER_OUTSIDE_TASK_SCOPE'
    return {'need_id': need['need_id'], 'requirement_digest': digest(need),
        'predicate_digest': digest(need.get('predicate', need['reason'])),
        'provider': name, 'provider_digest': digest(provider) if provider else None,
        'paths': paths, 'status': 'BOUND' if paths else 'UNAVAILABLE', 'reason': reason,
        'selection': 'EXPLICIT_CHECKER_SELECTION' if explicit_provider else 'EXPLICIT_CAPABILITY' if need.get('capability') else 'EXPLICIT_PROFILE' if default_provider else 'UNSPECIFIED',
        'qualification': 'NAMED_PROVIDER_CASES_ONLY;NO_EXECUTION_OR_WRITE_AUTHORITY'}


def _derive(run, plan):
    from .development_coordination import normalize_needs
    current = catalog(run); providers = {p['id']: p for p in current['providers']}
    paths = _worker_paths(run, plan)
    from .development_capability_phases import verification_requirements
    needs = verification_requirements(run,plan,normalize_needs(plan.get('needs', []),run)) if plan.get('worker_tasks') else []
    profile = plan.get('verification_profile'); profile_binding = None
    if profile is not None:
        if profile not in providers:
            raise ValueError('FLEET_VERIFICATION_PROFILE_UNAVAILABLE: ' + str(profile))
        provider = providers[profile]
        selected = sorted(set(provider['paths']) & paths)
        if not selected:
            raise ValueError('FLEET_VERIFICATION_PROFILE_OUTSIDE_TASK_SCOPE')
        profile_binding = {'provider': profile, 'provider_digest': digest(provider), 'paths': selected,
            'status': 'BOUND', 'qualification': 'EXPLICIT_PROFILE;NO_EXECUTION_OR_WRITE_AUTHORITY'}
    extension = run.get('verification_provider_extension') or {}
    explicit = {key: extension['provider']['id'] for key in extension.get('need_ids', [])}
    if set(explicit) - {n['need_id'] for n in needs}:
        raise ValueError('FLEET_VERIFICATION_SELECTION_UNKNOWN_NEED')
    bindings = [_binding(need, providers, paths, profile, explicit.get(need['need_id'])) for need in needs]
    names = {row['provider'] for row in bindings if row['status'] == 'BOUND'}
    if profile_binding: names.add(profile)
    behaviors = [providers[name]['contract'] for name in sorted(names)
        if providers[name]['kind'] == 'BEHAVIOR']
    if len(behaviors) > 1: raise ValueError('FLEET_VERIFICATION_BEHAVIOR_CONFLICT')
    return {'schema': SCHEMA, 'policy': POLICY, 'plan_digest': digest(plan),
        'catalog_digest': digest(current), 'source_pins_digest': current['source_pins_digest'],
        'bindings': sorted(bindings, key=lambda item: item['need_id']),
        'profile_binding': profile_binding,
        'candidate_binding': 'EXACT_CANDIDATE_AND_BUNDLE_IN_EVIDENCE',
        'authority_effect': 'NONE'}, behaviors[0] if behaviors else None


def bind(run, plan):
    """Freeze names/scopes before worker admission; no check or inference runs."""
    bindings, behavior = _derive(run, plan)
    run['verification_bindings'] = bindings
    run.pop('selected_behavior_contract', None)
    if behavior: run['selected_behavior_contract'] = deepcopy(behavior)
    return deepcopy(bindings)


def _current(run):
    plan = run.get('result') or {}
    expected, behavior = _derive(run, plan)
    if (expected != run.get('verification_bindings')
            or behavior != run.get('selected_behavior_contract')):
        raise ConflictError('FLEET_VERIFICATION_BINDINGS_CHANGED')
    return expected, {p['id']: p for p in catalog(run)['providers']}


def _postimages(run):
    pins = {p['path']: p['sha256'] for p in run.get('source_pins', [])}
    files = deepcopy(run.get('source_baseline', {}))
    for path, pin in pins.items():
        if not isinstance(files.get(path), str) or sha256(files[path].encode()).hexdigest() != pin:
            raise ConflictError('FLEET_VERIFICATION_SOURCE_BASELINE_CHANGED')
    seen = set()
    for change in run.get('candidate_changes', []):
        path = change.get('path')
        if (path not in pins or path in seen or change.get('expected_sha256') != pins[path]
                or not isinstance(change.get('content'), str)):
            raise ConflictError('FLEET_VERIFICATION_CANDIDATE_SCOPE')
        seen.add(path); files[path] = change['content']
    return files


def _static(name, paths, files):
    cases = []; executable = shutil.which('node') if name == 'NODE_SYNTAX_CHECK' else None
    for path in paths:
        text = files[path]; row = {'path': path, 'postimage_sha256': sha256(text.encode()).hexdigest()}
        if len(text.encode()) > MAX_BYTES:
            cases.append({**row, 'status': 'UNAVAILABLE', 'reason': 'STATIC_INPUT_BUDGET'}); continue
        try:
            if name == 'PYTHON_AST_PARSE': ast.parse(text.lstrip('\ufeff'), filename=path)
            elif name == 'JSON_PARSE':
                def nonfinite(value): raise ValueError('Nonfinite JSON constant: ' + value)
                json.loads(text.lstrip('\ufeff'), parse_constant=nonfinite)
            elif name == 'NODE_SYNTAX_CHECK':
                if not executable:
                    cases.append({**row, 'status': 'UNAVAILABLE', 'reason': 'NODE_EXECUTABLE_UNAVAILABLE'}); continue
                arguments = [executable, '--check']
                if PurePosixPath(path).suffix.lower() != '.cjs': arguments += ['--input-type=module']
                checked = subprocess.run(arguments, input=text.encode(), capture_output=True, timeout=15,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
                if checked.returncode:
                    cases.append({**row, 'status': 'FAIL', 'reason': checked.stderr.decode('utf-8', errors='replace')[:1500]}); continue
            else: raise ValueError('UNKNOWN_STATIC_PROVIDER')
        except (SyntaxError, ValueError) as error:
            cases.append({**row, 'status': 'FAIL', 'reason': str(error)[:1500]}); continue
        except (OSError, RecursionError, subprocess.TimeoutExpired) as error:
            cases.append({**row, 'status': 'UNAVAILABLE', 'reason': type(error).__name__}); continue
        cases.append({**row, 'status': 'PASS'})
    status = 'FAIL' if any(c['status'] == 'FAIL' for c in cases) else 'UNAVAILABLE' if any(c['status'] != 'PASS' for c in cases) or not cases else 'PASS'
    return {'provider': name, 'status': status, 'cases': cases,
        'executable': executable, 'qualification': 'STATIC_PARSE_ONLY;NO_IMPORTS_OR_CANDIDATE_EXECUTION'}


def evidence(run, behavior):
    """Recompute trusted check output over exact candidate bytes and bindings."""
    bindings, providers = _current(run); files = _postimages(run)
    by_id = {n['need_id']: n for n in run.get('plan_requirements', {}).get('before_apply', [])}
    candidate = digest(run.get('candidate_changes', []))
    # Owner apply/readback receipts evolve the bundle artifact. Verification
    # remains bound to the immutable proposal reviewed before those effects;
    # source owners separately validate their current bundle and receipts.
    bundle = run.get('reviewed_bundle_digest') or (run.get('change_bundle') or {}).get('artifact_digest')
    context = {'candidate_digest': candidate, 'bundle_digest': bundle,
        'source_pins_digest': bindings['source_pins_digest'], 'catalog_digest': bindings['catalog_digest'],
        'bindings_digest': digest(bindings), 'plan_digest': bindings['plan_digest']}
    cache = {}; rows = []
    requests = deepcopy(bindings['bindings'])
    if bindings['profile_binding']:
        profile = bindings['profile_binding']
        requests.append({**profile, 'need_id': 'profile:' + digest(profile),
            'requirement_digest': digest(profile), 'predicate_digest': digest(providers[profile['provider']]['scope']),
            'profile_only': True})
    for binding in requests:
        raw = by_id.get(binding['need_id'])
        if binding.get('profile_only'):
            raw = {'kind': 'VERIFICATION', 'capability': binding['provider'],
                'reason': 'Explicit verification_profile requires this registered check.',
                'predicate': providers[binding['provider']]['scope'], 'need_id': binding['need_id']}
        elif raw is None or digest(raw) != binding['requirement_digest']:
            raise ConflictError('FLEET_VERIFICATION_REQUIREMENT_CHANGED')
        key = digest({'provider': binding['provider'], 'paths': binding['paths']})
        observed = {'provider': binding['provider'], 'status': 'UNAVAILABLE', 'cases': [],
            'reason': binding.get('reason'), 'qualification': 'NO_REGISTERED_EXECUTION_FOR_THIS_REQUIREMENT'}
        if binding['status'] == 'BOUND':
            if key not in cache:
                provider = providers[binding['provider']]
                if provider['kind'] == 'BEHAVIOR':
                    from .development_behavior import verify_behavior
                    actual = verify_behavior(run)
                    if actual != behavior: raise ConflictError('FLEET_VERIFICATION_BEHAVIOR_CHANGED')
                    # The full cases already live in behavior_evidence. Bind
                    # that exact owner observation instead of sending it twice.
                    cache[key] = {'provider': binding['provider'], 'status': actual['status'],
                        'owner_evidence_digest': digest(actual), 'cases_count': len(actual.get('cases', [])),
                        'candidate_digest': actual.get('candidate_digest'),
                        'qualification': actual.get('qualification'),
                        'owner_evidence': 'review_package.data.behavior_evidence'}
                else: cache[key] = _static(binding['provider'], binding['paths'], files)
            observed = cache[key]
        proof = {**context, 'need_id': binding['need_id'],
            'requirement_digest': binding['requirement_digest'], 'predicate_digest': binding['predicate_digest'],
            'provider': binding['provider'], 'provider_digest': binding['provider_digest'],
            'paths': binding['paths'], 'observed': observed}
        rows.append({'need_id': binding['need_id'], 'requirement': deepcopy(raw) if raw else None,
            'status': observed['status'], 'evidence_digest': digest(proof) if observed['status'] in {'PASS', 'FAIL'} else None,
            'proof': proof, 'qualification': 'PROVIDER_CASES_ONLY;REVIEW_MUST_CHECK_PREDICATE_SCOPE'})
    return {'policy': 'STAGED_PLAN_REQUIREMENTS_V1', **context, 'obligations': rows,
        'unresolved': [r['need_id'] for r in rows if r['status'] != 'PASS'],
        'qualification': 'REGISTERED_PROVIDER_CASES_ONLY;NOT_GENERAL_GOAL_VERIFICATION'}
