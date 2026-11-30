"""Resolve typed source inputs through the existing pinned source owner.

Availability, model exposure and execution admission are separate facts. This
module performs no inference, source writes, task mutation or external sends.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import PurePosixPath

from .store import ConflictError, digest

POLICY = 'PINNED_SOURCE_INPUT_RESOLUTION_V1'
EXCLUDED_NAMES = frozenset({'automatic_context_r16_7_5.html'})
_CONTRACT = {'policy': POLICY, 'pinned_inputs': 'OWNER_BASELINE_AND_EXPLICIT_TASK_REQUIREMENT',
    'lookup': 'EXACT_RELATIVE_PATH_BEFORE_HEURISTIC_SUGGESTIONS',
    'max_selected_files': 16, 'max_baseline_bytes': 512 * 1024,
    'new_sources': 'PREPARE_NEW_PINNED_PROGRAM_AND_EXPLICIT_START',
    'model_input_budget': 'UNCHANGED_EXACT_WORKER_PREFLIGHT', 'authority_effect': 'NONE'}


def contract():
    return deepcopy(_CONTRACT)


def enabled(run):
    if 'source_input_contract' not in run:
        return False
    if run['source_input_contract'] != _CONTRACT:
        raise ConflictError('DEVELOPMENT_SOURCE_INPUT_CONTRACT_CHANGED')
    return True


def allowed_path(path):
    from .development_coordination import _path
    _path(path)
    if PurePosixPath(path).name in EXCLUDED_NAMES:
        raise ValueError('DEVELOPMENT_SOURCE_EXCLUDED')
    return path


def resolve_pinned_input(run, plan, need):
    """A worker can read its complete pinned input without a new SaaS read.

    Require a complete baseline proof and an explicit task requirement covering
    the need. A task's plain source_refs is insufficient. Existing preflight
    still admits the actual rendered input, including its full required bytes.
    """
    if not enabled(run) or need.get('kind') not in {'INPUT_FILE', 'READ_RANGE'}:
        return None
    if need.get('reason', '').startswith('SOURCE_CHANGED:'):
        return None
    path = allowed_path(need['path'])
    pins = [p for p in run.get('source_pins', []) if p['path'] == path]
    text = run.get('source_baseline', {}).get(path)
    if (len(pins) != 1 or type(text) is not str or pins[0].get('readonly')
            or len(text.encode('utf-8')) != pins[0].get('bytes')
            or sha256(text.encode('utf-8')).hexdigest() != pins[0]['sha256']
            or need.get('sha256', pins[0]['sha256']) != pins[0]['sha256']):
        return None
    from .development_sources import source_windows
    from .development_coordination import normalize_needs
    from .development_source_requirements import normalize, schema
    requested = normalize_needs([{k:v for k,v in need.items() if k != 'need_id'}], run)
    wanted = source_windows(path, text, '', 0, requested, pins[0]['sha256'], infer_requirements=False)
    if wanted['unresolved_requirements'] or not wanted['context_windows']:
        return None
    tasks = []
    for index, task in enumerate(plan.get('worker_tasks', [])):
        if path not in task.get('order', {}).get('source_refs', []):
            continue
        # The owned typed task port checks original hashes before any rebinding.
        requirements = normalize(run, task, index, port=schema(whole_files=True))
        supplied = source_windows(path, text, '', 0, requirements, pins[0]['sha256'], infer_requirements=False)
        if supplied['unresolved_requirements']:
            continue
        if all(any(span['start_line'] <= want['start_line'] and span['end_line'] >= want['end_line']
                   for span in supplied['context_windows']) for want in wanted['context_windows']):
            tasks.append(task['id'])
    if not tasks:
        return None
    return {'policy': POLICY, 'status': 'PINNED_INPUT_AVAILABLE_FOR_WORKER', 'path': path,
        'sha256': pins[0]['sha256'], 'bytes': pins[0]['bytes'], 'task_ids': tasks,
        'required_ranges': [{k:row[k] for k in ('start_line', 'end_line')} for row in wanted['context_windows']],
        'model_read': 'NOT_ASSERTED', 'worker_preflight': 'REQUIRED_BEFORE_INFERENCE',
        'authority_effect': 'NONE', 'source_write_count': 0}


def discover_required(source, run):
    """Read exact typed requirements first; never select a similar file as fact.

    All retained pins must still be current. New sources are recommendations
    for a fresh program only. A missing path remains missing even if lexical
    discovery finds plausible alternatives.
    """
    from .development_coordination import _legacy_needs, _public_needs, normalize_needs
    from .development_sources import source_windows, symbols, window
    needs = _legacy_needs(run)
    requested = [n for n in needs if n['kind'] in {'INPUT_FILE', 'READ_RANGE'}]
    pins = {p['path']:p for p in run['source_pins']}
    rows, reads, candidates, selection = [], {}, {}, []
    failures = []
    def read(path):
        allowed_path(path)
        if path not in reads:
            current = source.read(path)
            if (current.get('readonly') or type(current.get('text')) is not str
                    or sha256(current['text'].encode('utf-8')).hexdigest() != current.get('sha256')):
                raise ValueError('SOURCE_UNAVAILABLE_OR_INVALID')
            reads[path] = current
        return reads[path]
    def candidate(path, current, required=False):
        if path in candidates:
            if required:candidates[path]['required'] = True
            return
        candidates[path] = {'path':path, 'sha256':current['sha256'], 'bytes':current['bytes'],
            'selected':path in pins, 'required':required, 'score':1000 if required else 900,
            'reason':'EXACT_TYPED_REQUIREMENT' if required else 'RETAINED_SOURCE', 'matches':[],
            'symbols':symbols(path, current['text'])[:12],
            'excerpt':window(current['text'], run['description'], 500), 'writable':True}
    for pin in run['source_pins']:
        try:
            current = read(pin['path'])
            if current['sha256'] != pin['sha256']:
                raise ValueError('SOURCE_CHANGED')
            selection.append({'path':pin['path'], 'sha256':current['sha256']})
            candidate(pin['path'], current)
        except (ValueError, OSError) as error:
            failures.append({'path':pin['path'], 'status':'RETAINED_SOURCE_UNAVAILABLE', 'reason':str(error)[:200]})
    for need in requested:
        row = {'need_id':need['need_id'], 'requirement':deepcopy(need), 'path':need['path']}
        try:
            if need.get('reason', '').startswith('SOURCE_CHANGED:'):
                raise ValueError('SOURCE_CHANGED')
            current = read(need['path'])
            expected = need.get('sha256') or pins.get(need['path'], {}).get('sha256')
            if expected and expected != current['sha256']:
                raise ValueError('SOURCE_CHANGED')
            single_run = {'source_pins':[{'path':need['path'], 'sha256':current['sha256']}],
                'source_baseline':{need['path']:current['text']}}
            normalized = normalize_needs(_public_needs([need]), single_run)
            projection = source_windows(need['path'], current['text'], '', 0, normalized,
                current['sha256'], infer_requirements=False)
            if projection['unresolved_requirements'] or not projection['context_windows']:
                row.update(status='RANGE_UNRESOLVED', diagnostics=projection['unresolved_requirements'])
            else:
                row.update(status='AVAILABLE_PINNED' if need['path'] in pins else 'FOUND_NEW_SOURCE',
                    sha256=current['sha256'], bytes=current['bytes'],
                    requirements=_public_needs(normalized),
                    ranges=[{k:r[k] for k in ('start_line','end_line')} for r in projection['context_windows']])
                candidate(need['path'], current, True)
                if need['path'] not in {s['path'] for s in selection}:
                    selection.append({'path':need['path'], 'sha256':current['sha256']})
        except FileNotFoundError:
            row.update(status='PATH_NOT_FOUND')
        except (ValueError, OSError) as error:
            row.update(status='SOURCE_CHANGED' if str(error) == 'SOURCE_CHANGED' else 'SOURCE_UNAVAILABLE',
                reason=str(error)[:200])
        rows.append(row)
    total = sum(reads[s['path']]['bytes'] for s in selection)
    if len(selection) > 16 or total > 512 * 1024:
        failures.append({'status':'SOURCE_SCOPE_BUDGET', 'selected_files':len(selection), 'baseline_bytes':total})
    unresolved = [r for r in rows if r['status'] not in {'AVAILABLE_PINNED','FOUND_NEW_SOURCE'}]
    complete = bool(requested) and not unresolved and not failures
    resolution = {'policy':POLICY, 'status':'READY' if complete else 'BLOCKED', 'requirements':rows,
        'unresolved':unresolved, 'failures':failures, 'selection':selection if complete else None,
        'required_ranges':[r for row in rows for r in row.get('requirements', [])],
        'selected_files':len(selection), 'baseline_bytes':total, 'files_read':len(reads),
        'next_step':'PREPARE_NEW_PROGRAM' if complete else 'RESOLVE_NAMED_INPUT',
        'qualification':'EXACT_OWNER_READS;NOT_MODEL_EXPOSURE_OR_EXECUTION_ADMISSION',
        'authority_effect':'NONE', 'source_write_count':0, 'external_send_count':0}
    result = {'schema':'lion.functional-source-discovery/v1', 'description':run['description'],
        'candidates':sorted(candidates.values(), key=lambda r:(not r.get('required'), not r['selected'],r['path'])),
        'retained':[p['path'] for p in run['source_pins']],
        'recommended_new':[s['path'] for s in selection if s['path'] not in pins],
        'recommended':[s['path'] for s in selection], 'needs':deepcopy(needs), 'resolution':resolution,
        'coverage':{'files_read':len(reads), 'qualification':'EXACT_TYPED_PATH_LOOKUP;NO_DEPENDENCY_CLOSURE_CLAIM',
            'omissions':failures, 'truncated':False},
        'external_send_count':0, 'source_write_count':0, 'authority_effect':'NONE'}
    result['proposal_digest'] = digest({'requirements':rows, 'selection':selection, 'failures':failures})
    return result
