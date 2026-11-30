"""A separate opinion about one worker delivery, never goal proof or effects.

The existing mission owner invokes and records the critic. This module only
binds its input, derives its finite packet and retains non-authoritative
feedback. A valid edit is not itself a completed semantic work item.
"""
from copy import deepcopy
from .store import digest, ConflictError
from .communication_contracts import validate
from . import problem_review


def material(state, work):
    """Literal current acquisitions and checks, never inferred completion.

    Observation ids/timestamps and duplicate reads do not create new input.
    A source page must still match the current candidate (or an unchanged
    pinned dependency). A behavioral check must name this exact artifact.
    """
    from hashlib import sha256
    from . import problem_worker, problem_context
    from .problem_kernel import observation_fact_digest,observation_current
    paths = set(work.get('paths', []))
    dependencies = set(work.get('depends_on', []))
    for row in (state.get('goal_agenda') or {}).get('obligations', []):
        if row['id'] not in dependencies:
            continue
        paths.update(row.get('paths', []))
        if row.get('kind') == 'SOURCE' and row.get('target'):
            paths.add(row['target'])
    artifact = state.get('artifacts', {}).get(work['artifact_id'])
    if (type(artifact) is not dict or artifact.get('kind') != 'SOURCE_CHANGES'
            or type(artifact.get('value')) is not dict):
        return {'source_acquisitions': [], 'observed_checks': [],
                'basis_digest': digest({'sources': [], 'checks': []})}
    current = {row['path']: sha256(row['content'].encode()).hexdigest()
               for row in (artifact or {}).get('value', {}).get('changes', [])}
    observations = {row['id']: row for row in state.get('observations', [])}
    groups = {}
    for unit in problem_worker.source_context_windows(state):
        path = unit['path']
        expected = current.get(path, state.get('source_pins', {}).get(path))
        if (path not in paths or unit['sha256'] != expected
                or unit['end_offset'] <= unit['start_offset']):
            continue
        raw = observations[unit['source_observation_id']]['result']
        groups.setdefault((path, expected), []).append(
            (unit['start_offset'], unit['end_offset'], raw['content'], unit['context_ref']))
    sources = []
    coverage = []
    for (path, pin), units in sorted(groups.items()):
        merged = []
        for lo, hi, content, reference in sorted(units):
            if merged and lo <= merged[-1]['end_offset']:
                previous = merged[-1]
                overlap = min(hi, previous['end_offset']) - lo
                at = lo - previous['start_offset']
                if previous['content'][at:at + overlap] != content[:overlap]:
                    raise ValueError('PROBLEM_WORK_REVIEW_SOURCE_WINDOW_CONFLICT')
                if hi > previous['end_offset']:
                    previous['content'] += content[overlap:]
                    previous['end_offset'] = hi
                previous['reads'].append(reference)
            else:
                merged.append({'path': path, 'sha256': pin, 'start_offset': lo,
                               'end_offset': hi, 'content': content, 'reads': [reference]})
        for row in merged:
            row['basis'] = 'CURRENT_CANDIDATE_OR_UNCHANGED_PINNED_DEPENDENCY;LITERAL_ACQUIRED_WINDOW'
            coverage.append({k: row[k] for k in ('path', 'sha256', 'start_offset', 'end_offset', 'content')})
            sources.append(row)
    checks = {}
    artifact_pin = digest(artifact)
    for observed in state.get('observations', []):
        operation = observed['operation']; result = observed['result']
        if (operation.get('capability') != 'source.check'
                or observed.get('observer') != 'deterministic:source.check'
                or observed.get('epistemic_class') not in {'OBS', 'ANCH'}
                or result.get('artifact_id') != work['artifact_id']
                or result.get('artifact_digest') != artifact_pin):
            continue
        behavior = result.get('behavior') or {}
        if (not observation_current(state,observed)
                or observed.get('fact_digest') != observation_fact_digest(observed)
                or behavior.get('status') not in {'PASS', 'FAIL'}
                or not behavior.get('cases')):
            continue
        # Execution-directory names and timestamps are not new case facts.
        semantic = {key: deepcopy(behavior[key]) for key in
                    ('status', 'cases', 'baseline_failures', 'specification', 'schema', 'contract',
                     'policy', 'provider_digest', 'candidate_digest', 'source_pins_digest',
                     'request_digest', 'qualification') if key in behavior}
        signature = digest(semantic)
        checks[signature] = {'read': problem_context.child('/observations', observed['id']) + '/result/behavior',
                             'status': result['status'], 'behavior': deepcopy(behavior),
                             'qualification': 'OBSERVED_CHECK_SCOPE_ONLY;NOT_WORK_APPROVAL_OR_WHOLE_GOAL_PROOF'}
    return {'source_acquisitions': sources, 'observed_checks': list(checks.values()),
            'basis_digest': digest({'sources': coverage, 'checks': sorted(checks)})}

SYSTEM=('Assess the CURRENT ASSEMBLED CANDIDATE on ONE declared work scope after the bound incremental worker patch. '
    'The full operator goal remains context, not the acceptance scope of this intermediate role. '
    'other_declared_work shows responsibilities assigned to other work items, which may still be pending. '
    'Return only the exact typed review JSON. APPROVE means this delivery is a credible candidate '
    'for this work, not that the full goal or runtime behavior has passed. '
    'Do not demand another declared work item from this delivery. Do reject missing behavior promised by THIS work. '
    'current_candidate_edits is cumulative original-to-current content on the work paths; it already includes the last delivery. '
    'current_candidate_sources are the owner-assembled candidate, not the captured input before that delivery. '
    'An unpublished candidate is retained code; do not demand a target-disk write from this intermediate role. '
    'CSS names, comments, styles and an invented symbol alone do not establish an interaction. '
    'Distinguish a concrete implementation gap from an unobserved input. '
    'Do not infer absence from an incomplete source excerpt. No tools, proof or write authority.')
SYSTEM += (' Current_source_acquisitions are literal current bytes; observed_checks cover only their listed cases. '
    'current_candidate_windows are literal POSTIMAGE windows at the edited locations. '
    'old_text and context_before/context_after in a diff are ORIGINAL bytes, never current UI or remaining code. '
    'Reassess a historical opinion with new material; new input is not approval.')
INSTRUCTION=('Review CURRENT cumulative sources/edits ONLY for work.paths vs work.description. '
    'Full goal/criteria constrain; other_declared_work may be pending, never this scope blocker. '
    'JSON {verdict:APPROVE|REJECT|NEEDS_EVIDENCE,summary:string,findings:[string],blocking_issues:[string],unverified:[string]}. '
    'APPROVE: this work credible, blockers/gaps empty; findings may be positive. '
    'selected_source=before worker; complete=true=exact text; content_read=UNREAD index, not empty code. New-file input may be empty. '
    'patch_delta_paths=this call; retained_changed_paths=all retained. Unequal lists are not a delivery mismatch. Do not demand fabricated edits to equalize them. '
    'NO_CHANGES preserves earlier proposals. Siblings are read-only; partial input cannot prove absence. '
    'Plans/comments/classes do not implement event-handler-state behavior. '
    'metadata_reads are UNREAD. No proof/effects. Final tests, whole-goal review and publication are later gates.')
READ_INSTRUCTION=(' If current bytes/reference are unread or partial, return ONLY {read:{pointer,offset?,limit?<=1500}} '
    'using an exact retained read address. Read before judging; an incomplete window cannot prove missing behavior. '
    'A read is input, never an approval or a completed test.')
SAAS_INSTRUCTION=('Assess CURRENT postimage vs work.description/paths; full goal/criteria constrain. '
    'JSON {verdict:APPROVE|REJECT|NEEDS_EVIDENCE,summary,findings:[],blocking_issues:[],unverified:[]}. '
    'APPROVE needs empty blockers/gaps. Other work may be pending. Patch delta differs from cumulative retained paths. '
    'Only shown windows are known; unread/incomplete code cannot prove absence. Preimages are historical. '
    'Interaction needs actual handler/state behavior. Credible candidate is not tested goal, publication or authority.')


def enabled(state):
    from .problem_generation import enabled
    return enabled(state)


def binding(state,work,attempt):
    return {'work_id':work['id'],'work_digest':digest(work),'worker_observation_ref':attempt['id'],
        'worker_fact_digest':attempt.get('fact_digest'),'artifact_id':work['artifact_id'],
        'candidate_digest':digest(state['artifacts'].get(work['artifact_id'])),
        'goal_digest':digest(state['goal']),'criteria_digest':digest(state['criteria']),
        'source_pins_digest':digest(state['source_pins']),
        'review_material_digest':material(state,work)['basis_digest'],'authority_effect':'NONE'}


def assessment(state,work,attempt):
    row=(state.get('source_workflow') or {}).get('work_assessments',{}).get(attempt['id'])
    if not row:return None
    bound=row['binding']
    # A sibling may subsequently change the shared draft. This is an opinion
    # about this attempt, not proof about those later bytes; final checks are
    # still mandatory. A retry or work revision has a different identity.
    if (bound.get('work_digest')!=digest(work) or bound.get('worker_fact_digest')!=attempt.get('fact_digest')
            or bound.get('goal_digest')!=digest(state['goal'])
            or bound.get('criteria_digest')!=digest(state['criteria'])):return None
    # A negative opinion about an assembled draft must be reconsidered after
    # that draft changes, including newly delivered sibling input. It is not
    # approval: pending() requires a fresh bound critique. The original call
    # and observation remain in the journal. Same bytes never retry here.
    if ((row.get('value') or {}).get('verdict') in {'REJECT','NEEDS_EVIDENCE'}
            and bound.get('candidate_digest')!=digest(state['artifacts'].get(work['artifact_id']))):
        return None
    if (not row.get('approved_for_work_candidate')
            and bound.get('review_material_digest') is not None
            and bound.get('review_material_digest') != material(state, work)['basis_digest']):
        return None
    return deepcopy(row)


def pending(state):
    if not enabled(state):return None
    from .problem_generation import attempt
    for work in (state.get('goal_agenda') or {}).get('obligations',[]):
        if work['kind']!='IMPLEMENTATION' or not work.get('paths'):continue
        found=attempt(state,work)
        if (found and found['result'].get('status')=='NO_CHANGES_PROPOSED'
                and not state.get('artifacts',{}).get(work['artifact_id'])):
            # No candidate exists to critique. This is an acquisition/design
            # gap for the coordinator, not a broken current-candidate binding
            # and never approval or completion of the declared work.
            continue
        if (found and found['result'].get('status') in {'PROPOSED','NO_CHANGES_PROPOSED'}
                and not found['result'].get('needs') and assessment(state,work,found) is None):
            return work,found
    return None


def feedback(row):
    return {key:deepcopy(row[key]) for key in ('value','failure','call_id','provider','epistemic_class','qualification') if key in row}


def candidate_windows(state, work, *, budget=2400):
    """Bounded postimages at changed offsets, including on minified lines.

    Original-coordinate deltas are rebased in order. A window is copied only
    from the current artifact with the matching delta hash. Omitted regions
    are indexed explicitly; these automatic views are not source.read pages.
    """
    from hashlib import sha256
    from .problem_context import child
    artifact=state.get('artifacts',{}).get(work['artifact_id'],{})
    changes=artifact.get('value',{}).get('changes',[]) if artifact.get('kind')=='SOURCE_CHANGES' else []
    deltas={r['path']:r for r in (state.get('source_workflow') or {}).get('original_delta',[])}
    selected=[]
    for index,row in enumerate(changes):
        if row['path'] not in work.get('paths',[]):continue
        text=row['content'];pin=sha256(text.encode()).hexdigest();delta=deltas.get(row['path'],{})
        if delta.get('candidate_sha256')!=pin:continue
        shift=0;regions=[]
        for edit in sorted(delta.get('edits',[]),key=lambda e:e['start_offset']):
            lo=edit['start_offset']+shift;hi=lo+len(edit['new_text'])
            if not 0<=lo<=hi<=len(text) or text[lo:hi]!=edit['new_text']:break
            regions.append((lo,hi))
            shift+=len(edit['new_text'])-(edit['end_offset']-edit['start_offset'])
        else:
            for lo,hi in regions:selected.append((index,row,pin,lo,hi))
    if not selected:return []
    # At most eight windows; all other regions retain exact owner reads.
    width=max(1,budget//min(8,len(selected)));out=[]
    for number,(index,row,pin,lo,hi) in enumerate(selected):
        text=row['content'];reference=child('/artifacts',work['artifact_id'])+'/value/changes/'+str(index)+'/content'
        item={'path':row['path'],'sha256':pin,'content_read':reference,'changed_start':lo,'changed_end':hi,
            'basis':'CURRENT_POSTIMAGE;NOT_OLD_DIFF_CONTEXT;NOT_BEHAVIOR_PROOF'}
        if number<8:
            start=max(0,lo-max(0,(width-(hi-lo))//2));end=min(len(text),start+width)
            item.update(start_offset=start,end_offset=end,content=text[start:end],
                complete_changed_region=start<=lo and end>=hi,complete_file=start==0 and end==len(text))
        else:item['delivery']='INDEX_ONLY;WINDOW_BUDGET;READ_CURRENT_CANDIDATE'
        out.append(item)
    return out


def packet(state,work,attempt,worker_binding):
    from .problem_context import child
    result=attempt['result'];edits=deepcopy(result.get('proposal_edits',[]))
    value={'goal':state['goal'],'frozen_criteria':deepcopy(state['criteria']),
        'operator_context':deepcopy(state['context'].get('operator_context',{})),
        'work':deepcopy(work),'worker_delivery':{key:deepcopy(result[key]) for key in
            ('status','needs','qualification') if key in result},
        'proposal_edits':edits,
        'selected_inputs':[{key:deepcopy(f[key]) for key in
            ('path','start_offset','end_offset','start_line','end_line','total_lines') if key in f}
            for f in worker_binding.get('files',[])],
        'qualification':'INTERMEDIATE_MODEL_OPINION;NOT_CHECK_OR_COMPLETION;SIBLING_WORK_MAY_BE_PENDING'}
    value['worker_delivery']['patch_delta_paths']=deepcopy(result.get('changed_paths',[]))
    if worker_binding.get('context_input_windows'):
        value['reference_input_reads']=[{key:deepcopy(row[key])for key in
            ('path','sha256','start_offset','end_offset','context_ref')if key in row}
            for row in worker_binding['context_input_windows']]
    if attempt.get('id'):
        value['worker_delivery']['receipt_read']=child('/observations',attempt['id'])+'/result'
    value['other_declared_work']=[{key:deepcopy(row[key]) for key in ('id','description','paths')}
        for row in (state.get('goal_agenda') or {}).get('obligations',[])
        if row.get('kind')=='IMPLEMENTATION' and row.get('paths') and row['id']!=work['id']
        and row.get('artifact_id')==work['artifact_id']]
    cumulative=(state.get('source_workflow') or {}).get('original_delta',[])
    value['current_candidate_edits']=[deepcopy(row) for row in cumulative if row['path'] in work['paths']]
    # Small exact postimages prevent an empty CREATE input from being mistaken
    # for an empty delivered file. Large automatic views are openly indexed,
    # never clipped or promoted to read coverage. Existing before/after edits
    # and exact captured surrounding input remain available for scoped review.
    from hashlib import sha256
    artifact=state.get('artifacts',{}).get(work['artifact_id'],{})
    changes=artifact.get('value',{}).get('changes',[]) if artifact.get('kind')=='SOURCE_CHANGES' else []
    changed=[(index,row) for index,row in enumerate(changes) if row['path'] in work['paths']]
    per_file=1600//max(1,len(changed));current=[]
    for index,row in changed:
        content=row['content'];reference=child('/artifacts',work['artifact_id'])+'/value/changes/'+str(index)+'/content'
        entry={'path':row['path'],'characters':len(content),'sha256':sha256(content.encode()).hexdigest(),
            'content_read':reference,'complete':len(content)<=per_file,
            'basis':'OWNER_ASSEMBLED_CURRENT_CANDIDATE;NOT_PUBLICATION_OR_BEHAVIOR_PROOF'}
        if entry['complete']:entry['content']=content
        current.append(entry)
    value['current_candidate_sources']=current
    indexed={row['path'] for row in current if not row['complete']}
    if indexed:
        value['current_candidate_windows']=[row for row in candidate_windows(state,work) if row['path'] in indexed]
    related=[(index,row) for index,row in enumerate(changes) if row['path'] not in work['paths']]
    peer_limit=1600//max(1,len(related));peers=[]
    for index,row in related:
        content=row['content'];entry={'path':row['path'],'characters':len(content),
            'sha256':sha256(content.encode()).hexdigest(),'read_only':True,
            'content_read':child('/artifacts',work['artifact_id'])+'/value/changes/'+str(index)+'/content',
            'complete':len(content)<=peer_limit}
        if entry['complete']:entry['content']=content
        peers.append(entry)
    value['related_candidate_sources']=peers
    value['candidate_state'] = {
        'retained_changed_paths': [row['path'] for row in changes],
        'scoped_changed_paths': [row['path'] for _,row in changed],
        'retained_artifact_digest': digest(artifact) if artifact else None,
        'retained_work_paths_outside_patch':[row['path'] for _,row in changed
            if row['path'] not in result.get('changed_paths',[])],
        'delivery_semantics': 'PATCH_DELTA_PATHS_ARE_INCREMENTAL;RETAINED_PATHS_ARE_CUMULATIVE;UNCHANGED_RETAINED_FILES_NEED_NO_NEW_EDIT',
        'publication': 'NOT_APPLIED', 'behavior_verification': 'SEPARATE_REQUIRED_GATE'}
    # A literal edit alone cannot show which surrounding behavior is already
    # present. Deliver the exact bounded source the worker actually received,
    # including for a patch, rather than invite the critic to infer absence
    # from an edit-only view. Ranges remain explicit; no source is clipped.
    value['selected_source']=[{'basis':'CAPTURED_INPUT_BEFORE_THIS_WORKER;NOT_CURRENT_CANDIDATE',
        **{key:deepcopy(f[key]) for key in
        ('path','content','start_offset','end_offset','start_line','end_line','total_lines') if key in f}}
        for f in worker_binding.get('files',[])]
    acquired = material(state, work)
    if acquired['source_acquisitions']:
        value['current_source_acquisitions'] = acquired['source_acquisitions']
    if acquired['observed_checks']:
        value['observed_checks'] = acquired['observed_checks']
    previous = (state.get('source_workflow') or {}).get('work_assessments', {}).get(attempt.get('id'))
    if (previous and not previous.get('approved_for_work_candidate')
            and previous.get('binding', {}).get('review_material_digest') is not None
            and previous['binding']['review_material_digest'] != acquired['basis_digest']):
        value['previous_assessment'] = feedback(previous)
        value['previous_assessment']['delivery'] = 'HISTORICAL_OPINION;REASSESS_WITH_CURRENT_LITERAL_INPUT;NOT_PROOF'
    return value


def compact_packet(state,supplied):
    """Index repeated owner hashes; preserve every literal source and edit.

    Only the exact current owner candidate may use this representation.
    Hash equality/currentness remains a gate on the private review binding,
    before admission and after the opinion. No source or verdict is inferred.
    """
    from .problem_context import child
    from .store import canonical
    value=deepcopy(supplied);work=value.get('work') or {};key=work.get('artifact_id')
    artifact=state.get('artifacts',{}).get(key)
    if (not artifact or artifact.get('kind')!='SOURCE_CHANGES'
            or value.get('goal')!=state['goal'] or value.get('frozen_criteria')!=state['criteria']
            or (value.get('candidate_state') or {}).get('retained_artifact_digest')!=digest(artifact)):
        return value
    sources={row['path']:row['content'] for row in artifact['value']['changes']}
    for field in ('current_candidate_sources','related_candidate_sources'):
        for row in value.get(field,[]):
            text=sources.get(row.get('path'))
            if row.get('complete') is True and type(text) is str and row.get('content')==text:
                row.pop('sha256',None);row.pop('basis',None)
    retained={row['path']:row for row in (state.get('source_workflow') or {}).get('original_delta',[])}
    for row in value.get('current_candidate_edits',[]):
        if row.get('path') in retained and canonical(row)==canonical(retained[row['path']]):
            row.pop('original_sha256',None);row.pop('candidate_sha256',None)
    value['candidate_state'].pop('retained_artifact_digest')
    value['metadata_reads']={'artifact':child('/artifacts',key),'original_delta':'/problem/source_workspace/original_delta'}
    return value


def current_packet(state, supplied):
    """Current code is the review subject; historical bytes remain indexed.

    The retained packet/deltas/worker receipt remain lossless. Repeating the
    original hunk as if it were current source led a critic to reject a
    correctly deleted label. Automatic preimages are metadata here, never
    silently changed into current input or missing-code evidence.
    """
    from .problem_context import child
    value=deepcopy(supplied);work=value.get('work') or {};key=work.get('artifact_id')
    artifact=state.get('artifacts',{}).get(key)
    if (not artifact or artifact.get('kind')!='SOURCE_CHANGES'
            or (value.get('candidate_state') or {}).get('retained_artifact_digest')!=digest(artifact)):
        raise ValueError('PROBLEM_WORK_REVIEW_CURRENT_BINDING_REQUIRED')
    previous=value.pop('selected_source',[])
    value.pop('proposal_edits',None);value.pop('current_candidate_edits',None)
    value['historical_input_index']={
        'basis':'UNREAD_PREIMAGES;NOT_CURRENT_SOURCE;DO_NOT_INFER_REMAINING_CODE',
        'selected_ranges':[{key:deepcopy(row[key]) for key in
            ('path','start_offset','end_offset','start_line','end_line','total_lines') if key in row}
            for row in previous],
        'original_delta_read':'/problem/source_workspace/original_delta',
        'worker_receipt_read':value['worker_delivery'].get('receipt_read'),
        'current_artifact_read':child('/artifacts',key)}
    from .problem_perception import anchors
    from hashlib import sha256
    structure=[]
    for row in artifact['value']['changes']:
        if row['path'] not in work.get('paths',[]):continue
        text=row['content'];lines=text.splitlines()
        for anchor in anchors(text,row['path'])[:2]:
            read=anchor['read'];line=lines[read['start_line']-1];offset=read['offset']
            structure.append({'path':row['path'],'sha256':sha256(text.encode()).hexdigest(),'tag':anchor['tag'],
                'source_read':{**read,'artifact_id':key},'content':line[offset:offset+min(700,read['limit'])],
                'basis':'CURRENT_SOURCE_CONSTRUCTOR_WINDOW;NOT_RUNTIME_PROOF'})
    if structure:value['current_source_structure']=structure
    value['review_subject']='CURRENT_POSTIMAGE_AND_CURRENT_ACQUISITIONS;HISTORICAL_DIFF_IS_UNREAD'
    return value


def _current(state,bound):
    work=next((r for r in (state.get('goal_agenda') or {}).get('obligations',[]) if r['id']==bound['work_id']),None)
    from .problem_generation import attempt
    observed=attempt(state,work) if work else None
    if not observed or binding(state,work,observed)!=bound:
        raise ConflictError('PROBLEM_WORK_REVIEW_INPUT_CHANGED')
    return observed


def retain_failure(state,bound,result,*,call_id,provider):
    observed=_current(state,bound)
    row={'binding':deepcopy(bound),'failure':deepcopy(result),'approved_for_work_candidate':False,
        'call_id':call_id,'provider':provider,'epistemic_class':'OBS','authority_effect':'NONE',
        'qualification':'REVIEW_UNAVAILABLE;NO_MODEL_ASSESSMENT;NO_PROOF_OR_AUTHORITY'}
    state['source_workflow'].setdefault('work_assessments',{})[observed['id']]=row
    return deepcopy(row)


def retain(state,bound,value,*,call_id,provider):
    observed=_current(state,bound)
    validate(value,problem_review.schema(),'work_review')
    review=deepcopy(value)
    approved=(review['verdict']=='APPROVE' and not review['blocking_issues'] and not review['unverified'])
    row={'binding':deepcopy(bound),'value':review,'approved_for_work_candidate':approved,
        'call_id':call_id,'provider':provider,'epistemic_class':'INFER','authority_effect':'NONE',
        'qualification':'WORK_CANDIDATE_OPINION;NOT_GOAL_EVIDENCE_OR_PUBLICATION_REVIEW'}
    state['source_workflow'].setdefault('work_assessments',{})[observed['id']]=row
    return deepcopy(row)
