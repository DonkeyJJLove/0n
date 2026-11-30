"""A reviewed source destination is a proposal, never an inventory permission."""
from copy import deepcopy
import re
import unittest
from unittest.mock import patch

from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio.communication_contracts import validate
from lion_studio.problem_tools import action_response_schema, catalog


class FutureSourcePlanTests(unittest.TestCase):
    def state(self, criteria=None):
        state = kernel.create('future-path-review', 'Create a new module at the requested destination',
            {'source_index': [{'path': 'existing/view.js'}]}, catalog(), criteria=criteria)
        state.update(acceptance_policy=agenda.POLICY, planning_review_policy='MODEL_PLAN_REVIEW_V1', source_pins={})
        return state

    def rows(self, artifact='planned-file', path=None):
        implementation = {'id': 'build', 'kind': 'IMPLEMENTATION', 'artifact_id': artifact,
            'description': 'Construct the full requested module'}
        if path is not None:implementation['paths'] = [path]
        return [implementation, {'id': 'proof', 'kind': 'EVIDENCE', 'artifact_id': artifact,
            'description': 'Observe the requested behavior after construction', 'depends_on': ['build']}]

    def variants(self, schema):
        return schema['properties']['obligations']['items']['oneOf']

    def test_reviewed_future_destination_is_not_limited_by_known_input_inventory(self):
        known = ['existing/view.js']
        schema = agenda.revise_grammar_schema(known, allow_future_source_paths=True)
        variants = self.variants(schema)
        source = next(row for row in variants if row['properties']['kind']['enum'] == ['SOURCE'])
        implementation = next(row for row in variants if row['properties']['kind']['enum'] == ['IMPLEMENTATION']
            and 'paths' in row['properties'])
        self.assertNotIn('enum', source['properties']['target'])
        self.assertNotIn('enum', implementation['properties']['paths']['items'])
        future = 'future/nowy_żółw/numbers.py'
        self.assertTrue(re.fullmatch(source['properties']['target']['pattern'], future))
        validate({'id': 'read-new', 'kind': 'SOURCE', 'target': future,
            'description': 'Observe the explicitly planned future source'}, source)
        validate(self.rows(path=future)[0], implementation)
        self.assertEqual(known, ['existing/view.js'])

    def test_explicit_data_to_new_source_revision_retains_ids_goal_and_evidence_without_file_effect(self):
        state = self.state(); agenda.plan(state, {'obligations': self.rows()})
        original = deepcopy(state); previous = state['goal_agenda']['plan_digest']
        future = 'future/new/numbers.py'
        result = agenda.revise(state, {'reason': 'The requested module is a file rather than a descriptive DATA report',
            'obligations': self.rows(path=future)})
        self.assertEqual(result['status'], 'PLAN_REVISED')
        self.assertNotEqual(state['goal_agenda']['plan_digest'], previous)
        self.assertEqual(state['goal'], original['goal']); self.assertEqual(state['criteria'], original['criteria'])
        self.assertEqual([row['id'] for row in state['goal_agenda']['obligations']], ['build', 'proof'])
        self.assertEqual(state['goal_agenda']['obligations'][0]['paths'], [future])
        self.assertEqual(state['goal_agenda']['obligations'][1]['depends_on'], ['build'])
        self.assertEqual(state['artifacts'], {}); self.assertEqual(state['source_pins'], {})
        self.assertEqual(state['source_effect'], 'NONE'); self.assertFalse(state['goal_verified'])
        self.assertFalse(agenda.closure(state)['ready'])
        self.assertEqual(state['goal_agenda']['revision_history'][0]['prior_rows'], [original['goal_agenda']['obligations'][0]])

    def test_unsafe_future_paths_are_rejected_by_existing_owner_before_any_file_access(self):
        for future in ('/absolute.py', '../outside.py', 'future/../outside.py', 'C:/outside.py',
                'future\\new.py', './new.py', 'tests/fixtures/AUTOMATIC_CONTEXT_R16_7_5.HTML'):
            with self.subTest(future=future):
                state = self.state(); agenda.plan(state, {'obligations': self.rows()}); before = deepcopy(state)
                with patch('pathlib.Path.open', side_effect=AssertionError('No source read')), \
                     patch('pathlib.Path.stat', side_effect=AssertionError('No source metadata access')):
                    with self.assertRaisesRegex(ValueError, 'SOURCE_PATH|EXCLUDED_HISTORICAL_FIXTURE'):
                        agenda.revise(state, {'reason': 'A model proposed an invalid destination', 'obligations': self.rows(path=future)})
                self.assertEqual(state, before)

    def test_default_and_initial_grammar_keep_existing_source_lookup_semantics(self):
        for generator in (agenda.plan_grammar_schema, agenda.revise_grammar_schema):
            row = next(row for row in self.variants(generator(['existing/view.js']))
                if row['properties']['kind']['enum'] == ['SOURCE'])
            self.assertEqual(row['properties']['target']['enum'], ['existing/view.js'])
        self.assertEqual(agenda.revise_grammar_schema(['existing/view.js']),
            agenda.revise_grammar_schema(['existing/view.js'], allow_future_source_paths=False))
        with self.assertRaisesRegex(ValueError, 'FUTURE_SOURCE_PATH_POLICY'):
            agenda.revise_grammar_schema([], allow_future_source_paths='yes')

    def test_reviewer_grammar_keeps_frozen_output_identity_and_data_representation(self):
        focus = {'plan_digest': 'a' * 64, 'obligation_ids': ['build', 'proof']}
        schema = action_response_schema(strict_carrier=True, source_paths=['existing/view.js'],
            allowed_ids=['goal.revise'], operation_subjects={'plan_review_focus': focus,
                'implementation_ids': ['frozen-output'], 'data_output_ids': ['frozen-output'],
                'source_output_ids': [], 'worker_artifact_ids': []})
        arguments = schema['properties']['operation']['oneOf'][0]['properties']['arguments']
        implementations = [row for row in self.variants(arguments)
            if row['properties']['kind']['enum'] == ['IMPLEMENTATION']]
        self.assertEqual(len(implementations), 1)
        self.assertNotIn('paths', implementations[0]['properties'])
        self.assertEqual(implementations[0]['properties']['artifact_id']['enum'], ['frozen-output'])
        with self.assertRaisesRegex(ValueError, 'PORT_ENUM'):
            validate(self.rows(artifact='another')[0], implementations[0])

    def test_opted_in_reviewer_callsite_opens_future_paths_but_keeps_existing_obligation_ids(self):
        schema = action_response_schema(strict_carrier=True, source_paths=['existing/view.js'],
            allowed_ids=['goal.revise'], operation_subjects={
                'plan_review_focus': {'plan_digest': 'a' * 64, 'obligation_ids': ['build', 'proof']},
                'implementation_ids': ['planned-file'], 'data_output_ids': [], 'worker_artifact_ids': []})
        arguments = schema['properties']['operation']['oneOf'][0]['properties']['arguments']
        support = next(row for row in self.variants(arguments) if row['properties']['kind']['enum'] == ['SOURCE'])
        self.assertNotIn('enum', support['properties']['target'])
        self.assertEqual(support['properties']['id']['enum'], ['build', 'proof'])
        source = next(row for row in self.variants(arguments) if row['properties']['kind']['enum'] == ['IMPLEMENTATION']
            and 'paths' in row['properties'])
        value = self.rows(path='future/new/numbers.py')[0]
        validate(value, source)
        with self.assertRaisesRegex(ValueError, 'PORT_ENUM'):
            validate({**value, 'id': 'invented'}, source)


if __name__ == '__main__':
    unittest.main()
