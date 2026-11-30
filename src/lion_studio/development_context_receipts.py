"""Bounded decoding of source-context receipts; receipt means no execution.

The canonical ACK stays a closed two-field value. A narrow compatibility reader
can reconcile echoed packet metadata only against the local, already pinned
sequence. It neither treats model claims as proof of storage nor retries sends.
"""
import json
from hashlib import sha256
from .communication_contracts import validate
from .store import canonical

POLICY='PINNED_CONTEXT_ACK_V2'
ACK_ID='lion.fleet-context-receipt/v1'
_HASH={'type':'string','minLength':64,'maxLength':64}
_SCHEMA={'type':'object','properties':{
    'schema':{'type':'string','enum':[ACK_ID]},'part_digest':_HASH,
    'part_index':{'type':'integer','minimum':1,'maximum':256},
    'part_count':{'type':'integer','minimum':1,'maximum':256},'data_digest':_HASH,
    'status':{'type':'string','enum':['RECEIVED_UNVERIFIED']},
    'authority_effect':{'type':'string','enum':['NONE']},'runtime_effect':{'type':'string','enum':['NONE']}},
    'required':['schema','part_digest'],'additionalProperties':False}

def context_parts(text,max_characters):
    """Lossless chunks bounded by LPCL DATA and Hub JSON escaping costs.

    packet_characters remains an upper bound on raw characters. Counting the
    two string encodings also prevents quote-rich source from overflowing the
    unchanged canonical transport budget. No plan/send is used as a size probe.
    """
    parts=[];start=0;used=0;costs={}
    for index,char in enumerate(text):
        # cognitive_prompt._line spells Unicode line separators as six ASCII
        # characters before the outer Hub string escapes the backslash.
        if char not in costs:costs[char]=7 if char in '\x85\u2028\u2029' else len(canonical(canonical(char)))-6
        cost=costs[char]
        if used+cost>max_characters and index>start:
            parts.append(text[start:index]);start=index;used=0
        used+=cost
    if start<len(text):parts.append(text[start:])
    return parts

def parse_context_receipt(text,*,part_digest,data_digest,part_index,part_count):
    if not isinstance(text,str) or len(text.encode('utf-8'))>4096:raise ValueError('FLEET_CONTEXT_RECEIPT_SIZE')
    raw=text.strip()
    if raw.startswith('```json\n') and raw.endswith('```'):raw=raw[8:-3].strip()
    elif raw.startswith('```\n') and raw.endswith('```'):raw=raw[4:-3].strip()
    def pairs(items):
        obj={}
        for key,value in items:
            if key in obj:raise ValueError('FLEET_CONTEXT_RECEIPT_DUPLICATE_KEY: '+key[:80])
            obj[key]=value
        return obj
    try:value=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('FLEET_CONTEXT_RECEIPT_JSON')))
    except (json.JSONDecodeError,RecursionError,TypeError):raise ValueError('FLEET_CONTEXT_RECEIPT_JSON') from None
    if isinstance(value,dict):
        extra=set(value)-_SCHEMA['properties'].keys()
        if extra:raise ValueError('FLEET_CONTEXT_RECEIPT_EXTRA_FIELDS: '+','.join(sorted(extra))[:200])
    validate(value,_SCHEMA,'context_receipt')
    expected={'part_digest':part_digest,'data_digest':data_digest,'part_index':part_index,'part_count':part_count}
    for field,wanted in expected.items():
        if field in value and (type(value[field]) is not type(wanted) or value[field]!=wanted):
            raise ValueError('FLEET_CONTEXT_RECEIPT_MISMATCH: '+field)
    ack={'schema':ACK_ID,'part_digest':value['part_digest']}
    receipt={'policy':POLICY,'input_sha256':sha256(text.encode()).hexdigest(),
        'canonical_sha256':sha256(canonical(ack).encode()).hexdigest(),
        'checked_metadata':{k:v for k,v in value.items() if k not in ack},
        'qualification':'MATCHED_PACKET_RECEIPT_NOT_SEMANTIC_STORAGE_OR_EXECUTION_PROOF',
        'authority_effect':'NONE','runtime_effect':'NONE'}
    return ack,receipt
