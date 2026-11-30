"""Verified coordinates for a rejected draft; never source or effect authority.

Original source requirements and owner pins stay immutable. A new program may
translate their coordinates through archived exact, verified edit spans once,
before its revision workers run. Later dependency drift retains the usual gate.
"""
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace

from .development_worker import WorkerInputError
from .store import ConflictError, digest

POLICY = 'VERIFIED_CANDIDATE_RANGES_V1'


def contract():
    return {'schema':'lion.revision-source-contract/v1','policy':POLICY,
        'basis':'ORIGINAL_OWNER_PINS_TO_VERIFIED_REJECTED_CANDIDATE',
        'coordinates':'EXACT_VERIFIED_ANCHOR_REPLACEMENTS;PHYSICAL_CR_LF_LINES',
        'boundaries':'NO_CROSSING_REPLACEMENT;NO_EMPTY_OR_ROUNDED_RANGE',
        'qualified_symbols':'EXISTING_UNIQUE_SYMBOL_REBINDING;RETAIN_ORIGINAL_NUMERIC_HINTS_IN_RECEIPTS',
        'application':'ONCE_BEFORE_REVISION;LATER_TASK_DRIFT_REMAINS_GATED',
        'retention':'ORIGINAL_REQUIREMENTS_AND_MAPPING_RECEIPTS',
        'authority_effect':'NONE','source_write_count':0}


class RevisionSourceGap(WorkerInputError):
    pass


def _gap(reason, need=None):
    row=deepcopy(need or {})
    if row:row['reason']=reason
    return RevisionSourceGap({'schema':'lion.revision-source-gap/v1','status':'DEFER',
        'reason':'FLEET_REVISION_SOURCE_MAPPING_UNAVAILABLE','mapping_reason':reason,
        'needs':[row] if row else [],'authority_effect':'NONE','external_send_count':0,
        'next_step':'Zachowano kandydata i oryginalny zakres. Wskaż jednoznaczny zakres lub symbol dla odrębnego programu; nie zgaduj współrzędnych.'})


def _sha(text):return sha256(text.encode('utf-8')).hexdigest()


def _line_offsets(text):
    from .development_sources import _source_lines
    out=[0]
    for line in _source_lines(text):out.append(out[-1]+len(line))
    return out


def project_range(before, after, spans, start_line, end_line):
    """Translate whole lines through exact nonoverlapping replacement spans.

    A boundary inside replaced text has no proven image. Do not interpolate it
    or round it outwards into code outside the original requirement.
    """
    offsets=_line_offsets(before)
    if (type(start_line)is not int or type(end_line)is not int
            or not 1<=start_line<=end_line<len(offsets)):
        raise _gap('REVISION_ORIGINAL_RANGE_INVALID')
    ordered=sorted(spans,key=lambda span:span[0]);previous=-1
    for lo,hi,replacement in ordered:
        if (type(lo)is not int or type(hi)is not int or not 0<=lo<hi<=len(before)
                or lo<previous or type(replacement)is not str):
            raise ConflictError('REVISION_SOURCE_EDIT_SPANS_CHANGED')
        previous=hi
    reconstructed=before
    for lo,hi,replacement in reversed(ordered):
        reconstructed=reconstructed[:lo]+replacement+reconstructed[hi:]
    if reconstructed!=after:raise ConflictError('REVISION_SOURCE_POSTIMAGE_CHANGED')
    lo,hi=offsets[start_line-1],offsets[end_line]
    if any(a<lo<b or a<hi<b for a,b,_ in ordered):
        raise _gap('REVISION_RANGE_BOUNDARY_INSIDE_REPLACEMENT')
    mapped_lo=lo+sum(len(text)-(b-a) for a,b,text in ordered if b<=lo)
    mapped_hi=hi+sum(len(text)-(b-a) for a,b,text in ordered if b<=hi)
    if mapped_lo>=mapped_hi:raise _gap('REVISION_REQUIRED_RANGE_REMOVED')
    new_offsets=_line_offsets(after)
    if mapped_lo not in new_offsets or mapped_hi not in new_offsets:
        raise _gap('REVISION_RANGE_NO_LONGER_ALIGNS_TO_PHYSICAL_LINES')
    return {'start_line':new_offsets.index(mapped_lo)+1,'end_line':new_offsets.index(mapped_hi),
        'before_offsets':[lo,hi],'after_offsets':[mapped_lo,mapped_hi]}


def _archive(run):
    if (run.get('candidate_round')!=2 or run.get('repair_policy')!='FINITE_REVIEW_REPAIR_V2'
            or len(run.get('candidate_history',[]))!=1):
        raise ConflictError('REVISION_SOURCE_REJECTED_ARCHIVE_REQUIRED')
    history=deepcopy(run['candidate_history'][0]);feedback=run.get('repair_feedback') or {}
    if history.get('candidate_round')!=1 or not history.get('tasks'):
        raise ConflictError('REVISION_SOURCE_ARCHIVE_ROUND_CHANGED')
    changes=history.get('candidate_changes');package=history.get('review_package') or {}
    review=history.get('saas_review') or {};behavior=history.get('behavior_verification') or {}
    data=package.get('data') or {}
    if (type(changes)is not list or not changes or feedback.get('policy')!='FINITE_REVIEW_REPAIR_V2'
            or feedback.get('candidate_round')!=2 or feedback.get('candidate_digest')!=digest(changes)
            or package.get('digest')!=digest(data) or feedback.get('previous_review_digest')!=package.get('digest')
            or review.get('review_digest')!=package.get('digest') or review.get('request_id')!=run['id']
            or data.get('request_id')!=run['id'] or data.get('candidate_round')!=1
            or data.get('behavior_evidence')!=behavior or feedback.get('review')!=review):
        raise ConflictError('REVISION_SOURCE_REVIEW_CANDIDATE_CHANGED')
    evidence=behavior
    obligations=(data.get('plan_verification') or {}).get('obligations',[])
    if behavior.get('status')!='FAIL' and any(row.get('status')=='FAIL' for row in obligations):
        evidence={'status':'FAIL','policy':'EXPLICIT_VERIFICATION_BINDINGS_V1',
            'findings':['Sprawdzenie '+row['requirement'].get('capability','')+' zakończone FAIL' for row in obligations if row.get('status')=='FAIL'],
            'cases':[row for row in obligations if row.get('status')=='FAIL'],
            'candidate_digest':digest(changes)}
    if (feedback.get('behavior')!=evidence or feedback.get('feedback_digest')!=digest({
            'review':review,'behavior':evidence,'review_package_digest':package['digest']})
            or not(review.get('verdict')=='REJECT' or evidence.get('status')=='FAIL')):
        raise ConflictError('REVISION_SOURCE_REJECTION_EVIDENCE_CHANGED')
    return history


def _bundle(fleet, run, history):
    archived=history.get('change_bundle') or {}
    artifact=fleet.o.registry.get(archived.get('id'))['artifact']
    actual={**deepcopy(artifact.get('payload') or {}),'id':artifact['id'],
        'revision':artifact['revision'],'artifact_digest':artifact['digest']}
    if (artifact.get('kind')!='FUNCTIONAL_CHANGE_BUNDLE' or actual!=archived
            or actual.get('status')!='PLANNED' or actual.get('source_root_binding')!=run['source_root_binding']
            or actual.get('receipts') or actual.get('restore_receipts')):
        raise ConflictError('REVISION_SOURCE_OWNER_BUNDLE_CHANGED')
    wanted={c['path']:c for c in history['candidate_changes']};seen=set()
    for step in actual.get('steps',[]):
        path=step.get('path');change=wanted.get(path)
        preview=step.get('preview',{}).get('files',[])
        if (path in seen or change is None or step.get('expected_sha256')!=change['expected_sha256']
                or len(preview)!=1 or preview[0].get('path')!=path
                or preview[0].get('before_sha256')!=change['expected_sha256']
                or preview[0].get('after_sha256')!=_sha(change['content'])):
            raise ConflictError('REVISION_SOURCE_OWNER_PREVIEW_CHANGED')
        seen.add(path)
    if seen!=set(wanted):raise ConflictError('REVISION_SOURCE_OWNER_SCOPE_CHANGED')
    proof=(history['review_package']['data'].get('plan_verification') or {})
    if proof and (proof.get('candidate_digest')!=digest(history['candidate_changes'])
            or proof.get('bundle_digest')!=actual['artifact_digest']):
        raise ConflictError('REVISION_SOURCE_CHECK_BINDING_CHANGED')
    return {'id':actual['id'],'revision':actual['revision'],'digest':actual['artifact_digest']}


def _stored_result(run, result):
    value=deepcopy(result)
    if run.get('context_policy')=='PINNED_SOURCE_WINDOWS_V1':
        value['changes']=[{key:item for key,item in change.items() if key!='content'}|
            {'after_sha256':_sha(change['content']),'bytes':len(change['content'].encode('utf-8'))}
            for change in result['changes']]
    return value


def prepare_revision_sources(fleet, run):
    """Revalidate archived units and derive immutable revision input receipts."""
    history=_archive(run);baseline=deepcopy(run.get('source_baseline') or {})
    pins={pin['path']:pin['sha256'] for pin in run['source_pins']}
    if (not baseline or len(pins)!=len(run['source_pins']) or set(baseline)!=set(pins)
            or any(_sha(text)!=pins[path] for path,text in baseline.items())):
        raise ConflictError('REVISION_SOURCE_BASELINE_CHANGED')
    plan=run.get('result') or {};specs={task['id']:task for task in plan.get('worker_tasks',[])}
    if not specs or len(specs)!=len(plan.get('worker_tasks',[])) or set(specs)!=set(history['tasks']):
        raise ConflictError('REVISION_SOURCE_TASK_SCOPE_CHANGED')
    original=deepcopy(run.get('task_source_requirements') or {})
    if set(original)!=set(specs):raise ConflictError('REVISION_SOURCE_REQUIREMENT_SCOPE_CHANGED')
    from .development_coordination import normalize_needs
    for key,spec in specs.items():
        expected=[{field:value for field,value in need.items() if field!='need_id'}
            for need in normalize_needs(spec.get('source_requirements',[]),run)]
        if original[key]!=expected:raise ConflictError('REVISION_SOURCE_ORIGINAL_REQUIREMENTS_CHANGED')
    projected=deepcopy(run);projected.update(candidate_round=1,tasks=deepcopy(history['tasks']),candidate_history=[])
    projected.pop('repair_feedback',None);projected.pop('revision_source_context',None)
    owner=SimpleNamespace(_load=lambda identifier:{'payload':projected} if identifier==run['id'] else (_ for _ in ()).throw(KeyError(identifier)))
    facade=SimpleNamespace(o=owner,child_order=fleet.child_order)
    files=dict(baseline);done=set();events=[];task_proofs={}
    from .development_worker_frames import revalidate_task
    from .source_anchor_encoding import resolve_anchor
    while len(done)<len(specs):
        ready=[key for key,spec in specs.items() if key not in done and set(spec['depends_on'])<=done]
        if not ready:raise ConflictError('REVISION_SOURCE_TASK_DAG_CHANGED')
        for key in ready:
            task=projected['tasks'][key];spec=specs[key]
            if task.get('state')!='PROPOSED' or task.get('spec')!=spec:
                raise ConflictError('REVISION_SOURCE_TASK_PROPOSAL_CHANGED')
            checkpoint=task.get('worker_output') or {}
            if not checkpoint.get('complete'):raise ConflictError('REVISION_SOURCE_COMPLETE_FRAME_PROOF_REQUIRED')
            child,order=fleet.child_order(projected,spec,files)
            restored=revalidate_task(facade,projected,key,files,child,order)
            if restored is None or _stored_result(projected,restored)!=task.get('result'):
                raise ConflictError('REVISION_SOURCE_ARCHIVED_RESULT_CHANGED')
            draft=dict(files)
            for frame in checkpoint['frames']:
                grouped={}
                for edit in frame['generated']['output']['changes']:
                    path=edit['path'];old,new,_=resolve_anchor(draft[path],edit['old_text'],edit['new_text'],
                        allow_crlf=run.get('context_policy')=='PINNED_SOURCE_WINDOWS_V1')
                    at=draft[path].index(old)
                    grouped.setdefault(path,[]).append((at,at+len(old),new))
                for path,spans in grouped.items():
                    before=draft[path];after=before
                    for lo,hi,text in sorted(spans,reverse=True):after=after[:lo]+text+after[hi:]
                    events.append({'task_id':key,'frame':frame['ordinal'],'path':path,
                        'before':before,'after':after,'spans':spans})
                    draft[path]=after
            expected=dict(files)
            for change in restored['changes']:expected[change['path']]=change['content']
            if draft!=expected:raise ConflictError('REVISION_SOURCE_FRAME_CHAIN_CHANGED')
            files=draft;done.add(key);task_proofs[key]={'spec_digest':digest(spec),
                'checkpoint_digest':digest(checkpoint),'result_digest':digest(task['result'])}
    changes=history['candidate_changes'];candidate=dict(baseline);seen=set()
    for change in changes:
        path=change.get('path')
        if path not in baseline or path in seen or change.get('expected_sha256')!=pins[path] or type(change.get('content'))is not str:
            raise ConflictError('REVISION_SOURCE_CANDIDATE_SCOPE_CHANGED')
        seen.add(path);candidate[path]=change['content']
    if candidate!=files:raise ConflictError('REVISION_SOURCE_AGGREGATE_CANDIDATE_CHANGED')
    if history['review_package']['data'].get('files')!=[fleet.review_file(run,change) for change in changes]:
        raise ConflictError('REVISION_SOURCE_REVIEW_FILES_CHANGED')
    bundle=_bundle(fleet,run,history)
    mapped={};receipts={}
    from .development_sources import source_windows
    for key,spec in specs.items():
        mapped[key]=[];receipts[key]=[]
        for requirement in original.get(key,[]):
            need=deepcopy(requirement);path=need.get('path')
            if need.get('kind')!='READ_RANGE' or path not in spec['order']['source_refs'] or path not in baseline:
                raise ConflictError('REVISION_SOURCE_REQUIREMENT_SCOPE_CHANGED')
            if need.get('sha256')!=pins[path]:raise _gap('REVISION_REQUIREMENT_BASELINE_CHANGED',need)
            before_view=source_windows(path,baseline[path],'',0,[need],pins[path],infer_requirements=False)
            if before_view['unresolved_requirements']:raise _gap('REVISION_ORIGINAL_REQUIREMENT_UNAVAILABLE',need)
            # An owner symbol already has a separate established transition:
            # on source drift, normalize_needs resolves that exact declaration
            # against current bytes and discards its old locational hints.
            # Preserve the whole original need in the receipt. A separate
            # absolute READ_RANGE record remains a separate mapped obligation.
            symbolic=bool(need.get('symbol'))
            trace=[]
            for event in events:
                if event['path']!=path:continue
                if 'start_line' in need and not symbolic:
                    try:bounds=project_range(event['before'],event['after'],event['spans'],need['start_line'],need['end_line'])
                    except RevisionSourceGap as error:raise _gap(error.detail['mapping_reason'],requirement) from error
                    need.update(start_line=bounds['start_line'],end_line=bounds['end_line'])
                else:bounds=None
                trace.append({'task_id':event['task_id'],'frame':event['frame'],
                    'preimage_sha256':_sha(event['before']),'postimage_sha256':_sha(event['after']),
                    'spans':[{'start_offset':lo,'end_offset':hi,'replacement_characters':len(text),
                        'replacement_sha256':_sha(text)} for lo,hi,text in event['spans']],
                    'coordinates':bounds})
            candidate_sha=_sha(files[path])
            if symbolic:
                need=normalize_needs([need],{'source_pins':[{'path':path,'sha256':candidate_sha}]})[0]
                need={field:value for field,value in need.items() if field!='need_id'}
            else:need['sha256']=candidate_sha
            after_view=source_windows(path,files[path],'',0,[need],need['sha256'],infer_requirements=False)
            if after_view['unresolved_requirements']:raise _gap('REVISION_MAPPED_REQUIREMENT_UNAVAILABLE',requirement)
            mapped[key].append(need);receipts[key].append({'original':deepcopy(requirement),
                'mapped':deepcopy(need),'transitions':trace})
    context={'schema':'lion.revision-source-context/v1','policy':POLICY,'contract_digest':digest(contract()),
        'owner_id':run['id'],'candidate_round':2,'baseline_pins':pins,
        'candidate_pins':{path:_sha(text) for path,text in files.items()},
        'candidate_digest':digest(changes),'archive_digest':digest(history),
        'feedback_digest':run['repair_feedback']['feedback_digest'],'bundle':bundle,
        'original_requirements_digest':digest(original),'task_proofs':task_proofs,
        'task_requirements':mapped,'task_receipts':receipts,'authority_effect':'NONE','source_write_count':0}
    context['digest']=digest(context)
    return context


def requirements_for(run, spec):
    context=run.get('revision_source_context') or {}
    if (run.get('revision_source_policy')!=POLICY or run.get('revision_source_contract')!=contract()
            or context.get('digest')!=digest({key:value for key,value in context.items() if key!='digest'})
            or context.get('original_requirements_digest')!=digest(run.get('task_source_requirements') or {})
            or context.get('candidate_digest')!=run.get('repair_feedback',{}).get('candidate_digest')
            or context.get('task_proofs',{}).get(spec['id'],{}).get('spec_digest')!=digest(spec)):
        raise ConflictError('REVISION_SOURCE_CONTEXT_CHANGED')
    return deepcopy(context['task_requirements'][spec['id']])


def bind_revision_context(fleet, run, files):
    """Reacquire the exact archive once before any current-round task runs."""
    if run.get('revision_source_policy')!=POLICY or run.get('revision_source_contract')!=contract():
        raise ConflictError('REVISION_SOURCE_CONTRACT_CHANGED')
    old=run;stored=run.get('revision_source_context')
    if stored and stored.get('owner_id')!=run['id']:
        # Saved continuation frames may themselves need a distinct successor.
        # Follow only their immutable owner links, with the same bounded depth
        # as carried frame reconstruction. The proof still belongs to the
        # original rejected candidate; a new id cannot manufacture a new basis.
        from .development_worker_continuation import _parent_binding
        seen={run['id']}
        for _ in range(16):
            if (old.get('revision_source_policy')!=POLICY
                    or old.get('revision_source_contract')!=contract()
                    or old.get('revision_source_context')!=stored):
                raise ConflictError('REVISION_SOURCE_PARENT_CONTEXT_CHANGED')
            parent=old.get('worker_parent') or {}
            if parent.get('id') in seen:raise ConflictError('REVISION_SOURCE_PARENT_LINEAGE_LIMIT')
            try:
                record=fleet.o._load(parent.get('id'))
                if record['payload']['id']!=record['id'] or _parent_binding(record)!=parent:
                    raise ConflictError('REVISION_SOURCE_PARENT_CHANGED')
            except (KeyError,TypeError):raise ConflictError('REVISION_SOURCE_PARENT_CHANGED') from None
            old=deepcopy(record['payload']);seen.add(old['id'])
            if old['id']==stored.get('owner_id'):break
        else:raise ConflictError('REVISION_SOURCE_PARENT_LINEAGE_LIMIT')
    expected=prepare_revision_sources(fleet,old)
    if stored and stored!=expected:raise ConflictError('REVISION_SOURCE_CONTEXT_CHANGED')
    if {path:_sha(files[path]) for path in expected['candidate_pins']}!=expected['candidate_pins']:
        raise ConflictError('REVISION_SOURCE_DRAFT_CHANGED')
    return expected


def validate_saved_revision_preflight(fleet, run):
    if (run.get('revision_source_policy') or run.get('candidate_round')!=2 or run.get('state')!='NEEDS_SOURCE'
            or run.get('worker_stage')!='CONTEXT_PREFLIGHT' or run.get('reason')!='FLEET_REQUIRED_SOURCE_RANGE_UNAVAILABLE'):
        raise ConflictError('REVISION_SOURCE_EXACT_PREFLIGHT_STOP_REQUIRED')
    waiting=[]
    for key,task in (run.get('tasks') or {}).items():
        if task.get('state')=='WAITING_INPUT':
            cp=task.get('worker_output') or {}
            if (cp.get('state')!='READY' or cp.get('complete') is not False or cp.get('frames')!=[]
                    or cp.get('attempts')!=[] or cp.get('active_attempt') or cp.get('total_final_bytes')!=0
                    or task.get('result') or task.get('failure')):
                raise ConflictError('REVISION_SOURCE_UNSENT_FRAME_PROOF_REQUIRED')
            waiting.append(key)
        elif task.get('state')!='QUEUED' or task.get('admitted_unix') or task.get('worker_output'):
            raise ConflictError('REVISION_SOURCE_NO_OTHER_ADMITTED_TASKS_REQUIRED')
    if not waiting or not run.get('needs'):raise ConflictError('REVISION_SOURCE_EXACT_PREFLIGHT_NEEDS_REQUIRED')
    originals=run.get('task_source_requirements') or {}
    for need in run['needs']:
        if (need.get('kind')!='READ_RANGE' or need.get('reason')!='SOURCE_CHANGED: requested SHA differs from current pin'
                or not any(all(need.get(field)==required.get(field) for field in
                    ('kind','path','sha256','start_line','end_line','symbol')) for key in waiting for required in originals.get(key,[]))):
            raise ConflictError('REVISION_SOURCE_EXACT_OLD_PIN_MISMATCH_REQUIRED')
    try:context=prepare_revision_sources(fleet,run)
    except RevisionSourceGap as error:raise ConflictError('REVISION_SOURCE_MAPPING_REQUIRES_EXPLICIT_INPUT: '+error.detail['mapping_reason']) from error
    for key in waiting:
        cp=run['tasks'][key]['worker_output']
        expected=[{'path':path,'sha256':context['candidate_pins'][path]} for path in run['tasks'][key]['spec']['order']['source_refs']]
        if (cp.get('seed',{}).get('candidate_round')!=2 or cp.get('seed',{}).get('source_pins')!=expected
                or cp.get('draft_digest')!=digest({path:next((c['content'] for c in run['candidate_history'][0]['candidate_changes'] if c['path']==path),run['source_baseline'][path]) for path in run['tasks'][key]['spec']['order']['source_refs']})):
            raise ConflictError('REVISION_SOURCE_UNSENT_DRAFT_CHANGED')
    return {'policy':POLICY,'context':context,'proof_digest':digest(context)}
