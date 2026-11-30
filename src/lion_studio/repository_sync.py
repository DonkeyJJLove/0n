"""Fast-forward the operator's configured checkouts before a desktop launch."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile


def sync_checkout(path):
    root = Path(path)
    result = {'repository': str(root), 'local_sha': None, 'remote_sha': None}
    if not root.is_absolute() or not (root / '.git').exists():
        return {**result, 'status': 'NOT_A_CHECKOUT'}
    root = root.resolve()
    command = ['git', '-c', 'safe.directory=' + root.as_posix(), '-c',
               'core.hooksPath=' + os.devnull, '-c', 'submodule.recurse=false', '-C', str(root)]
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_TERMINAL_PROMPT='0', GCM_INTERACTIVE='Never')

    def git(*args):
        response = subprocess.run(command + list(args), check=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                  env=env, timeout=15, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return response.stdout.decode('utf-8', 'replace').strip()

    try:
        result['local_sha'] = git('rev-parse', '--verify', 'HEAD')
        branch = git('branch', '--show-current')
        result['branch'] = branch
        if not branch:
            return {**result, 'status': 'DETACHED'}
        ref = 'refs/heads/' + branch
        upstream = git('for-each-ref', '--format=%(upstream:remotename)%00%(upstream:remoteref)', ref)
        remote, _, remote_ref = upstream.partition('\0')
        if not remote or remote == '.' or remote.startswith('-') or remote_ref != ref:
            return {**result, 'status': 'NO_MATCHING_UPSTREAM'}
        tracking = 'refs/remotes/' + remote + '/' + branch
        git('fetch', '--no-tags', '--no-recurse-submodules', remote, ref + ':' + tracking)
        target = git('rev-parse', '--verify', tracking + '^{commit}')
        result['remote_sha'] = target
        local = result['local_sha']
        ahead, behind = map(int, git('rev-list', '--left-right', '--count', local + '...' + target).split())
        if ahead or not behind:
            status = 'DIVERGED' if ahead and behind else 'AHEAD' if ahead else 'UP_TO_DATE'
            return {**result, 'status': status}
        gitdir = Path(git('rev-parse', '--absolute-git-dir'))
        if any((gitdir / name).exists() for name in (
                'MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply', 'sequencer')):
            return {**result, 'status': 'GIT_OPERATION_IN_PROGRESS'}
        if git('symbolic-ref', 'HEAD') != ref or git('rev-parse', 'HEAD') != local:
            return {**result, 'status': 'LOCAL_REF_CHANGED'}
        git('merge', '--ff-only', '--no-autostash', '--no-overwrite-ignore', '--no-stat', target)
        observed = git('rev-parse', 'HEAD')
        status = 'FAST_FORWARDED' if observed == target and git('symbolic-ref', 'HEAD') == ref else 'LOCAL_REF_CHANGED'
        return {**result, 'status': status, 'local_sha': observed, 'previous_local_sha': local}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return {**result, 'status': 'BLOCKED', 'error': type(error).__name__,
                'operation': error.cmd[len(command)] if isinstance(error, subprocess.CalledProcessError) else None}


def sync_configured(workspace):
    workspace = Path(workspace)
    config = workspace / 'repository-sync.json'
    if not config.is_file():
        return None
    try:
        paths = json.loads(config.read_bytes())['repositories']
        if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
            raise ValueError('Expected a list of checkout paths')
        report = {'repositories': [sync_checkout(p) for p in dict.fromkeys(paths)]}
    except (OSError, KeyError, TypeError, ValueError) as error:
        report = {'status': 'CONFIGURATION_ERROR', 'error': type(error).__name__}
    temporary = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=workspace, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(report, stream, ensure_ascii=False, indent=2)
        temporary.replace(workspace / 'repository-sync-status.json')
    except OSError as error:
        report['report_error'] = type(error).__name__
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return report
