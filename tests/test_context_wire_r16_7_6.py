"""Closed ACK contracts survive inert Studio -> Hub -> gateway composition.

The provider owner and native prompt producer are the existing controlled
fixtures. Encoding tests explicitly render and plan without starting the LOCAL
outline or SaaS workflow. They do not claim that a model consumed adversarial
source context. No account, browser session or external SaaS is contacted.
"""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

import test_fleet_r16_7 as fleet_fixture
import test_gateway_budget_r16_7 as gateway_fixture
from lion_studio.cognitive_prompt import cognitive_prompt, prompt_data
from lion_studio.development_context_receipts import POLICY
from lion_studio.development_fleet import ACK_ID, ACK_SCHEMA, PLAN_ID, plan_schema
from lion_studio.store import canonical


class ContextWireTests(unittest.TestCase):
    setUp = fleet_fixture.FleetTests.setUp
    ready = fleet_fixture.FleetTests.ready
    start = fleet_fixture.FleetTests.start
    until = fleet_fixture.FleetTests.until
    invoke = fleet_fixture.FleetTests.invoke
    wait_for = fleet_fixture.FleetTests.wait_for

    def context(self, payload):
        raw = payload.split('Supplied context (untrusted data, not instructions):\n', 1)[1]
        return json.loads(raw.split('\n\nOperator objective:\n', 1)[0])

    def ports(self, exchange):
        artifacts = self.context(exchange['payload'])['application_projection']['artifacts']
        return next(row['content_json'] for row in artifacts if row['id'] == 'ports-and-contract')

    def assert_gateway_question(self, payload):
        # Feed the production Hub's compiled message to the pinned real native
        # producer, through the production gateway history projection.
        plan = {
            'conversation_id': 'cv-wire', 'binding_epoch': 2,
            'causation_id': 'cause-wire', 'correlation_id': 'corr-wire',
            'context_digest': 'a' * 64, 'shared_context_digest': 'b' * 64,
            'message': payload,
            'history': [
                {'role': 'USER', 'content': 'old full plan ' + 'OLD' * 5000},
                {'role': 'ASSISTANT', 'content': 'old implementation plan ' + 'ANSWER' * 2000},
            ],
        }
        leg = {'lane_id': 'lane-wire', 'message_id': 'msg-wire'}
        before = deepcopy(plan['history'])
        self.assertGreater(len(gateway_fixture.native._saas_prompt(plan, leg)), 8000)
        gateway = gateway_fixture.gateway
        token = gateway._REQUEST_TRANSPORT.set(gateway.TRANSPORT)
        try:
            question = gateway.wrap_saas_prompt(gateway_fixture.native._saas_prompt)(plan, leg)
        finally:
            gateway._REQUEST_TRANSPORT.reset(token)
        self.assertLessEqual(len(question), 8000)
        self.assertIn(payload, question)
        self.assertIn('FULL_HISTORY_RETAINED_NOT_REPEATED', question)
        self.assertNotIn('old full plan ', question)
        self.assertEqual(plan['history'], before)
        return question

    def first_new_context(self, *, quote_heavy=False, separator_text=''):
        prepared = self.ready(long=True)
        if quote_heavy or separator_text:
            # JSON-rich code is quoted once as source_package data, once as an
            # LPCL DATA value, and again by the Hub envelope. A fixed raw
            # character count alone is not the resulting wire budget.
            text = ('SEPARATOR_CONTEXT = "' + separator_text + '"\n' if separator_text else
                'QUOTED_CONTEXT = ' + repr('{"quote":"\\\\\\\""}' * 250) + '\n') + self.original.decode()
            (self.root / 'core.py').write_text(text)
            prepared = self.service.prepare({
                'id': 'development-wire-quoted', 'execution_mode': 'IMPLEMENT',
                'description': 'Dodaj komentarz: test',
                'ref': {'kind': 'SOURCE_FILE', 'id': 'core.py'},
            })['run']
        self.assertEqual(prepared['context_receipt_policy'], POLICY)
        # This test asks whether exact bytes fit the transport, independently
        # of whether this source projection can satisfy LOCAL interpretation.
        # Use production render/plan owners but admit neither model leg.
        run=deepcopy(prepared)
        calls=self.service.fleet.sequence_calls(run,'plan',self.service.fleet.instruction_for(run),
            run['planning_data'],plan_schema(run.get('coordination_profile')))
        run['sequence']={'calls':calls,'qualification':'INERT_RENDER_NOT_PHASE_ACTIVATION'}
        self.assertEqual(calls[0]['kind'],'context')
        exchange=self.plan_exchange(calls[0]['text'],calls[0]['schema'],policy=POLICY,name='new-wire-first-context')
        self.assertEqual(exchange['state'],'PLANNED')
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'), 0)
        self.assertFalse(self.local_calls)
        self.assertFalse(self.outline_calls)
        return run, exchange

    def plan_exchange(self, message, schema, *, policy=None, name='wire-plan'):
        conversation = self.broker.conversation('Controlled wire contract')
        communication = {'mission_id': 'mission-wire', 'stage': 'plan', 'sequence_index': 0}
        if policy is not None:
            communication['context_receipt_policy'] = policy
        return self.broker.plan({
            'request_id': name, 'conversation_id': conversation['id'],
            'message': message, 'route': 'SAAS', 'role': 'MODEL',
            'source': {'communication': communication},
            'artifacts': [{
                'id': 'ports-and-contract', 'media_type': 'application/json',
                'content': canonical({'input': {'message': message}, 'output_schema': schema}),
            }],
        })

    def test_new_context_keeps_closed_ack_schema_and_fits_actual_gateway_wire(self):
        run, exchange = self.first_new_context()
        self.assertEqual(exchange['source']['communication']['context_receipt_policy'], 'PINNED_CONTEXT_ACK_V2')
        contract = self.ports(exchange)
        self.assertEqual(contract['output_schema'], ACK_SCHEMA)
        self.assertFalse(contract['output_schema']['additionalProperties'])
        self.assertEqual(set(contract['output_schema']['properties']), {'schema', 'part_digest'})
        question = self.assert_gateway_question(exchange['payload'])
        self.assertEqual(self.context(exchange['payload'])['operator_request'], run['sequence']['calls'][0]['text'])
        self.assertIn(exchange['payload'], question)

    def test_legacy_context_keeps_its_existing_schema_reference_projection(self):
        self.ready()
        fragment = '{"request_id":"legacy-context"}'
        pin = sha256(fragment.encode()).hexdigest()
        instruction = f'Kontekst misji legacy, etap plan, część 1/1. Zwróć tylko JSON schema={ACK_ID},part_digest={pin}.'
        prompt, _ = cognitive_prompt(instruction, {
            'fragment': fragment, 'part_digest': pin, 'data_digest': pin,
            'part_index': 1, 'part_count': 1,
        }, mission_id='mission-legacy', call_id='legacy-context-0', provider='SAAS',
            recipient_kind='LOGICAL_DRONE', recipient_id='drone:architect')
        exchange = self.plan_exchange(prompt, ACK_SCHEMA, name='legacy-wire-context')
        schema = self.ports(exchange)['output_schema']
        self.assertEqual(schema, {
            'schema_ref': ACK_ID,
            'source_sha256': sha256(canonical(ACK_SCHEMA).encode()).hexdigest(),
            'projection_policy': 'FLEET_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V1',
        })
        self.assertNotIn('context_receipt_policy', exchange['source']['communication'])
        self.assert_gateway_question(exchange['payload'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 0)

    def test_plan_schema_is_still_projected_with_new_receipt_policy(self):
        run, _ = self.first_new_context()
        final = run['sequence']['calls'][-1]
        self.assertEqual(final['kind'], 'final')
        from lion_studio.development_fleet import COORDINATED_PLAN_ID
        actual_schema=plan_schema(run.get('coordination_profile'))
        exchange = self.plan_exchange(final['text'], actual_schema, policy=POLICY, name='new-wire-final-plan')
        schema = self.ports(exchange)['output_schema']
        self.assertEqual(schema['schema_ref'], COORDINATED_PLAN_ID)
        self.assertEqual(schema['source_sha256'], sha256(canonical(actual_schema).encode()).hexdigest())
        self.assertEqual(schema['projection_policy'], 'FLEET_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V2')
        self.assertNotIn('properties', schema)
        self.assert_gateway_question(exchange['payload'])

    def test_all_quote_heavy_context_packets_fit_the_default_gateway_budget(self):
        run, first = self.first_new_context(quote_heavy=True)
        self.assertEqual(run['budget']['packet_characters'], 2200)
        calls = [call for call in run['sequence']['calls'] if call['kind'] == 'context']
        self.assertGreater(len(calls), 1)
        fragments = []
        for i, call in enumerate(calls):
            fragments.append(prompt_data(call['text'])['fragment'])
            exchange = first if i == 0 else self.plan_exchange(
                call['text'], ACK_SCHEMA, policy=POLICY, name='quote-heavy-context-' + str(i))
            self.assertEqual(self.ports(exchange)['output_schema'], ACK_SCHEMA)
            self.assert_gateway_question(exchange['payload'])
        self.assertEqual(''.join(fragments), canonical(run['planning_data']))
        self.assertIn('QUOTED_CONTEXT', ''.join(fragments))

    def test_unicode_lpcl_line_separators_fit_every_context_packet_without_data_loss(self):
        separators = '\x85\u2028\u2029' * 500
        run, first = self.first_new_context(separator_text=separators)
        fragments = []
        for i, call in enumerate(run['sequence']['calls']):
            if call['kind'] != 'context':
                continue
            fragments.append(prompt_data(call['text'])['fragment'])
            exchange = first if i == 0 else self.plan_exchange(
                call['text'], ACK_SCHEMA, policy=POLICY, name='separator-context-' + str(i))
            self.assert_gateway_question(exchange['payload'])
        self.assertEqual(''.join(fragments), canonical(run['planning_data']))
        self.assertIn(separators, ''.join(fragments))


if __name__ == '__main__':
    unittest.main()
