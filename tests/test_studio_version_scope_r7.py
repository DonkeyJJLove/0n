"""Actual Git fixtures for source-root scope and tag identity semantics."""
from __future__ import annotations

from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

from lion_studio.version_organization import VersionOrganization


@unittest.skipUnless(shutil.which('git'), 'Git required for local version observation')
class VersionScopeR7Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.repo = self.base / 'parent repository'
        self.repo.mkdir()
        self.git('init', '-q')
        self.git('config', 'user.name', 'Local Test')
        self.git('config', 'user.email', 'test@example.invalid')
        (self.repo / 'main.py').write_text('VALUE = 1\n')
        self.git('add', 'main.py')
        self.git('commit', '-qm', 'Source version')
        self.head = self.git('rev-parse', 'HEAD').strip()

    def git(self, *args):
        env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
        env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT='0')
        return subprocess.run(['git', '-C', str(self.repo), *args], check=True, capture_output=True,
                              text=True, timeout=10, env=env).stdout

    def observer(self, source_root):
        return VersionOrganization(self.base / 'workspace', source_root, None)

    def test_nested_non_repository_does_not_claim_parent_history(self):
        nested = self.repo / 'studio directory'
        nested.mkdir()
        (nested / 'run_studio.py').write_text('pass\n')
        report = self.observer(nested).observe_git()
        self.assertEqual(report['status'], 'UNAVAILABLE')
        self.assertIn('NOT_REPOSITORY_ROOT', report['diagnostic'])
        self.assertIsNone(report['head'])
        self.assertEqual(report['commits'], [])
        self.assertEqual(report['refs'], [])

    def test_branch_lightweight_and_annotated_tags_resolve_correct_commit(self):
        self.git('tag', 'lightweight')
        self.git('tag', '-a', 'annotated', '-m', 'Annotation')
        tag_id = self.git('rev-parse', 'annotated').strip()
        self.assertNotEqual(tag_id, self.head)
        report = self.observer(self.repo).observe_git()
        self.assertEqual(report['status'], 'OBSERVED')
        refs = {ref['name']: ref for ref in report['refs']}
        annotated = refs['refs/tags/annotated']
        self.assertEqual(annotated['object_id'], tag_id)
        self.assertEqual(annotated['object_type'], 'tag')
        self.assertEqual(annotated['target_type'], 'commit')
        self.assertEqual(annotated['commit'], self.head)
        self.assertEqual(refs['refs/tags/lightweight']['commit'], self.head)
        self.assertTrue(any(ref['name'].startswith('refs/heads/') and ref['commit'] == self.head for ref in report['refs']))

    def test_tag_to_non_commit_does_not_invent_commit(self):
        tree = self.git('rev-parse', 'HEAD^{tree}').strip()
        self.git('tag', '-a', 'tree-definition', tree, '-m', 'Tree annotation')
        report = self.observer(self.repo).observe_git()
        self.assertEqual(report['status'], 'OBSERVED')
        reference = next(ref for ref in report['refs'] if ref['name'] == 'refs/tags/tree-definition')
        self.assertEqual(reference['target_id'], tree)
        self.assertEqual(reference['target_type'], 'tree')
        self.assertIsNone(reference['commit'])
        self.assertEqual(reference['qualification'], 'TARGET_NOT_RESOLVED_TO_COMMIT')


if __name__ == '__main__':
    unittest.main()
