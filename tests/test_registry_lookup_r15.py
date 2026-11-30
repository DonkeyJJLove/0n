"""Unknown artifact lookup must not be misreported as a broken relation."""
from tempfile import TemporaryDirectory
import unittest

from lion_studio.artifact_registry import ArtifactRegistry


class RegistryLookupR15Tests(unittest.TestCase):
    def test_missing_object_and_explicit_relation_have_distinct_errors(self):
        with TemporaryDirectory() as workspace:
            registry = ArtifactRegistry(workspace)
            with self.assertRaisesRegex(KeyError, 'REGISTRY_OBJECT_NOT_FOUND: missing-scene-artifact'):
                registry.get('missing-scene-artifact')
            with self.assertRaisesRegex(KeyError, '^.*REGISTRY_RELATION_NOT_FOUND'):
                registry.get_relation('missing-edge')

    def test_shared_lookup_retains_real_relation_and_revision_lookup(self):
        with TemporaryDirectory() as workspace:
            registry = ArtifactRegistry(workspace)
            a = registry.put({'name': 'A', 'kind': 'component'})['artifact']
            b = registry.put({'name': 'B', 'kind': 'component'})['artifact']
            edge = registry.link({'source': a['id'], 'target': b['id'], 'kind': 'DEPENDS_ON'})['relation']
            self.assertEqual(edge['id'], registry.get(edge['id'])['relation']['id'])
            self.assertEqual(1, registry.get(edge['id'], revision=1)['relation']['revision'])
            self.assertEqual(a['id'], registry.get(a['identity_ref'])['artifact']['id'])
            with self.assertRaisesRegex(KeyError, 'REGISTRY_RELATION_NOT_FOUND'):
                registry.get(edge['id'], revision=99)
