"""Use the original pinned browser tools for an exact owner-bound installation."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from .runtime_bootstrap import RuntimeProfileError, _file_hash, _path

RELATIVE_ROOT = Path('runtime/browser_bridge/source-capsule-r16_5_1')
CONFIGURE = 'tools/configure_browser_bridge_r16_5_1.py'
BUILDER = 'tools/browser_bridge/build_scoped_browser_r16_5_1.py'
LAUNCHER = 'tools/browser_bridge/launch_scoped_browser_r16_5_1.py'
MANIFEST_SHA256 = '61cdb8ba0294923e0e2830b86bb9a60994e5736a02cbb88ebaa5c8e99e34dba8'
CONFIGURE_SHA256 = '3b3e8b08a7c6f348dc6f5a08d5c9b12d53d6947e2c2586957e7a17f30e5a18c8'
# Preserve the verified script's sibling imports, exclude site/PYTHON* paths,
# and leave the closed source directory free of interpreter-generated files.
PYTHON_FLAGS = ('-E', '-s', '-S', '-B', '-X', 'utf8')


def verify(root, manifest):
    """Check all import/resource paths and reject extra entries before execution."""
    if not isinstance(manifest, list) or len(manifest) != 16 or any(
            not isinstance(entry, dict) or set(entry) != {'path', 'sha256'}
            or not isinstance(entry['path'], str) or not isinstance(entry['sha256'], str)
            for entry in manifest):
        raise RuntimeProfileError('RUNTIME_BROWSER_CAPSULE_MANIFEST_CHANGED')
    entries = sorted(manifest, key=lambda entry: entry['path'])
    digest = hashlib.sha256(json.dumps(entries, sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest()
    if digest != MANIFEST_SHA256:
        raise RuntimeProfileError('RUNTIME_BROWSER_CAPSULE_MANIFEST_CHANGED')
    try:
        root = _path(str(root), root, root)
        pins = {item['path']: item['sha256'] for item in manifest}
        pins[CONFIGURE] = CONFIGURE_SHA256
        directories = {'', 'tools', 'tools/browser_bridge'}
        for directory in sorted(directories):
            folder = _path(str(root / directory), root, root, roots=(root,))
            with os.scandir(folder) as children:
                for child in children:
                    name = (Path(directory) / child.name).as_posix()
                    if name not in pins and name not in directories:
                        raise RuntimeProfileError('RUNTIME_BROWSER_CAPSULE_UNEXPECTED_ENTRY')
        for name, expected in pins.items():
            path = _path(str(root / name), root, root, roots=(root,))
            if _file_hash(path, 8 * 1024 * 1024) != expected:
                raise RuntimeProfileError('RUNTIME_BROWSER_CAPSULE_FILE_CHANGED')
    except OSError as error:
        raise RuntimeProfileError('RUNTIME_BROWSER_CAPSULE_CONTENT_UNAVAILABLE') from error
    return root


def select(profile, service, workspace, source_root):
    """Match the installed profile including its captured interpreter and owner."""
    if profile.get('profile_id') != 'moon-pr456-r16_9_1' or service.get('id') != 'browser_bridge':
        return None
    root = workspace / RELATIVE_ROOT
    if not os.path.lexists(root):
        return None
    from .canonical_runtime import _template
    from .runtime_bootstrap import _captured_profile, _json
    template = _template(source_root)
    current = _json(profile)
    if current != _json(template) and current != _json(_captured_profile(template, workspace, source_root)):
        return None
    return verify(root, service['start']['source_manifest'])


def run_helper(root, manifest, name, workspace, *, apply=False, upgrade_known=False):
    if name not in (CONFIGURE, BUILDER):
        raise RuntimeProfileError('RUNTIME_BROWSER_CAPSULE_UNKNOWN_HELPER')
    verify(root, manifest)
    command = [sys.executable, *PYTHON_FLAGS, str(root / name), '--workspace', str(workspace)]
    if apply:
        command.append('--apply')
    if upgrade_known:
        command.append('--upgrade-known')
    try:
        result = subprocess.run(command, cwd=root, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=120, shell=False)
        report = json.loads(result.stdout.decode('utf-8'))
    except (subprocess.TimeoutExpired, UnicodeError, ValueError) as error:
        raise RuntimeProfileError('RUNTIME_BROWSER_CAPSULE_HELPER_FAILED') from error
    if not isinstance(report, dict) or not isinstance(report.get('status'), str):
        raise RuntimeProfileError('RUNTIME_BROWSER_CAPSULE_HELPER_FAILED')
    if result.returncode or report['status'] == 'BLOCKED':
        code = str(report.get('error', '')).split(':', 1)[0]
        raise RuntimeProfileError(code if code.startswith('BROWSER_') and code.isascii()
                                  and code.replace('_', '').isalnum() else 'RUNTIME_BROWSER_CAPSULE_HELPER_FAILED')
    return report
