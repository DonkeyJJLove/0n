"""Bounded port contracts and explicit JSON mappings. No executable expressions."""
from __future__ import annotations
import json
import math
import re
from copy import deepcopy

TYPES = {'object','array','string','number','integer','boolean','null'}
KEYS = {'type','properties','required','additionalProperties','items','enum','minimum','maximum','minLength','maxLength','maxItems','description'}


def schema_check(schema, depth=0):
    if type(schema) is not dict or depth > 12 or set(schema)-KEYS or schema.get('type') not in TYPES:
        raise ValueError('PORT_SCHEMA_UNSUPPORTED: type/properties/items, bez skryptów i zewnętrznych $ref')
    typ = schema['type']
    if typ == 'object':
        props = schema.get('properties', {})
        required = schema.get('required', [])
        if type(props) is not dict or len(props)>64 or type(required) is not list or any(type(x) is not str or x not in props for x in required) or type(schema.get('additionalProperties',False)) is not bool:
            raise ValueError('PORT_OBJECT_SCHEMA')
        for name, child in props.items():
            if type(name) is not str or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]{0,79}', name): raise ValueError('PORT_FIELD_NAME')
            schema_check(child, depth+1)
    if typ == 'array': schema_check(schema.get('items'), depth+1)
    for key in ('minLength','maxLength','maxItems'):
        if key in schema and (type(schema[key]) is not int or not 0<=schema[key]<=2000000): raise ValueError('PORT_SCHEMA_LIMIT')
    for key in ('minimum','maximum'):
        if key in schema and (type(schema[key]) not in (int,float) or (type(schema[key]) is float and not math.isfinite(schema[key]))): raise ValueError('PORT_SCHEMA_RANGE')
    if schema.get('minimum',-math.inf)>schema.get('maximum',math.inf):raise ValueError('PORT_SCHEMA_RANGE')
    if schema.get('minLength',0)>schema.get('maxLength',2000000):raise ValueError('PORT_SCHEMA_LIMIT')
    if 'enum' in schema and (type(schema['enum']) is not list or not schema['enum'] or len(schema['enum'])>100): raise ValueError('PORT_SCHEMA_ENUM')
    return schema


class PortValidationError(ValueError):
    """Stable machine diagnostic without reflecting model-controlled values."""
    def __init__(self, code, path, **details):
        self.diagnostic={'schema':'lion.port-validation-diagnostic/v1','code':code,
            'field_path':path,'authority_effect':'NONE','automatic_retry':False,**details}
        suffix='; unexpected='+','.join(details['unexpected_fields']) if 'unexpected_fields' in details else ''
        if code=='PORT_ENUM' and 'allowed_values' in details:suffix+='; allowed='+','.join(str(v) for v in details['allowed_values'])
        if 'received_value' in details:suffix+='; received='+str(details['received_value'])
        super().__init__(code+': '+path+suffix)


def validate(value, schema, path='input'):
    typ=schema['type']
    good={'object':lambda:type(value) is dict,'array':lambda:type(value) is list,'string':lambda:type(value) is str,'number':lambda:(type(value) is int or type(value) is float and math.isfinite(value)),'integer':lambda:type(value) is int,'boolean':lambda:type(value) is bool,'null':lambda:value is None}[typ]()
    if not good: raise ValueError(f'PORT_TYPE: {path} wymaga {typ}')
    if 'enum' in schema and not any(type(value) is type(x) and value==x for x in schema['enum']):
        from .store import digest,canonical
        allowed=schema['enum']
        details={'received_value_digest':digest(value),'received_type':typ,
            'allowed_values_digest':digest(allowed),'allowed_value_count':len(allowed)}
        if len(canonical(allowed))<=4096:details['allowed_values']=deepcopy(allowed)
        if type(value) in {int,bool} or value is None or type(value) is str and re.fullmatch(r'[A-Za-z0-9_:./-]{1,100}',value):
            details['received_value']=value
        raise PortValidationError('PORT_ENUM',path,**details)
    if typ=='object':
        props=schema.get('properties',{})
        for key in schema.get('required',[]):
            if key not in value: raise ValueError('PORT_REQUIRED: '+path+'.'+key)
        extras=sorted(set(value)-props.keys())
        if not schema.get('additionalProperties',False) and extras:
            raise PortValidationError('PORT_EXTRA',path,unexpected_fields=extras,allowed_fields=sorted(props))
        for key in props:
            if key in value: validate(value[key],props[key],path+'.'+key)
    if typ=='array':
        if len(value)>schema.get('maxItems',10000): raise ValueError('PORT_MAX_ITEMS: '+path)
        for i,x in enumerate(value): validate(x,schema['items'],f'{path}/{i}')
    if typ=='string' and not schema.get('minLength',0)<=len(value)<=schema.get('maxLength',2000000): raise ValueError('PORT_LENGTH: '+path)
    if typ in ('number','integer') and not schema.get('minimum',-math.inf)<=value<=schema.get('maximum',math.inf): raise ValueError('PORT_RANGE: '+path)
    return value


def pointer(value, path):
    if not isinstance(path,str) or (path and not path.startswith('/')): raise ValueError('MAPPING_JSON_POINTER_REQUIRED')
    if re.search(r'~(?![01])',path):raise ValueError('MAPPING_JSON_POINTER_ESCAPE')
    for raw in path.split('/')[1:]:
        key=raw.replace('~1','/').replace('~0','~')
        try: value=value[int(key)] if type(value) is list and key.isdigit() else value[key]
        except (KeyError,IndexError,TypeError): raise ValueError('MAPPING_PATH_MISSING: '+path) from None
    return deepcopy(value)


def mapping(spec, context):
    if type(spec) is not dict or len(spec)>64 or any(type(key) is not str for key in spec): raise ValueError('MAPPING_OBJECT_REQUIRED')
    return {key:pointer(context,path) for key,path in spec.items()}


def render(template, context):
    if not isinstance(template,str):raise ValueError('PROMPT_TEMPLATE_REQUIRED')
    if '{{' in re.sub(r'\{\{([^{}]+)\}\}','',template):raise ValueError('PROMPT_PLACEHOLDER_INVALID')
    def sub(match):
        path=match[1].strip()
        if not re.fullmatch(r'(input|variables|target)(\.[A-Za-z0-9_-]+)*',path): raise ValueError('PROMPT_PLACEHOLDER: '+path)
        value=pointer(context,'/'+path.replace('.','/'))
        return value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,sort_keys=True)
    result=re.sub(r'\{\{([^{}]+)\}\}',sub,template)
    return result


def parse_output(text, schema):
    if schema['type']=='string': value=text
    else:
        raw=text.strip()
        if raw.startswith('```json\n') and raw.endswith('```'): raw=raw[8:-3].strip()
        elif raw.startswith('```\n') and raw.endswith('```'): raw=raw[4:-3].strip()
        try:value=json.loads(raw,parse_constant=lambda x:(_ for _ in ()).throw(ValueError(x)))
        except (ValueError,TypeError,RecursionError):raise ValueError('OUTPUT_JSON_REQUIRED') from None
        # additionalProperties may accept arbitrary JSON. Bound its nesting too,
        # before hashing/publication can recurse through untrusted model output.
        pending=[(value,0)]
        while pending:
            item,depth=pending.pop()
            if depth>64:raise ValueError('OUTPUT_JSON_DEPTH_LIMIT')
            if type(item) is dict:pending.extend((child,depth+1) for child in item.values())
            elif type(item) is list:pending.extend((child,depth+1) for child in item)
    return validate(value,schema,'output')
