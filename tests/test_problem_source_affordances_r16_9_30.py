"""Initial read choices reflect acquired bytes without granting goal progress.

Pure owner-state tests use literal source windows; no source file, model,
transport or external process is opened by these cases.
"""
from copy import deepcopy
from hashlib import sha256
import unittest

from lion_studio import problem_agenda as agenda, problem_kernel as kernel, problem_plan
from lion_studio.problem_ranges import select
from lion_studio.problem_solving import initial_plan_input, initial_source_reads, initial_source_directories, discovered_capability_ids, INITIAL_PLAN_GUIDE
from lion_studio.store import digest
from lion_studio.problem_tools import catalog


class InitialSourceAffordanceTests(unittest.TestCase):
    def test_tool_facts_are_reused_until_catalog_or_agenda_changes(self):
        state=self.state()
        basis=digest({'catalog_digest':state.get('catalog_digest'),'goal_agenda':state.get('goal_agenda')})
        state['observations'].append({'operation':{'capability':'capability.discover','arguments':{'id':'source.worker'}},
            'result':{'status':'FOUND','requested_id':'source.worker','discovery_basis':basis}})
        self.assertEqual(discovered_capability_ids(state),['source.worker'])
        before=deepcopy(state)
        self.assertEqual(discovered_capability_ids(state),['source.worker'])
        self.assertEqual(state,before)
        state['goal_agenda']={'revision':1,'obligations':[]}
        self.assertEqual(discovered_capability_ids(state),[])
        state.pop('goal_agenda')
        state['catalog_digest']='different-catalog'
        self.assertEqual(discovered_capability_ids(state),[])

    def test_all_tools_listing_is_reused_and_legacy_or_missing_facts_are_not(self):
        state=self.state()
        basis=digest({'catalog_digest':state.get('catalog_digest'),'goal_agenda':state.get('goal_agenda')})
        state['observations'].extend([
            {'operation':{'capability':'capability.discover','arguments':{'id':'legacy'}},'result':{'status':'FOUND'}},
            {'operation':{'capability':'capability.discover','arguments':{'id':'absent'}},'result':{'status':'MISSING_CAPABILITY','discovery_basis':basis}},
            {'operation':{'capability':'capability.discover','arguments':{}},'result':{'status':'FOUND','requested_id':'',
                'discovery_basis':basis,'capabilities':[{'id':'goal.plan'},{'id':'source.worker'}]}}])
        self.assertEqual(discovered_capability_ids(state),['','goal.plan','source.worker'])

    def state(self, *paths):
        state = kernel.create('initial-source-affordances', 'Understand the selected input, then plan the requested result',
            {'operator_context': {'instance_ref': 'ui-current', 'project_id': 'project-current'},
             'source_index': [{'path': path} for path in paths]}, catalog())
        state['acceptance_policy'] = agenda.POLICY
        state['source_pins'] = {}
        return state

    def page(self, state, path, content, arguments=None, *, artifact_id=None):
        arguments = {'path': path, **(arguments or {})}
        if artifact_id is not None:
            arguments['artifact_id'] = artifact_id
        pinned = sha256(content.encode('utf-8')).hexdigest()
        state['source_pins'][path] = pinned
        result = {'status': 'OBSERVED', 'path': path, 'sha256': pinned,
                  'file_characters': len(content), **select(content, arguments)}
        if artifact_id is not None:
            result['artifact_id'] = artifact_id
        if result['next_read'] is not None:
            result['next_read'] = {'path': path, **result['next_read']}
        state['observations'].append({'operation': {'capability': 'source.read', 'arguments': arguments},
                                      'result': result})
        return result

    def discovery(self, state, *items):
        state['observations'].append({'operation': {'capability': 'source.discover', 'arguments': {}},
                                      'result': {'status': 'OBSERVED', 'items': list(items)}})

    def test_unread_initial_paths_are_pure_bounded_input_choices(self):
        state = self.state('z.py', 'a.py')
        before = deepcopy(state)
        self.assertEqual(initial_source_reads(state), [{'path': 'a.py'}, {'path': 'z.py'}])
        self.assertEqual(state, before)
        self.assertEqual(state['artifacts'], {})
        self.assertNotIn('goal_agenda', state)

    def test_complete_original_is_hidden_but_its_literal_content_remains_retained(self):
        state = self.state('control.js')
        content = 'const counter = 0;\n'
        result = self.page(state, 'control.js', content)
        self.assertTrue(result['file_complete'])
        before = deepcopy(state)
        self.assertEqual(initial_source_reads(state), [])
        self.assertEqual(state, before)
        self.assertEqual(state['observations'][0]['result']['content'], content)
        self.assertNotIn('goal_agenda', state)

    def test_minified_file_exposes_exact_owner_character_pagination(self):
        state = self.state('packed.js')
        content = 'x' * 20017
        first = self.page(state, 'packed.js', content)
        self.assertFalse(first['file_complete'])
        self.assertEqual(first['end_offset'], 10000)
        expected = {'path': 'packed.js', 'start_line': 1, 'end_line': 1, 'offset': 10000, 'limit': 10000}
        self.assertEqual(initial_source_reads(state), [expected])
        choices = initial_source_reads(state)
        choices[0]['offset'] = 3
        self.assertEqual(first['next_read'], expected, 'Returned choices must not alias retained observations')
        self.page(state, 'packed.js', content, expected)
        self.assertEqual(initial_source_reads(state), [
            {'path': 'packed.js', 'start_line': 1, 'end_line': 1, 'offset': 20000, 'limit': 10000}])

    def test_line_pagination_finishes_by_merged_bytes_even_when_last_page_is_not_whole_file(self):
        state = self.state('long.py')
        content = ''.join('row_' + str(index) + ' = 1\n' for index in range(103))
        first = self.page(state, 'long.py', content)
        self.assertEqual(first['next_read'], {'path': 'long.py', 'start_line': 101})
        self.assertEqual(initial_source_reads(state), [first['next_read']])
        last = self.page(state, 'long.py', content, first['next_read'])
        self.assertFalse(last['file_complete'])
        self.assertIsNone(last['next_read'])
        self.assertEqual(initial_source_reads(state), [])

    def test_terminal_character_slice_closes_only_after_contiguous_total_coverage(self):
        state = self.state('packed.js')
        content = 'x' * 12000
        first = self.page(state, 'packed.js', content, {'offset': 0, 'limit': 5000})
        terminal = self.page(state, 'packed.js', content, {'offset': 10000, 'limit': 2000})
        self.assertFalse(terminal['file_complete'])
        self.assertIsNone(terminal['next_read'])
        self.assertEqual(initial_source_reads(state), [first['next_read']],
                         'An unread middle interval must use the retained frontier cursor, not restart at byte zero')
        self.page(state, 'packed.js', content, {'offset': 5000, 'limit': 5000})
        self.assertEqual(initial_source_reads(state), [])

    def test_old_complete_bytes_do_not_hide_current_hash_input(self):
        state = self.state('current.py')
        old = self.page(state, 'current.py', 'OLD = 1\n')
        state['source_pins']['current.py'] = sha256(b'CURRENT = 2\n').hexdigest()
        self.assertNotEqual(state['source_pins']['current.py'], old['sha256'])
        self.assertEqual(initial_source_reads(state), [{'path': 'current.py'}])

    def test_exact_stale_input_observation_enables_explicit_refresh_until_new_bytes_observed(self):
        state = self.state('current.py')
        old = self.page(state, 'current.py', 'VALUE = 1\n')
        state['observations'].append({'operation': {'capability': 'source.read', 'arguments': {'path': 'current.py'}},
            'result': {'status': 'STALE_INPUT', 'path': 'current.py', 'old_sha256': old['sha256'],
                       'current_sha256': sha256(b'VALUE = 2\n').hexdigest()}})
        self.assertEqual(initial_source_reads(state), [{'path': 'current.py', 'refresh': True}])
        self.page(state, 'current.py', 'VALUE = 2\n', {'refresh': True})
        self.assertEqual(initial_source_reads(state), [])

    def test_discovery_extends_input_view_with_files_but_never_directories_or_invalid_paths(self):
        state = self.state('initial.py')
        self.page(state, 'initial.py', 'INITIAL = True\n')
        self.discovery(state, {'path': 'other', 'kind': 'directory'},
                       {'path': 'other/unknown.py', 'kind': 'file'},
                       {'path': '/absolute.py', 'kind': 'file'},
                       {'path': '../outside.py', 'kind': 'file'})
        before = deepcopy(state)
        self.assertEqual(initial_source_reads(state), [{'path': 'other/unknown.py'}])
        self.assertEqual(state, before)
        self.assertEqual(state['context']['source_index'], [{'path': 'initial.py'}])

    def test_initial_projection_is_shared_and_keeps_owner_binding_stable_across_reads(self):
        state = self.state('current.py')
        binding_before = problem_plan.bind(state)
        incoming = {'goal': state['goal'], 'interfaces': {'context.read': {'pointer*': 'string'}}}
        incoming_before = deepcopy(incoming)
        instruction, local, local_binding = initial_plan_input(state, 'Choose next.', incoming, 'LOCAL')
        self.assertEqual(local['initial_source_reads'], [{'path': 'current.py'}])
        self.assertEqual(local['initial_plan_binding'], binding_before)
        self.assertEqual(incoming, incoming_before)
        self.page(state, 'current.py', 'VALUE = 1\n')
        self.discovery(state, {'path': 'new/input.py', 'kind': 'file'})
        self.assertEqual(problem_plan.bind(state), binding_before)
        instruction2, local2, binding_after = initial_plan_input(state, instruction, incoming, 'LOCAL')
        self.assertEqual(instruction2.count(INITIAL_PLAN_GUIDE), 1)
        self.assertEqual(local2['initial_source_reads'], [{'path': 'new/input.py'}])
        self.assertEqual(binding_after, local_binding)
        _, saas, saas_binding = initial_plan_input(state, 'Choose next.', incoming, 'SAAS')
        self.assertEqual(saas['initial_source_reads'], local2['initial_source_reads'])
        self.assertEqual(saas_binding, local_binding)
        self.assertEqual(saas['initial_plan_binding_digest'], local_binding['binding_digest'])
        self.assertNotIn('initial_plan_binding', saas)

    def test_exhausted_input_view_keeps_discovery_and_context_read_without_generation_reread(self):
        state = self.state('done.py')
        self.page(state, 'done.py', 'DONE = True\n')
        before = deepcopy(state)
        _, data, _ = initial_plan_input(state, '', {'goal': state['goal']}, 'LOCAL')
        self.assertEqual(data['initial_source_reads'], [])
        self.assertNotIn('source.read', data['allowed_action_ids'])
        for capability in ['source.discover', 'context.read', 'goal.plan', 'capability.discover', 'problem.defer']:
            self.assertIn(capability, data['allowed_action_ids'])
        self.assertEqual(state, before)
        self.assertTrue(any(row['id'] == 'source.read' for row in state['catalog']),
                        'Generation choices must not remove the public registered read adapter')

    def listing(self, state, folder, result_offset, total, items, **arguments):
        state['observations'].append({'operation': {'capability': 'source.discover',
            'arguments': {'path': folder, **arguments}}, 'result': {'status': 'OBSERVED',
            'path': folder, 'offset': result_offset, 'total': total, 'items': list(items)}})

    def test_directory_choices_use_root_and_known_file_parents_never_file_paths(self):
        state = self.state('src/widgets/control.js', 'README.md')
        state['source_pins']['docs/guide.md'] = 'a' * 64
        before = deepcopy(state)
        self.assertEqual(initial_source_directories(state), [
            {'path': ''}, {'path': 'docs'}, {'path': 'src'}, {'path': 'src/widgets'}])
        self.assertEqual(state, before)
        self.assertNotIn({'path': 'README.md'}, initial_source_directories(state))

    def test_complete_unfiltered_directory_listing_exposes_new_subdirectory_only(self):
        state = self.state()
        self.listing(state, '', 0, 2, [{'path': 'README.md', 'kind': 'file'},
                                     {'path': 'discovered', 'kind': 'directory'}])
        before = deepcopy(state)
        self.assertEqual(initial_source_directories(state), [{'path': 'discovered'}])
        self.assertEqual(initial_source_reads(state), [{'path': 'README.md'}])
        self.assertEqual(state, before)

    def test_filtered_query_never_consumes_the_whole_directory(self):
        state = self.state()
        self.listing(state, '', 0, 1, [{'path': 'filtered', 'kind': 'directory'}], q='filter')
        self.assertEqual(initial_source_directories(state), [{'path': ''}, {'path': 'filtered'}])

    def test_directory_pagination_tracks_contiguous_entry_frontier_and_gaps(self):
        state = self.state('src/file.py')
        item = lambda index: {'path': 'src/file_' + str(index) + '.py', 'kind': 'file'}
        self.listing(state, 'src', 0, 10, [item(index) for index in range(3)])
        self.assertEqual(initial_source_directories(state), [{'path': ''}, {'path': 'src', 'offset': 3}])
        self.listing(state, 'src', 7, 10, [item(index) for index in range(7, 10)], offset=7)
        self.assertEqual(initial_source_directories(state), [{'path': ''}, {'path': 'src', 'offset': 3}])
        self.listing(state, 'src', 3, 10, [item(index) for index in range(3, 7)], offset=3)
        self.assertEqual(initial_source_directories(state), [{'path': ''}])

    def test_fixture_directories_and_invalid_discovery_entries_are_lexically_excluded(self):
        state = self.state('safe/control.js')
        self.listing(state, '', 0, 5, [
            {'path': 'tests', 'kind': 'directory'}, {'path': 'TESTS/FIXTURES', 'kind': 'directory'},
            {'path': 'tests/fixtures/nested', 'kind': 'directory'},
            {'path': '../outside', 'kind': 'directory'}, {'path': '/absolute', 'kind': 'directory'}])
        self.assertEqual(initial_source_directories(state), [{'path': 'safe'}])


if __name__ == '__main__':
    unittest.main()
