"""Source editing and inventory regressions against exact local fixture bytes."""
import ast
from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.source_inventory import index_directory, index_git_documents
from lion_studio.source_workspace import SourceWorkspace
from lion_studio.artifact_core import observe_value
from lion_studio.artifact_evolution import evolve, reconcile_readings
from lion_studio.evolution import PROCESS_SCHEMA, simulate_process
from lion_studio.structural_geometry import analyze_layout


class SourceSuitesR12Tests(unittest.TestCase):
    def test_delete_single_definition_in_guarded_suites_and_restore_crlf(self):
        examples = [
            ('if enabled:\r\n    def selected():\r\n        return 1\r\n', 2),
            ('try:\r\n    def selected():\r\n        return 1\r\nexcept Exception:\r\n    pass\r\n', 2),
            ('try:\r\n    pass\r\nexcept Exception:\r\n    def selected():\r\n        return 1\r\n', 4),
            ('match mode:\r\n    case "test":\r\n        def selected():\r\n            return 1\r\n', 3),
        ]
        for raw, line in examples:
            with self.subTest(source=raw), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / 'source'
                root.mkdir()
                file = root / 'guard.py'
                original = raw.encode('utf-8')
                file.write_bytes(original)
                source = SourceWorkspace(Path(directory) / 'state', root)
                reading = source.read('guard.py')
                self.assertIn('selected', [item['qualified_name'] for item in reading['symbols']])
                plan = source.plan('delete_symbol', 'guard.py', hashlib.sha256(original).hexdigest(),
                                   symbol={'qualified_name': 'selected', 'line': line})
                self.assertEqual(plan['preview']['diagnostic'], 'EMPTY_SUITE_REPLACED_WITH_PASS')
                self.assertEqual(file.read_bytes(), original)
                receipt = source.execute(plan['plan_id'], plan['plan_digest'])
                ast.parse(file.read_bytes())
                self.assertNotIn(b'def selected', file.read_bytes())
                self.assertNotIn(b'\n', file.read_bytes().replace(b'\r\n', b''))
                source.restore(receipt['receipt_id'], receipt['receipt_digest'])
                self.assertEqual(file.read_bytes(), original)

    def test_delete_only_module_definition_does_not_add_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'source'
            root.mkdir()
            raw = b'def selected():\n    return 1\n'
            (root / 'module.py').write_bytes(raw)
            source = SourceWorkspace(Path(directory) / 'state', root)
            plan = source.plan('delete_symbol', 'module.py', hashlib.sha256(raw).hexdigest(),
                               symbol={'qualified_name': 'selected', 'line': 1})
            self.assertIsNone(plan['preview']['diagnostic'])
            source.execute(plan['plan_id'], plan['plan_digest'])
            self.assertEqual((root / 'module.py').read_bytes(), b'')


class DocumentationInventoryR12Tests(unittest.TestCase):
    def test_section_node_limit_is_reported_as_partial_analysis(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'source.md').write_text('# First\n## Second\n', encoding='utf-8')
            with patch('lion_studio.repositories.MAX_NODES', 3):
                catalog = index_directory(str(root))
            self.assertEqual(catalog['coverage']['status'], 'PARTIAL')
            self.assertFalse(catalog['coverage']['analysis_complete'])
            self.assertEqual(len(catalog['nodes']), 3)
            self.assertTrue(any('NODE_LIMIT' in item for item in catalog['coverage']['diagnostics']))

    def test_fences_keep_wrong_marker_short_and_nonclosing_lines_inside_code(self):
        raw = ('# Visible\n````python\n~~~\n# hidden wrong marker\n[hidden](target.md)\n'
               '```\n# hidden short marker\n```` trailing\n# hidden trailing text\n'
               '````\n   ## Visible indented\n[visible](target.md)\n')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'source.md').write_text(raw, encoding='utf-8')
            (root / 'target.md').write_text('Target\n', encoding='utf-8')
            catalog = index_directory(str(root))
            self.assertEqual([node['name'] for node in catalog['nodes'] if node['kind'] == 'section'],
                             ['Visible', 'Visible indented'])
            links = [edge for edge in catalog['relations'] if edge['kind'] == 'document_link']
            self.assertEqual(len(links), 1)
            self.assertEqual(links[0]['source_ref']['line_start'], 12)
            self.assertEqual(links[0]['metadata']['link_target'], 'target.md')
            # The Git document projection must make the same structural decision
            # while preserving the Git byte provenance supplied by its owner.
            source = {'blob': 'blob-source', 'commit': 'c' * 40, 'url': 'https://example.test/source.md',
                      'sha256': hashlib.sha256(raw.encode()).hexdigest()}
            git_files = {name: {'id': name, 'repository_id': 'repo', 'metadata': {'content_status': 'READ'},
                               'source': deepcopy(source) if name == 'source.md' else {'blob': 'blob-target'},
                               'layer_ids': []} for name in ('source.md', 'target.md')}
            git_catalog = {'coverage': {'diagnostics': []}, 'layers': [], 'nodes': list(git_files.values()), 'relations': []}
            index_git_documents(git_catalog, git_files, {'blob-source': raw.encode(), 'blob-target': b'Target\n'})
            self.assertEqual([node['name'] for node in git_catalog['nodes'] if node.get('kind') == 'section'],
                             ['Visible', 'Visible indented'])
            self.assertEqual(len(git_catalog['relations']), 1)
            self.assertEqual(git_catalog['relations'][0]['source_ref']['commit'], 'c' * 40)
            self.assertEqual(git_catalog['relations'][0]['source_ref']['sha256'], source['sha256'])


class EvolutionAndGeometryR12Tests(unittest.TestCase):
    def test_identical_pinned_readback_is_unchanged_and_can_complete_generation(self):
        before = observe_value({'count': 1}, 'object:counter').to_dict()
        candidate = observe_value({'count': 2}, 'object:counter',
                                  context={'expected_previous_reading_id': before['reading_id']}).to_dict()
        self.assertEqual(reconcile_readings([before], [candidate])['counts']['changed'], 1)
        self.assertEqual(reconcile_readings([candidate], [candidate])['counts']['unchanged'], 1)
        result = evolve({'base_readings': [before], 'project_id': 'r12:readback',
                         'criteria': [{'id': 'valid', 'kind': 'valid_model', 'scope': {}}],
                         'readback_mode': 'simulated',
                         'generations': [{'candidates': [{'id': 'candidate', 'readings': [candidate]}]}]})
        self.assertEqual(result['completed_generations'], 1)
        self.assertTrue(result['generations'][0]['readback']['matched'])
        self.assertEqual(result['generations'][0]['readback']['source'], 'SYNTHETIC_READBACK')
        self.assertEqual(result['runtime_effect'], 'NONE')
        stale = observe_value({'count': 3}, 'object:counter',
                              context={'expected_previous_reading_id': before['reading_id']}).to_dict()
        self.assertEqual(reconcile_readings([candidate], [stale])['counts']['stale'], 1)

    def test_evolution_nested_equalities_preserve_boolean_and_number_distinction(self):
        cases = [([True], [1], False), ({'x': [True]}, {'x': [1]}, False),
                 ({'x': [1]}, {'x': [1.0]}, True)]
        for left, right, equal in cases:
            for operation in ('eq', 'ne'):
                with self.subTest(left=left, right=right, operation=operation):
                    process = {'schema': PROCESS_SCHEMA, 'id': 'r12:typed-gate', 'stages': [
                        {'id': 'check', 'kind': 'verify', 'duration': 1, 'inputs': [], 'outputs': [],
                         'gate': {'op': operation, 'left': {'value': left}, 'right': {'value': right}}}]}
                    result = simulate_process(process, 1)
                    expected = equal if operation == 'eq' else not equal
                    self.assertEqual(result['events'][0]['status'], 'COMPLETED' if expected else 'FAILED')

    def test_declared_topology_cannot_override_derived_qualification(self):
        data = {'artifacts': [{'id': 'a', 'position': [0, 0, 0], 'metadata': {'topology': {'level': {
                    'id': 'L1', 'rank': 1, 'frame_ref': 'frame:test', 'status': 'VERIFIED'}}}},
                             {'id': 'b', 'position': [1, 0, 0]}],
                'relations': [{'id': 'ab', 'kind': 'calls', 'source': {'artifact_id': 'a'},
                               'target': {'artifact_id': 'b'}, 'metadata': {'topology': {'strength': {
                    'value': 0.5, 'unit': 'normalized', 'meaning': 'declared coupling',
                    'source_ref': 'note:test', 'status': 'VERIFIED'}}}}]}
        original = deepcopy(data)
        result = analyze_layout(data)
        self.assertEqual(result['metrics']['nodes'][0]['abstraction']['status'], 'DECLARED')
        self.assertEqual(result['metrics']['relations'][0]['strength']['status'], 'DECLARED')
        self.assertIsNotNone(result['metrics']['relations'][0]['ideal_distance'])
        self.assertEqual(data, original)

    def test_geometry_rejects_oversized_integer_with_bounded_validation_error(self):
        with self.assertRaises(ValueError):
            analyze_layout({'artifacts': [{'id': 'a', 'position': [10 ** 400, 0, 0]}], 'relations': []})


if __name__ == '__main__':
    unittest.main()
