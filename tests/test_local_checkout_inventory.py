import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'tools' / 'local_checkout_inventory.py'


class LocalCheckoutInventoryTests(unittest.TestCase):
    def test_records_local_metadata_without_publishing_private_contents(self):
        with tempfile.TemporaryDirectory() as work:
            parent = Path(work)
            root = parent / 'repo'
            root.mkdir()

            def git(*args):
                subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True)

            git('init', '-q')
            (root / '.gitignore').write_text('workspace/\n', encoding='utf-8')
            for name in ('kept', 'removed'):
                (root / name).write_bytes(b'z')
            git('add', '.')
            git('-c', 'user.name=Test', '-c', 'user.email=test@localhost', 'commit', '-qm', 'fixture')
            (root / 'removed').unlink()
            (root / 'workspace').mkdir()
            (root / 'workspace/prywatny.json').write_bytes(b'NEVER_INCLUDE_PAYLOAD')
            (root / 'operator notes').touch()
            target = parent / 'outside'
            target.mkdir()
            (target / 'excluded').touch()
            try:
                (root / 'external').symlink_to(target, target_is_directory=True)
                linked = True
            except OSError:
                linked = False  # Windows accounts without symlink privileges.

            def run(output):
                return subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(root), '--output', str(output)],
                                      capture_output=True, text=True, encoding='utf-8')

            output = parent / 'report.json'
            result = run(output)
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = output.read_text(encoding='utf-8')
            self.assertNotIn('NEVER_INCLUDE_PAYLOAD', payload)
            saved = json.loads(payload)
            summary = json.loads(result.stdout)
            self.assertEqual(summary, saved['summary'])
            paths = {row['path']: row for row in saved['paths']}
            self.assertEqual(paths['workspace/prywatny.json']['git_state'], 'ignored')
            self.assertEqual(paths['workspace/prywatny.json']['bytes'], 21)
            self.assertEqual(paths['removed']['kind'], 'missing')
            self.assertEqual(paths['operator notes']['git_state'], 'untracked')
            self.assertEqual(summary['by_git_state']['tracked'], 3)
            self.assertFalse(any(path.startswith('.git/') for path in paths))
            if linked:
                self.assertEqual(paths['external']['kind'], 'link_or_reparse_point')
                self.assertNotIn('external/excluded', paths)
            self.assertNotEqual(run(root / 'unsafe.json').returncode, 0)
            self.assertFalse((root / 'unsafe.json').exists())
            self.assertNotEqual(run(output).returncode, 0)
            self.assertEqual(output.read_text(encoding='utf-8'), payload)


if __name__ == '__main__':
    unittest.main()
