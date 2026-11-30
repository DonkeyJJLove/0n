"""Foundation references do not turn a declaration into an unbounded file read."""
from pathlib import Path
import hashlib
import os
import tempfile
import unittest
from unittest import mock

from lion_studio.foundations import definition_source, MAX_DEFINITION_SOURCE_BYTES


class FoundationScopeR7Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project'
        self.root.mkdir()

    def test_regular_source_has_exact_digest_and_missing_stays_unknown(self):
        raw = 'założenie\n'.encode()
        (self.root / 'design.md').write_bytes(raw)
        source = definition_source(self.root, 'design.md')
        self.assertEqual(source['sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(source['status'], 'LOCAL_DEFINITION_REFERENCE')
        missing = definition_source(self.root, 'missing.md')
        self.assertIsNone(missing['sha256'])
        self.assertEqual(missing['status'], 'SOURCE_NOT_FOUND')

    def test_unsafe_paths_are_rejected_before_open(self):
        for relative in ('../outside', '/absolute', 'C:/outside', 'C:relative', '..\\outside', 'folder//name'):
            with self.subTest(relative=relative), mock.patch('os.open', side_effect=AssertionError('must not read')), self.assertRaises(ValueError):
                definition_source(self.root, relative)

    def test_linked_outside_source_and_parent_are_not_opened(self):
        outside = Path(self.temp.name) / 'outside'
        outside.mkdir()
        (outside / 'private.md').write_text('must not read')
        try:
            (self.root / 'linked.md').symlink_to(outside / 'private.md')
            (self.root / 'linked-directory').symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest('symlinks unavailable')
        with mock.patch('os.open', side_effect=AssertionError('must not read outside root')):
            for relative in ('linked.md', 'linked-directory/private.md'):
                source = definition_source(self.root, relative)
                self.assertEqual(source['status'], 'SOURCE_LINK_NOT_READ')
                self.assertIsNone(source['sha256'])

    def test_oversized_source_is_not_opened(self):
        with (self.root / 'large.bin').open('wb') as stream:
            stream.truncate(MAX_DEFINITION_SOURCE_BYTES + 1)
        with mock.patch('os.open', side_effect=AssertionError('must not read oversized input')):
            source = definition_source(self.root, 'large.bin')
        self.assertEqual(source['status'], 'SOURCE_BYTE_LIMIT')
        self.assertIsNone(source['sha256'])

    def test_directory_is_not_a_file_source(self):
        (self.root / 'directory').mkdir()
        source = definition_source(self.root, 'directory')
        self.assertEqual(source['status'], 'SOURCE_NOT_REGULAR_FILE')
        self.assertIsNone(source['sha256'])


if __name__ == '__main__':
    unittest.main()
