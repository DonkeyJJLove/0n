"""One versioned workspace definition consumed by UI, planning and budget owners."""
from functools import lru_cache
from copy import deepcopy
from pathlib import Path
from hashlib import sha256
import json

@lru_cache(maxsize=1)
def _read():
    raw=Path(__file__).with_name('data').joinpath('workspace_contracts.json').read_bytes()
    if len(raw)>65536:raise ValueError('WORKSPACE_CONTRACT_SIZE')
    value=json.loads(raw)
    if value.get('schema')!='lion.workspace-contracts/v1' or value.get('owner')!='STUDIO_WORKSPACE':
        raise ValueError('WORKSPACE_CONTRACT_IDENTITY')
    return {**value,'sha256':sha256(raw).hexdigest(),'qualification':'VERSIONED_DEFINITION;NOT_RUNTIME_OBSERVATION_OR_AUTHORITY'}

def contract():return deepcopy(_read())

def source_mounts(definition):
    """The serving owner and its static source view consume one declaration."""
    row=definition.get('source_navigation',{}).get('web_assets')
    if row is None:return []
    if (type(row)is not dict or set(row)!={'route_prefix','source_prefix','module_directory','owner'}
            or any(type(value)is not str for value in row.values())
            or row['route_prefix']!='/'or row['source_prefix']!='src/lion_studio/'+row['module_directory']
            or not row['module_directory'].isidentifier()or row['owner']!='src/lion_studio/server.py:WEB'):
        raise ValueError('WORKSPACE_SOURCE_MOUNT_CONTRACT')
    return [deepcopy(row)]

def static_web_directory(package_directory):
    rows=source_mounts(_read())
    if len(rows)!=1:raise ValueError('WORKSPACE_STATIC_WEB_MOUNT_REQUIRED')
    return Path(package_directory)/rows[0]['module_directory']

def budget_bounds():return {key:tuple(value) for key,value in _read()['budgets']['bounds'].items()}
