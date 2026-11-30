"""Exact complete format rejection is known; uncertain HTTP stays uncertain."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from lion_studio.local_model_invocations import LocalModelInvocations
from lion_studio.runtime_bridge import RuntimeBridge
from lion_studio.workspace_db import connect_workspace
import test_local_model_invocations_r16_9_2 as invocation_fixtures


ERROR = {'error': {'code': 500,
    'message': 'The model produced output that does not match the expected peg-native format', 'type': 'server_error'}}
RAW = json.dumps(ERROR, separators=(',', ':')).encode()


class OutputFormatRejectionTests(unittest.TestCase):
    def fixture(self):
        fixture = invocation_fixtures.LocalModelInvocationTests('runTest'); fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.http_status = 500; fixture.response = RAW
        return fixture

    def test_exact_observed_provider_error_is_invalid_final_without_attesting_inference(self):
        fixture = self.fixture()
        self.assertEqual(len(RAW), 133)
        self.assertEqual(sha256(RAW).hexdigest(), 'd612e193c190b3ad58da6b1de44bf9d4511dfab9834b55cdf63eddcb1bffb1f2')
        result = fixture.bridge.invoke_model(fixture.arguments())
        self.assertEqual(result['status'], 'INVALID_FINAL')
        self.assertEqual(result['reason'], 'RUNTIME_MODEL_OUTPUT_FORMAT_REJECTED')
        self.assertEqual(result['provider_reason'], 'OUTPUT_FORMAT_REJECTED')
        self.assertEqual(result['answer'], ''); self.assertFalse(result['model_inference_observed'])
        self.assertEqual(result['execution_effect'], 'NONE'); self.assertEqual(result['authority_effect'], 'NONE')
        self.assertFalse(result['automatic_retry'])
        receipt = result['runtime_model_receipt']
        self.assertFalse(receipt['model_inference_observed'])
        self.assertEqual(receipt['provider_error_class'], 'OUTPUT_FORMAT_REJECTED')
        self.assertEqual(receipt['response_bytes_sha256'], sha256(RAW).hexdigest())
        self.assertEqual(result['local_invocation']['response_bytes_count'], len(RAW))
        with connect_workspace(fixture.workspace) as db:
            row = db.execute('SELECT response_bytes,response_public_bytes FROM runtime_local_model_invocations').fetchone()
        self.assertEqual(tuple(row), (RAW, RAW))
        self.assertEqual(len(fixture.generations()), 1)

    def test_same_identity_and_readback_return_known_error_without_any_new_dispatch(self):
        fixture = self.fixture(); result = fixture.bridge.invoke_model(fixture.arguments()); count = len(fixture.requests)
        self.assertEqual(fixture.bridge.invoke_model(fixture.arguments()), result)
        self.assertEqual(fixture.bridge.model_readback(fixture.selected()), result)
        self.assertEqual(RuntimeBridge(fixture.workspace).model_readback(fixture.selected()), result)
        self.assertEqual(len(fixture.requests), count); self.assertEqual(len(fixture.generations()), 1)
        self.assertEqual(result['local_invocation']['inference_attempt_count'], 1)

    def test_different_logical_identity_can_make_one_new_call_without_replaying_old_one(self):
        fixture = self.fixture()
        one = fixture.bridge.invoke_model(fixture.arguments('logical-one'))
        two = fixture.bridge.invoke_model(fixture.arguments('logical-two'))
        self.assertEqual([one['status'], two['status']], ['INVALID_FINAL', 'INVALID_FINAL'])
        self.assertEqual(len(fixture.generations()), 2)

    def test_unrecognized_complete_500_stays_unknown_and_does_not_echo_private_error_text(self):
        fixture = self.fixture()
        fixture.response = {'error': {'code': 500, 'message': 'PRIVATE_REASONING upstream failure', 'type': 'server_error'}}
        result = fixture.bridge.invoke_model(fixture.arguments())
        self.assertEqual(result['status'], 'OUTCOME_UNKNOWN'); self.assertFalse(result['model_inference_observed'])
        self.assertNotIn('PRIVATE_REASONING', json.dumps(result))
        count = len(fixture.requests)
        self.assertEqual(fixture.bridge.invoke_model(fixture.arguments()), result)
        self.assertEqual(fixture.bridge.model_readback(fixture.selected()), result)
        self.assertEqual(len(fixture.requests), count); self.assertEqual(len(fixture.generations()), 1)

    def test_partial_recognized_error_stays_unknown_and_readback_never_dispatches(self):
        fixture = self.fixture(); journal = LocalModelInvocations(fixture.workspace)
        journal.admit(fixture.selected(), fixture.arguments(), {'receipt': {}, 'timeout_seconds': 1})
        journal.observe(fixture.selected(), RAW, 500, ERROR, complete=False, parsed=True)
        result = fixture.bridge.model_readback(fixture.selected())
        self.assertEqual(result['status'], 'OUTCOME_UNKNOWN'); self.assertFalse(result['model_inference_observed'])
        self.assertEqual(fixture.requests, [])
        self.assertEqual(fixture.bridge.model_readback(fixture.selected()), result)
        self.assertEqual(fixture.requests, [])

    def test_ambiguous_json_or_other_error_shape_is_not_relabelled_as_known_format_rejection(self):
        fixture = self.fixture()
        variants = [RAW[:-2] + b',"type":"different"}}',
            {'error': {**ERROR['error'], 'code': 503}}, {'error': {**ERROR['error'], 'type': 'other'}},
            {'error': ERROR['error'], 'choices': []}, None, []]
        for index, response in enumerate(variants):
            with self.subTest(index=index):
                fixture.response = response
                result = fixture.bridge.invoke_model(fixture.arguments('other-' + str(index)))
                self.assertEqual(result['status'], 'OUTCOME_UNKNOWN')
                self.assertNotIn('provider_reason', result)
                self.assertFalse(result['model_inference_observed'])


if __name__ == '__main__':
    unittest.main()
