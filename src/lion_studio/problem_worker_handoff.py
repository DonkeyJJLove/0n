"""Recipient input facts derived from existing agenda and source owners."""
from copy import deepcopy
from .store import digest


def input_channels(binding, refs):
    """Describe the captured write/read split without changing selected bytes.

    Only an owner-validated source window can advertise a source-content
    subpointer. An arbitrary object containing a ``content`` field is not a
    source receipt. Selecting a whole receipt still delivers that WHOLE value;
    choosing its content subpointer is a separate coordinator decision.
    """
    from .store import canonical
    editable = [{'file': row['source_index'], 'path': row['path'],
        'characters': len(row['content'])} for row in binding.get('files', [])]
    readonly = []
    for unit in binding.get('context_input_windows', []):
        ref = unit['context_ref']
        if unit.get('read_only') is not True or ref not in refs:
            continue
        value = refs[ref]
        item = {'path': unit['path'], 'ref': ref,
            'selected_characters': len(canonical(value)),
            'source_characters': unit['end_offset'] - unit['start_offset'],
            'read_only': True}
        if (type(value) is dict and type(value.get('content')) is str
                and len(value['content']) == item['source_characters']):
            item['content_ref'] = ref + '/content'
            item['content_json_characters'] = len(canonical(value['content']))
        readonly.append(item)
    return {'editable': editable, 'readonly_source_inputs': readonly,
        'rule': 'Only editable file indices may be patched. Refs are read-only literals; missing inputs go in needs. A selected receipt is not a runtime observation of UI behavior.'}


def source_dependencies(state,work):
    rows={r['id']:r for r in(state.get('goal_agenda')or{}).get('obligations',[])}
    result=[];seen=set()
    def visit(identifier):
        if identifier in seen:return
        seen.add(identifier);row=rows.get(identifier,{})
        if row.get('kind')=='SOURCE'and row.get('target')not in result:result.append(row['target'])
        for parent in row.get('depends_on',[]):visit(parent)
    for identifier in work.get('depends_on',[]):visit(identifier)
    return result


def references(state,work):
    from .problem_worker import source_context_windows
    units=source_context_windows(state);result=[]
    for path in source_dependencies(state,work):
        for unit in [r for r in units if r['path']==path][:2]:
            result.append({'path':path,'context_ref':unit['context_ref'],'sha256':unit['sha256'],
                'characters':unit['end_offset']-unit['start_offset'],'whole_file':unit['whole_file']})
    return result[:8]


def index(state):
    """Acquired by the coordinator is explicitly distinct from worker input."""
    result={}
    for work in(state.get('goal_agenda')or{}).get('obligations',[]):
        if work.get('kind')!='IMPLEMENTATION'or not work.get('paths'):continue
        units=references(state,work)
        result[work['id']]={'work_digest':digest(work),'editable_paths':deepcopy(work['paths']),
            'reference_sources':source_dependencies(state,work),
            'readonly_choices':[{'alias':'@reference'+str(i),**row}for i,row in enumerate(units)],
            'delivery':'INDEX_ONLY;COORDINATOR_READS_ARE_NOT_WORKER_KNOWLEDGE;PASS_SELECTED_CONTEXT_REFS',
            'packet_contract':'Full goal/work/criteria already supplied; select needed literal reference code, not the whole plan or provider strategy unless the task actually uses those values.',
            'provider_contract':'provider_fallbacks explicitly permits one alternative after a proven pre-dispatch input-size refusal only. LOCAL still requires its runtime tokenizer/output reserve check; capacity is not quality.'}
    return result


def manifest(state,work,binding):
    if not work:return None
    selected={r['path']for r in binding.get('files',[])}
    selected.update(r['path']for r in binding.get('context_input_windows',[]))
    paths=source_dependencies(state,work)
    return {'work_id':work['id'],'work_digest':digest(work),
        'reference_sources':[{'path':path,'literal_window_delivered':path in selected}for path in paths],
        'editable_sources':[{'file':row['source_index'],'path':row['path'],
            'sha256':row['sha256'],'start_offset':row['start_offset'],'end_offset':row['end_offset']}
            for row in binding.get('files',[])],
        'readonly_source_windows':[deepcopy(row) for row in binding.get('context_input_windows',[])],
        'qualification':'RECIPIENT_CAPTURE_FACTS;NOT_COMPLETENESS_OR_BEHAVIOR_PROOF'}


def provider_order(arguments):
    preferred=arguments['provider'];fallbacks=arguments.get('provider_fallbacks',[])
    if (type(fallbacks)is not list or len(fallbacks)>1
            or any(value not in {'LOCAL','SAAS'}or value==preferred for value in fallbacks)):
        raise ValueError('PROBLEM_WORKER_FALLBACK_POLICY')
    return [preferred,*fallbacks]
