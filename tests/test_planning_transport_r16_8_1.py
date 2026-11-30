"""Scope, complete ranges and exact production transport projections; no SaaS."""
from copy import deepcopy
from pathlib import Path
import time
import unittest
from unittest.mock import patch

import test_fleet_r16_7 as fleet_fixture
import test_context_wire_r16_7_6 as wire_fixture
from lion_studio.development_fleet import FleetWorkflow, plan_schema
from lion_studio.store import canonical

GOAL='Dodaj prosty print na końcu wykonania, z napisem: koniec działania'


class PlanningTransportTests(unittest.TestCase):
    setUp=fleet_fixture.FleetTests.setUp
    ready=fleet_fixture.FleetTests.ready
    invoke=fleet_fixture.FleetTests.invoke
    wait_for=fleet_fixture.FleetTests.wait_for
    context=wire_fixture.ContextWireTests.context
    ports=wire_fixture.ContextWireTests.ports
    plan_exchange=wire_fixture.ContextWireTests.plan_exchange
    assert_gateway_question=wire_fixture.ContextWireTests.assert_gateway_question

    def prepare_launcher(self):
        self.ready()
        launcher=(Path(__file__).resolve().parents[1]/'run_studio.py').read_bytes()
        (self.root/'run_studio.py').write_bytes(launcher)
        (self.root/'execution_statistics.py').write_bytes(b'def timing():\n    return 1\n')
        (self.root/'statistics-view.js').write_bytes(b'export const render = () => 0;\n')
        return self.service.prepare({'id':'development-12345678-1234-1234-1234-123456789abc',
            'description':GOAL,'execution_mode':'IMPLEMENT',
            'ref':{'kind':'SOURCE_FILE','id':'run_studio.py'}})['run']

    def test_literal_print_forecast_uses_actual_prepare_and_sequence_renderer(self):
        with patch('lion_studio.development_sources.discover',side_effect=AssertionError('unrelated discovery')):
            run=self.prepare_launcher()
        self.assertEqual([p['path'] for p in run['source_pins']],['run_studio.py'])
        self.assertEqual(run['coverage']['functional_source_selection']['basis'],'MODEL_INTERPRETATION_SOURCE_CONTEXT_V1')
        self.assertEqual(run['planning_data']['source_package'][0]['content'],run['source_baseline']['run_studio.py'])
        calls=self.service.fleet.sequence_calls(run,'plan',self.service.fleet.instruction_for(run),
            run['planning_data'],plan_schema(run['coordination_profile']))
        preview=run['planning_transport']
        self.assertEqual(preview['qualification'],'PRE_OUTLINE_FORECAST;ACTUAL_SAAS_CONTEXT_IS_RENDERED_AFTER_LOCAL_OUTLINE')
        self.assertEqual(preview['total_calls'],len(calls))
        self.assertEqual(preview['context_packet_count'],sum(c['kind']=='context' for c in calls))
        self.assertLessEqual(preview['context_packet_count'],4)
        self.assertEqual(preview['data_characters'],len(canonical(run['planning_data'])))
        self.assertEqual(preview['source_file_count'],1)
        self.assertEqual(preview['source_bytes'],len(run['source_baseline']['run_studio.py'].encode()))
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertFalse(self.local_calls)
        self.assertFalse(self.outline_calls)
        for index,call in enumerate(calls):
            exchange=self.plan_exchange(call['text'],call['schema'],policy=run['context_receipt_policy'],name='print-wire-'+str(index))
            self.assertLessEqual(len(exchange['payload']),7000)
            self.assert_gateway_question(exchange['payload'])

    def test_projection_does_not_mutate_durable_coordination_or_fleet(self):
        run=self.prepare_launcher()
        self.assertIn('fingerprint',run['coordination'])
        self.assertNotIn('fingerprint',run['planning_data']['coordination'])
        self.assertTrue(all('name' in d and 'state' in d for d in run['logical_fleet']))
        self.assertTrue(all(set(d)=={'id','provider','role'} for d in run['planning_data']['logical_fleet']))
        for key in ('lineage_root','predecessor_id','generation','generation_limit','needs','source_requirements'):
            if key in run['coordination']:self.assertEqual(run['planning_data']['coordination'][key],run['coordination'][key])
        self.assertEqual(run['planning_data']['coordination']['capability_evidence'],run['coordination']['capability_evidence'])
        self.assertIn('SHARE_ONE_ENDPOINT',run['planning_data']['logical_fleet_qualification'])

    def test_required_body_exceeding_optional_window_remains_complete(self):
        self.ready()
        body='def required():\n'+''.join('    x = '+str(i)+'\n' for i in range(600))+'    return x\n'
        text='# before\n'+body+'\ndef unrelated():\n    return 0\n'
        (self.root/'core.py').write_bytes(text.encode())
        row=self.service.source.read('core.py')
        need={'kind':'READ_RANGE','path':'core.py','sha256':row['sha256'],'symbol':'required','reason':'Needed complete body'}
        with patch('lion_studio.development_coordination.source_requirements',return_value=[need]):
            run=self.service.prepare({'id':'required-range-transport','execution_mode':'IMPLEMENT',
                'description':'Dodaj komentarz: test','ref':{'kind':'SOURCE_FILE','id':'core.py'}})['run']
        projected=run['planning_data']['source_package'][0]
        self.assertEqual(projected['content'],body)
        self.assertGreater(len(projected['content']),5000)
        self.assertFalse(projected['fits_projection_budget'])
        self.assertEqual(projected['unresolved_requirements'],[])
        self.assertEqual(projected['context_windows'][0]['start_line'],2)
        self.assertEqual(projected['context_windows'][0]['end_line'],603)

    def test_timeout_distinguishes_missing_completion_from_unsent_or_late_response(self):
        run={'id':'sample','sequence':{'index':12,'receipts':[{}]*12,
            'active':{'call_kind':'context','deadline_unix':time.time()-1,'response_started_unix':time.time()-601}}}
        exchange={'id':'exact-request','state':'QUEUED','send_count':1,'canonical_request_id':'saas-exact',
            'canonical_leg':{'transport':{'state':'SEND_COMMITTED','sent_at':'2026-10-21T09:04:09.985Z'},
                'response_relay':{'request_id':'saas-exact','status':'WAITING_TURN_COMPLETION'}}}
        before=deepcopy((run,exchange))
        diagnosis=FleetWorkflow.timeout_diagnosis(run,exchange)
        self.assertEqual(diagnosis['code'],'SENT_WITHOUT_TURN_COMPLETION')
        self.assertEqual(diagnosis['canonical_request_id'],'saas-exact')
        self.assertEqual(diagnosis['context_packets_received'],12)
        self.assertFalse(diagnosis['automatic_resend'])
        self.assertEqual((run,exchange),before)
        other=deepcopy(exchange);other['canonical_leg']['response_relay']['request_id']='saas-unrelated'
        self.assertEqual(FleetWorkflow.timeout_diagnosis(run,other)['code'],'RESPONSE_DELIVERY_NOT_OBSERVED')
        legacy=deepcopy(exchange);legacy.pop('canonical_request_id');legacy['canonical_leg']['response_relay'].pop('request_id')
        self.assertEqual(FleetWorkflow.timeout_diagnosis(run,legacy)['code'],'RESPONSE_DELIVERY_NOT_OBSERVED')
        late=deepcopy(exchange);late['state']='DELIVERED'
        self.assertEqual(FleetWorkflow.timeout_diagnosis(run,late)['code'],'RESPONSE_OBSERVED_AFTER_DEADLINE')
        queued=deepcopy(run);queued['sequence']['active'].pop('response_started_unix')
        unsent={'id':'queued','state':'QUEUED','send_count':0}
        self.assertEqual(FleetWorkflow.timeout_diagnosis(queued,unsent)['code'],'TRANSPORT_NOT_CONFIRMED_BEFORE_DEADLINE')


if __name__=='__main__':unittest.main()
