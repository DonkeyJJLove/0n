"""Lossless, narrow compatibility for the owned fleet plan's list fields.

No scope, dependency, identity or verification assertion is inferred here.
The original provider response remains in its immutable broker exchange.
"""
from copy import deepcopy
from hashlib import sha256
import json

from .store import digest


LEGACY_PLAN_CODEC_POLICY = 'LOSSLESS_PLAN_LAYOUT_AND_ZERO_WIDTH_EOF_V1'
PROFILE_PLAN_CODEC_POLICY = 'LOSSLESS_PLAN_LAYOUT_AND_UNANIMOUS_PROFILE_V2'
PLAN_CODEC_POLICY = 'LOSSLESS_PLAN_LAYOUT_AND_PINNED_TARGETS_V3'
PLAN_CODEC_POLICIES = {LEGACY_PLAN_CODEC_POLICY, PROFILE_PLAN_CODEC_POLICY, PLAN_CODEC_POLICY}


def plan_codec_contract(policy=PLAN_CODEC_POLICY):
    """Fresh-program input notation; this grants no execution capability."""
    if policy not in PLAN_CODEC_POLICIES:
        raise ValueError('FLEET_PLAN_CODEC_POLICY_UNSUPPORTED')
    contract = {
        'schema': 'lion.fleet-plan-codec-contract/v1',
        'policy': policy,
        'layout': 'LIFT_ORDER_SOURCE_REQUIREMENTS_TO_TASK;IDENTICAL_DUPLICATE_ONLY;CONFLICT_REJECTED',
        'coordinates': 'INCLUSIVE_PHYSICAL_CR_LF;PROVEN_ZERO_BYTE_TERMINAL_EDITOR_LINE_ONLY',
        'source_proof': 'FULL_FILE_PROJECTION_AND_BASELINE_MATCH_PIN_SHA256_AND_BYTES',
        'preservation': 'RAW_PLAN_AND_EFFECTIVE_PLAN_DIGESTS;UNCHANGED_REQUIREMENT_BYTES',
        'verification': 'TEXT_AS_SINGLE_ARRAY_ITEM_ONLY',
        'bounds': {'worker_tasks': 8, 'source_requirements_per_task': 24},
        'validation': 'FULL_SCHEMA_AND_SEMANTIC_VALIDATION_REQUIRED',
        'authority_effect': 'NONE',
        'external_send_count': 0,
    }

    if policy in {PROFILE_PLAN_CODEC_POLICY, PLAN_CODEC_POLICY}:
        contract['profile_layout'] = 'TASK_TO_PLAN_ONLY_IF_ALL_TASKS_DECLARE_IDENTICAL_PROFILE;EXISTING_GLOBAL_MUST_MATCH;NO_DEFAULT_OR_CONFLICT_MERGE'
        contract['profile_binding'] = 'OWNER_CATALOG_AND_TASK_SCOPE_VALIDATION_REQUIRED;NO_CAPABILITY_INFERRED'
    if policy == PLAN_CODEC_POLICY:
        contract['target_layout'] = 'EXACT_SELECTED_PATH_TO_SOURCE_TARGET_ONLY;PIN_AND_TARGET_DEFINITION_PROOF;AMBIGUOUS_ID_REJECTED'
        contract['source_inputs'] = 'INPUT_FILE_FULL_OWNER_DRAFT_WITH_ORIGINAL_PIN_CHECK;READ_RANGE_DRIFT_GATES_UNCHANGED'
        contract['available_inputs'] = 'EXACT_NAMED_OWNER_CAPABILITY_AND_PIN_SCOPE_PROOF;AVAILABILITY_IS_NOT_ADMISSION'
    return contract


class PlanCodecError(ValueError):
    def __init__(self, code, raw_plan, field_path, **details):
        self.raw_plan = deepcopy(raw_plan)
        self.diagnostic = {
            'schema': 'lion.fleet-plan-codec-diagnostic/v1', 'code': code,
            'policy': PLAN_CODEC_POLICY, 'field_path': field_path,
            'authority_effect': 'NONE', 'automatic_retry': False, **details,
        }
        # Diagnostics contain coordinates and digests, never source contents.
        super().__init__(code + ': ' + json.dumps(self.diagnostic, ensure_ascii=False,
                                                 sort_keys=True, separators=(',', ':')))


def parse_plan(text):
    if not isinstance(text, str) or len(text.encode('utf-8')) > 384000:
        raise ValueError('FLEET_PLAN_OUTPUT_SIZE')
    raw=text.strip()
    if raw.startswith('```json\n') and raw.endswith('```'):raw=raw[8:-3].strip()
    elif raw.startswith('```\n') and raw.endswith('```'):raw=raw[4:-3].strip()
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError('FLEET_PLAN_DUPLICATE_JSON_KEY')
            result[key]=value
        return result
    try:
        original=json.loads(raw,object_pairs_hook=pairs,
            parse_constant=lambda _:(_ for _ in ()).throw(ValueError('FLEET_PLAN_NONFINITE_JSON')))
    except (TypeError,RecursionError):raise ValueError('OUTPUT_JSON_REQUIRED') from None
    if type(original) is not dict:raise ValueError('PORT_TYPE: output wymaga object')
    pending=[(original,0)]
    while pending:
        item,depth=pending.pop()
        if depth>64:raise ValueError('OUTPUT_JSON_DEPTH_LIMIT')
        if type(item) is dict:pending.extend((v,depth+1) for v in item.values())
        if type(item) is list:pending.extend((v,depth+1) for v in item)
    result=deepcopy(original);changes=[]
    def wrap(obj,path):
        if type(obj) is dict and type(obj.get('verification')) is str:
            obj['verification']=[obj['verification']]
            changes.append({'path':path+'.verification','operation':'TEXT_AS_SINGLE_ARRAY_ITEM'})
    if type(result.get('steps')) is list:
        for i,step in enumerate(result['steps']):wrap(step,'steps/'+str(i))
    if type(result.get('worker_tasks')) is list:
        for i,task in enumerate(result['worker_tasks']):
            if type(task) is dict:wrap(task.get('order'),'worker_tasks/'+str(i)+'.order')
    return result,{'schema':'lion.fleet-plan-format/v1','original_value_digest':digest(original),
        'normalized_value_digest':digest(result),'changes':changes,
        'policy':'VERIFICATION_TEXT_TO_SINGLE_ITEM_ONLY;FULL_SCHEMA_AND_SEMANTIC_VALIDATION_REQUIRED'}


def _codec_source(run, path, original, field_path):
    """Obtain full bytes from a checked pin, not from an untrusted plan."""
    pins = [p for p in run.get('source_pins', []) if type(p) is dict and p.get('path') == path]
    if not pins:
        # Scope/unknown-path validation remains the strict downstream owner's job.
        return None
    baseline = run.get('source_baseline', {})
    text = baseline.get(path) if type(baseline) is dict else None
    if len(pins) != 1 or not isinstance(text, str):
        raise PlanCodecError('FLEET_PLAN_SOURCE_PROOF_INVALID', original, field_path,
                             path=path, proof_failure='FULL_PINNED_BASELINE_REQUIRED')
    pin = pins[0]
    actual_sha = sha256(text.encode('utf-8')).hexdigest()
    size = len(text.encode('utf-8'))
    if pin.get('sha256') != actual_sha or type(pin.get('bytes')) is not int or pin['bytes'] != size:
        raise PlanCodecError('FLEET_PLAN_SOURCE_PROOF_INVALID', original, field_path,
                             path=path, source_sha256=actual_sha, pin_sha256=pin.get('sha256'),
                             proof_failure='BASELINE_SHA256_OR_BYTES_DIFFERS_FROM_PIN')
    from .development_sources import _source_lines
    lines = _source_lines(text)
    package = run.get('planning_data', {}).get('source_package', [])
    rows = [p for p in package if type(p) is dict and p.get('path') == path] if type(package) is list else []
    expected_window = {'start_line': 1, 'end_line': len(lines), 'start_offset': 0,
                       'end_offset': len(text), 'sha256': actual_sha}
    complete = False
    if len(rows) == 1:
        row = rows[0]
        part = row.get('context_window')
        complete = (row.get('qualification') == 'FULL_FILE' and row.get('content') == text
                    and row.get('sha256') == actual_sha and type(row.get('bytes')) is int
                    and row['bytes'] == size
                    and type(part) is dict and part.get('complete') is True
                    and all(type(part.get(key)) is type(value) and part[key] == value
                            for key, value in expected_window.items())
                    and digest(row.get('context_windows')) == digest([expected_window]))
    return {'text': text, 'lines': lines, 'sha256': actual_sha, 'bytes': size,
            'complete_projection': complete}


def _profile_layout(effective, original, changes):
    """A unanimous spelling can express the already-owned global selection.

    A partial/mixed per-task selection cannot be promoted to the whole plan.
    Nothing here selects a provider: the strict port and owner catalog follow.
    """
    tasks = effective.get('worker_tasks')
    if type(tasks) is not list or not 1 <= len(tasks) <= 8:
        return
    declared = [(i, t['verification_profile']) for i, t in enumerate(tasks)
                if type(t) is dict and 'verification_profile' in t]
    if not declared:
        return
    profile = declared[0][1]
    if type(profile) is not str or not 1 <= len(profile) <= 100:
        raise PlanCodecError('FLEET_PLAN_PROFILE_TYPE', original,
                             '/worker_tasks/' + str(declared[0][0]) + '/verification_profile')
    if any(type(value) is not str or value != profile for _, value in declared):
        raise PlanCodecError('FLEET_PLAN_PROFILE_CONFLICT', original, '/worker_tasks',
                             task_indices=[i for i, _ in declared])
    global_exists = 'verification_profile' in effective
    if global_exists and effective['verification_profile'] != profile:
        raise PlanCodecError('FLEET_PLAN_PROFILE_CONFLICT', original, '/verification_profile')
    if not global_exists and len(declared) != len(tasks):
        raise PlanCodecError('FLEET_PLAN_PROFILE_SCOPE_AMBIGUOUS', original, '/worker_tasks',
                             declared_task_indices=[i for i, _ in declared], task_count=len(tasks))
    if not global_exists:
        effective['verification_profile'] = profile
    for index, value in declared:
        del tasks[index]['verification_profile']
        changes.append({'operation': 'REMOVE_IDENTICAL_TASK_PROFILE' if global_exists else 'LIFT_UNANIMOUS_TASK_PROFILE_TO_PLAN',
                        'from_path': '/worker_tasks/' + str(index) + '/verification_profile',
                        'to_path': '/verification_profile', 'value_digest': digest(value),
                        'task_count': len(tasks), 'scope': 'EXPLICIT_GLOBAL_OR_ALL_TASKS_UNANIMOUS'})


def _target_layout(effective, original, run, changes):
    """Resolve an exact source path alias; never choose an artifact by its name."""
    steps=effective.get('steps')
    if type(steps) is not list or len(steps)>32:return
    pins={p['path'] for p in run.get('source_pins',[]) if type(p) is dict and type(p.get('path')) is str}
    targets=run.get('planning_data',{}).get('targets',[])
    if type(targets) is not list:targets=[]
    for i,step in enumerate(steps):
        refs=step.get('target_refs') if type(step) is dict else None
        if type(refs) is not list or len(refs)>64:continue
        for j,value in enumerate(refs):
            if type(value) is not str or value not in pins:continue
            address='/steps/'+str(i)+'/target_refs/'+str(j)
            # A valid artifact ID cannot silently acquire source-file meaning.
            if any(type(t) is dict and t.get('id')==value for t in targets):
                raise PlanCodecError('FLEET_PLAN_TARGET_ALIAS_AMBIGUOUS',original,address)
            target='source:'+value
            definitions=[t for t in targets if type(t) is dict and t.get('id')==target]
            if len(definitions)!=1 or definitions[0].get('path')!=value:
                raise PlanCodecError('FLEET_PLAN_TARGET_ALIAS_PROOF_REQUIRED',original,address)
            source=_codec_source(run,value,original,address)
            if source is None:raise PlanCodecError('FLEET_PLAN_TARGET_ALIAS_PROOF_REQUIRED',original,address)
            refs[j]=target
            changes.append({'operation':'PINNED_SOURCE_PATH_TO_TARGET','field_path':address,
                'original_ref':value,'effective_ref':target,'source_sha256':source['sha256'],
                'target_definition_digest':digest(definitions[0]),'source_bytes':source['bytes']})


def _decode_plan(text, run):
    """Decode only the notation explicitly bound by a fresh program.

    Layout relocation preserves the complete requirement value. The only
    numeric conversion accepts an empty editor line after a proven final CR/LF:
    the selected UTF-8 bytes are identical before and after conversion. This is
    neither range clamping nor inference of a missing source requirement.

    Returned values are proposals; callers still validate the full effective
    port, requirements, identities, capabilities, DAG and worker preflight.
    Historical programs must continue calling ``parse_plan`` instead.
    """
    if (type(run) is not dict or run.get('plan_codec_policy') not in PLAN_CODEC_POLICIES
            or type(run.get('plan_codec_contract')) is not dict
            or digest(run['plan_codec_contract']) != digest(plan_codec_contract(run['plan_codec_policy']))):
        raise PlanCodecError('FLEET_PLAN_CODEC_CONTRACT_CHANGED', None, 'plan_codec_contract')
    effective, legacy = parse_plan(text)
    # parse_plan has already rejected duplicate keys, non-finite values, excess
    # depth and noise. Reparse only to retain the exact original object as well.
    raw = text.strip()
    if raw.startswith('```json\n') and raw.endswith('```'):
        raw = raw[8:-3].strip()
    elif raw.startswith('```\n') and raw.endswith('```'):
        raw = raw[4:-3].strip()
    original = json.loads(raw)
    if digest(original) != legacy['original_value_digest']:
        raise PlanCodecError('FLEET_PLAN_CODEC_ORIGINAL_DIGEST_CHANGED', original, 'plan')
    changes = deepcopy(legacy['changes'])
    tasks = effective.get('worker_tasks')
    if run['plan_codec_policy'] in {PROFILE_PLAN_CODEC_POLICY, PLAN_CODEC_POLICY}:
        _profile_layout(effective, original, changes)
    if run['plan_codec_policy']==PLAN_CODEC_POLICY:
        _target_layout(effective, original, run, changes)
    sources = {}
    # Oversized arrays remain intact for strict port rejection. Do not expand
    # an invalid output into unbounded normalization receipts or source work.
    for index, task in enumerate(tasks if type(tasks) is list and len(tasks) <= 8 else []):
        if type(task) is not dict:
            continue
        base = '/worker_tasks/' + str(index)
        order = task.get('order')
        if type(order) is dict and 'source_requirements' in order:
            nested = order['source_requirements']
            if 'source_requirements' in task:
                if digest(task['source_requirements']) != digest(nested):
                    raise PlanCodecError('FLEET_PLAN_SOURCE_REQUIREMENTS_CONFLICT', original,
                                         base + '/source_requirements',
                                         task_requirements_digest=digest(task['source_requirements']),
                                         nested_requirements_digest=digest(nested))
                operation = 'REMOVE_IDENTICAL_NESTED_SOURCE_REQUIREMENTS'
            else:
                task['source_requirements'] = deepcopy(nested)
                operation = 'LIFT_ORDER_SOURCE_REQUIREMENTS_TO_TASK'
            del order['source_requirements']
            changes.append({'operation': operation,
                            'from_path': base + '/order/source_requirements',
                            'to_path': base + '/source_requirements',
                            'value_digest': digest(nested)})
        requirements = task.get('source_requirements')
        for number, requirement in enumerate(requirements if type(requirements) is list
                                              and len(requirements) <= 24 else []):
            if type(requirement) is not dict or requirement.get('kind') != 'READ_RANGE':
                continue
            start, end = requirement.get('start_line'), requirement.get('end_line')
            # Invalid types/field pairs remain untouched for full port validation.
            if type(start) is not int or type(end) is not int:
                continue
            field_path = base + '/source_requirements/' + str(number)
            path = requirement.get('path')
            if not isinstance(path, str):
                continue
            if path not in sources:
                sources[path] = _codec_source(run, path, original, field_path)
            source = sources[path]
            if source is None:
                continue
            count = len(source['lines'])
            if 1 <= start <= end <= count:
                continue
            terminal = source['text'].endswith(('\r', '\n'))
            details = {'path': path, 'requested_range': [start, end],
                       'physical_range': [1, count], 'source_sha256': source['sha256'],
                       'terminal_editor_line': count + 1 if terminal else None}
            if not (1 <= start <= count and end == count + 1 and terminal):
                raise PlanCodecError('FLEET_PLAN_SOURCE_RANGE_INVALID', original, field_path,
                                     **details, proof_failure='NOT_A_ZERO_WIDTH_TERMINAL_LINE')
            if not source['complete_projection']:
                raise PlanCodecError('FLEET_PLAN_SOURCE_RANGE_PROOF_REQUIRED', original, field_path,
                                     **details, proof_failure='EXACT_FULL_FILE_PROJECTION_REQUIRED')
            before_digest = digest(requirement)
            # Appending the editor's empty EOF line selects exactly zero bytes.
            original_selected = ''.join([*source['lines'], ''][start - 1:end]).encode('utf-8')
            effective_selected = ''.join(source['lines'][start - 1:count]).encode('utf-8')
            if original_selected != effective_selected:
                raise PlanCodecError('FLEET_PLAN_SOURCE_RANGE_BYTES_CHANGED', original, field_path,
                                     **details)
            selected_sha = sha256(original_selected).hexdigest()
            requirement['end_line'] = count
            changes.append({'operation': 'ZERO_WIDTH_TERMINAL_EDITOR_LINE',
                            'field_path': field_path + '/end_line', **details,
                            'effective_range': [start, count], 'source_bytes': source['bytes'],
                            'selected_bytes': len(original_selected),
                            'original_selected_bytes_sha256': selected_sha,
                            'effective_selected_bytes_sha256': sha256(effective_selected).hexdigest(),
                            'requirement_before_digest': before_digest,
                            'requirement_after_digest': digest(requirement),
                            'reason_digest': digest(requirement.get('reason'))})
    original_digest, effective_digest = digest(original), digest(effective)
    return original, effective, {
        'schema': 'lion.fleet-plan-codec/v1', 'policy': run['plan_codec_policy'],
        'contract_digest': digest(plan_codec_contract(run['plan_codec_policy'])),
        'input_sha256': sha256(text.encode('utf-8')).hexdigest(),
        'original_value_digest': original_digest, 'normalized_value_digest': effective_digest,
        'raw_plan_digest': original_digest, 'effective_plan_digest': effective_digest,
        'changes': changes, 'authority_effect': 'NONE', 'external_send_count': 0,
    }


def decode_plan(text,run):
    try:
        return _decode_plan(text,run)
    except PlanCodecError as error:
        if type(run) is dict and run.get('plan_codec_policy') in PLAN_CODEC_POLICIES:
            error.diagnostic['policy']=run['plan_codec_policy']
            error.args=(error.diagnostic['code']+': '+json.dumps(error.diagnostic,ensure_ascii=False,
                sort_keys=True,separators=(',',':')),)
        raise


def validate_plan_codec(text, run, effective_plan, receipt, *, raw_plan=None):
    """Recompute the complete deterministic receipt before consuming a plan."""
    raw, effective, expected = decode_plan(text, run)
    transport_fields = {'response_digest', 'exchange_id'}
    if (type(receipt) is not dict or set(receipt) - set(expected) - transport_fields
            or set(expected) - set(receipt)
            or digest({key: receipt[key] for key in expected}) != digest(expected)
            or digest(effective_plan) != digest(effective)
            or (raw_plan is not None and digest(raw_plan) != digest(raw))
            or ('response_digest' in receipt and receipt['response_digest'] != expected['input_sha256'])
            or ('exchange_id' in receipt and (not isinstance(receipt['exchange_id'], str)
                                              or not receipt['exchange_id'].strip()))):
        raise PlanCodecError('FLEET_PLAN_CODEC_RECEIPT_CHANGED', raw, 'plan_format')
    return deepcopy(expected)
