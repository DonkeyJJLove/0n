"""A complete model-facing contract compiled from the consumer's owned port.

Every validation key has a representation. Unknown schema features fail closed.
This sheet is input to a model, not an executable expression or an authority.
The canonical adapter can omit duplicate schema JSON only when the exact sheet
and semantic rules are present in the parsed LPCL primary goal.
"""
import json
import re

from .communication_contracts import schema_check
from .store import digest

POLICY = 'SCHEMA_DERIVED_TYPED_PLAN_V1'
BEGIN = 'BEGIN_PLAN_PORT_V1'
END = 'END_PLAN_PORT_V1'
LEGEND = ('! required, ? optional; closed objects(+extra=open); s=string,i=integer,n=number; '
          '(min,max) inclusive; aMAX<item>=array; e[a|b]=exact strings; Pn=types.')
SEMANTICS = (
    'INPUT_FILE=whole owner draft, original pin checked, no symbol/lines; READ_RANGE=symbol or start_line+end_line, physical CR/LF. '
    'Task path in order.source_refs and source_pins; sha256?=whole-file pin, also with symbol. '
    'target_refs=DATA.targets.id or unambiguous selected path=source:<path>; source_refs=paths. '
    'verification_profile only at root: DATA.available_behavior_contracts; VERIFICATION.capability=same policy. '
    'needs INPUT_FILE/READ_RANGE:path; CAPABILITY:exact execution_capabilities key. OUTPUT_ARTIFACT destination: FILE:path, STDOUT/STDERR/UI:no path. '
    'source_requirements jest OBOK order.'
)


def sheet(port, *, begin=BEGIN, end=END):
    """Compile every validation constraint; descriptions remain digest-bound metadata."""
    schema_check(port)
    definitions=[];references={}
    def enum(values):
        if all(type(v) is str and re.fullmatch('[A-Za-z0-9_:./-]+',v) for v in values):
            return 'e['+'|'.join(values)+']'
        return 'enum='+json.dumps(values,ensure_ascii=False,separators=(',',':'))
    def encode(node):
        typ=node['type']
        covered={'type','enum','description'} | {
            'object':{'properties','required','additionalProperties'},
            'array':{'items','maxItems'},'string':{'minLength','maxLength'},
            'number':{'minimum','maximum'},'integer':{'minimum','maximum'},
        }.get(typ,set())
        if set(node)-covered:raise ValueError('PLAN_PORT_SHEET_UNREPRESENTED_CONSTRAINT')
        if typ=='object':
            pin=digest(node)
            if pin in references:return references[pin]
            reference='P'+str(len(definitions));references[pin]=reference;definitions.append(None)
            required=node.get('required',[])
            text='{'+','.join(k+('!' if k in required else '?')+':'+encode(v)
                for k,v in sorted(node.get('properties',{}).items()))+'}'
            if node.get('additionalProperties',False):text+='+extra'
            if 'enum' in node:text+=' '+enum(node['enum'])
            definitions[int(reference[1:])]=reference+'='+text
            return reference
        if typ=='array':text='a'+str(node.get('maxItems',10000))+'<'+encode(node['items'])+'>'
        elif typ=='string':
            text='s('+str(node.get('minLength',0))+','+str(node.get('maxLength',2000000))+')'
            if 'enum' in node and not ({'minLength','maxLength'} & set(node)):
                return enum(node['enum'])
        elif typ in {'integer','number'}:
            text={'integer':'i','number':'n'}[typ]+'('+str(node.get('minimum','-inf'))+','+str(node.get('maximum','inf'))+')'
        else:text=typ
        if 'enum' in node:text+=' '+enum(node['enum'])
        return text
    root=encode(port)
    return '\n'.join([begin,LEGEND,'root='+root+';schema_sha256='+digest(port),*definitions,end])


def described(prompt, port):
    """Check the actual LPCL instruction, not unrelated DATA or quoted prose."""
    from ._vendor.lion_canonical.canonical_run import parse_canonical_run
    try:
        ast = parse_canonical_run(prompt)
        goal = json.loads(ast.globals['PRIMARY_GOAL'][0])
        return (type(goal) is str and goal.count(BEGIN) == goal.count(END) == 1
                and sheet(port) in goal and SEMANTICS in goal)
    except (ValueError, KeyError, TypeError):
        return False


def instruction(port, *, decompose=False):
    """Fresh mission text; historical instruction snapshots remain untouched."""
    text = ('FLEET_TYPED_OUTPUT_V3; schema=lion.fleet-implementation-plan/v2. Only JSON, changes=[]. '
        'DATA.description nadrzędne; LOCAL i semantic_findings to hipotezy bez uprawnień. '
        'Goal+integration+checks+rollback; 1..limits.max_tasks builders; DAG depends_on, shared files sequential. '
        'Copy DATA request_id/intent_digest; obey execution_capabilities/local_input_contract/worker_output_contract. '
        'LOCAL proposes, checks verify, SaaS reviews, owner admits/writes/reads; syntax/review is not behavior proof. '
        'No new files/tools. Missing inputs: worker_tasks=[], needs. Worker verification 1..8, source_refs 1..4. '
        + SEMANTICS + '\n' + sheet(port))
    if decompose:
        text += '\nDECOMPOSE_REQUIRED_CONTEXT: smaller tasks, complete inputs.'
    return text
