"""Provider argument grammars describe actual adapters without changing ports."""
from copy import deepcopy
import unittest

from lion_studio import problem_kernel as kernel
from lion_studio import problem_agenda as agenda
from lion_studio.communication_contracts import validate
from lion_studio.problem_tools import action_response_schema, catalog, ProblemTools
from lion_studio.store import digest


class ToolGenerationTests(unittest.TestCase):
    def choices(self, **options):
        return {row['properties']['capability']['enum'][0]: row['properties']['arguments']
            for row in action_response_schema(**options)['properties']['operation']['oneOf']}

    def check_schema(self, operation='equals', criterion_ids=None):
        subjects = None if criterion_ids is None else {'criterion_ids': criterion_ids}
        args = self.choices(strict_carrier=True, operation_subjects=subjects)['evidence.check']
        item = deepcopy(args['properties']['checks']['items'])
        item['properties']['predicate'] = next(row for row in item['properties']['predicate']['oneOf']
            if operation in row['properties']['op']['enum'])
        return args, item

    def validate_record(self, check, schema):
        # The public port validator intentionally has no JSON-schema any-value
        # node. Check its unconstrained equals value as JSON, then validate
        # the exact typed record and predicate fields through that owner.
        check, schema = deepcopy(check), deepcopy(schema)
        predicate = schema['properties']['predicate']
        if predicate.get('properties', {}).get('value') == {} and 'value' in check.get('predicate', {}):
            kernel.strict_json(check['predicate']['value'])
            check['predicate'].pop('value')
            predicate['properties'].pop('value')
        return validate(check, schema)

    def test_discover_strict_generation_lists_only_registered_and_composed_ids(self):
        recipe = 'composed:' + '1' * 32
        schema = self.choices(strict_carrier=True, composed_ids=[recipe, 'invented.operation'])['capability.discover']
        self.assertEqual(schema['properties']['id']['enum'], ['', *sorted([row['id'] for row in catalog()] + [recipe])])
        for identifier in ('', 'source.worker', recipe):
            validate({'id': identifier}, schema)
        validate({}, schema)
        with self.assertRaisesRegex(ValueError, 'PORT_ENUM'):
            validate({'id': 'unregistered.tool'}, schema)

    def test_discover_metadata_includes_registered_ids_outside_current_action_set(self):
        schema = self.choices(strict_carrier=True, allowed_ids=['capability.discover'])['capability.discover']
        self.assertIn('source.worker', schema['properties']['id']['enum'])

    def test_public_catalog_and_default_generation_remain_unchanged(self):
        before = deepcopy(catalog())
        strict = self.choices(strict_carrier=True, initial_source_reads=[])
        after = catalog(); self.assertEqual(before, after)
        public = {row['id']: row['input_schema'] for row in after}
        default = self.choices()
        for identifier in ('evidence.check', 'capability.discover', 'source.read'):
            self.assertEqual(default[identifier], public[identifier])
        self.assertNotIn('source.read', strict)
        validate({'id': 'future.unregistered'}, public['capability.discover'])
        validate({'checks': [{'count': 1, 'items': []}]}, public['evidence.check'])

    def test_projection_metadata_is_not_an_evidence_check_record(self):
        _, item = self.check_schema()
        for invalid in ({'count': 1, 'items': []}, {'path': '/result/value/n', 'items': []},
                {'path': '/result/value/n', 'predicate': {'op': 'equals', 'value': 3}, 'count': 1}):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, 'PORT_REQUIRED|PORT_EXTRA'):
                    self.validate_record(invalid, item)

    def test_predicate_operations_have_actual_value_shapes_and_no_extra_fields(self):
        valid = {'equals': {'n': [1, True, None]}, 'contains': 'text', 'gte': 3.5, 'lte': 8,
            'length_equals': 2, 'syntax': 'json', 'schema': {'type': 'number'}}
        for operation, value in valid.items():
            with self.subTest(operation=operation):
                _, item = self.check_schema(operation)
                check = {'path': '/result/value/n', 'predicate': {'op': operation, 'value': value}}
                self.validate_record(check, item)
                with self.assertRaisesRegex(ValueError, 'PORT_EXTRA'):
                    self.validate_record({**check, 'predicate': {**check['predicate'], 'passed': True}}, item)
        for operation, invalid in [('contains', 3), ('gte', '3'), ('length_equals', 2.5),
                ('syntax', 'javascript'), ('schema', [])]:
            with self.subTest(operation=operation, invalid=invalid):
                _, item = self.check_schema(operation)
                with self.assertRaisesRegex(ValueError, 'PORT_TYPE|PORT_ENUM'):
                    self.validate_record({'path': '/result/value/n', 'predicate': {'op': operation, 'value': invalid}}, item)

    def test_evidence_criterion_labels_are_optional_and_exact_when_known(self):
        _, item = self.check_schema(criterion_ids=['operator-count'])
        check = {'path': '/result/value/n', 'predicate': {'op': 'equals', 'value': 3}}
        self.validate_record(check, item)
        self.validate_record({**check, 'criterion_id': 'operator-count'}, item)
        with self.assertRaisesRegex(ValueError, 'PORT_ENUM'):
            self.validate_record({**check, 'criterion_id': 'invented'}, item)
        _, empty = self.check_schema(criterion_ids=[])
        self.assertNotIn('criterion_id', empty['properties'])
        with self.assertRaisesRegex(ValueError, 'PORT_EXTRA'):
            self.validate_record({**check, 'criterion_id': 'invented'}, empty)

    def test_generated_record_executes_actual_check_and_cannot_assert_coverage(self):
        state = kernel.create('tool-generation', 'Compute the result', {}, catalog(), criteria=[
            {'id': 'operator-n', 'description': 'Exact operator condition',
                'check': {'path': '/result/value/n', 'predicate': {'op': 'equals', 'value': 3}}}])
        state['artifacts']['result'] = {'id': 'result', 'kind': 'REPORT', 'value': {'n': 3}}
        _, item = self.check_schema(criterion_ids=['operator-n'])
        check = {'path': '/result/value/n', 'predicate': {'op': 'equals', 'value': 3}, 'criterion_id': 'operator-n'}
        self.validate_record(check, item)
        value = ProblemTools().run(state, {'capability': 'evidence.check', 'arguments': {'checks': [check]}})
        self.assertEqual(value['status'], 'PASS'); self.assertEqual(value['criterion_ids'], ['operator-n'])
        check['predicate']['value'] = 2
        value = ProblemTools().run(state, {'capability': 'evidence.check', 'arguments': {'checks': [check]}})
        self.assertEqual(value['status'], 'FAIL'); self.assertEqual(value['criterion_ids'], [])
        self.assertFalse(state['goal_verified']); self.assertEqual(state['source_effect'], 'NONE')

    def test_empty_initial_reads_omit_tool_but_none_preserves_public_port(self):
        self.assertIn('source.read', self.choices(initial_source_reads=None))
        self.assertNotIn('source.read', self.choices(initial_source_reads=[]))
        self.assertIn('source.discover', self.choices(initial_source_reads=[]))

    def test_exact_initial_read_is_required_and_cannot_add_or_change_fields(self):
        arguments = {'path': 'src/view.js', 'start_line': 4, 'end_line': 9, 'offset': 40, 'limit': 200}
        schema = self.choices(initial_source_reads=[arguments])['source.read']
        validate(arguments, schema)
        self.assertEqual(set(schema['required']), set(arguments))
        self.assertFalse(schema['additionalProperties'])
        for key, value in arguments.items():
            self.assertEqual(schema['properties'][key]['enum'], [value])
        for bad in ({'path': 'src/view.js'}, {**arguments, 'offset': 0}, {**arguments, 'refresh': True},
                {**arguments, 'artifact_id': 'different'}, {**arguments, 'path': 'src/other.js'}):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, 'PORT_REQUIRED|PORT_ENUM|PORT_EXTRA'):
                    validate(bad, schema)

    def test_exact_minified_continuation_and_unacquired_path_remain_separate_choices(self):
        continuation = {'path': 'src/min.js', 'start_line': 1, 'end_line': 1, 'offset': 10000, 'limit': 10000}
        fresh = {'path': 'src/unread.js'}
        choices = self.choices(initial_source_reads=[continuation, fresh])['source.read']['oneOf']
        for arguments, selected in zip([continuation, fresh], choices):
            validate(arguments, selected)
        with self.assertRaisesRegex(ValueError, 'PORT_ENUM'):
            validate({**continuation, 'offset': 0}, choices[0])
        with self.assertRaisesRegex(ValueError, 'PORT_EXTRA'):
            validate({**fresh, 'offset': 0}, choices[1])

    def test_owner_read_choice_inputs_are_bounded_and_validated(self):
        for invalid in ({}, [{}], [{'path': '../outside.js'}], [{'path': 'src/view.js', 'invented': 1}],
                [{'path': 'src/view.js', 'limit': 10001}]):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    self.choices(initial_source_reads=invalid)

    def typed_check(self, pointer_path, value_type, operation='equals'):
        args = self.choices(strict_carrier=True, operation_subjects={
            'artifact_value_types': {pointer_path: value_type}, 'criterion_ids': []})['evidence.check']
        item = deepcopy(args['properties']['checks']['items']['oneOf'][0])
        item['properties']['predicate'] = next(row for row in item['properties']['predicate']['oneOf']
            if operation in row['properties']['op']['enum'])
        return item

    def test_numeric_artifact_shape_rejects_object_comparison_without_changing_artifact(self):
        item = self.typed_check('/mean/value/mean', 'number')
        valid = {'path': '/mean/value/mean', 'predicate': {'op': 'equals', 'value': 10}}
        validate(valid, item)
        with self.assertRaisesRegex(ValueError, 'PORT_TYPE'):
            validate({**valid, 'predicate': {'op': 'equals', 'value': {'mean': 10}}}, item)
        with self.assertRaisesRegex(ValueError, 'PORT_ENUM'):
            validate({**valid, 'path': '/mean/value'}, item)
        state = kernel.create('typed-check', 'Compute mean', {}, catalog())
        state['artifacts']['mean'] = {'id': 'mean', 'kind': 'DATA_RESULT', 'value': {'mean': 10}}
        before = deepcopy(state['artifacts'])
        value = ProblemTools().run(state, {'capability': 'evidence.check', 'arguments': {'checks': [valid]}})
        self.assertEqual(value['status'], 'PASS'); self.assertEqual(state['artifacts'], before)

    def test_shapes_narrow_operand_types_without_binding_expected_truth(self):
        samples = [('number', 9.5), ('integer', 9.5), ('string', 'expected'), ('object', {'expected': 9}),
            ('array', []), ('boolean', False), ('null', None)]
        for kind, expected in samples:
            with self.subTest(kind=kind):
                item = self.typed_check('/result/value', kind)
                operand = item['properties']['predicate']['properties']['value']
                self.assertNotIn('enum', operand)
                validate({'path': '/result/value', 'predicate': {'op': 'equals', 'value': expected}}, item)
        numeric = self.typed_check('/result/value', 'number')
        for expected in (-300, 0, 10, 1000000.5):
            validate({'path': '/result/value', 'predicate': {'op': 'equals', 'value': expected}}, numeric)

    def test_shape_inventory_uses_literal_escaped_pointer_identity(self):
        inventory = {'/result~1~0/value/mean': 'number', '/result~1~0/value': 'object'}
        args = self.choices(strict_carrier=True, operation_subjects={'artifact_value_types': inventory})['evidence.check']
        items = args['properties']['checks']['items']['oneOf']
        self.assertEqual([item['properties']['path']['enum'][0] for item in items], list(inventory))
        self.assertEqual(len(items), 2)

    def test_predicates_are_available_only_for_compatible_current_shapes(self):
        expected = {'number': {'equals', 'gte', 'lte', 'schema'}, 'integer': {'equals', 'gte', 'lte', 'schema'},
            'string': {'equals', 'contains', 'length_equals', 'syntax', 'schema'},
            'object': {'equals', 'contains', 'length_equals', 'schema'},
            'array': {'equals', 'contains', 'length_equals', 'schema'},
            'boolean': {'equals', 'schema'}, 'null': {'equals', 'schema'}}
        for kind, operations in expected.items():
            with self.subTest(kind=kind):
                args = self.choices(strict_carrier=True, operation_subjects={
                    'artifact_value_types': {'/result/value': kind}})['evidence.check']
                item = args['properties']['checks']['items']['oneOf'][0]
                actual = {op for row in item['properties']['predicate']['oneOf'] for op in row['properties']['op']['enum']}
                self.assertEqual(actual, operations)

    def test_shape_inventory_is_bounded_metadata_and_empty_inventory_hides_check(self):
        self.assertNotIn('evidence.check', self.choices(strict_carrier=True,
            operation_subjects={'artifact_value_types': {}}))
        for invalid in ([], {'/value': 'function'}, {'/value': []}, {'relative': 'number'}, {'/bad~9': 'number'},
                {'/result/' + str(index): 'number' for index in range(129)}):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    self.choices(strict_carrier=True, operation_subjects={'artifact_value_types': invalid})

    def test_default_and_public_evidence_ports_do_not_require_current_shape_inventory(self):
        unbound = self.choices(strict_carrier=True)['evidence.check']
        self.assertIn('properties', unbound['properties']['checks']['items'])
        default = self.choices(operation_subjects={'artifact_value_types': {'/mean/value/mean': 'number'}})
        public = next(row['input_schema'] for row in catalog() if row['id'] == 'evidence.check')
        self.assertEqual(default['evidence.check'], public)

    def test_initial_directories_are_exact_owner_calls_with_no_free_query(self):
        choices = self.choices(initial_source_directories=[{'path': '', 'offset': 0},
            {'path': 'src', 'offset': 80}])['source.discover']['oneOf']
        validate({'path': '', 'offset': 0}, choices[0])
        validate({'path': 'src', 'offset': 80}, choices[1])
        for bad in ({'path': 'src/view.js', 'offset': 80}, {'path': 'src', 'offset': 0},
                {'path': 'src', 'offset': 80, 'q': 'edit all files'}):
            with self.assertRaisesRegex(ValueError, 'PORT_ENUM|PORT_EXTRA'):
                validate(bad, choices[1])

    def test_empty_directories_hide_discovery_and_none_preserves_registered_port(self):
        self.assertNotIn('source.discover', self.choices(initial_source_directories=[]))
        public = next(row['input_schema'] for row in catalog() if row['id'] == 'source.discover')
        self.assertEqual(self.choices(initial_source_directories=None)['source.discover'], public)
        self.assertIn('source.read', self.choices(initial_source_directories=[]))

    def test_exact_initial_argument_duplicates_do_not_make_ambiguous_oneof(self):
        for field, identifier, arguments in [('initial_source_directories', 'source.discover', {'path': ''}),
                ('initial_source_reads', 'source.read', {'path': 'src/view.js'})]:
            with self.subTest(identifier=identifier):
                schema = self.choices(**{field: [arguments, deepcopy(arguments)]})[identifier]
                self.assertNotIn('oneOf', schema)
                validate(arguments, schema)

    def test_initial_directory_choice_validation_preserves_source_namespace(self):
        for invalid in ({}, [{'path': '../outside'}], [{'path': 'C:/outside'}], [{'path': 'src', 'offset': -1}],
                [{'path': 'src', 'unknown': True}]):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    self.choices(initial_source_directories=invalid)

    def data_verification_schema(self, artifact='mean', obligations=None, inventory=None, strict=True):
        return self.choices(strict_carrier=strict, allowed_ids=['goal.revise'], operation_subjects={
            'data_verification_focus': {'artifact_id': artifact, 'obligation_ids': obligations or ['proof:mean']},
            'artifact_value_types': inventory if inventory is not None else {
                '/mean': 'object', '/mean/value': 'object', '/mean/value/mean': 'number', '/other/value': 'string'}})['goal.revise']

    def test_data_verification_design_is_only_focused_evidence_with_mandatory_check_and_reason(self):
        schema = self.data_verification_schema(obligations=['proof:mean', 'proof:range'])
        self.assertIn('reason', schema['required'])
        row = schema['properties']['obligations']['items']['oneOf'][0]
        self.assertEqual(set(row['required']), {'id', 'kind', 'description', 'artifact_id', 'check'})
        self.assertEqual(set(row['properties']), set(row['required']))
        self.assertFalse(row['additionalProperties'])
        self.assertEqual(row['properties']['id']['enum'], ['proof:mean', 'proof:range'])
        self.assertEqual(row['properties']['artifact_id']['enum'], ['mean'])
        self.assertEqual(row['properties']['kind']['enum'], ['EVIDENCE'])
        checks = row['properties']['check']['oneOf']
        self.assertEqual([check['properties']['path']['enum'][0] for check in checks],
            ['/mean', '/mean/value', '/mean/value/mean'])
        self.assertTrue(all('criterion_id' not in check['properties'] for check in checks))

    def test_data_verification_design_rejects_cross_subject_and_cross_type_check(self):
        schema = self.data_verification_schema(); row = deepcopy(schema['properties']['obligations']['items']['oneOf'][0])
        check = next(item for item in row['properties']['check']['oneOf']
            if item['properties']['path']['enum'] == ['/mean/value/mean'])
        check = deepcopy(check)
        check['properties']['predicate'] = next(item for item in check['properties']['predicate']['oneOf']
            if item['properties']['op']['enum'] == ['equals'])
        row['properties']['check'] = check
        value = {'id': 'proof:mean', 'kind': 'EVIDENCE', 'description': 'Verify the exact requested arithmetic result',
            'artifact_id': 'mean', 'check': {'path': '/mean/value/mean', 'predicate': {'op': 'equals', 'value': 10}}}
        validate(value, row)
        for field, replacement in [('id', 'invented'), ('kind', 'IMPLEMENTATION'), ('artifact_id', 'other')]:
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, 'PORT_ENUM'):
                    validate({**value, field: replacement}, row)
        with self.assertRaisesRegex(ValueError, 'PORT_REQUIRED'):
            validate({key: item for key, item in value.items() if key != 'check'}, row)
        with self.assertRaisesRegex(ValueError, 'PORT_TYPE'):
            validate({**value, 'check': {'path': '/mean/value/mean',
                'predicate': {'op': 'equals', 'value': {'mean': 10}}}}, row)
        with self.assertRaisesRegex(ValueError, 'PORT_EXTRA'):
            validate({**value, 'status': 'PASS'}, row)

    def test_data_designer_keeps_escaped_subject_and_does_not_bind_expected_value(self):
        schema = self.data_verification_schema(artifact='report/~', inventory={
            '/report~1~0/value/n': 'number', '/report/value/n': 'number'})
        row = schema['properties']['obligations']['items']['oneOf'][0]
        self.assertEqual(row['properties']['artifact_id']['enum'], ['report/~'])
        check = row['properties']['check']['oneOf'][0]
        self.assertEqual(check['properties']['path']['enum'], ['/report~1~0/value/n'])
        equals = next(item for item in check['properties']['predicate']['oneOf']
            if item['properties']['op']['enum'] == ['equals'])
        self.assertEqual(equals['properties']['value'], {'type': 'number'})

    def test_data_designer_requires_matching_current_shape_and_valid_existing_ids(self):
        for focus, inventory in [({'artifact_id': 'mean', 'obligation_ids': []}, {'/mean': 'object'}),
                ({'artifact_id': 'mean', 'obligation_ids': ['one', 'one']}, {'/mean': 'object'}),
                ({'artifact_id': 'mean', 'obligation_ids': ['one']}, {'/other': 'object'}),
                ({'artifact_id': 'mean', 'obligation_ids': ['one'], 'status': 'PASS'}, {'/mean': 'object'})]:
            with self.subTest(focus=focus):
                with self.assertRaises(ValueError):
                    self.choices(strict_carrier=True, allowed_ids=['goal.revise'], operation_subjects={
                        'data_verification_focus': focus, 'artifact_value_types': inventory})

    def test_data_focus_does_not_change_default_or_public_revise_contract(self):
        focused = self.data_verification_schema(strict=False)
        unbound = self.choices(allowed_ids=['goal.revise'])['goal.revise']
        self.assertEqual(focused, unbound)

    def test_registered_gated_capability_discovery_states_current_plan_prerequisite_first(self):
        for identifier in ('source.snapshot', 'source.edit', 'source.worker', 'artifact.propose', 'problem.finish', 'goal.revise'):
            with self.subTest(identifier=identifier):
                state = kernel.create('discover-preconditions', 'A user defined goal', {}, catalog())
                state['acceptance_policy'] = agenda.POLICY
                before = deepcopy(state)
                value = ProblemTools().run(state, {'capability': 'capability.discover', 'arguments': {'id': identifier}})
                self.assertEqual(value['status'], 'FOUND')
                self.assertEqual(value['capabilities'][0]['id'], identifier)
                self.assertEqual(value['current_admission'], 'PLAN_REQUIRED')
                self.assertTrue(value['planning_required']); self.assertEqual(value['next'], 'goal.plan')
                self.assertEqual(value['prerequisite']['generation_interface'], 'DATA.interfaces["goal.plan"]')
                self.assertLess(list(value).index('prerequisite'), list(value).index('capabilities'))
                self.assertLess(list(value).index('next'), list(value).index('capabilities'))
                self.assertEqual(value['authority_effect'], 'NONE'); self.assertEqual(state, before)

    def test_discovery_basis_changes_only_when_owner_catalog_or_agenda_basis_changes(self):
        state = kernel.create('discover-basis', 'A user defined goal', {}, catalog())
        state['acceptance_policy'] = agenda.POLICY
        operation = {'capability': 'capability.discover', 'arguments': {'id': 'source.worker'}}
        first = ProblemTools().run(state, operation)
        self.assertEqual(first['requested_id'], 'source.worker')
        self.assertEqual(first['discovery_basis'], digest({'catalog_digest': state['catalog_digest'], 'goal_agenda': None}))
        state['step'] += 1; state['model_calls'] += 1
        self.assertEqual(ProblemTools().run(state, operation)['discovery_basis'], first['discovery_basis'])
        agenda.plan(state, {'obligations': [
            {'id': 'build', 'kind': 'IMPLEMENTATION', 'artifact_id': 'result', 'description': 'Produce requested data'},
            {'id': 'proof', 'kind': 'EVIDENCE', 'artifact_id': 'result', 'description': 'Observe actual result'}]})
        after = ProblemTools().run(state, operation)
        self.assertNotEqual(after['discovery_basis'], first['discovery_basis'])
        self.assertNotIn('current_admission', after)
        state['catalog_digest'] = 'changed-registered-owner-catalog'
        self.assertNotEqual(ProblemTools().run(state, operation)['discovery_basis'], after['discovery_basis'])

    def test_legacy_and_ungated_discovery_do_not_claim_execution_admission(self):
        state = kernel.create('legacy-discover', 'A user defined goal', {}, catalog())
        for arguments in ({}, {'id': ''}, {'id': 'source.worker'}, {'id': 'unknown'}):
            value = ProblemTools().run(state, {'capability': 'capability.discover', 'arguments': arguments})
            self.assertNotIn('current_admission', value)
            self.assertEqual(value['next'], 'REUSE_OR_PURE_COMPOSITION_OR_CONSTRUCTION_SUBPROBLEM')
            self.assertEqual(value['authority_effect'], 'NONE')
        state['acceptance_policy'] = agenda.POLICY
        value = ProblemTools().run(state, {'capability': 'capability.discover', 'arguments': {'id': 'source.read'}})
        self.assertNotIn('current_admission', value)

    def test_strict_discovery_omits_already_observed_ids_but_preserves_default_port(self):
        subjects = {'discovered_capability_ids': ['', 'source.worker']}
        schema = self.choices(strict_carrier=True, operation_subjects=subjects)['capability.discover']
        self.assertNotIn('', schema['properties']['id']['enum'])
        self.assertNotIn('source.worker', schema['properties']['id']['enum'])
        self.assertEqual(schema['required'], ['id'])
        with self.assertRaisesRegex(ValueError, 'PORT_REQUIRED'):
            validate({}, schema)
        for repeated in ('', 'source.worker'):
            with self.assertRaisesRegex(ValueError, 'PORT_ENUM'):
                validate({'id': repeated}, schema)
        validate({'id': 'goal.plan'}, schema)
        default = self.choices(operation_subjects=subjects)['capability.discover']
        public = next(row['input_schema'] for row in catalog() if row['id'] == 'capability.discover')
        self.assertEqual(default, public)

    def test_all_discoveries_observed_hide_capability_until_owner_projection_changes(self):
        recipe = 'composed:' + '1' * 32
        observed = ['', recipe, *[row['id'] for row in catalog()]]
        self.assertNotIn('capability.discover', self.choices(strict_carrier=True, composed_ids=[recipe],
            operation_subjects={'discovered_capability_ids': observed}))
        fresh = self.choices(strict_carrier=True, composed_ids=[recipe], operation_subjects={'discovered_capability_ids': []})
        self.assertIn('capability.discover', fresh)


if __name__ == '__main__':
    unittest.main()
