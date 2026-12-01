"""Inventory a checkout's file metadata, including private and ignored paths. Python 3.11+."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
import subprocess


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def git(root, *args, data=None, allowed=(0,)):
    proc = subprocess.run(['git', '-C', str(root), *args], input=data, capture_output=True,
                          env={**os.environ, 'GIT_OPTIONAL_LOCKS': '0'})
    if proc.returncode not in allowed:
        raise RuntimeError(f'Git {args[0]} failed with status {proc.returncode}')
    return proc.stdout


def decode_paths(raw):
    return [p.decode('utf-8', 'surrogateescape') for p in raw.split(b'\0') if p]


def local_group(path):
    parts = path.split('/')
    top = parts[0]
    if top == 'workspace':
        return 'operator_workspace'
    if '.venv' in parts or 'node_modules' in parts:
        return 'dependencies'
    if any(s in parts for s in ('__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache')) or path.endswith(('.pyc', '.pyo')):
        return 'cache'
    if top in ('build', 'dist', 'reports', 'results') or any(s.endswith('.egg-info') for s in parts):
        return 'build_and_reports'
    if top in ('.idea', '.vscode'):
        return 'editor'
    if top == '.lion-upgrade-backups':
        return 'upgrade_backups'
    return 'other_local'


def collect(root):
    started = utc_now()
    root = root.resolve(strict=True)
    actual = Path(os.fsdecode(git(root, 'rev-parse', '--show-toplevel').rstrip(b'\n\r'))).resolve()
    if root != actual:
        raise ValueError('Specify the checkout root')
    head = git(root, 'rev-parse', 'HEAD').decode().strip()
    index = git(root, 'ls-files', '--stage', '-z')
    tracked = {}
    for entry in decode_paths(index):
        meta, name = entry.split('\t', 1)
        tracked[os.path.normcase(name)] = (name, meta.split()[0])
    rows = {}
    skipped = set()
    stack = [root]
    while stack:
        parent = stack.pop()
        try:
            entries = list(os.scandir(parent))
        except OSError as exc:
            name = parent.relative_to(root).as_posix()
            rows[name] = {'kind': 'directory', 'error': type(exc).__name__}
            skipped.add(os.path.normcase(name))
            continue
        for entry in entries:
            if entry.name.casefold() == '.git':
                continue
            path = Path(entry.path)
            name = path.relative_to(root).as_posix()
            key = os.path.normcase(name)
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError as exc:
                rows[name] = {'kind': 'unknown', 'error': type(exc).__name__}
                skipped.add(key)
                continue
            if key in tracked and tracked[key][1] == '160000':
                kind = 'gitlink'
            elif stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                kind = 'link_or_reparse_point'
            elif stat.S_ISDIR(info.st_mode):
                stack.append(path)
                continue
            elif stat.S_ISREG(info.st_mode):
                kind = 'file'
            else:
                kind = 'special'
            rows[name] = {'kind': kind, 'bytes': info.st_size}
            if kind in ('gitlink', 'link_or_reparse_point'):
                skipped.add(key)

    observed = {os.path.normcase(k) for k in rows}
    for key, (name, _) in tracked.items():
        if key not in observed:
            unobserved = any(os.path.normcase(p.as_posix()) in skipped for p in Path(name).parents)
            rows[name] = {'kind': 'unobserved' if unobserved else 'missing'}

    other_paths = [name for name in rows if name != '.' and os.path.normcase(name) not in tracked]
    # Prefix relative names so Git treats leading colons in filenames literally.
    encoded = b''.join(b'./' + name.encode('utf-8', 'surrogateescape') + b'\0' for name in other_paths)
    matched = git(root, 'check-ignore', '--stdin', '-z', data=encoded, allowed=(0, 1))
    ignored = {name.removeprefix('./') for name in decode_paths(matched)}
    if index != git(root, 'ls-files', '--stage', '-z') or head != git(root, 'rev-parse', 'HEAD').decode().strip():
        raise RuntimeError('The Git index or HEAD changed during enumeration. Run again.')
    counts, groups, sizes, kinds = Counter(), Counter(), Counter(), Counter()
    records = []
    for name in sorted(rows):
        row = rows[name]
        state = ('tracked' if os.path.normcase(name) in tracked else 'ignored' if name in ignored else 'untracked')
        group = 'versioned' if state == 'tracked' else local_group(name)
        counts[state] += 1
        kinds[row['kind']] += 1
        groups[group] += 1
        sizes[group] += row.get('bytes', 0)
        records.append({'path': name, 'git_state': state, 'group': group, **row})
    errors = sum('error' in row for row in records)
    summary = {'records': len(records), 'by_git_state': dict(counts), 'by_kind': dict(kinds),
               'by_group': dict(groups), 'bytes_by_group': dict(sizes), 'metadata_errors': errors}
    return {'schema': '0n.local-checkout-inventory/v1', 'head': head, 'started_utc': started,
            'finished_utc': utc_now(), 'summary': summary, 'paths': records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--output', type=Path, required=True, help='New private JSON file outside the checkout')
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    dest = args.output.resolve()
    if dest.is_relative_to(root):
        parser.error('Write the private inventory outside the checkout')
    report = collect(root)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as stream:
            json.dump(report, stream, ensure_ascii=True, separators=(',', ':'))
            stream.write('\n')
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    print(json.dumps(report['summary'], sort_keys=True))


if __name__ == '__main__':
    main()
