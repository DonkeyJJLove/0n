"""A typed local-model service extension consumed by the existing supervisor.

Only a watch-only local_model on the exact same loopback health URL may be
extended. An existing custom starter, disabled profile or absent extension is
preserved. No runtime profile, service, process or database is written here.
"""
from copy import deepcopy
import json
from pathlib import Path

EXTENSION = 'configs/local-model-service.moon-r16_9_46.json'


def local_autostart_requested(workspace, source_root):
    from .runtime_bootstrap import load_runtime_profile
    profile = load_runtime_profile(workspace, source_root)
    if not profile.get('runtime_enabled') or not profile['autostart']['enabled']:
        return False
    return bool(extend_watch_only_local_model(profile, workspace, source_root).get('local_model_extension'))


def extend_watch_only_local_model(profile, workspace, source_root):
    rows = profile.get('services', [])
    subject = next((row for row in rows if row['id'] == 'local_model'), None)
    path = Path(source_root) / EXTENSION
    if not profile.get('runtime_enabled') or subject is None or subject.get('start') or not path.exists():
        return profile
    from .runtime_bootstrap import (_path, _file_owner_identity, current_identity,
                                    validate_profile, RuntimeProfileError, RuntimeOwnerMismatch)
    path = _path(str(path), Path(workspace), Path(source_root), roots=(Path(source_root).resolve(),))
    if not path.is_file() or path.stat().st_size > 65536:
        raise RuntimeProfileError('LOCAL_MODEL_EXTENSION_INVALID_FILE')
    if _file_owner_identity(path) != current_identity():
        raise RuntimeOwnerMismatch('LOCAL_MODEL_EXTENSION_FILE_OWNER_MISMATCH')
    extension = json.loads(path.read_text(encoding='utf-8-sig'),
        parse_constant=lambda _: (_ for _ in ()).throw(RuntimeProfileError('LOCAL_MODEL_EXTENSION_NONFINITE')))
    validated = validate_profile(extension, workspace, source_root)
    services = validated['services']
    if (len(services) != 1 or services[0]['id'] != 'local_model'
            or services[0]['health_url'] != subject['health_url'] or services[0]['dependencies']
            or services[0].get('token_file') or not services[0].get('start')
            or services[0]['start']['kind'] != 'external_python'
            or validated['autostart'] != {'enabled':False, 'service_ids':[]}):
        raise RuntimeProfileError('LOCAL_MODEL_EXTENSION_SCOPE')
    result = deepcopy(profile)
    result['services'] = [deepcopy(services[0]) if row['id'] == 'local_model' else row for row in result['services']]
    result['local_model_extension'] = {'path':str(path), 'profile_digest':validated['profile_digest'],
        'scope':'WATCH_ONLY_LOCAL_MODEL_START_ONLY;HOST_PROFILE_AND_OTHER_SERVICES_UNCHANGED'}
    return result
