"""Observed obstacles and bounded repair interfaces for the next model role.

This is a projection, not an automatic retry, a new executor or a proof of the
operator's goal. It remembers failures even when subsequent reads succeed.
"""
from copy import deepcopy
from .store import digest

BAD = {'FAILED', 'FAIL', 'REJECTED', 'REJECTED_PROPOSAL', 'TRUNCATED',
       'INVALID_FINAL', 'INPUT_BUDGET', 'NEEDS_EVIDENCE', 'REVIEW_REQUIRES_WORK'}


def frame(state):
    rows = state.get('observations', [])
    failures = []
    seen = set()
    for row in reversed(rows):
        result = row['result']
        if result.get('status') not in BAD: continue
        capability = row['operation']['capability']
        reason = result.get('reason') or result.get('next') or result.get('status')
        signature = digest([capability, reason])
        if signature in seen: continue
        seen.add(signature)
        failures.append({'capability': capability, 'status': result.get('status'),
            'reason': deepcopy(reason), 'read': '/observations/' + row['id'] + '/result',
            'arguments_read': '/observations/' + row['id'] + '/operation/arguments'})
        if len(failures) == 3: break
    sources = {}; files = {}; windows = {}
    from .problem_generation import enabled as generation_enabled
    keep_windows=generation_enabled(state)
    def remember_window(selected, selection, content, reference, query=None):
        if not keep_windows or type(content) is not str:return
        signature=digest([selected,selection])
        windows.pop(signature,None)
        windows[signature]={'selection':deepcopy(selection),'content_read':reference,
            'content_hint':content[:80],'hint_complete':len(content)<=80,
            **({'search_needle':query} if query is not None else {})}
    for row in rows:
        result = row['result']
        if row['operation']['capability'] not in {'source.read', 'source.search'} or result.get('status') != 'OBSERVED': continue
        selected = result['path']
        if state.get('source_pins', {}).get(selected) != result.get('sha256'): continue
        from .problem_knowledge import current_source
        if not current_source(state,result):continue
        # Assignment alone preserves first insertion order. A fresh reread
        # must actually move its source to the latest usable position.
        files.pop(selected,None)
        files[selected] = {'path': selected, 'total_lines': result['total_lines'],
                           'file_characters':result.get('file_characters',result.get('characters')),
                           'basis': result.get('artifact_id', 'ORIGINAL'),
                           'sha256':result.get('sha256'), 'observation_ref':row['id'],
                           **{k:deepcopy(result[k]) for k in ('candidate_digest','draft_sha256') if k in result},
                           'next_read': deepcopy(result.get('next_read'))}
        if row['operation']['capability'] == 'source.search':
            for index,match in enumerate(result['matches']):
                remember_window(selected,match['selection'],match.get('content'),
                    '/observations/'+row['id']+'/result/matches/'+str(index)+'/content',result.get('needle'))
            if result['matches']:
                sources.pop(selected,None)
                sources[selected] = {'selection': deepcopy(result['matches'][0]['selection']),
                    'content_read': '/observations/' + row['id'] + '/result/matches/0/content',
                    'next_read': deepcopy(result['matches'][0]['read'])}
            continue
        selection = result.get('selection', {})
        source = {'path': selected, 'start_line': result['start_line'], 'end_line': result['end_line']}
        if not selection.get('range_complete', True):
            source.update(offset=selection.get('offset', 0), limit=selection.get('length', len(result['content'])))
        remember_window(selected,source,result['content'],'/observations/'+row['id']+'/result/content')
        sources.pop(selected,None)
        sources[selected] = {'selection': source, 'content_read': '/observations/' + row['id'] + '/result/content',
                             'next_read': deepcopy(result.get('next_read'))}
    for selected,pin in state.get('source_pins',{}).items():
        if selected not in files:
            files[selected]={'path':selected,'sha256':pin,'total_lines':None,
                'file_characters':None,
                'basis':'PINNED_SOURCE;NO_CURRENT_USABLE_WINDOW',
                'read':{'capability':'source.read','arguments':{'path':selected}}}
    return {'unresolved_obstacles': failures, 'pinned_ranges': list(windows.values())[-16:] if keep_windows else list(sources.values())[-4:],
            'source_files': list(files.values())[-8:],
            'source_inventory':list(files.values()),'source_count':len(files),
            'inventory_read':'/problem/recovery/source_inventory',
            'range_policy':('UP_TO_16_DISTINCT_CURRENT_WINDOWS;HINTS_ARE_EXCERPTS_NOT_DELIVERY;RETAINED_READS_STAY_ADDRESSABLE' if keep_windows
                else 'LATEST_USABLE_WINDOWS;VIEW_OMISSION_DOES_NOT_REMOVE_RETAINED_SOURCES_OR_PINS'),
            'policy': 'DIAGNOSTICS_ARE_NOT_GOAL_EVIDENCE;CHANGE_THE_FAILED_ARGUMENT_OR_DELEGATE_A_BOUNDED_WORK_STEP'}


def interface(state):
    available = {c['id']: c for c in state['catalog']}
    result = {}
    # The builder receives exact ranges and the full original goal. Providing
    # its schema avoids making the coordinator guess an empty edit anchor.
    if state.get('source_pins') and 'source.worker' in available:
        result['source.worker'] = deepcopy(available['source.worker'])
        from .problem_generation import enabled
        if not enabled(state):
            # The full registered API remains available through the catalog.
            # Legacy roles receive their existing common port, not every new
            # optional handoff control before they have selected that mode.
            result['source.worker']['input_schema']['properties'].pop('provider_fallbacks',None)
    for row in reversed(state['observations'][-4:]):
        if row['result'].get('status') in BAD:
            name = row['operation']['capability']
            if name in available and name != 'source.edit': result[name] = deepcopy(available[name])
            break
    return result


def compact_interface(name, schema):
    """Valid general-operation subset; bound plan repair has its own port."""
    if name=='goal.revise':
        schema=deepcopy(schema)
        for key in ('additions','supersedes'):schema['properties'].pop(key,None)
    if name in {'context.read','source.worker'}:
        schema=deepcopy(schema)
        for key in (('representation','expected_digest')if name=='context.read'else('provider_fallbacks',)):
            schema['properties'].pop(key,None)
        # Specialized JSON_TEXT continuations carry exact next_read fields;
        # the worker handoff index describes alternatives. The common port is
        # deliberately a valid subset; the owner catalog keeps the full API.
    result=compact_schema(schema)
    if name=='problem.defer':
        result['missing*']={'type':'object','additionalProperties':True}
    return result


def compact_schema(schema):
    """Readable projection of a registered schema; the full validator stays.

    Required fields use a trailing '*'. Numeric/length limits and enums are
    carried explicitly. This supplies the actual interface without repeating
    JSON Schema scaffolding in a small cognitive envelope.
    """
    if 'oneOf' in schema:return {'oneOf':[compact_schema(row) for row in schema['oneOf']]}
    if 'enum' in schema: return deepcopy(schema['enum'])
    kind = schema.get('type')
    if kind == 'object':
        required = schema.get('required', [])
        value = {key + ('*' if key in required else ''): compact_schema(item)
            for key,item in schema.get('properties', {}).items()}
        if schema.get('additionalProperties'): value['...'] = 'JSON fields'
        return value
    if kind == 'array':
        return {'type':'array','items':compact_schema(schema['items']),
            'count':[schema.get('minItems',0),schema.get('maxItems')]}
    bounds = [schema.get('minLength',schema.get('minimum')),schema.get('maxLength',schema.get('maximum'))]
    return (kind or 'JSON') + (str(bounds) if any(v is not None for v in bounds) else '')
