"""Bounded, navigable views of retained inputs, shared by both model legs.

Pointers address the same owner data used by context.read. A display window
never changes the original value, hash, required task or executable arguments.
"""
from copy import deepcopy
from .store import canonical, digest


def child(root, key):
    return root + '/' + str(key).replace('~', '~0').replace('/', '~1')


def roots(state):
    context = deepcopy(state['context'])
    from .problem_recovery import frame
    from .problem_plan import port_view
    from .problem_provider_strategy import view as provider_strategy
    from .problem_host_protocol import view as host_protocol
    from .problem_worker_handoff import index as worker_handoff
    value={**context, 'input_context': context,
            'observations': {r['id']: r for r in state['observations']},
            'problem': {'nodes': state['nodes'], 'briefs': state['briefs'], 'criteria': state['criteria'],
                        'catalog': {row['id']:deepcopy(row) for row in state.get('catalog',[])},
                        'initial_plan_port':port_view(state),
                        'last_review': state.get('last_review'), 'recovery': frame(state),
                        'source_workspace': state.get('source_workflow'),
                        'provider_observations': state.get('known_provider_refusals', {}),
                        'provider_strategy':provider_strategy(state),
                        'worker_handoff':worker_handoff(state),
                        'host_protocol':host_protocol(state),
                        'goal_agenda':state.get('goal_agenda'),
                        'plan_repair_feedback':state.get('plan_repair_feedback'),
                        'role_scopes':{call['role_contract']['scope_digest']:deepcopy(call['role_contract'])
                            for call in state.get('calls',[]) if call.get('role_contract')},
                        'knowledge': state.get('knowledge_ledger')},
            'artifacts': state['artifacts'], 'semantic': state.get('semantic_cloud')}
    from .problem_plan_revision import port_view as revision_port
    revision=revision_port(state)
    if revision is not None:value['problem']['plan_revision_port']=revision
    return value


def _parts(reference):
    if not reference.startswith('/'): return []
    return [p.replace('~1','/').replace('~0','~') for p in reference[1:].split('/')]


def navigation_choices(state, delivery=None):
    """Concrete read addresses for a cognitive grammar; no data acquisition.

    Containers let the model navigate further on the next turn. These are
    input choices, never read coverage, a file write scope or task decisions.
    """
    import re
    addresses=[]
    def add(reference):
        if (type(reference) is str and reference.startswith('/') and len(reference)<=1000
                and not re.search(r'~(?![01])',reference) and reference not in addresses):
            addresses.append(reference)
    for reference in ('/problem/goal_agenda','/problem/goal_agenda/obligations',
            '/problem/plan_repair_feedback','/input_context','/problem/recovery','/artifacts','/observations'):
        add(reference)
    rows=(state.get('goal_agenda') or {}).get('obligations',[])
    for index in range(len(rows)):add(child('/problem/goal_agenda/obligations',index))
    selected=(delivery or {}).get('result') or {}
    def indexed_reads(value):
        if type(value) is dict:
            add(value.get('read'))
            for key,item in value.items():
                if key in {'items','fields'}:indexed_reads(item)
                elif type(item) is dict and 'read' in item:indexed_reads(item)
        elif type(value) is list:
            for item in value:indexed_reads(item)
    if selected.get('status')=='INDEXED':indexed_reads(selected.get('value'))
    for key in sorted(state.get('context',{})):add(child('/input_context',key))
    paths=[]
    def add_path(value):
        if (type(value) is str and value and len(value)<=1000 and value not in paths
                and value.replace('\\','/').casefold()!='tests/fixtures/automatic_context_r16_7_5.html'):
            paths.append(value)
    for row in rows:
        for path in row.get('paths',[]):add_path(path)
        if row.get('kind')=='SOURCE':add_path(row.get('target'))
    for row in state.get('context',{}).get('source_index',[]):
        if type(row) is dict:add_path(row.get('path'))
    from .problem_kernel import observation_current,observation_fact_digest
    from .problem_knowledge import current_source
    for observed in state.get('observations',[]):
        result=observed.get('result',{});graph=result.get('source_navigation',{}).get('structure')
        if (observed.get('operation',{}).get('capability') not in {'source.read','source.search'}
                or not isinstance(graph,dict) or graph.get('path')!=result.get('path')
                or graph.get('source_sha256')!=(result.get('draft_sha256')or result.get('sha256'))
                or not observed.get('observer','').startswith('deterministic:')
                or not observation_current(state,observed)or not current_source(state,result)
                or observed.get('fact_digest')!=observation_fact_digest(observed)):continue
        add(child('/observations',observed['id'])+'/result/source_navigation/structure')
        for ref in graph.get('source_refs',[]):add_path(ref.get('path'))
    return {'context':addresses[:100],'source':paths[:100]}


def canonical_arguments(state, arguments):
    """Resolve historical read aliases without traversing another envelope.

    Metadata fields of an observation remain independently addressable. Only
    its entire read result or value denotes the original retained payload.
    A slice of a slice composes relative coordinates, never silently widens it.
    """
    args=deepcopy(arguments);reference=args['pointer'];seen=set()
    rows={r['id']:r for r in state.get('observations',[])}
    for _ in range(128):
        if reference in seen: raise ValueError('PROBLEM_CONTEXT_ALIAS_CYCLE')
        seen.add(reference);parts=_parts(reference)
        if (len(parts) < 3 or parts[0]!='observations' or parts[1] not in rows
                or parts[2]!='result'): break
        row=rows[parts[1]];result=row.get('result',{});op=row.get('operation',{})
        tail=parts[3:]
        if op.get('capability')=='context.read' and 'value' in result and (not tail or tail[0]=='value'):
            original=op.get('arguments',{});target=result.get('root_ref') or original.get('pointer')
            if not target: break
            suffix=tail[1:] if tail else []
            # Projection metadata is a view, not a field of the original.
            projected=type(result['value']) is dict and result['value'].get('projection')=='WINDOW_OF_RETAINED_VALUE'
            keys_mode=result.get('read_mode')=='KEYS' or original.get('keys')
            if suffix and (projected or keys_mode): break
            if suffix:
                selected=result.get('selection') or {}
                if result.get('read_mode')=='OBJECT_FIELDS' and suffix[0] not in result['value']:
                    raise ValueError('PROBLEM_CONTEXT_ALIAS_OBJECT_KEY_OUTSIDE_SELECTION')
                if type(result['value']) is list and selected:
                    try:index=int(suffix[0])
                    except ValueError:raise ValueError('PROBLEM_CONTEXT_ALIAS_ARRAY_INDEX')
                    if not 0<=index<len(result['value']):raise ValueError('PROBLEM_CONTEXT_ALIAS_ARRAY_INDEX')
                    suffix[0]=str(selected.get('offset',0)+index)
                for part in suffix:target=child(target,part)
            else:
                selected=result.get('selection') or {}
                if keys_mode:
                    cursor=result.get('cursor') or {}
                    start=cursor.get('offset',result.get('offset',original.get('offset',0)))
                    end=cursor.get('next_offset',result.get('next_offset',start+len(result['value'])))
                    length=max(0,end-start);relative=args.get('offset',0)
                    if relative > length: raise ValueError('PROBLEM_CONTEXT_ALIAS_SLICE_RANGE')
                    args['keys']=True;args['offset']=start+relative
                    args['limit']=min(args.get('limit',length-relative),length-relative)
                elif selected:
                    start=selected.get('offset',0);length=selected.get('limit',selected.get('original_length',0))
                    relative=args.get('offset',0)
                    if relative > length: raise ValueError('PROBLEM_CONTEXT_ALIAS_SLICE_RANGE')
                    args['offset']=start+relative
                    args['limit']=min(args.get('limit',length-relative),length-relative)
            reference=target;continue
        # Equal source rereads share a canonical retained source result.
        if op.get('capability') in {'source.read','source.search'}:
            from .problem_knowledge import source_evidence_identity
            identity=source_evidence_identity(op,result)
            earlier=next((r for r in state['observations']
                if r is not row and r.get('operation',{}).get('capability')==op['capability']
                and source_evidence_identity(r['operation'],r['result'])==identity),None) if identity else None
            # Only move backwards; the first equivalent row is stable.
            if earlier is not None and state['observations'].index(earlier)<state['observations'].index(row):
                reference='/observations/'+earlier['id']+'/result'
                for part in tail:reference=child(reference,part)
                continue
        break
    else: raise ValueError('PROBLEM_CONTEXT_ALIAS_DEPTH')
    # Both supported context entrypoints address the same immutable value.
    parts=_parts(reference)
    if parts and parts[0] in state.get('context',{}) and parts[0] not in {'input_context','observations','problem','artifacts','semantic'}:
        reference='/input_context'+reference
    args['pointer']=reference
    return args


def read(state, arguments):
    """One bounded payload, one stable root pointer and an explicit cursor."""
    from .problem_resource_input import enabled as resource_input_enabled
    resource_bound=resource_input_enabled(state)
    if arguments.get('representation')=='JSON_TEXT':
        from .problem_context_json import read as read_json
        result=read_json(state,arguments)
        if resource_bound:result['page_units']='CANONICAL_JSON_CHARACTERS'
        return result
    if arguments.get('representation')not in {None,'VALUE'} or 'expected_digest'in arguments:
        raise ValueError('PROBLEM_CONTEXT_REPRESENTATION')
    from .communication_contracts import pointer
    args=canonical_arguments(state,arguments)
    reference=args['pointer'];root=pointer(roots(state),reference)
    root_digest=digest(root);value=root;selection=None;cursor=None;basis={};read_mode='VALUE'
    from .problem_generation import enabled as generation_enabled
    navigation=generation_enabled(state)
    # Collection limits count fields/items, not characters. A request for
    # 1500 fields must not accidentally deliver a whole multi-kilobyte owner
    # workflow to a bounded coordinator. Index large collections explicitly;
    # text and source selections keep their exact existing read semantics.
    collection_budget=1200 if navigation else 10000
    index_budget=900 if navigation else 2200
    parts=_parts(reference)
    if len(parts)>=3 and parts[0]=='observations':
        row=next((r for r in state['observations'] if r['id']==parts[1]),None)
        if row and row['operation']['capability'] in {'source.read','source.search'}:
            from .problem_knowledge import current_source
            basis={'basis_current':current_source(state,row['result']),
                'source_basis':{k:deepcopy(row['result'][k]) for k in ('path','sha256','artifact_id','candidate_digest','draft_sha256') if k in row['result']}}
    if args.get('keys'):
        if type(value) is not dict: raise ValueError('PROBLEM_KEYS_REQUIRES_OBJECT')
        start,limit=args.get('offset',0),min(args.get('limit',20),50)
        keys=sorted(value);entries=[]
        for key in keys[start:start+limit]:
            item={'key':key,'read':child(reference,key),'type':type(value[key]).__name__}
            if len(canonical(entries+[item])) > (collection_budget if navigation else 9000):break
            entries.append(item)
        end=start+len(entries)
        return {'status':'INDEXED','value':entries,'offset':start,'next_offset':end,'total':len(keys),
            'root_ref':reference,'root_digest':root_digest,'read_mode':'KEYS','ordering':'LEXICAL_KEYS',
            'cursor':{'offset':start,'next_offset':end,'total':len(keys),'complete':end>=len(keys)},
            'context_digest':state['context_digest'],**basis}
    if 'offset' in args or 'limit' in args:
        if type(value) not in {list,str,dict}:raise ValueError('PROBLEM_SLICE_REQUIRES_COLLECTION_OR_TEXT')
        start,limit=args.get('offset',0),args.get('limit',100)
        selection={'offset':start,'limit':limit,'original_length':len(root)}
        if type(value) is dict:
            # A JSON object is a collection of named fields. Its page units
            # are fields in stable lexical order, never serialized bytes.
            keys=sorted(value)[start:start+limit]
            value={key:value[key] for key in keys};read_mode='OBJECT_FIELDS'
        else:value=value[start:start+limit]
    if type(value) in {list,str} or read_mode=='OBJECT_FIELDS':
        start=(selection or {}).get('offset',0)
        cursor={'offset':start,'next_offset':start+len(value),'total':len(root),
                'complete':start+len(value)>=len(root)}
    # A file-bound mission can carry a useful explicitly selected collection
    # page without the old inline-prompt 1200-character index. This does not
    # expand the requested offset/limit or materialize an unselected root.
    # Count UTF-8 bytes, not Unicode characters, and retain finite indexing
    # above the existing resource part ceiling. Provider admission/tokenizer
    # checks still govern the complete input; this is no model-read receipt.
    resource_page=resource_bound and selection is not None and type(value) in {list,dict}
    page_metadata={}
    if resource_page:
        from .resource_transport import MAX_FILE_BYTES
        selected_bytes=len(canonical(value).encode('utf-8'))
        indexed=selected_bytes>MAX_FILE_BYTES
        page_metadata={'page_units':'OBJECT_FIELDS' if read_mode=='OBJECT_FIELDS' else 'ARRAY_ITEMS',
            'selected_page_utf8_bytes':selected_bytes,'literal_page_budget_bytes':MAX_FILE_BYTES}
    else:
        indexed=len(canonical(value))>(collection_budget if type(value) in {list,dict} else 10000)
    if indexed:
        value=window(value,reference,index_budget if type(value) in {list,dict} else 2200,
            offset=(selection or {}).get('offset',0))
        if cursor and 'next_offset' in value:
            cursor['next_offset']=value['next_offset'];cursor['complete']=value['next_offset']>=cursor['total']
        elif navigation and cursor and 'fields' in value:
            cursor['next_offset']=cursor['offset']+len(value['fields'])
            cursor['complete']=cursor['next_offset']>=cursor['total']
    active_port = (roots(state)['problem']['initial_plan_port']
        if reference == '/problem/catalog/goal.plan/input_schema' else None)
    return {'status':'INDEXED' if indexed else 'OBSERVED','value':deepcopy(value),
            'selection':selection,'root_ref':reference,'root_digest':root_digest,'cursor':cursor,
            **({'read_mode':read_mode,'ordering':'LEXICAL_KEYS','page_units':'OBJECT_FIELDS'}
                if read_mode=='OBJECT_FIELDS' else {}),
            'context_digest':state['context_digest'],**basis,**page_metadata,
            **({'schema_scope':'PUBLIC_OWNER_PORT;INITIAL_MODEL_USES_BOUND_GROUPS',
                'active_model_schema_read':'/problem/initial_plan_port/schema'} if active_port else {})}


def window(value, reference, maximum=1800, offset=0):
    raw = canonical(value)
    if len(raw) <= maximum:
        return deepcopy(value)
    base = {'projection': 'WINDOW_OF_RETAINED_VALUE', 'read': reference,
            'digest': digest(value), 'characters': len(raw)}
    if type(value) is str:
        # JSON string escaping can expand the displayed window. Its offset
        # is always measured on the ORIGINAL string, never on encoded JSON.
        n = max(0, (maximum - len(canonical(base)) - 150) // 2)
        while n and len(canonical({**base, 'text': value[:n]})) > maximum - 100:
            n //= 2
        return {**base, 'text': value[:n], 'offset': offset, 'next_offset': offset + n,
                'length': len(value)}
    if type(value) is list:
        items = []
        for i, item in enumerate(value):
            candidate = item if len(canonical(item)) < 500 else {
                'read': child(reference, i + offset), 'type': type(item).__name__}
            if len(canonical({**base, 'items': items + [candidate]})) > maximum - 100:
                break
            items.append(deepcopy(candidate))
        return {**base, 'items': items, 'total': len(value), 'offset': offset, 'next_offset': offset + len(items)}
    if type(value) is dict:
        fields = {}
        for key in sorted(value):
            item=value[key]
            candidate = {'read': child(reference, key), 'type': type(item).__name__}
            if len(canonical(item)) < 160:
                candidate['value'] = item
            if len(canonical({**base, 'fields': {**fields, key: candidate}})) > maximum - 100:
                break
            fields[key] = deepcopy(candidate)
        return {**base, 'fields': fields, 'field_count': len(value),
                'more_fields': {'pointer': reference, 'keys': True, 'offset': offset+len(fields), 'limit': 20}}
    return base


def observation(row, maximum=1500):
    value = row['result']; ref = child('/observations', row['id']) + '/result'
    base = {'ref': row['id'], 'capability': row['operation']['capability'],
            'read': ref, 'status': value.get('status', 'OBSERVED'),
            'epistemic_class': row['epistemic_class']}
    if row['operation']['capability']=='context.read' and value.get('root_ref'):
        reference=value['root_ref'];base['read']=reference
        literal=value.get('value');selected=value.get('selection') or {}
        # A bounded result window already points to its retained root. Do not
        # create another /observations/.../result/value wrapper around it.
        payload=(deepcopy(literal) if type(literal) is dict and literal.get('projection')=='WINDOW_OF_RETAINED_VALUE'
                 else window(literal,reference,max(450,maximum-250),offset=selected.get('offset',0)))
        cursor=deepcopy(value.get('cursor'))
        if cursor and type(payload) is dict and 'next_offset' in payload:
            cursor.update(offset=payload.get('offset',cursor['offset']),next_offset=payload['next_offset'],
                          complete=payload['next_offset']>=cursor['total'])
        return {**base,'result':{'value':payload,'root_ref':reference,'cursor':cursor,
                    **{k:deepcopy(value[k]) for k in ('basis_current','source_basis') if k in value},
                    'read_mode':value.get('read_mode','VALUE')},
                'acquisition':deepcopy(row.get('knowledge_acquisition'))}
    if row['operation']['capability']=='source.regression' or value.get('reason')=='REGISTERED_REGRESSION_FAILED':
        return {**base,'result':{k:deepcopy(value[k]) for k in ('status','reason','provider','artifact_id','artifact_digest','qualification') if k in value},
            'failed_cases':window(value.get('regressions',[]),ref+'/regressions',max(600,maximum-500)),
            'scope':'OBSERVED_COMPONENT_REGRESSIONS;NOT_GENERAL_GOAL_PROOF'}
    # Show an actionable literal window, instead of hiding an already-read
    # string behind another dictionary index on every reasoning turn.
    field = ('content' if row['operation']['capability'] == 'source.read'
             else 'value' if row['operation']['capability'] == 'context.read' else None)
    if field and type(value.get(field)) is str:
        small = {k: deepcopy(value[k]) for k in ('path', 'artifact_id', 'candidate_digest', 'draft_sha256', 'start_line', 'end_line', 'total_lines',
                 'selection', 'next_read', 'file_complete') if k in value}
        selected = value.get('selection') or {}
        reference, offset = ref + '/' + field, 0
        if field == 'value' and selected:
            reference = row['operation']['arguments']['pointer']
            offset = selected.get('offset', 0)
        small[field] = window(value[field], reference,
                              max(450, maximum - len(canonical(small)) - 80), offset=offset)
        return {**base, 'result': small}
    if row['operation']['capability'] == 'source.discover' and type(value.get('items')) is list:
        entries = [{k: item[k] for k in ('path', 'kind', 'readonly') if k in item} for item in value['items']]
        content = {'status': 'OBSERVED', 'path': value.get('path'), 'total': value.get('total'),
                   'offset': value.get('offset'), 'items': entries}
        if len(canonical(content)) <= maximum:
            return {**base, 'result': content}
        return {**base, 'result': {'status': 'OBSERVED', 'path': value.get('path'), 'total': value.get('total'),
                'items': window(value['items'], ref + '/items', maximum - 180)}}
    return {**base, 'result': window(value, ref, maximum)}


def _input_projection_context(state):
    context = deepcopy(state['context'])
    # The selected process implementation is a frozen host control binding,
    # not another copy of the operator's task. Its complete descriptor remains
    # at /input_context/semantic_process_logic (and in the UI's full run).
    # Keep the existing cognitive input budget for literal operator/source
    # content instead of adding policy/hash boilerplate to every role.
    from .problem_logics import bind as logic_binding
    if context.get('semantic_process_logic')==logic_binding('TIGER'):
        context.pop('semantic_process_logic')
    return context


def input_keys(state):
    """Index the same cognitive input fields shown by input_view.

    Full context.read keys still belong to roots(state), not this display.
    """
    return list(_input_projection_context(state)) if type(state['context']) is dict else []


def input_view(state):
    context = _input_projection_context(state)
    if len(canonical(context)) <= 1800:
        return deepcopy(context)
    result = {'selection': context.get('selection'), 'read': '/input_context',
              'keys': list(context), 'projection': 'SELECTED_INPUTS;FULL_VALUES_RETAINED'}
    # A source index is already a bounded owner projection. Preserve actual
    # paths even when the much larger UI/relationship description is indexed.
    if type(context.get('source_index')) is list:
        result['source_index'] = [{'path': r['path']} for r in context['source_index'][:16] if type(r) is dict and 'path' in r]
        result['source_index_read'] = '/input_context/source_index'
    return result


NAVIGATION = {'input_context': '/input_context', 'observations': '/observations',
              'artifacts': '/artifacts', 'problem': '/problem',
              'rule': 'Use root_ref/read directly; context reads expose their original payload, never recursively unwrap a new result. '
                      'cursor gives original offset/next_offset/total; arrays/text accept offset and limit. '
                      'Large objects expose field pointers; /problem/knowledge records acquired units, not proof.'}
