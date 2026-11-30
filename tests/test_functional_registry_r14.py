from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import unittest

from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.store import ConflictError


class ImmutableFunctionalRegistryTests(unittest.TestCase):
    def test_two_source_owners_concurrently_admit_one_canonical_file(self):
        with TemporaryDirectory() as folder:
            registry = ArtifactRegistry(Path(folder))
            barrier = Barrier(2)
            def create(index):
                raw = {'identity_ref': 'source-owner-' + str(index), 'kind': 'implementation_source',
                       'name': 'same.py', 'metadata': {'source_workspace': {'source_root': folder, 'path': 'same.py'},
                                                     'owner': 'owner-' + str(index)}}
                barrier.wait()
                return registry.put(raw, 0, resolve_source=True)
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(create, [1, 2]))
            self.assertEqual(results[0]['artifact']['id'], results[1]['artifact']['id'])
            self.assertEqual({r['status'] for r in results}, {'CREATED', 'REUSED'})
            self.assertEqual(registry.query(kind='implementation_source')['total'], 1)

    def test_immutable_manifests_and_source_versions_at_canonical_owner(self):
        with TemporaryDirectory() as folder:
            registry = ArtifactRegistry(Path(folder))
            for kind in ('functional_snapshot', 'functional_source_version'):
                first = registry.put({'identity_ref': 'test:' + kind, 'name': kind, 'kind': kind, 'payload': {'pin': 'original'}}, 0)['artifact']
                same = registry.put(first, first['revision'])
                self.assertEqual(same['status'], 'UNCHANGED')
                for field, value in [('payload', {'pin': 'foreign'}), ('name', 'renamed'), ('kind', 'ordinary'), ('status', 'TOMBSTONE')]:
                    with self.subTest(kind=kind, field=field), self.assertRaises(ConflictError):
                        registry.put({'id': first['id'], field: value}, first['revision'])
                self.assertEqual(registry.get(first['id'])['artifact']['payload'], {'pin': 'original'})


if __name__ == '__main__':
    unittest.main()
