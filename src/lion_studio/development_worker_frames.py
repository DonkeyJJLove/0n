"""Finite, journal-bound proposal frames over one admitted source task.

Each complete response proposes a syntax-valid in-memory draft. No prefix of a
truncated response is promoted, and an uncertain invocation permits only exact
journal readback. This module never writes source or grants execution authority.
"""
from copy import deepcopy
from difflib import SequenceMatcher
from hashlib import sha256
import math
import re
import time

from .store import ConflictError, digest, canonical

POLICY = 'FINITE_WORKER_FRAMES_V1'
OUTPUT = 'OWNER_BOUND_PATCH_FRAMES_V3'
PROPOSAL_REPAIR_POLICY = 'KNOWN_ANCHOR_FEEDBACK_V1'


def contract(*, proposal_repair=False):
    value={'schema':'lion.worker-output-contract/v1', 'policy':POLICY,
        'max_frames':4, 'max_attempts_per_frame':2, 'max_tokens':4096,
        'reasoning_effort':'low', 'response_format':'json_object',
        'output_contract':OUTPUT, 'max_total_final_bytes':48000,
        'frame_completion':'COMPLETE_JSON_AND_STOP_ONLY',
        'unknown_outcome':'EXACT_RUNTIME_JOURNAL_READBACK_ONLY',
        'write_authority':'NONE;FINAL_SAAS_REVIEW_AND_EXISTING_SOURCE_OWNER_REQUIRED'}
    if proposal_repair:
        value['proposal_repair']={'policy':PROPOSAL_REPAIR_POLICY,
            'known_rejections':['NOT_FOUND','AMBIGUOUS'],'max_attempts_per_frame':2,
            'source_basis':'UNCHANGED_VERIFIED_DRAFT','matching':'EXACT_ONLY;NO_APP_ANCHOR_SUBSTITUTION',
            'exhaustion':'KNOWN_REJECTED','max_feedback_anchor_characters':100,
            'feedback_projection':'STATUS_SOURCE_INDEX_LITERAL_MATCH_COUNTS;FULL_REJECTION_RETAINED'}
    return value


CONTRACT = contract()


def _declared_contract(child):
    value=child.get('worker_output_contract',CONTRACT)
    if value not in (CONTRACT,contract(proposal_repair=True)):
        raise _error('FLEET_WORKER_OUTPUT_CONTRACT_CHANGED')
    return deepcopy(value)


class WorkerOutputError(ValueError):
    def __init__(self, detail):
        self.detail = deepcopy(detail)
        super().__init__(detail['reason'])


def _error(reason, classification='CONFLICT', **extra):
    return WorkerOutputError({'schema':'lion.worker-output-handoff/v1', 'policy':POLICY,
        'reason':reason, 'classification':classification, 'category':classification,
        'known_output_rejected':classification == 'KNOWN_REJECTED',
        'automatic_retry':False, 'source_write_count':0, **extra})


class _Source:
    def __init__(self, files): self.files = files
    def read(self, path):
        text = self.files[path]
        return {'text':text, 'sha256':sha256(text.encode()).hexdigest(), 'readonly':False}


def _basis(fleet, run, key, files, child, order):
    paths = order['source_refs']
    if len(set(paths)) != len(paths) or set(paths) - set(files):
        raise _error('FLEET_WORKER_OUTPUT_SEED_SCOPE')
    carried=child.get('worker_carried_final_bytes',0)
    if type(carried)is not int or not 0 <= carried <= 48000:
        raise _error('FLEET_WORKER_OUTPUT_CARRIED_BYTES_INVALID')
    started=run['tasks'][key].get('admitted_unix',run.get('admitted_unix',run['deadline_unix']-child['worker_seconds']))
    deadline=min(run['deadline_unix'],started+child['worker_seconds'])
    return {'parent_id':run['id'], 'task_id':key,
        'candidate_round':run.get('candidate_round',1),
        'program_digest':run['program']['canonical_source_digest'],
        'task_digest':digest(run['tasks'][key]['spec']), 'child_digest':digest(child),
        'order_digest':digest(order), 'runtime_binding_digest':child['local_runtime_binding']['binding_digest'],
        'source_pins':[{'path':path, 'sha256':sha256(files[path].encode()).hexdigest()} for path in paths],
        'contract_digest':digest(_declared_contract(child)), 'task_deadline_unix':deadline,
        'mission_deadline_unix':run['deadline_unix'],'worker_seconds':child['worker_seconds'],
        'carried_final_bytes':carried}


def _load(fleet, run, key):
    return deepcopy(fleet.o._load(run['id'])['payload']['tasks'][key].get('worker_output'))


def _persist(fleet, run, key, checkpoint, previous, *, active=True):
    """Merge one task checkpoint, retaining concurrently completed siblings."""
    owner = fleet.o
    with owner.lock:
        current = deepcopy(owner._load(run['id'])['payload'])
        if active and current.get('state') != 'WORKER_RUNNING':
            raise _error('FLEET_WORKER_OUTPUT_CANCELLED_OR_RETIRED')
        if current['program']['canonical_source_digest'] != run['program']['canonical_source_digest']:
            raise _error('FLEET_WORKER_OUTPUT_PROGRAM_CHANGED')
        old = current['tasks'][key].get('worker_output')
        if digest(old) != digest(previous):
            raise _error('FLEET_WORKER_OUTPUT_CHECKPOINT_CHANGED')
        current['tasks'][key]['worker_output'] = deepcopy(checkpoint)
        fleet.save(current)
        run['tasks'][key] = deepcopy(current['tasks'][key])


def _check(fleet, run, key, checkpoint=None):
    owner = fleet.o
    with owner.lock:
        current = deepcopy(owner._load(run['id'])['payload'])
        if current.get('state') != 'WORKER_RUNNING':
            raise _error('FLEET_WORKER_OUTPUT_CANCELLED_OR_RETIRED')
        owner._current(current)
        if (current['program']['canonical_source_digest'] != run['program']['canonical_source_digest']
                or current['tasks'][key]['spec'] != run['tasks'][key]['spec']):
            raise _error('FLEET_WORKER_OUTPUT_CURRENTNESS_CHANGED')
        if checkpoint is not None and current['tasks'][key].get('worker_output') != checkpoint:
            raise _error('FLEET_WORKER_OUTPUT_CHECKPOINT_CHANGED')
        if time.time() >= min(run['deadline_unix'],(checkpoint or {}).get('seed',{}).get('task_deadline_unix',run['deadline_unix'])):
            raise _error('FLEET_WORKER_OUTPUT_TIME_BUDGET_EXHAUSTED','CAPACITY',task_id=key)


def _requirements(requirements, before, after):
    """Map explicit ranges only through an already verified in-memory edit."""
    from .development_sources import _source_lines
    out = deepcopy(requirements)
    for need in out:
        path = need.get('path')
        if path not in after or before[path] == after[path]: continue
        if need.get('sha256') and need['sha256'] != sha256(before[path].encode()).hexdigest():
            raise _error('FLEET_WORKER_OUTPUT_RANGE_BASIS_CHANGED')
        if 'start_line' in need and not need.get('symbol'):
            old, new = _source_lines(before[path]), _source_lines(after[path])
            start, end = need['start_line'] - 1, need['end_line']
            if not 0 <= start < end <= len(old): raise _error('FLEET_WORKER_OUTPUT_RANGE_INVALID')
            codes = SequenceMatcher(a=old,b=new,autojunk=False).get_opcodes()
            def boundary(position, upper=False):
                inserted=[(nlo,nhi) for tag,lo,hi,nlo,nhi in codes if tag == 'insert' and lo == hi == position]
                if inserted:return max(hi for _,hi in inserted) if upper else min(lo for lo,_ in inserted)
                for tag,lo,hi,nlo,nhi in codes:
                    if position < lo: return nlo
                    if lo <= position <= hi:
                        if tag == 'equal': return nlo + position - lo
                        return nhi if upper else nlo
                return len(new)
            lo, hi = boundary(start), boundary(end,True)
            if lo >= hi: raise _error('FLEET_WORKER_OUTPUT_REQUIRED_RANGE_REMOVED')
            need.update(start_line=lo+1,end_line=hi)
        elif need.get('symbol'):
            # Resolve the same qualified declaration on the new verified AST.
            need.pop('start_line',None); need.pop('end_line',None)
        need['sha256'] = sha256(after[path].encode()).hexdigest()
    return out


rebase_requirements = _requirements


def _frame_child(child, order, files, requirements, ordinal, attempt, failure=None):
    from .development_worker import intent_digest
    current = deepcopy(child)
    current.update(model_output_contract=OUTPUT, model_output_tokens=4096,
        model_reasoning_effort='low', model_output_format='json_object', worker_output_policy=POLICY,
        source_pins=[{'path':path,'sha256':sha256(files[path].encode()).hexdigest(),'readonly':False} for path in order['source_refs']],
        source_requirements=deepcopy(requirements),
        worker_frame={'ordinal':ordinal,'max_frames':4,'attempt':attempt,'max_attempts_per_frame':2,
            'draft_digest':digest({path:files[path] for path in order['source_refs']}),
            'completion':'Only complete syntax-valid JSON units; final more=false.',
            **({'previous_error':failure['reason'][:220]} if failure else {}),
            **({'proposal_feedback':deepcopy(failure['proposal_feedback'])}
                if failure and failure.get('proposal_feedback') else {})})
    if ordinal > 1: current['allow_noop_revision'] = True
    framed_order = {**deepcopy(order),'intent_digest':intent_digest(current)}
    return current, framed_order


def preview_child(child, order, files):
    """Exact first-frame envelope for the planner's read-only input preflight."""
    return _frame_child(child,order,files,child.get('source_requirements',[]),1,1)


def _prepare(child, order, files, requirements, checkpoint, ordinal, attempt, failure=None, *, admission=None):
    from .development_worker import worker_arguments
    current, framed_order = _frame_child(child,order,files,requirements,ordinal,attempt,failure)
    if admission is None:
        admitted_at=time.time()
        timeout=min(child['worker_seconds'],int(checkpoint['seed']['task_deadline_unix']-admitted_at))
        if timeout < 1:raise _error('FLEET_WORKER_OUTPUT_TIME_BUDGET_EXHAUSTED','CAPACITY')
    else:
        admitted_at=admission['admitted_unix'];timeout=admission['timeout_seconds']
        if (type(admitted_at) not in (int,float) or not math.isfinite(admitted_at)
                or type(timeout)is not int or not 1 <= timeout <= child['worker_seconds']
                or admitted_at+timeout > checkpoint['seed']['task_deadline_unix']):
            raise _error('FLEET_WORKER_OUTPUT_ADMISSION_TIME_CHANGED')
    current['worker_seconds']=timeout
    arguments = worker_arguments(_Source(files),current,framed_order)
    identity = {'invocation_id':'worker-' + digest({'seed':checkpoint['seed_digest'],'frame':ordinal,'attempt':attempt})[:56],
        'invocation_context_digest':digest({'seed':checkpoint['seed_digest'],'frame':ordinal,'attempt':attempt,
            'arguments':arguments,'order':framed_order,'draft_digest':current['worker_frame']['draft_digest']}),
        'runtime_binding_digest':child['local_runtime_binding']['binding_digest']}
    current['worker_invocation'] = identity
    arguments.update(_local_invocation_id=identity['invocation_id'],
        _local_invocation_context_digest=identity['invocation_context_digest'])
    admitted = {'frame':ordinal,'ordinal':attempt,'identity':identity,
        'arguments_digest':digest(arguments),'prompt_sha256':sha256(arguments['message'].encode()).hexdigest(),
        'order_digest':digest(framed_order),'draft_digest':current['worker_frame']['draft_digest'],
        'state':'ADMITTED','admitted_unix':admitted_at,'timeout_seconds':timeout}
    return current, framed_order, arguments, admitted


def _unwrap(value):
    if type(value) is not dict: return {}
    if value.get('schema') == 'lion.routing-run/v1':
        return value['result'] if type(value.get('result')) is dict else {}
    if 'runtime_model_receipt' not in value and type(value.get('result')) is dict:
        return value['result']
    return value


def _safe(value, admitted, child):
    value = _unwrap(value); identity = value.get('local_invocation') or {}
    if any(identity.get(k) != v for k,v in admitted['identity'].items()):
        raise _error('FLEET_WORKER_OUTPUT_INVOCATION_IDENTITY_REQUIRED','OUTCOME_UNKNOWN',
            local_invocation=deepcopy(admitted['identity']))
    public=deepcopy(admitted['identity'])
    for key in ('status','schema','response_observed_at','completed_at'):
        if type(identity.get(key))is str and len(identity[key]) <= 100:public[key]=identity[key]
    for key in ('request_digest','response_bytes_sha256'):
        if type(identity.get(key))is str and re.fullmatch('[a-fA-F0-9]{64}',identity[key]):public[key]=identity[key]
    for key in ('inference_attempt_count','response_bytes_count','http_status'):
        if type(identity.get(key))is int and 0 <= identity[key] <= 10**12:public[key]=identity[key]
    for key in ('provider_response_observed','response_complete'):
        if type(identity.get(key))is bool:public[key]=identity[key]
    receipt = value.get('runtime_model_receipt') or {}
    receipt = receipt if type(receipt) is dict else {}
    status = value.get('status')
    if status in {'OUTCOME_UNKNOWN','IN_PROGRESS','NOT_FOUND'}:
        raise _error('FLEET_WORKER_OUTPUT_EXACT_READBACK_REQUIRED','OUTCOME_UNKNOWN',local_invocation=public)
    if (identity.get('status') != status or value.get('provider') != 'local_model'
            or identity.get('provider_response_observed') is not True or identity.get('response_complete') is not True
            or receipt.get('model_inference_observed') is not True
            or receipt.get('endpoint') != child['local_runtime_binding']['local_model_url'] + '/v1/chat/completions'
            or receipt.get('requested_recipient') != 'local_model'):
        raise _error('FLEET_WORKER_OUTPUT_RESPONSE_UNCONFIRMED','OUTCOME_UNKNOWN',local_invocation=public)
    if (type(receipt.get('request_payload_sha256')) is not str
            or re.fullmatch('[a-fA-F0-9]{64}',receipt['request_payload_sha256']) is None):
        raise _error('FLEET_WORKER_OUTPUT_PAYLOAD_RECEIPT_REQUIRED','OUTCOME_UNKNOWN',local_invocation=public)
    usage = value.get('usage') or {}; capacity = receipt.get('local_capacity') or {}
    measured = {'status':status,'local_invocation':public,
        'finish_reason':value.get('finish_reason')[:64] if type(value.get('finish_reason')) is str else None,
        'usage':{k:v for k,v in usage.items() if k in {'prompt_tokens','completion_tokens','total_tokens'}
            and type(v) in (int,float) and math.isfinite(v) and 0 <= v <= 10**12} if type(usage)is dict else {},
        'local_capacity':{k:v for k,v in capacity.items() if k in {'input_tokens','context_tokens',
            'requested_output_tokens','effective_output_tokens','reserve_tokens'} and type(v)is int and 0 <= v <= 10**12}
            if type(capacity)is dict else {}}
    payload = receipt.get('request_payload_sha256')
    if type(payload)is str and re.fullmatch('[a-fA-F0-9]{64}',payload): measured['request_payload_sha256'] = payload
    answer = value.get('answer')
    measured['final_text_characters']=len(answer) if type(answer)is str else 0
    try:
        measured['final_bytes'] = len(answer.encode()) if type(answer)is str else 0
        if type(answer)is str:
            measured['response_sha256'] = sha256(answer.encode()).hexdigest()
            measured['final_text_sha256']=measured['response_sha256']
    except UnicodeError as error:
        measured['final_bytes']=0
        raise _error('FLEET_WORKER_OUTPUT_INVALID_UTF8','KNOWN_REJECTED',
            outcome=measured,local_invocation=public,repairable=True) from error
    return value, measured


def _anchor_feedback(child, order, files, generated, diagnostic):
    """Describe the exact rejection; never propose or substitute an anchor."""
    from .source_anchor_encoding import AnchorError, resolve_anchor
    declared=_declared_contract(child).get('proposal_repair')
    if not declared or diagnostic.get('status') not in declared['known_rejections']:return None
    for index,change in enumerate(generated['output']['changes']):
        try:
            resolve_anchor(files[change['path']],change['old_text'],change['new_text'],
                allow_crlf=child.get('context_policy')=='PINNED_SOURCE_WINDOWS_V1')
        except AnchorError as error:
            error.detail.update(path=change['path'],edit_index=index,
                source_sha256=sha256(files[change['path']].encode()).hexdigest())
            if error.detail!=diagnostic:raise _error('FLEET_WORKER_OUTPUT_ANCHOR_DIAGNOSTIC_CHANGED')
            old=change['old_text'];limit=declared['max_feedback_anchor_characters']
            return {'policy':PROPOSAL_REPAIR_POLICY,'status':diagnostic['status'],
                'change_index':index,
                'source_index':order['source_refs'].index(change['path']),
                # Count the transmitted JSON representation as well, so
                # newline/quote-heavy diagnostics cannot consume source space.
                **({'old_text':old} if len(canonical(old))<=limit else {'old_text_omitted':True,
                    'old_text_sha256':sha256(old.encode()).hexdigest(),'old_text_characters':len(old)}),
                'matches':[[row['representation'],row['matches_capped_at_two']] for row in diagnostic['attempts']],
                'instruction':'The rejected proposal changed no source. Copy a unique literal old_text from current DATA.files content, preserving indentation, quotes and line endings. No guessed or substituted anchor.'}
    raise _error('FLEET_WORKER_OUTPUT_ANCHOR_DIAGNOSTIC_CHANGED')


def _decode(value, admitted, child, order, files):
    from .development_worker import invoke_worker, verify_edits
    value, measured = _safe(value,admitted,child)
    if measured['status'] != 'COMPLETED' or value.get('finish_reason') != 'stop':
        reason = 'DEVELOPMENT_LOCAL_' + str(measured['status'])
        kind = 'KNOWN_REJECTED' if measured['status'] in {'TRUNCATED','NO_FINAL_TEXT','INVALID_FINAL','REJECTED'} else 'OUTCOME_UNKNOWN'
        raise _error(reason,kind,outcome=measured,local_invocation=measured['local_invocation'],
            repairable=measured['status'] in {'TRUNCATED','NO_FINAL_TEXT','INVALID_FINAL'})
    try:
        generated = invoke_worker(lambda op,args:value,_Source(files),child,order)
    except Exception as error:
        from .development_worker import WorkerInputError
        if isinstance(error,WorkerInputError): raise
        raise _error('FLEET_WORKER_OUTPUT_INVALID_FRAME: ' + str(error)[:500],
            'KNOWN_REJECTED',outcome=measured,local_invocation=measured['local_invocation']) from error
    try:
        receipts = []
        edits = verify_edits(_Source(files),child,order,generated['output'],anchor_receipts=receipts)
    except Exception as error:
        from .development_worker import WorkerInputError
        from .source_anchor_encoding import AnchorError
        if isinstance(error,WorkerInputError): raise
        feedback=_anchor_feedback(child,order,files,generated,error.detail) if isinstance(error,AnchorError) else None
        repairable=bool(feedback) and child['worker_frame']['attempt']<2
        raise _error(str(error)[:500], 'KNOWN_REJECTED',outcome=measured,
            local_invocation=measured['local_invocation'],repairable=repairable,
            stage='VERIFY_PROPOSAL',rejected_proposal=deepcopy(generated),
            **({'proposal_feedback':feedback,'rejected_final_text':value['answer'],
                'next_step':('The remaining already admitted attempt receives exact rejection feedback on the unchanged draft; no rejected edit was applied.' if repairable else
                    'Preserved rejected proposal and exact draft; prepare a separately admitted continuation to select a literal unique anchor. No rejected edit was applied.')}
                if feedback else {}),
            **({'anchor':deepcopy(error.detail)} if isinstance(error,AnchorError) else {})) from error
    generated['anchor_resolution'] = receipts
    updated = dict(files)
    for edit in edits: updated[edit['path']] = edit['content']
    if generated['more'] and updated == files:
        raise _error('FLEET_WORKER_OUTPUT_NO_PROGRESS','KNOWN_REJECTED',outcome=measured)
    return generated, updated, measured


def _scope_changes(seed_files, files, order):
    return [{'path':path,'expected_sha256':sha256(seed_files[path].encode()).hexdigest(),'content':files[path]}
        for path in order['source_refs'] if files[path] != seed_files[path]]


def _result(run, key, checkpoint, seed_files, files, order):
    frames = checkpoint['frames']; last = frames[-1]['generated']
    output = {'schema':'lion.worker-frame-results/v1','complete':True,
        'frame_outputs':[deepcopy(frame['generated']['output']) for frame in frames]}
    generated = {'output':output,'output_digest':digest(output),'worker_ref':'worker.source.local',
        'runtime_model_receipt':deepcopy(last['runtime_model_receipt']),
        'local_invocation':deepcopy(last['local_invocation']), 'prompt_language':'LPCL/1.2',
        'prompt_sha256':last['prompt_sha256'],'order_digest':digest(order),
        'worker_output_policy':POLICY,'worker_output_digest':digest(checkpoint),
        'frame_count':len(frames),'final_bytes':checkpoint['total_final_bytes'],
        'model_output':deepcopy(last.get('model_output')),
        'source_binding_projection':deepcopy(last.get('source_binding_projection')),
        'anchor_resolution':[deepcopy(row) for frame in frames for row in frame['generated'].get('anchor_resolution',[])]}
    return {'generated':generated,'changes':_scope_changes(seed_files,files,order),
        'order':deepcopy(order),'logical_drone_id':run['tasks'][key]['spec']['drone_id']}


def _revalidate_anchor_rejection(attempt, framed, framed_order, files):
    failure=attempt.get('failure') or {}
    anchor_marker=(failure.get('anchor') or 'rejected_final_text' in failure
        or str(failure.get('reason','')).startswith('DEVELOPMENT_WORKER_ANCHOR_NOT_UNIQUE:'))
    if _declared_contract(framed).get('proposal_repair') and anchor_marker:
        if not failure.get('proposal_feedback'):
            raise _error('FLEET_WORKER_OUTPUT_REJECTED_PROPOSAL_CHANGED')
    elif not failure.get('proposal_feedback'):return
    raw=failure.get('rejected_final_text');outcome=attempt.get('outcome') or {}
    generated=failure.get('rejected_proposal') or {}
    try:raw_bytes=raw.encode() if type(raw)is str else None
    except UnicodeError:raise _error('FLEET_WORKER_OUTPUT_REJECTED_PROPOSAL_CHANGED') from None
    if (raw_bytes is None or sha256(raw_bytes).hexdigest()!=outcome.get('final_text_sha256')
            or len(raw_bytes)!=outcome.get('final_bytes') or failure.get('outcome')!=outcome
            or failure.get('classification')!='KNOWN_REJECTED'
            or failure.get('repairable') is not (attempt['ordinal']<2)):
        raise _error('FLEET_WORKER_OUTPUT_REJECTED_PROPOSAL_CHANGED')
    observed={'status':'COMPLETED','provider':'local_model','finish_reason':'stop','answer':raw,
        'local_invocation':deepcopy(generated.get('local_invocation')),
        'runtime_model_receipt':deepcopy(generated.get('runtime_model_receipt')),
        'usage':deepcopy(outcome.get('usage'))}
    try:_decode(observed,attempt,framed,framed_order,files)
    except WorkerOutputError as error:
        if error.detail!=failure:raise _error('FLEET_WORKER_OUTPUT_REJECTED_PROPOSAL_CHANGED') from error
    else:raise _error('FLEET_WORKER_OUTPUT_REJECTED_PROPOSAL_CHANGED')


def _validate(fleet, run, key, files, child, order):
    checkpoint = _load(fleet,run,key)
    if checkpoint is None: return None, dict(files), deepcopy(child.get('source_requirements',[]))
    expected = _basis(fleet,run,key,files,child,order)
    if (checkpoint.get('policy') != POLICY or checkpoint.get('contract') != _declared_contract(child)
            or checkpoint.get('seed') != expected or checkpoint.get('seed_digest') != digest(expected)):
        raise _error('FLEET_WORKER_OUTPUT_SEED_CHANGED')
    current = dict(files); requirements = deepcopy(child.get('source_requirements',[])); bases = {}
    if len(checkpoint.get('frames',[])) > 4 or len(checkpoint.get('attempts',[])) > 8:
        raise _error('FLEET_WORKER_OUTPUT_HISTORY_LIMIT')
    for index,frame in enumerate(checkpoint['frames'],1):
        bases[index] = (dict(current),deepcopy(requirements))
        if frame.get('ordinal') != index: raise _error('FLEET_WORKER_OUTPUT_FRAME_CURSOR_CHANGED')
        attempt = frame['attempt']; prior = next((a for a in checkpoint['attempts']
            if a['frame'] == index and a['ordinal'] == attempt['ordinal'] - 1),None)
        failure = prior.get('failure') if prior else None
        framed, framed_order, args, expected_attempt = _prepare(child,order,current,requirements,checkpoint,index,attempt['ordinal'],failure,admission=attempt)
        if any(attempt.get(k) != expected_attempt[k] for k in expected_attempt if k != 'state'):
            raise _error('FLEET_WORKER_OUTPUT_ATTEMPT_CHANGED')
        generated = deepcopy(frame['generated'])
        if generated.get('output_digest') != digest(generated.get('output')):
            raise _error('FLEET_WORKER_OUTPUT_PROPOSAL_CHANGED')
        public=generated.get('local_invocation') or {};observed=attempt.get('outcome') or {}
        if (any(public.get(k) != v for k,v in attempt['identity'].items())
                or any(public.get(k) != v for k,v in observed.get('local_invocation',{}).items())
                or generated.get('final_bytes') != observed.get('final_bytes')
                or generated.get('prompt_sha256') != attempt['prompt_sha256']
                or generated.get('order_digest') != attempt['order_digest']
                or (generated.get('runtime_model_receipt') or {}).get('request_payload_sha256') != observed.get('request_payload_sha256')):
            raise _error('FLEET_WORKER_OUTPUT_PROVENANCE_CHANGED')
        from .source_patch_contract import resolve_output
        from .development_worker import capture_sources
        raw=deepcopy(generated.get('model_output'))
        if type(raw)is not dict:raise _error('FLEET_WORKER_OUTPUT_RAW_PROPOSAL_CHANGED')
        raw_more=raw.pop('more',False)
        normalized,projection=resolve_output(raw,capture_sources(_Source(current),framed,framed_order['source_refs']),digest(framed_order))
        if (normalized != generated['output'] or projection != generated.get('source_binding_projection')
                or raw_more is not frame['more']):
            raise _error('FLEET_WORKER_OUTPUT_RAW_PROPOSAL_CHANGED')
        from .development_worker import verify_edits
        anchors = []
        changes = verify_edits(_Source(current),framed,framed_order,generated['output'],anchor_receipts=anchors)
        if anchors != generated.get('anchor_resolution') or generated.get('more') is not frame['more']:
            raise _error('FLEET_WORKER_OUTPUT_FRAME_CHANGED')
        after = dict(current)
        for change in changes: after[change['path']] = change['content']
        if frame['more'] and after == current:
            raise _error('FLEET_WORKER_OUTPUT_NO_PROGRESS_OR_FRAME_LIMIT')
        if frame['draft_digest'] != digest({p:after[p] for p in order['source_refs']}):
            raise _error('FLEET_WORKER_OUTPUT_DRAFT_CHANGED')
        # A final unit has no future input window to rebase. In particular a
        # selected declaration may validly be removed or renamed by this unit;
        # its original supplied-range evidence remains in the frame attempt.
        requirements = _requirements(requirements,current,after) if frame['more'] else []
        current = after
    bases[len(checkpoint['frames'])+1] = (dict(current),deepcopy(requirements))
    seen = set()
    for attempt in checkpoint['attempts']:
        pair = (attempt.get('frame'),attempt.get('ordinal'))
        if (type(pair[0])is not int or type(pair[1])is not int or pair in seen
                or pair[0] not in bases or not 1 <= pair[0] <= 4 or not 1 <= pair[1] <= 2):
            raise _error('FLEET_WORKER_OUTPUT_ATTEMPT_CURSOR_CHANGED')
        seen.add(pair)
        prior = next((a for a in checkpoint['attempts'] if a['frame'] == pair[0] and a['ordinal'] == pair[1]-1),None)
        if pair[1] == 2 and (not prior or prior.get('state') != 'KNOWN_REJECTED'
                or prior.get('failure',{}).get('repairable',True) is not True):
            raise _error('FLEET_WORKER_OUTPUT_REPAIR_NOT_DECLARED')
        scope,needs = bases[pair[0]]
        framed,framed_order,_,expected_attempt = _prepare(child,order,scope,needs,checkpoint,*pair,prior.get('failure') if prior else None,admission=attempt)
        if any(attempt.get(k) != expected_attempt[k] for k in expected_attempt if k != 'state'):
            raise _error('FLEET_WORKER_OUTPUT_ATTEMPT_CHANGED')
        _revalidate_anchor_rejection(attempt,framed,framed_order,scope)
    if checkpoint.get('active_attempt') and (not checkpoint['attempts']
            or checkpoint['active_attempt'] != checkpoint['attempts'][-1]):
        raise _error('FLEET_WORKER_OUTPUT_ACTIVE_ATTEMPT_CHANGED')
    if checkpoint['draft_digest'] != digest({p:current[p] for p in order['source_refs']}):
        raise _error('FLEET_WORKER_OUTPUT_DRAFT_CHANGED')
    if checkpoint.get('complete') is not (bool(checkpoint['frames']) and not checkpoint['frames'][-1]['more']):
        raise _error('FLEET_WORKER_OUTPUT_COMPLETION_CHANGED')
    counted = sum(a.get('outcome',{}).get('final_bytes',0) for a in checkpoint['attempts'])
    if counted != checkpoint['total_final_bytes']:
        raise _error('FLEET_WORKER_OUTPUT_MEASUREMENTS_CHANGED')
    if checkpoint['complete'] and counted+expected['carried_final_bytes'] > min(48000,run['budget']['max_output_bytes']):
        raise _error('FLEET_WORKER_OUTPUT_COMPLETED_BYTES_CHANGED')
    return checkpoint,current,requirements


def revalidate_task(fleet, run, task_id, files, child=None, order=None, *, allow_partial=False):
    """Reconstruct verified proposals only; never invokes a model or readback."""
    if child is None or order is None: child,order = fleet.child_order(run,run['tasks'][task_id]['spec'],files)
    checkpoint,current,requirements = _validate(fleet,run,task_id,files,child,order)
    if checkpoint is None: return None
    result = _result(run,task_id,checkpoint,files,current,order) if checkpoint['complete'] else None
    if not allow_partial: return result
    pending = checkpoint.get('active_attempt')
    return {'complete':checkpoint['complete'],'files':{p:current[p] for p in order['source_refs']},
        'changes':_scope_changes(files,current,order),'frames':deepcopy(checkpoint['frames']),
        'source_requirements':deepcopy(requirements),
        'state':checkpoint['state'],'checkpoint_digest':digest(checkpoint),
        'pending':deepcopy(pending) if pending and pending['state'] in {'ADMITTED','OUTCOME_UNKNOWN'} else None,
        'result':result,'authority_effect':'NONE'}


restore = revalidate_task


def _consume(fleet, run, key, files, child, order, checkpoint, current, requirements, observed, *, active):
    previous = deepcopy(checkpoint); attempt = checkpoint['active_attempt']
    ordinal, number = attempt['frame'],attempt['ordinal']
    prior = next((a for a in checkpoint['attempts'] if a['frame'] == ordinal and a['ordinal'] == number-1),None)
    framed, framed_order, args, expected = _prepare(child,order,current,requirements,checkpoint,ordinal,number,
        prior.get('failure') if prior else None,admission=attempt)
    if any(attempt.get(k) != expected[k] for k in expected if k != 'state'):
        raise _error('FLEET_WORKER_OUTPUT_ATTEMPT_CHANGED')
    try:
        generated,updated,outcome = _decode(observed,attempt,framed,framed_order,current)
        old_digests=[digest({p:files[p] for p in order['source_refs']}),
            *[frame['draft_digest'] for frame in checkpoint['frames']]]
        if generated['more'] and digest({p:updated[p] for p in order['source_refs']}) in old_digests:
            raise _error('FLEET_WORKER_OUTPUT_NO_PROGRESS','KNOWN_REJECTED',outcome=outcome,repairable=False)
        aggregate = checkpoint['total_final_bytes'] + outcome['final_bytes']
        if aggregate+checkpoint['seed']['carried_final_bytes'] > min(48000,run['budget']['max_output_bytes']):
            raise _error('FLEET_WORKER_OUTPUT_BYTES_BUDGET_EXHAUSTED','CAPACITY',outcome=outcome)
        if not generated['more'] and updated == files and not child.get('allow_noop_revision'):
            raise _error('FLEET_WORKER_OUTPUT_NO_SOURCE_DELTA','KNOWN_REJECTED',outcome=outcome)
    except WorkerOutputError as error:
        outcome = deepcopy(error.detail.get('outcome') or {})
        attempt.update(state=error.detail['classification'],failure=deepcopy(error.detail),outcome=outcome)
        checkpoint['attempts'][-1] = deepcopy(attempt)
        checkpoint['total_final_bytes'] += outcome.get('final_bytes',0)
        checkpoint.update(state='OUTCOME_UNKNOWN' if error.detail['classification'] == 'OUTCOME_UNKNOWN' else
            'CAPACITY' if error.detail['classification'] == 'CAPACITY' else
            'REPAIR_READY' if number < 2 and error.detail.get('repairable',True) else 'REJECTED')
        _persist(fleet,run,key,checkpoint,previous,active=active)
        error.detail.update(task_id=key,frame=ordinal,attempt=number,checkpoint_digest=digest(checkpoint))
        raise
    next_requirements=_requirements(requirements,current,updated) if generated['more'] else []
    attempt.update(state='COMPLETED',outcome=outcome)
    checkpoint['attempts'][-1] = deepcopy(attempt)
    checkpoint['frames'].append({'ordinal':ordinal,'attempt':deepcopy(attempt),
        'generated':generated,'more':generated['more'],
        'draft_digest':digest({p:updated[p] for p in order['source_refs']})})
    checkpoint.update(draft_digest=checkpoint['frames'][-1]['draft_digest'],
        total_final_bytes=checkpoint['total_final_bytes']+outcome['final_bytes'],
        complete=not generated['more'],state='COMPLETE' if not generated['more'] else 'READY')
    _persist(fleet,run,key,checkpoint,previous,active=active)
    return updated,next_requirements


def inspect_readback(fleet, run, task_id, files, child=None, order=None):
    if child is None or order is None: child,order = fleet.child_order(run,run['tasks'][task_id]['spec'],files)
    checkpoint,current,requirements = _validate(fleet,run,task_id,files,child,order)
    if not checkpoint or not checkpoint.get('active_attempt'):
        raise _error('FLEET_WORKER_OUTPUT_NO_ADMITTED_ATTEMPT')
    attempt = checkpoint['active_attempt']; identity = attempt['identity']
    result = fleet.o.invoke('runtime.model.readback',deepcopy(identity))
    # Validate binding before returning public owner data to a recovery owner.
    value = _unwrap(result); returned = value.get('local_invocation') or {}
    if any(returned.get(k) != v for k,v in identity.items()):
        raise _error('FLEET_WORKER_OUTPUT_READBACK_IDENTITY_CHANGED')
    return value


def reconcile_readback(fleet, run, task_id, files, observed, child=None, order=None):
    if child is None or order is None: child,order = fleet.child_order(run,run['tasks'][task_id]['spec'],files)
    checkpoint,current,requirements = _validate(fleet,run,task_id,files,child,order)
    if checkpoint is None or checkpoint.get('complete'):
        return revalidate_task(fleet,run,task_id,files,child,order,allow_partial=True)
    active = checkpoint.get('active_attempt') or {}
    if active.get('state') not in {'ADMITTED','OUTCOME_UNKNOWN'}:
        return revalidate_task(fleet,run,task_id,files,child,order,allow_partial=True)
    # A late observation may finish only the existing exact attempt. Keep its
    # durable unknown marker until the complete derived checkpoint is saved;
    # resetting only one copy would create a crash gap between journal fields.
    try:
        _consume(fleet,run,task_id,files,child,order,checkpoint,current,requirements,observed,active=False)
    except WorkerOutputError:
        pass
    return revalidate_task(fleet,run,task_id,files,child,order,allow_partial=True)


def generate(fleet, run, task_id, files, child, order):
    """Execute only the finite calls already declared by the new program."""
    if run.get('worker_output_policy') != POLICY:
        raise _error('FLEET_WORKER_OUTPUT_POLICY_REQUIRED')
    checkpoint,current,requirements = _validate(fleet,run,task_id,files,child,order)
    if checkpoint is None:
        seed = _basis(fleet,run,task_id,files,child,order)
        checkpoint = {'schema':'lion.worker-output-checkpoint/v1','policy':POLICY,'contract':_declared_contract(child),
            'seed':seed,'seed_digest':digest(seed),'frames':[],'attempts':[],
            'draft_digest':digest({p:files[p] for p in order['source_refs']}),
            'total_final_bytes':0,'complete':False,'state':'READY'}
        _persist(fleet,run,task_id,checkpoint,None)
    while not checkpoint['complete']:
        _check(fleet,run,task_id,checkpoint)
        ordinal = len(checkpoint['frames'])+1
        attempts = [a for a in checkpoint['attempts'] if a['frame'] == ordinal]
        previous_attempt = attempts[-1] if attempts else None
        pending = bool(previous_attempt and previous_attempt['state'] in {'ADMITTED','OUTCOME_UNKNOWN'})
        if (previous_attempt and previous_attempt['state']=='KNOWN_REJECTED'
                and previous_attempt.get('failure',{}).get('proposal_feedback')
                and previous_attempt['failure'].get('repairable') is False):
            raise WorkerOutputError({**deepcopy(previous_attempt['failure']),
                'task_id':task_id,'frame':ordinal,'attempt':previous_attempt['ordinal'],
                'checkpoint_digest':digest(checkpoint)})
        if (not pending and _declared_contract(child).get('proposal_repair')
                and checkpoint['total_final_bytes']+checkpoint['seed']['carried_final_bytes']>=min(48000,run['budget']['max_output_bytes'])):
            old=deepcopy(checkpoint);checkpoint['state']='CAPACITY'
            _persist(fleet,run,task_id,checkpoint,old)
            raise _error('FLEET_WORKER_OUTPUT_BYTES_BUDGET_EXHAUSTED','CAPACITY',task_id=task_id,
                checkpoint_digest=digest(checkpoint))
        if previous_attempt and previous_attempt['state'] in {'CAPACITY','REJECTED'}:
            raise _error('FLEET_WORKER_OUTPUT_ATTEMPT_BUDGET_EXHAUSTED','CAPACITY',task_id=task_id)
        number = previous_attempt['ordinal'] if pending else len(attempts)+1
        if ordinal > 4 or number > 2:
            old=deepcopy(checkpoint);checkpoint['state']='CAPACITY'
            _persist(fleet,run,task_id,checkpoint,old)
            raise _error('FLEET_WORKER_OUTPUT_FRAME_BUDGET_EXHAUSTED' if ordinal > 4 else
                'FLEET_WORKER_OUTPUT_ATTEMPT_BUDGET_EXHAUSTED','CAPACITY',task_id=task_id)
        failure = previous_attempt.get('failure') if previous_attempt and not pending else (
            attempts[-2].get('failure') if pending and len(attempts)>1 else None)
        framed,framed_order,arguments,admitted = _prepare(child,order,current,requirements,checkpoint,ordinal,number,failure,
            admission=previous_attempt if pending else None)
        if pending:
            observed = inspect_readback(fleet,run,task_id,files,child,order)
        else:
            old = deepcopy(checkpoint)
            checkpoint['active_attempt'] = admitted
            checkpoint['attempts'].append(deepcopy(admitted)); checkpoint['state'] = 'ADMITTED'
            _persist(fleet,run,task_id,checkpoint,old)
            _check(fleet,run,task_id,checkpoint)
            try:
                observed = fleet.o.invoke('runtime.model.invoke',arguments)
            except Exception as error:
                observed = getattr(error,'routing_run',None)
                if type(observed)is not dict:
                    observed = {'status':'OUTCOME_UNKNOWN','local_invocation':{
                        **admitted['identity'],'provider_response_observed':False}}
        _check(fleet,run,task_id,checkpoint)
        try:
            current,requirements = _consume(fleet,run,task_id,files,child,order,checkpoint,current,requirements,observed,active=True)
        except WorkerOutputError as error:
            if (error.detail['classification'] == 'KNOWN_REJECTED' and number < 2
                    and error.detail.get('repairable',True)):
                checkpoint = _load(fleet,run,task_id)
                continue
            if error.detail['classification'] == 'KNOWN_REJECTED' and error.detail.get('repairable',True):
                checkpoint=_load(fleet,run,task_id);old=deepcopy(checkpoint);checkpoint['state']='CAPACITY'
                _persist(fleet,run,task_id,checkpoint,old)
                raise _error('FLEET_WORKER_OUTPUT_ATTEMPT_BUDGET_EXHAUSTED','CAPACITY',task_id=task_id,
                    last_failure=deepcopy(error.detail),local_invocation=deepcopy(error.detail.get('local_invocation')),
                    checkpoint_digest=digest(checkpoint)) from error
            raise
    return _result(run,task_id,checkpoint,files,current,order)
