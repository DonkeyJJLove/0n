"""Explicit catalog overviews retain full owner identity without SaaS effects."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.catalog_scope_projection import POLICY, project_catalog_scope
from lion_studio.catalog_store import CatalogStore
from lion_studio.communication_devices import CommunicationDevices, ref
from lion_studio.holomosaic import HolomosaicBroker, canonical, sha
from lion_studio.store import Store, ConflictError


class CatalogScopeProjectionR162Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='catalog-overview-r16-2-')
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / 'workspace'
        self.owner = CatalogStore(self.workspace, seed=False)
        self.registry = ArtifactRegistry(self.workspace)
        self.store = Store(self.workspace)
        self.broker = HolomosaicBroker(self.workspace, Path(self.temp.name))
        self.addCleanup(self.broker.close)
        self.calls = []
        def forbidden(operation, args):
            self.calls.append(operation)
            raise AssertionError('No provider call is allowed in a catalog projection')
        self.devices = CommunicationDevices(self.workspace, self.broker, self.store,
            lambda: self.owner, lambda: self.registry, forbidden)
        self.catalog = {'schema': 'lion.architecture/v1', 'catalog_id': 'catalog-overview',
            'name': 'Observed source', 'repositories': [], 'layers': [], 'processes': [], 'sources': [],
            'nodes': [{'id': 'src', 'name': 'src', 'kind': 'directory', 'parent_id': None},
                {'id': 'a', 'name': 'a.py', 'kind': 'file', 'parent_id': 'src', 'path': 'src/a.py',
                 'description': 'Observed role description. ' * 100, 'source': {'path': 'src/a.py', 'sha256': 'a' * 64},
                 'metadata': {'content': 'SOURCE_BYTES_MUST_NOT_BE_SENT'}, 'semantic': {'role': 'module'}},
                {'id': 'b', 'name': 'b.py', 'kind': 'file', 'parent_id': 'src', 'path': 'src/b.py'},
                {'id': 'hidden', 'name': 'hidden.py', 'kind': 'file', 'parent_id': 'a'},
                {'id': 'outside', 'name': 'outside', 'kind': 'directory', 'parent_id': None}],
            'relations': [{'id': 'inside', 'source': 'a', 'target': 'b', 'kind': 'imports'},
                {'id': 'boundary', 'source': 'hidden', 'target': 'outside', 'kind': 'references'}],
            'coverage': {'status': 'PARTIAL', 'complete': False, 'content_complete': False,
                'analysis_complete': False, 'truncated': True,
                'content_omitted': [{'path': 'not-read', 'reason': 'PROTECTED_SOURCE'}]}}
        self.owner.save(self.catalog)
        self.scope = {'kind': 'PROJECT', 'source': 'CATALOG', 'id': self.catalog['catalog_id'],
                      'revision': 1, 'root_id': 'src'}

    def overview(self, **changes):
        return self.devices.scope_preview({**self.scope, 'projection': POLICY, **changes})

    def test_large_scope_is_bounded_and_truthful_about_model_and_owner_coverage(self):
        doc = self.owner.get(self.catalog['catalog_id'])
        doc['nodes'].extend({'id': 'file-' + str(i), 'name': str(i) + '.py', 'kind': 'file',
            'path': 'src/' + str(i) + '.py', 'parent_id': 'src',
            'metadata': {'content': 'SOURCE_BYTES_MUST_NOT_BE_SENT' * 80}} for i in range(1566))
        self.owner.save(doc, doc['revision']); self.scope['revision'] = 2
        with self.assertRaisesRegex(ValueError, 'COMMUNICATION_SIZE_LIMIT'):
            self.devices.scope_preview(self.scope)
        result = self.overview()
        self.assertLessEqual(len(canonical(result).encode()), 2400)
        self.assertLessEqual(len(result['nodes']), 4)
        self.assertEqual(result['nodes'][0]['id'], 'src')
        self.assertFalse(result['complete_subtree'])
        self.assertTrue(result['full_scope_complete'])
        full = result['full_scope_ref']; projection = result['communication_projection']
        self.assertEqual(full['node_count'], 1570)
        self.assertEqual(full['internal_relation_count'], 1)
        self.assertEqual(full['boundary_relation_count'], 1)
        self.assertEqual(projection['omitted_node_count'], 1570 - len(result['nodes']))
        self.assertEqual(projection['omitted_boundary_relation_count'], 1)
        self.assertEqual(full['owner_coverage']['status'], 'PARTIAL')
        self.assertFalse(full['owner_coverage']['complete'])
        self.assertTrue(full['owner_coverage']['truncated'])
        self.assertEqual(full['owner_coverage']['content_omitted_count'], 1)
        self.assertFalse(full['model_access'])
        self.assertEqual(full['access'], 'LOCAL_OWNER_ONLY')
        self.assertEqual(projection['source_contents'], 'NOT_INCLUDED_IN_OVERVIEW')
        self.assertNotIn('SOURCE_BYTES_MUST_NOT_BE_SENT', canonical(result))
        represented = {node['id'] for node in result['nodes']}
        self.assertTrue(all(edge['source'] in represented and edge['target'] in represented for edge in result['relations']))
        self.assertEqual(result['boundary_relations'], [])
        self.assertEqual(self.calls, [])

    def test_representation_and_digests_are_deterministic(self):
        first = self.overview(); second = self.overview()
        self.assertEqual(first, second)
        self.assertEqual(first['source_digest'], sha(canonical(self.owner.get(self.catalog['catalog_id']))))
        self.assertEqual(first['communication_projection']['policy'], POLICY)
        for node in first['nodes']:
            self.assertNotIn('metadata', node)
            self.assertNotIn('source', node)

    def test_expected_digest_checks_omitted_payload_and_boundary_state(self):
        full = self.devices.scope_preview(self.scope)
        full['source']['projection'] = POLICY
        initial = project_catalog_scope(full, self.catalog['coverage'])
        full['source']['expected_digest'] = initial['full_scope_ref']['subtree_digest']
        self.assertEqual(project_catalog_scope(full, self.catalog['coverage'])['full_scope_ref'], initial['full_scope_ref'])
        mutated = deepcopy(full)
        next(node for node in mutated['nodes'] if node['id'] == 'hidden')['metadata'] = {'changed_omitted_payload': True}
        with self.assertRaisesRegex(ConflictError, 'CATALOG_SCOPE_DIGEST_CHANGED'):
            project_catalog_scope(mutated, self.catalog['coverage'])
        mutated = deepcopy(full); mutated['boundary_relations'][0]['kind'] = 'changed'
        with self.assertRaisesRegex(ConflictError, 'CATALOG_SCOPE_DIGEST_CHANGED'):
            project_catalog_scope(mutated, self.catalog['coverage'])

    def test_stale_revision_is_not_rebound_to_latest_owner(self):
        old = self.overview()
        doc = self.owner.get(self.catalog['catalog_id']); doc['name'] += ' next'
        self.owner.save(doc, doc['revision'])
        with self.assertRaisesRegex(ConflictError, 'SCOPE_REVISION_CHANGED'):
            self.overview()
        self.assertEqual(self.owner.get(self.catalog['catalog_id'], 1)['name'], 'Observed source')
        self.assertEqual(old['full_scope_ref']['revision'], 1)

    def test_binding_retains_full_digest_and_mission_does_not_rename_subtree(self):
        result = self.overview()
        binding = self.devices.get('BINDING', 'bind-project-saas')['data']
        binding['scope'] = {**self.scope, 'projection': POLICY}
        saved = self.devices.save('BINDING', 'overview-bind', 'Overview', binding)
        expected = result['full_scope_ref']['subtree_digest']
        self.assertEqual(saved['data']['scope']['expected_digest'], expected)
        mission_scope = {**saved['data']['scope'], 'kind': 'MISSION', 'mission_id': 'local-only-mission'}
        self.assertEqual(self.devices.scope_preview(mission_scope)['full_scope_ref']['subtree_digest'], expected)
        with self.assertRaisesRegex(ConflictError, 'CATALOG_SCOPE_DIGEST_CHANGED'):
            self.overview(expected_digest='f' * 64)
        with self.assertRaisesRegex(ConflictError, 'CATALOG_SCOPE_DIGEST_CHANGED'):
            self.overview(digest='e' * 64)

    def test_projection_flag_is_narrow_and_generic_catalog_is_unchanged(self):
        result = self.devices.scope_preview(self.scope)
        expected_nodes = [node for node in self.owner.get(self.catalog['catalog_id'])['nodes'] if node['id'] != 'outside']
        self.assertEqual({node['id']: node for node in result['nodes']}, {node['id']: node for node in expected_nodes})
        self.assertTrue(result['complete_subtree'])
        self.assertNotIn('communication_projection', result)
        for source in ('NONE', 'STUDIO', 'REGISTRY', 'FUNCTIONAL_SNAPSHOT'):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, 'SCOPE_PROJECTION_UNSUPPORTED'):
                self.devices.scope_preview({**self.scope, 'source': source, 'projection': POLICY})
        with self.assertRaisesRegex(ValueError, 'SCOPE_PROJECTION_UNSUPPORTED'):
            self.devices.scope_preview({**self.scope, 'projection': 'arbitrary'})

    def test_full_capture_cap_remains_while_large_overview_is_bounded(self):
        doc = self.owner.get(self.catalog['catalog_id'])
        doc['nodes'].extend({'id': 'too-many-' + str(i), 'name': str(i), 'kind': 'file',
                            'parent_id': 'src'} for i in range(2000))
        self.owner.save(doc, doc['revision']); self.scope['revision'] = 2
        with self.assertRaisesRegex(ValueError, 'SCOPE_TOO_LARGE'):
            self.devices.scope_preview(self.scope)
        overview=self.overview()
        self.assertFalse(overview['complete_subtree'])
        self.assertTrue(overview['full_scope_complete'])
        self.assertGreater(overview['full_scope_ref']['node_count'],2000)
        self.assertLessEqual(len(overview['nodes']),4)
        self.assertLessEqual(len(canonical(overview).encode()),2400)
        self.assertFalse(overview['full_scope_ref']['model_access'])
        self.assertNotIn('SOURCE_BYTES_MUST_NOT_BE_SENT',canonical(overview))
        self.assertEqual(self.calls, [])

    def test_heterogeneous_source_metadata_is_not_assumed_to_be_source_bytes(self):
        full = self.devices.scope_preview(self.scope)
        full['source']['projection'] = POLICY
        # Legacy/heterogeneous in-memory manifests can carry unavailable or
        # textual source references. Sorting an overview never dereferences it.
        next(node for node in full['nodes'] if node['id'] == 'a')['source'] = None
        next(node for node in full['nodes'] if node['id'] == 'b')['source'] = 'historical-reference'
        result = project_catalog_scope(full, self.catalog['coverage'])
        self.assertLessEqual(len(canonical(result).encode()), 2400)
        self.assertFalse(result['full_scope_ref']['model_access'])
        self.assertTrue(all('source' not in node for node in result['nodes']))
        self.assertEqual(self.calls, [])


if __name__ == '__main__':
    unittest.main()
