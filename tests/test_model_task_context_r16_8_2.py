"""The planner interprets task text before any functional source expansion."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.development_sources import model_task_sources, projected_file
from lion_studio.source_workspace import SourceWorkspace
from lion_studio.store import canonical


SUMMARY_GOAL = 'Dodaj na końcu podsumowanie działania aplikacji.'
PRINT_GOAL = 'Dodaj prosty print na końcu wykonania, z napisem: koniec działania'
FEATURE_GOAL = 'Zbuduj system statystyk misji i workerów, z panelem oraz API.'
LAUNCHER = ('from server import main\n\nif __name__ == "__main__":\n'
            '    main(["--port", "18765"])\n')


class ModelTaskContextTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='model-context-r1682-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name); self.root = self.base/'source'; self.root.mkdir()
        self.contents = {
            'run_studio.py': LAUNCHER,
            'server.py': 'def main(argv):\n    return argv\n',
            'statistics.py': 'def summary(tasks):\n    return len(tasks)\n',
            'other.py': 'class Worker:\n    def execute(self):\n        return 1\n',
        }
        for name, text in self.contents.items(): (self.root/name).write_bytes(text.encode('utf-8'))
        self.source = SourceWorkspace(self.base/'workspace', self.root)

    def pins(self, *paths):
        return [{'path': path, 'sha256': self.source.read(path)['sha256']} for path in paths]

    def test_summary_print_and_broad_feature_reach_model_with_the_same_selected_source(self):
        with (patch('lion_studio.development_sources.terms', side_effect=AssertionError('no lexical intent')),
                patch('lion_studio.development_sources.discover', side_effect=AssertionError('no discovery')),
                patch('lion_studio.development_sources._literal_launcher_output', side_effect=AssertionError('no intent classifier')),
                patch.object(self.source, 'list', side_effect=AssertionError('no tree scan'))):
            for description in (SUMMARY_GOAL, PRINT_GOAL, FEATURE_GOAL, 'Dodaj komentarz: Coś tam'):
                with self.subTest(description=description):
                    selected, report = model_task_sources(self.source, description, self.pins('run_studio.py', 'server.py'), primary_path='run_studio.py')
                    self.assertEqual([row['path'] for row in selected], ['run_studio.py'])
                    self.assertEqual(report['description'], description)
                    self.assertEqual(report['basis'], 'MODEL_INTERPRETATION_SOURCE_CONTEXT_V1')
                    self.assertEqual(report['evidence'], [])
                    self.assertNotIn('trusted_behavior_contract', report)

    def test_task_description_is_preserved_without_normalization_or_summary(self):
        description = '  Opisz: „podsumowanie”\nWyjaśnij zakres, zanim dobierzesz źródła.  '
        _, report = model_task_sources(self.source, description, self.pins('run_studio.py'), primary_path='run_studio.py')
        self.assertEqual(report['description'], description)

    def test_any_primary_source_retains_only_its_exact_pinned_identity(self):
        pins = self.pins('run_studio.py', 'other.py')
        selected, report = model_task_sources(self.source, FEATURE_GOAL, pins, primary_path='other.py')
        self.assertEqual([row['path'] for row in selected], ['other.py'])
        self.assertEqual(selected[0]['sha256'], pins[1]['sha256'])
        self.assertEqual(report['excluded'], [{'path': 'run_studio.py', 'reason': 'OUTSIDE_SELECTED_PRIMARY_SOURCE_CONTEXT'}])

    def test_unselected_primary_is_not_silently_read_or_added(self):
        with patch.object(self.source, 'read', side_effect=AssertionError('unselected primary must not be read')):
            with self.assertRaisesRegex(ValueError, 'DEVELOPMENT_PRIMARY_SOURCE_NOT_PINNED'):
                model_task_sources(self.source, SUMMARY_GOAL, [{'path': 'run_studio.py', 'sha256': 'a'*64}], primary_path='other.py')

    def test_branch_scope_preserves_all_branch_pins_independently_of_task_words(self):
        pins = self.pins('other.py', 'run_studio.py', 'server.py')
        for description in (SUMMARY_GOAL, PRINT_GOAL, FEATURE_GOAL):
            with self.subTest(description=description):
                selected, report = model_task_sources(self.source, description, pins)
                self.assertEqual([(row['path'], row['sha256']) for row in selected], [(row['path'], row['sha256']) for row in pins])
                self.assertEqual(report['excluded'], [])

    def test_stale_selected_bytes_are_rejected(self):
        pins = self.pins('run_studio.py')
        (self.root/'run_studio.py').write_bytes((LAUNCHER+'# editor change\n').encode('utf-8'))
        with self.assertRaisesRegex(ValueError, 'DEVELOPMENT_SOURCE_SELECTION_CHANGED'):
            model_task_sources(self.source, SUMMARY_GOAL, pins, primary_path='run_studio.py')

    def test_catalog_has_exact_static_imports_without_imported_file_read_or_authority(self):
        pins = self.pins('run_studio.py')
        original = self.source.read
        reads = []
        def selected_read(path):
            reads.append(path)
            self.assertEqual(path, 'run_studio.py')
            return original(path)
        with patch.object(self.source, 'read', side_effect=selected_read), patch.object(self.source, 'list', side_effect=AssertionError('no scan')):
            selected, report = model_task_sources(self.source, SUMMARY_GOAL, pins, primary_path='run_studio.py')
        self.assertTrue(reads)
        catalog = report['structural_catalog']
        self.assertEqual(catalog['files'][0]['imports'], [{'module': 'server', 'name': 'main', 'alias': None, 'level': 0, 'line': 1}])
        self.assertEqual([row['path'] for row in selected], ['run_studio.py'])
        self.assertNotIn('writable', catalog['files'][0])
        self.assertIn('NOT_DEPENDENCY_CLOSURE_OR_WRITE_AUTHORITY', catalog['qualification'])

    def test_catalog_preserves_qualified_declaration_ranges(self):
        _, report = model_task_sources(self.source, FEATURE_GOAL, self.pins('other.py'), primary_path='other.py')
        self.assertEqual(report['structural_catalog']['files'][0]['symbols'], [
            {'qualified_name': 'Worker', 'kind': 'class', 'start_line': 1, 'end_line': 3},
            {'qualified_name': 'Worker.execute', 'kind': 'method', 'start_line': 2, 'end_line': 3}])

    def test_large_structural_catalog_is_bounded_and_reports_omissions(self):
        text = ''.join(f'import module_{index}\n' for index in range(100))
        text += ''.join(f'def function_{index}():\n    return {index}\n' for index in range(100))
        (self.root/'large.py').write_bytes(text.encode('utf-8'))
        _, report = model_task_sources(self.source, FEATURE_GOAL, self.pins('large.py'), primary_path='large.py')
        catalog = report['structural_catalog']
        self.assertLessEqual(len(canonical(catalog)), 2000)
        self.assertTrue(catalog['truncated'])
        self.assertGreater(catalog['omitted_items'], 0)
        self.assertLessEqual(len(catalog['files'][0]['imports']), 4)
        self.assertLessEqual(len(catalog['files'][0]['symbols']), 4)

    def test_source_windows_keep_required_qualified_body_even_over_projection_budget(self):
        path = 'other.py'; pins = self.pins(path)
        selected, _ = model_task_sources(self.source, SUMMARY_GOAL, pins, primary_path=path)
        row = self.source.read(path)
        result = projected_file(path, row, SUMMARY_GOAL, 1, requirements=[{'kind': 'READ_RANGE', 'path': path,
            'sha256': selected[0]['sha256'], 'symbol': 'Worker.execute'}])
        self.assertEqual(result['content'], '    def execute(self):\n        return 1\n')
        self.assertEqual(result['context_windows'][0]['start_line'], 2)
        self.assertEqual(result['context_windows'][0]['end_line'], 3)
        self.assertFalse(result['fits_projection_budget'])
        self.assertEqual(result['unresolved_requirements'], [])

    def test_scope_preparation_has_no_source_effects(self):
        before = {path: (self.root/path).read_bytes() for path in self.contents}
        _, report = model_task_sources(self.source, FEATURE_GOAL, self.pins('run_studio.py'), primary_path='run_studio.py')
        self.assertEqual({path: (self.root/path).read_bytes() for path in self.contents}, before)
        self.assertEqual(report['source_write_count'], 0)
        self.assertEqual(report['external_send_count'], 0)
        self.assertEqual(report['authority_effect'], 'NONE')


class ExplicitSelectionIntegrationTests(unittest.TestCase):
    def test_explicit_selection_and_previous_mission_bypass_new_default_context(self):
        from test_fleet_r16_7 import FleetTests
        fixture = FleetTests(); fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        old = fixture.ready(); before = deepcopy(fixture.service._load(old['id']))
        (fixture.root/'run_studio.py').write_bytes(LAUNCHER.encode('utf-8'))
        (fixture.root/'other.py').write_bytes(b'VALUE = 1\n')
        pins = [{'path': path, 'sha256': fixture.service.source.read(path)['sha256']} for path in ('run_studio.py', 'other.py')]
        with patch('lion_studio.development_sources.model_task_sources', side_effect=AssertionError('explicit selection precedes default')):
            run = fixture.service.prepare({'id': 'model-context-explicit-r1682', 'execution_mode': 'IMPLEMENT',
                'description': SUMMARY_GOAL, 'ref': {'kind': 'SOURCE_FILE', 'id': 'run_studio.py'}, 'source_selection': pins})['run']
        self.assertEqual([(row['path'], row['sha256']) for row in run['source_pins']], [(row['path'], row['sha256']) for row in pins])
        self.assertEqual(run['coverage']['functional_source_selection']['basis'], 'EXPLICIT_PINNED_SOURCE_SET')
        self.assertEqual(fixture.service._load(old['id']), before)
        self.assertEqual(fixture.owner.count('runtime.conversations.chat'), 0)


if __name__ == '__main__': unittest.main()
