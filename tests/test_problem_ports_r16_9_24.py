"""Real LOCAL HTTP/receipt grammar and exact existing SaaS envelope owners.

Provider output in this suite is controlled; it does not attest live inference.
"""
import json
import unittest
import test_local_model_invocations_r16_9_2 as invocation_fixtures
import test_problem_loop_r16_9_24 as loop_fixtures
from lion_studio.problem_tools import action_response_schema
from lion_studio.problem_solving import saas_preflight
from lion_studio.cognitive_prompt import prompt_data


class ProblemPortsTests(unittest.TestCase):
    def test_actual_local_http_uses_registered_response_grammar_and_measures_same_template(self):
        fixture = invocation_fixtures.LocalModelInvocationTests(); fixture.setUp(); self.addCleanup(fixture.doCleanups)
        fixture.context_tokens = 8192
        answer = loop_fixtures.brief('text.transform', {'text': 'żółw-Lion2026', 'operation': 'upper'})
        fixture.response['choices'] = [{'message': {'content': json.dumps(answer)}, 'finish_reason': 'stop'}]
        args = {**fixture.arguments('tiger-grammar'), 'instruction_profile': 'TIGER_NEXT_ACTION_V1'}
        result = fixture.bridge.invoke_model(args)
        self.assertEqual(result['status'], 'COMPLETED')
        sent = fixture.generations()[0][2]
        measured = next(data for method, path, data in fixture.requests if path == '/apply-template')
        self.assertEqual(sent['response_format'], measured['response_format'])
        grammar = sent['response_format']['json_schema']['schema']
        choices = grammar['properties']['operation']['oneOf']
        self.assertTrue(any(c['properties']['capability'].get('enum') == ['source.edit'] for c in choices))
        self.assertTrue(any(c['properties']['capability'].get('enum') == ['cognition.delegate'] for c in choices))
        self.assertEqual(grammar, action_response_schema())
        self.assertFalse(any('pattern' in c['properties']['capability'] for c in choices))
        selected = 'composed:' + 'a'*32
        dynamic = action_response_schema([selected, 'composed:not-a-recipe'])
        self.assertEqual(dynamic['properties']['operation']['oneOf'][-1]['properties']['capability']['enum'], [selected])
        self.assertTrue(result['local_invocation']['response_complete'])
        count = len(fixture.requests)
        fixture.bridge.model_readback(fixture.selected('tiger-grammar'))
        self.assertEqual(len(fixture.requests), count)

    def test_saas_coordinator_fits_actual_hub_envelope_without_context_acknowledgement_turns(self):
        fixture = loop_fixtures.ProblemLoopTests(); fixture.setUp(); self.addCleanup(fixture.doCleanups)
        service = fixture.service([])
        run = service.prepare({'id': 'saas-size', 'description': 'Oblicz średnią z danych wejściowych.',
            'coordinator': 'SAAS', 'context': {'numbers': [2, 5, 20]}})['run']
        run = service.start({'id': run['id'], 'expected_digest': run['digest']})['run']
        call = service._prepare_call(run)
        self.assertNotIn('admission_failure', call)
        self.assertEqual(call['transport_preflight'], saas_preflight(run, call))
        self.assertLessEqual(call['transport_preflight']['characters'], 7000)
        data = prompt_data(call['prompt'])
        self.assertEqual(data['goal'], run['goal'])
        self.assertEqual(data['input_context']['operator_context'], {'numbers': [2, 5, 20]})
        self.assertIn('LPCL_VERSION=1.2', call['prompt'])
        self.assertEqual(len(run['calls']), 1)
        self.assertEqual(fixture.models.calls, [])

    def test_provider_locations_do_not_fix_reasoning_roles(self):
        fixture = loop_fixtures.ProblemLoopTests(); fixture.setUp(); self.addCleanup(fixture.doCleanups)
        service = fixture.service([
            loop_fixtures.brief('cognition.delegate', {'provider': 'SAAS', 'role': 'Badacz kontrhipotezy', 'task': 'Critique the premise'}),
            loop_fixtures.brief('cognition.delegate', {'provider': 'LOCAL', 'role': 'Recenzent niepewności', 'task': 'Identify what remains unknown'}),
            loop_fixtures.brief('artifact.propose', {'id': 'analysis', 'kind': 'REPORT', 'value': {'conclusion': 'bounded proposal'}}),
            loop_fixtures.brief('problem.finish', {'artifact_id': 'analysis', 'summary': 'Compared cognitive proposals'})])
        run = fixture.execute(service)
        delegated = [c for c in fixture.models.calls if c['purpose'] == 'DELEGATE']
        self.assertEqual([c['provider'] for c in delegated], ['SAAS', 'LOCAL'])
        self.assertEqual(run['state'], 'RESULT_READY'); self.assertFalse(run['goal_verified'])
        self.assertTrue(all(o['epistemic_class'] == 'INFER' for o in run['observations'] if o['result']['status'] == 'MODEL_PROPOSAL'))
        self.assertEqual(run['progress']['driver']['state'], 'COMPLETE')


if __name__ == '__main__': unittest.main()
