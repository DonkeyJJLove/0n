"""Finite delivery views for the existing SaaS owner, never another transport.

The operator request, criteria and frozen subject remain literal. Oversized
owner reads may use explicit transport windows, measured in the final envelope.
An undelivered tail is unread; a reference never implies model knowledge.
"""
from copy import deepcopy
import posixpath
from hashlib import sha256

POLICY = 'LITERAL_INTAKE_WITH_OWNER_METADATA_INDEX_V1'
COMPACT_POLICY = 'SOURCE_FIRST_INTAKE_WITH_RETAINED_INFERENCE_V1'
COMPACT_INSTRUCTION = (
    'decision_port JSON; * means required, omit *. Full goal/criteria. '
    'Read relevant component code; search for owners/symbols instead of paging whole files. '
    'source=changed files; data=non-file results. Plan mechanism+owner+preserved behavior; '
    'evidence=post-change falsifier BEFORE host review/publication. Use the initial GROUP port, '
    'not public obligations. Indexed values UNREAD. Prior inference is revisable, never evidence/authority.')
SYNTHESIS_INSTRUCTION = (
    ' RECONNAISSANCE SYNTHESIS: revise prior inference against acquired facts and FULL goal. '
    'Choose goal.plan once work and falsifiers can be specified; otherwise read/search one concrete unknown. '
    'More bytes alone do not resolve the goal.')
INSTRUCTION = (
    'JSON per decision_port; omit *. FULL goal+criteria. source=changed files; '
    'data=non-file outputs, excluding reserved_source_artifact_id. Inspect actual code of both '
    'components. work=mechanism+owner+preserved behavior; evidence=post-change falsifier before '
    'host review/publication. goal.plan uses source/data groups, never public obligations. '
    'Exact model port: context.read /problem/initial_plan_port/schema; source-only may omit empty data. '
    'Others: /problem/catalog/<capability>/input_schema. '
    'Add useful hypothesis/counter_hypothesis/falsifier as INFER. Indexed metadata UNREAD; '
    'context.read fetches it. No proof/authority from plans.')


def with_subject(state, supplied):
    """The exact same subject is included in sizing and final compilation."""
    from .problem_selection import perception
    value = deepcopy(supplied)
    from .problem_generation import enabled as generation_enabled
    port=value.get('interfaces',{}).get('source.read')
    if (generation_enabled(state) and type(port)is dict and 'path*'in port
            and port.get('offset')in ('integer>=0','integer >=0','int>=0')):
        # Keep the read owner's coordinate basis even in the final small
        # display. A search match_offset is global; read.offset is not.
        port['offset']='integer>=0 RELATIVE_TO_SELECTED_LINES; use matches[].read'
        limit_text=str(port.get('limit*','1..10000'))
        if 'CHARACTERS, not lines'not in limit_text:port['limit*']=limit_text+' CHARACTERS, not lines'
        port.setdefault('start_line','int>=1; omit unknown line bounds')
        port.setdefault('end_line','existing int>=start; omit -> owner bounds to EOF/100 lines')
    from .problem_component_context import pointer as component_pointer
    index=component_pointer(state)
    from .problem_plan_context import lookup as repair_lookup,POLICY as repair_policy
    if value.get('repair_input_context')==repair_policy:
        index=repair_lookup(state)or index
        from .store import canonical
        allocated=repair_lookup(state,index_only=True)
        if allocated is not None and canonical(value.get('ui_component_lookup'))==canonical(allocated):
            index=allocated
    from .problem_construction_context import current_binding
    bound=current_binding(state,value)
    if index is not None and bound and '@components' in bound['refs']:
        # This is an automatic declaration directory, not operator text or
        # acquired source. Reserve repeated intake capacity for literal code
        # and the previous conclusion. No absent name is silently deemed known.
        index={'details':'@components','names':'/input_context/ui_component_index/names',
            'delivery':'DECLARATIONS_UNREAD;READ_TO_IDENTIFY_OTHER_COMPONENTS'}
    if index is not None:value['ui_component_lookup']=index
    selected = perception(state)
    if selected:
        value['subject_binding'] = {key: deepcopy(selected[key]) for key in
            ('selected_artifact', 'ref', 'origin', 'selection_digest', 'materialization_digest', 'read')}
    return value


WINDOW_POLICY = 'MEASURED_RETAINED_TOOL_WINDOW_V1'
WINDOW_INSTRUCTION = (' Partial windows: only shown text/items were delivered. Use context.read with next_read '
    'for the retained tail; hashes/reads are not knowledge or proof.')

def _navigation_binding(state, supplied):
    from .problem_plan_context import current_read_binding
    repair=current_read_binding(state,supplied)
    if repair:return repair
    from .problem_construction_context import current_binding
    from .problem_generation import work_reference_binding
    return current_binding(state,supplied)or work_reference_binding(state)


def _wire_read(state, supplied, reference):
    """Factor only an exact current owner prefix in a generated navigation field."""
    from .problem_generation import work_reference_binding,REFERENCE_POLICY
    from .problem_worker import TABLE_ENCODING
    from .store import digest
    from .problem_construction_context import current_binding
    from .problem_plan_context import current_read_binding
    construction=current_read_binding(state,supplied)or current_binding(state,supplied)
    if construction:
        for token in ('@delivery','@read_root','@following'):
            root=construction['refs'].get(token)
            if type(root)is str and type(reference)is str and (reference==root or reference.startswith(root+'/')):
                return token+reference[len(root):]
        return reference
    if (supplied.get('reference_policy')!=REFERENCE_POLICY
            or supplied.get('source_selection_encoding')!=TABLE_ENCODING):return reference
    bound=work_reference_binding(state)
    if not bound or supplied.get('reference_binding_digest')!=digest(bound):return reference
    for token in ('@delivery','@read_root','@following'):
        root=bound['refs'].get(token)
        if type(root) is str and type(reference) is str and (reference==root or reference.startswith(root+'/')):
            return token+reference[len(root):]
    return reference


def _retained_read(state, supplied, arguments):
    """Audit/continuation receipts retain absolute owner addresses across calls."""
    if arguments is None:return None
    from .problem_generation import work_reference_binding,pointer_reference
    result=deepcopy(arguments);value=result.get('pointer')
    if type(value) is str and value.startswith('@'):
        from .problem_construction_context import current_binding
        bound=_navigation_binding(state,supplied)
        from .store import digest
        from .problem_plan_context import current_read_binding
        if (not bound or supplied.get('reference_binding_digest')!=digest(bound))and not current_read_binding(state,supplied):
            raise ValueError('PROBLEM_WINDOW_REFERENCE_BINDING_REQUIRED')
        result['pointer']=pointer_reference(value,bound['refs'])
    return result


def _compact_bound_window(window):
    """Omit recomputable display fields only on a verified bound carrier.

    The absolute retained receipt still records the span hash. The model
    receives literal text, its coordinates, owner binding and continuations;
    a second hash and an index already in the pointer convey no new input.
    """
    address=window.get('read')or(window.get('next_read')or{}).get('pointer','')
    if not str(address).startswith(('@delivery/','@read_root','@following')):return
    window.pop('text_sha256',None);window.pop('item_index',None)
    if window.get('delivery')=='MATCH_CONTENT_ONLY;OTHER_FIELDS_UNREAD_AT_PARENT':
        # The outer carrier already declares both tail and metadata UNREAD.
        window.pop('delivery')
    for key in ('next_read','following_read'):
        read=window.get(key)
        if type(read)is dict and read.get('keys') is False:read.pop('keys')


def _fit_search_content(state, supplied, measure, selected, reference, offset):
    """A search record is not an indivisible transport unit.

    Preserve a literal Unicode span of one retained match, with separate
    continuations for its text and the following records. Locator metadata
    stays explicitly UNREAD at the immutable item, not silently discarded.
    Only source.search matches and their exact context.read pages qualify.
    """
    from .store import canonical, digest
    from .problem_context import child
    from .problem_knowledge import current_source
    if type(selected) is not list or not selected or type(offset) is not int:
        return None
    origin=next((row for row in state.get('observations', [])
        if row['operation']['capability']=='source.search'
        and reference==child('/observations',row['id'])+'/result/matches'),None)
    if origin is None or not current_source(state,origin['result']):return None
    matches=origin['result'].get('matches')
    if (type(matches) is not list or not 0<=offset<len(matches)
            or canonical(matches[offset:offset+len(selected)])!=canonical(selected)):
        return None
    item=selected[0]
    if type(item) is not dict or type(item.get('content')) is not str:return None
    content=item['content']
    if not content:return None
    item_read=child(reference,offset);text_read=child(item_read,'content')
    selected_end=offset+len(selected)
    # An owner may itself have indexed a requested multi-item page down to
    # one large row. Keep its requested unread siblings, without widening an
    # explicit singleton read to the rest of the original search result.
    if (supplied.get('latest_tool_result')or{}).get('capability')=='context.read':
        owner=next((row for row in state.get('observations',[])if
            row['operation']['capability']=='context.read'
            and digest(row['result'])==supplied['latest_tool_result'].get('result_digest')),None)
        raw=(owner or{}).get('result',{});page=raw.get('selection')or{};cursor=raw.get('cursor')or{}
        if (raw.get('root_ref')==reference and type(page.get('offset'))is int
                and type(page.get('limit'))is int and type(cursor.get('total'))is int
                and page['offset']==offset and page['limit']>len(selected)):
            selected_end=min(offset+page['limit'],cursor['total'])
    following=({'pointer':reference,'offset':offset+1,'limit':min(selected_end-offset-1,12),'keys':False}
        if selected_end>offset+1 else None)
    def candidate(count):
        value=deepcopy(supplied)
        next_text=({'pointer':text_read,'offset':count,'limit':min(len(content)-count,1500),'keys':False}
            if count<len(content) else None)
        if next_text:next_text['pointer']=_wire_read(state,supplied,next_text['pointer'])
        wire_following=deepcopy(following)
        if wire_following:wire_following['pointer']=_wire_read(state,supplied,wire_following['pointer'])
        window={'projection':WINDOW_POLICY,'read':_wire_read(state,supplied,text_read),'offset':0,'next_offset':count,
            'total':len(content),'units':'CHARACTERS','complete':count==len(content),
            'text':content[:count],'text_sha256':sha256(content[:count].encode('utf-8')).hexdigest(),
            'item_index':offset,'delivery':'MATCH_CONTENT_ONLY;OTHER_FIELDS_UNREAD_AT_PARENT',
            'next_read':next_text or wire_following}
        if wire_following:window['following_read']=wire_following
        _compact_bound_window(window)
        target=value['latest_tool_result']
        # This is a delivery view, not a new result or a rewritten archive.
        # Keep the original owner read, digest, source path and search scope.
        field='matches' if target['capability']=='source.search' else 'value'
        if field=='matches':
            # Automatic search display counters/qualification remain at read.
            # Keep source identity and the conservative search-scope meaning.
            result=target['result']
            target['result']={**{key:deepcopy(result[key])for key in
                ('status','path','sha256','needle','scope','next_offset','artifact_id','candidate_digest','draft_sha256')
                if key in result},field:window}
        else:target['result'][field]=window
        target.pop('observation_ref',None);target.pop('qualification',None)
        target['delivery']='PARTIAL_MATCH_CONTENT;TAIL_AND_METADATA_UNREAD;NOT_PROOF'
        if target['capability']=='context.read':
            result=target['result']
            target['result']={**{key:deepcopy(result[key])for key in
                ('status','root_digest','basis_current','source_basis')if key in result},'value':window}
        return value,measure(value),window
    def fits(rendered,reserve):
        prompt,_,preview=rendered
        return preview.get('input_characters',len(prompt))<=8000-reserve and preview['characters']<=preview['limit']-reserve
    minimum=min(64,len(content));first=candidate(minimum)
    reserve=256 if fits(first[1],256) else 0
    if not fits(first[1],reserve):return None
    best=first;low=minimum+1;high=len(content)
    while low<=high:
        count=(low+high)//2;trial=candidate(count)
        if fits(trial[1],reserve):best=trial;low=count+1
        else:high=count-1
    value,rendered,window=best
    return value,rendered,{'policy':WINDOW_POLICY,'read':text_read,'offset':0,
        'next_offset':window['next_offset'],'selected_end':len(content),'total':len(content),
        'units':'CHARACTERS','next_read':_retained_read(state,supplied,window['next_read']),
        **({'following_read':following}if following else{}),
        'item_read':item_read,'owner_result_digest':digest(origin['result']),
        'text_sha256':sha256(content[:window['next_offset']].encode('utf-8')).hexdigest(),
        'undelivered_values':'UNREAD','external_send_count':0}


def _fit_json_value(state,supplied,measure,row,field):
    """Stream any retained structured value without indivisible JSON fields.

    The character cursor belongs to a canonical JSON representation of the
    exact selected value. It never means object-field or list-item offsets.
    A pinned continuation addresses the immutable observation, not a mutable
    provider/plan projection or the whole parent of a selected page.
    """
    from .store import canonical,digest
    from .problem_context import child
    from .problem_kernel import observation_current,observation_fact_digest
    if (row.get('epistemic_class')not in{'OBS','ANCH'}or not row.get('observer','').startswith('deterministic:')
            or row.get('fact_digest')!=observation_fact_digest(row)or not observation_current(state,row)):return None
    if row['operation']['capability']in{'source.read','source.search'}:
        from .problem_knowledge import current_source
        if not current_source(state,row['result']):return None
    value=row['result'][field]
    if type(value)not in{dict,list}:return None
    text=canonical(value);root=child(child('/observations',row['id'])+'/result',field);pin=digest(value)
    def candidate(count):
        packet=deepcopy(supplied)
        next_read=({'pointer':root,'representation':'JSON_TEXT','expected_digest':pin,
            'offset':count,'limit':min(1500,len(text)-count)}if count<len(text)else None)
        if next_read:next_read['pointer']=_wire_read(state,supplied,root)
        window={'projection':'MEASURED_RETAINED_JSON_TEXT_V1','representation':'JSON_TEXT',
            'read':_wire_read(state,supplied,root),'offset':0,'next_offset':count,
            'total':len(text),'units':'CANONICAL_JSON_CHARACTERS','text':text[:count],
            'complete':count==len(text),'next_read':next_read}
        target=packet['latest_tool_result'];target['result']={
            **{key:deepcopy(row['result'][key])for key in('status','path','sha256','needle','scope','next_offset',
                'artifact_id','candidate_digest','draft_sha256','basis_current','source_basis')if key in row['result']},
            field:window}
        target.pop('qualification',None);target.pop('observation_ref',None)
        target['delivery']='PARTIAL_JSON_TEXT;UNREAD_TAIL;NOT_PARSED_OBJECT_OR_PROOF'
        return packet,measure(packet),window
    def fits(rendered,reserve=0):
        prompt,_,preview=rendered
        return preview.get('input_characters',len(prompt))<=8000-reserve and preview['characters']<=preview['limit']-reserve
    minimum=min(64,len(text));best=candidate(minimum)
    if not fits(best[1]):return None
    reserve=256 if fits(best[1],256)else 0
    low=minimum+1;high=len(text)
    while low<=high:
        count=(low+high)//2;trial=candidate(count)
        if fits(trial[1],reserve):best=trial;low=count+1
        else:high=count-1
    packet,rendered,window=best
    return packet,rendered,{'policy':'MEASURED_RETAINED_JSON_TEXT_V1','read':root,
        'offset':0,'next_offset':window['next_offset'],'selected_end':len(text),'total':len(text),
        'units':'CANONICAL_JSON_CHARACTERS','representation':'JSON_TEXT','root_digest':pin,
        'next_read':_retained_read(state,supplied,window['next_read']),
        'undelivered_values':'UNREAD','external_send_count':0}


def fit_tool_window(state, supplied, measure):
    """Fit one immutable owner read with a finite, exact envelope search.

    measure returns (prompt, contract, preview). Nothing here acquires input,
    invokes a model or changes history. Only a named tool result is windowed;
    no recursive deletion of operator data, predicates or construction inputs.
    """
    from .store import canonical, digest
    from .problem_context import child
    delivery = supplied.get('latest_tool_result')
    if type(delivery) is not dict or type(delivery.get('result')) is not dict:
        return None
    # The archived owner identity is mandatory. Never invent a continuation
    # address from model-provided content or a display label.
    owned_read=delivery.get('read')
    if owned_read=='@delivery':
        # The source coordinator factors this address through an immutable
        # owner map. Resolve only that exact typed alias for sizing; never
        # treat a filename, substring or arbitrary model alias as a read.
        from .problem_generation import work_reference_binding,REFERENCE_POLICY
        from .problem_construction_context import current_binding,POLICY as construction_policy
        bound=_navigation_binding(state,supplied)
        from .problem_plan_context import current_read_binding
        repair=current_read_binding(state,supplied)
        if (not bound or supplied.get('reference_policy')not in {REFERENCE_POLICY,construction_policy}
                or supplied.get('reference_binding_digest')!=digest(bound))and not repair:return None
        owned_read=bound['refs'].get('@delivery')
    row = next((r for r in state.get('observations', [])
                if owned_read == child('/observations', r['id']) + '/result'), None)
    if (row is None or delivery.get('result_digest') != digest(row['result'])
            or delivery.get('capability') != row['operation']['capability']):
        return None
    result = delivery['result']; capability = delivery['capability']
    # A valid receipt digest is not permission to substitute literal bytes.
    # Projected wrapper metadata may differ; the selected owner field may not.
    source_field={'source.read':'content','source.search':'matches','context.read':'value'}.get(capability)
    if (source_field is None or source_field not in result
            or canonical(result[source_field])!=canonical(row['result'].get(source_field))):
        return None
    for key in ('status','path','sha256','artifact_id','candidate_digest','draft_sha256','needle','scope','next_offset',
            'root_ref','root_digest','read_mode','cursor','basis_current','source_basis','selection',
            'start_line','end_line','start_offset','end_offset','representation'):
        if key in result:
            shown=result[key]
            if key=='root_ref'and shown=='@read_root':
                from .problem_generation import work_reference_binding,REFERENCE_POLICY
                from .problem_construction_context import current_binding,POLICY as construction_policy
                bound=_navigation_binding(state,supplied)
                from .problem_plan_context import current_read_binding
                repair=current_read_binding(state,supplied)
                if (not bound or supplied.get('reference_policy')not in {REFERENCE_POLICY,construction_policy}
                        or supplied.get('reference_binding_digest')!=digest(bound))and not repair:return None
                shown=bound['refs'].get('@read_root')
            if canonical(shown)!=canonical(row['result'].get(key)):return None
    offset = 0; total = None; mode = 'VALUE'; field_index=False
    if capability == 'source.read' and type(result.get('content')) is str:
        field = 'content'; selected = result[field]; reference = owned_read + '/content'
    elif capability == 'source.search' and type(result.get('matches')) is list:
        field = 'matches'; selected = result[field]; reference = owned_read + '/matches'
    elif capability == 'context.read' and 'value' in result and row['result'].get('root_ref'):
        # Earlier metadata views may index this wrapper, but the exact root
        # and acquisition cursor remain on the verified immutable owner row.
        owned=row['result']
        field = 'value'; selected = result[field]; reference = owned['root_ref']
        offset = (owned.get('cursor') or {}).get('offset', (owned.get('selection') or {}).get('offset', 0))
        total = (owned.get('cursor') or {}).get('total')
        mode = owned.get('read_mode', 'VALUE')
        # A context owner may have already returned a text/items window. Keep
        # the original root and coordinates, rather than nesting alias wrappers.
        if type(selected) is dict and selected.get('projection') == 'WINDOW_OF_RETAINED_VALUE':
            projected = selected
            if type(projected.get('text')) is str:
                selected = projected['text']
            elif type(projected.get('items')) is list:
                selected = projected['items']
            elif type(projected.get('fields')) is dict:
                selected = projected['fields'];field_index=True
            else:
                return None
            reference = projected['read']; offset = projected.get('offset', offset)
    else:
        return None
    if type(selected) not in {str, list, dict} or not selected:
        return None
    # All coordinates refer to the immutable retained root, in Python Unicode
    # characters or list items; JSON escaping is accounted for by measure.
    total = total if total is not None else offset + len(selected)
    minimum = min(64, len(selected)) if type(selected) is str else 1
    if len(selected) <= minimum and type(selected)is not str:
        return (_fit_search_content(state,supplied,measure,selected,reference,offset)
            or _fit_json_value(state,supplied,measure,row,field))
    unit = 'CHARACTERS' if type(selected) is str else 'FIELDS'if type(selected)is dict else 'ITEMS'
    def candidate(count):
        value = deepcopy(supplied)
        end = offset + count
        next_read=({'pointer': reference, 'offset': end,
            'limit':min(len(selected)-count,1500 if type(selected)is str else 12),
            'keys':mode=='KEYS'or field_index}if count<len(selected)else None)
        window = {'projection': WINDOW_POLICY,
            'offset': offset, 'next_offset': end, 'total': total, 'units': unit,
            'complete': end >= total,
            'next_read':next_read}
        if next_read:next_read['pointer']=_wire_read(state,supplied,next_read['pointer'])
        if row['result'].get('representation')=='JSON_TEXT':
            window['representation']='JSON_TEXT';window['units']='CANONICAL_JSON_CHARACTERS'
            if next_read:next_read.update(representation='JSON_TEXT',expected_digest=row['result']['root_digest'])
        if type(selected) is str:
            window['text'] = selected[:count]
            window['text_sha256'] = sha256(window['text'].encode('utf-8')).hexdigest()
        elif type(selected)is dict:
            window['fields']={key:deepcopy(selected[key])for key in list(selected)[:count]}
            window['field_delivery']='INDEX;VALUES_UNREAD_EXCEPT_EXPLICIT_VALUE'if field_index else'LITERAL_NAMED_FIELDS'
        else:
            window['items'] = deepcopy(selected[:count])
        _compact_bound_window(window)
        target = value['latest_tool_result']
        target['result'][field] = window
        target.pop('observation_ref', None)  # Same id is in read.
        target.pop('qualification', None)
        target['delivery'] = 'PARTIAL;TAIL_UNREAD;NOT_PROOF'
        if capability == 'context.read':
            # Original cursor/selection describe acquisition, not delivery.
            # The exact root+cursor now occur once in next_read/the window;
            # all acquisition metadata remains under read/result_digest.
            target['result'] = {**{key:deepcopy(result[key]) for key in
                ('status','root_digest','basis_current','source_basis','representation') if key in result}, 'value':window}
        rendered = measure(value)
        return value, rendered, window
    def fits(rendered, reserve):
        prompt, _, preview = rendered
        return preview.get('input_characters',len(prompt)) <= 8000 - reserve and preview['characters'] <= preview['limit'] - reserve
    # A complete selected tail has a smaller carrier than a partial one: no
    # continuation is needed. Try it before imposing the 64-character floor.
    # Never widen a bounded page to an unselected part of its retained root.
    if type(selected)is str and offset+len(selected)>=total:
        complete=candidate(len(selected))
        if fits(complete[1],0):
            return complete[0],complete[1],{'policy':WINDOW_POLICY,'read':reference,
                'offset':offset,'next_offset':offset+len(selected),'selected_end':offset+len(selected),
                'total':total,'units':unit,'next_read':None,
                'text_sha256':sha256(selected.encode('utf-8')).hexdigest(),
                'undelivered_values':'NONE_IN_SELECTED_VALUE;OTHER_METADATA_UNREAD','external_send_count':0}
    # Leave useful headroom if possible. Hard-limit fallback is finite and
    # still requires a meaningful literal span; an empty index cannot loop.
    initial = candidate(minimum)
    reserve = 256 if fits(initial[1], 256) else 0
    if not fits(initial[1], reserve):
        return (_fit_search_content(state,supplied,measure,selected,reference,offset)
            or _fit_json_value(state,supplied,measure,row,field))
    best = initial; low = minimum + 1; high = len(selected) - 1
    while low <= high:
        count = (low + high) // 2
        trial = candidate(count)
        if fits(trial[1], reserve):
            best = trial; low = count + 1
        else:
            high = count - 1
    value, rendered, window = best
    return value, rendered, {'policy': WINDOW_POLICY, 'read': reference,
        'offset': offset, 'next_offset': window['next_offset'], 'selected_end': offset + len(selected),
        'total': total, 'units': unit, 'next_read': _retained_read(state,supplied,window['next_read']),
        **({'text_sha256':sha256(window['text'].encode('utf-8')).hexdigest()}if 'text'in window else{}),
        'undelivered_values': 'UNREAD', 'external_send_count': 0}


def source_addresses(rows):
    """Lossless path factoring; prefix + each file is the original address."""
    paths = [row['path'] for row in rows]
    if not paths:
        return []
    prefix = posixpath.commonpath(paths)
    if prefix in paths:
        prefix = posixpath.dirname(prefix)
    prefix = prefix.rstrip('/') + '/' if prefix else ''
    return {'prefix': prefix, 'files': [path[len(prefix):] for path in paths]}


def _following_search_read(state,delivery):
    """Keep an unconsumed sibling address visible across text continuations.

    This is navigation from a completed measured delivery, not an operation
    queue or a requirement to read every match. Never widen its selected page.
    """
    from .store import digest
    from .problem_context import child
    from .problem_knowledge import current_source
    if delivery.get('capability')!='context.read':return None
    current=next((row for row in state.get('observations',[])
        if delivery.get('read')==child('/observations',row['id'])+'/result'
        and row['operation']['capability']=='context.read'
        and delivery.get('result_digest')==digest(row['result'])),None)
    if current is None:return None
    reference=current['result'].get('root_ref')
    for call in reversed(state.get('calls',[])):
        window=call.get('transport_delivery')or{};following=window.get('following_read')
        if (call.get('status')!='COMPLETED' or window.get('read')!=reference
                or type(following)is not dict):continue
        origin=next((row for row in state['observations']
            if row['operation']['capability']=='source.search'
            and following.get('pointer')==child('/observations',row['id'])+'/result/matches'
            and window.get('owner_result_digest')==digest(row['result'])),None)
        if origin is None or not current_source(state,origin['result']):return None
        start=following.get('offset');limit=following.get('limit')
        if (type(start)is not int or type(limit)is not int or limit<1 or start<1
                or start+limit>len(origin['result'].get('matches',[]))
                or reference!=child(following['pointer'],start-1)+'/content'
                or following.get('keys')is not False):return None
        return deepcopy(following)
    return None


def source_delivery_owner(state,delivery):
    """Verify a literal source result, including its known navigation view.

    Empty matches are a complete literal value, not missing input. Automatic
    navigation may be the owner's exact registered preview; arbitrary changed
    fields or a real digest attached to foreign bytes never qualify.
    """
    if type(state)is not dict or type(delivery)is not dict:return None
    capability=delivery.get('capability')
    if capability not in{'source.read','source.search'}:return None
    from .problem_context import child
    from .problem_kernel import observation_fact_digest,observation_current
    from .problem_knowledge import current_source
    from .problem_generation import navigation_view
    from .store import canonical,digest
    row=next((r for r in state.get('observations',[])
        if delivery.get('read')==child('/observations',r['id'])+'/result'),None)
    if (row is None or row.get('operation',{}).get('capability')!=capability
            or row.get('epistemic_class')not in{'OBS','ANCH'}
            or not row.get('observer','').startswith('deterministic:')
            or row.get('fact_digest')!=observation_fact_digest(row)or not observation_current(state,row)
            or delivery.get('result_digest')!=digest(row.get('result'))):return None
    shown=delivery.get('result');owned=row['result'];field='content'if capability=='source.read'else'matches'
    if (type(shown)is not dict or field not in shown
            or type(shown[field])is not(str if field=='content'else list)
            or not current_source(state,owned)):return None
    identities=('status','path','sha256','artifact_id','candidate_digest','draft_sha256')
    if capability=='source.search':identities+=('needle','scope','next_offset')
    if any(key in owned and key not in shown for key in identities):return None
    for key,item in shown.items():
        if key not in owned:return None
        expected=[owned[key]]
        if key=='source_navigation'and type(owned[key])is dict:
            expected.append(navigation_view(owned[key],delivery['read']+'/source_navigation'))
        if not any(canonical(item)==canonical(value)for value in expected):return None
    return row


def source_delivery(delivery, state=None):
    value = deepcopy(delivery)
    following=_following_search_read(state,value)if state is not None else None
    if following is not None:
        value['following_read']=following
        value['following_delivery']='SIBLING_MATCHES_UNREAD;OPTIONAL_NAVIGATION'
    # A source.read has one literal text selection. Its generated lexical
    # navigation, display line counts and other metadata remain at this exact
    # owner address. Search matches and selected context values are unchanged.
    if value.get('capability') == 'source.read' and isinstance(value.get('result'), dict):
        result = value['result']
        for name in ('source_navigation', 'qualification', 'readonly', 'selection',
                     'start_line', 'end_line', 'total_lines', 'file_characters', 'next_read'):
            result.pop(name, None)
        # end_offset is the next source cursor; the file path stays literal.
        value.pop('qualification', None)
        value.pop('observation_ref', None)  # already part of the exact read URI
    elif (value.get('capability')=='source.search'
            and source_delivery_owner(state,value)is not None):
        # A negative search has no match text to paginate. Its incidental
        # lexical index must not make the empty semantic result undeliverable.
        # Nonempty results use the same carrier; preserve all literal matches,
        # the exact needle/scope and the source-search continuation cursor.
        for name in ('source_navigation','qualification','readonly','total_lines','characters'):
            value['result'].pop(name,None)
        value.pop('qualification',None);value.pop('observation_ref',None)
        value['delivery']='LITERAL_MATCHES_AND_SEARCH_CURSOR;AUTOMATIC_METADATA_UNREAD_AT_READ;NOT_PROOF'
    return value


def reconnaissance(state, supplied):
    """Keep the owner cadence when a transport view indexes display metadata.

    The contract is an owner fact. A role label or retained archive alone is
    neither synthesis nor model knowledge. Only literal prior interpretation
    fields below are redelivered, explicitly as revisable INFER.
    """
    from .problem_reconnaissance import view
    from .problem_context import child
    from .store import canonical
    result = deepcopy(supplied)
    observed = view(state)
    if not observed:
        return result
    result['reconnaissance'] = {key: deepcopy(observed[key]) for key in
        ('policy', 'read_count', 'reads_since_synthesis', 'review_due', 'cadence')}
    for index in range(len(state.get('briefs', []))-1, -1, -1):
        row = state['briefs'][index]
        if 'rejected' in row or type(row.get('value')) is not dict:
            continue
        brief = row['value']
        fields = [key for key in ('hypothesis', 'counter_hypothesis', 'falsifier', 'reason')
            if type(brief.get(key)) is str and brief[key].strip()]
        if not fields:
            continue
        memory = {'read': child('/problem/briefs', index) + '/value',
            'class': 'INFER;REASSESS;NOT_SOURCE_FACT_OR_PROOF', 'shown': {}, 'unread': []}
        for key in fields:
            proposed = {**memory['shown'], key: brief[key]}
            if len(canonical(proposed)) <= 450:
                memory['shown'] = proposed
            else:
                memory['unread'].append(key)
        result['prior_model_inference'] = memory
        break
    return result


def compact_intake(state, supplied):
    """Reserve the final small frame for literal source, not an unused port.

    The exact initial planning grammar remains owned by context.read. This is
    not the public goal.plan schema and no arguments are inferred from it.
    Every currently admitted read/search keeps its actual compact contract;
    operator input, frozen predicates, subject and selected tool bytes survive.
    """
    from .problem_recovery import compact_schema
    from .problem_context import child
    from .store import digest
    value = deepcopy(supplied)
    entries = {row['id']: row for row in state['catalog']}
    interfaces = value['interfaces']
    for name in ('source.read', 'source.search', 'context.read'):
        if name not in value['allowed_action_ids']:
            continue
        if name == 'source.read':
            interfaces[name] = {'path*':'relative FILE',
                'offset':'integer>=0 RELATIVE_TO_SELECTED_LINES; copy source.search matches[].read unchanged',
                'start_line':'integer>=1; default 1','end_line':'integer>=1; default first 100 lines',
                'limit*':'integer 1..10000; delivered text may be paged', 'refresh':'boolean'}
        else:
            interfaces[name] = compact_schema(entries[name]['input_schema'])
    if 'goal.plan' in interfaces:
        interfaces['goal.plan'] = {'read':'/problem/initial_plan_port/schema',
            'delivery':'UNREAD_INITIAL_GROUP_PORT;READ_BEFORE_PLANNING'}
    delivery = value.get('latest_tool_result') or {}
    row = next((row for row in state.get('observations', [])
        if delivery.get('read') == child('/observations', row['id']) + '/result'
        and delivery.get('result_digest') == digest(row['result'])
        and delivery.get('capability') == row['operation']['capability']), None)
    if row is not None and delivery['capability'] == 'context.read':
        result = delivery['result']
        # These are automatic acquisition coordinates, not the selected
        # value. The exact root, digest, currentness and cursor stay literal;
        # repeated context binding and request-size metadata remain under read.
        result.pop('context_digest', None)
        cursor = result.get('cursor')
        selection = result.get('selection')
        selected = result.get('value')
        if (type(cursor) is dict and type(selection) is dict
                and type(selected) in {str, list}
                and cursor.get('offset') == selection.get('offset')
                and cursor.get('total') == selection.get('original_length')
                and cursor.get('next_offset') == cursor['offset'] + len(selected)):
            result.pop('selection')
        for key in ('selection', 'cursor'):
            if result.get(key) is None:
                result.pop(key, None)
    # The same enum occurs in decision_port. These descriptions are grammar,
    # not additional semantic requirements or an executable argument schema.
    value['decision_port']['operation*']['arguments*'] = 'exact interface; read indexed schema first'
    value['delivery'] = COMPACT_POLICY
    return value


def intake(state, supplied, binding, *, index_paths=False):
    """One role-specific view, not recursive removal of arbitrary JSON fields."""
    value = {key: deepcopy(supplied[key]) for key in
        ('goal', 'reference_frame', 'requested_product', 'interfaces', 'decision_protocol') if key in supplied}
    value['input_context'] = {
        'operator_context': deepcopy(state.get('context', {}).get('operator_context', {})),
        'read': '/input_context'}
    value['selected_sources'] = source_addresses(supplied.get('selected_sources', []))
    value['allowed_action_ids'] = deepcopy(supplied['capability_registration']['current_role_allowed_ids'])
    value['decision_port'] = {
        'focus*': deepcopy(supplied['decision_port']['focus*']), 'reason*': 'string[1,1200]',
        'operation*': {'capability*': 'allowed_action_ids', 'arguments*': 'interfaces[capability]',
                       'role*': 'short label 1..100 characters; reasoning in ROOT reason'}}
    value['decision_port'].update({name:deepcopy(supplied['decision_port'][name]) for name in
        ('hypothesis','counter_hypothesis','falsifier') if name in supplied['decision_port']})
    if supplied.get('latest_tool_result'):
        value['latest_tool_result'] = source_delivery(supplied['latest_tool_result'],state)
    for name in ('latest_observation', 'latest_listing', 'intake_prerequisite', 'decision_feedback'):
        if name in supplied:
            value[name] = deepcopy(supplied[name])
    if value.get('decision_feedback'):
        feedback=value['decision_feedback']
        # The exact rejected operation is retained at proposal_read. Its
        # diagnostic remains literal; no rejected decision is retried here.
        value['decision_feedback']={key:feedback[key] for key in ('diagnostic','proposal_read') if key in feedback}
    if binding:
        value['reserved_source_artifact_id'] = binding['source_artifact_id']
    value['delivery'] = POLICY
    if index_paths:
        value['selected_sources']={'read':'/input_context/source_index','delivery':'UNREAD_PATH_INDEX'}
    return value
