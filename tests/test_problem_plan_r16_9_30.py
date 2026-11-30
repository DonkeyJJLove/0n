"""Initial result ownership is structural; lowering never supplies evidence.

These tests exercise the actual canonical agenda owner after compilation.
No source is accessed, no model is called, and no proof is manufactured.
"""
from copy import deepcopy
import re
import unittest
from unittest.mock import patch

from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_plan as plan
from lion_studio.communication_contracts import validate
from lion_studio.problem_tools import catalog
from lion_studio.store import digest


class InitialPlanGroupsTests(unittest.TestCase):
    def state(self, criteria=None, artifact_id=None):
        # This matches the live UI omission missed by the R29 seeded-ID tests.
        operator = {'instance_ref': 'scene:current-controls', 'project_id': 'project:local',
            'revision': 7, 'selection_semantics': 'CURRENT_SCENE_ARTIFACT', 'sessionid': 'session:local'}
        if artifact_id is not None:
            operator['artifact_id'] = artifact_id
        state = kernel.create('group-plan-test', 'Make the selected control wider, movable and collapsible',
            {'operator_context': operator}, catalog(), criteria=criteria)
        state['acceptance_policy'] = agenda.POLICY
        state['source_pins'] = {}
        return state

    def source(self, *paths):
        return {'work': [{'description': 'Implement the requested current behavior',
            'paths': list(paths or ['src/view.js'])}],
            'evidence': [{'description': 'Observe the requested behavior using an actual checker'}]}

    def data(self, identifier='report'):
        return {'artifact_id': identifier, 'work': [{'description': 'Compute the requested result'}],
            'evidence': [{'description': 'Compare the computed result with the acceptance condition'}]}

    def packet(self, source=True, data=()):
        return {'source': self.source() if source else None, 'data': [self.data(key) for key in data]}

    def criterion(self, identifier, artifact, path='value/n'):
        token = artifact.replace('~', '~0').replace('/', '~1')
        return {'id': identifier, 'description': 'An exact operator supplied acceptance condition',
            'check': {'path': '/' + token + '/' + path, 'predicate': {'op': 'equals', 'value': 3}}}

    def compile(self, state, packet):
        return plan.compile(state, packet, plan.bind(state))

    def rejects(self, state, packet, reason):
        before = deepcopy(state)
        with self.assertRaisesRegex(plan.PlanCompilationError, reason) as caught:
            self.compile(state, packet)
        self.assertEqual(state, before)
        self.assertEqual(caught.exception.diagnostic['authority_effect'], 'NONE')
        return caught.exception.diagnostic

    def test_actual_ui_context_without_artifact_id_and_empty_criteria(self):
        state = self.state(); before = deepcopy(state)
        self.assertNotIn('artifact_id', state['context']['operator_context'])
        self.assertEqual(state['criteria'], [])
        canonical, receipt = self.compile(state, self.packet())
        self.assertEqual(state, before)
        self.assertEqual([row['artifact_id'] for row in canonical['obligations']], ['implementation'] * 2)
        build, proof = canonical['obligations']
        self.assertEqual(proof['depends_on'], [build['id']])
        self.assertEqual([row['kind'] for row in canonical['obligations']], ['IMPLEMENTATION', 'EVIDENCE'])
        validate(canonical, agenda.plan_schema(), 'goal.plan')
        self.assertEqual(receipt['raw_packet_digest'], digest(self.packet()))
        self.assertEqual(receipt['canonical_arguments_digest'], digest(canonical))

    def test_two_actual_bad_flat_plans_remain_rejected_by_canonical_owner(self):
        for implementation, evidence in [('impl_move_fold_unfold', 'evidence_move_fold_unfold'), ('impl-001', 'evid-001')]:
            with self.subTest(implementation=implementation):
                state = self.state(); before = deepcopy(state)
                rows = [
                    {'id': 'build', 'kind': 'IMPLEMENTATION', 'artifact_id': implementation,
                        'description': 'Implement move and fold controls', 'paths': ['src/view.js']},
                    {'id': 'proof', 'kind': 'EVIDENCE', 'artifact_id': evidence,
                        'description': 'Verify move and fold controls', 'depends_on': ['build']}]
                with self.assertRaisesRegex(ValueError, 'PROBLEM_EVIDENCE_ARTIFACT_NOT_PLANNED'):
                    agenda.plan(state, {'obligations': rows})
                self.assertEqual(state, before)
                self.rejects(state, {'obligations': rows}, 'PROBLEM_PLAN_FIELD_REQUIRED')

    def test_multifile_source_has_one_subject_and_all_parent_work_dependencies(self):
        state = self.state(); packet = self.packet()
        packet['source']['work'].append({'description': 'Add the complementary event handlers', 'paths': ['src/controls.js']})
        packet['source']['evidence'].append({'description': 'Check drag and collapse together'})
        canonical, _ = self.compile(state, packet)
        rows = canonical['obligations']; work = [row['id'] for row in rows[:2]]
        self.assertEqual({row['artifact_id'] for row in rows}, {'implementation'})
        self.assertTrue(all(row['depends_on'] == work for row in rows[2:]))
        self.assertEqual(len({row['id'] for row in rows}), 4)
        self.assertTrue(all(re.fullmatch(plan.IDENTIFIER, row['id']) for row in rows))
        agenda.plan(state, canonical)
        self.assertFalse(agenda.closure(state)['ready'])

    def test_unfrozen_mixed_source_and_multiple_data_results_remain_distinct(self):
        state = self.state(); canonical, _ = self.compile(state, self.packet(data=['metrics', 'summary']))
        rows = canonical['obligations']
        self.assertEqual({row['artifact_id'] for row in rows}, {'implementation', 'metrics', 'summary'})
        by_subject = {subject: [row for row in rows if row['artifact_id'] == subject]
            for subject in {row['artifact_id'] for row in rows}}
        for subject, (work, proof) in by_subject.items():
            self.assertEqual(proof['depends_on'], [work['id']])
            self.assertEqual('paths' in work, subject == 'implementation')

    def test_frozen_mixed_outputs_and_criteria_are_bound_to_exact_subjects(self):
        criteria = [self.criterion('source-proof', 'patch', 'value/changes'),
            self.criterion('metrics-proof', 'metrics'), self.criterion('summary-proof', 'summary')]
        state = self.state(criteria, artifact_id='metrics'); packet = self.packet(data=['metrics', 'summary'])
        packet['source']['evidence'][0]['criterion_ids'] = ['source-proof']
        packet['data'][0]['evidence'][0]['criterion_ids'] = ['metrics-proof']
        packet['data'][1]['evidence'][0]['criterion_ids'] = ['summary-proof']
        canonical, _ = self.compile(state, packet)
        self.assertEqual(canonical['obligations'][0]['artifact_id'], 'patch')
        for row in canonical['obligations']:
            if row['kind'] == 'EVIDENCE':
                expected = {'patch': 'source-proof', 'metrics': 'metrics-proof', 'summary': 'summary-proof'}
                self.assertEqual(row['criterion_ids'], [expected[row['artifact_id']]])
        packet['source']['evidence'][0]['criterion_ids'] = ['metrics-proof']
        self.rejects(state, packet, 'PROBLEM_PLAN_FOREIGN_CRITERION')

    def test_frozen_data_only_contract_never_allows_source(self):
        state = self.state([self.criterion('n', 'result')], artifact_id='result')
        binding = plan.bind(state)
        self.assertFalse(binding['source_enabled'])
        self.assertEqual(binding['source_artifact_id'], 'implementation')
        self.assertEqual(plan.schema(binding)['properties']['source'], {'type': 'null'})
        self.rejects(state, self.packet(), 'PROBLEM_PLAN_SOURCE_PORT_UNAVAILABLE')
        self.compile(state, self.packet(source=False, data=['result']))
        self.rejects(state, self.packet(source=False, data=['different']), 'PROBLEM_PLAN_DATA_OUTPUT_ID')

    def test_frozen_escaped_ids_are_literal_subjects_not_generated_row_ids(self):
        data_id, source_id = 'result/~żółw', 'patch/~źródło'
        state = self.state([self.criterion('data-proof', data_id),
            self.criterion('source-proof', source_id, 'value/changes')])
        canonical, _ = self.compile(state, self.packet(data=[data_id]))
        self.assertEqual({row['artifact_id'] for row in canonical['obligations']}, {data_id, source_id})
        self.assertTrue(all(re.fullmatch(plan.IDENTIFIER, row['id']) for row in canonical['obligations']))
        bound = plan.schema(plan.bind(state))['oneOf'][0]
        self.assertEqual(bound['properties']['data']['items']['properties']['artifact_id']['enum'], [data_id])
        agenda.plan(state, canonical)
        modes = [row['effective_criterion_ids'] for row in agenda.view(state)['obligations'] if row['kind'] == 'EVIDENCE']
        self.assertEqual(modes, [['source-proof'], ['data-proof']])

    def test_source_identity_priority_and_existing_workspace_mismatch(self):
        state = self.state(artifact_id='selected')
        self.assertEqual(plan.bind(state)['source_artifact_id'], 'selected')
        state['source_workflow'] = {'artifact_id': 'workspace'}
        self.assertEqual(plan.bind(state)['source_artifact_id'], 'workspace')
        state['criteria'] = [self.criterion('source-proof', 'frozen', 'value/changes')]
        with self.assertRaisesRegex(plan.PlanCompilationError, 'BOUND_SOURCE_OUTPUT_MISMATCH'):
            plan.bind(state)
        state['source_workflow']['artifact_id'] = 'frozen'
        self.assertEqual(plan.bind(state)['source_artifact_id'], 'frozen')

    def test_generic_data_criterion_ids_are_validated_against_exact_parent(self):
        # A root-level criterion supplies a subject without a DATA/SOURCE representation.
        state = self.state([self.criterion('answer-proof', 'answer', 'value'),
            self.criterion('other-proof', 'other', 'value')])
        packet = self.packet(source=False, data=['answer'])
        packet['data'][0]['evidence'][0]['criterion_ids'] = ['answer-proof']
        canonical, _ = self.compile(state, packet)
        self.assertEqual(canonical['obligations'][1]['criterion_ids'], ['answer-proof'])
        packet['data'][0]['evidence'][0]['criterion_ids'] = ['other-proof']
        self.rejects(state, packet, 'PROBLEM_PLAN_FOREIGN_CRITERION')

    def test_unknown_or_unscoped_criterion_ids_cannot_create_proof(self):
        state = self.state(); packet = self.packet()
        packet['source']['evidence'][0]['criterion_ids'] = ['invented']
        self.rejects(state, packet, 'PROBLEM_PLAN_FOREIGN_CRITERION')

    def test_empty_packet_and_each_empty_child_array_are_rejected(self):
        state = self.state()
        self.rejects(state, self.packet(source=False), 'PROBLEM_PLAN_RESULT_REQUIRED')
        for key in ('work', 'evidence'):
            packet = self.packet(); packet['source'][key] = []
            self.rejects(state, packet, 'PROBLEM_PLAN_ARRAY_BOUNDS')
            packet = self.packet(source=False, data=['report']); packet['data'][0][key] = []
            self.rejects(state, packet, 'PROBLEM_PLAN_ARRAY_BOUNDS')
        packet = self.packet(); packet['source']['work'][0]['paths'] = []
        self.rejects(state, packet, 'PROBLEM_PLAN_ARRAY_BOUNDS')

    def test_model_cannot_supply_evidence_identity_kind_dependencies_or_check(self):
        for field, value in [('artifact_id', 'different'), ('id', 'proof'), ('kind', 'EVIDENCE'),
                ('depends_on', ['fake']), ('check', {'path': '/implementation', 'predicate': {'op': 'equals', 'value': 3}}),
                ('status', 'PASS')]:
            with self.subTest(field=field):
                state = self.state(); packet = self.packet()
                packet['source']['evidence'][0][field] = value
                self.rejects(state, packet, 'PROBLEM_PLAN_EXTRA_FIELDS')

    def test_duplicate_outputs_and_source_data_collision_are_typed(self):
        state = self.state()
        self.rejects(state, self.packet(source=False, data=['report', 'report']), 'PROBLEM_PLAN_DUPLICATE_OUTPUT')
        self.rejects(state, self.packet(data=['implementation']), 'PROBLEM_PLAN_DUPLICATE_OUTPUT')
        state['source_workflow'] = {'artifact_id': 'patch'}
        self.rejects(state, self.packet(source=False, data=['patch']), 'PROBLEM_PLAN_SOURCE_DATA_COLLISION')

    def test_unfrozen_data_identifier_is_bounded_while_frozen_id_remains_literal(self):
        state = self.state()
        for invalid in ('contains spaces', '/answer', 'x' * 101, '', 'żółw'):
            self.rejects(state, self.packet(source=False, data=[invalid]), 'PROBLEM_PLAN_DATA_OUTPUT_ID')
        self.compile(state, self.packet(source=False, data=['x' * 100]))

    def test_source_paths_are_lexically_checked_without_file_access(self):
        invalid = ['/absolute.js', 'C:/absolute.js', '../outside.js', './view.js', 'src/../view.js',
            'src\\view.js', 'tests/fixtures/AUTOMATIC_CONTEXT_R16_7_5.HTML']
        state = self.state()  # Resolve the platform checker catalog before testing this pure compiler.
        with patch('pathlib.Path.open', side_effect=AssertionError('No file access permitted')), \
             patch('pathlib.Path.stat', side_effect=AssertionError('No stat permitted')):
            for path in invalid:
                with self.subTest(path=path):
                    self.rejects(state, {'source': self.source(path), 'data': []}, 'PROBLEM_PLAN_SOURCE_PATH')
            self.compile(state, {'source': self.source('nowy_żółw/liczby.py'), 'data': []})

    def test_duplicate_and_nonstring_paths_are_rejected(self):
        self.rejects(self.state(), {'source': self.source('view.js', 'view.js'), 'data': []}, 'PROBLEM_PLAN_DUPLICATE_PATH')
        packet = self.packet(); packet['source']['work'][0]['paths'] = [3]
        self.rejects(self.state(), packet, 'PROBLEM_PLAN_SOURCE_PATH')

    def test_binding_is_compact_and_does_not_copy_literal_goal_or_catalog(self):
        state = self.state(); binding = plan.bind(state)
        self.assertNotIn('goal', binding); self.assertNotIn('catalog', binding)
        self.assertEqual(binding['goal_digest'], digest(state['goal']))
        self.assertEqual(binding['catalog_digest'], digest(state['catalog']))
        self.assertEqual(binding['binding_digest'], digest({key: value for key, value in binding.items() if key != 'binding_digest'}))

    def test_binding_rejects_different_problem_goal_scope_criteria_catalog_and_artifacts(self):
        changes = {
            'id': lambda state: state.update(id='another-problem'),
            'goal': lambda state: state.update(goal='A substituted goal'),
            'criteria': lambda state: state['criteria'].append(self.criterion('new', 'result')),
            'catalog': lambda state: state['catalog'].clear(),
            'context': lambda state: state['context']['operator_context'].update(revision=8),
            'source_root': lambda state: state.update(source_root_binding={'root_digest': 'new'}),
            'artifacts': lambda state: state['artifacts'].update(other={'kind': 'REPORT', 'value': 3}),
            'source_workflow': lambda state: state.update(source_workflow={'artifact_id': 'new'}),
        }
        for key, change in changes.items():
            with self.subTest(key=key):
                state = self.state(); binding = plan.bind(state); change(state)
                before = deepcopy(state)
                with self.assertRaisesRegex(plan.PlanCompilationError, 'PROBLEM_PLAN_STALE_BINDING'):
                    plan.compile(state, self.packet(), binding)
                self.assertEqual(state, before)

    def test_compilation_after_plan_adoption_or_with_forged_binding_is_stale(self):
        state = self.state(); binding = plan.bind(state); packet = self.packet()
        canonical, _ = plan.compile(state, packet, binding)
        forged = {**binding, 'source_artifact_id': 'different'}
        with self.assertRaisesRegex(plan.PlanCompilationError, 'PROBLEM_PLAN_STALE_BINDING'):
            plan.compile(state, packet, forged)
        agenda.plan(state, canonical)
        with self.assertRaisesRegex(plan.PlanCompilationError, 'PROBLEM_PLAN_STALE_BINDING'):
            plan.compile(state, packet, binding)
        with self.assertRaisesRegex(plan.PlanCompilationError, 'PROBLEM_PLAN_INITIAL_ONLY'):
            plan.bind(state)

    def test_readonly_observation_growth_does_not_invalidate_representation_binding(self):
        state = self.state(); binding = plan.bind(state)
        state['observations'].append({'id': 'read-only-observation', 'epistemic_class': 'OBS'})
        state['step'] += 1; state['model_calls'] += 1
        self.assertEqual(plan.bind(state), binding)
        plan.compile(state, self.packet(), binding)

    def test_canonical_row_budget_is_checked_across_all_groups(self):
        state = self.state(); packet = self.packet(data=['result-' + str(index) for index in range(15)])
        canonical, _ = self.compile(state, packet)
        self.assertEqual(len(canonical['obligations']), 32)
        packet['source']['work'].append({'description': 'One work item beyond canonical budget', 'paths': ['src/extra.js']})
        self.rejects(state, packet, 'PROBLEM_PLAN_CANONICAL_ROW_BUDGET')

    def test_ids_are_stable_across_descriptions_and_result_group_order(self):
        state = self.state(); packet = self.packet(data=['one', 'two'])
        canonical, _ = self.compile(state, packet)
        first = {row['artifact_id']: [item['id'] for item in canonical['obligations']
            if item['artifact_id'] == row['artifact_id']] for row in canonical['obligations']}
        packet['source']['work'][0]['description'] = 'A revised explanation of the same work'
        packet['data'].reverse()
        canonical, _ = self.compile(state, packet)
        second = {row['artifact_id']: [item['id'] for item in canonical['obligations']
            if item['artifact_id'] == row['artifact_id']] for row in canonical['obligations']}
        self.assertEqual(first, second)

    def test_receipt_and_plan_have_no_phantom_evidence_or_authority(self):
        state = self.state(); before = deepcopy(state)
        canonical, receipt = self.compile(state, self.packet())
        self.assertEqual(state, before)
        self.assertEqual(receipt['epistemic_class'], 'INFER')
        self.assertEqual(receipt['authority_effect'], 'NONE')
        self.assertEqual(receipt['execution_effect'], 'NONE')
        self.assertFalse(receipt['goal_verified'])
        self.assertTrue(all('check' not in row for row in canonical['obligations']))
        agenda.plan(state, canonical)
        self.assertFalse(agenda.closure(state)['ready'])
        self.assertEqual(state['observations'], [])
        self.assertEqual(state['artifacts'], {})
        self.assertEqual(state['source_pins'], {})
        self.assertEqual(state['source_effect'], 'NONE')
        self.assertFalse(state['goal_verified'])

    def test_frozen_protocol_conflicts_require_owner_correction(self):
        state = self.state([self.criterion('source', 'same', 'value/changes'), self.criterion('data', 'same')])
        with self.assertRaisesRegex(plan.PlanCompilationError, 'FROZEN_OUTPUT_PROTOCOL_CONFLICT'):
            plan.bind(state)
        state = self.state([self.criterion('one', 'first', 'value/changes'),
            self.criterion('two', 'second', 'value/changes')])
        with self.assertRaisesRegex(plan.PlanCompilationError, 'MULTIPLE_FROZEN_SOURCE_OUTPUTS'):
            plan.bind(state)

    def test_legacy_and_noninitial_states_have_no_group_compiler_authority(self):
        state = self.state(); state.pop('acceptance_policy')
        with self.assertRaisesRegex(plan.PlanCompilationError, 'PROBLEM_PLAN_POLICY_REQUIRED'):
            plan.bind(state)


if __name__ == '__main__':
    unittest.main()
