#!/usr/bin/env python3
"""Bind Studio to its existing scoped browser; do not launch, log in, or send."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile


BUILDER = Path(__file__).resolve().parent / 'browser_bridge' / 'build_scoped_browser_r16_5_1.py'
SPEC = importlib.util.spec_from_file_location('lion_studio_browser_configuration_builder', BUILDER)
preparation = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preparation)

TOKEN_FILE = (Path.home() / 'AppData/Local/LION/secrets/mcp-local-token')
EXPECTED_PROFILE = '6ddf21d0c0ed5d5e151887cd2967be65cdd9826bff2fe5017ac07316b558b15b'
EXPECTED_MAIN = '75b00fb1c7b8a5efa513580467a1baaad2ab26d71d7c811a0d7d47bad338fc7c'
PREVIOUS_PROFILE = '1eb15d6c84ff2584752e9f0e18ce4d25882d61d1cb874ca880ee39ab2c68e3da'
PREVIOUS_MAIN = '80ba734e06da97bd745c123911479eaf71772624b68b100cf6019e01e6084162'
PREVIOUS_R9_3_PROFILE = '3129ee0961274a1c3cbb647804a2c71a7ab01e9003ea162c7fa01e379a1e2868'
PREVIOUS_R9_3_MAIN = '3e9193911d51c4fb24de2dd63ce409b2c35d7bb4ec3b2d198a7466a8f1ce4d0f'
KNOWN_PREVIOUS = {'cc319f78b080b814953a12a453325d2f6a8fe840ce66108e642d03c5f7de6d10': '1fa5bd100157dd5052ce9ae8dc33cdeeb2e9f70c10bec41be1f3e4807fe31d53', '3fd0c7962632dbd81e44e754258d6982f53e4b7e77375d7ca78bf267f44e4c2d': '4f52e20635343a0cfa79e968be2946cf1e153419c62c1372d8e2058a13f8e032', '7f8f25c7fbc2a7c1cbe5723d4d54e5bec06c595a6c94f831c0589a507c4e641c': '4a19a6f255d573b42248209a5a38ab1c91c995003bca07f4c89422ddfdba3dca', 'e3d99ef02aca1c2a5a455a228d0a35cdc14f2abdd6e6db2dfa699ce871105e49':'7248d537bbc7e7225870c0d355cf1b53a6c8ed9a436e39c49a9a986da2fe9e47', '1a2d23939af284c6d7d2c406ab573881d3f67c2802a7a1d57a45c678bb4ddc2f': 'd53a3d72bf2d62a96815beeb2b7fb6a0097da0c241139f5af82436548d48af2d', '44a91d7e84de6a56a9b264ae0ff40f9989e4eacd9fe5d6694625ce51206382b2': 'dea4f66266c8af0acd56965d7fc48f9375d82c9f1346df95f67a85c8c8806477', '377105451be72db61bf7063bf95d7e55376657394daf725579dd001285f7fa9a':'62cb532656d7edc6a0c60797a06382a4483782fbc9ad916982597e9a3e8b3198','45c2efed36898ef63061361852054cf58c0674ec992dada64c8f2ca704a512fe': '69699cf7e22e672ad34fde73ae638db4b9bb8c8aa3b1d0ef4cb2a5e8ec310f25', PREVIOUS_MAIN: PREVIOUS_PROFILE, PREVIOUS_R9_3_MAIN: PREVIOUS_R9_3_PROFILE}
SCHEMA = 'lion.studio-browser-bridge-configuration/v1'
CONFIG_SCHEMA = 'lion.studio-browser-bridge/v1'
ORIGIN = 'http://127.0.0.1:8794'


def _unique_keys(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('BROWSER_CONFIGURATION_CONFLICT')
        value[key] = item
    return value


def _configuration_snapshot(path):
    preparation.no_links(path)
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(metadata.st_mode) or not 1 <= metadata.st_size <= 32768:
        raise ValueError('BROWSER_CONFIGURATION_CONFLICT')
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_keys)
    except (UnicodeError, ValueError) as error:
        raise ValueError('BROWSER_CONFIGURATION_CONFLICT') from error
    preparation.no_links(path)
    after = path.lstat()
    before_key = (metadata.st_dev, metadata.st_ino, metadata.st_size, metadata.st_mtime_ns, metadata.st_mode)
    after_key = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_mode)
    if before_key != after_key or len(raw) != after.st_size:
        raise ValueError('BROWSER_CONFIGURATION_CONCURRENT_CHANGE')
    return raw, value


def _configuration_state(path, expected, upgrade_known=False):
    snapshot = _configuration_snapshot(path)
    if snapshot is None:
        return 'MISSING'
    _, value = snapshot
    if value != expected:
        if upgrade_known and any(value == {**expected, 'profile_sha256': main} for main in KNOWN_PREVIOUS):
            return 'KNOWN_PREVIOUS'
        raise ValueError('BROWSER_CONFIGURATION_CONFLICT')
    return 'MATCHING'


def _stage(workspace, raw, prefix='.browser-bridge-'):
    descriptor, name = tempfile.mkstemp(prefix=prefix, suffix='.json', dir=workspace)
    path = Path(name)
    try:
        with os.fdopen(descriptor, 'wb') as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def _backup_exact(workspace, raw, label='pre-r16_5_1'):
    digest = hashlib.sha256(raw).hexdigest()
    path = workspace / ('browser_bridge.' + label + '.' + digest + '.json')
    preparation.no_links(path)
    if path.exists():
        if not path.is_file() or path.read_bytes() != raw:
            raise ValueError('BROWSER_CONFIGURATION_BACKUP_CONFLICT')
        return path
    staged = _stage(workspace, raw)
    try:
        try:
            os.link(staged, path, follow_symlinks=False)
        except FileExistsError:
            preparation.no_links(path)
            if not path.is_file() or path.read_bytes() != raw:
                raise ValueError('BROWSER_CONFIGURATION_BACKUP_CONFLICT')
        if path.read_bytes() != raw:
            raise ValueError('BROWSER_CONFIGURATION_BACKUP_CONFLICT')
        return path
    finally:
        staged.unlink(missing_ok=True)


def _restore_capture(path, capture, raw):
    """Restore only an absent pointer; preserve both sides of a concurrent edit."""
    preparation.no_links(path)
    try:
        os.link(capture, path, follow_symlinks=False)
    except FileExistsError:
        preparation.no_links(path)
        if not path.is_file() or path.read_bytes() != raw:
            _backup_exact(path.parent, raw, label='conflict-r16_5')


def _upgrade_configuration(path, expected, original):
    """Capture the old pointer then create the new one without overwrite.

    A second compare before capture and a comparison of the atomically captured
    bytes close the read/replace gap. Publication uses NO_REPLACE. A concurrent
    custom pointer is preserved; captured custom data is restored or archived.
    """
    workspace = path.parent
    raw = original[0]
    backup = _backup_exact(workspace, raw)
    if _configuration_snapshot(path) != original:
        raise ValueError('BROWSER_CONFIGURATION_CONCURRENT_CHANGE')
    staged = _stage(workspace, (preparation.canonical(expected) + '\n').encode('utf-8'))
    capture = _stage(workspace, b'', prefix='.browser-bridge-captured-pre-r16_5_1-')
    captured = False
    safe_to_remove = False
    try:
        preparation.no_links(path)
        os.replace(path, capture)
        captured = True
        metadata = capture.lstat()
        if not stat.S_ISREG(metadata.st_mode) or not 1 <= metadata.st_size <= 32768:
            # Restore a captured ordinary file without reading an oversized
            # custom value. Other objects remain intact for explicit recovery.
            if stat.S_ISREG(metadata.st_mode):
                try:
                    os.link(capture, path, follow_symlinks=False)
                    safe_to_remove = True
                except OSError:
                    pass
            raise ValueError('BROWSER_CONFIGURATION_CAPTURE_REQUIRES_REVIEW')
        captured_raw = capture.read_bytes()
        if captured_raw != raw:
            _restore_capture(path, capture, captured_raw)
            safe_to_remove = True
            raise ValueError('BROWSER_CONFIGURATION_CONCURRENT_CHANGE')
        captured_snapshot = _configuration_snapshot(capture)
        if captured_snapshot is None or captured_snapshot != original:
            if captured_snapshot is not None:
                _restore_capture(path, capture, captured_snapshot[0])
                safe_to_remove = True
            raise ValueError('BROWSER_CONFIGURATION_CONCURRENT_CHANGE')
        safe_to_remove = True  # Exact original is already in its verified backup.
        try:
            os.link(staged, path, follow_symlinks=False)
        except FileExistsError:
            # Another publisher may finish the same upgrade. A custom pointer
            # is never replaced, even though we hold the original old bytes.
            if _configuration_state(path, expected) != 'MATCHING':
                raise ValueError('BROWSER_CONFIGURATION_CONCURRENT_CHANGE')
        except OSError:
            _restore_capture(path, capture, raw)
            safe_to_remove = True
            raise
        if _configuration_state(path, expected) != 'MATCHING':
            raise ValueError('BROWSER_CONFIGURATION_POINTER_VERIFICATION_FAILED')
        return backup
    finally:
        staged.unlink(missing_ok=True)
        if safe_to_remove or not captured and capture.exists() and capture.stat().st_size == 0:
            capture.unlink(missing_ok=True)


def configure(workspace, apply=False, upgrade_known=False):
    """Plan, create a missing binding, or explicitly migrate an exact known one.

    Planning accepts a known, not-yet-prepared browser copy so an installer can
    check all conflicts before writing its payload. Applying requires the exact
    current immutable preparation. Credentials are checked by metadata only.
    """
    preparation.owner_guard()
    workspace = preparation.workspace_path(workspace)
    receipt = preparation.prepare(workspace, apply=False)
    if (receipt.get('profile_digest') != EXPECTED_PROFILE
            or receipt.get('main_sha256') != EXPECTED_MAIN
            or receipt.get('automatic_queue_dispatch') is not False
            or receipt.get('status') not in {'ALREADY_PREPARED', 'PLANNED', 'UPDATE_PREPARED_FROM_R114_PREDECESSOR',
                'UPDATE_PREPARED_FROM_R73', 'UPDATE_PREPARED_FROM_R8_2', 'UPDATE_PREPARED_FROM_R9',
                'UPDATE_PREPARED_FROM_R9_3_R16_1', 'UPDATE_PREPARED_FROM_R16_6_3', 'UPDATE_PREPARED_FROM_R16_7_2',
                'UPDATE_PREPARED_FROM_R16_7_7', 'UPDATE_PREPARED_FROM_R16_7_8', 'UPDATE_PREPARED_FROM_R16_9',
                'UPDATE_PREPARED_FROM_R16_9_19', 'UPDATE_PREPARED_FROM_R16_9_49', 'UPDATE_PREPARED_FROM_R16_7_3',
                'UPDATE_PREPARED_FROM_R16_5_1', 'UPDATE_PREPARED_FROM_R16_4', 'UPDATE_PREPARED_FROM_R16_2'}):
        raise ValueError('BROWSER_CONFIGURATION_PREPARATION_NOT_RECOGNIZED')
    ready = receipt['status'] == 'ALREADY_PREPARED'
    if apply and not ready:
        raise ValueError('BROWSER_CONFIGURATION_PREPARATION_REQUIRED')

    token = preparation.no_links(TOKEN_FILE.absolute())
    try:
        metadata = token.lstat()
    except FileNotFoundError as error:
        raise ValueError('BROWSER_CONFIGURATION_EXISTING_TOKEN_FILE_REQUIRED') from error
    if not stat.S_ISREG(metadata.st_mode) or not 1 <= metadata.st_size <= 8192:
        raise ValueError('BROWSER_CONFIGURATION_EXISTING_TOKEN_FILE_REQUIRED')
    expected = {'schema': CONFIG_SCHEMA, 'url': ORIGIN, 'token_file': str(token), 'profile_sha256': EXPECTED_MAIN}
    path = workspace / 'browser_bridge.json'
    original = _configuration_snapshot(path)
    state = _configuration_state(path, expected, upgrade_known)
    planned_backup = None
    previous_main = original[1].get('profile_sha256') if original else None
    previous_profile = KNOWN_PREVIOUS.get(previous_main)
    if state == 'KNOWN_PREVIOUS':
        if original is None or previous_profile is None or original[1] != {**expected, 'profile_sha256': previous_main}:
            raise ValueError('BROWSER_CONFIGURATION_CONCURRENT_CHANGE')
        digest = hashlib.sha256(original[0]).hexdigest()
        planned_backup = workspace / ('browser_bridge.pre-r16_5_1.' + digest + '.json')
        preparation.no_links(planned_backup)
        if planned_backup.exists() and (not planned_backup.is_file() or planned_backup.read_bytes() != original[0]):
            raise ValueError('BROWSER_CONFIGURATION_BACKUP_CONFLICT')
    result = {'schema': SCHEMA, 'mode': 'APPLY' if apply else 'PLAN',
              'status': 'ALREADY_CONFIGURED' if state == 'MATCHING' else 'UPGRADE_KNOWN_PLANNED' if state == 'KNOWN_PREVIOUS' else 'PLANNED',
              'configuration_path': str(path), 'url': ORIGIN,
              'profile_digest': EXPECTED_PROFILE, 'profile_sha256': EXPECTED_MAIN,
              'preparation_status': receipt['status'], 'preparation_ready': ready,
              'credentials_read': False, 'launch_performed': False,
              'automatic_queue_dispatch': False, 'authority_effect': 'NONE'}
    if planned_backup is not None:
        result.update(backup_path=str(planned_backup), previous_profile_digest=previous_profile,
                      previous_profile_sha256=previous_main,
                      previous_configuration_sha256=hashlib.sha256(original[0]).hexdigest())
    if not apply or state == 'MATCHING':
        return result
    if state == 'KNOWN_PREVIOUS':
        if original is None or previous_profile is None or original[1] != {**expected, 'profile_sha256': previous_main}:
            raise ValueError('BROWSER_CONFIGURATION_CONCURRENT_CHANGE')
        backup = _upgrade_configuration(path, expected, original)
        return {**result, 'status': 'UPGRADED_KNOWN_PROFILE', 'backup_path': str(backup),
                'previous_profile_digest': previous_profile,
                'previous_profile_sha256': previous_main,
                'previous_configuration_sha256': hashlib.sha256(original[0]).hexdigest()}
    # A hard link publishes the complete fsynced document without replacing an
    # existing file (including a configuration created concurrently). On the
    # bound Windows NTFS workspace this is an atomic create, not an overwrite.
    preparation.no_links(workspace)
    descriptor, temporary_name = tempfile.mkstemp(prefix='.browser-bridge-', suffix='.json', dir=workspace)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(preparation.canonical(expected) + '\n')
            handle.flush()
            os.fsync(handle.fileno())
        preparation.no_links(path)
        try:
            os.link(temporary, path, follow_symlinks=False)
        except FileExistsError:
            if _configuration_state(path, expected) == 'MATCHING':
                return {**result, 'status': 'ALREADY_CONFIGURED'}
            raise ValueError('BROWSER_CONFIGURATION_CONFLICT')
        if _configuration_state(path, expected) != 'MATCHING':
            raise ValueError('BROWSER_CONFIGURATION_POINTER_VERIFICATION_FAILED')
        return {**result, 'status': 'CONFIGURED'}
    finally:
        temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True)
    parser.add_argument('--apply', action='store_true', help='Create or explicitly migrate the binding after browser preparation')
    parser.add_argument('--upgrade-known', action='store_true', help='Migrate only the exact recognized prior binding, retaining its bytes')
    args = parser.parse_args(argv)
    try:
        print(json.dumps(configure(args.workspace, args.apply, args.upgrade_known), ensure_ascii=False))
        return 0
    except (ValueError, OSError, KeyError) as error:
        # Only symbolic errors are emitted: OS exceptions can contain paths or
        # arbitrary text supplied by a custom configuration.
        code = str(error) if isinstance(error, ValueError) else 'BROWSER_CONFIGURATION_IO_ERROR'
        if not code.startswith('BROWSER_'):
            code = 'BROWSER_CONFIGURATION_INVALID'
        print(json.dumps({'schema': SCHEMA, 'mode': 'APPLY' if args.apply else 'PLAN',
                          'status': 'BLOCKED', 'error': code, 'credentials_read': False,
                          'launch_performed': False, 'automatic_queue_dispatch': False,
                          'authority_effect': 'NONE'}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
