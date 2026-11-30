"""Selected-file output insertion must not become a statistics/UI mission."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.development_sources import automatic_sources, terms, window
from lion_studio.source_workspace import SourceWorkspace


LIVE_GOAL = 'Dodaj prosty print na końcu wykonania, z napisem: koniec działania'
LAUNCHER = ('from server import main\n\nif __name__ == "__main__":\n'
            '    main(["--port", "18765"])\n')


class SelectedLauncherScopeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='source-scope-r1681-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name); self.root = self.base/'source'; self.root.mkdir()
        corpus = {
            'run_studio.py': LAUNCHER,
            'server.py': 'def main(argv):\n    return argv\n',
            'execution_statistics.py': 'def statistics_summary(tasks):\n    return len(tasks)\n',
            'execution_observations.py': 'def execution_duration(observations):\n    return observations\n',
            'statistics-view.js': 'export const renderStatistics = stats => String(stats);\n',
            'other.py': 'VALUE = 1\n',
        }
        for name, text in corpus.items(): (self.root/name).write_bytes(text.encode('utf-8'))
        self.source = SourceWorkspace(self.base/'workspace', self.root)

    def pins(self, *paths):
        return [{'path': p, 'sha256': self.source.read(p)['sha256']} for p in paths]

    def automatic(self, goal, seeds=None, primary='run_studio.py'):
        return automatic_sources(self.source, goal, seeds or self.pins('run_studio.py'), primary_path=primary)

    def assert_output_scope(self, goal):
        with patch('lion_studio.development_sources.discover', side_effect=AssertionError('local output must not discover')):
            result, report = self.automatic(goal)
        self.assertEqual([r['path'] for r in result], ['run_studio.py'])
        self.assertEqual(result[0]['sha256'], self.source.read('run_studio.py')['sha256'])
        self.assertEqual(report['basis'], 'SELECTED_LAUNCHER_LITERAL_OUTPUT_V1')
        self.assertEqual(report['evidence'], [])
        self.assertEqual(report['external_send_count'], 0)

    def test_exact_live_request_keeps_the_real_selected_launcher(self):
        self.assert_output_scope(LIVE_GOAL)

    def test_literal_output_variants_are_not_one_exact_sentence_rule(self):
        for goal in ["Wstaw na końcu programu print('Gotowe')",
                     'Add print("done (okay)") at program end.',
                     'Dopisz prosty print przy zamknięciu aplikacji, z tekstem: Do zobaczenia.']:
            with self.subTest(goal=goal): self.assert_output_scope(goal)

    def test_payload_words_do_not_request_a_statistics_system(self):
        self.assert_output_scope('Dodaj print("system metryk") na końcu programu.')

    def test_implicit_import_pins_are_excluded_with_a_reason_for_local_output(self):
        result, report = self.automatic(LIVE_GOAL, self.pins('run_studio.py', 'server.py'))
        self.assertEqual([p['path'] for p in result], ['run_studio.py'])
        self.assertEqual(report['excluded'], [{'path': 'server.py', 'reason': 'OUTSIDE_SELECTED_LAUNCHER_LITERAL_OUTPUT_SCOPE'}])

    def test_real_process_statistics_print_keeps_its_existing_specialization(self):
        result, report = self.automatic('Dodaj pod koniec programu print ze statystykami wykonania')
        self.assertEqual([p['path'] for p in result], ['run_studio.py'])
        self.assertEqual(report['basis'], 'SELECTED_LAUNCHER_PROCESS_STATS_V1')

    def test_broad_statistics_remain_a_functional_source_task(self):
        result, report = self.automatic('Stwórz podsumowanie wykonania programu, takie ogólne statystyki')
        self.assertEqual(report['basis'], 'AUTOMATIC_FUNCTIONAL_CONTEXT_V1')
        self.assertTrue({'run_studio.py', 'execution_statistics.py', 'statistics-view.js'} <= {p['path'] for p in result})

    def test_functional_request_with_a_literal_print_example_is_not_narrowed(self):
        result, report = self.automatic('Dodaj system statystyk wykonania i print("Gotowe") na końcu programu')
        self.assertEqual(report['basis'], 'AUTOMATIC_FUNCTIONAL_CONTEXT_V1')
        self.assertIn('execution_statistics.py', [p['path'] for p in result])

    def test_no_literal_or_no_main_guard_does_not_claim_a_local_output_contract(self):
        for goal in ['Dodaj print wyniku zapytania na końcu programu', 'Dodaj obsługę API i print("Gotowe") na końcu programu']:
            with self.subTest(goal=goal):
                _, report = self.automatic(goal)
                self.assertEqual(report['basis'], 'AUTOMATIC_FUNCTIONAL_CONTEXT_V1')
        (self.root/'run_studio.py').write_bytes(b'from server import main\nmain([])\n')
        _, report = self.automatic(LIVE_GOAL)
        self.assertEqual(report['basis'], 'AUTOMATIC_FUNCTIONAL_CONTEXT_V1')

    def test_comment_insertion_keeps_the_existing_selected_scope(self):
        with patch('lion_studio.development_sources.discover', side_effect=AssertionError('comment must not discover')):
            result, report = self.automatic('Dodaj komentarz: Coś tam')
        self.assertEqual([p['path'] for p in result], ['run_studio.py'])
        self.assertEqual(report['basis'], 'SELECTED_SOURCE_LOCAL_EDIT_V1')

    def test_generic_execution_words_do_not_create_statistics_query_terms(self):
        generic = terms('wykonanie programu wykonania')
        self.assertNotIn('statistic', generic)
        self.assertNotIn('duration', generic)
        self.assertNotIn('web', generic)
        self.assertIn('statistic', terms('statystyki wykonania programu'))

    def test_prepared_legacy_window_ranking_remains_compatible(self):
        text = '# filler\n'*200 + 'def statistics_summary():\n    return 1\n' + '# filler\n'*200
        old_terms = terms('wykonania programu', legacy_statistics=True)
        self.assertIn('statistic', old_terms)
        part = window(text, 'wykonania programu', 200)
        self.assertIn('def statistics_summary', part['content'])
        self.assertEqual(text[part['start_offset']:part['end_offset']], part['content'])


class ExplicitSelectionIntegrationTests(unittest.TestCase):
    # Existing public prepare API owns explicit selection; automatic heuristics
    # must not reinterpret it even when the selected subject is a launcher.
    def test_explicit_selection_and_old_prepared_record_are_unchanged(self):
        from copy import deepcopy
        from test_fleet_r16_7 import FleetTests
        fixture = FleetTests(); fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        old = fixture.ready(); before = deepcopy(fixture.service._load(old['id']))
        (fixture.root/'run_studio.py').write_bytes(LAUNCHER.encode('utf-8'))
        (fixture.root/'other.py').write_bytes(b'VALUE = 1\n')
        selection = [{'path': p, 'sha256': fixture.service.source.read(p)['sha256']}
                     for p in ('run_studio.py', 'other.py')]
        prepared = fixture.service.prepare({'id': 'literal-explicit-selection-r1681', 'execution_mode': 'IMPLEMENT',
            'description': LIVE_GOAL, 'ref': {'kind': 'SOURCE_FILE', 'id': 'run_studio.py'},
            'source_selection': selection})['run']
        self.assertEqual([p['path'] for p in prepared['source_pins']], ['run_studio.py', 'other.py'])
        self.assertEqual(prepared['coverage']['functional_source_selection']['basis'], 'EXPLICIT_PINNED_SOURCE_SET')
        self.assertEqual(fixture.service._load(old['id']), before)
        self.assertEqual(fixture.owner.count('runtime.conversations.chat'), 0)


if __name__ == '__main__': unittest.main()
