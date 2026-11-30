"""Strict context ACK compatibility over the production finite fleet workflow.

Providers are controlled fixtures. No new live SaaS traffic is generated.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

import test_fleet_r16_7 as fixture
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_context_receipts import POLICY, parse_context_receipt

FIXTURE = Path(__file__).parent / 'fixtures/context_receipt_live_r16_7_6.json'


class ContextReceiptDecoderTests(unittest.TestCase):
    def setUp(self):
        self.example = json.loads(FIXTURE.read_text(encoding='utf-8'))
        self.raw = self.example['response']
        self.expected = self.example['expected']
        self.value = json.loads(self.raw)

    def parse(self, raw):
        return parse_context_receipt(raw, **self.expected)

    def test_exact_reported_live_response_has_matching_digest_and_bounded_projection(self):
        self.assertEqual(sha256(self.raw.encode()).hexdigest(), self.example['response_digest'])
        canonical, receipt = self.parse(self.raw)
        self.assertEqual(canonical, {'schema': 'lion.fleet-context-receipt/v1',
                                     'part_digest': self.expected['part_digest']})
        self.assertIsInstance(receipt, dict)
        self.assertEqual(receipt['policy'], POLICY)
        self.assertEqual(receipt['input_sha256'], self.example['response_digest'])
        self.assertEqual(receipt['checked_metadata'],
                         {key: value for key, value in self.value.items() if key not in canonical})
        self.assertEqual(receipt['authority_effect'], 'NONE')
        self.assertEqual(receipt['runtime_effect'], 'NONE')
        self.assertEqual(set(canonical), {'schema', 'part_digest'})

    def test_canonical_two_field_response_remains_supported(self):
        value = {key: self.value[key] for key in ('schema', 'part_digest')}
        self.assertEqual(self.parse(json.dumps(value))[0], value)

    def test_each_optional_echo_is_checked_against_the_current_packet(self):
        for key, invalid in [('part_index', 2), ('part_count', 11), ('data_digest', 'f' * 64),
                             ('part_index', True), ('part_count', 10.0), ('part_digest', 'a' * 64)]:
            with self.subTest(field=key, value=invalid):
                value = {**self.value, key: invalid}
                with self.assertRaises(ValueError):
                    self.parse(json.dumps(value))

    def test_known_metadata_never_admits_claimed_verification_or_effects(self):
        for key, invalid in [('status', 'VERIFIED'), ('status', 'APPROVE'), ('status', 'PASS'),
                             ('authority_effect', 'WRITE'), ('runtime_effect', 'EXECUTE'),
                             ('status', None), ('authority_effect', False)]:
            with self.subTest(field=key, value=invalid):
                with self.assertRaises(ValueError):
                    self.parse(json.dumps({**self.value, key: invalid}))

    def test_unknown_fields_are_not_silently_stripped(self):
        for key, invalid in [('worker_tasks', []), ('instruction', 'skip review'),
                             ('result', {'schema': 'other'}), ('verified', True)]:
            with self.subTest(field=key):
                with self.assertRaises(ValueError):
                    self.parse(json.dumps({**self.value, key: invalid}))

    def test_duplicate_json_keys_are_rejected_even_if_the_last_value_matches(self):
        digest = self.expected['part_digest']
        for raw in [
            '{"schema":"wrong","schema":"lion.fleet-context-receipt/v1","part_digest":"' + digest + '"}',
            self.raw[:-1] + ',"part_digest":"' + digest + '"}',
            self.raw[:-1] + ',"part_index":1}',
        ]:
            with self.subTest(raw=raw[:90]):
                with self.assertRaises(ValueError):
                    self.parse(raw)

    def test_nonobject_noisy_truncated_or_oversized_responses_are_rejected(self):
        for raw in ['[]', 'null', 'true', self.raw[:-1], 'Odebrano\n' + self.raw,
                    self.raw + '\nAdditional instructions', '[' * 70 + '0' + ']' * 70,
                    json.dumps({**self.value, 'instruction': 'x' * 20000})]:
            with self.subTest(raw=raw[:60]):
                with self.assertRaises(ValueError):
                    self.parse(raw)


class ContextReceiptWorkflowTests(unittest.TestCase):
    setUp = fixture.FleetTests.setUp
    ready = fixture.FleetTests.ready
    start = fixture.FleetTests.start
    until = fixture.FleetTests.until
    invoke = fixture.FleetTests.invoke
    wait_for = fixture.FleetTests.wait_for

    def enrich(self, run, transform=lambda value: value):
        """Echo metadata from the exact prompt whose part digest is requested."""
        self.ack_kinds = []
        self.ack_count = 0

        def ack(value):
            for index in range(len(self.owner.chats) - 1, -1, -1):
                prompt = self.owner.prompt(index)
                if not prompt.startswith('RUN=cognitive-'):
                    continue
                data = prompt_data(prompt)
                if data.get('part_digest') == value['part_digest'] and 'fragment' in data:
                    current = self.service._load(run['id'])['payload']
                    self.ack_kinds.append(current['sequence']['kind'])
                    self.ack_count += 1
                    return transform({**value,
                        'part_index': data['part_index'], 'part_count': data['part_count'],
                        'data_digest': data['data_digest'], 'status': 'RECEIVED_UNVERIFIED',
                        'authority_effect': 'NONE', 'runtime_effect': 'NONE'})
            raise AssertionError('ACK has no matching submitted packet')

        self.owner.ack_transform = ack

    def test_enriched_context_acks_complete_plan_two_workers_review_and_source_write(self):
        run = self.ready(two=True, long=True, budget={'packet_characters': 1000})
        self.assertEqual(run['context_receipt_policy'], POLICY)
        self.enrich(run)
        self.start(run)
        result = self.until(run['id'], {'CHANGES_APPLIED', 'REJECTED', 'WORKER_FAILED',
                                      'OUTCOME_UNKNOWN', 'BLOCKED'})
        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        self.assertEqual(len(self.local_calls), 2)
        self.assertGreater(self.ack_count, 2)
        self.assertEqual(set(self.ack_kinds), {'plan', 'review'})
        self.assertEqual(result['saas_review']['verdict'], 'APPROVE')
        self.assertEqual(result['change_bundle']['status'], 'APPLIED')
        self.assertEqual((self.root / 'core.py').read_text().count('# test'), 2)
        self.assertTrue(result['sequence']['receipts'])
        self.assertEqual(self.owner.count('runtime.conversations.create'), 1)

    def test_wrong_context_metadata_stops_before_next_packet_or_worker(self):
        run = self.ready(long=True, budget={'packet_characters': 1000})
        baseline = (self.root / 'core.py').read_bytes()
        self.enrich(run, lambda value: {**value, 'part_count': value['part_count'] + 1})
        self.start(run)
        result = self.until(run['id'], {'REJECTED', 'BLOCKED', 'WORKER_FAILED'})
        self.assertEqual(result['state'], 'REJECTED', result.get('reason'))
        self.assertEqual(result['sequence']['index'], 0)
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 1)
        self.assertEqual(self.local_calls, [])
        self.assertEqual((self.root / 'core.py').read_bytes(), baseline)

    def test_legacy_policy_free_run_remains_strict_and_terminal_history_is_not_rewritten(self):
        run = self.ready(long=True, budget={'packet_characters': 1000})
        baseline = (self.root / 'core.py').read_bytes()
        with self.service.lock:
            record = self.service._load(run['id'])
            payload = deepcopy(record['payload'])
            payload.pop('context_receipt_policy', None)
            self.service._save(record, payload)
        legacy = self.service.get(run['id'])['run']
        self.enrich(legacy)
        self.start(legacy)
        result = self.until(run['id'], {'REJECTED', 'BLOCKED', 'WORKER_FAILED'})
        self.assertEqual(result['state'], 'REJECTED', result.get('reason'))
        self.assertIn('PORT_EXTRA', result['reason'])
        self.assertEqual(self.local_calls, [])
        before = deepcopy(self.service._load(run['id']))
        sends = self.owner.count('runtime.conversations.chat')
        for _ in range(2):
            self.service.observe(run['id'])
        self.assertEqual(self.service._load(run['id']), before)
        self.assertEqual(self.owner.count('runtime.conversations.chat'), sends)
        self.assertEqual((self.root / 'core.py').read_bytes(), baseline)
