"""Current source navigation and a finite metadata view, never a code solution."""
from copy import deepcopy
from .store import canonical,digest

INSTRUCTION=(
    'decision_port JSON. Full goal/criteria; @IDs literal. Flat sources, one/path. '
    'Read bodies. Worker has goal/work; refs=code/opinions, not @plan/@ranges. No authority.'
)

def declaration_index(state, paths, maximum=300):
    """Exact current recorded declaration lines; no filesystem reads or coverage."""
    from .problem_worker import source_context_windows
    valid={unit['source_observation_id'] for unit in source_context_windows(state)}
    files=[];seen=set()
    for observed in reversed(state.get('observations',[])):
        if observed['id'] not in valid:continue
        result=observed['result'];selected=result['path']
        if selected not in paths or selected in seen:continue
        seen.add(selected)
        nav=result.get('source_navigation') or {}
        items=[row for row in nav.get('items',[])
            if row.get('kind') in {'dom_anchor','declaration','FunctionDef','AsyncFunctionDef','ClassDef'}
            and type(row.get('line')) is int and row['line']>=1
            and type(row.get('needle')) is str]
        items.sort(key=lambda row:(row.get('kind')!='dom_anchor',not (row.get('kind')=='ClassDef' or row['needle'].startswith('class '))))
        if items:files.append((selected,items))
    if not files:return None
    result={'paths':[p for p,_ in files],'columns':['path_index','start_line','search_literal'],
        'rows':[],'complete':False,'qualification':'CURRENT_STATIC_INDEX'}
    if len(canonical(result))>maximum:return None
    cursor=0
    while cursor<max(len(items) for _,items in files):
        for index,(_,items) in enumerate(files):
            if cursor>=len(items):continue
            row=[index,items[cursor]['line'],items[cursor]['needle']]
            if len(canonical({**result,'rows':[*result['rows'],row]}))<=maximum:result['rows'].append(row)
        cursor+=1
    # Completeness is deliberately false: this is only a bounded declaration
    # preview, not the retained source-navigation index or source-file coverage.
    return result if result['rows'] else None

def compact_packet(state, supplied):
    """Index automatic capture choices; preserve every selected literal input."""
    from .problem_recovery import frame
    from .problem_generation import work_reference_binding
    result=deepcopy(supplied);choices=result.get('source_selections',[])
    repairs=result.get('worker_repair',{}).get('sources',[])
    if type(choices) is list and choices:
        owned_frame=frame(state)
        chronology={digest(row['selection']):i for i,row in enumerate(owned_frame['pinned_ranges'])}
        # Whole-file capture's 10000-character source bound is NOT a SaaS
        # envelope budget. Prefer actual bounded reads/search matches when a
        # file alone exceeds that envelope or after a verified work refusal.
        # Small, viable whole-file choices remain first as before. Keeping
        # CURRENT_FILE first hid all useful ranges in the one-choice-per-path
        # display, including immediately after a zero-inference size refusal.
        # At most one recent choice per path in this final small display. Full
        # current choices remain owner-addressable and LOCAL grammar unchanged.
        from .communication_hub import SAAS_COMPILED_PROMPT_CHARACTERS
        bounded={row['path']for row in owned_frame.get('source_inventory',[])
            if type(row.get('file_characters'))is int
            and row['file_characters']>SAAS_COMPILED_PROMPT_CHARACTERS}
        from .problem_generation import focus,attempt
        work=(focus(state)or{}).get('work')
        previous=attempt(state,work)if work else None
        if previous and previous['result'].get('status')=='INPUT_BUDGET':bounded.update(work.get('paths',[]))
        ranked=sorted(enumerate(choices),key=lambda pair:(pair[1] not in repairs,
            (pair[1].get('selection')=='CURRENT_FILE' if pair[1]['path']in bounded
                else pair[1].get('selection')!='CURRENT_FILE'),
            -chronology.get(digest(pair[1]),-1),pair[0]))
        selected=[];seen=set()
        for index,row in ranked:
            if row['path'] in seen:continue
            selected.append((index,row));seen.add(row['path'])
            if len(selected)==4:break
        paths=list(dict.fromkeys(row['path'] for _,row in selected))
        columns=['path_index','start_line','end_line','offset','limit','selection']
        rows=[]
        for index,row in selected:
            values=[paths.index(row['path']),*[row.get(field) for field in columns[1:]]]
            rows.append(values)
        result.pop('source_selections',None);result.pop('source_selection_hints',None)
        result['coordinate_table']={'paths':paths,'columns':columns,'rows':rows,
            'total_choices':len(choices),'complete':len(rows)==len(choices),
            'read':'@ranges'}
        from .problem_worker_repair import compact as compact_repair
        compact_repair(state,result)
        # Long automatic excerpts are not selected input. Their exact retained
        # source is still at the recovery address; declaration lines provide
        # direct navigation without duplicating selected pages.
    delivery=result.get('latest_tool_result') or {}
    selected=delivery.get('result') or {}
    if (delivery.get('capability') in {'source.read','source.search'}
            and selected.get('status')=='OBSERVED'
            and (type(selected.get('content')) is str or type(selected.get('matches')) is list)):
        # The common literal delivery carrier indexes line geometry at its
        # owner address. Keep these exact capture choices beside that carrier;
        # whole-file character offsets alone are not worker line coordinates.
        if not repairs and delivery.get('capability')=='source.read' and type(selected.get('selection')) is dict:
            page=selected['selection']
            current={'path':selected.get('path'),'start_line':selected.get('start_line'),
                'end_line':selected.get('end_line'),'offset':page.get('offset',0),'limit':page.get('length')}
            if current in choices:
                result['coordinate_table']={'paths':[current['path']],'columns':columns,
                    'rows':[[0,*[current.get(field) for field in columns[1:]]]],
                    'total_choices':len(choices),'complete':len(choices)==1,'read':'@ranges'}
        result['other_ranges_read']='@ranges'
        if 'source.worker' in result.get('interfaces',{}):
            result['interfaces']['source.worker']=(
                'artifact_id*=@artifact;obligation_id*=@work;provider*='+'|'.join(result.get('worker_provider_choices',['LOCAL','SAAS']))+';task*;'
                'sources*=[{path,start_line,end_line,offset,limit}];flat fields (read length->limit),one/path;'
                'completion=CONTINUE|REVIEW;context_refs=read-only pointers[]')
        first=(selected.get('content') or '').lstrip().splitlines()
        declarations=result.get('source_declarations') or {}
        current=selected.get('path')
        already_shown=any(declarations['paths'][row[0]]==current
            and first and row[2] in first[0] for row in declarations.get('rows',[]))
        refs=(work_reference_binding(state) or {}).get('refs',{})
        if already_shown and '@source_navigation' in refs:
            result.pop('source_declarations',None)
            result['other_declarations_read']='@source_navigation'
    result.pop('source_ready_reads',None)
    result.pop('focus_ids',None)  # The exact enum remains once in decision_port.
    if 'source_workspace' in result:
        result.pop('source_workspace')
    attempt=result.get('work_attempt')
    if attempt:
        # All removed call metadata remains in this exact owner's observation
        # ancestry. Keep observed provider facts, and all nontrivial statuses.
        if attempt.get('model_call_status')=='COMPLETED':attempt.pop('model_call_status')
        attempt.pop('model_call_id',None)
        if attempt.get('requested_provider')==attempt.get('provider'):
            attempt.pop('requested_provider')
        raw=(attempt.get('result') or {})
        if ('needs' in raw and type((result.get('worker_input_need') or {}).get('needs')) is list
                and raw['needs']==result['worker_input_need']['needs']):
            raw.pop('needs',None);raw['needs_ref']='worker_input_need.needs'

    if result.get('input_delivery'):
        result['input_delivery'].pop('qualification',None)
        result['input_delivery'].update(delivered=False)
    if result.get('worker_input_need'):
        result['worker_input_need'].pop('read',None)
        result['worker_input_need'].pop('qualification',None)

    if 'coordinate_table' in result and 'source.worker' in result.get('interfaces',{}):
        result['interfaces']['source.worker']=(
            'artifact_id*=@artifact;obligation_id*=@work;provider*='+'|'.join(result.get('worker_provider_choices',['LOCAL','SAAS']))+';task*;'
            'sources*=coordinate_table objects,one/path;completion=CONTINUE|REVIEW;context_refs=read-only pointers[]')
    return result


TRANSPORT_INSTRUCTION=(
    'decision_port JSON. FULL goal/criteria; @IDs and paths literal. Read bodies. '
    'Worker has goal/work: task=one step; refs=needed code/opinions. No authority.'
)


def transport_packet(state, supplied):
    """Index automatic navigation, without clipping the selected source page.

    This final view is attempted only after the earlier complete view fails
    pure transport sizing. Check failures remain failures; their exact
    receipts stay readable. An explicit context read of those receipts, or
    of a declaration index, is selected input and is never replaced here.
    """
    result=deepcopy(supplied)
    result=indexed_object_context(result,index_rules=True)
    delivery=result.get('latest_tool_result')
    coordinator_recovery=(state.get('coordinator')=='SAAS' and state.get('work_dispatch_policy')=='COORDINATOR_WORK_V1')
    if coordinator_recovery and type(delivery) is dict and delivery.get('capability')=='source.read':
        # Selected code and exact worker coordinates remain literal. Static
        # navigation and duplicate display/pagination metadata stay on the
        # digest-bound owner result rather than competing with source text.
        payload=delivery.get('result')
        if type(payload) is dict:
            for key in ('source_navigation','qualification','readonly','total_lines','file_characters','next_read'):
                payload.pop(key,None)
    if 'source_declarations' in result:
        result.pop('source_declarations')
        result['declarations_lookup']='source.read(path) returns source_navigation'
    observed=result.get('candidate_observation')
    if type(observed) is dict and observed.get('read'):
        result['candidate_observation']={key:deepcopy(observed[key]) for key in
            ('status','behavior_status','applies_to_current_candidate','read','failed_case_count')
            if key in observed}
        indexed=result['candidate_observation']
        if indexed.get('behavior_status')==indexed.get('status'):
            indexed.pop('behavior_status',None)
        indexed['delivery']='UNREAD_CHECK_RECEIPT'
    # These identities already survive in the typed worker port and the exact
    # call binding. Keep the complete work description and every literal path.
    work=result.get('work_focus',{}).get('work',{})
    for key,expected in (('id','@work'),('artifact_id','@artifact'),('kind','IMPLEMENTATION')):
        if work.get(key)==expected:work.pop(key)
    perception=result.get('perceptual_context')
    operator=result.get('input_context',{}).get('operator_context',{})
    if coordinator_recovery and type(perception) is dict:
        # Factor only exact duplicates of literal input already in DATA. No
        # operator text, selected page, locator or version is discarded. This
        # matters when a missing-input recovery has no tool text to window.
        if (type(operator) is dict and 'ui_element' in operator
                and perception.get('ui_element')==operator['ui_element']):
            perception['ui_element']={'same_literal':'DATA.input_context.operator_context.ui_element'}
        if (type(perception.get('relations')) is dict
                and perception.get('relations_read')==perception['relations'].get('read')):
            perception.pop('relations_read',None)
        if (result.get('worker_input_need',{}).get('needs')
                and perception.get('read')=='/input_context/bound_subject'
                and 'status' not in perception):
            # Missing-input navigation does not require a second display of
            # the selected subject's relation/version tables. The exact same
            # immutable binding remains in subject_binding; all declarations
            # have this owner read. Explicit locators stay literal.
            result['perceptual_context']={key:deepcopy(perception[key]) for key in
                ('read','ui_locators','subject_identity') if key in perception}
            result['perceptual_context']['metadata_delivery']='UNREAD_OWNER_DECLARATIONS'
    if coordinator_recovery and result.get('worker_input_need',{}).get('needs'):
        context=result.get('input_context',{})
        if (type(context) is dict and context.get('selection') is not None
                and context.get('selection')==state.get('context',{}).get('selection')
                and state.get('bound_subject')):
            context['selection']={'same_subject':'subject_binding.ref'}
        contract=result.get('construction_contract')
        if type(contract) is dict and contract.get('source_pin'):
            result['construction_contract']={'read':'/input_context/construction_contract',
                'delivery':'UNREAD_OWNER_RULES;WORKER_GETS_ORIGINAL'}
        perception=result.get('perceptual_context',{})
        if (perception.get('metadata_delivery')=='UNREAD_OWNER_DECLARATIONS'
                and type(perception.get('ui_locators')) is dict):
            original=perception['ui_locators']
            perception['ui_locators']={'selectors':deepcopy(original.get('selectors',[])),
                'binding':'subject_binding.ref;SOURCE_DECLARED'}
        work=result.get('work_focus',{}).get('work',{})
        # This is model-authored plan prose, not the operator goal or source
        # input. Keep its exact owner address when the recovery's new literal
        # source page and complete work text cannot share a small transport.
        # The worker still receives the original bound work automatically.
        for index,row in enumerate((state.get('goal_agenda') or {}).get('obligations',[])):
            if (row.get('kind')=='IMPLEMENTATION' and row.get('paths')==work.get('paths')
                    and type(work.get('description')) is str and len(work['description'])>240
                    and row.get('description')==work['description']):
                work['description']={'read':'/problem/goal_agenda/obligations/'+str(index)+'/description',
                    'characters':len(work['description']),'delivery':'UNREAD_MEANING;WORKER_GETS_ORIGINAL'}
                break
    if 'source.worker' in result.get('interfaces',{}):
        # Coordinates remain explicit, with exactly one editable window/path.
        selection='coordinate_table objects' if 'coordinate_table' in result else '[{path,start_line,end_line,offset,limit}]'
        from .problem_generation import work_reference_binding,REFERENCE_POLICY
        binding=work_reference_binding(state)
        if ('coordinate_table' in result and binding and result.get('reference_policy')==REFERENCE_POLICY
                and result.get('reference_binding_digest')==digest(binding)):
            from .problem_worker import TABLE_ENCODING
            selection='[{choice:coordinate_table row index}]'
            result['source_selection_encoding']=TABLE_ENCODING
        result['interfaces']['source.worker']=(
            'artifact_id*=@artifact;obligation_id*=@work;provider*='+'|'.join(result.get('worker_provider_choices',['LOCAL','SAAS']))+';task*;'
            'sources*='+selection+',one/path;'
            'completion=CONTINUE|REVIEW;context_refs=pointers[]')
    return result


def indexed_object_context(supplied, *, index_rules=False):
    """Index automatic relation tables, never the selected literal read.

    The frozen subject/version and UI locator remain explicit. Full tables
    are the existing context.read inputs, not remotely available files or
    delivered attachments. A requested literal tool result stays untouched.
    """
    result=deepcopy(supplied)
    perception=result.get('perceptual_context')
    if type(perception) is dict and perception.get('read'):
        root='/input_context/bound_subject'
        if type(perception.get('relations')) is list:
            perception['relations']={'read':perception.get('relations_read',root+'/relations'),
                'delivery':'UNREAD_RELATION_INDEX','count':perception.get('relation_count')}
            perception['relations_complete']=False
        if 'source_pins' in perception:
            perception['source_pins']={'read':root+'/source_pins','delivery':'UNREAD_VERSION_INDEX'}
        for key in ('schema','context_digest','projection_digest','qualification'):
            perception.pop(key,None)
    contract=result.get('construction_contract')
    if type(contract) is dict and 'modules' in contract:
        contract['modules']={'read':'/input_context/construction_contract/modules','delivery':'UNREAD_MODULE_INDEX'}
        contract.pop('qualification',None)
    if index_rules and type(contract) is dict and type(contract.get('rules')) is list:
        contract['rules']={'read':'/input_context/construction_contract/rules',
            'count':len(contract['rules']),'delivery':'UNREAD_PROJECT_RULES;READ_BEFORE_INTERPRETING_ARCHITECTURE;WORKER_RECEIVES_ORIGINAL_CONTRACT'}
    if index_rules and type(perception) is dict:
        # _new_call supplies these exact frozen addresses once to every role.
        # The secondary perception index need not repeat that same binding.
        for key in ('selected_artifact','ref','origin','selection_digest','materialization_digest','identity_ref'):
            perception.pop(key,None)
        perception['subject_identity']='subject_binding;SAME_FROZEN_VERSION'
    return result
