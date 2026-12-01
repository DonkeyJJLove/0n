"""A bounded walkthrough of pinned Python call sites. Inspects source without importing it."""
import re

from . import live_manifest
from .architecture import stable_id
from .source_model import project_source_reading
from .store import ConflictError, digest

MAX_SOURCE = 256 * 1024


def _catalog_source(live, project, artifact):
    project_id, meta = project['project_id'], project['metadata']
    saved, root = live._binding(project_id)
    if root is None:
        raise ValueError('NO_REGISTERED_FILESYSTEM_SOURCE')
    generation = meta.get('live_generation')
    if generation:
        row, root = live._generation(project_id, generation)
        cid, rev = row['catalog_id'], row['catalog_revision']
    else:
        binding = saved['metadata'].get('catalog_view') or saved['metadata'].get('self_spawn') or {}
        cid, rev = binding.get('catalog_id'), binding.get('revision') or binding.get('catalog_revision')
    view = meta.get('catalog_view') or meta.get('self_spawn') or {}
    if not isinstance(view, dict):
        raise ValueError('SOURCE_CATALOG_PIN_MISMATCH')
    if not cid or not rev or view.get('catalog_id') != cid or (view.get('revision') or view.get('catalog_revision')) != rev:
        raise ValueError('SOURCE_CATALOG_PIN_MISMATCH')
    identity = artifact['id']
    if artifact['metadata'].get('navigation_role') == 'context_boundary':
        navigation = meta.get('navigation', {})
        target = artifact['metadata'].get('navigation_target_id')
        if not isinstance(navigation, dict) or not isinstance(target, str) or identity != stable_id(
                'scope-boundary', cid, navigation.get('mode'), navigation.get('node_id'), target):
            raise ValueError('SOURCE_BOUNDARY_PIN_MISMATCH')
        identity = target
    # Older saved self-projects use a stable, distinct ID for their scene
    # artifacts. Use the server-saved mapping for that exact identity only.
    old = next((a for a in saved['artifacts'] if a['id'] == identity), None)
    if old and not generation:
        identity = old['metadata'].get('self_source', {}).get('catalog_node_id') or old['metadata'].get('catalog_node_id') or identity
    node = live.catalogs.node_detail(cid, identity, revision=rev, limit=1)['node']
    if node['kind'] not in {'file', 'function', 'method', 'class'}:
        raise ValueError('SOURCE_SELECTION_UNSUPPORTED')
    ref = node['source']
    path = live_manifest.valid_path(ref['path'])
    if not path.lower().endswith('.py'):
        raise ValueError('PYTHON_SOURCE_REQUIRED')
    sha = ref.get('sha256')
    if not sha:
        raise ValueError('SOURCE_SHA256_UNAVAILABLE')
    if generation:
        reading = live.read(project_id, generation, path)
        if reading['sha256'] != sha:
            raise ValueError('SOURCE_CATALOG_PIN_MISMATCH')
    else:
        from hashlib import sha256
        raw = live_manifest.read_bytes(root, path)
        if sha256(raw).hexdigest() != sha:
            raise ValueError('SOURCE_PINNED_BYTES_CHANGED')
        reading = {'text': raw.decode('utf-8'), 'sha256': sha, 'path': path}
    supplied = artifact['metadata'].get('source_binding', {})
    if supplied and (not isinstance(supplied, dict) or supplied.get('path') != path or supplied.get('sha256') != sha):
        raise ValueError('SOURCE_ARTIFACT_PIN_MISMATCH')
    return reading, cid, ref.get('line_start') if node['kind'] != 'file' else None


def _interior_source(server, project, identity):
    model = project['metadata']['source_model']
    root = str(server.self_workspace.root)
    if not isinstance(model, dict) or model.get('source_root') != root:
        raise ValueError('SOURCE_ROOT_NOT_CONFIGURED')
    path = live_manifest.valid_path(model['path'])
    if not path.lower().endswith('.py'):
        raise ValueError('PYTHON_SOURCE_REQUIRED')
    # This is the same read policy used to create the file interior. Never use
    # a root supplied by a client to open a path.
    reading = server.control.dispatch('source.read', {'path': path, 'max_bytes': MAX_SOURCE})['result']
    if reading.get('kind') != 'file' or reading.get('readonly') or reading.get('sha256') != model.get('sha256'):
        raise ValueError('SOURCE_PINNED_BYTES_CHANGED')
    if reading['bytes'] > MAX_SOURCE:
        raise ValueError('SOURCE_PROCESS_SIZE_LIMIT')
    confirmed = project_source_reading(reading, root, model.get('symbol'))['project']
    if confirmed['project_id'] != project['project_id']:
        raise ValueError('SOURCE_SELECTION_PIN_MISMATCH')
    node = next((a for a in confirmed['artifacts'] if a['id'] == identity), {})
    if node.get('kind') not in {'file', 'function', 'method', 'class'}:
        raise ValueError('SOURCE_SELECTION_UNSUPPORTED')
    loc = node['metadata']['self_source']
    return reading, None, loc.get('line') if node['kind'] != 'file' else None


def _explorer_source(live, project, selected):
    if not isinstance(selected, dict) or set(selected) != {'project_id','generation','catalog_id','catalog_revision','path','sha256'}:
        raise ValueError('SOURCE_FILE_PIN_REQUIRED')
    project_id, generation = selected['project_id'], selected['generation']
    if project_id != project['project_id'] or generation != project['metadata'].get('live_generation'):
        raise ValueError('SOURCE_FILE_PROJECT_OR_GENERATION_MISMATCH')
    row, _ = live._generation(project_id, generation)
    view = project['metadata'].get('catalog_view', {})
    if (not isinstance(view, dict) or row['catalog_id'] != selected['catalog_id'] or row['catalog_revision'] != selected['catalog_revision']
            or row['catalog_id'] != view.get('catalog_id') or row['catalog_revision'] != view.get('revision')):
        raise ValueError('SOURCE_FILE_CATALOG_MISMATCH')
    path = live_manifest.valid_path(selected['path'])
    if not path.lower().endswith('.py'):
        raise ValueError('PYTHON_SOURCE_REQUIRED')
    reading = live.read(project_id, generation, path)
    if reading['sha256'] != selected['sha256']:
        raise ValueError('SOURCE_FILE_BYTES_MISMATCH')
    return reading, row['catalog_id'], None


def selected_process(server, project, identity=None, selected_file=None, choices=None, expected_sha=None):
    if choices is not None and (not isinstance(choices, dict) or len(choices) > 64 or any(
        not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_.:@/-]{1,160}', key)
        or type(value) is not bool for key, value in choices.items()
    )):
        raise ValueError('SIMULATION_CHOICES_INVALID')
    if choices and (not isinstance(expected_sha, str) or not re.fullmatch(r'[a-f0-9]{64}', expected_sha)):
        raise ValueError('SIMULATION_CHOICE_SOURCE_PIN_REQUIRED')
    if selected_file is not None:
        if identity or not isinstance(selected_file, dict) or not isinstance(selected_file.get('path'), str):
            raise ValueError('SIMULATION_SELECTION_INVALID')
        identity = 'file:' + live_manifest.valid_path(selected_file['path'])
    if not isinstance(identity, str) or not identity:
        return None
    artifact = next((a for a in project['artifacts'] if a['id'] == identity), None)
    if selected_file is None:
        if artifact is None:
            raise ValueError('SIMULATION_SELECTION_NOT_IN_PROJECT')
        meta = artifact['metadata']
        if not any(meta.get(k) for k in ('self_source', 'source_workspace', 'source_binding', 'catalog_node_id')):
            return None
    report = dict(qualification='STATIC_SOURCE', runtime_observed=False, artifact_id=identity,
                  project_id=project['project_id'], process_id='source-process:' + digest([project['project_id'], identity]),
                  steps=[], truncated=False)
    try:
        if selected_file is not None:
            reading, cid, line = _explorer_source(server.live_workspace, project, selected_file)
        elif project['metadata'].get('source_model'):
            reading, cid, line = _interior_source(server, project, identity)
        else:
            reading, cid, line = _catalog_source(server.live_workspace, project, artifact)
        report.update(path=reading['path'], sha256=reading['sha256'], catalog_id=cid,
                      generation=project['metadata'].get('live_generation'))
        if choices and reading['sha256'] != expected_sha:
            raise ValueError('SIMULATION_CHOICE_SOURCE_PIN_CHANGED')
        if len(reading['text'].encode('utf-8')) > MAX_SOURCE:
            raise ValueError('SOURCE_PROCESS_SIZE_LIMIT')
        from .source_process_scenario import model_scenario
        scenario = model_scenario(reading['text'], reading['path'], line, choices)
        report.update(scenario=scenario, steps=scenario['steps'], truncated=scenario['truncated'],
                      status=scenario['status'])
        if scenario.get('reason'):
            report['reason'] = scenario['reason']
        elif not scenario['steps']:
            report['reason'] = 'NO_REACHABLE_CALL_OR_GUARD'
    except (KeyError, OSError, ValueError, UnicodeError, RecursionError, ConflictError, SyntaxError) as error:
        # Keep diagnostics durable without copying source strings or absolute paths.
        code = str(error)
        report.update(status='UNAVAILABLE', reason=code if code and code.isascii() and code.replace('_', '').isalnum()
                      else 'SOURCE_PROCESS_EVIDENCE_UNAVAILABLE')
    report['run_id'] = server.catalogs.save_simulation(report, report.get('catalog_id'))
    return report
