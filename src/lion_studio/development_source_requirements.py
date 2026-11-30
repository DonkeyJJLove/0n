"""One task READ_RANGE contract from planning through pinned worker inputs.

A supplied hash identifies the complete original pinned file, never an excerpt.
It constrains a proposal; it does not select a new source or grant authority.
"""
from copy import deepcopy

FIELDS=('kind','path','sha256','start_line','end_line','symbol','reason')
POLICY='PINNED_TASK_READ_RANGE_IDENTITIES_V1'


def schema(*, whole_files=False):
    from .development_coordination import need_schema
    source=need_schema()['items']
    item={'type':'object','properties':{k:deepcopy(source['properties'][k]) for k in FIELDS},
          'required':['kind','path','reason'],'additionalProperties':False}
    item['properties']['kind']={'type':'string','enum':['INPUT_FILE','READ_RANGE'] if whole_files else ['READ_RANGE']}
    item['properties']['sha256']['description']='Optional lowercase SHA-256 of the complete original source_pins file; must match exactly, including when symbol is present. Not a fragment digest.'
    if whole_files:
        item['properties']['sha256']['description']='Optional whole pinned file SHA-256; exact match required.'
    return {'type':'array','maxItems':24,'items':item}


def is_owned(port):
    return port == schema() or is_whole_file_port(port)


def is_whole_file_port(port):
    return port == schema(whole_files=True)


class SourceRequirementError(ValueError):
    def __init__(self,code,path,**details):
        self.diagnostic={'schema':'lion.task-source-requirement-diagnostic/v1','policy':POLICY,
            'code':code,'field_path':path,'authority_effect':'NONE','automatic_retry':False,**details}
        super().__init__(code+': '+path)


def normalize(run,task,task_index,*,port=None):
    """Validate identities before the discovery normalizer can rebind symbols."""
    from .communication_contracts import validate
    from .development_coordination import normalize_needs,_hash
    values=task.get('source_requirements',[])
    port=schema() if port is None else port
    if not is_owned(port):raise ValueError('FLEET_TASK_SOURCE_PORT_NOT_OWNED')
    validate(values,port,'fleet_plan.worker_tasks/'+str(task_index)+'.source_requirements')
    pins={p['path']:p['sha256'] for p in run['source_pins']}
    for index,value in enumerate(values):
        path='fleet_plan.worker_tasks/'+str(task_index)+'.source_requirements/'+str(index)
        if value['path'] not in task['order']['source_refs'] or value['path'] not in pins:
            raise SourceRequirementError('FLEET_TASK_SOURCE_REQUIREMENT_OUTSIDE_SCOPE',path)
        if 'sha256' in value:
            try:_hash(value['sha256'])
            except ValueError:
                raise SourceRequirementError('FLEET_TASK_SOURCE_SHA256_INVALID',path+'.sha256') from None
            if value['sha256'] != pins[value['path']]:
                raise SourceRequirementError('FLEET_TASK_SOURCE_SHA256_MISMATCH',path+'.sha256',
                    source_path=value['path'],expected_sha256=pins[value['path']],received_sha256=value['sha256'])
        if value['kind']=='INPUT_FILE':
            if {'symbol','start_line','end_line'} & set(value):
                raise SourceRequirementError('FLEET_TASK_WHOLE_FILE_SELECTOR_CONFLICT',path)
            from hashlib import sha256
            from .development_sources import _source_lines
            text=run.get('source_baseline',{}).get(value['path'])
            pin=[p for p in run['source_pins'] if p['path']==value['path']]
            if (len(pin)!=1 or type(text) is not str or not _source_lines(text)
                    or sha256(text.encode('utf-8')).hexdigest()!=pin[0]['sha256']
                    or type(pin[0].get('bytes')) is not int or len(text.encode('utf-8'))!=pin[0]['bytes']):
                raise SourceRequirementError('FLEET_TASK_WHOLE_FILE_PROOF_REQUIRED',path)
    return normalize_needs(values,run)


def field_layouts(port):
    """Complete object addresses, generated once for sender and wire checks."""
    result=[]
    def visit(node,path):
        if node['type']=='object':
            result.append(path+'={'+','.join(sorted(node.get('properties',{})))+'}')
            for key,child in sorted(node.get('properties',{}).items()):visit(child,path+'.'+key)
        elif node['type']=='array':visit(node['items'],path+'[]')
    visit(port,'$')
    return result


def whole_file_inputs(run,task,files,requirements):
    """Project whole-file intent onto the draft supplied by the worker owner.

    The compute owner constructs drafts from verified predecessor frames. No
    new source is read and the original owner pins never change. Check explicit
    original hashes before projecting; READ_RANGE drift gates stay unchanged.
    """
    from hashlib import sha256
    from .development_sources import _source_lines
    paths={r['path'] for r in task.get('source_requirements',[]) if r.get('kind')=='INPUT_FILE'}
    if not paths:return requirements,[]
    normalize(run,task,0,port=schema(whole_files=True))
    projected=deepcopy(requirements);proofs=[]
    for path in sorted(paths):
        text=files.get(path)
        if type(text) is not str or not _source_lines(text):
            raise SourceRequirementError('FLEET_TASK_WHOLE_FILE_DRAFT_REQUIRED',path)
        current=sha256(text.encode('utf-8')).hexdigest()
        original=next(p['sha256'] for p in run['source_pins'] if p['path']==path)
        indices=[i for i,r in enumerate(projected) if r.get('path')==path and r.get('kind')=='READ_RANGE']
        count=len(_source_lines(run['source_baseline'][path]))
        whole=[i for i in indices if projected[i].get('start_line')==1
            and not projected[i].get('symbol') and projected[i].get('end_line')==count
            and projected[i].get('sha256')==original]
        # A verified revision mapping may already describe the complete draft.
        if not whole:
            whole=[i for i in indices if projected[i].get('start_line')==1
                and not projected[i].get('symbol') and projected[i].get('end_line')==len(_source_lines(text))
                and projected[i].get('sha256')==current]
        if len(whole)!=1:
            raise SourceRequirementError('FLEET_TASK_WHOLE_FILE_REQUIREMENT_CHANGED',path)
        projected[whole[0]].update(start_line=1,end_line=len(_source_lines(text)),sha256=current)
        proofs.append({'policy':'INPUT_FILE_FULL_OWNER_DRAFT_V1','path':path,
            'original_sha256':original,'draft_sha256':current,'draft_bytes':len(text.encode('utf-8')),
            'start_line':1,'end_line':len(_source_lines(text)),
            'scope':'TASK_SEED;LATER_FRAMES_HAVE_THEIR_OWN_DRAFT_DIGEST','authority_effect':'NONE'})
    return projected,proofs
