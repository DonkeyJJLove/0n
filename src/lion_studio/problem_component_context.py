"""Frozen component names and source addresses from the existing SelfModel.

This is a directory of declarations, not source content, perception or edit
scope. It is captured by the mission owner before the request digest is made.
No model/client supplied catalog, filesystem scan or runtime claim is used.
"""
from copy import deepcopy
from pathlib import Path
import re

from .store import digest

SCHEMA='lion.problem-ui-component-index/v1'
ROOT='/input_context/ui_component_index'
QUALIFICATION='FROZEN_OWNER_COMPONENT_DECLARATIONS;SOURCE_CONTENT_UNREAD;NO_RUNTIME_PROOF_OR_EDIT_AUTHORITY'


def snapshot(owner, coordination_policy, reference):
    """Capture one owner catalog only for a new UI generation request.

    The catalog digest binds complete declarations; the retained projection
    keeps exact names, locators and source references with definition digests.
    Actual file bytes still need ordinary source.read and current source pins.
    """
    from .problem_generation import POLICY
    if coordination_policy!=POLICY or type(reference) is not dict or reference.get('kind')!='UI_COMPONENT':
        return None
    model=getattr(owner,'model',None)
    catalog=getattr(model,'catalog',None)
    if not callable(catalog):return None
    if Path(model.source_root).resolve()!=Path(owner.root).resolve():
        raise ValueError('PROBLEM_COMPONENT_CATALOG_SOURCE_ROOT_CHANGED')
    value=deepcopy(catalog())
    from .self_model import CATALOG_SCHEMA,_source_path
    if (type(value) is not dict or value.get('schema')!=CATALOG_SCHEMA
            or type(value.get('items')) is not list or not 1<=len(value['items'])<=250
            or type(value.get('catalog_digest')) is not str
            or not re.fullmatch('[0-9a-f]{64}',value['catalog_digest'])):
        raise ValueError('PROBLEM_COMPONENT_CATALOG_OWNER_BINDING')
    base={key:deepcopy(item) for key,item in value.items()
        if key not in {'catalog_digest','coverage','runtime_effect'}}
    definitions=[];components={}
    for row in value['items']:
        if type(row) is not dict:raise ValueError('PROBLEM_COMPONENT_CATALOG_OWNER_BINDING')
        definition={key:deepcopy(item) for key,item in row.items()
            if key not in {'artifact_ref','definition_id','definition_digest'}}
        if row.get('definition_digest')!=digest(definition):
            raise ValueError('PROBLEM_COMPONENT_DEFINITION_DIGEST_CHANGED')
        identifier=definition.get('component_id')
        if type(identifier) is not str or identifier in components:
            raise ValueError('PROBLEM_COMPONENT_CATALOG_IDENTITY')
        sources=definition.get('source_refs')
        if type(sources) is not list:raise ValueError('PROBLEM_COMPONENT_CATALOG_SOURCE_REFS')
        for source in sources:
            selected=source.get('path') if type(source) is dict else None
            if (type(selected) is str and
                    selected.replace('\\','/').casefold()=='tests/fixtures/automatic_context_r16_7_5.html'):
                raise ValueError('PROBLEM_EXCLUDED_HISTORICAL_FIXTURE')
            _source_path(selected)
        components[identifier]={'name':definition['name'],'role':definition['role'],
            'definition_revision':definition['definition_revision'],
            'definition_digest':row['definition_digest'],
            'selectors':deepcopy(definition['selectors']),'source_refs':deepcopy(sources)}
        definitions.append(definition)
    base['items']=definitions
    if digest(base)!=value['catalog_digest']:
        raise ValueError('PROBLEM_COMPONENT_CATALOG_DIGEST_CHANGED')
    # A short text directory can be paged without carrying every component's
    # repeated source references. Each exact id addresses its retained detail.
    ordered=sorted(components.items(),key=lambda item:(item[1]['name'].casefold(),item[0]))
    names='\n'.join(identifier+'\t'+row['name'] for identifier,row in ordered)
    selected=next((row for row in definitions if row['component_id']==reference.get('id')),None)
    parent=selected.get('parent_component_id') if selected else None
    siblings={row['component_id'] for row in definitions if parent is not None
        and row.get('parent_component_id')==parent}
    nearby=('\n'.join(identifier+'\t'+row['name'] for identifier,row in ordered if identifier in siblings)
        if siblings else names)
    return {'schema':SCHEMA,'catalog_digest':value['catalog_digest'],
        'component_count':len(components),'names':names,'nearby':nearby,'components':components,
        'nearby_basis':{'component_id':reference.get('id'),'parent_component_id':parent,
            'selection':'SAME_DECLARED_PARENT' if siblings else 'ALL_DECLARED_COMPONENTS'},
        'source_pin_status':'CATALOG_OWNER_DIGEST;FILE_BYTES_NOT_ACQUIRED',
        'qualification':QUALIFICATION,'authority_effect':'NONE'}


def pointer(state):
    """Small discovery hint; the frozen directory remains in context.read."""
    value=state.get('context',{}).get('ui_component_index')
    if type(value) is not dict or value.get('schema')!=SCHEMA:return None
    result={'read':ROOT+'/nearby','all_names':ROOT+'/names','details':ROOT+'/components'}
    nearby=value.get('nearby')
    if not state.get('goal_agenda') and type(nearby)is str and len(nearby)<=1200:
        # Exact declared names avoid blind filename searches. This is still
        # a declaration directory, never acquired code or inferred edit scope.
        result['nearby_names']=nearby
        result['qualification']='OWNER_NAMES_LITERAL;SOURCE_CONTENT_UNREAD'
    return result
