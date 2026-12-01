"""Local ref, index and tracked working-tree evidence for the live inspector."""
from hashlib import sha256
import os
from pathlib import Path

from .repositories import GitError, _git



def source_membership(root):
    """Tracked paths and nonignored new paths, including new empty directories."""
    root = Path(root)
    if not (root / '.git').exists():
        return None, None
    try:
        # Keep names as NUL-delimited bytes. Git lists worktree-relative paths,
        # independent of quoting, including staged deletions and operator additions.
        listed = _git(root, ['ls-files', '-z', '--cached', '--others', '--exclude-standard'], timeout=5)
        directories = _git(root, ['ls-files', '-z', '--others', '--directory', '--exclude-standard'], timeout=5)
        members = {''}
        for raw in (listed + directories).split(b'\0'):
            if not raw:
                continue
            path = os.fsdecode(raw).rstrip('/')
            path.encode('utf-8')  # a non-UTF8 filename cannot be a Studio JSON path
            members.add(path)
            while '/' in path:
                path = path.rpartition('/')[0]
                members.add(path)
            if len(members) > 100_000:
                return None, 'GIT_SCOPE_LIMIT'
        return members, None
    except (GitError, ValueError, OSError):
        return None, 'GIT_SCOPE_UNRESOLVED'

def observe_git(root):
    root = Path(root)
    if not (root / '.git').exists():
        return {'status': 'NO_CHECKOUT'}
    try:
        # An application inventory must never run an external clean filter from a
        # project's local configuration. Such a checkout still has file evidence.
        keys = _git(root, ['config', '--name-only', '--list']).splitlines()
        if any(key.startswith(b'filter.') and key.endswith((b'.clean', b'.process')) for key in keys):
            head = _git(root, ['rev-parse', '--verify', 'HEAD']).decode().strip()
            return {'status': 'PARTIAL', 'head': head, 'reason': 'EXTERNAL_FILTER_CONFIGURED'}
        raw = _git(root, ['status', '--porcelain=v2', '--branch', '-z', '--no-renames',
                          '--untracked-files=no', '--ignore-submodules=all'], timeout=5)
        headers, staged, working, conflicts = {}, 0, 0, 0
        for record in raw.split(b'\0'):
            if record.startswith(b'# branch.'):
                key, _, value = record[9:].partition(b' ')
                headers[key.decode()] = value.decode('utf-8', 'replace')
            elif record.startswith((b'1 ', b'u ')):
                xy = record[2:4]
                conflicts += int(record.startswith(b'u '))
                staged += int(xy[:1] != b'.')
                working += int(xy[1:] != b'.')
        ahead, behind = (int(n[1:]) for n in headers.get('ab', '+0 -0').split())
        upstream = headers.get('upstream')
        tracking = None
        if upstream:
            tracking = _git(root, ['rev-parse', '--verify', '@{upstream}^{commit}']).decode().strip()
        head = headers.get('oid')
        relation = ('DETACHED' if headers.get('head') == '(detached)' else
                    'NO_UPSTREAM' if not upstream else 'DIVERGED' if ahead and behind else
                    'AHEAD' if ahead else 'BEHIND' if behind else 'UP_TO_DATE')
        return {'status': 'OBSERVED', 'branch': headers.get('head'),
                'head': None if head == '(initial)' else head, 'upstream': upstream,
                'tracking_head': tracking, 'upstream_evidence': 'LOCAL_TRACKING_REF',
                'relation': relation, 'staged': staged, 'working': working, 'conflicts': conflicts,
                'ahead': ahead, 'behind': behind, 'tracked_status_digest': sha256(raw).hexdigest()}
    except (OSError, GitError, ValueError):
        return {'status': 'UNAVAILABLE', 'reason': 'GIT_OBSERVATION_FAILED'}
