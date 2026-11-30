import unittest
from lion_studio.communication_devices import _functional_communication_node


class FunctionalContextDataTests(unittest.TestCase):
    def member(self, artifact):
        return {'artifact': {'id': 'canonical', 'revision': 2, 'identity_ref': 'repo:file', **artifact},
                'artifact_id': 'canonical', 'revision': 2, 'identity_ref': 'repo:file', 'digest': 'a' * 64,
                'role': 'VARIABLE', 'reasons': [], 'sources': []}

    def test_polyhedral_ports_and_parameters_survive_transport_lens(self):
        node, omission = _functional_communication_node(self.member({'kind': 'model', 'payload': {
            'studio_artifact': {'parameters': {'temperature': 22.5},
                'tiles': [{'face': 'output', 'role': 'temperature', 'type': 'number'}],
                'metadata': {'large_description': 'not contract data'}}}}))
        data = node['communication_contract_data']['studio_artifact']
        self.assertEqual(data['parameters']['temperature'], 22.5)
        self.assertEqual(data['tiles'][0]['face'], 'output')
        self.assertNotIn('metadata', data)
        self.assertIn('/payload/non_contract_fields', omission['fields'])

    def test_typed_variable_value_and_provenance_survive_transport_lens(self):
        node, omission = _functional_communication_node(self.member({'kind': 'communication_variable',
            'payload': {'kind': 'VARIABLE', 'data': {'value_schema': {'type': 'number'}, 'value': 42,
                'provenance': {'source': 'deterministic sensor'}, 'description': 'owner note'}}}))
        variable = node['communication_contract_data']['variable']
        self.assertEqual(variable['value'], 42)
        self.assertEqual(variable['value_schema'], {'type': 'number'})
        self.assertEqual(variable['provenance']['source'], 'deterministic sensor')
        self.assertNotIn('description', variable)
        self.assertIn('/payload/non_contract_fields', omission['fields'])


if __name__ == '__main__':
    unittest.main()
