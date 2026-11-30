"""Regression of directory growth removing selected inputs from cognition.

These tests assert representation, owner scope and preservation, not model
quality. Actual model acceptance is a separate native qualification.
"""
from copy import deepcopy
import unittest
from unittest.mock import patch

from lion_studio import problem_kernel as kernel, problem_intake, problem_reconnaissance as recon
from lion_studio import problem_solving as solving
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_semantics import build as semantic_projection
from lion_studio.problem_tools import action_response_schema, catalog
from lion_studio.communication_contracts import validate
import test_problem_reconnaissance_r16_9_31 as recon_tests


class IntakeTests(unittest.TestCase):
    def start(self, context=None):
        fixture = recon_tests.ReconnaissanceTests('runTest')
        self.addCleanup(fixture.doCleanups)
        return fixture.start({'source_index': [{'path': 'z-ui/selected.js'}, {'path': 'z-ui/selected.css'}],
            **(context or {})})

    def listing(self, state, n=160):
        return kernel.observe(state, {'capability': 'source.discover', 'arguments': {'path': 'a-library'}},
            {'status': 'OBSERVED', 'path': 'a-library', 'offset': 0, 'limit': 50, 'total': n,
             'items': [{'path': 'a-library/unit-%04d.py' % i, 'kind': 'file', 'readonly': False,
                        'bytes': 1000, 'sha256': 'a' * 64} for i in range(n)]}, observer='deterministic:test')

    def test_selected_sources_remain_visible_and_readable_after_alphabetical_overflow(self):
        _, service, state = self.start(); self.listing(state)
        before = deepcopy(state)
        instruction, data, binding = service._cognitive_input(state, purpose='REASON', provider='LOCAL',
            instruction='old broad role', data=solving.model_projection(state))
        self.assertEqual(state, before)
        self.assertEqual(data['selected_sources'], [{'path': 'z-ui/selected.js'}, {'path': 'z-ui/selected.css'}])
        self.assertNotIn('worker_source_inventory', data)
        self.assertNotIn('initial_source_reads', data)
        self.assertNotIn('known_source_paths', data)
        schema = action_response_schema(allowed_ids=data['allowed_action_ids'], initial_plan_binding=binding,
            strict_carrier=True)
        schema = recon.constrain_read_grammar(schema, data)
        args = next(row['properties']['arguments'] for row in schema['properties']['operation']['oneOf']
            if row['properties']['capability']['enum'] == ['source.read'])
        for name in ['z-ui/selected.js', 'a-library/unit-0159.py', 'another/safe.py']:
            validate({'path': name, 'limit': 1000}, args, 'read')
        self.assertIn('limit', args['required'])
        self.assertEqual(args['properties']['limit']['maximum'], 4000)
        directories=next(row['properties']['arguments'] for row in schema['properties']['operation']['oneOf']
            if row['properties']['capability']['enum']==['source.discover'])
        self.assertIn('oneOf',directories)
        self.assertTrue(all(option['properties']['path']['enum']!=['z-ui/selected.js'] for option in directories['oneOf']))

    def test_prompt_inventory_growth_is_bounded_without_erasing_operator_inputs(self):
        _, service, state = self.start(); self.listing(state)
        state['context']['operator_context']['notes'] = 'Literal operator requirement. ' * 80
        state['criteria'] = [{'id': 'fixed', 'description': 'Frozen exact meaning', 'path': '/x', 'op': 'eq', 'expected': 2}]
        before = deepcopy(state)
        _, data, _ = service._cognitive_input(state, purpose='REASON', provider='LOCAL', instruction='',
            data=solving.model_projection(state))
        self.assertEqual(data['input_context']['operator_context'], state['context']['operator_context'])
        self.assertEqual(data['reference_frame']['criteria'], state['criteria'])
        self.assertEqual(state, before)
        self.assertNotIn('operation_subjects', data)
        self.assertNotIn('source.worker', data['allowed_action_ids'])

    def test_saas_preflight_does_not_erase_reconnaissance_or_last_listing_paths(self):
        _, service, state = self.start()
        for n in range(3): self.listing(state, 2)
        kernel.observe(state, {'capability': 'cognitive_input_admission', 'arguments': {}},
            {'status': 'INPUT_BUDGET', 'provider': 'SAAS'}, observer='deterministic:test')
        for provider in ('SAAS', 'LOCAL'):
            _, data, _ = service._cognitive_input(state, purpose='REASON', provider=provider, instruction='', data={})
            self.assertTrue(data['reconnaissance']['review_due'])
            self.assertEqual(data['reconnaissance']['read_count'], 3)
            self.assertEqual(data['latest_listing']['paths'][0][0], 'a-library/unit-0000.py')
            self.assertEqual(data['latest_listing']['qualification'], 'PATH_INDEX_ONLY;FILE_CONTENT_NOT_READ')

    def test_latest_selected_page_is_literal_and_old_pages_are_not_reinjected(self):
        _, service, state = self.start()
        row = kernel.observe(state, {'capability': 'source.read', 'arguments': {'path': 'z-ui/selected.js'}},
            {'status': 'OBSERVED', 'path': 'z-ui/selected.js', 'content': 'tail-is-essential' * 200},
            observer='deterministic:test')
        _, data, _ = service._cognitive_input(state, purpose='REASON', provider='LOCAL', instruction='', data={})
        self.assertEqual(data['latest_tool_result']['result'], row['result'])
        self.listing(state, 1)
        _, data, _ = service._cognitive_input(state, purpose='REASON', provider='LOCAL', instruction='', data={})
        self.assertNotIn('latest_tool_result', data)

    def test_directory_as_file_returns_actionable_owner_fact_without_reading_or_searching_it(self):
        fixture, service, state = self.start(); (fixture.root/'folder').mkdir()
        with patch.object(service.o.source, 'read', side_effect=AssertionError('directory read')):
            for cap in ('source.read', 'source.search'):
                result = service.tools.run(state, {'capability': cap, 'arguments': {'path': 'folder', 'needle': 'x'}})
                self.assertEqual(result['provided_kind'], 'DIRECTORY')
                self.assertEqual(result['reason'], 'PROBLEM_FILE_PATH_REQUIRED')
                self.assertEqual(result['navigation'], {'capability': 'source.discover', 'arguments': {'path': 'folder'}})

    def test_excluded_fixture_is_rejected_before_any_source_metadata(self):
        _, service, state = self.start()
        with patch.object(service.o.source, '_path', side_effect=AssertionError('excluded metadata')):
            with self.assertRaisesRegex(ValueError, 'PROBLEM_EXCLUDED_HISTORICAL_FIXTURE'):
                service.tools.run(state, {'capability': 'source.read', 'arguments': {
                    'path': 'TESTS/FIXTURES/AUTOMATIC_CONTEXT_R16_7_5.HTML'}})

    def test_known_zero_send_handoff_keeps_exact_synthesis_contract(self):
        _, service, state = self.start({'literal': 'Complete operator data. ' * 370})
        for n in range(3): self.listing(state, 2)
        state['semantic_cloud'] = semantic_projection(state)
        call = service._new_call(state, purpose='REASON', provider='SAAS', role='Synteza rozpoznania',
            instruction='', data=solving.model_projection(state), allow_input_handoff=True)
        self.assertEqual(call['provider'], 'LOCAL')
        self.assertEqual(call['reconnaissance_contract']['read_count'], 3)
        self.assertEqual(prompt_data(call['prompt'])['input_context']['operator_context'],
            state['context']['operator_context'])
        self.assertEqual(state['input_routing'][-1]['external_send_count'], 0)
        self.assertEqual(state['model_calls'], 1)

    def test_repeated_large_listings_do_not_duplicate_inventories_in_prompt(self):
        _, service, state = self.start()
        for n in range(12): self.listing(state, 50)
        state['semantic_cloud'] = semantic_projection(state)
        before = deepcopy(state)
        call = service._new_call(state, purpose='REASON', provider='LOCAL', role='Synteza rozpoznania',
            instruction='', data=solving.model_projection(state))
        data = prompt_data(call['prompt'])
        self.assertLess(len(call['prompt']), 18000)
        self.assertEqual(data['selected_sources'][0]['path'], 'z-ui/selected.js')
        self.assertEqual(len(data['latest_listing']['paths']), 50)
        self.assertEqual(state['observations'], before['observations'])
        self.assertEqual(state['source_effect'], 'NONE')

    def test_fixture_directory_case_alias_is_blocked_before_listing(self):
        _, service, state = self.start()
        with patch.object(service.o.source, 'list', side_effect=AssertionError('excluded directory enumeration')):
            for selected in ('TESTS', 'Tests/Fixtures', 'tests/FIXTURES/nested'):
                with self.assertRaisesRegex(ValueError, 'PROBLEM_FIXTURE_DIRECTORY_NOT_ENUMERATED'):
                    service.tools.run(state, {'capability': 'source.discover', 'arguments': {'path': selected}})

    def test_last_tool_payload_does_not_hide_rejected_decision_feedback(self):
        _, service, state = self.start()
        selected = kernel.observe(state, {'capability': 'source.read', 'arguments': {'path': 'z-ui/selected.js'}},
            {'status': 'OBSERVED', 'path': 'z-ui/selected.js', 'content': 'const exact = 1;'}, observer='deterministic:test')
        rejected = kernel.observe(state, {'capability': 'decision_contract', 'arguments': {}},
            {'status': 'REJECTED_PROPOSAL', 'reason': 'PROBLEM_REPEATED_ACTION_WITHOUT_NEW_EVIDENCE'},
            observer='deterministic:decision_contract')
        kernel.observe(state, {'capability': 'cognitive_input_admission', 'arguments': {}},
            {'status': 'INPUT_BUDGET', 'provider': 'SAAS'}, observer='deterministic:test')
        for provider in ('LOCAL', 'SAAS'):
            _, data, _ = service._cognitive_input(state, purpose='REASON', provider=provider,
                instruction='', data={}, representation_level=8)
            self.assertEqual(data['latest_tool_result']['result'], selected['result'])
            self.assertEqual(data['decision_feedback']['diagnostic'], rejected['result'])
            self.assertIn(rejected['id'], data['decision_feedback']['read'])

    def test_final_saas_view_indexes_catalog_metadata_and_retains_literal_operator_input(self):
        _, service, state = self.start({'literal': 'Never shorten this operator meaning.'})
        entry = next(row for row in state['catalog'] if row['id'] == 'source.worker')
        selected = kernel.observe(state, {'capability': 'capability.discover', 'arguments': {'id': 'source.worker'}},
            {'status': 'FOUND', 'capabilities': [deepcopy(entry)], 'current_admission': 'PLAN_REQUIRED',
                'next': 'goal.plan'}, observer='deterministic:test')
        before = deepcopy(state)
        _, data, binding = service._cognitive_input(state, purpose='REASON', provider='SAAS',
            instruction='', data={}, representation_level=8)
        self.assertEqual(state, before)
        self.assertIn(selected['id'], data['latest_observation']['read'])
        self.assertEqual(data['input_context']['operator_context'], state['context']['operator_context'])
        self.assertEqual(data['reference_frame']['criteria'], state['criteria'])
        self.assertIn('goal.plan', data['interfaces'])
        self.assertIn('goal.plan', data['capability_registration']['current_role_allowed_ids'])
        self.assertEqual(binding['problem_id'], state['id'])


if __name__ == '__main__': unittest.main()
