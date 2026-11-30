"""One complete verification intent with indexed automatic owner metadata."""
from copy import deepcopy


def selected_checker(state, identifiers):
    """An exact owner lookup selects documentation, never test evidence."""
    from .problem_kernel import observation_fact_digest,observation_current
    for row in reversed(state.get('observations',[])):
        operation=row['operation'];result=row['result']
        if operation.get('capability')!='verification.discover':continue
        selected=operation.get('arguments',{}).get('id')
        if (selected not in identifiers or row.get('observer')!='deterministic:verification.discover'
                or row.get('epistemic_class') not in {'OBS','ANCH'}):continue
        if (observation_current(state,row) and row.get('fact_digest')==observation_fact_digest(row)
                and result.get('status')=='OBSERVED'
                and [item.get('id') for item in result.get('providers',[])]==[selected]):return selected
    return None


def saas_packet(state,supplied):
    """Repeat checker types once; never shorten selected data or source pages."""
    from .problem_verifiers import configuration_generation_schema
    from .problem_recovery import compact_schema
    value=deepcopy(supplied);focus=value['verification_focus']
    # This is a model display port. The real owner schema and role binding
    # still validate every selected operation and configuration.
    interfaces=value.setdefault('interfaces',{})
    if 'source.check' in value.get('allowed_action_ids',[]):
        interfaces['source.check']='artifact_id,obligation_ids:verification_focus; behavior_provider:row.id; configuration:row.configuration'
        for row in value.get('registered_checkers',[]):
            row['configuration']=compact_schema(configuration_generation_schema(row['id'],
                focus['obligation_ids'],focus['source_paths'],focus.get('baseline_paths')))
    if 'goal.revise' in value.get('allowed_action_ids',[]):
        interfaces['goal.revise']={'reason*':'string','obligations*':'complete replacement rows; preserve IDs and FULL goal; read /problem/goal_agenda/obligations'}
    from .problem_python_verification import POLICY as python_policy,OPS,MAX_CASES,MAX_NUMBER,MAX_STRING
    for row in value.get('registered_checkers',[]):
        if row['id']==python_policy and 'source.check' in value.get('allowed_action_ids',[]):
            row['configuration']={'path*':'bound .py path from verification_focus.source_paths',
                'function*':'identifier[1,80]',
                'cases*':{'count':[1,MAX_CASES],'items':{'id*':'one verification_focus.obligation_ids; may repeat',
                    'args*':'0..8 positional numbers; see predicate.bounds',
                    'path':'optional bound .py; default configuration.path',
                    'function*':'identifier[1,80]; explicit callable in this case path (or default path)',
                    'predicate*':{'op*':OPS,'value*':{'equals':'number | string | boolean | null',
                        'contains':'string','gte':'number','lte':'number','length_equals':'integer[0,'+str(MAX_STRING)+']'},
                        'bounds':{'number_magnitude':MAX_NUMBER,'string_characters':MAX_STRING}}}}}
            # The concise typed port above carries the complete call shape.
            # The full registered owner contract remains discoverable.
            row['contract']='Bounded pure Python samples; all assigned samples must pass. Full contract: verification.discover'
    aliases={name:focus.get(name,[]) for name in ('obligation_ids','source_paths','artifact_ids')}
    def factor(node):
        if type(node) is list:
            for name,items in aliases.items():
                if items and node==items and len(str(node))>80:return 'string enum: verification_focus.'+name
            return [factor(item) for item in node]
        if type(node) is dict:return {key:factor(item) for key,item in node.items()}
        return node
    for row in value.get('registered_checkers',[]):
        if 'configuration' in row:row['configuration']=factor(row['configuration'])
        contract=row.get('contract')
        if type(contract) is dict:
            # These are automatic provider descriptions, not selected reads.
            # Keep every case, predicate, bound and scope; index execution
            # prose and factor exact repeated input paths only.
            if type(contract.get('engine')) is str:
                contract['engine']='UNREAD_OWNER_DETAILS:verification.discover'
            if contract.get('policy')==row['id']:contract.pop('policy')
            for field in ('baseline_paths','source_paths'):
                if focus.get(field) and contract.get('paths')==focus[field]:
                    contract.pop('paths');contract['paths_from']='verification_focus.'+field;break
    rows=value.get('registered_checkers',[])
    # The full UI generation schema repeats every action/property union and
    # path enum. Present the same finite port once, keeping the actual owner
    # schema as the admission validator. This is automatic type metadata,
    # never a selected literal source/read or an invented observation.
    from .problem_ui_verification import POLICY as ui_policy, STUDIO_PATHS, PROPERTIES, OPS, KEYS
    from . import development_cad_verification as cad
    for row in rows:
        if row['id']!=ui_policy:continue
        paths=focus.get('source_paths',[])
        surfaces=[]
        if any(p.lower().endswith(('.html','.htm')) for p in paths):surfaces.append('HTML')
        if set(cad.PATHS)<=set(paths):surfaces.append('CAD_CONTROLS')
        if STUDIO_PATHS[0] in paths:surfaces.append('STUDIO_COMMUNICATION')
        selector='type:selector'
        action_fields={'click':{'selector*':selector},'drag':{'selector*':selector,'dx*':'number -2000..2000','dy*':'number -2000..2000'},
            'key':{'selector*':selector,'key*':list(KEYS)},'input':{'selector*':selector,'value*':'string <=1000'},'wait':{'ms*':'integer 0..500'}}
        numeric=[op for op in OPS if op not in {'contains','not_contains'}]
        assertions=[]
        for properties,kind,ops,named in [(['visible'],'boolean',['equals','not_equals'],False),
                (['count','rect.x','rect.y','rect.width','rect.height'],'number',numeric,False),
                (['text','value'],'text',['equals','not_equals','contains','not_contains'],False),
                (['style','attribute'],'text',['equals','not_equals','contains','not_contains'],True)]:
            item={'id*':'type:assertion_id','selector*':selector,'property*':properties,
                'op*':ops,'value*':{kind+'*':'string <=1000' if kind=='text' else kind}}
            if named:item['name*']='actual CSS property/attribute [A-Za-z][A-Za-z0-9_-]{0,79}'
            assertions.append(item)
        row['configuration']={
            'types':{'selector':'CSS selector <=200 chars','assertion_id':'[A-Za-z0-9_-]{1,60}; unique/case'},
            'surface*':{'kind*':surfaces,'ready_selector?':selector,
                **({'HTML_only':'entry*=bound .html path; assets*=1..16 bound source_paths'}if 'HTML'in surfaces else {}),
                **({'STUDIO_COMMUNICATION':'Fixed host; click #communication-devices-button. Real module, read-only empty catalog; pinned CSS if present. No backend proof.'}if 'STUDIO_COMMUNICATION'in surfaces else {}),
                **({'CAD_CONTROLS':'Fixed host; no entry/assets fields.'}if 'CAD_CONTROLS'in surfaces else {})},
            'viewport*':{'width*':'integer 320..1920','height*':'integer 200..1200'},
            'cases*':{'count':[1,8],'items':{'id*':list(focus['obligation_ids']),
                'actions*':{'count':[0,8],'items':{'oneOf':[{'action*':[kind],**fields} for kind,fields in action_fields.items()]}},
                'assertions*':{'count':[1,8],'items':{'oneOf':assertions}}}},
            'limits':'total actions/assertions<=32; total wait<=1000ms; number magnitude<=10000000; distinct case.id',
            'semantics':'text=textContent, value=element.value, attribute=getAttribute(name), style=computed CSS, count=matched elements, visible=one element; rect/delta=native geometry; ratio requires original assets.',
            'full_contract_read':'verification.discover(id); registered owner validates configuration'}
        row['contract']='SCOPED_DOM_OBSERVATION;PRIVATE_BROWSER;NO_PROJECT_BACKEND_OR_WHOLE_GOAL_PROOF'
    identifiers=[row['id'] for row in rows]
    chosen=identifiers[0] if len(identifiers)==1 else selected_checker(state,identifiers)
    if rows:
        # Provider choice is a model read operation. The full catalog stays
        # with its owner; unrelated schemas need not crowd every design call.
        value['interfaces']['verification.discover']={'id*':identifiers}
        indexed=[]
        from .problem_ui_verification import POLICY as ui_policy
        for row in rows:
            if row['id']!=chosen:
                indexed.append({'id':row['id'],'delivery':'UNREAD;verification.discover(id)'})
                continue
            # Configuration types do not describe the meaning of optional
            # fields. Keep the registered owner's exact field semantics even
            # when its larger implementation description is indexed below.
            contract=row.get('contract')
            if type(contract) is dict and type(contract.get('test_data')) is dict:
                row['configuration_semantics']=deepcopy(contract['test_data'])
            if len(rows)>1:
                row['contract']='UNREAD_OWNER_DETAILS;verification.discover(id)'
            indexed.append(row)
        value['registered_checkers']=indexed
        if chosen is None:
            value['checker_selection_required']=True
            value['allowed_action_ids']=[name for name in value.get('allowed_action_ids',[]) if name!='source.check']
            interfaces.pop('source.check',None)
            value.pop('registered_checker_property_semantics',None)
        elif chosen!=ui_policy:
            value.pop('registered_checker_property_semantics',None)
        elif len(rows)>1 and 'registered_checker_property_semantics' in value:
            value['registered_checker_property_semantics']={ui_policy:
                'UNREAD_OWNER_DETAILS;verification.discover(id)'}
    for asset in value.get('bound_source_assets',[]):
        # verification_packet has already factored the exact whole-file
        # recipe into delivery. Its missing `read` is not missing identity.
        whole_file_index=(set(asset)=={'path','delivery'} and
            asset['delivery']=='INDEX_ONLY;source.read(path,artifact_id)')
        whole_file_read=(value.get('artifact_id') and asset.get('read')=={'capability':'source.read',
            'arguments':{'path':asset.get('path'),'artifact_id':value['artifact_id']}})
        if len(rows)>1 and (whole_file_index or whole_file_read and
                (asset.get('complete') is False or asset.get('delivery','').startswith('INDEX_ONLY'))):
            for key in ('content','sha256','characters'):asset.pop(key,None)
            asset.pop('read',None)
            asset['delivery']='UNREAD;source.read(path,artifact_id)'
    assets=value.get('bound_source_assets',[])
    if len(rows)>1 and assets and all(row.get('delivery')=='UNREAD;source.read(path,artifact_id)' for row in assets):
        value['bound_source_assets']={'paths':[row['path'] for row in assets],
            'delivery':'UNREAD;source.read(path,artifact_id)'}
        if value['bound_source_assets']['paths']==focus['source_paths']:
            value['bound_source_assets'].pop('paths')
            value['bound_source_assets']['paths_from']='verification_focus.source_paths'
    context=value.get('input_context')
    if len(rows)>1 and type(context) is dict:
        if 'source_index' in context:
            context.pop('source_index');context['source_index_read']='/input_context/source_index'
        context.pop('context_digest',None);context.pop('qualification',None)
    if 'context.read' in interfaces:
        interfaces['context.read']='pointer*;offset>=0;limit=chars/items/fields 1..4000;keys=boolean'
    if 'source.read' in interfaces:
        interfaces['source.read']='path*;artifact_id?=current draft;start_line,end_line>=1;offset>=0;limit*=1..1500'
    if 'source.search' in interfaces:
        interfaces['source.search']='path*:string[1,1000];needle*:string[1,200];artifact_id?:string[1,100];offset?:integer[0,10000000]'
    if 'problem.defer' in interfaces:
        interfaces['problem.defer']='reason*:string[1,1500];missing*:object(additionalProperties=true)'
    # These fields are generated catalogs/history, not operator requirements
    # or selected read payloads. Exact records remain at their owner pointers.
    for key in ('operation_subjects','execution_semantics','operation_preconditions','interface_lookup',
            'recent_observations','repair_frame','source_directory_choices','known_source_paths',
            'contract_projection','read_delivery_policy','candidate','candidate_digest',
            'capability_registration','decision_port','finish_artifact_ids','latest_observation','budget_remaining'):
        value.pop(key,None)
    for asset in assets:
        if asset.get('complete') is True:
            # Owner-generated identity repeats the call/candidate binding.
            # Literal postimage bytes and their paths stay complete.
            for key in ('sha256','characters','read'):asset.pop(key,None)
    latest=value.get('latest_observation')
    if latest and latest.get('read'):
        value['latest_observation']={'read':latest['read'],'delivery':'UNREAD_AUTOMATIC_OWNER_RECORD'}
    # This view is also used directly by registered-owner clients. Apply
    # the same lossless scope equality as verification_packet when that
    # earlier layer was not part of their route. Configuration ports above
    # were generated from the complete original scope.
    from .store import canonical
    paths=focus.get('source_paths')
    if (type(paths)is list and all(type(path)is str for path in paths)
            and canonical(paths)==canonical(focus.get('baseline_paths'))and len(canonical(paths))>80):
        focus.pop('baseline_paths');focus['baseline_paths_same_as_source_paths']=True
    value['verification_projection']='OWNER_METADATA_INDEXED;NO_AUTHORITY'
    return value


SAAS_INSTRUCTION=('JSON {focus,reason,operation:{capability,arguments,role}}. FULL goal; real samples for one obligation. '
    'Select verification.discover.id; read missing input. Keep failures; no authority.')
