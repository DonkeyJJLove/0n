#!/usr/bin/env python3
"""Launch only the prepared scoped Electron copy, paused; never dispatch SaaS."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

from build_scoped_browser_r16_5_1 import owner_guard, workspace_path, desired, verify_copy, no_links, ELECTRON_SHA, EXPECTED_SOURCE

LION_ROOT = (Path.home() / 'AppData/Local/LION')
PROFILE = LION_ROOT / 'r24-c2-staging-browser'
TOKEN_FILE = LION_ROOT / 'secrets' / 'mcp-local-token'
MEDIATOR_FILE = (Path.home() / 'Documents/Codex/2026-09-13/r10-r2-unified/runtime/node-secure-mcp-relay/saas-mediator.dpapi')


def preflight(electron, target, environment):
    check_environment = dict(environment)
    check_environment['ELECTRON_RUN_AS_NODE'] = '1'
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    try:
        result = subprocess.run([str(electron), str(target / 'src' / 'startup-preflight.cjs')],
            cwd=target, env=check_environment, stdin=subprocess.DEVNULL, capture_output=True,
            text=True, encoding='utf-8', errors='replace', timeout=25, creationflags=flags)
    except subprocess.TimeoutExpired as error:
        raise ValueError('BROWSER_PREFLIGHT_TIMEOUT_NO_GUI_STARTED') from error
    try:
        lines = result.stdout.strip().splitlines()
        report = json.loads(lines[-1]) if lines else {}
    except (ValueError, IndexError):
        report = {}
    if (result.returncode != 0 or report.get('schema') != 'lion.browser-startup-preflight/v1'
            or report.get('status') != 'READY' or report.get('sqlite') != 'PASS'
            or report.get('external_dependencies_required') != [] or report.get('profile_opened') is not False):
        diagnostic = report.get('error', 'PREFLIGHT_RUNTIME_NOT_AVAILABLE')
        if not isinstance(diagnostic, str) or not diagnostic.replace('_', '').isalnum():
            diagnostic = 'PREFLIGHT_RUNTIME_NOT_AVAILABLE'
        raise ValueError('BROWSER_PREFLIGHT_FAILED_NO_GUI_STARTED: ' + diagnostic)
    return report


def launch(workspace, check_only=False):
    owner_guard()
    workspace = workspace_path(workspace)
    target, _, expected = desired(workspace)
    pointer = no_links(workspace / 'runtime' / 'browser_bridge' / 'prepared.json')
    if not pointer.is_file() or pointer.stat().st_size > 32768 or json.loads(pointer.read_text(encoding='utf-8')) != expected:
        raise ValueError('BROWSER_SCOPED_PREPARATION_REQUIRED')
    verify_copy(target, expected['files'])
    electron = no_links(EXPECTED_SOURCE / 'node_modules' / 'electron' / 'dist' / 'electron.exe')
    hasher = hashlib.sha256()
    with electron.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            hasher.update(block)
    if hasher.hexdigest() != ELECTRON_SHA:
        raise ValueError('BROWSER_ELECTRON_BINARY_DRIFT')
    if not no_links(PROFILE).is_dir() or not no_links(TOKEN_FILE).is_file():
        raise ValueError('BROWSER_EXISTING_PROFILE_OR_INGRESS_TOKEN_FILE_REQUIRED')
    mediator = no_links(MEDIATOR_FILE)
    if not mediator.is_file() or not 1 <= mediator.stat().st_size <= 32768:
        raise ValueError('EXACT_MEDIATOR_CREDENTIAL_UNAVAILABLE')
    # Do not start a second isolated cookie/dispatch store. Electron's existing
    # same-profile singleton remains the final guard against simultaneous starts.
    connection = socket.socket()
    try:
        connection.settimeout(.5)
        if not check_only and connection.connect_ex(('127.0.0.1', 8794)) == 0:
            raise ValueError('BROWSER_CONTROL_PORT_ALREADY_OWNED_USE_ATTESTED_HEALTH')
    finally:
        connection.close()
    environment = dict(os.environ)
    for name in ('NODE_OPTIONS', 'ELECTRON_RUN_AS_NODE', 'LION_CANONICAL_SAAS_CONVERSATION_ID', 'LION_MEDIATOR_KEY_FILE', 'NODE_PATH'):
        environment.pop(name, None)
    environment.update({'LION_PANEL_URL': 'http://127.0.0.1:8780', 'LION_MISSION_CONTROL_URL': 'http://127.0.0.1:8766',
        'LION_INGRESS_URL': 'http://127.0.0.1:8791', 'LION_BROWSER_CONTROL_PORT': '8794',
        'LION_STUDIO_DEBUG_FILE': str(workspace / 'diagnostics' / 'browser-events.jsonl'),
        'LION_BROWSER_DATA': str(PROFILE), 'LION_RUNTIME_DATA_ROOT': str(LION_ROOT),
        'LION_INGRESS_TOKEN_FILE': str(TOKEN_FILE), 'LION_STUDIO_PYTHON': sys.executable,
        'LION_STUDIO_MEDIATOR_DPAPI_FILE': str(mediator)})
    report = preflight(electron, target, environment)
    if check_only:
        print(json.dumps({'schema': 'lion.scoped-browser-launch/v1', 'status': 'PREFLIGHT_READY',
            'profile_digest': expected['profile_digest'], 'source_sha256': expected['main_sha256'],
            'startup_visibility': 'HIDDEN', 'saas_background_throttling': False, 'background_revision': expected['background_revision'],
            'automatic_queue_dispatch': False, 'authority_effect': 'NONE', 'preflight': report}), flush=True)
        return 0
    command = [str(electron), str(target), '--user-data-dir=' + str(PROFILE)]
    print(json.dumps({'schema': 'lion.scoped-browser-launch/v1', 'status': 'STARTING_PAUSED', 'profile_digest': expected['profile_digest'],
                      'source_sha256': expected['main_sha256'], 'startup_visibility': 'HIDDEN', 'saas_background_throttling': False, 'background_revision': expected['background_revision'],
            'automatic_queue_dispatch': False, 'authority_effect': 'NONE', 'preflight': report}), flush=True)
    # Stay attached so the service supervisor owns a live wrapper process.
    return subprocess.call(command, cwd=target, env=environment, stdin=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True)
    parser.add_argument('--check', action='store_true', help='Validate pinned copy and runtime without opening GUI or profile')
    args = parser.parse_args()
    try:
        return launch(args.workspace, args.check)
    except (ValueError, OSError, KeyError) as error:
        print(json.dumps({'schema': 'lion.scoped-browser-launch/v1', 'status': 'BLOCKED', 'error': str(error), 'automatic_queue_dispatch': False}))
        return 2

if __name__ == '__main__':
    raise SystemExit(main())
