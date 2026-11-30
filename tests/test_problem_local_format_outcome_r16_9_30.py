"""Actual problem/routing/runtime completion distinguishes known error from uncertainty."""
from copy import deepcopy
import json
import unittest

import test_problem_loop_r16_9_24 as loop_fixtures
import test_local_model_invocations_r16_9_2 as http_fixtures
from lion_studio.control_plane import ControlPlane
from lion_studio.problem_solving import ProblemSolving
from lion_studio.routing_broker import RoutingBroker
from lion_studio.runtime_bridge import RuntimeBridge


ERROR = {'error': {'code': 500,
    'message': 'The model produced output that does not match the expected peg-native format', 'type': 'server_error'}}


class ProblemLocalFormatOutcomeTests(unittest.TestCase):
    def fixture(self, error=None, tamper=None):
        local = http_fixtures.LocalModelInvocationTests('runTest'); local.setUp(); self.addCleanup(local.doCleanups)
        owner_fixture = loop_fixtures.ProblemLoopTests('runTest'); owner_fixture.setUp(); self.addCleanup(owner_fixture.doCleanups)
        local.context_tokens = 8192; local.input_tokens = 1000
        local.http_status = 500; local.response = ERROR if error is None else error
        bridge = RuntimeBridge(owner_fixture.workspace); bridge.configure({'local_model_url': local.url})
        router = RoutingBroker(owner_fixture.workspace); router._runtime_owner = bridge
        control = ControlPlane(owner_fixture.workspace, routing=router)
        def invoke(operation, arguments):
            value = control.dispatch(operation, arguments)
            if tamper and operation == 'runtime.model.invoke':tamper(value['result'])
            return value
        owner_fixture.owner.invoke = invoke
        service = ProblemSolving(owner_fixture.owner, background=False)
        state = service.prepare({'id': 'known-format-mission', 'description': 'Compute and retain the mean of 2 and 4',
            'coordinator': 'LOCAL', 'review_provider': 'LOCAL', 'publish_sources': False,
            'budget': {'max_steps': 12}})['run']
        service.start({'id': state['id'], 'expected_digest': state['digest']})
        return local, owner_fixture, service, state['id']

    def first_result(self, service, identifier):
        for _ in range(8):
            state = service.advance(identifier)['run']
            if state['calls'] and state['calls'][0].get('status') not in {'ADMISSION_PENDING', 'IN_PROGRESS'}:
                return state
        self.fail('The exact first call did not settle')

    def test_complete_known_error_keeps_exact_identity_and_new_logical_call_uses_original_budget(self):
        local, owner_fixture, service, identifier = self.fixture()
        state = self.first_result(service, identifier)
        self.assertEqual(state['state'], 'REASONING')
        self.assertEqual(state['model_calls'], 1); self.assertIsNone(state['active_call'])
        self.assertEqual(state['calls'][0]['status'], 'INVALID_FINAL')
        call = deepcopy(owner_fixture.owner.registry.get(state['calls'][0]['archive_ref'])['artifact']['payload'])
        value = call['result']; identity = value['local_invocation']
        self.assertEqual(identity['invocation_id'], call['id'])
        self.assertEqual(identity['invocation_context_digest'], call['context_digest'])
        self.assertEqual(identity['runtime_binding_digest'], state['local_runtime_binding']['binding_digest'])
        self.assertTrue(identity['response_complete']); self.assertEqual(identity['http_status'], 500)
        self.assertFalse(value['runtime_model_receipt']['model_inference_observed'])
        self.assertEqual(value['provider_reason'], 'OUTPUT_FORMAT_REJECTED')
        self.assertEqual(value['runtime_model_receipt']['response_bytes_sha256'], identity['response_bytes_sha256'])
        count = len(local.requests)
        self.assertEqual(service.models.read(state, call), value)
        self.assertEqual(service.models.read(state, call), value)
        self.assertEqual(len(local.requests), count)
        budget = deepcopy(state['budget'])
        local.http_status = 200
        local.response = {'model': 'fixture-model', 'choices': [{'message': {'content': json.dumps(loop_fixtures.brief(
            'goal.plan', {'source': None, 'data': [{'artifact_id': 'answer',
                'work': [{'description': 'Compute the exact requested arithmetic result'}],
                'evidence': [{'description': 'Compare the retained result with actual arithmetic'}]}]}))}, 'finish_reason': 'stop'}]}
        for _ in range(8):
            state = service.advance(identifier)['run']
            if len(state['calls']) == 2 and state['calls'][-1].get('status') == 'COMPLETED':break
        self.assertEqual(state['calls'][-1]['status'], 'COMPLETED')
        self.assertNotEqual(state['calls'][-1]['id'], call['id'])
        self.assertEqual(state['budget'], budget); self.assertEqual(state['model_calls'], 2)
        self.assertEqual(len(local.generations()), 2)
        self.assertEqual(owner_fixture.owner.registry.get(state['calls'][0]['archive_ref'])['artifact']['payload']['result'], value)
        self.assertEqual(state['source_effect'], 'NONE'); self.assertFalse(state['goal_verified'])

    def test_unknown_500_remains_exact_readback_only_without_a_new_logical_generation(self):
        local, _, service, identifier = self.fixture(error={'error': {'code': 500, 'message': 'Other server failure', 'type': 'server_error'}})
        state = self.first_result(service, identifier)
        self.assertEqual(state['state'], 'OUTCOME_UNKNOWN'); self.assertEqual(len(local.generations()), 1)
        count = len(local.requests)
        for _ in range(3):state = service.advance(identifier)['run']
        self.assertEqual(state['state'], 'OUTCOME_UNKNOWN'); self.assertEqual(state['model_calls'], 1)
        self.assertEqual(len(local.requests), count); self.assertEqual(len(local.generations()), 1)

    def test_known_error_cannot_bypass_identity_completeness_or_matching_response_hash(self):
        def no_identity(value):value.pop('local_invocation')
        def incomplete(value):value['local_invocation']['response_complete'] = False
        def wrong_context(value):value['local_invocation']['invocation_context_digest'] = 'f' * 64
        def wrong_response(value):value['runtime_model_receipt']['response_bytes_sha256'] = 'f' * 64
        def unknown_error(value):value['runtime_model_receipt']['provider_error_class'] = 'UNRECOGNIZED_ERROR'
        for tamper in (no_identity, incomplete, wrong_context, wrong_response, unknown_error):
            with self.subTest(tamper=tamper.__name__):
                local, _, service, identifier = self.fixture(tamper=tamper)
                state = self.first_result(service, identifier)
                self.assertEqual(state['state'], 'OUTCOME_UNKNOWN')
                self.assertEqual(state['calls'][0]['last_observation']['reason'], 'PROBLEM_LOCAL_EXACT_RECEIPT_REQUIRED')
                self.assertEqual(len(local.generations()), 1)


if __name__ == '__main__':
    unittest.main()
