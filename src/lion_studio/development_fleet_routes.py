"""Immutable, content-addressed fleet routes over the existing device owner.

New configuration is not mission activation. Existing objects, revisions,
sessions and external transports are never migrated by this module.
"""
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
import json

from .communication_devices import TEXT_INPUT, ref
from .communication_contracts import schema_check
from .store import ConflictError, digest

POLICY = 'IMMUTABLE_FLEET_ROUTE_BUNDLE_V1'
PROFILE = 'SOURCE_COORDINATION_V1'
CATALOG = (
    (None, 'fleet_plan_schema_v1_r16_9_3.json', '43a1ad9b4be9fa4600d31583b6d972e7a2831aea344732ae2d735a51930021e3'),
    (PROFILE, 'fleet_plan_schema_v2_r16_9_3.json', '1cf7e5190cdf5bc593b84bfd0bd9f4ad4560e2dc1bc3650455935be4ff5dc49d'),
    (PROFILE, 'fleet_plan_schema_v2_r16_9_4.json', '064644bb0f4198ed855fd6d030b18e657dd87f9431109aec22da60a447a05558'),
    (PROFILE, 'fleet_plan_schema_v2_r16_9_12.json', '75b8fc39a45c334d47e4db2232940041378f412ddc10587ac252ff452cdfb045'),
    (PROFILE, 'fleet_plan_schema_v2_r16_9_13.json', '720d494c4b65d807bf4317650b0d37aee035bdce84dc6c4882182b65d9180d36'))
LEGACY_IDS = {
    None: {'contract':'contract-fleet-implementation', 'binding':'bind-fleet-implementation', 'function':'function-fleet-implementation'},
    PROFILE: {'contract':'contract-fleet-implementation-r16-8', 'binding':'bind-fleet-implementation-r16-8',
              'function':'function-fleet-implementation-r16-8'}}


@lru_cache(maxsize=5)
def _schema_file(name, expected):
    value = json.loads((Path(__file__).with_name('data')/name).read_text(encoding='utf-8'))
    schema_check(value)
    if digest(value) != expected:
        raise ValueError('FLEET_ROUTE_SCHEMA_CATALOG_INTEGRITY: '+name)
    return value


def supported_schemas(profile):
    return [deepcopy(_schema_file(name, pin)) for key, name, pin in CATALOG if key == profile]


def _known_schema(schema, profile):
    if not any(schema == known for known in supported_schemas(profile)):
        raise ConflictError('FLEET_ROUTE_SCHEMA_NOT_REGISTERED: '+str(profile))


def _key(kind, data, profile):
    return {'CONTRACT':'contract', 'BINDING':'bind', 'FUNCTION':'function'}[kind]+'-fleet-owned-'+digest(
        {'policy':POLICY, 'profile':profile, 'kind':kind, 'data':data})


def _check_device(device):
    if device['id'] != 'device-saas' or device['data'].get('driver') != 'SAAS':
        raise ConflictError('FLEET_ROUTE_DEVICE_CHANGED')


def _check_payloads(rows):
    binding = rows['binding']['data']; function = rows['function']['data']
    if (binding.get('device') != ref(rows['device']) or binding.get('contract') != ref(rows['contract'])
            or function.get('binding') != ref(rows['binding'])):
        raise ConflictError('FLEET_ROUTE_EDGE_CHANGED')
    if (rows['contract']['data'].get('input_schema') != TEXT_INPUT
            or binding.get('prompt_template') != '{{input.message}}'
            or binding.get('scope') != {'kind':'PROJECT','source':'NONE'}
            or binding.get('rag') or binding.get('variables') or binding.get('participants')
            or 'transform' in binding or function.get('defaults') != {} or function.get('deck') is not False):
        raise ConflictError('FLEET_ROUTE_CONTRACT_CHANGED')
    _check_device(rows['device'])


def receipt(rows, profile):
    value = {'policy':POLICY, 'profile':profile, 'route':{key:ref(row) for key,row in rows.items()},
             'input_schema_digest':digest(rows['contract']['data']['input_schema']),
             'output_schema_digest':digest(rows['contract']['data']['output_schema'])}
    return {**value, 'bundle_digest':digest(value), 'authority_effect':'NONE'}


def ensure_route(devices, profile, schema):
    """Publish all three definitions atomically, or leave the graph untouched."""
    _known_schema(schema, profile)
    with devices.db() as db:
        device = devices._record(db, 'DEVICE', 'device-saas')
        if device['status'] != 'ACTIVE': raise ConflictError('FLEET_ROUTE_CHANGED: device')
        _check_device(device)
        def ensure(kind, name, data):
            data = devices._validate(db, kind, data)
            key = _key(kind, data, profile)
            try: row = devices._record(db, kind, key)
            except KeyError: row = devices.save(kind, key, name, data, 0)
            if row['status'] != 'ACTIVE' or row['revision'] != 1 or row['data'] != data:
                raise ConflictError('FLEET_ROUTE_OWNED_DEFINITION_CHANGED: '+kind+' '+key)
            return row
        contract = ensure('CONTRACT', 'Flota · kontrakt '+digest(schema)[:12],
            {'input_schema':TEXT_INPUT, 'output_schema':schema})
        binding = ensure('BINDING', 'Flota · bind wersji kontraktu',
            {'device':ref(device), 'contract':ref(contract), 'scope':{'kind':'PROJECT','source':'NONE'},
             'prompt_template':'{{input.message}}'})
        function = ensure('FUNCTION', 'Implementacja przez flotę · wersja kontraktu',
            {'binding':ref(binding), 'defaults':{}, 'deck':False})
        rows = dict(function=function, binding=binding, contract=contract, device=device)
        _check_payloads(rows)
        return rows


def resolve_route(devices, run):
    """Read exactly the route frozen on the run; never seed or select a head."""
    references = run.get('route'); profile = run.get('coordination_profile')
    if type(references) is not dict or set(references) != {'function','binding','contract','device'}:
        raise ConflictError('FLEET_ROUTE_EXACT_REFERENCES_REQUIRED')
    with devices.db() as db:
        rows = {}
        for kind, reference in references.items():
            row = devices._resolve(db, kind.upper(), reference, active=False)
            head = devices._record(db, kind.upper(), row['id'])
            if ref(head) != ref(row) or head['status'] != 'ACTIVE':
                raise ConflictError('FLEET_ROUTE_CHANGED: '+kind)
            rows[kind] = row
        _check_payloads(rows)
        _known_schema(rows['contract']['data']['output_schema'], profile)
        saved = run.get('route_contract')
        if saved is not None:
            if saved != receipt(rows, profile): raise ConflictError('FLEET_ROUTE_BUNDLE_CHANGED')
            for kind in ('contract','binding','function'):
                row = rows[kind]
                if row['id'] != _key(kind.upper(), row['data'], profile) or row['revision'] != 1:
                    raise ConflictError('FLEET_ROUTE_OWNED_IDENTITY_CHANGED: '+kind)
        else:
            legacy = LEGACY_IDS.get(profile)
            if not legacy or any(rows[kind]['id'] != key for kind,key in legacy.items()):
                raise ConflictError('FLEET_ROUTE_LEGACY_IDENTITY_UNSUPPORTED')
        return rows
