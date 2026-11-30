"""Real preparation owners: pure refusal, exact read-only channels and no proof."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_worker as worker, problem_worker_handoff as handoff
from lion_studio import problem_spans as spans
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_semantics import build
from lion_studio.store import ConflictError
import test_problem_worker_context_scope_r16_9_50 as scope


class WorkerHandoffRegressionTests(unittest.TestCase):
    def fixture(self, characters=100, bulky_refs=False):
        helper = scope.WorkerContextScopeTests('runTest')
        self.addCleanup(helper.doCleanups)
        h, service, models, state = helper.service()
        texts = {'a.js': '/*\n' + ('x' * 80 + '\n') * (characters // 80) + '*/\nexport const value = 1;\n',
                 'b.css': '.reference { color: #123456; }\n'}
        if bulky_refs:
            texts.update({'ref' + str(i) + '.json': json.dumps({'literal': 'x' * 9000}) for i in range(6)})
        for name, text in texts.items():
            (h.root / name).write_bytes(text.encode())
        agenda.plan(state, {'obligations': [
            {'id': 'work', 'kind': 'IMPLEMENTATION', 'artifact_id': 'implementation',
             'paths': ['a.js'], 'depends_on': ['reference'], 'description': 'Adapt the script.'},
            {'id': 'reference', 'kind': 'SOURCE', 'target': 'b.css',
             'description': 'Read the reference without editing it.'}]})
        service.tools.run(state, {'capability': 'goal.inspect', 'arguments': {
            'plan_digest': state['goal_agenda']['plan_digest'], 'verdict': 'ACCEPT',
            'assessment': 'Controlled plan assessment; not a worker or behavior result.'}})
        for name in texts:
            operation = {'capability': 'source.read', 'arguments': {'path': name, 'limit': 10000}}
            kernel.observe(state, operation, service.tools.run(state, operation),
                           observer='deterministic:source.read')
        state['semantic_cloud'] = build(state)
        return h, service, models, state, texts

    @staticmethod
    def operation(provider='LOCAL', fallback=None):
        args = {'artifact_id': 'implementation', 'obligation_id': 'work', 'provider': provider,
                'sources': [{'path': 'a.js', 'selection': 'CURRENT_FILE'}],
                'task': 'Adapt only the declared script using the literal reference.', 'completion': 'CONTINUE'}
        if fallback:
            args['provider_fallbacks'] = [fallback]
        return {'capability': 'source.worker', 'role': 'Worker', 'arguments': args}

    def test_real_saas_size_refusal_commits_its_observation_before_local_preparation(self):
        h, service, models, state, texts = self.fixture(9000)
        state['pending'] = self.operation('SAAS', 'LOCAL')
        state['semantic_cloud'] = build(state)
        call = service._prepare_call(state)
        self.assertNotIn('admission_failure', call)
        self.assertEqual(call['provider'], 'LOCAL')
        first = call['provider_routing']['preflights'][0]
        self.assertEqual(first['failure']['status'], 'INPUT_BUDGET')
        self.assertEqual(first['inference_count'], 0)
        self.assertEqual(prompt_data(call['prompt'])['files'][0]['content'], texts['a.js'])
        service._current(state)
        self.assertEqual(models.calls, [])
        self.assertEqual(state['source_effect'], 'NONE')
        self.assertEqual(h.owner.source.read('a.js')['text'], texts['a.js'])

    def test_both_real_size_refusals_remain_known_instead_of_semantic_unknown(self):
        _, service, models, state, _ = self.fixture(9000, bulky_refs=True)
        state['pending'] = self.operation('LOCAL', 'SAAS')
        state['pending']['arguments']['context_refs'] = [
            '/observations/' + row['id'] + '/result/content' for row in state['observations']
            if row['result'].get('path', '').startswith('ref')]
        state['semantic_cloud'] = build(state)
        call = service._prepare_call(state)
        self.assertEqual(call['admission_failure']['status'], 'INPUT_BUDGET')
        self.assertEqual([r['provider'] for r in call['provider_routing']['preflights']], ['LOCAL', 'SAAS'])
        self.assertTrue(all(r['failure']['status'] == 'INPUT_BUDGET'
                            for r in call['provider_routing']['preflights']))
        self.assertEqual(models.calls, [])
        self.assertNotEqual(state['state'], 'OUTCOME_UNKNOWN')
        # As in advance(), commit the final known refusal before the next action.
        service._save(state)
        service._current(state)

    def test_external_context_drift_is_rejected_before_capture_or_save(self):
        _, service, models, state, _ = self.fixture()
        state['pending'] = self.operation()
        state['semantic_cloud'] = build(state)
        kernel.observe(state, {'capability': 'cognitive_input_admission', 'arguments': {
            'purpose': 'REASON', 'provider': 'LOCAL'}}, {'status': 'INPUT_BUDGET',
            'input_characters': 61000}, observer='deterministic:preflight')
        self.assertNotEqual(state['semantic_cloud'], build(state))
        with patch.object(worker, 'capture', wraps=worker.capture) as capture, \
                patch.object(service, '_save', wraps=service._save) as save:
            with self.assertRaisesRegex(ConflictError, 'PROBLEM_SEMANTIC_CONTEXT_CHANGED'):
                service._prepare_call(state)
        capture.assert_not_called()
        save.assert_not_called()
        self.assertEqual(models.calls, [])

    def test_unknown_timeout_or_unavailability_never_select_an_alternative_or_commit(self):
        for status in ('OUTCOME_UNKNOWN', 'TIMEOUT', 'CANONICAL_CONNECTION_BLOCKED'):
            with self.subTest(status=status):
                _, service, models, state, _ = self.fixture()
                state['pending'] = self.operation('LOCAL', 'SAAS')
                state['semantic_cloud'] = build(state)
                refusal = {'provider': 'LOCAL', 'admission_failure': {'status': status}}
                with patch.object(service, '_new_call', return_value=refusal) as prepare, \
                        patch.object(service, '_save', wraps=service._save) as save:
                    call = service._prepare_call(state)
                self.assertEqual(prepare.call_count, 1)
                save.assert_not_called()
                self.assertNotIn('provider_routing', call)
                self.assertEqual(models.calls, [])

    def test_receipt_is_literal_and_content_subpointer_is_only_an_explicit_option(self):
        h, _, _, state, texts = self.fixture()
        receipt = next(r for r in state['observations'] if r['result'].get('path') == 'b.css')
        ref = '/observations/' + receipt['id'] + '/result'
        op = self.operation()
        op['arguments']['context_refs'] = [ref]
        binding = worker.capture(state, op, h.owner.source)
        data = worker.task_data(state, op, binding)
        self.assertEqual(data['refs'][ref], receipt['result'])
        choice = data['input_channels']['readonly_source_inputs'][0]
        self.assertEqual(choice['content_ref'], ref + '/content')
        self.assertEqual(choice['source_characters'], len(texts['b.css']))
        report = worker.input_budget_report(data, binding=binding)
        self.assertEqual(report['readonly_source_options'][0]['content_ref'], ref + '/content')
        self.assertEqual(data['refs'][ref], receipt['result'])
        self.assertEqual([r['path'] for r in binding['files']], ['a.js'])
        op['arguments']['context_refs'] = [ref + '/content']
        narrow_binding = worker.capture(state, op, h.owner.source)
        narrow_data = worker.task_data(state, op, narrow_binding)
        self.assertEqual(narrow_data['refs'][ref + '/content'], texts['b.css'])
        manifest = handoff.manifest(state, state['goal_agenda']['obligations'][0], narrow_binding)
        self.assertEqual([r['path'] for r in manifest['editable_sources']], ['a.js'])
        self.assertTrue(manifest['readonly_source_windows'][0]['read_only'])
        self.assertIn('NOT_COMPLETENESS_OR_BEHAVIOR_PROOF', manifest['qualification'])
        with self.assertRaises(ValueError):
            spans.resolve_literal({'edits': [{'file': 1, 'match': '.reference', 'replacement': '.other'}],
                                   'needs': []}, narrow_binding['files'])

    def test_arbitrary_content_field_is_not_a_source_navigation_option(self):
        _, _, _, state, _ = self.fixture()
        refs = {'/input_context/object': {'content': 'untrusted code'}}
        self.assertEqual(handoff.input_channels({}, refs)['readonly_source_inputs'], [])

    def test_readonly_companion_in_sources_remains_a_scope_refusal(self):
        h, _, _, state, _ = self.fixture()
        op = self.operation()
        op['arguments']['sources'].append({'path': 'b.css', 'selection': 'CURRENT_FILE'})
        with self.assertRaisesRegex(ValueError, 'PROBLEM_WORKER_WORK_SCOPE'):
            worker.capture(state, op, h.owner.source)


if __name__ == '__main__':
    unittest.main()
