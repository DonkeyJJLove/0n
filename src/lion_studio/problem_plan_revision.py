"""Typed model plan amendments with owner-bound addresses, never effects.

Short handles are scoped to one exact plan/call. The model decides meanings;
the owner maps handles and merges explicit patches into complete canonical
records. A supersession retains history and still needs a fresh plan review.
"""
from copy import deepcopy
import json

from . import problem_agenda as agenda, problem_context
from .communication_contracts import validate
from .store import digest

POLICY='BOUND_PLAN_AMENDMENT_V1'
ACQUISITION_INSTRUCTION=(
    'Acquire discriminating actual input for previous_assessment and FULL goal. '
    'JSON read or source_read or source_search per input_reads. '
    'No amendment until new material; plan/schema rereads are not new facts. '
    'source_navigation.structure_read indexes AST/HTML objects and source relations; node.read gives code. '
    'Names/case-variant hints locate source, never establish identity or completion.')
INSTRUCTION=(
    'JSON repair_port or read/source_read. Correct goal+previous_assessment; patch fields, supersedes merges duplicate duties. '
    'Source work=content; EVIDENCE tests candidate BEFORE host independent review+publication/readback, never requires those effects first. '
    'Preserve outcomes+frozen criteria+evidence; paths/source_artifact_id for files. No proof/effects.')
GENERATION_INSTRUCTION=(
    'Return ROOT repair_port or read/source_read. Repair FULL goal+assessment; preserve outcomes/criteria. '
    'IMPLEMENTATION.paths builds; SOURCE.target reads; EVIDENCE tests candidate. '
    'artifact_id is a result container, not a file path or a kind name; use source_artifact_id for shared file work. '
    'source.worker merges patches; problem.finish supplies independent final review(last_review), then allowed write/readback. '
    'These are supplied phases, not extra products/prerequisites. No effects.')
COMPACT_GENERATION_INSTRUCTION=(
    'ROOT repair_port/read/source_read; FULL goal+assessment, keep criteria. '
    'Files:source_artifact_id; EVIDENCE tests candidates. source.worker merges patches; '
    'problem.finish supplies final review(last_review), then allowed write/readback. '
    'rN patches; nN additions. Reads=input; No proof/effects.')
COMPACT_REPAIR_PORT=(
    '{reason*,changes?:[{row:rN,set:{...},unset?:[paths|target|depends_on|check|criterion_ids]}],'
    'additions?:[{row:nN,...}],supersedes?:[{row:rN,replaced_by:[rN|nN]+}]};arrays<=8. '
    'Rows:kind,description; IMPLEMENTATION/EVIDENCE:artifact_id; SOURCE/CAPABILITY:target. '
    'IMPLEMENTATION.paths=[file]+ for code; omit for DATA/REPORT (never kind DATA). '
    'EVIDENCE:criterion_ids?:[frozen],check?:{path,predicate:{op,value?}}. '
    'reason<=1000;description<=1200.')
PORT_READ='/problem/plan_revision_port'
SYSTEM=(
    'You amend a future work plan, not source code. Return one bounded typed plan amendment or input read. '
    'The host owns identifiers and execution. Use only supplied short handles. '
    'Preserve the full operator goal and frozen criteria. Repair dependencies and duplicates coherently; '
    'never invent completed evidence, placeholder tasks, an execution result or write authority. '
    'read.pointer is a / JSON context address or a supplied bound @alias, never a file path; '
    'source_read.path reads a file. Use the current read_options when supplied. '
    'Use a failed read diagnostic to correct the address, not to repeat the same invalid read.')

def bind(state):
    current=state['goal_agenda']
    handles={'r'+str(i):row['id'] for i,row in enumerate(current['obligations'])}
    new={'n'+str(i):'revision:'+digest([state['id'],current['plan_digest']])[:28]+':'+str(i) for i in range(8)}
    value={'policy':POLICY,'plan_digest':current['plan_digest'],'agenda_digest':digest(current),
        'goal_digest':digest(state['goal']),'criteria_digest':digest(state.get('criteria',[])),
        'assessment_digest':digest(state.get('model_plan_reviews',{}).get(current['plan_digest'])),
        'rejection_digest':digest(feedback(state)),
        'rows':handles,'new_rows':new,'authority_effect':'NONE'}
    value['binding_digest']=digest(value)
    if state.get('delivery_mode')=='SOURCE_CHANGE':
        from .problem_plan_feedback import source_basis
        value['source_acquisition_basis']=source_basis(state)
        value['binding_digest']=digest({k:v for k,v in value.items() if k!='binding_digest'})
    from .problem_plan_acquisition import required, basis
    if required(state):
        value['input_acquisition']={'required':True,'basis':basis(state)}
        value['binding_digest']=digest({k:v for k,v in value.items() if k!='binding_digest'})
    from .problem_plan_context import enabled as repair_context_enabled,POLICY as repair_context_policy
    if repair_context_enabled(state):
        value['read_memory_policy']=repair_context_policy
        from .problem_plan_context import read_binding
        frame=read_binding(state)
        if frame is not None:value['read_context']=frame
        value['binding_digest']=digest({k:v for k,v in value.items()if k!='binding_digest'})
    return value

def port_view(state):
    """Discover the current amendment interface through the existing reader.

    This is a projection of the same compiler/validator, not another port,
    plan owner or approval. Old non-generative contexts keep their old roots.
    """
    from .problem_plan_context import enabled
    if not enabled(state)or not state.get('goal_agenda'):return None
    binding=bind(state)
    from .problem_plan_context import read_notes
    return {'policy':POLICY,'plan_digest':binding['plan_digest'],
        'binding_digest':binding['binding_digest'],
        'compact_schema':('INPUT_REQUIRED; read/source_read/source_search only; no plan amendment'
            if binding.get('input_acquisition')else COMPACT_REPAIR_PORT),
        'schema':schema(controls(binding)),
        'read_notes':read_notes(state,binding),
        'qualification':'CURRENT_OWNER_INTERFACE;UNREAD_UNTIL_DELIVERED;NOT_PLAN_ACCEPTANCE_OR_AUTHORITY'}

def feedback(state):
    value=state.get('plan_repair_feedback')
    value=value if value and value.get('plan_digest')==state['goal_agenda']['plan_digest'] else None
    from .problem_plan_feedback import latest
    order={r['id']:i for i,r in enumerate(state.get('calls',[]))}
    # A corrected carrier does not keep teaching an old PORT error forever.
    # Preserve the rejection on its original owner; only stop replaying it
    # after a later compiler-accepted proposal on this same plan. An executed
    # amendment failure remains a separate, current diagnostic below.
    rejected_index=order.get(value.get('call_id'),-1) if value else -1
    if value and rejected_index>=0 and value.get('reason','').startswith('PORT_'):
        for call in state.get('calls',[])[rejected_index+1:]:
            prior=call.get('plan_revision_contract') or {}
            receipt=call.get('plan_revision_compilation') or {}
            if (call.get('purpose')=='PLAN_REPAIR' and call.get('status')=='COMPLETED'
                    and call.get('proposal_status')=='ACCEPTED_FOR_EXECUTION'
                    and prior.get('plan_digest')==value['plan_digest']
                    and prior.get('goal_digest')==digest(state['goal'])
                    and prior.get('criteria_digest')==digest(state.get('criteria',[]))
                    and type(receipt.get('binding_digest'))is str
                    and receipt.get('binding_digest')==prior.get('binding_digest')):
                value=None
                break
    executed=latest(state)
    if executed is None:return value
    return value if value and order.get(value.get('call_id'),-1)>order.get(executed['call_id'],-1) else executed

def retain_rejection(state,call,answer,reason):
    """Preserve rejected model data, never a new decision or effect."""
    value={'plan_digest':call['plan_revision_contract']['plan_digest'],'call_id':call['id'],
        'reason':str(reason),'authority_effect':'NONE','qualification':'REJECTED_MODEL_PROPOSAL;NOT_INSTRUCTION_OR_EVIDENCE'}
    if type(answer) is str and len(answer.encode('utf-8'))<=24000:
        try:value['proposal']=_decode(answer)
        except (ValueError,TypeError,RecursionError):value['proposal_text']=answer
    contract=call.get('plan_revision_contract') or {}
    aliases={identity:handle for key in ('rows','new_rows') for handle,identity in contract.get(key,{}).items()}
    diagnostic=value['reason']
    for identity,handle in sorted(aliases.items(),key=lambda pair:len(pair[0]),reverse=True):
        diagnostic=diagnostic.replace(identity,handle)
    if diagnostic!=value['reason']:
        value['bound_row_diagnostic']=diagnostic
        value['diagnostic_scope']='EXACT_CALL_ROW_ALIASES;OWNER_REASON_RETAINED;NOT_REPAIR_OR_PROOF'
    state['plan_repair_feedback']=value

def controls(binding):
    # Registry JSON sorts object keys, so r10 precedes r2 after readback.
    # Handles address plan list positions; object insertion order is not part
    # of that identity. Canonicalize only this owner-produced key inventory,
    # retaining the exact mapping and rejecting gaps or foreign handles.
    if (type(binding) is not dict or binding.get('policy')!=POLICY
            or type(binding.get('rows')) is not dict
            or type(binding.get('new_rows')) is not dict):
        raise ValueError('PROBLEM_PLAN_REPAIR_CONTROL')
    rows=['r'+str(i) for i in range(len(binding['rows']))]
    new=['n'+str(i) for i in range(8)]
    if (not 1<=len(rows)<=32 or set(binding['rows'])!=set(rows)
            or set(binding['new_rows'])!=set(new)):
        raise ValueError('PROBLEM_PLAN_REPAIR_CONTROL')
    return {'policy':POLICY,'row_handles':rows,'new_handles':new,
        **({'read_memory':True}if binding.get('read_memory_policy')=='PLAN_REPAIR_INPUT_WORKSPACE_V1'else{}),
        **({'input_required':True} if binding.get('input_acquisition') else {})}

def _object(props,required=()):
    return {'type':'object','properties':props,'required':list(required),'additionalProperties':False}

def schema(control):
    if (type(control) is not dict or control.get('policy')!=POLICY
            or not 1<=len(control.get('row_handles',[]))<=32
            or control.get('new_handles')!=['n'+str(i) for i in range(8)]
            or control['row_handles']!=['r'+str(i) for i in range(len(control['row_handles']))]):
        raise ValueError('PROBLEM_PLAN_REPAIR_CONTROL')
    text=lambda n:{'type':'string','minLength':1,'maxLength':n}
    array=lambda item,n=8:{'type':'array','items':item,'maxItems':n}
    existing={'type':'string','enum':control['row_handles']}
    fresh={'type':'string','enum':control['new_handles']}
    ref={'type':'string','enum':control['row_handles']+control['new_handles']}
    fields=deepcopy(agenda.plan_schema()['properties']['obligations']['items']['properties'])
    fields.pop('id');fields['depends_on']=array(ref,12)
    edit=_object({'row':existing,'set':_object(fields),
        'unset':array({'type':'string','enum':['paths','target','depends_on','check','criterion_ids']},5)},['row','set'])
    addition={'oneOf':[]}
    for kind in agenda.KINDS:
        row=deepcopy(agenda._row_schema(kind));row['properties'].pop('id');row['required'].remove('id')
        row['properties']['row']=fresh;row['required'].insert(0,'row')
        if 'depends_on' in row['properties']:row['properties']['depends_on']=array(ref,12)
        addition['oneOf'].append(row)
    # The owner validator selects each kind branch below; the generation
    # grammar can express the same closed per-kind structure directly.
    amendment=_object({'reason':text(1000),'changes':array(edit), 'additions':array(addition),
        'supersedes':array(_object({'row':existing,'replaced_by':array(ref)},['row','replaced_by']))},['reason'])
    # Use the actual registered reader contract, including continuation
    # representation and pin fields. A second, smaller schema previously
    # rejected the host's own next_read.keys and JSON_TEXT continuations.
    from .problem_tools import catalog
    context_schema=next(row['input_schema'] for row in catalog() if row['id']=='context.read')
    read=_object({'read':deepcopy(context_schema)},['read'])
    source=_object({'source_read':_object({'path':text(1000),
        'start_line':{'type':'integer','minimum':1},'end_line':{'type':'integer','minimum':1},
        'offset':{'type':'integer','minimum':0,'maximum':10000000},
        'limit':{'type':'integer','minimum':1,'maximum':4000}},['path'])},['source_read'])
    search=_object({'source_search':_object({'path':text(1000),'needle':text(200),
        'offset':{'type':'integer','minimum':0,'maximum':10000000}},['path','needle'])},['source_search'])
    if control.get('read_memory'):
        for branch in (read,source,search):branch['properties']['reason']=text(400)
    return {'oneOf':([read,source,search] if control.get('input_required') else [amendment,read,source,search])}


def generation_schema(control,read_options=None):
    """Closed target-kind branches; the owner compiler remains unchanged.

    A permissive union of all row fields taught the local model to emit
    paths on EVIDENCE and target on IMPLEMENTATION, which the owner refused.
    The generation carrier repeats kind and its required address fields.
    It is still a partial patch, never a synthetic plan or an auto-correction.
    """
    # Construct normal branches first; acquisition-only calls expose no plan
    # mutation in their generation grammar and are also checked by the owner.
    public = schema({k:v for k,v in control.items() if k!='input_required'})
    ref = {'type':'string','enum':control['row_handles']+control['new_handles']}
    choices=[]
    for kind in agenda.KINDS:
        row=deepcopy(agenda._row_schema(kind))
        fields=row['properties'];fields.pop('id')
        fields['kind']={'type':'string','enum':[kind]}
        if 'depends_on' in fields:
            fields['depends_on']={'type':'array','items':deepcopy(ref),'maxItems':12}
        required=[name for name in row['required'] if name not in {'id','description'}]
        patch=_object(fields,required)
        optional=[name for name in ('paths','target','depends_on','check','criterion_ids')
            if name in fields and name not in row['required']]
        props={'row':{'type':'string','enum':control['row_handles']},'set':patch}
        if optional:props['unset']={'type':'array','items':{'type':'string','enum':optional},'maxItems':len(optional)}
        choices.append(_object(props,['row','set']))
    amendment=deepcopy(public['oneOf'][0])
    amendment['properties']['changes']={'type':'array','items':{'oneOf':choices},'minItems':1,'maxItems':8}
    amendment['required']=['reason','changes']
    addition_only=deepcopy(amendment)
    addition_only['properties'].pop('changes')
    addition_only['properties'].pop('supersedes')
    addition_only['properties']['additions']['minItems']=1
    addition_only['required']=['reason','additions']
    reads=deepcopy(public['oneOf'][1:])
    if read_options is not None:
        if (type(read_options) is not dict or set(read_options)!={'context','source'}
                or any(type(read_options[key]) is not list or len(read_options[key])>100
                    or any(type(item) is not str or not item or len(item)>1000 for item in read_options[key])
                    for key in read_options) or not read_options['context']
                or any(not item.startswith('/') for item in read_options['context'])):
            raise ValueError('PROBLEM_PLAN_REPAIR_READ_CHOICES')
        reads[0]['properties']['read']['properties']['pointer']['enum']=deepcopy(read_options['context'])
        if read_options['source']:
            reads[1]['properties']['source_read']['properties']['path']['enum']=deepcopy(read_options['source'])
            reads[2]['properties']['source_search']['properties']['path']['enum']=deepcopy(read_options['source'])
        else:reads=reads[:1]
    # Keep the established read/source_read tail for existing grammar clients.
    if len(reads)==3:reads=[reads[2],*reads[:2]]
    return {'oneOf':reads if control.get('input_required') else [amendment,addition_only,*reads]}

def packet(state,supplied,binding,provider,representation_level=0):
    from .problem_reconnaissance import planning_projection
    from .problem_prompt_view import selected_delivery
    from .problem_generation import enabled as generation_enabled
    reverse={key:value for value,key in binding['rows'].items()}
    records=[]
    for row in state['goal_agenda']['obligations']:
        item={key:deepcopy(value) for key,value in row.items() if key not in {'id','depends_on'}}
        item['row']=reverse[row['id']]
        if len(item['description'])>1000:
            item['description']={'read':'/problem/goal_agenda/obligations/'+str(len(records))+'/description',
                'characters':len(row['description']),'qualification':'UNREAD_INDEX;READ_BEFORE_CHANGING_MEANING'}
        if 'depends_on' in row:item['depends_on']=[reverse[key] for key in row['depends_on']]
        records.append(item)
    columns=list(dict.fromkeys(key for row in records for key in row))
    defaults={}
    if records and all(row.get('artifact_id')==records[0].get('artifact_id') for row in records) and records[0].get('artifact_id'):
        defaults['artifact_id']=records[0]['artifact_id'];columns.remove('artifact_id')
    previous=supplied.get('previous_assessment') or {}
    value={'goal':state['goal'],'frozen_criteria':deepcopy(state.get('criteria',[])),
        'input_context':planning_projection(state,supplied)['input_context'],
        'source_artifact_id':supplied['plan_review_focus'].get('source_artifact_id'),
        'previous_assessment':{key:deepcopy(previous[key]) for key in ('verdict','assessment') if key in previous},
        'plan':{'columns':columns,'rows':[[row.get(key) for key in columns] for row in records],
                **({'column_defaults':defaults} if defaults else {}),
                'null_cells':'ABSENT_FIELDS;DO_NOT_COPY_NULL_TO_SET'},
        'repair_control':controls(binding)}
    if generation_enabled(state) and provider!='SAAS':
        from .problem_host_protocol import view as host_protocol
        value['host_protocol']=host_protocol(state)
    rejected=feedback(state)
    if rejected:
        field='bound_row_diagnostic' if rejected.get('bound_row_diagnostic') else 'reason'
        reason_read=(rejected['result_read']+'/reason' if rejected.get('result_read') else '/problem/plan_repair_feedback/'+field)
        value['repair_feedback']={'reason':problem_context.window(rejected[field],
            reason_read,1000),
            'rejected_proposal_read':rejected.get('arguments_read','/problem/plan_repair_feedback'),
            'qualification':'REJECTED_DATA;CORRECT_THE_CONTRACT_ERROR;NOT_A_NEW_PLAN_ASSESSMENT'}
    if state.get('delivery_mode')=='SOURCE_CHANGE':
        value['required_result']='SOURCE_CHANGES needs IMPLEMENTATION with nonempty paths. Owner unknown: read/source_read/source_search BEFORE amending. SOURCE is input, not the requested result.'
    if provider=='SAAS':
        # Factor the shared field type once. Repeating it for changes and
        # additions consumed the real transport before any repair was sent.
        value['repair_port']=(
            '{reason:string1..1000,changes?:[{row:r-handle,set:partial(fields),unset?:[optional field]}],'
            'additions?:[{row:n-handle,...fields}],supersedes?:[{row:r-handle,replaced_by:[r/n handle]}]};'
            ' arrays<=8; replacements nonempty. fields by kind (no other fields): '
            'ALL:kind,description:string1..1200,depends_on?:[r/n]; '
            'IMPLEMENTATION:artifact_id*,paths?:[file path]; EVIDENCE:artifact_id*,criterion_ids?:[frozen id],check?:{path:string,predicate:{op,value?}}; '
            'SOURCE:target* single file path; CAPABILITY:target* capability name. additions require kind,description and * fields.')
        from .problem_generation import enabled as generation_enabled
        if generation_enabled(state):
            value['repair_port']+=(' SOURCE only reads inputs; IMPLEMENTATION.paths constructs files. '
                'unset only paths,target,depends_on,check,criterion_ids; kind changes remove inapplicable old fields.')
        # These are representation metadata, not operator or source bytes.
        # Existing row handles occur in the table; full addresses and policy
        # remain bound on the call. Never shorten an operator context value.
        value['repair_control']={'new_handles':'n0..n7'}
        context=value['input_context']
        context.pop('qualification',None)  # read retains the explicit input index; literal operator_context survives.
        if context.get('selection')==(context.get('selected_subject') or {}).get('identity'):
            context.pop('selection',None)
        if all(set(row)=={'path'} for row in context.get('source_index',[])):
            context['source_paths']=[row['path'] for row in context.pop('source_index',[])]
    value['input_reads']='read:{pointer:string,offset?:integer>=0,limit?:integer1..10000}; source_read:{path:string,offset?:integer>=0,limit?:integer1..4000}'
    delivery=selected_delivery(state)
    from .problem_generation import enabled as generation_enabled
    if generation_enabled(state):
        if provider=='LOCAL':value['read_options']=problem_context.navigation_choices(state,delivery)
        elif delivery is not None:
            from .problem_prompt_view import indexed_navigation_delivery
            delivery=indexed_navigation_delivery(delivery)
    if delivery is not None:value['latest_tool_result']=delivery
    compact=(provider=='SAAS' and representation_level>=8 and generation_enabled(state))
    if compact:
        # Contract wording and owner navigation metadata are compressible.
        # Keep every complete plan meaning before using the indexed fallback.
        value['repair_port']=COMPACT_REPAIR_PORT
        value['input_reads']='read:{pointer*,offset?,limit?<=10000};source_read:{path*,offset?,limit?<=4000}'
        value['plan']['null_cells']='ABSENT;never set null'
    if provider=='SAAS' and representation_level>=(9 if compact else 8):
        # These are previous model-plan meanings, openly indexed. The full
        # assessment, operator input and explicitly selected read stay literal.
        columns=['row','kind','depends_on']
        if generation_enabled(state):columns.extend(key for key in ('paths','target') if any(key in row for row in records))
        if 'artifact_id' not in defaults:columns.append('artifact_id')
        value['plan']={'columns':columns,'rows':[[row.get(key) for key in columns] for row in records],
            'column_defaults':defaults,'null_cells':'ABSENT_FIELDS;DO_NOT_COPY_NULL_TO_SET',
            'row_meanings_read':'/problem/goal_agenda/obligations','row_index':'rN selects list index N',
            'qualification':('DESCRIPTIONS_INDEXED;PATHS_TARGETS_LITERAL;READ_NEEDED_MEANINGS_BEFORE_AMENDING'
                if generation_enabled(state) else 'MEANINGS_AND_PATHS_INDEXED;READ_NEEDED_ROWS_BEFORE_AMENDING;NOT_MODEL_KNOWLEDGE')}
    if provider=='SAAS' and representation_level>=8:
        context=value['input_context']
        if 'selected_subject' in context:
            context.pop('selected_subject');context['selected_subject_read']='/input_context/subject'
    if provider=='SAAS' and generation_enabled(state):
        from .problem_saas_roles import input_context,assessment_delivery
        value['input_context']=input_context(state,value['input_context'])
        value=assessment_delivery(state,value,'PLAN_REPAIR')
    if binding.get('input_acquisition'):
        value['repair_control']=controls(binding)
        value.pop('repair_port',None)
        value['plan']={'read':'/problem/goal_agenda','qualification':'REJECTED_PLAN_INDEX;ACQUIRE_INPUT_BEFORE_AMENDING'}
        value['acquisition_required']='Repeated rejected plans/amendments on unchanged source. Acquire discriminating actual input before amending. Metadata/plan rereads do not release this gate.'
        value['input_reads']='read:{pointer*,offset?,limit?<=10000};source_read:{path*,start_line?,end_line?,offset?,limit?<=4000};source_search:{path*,needle*,offset?}'
    return value

def _decode(answer):
    if type(answer) is not str or len(answer.encode('utf-8'))>24000:
        raise ValueError('PROBLEM_PLAN_REPAIR_RESPONSE_BUDGET')
    def pairs(items):
        out={}
        for key,value in items:
            if key in out:raise ValueError('PROBLEM_PLAN_REPAIR_DUPLICATE_KEY')
            out[key]=value
        return out
    return json.loads(answer,object_pairs_hook=pairs,
        parse_constant=lambda _:(_ for _ in ()).throw(ValueError('PROBLEM_PLAN_REPAIR_NONFINITE')))

def compile_response(state,call,answer):
    binding=call['plan_revision_contract']
    if bind(state)!=binding:raise ValueError('PROBLEM_PLAN_REPAIR_BASIS_CHANGED')
    if call.get('plan_revision_compilation'):raise ValueError('PROBLEM_PLAN_REPAIR_ALREADY_COMPILED')
    raw_value=_decode(answer);value=raw_value;layout='ROOT'
    from .problem_generation import enabled as generation_enabled
    if (generation_enabled(state) and type(value) is dict and len(value)==1
            and next(iter(value)) in {'repair_port','plan_repair'}
            and type(next(iter(value.values()))) is dict):
        # These are the two exact public carrier labels emitted in real
        # responses. Unwrap one whole envelope, never discard extra fields,
        # invent a reason, coerce types or alter the proposed amendment.
        layout='SINGLE_'+next(iter(value)).upper()+'_ENVELOPE'
        value=next(iter(value.values()))
    branch=(1 if type(value) is dict and 'read' in value else
        2 if type(value) is dict and 'source_read' in value else
        3 if type(value) is dict and 'source_search' in value else 0)
    if binding.get('input_acquisition') and not branch:
        raise ValueError('PROBLEM_PLAN_REPAIR_INPUT_REQUIRED: acquire discriminating source before another amendment')
    selected=schema({k:v for k,v in controls(binding).items() if k!='input_required'})['oneOf'][branch]
    if branch==0:
        # Public validation has no oneOf. Validate the shared carrier, then
        # select and enforce every addition's canonical kind below.
        selected=deepcopy(selected)
        props=deepcopy(agenda.plan_schema()['properties']['obligations']['items']['properties']);props.pop('id')
        props['row']={'type':'string','enum':list(binding['new_rows'])}
        props['depends_on']={'type':'array','maxItems':12,'items':{'type':'string','enum':list(binding['rows'])+list(binding['new_rows'])}}
        selected['properties']['additions']['items']=_object(props,['row','kind','description'])
    validate(value,selected,'plan_repair')
    referenced_replacements=[]
    if branch:
        if 'reason'in value and not value['reason'].strip():raise ValueError('PROBLEM_PLAN_READ_EMPTY_REASON')
        key={1:'read',2:'source_read',3:'source_search'}[branch]
        operation={'capability':{1:'context.read',2:'source.read',3:'source.search'}[branch],
            'arguments':deepcopy(value[key])}
        if branch==1 and generation_enabled(state):
            # Validate address syntax before reserving an actual read. This
            # never translates a file name or invents a missing JSON pointer.
            from .communication_contracts import pointer
            if operation['arguments']['pointer'].startswith('@'):
                from .problem_generation import pointer_reference
                operation['arguments']['pointer']=pointer_reference(operation['arguments']['pointer'],
                    (binding.get('read_context')or{}).get('refs',{}))
            try:pointer({},operation['arguments']['pointer'])
            except ValueError as exc:
                if str(exc).startswith(('MAPPING_JSON_POINTER_REQUIRED','MAPPING_JSON_POINTER_ESCAPE')):
                    raise ValueError('PROBLEM_PLAN_REPAIR_CONTEXT_POINTER: use / context address; files use source_read.path') from None
        if branch in {2,3}:
            from .problem_tools import path
            if (binding.get('read_context')and operation['arguments']['path'].split('/')[0]
                    in {'@delivery','@read_root','@following'}):
                raise ValueError('PROBLEM_PLAN_REPAIR_ALIAS_NOT_FILE: bound aliases are context.read addresses')
            path(operation['arguments']['path'])
            if operation['arguments']['path'].replace('\\','/').casefold()=='tests/fixtures/automatic_context_r16_7_5.html':
                raise ValueError('PROBLEM_EXCLUDED_HISTORICAL_FIXTURE')
    else:
        if not value['reason'].strip():raise ValueError('PROBLEM_PLAN_REPAIR_REASON')
        current={row['id']:row for row in state['goal_agenda']['obligations']}
        references={**binding['rows'],**binding['new_rows']}
        issues=[]
        for edit in value.get('changes',[]):
            row={**deepcopy(current[references[edit['row']]]),**deepcopy(edit['set'])}
            kind=row['kind'];allowed=agenda._row_schema(kind)
            unexpected=sorted(set(edit['set'])-set(allowed['properties']))
            for key in edit.get('unset',[]):row.pop(key,None)
            missing=[key for key in allowed['required'] if key not in row]
            if unexpected or missing:issues.append({'row':edit['row'],'kind':kind,'unexpected':unexpected,'missing':missing})
        for addition in value.get('additions',[]):
            allowed=agenda._row_schema(addition['kind']);expected=(set(allowed['properties'])-{'id'})|{'row'}
            unexpected=sorted(set(addition)-expected)
            missing=[key for key in allowed['required'] if key!='id' and key not in addition]
            if unexpected or missing:issues.append({'row':addition['row'],'kind':addition['kind'],'unexpected':unexpected,'missing':missing})
        if issues:raise ValueError('PROBLEM_PLAN_REPAIR_KIND_FIELDS: '+json.dumps(issues,ensure_ascii=False,separators=(',',':')))
        def lower(row):
            if 'depends_on' in row:
                row['depends_on']=[references[key] for key in row['depends_on']]
            return row
        changes=[];additions=[];used=set()
        for edit in value.get('changes',[]):
            handle=edit['row']
            if handle in used:raise ValueError('PROBLEM_PLAN_REPAIR_DUPLICATE_ROW')
            used.add(handle)
            if not edit['set'] and not edit.get('unset'):raise ValueError('PROBLEM_PLAN_REPAIR_EMPTY_PATCH')
            if set(edit.get('unset',[]))&set(edit['set']):raise ValueError('PROBLEM_PLAN_REPAIR_FIELD_CONFLICT')
            row=deepcopy(current[references[handle]])
            row.update(deepcopy(edit['set']))
            # Selecting a new kind explicitly selects its canonical fields.
            allowed=agenda._row_schema(row['kind'])['properties']
            if set(edit['set'])-set(allowed):raise ValueError('PROBLEM_PLAN_REPAIR_KIND_FIELDS')
            row={key:value for key,value in row.items() if key in allowed}
            for key in edit.get('unset',[]):row.pop(key,None)
            if 'depends_on' in edit['set']:lower(row)
            changes.append(row)
        for addition in value.get('additions',[]):
            handle=addition['row']
            if handle in used:raise ValueError('PROBLEM_PLAN_REPAIR_DUPLICATE_ROW')
            used.add(handle)
            additions.append(lower({'id':references[handle],**{k:deepcopy(v) for k,v in addition.items() if k!='row'}}))
        supersedes=[{'id':references[row['row']], 'replaced_by':[references[key] for key in row['replaced_by']]}
            for row in value.get('supersedes',[])]
        # A named replacement may be an unchanged record in this exact bound
        # plan. Resolve that explicit address to its complete canonical row,
        # just as a field patch above resolves its unchanged fields. The owner
        # still requires explicit records and validates all scopes, criteria,
        # retirement rules and graph edges on the compiled proposal.
        explicit={row['id'] for row in changes+additions}
        retired={row['id'] for row in supersedes}
        for item in supersedes:
            for identifier in item['replaced_by']:
                if identifier in explicit or identifier in retired or identifier not in current:continue
                changes.append(deepcopy(current[identifier]))
                explicit.add(identifier);referenced_replacements.append(identifier)
        if not changes:
            if supersedes or not additions:raise ValueError('PROBLEM_PLAN_REPAIR_EMPTY_PATCH')
            operation={'capability':'goal.plan','arguments':{'obligations':additions}}
        else:
            args={'reason':value['reason'],'obligations':changes}
            if additions:args['additions']=additions
            if supersedes:args['supersedes']=supersedes
            operation={'capability':'goal.revise','arguments':args}
        shadow=deepcopy(state)
        result=(agenda.revise(shadow,operation['arguments']) if operation['capability']=='goal.revise'
            else agenda.plan(shadow,operation['arguments']))
        if result['status']=='PLAN_UNCHANGED':raise ValueError('PROBLEM_PLAN_REPAIR_UNCHANGED')
    return operation,{'policy':POLICY,'binding_digest':binding['binding_digest'],
        'raw_response_digest':digest(raw_value),'proposal_value_digest':digest(value),
        'response_layout':layout,'operation_digest':digest(operation),
        **({'read_inference':value['reason']}if branch and 'reason'in value else{}),
        **({'referenced_replacement_rows':referenced_replacements,
            'reference_expansion':'EXPLICIT_BOUND_ROWS_UNCHANGED;NO_SEMANTIC_FIELDS_INVENTED'} if referenced_replacements else {}),
        'qualification':'MODEL_PLAN_AMENDMENT;OWNER_BOUND_ADDRESSES;NOT_PROOF_OR_EFFECT_AUTHORITY',
        'authority_effect':'NONE'}
