"""Opt-in file delivery for newly bound cognitive missions.

The same exact selected input is materialized for either model provider. SaaS
gets a small control envelope and uses the existing Sentinel file-read tool;
LOCAL still gets literal input through its measured host adapter. No source
write, model call, queue operation or authority is performed here.
"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path

from . import resource_transport

CONFIG = 'configs/cognitive-resources.moon-r106.json'
CONFIG_SCHEMA = 'lion.cognitive-resource-configuration/v1'
POLICY = resource_transport.POLICY


def configuration(source_root, workspace, *, platform=None):
    """Freeze the explicit installed reader binding in a NEW mission only."""
    if (os.name if platform is None else platform) != 'nt':
        return None
    path = Path(source_root) / CONFIG
    if not path.is_file():
        return None
    with path.open('rb') as handle:
        raw = handle.read(4097)
    if len(raw) > 4096:
        raise ValueError('COGNITIVE_RESOURCE_CONFIGURATION_SIZE')
    value = json.loads(raw.decode('utf-8'))
    if (type(value) is not dict or set(value) != {'schema', 'enabled', 'host_id', 'allowed_read_root'}
            or value.get('schema') != CONFIG_SCHEMA or type(value.get('enabled')) is not bool
            or value.get('host_id') != resource_transport.HOST_ID
            or type(value.get('allowed_read_root')) is not str):
        raise ValueError('COGNITIVE_RESOURCE_CONFIGURATION_INVALID')
    if not value['enabled']:
        return None
    root = Path(value['allowed_read_root'])
    destination = Path(workspace)
    if not root.is_absolute() or not destination.is_absolute():
        raise ValueError('COGNITIVE_RESOURCE_READ_ROOT_INVALID')
    try:
        destination.resolve().relative_to(root.resolve())
    except ValueError:
        raise ValueError('COGNITIVE_RESOURCE_WORKSPACE_NOT_READABLE') from None
    return {'policy': POLICY, 'host_id': value['host_id'],
            'workspace': str(destination), 'allowed_read_root': str(root),
            'configuration_sha256': hashlib.sha256(raw).hexdigest(),
            'delivery': 'EXACT_FILES;HOST_MATERIALIZATION_IS_NOT_MODEL_READ'}


def enabled(run):
    value = run.get('context', {}).get('cognitive_resource_input')
    return (type(value) is dict and value.get('policy') == POLICY
            and value.get('host_id') == resource_transport.HOST_ID)


def prepare(run, call, workspace):
    if not enabled(run):
        raise ValueError('COGNITIVE_RESOURCE_MISSION_BINDING_CHANGED')
    value = run['context']['cognitive_resource_input']
    if value.get('workspace') != str(Path(workspace)):
        raise ValueError('COGNITIVE_RESOURCE_MISSION_BINDING_CHANGED')
    return resource_transport.prepare(workspace, run, call)


def transport_record(call):
    """Pure public carrier, distinct from the complete archived model input."""
    descriptor = call.get('cognitive_resource_input')
    if type(descriptor) is not dict:
        return None
    return deepcopy(descriptor)


def verify_call(run, call, workspace):
    descriptor = transport_record(call)
    if descriptor is None:
        return None
    if not enabled(run) or run['context']['cognitive_resource_input']['workspace'] != str(Path(workspace)):
        raise ValueError('COGNITIVE_RESOURCE_MISSION_BINDING_CHANGED')
    resource_transport.validate_binding(descriptor, run, call)
    return resource_transport.verify(descriptor, workspace=workspace)
