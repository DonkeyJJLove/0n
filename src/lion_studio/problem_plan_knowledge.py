"""Literal plan-input acquisition for the existing knowledge ledger.

This module owns no state, scheduler, evidence or completion. Indexed addresses,
field names and actual values are separate units. The same value reached through
a parent, leaf, alias or another window cannot buy repeated acquisition.
"""
from .store import canonical,digest

POLICY='BOUND_PLAN_LITERAL_ACQUISITION_V1'
ROOT='/problem/goal_agenda'


def deliveries(state,operation,result):
    """Return verified ledger deltas, or None for legacy/other context reads."""
    if operation.get('capability')!='context.read':return None
    from .problem_generation import enabled
    from .problem_agenda import POLICY as AGENDA_POLICY,_binding,plan_schema
    from .communication_contracts import validate,pointer
    from .problem_context import canonical_arguments,read,_parts,child
    agenda=state.get('goal_agenda')
    if (not enabled(state)or state.get('acceptance_policy')!=AGENDA_POLICY
            or type(agenda)is not dict or agenda.get('policy')!=AGENDA_POLICY):return None
    try:
        args=canonical_arguments(state,operation['arguments']);reference=args['pointer']
        if reference!=ROOT and not reference.startswith(ROOT+'/'):return None
        if (agenda.get('plan_digest')!=digest({k:v for k,v in agenda.items()if k not in{'plan_digest','behavior_bindings'}})
                or any(agenda.get(k)!=v for k,v in _binding(state).items())):return None
        validate({'obligations':agenda['obligations']},plan_schema(),'plan_input')
        if canonical(read(state,args))!=canonical(result):return None
    except (ValueError,TypeError,KeyError,IndexError):return None
    rows=agenda['obligations'];ids={row['id']:i for i,row in enumerate(rows)}
    if len(ids)!=len(rows):return None
    bases=[]
    for row in rows:
        meaning={k:v for k,v in row.items()if k not in{'id','depends_on'}}
        for key in ('paths','criterion_ids'):
            if key in meaning:meaning[key]=sorted(meaning[key])
        bases.append(digest(meaning))
    if any(dep not in ids for row in rows for dep in row.get('depends_on',[])):return None
    meanings=[digest([base,sorted(bases[ids[dep]]for dep in row.get('depends_on',[]))])for row,base in zip(rows,bases)]
    binding=digest([state.get('source_root_binding'),_binding(state)])
    deltas=[]
    def identity(ref):
        parts=_parts(ref)
        if parts[:3]!=['problem','goal_agenda','obligations']:return None
        if len(parts)==3:return ['COLLECTION']
        try:index=int(parts[3])
        except ValueError:return None
        if not 0<=index<len(rows):return None
        return ['ROW',meanings[index],*parts[4:]]
    def emit(ref,kind,units,suffix=''):
        address=identity(ref)
        if address is None:return
        key=digest([POLICY,binding,address,suffix])
        deltas.append((key,ref,kind,units))
    def address(ref):
        token=identity(ref)
        if token is not None:
            key=digest([POLICY,binding,'ADDRESSES'])
            deltas.append((key,ref,'FIELDS',[digest(token)]))
    def walk(value,ref,offset=0,projected=False):
        token=identity(ref)
        if token is None:
            if ref==ROOT and type(value)is dict and 'obligations'in value:
                walk(value['obligations'],ROOT+'/obligations')
            return
        address(ref)
        if projected and type(value)is dict and value.get('projection')=='WINDOW_OF_RETAINED_VALUE':
            if 'text'in value:walk(value['text'],ref,value['offset'])
            elif 'items'in value:
                for index,item in enumerate(value['items'],value['offset']):
                    target=child(ref,index);address(target)
                    if not(type(item)is dict and set(item)=={'read','type'}and item['read']==target):walk(item,target)
            elif 'fields'in value:
                for key,item in value['fields'].items():
                    emit(ref,'FIELDS',[key],'FIELD_NAMES')
                    target=child(ref,key);address(target)
                    if 'value'in item:walk(item['value'],target)
            return
        if type(value)is dict:
            emit(ref,'FIELDS',list(value),'FIELD_NAMES')
            for key,item in value.items():walk(item,child(ref,key))
        elif type(value)is list:
            for index,item in enumerate(value,offset):walk(item,child(ref,index))
            if not value:emit(ref,'VALUE',digest([]),'LITERAL')
        elif type(value)is str:
            # Generated row handles are addresses, not fresh semantic input
            # when a model merely renumbers an otherwise identical plan.
            if token[-1]=='id':emit(ref,'VALUE','ID_ADDRESS','LITERAL')
            else:emit(ref,'RANGE',[offset,offset+len(value)],'TEXT')
        else:emit(ref,'VALUE',digest(value),'LITERAL')
    value=result['value']
    if result.get('read_mode')=='KEYS':
        emit(reference,'FIELDS',[item['key']for item in value],'FIELD_NAMES')
    else:walk(value,reference,(result.get('cursor')or{}).get('offset',0),result.get('status')=='INDEXED')
    # A root metadata read is useful once, but does not consume its children.
    if reference==ROOT:
        key=digest(['OPERATIONAL_METADATA',ROOT]);deltas.insert(0,(key,ROOT,'VALUE',key))
    return {'policy':POLICY,'reference':reference,'identity':digest([POLICY,binding]),
        'plan_digest':agenda['plan_digest'],'deltas':deltas}
