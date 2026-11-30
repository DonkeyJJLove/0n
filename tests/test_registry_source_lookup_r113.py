"""Exact source identity lookup at inventory scale; no providers or live missions."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.workspace_db import connect_workspace
from lion_studio.store import ConflictError, IntegrityError


class SourceLookupR113Tests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.registry = ArtifactRegistry(Path(self.temp.name) / 'workspace')
        self.root = str(Path(self.temp.name) / 'source')

    def source(self, identity, path='module.py', *, root=None, nested=False, fragment=False, **fields):
        descriptor = {'source_root': self.root if root is None else root,
                      'path': path, 'fragment': fragment}
        value = {'id': identity, 'identity_ref': 'test:' + identity,
                 'name': identity, 'kind': 'file', **fields}
        if nested:
            value['payload'] = {'studio_artifact': {'metadata': {'source_workspace': descriptor}}}
        else:
            value['metadata'] = {'source_workspace': descriptor, 'authored': 'preserved'}
        return self.registry.put(value)['artifact']

    def test_inventory_scale_decodes_only_matching_documents(self):
        # Reproduce the large unrelated inventory without slow fixture setup.
        with connect_workspace(self.registry.workspace) as db:
            db.execute('BEGIN IMMEDIATE')
            for number in range(1200):
                identity = 'unrelated-' + str(number)
                raw = {'id': identity, 'identity_ref': 'test:' + identity,
                       'name': identity, 'kind': 'file',
                       'metadata': {'source_workspace': {'source_root': self.root,
                                                        'path': identity + '.py'}},
                       'payload': {'unrelated_data': 'evidence ' * 100}}
                self.registry._write(db, self.registry._normalize(raw), 'manual', 'Controlled inventory')
        wanted = self.source('wanted')
        with patch.object(self.registry, '_decode', wraps=self.registry._decode) as decode:
            actual = self.registry.resolve_source_file(self.root, 'module.py')
        self.assertEqual(actual, wanted)
        self.assertLessEqual(decode.call_count, 2,
                             'One UI source must not deserialize the full source inventory')

    def test_nested_descriptor_and_exact_root_path_keep_identity(self):
        wanted = self.source('wanted', nested=True)
        self.source('different-root', root=self.root + '-other')
        self.source('different-case', path='Module.py')
        self.source('fragment', fragment=True)
        self.assertEqual(self.registry.resolve_source_file(self.root, 'module.py'), wanted)
        self.assertIsNone(self.registry.resolve_source_file(self.root, 'MODULE.py'))
        self.assertIsNone(self.registry.resolve_source_file(self.root, "x' OR 1=1 --"))

    def test_duplicate_whole_file_identity_is_refused(self):
        self.source('first')
        self.source('second', nested=True)
        with self.assertRaisesRegex(ConflictError, 'SOURCE_IDENTITY_AMBIGUOUS'):
            self.registry.resolve_source_file(self.root, 'module.py')

    def test_selected_document_digest_is_verified(self):
        wanted = self.source('wanted')
        with connect_workspace(self.registry.workspace) as db:
            row = db.execute('SELECT document FROM artifact_registry_artifacts WHERE id=?',
                             (wanted['id'],)).fetchone()
            document = json.loads(row[0]); document['name'] = 'tampered'
            db.execute('UPDATE artifact_registry_artifacts SET document=? WHERE id=?',
                       (json.dumps(document), wanted['id']))
        with self.assertRaisesRegex(IntegrityError, 'DIGEST_MISMATCH'):
            self.registry.resolve_source_file(self.root, 'module.py')

    def test_caller_transaction_and_authored_record_are_preserved(self):
        wanted = self.source('authored', description='Operator-owned metadata')
        with connect_workspace(self.registry.workspace) as db:
            db.execute('BEGIN IMMEDIATE')
            resolved = self.registry.resolve_source_file(self.root, 'module.py', _db=db)
            self.assertTrue(db.in_transaction)
            self.assertEqual(resolved, wanted)
            self.assertEqual(db.total_changes, 0)
        self.assertEqual(self.registry.get(wanted['id'])['artifact'], wanted)

    def test_deleted_sources_and_truthy_fragments_are_not_whole_files(self):
        self.source('deleted', status='TOMBSTONE')
        self.source('truthy-fragment', fragment='false')
        self.assertIsNone(self.registry.resolve_source_file(self.root, 'module.py'))


if __name__ == '__main__':
    unittest.main()
