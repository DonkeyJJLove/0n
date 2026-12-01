import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
import unittest

from lion_studio.live_git import observe_git, source_membership
from lion_studio.live_watch import ProjectWatch


class LiveInputs(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_external_replacement_and_excluded_workspace(self):
        (self.root / 'workspace').mkdir()
        (self.root / 'src').mkdir()
        watch = ProjectWatch(self.root)
        self.addCleanup(watch.close)
        if not watch.available:
            self.skipTest('No native notification facility')
        (self.root / 'workspace' / 'log.txt').write_text('private')
        tmp = self.root / 'src' / 'pending'
        tmp.write_text('v1')
        tmp.replace(tmp.with_name('actual'))
        deadline = time.monotonic() + 4
        paths = set()
        while 'src/actual' not in paths and time.monotonic() < deadline:
            watch.poll()
            paths.update(watch.paths)
            time.sleep(.015)
        self.assertIn('src/actual', paths)
        self.assertFalse(any(p.startswith('workspace') for p in paths))

    def test_index_only_and_worktree_changes(self):
        def git(*args):
            return subprocess.check_output(['git', '-c', 'user.name=Test', '-c', 'user.email=t@example.invalid',
                                            '-C', str(self.root), *args], stderr=subprocess.DEVNULL).decode().strip()
        self.assertEqual(observe_git(self.root)['status'], 'NO_CHECKOUT')
        git('init', '-q')
        target = self.root / 'tracked.txt'
        target.write_bytes(b'one')
        git('add', 'tracked.txt')
        git('commit', '-qm', 'one')
        target.write_bytes(b'two')
        git('add', 'tracked.txt')
        target.write_bytes(b'one')
        index = git('rev-parse', ':tracked.txt')
        result = observe_git(self.root)
        self.assertEqual(result['head'], git('rev-parse', 'HEAD'))
        self.assertEqual((result['relation'], result['staged'], result['working']), ('NO_UPSTREAM', 1, 1))
        self.assertEqual(git('rev-parse', ':tracked.txt'), index)

    def test_scope_keeps_tracked_ignored_and_new_unicode_paths(self):
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True)
        for name in ('tracked.tmp', 'private.tmp', 'Nowy ślad.md'):
            (self.root / name).write_bytes(b'data')
        subprocess.run(['git', '-C', str(self.root), 'add', 'tracked.tmp'], check=True)
        (self.root / '.gitignore').write_text('*.tmp\n')
        (self.root / 'empty').mkdir()
        members, reason = source_membership(self.root)
        self.assertIsNone(reason)
        self.assertTrue({'', 'empty', 'tracked.tmp', 'Nowy ślad.md'} <= members)
        self.assertNotIn('private.tmp', members)

    def test_filter_is_not_invoked_by_observation(self):
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True)
        subprocess.run(['git','-C',str(self.root),'config','filter.custom.clean','irrelevant'],check=True)
        value = observe_git(self.root)
        self.assertIn(value['status'], {'PARTIAL','UNAVAILABLE'})
