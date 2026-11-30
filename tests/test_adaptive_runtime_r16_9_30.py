"""Adaptive effort measures before one durable inference; no real provider."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.runtime_bridge import RuntimeBridge, _json


class AdaptiveRuntimeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.bridge = RuntimeBridge(Path(temporary.name) / 'workspace')
        self.bridge.configure({'local_model_url': 'http://127.0.0.1:18999'})
        self.binding = self.bridge.binding()['binding_digest']
        self.calls = []; self.inputs = {'medium': 6800, 'low': 3000}; self.owner = 'llamacpp'

    def arguments(self, identifier='adaptive-fixture', effort='adaptive', profile='TIGER_REVIEW_V1', requested=3072):
        return {'provider': 'local_model', 'message': 'Complete original goal and evidence remain intact',
            'max_tokens': requested, 'reasoning_effort': effort, 'instruction_profile': profile,
            'response_format': 'json_object', '_local_invocation_id': identifier,
            '_local_invocation_context_digest': 'a' * 64}

    def request(self, service, endpoint, payload=None, **options):
        self.assertEqual(service, 'local_model')
        self.calls.append((endpoint, deepcopy(payload)))
        if endpoint == '/v1/models':
            return {'data': [{'id': 'fixture-model', 'owned_by': self.owner, 'meta': {'n_ctx': 8192}}]}
        if endpoint == '/apply-template':
            return {'prompt': payload.get('reasoning_effort', 'low')}
        if endpoint == '/tokenize':
            return {'tokens': [1] * self.inputs[payload['content']]}
        self.assertEqual(endpoint, '/v1/chat/completions')
        value = {'id': 'fixture-final', 'model': 'fixture-model', 'choices': [
            {'message': {'content': '{"proposal":"retained"}'}, 'finish_reason': 'stop'}]}
        raw = json.dumps(value).encode()
        options['response_observer'](raw, 200, value, parsed=True)
        return value

    def invoke(self, arguments=None):
        with patch.object(self.bridge, '_request', side_effect=self.request):
            return self.bridge.invoke_model(arguments or self.arguments())

    def test_medium_below_floor_measures_low_then_generates_once_with_matching_parameters(self):
        result = self.invoke()
        self.assertEqual(result['status'], 'COMPLETED')
        templates = [payload for endpoint, payload in self.calls if endpoint == '/apply-template']
        generations = [payload for endpoint, payload in self.calls if endpoint == '/v1/chat/completions']
        self.assertEqual([payload['reasoning_effort'] for payload in templates], ['medium', 'low'])
        self.assertEqual(len(generations), 1)
        generated = generations[0]
        self.assertEqual(generated['reasoning_effort'], 'low')
        self.assertEqual(generated['messages'], templates[-1]['messages'])
        self.assertEqual(generated['model'], templates[-1]['model'])
        self.assertEqual(generated['response_format'], templates[-1]['response_format'])
        self.assertEqual(generated['max_tokens'], 3072)
        receipt = result['runtime_model_receipt']
        self.assertEqual(receipt['requested_reasoning_effort'], 'adaptive')
        self.assertEqual(receipt['effective_reasoning_effort'], 'low')
        self.assertEqual(receipt['request_payload_sha256'], sha256(_json(generated).encode()).hexdigest())
        self.assertEqual(receipt['local_capacity']['requested_reasoning_effort'], 'adaptive')
        self.assertEqual(receipt['local_capacity']['effective_reasoning_effort'], 'low')
        self.assertEqual(receipt['authority_effect'], 'NONE')

    def test_medium_meets_floor_without_measuring_or_generating_low(self):
        self.inputs['medium'] = 5000
        result = self.invoke(); receipt = result['runtime_model_receipt']
        self.assertEqual(receipt['effective_reasoning_effort'], 'medium')
        self.assertEqual([payload['reasoning_effort'] for endpoint, payload in self.calls if endpoint == '/apply-template'], ['medium'])
        self.assertEqual(sum(endpoint == '/v1/chat/completions' for endpoint, _ in self.calls), 1)

    def test_small_explicit_request_keeps_requested_budget_and_uses_measured_low(self):
        self.inputs['medium'] = 1000
        result = self.invoke(self.arguments(requested=1024))
        self.assertEqual(result['runtime_model_receipt']['effective_output_tokens'], 1024)
        self.assertEqual(result['runtime_model_receipt']['effective_reasoning_effort'], 'low')

    def test_existing_identity_and_readback_make_no_new_measurement_or_generation(self):
        arguments = self.arguments(); first = self.invoke(arguments); count = len(self.calls)
        with patch.object(self.bridge, '_request', side_effect=AssertionError('No repeated provider access')):
            self.assertEqual(self.bridge.invoke_model(arguments), first)
            self.assertEqual(self.bridge.model_readback({'invocation_id': arguments['_local_invocation_id'],
                'invocation_context_digest': arguments['_local_invocation_context_digest'],
                'runtime_binding_digest': self.binding}), first)
        self.assertEqual(len(self.calls), count)
        self.assertEqual(first['local_invocation']['inference_attempt_count'], 1)

    def test_legacy_low_and_medium_keep_their_explicit_template_and_payload_parameters(self):
        for effort in ('low', 'medium'):
            with self.subTest(effort=effort):
                self.calls.clear()
                result = self.invoke(self.arguments(identifier='legacy-' + effort, effort=effort))
                templates = [payload for endpoint, payload in self.calls if endpoint == '/apply-template']
                generations = [payload for endpoint, payload in self.calls if endpoint == '/v1/chat/completions']
                self.assertEqual(len(templates), 1); self.assertEqual(len(generations), 1)
                self.assertEqual(templates[0]['reasoning_effort'], effort)
                self.assertEqual(generations[0]['reasoning_effort'], effort)
                self.assertEqual(result['runtime_model_receipt']['effective_reasoning_effort'], effort)
                self.assertNotIn('adaptive_policy', result['runtime_model_receipt']['local_capacity'])

    def test_adaptive_is_rejected_outside_explicit_tiger_profiles_before_generation(self):
        for profile in (None, 'SOURCE_WORKER_V4', 'LOCAL_TASK_OUTLINE_V1', 'TIGER_NEXT_ACTION_V3'):
            with self.subTest(profile=profile):
                self.calls.clear()
                with self.assertRaisesRegex(ValueError, 'ADAPTIVE_REASONING_PROFILE'):
                    self.invoke(self.arguments(identifier='unsupported', profile=profile))
                self.assertFalse(any(endpoint in {'/apply-template', '/v1/chat/completions'} for endpoint, _ in self.calls))

    def test_tiger_v4_also_supports_explicit_adaptive_policy(self):
        result = self.invoke(self.arguments(profile='TIGER_NEXT_ACTION_V4'))
        self.assertEqual(result['runtime_model_receipt']['effective_reasoning_effort'], 'low')

    def test_non_llama_provider_records_unobserved_measurement_and_uses_low_once(self):
        self.owner = 'other-provider'
        result = self.invoke(); receipt = result['runtime_model_receipt']
        self.assertEqual(receipt['effective_reasoning_effort'], 'low')
        self.assertEqual(receipt['local_capacity']['status'], 'NOT_OBSERVED')
        self.assertFalse(any(endpoint in {'/apply-template', '/tokenize'} for endpoint, _ in self.calls))
        self.assertEqual(sum(endpoint == '/v1/chat/completions' for endpoint, _ in self.calls), 1)


if __name__ == '__main__':
    unittest.main()
