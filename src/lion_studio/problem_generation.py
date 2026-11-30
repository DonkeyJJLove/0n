"""One projection of the existing owner's code-work frontier.

No scheduler, retries, model invocation, source writes or authority live here.
Source availability is distinct from a delivered patch and observed behavior.
Only newly admitted programs opt into this projection; old history is intact.
"""
from copy import deepcopy
import ast
import re

from .store import digest

POLICY='GENERATION_WORK_FRONTIER_V1'
UNRESOLVED={'UNKNOWN','BLOCKED','FAIL','READY_TO_IMPLEMENT','NEEDS_INPUT','NEEDS_REPAIR','NEEDS_ASSESSMENT'}
REFERENCE_POLICY='BOUND_WORK_REFERENCES_V1'
REFERENCE_INSTRUCTION="JSON per decision_port; FULL goal/criteria. @IDs/pointers: copy them literally; code/paths literal. Worker edits distinct work_focus.work.paths; companions via read-only context_refs. Other work:@plan. Worker already has full goal/work: task=one small change; refs=needed source/opinion subpointers, not @plan. Actual coordinates; hints are excerpts. Use admitted provider; rotation optional. work_attempt gives observed location; zero-send is not execution. Indexes UNREAD; proposals no proof/authority."


def enabled(state):
    return state.get('coordination_policy')==POLICY


def work_reference_binding(state):
    """Opaque addresses stay owner-bound; semantic data is not shortened."""
    selected=focus(state)
    work=(selected or {}).get('work')
    if not enabled(state) or not work or work.get('kind')!='IMPLEMENTATION':return None
    from .problem_context import child
    from .problem_reconnaissance import latest_delivery
    key=work['artifact_id'];last=attempt(state,work)
    index=next(i for i,row in enumerate(state['goal_agenda']['obligations']) if row['id']==work['id'])
    refs={'@work':work['id'],'@artifact':key,'@dependencies':'/problem/goal_agenda/obligations/'+str(index)+'/depends_on',
        '@workspace':'/problem/source_workspace','@plan':'/problem/goal_agenda/obligations',
        '@ranges':'/problem/recovery/pinned_ranges'}
    from .problem_worker_handoff import references
    refs['@handoff']=child('/problem/worker_handoff',work['id'])
    for index,unit in enumerate(references(state,work)):refs['@reference'+str(index)]=unit['context_ref']
    from .problem_coordination_feedback import action_feedback
    failure=action_feedback(state,work)
    if failure:
        refs['@action_result']=failure['result_read']
        refs['@action_arguments']=failure['arguments_read']
    delivery=latest_delivery(state)
    if delivery:
        refs['@delivery']=delivery['read']
        result=delivery.get('result',{})
        if delivery.get('capability')=='context.read':
            root=result.get('root_ref')
            if type(root)is str and root.startswith('/'):refs['@read_root']=root
            from .problem_saas_context import _following_search_read
            following=_following_search_read(state,delivery)
            if following:refs['@following']=following['pointer']
        from .problem_knowledge import current_source
        if (delivery.get('capability')=='source.read' and result.get('status')=='OBSERVED'
                and type(result.get('content')) is str and current_source(state,result)):
            refs['@source_context']=delivery['read']+'/content'
            if result.get('source_navigation'):refs['@source_navigation']=delivery['read']+'/source_navigation'
    from .problem_worker import delivery_context_options
    for index,item in enumerate(delivery_context_options(state,work['id'])):
        refs['@need_context'+str(index)]=item['context_ref']
    if last:
        refs['@last_worker']=child('/observations',last['id'])+'/result'
        if (state.get('source_workflow') or {}).get('work_assessments',{}).get(last['id']):
            refs['@work_review']=child('/problem/source_workspace/work_assessments',last['id'])
    observed=next((row for row in reversed(state.get('observations',[]))
        if row['operation']['capability']=='source.check' and row['result'].get('artifact_id')==key),None)
    if observed:
        check=child('/observations',observed['id'])+'/result'
        refs['@candidate_check']=check
        behavior=observed['result'].get('behavior') or {}
        if observed['result'].get('status')=='FAIL':
            if 'findings' in behavior:refs['@check_findings']=check+'/behavior/findings'
            if type(behavior.get('surface_observation')) is dict:
                refs['@check_surface']=check+'/behavior/surface_observation'
            failed=[index for index,row in enumerate(behavior.get('cases',[])) if row.get('status')=='FAIL']
            for ordinal,index in enumerate(failed[:4]):refs['@check_case'+str(ordinal)]=check+'/behavior/cases/'+str(index)
    return {'policy':REFERENCE_POLICY,'problem_id':state['id'],
        'source_root_binding':state.get('source_root_binding'),'request_digest':state.get('request_digest'),
        'work_id':work['id'],'work_digest':digest(work),'plan_digest':state['goal_agenda']['plan_digest'],
        'goal_digest':digest(state['goal']),'criteria_digest':digest(state['criteria']),
        'context_digest':state['context_digest'],'source_pins_digest':digest(state['source_pins']),
        'candidate_digest':digest(state.get('artifacts',{}).get(key)),'refs':refs,'authority_effect':'NONE'}


def reference_source_selections(value):
    """A focused editable-source port must not advertise sibling write scope.

    Other work remains in the retained plan and the normal owner API. A
    companion's literal source can enter through read-only context_refs.
    No source bytes, operator meaning or existing obligation are changed.
    """
    paths=set(value['work_focus']['work']['paths'])
    return [deepcopy(row) for row in value.get('source_selections',[]) if row['path'] in paths]


def reference_worker_port(limit,source_context=False,providers=None):
    context='read-only pointers[]'+(';@source_context=last read content' if source_context else '')
    return ('artifact_id*=@artifact;obligation_id*=@work;provider*='+'|'.join(providers or ['LOCAL','SAAS'])+';task*;sources*=1..'
        +str(limit)+' source_selections;one per path;completion=CONTINUE|REVIEW;context_refs='+context)


def reference_packet(state, value):
    """Replace only generated addresses, retaining full intent and selected text.

    The exact map is in the owner's call record, pinned by its digest in LPCL.
    It is a reference index, not evidence that the indexed value was read.
    """
    bound=work_reference_binding(state)
    if not bound or (value.get('work_focus') or {}).get('work',{}).get('id')!=bound['work_id']:return deepcopy(value)
    result=deepcopy(value);refs=bound['refs']
    if 'source_selections' in result:
        choices=result['source_selections']
        hints={digest(choices[row['selection_index']]):row for row in result.get('source_selection_hints',[])
            if 0<=row['selection_index']<len(choices)}
        result['source_selections']=reference_source_selections(result)
        if 'source_selection_hints' in result:
            result['source_selection_hints']=[{**deepcopy(hints[digest(choice)]),'selection_index':i}
                for i,choice in enumerate(result['source_selections']) if digest(choice) in hints]
    if 'input_delivery' in result:
        from .problem_worker import delivery_paths,delivery_context_options
        focus_id=value['work_focus']['work']['id']
        result['input_delivery']['paths']=delivery_paths(state,focus_id)
        result['input_delivery']['read_only_contexts']=delivery_context_options(state,focus_id)
        if not result['input_delivery']['paths'] and not result['input_delivery']['read_only_contexts']:
            result.pop('input_delivery')
    for index,item in enumerate(result.get('input_delivery',{}).get('read_only_contexts',[])):
        token='@need_context'+str(index)
        if token in refs and item.get('context_ref')==refs[token]:item['context_ref']=token
    def replace(node,field,token):
        if type(node) is dict and token in refs and node.get(field)==refs[token]:node[field]=token
    work=result['work_focus']['work']
    replace(work,'id','@work');replace(work,'artifact_id','@artifact')
    if 'depends_on' in work:
        work['depends_on']={'read':'@dependencies','count':len(work['depends_on']),'delivery':'UNREAD_OWNER_LINKS'}
    for node,field,token in (
            (result.get('source_workspace'),'artifact_id','@artifact'),
            (result.get('source_workspace'),'read','@workspace'),
            (result,'other_work_read','@plan'),
            (result.get('latest_tool_result'),'read','@delivery'),
            ((result.get('latest_tool_result')or{}).get('following_read'),'pointer','@following'),
            (result.get('work_attempt'),'read','@last_worker'),
            (result.get('action_feedback'),'result_read','@action_result'),
            (result.get('action_feedback'),'arguments_read','@action_arguments'),
            (result.get('candidate_observation'),'read','@candidate_check'),
            (result.get('candidate_observation'),'findings_read','@check_findings'),
            (result.get('candidate_observation'),'surface_read','@check_surface'),
            (result['work_focus'].get('work_assessment'),'read','@work_review'),
            (result['work_focus'].get('work_assessment'),'failure_read','@work_review')):
        replace(node,field,token)
    for ordinal,row in enumerate(result.get('candidate_observation',{}).get('failed_case_index',[])):
        replace(row,'read','@check_case'+str(ordinal))
    interfaces=result.get('interfaces',{})
    revision=interfaces.get('goal.revise')
    if type(revision) is dict and 'obligations*' in revision:
        revision['obligations*']=revision['obligations*'].replace('/problem/goal_agenda/obligations','@plan')
    for name in ('source.worker','source.read','source.search'):
        replace(interfaces.get(name),'artifact_id' if name!='source.worker' else 'artifact_id*','@artifact')
    # These are concise renderings of the same APIs, not new argument names.
    if 'source.worker' in interfaces:
        from .problem_worker import WINDOW_ENCODING
        limit=interfaces['source.worker']['sources*']['maxItems']
        providers=interfaces['source.worker'].get('provider*',['LOCAL','SAAS'])
        interfaces['source.worker']=reference_worker_port(limit,'@source_context' in refs,providers)
        result['source_selection_encoding']=WINDOW_ENCODING
        if '@handoff' in refs:result['worker_inputs_read']='@handoff'
    if 'source.read' in interfaces:
        draft=';artifact_id=@artifact' if result.get('source_workspace',{}).get('draft_exists') else ''
        interfaces['source.read']='path*;limit*=1..10000;start_line,end_line>=1;offset>=0 RELATIVE_TO_SELECTED_LINES;copy search matches[].read unchanged'+draft
    if 'source.search' in interfaces:
        draft=';artifact_id=@artifact' if result.get('source_workspace',{}).get('draft_exists') else ''
        interfaces['source.search']='path*;needle*=literal;offset>=0'+draft
    if 'context.read' in interfaces:interfaces['context.read']='pointer*;offset>=0;limit=text chars|array items|object fields;keys=bool'
    if 'capability.discover' in interfaces:interfaces['capability.discover']='id?'
    if result.get('decision_port'):
        port=result['decision_port']
        result['decision_port']={'focus*':deepcopy(port['focus*']),'reason*':port['reason*'],
            'operation*':'{capability:allowed_action_id,arguments:interface fields,role:string[1,100]}'}
    result['reference_policy']=REFERENCE_POLICY
    result['reference_binding_digest']=digest(bound)
    return result


def pointer_reference(value, refs):
    """Compile a typed owner pointer, including an explicit JSON child suffix.

    A suffix never becomes a filesystem path or an identifier. The ordinary
    context owner validates the resulting JSON pointer and selected window.
    """
    if type(value) is not str or not value.startswith('@'):return value
    token,separator,suffix=value.partition('/')
    if token not in refs:raise ValueError('PROBLEM_BOUND_WORK_REFERENCE_UNKNOWN: '+token)
    root=refs[token]
    if separator:
        if type(root) is not str or not root.startswith('/'):
            raise ValueError('PROBLEM_BOUND_POINTER_REQUIRED: '+token)
        return root+'/'+suffix
    return root


def lower_references(state, call, brief):
    """Resolve exact typed identifiers only, never code, prose or substrings."""
    bound=call.get('operation_reference_binding')
    if not bound:return deepcopy(brief),None
    from .problem_construction_context import POLICY as construction_policy,lower as lower_construction
    if bound.get('policy')==construction_policy:return lower_construction(state,call,brief)
    from .cognitive_prompt import prompt_data
    data=prompt_data(call['prompt'])
    if (bound.get('policy')!=REFERENCE_POLICY or bound!=work_reference_binding(state)
            or data.get('reference_policy')!=REFERENCE_POLICY or data.get('reference_binding_digest')!=digest(bound)):
        raise ValueError('PROBLEM_BOUND_WORK_REFERENCE_SCOPE_CHANGED')
    refs=bound['refs'];result=deepcopy(brief);operation=result['operation'];args=operation['arguments']
    def resolve(value):
        if type(value) is str and value.startswith('@'):
            if value not in refs:raise ValueError('PROBLEM_BOUND_WORK_REFERENCE_UNKNOWN: '+value)
            return refs[value]
        return value
    def pointer(value):
        from .problem_worker import TABLE_ENCODING
        # Old archived carriers admitted exact tokens only. Child pointers
        # are an explicit opt-in of the new bound table/navigation carrier.
        return pointer_reference(value,refs)if data.get('source_selection_encoding')==TABLE_ENCODING else resolve(value)
    capability=operation['capability']
    if capability in {'source.worker','source.read','source.search','source.check','problem.finish'}:
        for field in ('artifact_id','obligation_id'):
            if field in args:args[field]=resolve(args[field])
    if capability=='context.read' and 'pointer' in args:args['pointer']=pointer(args['pointer'])
    if capability=='source.worker' and 'context_refs' in args:
        args['context_refs']=[pointer(value) for value in args['context_refs']]
    window_receipt=None
    if capability=='source.worker' and 'sources' in args:
        from .problem_worker import WINDOW_ENCODING,TABLE_ENCODING,lower_source_windows,lower_source_choices
        if data.get('source_selection_encoding')==WINDOW_ENCODING:
            args['sources'],window_receipt=lower_source_windows(args['sources'])
        elif data.get('source_selection_encoding')==TABLE_ENCODING:
            work=focus(state)['work']
            if args.get('artifact_id')!=work['artifact_id'] or args.get('obligation_id')!=work['id']:
                raise ValueError('PROBLEM_WORKER_TABLE_WORK_MISMATCH')
            args['sources'],window_receipt=lower_source_choices(args['sources'],data.get('coordinate_table'),
                source_selections(state,work['artifact_id'],work['paths']))
    if capability in {'goal.plan','goal.revise'}:
        for row in [*args.get('obligations',[]),*args.get('additions',[])]:
            for field in ('id','artifact_id'):
                if field in row:row[field]=resolve(row[field])
            if 'depends_on' in row:row['depends_on']=[resolve(value) for value in row['depends_on']]
    return result,{'policy':REFERENCE_POLICY,'binding_digest':digest(bound),
        'raw_decision_digest':digest(brief),'canonical_decision_digest':digest(result),
        **({'source_window_compilation':window_receipt} if window_receipt else {}),
        'authority_effect':'NONE','qualification':(
            'EXACT_BOUND_REFERENCES_AND_EXPLICIT_COORDINATES_ONLY;NO_OPERATION_EXECUTED' if window_receipt
            else 'EXACT_BOUND_REFERENCE_RESOLUTION_ONLY;NO_OPERATION_EXECUTED')}


def source_batch_limit(state, default=4):
    """Remember an observed duplicate batch for both model projections."""
    if enabled(state) and any(row['operation']['capability']=='source.worker'
            and row.get('observer','').startswith('deterministic:')
            and str(row['result'].get('reason','')).startswith('PROBLEM_WORKER_DUPLICATE_PATH')
            for row in state.get('observations',[])):
        from .problem_worker import delivery_paths
        if any(delivery_paths(state,work['id'])
                for work in (state.get('goal_agenda') or {}).get('obligations',[])
                if work['kind']=='IMPLEMENTATION' and work.get('paths')):
            # A previous duplicate does not make a later, explicitly reported
            # delivery with its companion context impossible. The cap stays unchanged.
            return default
        return 1
    return default


def source_selections(state, artifact_id, paths):
    """Expose the same bounded owner input choices to the SaaS coordinator.

    These are capture affordances, not pins or read coverage. Large known
    files have only current returned windows; missing planned destinations
    can be captured as new files. The source owner still validates every use.
    """
    from . import problem_worker,problem_recovery,problem_agenda,problem_reconnaissance
    frame=problem_recovery.frame(state);selected=set(paths)
    inventory={row['path']:deepcopy(row) for row in frame['source_inventory'] if row['path'] in selected}
    for row in state.get('context',{}).get('source_index',[]):
        if row.get('path') in selected and row['path'] not in inventory and type(row.get('bytes')) is int:
            inventory[row['path']]={'path':row['path'],'file_characters_upper_bound':row['bytes']}
    for row in problem_worker.discovered_inventory(state):
        if row['path'] in selected and row['path'] not in inventory:inventory[row['path']]=row
    draft=state.get('artifacts',{}).get(artifact_id,{})
    for row in draft.get('value',{}).get('changes',[]) if draft.get('kind')=='SOURCE_CHANGES' else []:
        if row['path'] in selected:inventory[row['path']]={'path':row['path'],'file_characters':len(row['content'])}
    working={'source_destination_paths':sorted(selected),'known_source_paths':[
        path for path in problem_agenda.known_source_paths(state) if path in selected],
        'read_delivery_policy':problem_reconnaissance.POLICY,
        'worker_source_inventory':list(inventory.values()),'repair_frame':{'pinned_ranges':[
            row for row in frame['pinned_ranges'] if row['selection']['path'] in selected]}}
    result=[]
    for branch in problem_worker.selection_grammar(working)['oneOf']:
        properties=branch['properties']
        if 'selection' in properties:
            result.extend({'path':path,'selection':'CURRENT_FILE'} for path in properties['path']['enum'])
        else:result.append({key:value['enum'][0] for key,value in properties.items()})
    from .problem_worker_repair import choices as repair_choices
    for work in (state.get('goal_agenda') or {}).get('obligations',[]):
        if work.get('kind')!='IMPLEMENTATION' or work.get('artifact_id')!=artifact_id:continue
        for choice in repair_choices(state,work):
            if choice['path'] in selected and choice not in result:result.insert(0,choice)
    return result


def _selected_text_sources(state):
    from pathlib import PurePosixPath
    from .source_workspace import EXTENSIONS
    return {row['path'] for row in state.get('context',{}).get('source_index',[])
        if type(row) is dict and type(row.get('path')) is str
        and (PurePosixPath(row['path']).suffix.casefold() in EXTENSIONS
             or PurePosixPath(row['path']).name in {'LICENSE','Dockerfile','Makefile'})
        and row['path'].replace('\\','/').casefold()!='tests/fixtures/automatic_context_r16_7_5.html'}


def source_inspection_required(state):
    """Selected text needs a current literal acquisition before planning.

    This intake prerequisite neither proves the goal nor requires scanning
    every file. A directory listing or hash is not an observation of code.
    Empty/new/data-only subjects can still be planned directly.
    """
    if not enabled(state):return False
    selected=_selected_text_sources(state)
    if not selected:return False
    from .problem_knowledge import current_source
    missing=set()
    for row in state.get('observations',[]):
        result=row['result']
        if (row['operation']['capability'] in {'source.read','source.search'}
                and row.get('observer','').startswith('deterministic:')
                and row.get('epistemic_class') in {'OBS','ANCH'} and result.get('path') in selected
                and result.get('status')=='MISSING_INPUT' and not result.get('candidate_reads')):
            missing.add(result['path'])
        if (row['operation']['capability'] in {'source.read','source.search'}
                and row.get('observer','').startswith('deterministic:')
                and row.get('epistemic_class') in {'OBS','ANCH'}
                and result.get('status')=='OBSERVED' and result.get('path') in selected
                and current_source(state,result)
                and (type(result.get('content')) is str
                     or any(type(hit.get('content')) is str for hit in result.get('matches',[])))):
            return False
    return not selected<=missing


def source_acquisition_unattempted(state):
    """An unread selected input is not an observed acquisition boundary.

    This is only the first intake role's stop gate. An actual failed read or
    a no-match search restores the ordinary recovery/deferral choice, without
    satisfying source inspection, planning, proof or execution authority.
    """
    if not source_inspection_required(state):return False
    selected=_selected_text_sources(state)
    for row in state.get('observations',[]):
        operation=row.get('operation',{});result=row.get('result',{})
        name=operation.get('capability');path=operation.get('arguments',{}).get('path')
        if (name not in {'source.read','source.search'} or path not in selected
                or not row.get('observer','').startswith('deterministic:')
                or row.get('epistemic_class') not in {'OBS','ANCH'}
                or result.get('path',path)!=path):continue
        status=result.get('status')
        if status in {'MISSING_INPUT','STALE_INPUT','INVALID_INPUT','FAILED'}:return False
        if status=='OBSERVED' and (type(result.get('content')) is str
                or name=='source.search' and type(result.get('matches')) is list):return False
    return True


def attempt(state, requirement):
    from .problem_kernel import observation_current,observation_fact_digest
    pin=digest(requirement)
    latest=None
    for observed in reversed(state.get('observations',[])):
        if (state.get('selection_policy')=='BOUND_ARTIFACT_V1' and
                (not observation_current(state,observed)
                 or observed.get('fact_digest')!=observation_fact_digest(observed))):continue
        op=observed['operation'];args=op.get('arguments',{})
        if (op['capability']=='source.worker' and args.get('obligation_id')==requirement['id']
                and args.get('artifact_id')==requirement.get('artifact_id')
                and op.get('work_obligation_digest')==pin
                and observed.get('observer','').startswith('deterministic:')):
            if latest is None:
                latest=observed
                # An exact rejected literal proposal did not change the draft.
                # It does not erase a prior opinion about these SAME bytes.
                if (observed['result'].get('status')!='FAILED'
                        or observed['result'].get('reason')!='PROBLEM_LITERAL_MATCH_NOT_UNIQUE_OR_ABSENT'
                        or (observed['result'].get('binding_diagnostic') or {}).get('qualification')!=
                        'EXACT_CAPTURED_LOCATIONS_ONLY;NO_PATCH_ADOPTED;SELECT_MORE_LITERAL_CONTEXT_OR_A_NARROWER_WINDOW'):
                    return observed
                continue
            review=(state.get('source_workflow') or {}).get('work_assessments',{}).get(observed['id'],{})
            bound=review.get('binding',{})
            if (review.get('approved_for_work_candidate') is True
                    and observed['result'].get('status') in {'PROPOSED','NO_CHANGES_PROPOSED'}
                    and not observed['result'].get('needs')
                    and bound.get('candidate_digest')==digest(state.get('artifacts',{}).get(requirement.get('artifact_id')))
                    and bound.get('work_digest')==pin and bound.get('worker_fact_digest')==observed.get('fact_digest')
                    and bound.get('goal_digest')==digest(state['goal'])
                    and bound.get('criteria_digest')==digest(state['criteria'])
                    and bound.get('source_pins_digest')==digest(state.get('source_pins',{}))):
                return observed
            # A newer changed delivery/need must never be skipped in favor of
            # an old approval, even if a still older hash happens to match.
            if observed['result'].get('status') in {'PROPOSED','NO_CHANGES_PROPOSED'}:break
    return latest


def input_basis(state, requirement, *, requested_paths=None):
    """An unrelated draft edit cannot answer this work's reported input need.

    New literal acquisitions on a declared input/dependency, a changed exact
    source, or an explicit work revision may justify a new model proposal.
    They never prove that the meaning of the need has been satisfied.
    """
    paths=set(requirement.get('paths',[]) if requested_paths is None else requested_paths)
    ids=set(requirement.get('depends_on',[]))
    for row in (state.get('goal_agenda') or {}).get('obligations',[]) if requested_paths is None else []:
        if row['id'] in ids:
            paths.update(row.get('paths',[]))
            if row.get('kind')=='SOURCE' and row.get('target'):paths.add(row['target'])
    artifact=state.get('artifacts',{}).get(requirement.get('artifact_id'),{})
    drafts={row['path']:digest(row['content']) for row in artifact.get('value',{}).get('changes',[])
        if row['path'] in paths}
    roots={key:value for key,value in (state.get('knowledge_ledger') or {}).get('roots',{}).items()
        if value.get('root_ref') in paths}
    return digest({'requirement':requirement,'pins':{p:state.get('source_pins',{}).get(p) for p in sorted(paths)},
        'drafts':drafts,'acquired_inputs':roots})


def enrich(state, requirement, row):
    if not enabled(state) or requirement['kind']!='IMPLEMENTATION' or not requirement.get('paths'):
        return row
    row['availability_status']=row['status']
    found=attempt(state,requirement)
    if found:
        result=found['result']
        status=result.get('status')
        row['last_attempt']={'status':status,'observation_ref':found['id'],
            **{key:deepcopy(result[key]) for key in ('reason','needs','binding_diagnostic','input_budget') if key in result}}
        if status not in {'PROPOSED','NO_CHANGES_PROPOSED'}:
            row['status']='NEEDS_REPAIR'
        elif result.get('needs'):
            # Retain the obstacle even after another source changes. Its
            # input basis is maintained by the existing worker owner.
            from .problem_worker import input_need,recipient_input_need
            from .problem_declared_work import MANUAL
            pending=(recipient_input_need(state,requirement['id'])
                if state.get('work_dispatch_policy')==MANUAL else input_need(state,requirement['id']))
            row['status']='NEEDS_INPUT' if pending else 'READY_TO_IMPLEMENT'
        elif status=='NO_CHANGES_PROPOSED' and not state.get('artifacts',{}).get(requirement['artifact_id']):
            # No candidate exists for a critic to assess. Return the exact
            # empty delivery to its coordinator rather than advertise a
            # review phase that cannot run. Nothing here creates an edit.
            row['status']='NEEDS_REPAIR'
        else:
            from .problem_work_review import assessment,feedback
            review=assessment(state,requirement,found)
            if review is None:row['status']='NEEDS_ASSESSMENT'
            elif not review['approved_for_work_candidate']:
                row['status']='NEEDS_REPAIR'
                row['work_assessment']=feedback(review)
    elif row['status']=='PROPOSED':
        # Shared files do not make shared work: a sibling's patch is not a
        # proposal for this obligation. An explicit no-change worker result
        # can retain existing behavior; final observation is still required.
        row['status']='READY_TO_IMPLEMENT'
    if row['status'] in {'READY_TO_IMPLEMENT','NEEDS_INPUT','NEEDS_REPAIR'}:
        row['next']='Resolve the exact work input/attempt, or revise this model-derived work scope; source availability is not a delivered implementation.'
    return row


def focus(state):
    if not enabled(state) or not state.get('goal_agenda'):return None
    from .problem_agenda import view
    rows=view(state)['obligations']
    # Repair a retained counterexample before starting unrelated work. This
    # selects the question, not a patch or a verdict; the model can explicitly
    # revise its own mistaken work scope using the retained history.
    priorities={'NEEDS_REPAIR':0,'NEEDS_INPUT':1,'NEEDS_ASSESSMENT':2}
    ordered=sorted(rows,key=lambda item:priorities.get(item['status'],3))
    eligible=[row for row in ordered if row['kind']=='IMPLEMENTATION' and row.get('paths')
        and row['status'] in UNRESOLVED and row['status']!='BLOCKED']
    if len(eligible)>1:
        # One stubborn work item must not consume the entire global program
        # while independent declared work never receives its needed input.
        # Yield only the suggested focus after two consecutive attempts of
        # the same exact work. All failures and closure gates remain intact.
        attempts=[];recent=[]
        for item in reversed(state.get('observations',[])):
            op=item['operation'];args=op.get('arguments',{})
            if (op['capability']=='source.worker' and item.get('observer','').startswith('deterministic:')
                    and args.get('obligation_id')):
                attempts.append((args['obligation_id'],op.get('work_obligation_digest')))
                recent.append(item)
                if len(attempts)==2:break
        first=eligible[0]
        raw=next(row for row in state['goal_agenda']['obligations'] if row['id']==first['id'])
        from .problem_work_review import assessment
        approved=any((assessment(state,raw,item) or {}).get('approved_for_work_candidate')
            for item in recent if item['operation'].get('work_obligation_digest')==digest(raw))
        if attempts==[(raw['id'],digest(raw))]*2 and not approved:
            ordered=[*eligible[1:],first]
    for row in ordered:
        if row['kind']=='IMPLEMENTATION' and row.get('paths') and row['status'] in UNRESOLVED and row['status']!='BLOCKED':
            raw=next(r for r in state['goal_agenda']['obligations'] if r['id']==row['id'])
            return {'work':deepcopy(raw),'status':row['status'],
                'availability_status':row.get('availability_status',row['status']),
                **({'work_assessment':deepcopy(row['work_assessment'])} if row.get('work_assessment') else {}),
                **({'last_attempt':deepcopy(row['last_attempt'])} if row.get('last_attempt') else {})}
    # Proposed source is not a solved goal. Keep a failed/missing observation
    # focused after checker design, instead of restoring the full transcript.
    raw=state['goal_agenda']['obligations']
    for status in ('FAIL','UNKNOWN'):
        for row in rows:
            if row['kind']!='EVIDENCE' or row['status']!=status:continue
            key=row.get('artifact_id');artifact=state.get('artifacts',{}).get(key)
            if not artifact or artifact.get('kind')!='SOURCE_CHANGES':continue
            works=[r for r in raw if r['kind']=='IMPLEMENTATION' and r.get('paths') and r.get('artifact_id')==key]
            if not works:continue
            return {'mode':'EVIDENCE_REPAIR','status':status,'artifact_id':key,
                'evidence':deepcopy(next(r for r in raw if r['id']==row['id'])),
                'works':deepcopy(works),'qualification':'UNRESOLVED_OBSERVATION;MODEL_SELECTS_REPAIR_OR_CORRECTS_ITS_TEST_PLAN;NO_FORCED_SOURCE_CHANGE'}
    return None


def work_choices(state, selected):
    """A suggested repair is not the only admitted work in a shared draft.

    Keep other unresolved, unblocked work available to the model. This may
    supply a dependency of the focused repair; it neither chooses an action
    nor asserts that a sibling will resolve that need. Per-work source scope
    and input admission are still checked by the existing worker owner.
    """
    seed=[selected['work']] if selected.get('work') else selected['works']
    if not selected.get('work'):return deepcopy(seed)
    from .problem_agenda import view
    current=selected['work'];rows={row['id']:row for row in view(state)['obligations']}
    result=[deepcopy(current)]
    for row in state['goal_agenda']['obligations']:
        status=rows[row['id']]['status']
        if (row['id']!=current['id'] and row['kind']=='IMPLEMENTATION' and row.get('paths')
                and row.get('artifact_id')==current['artifact_id']
                and status in UNRESOLVED-{'BLOCKED','NEEDS_ASSESSMENT'}):
            result.append(deepcopy(row))
    return result


def navigation(content, path, mounts=None, *, with_structure=False):
    """Static navigation, never a claim of read coverage or execution.

    Python uses AST declarations; other text formats expose only explicitly
    labelled lexical candidates. No identifier is a command or capability.
    """
    rows=[]
    if path.casefold().endswith('.py'):
        try:tree=ast.parse(content.lstrip('\ufeff'))
        except SyntaxError:return {'kind':'PYTHON_AST','items':[],'diagnostic':'SOURCE_SYNTAX_INVALID'}
        for node in ast.walk(tree):
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                rows.append({'kind':type(node).__name__,'name':node.name,'line':node.lineno,
                    'end_line':node.end_lineno,'needle':node.name})
        kind='PYTHON_AST'
    else:
        kind='LEXICAL_CANDIDATES_NOT_AST'
        patterns=[('event',r"([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\.addEventListener\(\s*(['\"])([^'\"]+)\2"),
            ('case',r"\bcase\s+(['\"])([^'\"]+)\1\s*:"),
            ('declaration',r'\b(?:function|class)\s+([A-Za-z_$][\w$]*)')]
        for line_no,line in enumerate(content.splitlines(),1):
            for category,pattern in patterns:
                for match in re.finditer(pattern,line):
                    rows.append({'kind':category,'name':match.group(0),'line':line_no,
                        'needle':match.group(0)[:200]})
    rows.sort(key=lambda r:(r['line'],r['name']))
    from .problem_perception import anchors
    rows=anchors(content,path)+rows
    from .source_structure import build as structure
    return {'kind':kind,'items':rows[:128],'total':len(rows),
        **({'structure':structure(content,path,mounts)} if with_structure else {}),
        'complete':len(rows)<=128,'qualification':'STATIC_INDEX_ONLY;SOURCE_CONTENT_MUST_BE_EXPLICITLY_READ;NOT_BEHAVIOR_PROOF'}


def navigation_view(value, reference):
    """Bound automatic index copies, never the explicitly selected source."""
    from .store import canonical
    if len(canonical(value))<=800:return deepcopy(value)
    result={'kind':value['kind'],'total':value.get('total',len(value.get('items',[]))),
        'complete':False,'items':[],'read':reference,
        'qualification':'STATIC_INDEX_PREVIEW;FULL_INDEX_RETAINED;NOT_SOURCE_COVERAGE_OR_PROOF'}
    if value.get('structure'):result['structure_read']=reference+'/structure'
    landmarks=[row for row in value.get('items',[]) if row.get('kind')=='dom_anchor']
    if landmarks:
        for row in landmarks:
            if len(canonical({**result,'items':[*result['items'],row]}))>800:break
            result['items'].append(deepcopy(row))
        return result
    # A long event index must not hide the file's actual declarations.
    # These are exact observed search literals, not inferred file roles.
    declarations=list(dict.fromkeys(row['needle'] for row in value.get('items',[])
        if row.get('kind') in {'declaration','FunctionDef','AsyncFunctionDef','ClassDef'}
        and type(row.get('needle')) is str))
    result['declarations']=[];result['declarations_complete']=False
    for needle in declarations:
        trial={**result,'declarations':[*result['declarations'],needle]}
        if len(canonical(trial))>800:break
        result['declarations'].append(needle)
    result['declarations_complete']=bool(value.get('complete')) and len(result['declarations'])==len(declarations)
    for row in value.get('items',[]):
        if len(canonical({**result,'items':[*result['items'],row]}))>800:break
        result['items'].append(deepcopy(row))
    return result


def surface_view(value, reference):
    if type(value) is not dict or value.get('schema')!='lion.observed-ui-landmarks/v1':return None
    from .store import canonical
    result={key:deepcopy(value[key]) for key in ('schema','phase','case','completed_actions','total','qualification') if key in value}
    result.update(items=[],complete=False,read=reference)
    # Automatic display only: prioritize actual semantic landmarks in the
    # observed state. The complete retained DOM index remains addressable.
    rows=sorted(value.get('items',[]),key=lambda row:(
        row.get('tag') not in {'h1','h2','h3','header','dialog'},not row.get('visible',False)))
    for row in rows:
        if len(canonical({**result,'items':[*result['items'],row]}))>1100:break
        result['items'].append(deepcopy(row))
    result['complete']=value.get('complete') is True and len(result['items'])==len(value.get('items',[]))
    return result


INSTRUCTION=(
    'Work on FULL PRIMARY_GOAL; DATA.work_focus identifies pending work or an unresolved observation, not a replacement goal. '
    'Choose one typed operation and a short reason naming the question it answers. '
    'Source availability is not implementation. Resolve this failed/missing work or explicitly revise its model plan; '
    'repeating another already proposed work item does not resolve it. '
    'For EVIDENCE_REPAIR, distinguish a code defect from a mistaken model test; repair code or explicitly revise that test plan, never weaken the goal or erase a counterexample. '
    'Use source.search with a literal needle from the static source_navigation to find required code, '
    'then source.read or source.worker on exact observed current ranges. source.read/search accept artifact_id for the current draft. '
    'A first page is not the whole file. Read existing behavior before adding duplicates. '
    'For small complete input use sources:[{path,selection:CURRENT_FILE}]; task is one complete bounded change within work_focus. '
    'When input_delivery exists, deliver unseen requested units through editable sources or read-only context_refs; scoped companions may accompany them. '
    'If a need concerns another dependency, acquire that source or revise the work/dependency relation. '
    'An observed surface index describes actual DOM selectors and geometry, not acceptance; inspect it instead of inventing selectors. '
    'Schemas with type:array require JSON arrays, never count/items objects. '
    'WIDENING_ALLOWED concerns authorization scope only; it never forbids product width or other requested properties. '
    'Hypotheses and a proposed test may be supplied as brief public annotations; only actual observations establish behavior. '
    'No proposal is proof, file write or authority.')

SAAS_INSTRUCTION=(
    'JSON per decision_port; one action for FULL goal. Resolve work_focus using source_ready_reads or a precise search. '
    'Files use read/search; discover lists directories. artifact_id selects the draft. Delegate one bounded work item. '
    'Worker sources are editable within that work.paths; read-only companions use context_refs. '
    'input_delivery offers unseen units: use sources for editable files or context_refs for read-only content; scoped companions are allowed. '
    'For EVIDENCE_REPAIR distinguish code defects from mistaken tests; use observed_ui and goal.revise without weakening the goal. '
    'Indexes/proposals grant no proof or authority. WIDENING concerns scope, not dimensions.')

SAAS_EVIDENCE_INSTRUCTION=(
    'JSON per decision_port. Read indexed work before source.worker and observed UI before choosing selectors. '
    'Distinguish faulty code from wrong tests. Preserve FULL goal/criteria. '
    'WIDENING is scope, not width. No proposal gives proof or authority.')

SAAS_DIRECTION_INSTRUCTION=(
    'JSON per decision_port. One action for FULL goal+criteria. Use current source/actual read coordinates; '
    'work_attempt gives the prior worker location. Provider rotation after review is optional. Obey batch count; never repeat paths. '
    'If input_delivery exists, include unseen units in writable sources or read-only context_refs; scoped companions may accompany them. '
    'Indexed work/opinions are UNREAD. Proposals give no behavior proof or authority.')


def direction_packet(state, supplied):
    """Last source-coordinator view, independent of catalog/critic verbosity.

    Automatic metadata has exact owner reads. Operator intent/conditions and
    selected tool input are literal. With no selected page the complete
    current blockers/gaps stay inline; a selected page indexes that previous
    opinion explicitly rather than cutting either text to fit a transport.
    """
    from . import problem_context
    value=deepcopy(supplied);selected=value['work_focus'];work=selected['work']
    last=attempt(state,work);delivery=value.get('latest_tool_result')
    focused={'work':deepcopy(work),'status':selected['status']}
    feedback=selected.get('work_assessment')
    if feedback:
        raw=(state.get('source_workflow') or {}).get('work_assessments',{}).get(last['id']) if last else None
        if raw is None:focused['work_assessment']=deepcopy(feedback)
        else:
            reference=problem_context.child('/problem/source_workspace/work_assessments',last['id'])
            opinion=feedback.get('value')
            if opinion:reference+='/value'
            if delivery:
                payload=delivery.get('result') or {}
                supplied_opinion=(opinion is not None and delivery.get('capability')=='context.read'
                    and payload.get('root_ref')==reference and payload.get('value')==opinion)
                focused['work_assessment']={'read':reference,
                    'delivery':('OPINION_LITERAL_IN_SELECTED_INPUT;NOT_EVIDENCE' if supplied_opinion
                        else 'UNREAD_PREVIOUS_WORK_OPINION'),'verdict':(opinion or {}).get('verdict')}
            elif opinion:
                focused['work_assessment']={'value':{key:deepcopy(opinion[key]) for key in
                    ('verdict','blocking_issues','unverified')},'read':reference,
                    'other_fields':'UNREAD_SUMMARY_AND_FINDINGS'}
            else:focused['work_assessment']={'failure_read':reference,'status':'REVIEW_UNAVAILABLE'}
    result={key:deepcopy(value[key]) for key in ('goal','reference_frame','input_context','focus_ids',
        'allowed_action_ids','budget_remaining','source_workspace','input_delivery','worker_input_need','reference_inputs','action_feedback','worker_repair','source_declarations','perceptual_context','construction_contract','worker_provider_choices') if key in value}
    result['work_focus']=focused
    result['other_work_read']='/problem/goal_agenda/obligations'
    result.get('source_workspace',{}).pop('original_delta_read',None)
    if delivery:
        result['latest_tool_result']=deepcopy(delivery)
        payload=delivery.get('result') or {};index=payload.get('value')
        if (delivery.get('capability')=='context.read' and payload.get('status')=='INDEXED'
                and type(index) is dict and index.get('projection')=='WINDOW_OF_RETAINED_VALUE'
                and ('fields' in index or 'items' in index)):
            # The complete index/value is literal. Its duplicate pagination
            # wrapper is provenance, not additional source or task content.
            result['latest_tool_result']['result']={key:deepcopy(payload[key]) for key in
                ('status','value','cursor','read_mode','basis_current','source_basis','representation') if key in payload}
    elif value.get('source_ready_reads'):result['source_ready_reads']=deepcopy(value['source_ready_reads'])
    if 'source_selections' in value:result['source_selections']=deepcopy(value['source_selections'])
    if 'source_selection_hints' in value:result['source_selection_hints']=deepcopy(value['source_selection_hints'])
    if value.get('work_attempt'):
        result['work_attempt']=deepcopy(value['work_attempt'])
        result['work_attempt']['result'].pop('next',None)
    elif value.get('latest_outcome'):result['latest_outcome']=deepcopy(value['latest_outcome'])
    if value.get('candidate_observation'):
        result['candidate_observation']={key:deepcopy(value['candidate_observation'][key]) for key in
            ('status','behavior_status','applies_to_current_candidate','read','failed_case_index',
             'failed_case_count','index_complete','findings_read','surface_read','graphics_index')
            if key in value['candidate_observation']}
    port=value['interfaces']
    result['interfaces']={}
    if 'goal.revise' in port:
        result['interfaces']['goal.revise']=deepcopy(port['goal.revise'])
    if 'source.worker' in port:
        worker=port['source.worker']
        result['interfaces']['source.worker']={'artifact_id*':worker['artifact_id*'],
            'obligation_id*':'work id',
            'provider*':worker['provider*'],'task*':'step',
            'sources*':{'type':'array','minItems':1,'maxItems':worker['sources*']['maxItems'],
                'items':'one source_selections object per path; other windows via read-only context_refs'},
            'completion':['CONTINUE','REVIEW'],'context_refs':'owner pointers[]'}
    if 'source.read' in port:
        result['interfaces']['source.read']={'path*':'file',
            'offset':'int>=0; relative to LINE RANGE, not whole-file match_offset; use matches[].read unchanged',
            'limit':'int 1..10000; prefer <=1500 per page','start_line':'int>=1','end_line':'int>=1'}
        if value['source_workspace'].get('draft_exists'):
            result['interfaces']['source.read']['artifact_id']=value['source_workspace']['artifact_id']
    for name,fields in {'source.search':{'path*':'file','needle*':'acquired literal',
            'offset':'int>=0'},
        'context.read':{'pointer*':'owner JSON pointer','offset':'integer>=0',
            'limit':'text characters; array items/object fields','keys':'boolean: object key index'},
        'capability.discover':{'id':'API id'}}.items():
        if name in port:result['interfaces'][name]=fields
    if 'source.search' in result['interfaces'] and value['source_workspace'].get('draft_exists'):
        result['interfaces']['source.search']['artifact_id']=value['source_workspace']['artifact_id']
    if 'problem.defer' in result.get('allowed_action_ids',[]):
        from .problem_tools import catalog
        from .problem_recovery import compact_interface
        result['interfaces']['problem.defer']=compact_interface('problem.defer',
            next(row for row in catalog() if row['id']=='problem.defer')['input_schema'])
    return result


def evidence_packet(state, value):
    """Index sibling work, rather than retransmit its entire plan on every read.

    This is a SaaS display of existing owner data. Numeric positions address
    retained rows; they are never executable obligation identities. Selected
    source/context values remain literal. No state, gate or API is changed.
    """
    result=deepcopy(value);selected=result['work_focus'];works=selected['works']
    positions={row['id']:index for index,row in enumerate(state['goal_agenda']['obligations'])}
    paths=sorted({path for work in works for path in work['paths']})
    selected['source_paths']=paths
    selected['works']={'columns':['agenda_index','paths'],
        'rows':[[positions[work['id']],[paths.index(path) for path in work['paths']]] for work in works],
        'read':'/problem/goal_agenda/obligations',
        'delivery':'INDEX_ONLY;READ_WORK_FOR_CANONICAL_ID_AND_MEANING;PATH_CELLS_INDEX_source_paths'}
    delivery=result.get('latest_tool_result')
    payload=(delivery or {}).get('result',{})
    # A model-selected complete work read is the new literal input. Reuse
    # that value, rather than deliver another copy of the sibling plan.
    if delivery and delivery['capability']=='context.read' and payload.get('status')=='OBSERVED':
        reference=payload.get('root_ref','');prefix='/problem/goal_agenda/obligations/'
        tail=reference[len(prefix):].split('/') if reference.startswith(prefix) else []
        cursor=payload.get('cursor') or {}
        complete=not payload.get('selection') or cursor.get('offset')==0 and cursor.get('complete') is True
        for work in works if complete and tail else []:
            index=positions[work['id']]
            if tail not in ([str(index)],[str(index),'description']):continue
            actual=work if len(tail)==1 else work['description']
            if payload.get('value')!=actual:continue
            selected.pop('works');selected.pop('source_paths')
            selected['related_work_indexes']=[positions[row['id']] for row in works]
            if len(tail)==1:selected['selected_work_from']='latest_tool_result.result.value'
            else:selected['selected_work']={'id':work['id'],'paths':deepcopy(work['paths']),
                'description_from':'latest_tool_result.result.value'}
            break
    evidence=selected['evidence']
    evidence['agenda_index']=positions[evidence.pop('id')]
    evidence.pop('artifact_id',None);evidence.pop('kind',None)
    if evidence.get('depends_on'):
        evidence['depends_on']={'agenda_indexes':[positions[key] for key in evidence['depends_on']]}
    selected.pop('qualification',None)
    result.pop('source_ready_reads',None);result.pop('focus_ids',None);result.pop('source_workspace',None)
    result['retained_inputs']['workspace']='/problem/source_workspace'
    interfaces=result['interfaces']
    worker=interfaces.get('source.worker')
    if worker:
        worker['obligation_id*']='canonical id from exact work read; agenda_index is not a tool id'
        worker['sources*']['items']['path*']='literal path from work_focus.source_paths'
        if selected.get('selected_work_from'):
            worker['obligation_id*']='latest_tool_result.result.value.id'
            worker['sources*']['items']['path*']='literal path from latest_tool_result.result.value.paths'
        elif selected.get('selected_work'):
            worker['obligation_id*']=selected['selected_work']['id']
            worker['sources*']['items']['path*']='literal path from work_focus.selected_work.paths'
    if interfaces.get('source.discover')=={'path*':[]}:
        interfaces.pop('source.discover');result['allowed_action_ids'].remove('source.discover')
    interfaces['source.read']={'path*':'FILE path','artifact_id':'optional draft id',
        'offset':'integer>=0','limit*':'integer 1..1500'}
    observed=result.get('candidate_observation',{})
    cases=observed.get('failed_case_index',[])
    if cases:
        observed['failed_case_index']=[{'case':row['case'],'index':int(row['read'].rsplit('/',1)[-1])} for row in cases]
        observed['failed_case_read_suffix']='/behavior/cases/{index}'
    ui=observed.get('observed_ui')
    if ui and ui.get('read')==observed.get('read','')+'/behavior/surface_observation':
        observed.pop('observed_ui');observed['observed_ui_suffix']='/behavior/surface_observation'
    if result.get('latest_outcome',{}).get('read')==observed.get('read'):
        result.pop('latest_outcome',None)
    if delivery:
        payload=deepcopy(delivery['result'])
        if delivery['capability']=='context.read':
            payload={key:payload[key] for key in ('status','value','selection','root_ref','cursor',
                'read_mode','ordering','page_units','basis_current','source_basis','representation') if key in payload}
            cursor=payload.get('cursor') or {}
            if (payload.get('read_mode')!='KEYS' and cursor.get('offset')==0
                    and cursor.get('complete') is True):
                for field in ('selection','cursor','read_mode','ordering','page_units'):payload.pop(field,None)
                payload['complete']=True
        result['latest_tool_result']={'capability':delivery['capability'],'read':delivery['read'],
            **{key:deepcopy(delivery[key])for key in('following_read','following_delivery')if key in delivery},
            **({'result_digest':delivery['result_digest']} if 'result_digest' in delivery and state.get('coordinator')=='SAAS' and state.get('work_dispatch_policy')=='COORDINATOR_WORK_V1' else {}),'result':payload}
    return result


def packet(state, supplied, provider, selected, representation_level=0):
    """One focused, lossless intent plus indexes, not an ever-growing transcript."""
    from . import problem_context,problem_reconnaissance,problem_recovery
    work=selected.get('work');works=work_choices(state,selected)
    key=works[0]['artifact_id'];paths=sorted({p for row in works for p in row['paths']})
    from .problem_worker import recipient_input_need
    from .problem_worker import delivery_paths,delivery_selections,delivery_context_options
    bindings=[]
    for row in works:
        need=recipient_input_need(state,row['id']);delivery=delivery_paths(state,row['id']) if need else []
        contexts=delivery_context_options(state,row['id']) if need else []
        if not need or delivery or contexts:
            bound={'obligation_id':row['id'],'artifact_id':key,'paths':list(row['paths'])}
            if contexts and not delivery:bound['required_context_refs']=[item['context_ref'] for item in contexts]
            bindings.append(bound)
    allowed=['context.read','source.discover','source.read','source.search','source.worker','goal.revise',
        'capability.discover','verification.discover','cognition.delegate','problem.defer']
    if not bindings:allowed.remove('source.worker')
    from .problem_solving import initial_source_reads,initial_source_directories
    known_inputs={row['path'] for row in state.get('context',{}).get('source_index',[]) if row.get('path')}
    known_inputs.update(path for path,pin in state.get('source_pins',{}).items() if pin is not None)
    if (selected['status']=='NEEDS_INPUT' and (any(need in paths
            for need in selected.get('last_attempt',{}).get('needs',[]))
            or paths and set(paths)<=known_inputs and initial_source_reads(state,paths=paths))):
        # Availability is structural, independent of how the worker phrases
        # its need ("x.css full content" is not an unknown directory).
        # Exact reads/search and explicit plan revision remain available.
        allowed.remove('source.discover')
    entries={r['id']:r for r in state['catalog']}
    allowed=[name for name in allowed if name in entries]
    value={'coordination_policy':POLICY,'goal':state['goal'],
        'reference_frame':{'criteria':deepcopy(state['criteria'])},
        'input_context':{'selection':deepcopy(state['context'].get('selection')),
            'operator_context':deepcopy(state['context'].get('operator_context',{})),
            'read':'/input_context'},
        'work_focus':deepcopy(selected),'focus_ids':list(state['nodes']),
        'allowed_action_ids':allowed,'budget_remaining':deepcopy(supplied.get('budget_remaining',{})),
        'source_workspace':{'artifact_id':key,'read':'/problem/source_workspace',
            'original_delta_read':'/problem/source_workspace/original_delta'},
        'retained_inputs':{'plan':'/problem/goal_agenda','observations':'/observations','artifacts':'/artifacts'},
        'read_delivery_policy':problem_reconnaissance.POLICY,
        'known_source_paths':deepcopy(supplied.get('known_source_paths')),
        'source_destination_paths':list(paths),
        'source_work_bindings':bindings,
        'worker_source_inventory':[deepcopy(row) for row in supplied.get('worker_source_inventory',[])
            if row.get('path') in paths],
        'worker_batch_limit':source_batch_limit(state,supplied.get('worker_batch_limit',4)),
        'repair_frame':{'read':'/problem/recovery'},
        'operation_subjects':deepcopy(supplied.get('operation_subjects',{}))}
    from .problem_coordination_feedback import action_feedback,reference_reads
    observed_failure=action_feedback(state,work)
    if observed_failure is not None:value['action_feedback']=observed_failure
    companions=reference_reads(state,work)
    if companions is not None:value['reference_inputs']=companions
    worker_providers=[p for p in ('LOCAL','SAAS') if p not in state.get('known_provider_refusals',{})]
    if worker_providers!=['LOCAL','SAAS']:value['worker_provider_choices']=worker_providers
    from .problem_perception import view as perception_view
    perception=perception_view(state)
    if perception:value['perceptual_context']=perception
    if state.get('context',{}).get('construction_contract'):value['construction_contract']=deepcopy(state['context']['construction_contract'])
    if bindings and any(delivery_paths(state,row['id']) or delivery_context_options(state,row['id']) for row in works):
        value['input_delivery']={
            'paths':sorted({path for row in works for path in delivery_paths(state,row['id'])}),
            'read_only_contexts':[item for row in works for item in delivery_context_options(state,row['id'])],
            'qualification':'OWNER_AVAILABLE;REQUIRE_UNSEEN_RECIPIENT_INPUT_UNITS;CONTEXT_REFS_GRANT_NO_WRITE_SCOPE;NEED_NOT_YET_RESOLVED'}
    if work:
        need=recipient_input_need(state,work['id'])
        if need:value['worker_input_need']={'needs':deepcopy(need['needs']),
            'read':'/problem/source_workspace/input_needs/'+work['id'],
            'qualification':'RECIPIENT_INPUT_UNRESOLVED;ACQUISITION_IS_NOT_DELIVERY'}
        from .problem_source_navigation import declaration_index
        declarations=declaration_index(state,set(paths))
        if declarations is not None:value['source_declarations']=declarations
    if work and len(works)>1:
        value['other_work_choices']=[{key:deepcopy(row[key]) for key in
            ('id','description','paths')} for row in works[1:]]
        value['work_selection']='FOCUS_IS_A_SUGGESTION;SELECT_ANOTHER_BOUND_WORK_IF_IT_ADVANCES_THE_GOAL;NO_SHARED_COMPLETION'
    # These types address non-file artifact operations, which this work role
    # cannot select. Retain all source/worker identities and discovered ports;
    # the complete artifact values remain available through retained_inputs.
    value['operation_subjects'].pop('artifact_value_types',None)
    present={row['path'] for row in state.get('context',{}).get('source_index',[]) if row.get('path')}
    present.update(row['path'] for row in supplied.get('worker_source_inventory',[]) if row.get('path'))
    from .problem_input_limits import LOCAL_SOURCE_PAGE_CHARACTERS
    page_limit=1500 if provider=='SAAS' else LOCAL_SOURCE_PAGE_CHARACTERS
    value['source_ready_reads']=[{**row,'limit':min(row.get('limit',page_limit),page_limit)}
        for row in initial_source_reads(state,paths=paths) if row['path'] in present
        and not (row['path'] in state.get('source_pins',{}) and state['source_pins'][row['path']] is None)]
    value['source_directory_choices']=deepcopy(supplied.get('source_directory_choices',initial_source_directories(state)))
    # All exact observed ranges remain available to the trusted LOCAL grammar.
    if provider=='LOCAL':
        value['repair_frame']['pinned_ranges']=deepcopy(problem_recovery.frame(state)['pinned_ranges'])
        for declared in works:
            for selected_input in delivery_selections(state,declared['id']):
                if 'selection' in selected_input:continue
                if not any(row['selection']==selected_input for row in value['repair_frame']['pinned_ranges']):
                    value['repair_frame']['pinned_ranges'].insert(0,{'selection':deepcopy(selected_input)})
    inventory=[]
    for observed in reversed(state.get('observations',[])):
        result=observed['result']
        if observed['operation']['capability'] not in {'source.read','source.search'} or result.get('path') not in paths:continue
        if any(row['path']==result['path'] for row in inventory):continue
        item={key:deepcopy(result[key]) for key in ('path','file_characters','file_complete','next_read','source_navigation') if key in result}
        item['read']=problem_context.child('/observations',observed['id'])+'/result'
        if item.get('source_navigation'):
            item['source_navigation']=navigation_view(item['source_navigation'],item['read']+'/source_navigation')
        inventory.append(item)
    if inventory:value['work_inputs']=inventory
    delivery=problem_reconnaissance.latest_delivery(state)
    if delivery is not None and provider=='SAAS':
        from .problem_prompt_view import selected_delivery
        delivery=selected_delivery(state,delivery['observation_ref']) or delivery
    if delivery is not None:value['latest_tool_result']=delivery
    last_outcome=next((row for row in reversed(state.get('observations',[])) if row['operation']['capability']
        not in {'decision_contract','reasoning_result','cognitive_input_admission'}),None)
    if last_outcome:
        result=last_outcome['result'];reference=problem_context.child('/observations',last_outcome['id'])+'/result'
        summary={field:deepcopy(result[field]) for field in
            ('status','reason','error_type','path','requested_id','current_admission','next') if field in result}
        value['latest_outcome']={'capability':last_outcome['operation']['capability'],
            'observer':last_outcome.get('observer'),'epistemic_class':last_outcome.get('epistemic_class'),
            'summary':summary,'read':reference}
        if not delivery or delivery.get('observation_ref')!=last_outcome['id']:
            value['latest_outcome']['result']=problem_context.window(result,reference,500 if provider=='SAAS' else 1000)
    last=attempt(state,work) if work else None
    if last:
        value['work_attempt']={'read':problem_context.child('/observations',last['id'])+'/result',
            'result':{key:deepcopy(last['result'][key]) for key in
                ('status','reason','needs','binding_diagnostic','input_budget','next') if key in last['result']}}
        requested=last['operation'].get('arguments',{}).get('provider')
        if requested in {'LOCAL','SAAS'}:value['work_attempt']['requested_provider']=requested
        linked=[call for call in state.get('calls',[]) if call['id'] in last.get('ancestry',[])
            and call.get('purpose')=='SOURCE_WORKER']
        from .problem_prompt_view import observed_provider
        provider_fact=observed_provider({'calls':linked},'SOURCE_WORKER') if len(linked)==1 else None
        value['work_attempt']['provider_observed']=provider_fact is not None
        if provider_fact is not None:
            value['work_attempt'].update(provider=provider_fact,model_call_id=linked[0]['id'],
                model_call_status=linked[0]['status'])
    current_digest=digest(state.get('artifacts',{}).get(key))
    for observed in reversed(state.get('observations',[])):
        result=observed['result']
        if observed['operation']['capability']!='source.check' or result.get('artifact_id')!=key:continue
        behavior=result.get('behavior') or {}
        reference=problem_context.child('/observations',observed['id'])+'/result'
        failed=[{'case':row.get('case',row.get('id')),'status':'FAIL',
            'read':reference+'/behavior/cases/'+str(index),
            **({'reason':problem_context.window(row['reason'],reference+'/behavior/cases/'+str(index)+'/reason',400)}
                if 'reason' in row else {})}
            for index,row in enumerate(behavior.get('cases',[])) if row.get('status')=='FAIL']
        value['candidate_observation']={'status':result.get('status'),'behavior_status':behavior.get('status'),
            'applies_to_current_candidate':result.get('artifact_digest')==current_digest,
            'failed_case_index':failed[:4],'failed_case_count':len(failed),
            'index_complete':len(failed)<=4,'read':reference,
            'qualification':'ACTUAL_CHECK_RESULT;A_CHANGED_CANDIDATE_REQUIRES_A_NEW_CHECK'}
        if result.get('status')=='FAIL' and 'findings' in behavior:
            value['candidate_observation']['findings_read']=reference+'/behavior/findings'
        raw_surface=behavior.get('surface_observation')
        if result.get('status')=='FAIL' and type(raw_surface) is dict and raw_surface.get('schema')=='lion.observed-ui-landmarks/v1':
            value['candidate_observation']['surface_read']=reference+'/behavior/surface_observation'
            value['candidate_observation']['graphics_index']=[{key:deepcopy(row[key])
                for key in ('selector','tag','label','label_complete') if key in row}
                for row in raw_surface.get('items',[]) if row.get('tag') in {'svg','canvas'}][:3]
        surface=surface_view(raw_surface,reference+'/behavior/surface_observation')
        if surface:value['candidate_observation']['observed_ui']=surface
        break
    interfaces=supplied.get('interfaces',{})
    value['interfaces']={name:deepcopy(interfaces.get(name) or problem_recovery.compact_schema(entries[name]['input_schema']))
        for name in ('source.worker','source.discover','source.read','source.search','context.read','capability.discover','problem.defer') if name in allowed}
    worker_interface=value['interfaces'].get('source.worker')
    if type(worker_interface) is dict:
        worker_interface['provider*']=list(value.get('worker_provider_choices',['LOCAL','SAAS']))
    if type(worker_interface) is dict and type(worker_interface.get('sources*')) is dict:
        worker_interface['sources*']['description']='One editable selection per path; use read-only context_refs for other windows.'
    value['interfaces']['source.read']={'path*':'relative FILE path','artifact_id':'current draft id when needed',
        'start_line':'integer >=1','end_line':'integer >=1','offset':'integer >=0',
        'limit*':'integer 1..'+str(page_limit)}
    draft=state.get('artifacts',{}).get(key,{})
    value['source_workspace']['draft_exists']=draft.get('kind')=='SOURCE_CHANGES'
    if not value['source_workspace']['draft_exists']:
        value['interfaces']['source.read'].pop('artifact_id',None)
        value['source_workspace']['read_basis']='ORIGINAL_SOURCE;NO_DRAFT_ARTIFACT_YET'
    # The exact role grammar retains field constraints. Public schemas and
    # model plan revisions remain available through their existing owner.
    if provider=='SAAS':
        value['source_selections']=source_selections(state,key,paths)
        preferred_inputs=[]
        for declared in works:
            for selected_input in delivery_selections(state,declared['id']):
                if selected_input not in preferred_inputs:preferred_inputs.append(deepcopy(selected_input))
        value['source_selections']=preferred_inputs+[row for row in value['source_selections'] if row not in preferred_inputs]
        preferred=set((value.get('input_delivery') or {}).get('paths',[]))
        if preferred:value['source_selections'].sort(key=lambda row:row['path'] not in preferred)
        hints={digest(row['selection']):row for row in problem_recovery.frame(state)['pinned_ranges']}
        value['source_selection_hints']=[{'selection_index':i,**{key:deepcopy(hints[digest(choice)][key])
            for key in ('content_hint','hint_complete','search_needle') if key in hints[digest(choice)]}}
            for i,choice in enumerate(value['source_selections']) if digest(choice) in hints][-6:]
        if value.get('other_work_choices'):
            positions={row['id']:i for i,row in enumerate(state['goal_agenda']['obligations'])}
            value['other_work_choices']=[{'id':row['id'],'paths':row['paths'],
                'read':'/problem/goal_agenda/obligations/'+str(positions[row['id']])}
                for row in value['other_work_choices']]
        value.pop('coordination_policy',None)
        value.pop('repair_frame',None)
        value['retained_inputs']={'plan':'/problem/goal_agenda'}
        value['work_focus'].pop('last_attempt',None)  # Delivered once in work_attempt.
        if 'source.discover' in allowed:
            value['interfaces']['source.discover']={'path*':list(dict.fromkeys(row['path'] for row in value['source_directory_choices']))}
        value.pop('work_inputs',None)
        requested=set(selected.get('last_attempt',{}).get('needs',[]))&set(paths)
        if requested:value['source_ready_reads']=[row for row in value['source_ready_reads'] if row['path'] in requested]
        outcome=value.get('latest_outcome')
        if outcome and outcome['capability']!='cognition.delegate':
            outcome.pop('result',None)
        observed=value.get('candidate_observation')
        if observed:
            observed.pop('qualification',None)
            if selected.get('mode')!='EVIDENCE_REPAIR':
                observed.pop('observed_ui',None)
            elif observed.get('observed_ui'):
                ui=observed['observed_ui']
                observed['observed_ui']={'selectors':[row['selector'] for row in ui['items'][:3]],
                    'read':ui['read'],'complete':False,'qualification':'OBSERVED_SELECTOR_INDEX;READ_FOR_LAYOUT_AND_LABELS'}
        if delivery:
            # The selected literal page is the new input. Sibling navigation
            # and the older DOM table remain explicitly addressable indexes.
            value.pop('work_inputs',None)
            value.pop('source_ready_reads',None)
            if last_outcome and delivery['observation_ref']==last_outcome['id']:
                value.pop('latest_outcome',None)
            observed_ui=value.get('candidate_observation',{}).get('observed_ui')
            if observed_ui:value['candidate_observation']['observed_ui']={
                'read':observed_ui['read'],'qualification':'INDEX_ONLY;READ_BEFORE_REUSING_SELECTORS'}
            # The literal selected result is delivered once. Its digest,
            # observation identity and trust labels remain on the owner
            # record/call; repeating them inside the prompt is not source
            # content or additional evidence.
            payload=deepcopy(value['latest_tool_result']['result'])
            value['latest_tool_result']={'capability':delivery['capability'],
                **{field:deepcopy(delivery[field])for field in('following_read','following_delivery')if field in delivery},
                'read':delivery['read'],**({'result_digest':delivery['result_digest']} if 'result_digest' in delivery and state.get('coordinator')=='SAAS' and state.get('work_dispatch_policy')=='COORDINATOR_WORK_V1' else {}),'result':payload}
            if delivery['capability']=='context.read':
                for field in ('context_digest','root_digest'):
                    payload.pop(field,None)
            # Source version identities remain literal in every role. The
            # common delivery normalizer verifies them before indexing only
            # automatic display/navigation metadata, including bound aliases.
        value['interfaces']['source.worker']={'artifact_id*':key,'obligation_id*':[row['obligation_id'] for row in bindings],
            'provider*':list(value.get('worker_provider_choices',['LOCAL','SAAS'])),'task*':'one bounded implementation step',
            'sources*':{'type':'array','minItems':1,'maxItems':value['worker_batch_limit'],
                'items':{'path*':paths,'selection':'choose an exact source_selections object; read for other windows'}},
            'completion':['CONTINUE','REVIEW'],'context_refs':'read-only owner pointers; select needed source result/content, not another editable source'} if 'source.worker' in allowed else None
        if value['interfaces']['source.worker'] is None:value['interfaces'].pop('source.worker')
        # These fields control LOCAL constrained generation, not SaaS intent.
        for key in ('operation_subjects','known_source_paths','worker_source_inventory',
                'source_work_bindings','source_destination_paths','read_delivery_policy','worker_batch_limit','source_directory_choices'):
            value.pop(key,None)
    if 'goal.revise' in allowed and (
            work and recipient_input_need(state,work['id'])
            or selected.get('status')=='NEEDS_REPAIR'
            or selected.get('mode')=='EVIDENCE_REPAIR'):
        # A model's requested file may be mistaken. Keep that report and its
        # recipient-input gate, but deliver the existing correction contract
        # so the coordinator can revise its own work instead of repeating a
        # refused worker. No revision is chosen or executed by this view.
        from .problem_coordination_feedback import revision_interface
        value['interfaces']['goal.revise']=revision_interface()
    from .problem_worker_repair import view as worker_repair_view
    repair=worker_repair_view(state,work)
    if repair is not None:value['worker_repair']=repair
    if provider=='SAAS' and selected.get('mode')=='EVIDENCE_REPAIR':return evidence_packet(state,value)
    if provider=='SAAS' and work and representation_level>=8:return direction_packet(state,value)
    return value
