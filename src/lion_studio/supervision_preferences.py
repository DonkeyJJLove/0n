"""Per-workspace consent for Studio's fixed synthetic SaaS startup check."""
import json
import os
from pathlib import Path
import tempfile

FILENAME = 'supervision-preferences.json'
SCHEMA = 'lion.supervision-preferences/v1'


def read_auto_saas(workspace):
    path = Path(workspace) / FILENAME
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 512:
            return False
        value = json.loads(path.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        return False
    return (isinstance(value, dict) and set(value) == {'schema', 'auto_saas'}
            and value['schema'] == SCHEMA and value['auto_saas'] is True)


def write_auto_saas(workspace, enabled):
    if type(enabled) is not bool:
        raise ValueError('SUPERVISION_BOOLEAN_REQUIRED')
    destination = Path(workspace) / FILENAME
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=destination.parent,
                                     prefix='.supervision-', delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump({'schema': SCHEMA, 'auto_saas': enabled}, handle)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)
    return enabled
