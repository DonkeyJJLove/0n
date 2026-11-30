import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from lion_studio.repository_sync import sync_checkout, sync_configured


class RepositorySyncTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name)
        self.remote = self.parent / 'origin.git'
        self.work = self.parent / 'work'
        self.peer = self.parent / 'peer'
        self.git(self.parent, 'init', '--bare', '--initial-branch=main', str(self.remote))
        self.git(self.parent, 'clone', str(self.remote), str(self.peer))
        self.commit(self.peer, 'base.txt', 'base')
        self.git(self.peer, 'push', '-u', 'origin', 'main')
        self.git(self.parent, 'clone', str(self.remote), str(self.work))

    @staticmethod
    def git(root, *args):
        return subprocess.check_output(['git', '-C', str(root), '-c', 'user.name=Test',
            '-c', 'user.email=test@localhost', *args], stderr=subprocess.DEVNULL, text=True).strip()

    def commit(self, root, filename, content):
        (root / filename).write_text(content, encoding='utf-8')
        self.git(root, 'add', '--', filename)
        self.git(root, 'commit', '-qm', filename)
        return self.git(root, 'rev-parse', 'HEAD')

    def test_fast_forward_preserves_work_and_does_not_create_a_merge(self):
        (self.work / 'local.txt').write_text('private')
        (self.work / 'base.txt').write_text('work in progress')
        old = self.git(self.work, 'rev-parse', 'HEAD')
        dest = self.commit(self.peer, 'second.txt', 'incoming')
        self.git(self.peer, 'push')
        result = sync_checkout(self.work)
        self.assertEqual((result['status'], result['previous_local_sha'], result['local_sha']),
                         ('FAST_FORWARDED', old, dest))
        self.assertEqual((self.work / 'base.txt').read_text(), 'work in progress')
        self.assertEqual((self.work / 'local.txt').read_text(), 'private')
        self.assertEqual(self.git(self.work, 'rev-list', '--parents', '-1', 'HEAD').split(), [dest, old])
        self.assertEqual(sync_checkout(self.work)['status'], 'UP_TO_DATE')

    def test_divergence_records_both_shas_and_keeps_each_branch(self):
        ours = self.commit(self.work, 'a', 'ours')
        theirs = self.commit(self.peer, 'b', 'theirs')
        self.git(self.peer, 'push')
        (self.parent / 'repository-sync.json').write_text(json.dumps({'repositories': [str(self.work)]}))
        row, = sync_configured(self.parent)['repositories']
        self.assertEqual((row['status'], row['local_sha'], row['remote_sha']), ('DIVERGED', ours, theirs))
        self.assertEqual(self.git(self.work, 'rev-parse', 'HEAD'), ours)
        self.assertEqual(self.git(self.remote, 'rev-parse', 'refs/heads/main'), theirs)
        self.assertEqual(json.loads((self.parent / 'repository-sync-status.json').read_text())['repositories'], [row])

    def test_untracked_file_collision_blocks_even_when_git_ignores_the_file(self):
        (self.work / '.git' / 'info' / 'exclude').write_text('extra.txt\n')
        local = self.git(self.work, 'rev-parse', 'HEAD')
        (self.work / 'extra.txt').write_text('keep')
        remote = self.commit(self.peer, 'extra.txt', 'tracked')
        self.git(self.peer, 'push')
        row = sync_checkout(self.work)
        self.assertEqual((row['status'], row['local_sha'], row['remote_sha']), ('BLOCKED', local, remote))
        self.assertEqual((self.work / 'extra.txt').read_text(), 'keep')

    def test_other_upstream_and_detached_head_are_left_in_place(self):
        self.git(self.work, 'switch', '-qc', 'feature', '--track', 'origin/main')
        self.assertEqual(sync_checkout(self.work)['status'], 'NO_MATCHING_UPSTREAM')
        self.git(self.work, 'checkout', '-q', '--detach')
        self.assertEqual(sync_checkout(self.work)['status'], 'DETACHED')
