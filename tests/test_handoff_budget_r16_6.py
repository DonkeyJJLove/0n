"""Reproduce the observed 7608 + 570 = 8178 character broker rejection."""
from copy import deepcopy
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from lion_studio.communication_hub import CommunicationHub
import test_communication_hub as fixture

spec=importlib.util.spec_from_file_location('gateway_budget_r166',Path(__file__).resolve().parents[1]/'tools/runtime_gateway.py')
gateway=importlib.util.module_from_spec(spec);spec.loader.exec_module(gateway)

class HandoffBudgetTests(unittest.TestCase):
    def test_entire_8178_character_question_is_refused_before_control_provider(self):
        calls=[]
        original=SimpleNamespace(control_provider=lambda *a:calls.append(a))
        def submit(threads, view, cid, body):
            try:view.control_provider('saas_request',{'scope_type':'CONTROL_PLANE','question':'x'*8178,'authority_effect':'NONE'})
            except ValueError:return {'responses':{'SAAS':{'state':'FAILED','error_class':'ValueError'}},'saas_handoff':None}
        result=gateway.wrap_submit(submit)(None, original,'exact',{'route':'SAAS',gateway.REQUEST_FIELD:gateway.TRANSPORT})
        self.assertEqual(calls,[])
        self.assertEqual(result['studio_saas_handoff']['question_characters'],8178)
        self.assertFalse(result['studio_saas_handoff']['control_provider_called'])
        self.assertEqual(result['studio_saas_handoff']['error_code'],'CANONICAL_BROKER_QUESTION_8000_LIMIT')

    def test_8000_character_question_is_preserved_byte_for_byte(self):
        calls=[];original=SimpleNamespace(control_provider=lambda op,args:calls.append((op,args)) or {'request_id':'exact'})
        view=gateway._GatewayView(original);body={'scope_type':'CONTROL_PLANE','question':'ą'*8000,'authority_effect':'NONE'}
        view.control_provider('saas_request',body)
        self.assertEqual(calls[0][1]['question'],body['question']);self.assertNotIn('transport',body)
        self.assertEqual(calls[0][1]['transport'],gateway.TRANSPORT)

class HandoffProjectionTests(unittest.TestCase):
    setUp=fixture.CommunicationHubTests.setUp
    tearDown=fixture.CommunicationHubTests.tearDown
    body=fixture.CommunicationHubTests.body

    def test_accepted_failed_lane_never_becomes_missing_candidate_or_browser_send(self):
        original=self.owner.__call__
        def invoke(op,args):
            value=original(op,args)
            if op=='runtime.conversations.chat':value.update(status='PARTIAL_OR_FAILED',responses={'SAAS':{'state':'FAILED','error_class':'ValueError'}},saas_handoff=None,
                studio_saas_handoff={'stage':'BROKER_QUESTION_PREFLIGHT','error_code':'CANONICAL_BROKER_QUESTION_8000_LIMIT','question_characters':8178,'limit':8000,'control_provider_called':False})
            return value
        self.hub=CommunicationHub(self.workspace,invoke)
        plan=self.hub.plan(self.body(route='SAAS'));run=self.hub.execute(plan['request_id'],plan['plan_digest'])
        self.assertEqual(run['legs'][0]['status'],'FAILED');self.assertFalse(run['legs'][0]['can_dispatch'])
        self.assertEqual(self.owner.count('runtime.conversations.dispatch-candidates'),0)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),0)
        self.assertIn('8000',run['legs'][0]['diagnostic'])

    def test_historical_failed_accepted_lane_is_read_back_without_any_resubmit(self):
        plan=self.hub.plan(self.body(route='SAAS'));self.hub.execute(plan['request_id'],plan['plan_digest'])
        self.hub._update(plan['request_id'],'leg-1',status='CANONICAL_QUEUED',transport_attempt_admitted=False,
            accepted={'responses':{'SAAS':{'state':'FAILED','error_class':'ValueError'}},'saas_handoff':None})
        before=self.owner.count('runtime.conversations.chat')
        value=self.hub.status(plan['request_id'],True)
        self.assertEqual(value['legs'][0]['status'],'FAILED');self.assertFalse(value['legs'][0]['can_dispatch'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),before)
